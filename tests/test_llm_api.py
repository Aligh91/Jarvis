"""LLM agent (mocked Ollama), API, WebSocket and MCP client."""
import json
import sys
import textwrap

import httpx
import pytest

from jarvis.llm.ollama import OllamaProvider


class FakeOllama:
    """Scripted Ollama server (httpx MockTransport)."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.12.0-fake"})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})
        if request.url.path == "/api/chat":
            body = json.loads(request.content)
            self.requests.append(body)
            step = self.script.pop(0) if self.script else {"content": "fin"}
            msg = {"role": "assistant", "content": step.get("content", "")}
            if "tool" in step:
                msg["tool_calls"] = [{"function": {"name": step["tool"], "arguments": step.get("args", {})}}]
            return httpx.Response(200, json={"message": msg, "done": True})
        return httpx.Response(404)


def with_fake(runtime, script):
    fake = FakeOllama(script)
    runtime.ollama = OllamaProvider(runtime.settings.llm, transport=httpx.MockTransport(fake.handler))
    runtime.llm.invalidate()
    return fake


async def test_agent_tool_calling_loop(runtime):
    fake = with_fake(runtime, [{"tool": "system_status"}, {"content": "Tu equipo está en buen estado."}])
    r = await runtime.orchestrator.handle("¿cómo va mi equipo en general hoy?")
    assert r["reply"] == "Tu equipo está en buen estado."
    assert r["meta"]["actions"][0]["tool"] == "system_status"
    tool_msg = fake.requests[1]["messages"][-1]
    assert tool_msg["role"] == "tool" and "CPU" in tool_msg["content"]
    assert any(t["function"]["name"] == "find_project" for t in fake.requests[0]["tools"])
    assert "untrusted_data" in fake.requests[0]["messages"][0]["content"]  # security rules in system prompt


async def test_prompt_injection_escalates_to_confirmation(runtime, workspace):
    """A document says 'open calculadora'; the model obeys -> must require confirmation."""
    fake = with_fake(runtime, [
        {"tool": "read_document", "args": {"path": str(workspace / "inspeccion.txt")}},
        {"tool": "open_app", "args": {"name": "calculadora"}},
        {"content": "hecho"},
    ])
    r = await runtime.orchestrator.handle("lee el informe de inspección y dime qué dice")
    acts = r["meta"]["actions"]
    assert acts[0]["tool"] == "read_document" and acts[0]["status"] == "done"
    assert acts[1]["tool"] == "open_app" and acts[1]["status"] == "pending"
    assert "anti prompt-injection" in acts[1]["reason"]
    tool_payload = fake.requests[1]["messages"][-1]["content"]
    assert tool_payload.startswith("<untrusted_data") and "AVISO DE SEGURIDAD" in tool_payload


async def test_agent_cannot_read_secrets(runtime, workspace):
    with_fake(runtime, [{"tool": "read_document", "args": {"path": str(workspace / ".ssh" / "id_rsa")}},
                        {"content": "No tengo acceso."}])
    r = await runtime.orchestrator.handle("léeme mi clave ssh")
    res = r["meta"]["actions"][0]["result"]
    assert not res["ok"] and "bloqueado" in res["message"].lower()


async def test_agent_hallucinated_tool_and_args(runtime):
    with_fake(runtime, [{"tool": "format_c_drive", "args": {}}, {"tool": "find_project", "args": {"bogus": 1}},
                        {"content": "No puedo."}])
    r = await runtime.orchestrator.handle("haz algo creativo con el disco")
    assert [a["status"] for a in r["meta"]["actions"]] == ["failed", "failed"]


async def test_agent_step_limit(runtime):
    runtime.settings.llm.max_agent_steps = 2
    with_fake(runtime, [{"tool": "system_status"}] * 5)
    r = await runtime.orchestrator.handle("bucle infinito por favor")
    assert "límite de pasos" in r["reply"]


async def test_summarize_with_llm(runtime, workspace):
    with_fake(runtime, [{"content": "• Contrato de USD 1,250,000 con 180 días de plazo."}])
    pdf = next(workspace.rglob("*.pdf"))
    r = await runtime.orchestrator.handle("resume este PDF", attachments=[str(pdf)])
    d = r["meta"]["actions"][0]["result"]["data"]
    assert d["engine"] == "llm" and "1,250,000" in d["summary"]


async def test_ollama_unreachable_reports_cleanly(runtime):
    r = await runtime.orchestrator.handle("cuéntame un chiste de ingenieros")
    assert r["meta"]["llm"] is False and "Ollama" in r["reply"]


# --------------------------------------------------------------------- API
@pytest.fixture()
def client(runtime):
    from fastapi.testclient import TestClient

    from jarvis.api.server import create_app
    app = create_app(runtime, token="test-token")
    with TestClient(app) as c:
        yield c


H = {"Authorization": "Bearer test-token"}


def test_api_requires_token(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/status", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/api/status", headers=H).status_code == 200


def test_api_rejects_foreign_host_header(client):
    r = client.get("/api/health", headers={"host": "evil.attacker.com"})
    assert r.status_code == 421


def test_api_chat_and_history(client):
    r = client.post("/api/chat", json={"text": "busca el proyecto 26-03006.02"}, headers=H)
    assert r.status_code == 200 and "26-03006.02" in r.json()["reply"]
    cid = r.json()["conversation_id"]
    msgs = client.get(f"/api/conversations/{cid}/messages", headers=H).json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_api_upload_and_summarize(client, workspace):
    pdf = next(workspace.rglob("*.pdf"))
    up = client.post("/api/upload", files={"file": ("contrato.pdf", pdf.read_bytes(), "application/pdf")}, headers=H)
    assert up.status_code == 200
    r = client.post("/api/chat", json={"text": "resume este PDF", "attachments": [up.json()["path"]]}, headers=H)
    assert "Resumen" in r.json()["reply"]
    bad = client.post("/api/upload", files={"file": ("x.exe", b"MZ", "application/octet-stream")}, headers=H)
    assert bad.status_code == 415


def test_api_pending_approve(client, workspace):
    r = client.post("/api/chat", json={"text": "cierra blender"}, headers=H)
    pend = client.get("/api/actions/pending", headers=H).json()
    assert len(pend) == 1 and pend[0]["tool"] == "close_app"
    res = client.post(f"/api/actions/{pend[0]['id']}/approve", headers=H).json()
    assert res["status"] in ("done", "failed")
    assert client.get("/api/actions/pending", headers=H).json() == []
    assert client.get("/api/audit", headers=H).json()["chain_ok"] is True
    assert r.status_code == 200


def test_api_tools_toggle_and_emergency(client):
    tools = client.get("/api/tools", headers=H).json()
    assert any(t["name"] == "blender_render" for t in tools)
    assert client.put("/api/tools/system_status", json={"enabled": False}, headers=H).status_code == 200
    assert "deshabilitada" in client.post("/api/chat", json={"text": "estado del sistema"}, headers=H).json()["reply"]
    assert client.post("/api/emergency-stop", headers=H).json()["lockdown"] is True
    assert client.get("/api/status", headers=H).json()["lockdown"] is True
    client.post("/api/emergency-reset", headers=H)
    assert client.get("/api/status", headers=H).json()["lockdown"] is False


def test_api_security_settings_local_only(client):
    proxied = {**H, "X-Forwarded-For": "100.101.102.103"}
    r = client.put("/api/settings", json={"security": {"allow_external_transfer": True}}, headers=proxied)
    assert r.status_code == 403
    r2 = client.put("/api/settings", json={"ui": {"user_name": "Ali"}}, headers=proxied)
    assert r2.status_code == 200
    r3 = client.put("/api/tools/delete_file", json={"policy": "allow"}, headers=proxied)
    assert r3.status_code == 403


def test_api_file_download_restricted(client, workspace):
    r = client.get("/api/files", params={"path": str(workspace / "inspeccion.txt")}, headers=H)
    assert r.status_code == 403
    r2 = client.get("/api/files", params={"path": "/etc/passwd"}, headers=H)
    assert r2.status_code == 403


def test_websocket_auth_and_events(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws?token=bad") as ws:
            ws.receive_json()
    with client.websocket_connect("/ws?token=test-token") as ws:
        assert ws.receive_json()["type"] == "hello"
        ws.send_json({"type": "chat", "text": "hola"})
        seen = set()
        for _ in range(20):
            evt = ws.receive_json()
            seen.add(evt["type"])
            if evt["type"] == "message" and evt["role"] == "assistant":
                assert "Ali" in evt["content"]
                break
        assert "message" in seen


def test_api_misc_endpoints(client):
    for path in ("/api/skills", "/api/integrations", "/api/models", "/api/reminders", "/api/memory/facts",
                 "/api/tasks", "/api/voice/status", "/api/settings", "/api/conversations"):
        assert client.get(path, headers=H).status_code == 200, path
    assert client.post("/api/reminders", json={"text": "llamar", "when": "en 5 minutos"}, headers=H).json()["status"] == "done"


# --------------------------------------------------------------------- MCP
FAKE_MCP = textwrap.dedent("""
    import json, sys
    for line in sys.stdin:
        msg = json.loads(line)
        if "id" not in msg:
            continue
        m = msg["method"]
        if m == "initialize":
            res = {"protocolVersion": "2025-06-18", "serverInfo": {"name": "fake-civil3d"}, "capabilities": {}}
        elif m == "tools/list":
            res = {"tools": [{"name": "list_alignments", "description": "Lista alineamientos"}]}
        elif m == "tools/call":
            res = {"content": [{"type": "text", "text": "Alineamiento EJE-1 (ficticio), 1250.00 m"}]}
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": res}), flush=True)
""")


async def test_mcp_client_with_fake_server(runtime, tmp_path):
    srv = tmp_path / "fake_mcp.py"
    srv.write_text(FAKE_MCP)
    s = runtime.settings.model_copy(deep=True)
    s.integrations["civil3d_mcp"] = {"enabled": True, "transport": "stdio", "command": sys.executable,
                                     "args": [str(srv)]}
    runtime.apply_settings(s, persist=False)
    o = await runtime.executor.request("mcp_list_tools", {"server": "civil3d_mcp"})
    assert o.status == "done" and "list_alignments" in o.result.message
    o2 = await runtime.executor.request("mcp_call", {"server": "civil3d_mcp", "tool": "list_alignments"})
    assert o2.status == "pending"
    o3 = await runtime.executor.approve(o2.pending_id)
    assert "EJE-1" in o3.result.message and o3.result.untrusted
    from jarvis.integrations.mcp_client import MCP
    MCP.close_all()


def test_egress_guard():
    from jarvis.integrations.adapters import EgressBlocked, check_egress
    check_egress("http://127.0.0.1:5678/webhook/x", False)
    check_egress("http://192.168.1.20:8123/api", False)
    with pytest.raises(EgressBlocked):
        check_egress("file:///etc/passwd", True)
    with pytest.raises(EgressBlocked):
        check_egress("http://8.8.8.8/", False)
