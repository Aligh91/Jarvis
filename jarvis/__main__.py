"""JARVIS command line.

    python -m jarvis serve            # API + web UI on http://127.0.0.1:8765
    python -m jarvis desktop          # desktop window + tray + hotkeys (Windows)
    python -m jarvis doctor [--json]  # diagnostics
    python -m jarvis token [--rotate] # show / rotate API token
    python -m jarvis secret set NAME  # store a secret (prompted, not echoed)
    python -m jarvis approve-script NAME [--description TEXT]
    python -m jarvis pull-models [--dry-run]
    python -m jarvis index            # (re)index authorized folders
    python -m jarvis ask "texto"      # one-shot command without UI
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import logging
import sys
from logging.handlers import RotatingFileHandler


def setup_logging(verbose: bool = False) -> None:
    from jarvis.config import logs_dir
    handlers: list[logging.Handler] = [RotatingFileHandler(logs_dir() / "jarvis.log", maxBytes=5 * 2**20,
                                                           backupCount=3, encoding="utf-8")]
    if sys.stderr:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def cmd_serve(args) -> None:
    import uvicorn

    from jarvis.api.server import create_app
    from jarvis.config import load_settings
    s = load_settings()
    host = args.host or s.security.bind_host
    if host not in ("127.0.0.1", "localhost", "::1") and not s.security.remote_enabled:
        print("Rechazado: escuchar fuera de localhost requiere security.remote_enabled=true. "
              "Recomendado: Tailscale Serve (ver docs/MOBILE.md).")
        sys.exit(2)
    uvicorn.run(create_app(), host=host, port=args.port or s.security.port, log_level="info",
                ws_ping_interval=20, ws_ping_timeout=20)


def cmd_token(args) -> None:
    from jarvis.security.auth import get_or_create_token, rotate_token
    print(rotate_token() if args.rotate else get_or_create_token())


def cmd_secret(args) -> None:
    from jarvis.security.secrets import SecretStore
    st = SecretStore()
    if args.action == "set":
        val = getpass.getpass(f"Valor para {args.name} (no se mostrará): ")
        st.set(args.name, val)
        print(f"Guardado ({st.backend_name}).")
    elif args.action == "delete":
        print("Eliminado." if st.delete(args.name) else "No existía.")
    elif args.action == "list":
        print("\n".join(st.names()))


def cmd_approve(args) -> None:
    from pathlib import Path

    from jarvis.config import load_settings
    from jarvis.tools.personal import approve_script
    s = load_settings()
    entry = approve_script(Path(s.security.scripts_dir), args.name, args.description or "")
    print(f"Aprobado {args.name} sha256={entry['sha256']}")


async def _doctor() -> dict:
    from jarvis.doctor import run_doctor
    return await run_doctor()


def cmd_doctor(args) -> None:
    report = asyncio.run(_doctor())
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
        return
    for c in report["checks"]:
        icon = {"ok": "[OK]  ", "warn": "[WARN]", "fail": "[FAIL]", "info": "[INFO]"}[c["status"]]
        print(f"{icon} {c['name']}: {c['detail']}")
        if c.get("fix"):
            print(f"        → {c['fix']}")
    print(f"\nResumen: {report['summary']}")


def cmd_pull(args) -> None:
    from jarvis.config import load_settings
    from jarvis.llm.models import recommended
    from jarvis.llm.ollama import OllamaProvider
    from jarvis.tools.hardware import gpu_info
    import shutil
    s = load_settings()
    gpus = gpu_info()
    vram = (gpus[0]["vram_total_mb"] / 1024) if gpus else None
    free_gb = shutil.disk_usage(str(__import__("pathlib").Path.home())).free / 2**30
    models = recommended(vram)
    need = sum(m.size_gb for m in models)
    print(f"VRAM: {vram or 'desconocida'} GB · libre en disco: {free_gb:.0f} GB · necesario: {need:.1f} GB")
    if free_gb < need + 10:
        print("Espacio insuficiente (se requiere un margen de 10 GB). Abortado.")
        sys.exit(3)
    if args.dry_run:
        print("Se descargarían:", ", ".join(m.name for m in models))
        return
    prov = OllamaProvider(s.llm)

    async def go():
        if not await prov.available():
            print("Ollama no está en ejecución.")
            sys.exit(4)
        have = {m["name"] for m in await prov.list_models()}
        for m in models:
            if m.name in have or f"{m.name}:latest" in have:
                print(f"✔ {m.name} ya instalado")
                continue
            print(f"↓ {m.name} ({m.size_gb} GB)…")
            last = [""]

            def prog(d):
                st = d.get("status", "")
                if d.get("total"):
                    st += f" {100 * d.get('completed', 0) / d['total']:.0f}%"
                if st != last[0]:
                    print("   ", st, end="\r")
                    last[0] = st
            await prov.pull(m.name, prog)
            print(f"\n✔ {m.name}")
    asyncio.run(go())


def cmd_index(args) -> None:
    from jarvis.core.runtime import Runtime
    from jarvis.tools.files import index_roots
    rt = Runtime(enable_voice=False)
    print(json.dumps(index_roots(rt.memory, rt.guard.roots(), progress=lambda n: print(f"  {n}…", end="\r")),
                     indent=1))


def cmd_ask(args) -> None:
    from jarvis.core.runtime import Runtime

    async def go():
        rt = Runtime(enable_voice=False)
        res = await rt.orchestrator.handle(" ".join(args.text), source="cli")
        print(res["reply"])
        await asyncio.sleep(0)
    asyncio.run(go())


def cmd_desktop(args) -> None:
    from jarvis.desktop.app import run_desktop
    run_desktop(args)


def _utf8_console() -> None:
    """Windows consoles default to cp1252; never crash on accents/arrows/emoji."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


def main(argv: list[str] | None = None) -> None:
    _utf8_console()
    p = argparse.ArgumentParser(prog="jarvis")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    sp = sub.add_parser("serve")
    sp.add_argument("--host")
    sp.add_argument("--port", type=int)
    sp.set_defaults(fn=cmd_serve)
    sd = sub.add_parser("desktop")
    sd.add_argument("--no-window", action="store_true", help="solo bandeja del sistema")
    sd.set_defaults(fn=cmd_desktop)
    sdoc = sub.add_parser("doctor")
    sdoc.add_argument("--json", action="store_true")
    sdoc.set_defaults(fn=cmd_doctor)
    st = sub.add_parser("token")
    st.add_argument("--rotate", action="store_true")
    st.set_defaults(fn=cmd_token)
    ss = sub.add_parser("secret")
    ss.add_argument("action", choices=["set", "delete", "list"])
    ss.add_argument("name", nargs="?", default="")
    ss.set_defaults(fn=cmd_secret)
    sa = sub.add_parser("approve-script")
    sa.add_argument("name")
    sa.add_argument("--description")
    sa.set_defaults(fn=cmd_approve)
    spm = sub.add_parser("pull-models")
    spm.add_argument("--dry-run", action="store_true")
    spm.set_defaults(fn=cmd_pull)
    si = sub.add_parser("index")
    si.set_defaults(fn=cmd_index)
    sk = sub.add_parser("ask")
    sk.add_argument("text", nargs="+")
    sk.set_defaults(fn=cmd_ask)
    args = p.parse_args(argv)
    setup_logging(args.verbose)
    if not getattr(args, "fn", None):
        args = p.parse_args(["desktop" if sys.platform == "win32" else "serve"])
    args.fn(args)


if __name__ == "__main__":
    main()
