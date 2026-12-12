// Browser test of owner login/logout against a REAL server with an owner password. Run: node tests/ui_login_check.js [outdir]
const { chromium } = require('playwright'); const { spawn, spawnSync } = require('child_process'); const fs = require('fs'), os = require('os'), path = require('path');
const out = process.argv[2] || path.join(__dirname, '..', 'docs', 'media'); const PORT = 8812, URL = `http://127.0.0.1:${PORT}`;
const home = fs.mkdtempSync(path.join(os.tmpdir(), 'alihq-login-')); const env = { ...process.env, ALIHQ_HOME: home, PYTHONPATH: path.join(__dirname, '..') };
const pwf = path.join(home, 'pw.txt'); fs.writeFileSync(pwf, 'correct horse battery staple');
const root = path.join(__dirname, '..');
let r = spawnSync('python3', ['-m', 'hq', 'set-password'], { cwd: root, env: { ...env, ALIHQ_NEW_PASSWORD_FILE: pwf } }); if (r.status) { console.log(r.stderr + ''); process.exit(1); }
const srv = spawn('python3', ['-m', 'hq', 'serve', '--port', String(PORT)], { cwd: root, env, stdio: 'ignore' });
const res = []; const ck = (n, ok, d = '') => { res.push(ok); console.log((ok ? 'PASS ' : 'FAIL ') + n + (d ? ' :: ' + d : '')); };
(async () => {
  for (let i = 0; i < 50; i++) { try { if ((await fetch(URL + '/api/health')).ok) break; } catch (e) {} await new Promise(r => setTimeout(r, 200)); }
  const b = await chromium.launch(); const p = await (await b.newContext({ viewport: { width: 1280, height: 800 } })).newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  ck('LOGIN01 API without cookie -> 401', (await fetch(URL + '/api/overview', { headers: { 'X-ALIHQ': '1' } })).status === 401);
  await p.goto(URL); await p.waitForSelector('#lf', { timeout: 8000 }); ck('LOGIN02 login modal shown, locked', true);
  await p.screenshot({ path: path.join(out, '15-login.png') });
  await p.fill('#lf input[name=password]', 'wrong password!!'); await p.click('#lf button'); await p.waitForFunction(() => /invalid|incorrect|failed|wrong/i.test(document.querySelector('#modalCard').innerText), null, { timeout: 5000 }).then(() => ck('LOGIN03 wrong password rejected', true), () => ck('LOGIN03 wrong password rejected', false, 'no error text'));
  await p.fill('#lf input[name=password]', 'correct horse battery staple'); await p.click('#lf button'); await p.waitForSelector('#modal', { state: 'hidden', timeout: 8000 }).then(() => ck('LOGIN04 correct password -> app unlocked', true), () => ck('LOGIN04 correct password -> app unlocked', false));
  await p.waitForSelector('canvas', { timeout: 5000 }); const cookies = await p.context().cookies(); const c = cookies.find(x => x.name === 'alihq_sid');
  ck('LOGIN05 session cookie HttpOnly+SameSite=Strict', !!c && c.httpOnly && c.sameSite === 'Strict', JSON.stringify(c && { h: c.httpOnly, s: c.sameSite }));
  await p.screenshot({ path: path.join(out, '16-after-login.png') });
  await p.click('#logoutBtn'); await p.waitForSelector('#lf', { timeout: 5000 }).then(() => ck('LOGIN06 logout -> login shown', true), () => ck('LOGIN06 logout -> login shown', false));
  const st = await p.evaluate(async () => { const r = await fetch('/api/overview'); return r.status + ' ' + (await r.text()).slice(0, 600); }); ck('LOGIN07 after logout API -> 401', st.startsWith('401'), st);
  ck('LOGIN08 no JS errors', errs.length === 0, errs.join('|')); await b.close(); srv.kill(); process.exit(res.every(Boolean) ? 0 : 1);
})().catch(e => { console.log('ERR', e.message); srv.kill(); process.exit(1); });
