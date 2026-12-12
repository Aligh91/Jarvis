// Real screenshots + a short video of the running app (Playwright). Starts its own isolated server (+ optional worker) with a seeded LIVE state.
// Usage: node tests/capture_media.js <outdir>
const { chromium } = require('playwright'); const { spawn, execSync } = require('child_process'); const fs = require('fs'), os = require('os'), path = require('path');
const OUT = process.argv[2] || 'docs/media', PORT = 8811, URL = `http://127.0.0.1:${PORT}`, ROOT = path.resolve(__dirname, '..');
const HOME = fs.mkdtempSync(path.join(os.tmpdir(), 'alihq-show-')); const env = { ...process.env, ALIHQ_HOME: HOME };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const post = (p, b) => fetch(URL + p, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-ALIHQ': '1' }, body: JSON.stringify(b || {}) }).then(r => r.json());
(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const srv = spawn('python3', ['-m', 'hq', 'serve', '--port', PORT], { cwd: ROOT, env, stdio: 'ignore' }); let worker;
  for (let i = 0; i < 40; i++) { try { await fetch(URL + '/api/health'); break; } catch (e) { await sleep(250); } }
  const b = await chromium.launch(); const vdir = path.join(HOME, 'vid');
  const ctx = await b.newContext({ viewport: { width: 1360, height: 820 }, deviceScaleFactor: 2, recordVideo: { dir: vdir, size: { width: 1360, height: 820 } } }); const p = await ctx.newPage();
  await p.goto(URL); await sleep(2500);
  await p.screenshot({ path: `${OUT}/00-live-worker-offline.png` });                      // honest: no worker => agents OFFLINE
  // ---- bring the worker online (real heartbeat) -> agents become AVAILABLE and walk to the break room
  worker = spawn('python3', ['-m', 'hq', 'worker', '--url', URL], { cwd: ROOT, env, stdio: 'ignore' });
  await sleep(16000);
  // ---- seed REAL tasks through the API
  const prj = await post('/api/projects', { name: 'OSTDS preliminary calculator (showcase)', category: 'DKK Engineering', objective: 'Showcase data: real tasks executed by real worker with allowlisted scripts' });
  const T = (o) => post('/api/tasks', { project_id: prj.project_id, ...o });
  const run1 = await T({ title: 'Nightly backup workflow (sleep 120s script)', agent: 'automation-engineer', executor: 'script', executor_args: { script: 'sleep_120' }, priority: 2, acceptance: 'backup log produced' });
  const run2 = await T({ title: 'Build calculator UI (sleep 120s script)', agent: 'software-developer', executor: 'script', executor_args: { script: 'sleep_120' }, priority: 2, acceptance: 'UI runs locally' });
  await T({ title: 'Self-test report (script)', agent: 'civil-engineer', executor: 'script', executor_args: { script: 'selftest_report' }, priority: 1, acceptance: 'report json exists' });
  const bad = await T({ title: 'Controlled failure demo (script)', agent: 'qaqc-reviewer', executor: 'script', executor_args: { script: 'fail_always' }, max_retries: 0 });
  await T({ title: 'Approve before running: publish sizing notes', agent: 'civil-engineer', approval_required: true, executor: 'script', executor_args: { script: 'selftest_report' }, acceptance: 'needs CEO approval' });
  await T({ title: 'Render intro video (agent NOT configured)', agent: 'video-producer' });
  await T({ title: 'GPU render (needs 8 GB VRAM)', agent: 'software-developer', requires: { gpu: true, vram_gb: 8 }, executor: 'script', executor_args: { script: 'selftest_report' } });
  await T({ title: 'Independent QA after build', agent: 'qaqc-reviewer', deps: [run2.task_id] });
  await sleep(20000);                                                                       // agents walk to desks (real WORKING states)
  const sel = async id => { await p.click('#tabs [data-view="office"]'); await p.evaluate(i => { document.querySelector(`[data-agent="${i}"]`)?.click(); }, id); await sleep(900); };
  await p.click('#zfit'); await sleep(400); await p.screenshot({ path: `${OUT}/01-office-ten-rooms.png` });
  await p.evaluate(() => Office.focusRoom('CEO')); await sleep(600); await p.screenshot({ path: `${OUT}/02-ceo-office.png` });
  await p.evaluate(() => Office.focusRoom('TECH')); await sleep(600); await p.screenshot({ path: `${OUT}/02b-technology-lab.png` });
  await p.evaluate(() => Office.focusRoom('OPS')); await sleep(600); await p.screenshot({ path: `${OUT}/02c-operations-room.png` });
  await p.click('#zfit'); await sleep(300);
  await sel('automation-engineer'); await p.screenshot({ path: `${OUT}/03-agent-details-working.png` });
  await sel('civil-engineer'); await p.screenshot({ path: `${OUT}/03b-agent-details-civil.png` });
  // ---- twelve characters: per-agent close-ups from the live canvas, tiled afterwards
  const ids = await p.evaluate(() => window.__alihq.S.agents.map(a => a.agent_id)); await p.click('#back').catch(() => {});
  fs.mkdirSync(`${OUT}/_chars`, { recursive: true }); const box = await p.locator('#office').boundingBox();
  for (let i = 0; i < ids.length; i++) { await p.evaluate(id => Office.focusAgent(id, 3), ids[i]); await sleep(350); await p.screenshot({ path: `${OUT}/_chars/${String(i).padStart(2, '0')}.png`, clip: { x: box.x + box.width / 2 - 120, y: box.y + box.height / 2 - 140, width: 240, height: 260 } }); }
  await p.click('#zfit');
  for (const [v, f] of [['command', '04-command-center'], ['tasks', '05-task-management'], ['ops', '06-operations-control-room'], ['projects', '07-projects'], ['inbox', '08-inbox']]) { await p.click(`#tabs [data-view="${v}"]`); await sleep(1200); await p.screenshot({ path: `${OUT}/${f}.png` }); }
  // task detail modal
  await p.click('#tabs [data-view="tasks"]'); await sleep(500); await p.click('#v-tasks tr[data-task]:nth-child(2)'); await sleep(700); await p.screenshot({ path: `${OUT}/05b-task-detail.png` }); await p.click('#mclose');
  // ---- DEMO mode: all states + collaboration walk (simulated, bannered)
  await p.click('#tabs [data-view="office"]'); await p.click('#modeBtn'); await sleep(1500);
  await p.evaluate(async () => { window.__alihq.freeze = true; const S = window.__alihq.S, st = {}; const seq = ['WORKING', 'COLLABORATING', 'WAITING_FOR_APPROVAL', 'BLOCKED', 'FAILED', 'COMPLETED', 'WAITING_FOR_PC', 'OFFLINE', 'AVAILABLE'];
    S.agents.forEach((a, i) => st[a.agent_id] = { state: a.functional ? seq[i % seq.length] : 'NOT_CONFIGURED', env: i % 2 ? 'local' : 'cloud' }); Office.setStates(st); window.__demoStates = st; });
  await sleep(22000); await p.click('#zfit'); await sleep(300); await p.screenshot({ path: `${OUT}/09-demo-all-states.png` });
  await p.evaluate(() => { const st = window.__demoStates; st['civil-engineer'] = { state: 'COLLABORATING' }; st['software-developer'] = { state: 'COLLABORATING' }; st['qaqc-reviewer'] = { state: 'COLLABORATING' }; Office.setStates(st); }); await sleep(13000);
  await p.evaluate(() => Office.focusRoom('CONF')); await sleep(800); await p.screenshot({ path: `${OUT}/10-demo-collaboration-conference.png` }); await sleep(1500);
  await p.evaluate(() => { window.__alihq.freeze = false; }); await p.click('#modeBtn');
  await ctx.close();
  // ---- mobile
  const m = await b.newContext({ viewport: { width: 390, height: 780 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true }); const mp = await m.newPage(); await mp.goto(URL); await sleep(2500);
  await mp.screenshot({ path: `${OUT}/11-mobile-office.png` });
  await mp.evaluate(() => document.querySelector('[data-agent="software-developer"]').click()); await sleep(1200); await mp.screenshot({ path: `${OUT}/12-mobile-agent.png` });
  await mp.click('#tabs [data-view="command"]'); await sleep(700); await mp.screenshot({ path: `${OUT}/13-mobile-command.png` });
  await mp.click('#tabs [data-view="tasks"]'); await sleep(700); await mp.screenshot({ path: `${OUT}/14-mobile-tasks.png` });
  await b.close(); worker.kill(); srv.kill();
  const vid = fs.readdirSync(vdir).find(f => f.endsWith('.webm')); fs.copyFileSync(path.join(vdir, vid), `${OUT}/ali-hq-office-walkthrough.webm`);
  console.log('done', fs.readdirSync(OUT).length, 'files');
})().catch(e => { console.error(e); process.exit(1); });
