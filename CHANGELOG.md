# Changelog

All notable changes to **Ephor** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **5 Core Modules:** Service Onboarding (`schemaVersion: 42` dashboards, deterministic alert UIDs, auto-pause on non-prod, blocking linter, safe ZIP upload), Alert Packs bulk provisioning (8 open-source packs), Incident Center (async HTTP 202 webhook, deduplication, anti-storm cooldown, Team Route Catalog, 1-click ticketing), Governance Audit (0–100 score, drill-down sub-dashboard detection, Action Plan, A4 PDF export, historical snapshots, Git × Grafana Drift Detection, batch remediation PRs), and Access & RBAC (PostgreSQL RBAC, OIDC Team Sync, 3-layer isolation, immutable audit log).
- **6 Pluggable Provider Contracts:** `CloudAuditProvider` (AWS, Azure, GCP, Prometheus/Zabbix), `GitProvider` (GitHub, GitLab, Azure DevOps, Bitbucket), `NotificationProvider` (Slack, Teams, Telegram, Discord), `TicketingProvider` (Jira, GitHub Issues, Azure Boards, ServiceNow), `SecretProvider` (.env, Vault, AWS SM, Azure KV, GCP SM), and optional `AIProvider` (Standby, local Ollama, OpenAI, Gemini, Anthropic).
- **Live Grafana Client:** Read-only HTTP API client for live dashboards, alerting rules, notification policies, teams, and local Git manifest loading.
- **Zero-Friction Demo (`DEMO_MODE=true`):** Mid-size synthetic dataset (42 dashboards, 144 alert rules, 25 Notification Policy nodes).
- **Offline SPA & Standalone CLI:** Zero-CDN frontend (`frontend/`) and `ephor audit | lint | diff | apply` CLI.
- **Packaging & Operations:** Multi-stage non-root `Dockerfile`, `docker-compose.yml`, `nfpm` `.deb`/`.rpm` packaging, hardened Nginx template, systemd units + daily PostgreSQL backup timer, Kubernetes Helm Chart with IRSA/Workload Identity support, and `docs/NETWORKING.md`.
- **Versioning System:** Single-source-of-truth `VERSION` file, `scripts/version.py` (SemVer 2.0.0 + PEP 440 sync), CI sync check, and RC pre-release workflow support.
