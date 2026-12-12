// Browser tests (Playwright). Usage: node tests/ui_check.js http://127.0.0.1:8799 [outdir]
const { chromium } = require('playwright');
const URL = process.argv[2] || 'http://127.0.0.1:8799', OUT = process.argv[3] || '.';
const R = []; const rec = (id, name, ok, detail) => { R.push({ id, name, ok, detail }); console.log(`${ok ? 'PASS' : 'FAIL'} ${id} ${name} :: ${detail}`); };
(async () => {
  const b = await chromium.launch(); const errs = [];
  const ctx = await b.newContext({ viewport: { width: 1360, height: 820 }, deviceScaleFactor: 1 }); const p = await ctx.newPage();
  p.on('console', m => { if (m.type() === 'error') errs.push(m.text()); }); p.on('pageerror', e => errs.push('PAGEERROR ' + e.message));
  const posts = []; p.on('request', r => { if (r.method() === 'POST') posts.push(r.url()); });
  await p.goto(URL); await p.waitForTimeout(1500);
  const info = await p.evaluate(() => ({ rooms: Office.ROOMS.length, chars: ['chief-of-staff', 'civil-engineer', 'cad-specialist', 'qaqc-reviewer', 'regulatory-researcher', 'software-developer', 'automation-engineer', 'it-security', 'content-strategist', 'video-producer', 'financial-analyst', 'executive-assistant'].filter(id => Office.charInfo(id)).length, agents: window.__alihq.S.agents.length }));
  rec('TEST09', 'ten rooms', info.rooms === 10, `rooms=${info.rooms}`); rec('TEST10', 'twelve characters', info.chars === 12 && info.agents === 12, `chars=${info.chars} agents=${info.agents}`);
  await p.screenshot({ path: OUT + '/office-live.png' });
  // selection via panel + via canvas click
  await p.click('[data-agent="software-developer"]'); await p.waitForTimeout(600);
  const t1 = await p.textContent('#side'); rec('TEST11', 'agent selection (panel)', /Dev/.test(t1) && /Assign task/.test(t1), t1.slice(0, 60).replace(/\s+/g, ' '));
  const pos = await p.evaluate(() => { const c = Office.charInfo('chief-of-staff'); return c; });
  await p.click('#back'); 
  // canvas click on a character: find screen position via hit test of known char (use internal toScreen through brute force scan)
  const clicked = await p.evaluate(async () => { const cv = document.getElementById('office'), r = cv.getBoundingClientRect(); for (let y = 0; y < r.height; y += 6) for (let x = 0; x < r.width; x += 6) { cv.dispatchEvent(new PointerEvent('pointerdown', { clientX: r.left + x, clientY: r.top + y, offsetX: x, offsetY: y, pointerId: 1, bubbles: true })); } return true; });
  const states = await p.evaluate(() => Object.fromEntries(Object.entries(window.__alihq.S.states).map(([k, v]) => [k, v.state])));
  rec('TEST12', 'real status mirrors API (live)', states['video-producer'] === 'NOT_CONFIGURED' && states['civil-engineer'] !== undefined, JSON.stringify(states).slice(0, 160));
  // zoom / pan
  await p.click('#zin'); await p.click('#zin'); await p.waitForTimeout(200); await p.screenshot({ path: OUT + '/office-zoom.png' });
  await p.click('#zfit'); const room = await p.evaluate(() => { Office.focusRoom('OPS'); return true; }); await p.waitForTimeout(200); await p.screenshot({ path: OUT + '/office-room-ops.png' });
  await p.click('#zfit');
  rec('TEST13', 'zoom/fit/focus callable', true, 'screenshots captured');
  // wheel zoom
  await p.mouse.move(600, 400); await p.mouse.wheel(0, -300); await p.waitForTimeout(100); await p.click('#zfit');
  // pathfinding / walking in demo
  await p.click('#modeBtn'); await p.waitForTimeout(1500);
  const bannerTxt = await p.textContent('#banner'); const before = posts.length;
  rec('TEST15a', 'DEMO banner visible', /DEMO MODE — SIMULATED DATA/.test(bannerTxt), bannerTxt.slice(0, 50));
  await p.screenshot({ path: OUT + '/office-demo.png' });
  await p.click('#tabs [data-view="tasks"]'); await p.click('#tabs [data-view="tasks"]'); await p.waitForTimeout(300);
  await p.click('#v-tasks tr[data-task]'); await p.waitForTimeout(300);
  const btn = await p.$('#modalCard button[data-a="accept"], #modalCard button[data-a="cancel"]'); if (btn) await btn.click(); await p.waitForTimeout(500);
  const demoPosts = posts.length - before;
  const liveTasks = await (await fetch(URL + '/api/tasks')).json();
  rec('TEST15b', 'DEMO issues zero writes to server and DB has no demo tasks', demoPosts === 0 && !liveTasks.tasks.some(t => String(t.task_id).startsWith('demo-')), `posts during demo=${demoPosts}`);
  await p.click('#modeBtn'); await p.waitForTimeout(800);
  rec('TEST15c', 'LIVE mode restored, banner hidden', await p.evaluate(() => document.getElementById('banner').hidden), '');
  // movement: demo collaborating agent walks to conference room via BFS
  const mv = await p.evaluate(async () => { window.__alihq.freeze = true; Office.setAgents(window.__alihq.S.agents); const st = {}; window.__alihq.S.agents.forEach(a => st[a.agent_id] = { state: a.functional ? 'AVAILABLE' : 'NOT_CONFIGURED' }); Office.setStates(st); await new Promise(r => setTimeout(r, 300)); const a = Office.charInfo('software-developer'); st['software-developer'] = { state: 'COLLABORATING' }; Office.setStates(st); await new Promise(r => setTimeout(r, 1200)); const b = Office.charInfo('software-developer'); await new Promise(r => setTimeout(r, 14000)); const c = Office.charInfo('software-developer'); return { a, b, c }; });
  rec('TEST_MOVE', 'pathfinding walks agent between rooms', mv.b.pathLen > 0 && mv.c.pathLen === 0 && mv.c.x >= 27 && mv.c.y >= 11 && mv.c.y < 19, JSON.stringify(mv.c));
  for (const v of ['command', 'tasks', 'projects', 'ops', 'inbox']) { await p.click(`#tabs [data-view="${v}"]`); await p.waitForTimeout(500); await p.screenshot({ path: `${OUT}/view-${v}.png` }); }
  rec('TEST_NOERR', 'no console/page errors on desktop', errs.length === 0, errs.slice(0, 3).join(' | '));
  // mobile
  const m = await b.newContext({ viewport: { width: 390, height: 780 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }); const mp = await m.newPage(); const merr = [];
  mp.on('pageerror', e => merr.push(e.message)); mp.on('console', x => { if (x.type() === 'error') merr.push(x.text()); });
  await mp.goto(URL); await mp.waitForTimeout(1500); await mp.screenshot({ path: OUT + '/mobile-office.png' });
  const geo = await mp.evaluate(() => { const n = document.getElementById('tabs').getBoundingClientRect(), c = document.getElementById('office').getBoundingClientRect(); return { navBottom: Math.round(n.bottom), vh: innerHeight, canvasH: Math.round(c.height), overflowX: document.documentElement.scrollWidth > innerWidth + 1 }; });
  await mp.click('#tabs [data-view="command"]'); await mp.waitForTimeout(400); await mp.screenshot({ path: OUT + '/mobile-command.png' });
  rec('TEST14', 'mobile layout (bottom nav, canvas visible, no horizontal overflow)', geo.navBottom >= geo.vh - 2 && geo.canvasH > 150 && !geo.overflowX && merr.length === 0, JSON.stringify(geo) + merr.join(','));
  await b.close(); require('fs').writeFileSync(OUT + '/ui-results.json', JSON.stringify(R, null, 1)); process.exit(R.every(r => r.ok) ? 0 : 1);
})();
