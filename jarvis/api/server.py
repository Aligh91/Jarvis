"""HTTP + WebSocket API (FastAPI). Serves the desktop/mobile web UI too."""
from __future__ import annotations

import asyncio
import io
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from jarvis import __version__
from jarvis.config import Settings, deep_merge, outputs_dir, uploads_dir
from jarvis.core.runtime import Runtime
from jarvis.llm.models import catalog_dicts, recommended
from jarvis.security.auth import Authenticator, get_or_create_token, rotate_token
from jarvis.security.permissions import VALID_POLICIES

log = logging.getLogger("jarvis.api")
WEB_DIST = Path(__file__).resolve().parent.parent / "web_dist"
MAX_UPLOAD = 200 * 2**20
ALLOWED_UPLOAD_EXT = {".pdf", ".docx", ".xlsx", ".xlsm", ".csv", ".txt", ".md", ".dwg", ".dxf", ".blend", ".png",
                      ".jpg", ".jpeg", ".webp", ".bmp", ".wav", ".mp3", ".m4a", ".ogg", ".webm", ".mp4", ".flac",
                      ".srt", ".vtt", ".json", ".scr"}
# Settings that can only be changed from the local machine (not from the phone).
LOCAL_ONLY_SETTINGS = {"security"}


class ChatIn(BaseModel):
    text: str
    conversation_id: str | None = None
    attachments: list[str] = []
    source: str = "text"


class ToolPolicyIn(BaseModel):
    enabled: bool | None = None
    policy: str | None = None


class ReminderIn(BaseModel):
    text: str
    when: str


def create_app(runtime: Runtime | None = None, token: str | None = None) -> FastAPI:
    holder: dict[str, Any] = {"rt": runtime}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if holder["rt"] is None:
            holder["rt"] = Runtime()
        await holder["rt"].start()
        yield
        await holder["rt"].stop()

    app = FastAPI(title="JARVIS API", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    tok = token or get_or_create_token()
    rt0 = runtime
    auth = Authenticator(tok, (rt0.settings.security.allowed_hosts if rt0 else []),
                         (rt0.settings.security.auth_max_failures if rt0 else 10))
    app.state.auth = auth
    app.state.holder = holder
    app.state.token = tok

    from jarvis.security.paths import AccessDenied

    @app.exception_handler(AccessDenied)
    async def _denied(request: Request, exc: AccessDenied):
        return JSONResponse({"detail": str(exc)}, status_code=403)

    @app.exception_handler(FileNotFoundError)
    async def _nf(request: Request, exc: FileNotFoundError):
        return JSONResponse({"detail": f"No encontrado: {exc}"}, status_code=404)

    def rt() -> Runtime:
        r = holder["rt"]
        if r is None:
            raise HTTPException(503, "Runtime no iniciado")
        return r

    def is_local(request: Request) -> bool:
        """True only for requests made on this PC (not proxied by Tailscale Serve / reverse proxies)."""
        client = request.client.host if request.client else ""
        host = (request.headers.get("host") or "").split(":")[0].lower()
        proxied = any(h in request.headers for h in ("x-forwarded-for", "forwarded", "tailscale-user-login",
                                                     "x-forwarded-host"))
        return client in ("127.0.0.1", "::1", "testclient") and host in ("127.0.0.1", "localhost", "testserver") \
            and not proxied

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        if not auth.host_ok(request.headers.get("host")):
            return JSONResponse({"detail": "Host no permitido"}, status_code=421)
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
            "connect-src 'self' ws: wss:; script-src 'self'; frame-ancestors 'none'")
        return resp

    def require_auth(request: Request) -> None:
        h = request.headers.get("authorization", "")
        t = h[7:] if h.lower().startswith("bearer ") else request.headers.get("x-jarvis-token")
        client = request.client.host if request.client else "?"
        if not auth.verify(t, client):
            raise HTTPException(401, "Token inválido o ausente")

    A = Depends(require_auth)

    # ------------------------------------------------------------- public
    @app.get("/api/health")
    async def health():
        return {"status": "ok", "version": __version__, "time": time.time()}

    @app.post("/api/auth/check", dependencies=[A])
    async def auth_check():
        return {"ok": True}

    # ------------------------------------------------------------- status
    @app.get("/api/status", dependencies=[A])
    async def status():
        r = rt()
        from jarvis.tools.hardware import snapshot
        snap = await asyncio.to_thread(snapshot)
        return {"version": __version__, "uptime_s": round(time.time() - r.started_at), "lockdown": r.lockdown,
                "llm": {"provider": r.settings.llm.provider, "ollama": await r.ollama.available(),
                        "ollama_version": await r.ollama.version(), "chat_model": r.settings.llm.chat_model,
                        "vision_model": r.settings.llm.vision_model,
                        "external_enabled": r.settings.llm.external_enabled},
                "voice": r.voice.capabilities() if r.voice else None, "hardware": snap,
                "tasks_active": r.tasks.active(), "pending": len(r.memory.list_pending()),
                "security": {"authorized_dirs": r.guard.roots(), "remote_enabled": r.settings.security.remote_enabled,
                             "external_transfer": r.settings.security.allow_external_transfer,
                             "audit_chain_ok": r.memory.verify_audit_chain()[0],
                             "disabled_tools": sorted(r.policy.disabled)},
                "docs_indexed": r.memory.doc_count()}

    # --------------------------------------------------------------- chat
    @app.post("/api/chat", dependencies=[A])
    async def chat(body: ChatIn):
        if not body.text.strip():
            raise HTTPException(400, "Texto vacío")
        return await rt().orchestrator.handle(body.text, body.conversation_id, body.attachments, body.source)

    @app.get("/api/conversations", dependencies=[A])
    async def conversations():
        return rt().memory.conversations()

    @app.get("/api/conversations/{cid}/messages", dependencies=[A])
    async def messages(cid: str):
        return rt().memory.messages(cid)

    @app.delete("/api/conversations/{cid}", dependencies=[A])
    async def delete_conv(cid: str):
        rt().memory.delete_conversation(cid)
        return {"ok": True}

    @app.post("/api/upload", dependencies=[A])
    async def upload(file: UploadFile = File(...)):
        name = Path(file.filename or "archivo").name
        ext = Path(name).suffix.lower()
        if ext not in ALLOWED_UPLOAD_EXT:
            raise HTTPException(415, f"Tipo de archivo no permitido: {ext}")
        safe = re.sub(r"[^\w.\- ]", "_", name)[:120]
        dest_dir = uploads_dir() / time.strftime("%Y%m%d")
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"{uuid.uuid4().hex[:6]}_{safe}"
        size = 0
        with dest.open("wb") as f:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    f.close()
                    dest.unlink(missing_ok=True)
                    raise HTTPException(413, "Archivo demasiado grande")
                f.write(chunk)
        return {"path": str(dest), "name": name, "size": size}

    @app.get("/api/files", dependencies=[A])
    async def get_file(path: str):
        r = rt()
        p = r.guard.check(path, must_exist=True)
        if not (outputs_dir().resolve() in p.parents or uploads_dir().resolve() in p.parents):
            raise HTTPException(403, "Solo se pueden descargar resultados y adjuntos de JARVIS")
        return FileResponse(p, filename=p.name)

    # -------------------------------------------------------------- tasks
    @app.get("/api/tasks", dependencies=[A])
    async def tasks():
        return rt().memory.tasks()

    @app.post("/api/tasks/{tid}/cancel", dependencies=[A])
    async def cancel_task(tid: str):
        return {"ok": rt().tasks.cancel(tid)}

    # ------------------------------------------------------------ actions
    @app.get("/api/actions/pending", dependencies=[A])
    async def pending():
        return rt().memory.list_pending()

    @app.post("/api/actions/{aid}/approve", dependencies=[A])
    async def approve(aid: str):
        r = rt()
        p = r.memory.get_pending(aid)
        cid = p["conversation_id"] if p else None
        cb = r.orchestrator._task_done_cb(cid, r.settings.ui.language, False) if cid else None
        o = await r.executor.approve(aid, on_done=cb)
        if cid:
            r.orchestrator._post(cid, r.orchestrator._outcome_text(o, r.settings.ui.language), {"actions": [o.to_dict()]})
        return o.to_dict()

    @app.post("/api/actions/{aid}/reject", dependencies=[A])
    async def reject(aid: str):
        return {"ok": rt().executor.reject(aid)}

    @app.get("/api/audit", dependencies=[A])
    async def audit(limit: int = 200):
        r = rt()
        ok, bad = r.memory.verify_audit_chain()
        return {"chain_ok": ok, "first_bad_id": bad, "entries": r.memory.audit_log(min(limit, 1000))}

    # -------------------------------------------------------------- tools
    @app.get("/api/tools", dependencies=[A])
    async def tools():
        return rt().executor.tool_catalog()

    @app.put("/api/tools/{name}", dependencies=[A])
    async def set_tool(name: str, body: ToolPolicyIn, request: Request):
        r = rt()
        if not r.registry.get(name):
            raise HTTPException(404, "Herramienta desconocida")
        if not is_local(request) and (body.enabled is True or body.policy == "allow"):
            raise HTTPException(403, "Relajar permisos solo es posible desde el equipo local")
        s = r.settings.model_copy(deep=True)
        if body.enabled is not None:
            dis = set(s.security.disabled_tools)
            (dis.discard if body.enabled else dis.add)(name)
            s.security.disabled_tools = sorted(dis)
        if body.policy is not None:
            if body.policy not in VALID_POLICIES:
                raise HTTPException(400, "Política inválida")
            s.security.tool_policies[name] = body.policy
        r.apply_settings(s)
        r.memory.audit("SET_TOOL_POLICY", {"tool": name, **body.model_dump()}, "config", "ok", "user")
        return {"ok": True}

    # ----------------------------------------------------------- settings
    @app.get("/api/settings", dependencies=[A])
    async def get_settings():
        return rt().settings.model_dump()

    @app.put("/api/settings", dependencies=[A])
    async def put_settings(patch: dict, request: Request):
        r = rt()
        if not is_local(request) and LOCAL_ONLY_SETTINGS & set(patch):
            raise HTTPException(403, "La configuración de seguridad solo puede cambiarse desde el equipo local")
        try:
            new = Settings.model_validate(deep_merge(r.settings.model_dump(), patch))
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, f"Configuración inválida: {e}") from e
        r.apply_settings(new)
        auth.allowed_hosts |= {h.lower() for h in new.security.allowed_hosts}
        r.memory.audit("SET_SETTINGS", {"keys": list(patch)}, "config", "ok", "user")
        return new.model_dump()

    @app.post("/api/auth/rotate", dependencies=[A])
    async def rotate(request: Request):
        if not is_local(request):
            raise HTTPException(403, "Solo desde el equipo local")
        new = rotate_token()
        auth.update_token(new)
        app.state.token = new
        return {"token": new}

    @app.get("/api/auth/pairing", dependencies=[A])
    async def pairing(request: Request):
        if not is_local(request):
            raise HTTPException(403, "Solo desde el equipo local")
        r = rt()
        hosts = r.settings.security.allowed_hosts
        return {"token": app.state.token, "hosts": hosts,
                "url": f"https://{hosts[0]}/#token=" if hosts else None}

    # ------------------------------------------------------------- skills
    @app.get("/api/skills", dependencies=[A])
    async def skills():
        r = rt()
        return {"skills": r.skills.list(), "errors": r.skills.errors}

    @app.put("/api/skills/{name}", dependencies=[A])
    async def toggle_skill(name: str, body: ToolPolicyIn):
        r = rt()
        s = r.settings.model_copy(deep=True)
        meta = s.integrations.setdefault("_skills", {"disabled": []})
        dis = set(meta.get("disabled", []))
        (dis.discard if body.enabled else dis.add)(name)
        meta["disabled"] = sorted(dis)
        r.skills.disabled = dis
        r.apply_settings(s)
        return {"ok": True}

    @app.post("/api/skills/reload", dependencies=[A])
    async def reload_skills():
        rt().skills.reload()
        return {"ok": True}

    # ------------------------------------------------------- integrations
    @app.get("/api/integrations", dependencies=[A])
    async def integrations():
        from jarvis.integrations.adapters import ADAPTERS
        r = rt()
        return await asyncio.gather(*(a.status(r.settings) for a in ADAPTERS.values()))

    @app.get("/api/models", dependencies=[A])
    async def models():
        r = rt()
        return {"installed": await r.ollama.list_models(), "running": await r.ollama.running_models(),
                "catalog": catalog_dicts(), "recommended": [m.name for m in recommended()]}

    # --------------------------------------------------------- reminders
    @app.get("/api/reminders", dependencies=[A])
    async def reminders():
        return rt().memory.reminders()

    @app.post("/api/reminders", dependencies=[A])
    async def add_reminder(body: ReminderIn):
        o = await rt().executor.request("create_reminder", body.model_dump(), origin="user")
        return o.to_dict()

    @app.delete("/api/reminders/{rid}", dependencies=[A])
    async def del_reminder(rid: int):
        rt().memory.delete_reminder(rid)
        return {"ok": True}

    # ------------------------------------------------------------- memory
    @app.get("/api/memory/facts", dependencies=[A])
    async def facts():
        return rt().memory.facts(500)

    @app.delete("/api/memory/facts/{fid}", dependencies=[A])
    async def forget(fid: int):
        rt().memory.forget(fid)
        return {"ok": True}

    # --------------------------------------------------------------- index
    @app.post("/api/index/rebuild", dependencies=[A])
    async def rebuild_index():
        return (await rt().executor.request("index_documents", {}, origin="user")).to_dict()

    # --------------------------------------------------------------- voice
    @app.get("/api/voice/status", dependencies=[A])
    async def voice_status():
        return rt().voice.capabilities()

    @app.post("/api/voice/{action}", dependencies=[A])
    async def voice_action(action: str):
        v = rt().voice
        if action == "start":
            return {"ok": await asyncio.to_thread(v.start), "error": v.last_error}
        if action == "stop":
            v.stop()
        elif action == "listen":
            v.listen_now()
        elif action == "ptt-down":
            v.push_to_talk(True)
        elif action == "ptt-up":
            v.push_to_talk(False)
        elif action == "stop-speaking":
            v.stop_speaking()
        else:
            raise HTTPException(404, "Acción de voz desconocida")
        return {"ok": True, "state": v.state}

    @app.post("/api/voice/transcribe", dependencies=[A])
    async def transcribe_upload(file: UploadFile = File(...), conversation_id: str | None = None,
                                execute: bool = True):
        """Browser/iPhone microphone: upload a recording, transcribe locally, optionally execute."""
        r = rt()
        ok, why = r.voice.stt.available()
        if not ok:
            raise HTTPException(503, f"STT no disponible: {why}")
        data = await file.read()
        if len(data) > 50 * 2**20:
            raise HTTPException(413, "Audio demasiado grande")
        ext = Path(file.filename or "a.webm").suffix or ".webm"
        tmp = uploads_dir() / f"voice_{uuid.uuid4().hex[:8]}{ext}"
        tmp.write_bytes(data)
        try:
            res = await asyncio.to_thread(r.voice.stt.transcribe_file, str(tmp), None)
        finally:
            tmp.unlink(missing_ok=True)
        from jarvis.voice.service import strip_wake_phrase
        _, text = strip_wake_phrase(res["text"], r.settings.voice.wake_phrases)
        out: dict[str, Any] = {"text": text, "language": res["language"]}
        if execute and text:
            out["result"] = await r.orchestrator.handle(text, conversation_id, source="mobile-voice")
        return out

    @app.post("/api/tts", dependencies=[A])
    async def tts(body: dict):
        r = rt()
        text = str(body.get("text", ""))[:2000]
        ok, why = r.voice.tts.available()
        if not ok:
            raise HTTPException(503, why)
        wav = await asyncio.to_thread(r.voice.tts.synthesize, text, body.get("lang", r.settings.ui.language))
        return Response(wav, media_type="audio/wav")

    # ----------------------------------------------------------- emergency
    @app.post("/api/emergency-stop", dependencies=[A])
    async def emergency():
        return rt().emergency_stop("botón de emergencia")

    @app.post("/api/emergency-reset", dependencies=[A])
    async def emergency_reset(request: Request):
        rt().emergency_reset()
        return {"ok": True, "lockdown": False}

    # ----------------------------------------------------------- websocket
    @app.websocket("/ws")
    async def ws(websocket: WebSocket):
        token_q = websocket.query_params.get("token")
        client = websocket.client.host if websocket.client else "?"
        if not auth.host_ok(websocket.headers.get("host")) or not auth.verify(token_q, client):
            await websocket.close(code=4401)
            return
        origin = websocket.headers.get("origin")
        if origin:
            from urllib.parse import urlparse
            if not auth.host_ok(urlparse(origin).netloc):
                await websocket.close(code=4403)
                return
        await websocket.accept()
        r = rt()
        q = r.events.subscribe()
        await websocket.send_json({"type": "hello", "version": __version__, "lockdown": r.lockdown,
                                   "voice": r.voice.capabilities() if r.voice else None})

        async def sender():
            while True:
                evt = await q.get()
                await websocket.send_json(evt)

        async def receiver():
            while True:
                msg = await websocket.receive_json()
                kind = msg.get("type")
                if kind == "chat" and msg.get("text"):
                    asyncio.create_task(r.orchestrator.handle(msg["text"], msg.get("conversation_id"),
                                                              msg.get("attachments") or [], msg.get("source", "text")))
                elif kind == "ping":
                    await websocket.send_json({"type": "pong", "ts": time.time()})

        try:
            await asyncio.gather(sender(), receiver())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            r.events.unsubscribe(q)

    # ------------------------------------------------------------- static
    if WEB_DIST.exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(404)
            f = (WEB_DIST / full_path).resolve()
            if full_path and f.is_file() and WEB_DIST.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(WEB_DIST / "index.html")
    else:
        @app.get("/", include_in_schema=False)
        async def no_ui():
            return Response("<h1>JARVIS API</h1><p>La interfaz web no está compilada (npm run build en /web).</p>",
                            media_type="text/html")

    return app
