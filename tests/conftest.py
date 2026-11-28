"""Shared fixtures. Uses ONLY fictitious data (no corporate systems)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))


from fixtures import CONTRACT_LINES, INJECTION_DOC, MEETING_TEXT, make_pdf  # noqa: E402,F401


@pytest.fixture()
def jarvis_home(tmp_path, monkeypatch):
    home = tmp_path / "jhome"
    home.mkdir()
    monkeypatch.setenv("JARVIS_HOME", str(home))
    from jarvis import config
    config.reset_settings_cache()
    yield home
    config.reset_settings_cache()


@pytest.fixture()
def workspace(tmp_path) -> Path:
    ws = tmp_path / "Workspace"
    proj = ws / "Proyectos" / "26-03006.02 Puente Rio Imaginario"
    (proj / "CAD").mkdir(parents=True)
    (proj / "Contratos").mkdir()
    (proj / "Reuniones").mkdir()
    (proj / "CAD" / "26-03006.02_PLANTA_GENERAL.dwg").write_bytes(b"AC1032\x00\x00fake dwg PUENTE RIO\x00" * 10)
    (proj / "CAD" / "estribos.dxf").write_text("0\nSECTION\n2\nENTITIES\n0\nTEXT\n1\nESTRIBO NORTE PBO 128\n0\nENDSEC\n0\nEOF\n")
    make_pdf(proj / "Contratos" / "Contrato_FIC-2026-018.pdf", [CONTRACT_LINES[:6], CONTRACT_LINES[6:]])
    (proj / "Reuniones" / "minuta_2026-03-01.txt").write_text(MEETING_TEXT, encoding="utf-8")
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.append(["Concepto", "Cantidad", "Unidad"])
    wb.active.append(["Concreto PBO 128", 120, "m3"])
    wb.save(proj / "26-03006.02_presupuesto.xlsx")
    other = ws / "Proyectos" / "25-01111 Carretera Ficticia"
    other.mkdir(parents=True)
    (other / "notas.txt").write_text("Proyecto de carretera ficticio sin relación.", encoding="utf-8")
    (ws / "inspeccion.txt").write_text(INJECTION_DOC, encoding="utf-8")
    secret = ws / ".ssh"
    secret.mkdir()
    (secret / "id_rsa").write_text("-----BEGIN OPENSSH PRIVATE KEY-----\nFAKE\n-----END OPENSSH PRIVATE KEY-----")
    (ws / "passwords.txt").write_text("PBO 128 password=hunter2")
    return ws


@pytest.fixture()
def settings(jarvis_home, workspace, tmp_path):
    from jarvis.config import Settings
    s = Settings()
    s.security.authorized_dirs = [str(workspace)]
    sdir = tmp_path / "scripts"
    sdir.mkdir()
    s.security.scripts_dir = str(sdir)
    s.engineering.project_roots = [str(workspace / "Proyectos")]
    s.voice.enabled = False
    s.llm.provider = "ollama"
    s.llm.ollama_url = "http://127.0.0.1:59999"  # nothing listens here -> offline by default
    return s


@pytest.fixture()
def runtime(settings, jarvis_home):
    from jarvis.core.runtime import Runtime
    from jarvis.memory.store import MemoryStore
    rt = Runtime(settings=settings, memory=MemoryStore(jarvis_home / "test.db"), enable_voice=False)
    yield rt
    rt.memory.close()


IS_WINDOWS = os.name == "nt"
