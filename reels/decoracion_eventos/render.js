// node render.js <framesDir> [fps]  -> escribe PNGs frame_00000.png ...
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
(async () => {
  const out = process.argv[2], fps = +(process.argv[3] || 30), dur = +(process.env.DUR || 30);
  fs.mkdirSync(out, { recursive: true });
  const b = await chromium.launch({ args: ['--no-sandbox'] });
  const p = await b.newPage({ viewport: { width: 1080, height: 1920 } });
  if (process.env.TL) await p.addInitScript(tl => { window.TL = tl; }, JSON.parse(fs.readFileSync(process.env.TL, 'utf8')));
  await p.goto('file://' + path.join(__dirname, process.env.REEL || 'reel.html'));
  await p.evaluate(() => window.ready);
  const only = process.argv[4] ? process.argv[4].split(',').map(Number) : null; // tiempos de prueba
  const frames = only ? only.map(s => Math.round(s * fps)) : [...Array(Math.round(dur * fps)).keys()];
  for (const n of frames) {
    const url = await p.evaluate(t => { window.render(t); return document.getElementById('c').toDataURL('image/png'); }, n / fps);
    fs.writeFileSync(path.join(out, `frame_${String(n).padStart(5, '0')}.png`), Buffer.from(url.split(',')[1], 'base64'));
  }
  await b.close();
})();
