"""Authentication for the HTTP/WebSocket API.

* A random 256-bit access token is generated on first run and stored in the
  secret store (DPAPI on Windows). Only its SHA-256 hash is used for checks.
* Every API call (except /api/health and static files) needs the token in
  ``Authorization: Bearer`` or ``X-Jarvis-Token`` (WebSocket: ``?token=``).
* The ``Host`` header is validated against an allow-list to defeat DNS
  rebinding attacks from malicious web pages.
* Repeated failures from one client are throttled.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict

from jarvis.security.secrets import SecretStore

TOKEN_SECRET_NAME = "api_token"


def get_or_create_token(store: SecretStore | None = None) -> str:
    store = store or SecretStore()
    tok = store.get(TOKEN_SECRET_NAME)
    if not tok:
        tok = secrets.token_urlsafe(32)
        store.set(TOKEN_SECRET_NAME, tok)
    return tok


def rotate_token(store: SecretStore | None = None) -> str:
    store = store or SecretStore()
    tok = secrets.token_urlsafe(32)
    store.set(TOKEN_SECRET_NAME, tok)
    return tok


class Authenticator:
    def __init__(self, token: str, allowed_hosts: list[str] | None = None, max_failures: int = 10):
        self._hash = hashlib.sha256(token.encode()).digest()
        self.allowed_hosts = {"127.0.0.1", "localhost", "[::1]", "testserver"} | {
            h.lower() for h in (allowed_hosts or [])
        }
        self.max_failures = max_failures
        self._failures: dict[str, list[float]] = defaultdict(list)

    def update_token(self, token: str) -> None:
        self._hash = hashlib.sha256(token.encode()).digest()

    def host_ok(self, host_header: str | None) -> bool:
        if not host_header:
            return False
        host = host_header.lower()
        if host.startswith("["):
            host = host.split("]")[0] + "]"
        else:
            host = host.split(":")[0]
        return host in self.allowed_hosts

    def throttled(self, client: str) -> bool:
        now = time.monotonic()
        window = [t for t in self._failures[client] if now - t < 300]
        self._failures[client] = window
        return len(window) >= self.max_failures

    def verify(self, token: str | None, client: str = "?") -> bool:
        if self.throttled(client):
            return False
        ok = bool(token) and hmac.compare_digest(hashlib.sha256(token.encode()).digest(), self._hash)
        if not ok:
            self._failures[client].append(time.monotonic())
        return ok
