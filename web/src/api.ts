// API client: token handling, REST helpers and an auto-reconnecting WebSocket.

const TOKEN_KEY = "jarvis.token";

function safeGet(k: string): string | null {
  try { return localStorage.getItem(k); } catch { return null; }
}
function safeSet(k: string, v: string | null) {
  try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch { /* private mode */ }
}

export function initToken(): string | null {
  const m = window.location.hash.match(/token=([\w-]+)/);
  if (m) {
    safeSet(TOKEN_KEY, m[1]);
    history.replaceState(null, "", window.location.pathname + window.location.search);
  }
  return safeGet(TOKEN_KEY);
}

let token: string | null = initToken();
export const getToken = () => token;
export function setToken(t: string | null) { token = t; safeSet(TOKEN_KEY, t); }

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T = any>(path: string, opts: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers as Record<string, string> | undefined) };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  let body = opts.body;
  if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.json); }
  const r = await fetch(path, { ...opts, headers, body });
  if (!r.ok) {
    let detail = r.statusText;
    try { detail = (await r.json()).detail ?? detail; } catch { /* not json */ }
    throw new ApiError(r.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  const ct = r.headers.get("content-type") || "";
  return (ct.includes("application/json") ? r.json() : (r.blob() as any)) as Promise<T>;
}

export async function upload(file: File): Promise<{ path: string; name: string; size: number }> {
  const fd = new FormData();
  fd.append("file", file);
  return api("/api/upload", { method: "POST", body: fd });
}

export async function uploadVoice(blob: Blob, conversationId?: string | null) {
  const fd = new FormData();
  fd.append("file", blob, blob.type.includes("mp4") ? "voz.mp4" : "voz.webm");
  const q = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : "";
  return api(`/api/voice/transcribe${q}`, { method: "POST", body: fd });
}

export function fileUrl(path: string) {
  return `/api/files?path=${encodeURIComponent(path)}`;
}

export async function downloadFile(path: string) {
  const blob = await api<Blob>(fileUrl(path));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = path.split(/[\\/]/).pop() || "archivo";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

export type JEvent = { type: string; ts?: number; [k: string]: any };

export class Socket {
  private ws: WebSocket | null = null;
  private retry = 0;
  private closed = false;
  constructor(private onEvent: (e: JEvent) => void, private onStatus: (s: "online" | "offline" | "auth") => void) {}

  connect() {
    if (!token) { this.onStatus("auth"); return; }
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws?token=${encodeURIComponent(token)}`);
    this.ws = ws;
    ws.onopen = () => { this.retry = 0; this.onStatus("online"); };
    ws.onmessage = (m) => { try { this.onEvent(JSON.parse(m.data)); } catch { /* ignore */ } };
    ws.onclose = (ev) => {
      this.ws = null;
      if (ev.code === 4401) { this.onStatus("auth"); return; }
      this.onStatus("offline");
      if (!this.closed) setTimeout(() => this.connect(), Math.min(10000, 500 * 2 ** this.retry++));
    };
  }
  send(obj: unknown) { if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(obj)); }
  close() { this.closed = true; this.ws?.close(); }
}
