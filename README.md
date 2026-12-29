# Ephor — Observability as Code & Governance for Grafana

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

**Ephor** is a **100% Open Source (Apache 2.0)**, *clean-room*, **self-hosted** platform that brings **Observability as Code (GitOps)**, **Multi-Cloud Governance Auditing**, and an **Incident Center** to Grafana in 2 minutes — running comfortably in **~350 MB RAM**.

> **Live Interactive Demos & Architecture Tour (EN / PT-BR):** [https://sangbrl.github.io/ephor/](https://sangbrl.github.io/ephor/)
> - [Deep Architecture Tour](https://sangbrl.github.io/ephor/tour.html) &bull; [Live UI Demo](https://sangbrl.github.io/ephor/demo.html) &bull; [Grafana v42 Templates Preview](https://sangbrl.github.io/ephor/grafana-preview.html)

## 2-Minute Quickstart (`DEMO_MODE=true`)

Explore all 5 modules with a realistic mid-size company synthetic dataset (**Acme Cloud**: 42 dashboards, 144 alert rules, 25 Notification Policy nodes, drill-down sub-dashboards, incidents, and drift) without connecting a live Grafana instance:

```bash
git clone https://github.com/sangbrl/ephor.git
cd ephor
docker compose up -d
```

Open `http://localhost:8000`.

### Local Development (Python 3.12)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
DEMO_MODE=true uvicorn backend.app:app --reload --port 8000
```

## 5 Core Modules

1. **Service Onboarding (OaC):** Multi-instance support with per-instance branding (`instances.yaml`), native `schemaVersion: 42` dashboards (`editable: true`), deterministic alert rule UIDs with `__dashboardUid__`/`__panelId__`, automatic `isPaused: true` for non-production environments (`staging`, `dev`), blocking governance linter, safe ZIP upload (<= 10 MB), and automated Pull Requests.
2. **Alert Packs & Bulk Provisioning:** 1 YAML inventory → standardized alert rules in bulk using 8 open source Alert Packs (`packs/`: Prometheus Node Exporter, Blackbox, Kubernetes cAdvisor, PostgreSQL/MySQL, Zabbix, AWS CloudWatch, Azure Monitor KQL, and GCP Monitoring).
3. **Incident Center & Team Routing:** Isolated webhook endpoint (`HTTP 202` + `BackgroundTasks`, fail-closed HMAC), `firing` → `resolved` deduplication by `fingerprint`, anti-Alert-Storm cooldown, dynamic Team Route Catalog (`Pending` / `Partial` / `Complete`) with Anti-SSRF protection, and 1-click ticket creation with anti-duplicate lock.
4. **Governance Audit & Multi-Cloud:** Impartial `0–100` Governance Score computed strictly from native Grafana API fields, drill-down sub-dashboard detection, Prioritized Action Plan, executive A4 PDF report, batch remediation PRs (`remediation/<instance>/*.yaml`), Read-Only Multi-Cloud Audit (AWS, Azure, GCP, Prometheus/Zabbix), historical snapshots (`ephor_audit_snapshots`), Git × Grafana Drift Detection, and optional `AIProvider` (Standby / local Ollama / OpenAI / Gemini / Anthropic).
5. **Access, RBAC & Team Sync:** PostgreSQL RBAC (`Admin` / `Editor` / `Viewer`), `EPHOR_BOOTSTRAP_ADMINS`, OIDC Team Sync via `X-Forwarded-Groups`, 3-layer team isolation, and immutable audit trail (`ephor_audit_log`).

## Standalone CLI (`ephor`)

```bash
ephor audit --instance production --pdf audit-report.pdf
ephor lint service.yaml --instance production
ephor diff --instance production
ephor apply service.yaml --instance production --out ./rendered
```

## Documentation & Packaging

- **Production Installation Guide (`DEMO_MODE=false`):** [docs/INSTALL.md](docs/INSTALL.md)
- **UI/UX Design System & Guidelines:** [docs/UI_UX_GUIDELINES.md](docs/UI_UX_GUIDELINES.md)
- **Networking, Firewall Matrix & Sizing:** [docs/NETWORKING.md](docs/NETWORKING.md)
- **Versioning & Release Policy:** [docs/VERSIONING.md](docs/VERSIONING.md) | [CHANGELOG.md](CHANGELOG.md)
- **Contributing & Custom Adapters:** [CONTRIBUTING.md](CONTRIBUTING.md)
- **Linux `.deb`/`.rpm` + Systemd + Hardened Nginx:** `packaging/`
- **Kubernetes Helm Chart (IRSA / Workload Identity):** `charts/ephor/`

## Branching Model

- `test` — Active development & integration testing
- `staging` — Pre-production validation
- `main` — Production / stable releases

## Contributors & Credits

- **[@sangbrl](https://github.com/sangbrl)** — Creator & Maintainer.
- **[@Ericode11](https://github.com/Ericode11)** — Co-Creator & Founding Idea Contributor: conceived the initial idea of an interface capable of triggering alert creation via the Grafana API (the spark that evolved into Ephor) and actively validates platform features and workflows.

See [CONTRIBUTORS.md](CONTRIBUTORS.md) for the full list.