/* ALI HQ UI. LIVE mode shows only what the control plane reports. DEMO mode is in-memory and never writes to the server. */
(() => {
  const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ago = t => { if (!t) return '—'; const s = Math.max(0, Date.now() / 1000 - t); return s < 60 ? Math.round(s) + 's ago' : s < 3600 ? Math.round(s / 60) + 'm ago' : s < 86400 ? Math.round(s / 3600) + 'h ago' : Math.round(s / 86400) + 'd ago'; };
  const dur = s => { s = Math.round(s); return s < 60 ? s + 's' : s < 3600 ? Math.floor(s / 60) + 'm ' + s % 60 + 's' : Math.floor(s / 3600) + 'h ' + Math.floor(s % 3600 / 60) + 'm'; };
  const S = { mode: localStorage.getItem('alihq.mode') || 'LIVE', view: 'office', agents: [], states: {}, ov: null, tasks: [], projects: [], notifs: [], events: [], sys: null, sel: null, room: null, err: null, workers: [] };
  let netWrites = 0;                                   // test hook: DEMO must keep this at 0
  window.__alihq = { S, get netWrites() { return netWrites; } };

  const api = {
    async get(p) { const r = await fetch(p, { cache: 'no-store' }); if (r.status === 401) { showLogin(); throw new Error('login required'); } if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.status); return r.json(); },
    async post(p, b) {
      if (S.mode === 'DEMO') return demoPost(p, b);
      netWrites++; const r = await fetch(p, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-ALIHQ': '1', 'X-CSRF': S.csrf || '' }, body: JSON.stringify(b || {}) });
      const j = await r.json().catch(() => ({})); if (r.status === 401) showLogin(); if (!r.ok) throw new Error(j.error || r.status); return j;
    },
  };
  function demoPost(p, b) {
    const m = p.match(/\/api\/tasks\/([\w-]+)\/(\w+)/);
    if (m) { const t = Demo.D.tasks.find(x => x.task_id === m[1]); if (t) t.status = { accept: 'COMPLETED', cancel: 'CANCELLED', retry: 'QUEUED', approve: 'READY', reject: 'QUEUED' }[m[2]] || t.status; }
    if (p === '/api/tasks') Demo.D.tasks.unshift({ task_id: 'demo-' + Date.now(), project_id: 'demo-prj', title: b.title + ' (demo)', assigned_agent: b.agent, status: 'QUEUED', priority: b.priority || 3, deps: [], created: Date.now() / 1000, retry_count: 0, max_retries: 2 });
    toast('DEMO: action simulated in memory only'); return Promise.resolve({ ok: true });
  }
  function toast(m) { const t = $('#toast'); t.textContent = m; t.hidden = false; clearTimeout(toast.t); toast.t = setTimeout(() => t.hidden = true, 3200); }
  window.toast = toast;

  // ---------- data refresh --------------------------------------------------------------------------------------------
  async function refresh() {
    if (window.__alihq.freeze) return;
    try {
      if (S.mode === 'DEMO') {
        const a = Demo.agentsPayload(); S.agents = a.agents; S.states = a.states; S.ov = Demo.overview(); S.tasks = Demo.D.tasks; S.projects = []; S.notifs = []; S.events = []; S.sys = null; S.workers = S.ov.workers;
      } else {
        const [a, ov, t, p, n, e] = await Promise.all([api.get('/api/agents'), api.get('/api/overview'), api.get('/api/tasks'), api.get('/api/projects'), api.get('/api/notifications'), api.get('/api/events/recent?limit=40')]);
        S.agents = a.agents; S.states = a.states; S.ov = ov; S.tasks = t.tasks; S.projects = p.projects; S.notifs = n.notifications; S.events = e.events; S.workers = ov.workers; S.err = null;
        if (S.view === 'ops' || S.view === 'office') api.get('/api/system').then(s => { S.sys = s; Office.setWallData({ overview: S.ov, sys: s }, false); }).catch(() => {});
      }
      Office.setAgents(S.agents); Office.setStates(S.states);
      if (S.mode === 'DEMO') Office.setWallData({ overview: S.ov, sys: null }, true); else Office.setWallData({ overview: S.ov, sys: S.sys }, false);
    } catch (e) { S.err = 'Control plane unreachable: ' + e.message; }
    render();
  }
  window.AppRefresh = refresh;

  // ---------- chrome --------------------------------------------------------------------------------------------------------
  function setMode(m) {
    S.mode = m; localStorage.setItem('alihq.mode', m); S.sel = null;
    if (m === 'DEMO') { Demo.init(S.agents.length ? S.agents : []); } else Demo.stop();
    refresh();
  }
  function render() {
    const demo = S.mode === 'DEMO', b = $('#banner');
    b.hidden = !(demo || S.err); b.textContent = demo ? 'DEMO MODE — SIMULATED DATA (nothing here is real; no actions reach the system)' : (S.err || '');
    if (!demo && S.err) b.style.background = '#7f1d1d'; else b.style.background = '';
    const mb = $('#modeBtn'); mb.textContent = demo ? 'DEMO' : 'LIVE'; mb.classList.toggle('demo', demo);
    const un = $('#unread'); const n = S.ov ? S.ov.unread : 0; un.hidden = !n; un.textContent = n;
    $('#legend').innerHTML = Object.entries(Office.STATE_STYLE).map(([k, v]) => `<span><i class="dot" style="background:${v[0]}"></i>${esc(k.replaceAll('_', ' ').toLowerCase())}</span>`).join('');
    if (!$('#deptFilter').dataset.f && S.agents.length) { const ds = [...new Set(S.agents.map(a => a.department))]; $('#deptFilter').innerHTML = '<option value="">All depts</option>' + ds.map(d => `<option>${d}</option>`).join(''); $('#stateFilter').innerHTML = '<option value="">All states</option>' + Object.keys(Office.STATE_STYLE).map(d => `<option>${d}</option>`).join(''); $('#deptFilter').dataset.f = 1; }
    applyFilter();
    ({ office: renderSide, command: renderCommand, tasks: renderTasks, projects: renderProjects, ops: renderOps, inbox: renderInbox })[S.view]();
  }
  function applyFilter() {
    const q = $('#search').value.trim().toLowerCase(), d = $('#deptFilter').value, s = $('#stateFilter').value;
    Office.setFilter((a, c) => (!q || (a.name + ' ' + a.role + ' ' + a.department).toLowerCase().includes(q)) && (!d || a.department === d) && (!s || c.state === s));
  }
  function showView(v) { S.view = v; $$('#tabs button').forEach(b => b.classList.toggle('on', b.dataset.view === v)); $$('.view').forEach(x => x.classList.toggle('on', x.id === 'v-' + v)); if (v === 'office') setTimeout(Office.resize, 30); render(); }

  // ---------- office side panel -------------------------------------------------------------------------------------------------
  const badge = st => { const x = Office.STATE_STYLE[st] || ['#888', '?', st]; return `<span class="pill" style="border-color:${x[0]};color:${x[0]}">${esc(st.replaceAll('_', ' '))}</span>`; };
  function renderSide() {
    const el = $('#side');
    if (S.sel) return renderAgent(el, S.sel);
    if (S.room) {
      const r = Office.ROOMS.find(x => x.id === S.room), here = S.agents.filter(a => a.visual.home_room === r.id);
      el.innerHTML = `<h2>${esc(r.name)}</h2><p class="mut small">Agents whose desk is in this room</p>` + (here.map(agentRow).join('') || '<p class="mut">No agent desks here (shared room).</p>') + '<p><button id="back">← All agents</button></p>';
      $('#back').onclick = () => { S.room = null; Office.selectRoom(null); Office.fit(); render(); }; bindRows(el); return;
    }
    const o = S.ov || {};
    el.innerHTML = `<h2>Agents</h2><div class="row small mut"><span>${o.agents_configured ?? 0}/${o.agents_total ?? 12} configured</span><span>·</span><span>${o.agents_running ?? 0} running</span><span>·</span><span>${(o.workers || []).filter(w => w.status === 'ONLINE' || w.status === 'BUSY').length} worker online</span></div>` + S.agents.map(agentRow).join('') +
      `<h3>Rooms</h3><div class="row">${Office.ROOMS.map(r => `<button data-room="${r.id}" class="small">${esc(r.name)}</button>`).join('')}</div>`;
    bindRows(el); el.querySelectorAll('[data-room]').forEach(b => b.onclick = () => { S.room = b.dataset.room; Office.selectRoom(S.room); Office.focusRoom(S.room); render(); });
  }
  const agentRow = a => { const st = (S.states[a.agent_id] || {}).state || 'NOT_CONFIGURED'; return `<div class="card row" data-agent="${a.agent_id}" style="margin:6px 0;cursor:pointer"><i class="dot" style="background:${a.visual.color}"></i><b>${esc(a.name)}</b><span class="mut small">${esc(a.role)}</span><span class="sp"></span>${badge(st)}</div>`; };
  const bindRows = el => el.querySelectorAll('[data-agent]').forEach(r => r.onclick = () => selectAgent(r.dataset.agent));
  function selectAgent(id) { S.sel = id; S.room = null; Office.select(id); render(); }

  async function renderAgent(el, id) {
    const a = S.agents.find(x => x.agent_id === id); if (!a) { S.sel = null; return render(); }
    const st = S.states[id] || { state: 'NOT_CONFIGURED' }, mine = S.tasks.filter(t => t.assigned_agent === id), cur = mine.find(t => t.task_id === st.task) || mine.find(t => t.status === 'RUNNING');
    let sess = [], evs = [], dlv = [];
    if (S.mode === 'LIVE' && cur) { try { [evs, dlv] = await Promise.all([api.get('/api/events?task_id=' + cur.task_id + '&limit=200').then(r => r.events), api.get('/api/tasks/' + cur.task_id).then(r => r.deliverables)]); } catch (e) {} }
    if (S.mode === 'LIVE') { try { sess = (await api.get('/api/sessions')).sessions.filter(s => s.agent_id === id).slice(0, 3); } catch (e) {} }
    if (S.sel !== id) return;
    const last = evs.length ? evs[evs.length - 1].ts : (sess[0] && sess[0].last_activity);
    const counts = evs.reduce((m, e) => (m[e.type] = (m[e.type] || 0) + 1, m), {});
    const tools = [...new Set(evs.filter(e => e.meta && e.meta.tool_name).map(e => e.meta.tool_name))];
    el.innerHTML = `<button id="back">← All agents</button><h2><i class="dot" style="background:${a.visual.color}"></i> ${esc(a.name)}</h2>
      <div class="row">${badge(st.state)}<span class="pill">${esc(a.department)}</span>${st.env ? `<span class="pill">${st.env.toUpperCase()} EXECUTION</span>` : ''}</div>
      <p><b>${esc(a.role)}</b><br><span class="mut small">${esc(a.status)} · ${a.functional ? 'functional' : 'profile defined, not operational'}</span></p>
      ${cur ? `<h3>Current task</h3><div class="card"><b>${esc(cur.title)}</b><br><span class="pill s-${cur.status}">${cur.status}</span> <span class="mut small">${esc(cur.status_reason || '')}</span>
        <table class="small"><tr><td>Started</td><td>${cur.started ? ago(cur.started) : '—'}</td></tr><tr><td>Elapsed</td><td>${cur.started && cur.status === 'RUNNING' ? dur(Date.now() / 1000 - cur.started) : '—'}</td></tr><tr><td>Worker</td><td>${esc(cur.worker_id || '—')}</td></tr><tr><td>Last verified activity</td><td>${last ? ago(last) : 'none recorded'}</td></tr><tr><td>Verified events</td><td>${evs.length ? esc(Object.entries(counts).map(([k, v]) => k + ' ×' + v).join(', ')) : 'none'}</td></tr><tr><td>Tools used</td><td>${esc(tools.join(', ') || '—')}</td></tr><tr><td>Progress</td><td class="mut">no % shown: not reliably measurable</td></tr></table></div>` : '<p class="mut">No active task. No verifiable activity.</p>'}
      ${sess.length ? `<h3>Sessions</h3>${sess.map(s => `<div class="small">${esc(s.session_id.slice(0, 8))} · ${esc(s.state)} · ${esc(s.model || 'model n/a')} · tools ${s.tool_count}${s.managed ? '' : ' · unmanaged'}</div>`).join('')}` : ''}
      <h3>Tasks (${mine.length})</h3>${mine.slice(0, 8).map(t => `<div class="small row" data-task="${t.task_id}" style="cursor:pointer"><span class="pill s-${t.status}">${t.status}</span> ${esc(t.title)}</div>`).join('') || '<span class="mut small">none</span>'}
      ${dlv.length ? `<h3>Deliverables</h3>${dlv.map(d => `<div class="small">📄 ${esc(d.path.split(/[\\/]/).pop())} ${d.accepted ? '✓ accepted' : '· unreviewed'}</div>`).join('')}` : ''}
      <h3>Profile</h3><div class="small mut">Tools: ${esc(a.authorized_tools.join(', '))}<br>Policy: ${esc(a.default_execution_policy)} · max concurrent ${a.max_concurrent} · cost cap $${a.max_cost_usd_per_task}<br>Capabilities: ${esc(a.required_capabilities.join(', '))}</div>
      <div class="row" style="margin-top:10px"><button id="assign" ${a.functional ? '' : 'disabled title="Agent not configured"'}>Assign task</button>${cur ? `<button id="viewAct">View activity</button><button data-act="cancel" class="danger">Request cancellation</button>${['FAILED', 'INTERRUPTED'].includes(cur.status) ? '<button data-act="retry">Retry</button>' : ''}<button data-act="review">Request review</button>` : ''}</div>`;
    $('#back').onclick = () => { S.sel = null; Office.select(null); render(); };
    $('#assign').onclick = () => taskForm(id); bindTaskRows(el);
    const va = $('#viewAct'); if (va) va.onclick = () => taskModal(cur.task_id);
    el.querySelectorAll('[data-act]').forEach(b => b.onclick = () => act(cur.task_id, b.dataset.act));
  }
  const bindTaskRows = el => el.querySelectorAll('[data-task]').forEach(r => r.onclick = () => taskModal(r.dataset.task));

  // ---------- actions / modals ---------------------------------------------------------------------------------------------------------
  async function act(tid, a, body) { try { await api.post(`/api/tasks/${tid}/${a}`, body); toast(a + ' ✓'); } catch (e) { toast('Error: ' + e.message); } await refresh(); }
  const modal = html => { $('#modalCard').innerHTML = html + '<p style="text-align:right"><button id="mclose">Close</button></p>'; $('#modal').hidden = false; $('#mclose').onclick = () => $('#modal').hidden = true; };
  window.closeModal = () => $('#modal').hidden = true;
  async function taskModal(tid) {
    let t; try { t = S.mode === 'DEMO' ? { ...S.tasks.find(x => x.task_id === tid), runs: [], deliverables: [], events: [] } : await api.get('/api/tasks/' + tid); } catch (e) { return toast(e.message); }
    const btn = (a, label, cls = '') => `<button data-a="${a}" class="${cls}">${label}</button>`, s = t.status;
    const acts = [(s === 'WAITING_FOR_APPROVAL') && btn('approve', 'Approve execution', 'ok') + btn('deny', 'Deny', 'danger'), (s === 'REVIEW_REQUIRED' || s === 'EXECUTION_FINISHED') && btn('accept', 'Accept result', 'ok') + btn('reject', 'Reject / rework', 'danger'),
      ['REVIEW_REQUIRED', 'EXECUTION_FINISHED', 'COMPLETED'].includes(s) && btn('review', 'Request QA review'), ['FAILED', 'INTERRUPTED', 'CANCELLED'].includes(s) && btn('retry', 'Retry'), s === 'COMPLETED' && btn('reopen', 'Reopen'),
      !['COMPLETED', 'CANCELLED', 'FAILED'].includes(s) && btn('cancel', 'Cancel', 'danger')].filter(Boolean).join(' ');
    modal(`<h2>${esc(t.title)}</h2><div class="row"><span class="pill s-${s}">${s}</span><span class="pill">${esc(t.assigned_agent || 'unassigned')}</span><span class="pill">P${t.priority}</span><span class="pill">${esc(t.exec_policy)}</span><span class="pill">${esc(t.data_class)}</span></div>
      <p class="mut small">${esc(t.status_reason || '')} ${t.error ? '<br>Error: ' + esc(t.error) : ''}</p><pre>${esc(t.description || '')}</pre>
      <h3>Acceptance criteria</h3><div class="small">${esc(t.acceptance || '—')}</div>
      <h3>Deliverables</h3>${(t.deliverables || []).map(d => `<div class="small">📄 ${esc(d.path)} <span class="mut">sha256:${esc((d.sha256 || '').slice(0, 10))}</span></div>`).join('') || '<span class="mut small">none registered</span>'}
      <h3>Execution history</h3>${(t.runs || []).map(r => `<div class="small">${esc(r.run_id)} · ${esc(r.worker_id)} · ${esc(r.outcome || 'running')} · ${r.started ? ago(r.started) : ''} ${esc(r.error || '')}</div>`).join('') || '<span class="mut small">no runs</span>'}
      <p class="small mut">retries used ${t.retry_count}/${t.max_retries}</p><h3>Events</h3>${(t.events || []).slice(-25).reverse().map(e => `<div class="ev"><time>${ago(e.ts)}</time><span>${esc(e.type)} <span class="mut">${esc(e.status || '')}</span></span></div>`).join('') || '<span class="mut small">no events</span>'}
      <div class="row" style="margin-top:10px">${acts}</div>`);
    $('#modalCard').querySelectorAll('[data-a]').forEach(b => b.onclick = async () => { let body; if (b.dataset.a === 'reject') { body = { note: prompt('What should change?') || '' }; } await act(tid, b.dataset.a, body); $('#modal').hidden = true; });
  }
  function taskForm(agentId) {
    const opts = (S.projects || []).map(p => `<option value="${p.project_id}">${esc(p.name)}</option>`).join('');
    modal(`<h2>New task${agentId ? ' for ' + esc(agentId) : ''}</h2><form id="tf"><label>Title</label><input name="title" required><label>Description / instructions</label><textarea name="description"></textarea>
      <label>Project</label><select name="project_id">${opts}<option value="__new">+ New project…</option></select><label>Agent</label><select name="agent"><option value="">(Chief of Staff decides)</option>${S.agents.map(a => `<option value="${a.agent_id}" ${a.agent_id === agentId ? 'selected' : ''} ${a.functional ? '' : 'disabled'}>${esc(a.name)} — ${esc(a.role)}${a.functional ? '' : ' (not configured)'}</option>`).join('')}</select>
      <div class="row"><div><label>Priority (1 = highest)</label><select name="priority">${[1, 2, 3, 4, 5].map(n => `<option ${n === 3 ? 'selected' : ''}>${n}</option>`).join('')}</select></div>
      <div><label>Execution policy</label><select name="exec_policy"><option value="">agent default</option>${['LOCAL_ONLY', 'CLOUD_ONLY', 'LOCAL_PREFERRED', 'CLOUD_PREFERRED', 'ANY_AVAILABLE', 'MANUAL_REVIEW_REQUIRED'].map(x => `<option>${x}</option>`).join('')}</select></div>
      <div><label>Data class</label><select name="data_class"><option value="">default</option><option>public</option><option>internal</option><option>sensitive</option></select></div></div>
      <label>Acceptance criteria</label><textarea name="acceptance" style="min-height:50px"></textarea><label><input type="checkbox" name="approval_required" style="width:auto"> Require my approval before execution</label>
      <p><button class="on" type="submit">Create task</button></p></form>`);
    $('#tf').onsubmit = async e => {
      e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); f.approval_required = !!f.approval_required; f.priority = +f.priority;
      try {
        if (f.project_id === '__new' || !f.project_id) { const p = await api.post('/api/projects', { name: f.title, category: 'Research', objective: f.description }); f.project_id = p.project_id; }
        if (!f.agent) { delete f.agent; toast('No agent chosen: assigning to Chief of Staff for planning'); f.agent = 'chief-of-staff'; }
        if (!f.exec_policy) delete f.exec_policy; if (!f.data_class) delete f.data_class;
        await api.post('/api/tasks', f); $('#modal').hidden = true; toast('Task created'); refresh();
      } catch (er) { toast('Error: ' + er.message); }
    };
  }

  // ---------- Command Center ------------------------------------------------------------------------------------------------------------------
  const kpi = (n, l) => `<div class="kpi"><b>${esc(n)}</b><small>${esc(l)}</small></div>`;
  function renderCommand() {
    const o = S.ov; if (!o) return; const el = $('#v-command'), T = o.tasks || {};
    const props = S.projects.filter(p => p.status === 'PLAN_PROPOSED');
    const appr = S.tasks.filter(t => ['WAITING_FOR_APPROVAL', 'REVIEW_REQUIRED', 'EXECUTION_FINISHED'].includes(t.status));
    if (el.dataset.typing && document.activeElement && el.contains(document.activeElement)) return;     // don't clobber typing
    el.innerHTML = `<h2>CEO Command Center</h2>
      <div class="card"><label>Give an instruction in natural language</label><textarea id="goal" placeholder="e.g. Build a preliminary OSTDS calculation app for Florida. Research rules, define calculations, develop, and run an independent review."></textarea>
      <div class="row"><select id="gmode"><option value="template">Planner: template (rule-based, instant, free)</option><option value="chief">Planner: Chief of Staff (Claude, needs worker with Claude enabled)</option></select><button id="gbtn" class="on">Propose plan</button><span class="mut small">Nothing executes until you approve the plan.</span></div></div>
      ${props.map(p => `<div class="card" style="margin-top:10px;border-color:var(--warn)"><b>Plan awaiting your approval: ${esc(p.name)}</b> <span class="mut small">(${esc(p.notes.proposal.planner)})</span><ol class="small">${p.notes.proposal.tasks.map(t => `<li><b>${esc(t.agent)}</b>: ${esc(t.title)} ${t.depends_on && t.depends_on.length ? '<span class="mut">← ' + esc(t.depends_on.join(', ')) + '</span>' : ''}</li>`).join('')}</ol>
        ${(p.notes.proposal.risks || []).map(r => `<div class="small" style="color:var(--warn)">⚠ ${esc(r)}</div>`).join('')}<div class="row"><button class="ok" data-plan="${p.project_id}">Approve plan</button></div></div>`).join('')}
      <h3>Company status</h3><div class="grid kpis">${kpi(o.agents_total, 'agents')}${kpi(o.agents_configured, 'configured')}${kpi(o.agents_available, 'available')}${kpi(o.agents_running, 'running')}${kpi(o.agents_blocked, 'blocked / failed')}${kpi(o.workers_offline, 'workers offline')}${kpi(o.tasks_pending, 'pending tasks')}${kpi(o.concurrency.running + '/' + o.concurrency.limit, 'running / limit')}${kpi(T.COMPLETED || 0, 'completed')}${kpi(T.FAILED || 0, 'failed')}${kpi(o.approvals_pending, 'need your decision')}${kpi(o.projects_active, 'active projects')}</div>
      <div class="grid cols" style="margin-top:12px"><div class="card"><h3 style="margin-top:0">Needs your decision</h3>${appr.map(t => `<div class="row small" data-task="${t.task_id}" style="cursor:pointer;margin:4px 0"><span class="pill s-${t.status}">${t.status}</span>${esc(t.title)}</div>`).join('') || '<span class="mut small">Nothing waiting.</span>'}</div>
      <div class="card"><h3 style="margin-top:0">Workers</h3>${workersTable(o.workers)}${o.paused_until ? `<p class="small" style="color:var(--warn)">⏸ Executions paused (rate limit) until ${new Date(o.paused_until * 1000).toLocaleTimeString()}</p>` : ''}</div>
      <div class="card"><h3 style="margin-top:0">Recent activity</h3>${S.events.slice(0, 12).map(e => `<div class="ev"><time>${ago(e.ts)}</time><span>${esc(e.type)} <span class="mut">${esc(e.agent_id || e.worker_id || '')} ${esc(e.status || '')}</span></span></div>`).join('') || '<span class="mut small">No events yet.</span>'}</div></div>`;
    bindTaskRows(el);
    const g = $('#goal'); g.oninput = () => el.dataset.typing = g.value ? 1 : ''; g.onblur = () => { if (!g.value) el.dataset.typing = ''; };
    $('#gbtn').onclick = async () => { try { await api.post('/api/goals', { goal: g.value, mode: $('#gmode').value }); g.value = ''; el.dataset.typing = ''; toast('Plan proposed'); refresh(); } catch (e) { toast('Error: ' + e.message); } };
    el.querySelectorAll('[data-plan]').forEach(b => b.onclick = async () => { try { await api.post(`/api/projects/${b.dataset.plan}/approve-plan`); toast('Plan approved: tasks created'); refresh(); } catch (e) { toast(e.message); } });
  }
  const workersTable = ws => `<table class="small"><tr><th>Worker</th><th>Status</th><th>Env</th><th>Seen</th></tr>${(ws || []).map(w => `<tr><td>${esc(w.worker_id)}</td><td class="s-${w.status}">${w.status}</td><td>${esc(w.env)}</td><td>${w.age_s == null ? 'never' : esc(w.age_s) + 's'}</td></tr>`).join('') || '<tr><td colspan=4 class="mut">No worker has ever connected.</td></tr>'}</table>`;

  function renderTasks() {
    const el = $('#v-tasks'), f = el.dataset.f || '';
    const list = S.tasks.filter(t => !f || t.status === f);
    el.innerHTML = `<div class="row"><h2 style="margin:0">Tasks</h2><span class="sp"></span><select id="tfilter"><option value="">All statuses</option>${['QUEUED', 'READY', 'RUNNING', 'WAITING_FOR_PC', 'WAITING_FOR_APPROVAL', 'WAITING_FOR_DEPENDENCY', 'BLOCKED', 'REVIEW_REQUIRED', 'EXECUTION_FINISHED', 'COMPLETED', 'FAILED', 'CANCELLED', 'INTERRUPTED'].map(s => `<option ${s === f ? 'selected' : ''}>${s}</option>`).join('')}</select><button id="newt" class="on">+ New task</button></div>
      <table style="margin-top:8px"><tr><th>Status</th><th>Task</th><th>Agent</th><th>Pri</th><th>Created</th></tr>${list.map(t => `<tr data-task="${t.task_id}" style="cursor:pointer"><td><span class="pill s-${t.status}">${t.status}</span></td><td>${esc(t.title)}<div class="mut small">${esc(t.status_reason || '')}</div></td><td>${esc(t.assigned_agent || '—')}</td><td>${t.priority}</td><td class="mut small">${ago(t.created)}</td></tr>`).join('') || '<tr><td colspan=5 class="mut">No tasks.</td></tr>'}</table>`;
    $('#tfilter').onchange = e => { el.dataset.f = e.target.value; renderTasks(); }; $('#newt').onclick = () => taskForm(); bindTaskRows(el);
  }
  function renderProjects() {
    const el = $('#v-projects');
    el.innerHTML = `<h2>Projects</h2>${S.projects.map(p => { const tc = p.task_counts || {}, n = Object.values(tc).reduce((a, b) => a + b, 0); return `<div class="card" style="margin:8px 0"><div class="row"><b>${esc(p.name)}</b><span class="pill">${esc(p.category)}</span><span class="pill">${esc(p.status)}</span><span class="sp"></span><a href="/api/projects/${p.project_id}/export" target="_blank"><button>Export summary</button></a></div><div class="small mut">${esc(p.objective || '')}</div><div class="small">${n} tasks: ${Object.entries(tc).map(([k, v]) => `${k} ${v}`).join(' · ') || 'none'}</div></div>`; }).join('') || '<p class="mut">No projects yet. Use the Command Center to create one.</p>'}`;
  }
  async function renderOps() {
    const el = $('#v-ops'); if (!S.ov) return; const s = S.sys, m = x => x && x.value != null ? `${x.value}${x.unit === '%' ? '%' : ' ' + x.unit}` : 'n/a', tg = x => `<span class="tag ${x ? x.measure : 'UNAVAILABLE'}">${x ? x.measure : 'UNAVAILABLE'}</span>`;
    const u = S.ov.usage; let pw = null, aud = [], ses = [];
    if (S.mode === 'LIVE') { try { pw = await api.get('/api/power/shutdown-check'); aud = (await api.get('/api/audit')).audit.slice(0, 10); if (S.authConfigured) ses = (await api.get('/api/auth/sessions')).sessions || []; } catch (e) {} }
    el.innerHTML = `<h2>Operations Control Room</h2>${S.mode === 'DEMO' ? '<p class="mut">Metrics are not simulated; switch to LIVE.</p>' : ''}
      <div class="grid kpis">${s ? [['CPU', s.cpu_pct], ['RAM', s.ram_pct], ['Disk', s.disk_pct], ['GPU', s.gpu], ['VRAM used', s.vram_used_mb], ['GPU temp', s.gpu_temp_c]].map(([l, v]) => `<div class="kpi"><b>${m(v)}</b><small>${l} ${tg(v)}</small></div>`).join('') : '<p class="mut">System metrics unavailable.</p>'}</div>
      <div class="grid cols" style="margin-top:12px"><div class="card"><h3 style="margin-top:0">Workers</h3>${workersTable(S.ov.workers)}</div>
      <div class="card"><h3 style="margin-top:0">Tokens &amp; cost</h3><table class="small"><tr><td>Runs measured</td><td>${u.runs_measured} <span class="tag MEASURED">MEASURED</span></td></tr><tr><td>Tokens in / out</td><td>${u.input_tokens} / ${u.output_tokens} <span class="tag MEASURED">MEASURED</span></td></tr><tr><td>API-equivalent cost</td><td>$${u.api_equivalent_usd} <span class="tag API">API COST EQUIVALENT</span></td></tr><tr><td>Actually billed</td><td>${esc(u.actually_billed_usd)} <span class="tag UNAVAILABLE">UNAVAILABLE</span></td></tr><tr><td>Extra budget authorized</td><td>$${S.ov.budget_usd}</td></tr><tr><td>Subscription % remaining</td><td class="mut">not exposed by Claude Code — not shown</td></tr></table><p class="small mut">${esc(u.note)}</p></div>
      <div class="card"><h3 style="margin-top:0">Concurrency &amp; power</h3><div class="small">Running ${S.ov.concurrency.running} / limit ${S.ov.concurrency.limit} (default 2, normal max 4, experimental max 6 — proposed limits, not Anthropic limits)</div><div class="small">Power mode: <b>${esc(S.ov.power_mode)}</b> — automatic wake/shutdown disabled</div>${pw ? `<div class="small">Safe-to-shutdown: <b style="color:${pw.safe ? 'var(--ok)' : 'var(--warn)'}">${pw.safe ? 'verified' : 'NO'}</b> ${Object.entries(pw.checks).map(([k, v]) => `<div>${v ? '✓' : '✗'} ${esc(k)}</div>`).join('')}</div>` : ''}</div>
      <div class="card"><h3 style="margin-top:0">Security</h3><div class="small">${S.authConfigured ? 'Owner login active · ' + ses.length + ' session(s)' : '<b style="color:var(--warn)">Open local mode: no owner password set (loopback only)</b>'}</div>${ses.map(s => `<div class="small mut">${esc(s.ip)} · seen ${ago(s.last_seen)}</div>`).join('')}<div class="row" style="margin-top:6px">${S.authConfigured ? '<button id="revall" class="danger">Revoke all sessions</button>' : ''}<button id="halt" class="danger">Emergency halt executions</button><button id="resume">Resume</button></div></div>
      <div class="card"><h3 style="margin-top:0">Audit log</h3>${aud.map(a => `<div class="ev"><time>${ago(a.ts)}</time><span>${esc(a.actor)} ${esc(a.action)} ${esc(a.target)}</span></div>`).join('') || '<span class="mut small">—</span>'}</div></div>`;
  }
  document.addEventListener('click', async e => {
    if (e.target.id === 'halt') { await api.post('/api/halt', { on: true }); toast('Executions halted'); }
    if (e.target.id === 'resume') { await api.post('/api/halt', { on: false }); toast('Executions resumed'); }
    if (e.target.id === 'revall') { await api.post('/api/auth/revoke', { all: true }); }
  });
  function renderInbox() {
    const el = $('#v-inbox');
    el.innerHTML = `<div class="row"><h2 style="margin:0">Inbox</h2><span class="sp"></span><button id="readall">Mark all read</button></div>${S.notifs.map(n => `<div class="card" style="margin:6px 0;${n.read ? 'opacity:.55' : ''}"><div class="row"><b>${esc(n.title)}</b>${n.count > 1 ? `<span class="pill">×${n.count}</span>` : ''}<span class="sp"></span><span class="mut small">${ago(n.ts)}</span></div><div class="small mut">${esc(n.body || '')}</div></div>`).join('') || '<p class="mut">No notifications.</p>'}<p class="small mut">Push / Home Assistant / email channels are not enabled (extension points only).</p>`;
    $('#readall').onclick = async () => { await api.post('/api/notifications/read'); refresh(); };
  }

  // ---------- init ------------------------------------------------------------------------------------------------------------------------------
  function showLogin(msg) {
    $('#modalCard').innerHTML = `<h2>ALI HQ — owner login</h2><form id="lf"><label>Password</label><input type="password" name="password" autocomplete="current-password" autofocus required><p class="small" style="color:var(--bad)">${esc(msg || '')}</p><button class="on" type="submit">Sign in</button></form>`;
    $('#modal').hidden = false; $('#modal').dataset.locked = 1;
    $('#lf').onsubmit = async e => { e.preventDefault(); const r = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password: new FormData(e.target).get('password') }) }); const j = await r.json().catch(() => ({})); if (!r.ok) return showLogin(j.error || 'login failed'); S.csrf = j.csrf; $('#modal').hidden = true; delete $('#modal').dataset.locked; boot(); };
  }
  async function boot() {
    try { const st = await (await fetch('/api/auth/status')).json(); S.authConfigured = st.configured; if (st.configured) { const r = await fetch('/api/auth/me'); if (r.status === 401) return showLogin(); S.csrf = (await r.json()).csrf; } } catch (e) {}
    $('#logoutBtn').hidden = !S.authConfigured;
    api.get('/api/agents').then(a => { S.agents = a.agents; S.states = a.states; if (S.mode === 'DEMO') Demo.init(a.agents); refresh(); }).catch(() => { if (!$('#modal').dataset.locked) { S.err = 'Control plane unreachable'; render(); } });
  }
  $('#logoutBtn').onclick = async () => { await api.post('/api/auth/logout'); S.csrf = null; showLogin(); };
  $('#tabs').onclick = e => { if (e.target.dataset.view) showView(e.target.dataset.view); };
  $('#modeBtn').onclick = () => setMode(S.mode === 'LIVE' ? 'DEMO' : 'LIVE');
  $('#themeBtn').onclick = () => { document.body.classList.toggle('light'); localStorage.setItem('alihq.light', document.body.classList.contains('light') ? 1 : ''); };
  $('#fsBtn').onclick = () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen().catch(() => {});
  ['#search', '#deptFilter', '#stateFilter'].forEach(s => $(s).addEventListener('input', applyFilter));
  $('#zin').onclick = () => Office.zoom(1.25); $('#zout').onclick = () => Office.zoom(.8); $('#zfit').onclick = () => Office.fit();
  $('#modal').onclick = e => { if (e.target.id === 'modal' && !$('#modal').dataset.locked) $('#modal').hidden = true; };
  if (localStorage.getItem('alihq.light')) document.body.classList.add('light');
  Office.init($('#office'), { onAgent: id => { S.sel = id; S.room = null; if (!id) Office.select(null); render(); }, onRoom: id => { S.room = id; S.sel = null; Office.focusRoom(id); render(); } });
  boot();
  setInterval(() => { if (S.mode === 'LIVE') refresh(); }, 3000);
  try { const es = new EventSource('/api/stream'); let t; es.addEventListener('hq', () => { clearTimeout(t); t = setTimeout(() => S.mode === 'LIVE' && refresh(), 250); }); } catch (e) {}
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
})();
