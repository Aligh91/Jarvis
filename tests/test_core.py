"""Memory, intents, files, documents, engineering and orchestrator (MVP flows)."""
import asyncio
import datetime as dt
import json
from pathlib import Path

import pytest

from jarvis.core.intents import detect_language, route
from jarvis.memory.store import MemoryStore


# ----------------------------------------------------------------- memory
def test_memory_conversations_and_facts(jarvis_home):
    m = MemoryStore(jarvis_home / "m.db")
    cid = m.create_conversation("t")
    m.add_message(cid, "user", "hola", {"attachments": ["/x/a.pdf"]})
    m.add_message(cid, "assistant", "qué tal")
    assert [x["role"] for x in m.messages(cid)] == ["user", "assistant"]
    assert m.last_attachment(cid) == "/x/a.pdf"
    m.remember("proyecto principal", "26-03006.02")
    m.remember("proyecto principal", "26-03006.03")
    assert m.facts()[0]["value"] == "26-03006.03" and len(m.facts()) == 1
    assert m.search_facts("cuál es mi proyecto principal")


def test_memory_persists_across_instances(jarvis_home):
    m = MemoryStore(jarvis_home / "p.db")
    m.remember("color favorito", "cyan")
    m.close()
    assert MemoryStore(jarvis_home / "p.db").facts()[0]["value"] == "cyan"


def test_audit_chain_detects_tampering(jarvis_home):
    m = MemoryStore(jarvis_home / "a.db")
    for n in range(5):
        m.audit("tool", {"n": n, "password": "x"}, "allow", "ok", "user")
    assert m.verify_audit_chain() == (True, None)
    assert "hunter" not in json.dumps(m.audit_log())
    m._x("UPDATE audit SET outcome='forged' WHERE id=3")
    ok, bad = m.verify_audit_chain()
    assert not ok and bad == 3


def test_fts_search(jarvis_home):
    m = MemoryStore(jarvis_home / "f.db")
    m.index_doc("/a.txt", "a.txt", "Especificación PBO-128 para estribos", 1, 1, ".txt")
    m.index_doc("/b.txt", "b.txt", "Nada relevante aquí", 1, 1, ".txt")
    hits = m.search_docs("PBO 128")
    assert [h["path"] for h in hits] == ["/a.txt"]
    assert m.search_docs('"; DROP TABLE x; --') == []


def test_pending_expiry(jarvis_home):
    m = MemoryStore(jarvis_home / "e.db")
    aid = m.add_pending("t", {}, None, "user", "s", "r", ttl=-1)
    assert m.list_pending() == [] and m.get_pending(aid)["status"] == "expired"


# ---------------------------------------------------------------- intents
MVP = {
    "Jarvis, abre Blender": ("open_app", {"name": "blender"}),
    "Jarvis, busca el proyecto 26-03006.02": ("find_project", {"number": "26-03006.02"}),
    "Jarvis, resume este PDF": ("summarize_document", {}),
    "Jarvis, transcribe esta grabación": ("transcribe_audio", {}),
    "Jarvis, ¿cuál es la temperatura de mi GPU?": ("gpu_status", {}),
    "Jarvis, ¿qué aplicaciones están abiertas?": ("list_open_apps", {}),
    "Jarvis, busca documentos que mencionen PBO 128": ("search_content", {"query": "PBO 128"}),
    "Jarvis, ejecuta este render de Blender": ("blender_render", {}),
}


@pytest.mark.parametrize("text,expected", list(MVP.items()))
def test_mvp_intents(text, expected):
    it = route(text, has_attachment=True)
    assert it is not None and it.kind == "tool"
    assert (it.tool, it.args) == expected


@pytest.mark.parametrize("text,tool", [
    ("open blender", "open_app"), ("what's my GPU temperature?", "gpu_status"), ("system status", "system_status"),
    ("find documents mentioning retainage", "search_content"), ("cierra Excel", "close_app"),
    ("¿qué consume más recursos?", "top_processes"), ("haz una captura de pantalla", "screenshot"),
    ("recuérdame llamar a Juan en 20 minutos", "create_reminder"), ("analiza este contrato", "analyze_contract"),
    ("extrae las tareas de esta reunión", "extract_meeting_actions"), ("busca archivos *.dwg", "search_files"),
    ("genera el reporte del proyecto 26-03006.02", "project_report"),
    ("recuerda que mi proyecto principal es 26-03006", "remember_fact"),
])
def test_more_intents(text, tool):
    it = route(text, has_attachment=True)
    assert it and it.tool == tool, (text, it)


def test_confirmation_and_emergency_intents():
    assert route("sí", pending=True).kind == "approve"
    assert route("no", pending=True).kind == "reject"
    assert route("sí") is None or route("sí").kind != "approve"
    assert route("Jarvis, para todo").kind == "emergency"


def test_language_detection():
    assert detect_language("¿cuál es la temperatura de mi GPU?") == "es"
    assert detect_language("what is the temperature of my GPU") == "en"


def test_parse_when():
    from jarvis.tools.personal import parse_when
    now = dt.datetime(2026, 11, 28, 10, 0)
    assert parse_when("en 20 minutos", now) == (now + dt.timedelta(minutes=20)).timestamp()
    assert parse_when("in 2 hours", now) == (now + dt.timedelta(hours=2)).timestamp()
    assert parse_when("mañana a las 9", now) == dt.datetime(2026, 11, 29, 9, 0).timestamp()
    assert parse_when("a las 3 pm", now) == dt.datetime(2026, 11, 28, 15, 0).timestamp()
    assert parse_when("cuando sea", now) is None


# ------------------------------------------------------- orchestrator MVP
async def ask(rt, text, cid=None, attachments=None):
    return await rt.orchestrator.handle(text, cid, attachments)


async def test_find_project(runtime):
    r = await ask(runtime, "Jarvis, busca el proyecto 26-03006.02")
    data = r["meta"]["actions"][0]["result"]["data"]
    assert len(data["folders"]) == 1 and "Puente Rio Imaginario" in data["folders"][0]
    g = data["groups"]
    assert len(g["cad"]) == 2 and len(g["pdf"]) == 1 and len(g["excel"]) == 1
    assert "25-01111" not in json.dumps(data)


async def test_search_content_pbo128_excludes_sensitive(runtime):
    r = await ask(runtime, "Jarvis, busca documentos que mencionen PBO 128")
    res = r["meta"]["actions"][0]["result"]["data"]["results"]
    names = {Path(x["path"]).name for x in res}
    assert {"Contrato_FIC-2026-018.pdf", "minuta_2026-03-01.txt", "26-03006.02_presupuesto.xlsx", "estribos.dxf"} <= names
    assert "passwords.txt" not in names


async def test_search_files_by_name(runtime):
    r = await ask(runtime, "busca archivos *.dwg")
    res = r["meta"]["actions"][0]["result"]["data"]["results"]
    assert [Path(x["path"]).name for x in res] == ["26-03006.02_PLANTA_GENERAL.dwg"]


async def test_summarize_attached_pdf_offline(runtime, workspace):
    pdf = next(workspace.rglob("*.pdf"))
    r = await ask(runtime, "Jarvis, resume este PDF", attachments=[str(pdf)])
    res = r["meta"]["actions"][0]["result"]
    assert res["ok"] and res["data"]["engine"].startswith("extractive")
    assert Path(res["data"]["output"]).exists()
    # follow-up in the same conversation uses the last attachment
    r2 = await ask(runtime, "analiza este contrato", r["conversation_id"])
    d = r2["meta"]["actions"][0]["result"]["data"]
    risks = {x["risk"] for x in d["risks"]}
    assert "Cláusula pay-when/if-paid" in risks and "Terminación por conveniencia" in risks
    assert any("1,250,000" in a for a in d["amounts"])


async def test_meeting_extraction(runtime, workspace):
    txt = next(workspace.rglob("minuta_*.txt"))
    r = await ask(runtime, f"extrae las tareas de esta reunión {txt}")
    d = r["meta"]["actions"][0]["result"]["data"]
    tasks = " ".join(a["task"] for a in d["actions"])
    assert "revisar planos estructurales" in tasks.lower()
    assert any(a["owner"] == "Laura Perez" for a in d["actions"])
    assert len(d["decisions"]) >= 2


async def test_project_report_and_tracking(runtime):
    r = await ask(runtime, "genera el reporte del proyecto 26-03006.02")
    res = r["meta"]["actions"][0]["result"]
    assert res["ok"] and res["data"]["path"].endswith(".docx") and Path(res["data"]["path"]).exists()
    import docx
    text = "\n".join(p.text for p in docx.Document(res["data"]["path"]).paragraphs)
    assert "pay-when" in text.lower() or "Riesgo" in text


async def test_gpu_status_reports_honestly_without_gpu(runtime):
    r = await ask(runtime, "Jarvis, ¿cuál es la temperatura de mi GPU?")
    from jarvis.tools.hardware import gpu_info
    if not gpu_info():
        assert "No se detectó" in r["reply"]


async def test_open_app_unknown_in_cloud(runtime):
    r = await ask(runtime, "Jarvis, abre Blender")
    assert r["meta"]["actions"][0]["status"] in ("done", "failed")  # never pending (default allow)


async def test_confirmation_flow_via_chat(runtime, workspace):
    r = await ask(runtime, f"organiza la carpeta", None)  # goes to agent -> offline message
    assert r["meta"].get("llm") is False
    o = await runtime.executor.request("delete_file", {"path": str(workspace / "inspeccion.txt")}, origin="user",
                                       conversation_id=r["conversation_id"])
    assert o.status == "pending" and (workspace / "inspeccion.txt").exists()
    r2 = await ask(runtime, "sí", r["conversation_id"])
    assert "cuarentena" in r2["reply"] and not (workspace / "inspeccion.txt").exists()


async def test_reject_flow(runtime, workspace):
    cid = runtime.memory.create_conversation()
    o = await runtime.executor.request("close_app", {"name": "blender"}, conversation_id=cid)
    assert o.status == "pending"
    r = await ask(runtime, "no", cid)
    assert r["reply"] == "Cancelado." and runtime.memory.list_pending(cid) == []


async def test_emergency_stop_blocks_actions(runtime, workspace):
    r = await ask(runtime, "para todo")
    assert runtime.lockdown and r["meta"]["emergency"]["lockdown"]
    o = await runtime.executor.request("create_reminder", {"text": "x", "when": "en 5 minutos"})
    assert o.status == "denied"
    o2 = await runtime.executor.request("system_status", {})
    assert o2.status == "done"  # safe read-only tools still work
    runtime.emergency_reset()
    o3 = await runtime.executor.request("create_reminder", {"text": "x", "when": "en 5 minutos"})
    assert o3.status == "done"


async def test_emergency_kills_running_process(runtime):
    import sys
    from jarvis.core.procs import run_process
    task = asyncio.create_task(run_process([sys.executable, "-c", "import time; time.sleep(30)"], timeout=60,
                                           tracker=runtime.procs))
    for _ in range(50):
        await asyncio.sleep(0.05)
        if runtime.procs.running():
            break
    info = runtime.emergency_stop("test")
    res = await asyncio.wait_for(task, 10)
    assert info["processes_killed"] == 1 and res.killed


async def test_disabled_tool(runtime):
    s = runtime.settings.model_copy(deep=True)
    s.security.disabled_tools = ["system_status"]
    runtime.apply_settings(s, persist=False)
    r = await ask(runtime, "estado del sistema")
    assert "deshabilitada" in r["reply"]


async def test_unknown_tool_and_bad_args(runtime):
    assert (await runtime.executor.request("nope", {})).status == "failed"
    o = await runtime.executor.request("find_project", {})
    assert o.status == "failed" and "Faltan" in o.reason


async def test_reminder_fires_notification(runtime):
    q = runtime.events.subscribe()
    runtime.memory.add_reminder("revisar fianza", 0)
    await runtime.start()
    try:
        evt = None
        for _ in range(40):
            evt = await asyncio.wait_for(q.get(), 2)
            if evt["type"] == "notification":
                break
        assert evt["type"] == "notification" and evt["body"] == "revisar fianza"
    finally:
        await runtime.stop()


async def test_skill_runs_steps(runtime):
    r = await ask(runtime, "prepara proyecto 26-03006.02")
    assert r["meta"]["skill"] == "project_kickoff"
    assert [a["tool"] for a in r["meta"]["actions"]] == ["find_project", "project_report", "create_tracking_list"]
    assert all(a["status"] == "done" for a in r["meta"]["actions"])


async def test_memory_tool_refuses_passwords(runtime):
    r = await ask(runtime, "recuerda que mi contraseña del banco es 1234")
    assert "no guardo contraseñas" in r["reply"]


async def test_read_document_blocks_outside(runtime, tmp_path):
    f = tmp_path / "fuera.txt"
    f.write_text("secreto")
    o = await runtime.executor.request("read_document", {"path": str(f)})
    assert o.result and not o.result.ok and "fuera de los directorios" in o.result.message


async def test_organize_dry_run_and_execute(runtime, workspace):
    folder = workspace / "Proyectos" / "26-03006.02 Puente Rio Imaginario"
    o = await runtime.executor.request("organize_folder", {"path": str(folder), "dry_run": True})
    assert o.status == "pending"  # WRITE always asks
    o2 = await runtime.executor.approve(o.pending_id)
    assert o2.status == "done" and o2.result.data["moves"]
    assert (folder / "26-03006.02_presupuesto.xlsx").exists()  # dry run didn't move


async def test_scripts_allowlist(runtime, settings):
    import sys
    from jarvis.tools.personal import approve_script
    sdir = Path(settings.security.scripts_dir)
    (sdir / "hola.py").write_text("print('hola desde script autorizado')")
    o = await runtime.executor.request("run_script", {"name": "hola.py"})
    assert o.status == "pending"
    o2 = await runtime.executor.approve(o.pending_id)
    await runtime.tasks.wait(o2.task_id, 10)
    t = runtime.memory.tasks()[0]
    assert "no está aprobado" in t["result"]
    approve_script(sdir, "hola.py", "demo")
    o3 = await runtime.executor.approve((await runtime.executor.request("run_script", {"name": "hola.py"})).pending_id)
    await runtime.tasks.wait(o3.task_id, 20)
    assert "hola desde script autorizado" in runtime.memory.tasks()[0]["result"]
    (sdir / "hola.py").write_text("print('modificado')")
    o4 = await runtime.executor.approve((await runtime.executor.request("run_script", {"name": "hola.py"})).pending_id)
    await runtime.tasks.wait(o4.task_id, 10)
    assert "modificado (hash distinto)" in runtime.memory.tasks()[0]["result"] or "no está aprobado" in runtime.memory.tasks()[0]["result"]
    assert sys.executable
