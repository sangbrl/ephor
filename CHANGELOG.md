# Changelog

All notable changes to **Ephor** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0-alpha.2] - 2026-12-23

### Fixed
- **CI & Release Pipeline:** Pinned `aquasecurity/trivy-action@v0.36.0` in `ci.yml` and added `$(go env GOPATH)/bin` to `GITHUB_PATH` in `release.yml` so `nfpm` builds `.deb` and `.rpm` packages cleanly.

## [0.1.0-alpha.1] - 2026-12-23

### Added
- **5 Core Modules:** Service Onboarding (`schemaVersion: 42` enriched 8-panel dashboards, deterministic alert UIDs, auto-pause on non-prod, blocking linter, safe ZIP upload), Alert Packs bulk provisioning, Incident Center (async HTTP 202 webhook, deduplication, anti-storm cooldown, per-team multi-channel dispatch, Team Route Catalog, 1-click ticketing), Governance Audit (0–100 score, drill-down sub-dashboard detection, Action Plan, A4 PDF export, historical snapshots, Git × Grafana Drift Detection, batch remediation PRs), and Access & RBAC (PostgreSQL RBAC, OIDC Team Sync, 3-layer isolation, immutable audit log).
- **Template & Alert Pack Library:** 41 Dashboard Templates (`schemaVersion: 42`) and 41 Alert Packs (112+ rules) across AWS, Azure, GCP, Prometheus/Kubernetes, and Zabbix.
- **6 Live Pluggable Provider Contracts:** `CloudAuditProvider` (AWS, Azure, GCP, Prometheus/Zabbix), `GitProvider` (GitHub, GitLab, Azure DevOps, Bitbucket), `NotificationProvider` (Slack, Teams, Telegram, Discord), `TicketingProvider` (Jira, GitHub Issues, Azure Boards, ServiceNow), `SecretProvider` (.env, Vault, AWS SM, Azure KV, GCP SM), and optional `AIProvider` (Standby, local Ollama, OpenAI, Gemini, Anthropic).
- **Live Grafana Client:** Read-only HTTP API client for live dashboards, alerting rules, notification policies, teams, and local Git manifest loading.
- **Zero-Friction Demo (`DEMO_MODE=true`) & Bilingual GitHub Pages:** Mid-size synthetic dataset (42 dashboards, 144 alert rules, 25 Notification Policy nodes) plus EN/PT-BR interactive Architecture Tour, Live UI Demo, and Grafana v42 Preview.
- **Packaging & Production Install Guide:** Multi-stage non-root `Dockerfile` (fail-closed `DEMO_MODE=false`), `docker-compose.yml`, `nfpm` `.deb`/`.rpm` packaging, hardened Nginx template, systemd units + daily PostgreSQL backup timer, Kubernetes Helm Chart with IRSA/Workload Identity support, `docs/INSTALL.md`, and `docs/NETWORKING.md`.
- **Versioning System:** Single-source-of-truth `VERSION` file, `scripts/version.py` (SemVer 2.0.0 + PEP 440 sync), CI sync check, and automated GHCR + `.deb`/`.rpm` pre-release pipeline.

### Security
- **OWASP Top 10 Hardening:** Fail-closed `DEMO_MODE=false` default, Swagger UI disabled by default, IDOR team-ownership enforcement on incident ticketing and remediation PRs, Admin-only `/api/access/users` and `/api/access/audit-log`, webhook secret URL masking (`***REDACTED***`) with safe round-trip preservation, in-app sliding-window rate limiter, FastAPI CSP/security headers, global 500 error masking with correlation IDs, Pydantic payload/domain bounds, structured security logging & Prometheus counters, Trivy blocking gate on fixable HIGH/CRITICAL CVEs, and weekly Dependabot updates.
