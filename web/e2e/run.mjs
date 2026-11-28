// End-to-end UI test: starts the real backend with fictitious data, drives the UI
// in Chromium (desktop + iPhone viewport), asserts behaviour and saves screenshots.
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { chromium, devices } = require("playwright"); // pre-installed globally in CI/cloud; or npm i -D playwright
import { spawn, execFileSync } from "node:child_process";
import { mkdtempSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const root = resolve(new URL("../..", import.meta.url).pathname);
const out = join(root, "docs", "screenshots");
mkdirSync(out, { recursive: true });
const home = mkdtempSync(join(tmpdir(), "jarvis-e2e-"));
const env = { ...process.env, JARVIS_HOME: home };
const py = process.env.PYTHON || "python3";
const token = execFileSync(py, [join(root, "scripts/dev/demo_seed.py"), join(home, "Workspace")], { env, cwd: root }).toString().trim();
const port = 18765;
const srv = spawn(py, ["-m", "jarvis", "serve", "--port", String(port)], { env, cwd: root, stdio: "inherit" });
const base = `http://127.0.0.1:${port}`;
let failures = 0;
const check = (cond, msg) => { console.log(`${cond ? "PASS" : "FAIL"}  ${msg}`); if (!cond) failures++; };

try {
  for (let i = 0; i < 60; i++) { try { if ((await fetch(`${base}/api/health`)).ok) break; } catch {} await new Promise((r) => setTimeout(r, 250)); }
  const browser = await chromium.launch();

  // ---------------- desktop
  const ctx = await browser.newContext({ viewport: { width: 1600, height: 960 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(`${base}/#token=${token}`);
  await page.waitForSelector(".core canvas");
  await page.waitForSelector(".gauge", { timeout: 10000 });
  check(await page.locator(".pill.ok", { hasText: "Enlace" }).count() === 1, "WebSocket conectado");
  await page.fill(".composer textarea", "Jarvis, busca el proyecto 26-03006.02");
  await page.keyboard.press("Enter");
  await page.waitForSelector(".msg.assistant >> text=Proyecto 26-03006.02", { timeout: 15000 });
  check(true, "Chat: búsqueda de proyecto responde");
  await page.fill(".composer textarea", "cierra blender");
  await page.keyboard.press("Enter");
  await page.waitForSelector(".msg.confirm", { timeout: 15000 });
  check(true, "Confirmación aparece en el chat");
  await page.waitForTimeout(600);
  await page.screenshot({ path: join(out, "desktop-core.png") });
  await page.click(".msg.confirm >> text=Rechazar");
  await page.waitForSelector(".msg.confirm", { state: "detached", timeout: 5000 });
  check(true, "Rechazar confirmación");
  for (const [view, file] of [["Historial", "desktop-history"], ["Habilidades", "desktop-skills"], ["Seguridad", "desktop-security"], ["Configuración", "desktop-settings"]]) {
    await page.click(`.sidenav button[title="${view}"]`);
    await page.waitForTimeout(700);
    await page.screenshot({ path: join(out, `${file}.png`) });
  }
  await page.click('.sidenav button[title="Historial"]');
  await page.waitForSelector("text=Cadena íntegra", { timeout: 5000 });
  check(true, "Historial de auditoría con cadena íntegra");
  await page.click(".estop");
  await page.waitForSelector(".lock-banner", { timeout: 5000 });
  check(true, "Parada de emergencia bloquea la UI");
  await page.screenshot({ path: join(out, "desktop-emergency.png") });
  await page.click(".lock-banner >> text=Reanudar");
  await page.waitForSelector(".lock-banner", { state: "detached", timeout: 5000 });
  check(true, "Reanudar tras emergencia");
  check(errors.length === 0, `Sin errores JS (${errors.join(" | ")})`);

  // ---------------- iPhone
  const m = await browser.newContext({ ...devices["iPhone 15 Pro"] });
  const mp = await m.newPage();
  await mp.goto(`${base}/`);
  await mp.waitForSelector(".gate-card");
  await mp.fill(".gate-card input", "token-incorrecto");
  await mp.click(".gate-card >> text=Conectar");
  await mp.waitForSelector("text=Token inválido");
  check(true, "Móvil: token incorrecto rechazado");
  await mp.fill(".gate-card input", token);
  await mp.click(".gate-card >> text=Conectar");
  await mp.waitForSelector(".tabbar");
  await mp.fill(".composer textarea", "¿qué consume más recursos?");
  await mp.click(".icon-btn.send");
  await mp.waitForSelector(".msg.assistant >> text=CPU", { timeout: 15000 });
  check(true, "Móvil: chat funciona");
  await mp.screenshot({ path: join(out, "mobile-core.png") });
  await mp.click(".tabbar >> text=Tareas");
  await mp.waitForTimeout(600);
  await mp.screenshot({ path: join(out, "mobile-status.png") });
  const overflow = await mp.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  check(!overflow, "Móvil: sin scroll horizontal");
  await browser.close();
} catch (e) {
  console.error(e); failures++;
} finally {
  srv.kill();
}
console.log(failures ? `\n${failures} fallo(s)` : "\nE2E OK");
process.exit(failures ? 1 : 0);
