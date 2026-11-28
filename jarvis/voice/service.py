"""Voice loop: wake word ("Jarvis"), push-to-talk, VAD, barge-in.

States: ``off`` → ``idle`` (listening for wake word) → ``listening``
(recording an utterance) → ``processing`` → ``speaking`` → ``idle``.

Wake word engines:
* ``openwakeword`` with the pre-trained ``hey_jarvis`` model (CPU, ~1% load);
* fallback: energy VAD + Whisper keyword spotting for the phrase "Jarvis …"
  (works without openwakeword; also lets the user say the command in one go).

All audio stays on the machine. The mic-active state is published on the
event bus so every UI shows a visible indicator.
"""
from __future__ import annotations

import asyncio
import importlib.util
import queue
import re
import threading
import time
from collections import deque
from typing import Callable

from jarvis.voice.stt import SpeechToText
from jarvis.voice.tts import TextToSpeech

SR = 16000
FRAME = 1280  # 80 ms


class RMSVad:
    """Adaptive energy VAD (noise floor tracking)."""

    def __init__(self, ratio: float = 3.0, min_level: float = 0.006):
        self.noise = 0.003
        self.ratio = ratio
        self.min_level = min_level

    def is_speech(self, rms: float) -> bool:
        speech = rms > max(self.noise * self.ratio, self.min_level)
        if not speech:
            self.noise = 0.95 * self.noise + 0.05 * rms
        return speech


def strip_wake_phrase(text: str, phrases: list[str]) -> tuple[bool, str]:
    t = text.strip()
    pat = r"^\W*(?:hey|oye|ok|okay|hola)?\W*(?:" + "|".join(re.escape(p) for p in phrases) + r")\b[\s,.:!?¡¿-]*"
    m = re.match(pat, t, re.I)
    if m:
        return True, t[m.end():].strip()
    return False, t


class VoiceService:
    def __init__(self, settings, events, on_utterance: Callable[[str, str], "asyncio.Future | None"]):
        self.s = settings
        self.events = events
        self.on_utterance = on_utterance
        self.stt = SpeechToText(settings)
        self.tts = TextToSpeech(settings)
        self.state = "off"
        self._thread: threading.Thread | None = None
        self._run = threading.Event()
        self._ptt = threading.Event()
        self._force_listen = threading.Event()
        self._audio_q: "queue.Queue" = queue.Queue(maxsize=200)
        self._oww = None
        self._speak_q: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self._speaker: threading.Thread | None = None
        self.last_error: str | None = None

    # ------------------------------------------------------------ status
    def capabilities(self) -> dict:
        has = lambda m: importlib.util.find_spec(m) is not None  # noqa: E731
        stt_ok, stt_why = self.stt.available()
        tts_ok, tts_why = self.tts.available()
        return {"state": self.state, "mic_active": self.state in ("idle", "listening"),
                "stt": {"available": stt_ok, "reason": stt_why, "model": self.s.stt_model, "device": self.stt.device},
                "tts": {"available": tts_ok, "reason": tts_why, "engine": self.tts.engine()},
                "wake_word": {"engine": "openwakeword" if has("openwakeword") else "whisper-keyword",
                              "enabled": self.s.wake_word_enabled},
                "sounddevice": has("sounddevice"), "last_error": self.last_error}

    def _set_state(self, st: str) -> None:
        self.state = st
        self.events.publish_threadsafe("voice_state", state=st, mic_active=st in ("idle", "listening"))

    # ----------------------------------------------------------- control
    def start(self) -> bool:
        if importlib.util.find_spec("sounddevice") is None:
            self.last_error = "sounddevice no instalado"
            return False
        ok, why = self.stt.available()
        if not ok:
            self.last_error = why
            return False
        if self._thread and self._thread.is_alive():
            return True
        self._run.set()
        self._thread = threading.Thread(target=self._loop, name="jarvis-voice", daemon=True)
        self._thread.start()
        if not self._speaker or not self._speaker.is_alive():
            self._speaker = threading.Thread(target=self._speak_loop, name="jarvis-tts", daemon=True)
            self._speaker.start()
        return True

    def stop(self) -> None:
        self._run.clear()
        self.tts.stop()
        self._set_state("off")

    def push_to_talk(self, pressed: bool) -> None:
        if pressed:
            self.tts.stop()  # barge-in
            self._ptt.set()
        else:
            self._ptt.clear()

    def listen_now(self) -> None:
        self.tts.stop()
        self._force_listen.set()

    def stop_speaking(self) -> None:
        self.tts.stop()
        while not self._speak_q.empty():
            try:
                self._speak_q.get_nowait()
            except queue.Empty:
                break

    def say(self, text: str, lang: str = "es") -> None:
        if self.s.speak_responses and text.strip():
            self._speak_q.put((text, lang))
            if not self._speaker or not self._speaker.is_alive():
                self._speaker = threading.Thread(target=self._speak_loop, name="jarvis-tts", daemon=True)
                self._speaker.start()

    # -------------------------------------------------------------- loops
    def _speak_loop(self) -> None:
        while True:
            text, lang = self._speak_q.get()
            try:
                wav = self.tts.synthesize(text, lang)
                prev = self.state
                self._set_state("speaking")
                self.tts.play(wav, on_level=lambda lv: self.events.publish_threadsafe("audio_level", level=lv,
                                                                                      source="tts"))
                self._set_state(prev if prev != "speaking" else "idle")
            except Exception as e:  # noqa: BLE001
                self.last_error = f"TTS: {e}"

    def _init_oww(self):
        if self._oww is not None or not self.s.wake_word_enabled:
            return self._oww
        if importlib.util.find_spec("openwakeword") is None:
            return None
        try:
            from openwakeword.model import Model  # type: ignore
            try:
                self._oww = Model(wakeword_models=[self.s.wake_word_model], inference_framework="onnx")
            except Exception:
                import openwakeword  # type: ignore
                openwakeword.utils.download_models([self.s.wake_word_model])
                self._oww = Model(wakeword_models=[self.s.wake_word_model], inference_framework="onnx")
        except Exception as e:  # noqa: BLE001
            self.last_error = f"openWakeWord: {e}"
            self._oww = None
        return self._oww

    def _loop(self) -> None:
        import numpy as np
        import sounddevice as sd  # type: ignore

        vad = RMSVad()
        oww = self._init_oww()
        pre_roll: deque = deque(maxlen=int(0.5 * SR / FRAME) + 1)
        recording: list = []
        silence_frames = 0
        speech_frames = 0
        mode = "idle"
        triggered_by = ""
        last_level = 0.0

        def cb(indata, frames, t, status):
            try:
                self._audio_q.put_nowait(indata[:, 0].copy())
            except queue.Full:
                pass

        try:
            stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=FRAME, callback=cb)
            stream.start()
        except Exception as e:  # noqa: BLE001
            self.last_error = f"Micrófono: {e}"
            self._set_state("off")
            return
        self._set_state("idle")
        silence_limit = max(3, int(self.s.silence_ms / 80))
        max_frames = int(self.s.max_utterance_s * SR / FRAME)
        try:
            while self._run.is_set():
                try:
                    frame = self._audio_q.get(timeout=0.5)
                except queue.Empty:
                    continue
                rms = float(np.sqrt(np.mean(frame ** 2)))
                now = time.monotonic()
                if now - last_level > 0.08:
                    self.events.publish_threadsafe("audio_level", level=rms, source="mic")
                    last_level = now
                speech = vad.is_speech(rms)

                if mode == "idle":
                    pre_roll.append(frame)
                    start = False
                    if self._ptt.is_set() or self._force_listen.is_set():
                        start, triggered_by = True, "manual"
                        self._force_listen.clear()
                    elif oww is not None:
                        scores = oww.predict((frame * 32767).astype(np.int16))
                        if max(scores.values() or [0]) >= self.s.wake_word_threshold:
                            start, triggered_by = True, "wake"
                            oww.reset()
                    elif speech and self.s.wake_word_enabled:
                        start, triggered_by = True, "keyword"  # verify "jarvis" after transcription
                    if start:
                        if self.tts.speaking:
                            self.tts.stop()
                        mode = "listening"
                        recording = list(pre_roll) if triggered_by == "keyword" else []
                        silence_frames = speech_frames = 0
                        if triggered_by != "keyword":
                            self._set_state("listening")
                            self.events.publish_threadsafe("wake", source=triggered_by)
                    continue

                # listening
                recording.append(frame)
                if speech:
                    speech_frames += 1
                    silence_frames = 0
                else:
                    silence_frames += 1
                ptt_hold = self._ptt.is_set() and triggered_by == "manual"
                done = (not ptt_hold and silence_frames >= silence_limit and (speech_frames > 2 or len(recording) > 40)) \
                    or len(recording) >= max_frames or (triggered_by == "manual" and not self._ptt.is_set()
                                                         and silence_frames >= silence_limit and speech_frames > 0)
                if triggered_by == "keyword" and len(recording) > 40 and speech_frames < 3:
                    mode, recording = "idle", []
                    continue
                if done:
                    audio = np.concatenate(recording) if recording else np.zeros(1, dtype=np.float32)
                    mode, recording = "idle", []
                    self._handle_audio(audio, triggered_by)
                    self._set_state("idle" if self._run.is_set() else "off")
        finally:
            stream.stop()
            stream.close()

    def _handle_audio(self, audio, triggered_by: str) -> None:
        if len(audio) < SR * 0.4:
            return
        if triggered_by != "keyword":
            self._set_state("processing")
        try:
            res = self.stt.transcribe_pcm(audio)
        except Exception as e:  # noqa: BLE001
            self.last_error = f"STT: {e}"
            return
        text = res["text"]
        found, rest = strip_wake_phrase(text, self.s.wake_phrases)
        if triggered_by == "keyword":
            if not found:
                return  # ordinary speech without "Jarvis" -> ignore
            self.events.publish_threadsafe("wake", source="keyword")
            self._set_state("processing")
            text = rest
        elif found:
            text = rest
        if not text:
            self.say("¿Sí?" if res["language"] != "en" else "Yes?", res["language"])
            self._force_listen.set()
            return
        self.events.publish_threadsafe("transcript", text=text, language=res["language"])
        self.on_utterance(text, res["language"])
