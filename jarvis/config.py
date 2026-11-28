"""Configuration and filesystem layout for JARVIS.

Settings live in ``<JARVIS_HOME>/config.json``. ``JARVIS_HOME`` defaults to
``%LOCALAPPDATA%\\Jarvis`` on Windows and ``~/.jarvis`` elsewhere and can be
overridden with the ``JARVIS_HOME`` environment variable (used by the tests).
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

IS_WINDOWS = sys.platform == "win32"


def jarvis_home() -> Path:
    env = os.environ.get("JARVIS_HOME")
    if env:
        base = Path(env)
    elif IS_WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Jarvis"
    else:
        base = Path.home() / ".jarvis"
    base.mkdir(parents=True, exist_ok=True)
    return base


def data_dir() -> Path:
    p = jarvis_home() / "data"
    p.mkdir(parents=True, exist_ok=True)
    return p


def uploads_dir() -> Path:
    p = data_dir() / "uploads"
    p.mkdir(parents=True, exist_ok=True)
    return p


def outputs_dir() -> Path:
    p = data_dir() / "outputs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def logs_dir() -> Path:
    p = jarvis_home() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def secrets_dir() -> Path:
    p = jarvis_home() / "secrets"
    p.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(p, 0o700)
    except OSError:
        pass
    return p


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def default_scripts_dir() -> Path:
    return repo_root() / "scripts" / "authorized"


def _known_user_dirs() -> list[str]:
    home = Path.home()
    candidates = [home / "Documents", home / "Desktop", home / "Downloads"]
    one_drive = os.environ.get("OneDrive")
    if one_drive:
        candidates += [Path(one_drive) / "Documents", Path(one_drive) / "Desktop"]
    return [str(p) for p in candidates if p.exists()]


class LLMSettings(BaseModel):
    provider: str = "ollama"  # ollama | offline
    ollama_url: str = "http://127.0.0.1:11434"
    chat_model: str = "qwen3:8b"
    vision_model: str = "qwen2.5vl:7b"
    embed_model: str = "nomic-embed-text"
    temperature: float = 0.4
    num_ctx: int = 8192
    keep_alive: str = "20m"
    request_timeout: float = 180.0
    max_agent_steps: int = 6
    # External providers are OFF by default; sending data out requires
    # explicit opt-in AND security.allow_external_transfer.
    external_enabled: bool = False
    external_provider: str = "anthropic"
    external_model: str = "claude-sonnet-5-5"


class VoiceSettings(BaseModel):
    enabled: bool = True
    stt_model: str = "large-v3-turbo"
    stt_device: str = "auto"  # auto | cuda | cpu
    stt_compute_type: str = "auto"  # auto | float16 | int8_float16 | int8
    languages: list[str] = Field(default_factory=lambda: ["es", "en"])
    wake_word_enabled: bool = True
    wake_word_model: str = "hey_jarvis"
    wake_word_threshold: float = 0.5
    wake_phrases: list[str] = Field(default_factory=lambda: ["jarvis", "yarvis", "jarbis"])
    hotkey_toggle: str = "<ctrl>+<alt>+j"
    hotkey_push_to_talk: str = "<ctrl>+<alt>+space"
    tts_engine: str = "piper"  # piper | sapi | none
    piper_voice_es: str = "es_ES-davefx-medium"
    piper_voice_en: str = "en_GB-alan-medium"
    speak_responses: bool = True
    silence_ms: int = 900
    max_utterance_s: int = 30


class SecuritySettings(BaseModel):
    authorized_dirs: list[str] = Field(default_factory=_known_user_dirs)
    scripts_dir: str = Field(default_factory=lambda: str(default_scripts_dir()))
    tool_policies: dict[str, str] = Field(default_factory=dict)  # name -> auto|allow|ask|deny
    disabled_tools: list[str] = Field(default_factory=list)
    allow_external_transfer: bool = False
    confirmation_timeout_s: int = 600
    max_read_bytes: int = 50 * 1024 * 1024
    bind_host: str = "127.0.0.1"
    port: int = 8765
    remote_enabled: bool = False
    allowed_hosts: list[str] = Field(default_factory=list)  # e.g. "alienware.tailnet-xyz.ts.net"
    auth_max_failures: int = 10


class EngineeringSettings(BaseModel):
    project_roots: list[str] = Field(default_factory=list)
    # Matches e.g. 26-03006 or 26-03006.02
    project_number_regex: str = r"\b\d{2}-\d{4,5}(?:\.\d{1,3})?\b"
    blender_path: str = ""
    autocad_core_console: str = ""  # path to accoreconsole.exe
    civil3d_product_flag: str = "C3D"
    max_search_results: int = 50


class UISettings(BaseModel):
    language: str = "es"
    user_name: str = "Ali"
    assistant_name: str = "JARVIS"


class Settings(BaseModel):
    llm: LLMSettings = Field(default_factory=LLMSettings)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)
    engineering: EngineeringSettings = Field(default_factory=EngineeringSettings)
    ui: UISettings = Field(default_factory=UISettings)
    integrations: dict[str, dict[str, Any]] = Field(default_factory=dict)


_lock = threading.Lock()
_settings: Settings | None = None


def config_path() -> Path:
    return jarvis_home() / "config.json"


def load_settings(reload: bool = False) -> Settings:
    global _settings
    with _lock:
        if _settings is not None and not reload:
            return _settings
        path = config_path()
        if path.exists():
            try:
                _settings = Settings.model_validate(json.loads(path.read_text(encoding="utf-8")))
            except Exception:
                backup = path.with_suffix(".invalid.json")
                path.replace(backup)
                _settings = Settings()
        else:
            _settings = Settings()
        _save_unlocked(_settings)
        return _settings


def _save_unlocked(settings: Settings) -> None:
    path = config_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(settings.model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(path)


def save_settings(settings: Settings) -> None:
    global _settings
    with _lock:
        _settings = settings
        _save_unlocked(settings)


def deep_merge(base: dict, patch: dict) -> dict:
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def reset_settings_cache() -> None:
    global _settings
    with _lock:
        _settings = None
