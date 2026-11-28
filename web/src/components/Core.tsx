import { useEffect, useRef } from "react";

// Animated "arc reactor" core. Reacts to assistant state and audio level.
type Props = { state: string; level: number; thinking: boolean; lockdown: boolean; size?: number };

export default function Core({ state, level, thinking, lockdown, size = 360 }: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  const live = useRef({ state, level, thinking, lockdown });
  live.current = { state, level, thinking, lockdown };

  useEffect(() => {
    const cv = ref.current!;
    const ctx = cv.getContext("2d")!;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    cv.width = size * dpr; cv.height = size * dpr;
    ctx.scale(dpr, dpr);
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    let raf = 0; let t = 0; let smooth = 0;
    const bars = 96;
    const bands = new Array(bars).fill(0);

    const draw = () => {
      const { state: st, level: lv, thinking: th, lockdown: ld } = live.current;
      t += reduce ? 0.002 : 0.016;
      smooth += (lv - smooth) * 0.25;
      const c = size / 2;
      ctx.clearRect(0, 0, size, size);
      const hue = ld ? "255,59,92" : st === "listening" ? "0,255,170" : st === "speaking" ? "120,200,255" : "0,229,255";
      const speed = th ? 2.6 : st === "listening" ? 1.6 : 1;

      // glow
      const g = ctx.createRadialGradient(c, c, 0, c, c, c);
      g.addColorStop(0, `rgba(${hue},${0.22 + smooth * 0.4})`);
      g.addColorStop(0.35, `rgba(${hue},0.06)`);
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g; ctx.fillRect(0, 0, size, size);

      // segmented rings
      const ring = (r: number, w: number, segs: number, gap: number, rot: number, alpha: number) => {
        ctx.lineWidth = w; ctx.strokeStyle = `rgba(${hue},${alpha})`;
        const step = (Math.PI * 2) / segs;
        for (let i = 0; i < segs; i++) {
          ctx.beginPath();
          ctx.arc(c, c, r, rot + i * step, rot + (i + 1) * step - gap);
          ctx.stroke();
        }
      };
      ring(c * 0.92, 1, 120, 0.02, t * 0.05 * speed, 0.35);
      ring(c * 0.84, 3, 6, 0.35, -t * 0.3 * speed, 0.65);
      ring(c * 0.76, 1.5, 48, 0.06, t * 0.5 * speed, 0.5);
      ring(c * 0.56, 6, 3, 0.9, t * 0.9 * speed, 0.85);
      ring(c * 0.48, 1, 24, 0.12, -t * 1.3 * speed, 0.55);

      // ticks
      ctx.strokeStyle = `rgba(${hue},0.5)`; ctx.lineWidth = 1;
      for (let i = 0; i < 60; i++) {
        const a = (i / 60) * Math.PI * 2 - t * 0.1;
        const r1 = c * 0.68, r2 = c * (i % 5 === 0 ? 0.64 : 0.66);
        ctx.beginPath(); ctx.moveTo(c + Math.cos(a) * r1, c + Math.sin(a) * r1);
        ctx.lineTo(c + Math.cos(a) * r2, c + Math.sin(a) * r2); ctx.stroke();
      }

      // voice visualizer (radial bars)
      for (let i = 0; i < bars; i++) {
        const target = (st === "listening" || st === "speaking" || smooth > 0.02)
          ? smooth * (0.4 + 0.6 * Math.abs(Math.sin(i * 0.7 + t * 9) * Math.cos(i * 0.23 - t * 4)))
          : 0.04 + 0.03 * Math.sin(i * 0.5 + t * 2);
        bands[i] += (target - bands[i]) * 0.3;
        const a = (i / bars) * Math.PI * 2;
        const r1 = c * 0.6; const r2 = r1 + c * 0.22 * bands[i];
        ctx.strokeStyle = `rgba(${hue},${0.35 + bands[i]})`; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(c + Math.cos(a) * r1, c + Math.sin(a) * r1);
        ctx.lineTo(c + Math.cos(a) * r2, c + Math.sin(a) * r2); ctx.stroke();
      }

      // thinking orbit
      if (th) {
        for (let k = 0; k < 3; k++) {
          const a = t * 3 + (k * Math.PI * 2) / 3;
          ctx.fillStyle = `rgba(${hue},0.9)`;
          ctx.beginPath(); ctx.arc(c + Math.cos(a) * c * 0.84, c + Math.sin(a) * c * 0.84, 3, 0, Math.PI * 2); ctx.fill();
        }
      }

      // nucleus
      const pulse = 1 + 0.06 * Math.sin(t * 3) + smooth * 0.35;
      const ng = ctx.createRadialGradient(c, c, 0, c, c, c * 0.3 * pulse);
      ng.addColorStop(0, "rgba(235,253,255,0.98)");
      ng.addColorStop(0.35, `rgba(${hue},0.85)`);
      ng.addColorStop(1, `rgba(${hue},0)`);
      ctx.fillStyle = ng; ctx.beginPath(); ctx.arc(c, c, c * 0.3 * pulse, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = `rgba(${hue},0.9)`; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(c, c, c * 0.2, 0, Math.PI * 2); ctx.stroke();

      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [size]);

  const label = lockdown ? "BLOQUEO" : thinking ? "PROCESANDO" : ({ listening: "ESCUCHANDO", speaking: "HABLANDO",
    processing: "PROCESANDO", idle: "EN ESPERA", off: "EN LÍNEA" } as Record<string, string>)[state] || "EN LÍNEA";

  return (
    <div className="core" style={{ width: size, height: size }} aria-label={`Estado: ${label}`}>
      <canvas ref={ref} style={{ width: size, height: size }} />
      <div className={`core-label ${lockdown ? "danger" : ""}`}>{label}</div>
    </div>
  );
}
