"""Tests that REQUIRE the real Alienware / Windows 11 machine.

Run on the PC with:  .\\DOCTOR.ps1 -RunLocalTests   (or: pytest -m windows -v)
They are skipped automatically elsewhere and are listed as *pending local
validation* in TEST_RESULTS.md.
"""
import asyncio
import os
import shutil
import sys
import time

import pytest

pytestmark = [pytest.mark.windows,
              pytest.mark.skipif(sys.platform != "win32" or os.environ.get("JARVIS_LOCAL_VALIDATION") != "1",
                                 reason="Pendiente de validación local en el Alienware (DOCTOR.ps1 -RunLocalTests)")]


def test_nvml_detects_rtx_5070():
    from jarvis.tools.hardware import gpu_info
    gpus = gpu_info()
    assert gpus, "NVML no detecta GPU: instala/actualiza el driver NVIDIA"
    assert "5070" in gpus[0]["name"]
    assert gpus[0]["vram_total_mb"] > 11000
    assert gpus[0]["temperature_c"] is not None


def test_enum_windows_lists_explorer_or_apps():
    from jarvis.tools.system import list_windows
    wins = list_windows()
    assert isinstance(wins, list) and len(wins) >= 1


def test_open_and_close_notepad(runtime):
    async def go():
        o = await runtime.executor.request("open_app", {"name": "bloc de notas"})
        assert o.status == "done", o.to_dict()
        await asyncio.sleep(2)
        o2 = await runtime.executor.request("close_app", {"name": "bloc de notas"})
        assert o2.status == "pending"
        o3 = await runtime.executor.approve(o2.pending_id)
        assert o3.result.ok
    asyncio.run(go())


def test_screenshot_png(runtime):
    o = asyncio.run(runtime.executor.request("screenshot", {}))
    assert o.result.ok and os.path.getsize(o.result.data["path"]) > 10_000


def test_dpapi_secret_roundtrip(jarvis_home):
    from jarvis.security.secrets import SecretStore
    st = SecretStore()
    st.set("win_test", "valor")
    raw = (st.dir / "win_test.secret").read_bytes()
    assert raw.startswith(b"DPAPI1") and b"valor" not in raw
    assert st.get("win_test") == "valor"


@pytest.mark.skipif(not shutil.which("ollama"), reason="Ollama no instalado")
def test_ollama_real_chat():
    from jarvis.config import LLMSettings
    from jarvis.llm.ollama import OllamaProvider
    p = OllamaProvider(LLMSettings())
    assert asyncio.run(p.available())
    t0 = time.time()
    r = asyncio.run(p.chat([{"role": "user", "content": "Responde solo: OK"}]))
    assert "OK" in r.content.upper() and time.time() - t0 < 60


def test_faster_whisper_gpu():
    pytest.importorskip("faster_whisper")
    import ctranslate2
    assert ctranslate2.get_cuda_device_count() >= 1, "Whisper en CPU: revisar CUDA/cuDNN para Blackwell"


def test_blender_detected():
    from jarvis.engineering.tools import find_blender
    if not find_blender():
        pytest.skip("Blender no instalado")
