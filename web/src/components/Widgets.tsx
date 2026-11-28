import { ReactNode } from "react";

export function Gauge({ value, label, sub, size = 108, warn = 75, danger = 90 }:
  { value: number | null | undefined; label: string; sub?: string; size?: number; warn?: number; danger?: number }) {
  const v = value == null || isNaN(value) ? null : Math.max(0, Math.min(100, value));
  const r = size / 2 - 9; const c = 2 * Math.PI * r; const arc = c * 0.75;
  const color = v == null ? "var(--muted)" : v >= danger ? "var(--danger)" : v >= warn ? "var(--warn)" : "var(--cyan)";
  return (
    <div className="gauge" style={{ width: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${label} ${v ?? "—"}`}>
        <g transform={`rotate(135 ${size / 2} ${size / 2})`}>
          <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--track)" strokeWidth="6"
            strokeDasharray={`${arc} ${c}`} strokeLinecap="round" />
          <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth="6"
            strokeDasharray={`${(arc * (v ?? 0)) / 100} ${c}`} strokeLinecap="round"
            style={{ transition: "stroke-dasharray .6s ease, stroke .3s", filter: `drop-shadow(0 0 4px ${color})` }} />
        </g>
        <text x="50%" y="50%" textAnchor="middle" dominantBaseline="central" className="gauge-val" fill="var(--text)">
          {v == null ? "—" : Math.round(v)}{v == null ? "" : "%"}
        </text>
      </svg>
      <div className="gauge-label">{label}</div>
      {sub && <div className="gauge-sub">{sub}</div>}
    </div>
  );
}

export function Spark({ data, color = "var(--cyan)", h = 34 }: { data: number[]; color?: string; h?: number }) {
  const w = 160;
  if (data.length < 2) return <svg className="spark" viewBox={`0 0 ${w} ${h}`} />;
  const pts = data.map((v, i) => `${(i / (data.length - 1)) * w},${h - (Math.max(0, Math.min(100, v)) / 100) * (h - 2) - 1}`);
  return (
    <svg className="spark" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-hidden>
      <polyline points={`0,${h} ${pts.join(" ")} ${w},${h}`} fill={color} opacity=".12" />
      <polyline points={pts.join(" ")} fill="none" stroke={color} strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function Bar({ value, label, right }: { value: number; label: string; right?: string }) {
  const v = Math.max(0, Math.min(100, value || 0));
  const cls = v >= 90 ? "danger" : v >= 75 ? "warn" : "";
  return (
    <div className="bar-row">
      <div className="bar-top"><span>{label}</span><span className="mono">{right}</span></div>
      <div className="bar"><div className={`bar-fill ${cls}`} style={{ width: `${v}%` }} /></div>
    </div>
  );
}

export function Panel({ title, children, actions, className = "" }: { title: string; children: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <section className={`panel ${className}`}>
      <header className="panel-h"><h2>{title}</h2><div className="panel-actions">{actions}</div></header>
      <div className="panel-b">{children}</div>
    </section>
  );
}

export function Pill({ ok, label, title }: { ok: boolean | null; label: string; title?: string }) {
  return <span className={`pill ${ok === null ? "" : ok ? "ok" : "bad"}`} title={title}><i />{label}</span>;
}

export function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const p: Record<string, string> = {
    core: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 5a5 5 0 1 1 0 10 5 5 0 0 1 0-10z",
    chat: "M4 4h16v11H8l-4 4V4z",
    tasks: "M4 6h3v3H4zM10 7h10M4 12h3v3H4zM10 13h10M4 18h3v3H4zM10 19h10",
    history: "M12 7v5l3 3M3 12a9 9 0 1 0 3-6.7M3 4v4h4",
    skills: "M12 2l2.6 6.3L21 9l-5 4.4L17.5 20 12 16.6 6.5 20 8 13.4 3 9l6.4-.7z",
    shield: "M12 2l8 3v6c0 5-3.4 9.4-8 11-4.6-1.6-8-6-8-11V5z",
    settings: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM3 12h2M19 12h2M12 3v2M12 19v2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4",
    mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3",
    send: "M3 20l18-8L3 4l3 8zM6 12h8",
    clip: "M16 6l-8.5 8.5a2.1 2.1 0 0 0 3 3L19 9a4 4 0 0 0-5.7-5.7L4.8 11.8a6 6 0 0 0 8.5 8.5L20 14",
    stop: "M6 6h12v12H6z",
    hw: "M6 6h12v12H6zM9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4",
    plus: "M12 5v14M5 12h14",
    x: "M6 6l12 12M18 6 6 18",
    check: "M5 12l5 5L20 7",
    volume: "M4 9v6h4l5 4V5L8 9zM16 9a4 4 0 0 1 0 6",
    download: "M12 3v12M7 10l5 5 5-5M5 21h14",
  };
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={p[name] || p.core} /></svg>
  );
}

export const fmtTime = (ts?: number) => ts ? new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
