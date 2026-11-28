"""Create a fictitious demo workspace + config for UI tests / demos (no real data).

Usage: JARVIS_HOME=/tmp/jdemo python scripts/dev/demo_seed.py /tmp/jdemo/Workspace
Prints the API token.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

from fixtures import CONTRACT_LINES, MEETING_TEXT, make_pdf  # noqa: E402

from jarvis.config import load_settings, save_settings  # noqa: E402
from jarvis.security.auth import get_or_create_token  # noqa: E402

ws = Path(sys.argv[1])
proj = ws / "Proyectos" / "26-03006.02 Puente Rio Imaginario"
for d in ("CAD", "Contratos", "Reuniones"):
    (proj / d).mkdir(parents=True, exist_ok=True)
(proj / "CAD" / "26-03006.02_PLANTA_GENERAL.dwg").write_bytes(b"AC1032 fake")
make_pdf(proj / "Contratos" / "Contrato_FIC-2026-018.pdf", [CONTRACT_LINES[:6], CONTRACT_LINES[6:]])
(proj / "Reuniones" / "minuta_2026-03-01.txt").write_text(MEETING_TEXT, encoding="utf-8")
s = load_settings()
s.security.authorized_dirs = [str(ws)]
s.engineering.project_roots = [str(ws / "Proyectos")]
s.voice.enabled = False
s.llm.ollama_url = "http://127.0.0.1:59999"
save_settings(s)
print(get_or_create_token())
