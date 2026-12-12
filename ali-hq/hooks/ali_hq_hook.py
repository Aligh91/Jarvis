#!/usr/bin/env python3
"""ALI HQ Claude Code hook forwarder.

Reads one hook payload (JSON) on stdin and forwards a sanitized event to the local
ALI HQ control plane. Design rules:
  * NEVER block or fail Claude Code: always exit 0, 1.5 s network budget.
  * If the server is down, append to a spool file; the server ingests it later.
  * Never store prompts, tool outputs or file contents -- only metadata.
Env (set by the ALI HQ worker for managed sessions):
  ALI_HQ_URL, ALI_HQ_TOKEN, ALI_HQ_TASK_ID, ALI_HQ_AGENT_ID, ALI_HQ_INSTANCE_ID,
  ALI_HQ_PROJECT_ID, ALI_HQ_WORKER_ID, ALI_HQ_ENV, ALI_HQ_HOME
Set ALI_HQ_CAPTURE_RAW=<file> to additionally dump raw payloads (debug only).
"""
import hashlib, json, os, sys, time, urllib.request

SAFE_KEYS = ("hook_event_name", "session_id", "tool_name", "tool_use_id", "agent_id",
             "agent_type", "agent_transcript_path", "source", "reason", "model",
             "notification_type", "permission_mode", "stop_hook_active", "cwd",
             "transcript_path", "task_id", "task_subject", "teammate_name", "trigger")


def _token():
    t = os.environ.get("ALI_HQ_TOKEN")
    if t:
        return t
    try:  # unmanaged sessions: low-privilege observer token (can only report unmanaged events)
        home = os.environ.get("ALI_HQ_HOME") or os.path.join(os.path.expanduser("~"), ".ali-hq")
        return open(os.path.join(home, "observer.token")).read().strip()
    except Exception:
        return ""


def main():
    try:
        raw = sys.stdin.read()
        p = json.loads(raw) if raw.strip() else {}
    except Exception:
        return
    cap = os.environ.get("ALI_HQ_CAPTURE_RAW")
    if cap:
        try:
            with open(cap, "a", encoding="utf-8") as f:
                f.write(raw.strip() + "\n")
        except Exception:
            pass
    name = p.get("hook_event_name") or "Unknown"
    meta = {k: p[k] for k in SAFE_KEYS if k in p and p[k] is not None}
    # tool input: keep only non-sensitive shape (command head / file path), truncated
    ti = p.get("tool_input")
    if isinstance(ti, dict):
        brief = {}
        for k in ("file_path", "path", "pattern", "subagent_type", "description"):
            if k in ti:
                brief[k] = str(ti[k])[:160]
        if "command" in ti:
            brief["command_head"] = str(ti["command"]).split()[0][:40] if str(ti["command"]).split() else ""
        meta["tool_brief"] = brief
    if "error" in p:
        meta["error"] = str(p["error"])[:200]
    if "last_assistant_message" in p:
        meta["last_message_chars"] = len(str(p["last_assistant_message"]))
    ev = {
        "type": name,
        "session_id": p.get("session_id"),
        "agent_id": os.environ.get("ALI_HQ_AGENT_ID"),
        "instance_id": os.environ.get("ALI_HQ_INSTANCE_ID"),
        "task_id": os.environ.get("ALI_HQ_TASK_ID"),
        "project_id": os.environ.get("ALI_HQ_PROJECT_ID"),
        "worker_id": os.environ.get("ALI_HQ_WORKER_ID"),
        "env": os.environ.get("ALI_HQ_ENV"),
        "managed": bool(os.environ.get("ALI_HQ_TASK_ID")),
        "source": "hook",
        "ts": time.time(),
        "meta": meta,
    }
    ev["dedup_key"] = hashlib.sha1(
        (name + "|" + str(p.get("session_id")) + "|" + str(p.get("tool_use_id") or p.get("agent_id") or "")
         + "|" + hashlib.sha1(raw.encode("utf-8", "ignore")).hexdigest()).encode()).hexdigest()
    body = json.dumps(ev).encode()
    url = os.environ.get("ALI_HQ_URL", "http://127.0.0.1:8765")
    try:
        req = urllib.request.Request(url + "/api/events", data=body, method="POST", headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + _token()})
        urllib.request.urlopen(req, timeout=1.5).read()
        return
    except Exception:
        pass
    try:  # spool fallback
        home = os.environ.get("ALI_HQ_HOME") or os.path.join(os.path.expanduser("~"), ".ali-hq")
        os.makedirs(os.path.join(home, "spool"), exist_ok=True)
        with open(os.path.join(home, "spool", "events.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(ev) + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
