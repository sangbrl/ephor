# Changelog

All notable changes to **Ephor** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0-rc.1] - 2026-12-29

### Added
- **Unified 3-Mode Service Onboarding (`backend/core/onboarding.py` & Tab 1 UI):** Visual Resource Builder (no YAML required), Standardized Document Import (CSV, YAML, JSON, Terraform `.tf`, ZIP) with downloadable official templates, and Cloud Discovery (auto-matching AWS/Azure/GCP/Prometheus resources to Ephor's 41 templates & 41 alert packs) feeding a unified Batch PR Queue with RBAC Layer 3 ownership checks.
- **Unified Configuration (`ephor.conf.example`):** Single INI/KEY=VALUE configuration file covering Core, Grafana, Multi-IdP SSO/OIDC (Entra ID, Google Workspace, Okta, Keycloak, GitHub, GitLab, Generic OIDC), Git, Notifications, Ticketing, Secrets, Cloud Audit, and AI — natively loaded with `OS env > ephor.conf > fail-safe defaults` precedence and packaged to `/etc/ephor/ephor.conf` (`0600`).
- **Bilingual Configuration Docs (`site/docs.html`):** Step-by-step EN/PT-BR setup guide on GitHub Pages with interactive Multi-IdP SSO switcher and copy-to-clipboard snippets.
- **UI/UX Design System & Contributors:** Official `docs/UI_UX_GUIDELINES.md`, `.github/CODEOWNERS` (`* @sangbrl`), and `CONTRIBUTORS.md`.

### Changed & Optimized
- **60/120fps Liquid Glass UI/UX Revamp:** Complete redesign across offline SPA (`frontend/css/app.min.css`) and GitHub Pages (`site/assets/style.css`) with segmented controls, custom glass file pickers, technical micro-chips, GPU-promoted `body::before` backdrop layer (zero scroll repaints), single-pass blur, and fluid spring-like panel/control transitions (`ephorPanelIn` / `ephorToastIn`).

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
