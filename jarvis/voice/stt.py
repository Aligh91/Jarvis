"""Speech-to-text with faster-whisper (CTranslate2), GPU first, CPU fallback.

RTX 5070 (Blackwell, sm_120) needs a CTranslate2 build with CUDA 12.8+ /
cuDNN 9. If GPU initialisation fails we fall back to CPU int8 automatically
and report it in DOCTOR. ``large-v3-turbo`` fp16 uses ~1.6 GB VRAM.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import threading
from pathlib import Path
from typing import Any


def _add_cuda_dll_dirs() -> None:
    """On Windows, expose pip-installed cuBLAS/cuDNN (nvidia-*-cu12) to CTranslate2."""
    if sys.platform != "win32":
        return
    for base in sys.path:
        nv = Path(base) / "nvidia"
        if nv.is_dir():
            for sub in nv.iterdir():
                b = sub / "bin"
                if b.is_dir():
                    try:
                        os.add_dll_directory(str(b))
                    except OSError:
                        pass
                    os.environ["PATH"] = f"{b}{os.pathsep}{os.environ.get('PATH', '')}"


class SpeechToText:
    def __init__(self, settings) -> None:
        self.s = settings
        self._model = None
        self._lock = threading.Lock()
        self.device = None
        self.compute_type = None
        self.load_error: str | None = None

    def available(self) -> tuple[bool, str]:
        if importlib.util.find_spec("faster_whisper") is None:
            return False, "faster-whisper no instalado (pip install -e .[voice])"
        if self.load_error and self._model is None:
            return False, self.load_error
        return True, ""

    def _pick_device(self) -> tuple[str, str]:
        dev = self.s.stt_device
        ct = self.s.stt_compute_type
        if dev == "auto":
            try:
                import ctranslate2
                dev = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            except Exception:
                dev = "cpu"
        if ct == "auto":
            ct = "float16" if dev == "cuda" else "int8"
        return dev, ct

    def model(self):
        with self._lock:
            if self._model is not None:
                return self._model
            _add_cuda_dll_dirs()
            from faster_whisper import WhisperModel
            dev, ct = self._pick_device()
            try:
                self._model = WhisperModel(self.s.stt_model, device=dev, compute_type=ct)
            except Exception as e:  # GPU/cuDNN problems -> CPU
                if dev != "cpu":
                    self.load_error = f"GPU falló ({e}); usando CPU"
                    dev, ct = "cpu", "int8"
                    self._model = WhisperModel(self.s.stt_model, device=dev, compute_type=ct)
                else:
                    self.load_error = str(e)
                    raise
            self.device, self.compute_type = dev, ct
            return self._model

    def _lang(self, language: str | None) -> str | None:
        if language:
            return language
        langs = self.s.languages
        return langs[0] if len(langs) == 1 else None  # None -> autodetect es/en

    def transcribe_file(self, path: str, language: str | None = None) -> dict[str, Any]:
        model = self.model()
        segments, info = model.transcribe(path, language=self._lang(language), vad_filter=True, beam_size=5)
        segs = [{"start": s.start, "end": s.end, "text": s.text} for s in segments]
        return {"text": " ".join(s["text"].strip() for s in segs).strip(), "segments": segs,
                "language": info.language, "duration": info.duration, "device": self.device}

    def transcribe_pcm(self, audio, language: str | None = None, initial_prompt: str | None = None) -> dict[str, Any]:
        """``audio``: float32 numpy array, mono, 16 kHz."""
        model = self.model()
        segments, info = model.transcribe(audio, language=self._lang(language), vad_filter=True, beam_size=1,
                                          initial_prompt=initial_prompt or "Jarvis, Civil 3D, AutoCAD, Blender.")
        text = " ".join(s.text.strip() for s in segments).strip()
        return {"text": text, "language": info.language, "probability": info.language_probability}
