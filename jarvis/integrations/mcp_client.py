"""Minimal MCP (Model Context Protocol) client over stdio (JSON-RPC 2.0).

Used for servers such as a Civil 3D / AutoCAD MCP. Only servers explicitly
configured by the user are started. Tool calls go through the executor as
``mcp_call`` (risk EXECUTE → confirmation by default) and results are marked
untrusted.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import threading
from typing import Any

PROTOCOL_VERSION = "2025-06-18"


class StdioMCPClient:
    def __init__(self, command: str, args: list[str] | None = None, env: dict | None = None, cwd: str | None = None):
        self.command = command
        self.args = args or []
        self.env = env or {}
        self.cwd = cwd
        self.proc: subprocess.Popen | None = None
        self._id = 0
        self._lock = threading.Lock()
        self.server_info: dict = {}

    def _send(self, msg: dict) -> None:
        assert self.proc and self.proc.stdin
        self.proc.stdin.write((json.dumps(msg) + "\n").encode())
        self.proc.stdin.flush()

    def _read(self, want_id: int, timeout: float) -> dict:
        assert self.proc and self.proc.stdout
        import time
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("El servidor MCP cerró la conexión")
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue  # servers may log to stdout; ignore
            if msg.get("id") == want_id:
                if "error" in msg:
                    raise RuntimeError(f"MCP error: {msg['error']}")
                return msg.get("result", {})
        raise TimeoutError("Tiempo de espera MCP agotado")

    def request(self, method: str, params: dict | None = None, timeout: float = 60) -> dict:
        with self._lock:
            self._id += 1
            rid = self._id
            self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
            return self._read(rid, timeout)

    def start(self) -> dict:
        self.proc = subprocess.Popen([self.command, *self.args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env={**os.environ, **self.env}, cwd=self.cwd,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        res = self.request("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                          "clientInfo": {"name": "jarvis", "version": "0.1.0"}}, timeout=30)
        self.server_info = res
        with self._lock:
            self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return res

    def list_tools(self) -> list[dict]:
        return self.request("tools/list").get("tools", [])

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict:
        return self.request("tools/call", {"name": name, "arguments": arguments}, timeout=600)

    def close(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(3)
            except subprocess.TimeoutExpired:
                self.proc.kill()


class MCPManager:
    def __init__(self) -> None:
        self.clients: dict[str, StdioMCPClient] = {}

    async def get(self, name: str, cfg: dict) -> StdioMCPClient:
        c = self.clients.get(name)
        if c and c.proc and c.proc.poll() is None:
            return c
        if cfg.get("transport", "stdio") != "stdio" or not cfg.get("command"):
            raise RuntimeError("Solo se admite transporte stdio con 'command' configurado")
        c = StdioMCPClient(cfg["command"], cfg.get("args", []), cfg.get("env"), cfg.get("cwd"))
        await asyncio.to_thread(c.start)
        self.clients[name] = c
        return c

    def close_all(self) -> None:
        for c in self.clients.values():
            c.close()
        self.clients.clear()


MCP = MCPManager()
