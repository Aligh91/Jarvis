import { Fragment, useEffect, useRef, useState } from "react";
import { api, downloadFile, upload, uploadVoice } from "../api";
import { Msg, Pending } from "../store";
import { Icon, fmtTime } from "./Widgets";

function Rich({ text }: { text: string }) {
  // Minimal safe formatting: line breaks, bullets, **bold**. No HTML injection.
  return (
    <>
      {text.split("\n").map((line, i) => {
        const parts = line.split(/(\*\*[^*]+\*\*)/g);
        const bullet = /^\s*[•\-*]\s+/.test(line);
        const content = parts.map((p, j) => p.startsWith("**") && p.endsWith("**")
          ? <strong key={j}>{p.slice(2, -2)}</strong> : <Fragment key={j}>{bullet && j === 0 ? p.replace(/^\s*[•\-*]\s+/, "") : p}</Fragment>);
        return bullet ? <div key={i} className="li">{content}</div> : <div key={i}>{content || " "}</div>;
      })}
    </>
  );
}

function artifactsOf(m: Msg): string[] {
  const out = new Set<string>();
  for (const a of m.meta?.actions || []) for (const f of a?.result?.artifacts || []) out.add(f);
  for (const f of m.meta?.result?.artifacts || []) out.add(f);
  return [...out];
}

type Props = {
  messages: Msg[]; thinking: boolean; pending: Pending[]; conversationId: string | null;
  onSend: (text: string, attachments: string[]) => void; onToast: (t: string, b: string, k?: any) => void;
  serverVoice: boolean; voiceState: string; compact?: boolean; lastTranscript?: string;
};

export default function Chat(p: Props) {
  const [text, setText] = useState("");
  const [atts, setAtts] = useState<{ path: string; name: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [rec, setRec] = useState<MediaRecorder | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [p.messages.length, p.thinking]);

  const send = () => {
    const t = text.trim();
    if (!t) return;
    p.onSend(t, atts.map((a) => a.path));
    setText(""); setAtts([]);
  };

  const onFiles = async (files: FileList | null) => {
    if (!files) return;
    setBusy(true);
    try {
      for (const f of Array.from(files)) {
        const r = await upload(f);
        setAtts((x) => [...x, { path: r.path, name: r.name }]);
      }
    } catch (e: any) { p.onToast("Error al adjuntar", e.message, "error"); }
    finally { setBusy(false); if (fileRef.current) fileRef.current.value = ""; }
  };

  const mic = async () => {
    if (p.serverVoice) {  // the PC microphone (desktop)
      await api("/api/voice/listen", { method: "POST" }).catch((e) => p.onToast("Voz", e.message, "error"));
      return;
    }
    if (rec) { rec.stop(); return; }
    try {  // browser / iPhone microphone -> local Whisper on the PC
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "audio/mp4";
      const r = new MediaRecorder(stream, { mimeType: mime });
      const chunks: Blob[] = [];
      r.ondataavailable = (e) => chunks.push(e.data);
      r.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        setRec(null); setBusy(true);
        try {
          const res = await uploadVoice(new Blob(chunks, { type: mime }), p.conversationId);
          if (!res.text) p.onToast("Voz", "No se entendió el audio", "warn");
        } catch (e: any) { p.onToast("Voz", e.message, "error"); }
        finally { setBusy(false); }
      };
      r.start(); setRec(r);
      setTimeout(() => r.state === "recording" && r.stop(), 30000);
    } catch (e: any) { p.onToast("Micrófono", e.message || "Permiso denegado (requiere HTTPS)", "error"); }
  };

  const listening = p.voiceState === "listening" || !!rec;

  return (
    <div className={`chat ${p.compact ? "compact" : ""}`}>
      <div className="chat-log" role="log" aria-live="polite">
        {p.messages.length === 0 && (
          <div className="chat-empty">
            <p>Di <b>«Jarvis…»</b> o escribe una instrucción.</p>
            <div className="chips">
              {["¿Cuál es la temperatura de mi GPU?", "Busca el proyecto 26-03006.02", "Busca documentos que mencionen PBO 128",
                "¿Qué aplicaciones están abiertas?", "Abre Blender", "Ayuda"].map((s) =>
                <button key={s} className="chip" onClick={() => p.onSend(s, [])}>{s}</button>)}
            </div>
          </div>
        )}
        {p.messages.map((m, i) => (
          <div key={m.id ?? i} className={`msg ${m.role}`}>
            <div className="msg-meta">{m.role === "user" ? "TÚ" : "JARVIS"} · {fmtTime(m.created_at)}
              {m.meta?.source === "voice" && " · 🎙"}{m.meta?.skill && ` · skill ${m.meta.skill}`}
              {m.meta?.injection_findings?.length ? <span className="tag warn">posible inyección ignorada</span> : null}
            </div>
            <div className="msg-body"><Rich text={m.content} /></div>
            {(m.meta?.attachments || []).length > 0 && (
              <div className="att-list">{m.meta.attachments.map((a: string) => <span key={a} className="att">📎 {a.split(/[\\/]/).pop()}</span>)}</div>
            )}
            {artifactsOf(m).length > 0 && (
              <div className="att-list">{artifactsOf(m).map((a) => (
                <button key={a} className="att dl" onClick={() => downloadFile(a).catch((e) => p.onToast("Descarga", e.message, "error"))}>
                  <Icon name="download" size={14} /> {a.split(/[\\/]/).pop()}
                </button>))}
              </div>
            )}
          </div>
        ))}
        {p.thinking && <div className="msg assistant thinking"><span className="dots"><i /><i /><i /></span> Procesando…</div>}
        {p.pending.filter((x) => !p.conversationId || x.conversation_id === p.conversationId).map((x) => (
          <div key={x.id} className="msg confirm">
            <div className="msg-meta">CONFIRMACIÓN REQUERIDA · riesgo {x.risk}</div>
            <div className="msg-body">{x.summary}<div className="muted small">{x.reason}</div></div>
            <div className="row">
              <button className="btn ok" onClick={() => api(`/api/actions/${x.id}/approve`, { method: "POST" })}><Icon name="check" size={14} /> Aprobar</button>
              <button className="btn" onClick={() => api(`/api/actions/${x.id}/reject`, { method: "POST" })}><Icon name="x" size={14} /> Rechazar</button>
            </div>
          </div>
        ))}
        <div ref={endRef} />
      </div>
      {atts.length > 0 && (
        <div className="att-list pending-atts">
          {atts.map((a) => <span key={a.path} className="att">📎 {a.name}
            <button aria-label="Quitar" onClick={() => setAtts((x) => x.filter((y) => y.path !== a.path))}>×</button></span>)}
        </div>
      )}
      <div className="composer">
        <input ref={fileRef} type="file" multiple hidden onChange={(e) => onFiles(e.target.files)} />
        <button className="icon-btn" title="Adjuntar archivo" onClick={() => fileRef.current?.click()} disabled={busy}><Icon name="clip" /></button>
        <textarea value={text} rows={1} placeholder={listening ? "Escuchando…" : "Instrucción para JARVIS…"}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} aria-label="Mensaje" />
        <button className={`icon-btn mic ${listening ? "live" : ""}`} title={p.serverVoice ? "Escuchar (micrófono del PC)" : "Grabar (micrófono de este dispositivo)"}
          onClick={mic} disabled={busy}><Icon name={rec ? "stop" : "mic"} /></button>
        <button className="icon-btn send" title="Enviar" onClick={send} disabled={!text.trim()}><Icon name="send" /></button>
      </div>
    </div>
  );
}
