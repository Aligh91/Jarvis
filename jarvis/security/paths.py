"""Filesystem access guard.

Every file operation performed by a tool goes through :class:`PathGuard`:

* paths are fully resolved (``..`` and symlinks/junctions) before checking;
* the resolved path must live inside an *authorized directory*;
* credential / password / key material is always blocked, even inside an
  authorized directory;
* JARVIS' own secrets and configuration are never readable by tools.
"""
from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path, PurePath

from jarvis.config import jarvis_home, outputs_dir, uploads_dir


class AccessDenied(PermissionError):
    """Raised when a path or action is not permitted."""


# Directory names (any component) that are always blocked.
BLOCKED_DIR_NAMES = {
    ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".password-store",
    ".git-credential-cache", "credentials", "protect", "vault", "keychains",
    "1password", "bitwarden", "keepass", "keepassxc", "lastpass",
}

# Sub-path fragments (lower-case, forward slashes) that are always blocked.
BLOCKED_FRAGMENTS = [
    "/microsoft/credentials", "/microsoft/protect", "/microsoft/vault",
    "/windows/system32/config", "/user data/default/login data",
    "/mozilla/firefox/profiles", "/google/chrome/user data",
    "/microsoft/edge/user data", "/bravesoftware/brave-browser/user data",
]

# File-name glob patterns (lower-case) that are always blocked.
BLOCKED_FILE_GLOBS = [
    "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*", "*.pem", "*.key", "*.pfx",
    "*.p12", "*.ppk", "*.kdbx", "*.kdb", "*.keychain", "*.gpg", "*.asc",
    ".env", ".env.*", "*.env", ".netrc", "_netrc", ".git-credentials", ".npmrc",
    ".pypirc", "wallet.dat", "login data", "cookies", "local state", "web data",
    "*password*", "*passwd*", "*contraseña*", "*contrasena*", "*credential*",
    "*credencial*", "secrets.*", "*secret*.json", "*.token", "token.json",
    "ntuser.dat*", "sam", "system", "security",
]

_SPLIT = re.compile(r"[\\/]+")


def _norm(p: PurePath) -> str:
    return "/" + "/".join(part for part in _SPLIT.split(str(p).lower()) if part)


def sensitive_reason(path: str | os.PathLike) -> str | None:
    """Return a reason string if ``path`` points at credential material."""
    p = PurePath(path)
    norm = _norm(p)
    parts = [x for x in norm.split("/") if x]
    for comp in parts[:-1] if parts else []:
        if comp in BLOCKED_DIR_NAMES:
            return f"carpeta protegida ({comp})"
    if parts and parts[-1] in BLOCKED_DIR_NAMES:
        return f"carpeta protegida ({parts[-1]})"
    for frag in BLOCKED_FRAGMENTS:
        if frag in norm:
            return "almacén de credenciales del sistema/navegador"
    name = parts[-1] if parts else ""
    for pat in BLOCKED_FILE_GLOBS:
        if fnmatch.fnmatchcase(name, pat):
            return f"archivo potencialmente sensible ({pat})"
    home = _norm(Path(jarvis_home()).resolve())
    if norm.startswith(home + "/secrets") or norm == home + "/config.json" or norm.startswith(home + "/data/jarvis.db"):
        return "datos internos protegidos de JARVIS"
    return None


class PathGuard:
    def __init__(self, authorized_dirs: list[str], scripts_dir: str | None = None):
        dirs = [Path(d).expanduser() for d in authorized_dirs if d]
        dirs += [uploads_dir(), outputs_dir()]
        self.authorized: list[Path] = []
        for d in dirs:
            try:
                r = d.resolve()
            except OSError:
                continue
            if r not in self.authorized:
                self.authorized.append(r)
        self.scripts_dir = Path(scripts_dir).expanduser().resolve() if scripts_dir else None

    @staticmethod
    def resolve(path: str | os.PathLike) -> Path:
        p = Path(os.path.expandvars(str(path))).expanduser()
        return p.resolve(strict=False)

    def is_authorized(self, resolved: Path) -> bool:
        for root in self.authorized:
            if resolved == root or root in resolved.parents:
                return True
        return False

    def check(self, path: str | os.PathLike, *, must_exist: bool = False) -> Path:
        if not str(path).strip():
            raise AccessDenied("Ruta vacía")
        if "\x00" in str(path):
            raise AccessDenied("Ruta inválida")
        resolved = self.resolve(path)
        reason = sensitive_reason(resolved)
        if reason:
            raise AccessDenied(f"Acceso bloqueado: {reason}")
        if not self.is_authorized(resolved):
            raise AccessDenied(
                f"La ruta {resolved} está fuera de los directorios autorizados. "
                "Añádela en Configuración → Seguridad si deseas permitirla."
            )
        if must_exist and not resolved.exists():
            raise FileNotFoundError(str(resolved))
        return resolved

    def check_script(self, path: str | os.PathLike) -> Path:
        resolved = self.resolve(path)
        if not self.scripts_dir or not (self.scripts_dir in resolved.parents):
            raise AccessDenied("Solo se pueden ejecutar scripts del directorio de scripts autorizados.")
        if not resolved.is_file():
            raise FileNotFoundError(str(resolved))
        return resolved

    def roots(self) -> list[str]:
        return [str(p) for p in self.authorized]
