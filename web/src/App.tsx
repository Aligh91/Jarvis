import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { api, getToken, setToken, Socket } from "./api";
import { initial, reducer } from "./store";
import Chat from "./components/Chat";
import Core from "./components/Core";
import { Conversations, Feed, Hardware, History, Security, Settings, SkillsManager, Tasks, TokenGate } from "./components/Panels";
import { Icon, Pill } from "./components/Widgets";

type View = "core" | "chat" | "tasks" | "history" | "skills" | "security" | "settings";
const NAV: { id: View; label: string; icon: string; mobile?: boolean }[] = [
  { id: "core", label: "Núcleo", icon: "core", mobile: true },
  { id: "chat", label: "Conversaciones", icon: "chat", mobile: true },
  { id: "tasks", label: "Tareas", icon: "tasks", mobile: true },
  { id: "history", label: "Historial", icon: "history" },
  { id: "skills", label: "Habilidades", icon: "skills" },
  { id: "security", label: "Seguridad", icon: "shield", mobile: true },
  { id: "settings", label: "Configuración", icon: "settings", mobile: true },
];

function useWidth() {
  const [w, setW] = useState(window.innerWidth);
  useEffect(() => { const f = () => setW(window.innerWidth); window.addEventListener("resize", f); return () => window.removeEventListener("resize", f); }, []);
  return w;
}

function Clock() {
  const [d, setD] = useState(new Date());
  useEffect(() => { const t = setInterval(() => setD(new Date()), 1000); return () => clearInterval(t); }, []);
  return <span className="clock mono">{d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</span>;
}

export default function App() {
  const [s, dispatch] = useReducer(reducer, initial);
  const [view, setView] = useState<View>(() => (location.hash.replace("#", "") as View) || "core");
  const [authed, setAuthed] = useState(!!getToken());
  const sock = useRef<Socket | null>(null);
  const width = useWidth();
  const mobile = width < 820;

  const toast = useCallback((title: string, body: string, kind: any = "info") => dispatch({ t: "toast", toast: { title, body, kind } }), []);

  useEffect(() => { if (["core", "chat", "tasks", "history", "skills", "security", "settings"].includes(view)) history.replaceState(null, "", `#${view}`); }, [view]);

  useEffect(() => {
    if (!authed) return;
    const so = new Socket((e) => {
      dispatch({ t: "event", e });
      if (e.type === "notification" && document.hidden && "Notification" in window && Notification.permission === "granted") {
        navigator.serviceWorker?.getRegistration().then((r) => {
          if (r) r.showNotification(e.title, { body: e.body, icon: "/icon-192.png" });
          else new Notification(e.title, { body: e.body });
        });
      }
      if (e.type === "task" && (e.status === "done" || e.status === "failed")) toast(e.status === "done" ? "Tarea completada" : "Tarea fallida", e.title || "", e.status === "done" ? "ok" : "error");
      if (e.type === "emergency" && e.lockdown) toast("Parada de emergencia", "Todas las acciones están bloqueadas.", "error");
    }, (st) => { dispatch({ t: "conn", v: st }); if (st === "auth") { setToken(null); setAuthed(false); } });
    so.connect();
    sock.current = so;
    const refresh = () => {
      api("/api/status").then((v) => dispatch({ t: "status", v })).catch(() => {});
      api("/api/actions/pending").then((list) => dispatch({ t: "pending", list })).catch(() => {});
    };
    refresh();
    api("/api/tasks").then((list) => dispatch({ t: "tasks", list: list.slice(0, 30) })).catch(() => {});
    api("/api/conversations").then(async (cs) => {
      if (cs[0]) dispatch({ t: "conversation", id: cs[0].id, messages: await api(`/api/conversations/${cs[0].id}/messages`) });
    }).catch(() => {});
    const iv = setInterval(refresh, 15000);
    return () => { clearInterval(iv); so.close(); };
  }, [authed, toast]);

  useEffect(() => {  // global keyboard: Esc = stop speaking
    const f = (e: KeyboardEvent) => { if (e.key === "Escape") api("/api/voice/stop-speaking", { method: "POST" }).catch(() => {}); };
    window.addEventListener("keydown", f); return () => window.removeEventListener("keydown", f);
  }, []);

  const send = (text: string, attachments: string[]) => {
    dispatch({ t: "localMessage", msg: { role: "user", content: text, meta: { attachments }, created_at: Date.now() / 1000 } });
    api("/api/chat", { method: "POST", json: { text, conversation_id: s.conversationId, attachments, source: mobile ? "mobile" : "desktop" } })
      .then(async (r) => { if (!s.conversationId) dispatch({ t: "conversation", id: r.conversation_id, messages: await api(`/api/conversations/${r.conversation_id}/messages`) }); })
      .catch((e) => toast("Error", e.message, "error"));
  };

  const openConversation = async (id: string | null) => {
    dispatch({ t: "conversation", id, messages: id ? await api(`/api/conversations/${id}/messages`) : [] });
    if (mobile || view !== "chat") setView(mobile ? "core" : "chat");
  };

  const emergency = () => api("/api/emergency-stop", { method: "POST" }).catch((e) => toast("Error", e.message, "error"));

  if (!authed) return <TokenGate onSet={(t) => { setToken(t); setAuthed(true); }} />;

  const llmOk = s.status?.llm?.ollama ?? null;
  const serverVoice = !!s.status?.voice && s.status.voice.state !== "off" && !mobile;
  const chat = <Chat messages={s.messages} thinking={s.thinking} pending={s.pending} conversationId={s.conversationId}
    onSend={send} onToast={toast} serverVoice={serverVoice} voiceState={s.voice.state} compact={view === "core" && !mobile} lastTranscript={s.lastTranscript} />;

  return (
    <div className={`app ${mobile ? "mobile" : ""} ${s.lockdown ? "locked" : ""}`}>
      <div className="bg-grid" aria-hidden />
      <header className="topbar">
        <div className="brand"><span className="brand-mark" />J.A.R.V.I.S.<small>Just A Rather Very Intelligent System</small></div>
        <div className="status-pills">
          <Pill ok={s.conn === "online"} label={s.conn === "online" ? "Enlace" : "Sin enlace"} />
          <Pill ok={llmOk} label={llmOk ? s.status?.llm?.chat_model : "LLM offline"} title="Ollama local" />
          <span className={`mic-ind ${s.voice.mic_active ? "on" : ""} ${s.voice.state === "listening" ? "live" : ""}`} title="Micrófono">
            <Icon name="mic" size={14} /> {s.voice.state === "listening" ? "ESCUCHANDO" : s.voice.mic_active ? "MIC ACTIVO" : "MIC OFF"}
          </span>
          <Pill ok={!s.lockdown} label={s.lockdown ? "BLOQUEADO" : "Seguro"} />
        </div>
        <div className="top-right">
          {!mobile && <Clock />}
          <button className="btn danger estop" onClick={emergency} title="Parada de emergencia (Ctrl+Alt+Shift+S)"><Icon name="stop" size={14} /> {mobile ? "STOP" : "PARADA"}</button>
        </div>
      </header>

      {!mobile && (
        <nav className="sidenav" aria-label="Navegación">
          {NAV.map((n) => (
            <button key={n.id} className={view === n.id ? "active" : ""} onClick={() => setView(n.id)} title={n.label}>
              <Icon name={n.icon} size={20} /><span>{n.label}</span>
              {n.id === "tasks" && Object.values(s.tasks).some((t) => t.status === "running") && <i className="nav-dot" />}
            </button>))}
        </nav>
      )}

      <main className={`main view-${view}`}>
        {s.lockdown && <div className="lock-banner">⛔ Parada de emergencia activa. Las acciones están bloqueadas.
          <button className="btn tiny ok" onClick={() => api("/api/emergency-reset", { method: "POST" })}>Reanudar</button></div>}
        {view === "core" && (mobile ? (
          <div className="mobile-core">
            <div className="mini-core"><Core state={s.voice.state} level={s.level} thinking={s.thinking} lockdown={s.lockdown} size={150} />
              <div className="mini-stats">
                <div><span>CPU</span><b>{s.hw ? Math.round(s.hw.cpu.percent) : "—"}%</b></div>
                <div><span>GPU</span><b>{s.hw?.gpus?.[0] ? `${s.hw.gpus[0].temperature_c ?? "—"}°` : "—"}</b></div>
                <div><span>RAM</span><b>{s.hw ? Math.round(s.hw.ram.percent) : "—"}%</b></div>
              </div>
            </div>
            {chat}
          </div>
        ) : (
          <div className="core-layout">
            <div className="col-left"><Hardware s={s} /></div>
            <div className="col-center">
              <Core state={s.voice.state} level={s.level} thinking={s.thinking} lockdown={s.lockdown} size={Math.min(380, Math.max(240, width * 0.22))} />
              {chat}
            </div>
            <div className="col-right"><Tasks tasks={s.tasks} compact /><Feed actions={s.actions} /></div>
          </div>
        ))}
        {view === "chat" && <div className="chat-layout">{!mobile && <Conversations onOpen={openConversation} current={s.conversationId} />}
          <div className="chat-main">{mobile && <Conversations onOpen={openConversation} current={s.conversationId} />}{!mobile && chat}</div></div>}
        {view === "tasks" && <div className="grid-2">{mobile && <Hardware s={s} />}<Tasks tasks={s.tasks} /><Feed actions={s.actions} /></div>}
        {view === "history" && <History />}
        {view === "skills" && <SkillsManager />}
        {view === "security" && <Security s={s} onEmergency={emergency} />}
        {view === "settings" && <Settings s={s} />}
      </main>

      {mobile && (
        <nav className="tabbar" aria-label="Navegación">
          {NAV.filter((n) => n.mobile).map((n) => (
            <button key={n.id} className={view === n.id ? "active" : ""} onClick={() => setView(n.id)}>
              <Icon name={n.icon} size={20} /><span>{n.label === "Conversaciones" ? "Chats" : n.label === "Configuración" ? "Ajustes" : n.label}</span>
            </button>))}
        </nav>
      )}

      <div className="toasts" aria-live="assertive">
        {s.toasts.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`} onClick={() => dispatch({ t: "dismiss", id: t.id })} role="status">
            <b>{t.title}</b><span>{t.body}</span>
          </div>))}
      </div>
      <ToastTimer toasts={s.toasts} dismiss={(id) => dispatch({ t: "dismiss", id })} />
    </div>
  );
}

function ToastTimer({ toasts, dismiss }: { toasts: { id: number }[]; dismiss: (id: number) => void }) {
  useEffect(() => {
    if (!toasts.length) return;
    const t = setTimeout(() => dismiss(toasts[0].id), 6000);
    return () => clearTimeout(t);
  }, [toasts, dismiss]);
  return null;
}
