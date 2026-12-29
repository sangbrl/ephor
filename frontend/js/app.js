/* Ephor SPA Controller — 100% Local/Offline Vanilla JS */
(() => {
  const state = {
    me: null,
    demoMode: false,
    demoUser: "admin@acme.example.com",
    instances: [],
    currentInstance: null,
    templates: [],
    packs: [],
    auditReport: null,
    selectedRemediation: new Map(),
    editingRouteTeam: null,
    resourceQueue: [],
    discoveredResources: [],
  };

  const DEFAULT_SERVICE_YAML = `instance_id: production
environment: production
template: k8s-workload
service: checkout-bff
team: checkout
title: "Checkout BFF — Golden Signals"
folder: "Checkout & Cart"
datasource: prometheus-prod
tags:
  - tier:critical
  - domain:ecommerce
alerts:
  - name: "Checkout BFF High 5xx Rate"
    panel_id: 6
    threshold: 5.0
    for: 5m
    severity: critical
    summary: "5xx error rate exceeded 5% on checkout-bff."
  - name: "Checkout BFF High Latency P95"
    panel_id: 7
    threshold: 0.8
    for: 10m
    severity: warning
    summary: "P95 latency exceeded 800ms on checkout-bff."
`;

  const DEFAULT_PACK_YAML = `team: platform-sre
environment: production
folder: "Infrastructure"
datasource: prometheus-prod
targets:
  - name: "worker-prod-01.internal:9100"
    labels: { tier: compute, az: us-east-1a }
  - name: "worker-prod-02.internal:9100"
    labels: { tier: compute, az: us-east-1b }
  - name: "worker-prod-03.internal:9100"
    labels: { tier: compute, az: us-east-1c }
  - name: "db-proxy-01.internal:9100"
    labels: { tier: database, az: us-east-1a }
`;

  const $ = (id) => document.getElementById(id);

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => el.classList.add("hidden"), 3800);
  }

  async function apiFetch(url, options = {}) {
    const headers = Object.assign({ "Content-Type": "application/json" }, options.headers || {});
    if (state.demoMode && state.demoUser) {
      headers["X-Ephor-Demo-User"] = state.demoUser;
    }
    const resp = await fetch(url, { ...options, headers });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail || resp.statusText);
      throw new Error(detail);
    }
    return data;
  }

  function applyBranding(inst) {
    if (!inst) return;
    document.documentElement.style.setProperty("--brand-primary", inst.branding.primary_color || "#2563eb");
    document.documentElement.style.setProperty("--brand-accent", inst.branding.accent_color || "#0ea5e9");
    $("brandBadge").textContent = inst.branding.badge || inst.environment.toUpperCase();
  }

  function applyRbacUi() {
    const canEdit = Boolean(state.me?.permissions?.can_edit);
    document.querySelectorAll("[data-requires-edit='true']").forEach((btn) => {
      btn.disabled = !canEdit;
      btn.title = canEdit ? "" : "Viewer role has read-only permissions (RBAC).";
    });
  }

  async function loadMe() {
    const data = await apiFetch("/api/me");
    state.me = data.user;
    state.demoMode = Boolean(data.demo_mode);
    $("userBadge").textContent = `${state.me.display_name} (${state.me.role})`;
    if (state.demoMode) {
      $("demoPill").classList.remove("hidden");
      $("personaLabel").classList.remove("hidden");
      $("personaSelect").classList.remove("hidden");
    }
    applyRbacUi();
  }

  async function loadInstances() {
    const data = await apiFetch("/api/instances");
    state.instances = data.instances || [];
    const sel = $("instanceSelect");
    sel.innerHTML = state.instances
      .map((i) => `<option value="${esc(i.id)}">${esc(i.name)} (${esc(i.environment)})</option>`)
      .join("");
    if (state.instances.length) {
      state.currentInstance = state.instances[0];
      applyBranding(state.currentInstance);
    }
  }

  async function loadTemplates() {
    const data = await apiFetch("/api/templates");
    state.templates = data.templates || [];
    const grouped = {};
    state.templates.forEach((t) => {
      const p = (t.provider || "other").toUpperCase();
      if (!grouped[p]) grouped[p] = [];
      grouped[p].push(t);
    });
    const sel = $("templateSelect");
    if (!sel) return;
    sel.innerHTML = Object.entries(grouped)
      .map(
        ([prov, list]) =>
          `<optgroup label="${esc(prov)} (${list.length})">${list
            .map(
              (t) =>
                `<option value="${esc(t.id)}" ${t.id === "k8s-workload" ? "selected" : ""}>[${esc(t.category)}] ${esc(t.name)}</option>`
            )
            .join("")}</optgroup>`
      )
      .join("");
    updateTemplateDesc();
  }

  function updateTemplateDesc() {
    const tpl = state.templates.find((t) => t.id === $("templateSelect")?.value);
    if ($("templateDesc") && tpl) {
      $("templateDesc").textContent = `${tpl.description} (${tpl.datasource_type})`;
    }
  }

  async function onTemplateChange() {
    const tpl = state.templates.find((t) => t.id === $("templateSelect").value);
    if (!tpl) return;
    updateTemplateDesc();
    const inst = state.currentInstance;
    $("serviceYaml").value = `instance_id: ${inst.id}
environment: ${inst.environment}
template: ${tpl.id}
service: ${tpl.id}-main
team: platform-sre
title: "${tpl.name}"
folder: "${inst.default_folder}"
datasource: ${tpl.default_datasource}
tags:
  - tier:critical
`;
    await renderServicePreview();
  }

  // ---------------- TAB 1: SERVICE ONBOARDING ----------------
  async function lintService() {
    const inst = state.currentInstance;
    const data = await apiFetch("/api/services/lint", {
      method: "POST",
      body: JSON.stringify({ instance_id: inst.id, yaml_content: $("serviceYaml").value }),
    });
    renderLintBox(data);
    return data;
  }

  function renderLintBox(lint) {
    const box = $("serviceLintBox");
    if (lint.valid) {
      box.innerHTML = `<div class="badge badge-ok">Linter PASS — 0 blocking errors (${lint.warnings} warnings)</div>`;
    } else {
      const items = (lint.issues || [])
        .map((i) => `<li><strong>${esc(i.code)}</strong> [${esc(i.field)}]: ${esc(i.message)}</li>`)
        .join("");
      box.innerHTML = `<div class="badge badge-err">Linter BLOCKED — ${lint.blocking_errors} error(s)</div><ul style="margin:8px 0 0 18px; color:var(--err-fg);">${items}</ul>`;
    }
  }

  async function renderServicePreview() {
    const inst = state.currentInstance;
    const data = await apiFetch("/api/services/render", {
      method: "POST",
      body: JSON.stringify({ instance_id: inst.id, yaml_content: $("serviceYaml").value }),
    });
    renderLintBox(data.lint);
    const out = Object.entries(data.rendered.files)
      .map(([path, content]) => `=== ${path} ===\n${content}`)
      .join("\n\n");
    $("servicePreview").textContent = out;
  }

  async function openServicePr() {
    try {
      const inst = state.currentInstance;
      const data = await apiFetch("/api/services/pr", {
        method: "POST",
        body: JSON.stringify({ instance_id: inst.id, yaml_content: $("serviceYaml").value }),
      });
      renderLintBox(data.lint);
      const pr = data.pull_request;
      $("servicePrBox").innerHTML = `<div class="badge badge-ok">PR #${pr.pr_number} opened on ${esc(pr.repo)} (${esc(pr.branch)}) — ${pr.files_changed} files</div>`;
      showToast(`Pull Request #${pr.pr_number} opened!`);
    } catch (err) {
      showToast(`Failed to open PR: ${err.message}`);
    }
  }

  async function uploadZip() {
    const input = $("zipUploadInput");
    if (!input.files.length) return showToast("Select a .zip file first.");
    const fd = new FormData();
    fd.append("file", input.files[0]);
    const headers = state.demoMode ? { "X-Ephor-Demo-User": state.demoUser } : {};
    const resp = await fetch("/api/services/upload-zip", { method: "POST", headers, body: fd });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      $("zipResult").innerHTML = `<span class="badge badge-err">${esc(data.detail || "Upload rejected")}</span>`;
      return;
    }
    $("zipResult").innerHTML = `<span class="badge badge-ok">ZIP validated: ${data.files_count} safe manifest(s)</span>`;
  }

  // ---------------- TAB 2: ALERT PACKS ----------------
  async function loadPacks() {
    const data = await apiFetch("/api/packs");
    state.packs = data.packs || [];
    const grouped = {};
    state.packs.forEach((p) => {
      const prov = (p.provider || "custom").toUpperCase();
      if (!grouped[prov]) grouped[prov] = [];
      grouped[prov].push(p);
    });
    $("packSelect").innerHTML = Object.entries(grouped)
      .map(
        ([prov, list]) =>
          `<optgroup label="${esc(prov)} (${list.length})">${list
            .map(
              (p) =>
                `<option value="${esc(p.id)}" ${p.id === "prometheus-node-exporter" ? "selected" : ""}>[${esc(p.category)}] ${esc(p.name)} (${p.rules.length} rules/target)</option>`
            )
            .join("")}</optgroup>`
      )
      .join("");
    renderPackThresholds();
  }

  function renderPackThresholds() {
    const pack = state.packs.find((p) => p.id === $("packSelect").value);
    if (!pack) return;
    $("packThresholdsBox").innerHTML = pack.rules
      .map(
        (r) => `
      <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; margin-bottom:6px;">
        <span class="muted">${esc(r.title)} (${esc(r.unit)})</span>
        <input class="input pack-thr" data-rule-id="${esc(r.id)}" type="number" step="any" value="${esc(r.default_threshold)}" style="width:150px;" />
      </div>`
      )
      .join("");
  }

  function collectOverrides() {
    const overrides = {};
    document.querySelectorAll(".pack-thr").forEach((inp) => {
      const val = parseFloat(inp.value);
      if (!Number.isNaN(val)) overrides[inp.dataset.ruleId] = val;
    });
    return overrides;
  }

  async function renderPackBatch() {
    const inst = state.currentInstance;
    const data = await apiFetch("/api/packs/render", {
      method: "POST",
      body: JSON.stringify({
        instance_id: inst.id,
        pack_id: $("packSelect").value,
        inventory_yaml: $("packInventoryYaml").value,
        threshold_overrides: collectOverrides(),
      }),
    });
    $("packSummary").textContent = `${data.rules_count} rules generated for ${data.targets_count} targets (auto-paused=${data.alerts_paused_by_env}).`;
    const firstFile = Object.entries(data.files)[0];
    $("packPreview").textContent = firstFile ? `=== ${firstFile[0]} ===\n${firstFile[1]}` : "";
  }

  async function openPackPr() {
    try {
      const inst = state.currentInstance;
      const data = await apiFetch("/api/packs/pr", {
        method: "POST",
        body: JSON.stringify({
          instance_id: inst.id,
          pack_id: $("packSelect").value,
          inventory_yaml: $("packInventoryYaml").value,
          threshold_overrides: collectOverrides(),
        }),
      });
      const pr = data.pull_request;
      $("packPrBox").innerHTML = `<div class="badge badge-ok">PR #${pr.pr_number} opened (${data.batch.rules_count} rules) on ${esc(pr.repo)}</div>`;
      showToast(`Alert Pack PR #${pr.pr_number} opened!`);
    } catch (err) {
      showToast(`Failed to open batch PR: ${err.message}`);
    }
  }

  // ---------------- TAB 3: INCIDENTS & ROUTES ----------------
  async function loadIncidentsAndRoutes() {
    const inst = state.currentInstance;
    const [incData, routesData] = await Promise.all([
      apiFetch(`/api/incidents?instance_id=${encodeURIComponent(inst.id)}`),
      apiFetch(`/api/routes?instance_id=${encodeURIComponent(inst.id)}`),
    ]);

    const incBody = $("incidentsTableBody");
    incBody.innerHTML = (incData.incidents || [])
      .map((ev) => {
        const stBadge = ev.status === "firing" ? "badge-err" : "badge-ok";
        const canTicket = ev.status === "firing" && !ev.ticket_id && state.me?.permissions?.can_edit;
        return `<tr>
          <td><span class="badge ${stBadge}">${esc(ev.status.toUpperCase())}</span><br/><span class="muted">${esc(ev.severity)}</span></td>
          <td><strong>${esc(ev.alert_name)}</strong><br/><span class="muted">${esc(ev.summary)}</span></td>
          <td><code>${esc(ev.team_slug)}</code></td>
          <td>${(ev.notified_channels || []).map((c) => `<span class="badge badge-info">${esc(c)}</span>`).join(" ") || "<span class='muted'>No channel</span>"}
              ${ev.suppressed_count ? `<br/><span class="badge badge-warn">Anti-Storm: ${ev.suppressed_count} suppressed</span>` : ""}</td>
          <td>${ev.ticket_id ? `<span class="badge badge-ok">${esc(ev.ticket_id)}</span>` : "<span class='muted'>—</span>"}</td>
          <td><button class="btn btn-sm btn-primary btn-open-ticket" data-event-id="${esc(ev.id)}" ${canTicket ? "" : "disabled"}>Open Ticket</button></td>
        </tr>`;
      })
      .join("") || `<tr><td colspan="6" class="muted">No incidents recorded for this instance.</td></tr>`;

    document.querySelectorAll(".btn-open-ticket").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const res = await apiFetch(`/api/incidents/${btn.dataset.eventId}/ticket`, { method: "POST" });
          showToast(`Ticket ${res.ticket_id} created!`);
          await loadIncidentsAndRoutes();
        } catch (err) {
          showToast(`Failed to open ticket: ${err.message}`);
        }
      });
    });

    const s = routesData.summary;
    $("routesSummary").textContent = `Total: ${s.total} teams — Complete: ${s.complete} | Partial: ${s.partial} | Pending: ${s.pending}`;
    $("routesTableBody").innerHTML = (routesData.routes || [])
      .map((r) => {
        const cls = r.status === "Complete" ? "badge-ok" : r.status === "Partial" ? "badge-warn" : "badge-err";
        return `<tr>
          <td><strong>${esc(r.team_name)}</strong><br/><code>${esc(r.team_slug)}</code></td>
          <td><span class="badge ${cls}">${esc(r.status)}</span></td>
          <td>${(r.missing_channels || []).map((m) => `<span class="badge badge-neutral">${esc(m)}</span>`).join(" ") || "<span class='muted'>None</span>"}</td>
          <td>${r.cooldown_seconds}s</td>
          <td><button class="btn btn-sm btn-edit-route" data-team="${esc(r.team_slug)}" data-requires-edit="true">Configure</button></td>
        </tr>`;
      })
      .join("");

    document.querySelectorAll(".btn-edit-route").forEach((btn) => {
      btn.addEventListener("click", () => {
        const r = (routesData.routes || []).find((x) => x.team_slug === btn.dataset.team);
        if (!r) return;
        state.editingRouteTeam = r;
        $("editRouteTeamLabel").textContent = `${r.team_name} (${r.team_slug})`;
        $("editSlack").value = r.slack_webhook || "";
        $("editTeams").value = r.teams_webhook || "";
        $("editTelegram").value = r.telegram_chat_id || "";
        $("editDiscord").value = r.discord_webhook || "";
        $("editTicketProj").value = r.ticketing_project || "";
        $("editCooldown").value = r.cooldown_seconds || 300;
        $("routeEditorBox").classList.remove("hidden");
      });
    });
    applyRbacUi();
  }

  async function saveRoute() {
    if (!state.editingRouteTeam) return;
    try {
      const inst = state.currentInstance;
      await apiFetch(`/api/routes/${inst.id}/${state.editingRouteTeam.team_slug}`, {
        method: "PUT",
        body: JSON.stringify({
          team_name: state.editingRouteTeam.team_name,
          slack_webhook: $("editSlack").value,
          teams_webhook: $("editTeams").value,
          telegram_chat_id: $("editTelegram").value,
          discord_webhook: $("editDiscord").value,
          ticketing_project: $("editTicketProj").value,
          cooldown_seconds: parseInt($("editCooldown").value || "300", 10),
        }),
      });
      $("routeEditorBox").classList.add("hidden");
      showToast("Team route updated!");
      await loadIncidentsAndRoutes();
    } catch (err) {
      showToast(`Failed to save route: ${err.message}`);
    }
  }

  async function simulateWebhook() {
    try {
      const inst = state.currentInstance;
      const resp = await fetch(`/api/webhooks/grafana/${inst.id}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Ephor-Webhook-Token": "ephor-demo-webhook-secret",
        },
        body: JSON.stringify({
          status: "firing",
          alerts: [
            {
              status: "firing",
              fingerprint: `sim-${Date.now().toString(36)}`,
              labels: {
                alertname: "payment-gateway — Simulated Latency Spike",
                team: "payments",
                severity: "critical",
              },
              annotations: {
                summary: "Simulated Grafana Unified Alerting webhook (HTTP 202 async).",
                __dashboardUid__: "acme-prod-009",
                __panelId__: "2",
              },
            },
          ],
        }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      showToast("Webhook accepted (HTTP 202 Accepted) and processed asynchronously!");
      setTimeout(loadIncidentsAndRoutes, 300);
    } catch (err) {
      showToast(`Failed to simulate webhook: ${err.message}`);
    }
  }

  // ---------------- TAB 4: AUDIT, MULTI-CLOUD, DRIFT & AI ----------------
  async function loadAudit() {
    const inst = state.currentInstance;
    const [auditData, cloudData, driftData, aiData] = await Promise.all([
      apiFetch(`/api/audit/${inst.id}`),
      apiFetch(`/api/audit/${inst.id}/multicloud`),
      apiFetch(`/api/audit/${inst.id}/drift`),
      apiFetch(`/api/audit/${inst.id}/ai-insights?provider=${encodeURIComponent($("aiProviderSelect").value)}`),
    ]);
    state.auditReport = auditData.report;
    const r = auditData.report;
    const m = r.metrics;

    $("auditKpis").innerHTML = `
      <div class="card kpi"><span class="kpi-label">Governance Score</span><span class="kpi-value">${r.score} / 100</span><span class="kpi-sub">Native Grafana API fields</span></div>
      <div class="card kpi"><span class="kpi-label">Dashboards</span><span class="kpi-value">${m.dashboards_total}</span><span class="kpi-sub">${m.dashboards_provisioned_pct}% GitOps &bull; ${m.subdashboards_total} sub-dashboards</span></div>
      <div class="card kpi"><span class="kpi-label">Alert Rules</span><span class="kpi-value">${m.alerts_total}</span><span class="kpi-sub">${m.alerts_linked_pct}% panel-linked &bull; ${m.alerts_paused} paused</span></div>
      <div class="card kpi"><span class="kpi-label">Notification Policies</span><span class="kpi-value">${m.notification_policy_nodes}</span><span class="kpi-sub">${r.findings_count} total findings</span></div>
    `;

    $("scoreBreakdownBox").innerHTML = (r.score_breakdown || [])
      .map((b) => {
        const pct = Math.round((b.earned / b.weight) * 100);
        return `<div style="margin-bottom:10px;">
          <div style="display:flex; justify-content:space-between; font-size:12.5px; margin-bottom:4px;">
            <span>${esc(b.dimension)}</span><strong>${b.earned} / ${b.weight}</strong>
          </div>
          <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
        </div>`;
      })
      .join("");

    renderHistorySvg(auditData.snapshots || []);
    renderAiBox(aiData);

    $("actionPlanAccordion").innerHTML = (r.action_plan || [])
      .map(
        (act, idx) => `
      <div class="accordion-item">
        <button class="accordion-head" data-acc="${idx}">
          <span><span class="badge ${act.priority === "P1" ? "badge-err" : "badge-warn"}">${esc(act.priority)}</span> ${esc(act.title)}</span>
          <span class="muted">${esc(act.impact)}</span>
        </button>
        <div class="accordion-body ${idx === 0 ? "" : "hidden"}" id="acc-body-${idx}">
          <p style="margin:0 0 8px;"><strong>Impact:</strong> ${esc(act.impact)}</p>
          <p style="margin:0 0 6px;"><strong>Steps:</strong></p>
          <ol style="margin:0 0 8px 18px;">${act.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol>
          <p style="margin:0;"><strong>Expected Result:</strong> ${esc(act.expected_result)}</p>
        </div>
      </div>`
      )
      .join("");

    document.querySelectorAll(".accordion-head").forEach((head) => {
      head.addEventListener("click", () => {
        $(`acc-body-${head.dataset.acc}`).classList.toggle("hidden");
      });
    });

    renderFindingsTable(r.findings || []);

    $("subdashTableBody").innerHTML = (r.subdashboards || [])
      .slice(0, 40)
      .map(
        (sd) => `<tr>
          <td><strong>${esc(sd.title)}</strong><br/><code>${esc(sd.uid)}</code></td>
          <td>${esc(sd.parent_title || sd.parent_uid || "Pattern-detected")}</td>
          <td>${(sd.tags || []).map((t) => `<span class="badge badge-neutral">${esc(t)}</span>`).join(" ") || "<span class='badge badge-warn'>Untagged</span>"}</td>
          <td>${(sd.parent_tags || []).map((t) => `<span class="badge badge-info">${esc(t)}</span>`).join(" ") || "<span class='muted'>—</span>"}</td>
        </tr>`
      )
      .join("");

    $("multicloudGrid").innerHTML = Object.values(cloudData.clouds || {})
      .map(
        (c) => `
      <div class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">${esc(c.provider.toUpperCase())}</h3>
            <p class="card-subtitle">${esc(c.auth_mechanism)}</p>
          </div>
          <span class="badge badge-info">${c.resources_scanned} resources &bull; ${c.compliant_pct}% compliant</span>
        </div>
        ${(c.findings || [])
          .map(
            (f) => `<div style="padding:9px 0; border-top:1px solid var(--border-subtle);">
            <span class="badge ${f.severity === "high" ? "badge-err" : "badge-warn"}">${esc(f.severity)}</span>
            <strong>${esc(f.resource_type)}</strong> — ${esc(f.title)}
            <div class="muted" style="margin-top:3px;">${esc(f.recommendation)}</div>
          </div>`
          )
          .join("")}
      </div>`
      )
      .join("");

    const ds = driftData.summary;
    $("driftSummaryBadges").innerHTML = `
      <span class="badge ${driftData.in_sync ? "badge-ok" : "badge-err"}">${driftData.in_sync ? "IN SYNC" : `${ds.total_drifts} DRIFTS`}</span>
      <span class="badge badge-warn">Unmanaged: ${ds.unmanaged_in_grafana}</span>
      <span class="badge badge-info">Modified: ${ds.modified_in_grafana}</span>
      <span class="badge badge-err">Missing: ${ds.missing_in_grafana}</span>
    `;
    $("driftTableBody").innerHTML = (driftData.drifts || [])
      .slice(0, 60)
      .map(
        (d) => `<tr>
          <td><code>${esc(d.resource_type)}</code></td>
          <td><code>${esc(d.uid)}</code></td>
          <td>${esc(d.title)}</td>
          <td><span class="badge badge-warn">${esc(d.drift_type)}</span></td>
          <td class="muted">${esc(d.detail)}</td>
        </tr>`
      )
      .join("");
  }

  function renderHistorySvg(snapshots) {
    const box = $("scoreChartBox");
    if (!snapshots.length) {
      box.innerHTML = `<p class="muted">No historical snapshots saved yet.</p>`;
      return;
    }
    const w = 520, h = 160, pad = 26;
    const pts = snapshots.map((s, idx) => {
      const x = pad + (idx / Math.max(snapshots.length - 1, 1)) * (w - pad * 2);
      const y = h - pad - (Math.min(100, Math.max(0, s.score)) / 100) * (h - pad * 2);
      return { x, y, score: s.score, date: String(s.created_at).slice(0, 10) };
    });
    const polyline = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
    box.innerHTML = `
      <svg viewBox="0 0 ${w} ${h}" style="width:100%; height:170px;">
        <line x1="${pad}" y1="${h - pad}" x2="${w - pad}" y2="${h - pad}" stroke="#cbd5e1" />
        <line x1="${pad}" y1="${pad}" x2="${w - pad}" y2="${pad}" stroke="#e2e8f0" stroke-dasharray="4 4" />
        <polyline fill="none" stroke="var(--brand-primary)" stroke-width="2.5" points="${polyline}" />
        ${pts
          .map(
            (p) => `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4" fill="var(--brand-primary)"/>
                    <text x="${p.x.toFixed(1)}" y="${(p.y - 8).toFixed(1)}" font-size="10" text-anchor="middle" fill="#0f172a">${p.score}</text>`
          )
          .join("")}
      </svg>`;
  }

  function renderAiBox(ai) {
    const badge = ai.enabled ? `<span class="badge badge-ok">ACTIVE (${esc(ai.provider)})</span>` : `<span class="badge badge-neutral">STANDBY</span>`;
    const list = (ai.highlights || []).map((h) => `<li>${esc(h)}</li>`).join("");
    $("aiInsightsBox").innerHTML = `${badge}<p style="margin:8px 0 4px; color:var(--text-main);">${esc(ai.summary)}</p>${list ? `<ul style="margin:6px 0 0 18px;">${list}</ul>` : ""}`;
  }

  function renderFindingsTable(findings) {
    $("findingsTableBody").innerHTML = findings
      .slice(0, 80)
      .map((f) => {
        const selected = state.selectedRemediation.has(f.id);
        const sevCls = f.severity === "high" ? "badge-err" : f.severity === "medium" ? "badge-warn" : "badge-neutral";
        return `<tr>
          <td><span class="badge ${sevCls}">${esc(f.severity)}</span></td>
          <td><strong>${esc(f.title)}</strong><br/><code>${esc(f.uid)}</code></td>
          <td><code>${esc(f.category)}</code></td>
          <td class="muted">${esc(f.issue)}</td>
          <td><button class="btn btn-sm ${selected ? "btn-primary" : ""} btn-toggle-rem" data-fid="${esc(f.id)}">${selected ? "Included in PR" : "+ Include in PR"}</button></td>
        </tr>`;
      })
      .join("");

    document.querySelectorAll(".btn-toggle-rem").forEach((btn) => {
      btn.addEventListener("click", () => {
        const fid = btn.dataset.fid;
        const item = (state.auditReport?.findings || []).find((x) => x.id === fid);
        if (!item) return;
        if (state.selectedRemediation.has(fid)) {
          state.selectedRemediation.delete(fid);
        } else {
          state.selectedRemediation.set(fid, item);
        }
        updateStickyBar();
        renderFindingsTable(state.auditReport.findings || []);
      });
    });
  }

  function updateStickyBar() {
    const count = state.selectedRemediation.size;
    $("stickyPrCount").textContent = `${count} item${count === 1 ? "" : "s"}`;
    $("stickyPrBar").classList.toggle("hidden", count === 0);
  }

  async function openRemediationPr() {
    try {
      const inst = state.currentInstance;
      const items = Array.from(state.selectedRemediation.values());
      const res = await apiFetch(`/api/audit/${inst.id}/remediation-pr`, {
        method: "POST",
        body: JSON.stringify({ items }),
      });
      state.selectedRemediation.clear();
      updateStickyBar();
      renderFindingsTable(state.auditReport.findings || []);
      showToast(`Remediation PR #${res.pull_request.pr_number} opened (${res.remediation.file_count} YAML file(s))!`);
    } catch (err) {
      showToast(`Failed to open remediation PR: ${err.message}`);
    }
  }

  // ---------------- TAB 5: ACCESS & RBAC ----------------
  async function loadAccess() {
    const isAdmin = Boolean(state.me?.permissions?.can_admin);
    const tData = await apiFetch("/api/access/teams");

    if (isAdmin) {
      const [uData, lData] = await Promise.all([
        apiFetch("/api/access/users"),
        apiFetch("/api/access/audit-log?limit=50"),
      ]);
      $("usersTableBody").innerHTML = (uData.users || [])
        .map(
          (u) => `<tr>
            <td><strong>${esc(u.display_name)}</strong><br/><span class="muted">${esc(u.email)}</span></td>
            <td>
              <select class="field user-role-sel" data-uid="${esc(u.id)}" style="width:auto;">
                ${["Viewer", "Editor", "Admin"].map((r) => `<option value="${r}" ${u.role === r ? "selected" : ""}>${r}</option>`).join("")}
              </select>
            </td>
            <td>${(u.teams || []).map((t) => `<span class="badge badge-neutral">${esc(t)}</span>`).join(" ") || "<span class='muted'>—</span>"}</td>
            <td><button class="btn btn-sm btn-save-user" data-uid="${esc(u.id)}">Save</button></td>
          </tr>`
        )
        .join("");

      document.querySelectorAll(".btn-save-user").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const uid = btn.dataset.uid;
          const role = document.querySelector(`.user-role-sel[data-uid="${uid}"]`).value;
          try {
            await apiFetch(`/api/access/users/${uid}`, { method: "PUT", body: JSON.stringify({ role }) });
            showToast("User role updated and logged to audit trail!");
            await loadAccess();
          } catch (err) {
            showToast(`RBAC error: ${err.message}`);
          }
        });
      });

      $("auditLogTableBody").innerHTML = (lData.entries || [])
        .map(
          (e) => `<tr>
            <td class="muted">${esc(String(e.created_at).slice(0, 19))}</td>
            <td>${esc(e.actor_email)} <span class="badge badge-neutral">${esc(e.actor_role)}</span></td>
            <td><code>${esc(e.action)}</code></td>
            <td>${esc(e.resource_type)} / <code>${esc(e.resource_id)}</code></td>
            <td><code>${esc(e.instance_id || "—")}</code></td>
          </tr>`
        )
        .join("");
    } else {
      $("usersTableBody").innerHTML = `<tr><td colspan="4" class="muted">Admin role required to inspect user directory.</td></tr>`;
      $("auditLogTableBody").innerHTML = `<tr><td colspan="5" class="muted">Admin role required to inspect immutable audit trail.</td></tr>`;
    }

    $("teamsTableBody").innerHTML = (tData.teams || [])
      .map(
        (t) => `<tr>
          <td><strong>${esc(t.name)}</strong><br/><code>${esc(t.slug)}</code></td>
          <td><code>${esc(t.idp_group || "—")}</code></td>
          <td>${t.member_count}</td>
        </tr>`
      )
      .join("");
  }

  // ---------------- TAB 1: UNIFIED 3-MODE ONBOARDING (BUILDER / IMPORT / DISCOVERY) ----------------
  const PROVIDER_DEFAULT_DS = {
    aws: "cloudwatch-prod",
    azure: "azure-monitor-prod",
    gcp: "google-cloud-monitoring",
    prometheus: "prometheus-prod",
    zabbix: "zabbix-prod",
  };

  function populateBuilderCatalogs() {
    const provFilter = $("builderProvider")?.value || "all";
    const tpls = (state.templates || []).filter((t) => provFilter === "all" || t.provider === provFilter);
    const packs = (state.packs || []).filter((p) => provFilter === "all" || p.provider === provFilter);

    if ($("builderTemplate")) {
      $("builderTemplate").innerHTML = tpls
        .map((t) => `<option value="${esc(t.id)}">[${esc(t.provider.toUpperCase())}] ${esc(t.name)}</option>`)
        .join("");
    }
    if ($("builderPack")) {
      const noneOpt = `<option value="">(Use Template Default Alert Rules)</option>`;
      $("builderPack").innerHTML =
        noneOpt +
        packs
          .map((p) => `<option value="${esc(p.id)}">[${esc((p.provider || "custom").toUpperCase())}] ${esc(p.name)} (${(p.rules || []).length} rules)</option>`)
          .join("");
    }
    if (provFilter !== "all" && PROVIDER_DEFAULT_DS[provFilter] && $("builderDatasource")) {
      $("builderDatasource").value = PROVIDER_DEFAULT_DS[provFilter];
    }
  }

  function renderResourceQueue() {
    $("queueCount").textContent = String(state.resourceQueue.length);
    const body = $("resourceQueueBody");
    if (!state.resourceQueue.length) {
      body.innerHTML = `<tr><td colspan="5" class="muted">Queue is empty. Add a resource above, import a CSV/YAML/TF file, or run Cloud Discovery.</td></tr>`;
      return;
    }
    body.innerHTML = state.resourceQueue
      .map(
        (r, idx) => `<tr>
          <td><strong>${esc(r.service)}</strong><br/><span class="muted">${esc(r.provider.toUpperCase())} &bull; ${esc(r.datasource)}</span></td>
          <td><code>${esc(r.team)}</code></td>
          <td>
            <div style="display:flex; flex-direction:column; align-items:flex-start; gap:4px;">
              ${r.include_dashboard ? `<span class="badge badge-info">Dash: ${esc(r.template_id)}</span>` : ""}
              ${r.include_alerts ? `<span class="badge badge-warn">Alerts: ${esc(r.pack_id || "default")}</span>` : ""}
            </div>
          </td>
          <td><span class="badge badge-neutral">${esc(r.source || "manual")}</span></td>
          <td><button class="btn btn-sm btn-remove-queue" data-idx="${idx}">&times;</button></td>
        </tr>`
      )
      .join("");

    document.querySelectorAll(".btn-remove-queue").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = parseInt(btn.dataset.idx, 10);
        state.resourceQueue.splice(idx, 1);
        renderResourceQueue();
      });
    });
  }

  function addBuilderResource() {
    const service = ($("builderService").value || "").trim();
    const team = ($("builderTeam").value || "platform-sre").trim();
    const template_id = $("builderTemplate").value;
    const pack_id = $("builderPack").value;
    const datasource = ($("builderDatasource").value || "prometheus-prod").trim();
    const tpl = state.templates.find((t) => t.id === template_id);
    if (!service) {
      showToast("Enter a resource or service name first.");
      return;
    }
    state.resourceQueue.push({
      service,
      team,
      provider: tpl ? tpl.provider : ($("builderProvider").value === "all" ? "prometheus" : $("builderProvider").value),
      template_id,
      pack_id,
      datasource,
      include_dashboard: $("builderIncludeDash").checked,
      include_alerts: $("builderIncludeAlerts").checked,
      source: "manual",
    });
    renderResourceQueue();
    showToast(`Added '${service}' to PR Queue (${state.resourceQueue.length} total).`);
  }

  async function importStandardizedDoc() {
    const fileInput = $("importDocInput");
    if (!fileInput.files.length) {
      showToast("Select a .csv, .yaml, .json, .tf, or .zip file first.");
      return;
    }
    const formData = new FormData();
    formData.append("file", fileInput.files[0]);
    const defaultTeam = encodeURIComponent(($("importDefaultTeam").value || "platform-sre").trim());
    const headers = state.demoMode ? { "X-Ephor-Demo-User": state.demoUser } : {};
    const resp = await fetch(`/api/onboarding/import?default_team=${defaultTeam}`, {
      method: "POST",
      headers,
      body: formData,
    });
    const data = await resp.json();
    if (!resp.ok) {
      $("importDocResult").innerHTML = `<span class="badge badge-err">${esc(data.detail || "Import failed")}</span>`;
      return;
    }
    (data.resources || []).forEach((r) => state.resourceQueue.push(r));
    renderResourceQueue();
    $("importDocResult").innerHTML = `<span class="badge badge-ok">Imported ${data.resources_count} resource(s) from ${esc(data.filename)} into PR Queue!</span>`;
    showToast(`Imported ${data.resources_count} resource(s) into PR Queue!`);
  }

  async function runCloudDiscovery() {
    try {
      const inst = state.currentInstance;
      const prov = $("discoverProviderSelect").value;
      const data = await apiFetch(`/api/onboarding/discover/${inst.id}?provider=${encodeURIComponent(prov)}`);
      state.discoveredResources = data.recommendations || [];
      $("discoverySummary").textContent = `Found ${data.count} resource suggestion(s) mapped against ${data.catalog_templates_available} dashboard templates & ${data.catalog_packs_available} alert packs.`;
      if (!state.discoveredResources.length) {
        $("discoveryTableBody").innerHTML = `<tr><td colspan="5" class="muted">No unmonitored cloud resources discovered for this scope.</td></tr>`;
        $("btnAddDiscoveredToQueue").disabled = true;
        return;
      }
      $("discoveryTableBody").innerHTML = state.discoveredResources
        .map(
          (r, idx) => `<tr>
            <td><input type="checkbox" class="discover-chk" data-idx="${idx}" checked /></td>
            <td>
              <span class="badge ${r.severity === "high" ? "badge-err" : "badge-warn"}">${esc(r.provider.toUpperCase())}</span>
              <strong>${esc(r.service)}</strong><br/>
              <span class="muted">${esc(r.resource_type)} (${esc(r.region || "global")})</span>
            </td>
            <td><code>${esc(r.team)}</code></td>
            <td>
              <span class="badge badge-info">Dash: ${esc(r.template_id)}</span>
              <span class="badge badge-ok">Pack: ${esc(r.pack_id)}</span>
            </td>
            <td class="muted">${esc(r.reason)}</td>
          </tr>`
        )
        .join("");
      $("btnAddDiscoveredToQueue").disabled = false;
      $("discoverCheckAll").checked = true;
    } catch (err) {
      showToast(`Discovery error: ${err.message}`);
    }
  }

  function addDiscoveredToQueue() {
    let added = 0;
    document.querySelectorAll(".discover-chk:checked").forEach((chk) => {
      const item = state.discoveredResources[parseInt(chk.dataset.idx, 10)];
      if (item) {
        state.resourceQueue.push({ ...item });
        added += 1;
      }
    });
    if (!added) {
      showToast("Select at least one discovered suggestion.");
      return;
    }
    renderResourceQueue();
    showToast(`Added ${added} discovered resource(s) to PR Queue!`);
  }

  async function previewBatchOnboarding() {
    if (!state.resourceQueue.length) {
      showToast("Add at least one resource to the PR Queue first.");
      return;
    }
    try {
      const inst = state.currentInstance;
      const data = await apiFetch("/api/onboarding/batch/render", {
        method: "POST",
        body: JSON.stringify({ instance_id: inst.id, resources: state.resourceQueue }),
      });
      $("batchSummaryText").textContent = `${data.resources_count} resource(s) → ${data.dashboards_count} schemaVersion 42 dashboard(s), ${data.rules_count} alert rule(s), ${data.files_count} GitOps file(s) (isPaused=${data.alerts_paused_by_env}).`;
      const combined = Object.entries(data.files || {})
        .map(([p, content]) => `=== ${p} ===\n${content}`)
        .join("\n\n");
      $("batchPreview").textContent = combined || "No files generated.";
    } catch (err) {
      showToast(`Preview error: ${err.message}`);
    }
  }

  async function openBatchOnboardingPr() {
    if (!state.resourceQueue.length) {
      showToast("Add at least one resource to the PR Queue first.");
      return;
    }
    try {
      const inst = state.currentInstance;
      const data = await apiFetch("/api/onboarding/batch/pr", {
        method: "POST",
        body: JSON.stringify({ instance_id: inst.id, resources: state.resourceQueue }),
      });
      const pr = data.pull_request;
      $("batchPrBox").innerHTML = `<div class="badge badge-ok">Batch PR #${pr.pr_number} opened on ${esc(pr.repo)} (${esc(pr.branch)}) — ${pr.files_changed} files (${data.batch.dashboards_count} dashboards, ${data.batch.rules_count} alert rules)</div>`;
      showToast(`Batch PR #${pr.pr_number} opened!`);
    } catch (err) {
      showToast(`Batch PR blocked: ${err.message}`);
    }
  }

  // ---------------- NAVIGATION & INIT ----------------
  function bindEvents() {
    document.querySelectorAll(".nav-tab").forEach((tab) => {
      tab.addEventListener("click", async () => {
        document.querySelectorAll(".nav-tab").forEach((t) => t.classList.remove("active"));
        tab.classList.add("active");
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
        $(`tab-${tab.dataset.tab}`).classList.remove("hidden");
        if (tab.dataset.tab === "incidents") await loadIncidentsAndRoutes();
        if (tab.dataset.tab === "audit") await loadAudit();
        if (tab.dataset.tab === "access") await loadAccess();
      });
    });

    document.querySelectorAll("[data-onboard-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("[data-onboard-mode]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const mode = btn.dataset.onboardMode;
        document.querySelectorAll(".onboard-mode-panel").forEach((p) => p.classList.add("hidden"));
        $(`onboard-mode-${mode}`).classList.remove("hidden");
        $("onboardBatchWorkspace").classList.toggle("hidden", mode === "yaml");
      });
    });

    document.querySelectorAll("[data-audit-sub]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("[data-audit-sub]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        document.querySelectorAll(".audit-subpanel").forEach((p) => p.classList.add("hidden"));
        $(`audit-sub-${btn.dataset.auditSub}`).classList.remove("hidden");
      });
    });

    $("instanceSelect").addEventListener("change", async () => {
      state.currentInstance = state.instances.find((i) => i.id === $("instanceSelect").value);
      applyBranding(state.currentInstance);
      state.selectedRemediation.clear();
      updateStickyBar();
      const activeTab = document.querySelector(".nav-tab.active")?.dataset.tab;
      if (activeTab === "incidents") await loadIncidentsAndRoutes();
      if (activeTab === "audit") await loadAudit();
    });

    $("personaSelect").addEventListener("change", async () => {
      state.demoUser = $("personaSelect").value;
      await loadMe();
      const activeTab = document.querySelector(".nav-tab.active")?.dataset.tab;
      if (activeTab === "access") await loadAccess();
      if (activeTab === "incidents") await loadIncidentsAndRoutes();
      showToast(`Demo role switched to ${state.me.role}`);
    });

    // Tab 1: 3-Mode Onboarding controls
    $("builderProvider").addEventListener("change", populateBuilderCatalogs);
    $("btnAddResourceToQueue").addEventListener("click", addBuilderResource);
    $("btnDownloadCsvTpl").addEventListener("click", () => window.open("/api/onboarding/template/csv", "_blank"));
    $("btnDownloadYamlTpl").addEventListener("click", () => window.open("/api/onboarding/template/yaml", "_blank"));
    $("btnImportDoc").addEventListener("click", importStandardizedDoc);
    $("btnRunDiscovery").addEventListener("click", runCloudDiscovery);
    $("btnAddDiscoveredToQueue").addEventListener("click", addDiscoveredToQueue);
    $("discoverCheckAll").addEventListener("change", (e) => {
      document.querySelectorAll(".discover-chk").forEach((chk) => {
        chk.checked = e.target.checked;
      });
    });
    $("btnClearQueue").addEventListener("click", () => {
      state.resourceQueue = [];
      renderResourceQueue();
      $("batchPrBox").innerHTML = "";
      $("batchPreview").textContent = "No batch preview rendered yet.";
    });
    $("btnPreviewBatch").addEventListener("click", previewBatchOnboarding);
    $("btnOpenBatchPr").addEventListener("click", openBatchOnboardingPr);

    // Tab 1: Advanced YAML Editor controls
    $("btnLintService").addEventListener("click", lintService);
    $("btnRenderService").addEventListener("click", renderServicePreview);
    $("btnPrService").addEventListener("click", openServicePr);
    $("btnUploadZip").addEventListener("click", uploadZip);
    if ($("templateSelect")) {
      $("templateSelect").addEventListener("change", onTemplateChange);
    }

    $("packSelect").addEventListener("change", renderPackThresholds);
    $("btnRenderPack").addEventListener("click", renderPackBatch);
    $("btnPrPack").addEventListener("click", openPackPr);

    $("btnSimulateWebhook").addEventListener("click", simulateWebhook);
    $("btnRefreshIncidents").addEventListener("click", loadIncidentsAndRoutes);
    $("btnSaveRoute").addEventListener("click", saveRoute);
    $("btnCancelRoute").addEventListener("click", () => $("routeEditorBox").classList.add("hidden"));

    $("btnClearRemediation").addEventListener("click", () => {
      state.selectedRemediation.clear();
      updateStickyBar();
      if (state.auditReport) renderFindingsTable(state.auditReport.findings || []);
    });
    $("btnOpenRemediationPr").addEventListener("click", openRemediationPr);
    $("btnSaveSnapshot").addEventListener("click", async () => {
      await apiFetch(`/api/audit/${state.currentInstance.id}/snapshot`, { method: "POST" });
      showToast("Snapshot saved to ephor_audit_snapshots!");
      await loadAudit();
    });
    $("btnDownloadPdf").addEventListener("click", () => {
      window.open(`/api/audit/${state.currentInstance.id}/pdf`, "_blank");
    });
    $("btnRunAi").addEventListener("click", async () => {
      const ai = await apiFetch(
        `/api/audit/${state.currentInstance.id}/ai-insights?provider=${encodeURIComponent($("aiProviderSelect").value)}`
      );
      renderAiBox(ai);
    });
  }

  async function init() {
    $("serviceYaml").value = DEFAULT_SERVICE_YAML;
    $("packInventoryYaml").value = DEFAULT_PACK_YAML;
    bindEvents();
    await loadMe();
    await loadInstances();
    await loadTemplates();
    await loadPacks();
    populateBuilderCatalogs();
    renderResourceQueue();
    await renderServicePreview();
  }

  init().catch((err) => showToast(`Failed to initialize Ephor: ${err.message}`));
})();
