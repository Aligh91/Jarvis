import { useEffect, useState } from "react";
import { api, getToken } from "../api";
import { Action, State, Task } from "../store";
import { Bar, Gauge, Icon, Panel, Pill, Spark, fmtTime } from "./Widgets";

const gb = (mb?: number) => ((mb || 0) / 1024).toFixed(1);

export function Hardware({ s }: { s: State }) {
  const hw = s.hw;
  if (!hw) return <Panel title="Hardware"><div className="muted">Esperando telemetría…</div></Panel>;
  const g = hw.gpus?.[0];
  return (
    <Panel title="Hardware" actions={<span className="mono small muted">{hw.host}</span>}>
      <div className="gauges">
        <Gauge value={hw.cpu.percent} label="CPU" sub={hw.cpu.temperature_c != null ? `${Math.round(hw.cpu.temperature_c)} °C` : `${hw.cpu.cores_logical} hilos`} />
        <Gauge value={g ? g.util_percent : null} label="GPU" sub={g?.temperature_c != null ? `${g.temperature_c} °C` : g ? "" : "no detectada"} />
        <Gauge value={g ? (100 * g.vram_used_mb) / g.vram_total_mb : null} label="VRAM" sub={g ? `${gb(g.vram_used_mb)}/${gb(g.vram_total_mb)} GB` : "—"} />
        <Gauge value={hw.ram.percent} label="RAM" sub={`${hw.ram.used_gb}/${hw.ram.total_gb} GB`} />
      </div>
      <div className="sparks">
        <div><span>CPU</span><Spark data={s.hist.cpu} /></div>
        <div><span>GPU</span><Spark data={s.hist.gpu} color="var(--cyan2)" /></div>
        <div><span>VRAM</span><Spark data={s.hist.vram} color="#7c9cff" /></div>
        <div><span>RAM</span><Spark data={s.hist.ram} color="#4dd6a8" /></div>
      </div>
      {g && <div className="kv small"><span>{g.name}</span><span className="mono">{g.power_w ?? "—"} W · driver {g.driver ?? "?"}</span></div>}
      {hw.disks?.slice(0, 4).map((d: any) => (
        <Bar key={d.mount} label={`Disco ${d.mount}`} value={d.percent} right={`${d.free_gb} GB libres`} />
      ))}
      {g?.processes?.length > 0 && (
        <div className="small"><div className="sub-h">Procesos en GPU</div>
          {g.processes.slice(0, 4).map((p: any) => <div className="kv" key={p.pid}><span>{p.name}</span><span className="mono">{p.vram_mb} MB</span></div>)}
        </div>
      )}
    </Panel>
  );
}

export function Tasks({ tasks, compact }: { tasks: Record<string, Task>; compact?: boolean }) {
  const list = Object.values(tasks).sort((a, b) => (b.status === "running" ? 1 : 0) - (a.status === "running" ? 1 : 0)).slice(0, compact ? 6 : 50);
  return (
    <Panel title="Tareas activas" actions={<span className="badge">{list.filter((t) => t.status === "running").length}</span>}>
      {list.length === 0 && <div className="muted small">Sin tareas en segundo plano.</div>}
      {list.map((t) => (
        <div key={t.id} className={`task ${t.status}`}>
          <div className="task-top"><span className="task-title">{t.title || t.kind}</span><span className={`tag ${t.status}`}>{t.status}</span></div>
          {t.status === "running" && <div className="bar"><div className="bar-fill indeterminate" /></div>}
          {t.note && <div className="muted small">{t.note}</div>}
          {t.error && <div className="danger-t small">{t.error}</div>}
          {t.status === "running" && <button className="btn tiny" onClick={() => api(`/api/tasks/${t.id}/cancel`, { method: "POST" })}>Cancelar</button>}
        </div>
      ))}
    </Panel>
  );
}

export function Feed({ actions }: { actions: Action[] }) {
  return (
    <Panel title="Actividad">
      {actions.length === 0 && <div className="muted small">Aún no hay acciones.</div>}
      <ul className="feed">
        {actions.slice(0, 25).map((a, i) => (
          <li key={i} className={a.status}><span className="mono small muted">{fmtTime(a.ts)}</span>
            <span className={`dot ${a.status}`} /> <span>{a.summary}</span>
            {a.reason && a.status === "denied" && <div className="muted small">{a.reason}</div>}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

export function History() {
  const [d, setD] = useState<any>(null);
  const load = () => api("/api/audit?limit=300").then(setD).catch(() => {});
  useEffect(() => { load(); }, []);
  return (
    <Panel title="Historial de acciones (auditoría)" actions={<>
      {d && <Pill ok={d.chain_ok} label={d.chain_ok ? "Cadena íntegra" : `Alterado en #${d.first_bad_id}`} />}
      <button className="btn tiny" onClick={load}>Actualizar</button></>} className="full">
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Hora</th><th>Herramienta</th><th>Decisión</th><th>Resultado</th><th>Origen</th><th>Detalle</th></tr></thead>
          <tbody>{d?.entries?.map((e: any) => (
            <tr key={e.id}><td className="mono">{new Date(e.ts * 1000).toLocaleString()}</td><td>{e.tool}</td>
              <td><span className={`tag ${e.decision}`}>{e.decision}</span></td><td>{e.outcome}</td><td>{e.origin}</td>
              <td className="small muted clip">{e.details || e.args}</td></tr>))}</tbody>
        </table>
      </div>
    </Panel>
  );
}

export function Conversations({ onOpen, current }: { onOpen: (id: string | null) => void; current: string | null }) {
  const [list, setList] = useState<any[]>([]);
  const load = () => api("/api/conversations").then(setList).catch(() => {});
  useEffect(() => { load(); }, [current]);
  return (
    <Panel title="Conversaciones" actions={<button className="btn tiny" onClick={() => onOpen(null)}><Icon name="plus" size={14} /> Nueva</button>}>
      <ul className="conv-list">
        {list.map((c) => (
          <li key={c.id} className={c.id === current ? "active" : ""}>
            <button onClick={() => onOpen(c.id)}>{c.title}<span className="muted small">{new Date(c.updated_at * 1000).toLocaleString()}</span></button>
            <button className="icon-btn tiny" aria-label="Eliminar" onClick={async () => { await api(`/api/conversations/${c.id}`, { method: "DELETE" }); if (c.id === current) onOpen(null); load(); }}><Icon name="x" size={12} /></button>
          </li>))}
      </ul>
    </Panel>
  );
}

export function SkillsManager() {
  const [tools, setTools] = useState<any[]>([]);
  const [skills, setSkills] = useState<any>({ skills: [], errors: [] });
  const [filter, setFilter] = useState("");
  const load = () => { api("/api/tools").then(setTools); api("/api/skills").then(setSkills); };
  useEffect(load, []);
  const setTool = async (name: string, body: any) => { await api(`/api/tools/${name}`, { method: "PUT", json: body }).catch((e) => alert(e.message)); load(); };
  const shown = tools.filter((t) => !filter || `${t.name} ${t.description} ${t.category}`.toLowerCase().includes(filter.toLowerCase()));
  return (
    <div className="grid-2">
      <Panel title="Habilidades (macros)" actions={<button className="btn tiny" onClick={() => api("/api/skills/reload", { method: "POST" }).then(load)}>Recargar</button>}>
        {skills.skills.map((sk: any) => (
          <div key={sk.name} className="tool-row">
            <div><b>{sk.name}</b><div className="muted small">{sk.description}</div><div className="mono small muted">{sk.steps.join(" → ")}</div></div>
            <label className="switch"><input type="checkbox" checked={sk.enabled} onChange={(e) => api(`/api/skills/${sk.name}`, { method: "PUT", json: { enabled: e.target.checked } }).then(load)} /><span /></label>
          </div>))}
        {skills.errors.map((e: string) => <div key={e} className="danger-t small">{e}</div>)}
        <p className="muted small">Añade skills JSON en <span className="mono">%LOCALAPPDATA%\Jarvis\skills</span>. Solo encadenan herramientas existentes; los permisos se aplican igual.</p>
      </Panel>
      <Panel title={`Herramientas (${tools.length})`} actions={<input className="search" placeholder="Filtrar…" value={filter} onChange={(e) => setFilter(e.target.value)} />}>
        {shown.map((t) => (
          <div key={t.name} className={`tool-row ${!t.available ? "unavail" : ""}`}>
            <div><b>{t.name}</b> <span className={`tag risk-${t.risk}`}>{t.risk}</span> <span className="tag">{t.category}</span>
              <div className="muted small">{t.description}{!t.available && ` · ${t.unavailable_reason}`}</div></div>
            <div className="row">
              <select value={t.policy} onChange={(e) => setTool(t.name, { policy: e.target.value })} aria-label={`Política ${t.name}`}>
                <option value="auto">auto</option><option value="ask">preguntar</option><option value="allow">permitir</option><option value="deny">denegar</option>
              </select>
              <label className="switch" title="Habilitada"><input type="checkbox" checked={t.enabled} onChange={(e) => setTool(t.name, { enabled: e.target.checked })} /><span /></label>
            </div>
          </div>))}
      </Panel>
    </div>
  );
}

export function Security({ s, onEmergency }: { s: State; onEmergency: () => void }) {
  const sec = s.status?.security;
  const [pair, setPair] = useState<any>(null);
  return (
    <div className="grid-2">
      <Panel title="Estado de seguridad">
        <div className="sec-grid">
          <Pill ok={!s.lockdown} label={s.lockdown ? "BLOQUEO DE EMERGENCIA" : "Operación normal"} />
          <Pill ok={sec?.audit_chain_ok ?? null} label="Registro íntegro" />
          <Pill ok={!sec?.external_transfer} label={sec?.external_transfer ? "Transferencia externa ACTIVA" : "Sin transferencia externa"} />
          <Pill ok={!sec?.remote_enabled} label={sec?.remote_enabled ? "Acceso remoto activado" : "Solo local"} />
          <Pill ok={!s.status?.llm?.external_enabled} label={s.status?.llm?.external_enabled ? "LLM externo habilitado" : "IA 100 % local"} />
          <Pill ok={null} label={`${sec?.disabled_tools?.length ?? 0} herramientas deshabilitadas`} />
        </div>
        <div className="sub-h">Directorios autorizados</div>
        <ul className="mono small dirs">{sec?.authorized_dirs?.map((d: string) => <li key={d}>{d}</li>)}</ul>
        <p className="muted small">Contraseñas, claves SSH, almacenes de credenciales y perfiles de navegador están bloqueados siempre.
          Las acciones destructivas, administrativas y de envío externo requieren confirmación.</p>
        <div className="row">
          {!s.lockdown ? <button className="btn danger big" onClick={onEmergency}><Icon name="stop" /> PARADA DE EMERGENCIA</button>
            : <button className="btn ok big" onClick={() => api("/api/emergency-reset", { method: "POST" })}>Reanudar operación</button>}
        </div>
      </Panel>
      <Panel title="Acceso desde iPhone">
        <p className="small">Recomendado: <b>Tailscale</b> (red privada cifrada, sin abrir puertos). Ejecuta <span className="mono">SETUP-TAILSCALE.ps1</span> en el PC y abre la URL <span className="mono">https://&lt;pc&gt;.&lt;tailnet&gt;.ts.net</span> en Safari → Compartir → «Añadir a pantalla de inicio».</p>
        <button className="btn" onClick={() => api("/api/auth/pairing").then(setPair).catch((e) => setPair({ error: e.message }))}>Mostrar datos de emparejamiento</button>
        {pair && (pair.error ? <div className="danger-t small">{pair.error}</div> : (
          <div className="pair">
            <div className="small">Token (cópialo una vez en el iPhone):</div>
            <code className="mono token">{pair.token}</code>
            <button className="btn tiny" onClick={() => navigator.clipboard?.writeText(pair.token)}>Copiar</button>
            {pair.url && <div className="small">Enlace directo: <code className="mono">{pair.url}{pair.token}</code></div>}
          </div>))}
        <p className="muted small">El token solo se muestra en el propio PC. Puedes rotarlo para revocar dispositivos.</p>
        <button className="btn tiny" onClick={() => confirm("¿Rotar token? Tendrás que volver a emparejar los dispositivos.") &&
          api("/api/auth/rotate", { method: "POST" }).then((r) => { localStorage.setItem("jarvis.token", r.token); location.reload(); })}>Rotar token</button>
      </Panel>
    </div>
  );
}

export function Settings({ s }: { s: State }) {
  const [cfg, setCfg] = useState<any>(null);
  const [models, setModels] = useState<any>(null);
  const [integ, setInteg] = useState<any[]>([]);
  const [saved, setSaved] = useState("");
  useEffect(() => {
    api("/api/settings").then(setCfg); api("/api/models").then(setModels).catch(() => {});
    api("/api/integrations").then(setInteg).catch(() => {});
  }, []);
  if (!cfg) return <div className="muted">Cargando…</div>;
  const save = async (patch: any) => {
    try { setCfg(await api("/api/settings", { method: "PUT", json: patch })); setSaved("Guardado ✔"); }
    catch (e: any) { setSaved(e.message); }
    setTimeout(() => setSaved(""), 3000);
  };
  const installed = new Set((models?.installed || []).map((m: any) => m.name));
  return (
    <div className="grid-2">
      <Panel title="Inteligencia artificial local" actions={<span className="small ok-t">{saved}</span>}>
        <label className="field">Modelo de conversación
          <select value={cfg.llm.chat_model} onChange={(e) => save({ llm: { chat_model: e.target.value } })}>
            {models?.catalog?.filter((m: any) => m.role !== "embed").map((m: any) => <option key={m.name} value={m.name}>{m.name} · {m.vram_gb} GB VRAM {installed.has(m.name) ? "✔" : ""}</option>)}
            {![...(models?.catalog || [])].some((m: any) => m.name === cfg.llm.chat_model) && <option>{cfg.llm.chat_model}</option>}
          </select></label>
        <label className="field">Modelo de visión
          <select value={cfg.llm.vision_model} onChange={(e) => save({ llm: { vision_model: e.target.value } })}>
            {models?.catalog?.filter((m: any) => m.role === "vision").map((m: any) => <option key={m.name} value={m.name}>{m.name} {installed.has(m.name) ? "✔" : ""}</option>)}
          </select></label>
        <label className="field">Temperatura <input type="number" min="0" max="1.5" step="0.1" defaultValue={cfg.llm.temperature} onBlur={(e) => save({ llm: { temperature: +e.target.value } })} /></label>
        <label className="field">Contexto (tokens) <input type="number" step="1024" defaultValue={cfg.llm.num_ctx} onBlur={(e) => save({ llm: { num_ctx: +e.target.value } })} /></label>
        <div className="small muted">Ollama: {s.status?.llm?.ollama ? `en línea v${s.status.llm.ollama_version}` : "no disponible"} · Instalados: {[...installed].join(", ") || "—"}</div>
      </Panel>
      <Panel title="Voz">
        <label className="check"><input type="checkbox" checked={cfg.voice.enabled} onChange={(e) => save({ voice: { enabled: e.target.checked } })} /> Voz activada</label>
        <label className="check"><input type="checkbox" checked={cfg.voice.wake_word_enabled} onChange={(e) => save({ voice: { wake_word_enabled: e.target.checked } })} /> Activación con «Jarvis»</label>
        <label className="check"><input type="checkbox" checked={cfg.voice.speak_responses} onChange={(e) => save({ voice: { speak_responses: e.target.checked } })} /> Leer respuestas en voz alta</label>
        <label className="field">Modelo Whisper
          <select value={cfg.voice.stt_model} onChange={(e) => save({ voice: { stt_model: e.target.value } })}>
            {["large-v3-turbo", "large-v3", "medium", "small", "base"].map((m) => <option key={m}>{m}</option>)}</select></label>
        <label className="field">Motor TTS
          <select value={cfg.voice.tts_engine} onChange={(e) => save({ voice: { tts_engine: e.target.value } })}>
            <option value="piper">Piper (neural local)</option><option value="sapi">Windows SAPI</option><option value="none">Sin voz</option></select></label>
        <div className="kv small"><span>Atajo escuchar</span><span className="mono">{cfg.voice.hotkey_toggle}</span></div>
        <div className="kv small"><span>Push-to-talk</span><span className="mono">{cfg.voice.hotkey_push_to_talk}</span></div>
        <div className="kv small"><span>Emergencia</span><span className="mono">&lt;ctrl&gt;+&lt;alt&gt;+&lt;shift&gt;+s</span></div>
        <div className="small muted">Estado: {s.status?.voice?.state} · STT {s.status?.voice?.stt?.available ? "✔" : `✖ ${s.status?.voice?.stt?.reason || ""}`} · TTS {s.status?.voice?.tts?.engine}</div>
      </Panel>
      <Panel title="Ingeniería">
        <label className="field">Carpetas de proyectos (una por línea)
          <textarea rows={3} defaultValue={cfg.engineering.project_roots.join("\n")} onBlur={(e) => save({ engineering: { project_roots: e.target.value.split("\n").map((x) => x.trim()).filter(Boolean) } })} /></label>
        <label className="field">Ruta de Blender <input defaultValue={cfg.engineering.blender_path} placeholder="autodetectar" onBlur={(e) => save({ engineering: { blender_path: e.target.value } })} /></label>
        <label className="field">accoreconsole.exe <input defaultValue={cfg.engineering.autocad_core_console} placeholder="autodetectar" onBlur={(e) => save({ engineering: { autocad_core_console: e.target.value } })} /></label>
        <label className="field">Nombre del usuario <input defaultValue={cfg.ui.user_name} onBlur={(e) => save({ ui: { user_name: e.target.value } })} /></label>
      </Panel>
      <Panel title="Seguridad (solo desde el PC)">
        <label className="field">Directorios autorizados (uno por línea)
          <textarea rows={4} defaultValue={cfg.security.authorized_dirs.join("\n")} onBlur={(e) => save({ security: { authorized_dirs: e.target.value.split("\n").map((x) => x.trim()).filter(Boolean) } })} /></label>
        <label className="check"><input type="checkbox" checked={cfg.security.allow_external_transfer} onChange={(e) => save({ security: { allow_external_transfer: e.target.checked } })} /> Permitir transferencia de datos a servicios externos</label>
        <label className="check"><input type="checkbox" checked={cfg.llm.external_enabled} onChange={(e) => save({ llm: { external_enabled: e.target.checked } })} /> Usar Claude como respaldo (requiere clave y lo anterior)</label>
      </Panel>
      <Panel title="Integraciones" className="full">
        <div className="integ">
          {integ.map((i) => (
            <div key={i.name} className="integ-card">
              <div className="row between"><b>{i.title}</b><Pill ok={i.enabled ? !!i.reachable : null} label={i.enabled ? (i.reachable ? "conectado" : "sin conexión") : "inactivo"} /></div>
              <div className="muted small">{i.description}</div>
              <div className="mono small muted clip">{i.detail}</div>
            </div>))}
        </div>
        <p className="muted small">Se configuran en <span className="mono">config.json → integrations</span>. Ver docs/INTEGRATIONS.md.</p>
      </Panel>
    </div>
  );
}

export function TokenGate({ onSet }: { onSet: (t: string) => void }) {
  const [t, setT] = useState(getToken() || "");
  const [err, setErr] = useState("");
  return (
    <div className="gate">
      <div className="gate-card">
        <h1>J.A.R.V.I.S.</h1>
        <p className="muted">Introduce el token de acceso. En el PC: Seguridad → «Mostrar datos de emparejamiento», o ejecuta <span className="mono">python -m jarvis token</span>.</p>
        <input value={t} onChange={(e) => setT(e.target.value)} placeholder="token" autoFocus aria-label="Token" />
        {err && <div className="danger-t small">{err}</div>}
        <button className="btn ok" onClick={async () => {
          try { await fetch("/api/auth/check", { method: "POST", headers: { Authorization: `Bearer ${t.trim()}` } }).then((r) => { if (!r.ok) throw new Error("Token inválido"); }); onSet(t.trim()); }
          catch (e: any) { setErr(e.message); }
        }}>Conectar</button>
      </div>
    </div>
  );
}
