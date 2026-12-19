/* Hub v3 Control Plane — Zero-latency client hydrated synchronously from window.__HUB_BOOT__ */
(function () {
  "use strict";

  const boot = window.__HUB_BOOT__ || {};
  const TOKEN = boot.api_token || "";

  const state = {
    data: boot,
    view: "home",
    mode: boot.workspace_mode || "all",
    theme: boot.theme || "dark",
    projDomain: "all",
    projQuery: "",
    projFilter: "all",
    queueTab: "health",
    healthShowIgnored: false,
    knowledgeKind: "all",
    knowledgeQuery: "",
    knowledgeItems: boot.knowledge || [],
    selectedOpId: null,
    selectedOpLog: "",
    liveLines: [],
    liveRunningOp: null,
    doctorResult: null,
    configDraft: null,
    cmdkOpen: false,
    cmdkItems: [],
    cmdkIndex: 0,
    activeDoc: null,
    activeDrawerProjectId: null,
  };

  // Parse optional initial view from URL hash (#view=queues)
  try {
    const hash = location.hash.replace(/^#/, "");
    const m = hash.match(/view=([a-z]+)/);
    if (m) state.view = m[1];
  } catch (_) {}

  const $ = (id) => document.getElementById(id);
  const esc = (s) =>
    String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  function humanSize(bytes) {
    let n = Number(bytes || 0);
    const units = ["B", "KB", "MB", "GB", "TB"];
    let i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
    return i === 0 ? `${Math.round(n)} B` : `${n.toFixed(1)} ${units[i]}`;
  }

  let toastTimer = null;
  function toast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 2600);
  }

  async function api(path, opts = {}) {
    const headers = Object.assign({ "X-Hub-Token": TOKEN }, opts.headers || {});
    if (opts.body && typeof opts.body !== "string") {
      headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }
    const resp = await fetch(path, Object.assign({}, opts, { headers }));
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
    return data;
  }

  function domainMatches(domain) {
    if (state.mode === "all") return true;
    const d = (domain || "dev").toLowerCase();
    if (state.mode === "dev") return ["core", "dev", "media", "mobile", "utilities"].includes(d);
    if (state.mode === "personal") return d === "personal" || d === "core";
    if (state.mode === "work") return d === "work";
    return true;
  }

  // ---------- Actions ----------
  async function runAction(action, params = {}, goToActivity = true) {
    try {
      await api("/api/actions/run", { method: "POST", body: { action, params } });
      toast(`Started: ${action}${params.project ? " (" + params.project + ")" : ""}`);
      if (goToActivity && !["watcher_start", "watcher_stop"].includes(action)) {
        setView("activity");
      }
    } catch (e) {
      toast(`Error: ${e.message}`);
    }
  }

  async function openTarget(payload) {
    try {
      await api("/api/open", { method: "POST", body: payload });
    } catch (e) {
      toast(`Could not open: ${e.message}`);
    }
  }

  async function refreshOverview() {
    try {
      const ov = await api("/api/overview");
      state.data = ov;
      if (!state.knowledgeQuery) state.knowledgeItems = ov.knowledge || [];
      updateSidebarChrome();
      renderView();
      if (state.activeDrawerProjectId) openProjectDrawer(state.activeDrawerProjectId, true);
    } catch (_) {}
  }

  async function triggerFullRefresh() {
    toast("Refreshing workstation adapters...");
    await api("/api/refresh", { method: "POST", body: {} });
  }

  function setView(view, subtab) {
    state.view = view;
    if (view === "queues" && subtab) state.queueTab = subtab;
    document.querySelectorAll(".nav-item").forEach((b) => {
      b.classList.toggle("active", b.dataset.view === view);
    });
    renderView();
    if (view === "settings" && !state.configDraft) loadSettingsData();
  }

  // Called directly from desktop.py on instant wake with optional target view
  window.__hubSwitchView = function (view) {
    if (view && ["home", "projects", "vaults", "queues", "knowledge", "activity", "settings"].includes(view)) {
      setView(view);
    }
    refreshOverview();
  };

  function updateSidebarChrome() {
    const d = state.data;
    const sum = d.summary || {};
    const inboxFiltered = (d.inbox || []).filter((a) => domainMatches(a.domain));
    $("badge-inbox").textContent = inboxFiltered.length ? String(inboxFiltered.length) : "";
    $("badge-projects").textContent = String((d.projects || []).filter((p) => domainMatches(p.domain)).length);
    const vAttn = (d.vaults || []).filter((v) => domainMatches(v.domain) && ["critical", "warn", "stale"].includes(v.status)).length;
    $("badge-vaults").textContent = vAttn ? String(vAttn) : "";
    const hp = (d.health_pending || []).length;
    $("badge-health").textContent = hp ? String(hp) : "";
    const appsCount = (d.services || []).filter((s) => s.kind === "app" && domainMatches(s.domain)).length;
    const toolsCount = (d.knowledge || []).filter((k) => domainMatches(k.domain)).length;
    $("badge-knowledge").textContent = (appsCount + toolsCount) ? String(appsCount + toolsCount) : "";
    $("badge-running").textContent = state.liveRunningOp ? "LIVE" : "";

    const wOk = Boolean(d.watcher_running);
    $("watcher-dot").classList.toggle("ok", wOk);
    $("watcher-label").textContent = wOk ? `Watcher · ${d.watcher_pid}` : "Watcher stopped";
    $("btn-theme").textContent = state.theme === "dark" ? "Light" : "Dark";
  }

  // ---------- Views ----------
  function renderHome() {
    const d = state.data;
    const drives = d.drives || [];
    const dev = (d.devices || [])[0];
    const inbox = (d.inbox || []).filter((a) => domainMatches(a.domain));
    const projects = (d.projects || []).filter((p) => domainMatches(p.domain));
    const dirtyCount = projects.filter((p) => p.dirty > 0).length;
    const driftCount = projects.filter((p) => p.deploy_drift).length;
    const hp = (d.health_pending || []).length;
    const csPipe = (d.pipelines || []).find((p) => p.provider === "cloud-sync");
    const quickServices = (d.services || []).filter((s) => ["app", "mode"].includes(s.kind) && s.exists && domainMatches(s.domain));

    const pinnedNames = ["finance", "conduit", "fhh", "cloudsync", "batterypulse", "videocut", "videounifier", "internet_mode", "print_mode"];
    const quickSorted = quickServices.slice().sort((a, b) => {
      const ia = pinnedNames.findIndex((n) => a.id.includes(n));
      const ib = pinnedNames.findIndex((n) => b.id.includes(n));
      return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
    }).slice(0, 10);

    const highlightProjects = projects.filter((p) => p.configured || p.dirty > 0 || p.deploy_drift).slice(0, 6);

    return `
      <div class="page-head">
        <div>
          <h1 class="page-title">Command Center</h1>
          <div class="page-sub">Instant local catalog · refreshed ${esc(d.last_refresh || "just now")} · ${projects.length} projects · ${(d.vaults || []).length} vaults</div>
        </div>
        <div class="row-actions">
          <button class="btn sm" onclick="window.__hubAct('sync_preview')">Cloud Sync Preview</button>
          <button class="btn sm primary" onclick="window.__hubAct('sync_apply')">Run Cloud Sync</button>
          <button class="btn sm" onclick="window.__hubAct('backup', {project:'all'})">Backup All</button>
        </div>
      </div>

      <div class="grid-4">
        <div class="card">
          <div class="card-title"><span>Storage Headroom</span><span class="mono">${drives.length} drives</span></div>
          ${drives.map((dr) => `
            <div class="drive-row">
              <div class="drive-meta">
                <strong>${esc(dr.letter)}:</strong>
                <span class="mono">${humanSize(dr.free_bytes)} free (${dr.pct_used}%)</span>
              </div>
              <div class="bar-track"><div class="bar-fill ${esc(dr.status)}" style="width:${Math.min(100, dr.pct_used)}%"></div></div>
            </div>
          `).join("") || `<div class="kpi-sub">No drives detected</div>`}
        </div>

        <div class="card">
          <div class="card-title"><span>Conduit Phone</span>${dev ? `<span class="pill ${dev.connected ? "ok" : ""}">${dev.connected ? "Connected" : "Offline · " + esc(dev.last_seen)}</span>` : ""}</div>
          ${dev ? `
            <div class="kpi-val">${dev.battery_pct != null ? dev.battery_pct + "%" : "—"} <span style="font-size:12px;font-weight:500;color:var(--muted)">${esc(dev.power_state)}</span></div>
            <div class="kpi-sub">${dev.storage_free_gb != null ? `${dev.storage_free_gb} / ${dev.storage_total_gb} GB free` : ""} · synced ${esc(dev.last_sync)}</div>
            <div class="kpi-sub" style="margin-top:6px"><span class="pill accent">${dev.folder_pairs_count} folder pairs</span></div>
          ` : `<div class="kpi-sub">No paired Conduit device found</div>`}
        </div>

        <div class="card">
          <div class="card-title"><span>Health &amp; Cloud Sync</span><span class="pill ${hp ? "warn" : "ok"}">${hp ? hp + " pending" : "Synced"}</span></div>
          <div class="kpi-val">${hp} <span style="font-size:12px;font-weight:500;color:var(--muted)">health docs</span></div>
          <div class="kpi-sub">Cloud Sync: ${esc(csPipe ? csPipe.last_run : "unknown")}</div>
          <div style="display:flex;gap:6px;margin-top:8px">
            <button class="btn sm" onclick="window.__hubNav('queues','health')">Review</button>
            <button class="btn sm primary" onclick="window.__hubOpenFhh()">Open FHH</button>
          </div>
        </div>

        <div class="card">
          <div class="card-title"><span>Projects &amp; Watcher</span><span class="pill ${d.watcher_running ? "ok" : "danger"}">${d.watcher_running ? "Live" : "Stopped"}</span></div>
          <div class="kpi-val">${projects.length} <span style="font-size:12px;font-weight:500;color:var(--muted)">tracked</span></div>
          <div class="kpi-sub">${dirtyCount} dirty git · ${driftCount} deploy drift</div>
          <div style="display:flex;gap:6px;margin-top:8px">
            <button class="btn sm" onclick="window.__hubNav('projects')">Browse All</button>
            <button class="btn sm" onclick="window.__hubAct('${d.watcher_running ? "watcher_stop" : "watcher_start"}',{},false)">${d.watcher_running ? "Stop Watcher" : "Start Watcher"}</button>
          </div>
        </div>
      </div>

      <div class="section-head">
        <h2>Quick Launch</h2>
        <button class="btn sm" onclick="window.__hubNav('knowledge')">All Tools &amp; Calculators →</button>
      </div>
      <div class="quick-strip">
        ${quickSorted.map((s) => `
          <button class="quick-chip" onclick="window.__hubLaunchService('${esc(s.id)}')">
            <span>${s.kind === "mode" ? "⚡" : "▸"} ${esc(s.name)}</span>
            <span class="sub">${esc(s.kind)}</span>
          </button>
        `).join("")}
      </div>

      <div class="grid-2">
        <div>
          <div class="section-head">
            <h2>Action Inbox (${inbox.length})</h2>
            <span class="page-sub">Prioritized signals across your PC</span>
          </div>
          <div class="list">
            ${inbox.slice(0, 10).map((a) => `
              <div class="row-card">
                <div class="row-main">
                  <div class="row-title">
                    <span class="pill ${esc(a.severity)}">${esc(a.severity)}</span>
                    <span>${esc(a.title)}</span>
                  </div>
                  <div class="row-sub">${esc(a.detail)}</div>
                </div>
                <div class="row-actions">${renderInboxButton(a)}</div>
              </div>
            `).join("") || `<div class="card empty">Inbox clear — everything looks healthy!</div>`}
          </div>
        </div>

        <div>
          <div class="section-head">
            <h2>Active &amp; Flagship Projects</h2>
            <button class="btn sm" onclick="window.__hubNav('projects')">View All (${projects.length}) →</button>
          </div>
          <div class="list">
            ${highlightProjects.map((p) => `
              <div class="row-card" style="cursor:pointer" onclick="window.__hubProjectDrawer('${esc(p.id)}')">
                <div class="row-main">
                  <div class="row-title">
                    <span>${esc(p.name)}</span>
                    ${p.is_repo ? `<span class="pill ${p.dirty ? "warn" : "ok"}">${esc(p.branch)}${p.dirty ? " *" + p.dirty : ""}</span>` : `<span class="pill">no git</span>`}
                    ${p.deploy_drift ? `<span class="pill warn" title="Source code or uncommitted edits are newer than deployed build (${esc(p.deploy_mtime || "unknown")})">deploy drift</span>` : ""}
                  </div>
                  <div class="row-sub">${esc(p.stack)} · build ${esc(p.last_build)}${p.last_backup && p.last_backup !== "never" ? ` · backup ${esc(p.last_backup)}` : ""}</div>
                </div>
                <div class="row-actions" onclick="event.stopPropagation()">
                  <button class="btn sm" onclick="window.__hubOpen({path:'${esc(p.path.replace(/\\/g, "\\\\"))}', reveal:true})">Folder</button>
                  ${p.configured ? `<button class="btn sm primary" onclick="window.__hubAct('build',{project:'${esc(p.id)}'})">Build</button>` : ""}
                </div>
              </div>
            `).join("")}
          </div>
        </div>
      </div>
    `;
  }

  function renderInboxButton(a) {
    const p = a.action_payload || {};
    if (a.action_type === "navigate") {
      return `<button class="btn sm" onclick="window.__hubNav('${esc(p.view || "home")}','${esc(p.subtab || "")}')">Open</button>`;
    }
    if (a.action_type === "build" && p.project) {
      return `<button class="btn sm primary" onclick="window.__hubAct('build',{project:'${esc(p.project)}'})">Build</button>`;
    }
    if (a.action_type === "backup") {
      return `<button class="btn sm" onclick="window.__hubAct('backup',{project:'${esc(p.project || "all")}'})">Backup</button>`;
    }
    if (a.action_type === "sync_preview") {
      return `<button class="btn sm" onclick="window.__hubAct('sync_preview')">Preview</button>`;
    }
    if (a.action_type === "watcher_start") {
      return `<button class="btn sm primary" onclick="window.__hubAct('watcher_start',{},false)">Start</button>`;
    }
    if (a.action_type === "open_folder" && p.path) {
      return `<button class="btn sm" onclick="window.__hubOpen({path:'${esc(p.path.replace(/\\/g, "\\\\"))}', reveal:true})">Folder</button>`;
    }
    if (a.action_type === "open_app" && p.app) {
      return `<button class="btn sm" onclick="window.__hubOpen({kind:'app', name:'${esc(p.app)}'})">Open</button>`;
    }
    return "";
  }

  function renderProjects() {
    const all = (state.data.projects || []).filter((p) => domainMatches(p.domain));
    const q = state.projQuery.toLowerCase().trim();
    const filtered = all.filter((p) => {
      if (state.projDomain !== "all" && p.domain !== state.projDomain) return false;
      if (state.projFilter === "configured" && !p.configured) return false;
      if (state.projFilter === "attention" && !(p.dirty > 0 || p.deploy_drift || !p.exists)) return false;
      if (q && !(p.name + " " + p.stack + " " + p.domain + " " + p.path).toLowerCase().includes(q)) return false;
      return true;
    });
    const domains = ["all", "core", "work", "media", "mobile", "utilities"];

    return `
      <div class="page-head">
        <div>
          <h1 class="page-title">Projects (${filtered.length})</h1>
          <div class="page-sub">Auto-discovered across D:\\Developer\\Projects with live Git, deploy drift, and backup status</div>
        </div>
        <div class="row-actions">
          <button class="btn sm" onclick="window.__hubAct('backup',{project:'all'})">Backup Configured</button>
          <button class="btn sm primary" onclick="window.__hubRefresh()">Rescan</button>
        </div>
      </div>

      <div class="filter-bar">
        <input class="input" id="proj-search" style="width:240px" value="${esc(state.projQuery)}" placeholder="Filter name, stack, path..." />
        ${domains.map((dom) => `<button class="chip-btn ${state.projDomain === dom ? "active" : ""}" onclick="window.__hubProjDomain('${dom}')">${dom[0].toUpperCase() + dom.slice(1)}</button>`).join("")}
        <button class="chip-btn ${state.projFilter === "configured" ? "active" : ""}" onclick="window.__hubProjFilter('${state.projFilter === "configured" ? "all" : "configured"}')">Hub-Managed</button>
        <button class="chip-btn ${state.projFilter === "attention" ? "active" : ""}" onclick="window.__hubProjFilter('${state.projFilter === "attention" ? "all" : "attention"}')">Dirty / Drift</button>
      </div>

      <div class="grid-3">
        ${filtered.map((p) => `
          <div class="proj-card" onclick="window.__hubProjectDrawer('${esc(p.id)}')">
            <div class="proj-head">
              <div>
                <div class="proj-name">${esc(p.name)}</div>
                <div class="page-sub">${esc(p.domain)} · ${esc(p.stack)}${p.configured ? " · managed" : " · auto"}</div>
              </div>
              <div style="display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end">
                ${!p.exists ? `<span class="pill danger">missing</span>` : ""}
                ${p.is_repo ? `<span class="pill ${p.dirty ? "warn" : "ok"}">${esc(p.branch)}${p.dirty ? " *" + p.dirty : ""}</span>` : `<span class="pill">no git</span>`}
                ${p.deploy_drift ? `<span class="pill warn" title="Source code or uncommitted edits are newer than deployed build (${esc(p.deploy_mtime || "unknown")})">drift</span>` : ""}
              </div>
            </div>
            <div class="proj-meta">
              <span>Build: <strong>${esc(p.last_build)}</strong></span>
              ${p.last_backup && p.last_backup !== "never" ? `<span>Backup: <strong>${esc(p.last_backup)}</strong></span>` : ""}
              ${p.cache_bytes > 5 * 1024 * 1024 ? `<span>Cache: ${humanSize(p.cache_bytes)}</span>` : ""}
              ${(p.ports || []).length ? `<span class="mono">:${p.ports.join(", :")}</span>` : ""}
            </div>
            <div class="proj-foot" onclick="event.stopPropagation()">
              <button class="btn sm" onclick="window.__hubOpen({path:'${esc(p.path.replace(/\\/g, "\\\\"))}', reveal:true})">Folder</button>
              <button class="btn sm" onclick="window.__hubOpen({path:'${esc(p.path.replace(/\\/g, "\\\\"))}', terminal:true})">Terminal</button>
              ${p.configured ? `<button class="btn sm primary" onclick="window.__hubAct('build',{project:'${esc(p.id)}'})">Build</button>` : ""}
              ${p.configured ? `<button class="btn sm" onclick="window.__hubAct('backup',{project:'${esc(p.id)}'})">Backup</button>` : ""}
            </div>
          </div>
        `).join("") || `<div class="card empty">No projects match this filter.</div>`}
      </div>
    `;
  }

  function renderVaults() {
    const vaults = (state.data.vaults || []).filter((v) => domainMatches(v.domain));
    const pipelines = (state.data.pipelines || []).filter((p) => domainMatches(p.domain));
    const drives = state.data.drives || [];

    return `
      <div class="page-head">
        <div>
          <h1 class="page-title">Vaults, Backups &amp; Sync Topology</h1>
          <div class="page-sub">Read-only observability across MEGA, OneDrive, Google Drive, Conduit phone pairs, and app backup SLAs</div>
        </div>
        <div class="row-actions">
          <button class="btn sm" onclick="window.__hubAct('sync_preview')">Cloud Sync Preview</button>
          <button class="btn sm primary" onclick="window.__hubAct('sync_apply')">Cloud Sync Apply</button>
        </div>
      </div>

      <div class="section-head"><h2>Active Data Pipelines (${pipelines.length})</h2></div>
      <div class="topo-grid">
        ${pipelines.map((pl) => `
          <div class="topo-card">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
              <div class="topo-flow">
                <span>${esc(pl.source_label)}</span>
                <span class="topo-arrow">→</span>
                <span>${esc(pl.target_label)}</span>
              </div>
              <span class="pill ${pl.status === "healthy" ? "ok" : (pl.status === "critical" ? "danger" : "warn")}">${esc(pl.status)}</span>
            </div>
            <div class="page-sub">${esc(pl.provider)} · last run: <strong>${esc(pl.last_run || "—")}</strong>${pl.pending_count ? ` · ${pl.pending_count} pending` : ""}${pl.trash_count ? ` · ${pl.trash_count} trash/ignored` : ""}</div>
            <div class="row-sub" title="${esc(pl.detail)}">${esc(pl.detail)}</div>
          </div>
        `).join("")}
      </div>

      <div class="section-head"><h2>Vault &amp; Backup Freshness Matrix (${vaults.length})</h2></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Vault</th><th>Owner</th><th>Status</th><th>Files / Size</th><th>Latest Write</th><th>SLA</th><th></th></tr></thead>
          <tbody>
            ${vaults.map((v) => `
              <tr>
                <td>
                  <strong>${esc(v.name)}</strong>
                  <div class="page-sub mono">${esc(v.path)}</div>
                </td>
                <td><span class="pill">${esc(v.ownership)}</span></td>
                <td><span class="pill ${v.status === "healthy" ? "ok" : (v.status === "missing" ? "danger" : "warn")}">${esc(v.status)}</span></td>
                <td class="mono">${v.file_count} · ${humanSize(v.size_bytes)}</td>
                <td class="mono">${esc(v.latest_write || "—")}</td>
                <td class="mono">${v.sla_days ? v.sla_days + "d" : "—"}</td>
                <td><button class="btn sm" onclick="window.__hubOpen({path:'${esc(v.path.replace(/\\/g, "\\\\"))}', reveal:true})">Open</button></td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>

      <div class="section-head"><h2>Drive Storage</h2></div>
      <div class="grid-3">
        ${drives.map((dr) => `
          <div class="card">
            <div class="card-title"><span>Drive ${esc(dr.letter)}:</span><span class="pill ${dr.status === "healthy" ? "ok" : dr.status}">${dr.pct_used}% used</span></div>
            <div class="kpi-val">${humanSize(dr.free_bytes)} <span style="font-size:12px;font-weight:500;color:var(--muted)">free</span></div>
            <div class="kpi-sub">${humanSize(dr.used_bytes)} used of ${humanSize(dr.total_bytes)}</div>
            <div class="bar-track" style="margin-top:8px"><div class="bar-fill ${esc(dr.status)}" style="width:${Math.min(100, dr.pct_used)}%"></div></div>
          </div>
        `).join("")}
      </div>
    `;
  }

  function renderQueues() {
    const d = state.data;
    const pending = d.health_pending || [];
    const ignored = d.health_ignored || [];
    const staging = d.chp_staging || [];
    const routines = d.routines || [];
    const services = d.services || [];
    const modes = services.filter((s) => s.kind === "mode");
    const localSvcs = services.filter((s) => s.kind === "service");
    const startups = services.filter((s) => s.kind === "startup");

    let body = "";
    if (state.queueTab === "health") {
      body = `
        <div class="filter-bar">
          <button class="chip-btn ${!state.healthShowIgnored ? "active" : ""}" onclick="window.__hubHealthToggle(false)">Pending (${pending.length})</button>
          <button class="chip-btn ${state.healthShowIgnored ? "active" : ""}" onclick="window.__hubHealthToggle(true)">Ignored (${ignored.length})</button>
          <button class="btn sm primary" style="margin-left:auto" onclick="window.__hubOpenFhh()">Open Family Health Hub (Inbox)</button>
        </div>
        <div class="list">
          ${!state.healthShowIgnored ? (
            pending.map((item) => `
              <div class="row-card">
                <div class="row-main">
                  <div class="row-title"><span class="pill accent">${esc(item.person)}</span><span>${esc(item.rel)}</span></div>
                  <div class="row-sub">${item.size_mb != null ? item.size_mb.toFixed(2) + " MB · " : ""}Present in MEGA Health, not yet in FHH vault</div>
                </div>
                <div class="row-actions">
                  <button class="btn sm" onclick="window.__hubOpen({kind:'health_doc', rel:'${esc(item.rel.replace(/\\/g, "\\\\"))}'})">Open Doc</button>
                  <button class="btn sm" onclick="window.__hubOpen({kind:'health_doc', rel:'${esc(item.rel.replace(/\\/g, "\\\\"))}', reveal:true})">Folder</button>
                  <button class="btn sm danger" onclick="window.__hubHealthIgnore('${esc(item.rel.replace(/\\/g, "\\\\"))}')">Ignore</button>
                </div>
              </div>
            `).join("") || `<div class="card empty">Nothing pending — MEGA Health is fully imported into Family Health Hub.</div>`
          ) : (
            ignored.map((rel) => `
              <div class="row-card">
                <div class="row-main"><div class="row-title">${esc(rel)}</div><div class="row-sub">Dismissed in shared FHH/Hub ignore list</div></div>
                <div class="row-actions">
                  <button class="btn sm primary" onclick="window.__hubHealthRestore('${esc(rel.replace(/\\/g, "\\\\"))}')">Restore</button>
                </div>
              </div>
            `).join("") || `<div class="card empty">No ignored health documents.</div>`
          )}
        </div>
      `;
    } else if (state.queueTab === "chp") {
      const chpSvcs = localSvcs.filter((s) => s.domain === "work");
      body = `
        <div class="grid-2">
          <div class="card">
            <div class="card-title"><span>Desktop\\Staging files (${staging.length})</span><button class="btn sm" onclick="window.__hubOpen({path:'${esc((d.vaults.find(v=>v.id==="chp-staging")?.path || "").replace(/\\/g, "\\\\"))}', reveal:true})">Open Folder</button></div>
            <div class="list">
              ${staging.map((f) => `
                <div class="row-card">
                  <div class="row-main">
                    <div class="row-title">${esc(f.name)}</div>
                    <div class="row-sub">${humanSize(f.size_bytes)} · ${esc(f.modified_at)}</div>
                  </div>
                  <button class="btn sm" onclick="window.__hubOpen({path:'${esc(f.path.replace(/\\/g, "\\\\"))}'})">Open</button>
                </div>
              `).join("") || `<div class="empty">Staging folder is clean.</div>`}
            </div>
          </div>
          <div class="card">
            <div class="card-title"><span>CHP &amp; Shift Local Services</span></div>
            <div class="list">
              ${chpSvcs.map((s) => `
                <div class="row-card">
                  <div class="row-main">
                    <div class="row-title">
                      <span>${esc(s.name)}</span>
                      <span class="pill ${s.running ? "ok" : ""}">${s.running ? "Running" : "Stopped"}</span>
                      <span class="pill mono">:${s.port}</span>
                      ${s.conflict_with ? `<span class="pill danger">conflict: ${esc(s.conflict_with)}</span>` : ""}
                    </div>
                    <div class="row-sub">${esc(s.detail)}</div>
                  </div>
                  <div class="row-actions">
                    <button class="btn sm primary" onclick="window.__hubOpen({path:'${esc(s.target.replace(/\\/g, "\\\\"))}'})">Start</button>
                  </div>
                </div>
              `).join("")}
            </div>
          </div>
        </div>
      `;
    } else {
      body = `
        <div class="grid-2">
          <div class="card">
            <div class="card-title"><span>Cross-Project Routines (${routines.length})</span></div>
            <div class="list">
              ${routines.map((r) => `
                <div class="row-card">
                  <div class="row-main">
                    <div class="row-title">${esc(r.name)} <span class="pill">${r.step_count} step(s)</span></div>
                    <div class="row-sub mono">${esc((r.steps || []).map(s => s.action + (s.project ? ":" + s.project : "")).join(" → "))}</div>
                  </div>
                  <button class="btn sm primary" onclick="window.__hubAct('routine',{name:'${esc(r.name)}'})">Run</button>
                </div>
              `).join("")}
            </div>
          </div>
          <div class="card">
            <div class="card-title"><span>Workstation Modes &amp; Services</span></div>
            <div class="list">
              ${modes.concat(localSvcs).map((s) => `
                <div class="row-card">
                  <div class="row-main">
                    <div class="row-title">
                      <span>${esc(s.name)}</span>
                      ${s.port ? `<span class="pill mono">:${s.port}</span>` : `<span class="pill">${esc(s.kind)}</span>`}
                      ${s.running ? `<span class="pill ok">running</span>` : ""}
                    </div>
                    <div class="row-sub">${esc(s.detail)}</div>
                  </div>
                  <button class="btn sm" onclick="window.__hubOpen({path:'${esc(s.target.replace(/\\/g, "\\\\"))}'})">Launch</button>
                </div>
              `).join("")}
            </div>
          </div>
        </div>
        <div class="section-head"><h2>Windows Startup Inventory (${startups.length})</h2></div>
        <div class="quick-strip">
          ${startups.map((st) => `<button class="quick-chip" onclick="window.__hubOpen({path:'${esc(st.target.replace(/\\/g, "\\\\"))}', reveal:true})">${esc(st.name)} <span class="sub">${esc(st.detail)}</span></button>`).join("")}
        </div>
      `;
    }

    return `
      <div class="page-head">
        <div>
          <h1 class="page-title">Queues &amp; Workflows</h1>
          <div class="page-sub">Domain intake queues, BIFPCL/CHP daily staging, routines, and workstation modes</div>
        </div>
      </div>
      <div class="filter-bar">
        <button class="chip-btn ${state.queueTab === "health" ? "active" : ""}" onclick="window.__hubQueueTab('health')">Health Docs (${pending.length})</button>
        <button class="chip-btn ${state.queueTab === "chp" ? "active" : ""}" onclick="window.__hubQueueTab('chp')">CHP &amp; Work (${staging.length})</button>
        <button class="chip-btn ${state.queueTab === "routines" ? "active" : ""}" onclick="window.__hubQueueTab('routines')">Routines, Modes &amp; Startup</button>
      </div>
      ${body}
    `;
  }

  function renderKnowledge() {
    const q = state.knowledgeQuery.toLowerCase().trim();
    const allApps = (state.data.services || []).filter((s) => s.kind === "app" && domainMatches(s.domain));
    const apps = q ? allApps.filter((a) => (a.name + " " + a.target).toLowerCase().includes(q)) : allApps;
    const items = (state.knowledgeItems || []).filter((k) => {
      if (!domainMatches(k.domain)) return false;
      if (q && !(k.title + " " + k.rel_display + " " + (k.snippet || "")).toLowerCase().includes(q)) return false;
      return true;
    });

    const appGroupOf = (name) => {
      const n = name.toLowerCase();
      if (["conduit", "fhh", "finance", "cloudsync"].includes(n)) return "Core Apps";
      if (["antigravity", "opencode", "chatgpt", "keyring", "pocket"].includes(n)) return "Dev & AI Tools";
      return "Utilities & Media";
    };
    const appDisplayName = {
      conduit: "Conduit",
      fhh: "Family Health Hub",
      finance: "Finance OS",
      cloudsync: "Cloud Sync",
      antigravity: "Antigravity",
      opencode: "OpenCode",
      chatgpt: "ChatGPT",
      keyring: "KeyRing",
      pocket: "API Key Pocket",
      batterypulse: "BatteryPulse",
      videocut: "VideoCut Joiner",
      videounifier: "Video Unifier Pro",
    };
    const groups = ["Core Apps", "Dev & AI Tools", "Utilities & Media"];

    return `
      <div class="page-head">
        <div>
          <h1 class="page-title">Apps &amp; Daily Tools</h1>
          <div class="page-sub">${apps.length} desktop apps · ${items.length} curated HTML tools (strict mode — edit in Settings)</div>
        </div>
        <input class="input" id="know-search" style="width:240px" value="${esc(state.knowledgeQuery)}" placeholder="Filter apps &amp; tools..." />
      </div>

      ${groups.map((grp) => {
        const list = apps.filter((a) => appGroupOf(a.name) === grp);
        if (!list.length) return "";
        return `
          <div class="section-head"><h2>${esc(grp)} (${list.length})</h2></div>
          <div class="grid-4" style="margin-bottom:14px">
            ${list.map((a) => `
              <div class="card" style="display:flex;flex-direction:column;justify-content:space-between;gap:8px;cursor:pointer" onclick="window.__hubOpen({kind:'app', name:'${esc(a.name)}'})">
                <div>
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
                    <strong>${esc(appDisplayName[a.name.toLowerCase()] || a.name)}</strong>
                    <span class="pill ${a.exists ? "ok" : "danger"}">${a.exists ? "ready" : "missing"}</span>
                  </div>
                  <div class="row-sub mono" style="margin-top:4px" title="${esc(a.target)}">${esc(a.name)}</div>
                </div>
                <button class="btn sm primary" onclick="event.stopPropagation(); window.__hubOpen({kind:'app', name:'${esc(a.name)}'})">Launch</button>
              </div>
            `).join("")}
          </div>
        `;
      }).join("")}

      <div class="section-head">
        <h2>Daily HTML Tools (${items.length})</h2>
        <span class="page-sub">Opens directly in your default browser</span>
      </div>
      <div class="grid-2">
        ${items.map((k) => `
          <div class="row-card" style="cursor:pointer" onclick="window.__hubOpen({path:'${esc(k.path.replace(/\\/g, "\\\\"))}'})">
            <div class="row-main">
              <div class="row-title">
                <span class="pill accent">HTML</span>
                <span>${esc(k.title)}</span>
              </div>
              <div class="row-sub">${esc(k.rel_display)}</div>
            </div>
            <div class="row-actions" onclick="event.stopPropagation()">
              <button class="btn sm primary" onclick="window.__hubOpen({path:'${esc(k.path.replace(/\\/g, "\\\\"))}'})">Launch</button>
              <button class="btn sm" onclick="window.__hubOpen({path:'${esc(k.path.replace(/\\/g, "\\\\"))}', reveal:true})">Reveal</button>
            </div>
          </div>
        `).join("") || `<div class="card empty">No HTML tools match this filter.</div>`}
      </div>
    `;
  }

  function renderActivity() {
    const ops = state.data.recent_operations || [];
    const consoleText = state.selectedOpId
      ? state.selectedOpLog
      : (state.liveLines.length ? state.liveLines.join("\n") : "Ready. Run any Build, Backup, Sync, Routine, or Doctor action to stream live output here — or click an operation below to view its persisted log.");

    return `
      <div class="page-head">
        <div>
          <h1 class="page-title">Activity &amp; Live Terminal</h1>
          <div class="page-sub">Real-time SSE output streaming with full durable logs in operations.db</div>
        </div>
        <div class="row-actions">
          <button class="btn sm" onclick="window.__hubAct('doctor')">Run Doctor</button>
          <button class="btn sm" onclick="window.__hubClearConsole()">Show Live Stream</button>
        </div>
      </div>

      <div class="card" style="margin-bottom:14px">
        <div class="card-title">
          <span>${state.selectedOpId ? `Persisted Log — Operation #${state.selectedOpId}` : (state.liveRunningOp ? `Live Stream — Operation #${state.liveRunningOp}` : "Live Output Stream")}</span>
          <span class="mono">${state.liveRunningOp ? "RUNNING" : "IDLE"}</span>
        </div>
        <pre id="live-console" class="console">${esc(consoleText)}</pre>
      </div>

      <div class="section-head"><h2>Operation History (${ops.length})</h2></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>ID</th><th>Status</th><th>Kind</th><th>Target</th><th>Started</th><th>Duration</th><th></th></tr></thead>
          <tbody>
            ${ops.map((o) => `
              <tr style="cursor:pointer" onclick="window.__hubViewOpLog(${o.id})">
                <td class="mono">#${o.id}</td>
                <td><span class="pill ${o.status === "succeeded" ? "ok" : (o.status === "running" ? "accent" : "danger")}">${esc(o.status)}</span></td>
                <td>${esc(o.kind)}</td>
                <td><strong>${esc(o.project || o.task || "—")}</strong> <span class="page-sub">${esc(o.message || "")}</span></td>
                <td class="mono">${esc((o.started_at || "").replace("T", " ").slice(0, 19))}</td>
                <td class="mono">${o.duration_ms != null ? (o.duration_ms / 1000).toFixed(1) + "s" : "—"}</td>
                <td onclick="event.stopPropagation()">
                  <button class="btn sm" onclick="window.__hubViewOpLog(${o.id})">Log</button>
                  ${o.status === "failed" ? `<button class="btn sm primary" onclick="window.__hubRetryOp(${o.id})">Retry</button>` : ""}
                </td>
              </tr>
            `).join("") || `<tr><td colspan="7" class="empty">No recorded operations yet.</td></tr>`}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderSettings() {
    const adapters = state.data.adapters || [];
    const ch = state.data.config_health || { errors: [], warnings: [] };
    const doc = state.doctorResult;

    return `
      <div class="page-head">
        <div>
          <h1 class="page-title">Settings, Adapters &amp; Diagnostics</h1>
          <div class="page-sub">Atomic validated config.json management, live adapter telemetry, and workstation health checks</div>
        </div>
        <div class="row-actions">
          <button class="btn sm" onclick="window.__hubRunDoctorInline()">Run Doctor</button>
          <button class="btn sm primary" onclick="window.__hubRefresh()">Refresh All Adapters</button>
        </div>
      </div>

      <div class="grid-2" style="margin-bottom:14px">
        <div class="card">
          <div class="card-title"><span>Plugin Adapters (${adapters.length})</span></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Adapter</th><th>Status</th><th>Time</th><th>Summary</th></tr></thead>
              <tbody>
                ${adapters.map((a) => `
                  <tr>
                    <td class="mono"><strong>${esc(a.adapter_id)}</strong></td>
                    <td><span class="pill ${a.status === "ok" ? "ok" : "danger"}">${esc(a.status)}</span></td>
                    <td class="mono">${a.duration_ms} ms</td>
                    <td>${esc(a.error || a.summary)}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-title"><span>System Doctor</span><span class="pill ${ch.errors.length ? "danger" : "ok"}">${ch.errors.length ? ch.errors.length + " config err" : "Config Valid"}</span></div>
          ${doc ? `<pre class="console" style="height:210px">${esc(doc.lines.join("\n"))}</pre>` : `<div class="empty">Click <strong>Run Doctor</strong> to validate every configured path, tool, and permission.</div>`}
        </div>
      </div>

      <div class="card">
        <div class="card-title">
          <span>config.json (Validated Atomic Save)</span>
          <button class="btn sm primary" onclick="window.__hubSaveConfig()">Validate &amp; Save</button>
        </div>
        <textarea id="config-editor" class="config-editor mono" spellcheck="false">${esc(state.configDraft || "Loading config.json...")}</textarea>
      </div>
    `;
  }

  function renderView() {
    const main = $("main-content");
    let html = "";
    if (state.view === "home") html = renderHome();
    else if (state.view === "projects") html = renderProjects();
    else if (state.view === "vaults") html = renderVaults();
    else if (state.view === "queues") html = renderQueues();
    else if (state.view === "knowledge") html = renderKnowledge();
    else if (state.view === "activity") html = renderActivity();
    else if (state.view === "settings") html = renderSettings();
    main.innerHTML = html;

    // Bind live search inputs without losing focus
    const ps = $("proj-search");
    if (ps) {
      ps.oninput = (e) => {
        state.projQuery = e.target.value;
        const pos = ps.selectionStart;
        renderView();
        const next = $("proj-search");
        if (next) { next.focus(); next.setSelectionRange(pos, pos); }
      };
    }
    const ks = $("know-search");
    if (ks) {
      ks.oninput = (e) => {
        state.knowledgeQuery = e.target.value;
        const pos = ks.selectionStart;
        renderView();
        const next = $("know-search");
        if (next) { next.focus(); next.setSelectionRange(pos, pos); }
      };
    }
    const con = $("live-console");
    if (con && !state.selectedOpId) con.scrollTop = con.scrollHeight;
  }

  function debounce(fn, ms) {
    let t;
    return function (...args) { clearTimeout(t); t = setTimeout(() => fn.apply(this, args), ms); };
  }

  // ---------- Project Detail Drawer ----------
  async function openProjectDrawer(pid, silent = false) {
    state.activeDrawerProjectId = pid;
    let p = (state.data.projects || []).find((x) => x.id === pid);
    if (!p) return;
    if (!silent) {
      $("drawer-backdrop").classList.remove("hidden");
    }
    renderDrawerHtml(p, null);
    try {
      const full = await api(`/api/projects/${encodeURIComponent(pid)}`);
      if (state.activeDrawerProjectId === pid) renderDrawerHtml(full, full.recent_operations || []);
    } catch (_) {}
  }

  function renderDrawerHtml(p, recentOps) {
    const tasks = Object.keys(p.tasks || {});
    $("drawer").innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px">
        <div>
          <h2 style="margin:0;font-size:18px">${esc(p.name)}</h2>
          <div class="page-sub mono" style="margin-top:3px;word-break:break-all">${esc(p.path)}</div>
        </div>
        <button class="btn sm" onclick="window.__hubCloseDrawer()">Close</button>
      </div>

      <div style="display:flex;flex-wrap:wrap;gap:6px">
        <span class="pill accent">${esc(p.domain)}</span>
        <span class="pill">${esc(p.stack)}</span>
        <span class="pill ${p.configured ? "ok" : ""}">${p.configured ? "Hub-Managed" : "Auto-Discovered"}</span>
        ${p.is_repo ? `<span class="pill ${p.dirty ? "warn" : "ok"}">${esc(p.branch)}${p.dirty ? " · " + p.dirty + " dirty" : " · clean"}</span>` : `<span class="pill">No Git</span>`}
        ${p.deploy_drift ? `<span class="pill warn">Deploy Drift</span>` : ""}
      </div>

      <div style="display:flex;flex-wrap:wrap;gap:6px">
        <button class="btn sm" onclick="window.__hubOpen({path:'${esc(p.path.replace(/\\/g, "\\\\"))}', reveal:true})">Open Folder</button>
        <button class="btn sm" onclick="window.__hubOpen({path:'${esc(p.path.replace(/\\/g, "\\\\"))}', terminal:true})">Open Terminal</button>
        ${p.configured ? `<button class="btn sm primary" onclick="window.__hubAct('build',{project:'${esc(p.id)}'})">Build &amp; Deploy</button>` : ""}
        ${p.configured && tasks.includes("build:apk") ? `<button class="btn sm" onclick="window.__hubAct('build',{project:'${esc(p.id)}', apk:true})">Build + APK</button>` : ""}
        ${p.configured ? `<button class="btn sm" onclick="window.__hubAct('backup',{project:'${esc(p.id)}'})">Backup</button>` : ""}
        ${p.configured && p.deploy_path ? `<button class="btn sm" onclick="window.__hubAct('rollback',{project:'${esc(p.id)}'})">Rollback</button>` : ""}
      </div>

      <div class="card">
        <div class="card-title"><span>Ground-Truth Telemetry</span></div>
        <div class="list" style="font-size:12px">
          <div><strong>Commit:</strong> <span class="mono">${esc(p.commit_hash || "—")}</span> (${esc(p.commit_date || "—")}) ${esc(p.commit_subject || "")}</div>
          <div><strong>Deployed Binary:</strong> <span class="mono">${esc(p.deploy_path || "none")}</span> ${p.deploy_mtime ? `(${esc(p.deploy_mtime)})` : ""}</div>
          <div><strong>Backups:</strong> ${p.backup_count} archive(s) · latest ${esc(p.last_backup)}</div>
          <div><strong>Build / Cache Size:</strong> ${humanSize(p.cache_bytes)}</div>
          ${p.remote_url ? `<div><strong>Remote:</strong> <span class="mono">${esc(p.remote_url)}</span></div>` : ""}
        </div>
      </div>

      ${(p.dirty_sample || []).length ? `
        <div class="card">
          <div class="card-title"><span>Uncommitted Files (${p.dirty})</span></div>
          <pre class="console" style="height:120px">${esc(p.dirty_sample.join("\n"))}</pre>
        </div>
      ` : ""}

      ${(p.docs || []).length ? `
        <div class="card">
          <div class="card-title"><span>Project Docs (${p.docs.length})</span></div>
          <div class="quick-strip" style="margin:0">
            ${p.docs.map((doc) => `<button class="quick-chip" onclick="window.__hubOpen({path:'${esc(doc.path.replace(/\\/g, "\\\\"))}'})">${esc(doc.name)}</button>`).join("")}
          </div>
        </div>
      ` : ""}

      ${recentOps && recentOps.length ? `
        <div class="card">
          <div class="card-title"><span>Recent Operations</span></div>
          <div class="list">
            ${recentOps.slice(0, 6).map((o) => `
              <div class="row-card" style="cursor:pointer" onclick="window.__hubCloseDrawer(); window.__hubViewOpLog(${o.id}); window.__hubNav('activity')">
                <div class="row-main"><div class="row-title"><span class="pill ${o.status === "succeeded" ? "ok" : "danger"}">${esc(o.status)}</span> #${o.id} ${esc(o.kind)}</div></div>
                <span class="page-sub mono">${esc((o.started_at || "").slice(0, 16))}</span>
              </div>
            `).join("")}
          </div>
        </div>
      ` : ""}
    `;
  }

  // ---------- Ctrl+K Command Palette ----------
  function openCmdk() {
    state.cmdkOpen = true;
    $("cmdk-backdrop").classList.remove("hidden");
    const inp = $("cmdk-input");
    inp.value = "";
    inp.focus();
    runCmdkSearch("");
  }

  function closeCmdk() {
    state.cmdkOpen = false;
    $("cmdk-backdrop").classList.add("hidden");
  }

  async function runCmdkSearch(q) {
    try {
      const res = await api(`/api/search?q=${encodeURIComponent(q)}`);
      const flat = [];
      const addGroup = (group, arr, mapper) => {
        (arr || []).slice(0, 6).forEach((item) => flat.push(Object.assign({ group }, mapper(item))));
      };
      addGroup("Projects", res.projects, (p) => ({
        title: p.name, sub: `${p.domain} · ${p.stack} · ${p.path}`,
        run: () => { closeCmdk(); openProjectDrawer(p.id); },
      }));
      addGroup("Knowledge & HTML Tools", res.knowledge, (k) => ({
        title: k.title, sub: `${k.kind} · ${k.rel_display}`,
        run: () => {
          closeCmdk();
          if (k.kind === "html_tool" || k.path.toLowerCase().endsWith(".html") || k.path.toLowerCase().endsWith(".pdf")) {
            openTarget({ path: k.path });
          } else {
            window.__hubReadDoc(k.id);
          }
        },
      }));
      addGroup("Apps & Modes", res.services, (s) => ({
        title: s.name, sub: `${s.kind} · ${s.detail}`,
        run: () => { closeCmdk(); window.__hubLaunchService(s.id); },
      }));
      addGroup("Vaults", res.vaults, (v) => ({
        title: v.name, sub: `${v.status} · ${v.path}`,
        run: () => { closeCmdk(); openTarget({ path: v.path, reveal: true }); },
      }));
      state.cmdkItems = flat;
      state.cmdkIndex = 0;
      renderCmdk();
    } catch (_) {}
  }

  function renderCmdk() {
    const el = $("cmdk-results");
    if (!state.cmdkItems.length) {
      el.innerHTML = `<div class="empty">No results found.</div>`;
      return;
    }
    let lastG = "";
    el.innerHTML = state.cmdkItems.map((it, idx) => {
      let hdr = "";
      if (it.group !== lastG) { lastG = it.group; hdr = `<div class="cmdk-group">${esc(it.group)}</div>`; }
      return `${hdr}<div class="cmdk-row ${idx === state.cmdkIndex ? "selected" : ""}" data-idx="${idx}" onclick="window.__hubCmdkRun(${idx})">
        <div class="row-main"><div class="row-title">${esc(it.title)}</div><div class="row-sub">${esc(it.sub)}</div></div>
      </div>`;
    }).join("");
  }

  // ---------- Settings ----------
  async function loadSettingsData() {
    try {
      const cfg = await api("/api/config");
      state.configDraft = JSON.stringify(cfg.raw, null, 2);
      if (state.view === "settings") renderView();
    } catch (_) {}
  }

  // ---------- SSE Live Stream ----------
  function connectSSE() {
    if (!TOKEN || typeof EventSource === "undefined") return;
    const es = new EventSource(`/api/events?token=${encodeURIComponent(TOKEN)}`);
    es.onmessage = (evt) => {
      try {
        const ev = JSON.parse(evt.data);
        if (ev.type === "catalog_updated") {
          refreshOverview();
        } else if (ev.type === "op_start") {
          state.liveRunningOp = ev.operation_id;
          state.selectedOpId = null;
          state.liveLines.push(`\n=== Operation #${ev.operation_id}: ${ev.kind} ${ev.project || ev.task || ""} ===`);
          updateSidebarChrome();
          if (state.view === "activity") renderView();
        } else if (ev.type === "op_log") {
          state.liveLines.push(`${ev.timestamp} ${ev.line}`);
          if (state.liveLines.length > 800) state.liveLines.splice(0, 200);
          if (state.view === "activity" && !state.selectedOpId) {
            const con = $("live-console");
            if (con) { con.textContent = state.liveLines.join("\n"); con.scrollTop = con.scrollHeight; }
          }
        } else if (ev.type === "op_finish") {
          state.liveRunningOp = null;
          toast(`Operation #${ev.operation_id} ${ev.status} (exit ${ev.exit_code})`);
          refreshOverview();
        }
      } catch (_) {}
    };
    es.onerror = () => {
      es.close();
      setTimeout(connectSSE, 3000);
    };
  }

  // ---------- Global Window Bridges for Inline Handlers ----------
  window.__hubNav = setView;
  window.__hubAct = runAction;
  window.__hubOpen = openTarget;
  window.__hubRefresh = triggerFullRefresh;
  window.__hubProjectDrawer = openProjectDrawer;
  window.__hubCloseDrawer = () => { state.activeDrawerProjectId = null; $("drawer-backdrop").classList.add("hidden"); };
  window.__hubProjDomain = (dom) => { state.projDomain = dom; renderView(); };
  window.__hubProjFilter = (f) => { state.projFilter = f; renderView(); };
  window.__hubQueueTab = (t) => { state.queueTab = t; renderView(); };
  window.__hubHealthToggle = (ign) => { state.healthShowIgnored = ign; renderView(); };
  window.__hubKnowKind = async (k) => {
    state.knowledgeKind = k;
    state.knowledgeItems = await api(`/api/knowledge?kind=${encodeURIComponent(k)}&q=${encodeURIComponent(state.knowledgeQuery)}`).catch(() => state.knowledgeItems);
    renderView();
  };
  window.__hubOpenFhh = async () => {
    try { await api("/api/health/open-fhh", { method: "POST" }); toast("Staged manifest & launched Family Health Hub."); }
    catch (e) { toast(`Error: ${e.message}`); }
  };
  window.__hubHealthIgnore = async (rel) => {
    await api("/api/health/ignore", { method: "POST", body: { rel } });
    toast(`Ignored: ${rel}`);
    refreshOverview();
  };
  window.__hubHealthRestore = async (rel) => {
    await api("/api/health/restore", { method: "POST", body: { rel } });
    toast(`Restored: ${rel}`);
    refreshOverview();
  };
  window.__hubLaunchService = (sid) => {
    const s = (state.data.services || []).find((x) => x.id === sid);
    if (!s) return;
    if (s.kind === "app") openTarget({ kind: "app", name: s.name });
    else openTarget({ path: s.target });
  };
  window.__hubReadDoc = async (kid) => {
    try {
      const res = await api(`/api/knowledge/read?id=${encodeURIComponent(kid)}`);
      state.activeDoc = res.item;
      $("doc-title").textContent = res.item.title;
      $("doc-path").textContent = res.item.path;
      $("doc-body").textContent = res.content;
      $("doc-backdrop").classList.remove("hidden");
    } catch (e) { toast(`Could not read: ${e.message}`); }
  };
  window.__hubViewOpLog = async (opId) => {
    try {
      const res = await api(`/api/operations/${opId}/log`);
      state.selectedOpId = opId;
      state.selectedOpLog = res.log || "(empty log)";
      renderView();
    } catch (e) { toast(`Log error: ${e.message}`); }
  };
  window.__hubClearConsole = () => { state.selectedOpId = null; renderView(); };
  window.__hubRetryOp = async (opId) => {
    await api(`/api/operations/${opId}/retry`, { method: "POST" });
    toast(`Retrying operation #${opId}`);
  };
  window.__hubRunDoctorInline = async () => {
    state.doctorResult = await api("/api/doctor");
    renderView();
  };
  window.__hubSaveConfig = async () => {
    const ed = $("config-editor");
    if (!ed) return;
    try {
      const parsed = JSON.parse(ed.value);
      const res = await api("/api/config", { method: "POST", body: { raw: parsed } });
      state.configDraft = JSON.stringify(parsed, null, 2);
      toast(res.warnings && res.warnings.length ? `Saved with ${res.warnings.length} warning(s)` : "Config validated & saved!");
      refreshOverview();
    } catch (e) { toast(`Validation failed: ${e.message}`); }
  };
  window.__hubCmdkRun = (idx) => {
    const it = state.cmdkItems[idx];
    if (it) it.run();
  };

  // ---------- Static Wireup ----------
  document.querySelectorAll(".nav-item").forEach((b) => b.addEventListener("click", () => setView(b.dataset.view)));
  document.querySelectorAll("#mode-switch button").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === state.mode);
    b.addEventListener("click", () => {
      state.mode = b.dataset.mode;
      document.querySelectorAll("#mode-switch button").forEach((x) => x.classList.toggle("active", x.dataset.mode === state.mode));
      api("/api/prefs", { method: "POST", body: { workspace_mode: state.mode } }).catch(() => {});
      updateSidebarChrome();
      renderView();
    });
  });

  $("btn-cmdk").addEventListener("click", openCmdk);
  $("btn-refresh").addEventListener("click", triggerFullRefresh);
  $("btn-theme").addEventListener("click", () => {
    state.theme = state.theme === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", state.theme);
    api("/api/prefs", { method: "POST", body: { theme: state.theme } }).catch(() => {});
    updateSidebarChrome();
  });
  $("btn-quit").addEventListener("click", async () => {
    await api("/api/window/quit", { method: "POST" }).catch(() => {});
    window.close();
  });

  $("drawer-backdrop").addEventListener("click", (e) => { if (e.target.id === "drawer-backdrop") window.__hubCloseDrawer(); });
  $("cmdk-backdrop").addEventListener("click", (e) => { if (e.target.id === "cmdk-backdrop") closeCmdk(); });
  $("doc-backdrop").addEventListener("click", (e) => { if (e.target.id === "doc-backdrop") $("doc-backdrop").classList.add("hidden"); });
  $("doc-close").addEventListener("click", () => $("doc-backdrop").classList.add("hidden"));
  $("doc-open-ext").addEventListener("click", () => { if (state.activeDoc) openTarget({ path: state.activeDoc.path }); });
  $("doc-reveal").addEventListener("click", () => { if (state.activeDoc) openTarget({ path: state.activeDoc.path, reveal: true }); });
  $("cmdk-input").addEventListener("input", debounce((e) => runCmdkSearch(e.target.value), 80));

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      state.cmdkOpen ? closeCmdk() : openCmdk();
    } else if (e.key === "Escape") {
      if (state.cmdkOpen) closeCmdk();
      else if (!$("doc-backdrop").classList.contains("hidden")) $("doc-backdrop").classList.add("hidden");
      else if (state.activeDrawerProjectId) window.__hubCloseDrawer();
    } else if (state.cmdkOpen && (e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Enter")) {
      e.preventDefault();
      if (!state.cmdkItems.length) return;
      if (e.key === "ArrowDown") state.cmdkIndex = (state.cmdkIndex + 1) % state.cmdkItems.length;
      else if (e.key === "ArrowUp") state.cmdkIndex = (state.cmdkIndex - 1 + state.cmdkItems.length) % state.cmdkItems.length;
      else if (e.key === "Enter") { state.cmdkItems[state.cmdkIndex].run(); return; }
      renderCmdk();
    } else if (e.key === "F5") {
      e.preventDefault();
      triggerFullRefresh();
    }
  });

  // Synchronous initial paint — 0 ms delay from pre-inlined __HUB_BOOT__!
  updateSidebarChrome();
  setView(state.view);
  connectSSE();
})();
