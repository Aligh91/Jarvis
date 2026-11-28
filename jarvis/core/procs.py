"""Safe subprocess execution.

* Never uses a shell: arguments are passed as a list.
* Every child process is tracked so the emergency stop can kill it.
* Works on any asyncio loop (runs Popen in a worker thread).
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import threading
from dataclasses import dataclass

import psutil


@dataclass
class ProcResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    killed: bool = False


class ProcessTracker:
    def __init__(self) -> None:
        self._procs: dict[int, subprocess.Popen] = {}
        self._lock = threading.Lock()
        self._killed: set[int] = set()

    def add(self, p: subprocess.Popen) -> None:
        with self._lock:
            self._procs[p.pid] = p

    def remove(self, p: subprocess.Popen) -> None:
        with self._lock:
            self._procs.pop(p.pid, None)

    def running(self) -> list[int]:
        with self._lock:
            return [pid for pid, p in self._procs.items() if p.poll() is None]

    def kill_all(self) -> int:
        n = 0
        with self._lock:
            procs = list(self._procs.values())
        for p in procs:
            if p.poll() is None:
                self._killed.add(p.pid)
                kill_tree(p.pid)
                n += 1
        return n

    def was_killed(self, pid: int) -> bool:
        return pid in self._killed


def kill_tree(pid: int) -> None:
    try:
        parent = psutil.Process(pid)
    except psutil.Error:
        return
    children = parent.children(recursive=True)
    for c in children:
        try:
            c.kill()
        except psutil.Error:
            pass
    try:
        parent.kill()
    except psutil.Error:
        pass


TRACKER = ProcessTracker()


async def run_process(args: list[str], *, timeout: float = 600, cwd: str | None = None,
                      env: dict | None = None, tracker: ProcessTracker | None = None,
                      max_output: int = 200_000) -> ProcResult:
    if isinstance(args, str):  # defensive: shell strings are not accepted
        raise TypeError("args must be a list")
    tracker = tracker or TRACKER
    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]

    def _run() -> ProcResult:
        p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                             cwd=cwd, env={**os.environ, **(env or {})}, creationflags=creationflags)
        tracker.add(p)
        try:
            out, err = p.communicate(timeout=timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            kill_tree(p.pid)
            out, err = p.communicate()
            timed_out = True
        finally:
            tracker.remove(p)
        dec = lambda b: (b or b"").decode("utf-8", errors="replace")[-max_output:]  # noqa: E731
        return ProcResult(p.returncode, dec(out), dec(err), timed_out, tracker.was_killed(p.pid))

    return await asyncio.to_thread(_run)


def spawn_detached(args: list[str], cwd: str | None = None) -> int:
    """Start a GUI application without waiting (used to open apps)."""
    kwargs: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
                    "cwd": cwd}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore
    else:
        kwargs["start_new_session"] = True
    p = subprocess.Popen(args, **kwargs)
    return p.pid
