# Changelog

All notable changes to **Ephor** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-29

### Added
- **5 Core Modules:** Service Onboarding (`schemaVersion: 42` dashboards, deterministic alert UIDs, auto-pause on non-prod, blocking linter, safe ZIP upload), Alert Packs bulk provisioning, Incident Center (async HTTP 202 webhook, deduplication, anti-storm cooldown, Team Route Catalog, 1-click ticketing), Governance Audit (0–100 score, drill-down sub-dashboard detection, Action Plan, A4 PDF export, historical snapshots, Git × Grafana Drift Detection, batch remediation PRs), and Access & RBAC (PostgreSQL RBAC, OIDC Team Sync, 3-layer isolation, immutable audit log).
- **Unified 4-Mode Service Onboarding:** Visual Resource Builder, Standardized Document Import (CSV, YAML, JSON, Terraform `.tf`, ZIP), Cloud Discovery auto-matching to templates & alert packs, and Advanced YAML Editor feeding a unified PR Resource Queue and Batch Artifacts Preview.
- **41 Dashboard Templates & 41 Alert Packs:** Market-standard KPIs across AWS, Azure, GCP, Kubernetes, Databases, Messaging, and Infrastructure services.
- **6 Pluggable Production Providers:** Live REST/SDK implementations for `CloudAuditProvider` (AWS, Azure, GCP, Prometheus/Zabbix), `GitProvider` (GitHub, GitLab, Azure DevOps, Bitbucket Cloud), `NotificationProvider` (multi-channel dispatch with error isolation for Slack, Teams, Telegram, Discord), `TicketingProvider` (Jira, GitHub Issues, Azure Boards, ServiceNow), `SecretProvider` (.env, Vault, AWS SM, Azure KV, GCP SM), and optional `AIProvider` (Standby, local Ollama, OpenAI, Gemini, Anthropic).
- **Unified `ephor.conf` & Multi-IdP SSO:** Native `ephor.conf` loader (`OS env > ephor.conf > fail-safe defaults`), `ephor.conf.example`, `/etc/ephor/ephor.conf` (`0600`) Linux packaging, and Multi-IdP OIDC SSO support (Entra ID, Google Workspace, Okta, Keycloak, GitHub, GitLab, Generic OIDC).
- **60/120fps Liquid Glass UI/UX & Guidelines:** Offline zero-CDN SPA (`frontend/`), GPU-promoted backdrop layer, single-pass glass surfaces, fluid panel/control transitions, and `docs/UI_UX_GUIDELINES.md`.
- **Bilingual GitHub Pages Portal (`site/`):** Interactive tour, live UI demo, Grafana dashboard preview, and EN/PT-BR configuration guide (`site/docs.html`).
- **Packaging, CLI & Versioning:** Multi-stage non-root `Dockerfile`, `docker-compose.yml`, `nfpm` `.deb`/`.rpm` packaging, hardened Nginx template, systemd units + daily PostgreSQL backup timer, Kubernetes Helm Chart (GHCR OCI), standalone `ephor` CLI, and single-source-of-truth `VERSION` / `scripts/version.py`.

### Security
- **OWASP Top 10 Hardening:** Fail-closed defaults (`DEMO_MODE=false`, Swagger disabled unless `EPHOR_ENABLE_DOCS=true`), IDOR fixes on incident ticketing and audit remediation PRs, admin-only access logs, masked secret webhook URLs with safe round-trip preservation, sliding-window rate limiter (HTTP 429 + `Retry-After`), CSP & security headers, sanitized health checks, structured `ephor.security` logging + Prometheus counters, and CI Trivy vulnerability gating.

