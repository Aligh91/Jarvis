"""Text-to-speech: Piper (local neural voices) with Windows SAPI fallback.

Voices are stored in ``<JARVIS_HOME>/models/piper/<voice>.onnx`` (+ .json)
and downloaded by INSTALL.ps1 from the official rhasspy/piper-voices repo.
Playback is interruptible (barge-in / "stop" button).
"""
from __future__ import annotations

import importlib.util
import io
import re
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

from jarvis.config import jarvis_home


def piper_dir() -> Path:
    p = jarvis_home() / "models" / "piper"
    p.mkdir(parents=True, exist_ok=True)
    return p


def clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"[`*_#>|]", " ", text)
    text = re.sub(r"https?://\S+", "enlace", text)
    text = re.sub(r"[A-Za-z]:\\[^\s]+|/[\w./-]{12,}", "la ruta indicada", text)
    text = re.sub(r"[•⚠✔📁]", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:1500]


class TextToSpeech:
    def __init__(self, settings) -> None:
        self.s = settings
        self._voices: dict[str, object] = {}
        self._stop = threading.Event()
        self.speaking = False

    def engine(self) -> str:
        if self.s.tts_engine == "piper" and importlib.util.find_spec("piper") is not None:
            if any(piper_dir().glob("*.onnx")):
                return "piper"
        if sys.platform == "win32" and self.s.tts_engine != "none":
            return "sapi"
        return "none"

    def available(self) -> tuple[bool, str]:
        e = self.engine()
        return (e != "none", "" if e != "none" else "Sin motor TTS (instala piper-tts y una voz)")

    def _voice_name(self, lang: str) -> str:
        return self.s.piper_voice_en if lang.startswith("en") else self.s.piper_voice_es

    def synthesize(self, text: str, lang: str = "es") -> bytes:
        """Return a WAV file as bytes."""
        text = clean_for_speech(text)
        eng = self.engine()
        if eng == "piper":
            return self._piper(text, lang)
        if eng == "sapi":
            return self._sapi(text, lang)
        raise RuntimeError("No hay motor TTS disponible")

    def _piper(self, text: str, lang: str) -> bytes:
        from piper import PiperVoice  # type: ignore

        name = self._voice_name(lang)
        model = piper_dir() / f"{name}.onnx"
        if not model.exists():
            model = next(piper_dir().glob("*.onnx"))
        voice = self._voices.get(str(model))
        if voice is None:
            use_cuda = False
            try:
                import onnxruntime  # type: ignore
                use_cuda = "CUDAExecutionProvider" in onnxruntime.get_available_providers()
            except Exception:
                pass
            try:
                voice = PiperVoice.load(str(model), use_cuda=use_cuda)
            except TypeError:
                voice = PiperVoice.load(str(model))
            self._voices[str(model)] = voice
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            if hasattr(voice, "synthesize_wav"):
                voice.synthesize_wav(text, wf)  # piper-tts >= 1.3
            else:
                voice.synthesize(text, wf)  # piper-tts 1.2
        return buf.getvalue()

    def _sapi(self, text: str, lang: str) -> bytes:  # pragma: no cover - Windows only
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "tts.wav"
            txt = Path(td) / "tts.txt"
            txt.write_text(text, encoding="utf-8")
            culture = "en" if lang.startswith("en") else "es"
            ps = (
                "Add-Type -AssemblyName System.Speech;"
                "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                f"$v=$s.GetInstalledVoices()|?{{$_.VoiceInfo.Culture.Name -like '{culture}*'}}|select -First 1;"
                "if($v){$s.SelectVoice($v.VoiceInfo.Name)};"
                f"$s.SetOutputToWaveFile('{out}');"
                f"$s.Speak([IO.File]::ReadAllText('{txt}'));$s.Dispose()"
            )
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=60,
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return out.read_bytes()

    def stop(self) -> None:
        self._stop.set()

    def play(self, wav_bytes: bytes, on_level=None) -> bool:
        """Play through the default output device. Returns False if interrupted."""
        import numpy as np
        import sounddevice as sd  # type: ignore

        self._stop.clear()
        with wave.open(io.BytesIO(wav_bytes)) as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            data = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        if ch > 1:
            data = data.reshape(-1, ch)
        self.speaking = True
        block = int(sr * 0.05)
        try:
            with sd.OutputStream(samplerate=sr, channels=ch, dtype="float32") as stream:
                for start in range(0, len(data), block):
                    if self._stop.is_set():
                        return False
                    chunk = data[start:start + block]
                    if on_level:
                        on_level(float(np.sqrt(np.mean(chunk ** 2))) if len(chunk) else 0.0)
                    stream.write(chunk)
        finally:
            self.speaking = False
        return True
