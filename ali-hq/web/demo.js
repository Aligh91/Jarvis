/* DEMO MODE — SIMULATED DATA. Lives entirely in memory; never calls POST/PUT on the server and never touches the real DB.
   Agent *definitions* are configuration (read from the API); every state/task/event below is invented. */
(function () {
  const CYCLE = ['AVAILABLE', 'WORKING', 'COLLABORATING', 'WAITING_FOR_APPROVAL', 'BLOCKED', 'FAILED', 'COMPLETED', 'OFFLINE', 'WAITING_FOR_PC', 'WORKING', 'AVAILABLE'];
  const D = { agents: [], states: {}, tasks: [], t0: Date.now(), timer: null };
  function init(agents) {
    D.agents = agents;
    D.agents.forEach((a, i) => { D.states[a.agent_id] = { state: a.functional ? CYCLE[i % CYCLE.length] : 'NOT_CONFIGURED', env: i % 3 ? 'local' : 'cloud', task: null, active_subagents: 0 }; });
    const mk = (n, title, ag, st) => ({ task_id: 'demo-' + n, project_id: 'demo-prj', title, assigned_agent: ag, status: st, priority: 2, status_reason: 'SIMULATED', retry_count: 0, max_retries: 2, exec_policy: 'ANY_AVAILABLE', data_class: 'internal', deps: [], created: Date.now() / 1000 - n * 600, acceptance: 'simulated', description: 'DEMO TASK (simulated)' });
    D.tasks = [mk(1, 'Draft OSTDS sizing method (demo)', 'civil-engineer', 'REVIEW_REQUIRED'), mk(2, 'Build calculator UI (demo)', 'software-developer', 'RUNNING'), mk(3, 'Independent QA review (demo)', 'qaqc-reviewer', 'WAITING_FOR_DEPENDENCY'), mk(4, 'Nightly backup workflow (demo)', 'automation-engineer', 'WAITING_FOR_APPROVAL'), mk(5, 'Render intro (demo)', 'video-producer', 'BLOCKED')];
    clearInterval(D.timer);
    D.timer = setInterval(() => { const ids = agents.filter(a => a.functional).map(a => a.agent_id); const id = ids[Math.floor(Math.random() * ids.length)]; D.states[id].state = CYCLE[Math.floor(Math.random() * CYCLE.length)]; if (window.AppRefresh) window.AppRefresh(); }, 5000);
  }
  function stop() { clearInterval(D.timer); }
  const overview = () => ({
    agents_total: 12, agents_configured: D.agents.filter(a => a.functional).length, agents_available: 2, agents_running: 2, agents_blocked: 1,
    workers: [{ worker_id: 'demo-worker', env: 'local', status: 'ONLINE', age_s: 2, caps: { os: 'windows', gpu: true }, busy_jobs: 1 }], workers_offline: 0,
    tasks: D.tasks.reduce((m, t) => (m[t.status] = (m[t.status] || 0) + 1, m), {}), tasks_pending: 2, approvals_pending: 2, projects_active: 1,
    concurrency: { limit: 2, running: 1 }, usage: { runs_measured: 0, input_tokens: 0, output_tokens: 0, api_equivalent_usd: 0, actually_billed_usd: 'UNAVAILABLE', note: 'DEMO' }, budget_usd: 0, paused_until: null, power_mode: 'MANUAL', unread: 1,
  });
  window.Demo = { init, stop, D, overview, agentsPayload: () => ({ agents: D.agents, states: D.states }) };
})();
