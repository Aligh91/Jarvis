/* ALI HQ isometric office (Canvas 2D, no dependencies). Original procedural art - no third-party assets.
   Characters are driven ONLY by the agent state passed in via Office.setStates(); decorative motion
   (walking, idle bob) is never used to imply work: a status badge always shows the real state. */
(function () {
  const TW = 32, TH = 16, W = 38, H = 30, WALL = 18;
  const OX = H * TW / 2 + 40, OY = 70;
  const CX = OX + (W - H) * TW / 4, CY = OY + (W + H) * TH / 4 - 9;
  const P = (x, y, z = 0) => ({ x: OX + (x - y) * TW / 2, y: OY + (x + y) * TH / 2 - z });
  const inv = (sx, sy) => { const a = (sx - OX) / (TW / 2), b = (sy - OY) / (TH / 2); return { x: (a + b) / 2, y: (b - a) / 2 }; };

  const ROOMS = [
    { id: 'CEO', short: 'CEO Office', name: 'CEO Office', x: 0, y: 0, w: 9, h: 8, door: 'S', floor: '#3b3350', dept: null },
    { id: 'EXEC', short: 'Executive Mgmt', name: 'Executive Management', x: 9, y: 0, w: 9, h: 8, door: 'S', floor: '#2f3b57', dept: 'EXECUTIVE' },
    { id: 'CIVIL', short: 'Civil Engineering', name: 'Civil Engineering', x: 18, y: 0, w: 9, h: 8, door: 'S', floor: '#2c4a45', dept: 'ENGINEERING' },
    { id: 'CAD', short: 'CAD & Design', name: 'CAD & Design Studio', x: 27, y: 0, w: 9, h: 8, door: 'S', floor: '#4a3f2a', dept: 'ENGINEERING' },
    { id: 'TECH', short: 'Technology Lab', name: 'Technology Lab', x: 0, y: 11, w: 9, h: 8, door: 'N', floor: '#2a3f55', dept: 'TECHNOLOGY' },
    { id: 'CREATIVE', short: 'Creative Studio', name: 'Creative Production Studio', x: 9, y: 11, w: 9, h: 8, door: 'N', floor: '#4d3248', dept: 'CREATIVE' },
    { id: 'FINANCE', short: 'Finance & Admin', name: 'Finance & Administration', x: 18, y: 11, w: 9, h: 8, door: 'N', floor: '#33463a', dept: 'ADMIN' },
    { id: 'CONF', short: 'Conference', name: 'Conference Room', x: 27, y: 11, w: 9, h: 8, door: 'N', floor: '#3a3a46', dept: null },
    { id: 'BREAK', short: 'Break Room & Gaming', name: 'Break Room & Gaming', x: 0, y: 22, w: 18, h: 8, door: 'N', floor: '#4b3a33', dept: null },
    { id: 'OPS', short: 'Server & Ops Control', name: 'Server & Operations Control', x: 18, y: 22, w: 18, h: 8, door: 'N', floor: '#22303a', dept: null },
  ];
  const R = Object.fromEntries(ROOMS.map(r => [r.id, r]));
  const doorTile = r => ({ x: r.x + (r.w >> 1), y: r.door === 'S' ? r.y + r.h - 1 : r.y });
  const abs = (r, lx, ly) => ({ x: r.x + lx, y: r.y + ly });

  // desks: [lx, ly] desk top-left (2x1). seat = (lx, ly-1) facing camera.
  const DESKS = {
    CEO: [[3, 2, 3]], EXEC: [[2, 2], [5, 2]], CIVIL: [[1, 2], [4, 2], [7, 2]], CAD: [[1, 2], [4, 2]],
    TECH: [[1, 2], [4, 2], [7, 2]], CREATIVE: [[1, 2], [4, 2]], FINANCE: [[1, 2], [4, 2]], OPS: [[1, 2]],
  };
  const CONF_SEATS = [[2, 2], [4, 2], [6, 2], [2, 5], [4, 5], [6, 5], [1, 3], [7, 4]];
  const BREAK_SPOTS = [[3, 4], [5, 4], [8, 3], [10, 3], [12, 5], [14, 5], [4, 6], [9, 6], [13, 3], [16, 4], [7, 5], [11, 6]];

  // ---- static layout: furniture list + blocked tiles + wall edges ---------------------------
  const blocked = new Set(), walls = new Map(), furn = [];
  const key = (x, y) => x + ',' + y;
  function addF(f) { furn.push(f); if (!f.walk) for (let i = 0; i < f.w; i++) for (let j = 0; j < f.h; j++) blocked.add(key(f.x + i, f.y + j)); }
  function box(r, lx, ly, w, h, z, color, extra = {}) { addF({ kind: 'box', x: r.x + lx, y: r.y + ly, w, h, z, color, ...extra }); }
  ROOMS.forEach(r => {
    const d = doorTile(r);
    for (let i = 0; i < r.w; i++) for (let j = 0; j < r.h; j++) {
      const x = r.x + i, y = r.y + j;
      if (j === 0) walls.set(key(x, y) + 'N', !(r.door === 'N' && x === d.x));
      if (i === 0) walls.set(key(x, y) + 'W', true);
      if (j === r.h - 1) walls.set(key(x, y) + 'S', !(r.door === 'S' && x === d.x));
      if (i === r.w - 1) walls.set(key(x, y) + 'E', true);
    }
  });
  const deskSeats = {};
  Object.entries(DESKS).forEach(([rid, list]) => {
    const r = R[rid]; deskSeats[rid] = [];
    list.forEach(([lx, ly, w]) => {
      box(r, lx, ly, w || 2, 1, 9, '#8a6a46', { desk: true, room: rid, idx: deskSeats[rid].length });
      deskSeats[rid].push(abs(r, lx, ly - 1));
      furn.push({ kind: 'chair', x: r.x + lx, y: r.y + ly - 1, w: 1, h: 1, walk: true });
    });
  });
  // room dressing (static, decorative)
  const dress = (rid, lx, ly, w, h, z, c, e) => box(R[rid], lx, ly, w, h, z, c, e);
  dress('CEO', 1, 5, 3, 1, 7, '#5b4b7a'); dress('CEO', 7, 1, 1, 1, 12, '#2f6b3a', { plant: 1 });
  dress('EXEC', 2, 5, 5, 1, 6, '#456', {}); dress('EXEC', 8, 1, 1, 1, 12, '#2f6b3a', { plant: 1 });
  dress('CIVIL', 2, 5, 2, 1, 5, '#cdd7d4', { sheet: 1 }); dress('CIVIL', 5, 5, 2, 1, 5, '#cdd7d4', { sheet: 1 });
  dress('CAD', 6, 4, 2, 1, 5, '#d9d2c2', { sheet: 1 }); dress('CAD', 2, 5, 2, 1, 5, '#d9d2c2', { sheet: 1 });
  dress('TECH', 1, 5, 7, 1, 8, '#35506b'); dress('TECH', 8, 6, 1, 1, 12, '#2f6b3a', { plant: 1 });
  dress('CREATIVE', 6, 3, 1, 1, 26, '#222', { cam: 1 }); dress('CREATIVE', 7, 5, 1, 1, 26, '#222', { cam: 1 }); dress('CREATIVE', 2, 5, 3, 1, 8, '#6a3a62');
  dress('FINANCE', 7, 2, 1, 2, 22, '#7b8794', { cabinet: 1 }); dress('FINANCE', 1, 5, 4, 1, 7, '#54705e');
  // conference table
  dress('CONF', 2, 3, 5, 2, 9, '#7a5a3a', { table: 1 });
  // break room
  [[2, 1], [4, 1], [6, 1]].forEach(([a, b]) => dress('BREAK', a, b, 1, 1, 30, '#b03a5a', { arcade: 1 }));
  dress('BREAK', 14, 1, 2, 1, 18, '#5a3a2a', { coffee: 1 }); dress('BREAK', 9, 5, 3, 1, 8, '#3a5a8a', { sofa: 1 }); dress('BREAK', 2, 6, 3, 1, 8, '#8a3a3a', { sofa: 1 });
  // ops racks
  for (let i = 0; i < 6; i++) dress('OPS', 6 + i * 2, 1, 1, 1, 38, '#2a2f38', { rack: 1, i });
  dress('OPS', 12, 5, 4, 1, 8, '#394553');

  // ---- walkability / BFS ------------------------------------------------------------------------
  const isCorr = (x, y) => (y >= 8 && y <= 10) || (y >= 19 && y <= 21) || (x >= 36 && y >= 8 && y <= 21);
  function walkable(x, y) {
    if (x < 0 || y < 0 || x >= W || y >= H) return false;
    if (blocked.has(key(x, y))) return false;
    return ROOMS.some(r => x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h) || isCorr(x, y);
  }
  function edgeBlocked(x, y, nx, ny) {
    if (nx === x + 1) return walls.get(key(x, y) + 'E') || walls.get(key(nx, ny) + 'W');
    if (nx === x - 1) return walls.get(key(x, y) + 'W') || walls.get(key(nx, ny) + 'E');
    if (ny === y + 1) return walls.get(key(x, y) + 'S') || walls.get(key(nx, ny) + 'N');
    return walls.get(key(x, y) + 'N') || walls.get(key(nx, ny) + 'S');
  }
  function bfs(a, b) {
    const s = key(a.x, a.y), t = key(b.x, b.y); if (s === t) return [];
    const prev = new Map([[s, null]]), q = [[a.x, a.y]];
    for (let i = 0; i < q.length; i++) {
      const [x, y] = q[i];
      for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const nx = x + dx, ny = y + dy, k = key(nx, ny);
        if (prev.has(k)) continue;
        const goal = k === t;
        if (!goal && !walkable(nx, ny)) continue;
        if (edgeBlocked(x, y, nx, ny)) continue;
        prev.set(k, key(x, y));
        if (goal) { const path = []; let c = k; while (c && c !== s) { const [px, py] = c.split(',').map(Number); path.unshift({ x: px, y: py }); c = prev.get(c); } return path; }
        q.push([nx, ny]);
      }
    }
    return null;
  }

  // ---- state model ----------------------------------------------------------------------------------
  const STATE_STYLE = {
    AVAILABLE: ['#6ee7a8', '●', 'Available'], WORKING: ['#60a5fa', '⚙', 'Working'], COLLABORATING: ['#a78bfa', '⇄', 'Collaborating'],
    WAITING_FOR_APPROVAL: ['#facc15', '!', 'Waiting for approval'], BLOCKED: ['#fb923c', '■', 'Blocked'], FAILED: ['#ef4444', '✕', 'Failed'],
    COMPLETED: ['#34d399', '✓', 'Completed / awaiting review'], OFFLINE: ['#6b7280', '○', 'Offline'], NOT_CONFIGURED: ['#6b7280', '–', 'Not configured'],
    WAITING_FOR_PC: ['#94a3b8', 'z', 'Waiting for PC'],
  };
  const chars = new Map();
  let agentsList = [], states = {}, selected = null, selectedRoom = null, hover = null, filterFn = () => true, wallData = {}, demo = false;
  const cam = { x: 0, y: 0, z: 1 };
  let canvas, ctx, dpr = 1, vw = 0, vh = 0, lastT = 0, onSelect = () => {}, onRoom = () => {};

  function targetFor(a, st, idx) {
    const home = R[a.visual.home_room];
    const seat = (deskSeats[home.id] || [])[a.visual.desk_index] || doorTile(home);
    const s = st.state;
    if (s === 'COLLABORATING') { const c = CONF_SEATS[idx % CONF_SEATS.length]; return { tile: abs(R.CONF, c[0], c[1]), sit: false, room: 'CONF' }; }
    if (s === 'AVAILABLE') { const c = BREAK_SPOTS[idx % BREAK_SPOTS.length]; return { tile: abs(R.BREAK, c[0], c[1]), sit: false, room: 'BREAK' }; }
    const sitting = s === 'WORKING' || s === 'WAITING_FOR_APPROVAL' || s === 'BLOCKED' || s === 'WAITING_FOR_PC';
    return { tile: seat, sit: sitting, room: home.id };
  }

  function setAgents(list) {
    agentsList = list;
    list.forEach((a, i) => {
      if (chars.has(a.agent_id)) return;
      const home = R[a.visual.home_room], seat = (deskSeats[home.id] || [])[a.visual.desk_index] || doorTile(home);
      chars.set(a.agent_id, { id: a.agent_id, a, idx: i, x: seat.x, y: seat.y, path: [], target: key(seat.x, seat.y), sit: false, face: 1, phase: Math.random() * 6, state: 'NOT_CONFIGURED', env: null });
    });
  }
  function setStates(st) {
    states = st;
    agentsList.forEach((a, i) => {
      const c = chars.get(a.agent_id), s = st[a.agent_id] || { state: 'NOT_CONFIGURED' };
      c.state = s.state; c.env = s.env || null; c.subs = s.active_subagents || 0;
      const t = targetFor(a, s, i), k = key(t.tile.x, t.tile.y);
      c.wantSit = t.sit;
      if (k !== c.target) {
        c.target = k; c.sit = false;
        const from = { x: Math.round(c.x), y: Math.round(c.y) }, p = bfs(from, t.tile);
        c.path = p || [{ x: t.tile.x, y: t.tile.y }];
      }
    });
  }
  function step(dt) {
    chars.forEach(c => {
      c.phase += dt * 6;
      if (c.path.length) {
        c.sit = false; const n = c.path[0], dx = n.x - c.x, dy = n.y - c.y, d = Math.hypot(dx, dy), sp = 3.2 * dt;
        if (d <= sp) { c.x = n.x; c.y = n.y; c.path.shift(); } else { c.x += dx / d * sp; c.y += dy / d * sp; }
        if (Math.abs(dx - dy) > 0.01) c.face = (dx - dy) >= 0 ? 1 : -1;
        c.walking = true;
      } else { c.walking = false; c.sit = !!c.wantSit; }
    });
  }

  // ---- drawing ---------------------------------------------------------------------------------------------
  const shade = (hex, f) => { const n = parseInt(hex.slice(1), 16), r = Math.max(0, Math.min(255, (n >> 16) * f)), g = Math.max(0, Math.min(255, ((n >> 8) & 255) * f)), b = Math.max(0, Math.min(255, (n & 255) * f)); return `rgb(${r | 0},${g | 0},${b | 0})`; };
  function poly(pts, fill, stroke) { ctx.beginPath(); pts.forEach((p, i) => i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)); ctx.closePath(); if (fill) { ctx.fillStyle = fill; ctx.fill(); } if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = 1; ctx.stroke(); } }
  function drawBox(x, y, w, h, z, c, z0 = 0) {
    const t = [P(x, y, z + z0), P(x + w, y, z + z0), P(x + w, y + h, z + z0), P(x, y + h, z + z0)];
    poly([P(x, y + h, z0), P(x + w, y + h, z0), t[2], t[3]], shade(c, .8));
    poly([P(x + w, y, z0), P(x + w, y + h, z0), t[2], t[1]], shade(c, .62));
    poly(t, c, 'rgba(0,0,0,.25)');
  }
  let floorCache = null;
  function renderFloor() {
    const oc = document.createElement('canvas'); oc.width = (W + H) * TW / 2 + 120; oc.height = (W + H) * TH / 2 + 160;
    const g = oc.getContext('2d'), keep = ctx; ctx = g;
    ctx.fillStyle = 'rgba(0,0,0,0)';
    for (let s = 0; s < W + H; s++) for (let x = 0; x < W; x++) {
      const y = s - x; if (y < 0 || y >= H) continue;
      const room = ROOMS.find(r => x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h);
      const corridor = isCorr(x, y);
      if (!room && !corridor) continue;
      const base = room ? room.floor : '#262b36', f = ((x + y) & 1) ? 1 : 1.08;
      poly([P(x, y), P(x + 1, y), P(x + 1, y + 1), P(x, y + 1)], shade(base, f), 'rgba(0,0,0,.12)');
    }
    ROOMS.forEach(r => {   // rugs + soft ceiling-light pool
      const m = r.id === 'BREAK' || r.id === 'OPS' ? 3 : 2, x0 = r.x + m, y0 = r.y + 3, w = r.w - 2 * m, h = r.h - 5;
      if (r.id === 'CONF' || r.id === 'CEO' || r.id === 'BREAK') {
        const q = [P(x0, y0), P(x0 + w, y0), P(x0 + w, y0 + h), P(x0, y0 + h)];
        poly(q, shade(r.floor, 1.35), 'rgba(255,255,255,.12)');
        const i2 = [P(x0 + .4, y0 + .4), P(x0 + w - .4, y0 + .4), P(x0 + w - .4, y0 + h - .4), P(x0 + .4, y0 + h - .4)]; poly(i2, null, 'rgba(255,255,255,.18)');
      }
      const c = P(r.x + r.w / 2, r.y + r.h / 2), g = ctx.createRadialGradient(c.x, c.y, 4, c.x, c.y, r.w * 11);
      g.addColorStop(0, 'rgba(255,244,214,.10)'); g.addColorStop(1, 'rgba(255,244,214,0)'); ctx.fillStyle = g; ctx.beginPath(); ctx.ellipse(c.x, c.y, r.w * 12, r.w * 6, 0, 0, 7); ctx.fill();
      const d = doorTile(r), dm = [P(d.x, d.y), P(d.x + 1, d.y), P(d.x + 1, d.y + 1), P(d.x, d.y + 1)]; poly(dm, 'rgba(250,204,21,.18)', 'rgba(250,204,21,.45)');   // door mat
    });
    ctx = keep; floorCache = oc;
  }
  function wallScreen(x, y, side, topZ, fn) {   // draw on a wall plane; u = px along wall, v = px DOWN from topZ (text reads correctly)
    ctx.save(); const o = P(x, y, topZ);
    if (side === 'N') ctx.transform(.5, .25, 0, 1, o.x, o.y); else ctx.transform(-.5, .25, 0, 1, o.x, o.y);
    fn(); ctx.restore();
  }
  function drawWallItems(items) {
    items.forEach(it => {
      const { x, y, side, low } = it, h = low ? 7 : WALL;
      let a, b;
      if (side === 'N') { a = P(x, y); b = P(x + 1, y); } else if (side === 'W') { a = P(x, y); b = P(x, y + 1); } else if (side === 'S') { a = P(x, y + 1); b = P(x + 1, y + 1); } else { a = P(x + 1, y); b = P(x + 1, y + 1); }
      const col = side === 'N' || side === 'S' ? '#4a5266' : '#3b4152';
      poly([a, b, { x: b.x, y: b.y - h }, { x: a.x, y: a.y - h }], low ? '#3a4152' : col, 'rgba(0,0,0,.35)');
    });
  }
  function drawFurn(f) {
    if (f.kind === 'chair') {
      const p = P(f.x + .5, f.y + .5);
      ctx.fillStyle = 'rgba(0,0,0,.25)'; ctx.beginPath(); ctx.ellipse(p.x, p.y + 4, 8, 3.5, 0, 0, 7); ctx.fill();
      drawBox(f.x + .22, f.y + .22, .56, .56, 5, '#3a4256', 3);         // seat
      drawBox(f.x + .22, f.y + .18, .56, .1, 12, '#2c3345', 6);          // backrest (north side, behind sitter)
      ctx.fillStyle = '#20252f'; ctx.fillRect(p.x - 1, p.y + 1, 2, 4); return;
    }
    if (f.kind !== 'box') return;
    drawBox(f.x, f.y, f.w, f.h, f.z, f.color);
    const top = (dx, dy, z) => P(f.x + dx, f.y + dy, f.z + (z || 0));
    if (f.desk) {                             // keyboard + mug (static dressing)
      const k = top(.35, .72); ctx.fillStyle = '#c9ced8'; poly([{ x: k.x - 6, y: k.y }, { x: k.x, y: k.y - 3 }, { x: k.x + 6, y: k.y }, { x: k.x, y: k.y + 3 }], '#c9ced8', 'rgba(0,0,0,.35)');
      const m = top(f.w - .45, .5); ctx.fillStyle = '#f2f2f2'; ctx.fillRect(m.x - 2, m.y - 5, 4, 5); ctx.fillStyle = '#7b4a2a'; ctx.fillRect(m.x - 2, m.y - 5, 4, 1.5);
    }
    if (f.desk) {                             // monitor + chair-side glow reflects REAL state only
      const a = agentsList.find(a => a.visual.home_room === f.room && a.visual.desk_index === f.idx), st = a ? (states[a.agent_id] || {}).state : null;
      const on = st === 'WORKING' || st === 'COLLABORATING';
      const p = top(.5, .35); ctx.fillStyle = '#10141c'; ctx.fillRect(p.x - 9, p.y - 13, 18, 13);
      ctx.fillStyle = on ? '#4fc3ff' : (a && a.functional ? '#243044' : '#15181f'); ctx.fillRect(p.x - 7, p.y - 11, 14, 9);
      if (f.w === 3) { const q = top(2, .35); ctx.fillStyle = '#10141c'; ctx.fillRect(q.x - 9, q.y - 13, 18, 13); ctx.fillStyle = '#243044'; ctx.fillRect(q.x - 7, q.y - 11, 14, 9); }
    }
    if (f.plant) { const p = top(.5, .5); ctx.fillStyle = '#3aa655'; ctx.beginPath(); ctx.arc(p.x, p.y - 6, 8, 0, 7); ctx.fill(); ctx.fillStyle = '#2d8a43'; ctx.beginPath(); ctx.arc(p.x - 4, p.y - 9, 5, 0, 7); ctx.fill(); }
    if (f.arcade) { const p = top(.5, .5); ctx.fillStyle = '#67e8f9'; ctx.fillRect(p.x - 5, p.y + 8, 10, 7); }
    if (f.rack) { const p = P(f.x + .5, f.y + 1, 0); for (let i = 0; i < 6; i++) { ctx.fillStyle = (wallData.rackLeds || [])[f.i] === false ? '#555' : (i % 3 ? '#4ade80' : '#334155'); ctx.fillRect(p.x - 4 + (i % 2) * 5, p.y - 30 + Math.floor(i / 2) * 7, 3, 2); } }
    if (f.cam) { const p = top(.5, .5); ctx.fillStyle = '#9aa'; ctx.fillRect(p.x - 5, p.y - 4, 10, 6); }
    if (f.table) { for (let i = 0; i < 5; i++) { const p = P(f.x + .5 + i, f.y + .5, 9); ctx.fillStyle = '#d4c4a4'; ctx.fillRect(p.x - 3, p.y - 1, 6, 3); } }
    if (f.sheet) { const p = top(.5, .5); ctx.fillStyle = '#7aa'; ctx.fillRect(p.x - 6, p.y - 1, 12, 3); }
  }
  function hashN(str) { let h = 0; for (const ch of str) h = (h * 31 + ch.charCodeAt(0)) >>> 0; return h; }
  function drawChar(c) {
    const p = P(c.x + .5, c.y + .5), st = STATE_STYLE[c.state] || STATE_STYLE.OFFLINE, a = c.a, S = 1.3;
    const dim = c.state === 'OFFLINE' ? .4 : c.state === 'NOT_CONFIGURED' ? .5 : 1, match = filterFn(a, c), v = a.visual, grey = c.state === 'NOT_CONFIGURED';
    const style = hashN(a.agent_id) % 4;                                  // hair style 0 short,1 long,2 cap,3 bun
    ctx.save(); ctx.globalAlpha = (match ? 1 : .18) * dim;
    ctx.fillStyle = 'rgba(0,0,0,.3)'; ctx.beginPath(); ctx.ellipse(p.x, p.y + 3, 9 * S, 3.8 * S, 0, 0, 7); ctx.fill();
    if (selected === c.id || hover === c.id) { ctx.strokeStyle = '#fff'; ctx.lineWidth = 2; ctx.beginPath(); ctx.ellipse(p.x, p.y + 3, 12 * S, 5 * S, 0, 0, 7); ctx.stroke(); }
    if (grey) { ctx.setLineDash([3, 3]); ctx.strokeStyle = '#9ca3af'; ctx.beginPath(); ctx.ellipse(p.x, p.y + 3, 11 * S, 4.6 * S, 0, 0, 7); ctx.stroke(); ctx.setLineDash([]); }
    ctx.translate(p.x, p.y + 2 - (c.walking ? Math.abs(Math.sin(c.phase)) * 1.6 : 0)); ctx.scale(S, S);   // feet at origin
    const body = grey ? '#6b7280' : v.color, skin = grey ? '#9ca3af' : v.skin, hair = grey ? '#4b5563' : v.hair, sit = c.sit ? 6 : 0, f = c.face;
    const R = (x, y, w, h, col) => { ctx.fillStyle = col; ctx.fillRect(x, y, w, h); };
    const sw = c.walking ? Math.sin(c.phase) * 2.2 : 0;
    ctx.lineWidth = .8; ctx.strokeStyle = 'rgba(8,10,16,.85)';
    if (!c.sit) { R(-4 + sw * .4, -9, 3.2, 8, '#2a3350'); R(.8 - sw * .4, -9, 3.2, 8, '#2a3350'); R(-4.4 + sw * .4, -1.6, 4, 2, '#12151c'); R(.4 - sw * .4, -1.6, 4, 2, '#12151c'); }
    R(-5, -19 + sit, 10, 11, body); R(-5, -19 + sit, 10, 2, shade(body, 1.2));                  // torso + shoulder highlight
    R(-7, -18 + sit, 2.2, 8, shade(body, .72)); R(4.8, -18 + sit, 2.2, 8, shade(body, .72));
    R(-7, -10.5 + sit, 2.2, 2, skin); R(4.8, -10.5 + sit, 2.2, 2, skin);                       // hands
    R(-1.3, -20.6 + sit, 2.6, 2, shade(skin, .85));                                            // neck
    ctx.strokeRect(-5, -19 + sit, 10, 11);
    R(-4.5, -29 + sit, 9, 9, skin); ctx.strokeRect(-4.5, -29 + sit, 9, 9);                      // head
    R(-4.7, -30 + sit, 9.4, 3.2, hair);
    if (style === 0) R(-4.7, -29 + sit, 2, 5, hair);
    if (style === 1) { R(-5.2, -29 + sit, 2.4, 11, hair); R(2.8, -29 + sit, 2.4, 11, hair); }
    if (style === 2) { R(-5.4, -31.5 + sit, 10.8, 3.4, body); R(f > 0 ? 1 : -7, -29 + sit, 6, 1.4, shade(body, .7)); }
    if (style === 3) { R(-2, -33 + sit, 4, 3.5, hair); }
    R(-2.4 + (f > 0 ? 1 : 0), -25 + sit, 1.4, 1.8, '#10131a'); R(1.1 + (f > 0 ? 1 : 0), -25 + sit, 1.4, 1.8, '#10131a');   // eyes
    R(-1 + (f > 0 ? 1 : 0), -22.2 + sit, 2.4, .8, shade(skin, .6));                              // mouth
    if (v.color && !grey && (a.department === 'EXECUTIVE')) R(-.8, -18 + sit, 1.6, 6, '#e11d48');   // tie
    ctx.restore(); ctx.save(); ctx.globalAlpha = (match ? 1 : .18) * dim;
    // status badge + name chip: REAL state, never decorative
    const top = p.y + 2 - (38 - (c.sit ? 6 : 0)) * S, bx = p.x, by = top - 6;
    ctx.fillStyle = st[0]; ctx.beginPath(); ctx.arc(bx, by, 7.5, 0, 7); ctx.fill(); ctx.strokeStyle = 'rgba(0,0,0,.7)'; ctx.lineWidth = 1.2; ctx.stroke();
    ctx.fillStyle = '#0b0f17'; ctx.font = 'bold 9px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(st[1], bx, by + .5);
    if (c.env) { ctx.fillStyle = c.env === 'cloud' ? '#7dd3fc' : '#fde68a'; ctx.font = 'bold 6px sans-serif'; ctx.fillText(c.env === 'cloud' ? 'CLOUD' : 'LOCAL', bx, by - 11); }
    if (cam.z >= .75 || selected === c.id || hover === c.id) {
      ctx.font = '700 8px sans-serif'; const w = ctx.measureText(a.name).width + 8;
      ctx.fillStyle = 'rgba(10,14,22,.78)'; ctx.beginPath(); ctx.roundRect(p.x - w / 2, p.y + 8, w, 11, 4); ctx.fill();
      ctx.strokeStyle = v.color; ctx.lineWidth = 1; ctx.stroke(); ctx.fillStyle = '#eef2fa'; ctx.fillText(a.name, p.x, p.y + 13.8);
    }
    ctx.restore();
  }
  function drawRoomLabels() {
    ROOMS.forEach(r => {
      const p = P(r.x + 1.2, r.y + .2, WALL + 4), sel = selectedRoom === r.id;
      ctx.save(); ctx.font = '700 9px sans-serif'; ctx.textAlign = 'left'; ctx.fillStyle = sel ? '#fff' : 'rgba(230,236,248,.85)';
      ctx.strokeStyle = 'rgba(0,0,0,.6)'; ctx.lineWidth = 3; ctx.transform(1, .5, 0, 1, 0, 0); const q = { x: p.x, y: p.y - p.x * .5 };
      ctx.strokeText(r.short.toUpperCase(), q.x, q.y); ctx.fillText(r.short.toUpperCase(), q.x, q.y); ctx.restore();
    });
  }
  function drawWindows() {
    ROOMS.forEach(r => { if (r.id === 'OPS' || r.id === 'CONF') return;
      for (let k = 0; k < 2; k++) wallScreen(r.x, r.y + 1.3 + k * 3.4, 'W', 15, () => {
        const g = ctx.createLinearGradient(0, 0, 0, 10); g.addColorStop(0, '#9fd2ff'); g.addColorStop(1, '#2e5b9a'); ctx.fillStyle = g; ctx.fillRect(2, 0, 40, 10);
        ctx.strokeStyle = '#d7dde8'; ctx.lineWidth = 1; ctx.strokeRect(2, 0, 40, 10); ctx.beginPath(); ctx.moveTo(22, 0); ctx.lineTo(22, 10); ctx.stroke();
      }); });
  }
  function drawWallScreens() {
    const mk = (rid, lx, label, lines, ok = true) => {
      const r = R[rid];
      wallScreen(r.x + lx, r.y, 'N', 15, () => {
        ctx.fillStyle = '#0c1220'; ctx.fillRect(0, 0, 62, 11); ctx.strokeStyle = ok ? '#3b82f6' : '#6b7280'; ctx.lineWidth = .8; ctx.strokeRect(0, 0, 62, 11);
        ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic'; ctx.fillStyle = '#9cc3ff'; ctx.font = 'bold 4.6px sans-serif'; ctx.fillText(label, 2, 4.6);
        ctx.fillStyle = '#cbd5e1'; ctx.font = '4.2px sans-serif'; lines.forEach((l, i) => ctx.fillText(l, 2, 7.6 + i * 2.8));
      });
    };
    const o = wallData.overview;
    if (o) {
      mk('CEO', 1, demo ? 'DEMO DATA' : 'COMMAND', [`pending ${o.tasks_pending}`, `running ${o.concurrency.running}/${o.concurrency.limit}`]);
      mk('CEO', 5, 'APPROVALS', [`${o.approvals_pending} waiting`]);
      mk('OPS', 1, 'WORKERS', o.workers.slice(0, 2).map(w => `${w.worker_id.slice(0, 9)} ${w.status}`));
      mk('OPS', 5, 'SYSTEM', [wallData.sys ? `cpu ${fmt(wallData.sys.cpu_pct)} ram ${fmt(wallData.sys.ram_pct)}` : 'n/a', wallData.sys && wallData.sys.gpu_name ? 'gpu ' + fmt(wallData.sys.gpu) : 'gpu n/a']);
    }
    mk('EXEC', 3, 'BOARD', ['tasks by status'], true); mk('CIVIL', 3, 'SITE PLAN', ['(decor)'], false); mk('CAD', 3, 'DWG VIEW', ['(decor)'], false);
    mk('TECH', 3, 'CODE', ['(decor)'], false); mk('CREATIVE', 3, 'TIMELINE', ['(decor)'], false); mk('FINANCE', 3, 'LEDGER', ['(decor)'], false); mk('CONF', 3, 'PRESENT', ['(decor)'], false);
  }
  const fmt = m => (m && m.value != null) ? Math.round(m.value) + '%' : 'n/a';

  function frame(t) {
    const dt = Math.min(.05, (t - lastT) / 1000 || 0); lastT = t; step(dt);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, vw, vh);
    ctx.fillStyle = getComputedStyle(document.body).getPropertyValue('--bg-canvas') || '#0b0f17'; ctx.fillRect(0, 0, vw, vh);
    ctx.save(); ctx.translate(vw / 2 + cam.x, vh / 2 + cam.y); ctx.scale(cam.z, cam.z); ctx.translate(-CX, -CY);
    if (!floorCache) renderFloor(); ctx.drawImage(floorCache, 0, 0);
    if (selectedRoom) { const r = R[selectedRoom]; poly([P(r.x, r.y), P(r.x + r.w, r.y), P(r.x + r.w, r.y + r.h), P(r.x, r.y + r.h)], 'rgba(255,255,255,.08)', 'rgba(255,255,255,.7)'); }
    const items = [];
    walls.forEach((on, k) => { if (!on) return; const side = k.slice(-1), [x, y] = k.slice(0, -1).split(',').map(Number); const low = side === 'S' || side === 'E'; items.push({ d: x + y + (side === 'S' ? 1 : side === 'E' ? 1.5 : 0) + (low ? .2 : -.3), wall: { x, y, side, low } }); });
    furn.forEach(f => items.push({ d: f.x + f.w / 2 + f.y + f.h / 2, f }));
    chars.forEach(c => items.push({ d: c.x + c.y + 1.02, c }));
    items.sort((a, b) => a.d - b.d);
    let wbatch = [];
    items.forEach(i => { if (i.wall) drawWallItems([i.wall]); else if (i.f) drawFurn(i.f); else drawChar(i.c); });
    drawWindows(); drawWallScreens(); drawRoomLabels();
    ctx.restore();
    requestAnimationFrame(frame);
  }

  // ---- camera & input -------------------------------------------------------------------------------------------
  function toWorld(sx, sy) {
    const x = (sx - vw / 2 - cam.x) / cam.z + CX, y = (sy - vh / 2 - cam.y) / cam.z + CY;
    return { x, y };
  }
  function hit(sx, sy) {
    const w = toWorld(sx, sy); let best = null, bd = 1e9;
    chars.forEach(c => { const p = P(c.x + .5, c.y + .5); const d = Math.hypot(w.x - p.x, (w.y - (p.y - 16)) * .8); if (d < 14 && d < bd) { bd = d; best = c.id; } });
    if (best) return { agent: best };
    const t = inv(w.x, w.y), room = ROOMS.find(r => t.x >= r.x && t.x < r.x + r.w && t.y >= r.y && t.y < r.y + r.h);
    return room ? { room: room.id } : {};
  }
  function fit(rect) {
    const wW = (W + H) * TW / 2, wH = (W + H) * TH / 2 + 60; const z = Math.min(vw / wW, vh / wH) * .98;
    cam.z = Math.max(.35, z); cam.x = 0; cam.y = 0;
  }
  function focusRoom(id) {
    const r = R[id]; if (!r) return fit();
    const c = P(r.x + r.w / 2, r.y + r.h / 2, 0), base = { x: CX, y: CY };
    cam.z = Math.min(2.2, Math.max(1, vw / 460)); cam.x = -(c.x - base.x) * cam.z; cam.y = -(c.y - base.y) * cam.z;
  }
  function resize() {
    const r = canvas.getBoundingClientRect(); dpr = Math.min(2, window.devicePixelRatio || 1); vw = r.width; vh = r.height;
    canvas.width = vw * dpr; canvas.height = vh * dpr;
  }
  function init(cv, handlers) {
    canvas = cv; ctx = cv.getContext('2d'); onSelect = handlers.onAgent; onRoom = handlers.onRoom; resize(); fit();
    new ResizeObserver(() => { resize(); }).observe(cv);
    const ptrs = new Map(); let drag = null, pinch = null, moved = 0;
    cv.addEventListener('pointerdown', e => { cv.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, { x: e.offsetX, y: e.offsetY }); moved = 0; if (ptrs.size === 1) drag = { x: e.clientX, y: e.clientY, cx: cam.x, cy: cam.y }; if (ptrs.size === 2) { const [a, b] = [...ptrs.values()]; pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), z: cam.z }; } });
    cv.addEventListener('pointermove', e => {
      if (ptrs.has(e.pointerId)) ptrs.set(e.pointerId, { x: e.offsetX, y: e.offsetY });
      if (ptrs.size === 2 && pinch) { const [a, b] = [...ptrs.values()]; cam.z = Math.min(3, Math.max(.3, pinch.z * Math.hypot(a.x - b.x, a.y - b.y) / pinch.d)); moved = 99; }
      else if (drag && ptrs.size === 1) { const dx = e.clientX - drag.x, dy = e.clientY - drag.y; moved = Math.max(moved, Math.abs(dx) + Math.abs(dy)); if (moved > 4) { cam.x = drag.cx + dx; cam.y = drag.cy + dy; } }
      else { const h = hit(e.offsetX, e.offsetY); hover = h.agent || null; cv.style.cursor = h.agent ? 'pointer' : 'grab'; }
    });
    cv.addEventListener('pointerup', e => {
      ptrs.delete(e.pointerId); if (ptrs.size < 2) pinch = null;
      if (moved < 5 && ptrs.size === 0) { const h = hit(e.offsetX, e.offsetY); if (h.agent) { selected = h.agent; selectedRoom = null; onSelect(h.agent); } else if (h.room) { selectedRoom = h.room; selected = null; onRoom(h.room); } else { selected = selectedRoom = null; onSelect(null); } }
      if (!ptrs.size) drag = null;
    });
    cv.addEventListener('wheel', e => { e.preventDefault(); const f = e.deltaY < 0 ? 1.12 : .89; cam.z = Math.min(3, Math.max(.3, cam.z * f)); }, { passive: false });
    requestAnimationFrame(frame);
  }
  window.Office = {
    ROOMS, STATE_STYLE, init, setAgents, setStates, fit, focusRoom, resize,
    focusAgent: (id, z = 2.6) => { const c = chars.get(id); if (!c) return; const q = P(c.x + .5, c.y + .5, 14); cam.z = z; cam.x = -(q.x - CX) * z; cam.y = -(q.y - CY) * z; },
    zoom: f => { cam.z = Math.min(3, Math.max(.3, cam.z * f)); },
    select: id => { selected = id; selectedRoom = null; },
    selectRoom: id => { selectedRoom = id; selected = null; },
    setFilter: fn => { filterFn = fn; }, setWallData: (d, isDemo) => { wallData = d; demo = !!isDemo; },
    charInfo: id => { const c = chars.get(id); return c && { x: c.x, y: c.y, walking: c.walking, sit: c.sit, pathLen: c.path.length, state: c.state }; },
    layout: { W, H, bfs, walkable, doorTile, deskSeats },
  };
})();
