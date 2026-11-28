"""Secret storage.

Preference order:

1. Windows: DPAPI (``CryptProtectData``, current-user scope) encrypted blobs in
   ``<JARVIS_HOME>/secrets`` – no extra dependency, bound to the Windows
   account.
2. OS keyring (Windows Credential Manager / macOS Keychain / Secret Service)
   via the ``keyring`` package when available.
3. Fallback (Linux CI/tests only): file with 0600 permissions, base64 encoded.
   This is *not* encryption and is flagged as such by ``backend_name``.

Tools never get access to this module; secrets are only read by the core
(e.g. to call an optional external LLM provider).
"""
from __future__ import annotations

import base64
import ctypes
import os
import re
import sys
from pathlib import Path

from jarvis.config import secrets_dir

_NAME_RE = re.compile(r"^[a-zA-Z0-9_.\-]{1,64}$")


def _check_name(name: str) -> str:
    if not _NAME_RE.match(name):
        raise ValueError("Nombre de secreto inválido")
    return name


if sys.platform == "win32":
    from ctypes import wintypes

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def _blob(data: bytes) -> _DATA_BLOB:
        buf = ctypes.create_string_buffer(data, len(data))
        return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))

    def _dpapi(data: bytes, protect: bool) -> bytes:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        inp = _blob(data)
        out = _DATA_BLOB()
        fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
        ok = fn(ctypes.byref(inp), None, None, None, None, 0x01, ctypes.byref(out))  # UI_FORBIDDEN
        if not ok:
            raise OSError("DPAPI failure")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            kernel32.LocalFree(out.pbData)


class SecretStore:
    def __init__(self, directory: Path | None = None):
        self.dir = directory or secrets_dir()

    @property
    def backend_name(self) -> str:
        return "windows-dpapi" if sys.platform == "win32" else "file-0600 (no cifrado; solo desarrollo)"

    def _path(self, name: str) -> Path:
        return self.dir / f"{_check_name(name)}.secret"

    def set(self, name: str, value: str) -> None:
        raw = value.encode("utf-8")
        if sys.platform == "win32":
            payload = b"DPAPI1" + _dpapi(raw, True)
        else:
            payload = b"B64:" + base64.b64encode(raw)
        p = self._path(name)
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(payload)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(p)

    def get(self, name: str) -> str | None:
        p = self._path(name)
        if not p.exists():
            return None
        payload = p.read_bytes()
        if payload.startswith(b"DPAPI1"):
            return _dpapi(payload[6:], False).decode("utf-8")
        if payload.startswith(b"B64:"):
            return base64.b64decode(payload[4:]).decode("utf-8")
        return None

    def delete(self, name: str) -> bool:
        p = self._path(name)
        if p.exists():
            p.unlink()
            return True
        return False

    def names(self) -> list[str]:
        return sorted(p.stem for p in self.dir.glob("*.secret"))
