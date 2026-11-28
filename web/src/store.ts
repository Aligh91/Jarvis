import { JEvent } from "./api";

export type Msg = { id?: number; role: string; content: string; meta?: any; created_at?: number };
export type Task = { id: string; kind?: string; title?: string; status: string; progress?: number; note?: string; error?: string; result?: any };
export type Pending = { id: string; tool: string; summary: string; reason: string; risk?: string; conversation_id?: string };
export type Action = { tool: string; status: string; summary: string; message?: string; reason?: string; ts: number };
export type Toast = { id: number; title: string; body: string; kind: "info" | "ok" | "warn" | "error" };

export type State = {
  conn: "online" | "offline" | "auth" | "connecting";
  status: any | null;
  hw: any | null;
  hist: { cpu: number[]; gpu: number[]; vram: number[]; ram: number[] };
  conversationId: string | null;
  messages: Msg[];
  thinking: boolean;
  tasks: Record<string, Task>;
  pending: Pending[];
  actions: Action[];
  voice: { state: string; mic_active: boolean };
  level: number;
  lockdown: boolean;
  toasts: Toast[];
  lastTranscript: string;
};

export const initial: State = {
  conn: "connecting", status: null, hw: null, hist: { cpu: [], gpu: [], vram: [], ram: [] },
  conversationId: null, messages: [], thinking: false, tasks: {}, pending: [], actions: [],
  voice: { state: "off", mic_active: false }, level: 0, lockdown: false, toasts: [], lastTranscript: "",
};

export type Act =
  | { t: "conn"; v: State["conn"] }
  | { t: "status"; v: any }
  | { t: "event"; e: JEvent }
  | { t: "conversation"; id: string | null; messages: Msg[] }
  | { t: "tasks"; list: Task[] }
  | { t: "pending"; list: Pending[] }
  | { t: "toast"; toast: Omit<Toast, "id"> }
  | { t: "dismiss"; id: number }
  | { t: "localMessage"; msg: Msg };

const push = (arr: number[], v: number, n = 90) => [...arr.slice(-(n - 1)), v];
let toastId = 1;

export function reducer(s: State, a: Act): State {
  switch (a.t) {
    case "conn": return { ...s, conn: a.v };
    case "status": return { ...s, status: a.v, lockdown: !!a.v?.lockdown, hw: s.hw ?? a.v?.hardware,
      voice: a.v?.voice ? { state: a.v.voice.state, mic_active: a.v.voice.mic_active } : s.voice };
    case "conversation": return { ...s, conversationId: a.id, messages: a.messages };
    case "tasks": return { ...s, tasks: Object.fromEntries(a.list.map((t) => [t.id, t])) };
    case "pending": return { ...s, pending: a.list };
    case "toast": return { ...s, toasts: [...s.toasts.slice(-3), { ...a.toast, id: toastId++ }] };
    case "dismiss": return { ...s, toasts: s.toasts.filter((t) => t.id !== a.id) };
    case "localMessage": return { ...s, messages: [...s.messages, a.msg] };
    case "event": return onEvent(s, a.e);
  }
}

function onEvent(s: State, e: JEvent): State {
  switch (e.type) {
    case "hello": return { ...s, lockdown: !!e.lockdown, voice: e.voice ? { state: e.voice.state, mic_active: e.voice.mic_active } : s.voice };
    case "hardware": {
      const d = e.data; const g = d.gpus?.[0];
      return { ...s, hw: d, hist: {
        cpu: push(s.hist.cpu, d.cpu.percent), ram: push(s.hist.ram, d.ram.percent),
        gpu: push(s.hist.gpu, g?.util_percent ?? 0),
        vram: push(s.hist.vram, g ? (100 * g.vram_used_mb) / Math.max(1, g.vram_total_mb) : 0) } };
    }
    case "message": {
      if (e.conversation_id && s.conversationId && e.conversation_id !== s.conversationId) return s;
      const msg: Msg = { role: e.role, content: e.content, meta: e.meta, created_at: e.ts };
      // The user's own message is added optimistically; skip the echo.
      if (e.role === "user" && s.messages.length && s.messages[s.messages.length - 1].role === "user" &&
          s.messages[s.messages.length - 1].content === e.content) {
        return { ...s, conversationId: s.conversationId ?? e.conversation_id };
      }
      return { ...s, conversationId: s.conversationId ?? e.conversation_id, messages: [...s.messages, msg] };
    }
    case "thinking": return { ...s, thinking: !!e.active };
    case "task": {
      const prev = s.tasks[e.id] || { id: e.id, status: e.status };
      return { ...s, tasks: { ...s.tasks, [e.id]: { ...prev, ...e } } };
    }
    case "confirmation_required":
      return { ...s, pending: [...s.pending.filter((p) => p.id !== e.id), e as unknown as Pending] };
    case "confirmation_resolved": return { ...s, pending: s.pending.filter((p) => p.id !== e.id) };
    case "action":
      return { ...s, actions: [{ tool: e.tool, status: e.status, summary: e.summary, message: e.message, reason: e.reason, ts: e.ts || Date.now() / 1000 }, ...s.actions].slice(0, 80) };
    case "voice_state": return { ...s, voice: { state: e.state, mic_active: e.mic_active } };
    case "audio_level": return { ...s, level: Math.min(1, (e.level || 0) * 6) };
    case "transcript": return { ...s, lastTranscript: e.text };
    case "emergency": return { ...s, lockdown: !!e.lockdown, pending: e.lockdown ? [] : s.pending };
    case "notification":
      return { ...s, toasts: [...s.toasts.slice(-3), { id: toastId++, title: e.title, body: e.body, kind: "info" }] };
    default: return s;
  }
}
