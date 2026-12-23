/* Ephor SPA Controller — 100% Local/Offline Vanilla JS */
(() => {
  const state = {
    me: null,
    demoMode: false,
    demoUser: "admin@acme.example.com",
    instances: [],
    currentInstance: null,
    packs: [],
    auditReport: null,
    selectedRemediation: new Map(),
    editingRouteSquad: null,
  };

  const DEFAULT_SOLUTION_YAML = `instance_id: prod-core
environment: PRD
service: checkout-bff
squad: checkout-sre
title: "Checkout BFF — Golden Signals"
folder: "Checkout & Cart"
datasource: Prometheus-PRD
tags:
  - tier:critical
  - domain:ecommerce
alerts:
  - name: "Checkout BFF High 5xx Rate"
    panel_id: 2
    threshold: 5.0
    for: 5m
    severity: critical
    summary: "5xx error rate exceeded 5% on checkout-bff."
  - name: "Checkout BFF High Latency P95"
    panel_id: 3
    threshold: 0.8
    for: 10m
    severity: warning
    summary: "P95 latency exceeded 800ms on checkout-bff."
`;

  const DEFAULT_PAAS_YAML = `squad: platform-sre
environment: PRD
folder: "Infrastructure"
datasource: Prometheus-PRD
targets:
  - name: "worker-prd-01.acme.internal:9100"
    labels: { tier: compute, az: us-east-1a }
  - name: "worker-prd-02.acme.internal:9100"
    labels: { tier: compute, az: us-east-1b }
  - name: "worker-prd-03.acme.internal:9100"
    labels: { tier: compute, az: us-east-1c }
  - name: "db-proxy-01.acme.internal:9100"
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
    $("brandBadge").textContent = inst.branding.badge || inst.environment;
  }

  function applyRbacUi() {
    const canEdit = Boolean(state.me?.permissions?.can_edit);
    document.querySelectorAll("[data-requires-edit='true']").forEach((btn) => {
      btn.disabled = !canEdit;
      btn.title = canEdit ? "" : "Perfil Viewer não possui permissão de escrita (RBAC).";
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

  // ---------------- TAB 1: SOLUTIONS ----------------
  async function lintSolution() {
    const inst = state.currentInstance;
    const data = await apiFetch("/api/solutions/lint", {
      method: "POST",
      body: JSON.stringify({ instance_id: inst.id, yaml_content: $("solutionYaml").value }),
    });
    renderLintBox(data);
    return data;
  }

  function renderLintBox(lint) {
    const box = $("solutionLintBox");
    if (lint.valid) {
      box.innerHTML = `<div class="badge badge-ok">Linter PASS — 0 erros bloqueantes (${lint.warnings} avisos)</div>`;
    } else {
      const items = (lint.issues || [])
        .map((i) => `<li><strong>${esc(i.code)}</strong> [${esc(i.field)}]: ${esc(i.message)}</li>`)
        .join("");
      box.innerHTML = `<div class="badge badge-err">Linter BLOCKED — ${lint.blocking_errors} erro(s)</div><ul style="margin:8px 0 0 18px; color:var(--err-fg);">${items}</ul>`;
    }
  }

  async function renderSolutionPreview() {
    const inst = state.currentInstance;
    const data = await apiFetch("/api/solutions/render", {
      method: "POST",
      body: JSON.stringify({ instance_id: inst.id, yaml_content: $("solutionYaml").value }),
    });
    renderLintBox(data.lint);
    const out = Object.entries(data.rendered.files)
      .map(([path, content]) => `=== ${path} ===\n${content}`)
      .join("\n\n");
    $("solutionPreview").textContent = out;
  }

  async function openSolutionPr() {
    try {
      const inst = state.currentInstance;
      const data = await apiFetch("/api/solutions/pr", {
        method: "POST",
        body: JSON.stringify({ instance_id: inst.id, yaml_content: $("solutionYaml").value }),
      });
      renderLintBox(data.lint);
      const pr = data.pull_request;
      $("solutionPrBox").innerHTML = `<div class="badge badge-ok">PR #${pr.pr_number} aberto em ${esc(pr.repo)} (${esc(pr.branch)}) — ${pr.files_changed} arquivos</div>`;
      showToast(`Pull Request #${pr.pr_number} criado com sucesso!`);
    } catch (err) {
      showToast(`Erro ao abrir PR: ${err.message}`);
    }
  }

  async function uploadZip() {
    const input = $("zipUploadInput");
    if (!input.files.length) return showToast("Selecione um arquivo .zip primeiro.");
    const fd = new FormData();
    fd.append("file", input.files[0]);
    const headers = state.demoMode ? { "X-Ephor-Demo-User": state.demoUser } : {};
    const resp = await fetch("/api/solutions/upload-zip", { method: "POST", headers, body: fd });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      $("zipResult").innerHTML = `<span class="badge badge-err">${esc(data.detail || "Upload rejeitado")}</span>`;
      return;
    }
    $("zipResult").innerHTML = `<span class="badge badge-ok">ZIP validado: ${data.files_count} manifesto(s) seguros</span>`;
  }

  // ---------------- TAB 2: PAAS BATCHES ----------------
  async function loadPacks() {
    const data = await apiFetch("/api/packs");
    state.packs = data.packs || [];
    $("packSelect").innerHTML = state.packs
      .map((p) => `<option value="${esc(p.id)}">[${esc(p.category)}] ${esc(p.name)} (${p.rules.length} regras/alvo)</option>`)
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
        <input class="input pack-thr" data-rule-id="${esc(r.id)}" type="number" step="any" value="${esc(r.default_threshold)}" style="width:110px;" />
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

  async function renderPaasBatch() {
    const inst = state.currentInstance;
    const data = await apiFetch("/api/paas/render", {
      method: "POST",
      body: JSON.stringify({
        instance_id: inst.id,
        pack_id: $("packSelect").value,
        inventory_yaml: $("paasInventoryYaml").value,
        threshold_overrides: collectOverrides(),
      }),
    });
    $("paasSummary").textContent = `${data.rules_count} regras geradas para ${data.targets_count} recursos (HMG isPaused=${data.is_hmg_paused}).`;
    const firstFile = Object.entries(data.files)[0];
    $("paasPreview").textContent = firstFile ? `=== ${firstFile[0]} ===\n${firstFile[1]}` : "";
  }

  async function openPaasPr() {
    try {
      const inst = state.currentInstance;
      const data = await apiFetch("/api/paas/pr", {
        method: "POST",
        body: JSON.stringify({
          instance_id: inst.id,
          pack_id: $("packSelect").value,
          inventory_yaml: $("paasInventoryYaml").value,
          threshold_overrides: collectOverrides(),
        }),
      });
      const pr = data.pull_request;
      $("paasPrBox").innerHTML = `<div class="badge badge-ok">PR #${pr.pr_number} aberto (${data.batch.rules_count} regras) em ${esc(pr.repo)}</div>`;
      showToast(`PR de Lote PaaS #${pr.pr_number} criado!`);
    } catch (err) {
      showToast(`Erro no PR PaaS: ${err.message}`);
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
          <td><code>${esc(ev.squad_slug)}</code></td>
          <td>${(ev.notified_channels || []).map((c) => `<span class="badge badge-info">${esc(c)}</span>`).join(" ") || "<span class='muted'>Sem canal</span>"}
              ${ev.suppressed_count ? `<br/><span class="badge badge-warn">Anti-Storm: ${ev.suppressed_count} suprimidos</span>` : ""}</td>
          <td>${ev.ticket_id ? `<span class="badge badge-ok">${esc(ev.ticket_id)}</span>` : "<span class='muted'>—</span>"}</td>
          <td><button class="btn btn-sm btn-primary btn-open-ticket" data-event-id="${esc(ev.id)}" ${canTicket ? "" : "disabled"}>Abrir Ticket</button></td>
        </tr>`;
      })
      .join("") || `<tr><td colspan="6" class="muted">Nenhum incidente registrado nesta instância.</td></tr>`;

    document.querySelectorAll(".btn-open-ticket").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const res = await apiFetch(`/api/incidents/${btn.dataset.eventId}/ticket`, { method: "POST" });
          showToast(`Ticket ${res.ticket_id} aberto com sucesso!`);
          await loadIncidentsAndRoutes();
        } catch (err) {
          showToast(`Falha ao abrir ticket: ${err.message}`);
        }
      });
    });

    const s = routesData.summary;
    $("routesSummary").textContent = `Total: ${s.total} squads — Completas: ${s.completa} | Parciais: ${s.parcial} | Pendentes: ${s.pendente}`;
    $("routesTableBody").innerHTML = (routesData.routes || [])
      .map((r) => {
        const cls = r.status === "Completa" ? "badge-ok" : r.status === "Parcial" ? "badge-warn" : "badge-err";
        return `<tr>
          <td><strong>${esc(r.squad_name)}</strong><br/><code>${esc(r.squad_slug)}</code></td>
          <td><span class="badge ${cls}">${esc(r.status)}</span></td>
          <td>${(r.missing_channels || []).map((m) => `<span class="badge badge-neutral">${esc(m)}</span>`).join(" ") || "<span class='muted'>Nenhum</span>"}</td>
          <td>${r.cooldown_seconds}s</td>
          <td><button class="btn btn-sm btn-edit-route" data-squad="${esc(r.squad_slug)}" data-requires-edit="true">Configurar</button></td>
        </tr>`;
      })
      .join("");

    document.querySelectorAll(".btn-edit-route").forEach((btn) => {
      btn.addEventListener("click", () => {
        const r = (routesData.routes || []).find((x) => x.squad_slug === btn.dataset.squad);
        if (!r) return;
        state.editingRouteSquad = r;
        $("editRouteSquadLabel").textContent = `${r.squad_name} (${r.squad_slug})`;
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
    if (!state.editingRouteSquad) return;
    try {
      const inst = state.currentInstance;
      await apiFetch(`/api/routes/${inst.id}/${state.editingRouteSquad.squad_slug}`, {
        method: "PUT",
        body: JSON.stringify({
          squad_name: state.editingRouteSquad.squad_name,
          slack_webhook: $("editSlack").value,
          teams_webhook: $("editTeams").value,
          telegram_chat_id: $("editTelegram").value,
          discord_webhook: $("editDiscord").value,
          ticketing_project: $("editTicketProj").value,
          cooldown_seconds: parseInt($("editCooldown").value || "300", 10),
        }),
      });
      $("routeEditorBox").classList.add("hidden");
      showToast("Rota da Squad atualizada!");
      await loadIncidentsAndRoutes();
    } catch (err) {
      showToast(`Erro ao salvar rota: ${err.message}`);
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
                alertname: "payments-api — Simulated Latency Spike",
                squad: "payments-core",
                severity: "critical",
              },
              annotations: {
                summary: "Simulated Grafana Unified Alerting webhook (HTTP 202 async).",
                __dashboardUid__: "acme-pro-012",
                __panelId__: "2",
              },
            },
          ],
        }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      showToast("Webhook aceito (HTTP 202 Accepted) e processado em background!");
      setTimeout(loadIncidentsAndRoutes, 300);
    } catch (err) {
      showToast(`Erro ao simular webhook: ${err.message}`);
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
      <div class="card kpi"><span class="kpi-label">Score Imparcial</span><span class="kpi-value">${r.score} / 100</span><span class="kpi-sub">Campos nativos Grafana</span></div>
      <div class="card kpi"><span class="kpi-label">Dashboards</span><span class="kpi-value">${m.dashboards_total}</span><span class="kpi-sub">${m.dashboards_provisioned_pct}% GitOps &bull; ${m.subdashboards_total} sub-dashboards</span></div>
      <div class="card kpi"><span class="kpi-label">Regras de Alerta</span><span class="kpi-value">${m.alerts_total}</span><span class="kpi-sub">${m.alerts_linked_pct}% vinculadas &bull; ${m.alerts_paused} pausadas</span></div>
      <div class="card kpi"><span class="kpi-label">Notification Policies</span><span class="kpi-value">${m.notification_policy_nodes}</span><span class="kpi-sub">${r.findings_count} achados totais</span></div>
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
          <p style="margin:0 0 8px;"><strong>Impacto:</strong> ${esc(act.impact)}</p>
          <p style="margin:0 0 6px;"><strong>Passo a Passo:</strong></p>
          <ol style="margin:0 0 8px 18px;">${act.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol>
          <p style="margin:0;"><strong>Resultado Esperado:</strong> ${esc(act.expected_result)}</p>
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
          <td>${esc(sd.parent_title || sd.parent_uid || "Detectado por padrão")}</td>
          <td>${(sd.tags || []).map((t) => `<span class="badge badge-neutral">${esc(t)}</span>`).join(" ") || "<span class='badge badge-warn'>Sem tags</span>"}</td>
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
          <span class="badge badge-info">${c.resources_scanned} recursos &bull; ${c.compliant_pct}% OK</span>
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
      <span class="badge badge-warn">Órfãos: ${ds.unmanaged_in_grafana}</span>
      <span class="badge badge-info">Modificados: ${ds.modified_in_grafana}</span>
      <span class="badge badge-err">Ausentes: ${ds.missing_in_grafana}</span>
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
      box.innerHTML = `<p class="muted">Sem snapshots históricos salvos ainda.</p>`;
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
    const badge = ai.enabled ? `<span class="badge badge-ok">ATIVO (${esc(ai.provider)})</span>` : `<span class="badge badge-neutral">STANDBY</span>`;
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
          <td><button class="btn btn-sm ${selected ? "btn-primary" : ""} btn-toggle-rem" data-fid="${esc(f.id)}">${selected ? "Incluído no PR" : "+ Incluir no PR"}</button></td>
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
    $("stickyPrCount").textContent = `${count} ite${count === 1 ? "m" : "ns"}`;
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
      showToast(`PR de Remediação #${res.pull_request.pr_number} aberto (${res.remediation.file_count} arquivo(s) YAML)!`);
    } catch (err) {
      showToast(`Erro ao abrir PR de remediação: ${err.message}`);
    }
  }

  // ---------------- TAB 5: ACCESS & RBAC ----------------
  async function loadAccess() {
    const [uData, tData, lData] = await Promise.all([
      apiFetch("/api/access/users"),
      apiFetch("/api/access/teams"),
      apiFetch("/api/access/audit-log?limit=50"),
    ]);

    const isAdmin = Boolean(state.me?.permissions?.can_admin);
    $("usersTableBody").innerHTML = (uData.users || [])
      .map(
        (u) => `<tr>
          <td><strong>${esc(u.display_name)}</strong><br/><span class="muted">${esc(u.email)}</span></td>
          <td>
            <select class="field user-role-sel" data-uid="${esc(u.id)}" ${isAdmin ? "" : "disabled"} style="width:auto;">
              ${["Viewer", "Editor", "Admin"].map((r) => `<option value="${r}" ${u.role === r ? "selected" : ""}>${r}</option>`).join("")}
            </select>
          </td>
          <td>${(u.teams || []).map((t) => `<span class="badge badge-neutral">${esc(t)}</span>`).join(" ") || "<span class='muted'>—</span>"}</td>
          <td><button class="btn btn-sm btn-save-user" data-uid="${esc(u.id)}" ${isAdmin ? "" : "disabled"}>Salvar</button></td>
        </tr>`
      )
      .join("");

    document.querySelectorAll(".btn-save-user").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const uid = btn.dataset.uid;
        const role = document.querySelector(`.user-role-sel[data-uid="${uid}"]`).value;
        try {
          await apiFetch(`/api/access/users/${uid}`, { method: "PUT", body: JSON.stringify({ role }) });
          showToast("Perfil atualizado e registrado na trilha de auditoria!");
          await loadAccess();
        } catch (err) {
          showToast(`Erro RBAC: ${err.message}`);
        }
      });
    });

    $("teamsTableBody").innerHTML = (tData.teams || [])
      .map(
        (t) => `<tr>
          <td><strong>${esc(t.name)}</strong><br/><code>${esc(t.slug)}</code></td>
          <td><code>${esc(t.idp_group || "—")}</code></td>
          <td>${t.member_count}</td>
        </tr>`
      )
      .join("");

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
      showToast(`Perfil demo alterado para ${state.me.role}`);
    });

    $("btnLintSolution").addEventListener("click", lintSolution);
    $("btnRenderSolution").addEventListener("click", renderSolutionPreview);
    $("btnPrSolution").addEventListener("click", openSolutionPr);
    $("btnUploadZip").addEventListener("click", uploadZip);

    $("packSelect").addEventListener("change", renderPackThresholds);
    $("btnRenderPaas").addEventListener("click", renderPaasBatch);
    $("btnPrPaas").addEventListener("click", openPaasPr);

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
      showToast("Snapshot salvo em ephor_audit_snapshots!");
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
    $("solutionYaml").value = DEFAULT_SOLUTION_YAML;
    $("paasInventoryYaml").value = DEFAULT_PAAS_YAML;
    bindEvents();
    await loadMe();
    await loadInstances();
    await loadPacks();
    await renderSolutionPreview();
  }

  init().catch((err) => showToast(`Falha ao inicializar Ephor: ${err.message}`));
})();
