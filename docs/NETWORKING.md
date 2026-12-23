# Ephor — Networking, Firewall / Egress Matrix, SSO & Sizing Guide

This guide provides a ready-to-approve network security matrix for enterprise Network/Security teams so you can deploy **Ephor** in corporate or air-gapped environments without friction.

## 1. Firewall / Egress Rules Matrix

### Inbound Traffic
| Direction | Source | Destination | Port / Protocol | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| Inbound | Corporate Users / VPN | Load Balancer (ALB / AppGW / Traefik / Nginx) | `443/TCP` (HTTPS) | Ephor Web UI & API (protected by OIDC `oauth2-proxy`) |
| Inbound | Load Balancer | Ephor Nginx Reverse Proxy | `80/TCP` or `443/TCP` | Reverse proxy termination + Anti-Spoofing headers |
| Inbound | Grafana Instances | Ephor Nginx (`/api/webhooks/grafana/*`) | `443/TCP` (HTTPS) | Isolated webhook ingestion (rate-limited + HMAC fail-closed, no OIDC redirect) |
| Inbound | Load Balancer Health Probe | Ephor (`/health`) | `8000/TCP` or `80/TCP` | Liveness/readiness probe backed by live PostgreSQL check |
| Inbound | Prometheus Scraper | Ephor (`/metrics`) | `8000/TCP` | Internal Prometheus metrics scrape |

### Outbound Traffic
| Direction | Source | Destination | Port / Protocol | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| Outbound | Ephor VM / Pod | Grafana Instances | `443/TCP` (HTTPS) | Read-only Governance Audit & Drift Detection |
| Outbound | Ephor VM / Pod | Git Provider (`github.com`, GitLab, Azure DevOps, Bitbucket) | `443/TCP` (HTTPS) | Automated GitOps Pull Requests / Merge Requests |
| Outbound | `oauth2-proxy` | OIDC IdP (Entra ID / Okta / Keycloak / Google / GitHub) | `443/TCP` (HTTPS) | User SSO authentication & `X-Forwarded-Groups` Team Sync |
| Outbound | Ephor VM / Pod | Notification Webhooks (Slack, Teams, Telegram, Discord) | `443/TCP` (HTTPS) | Incident routing (Anti-SSRF blocks HTTP, RFC1918, localhost, IMDS) |
| Outbound | Ephor VM / Pod | Ticketing APIs (Jira, GitHub Issues, Azure Boards, ServiceNow) | `443/TCP` (HTTPS) | 1-click incident ticket creation |
| Outbound | Ephor VM / Pod | Cloud Audit APIs (AWS, Azure, GCP) — Optional | `443/TCP` (HTTPS) | Read-only Multi-Cloud Audit via IRSA / Workload Identity |
| Outbound | Ephor VM / Pod | AI Provider (Ollama Local / OpenAI / Gemini / Anthropic) — Optional | `11434/TCP` or `443/TCP` | Optional Executive Insights (Standby by default) |

> **Zero External CDN Guarantee:** The Ephor SPA bundles all CSS (`css/app.min.css`) and monochrome SVG icons locally. End-user browsers do **not** require internet access to render the UI.

## 2. Hardening Checklist

1. **Anti-Spoofing:** Nginx explicitly clears client-provided `X-Forwarded-User`, `X-Forwarded-Email`, and `X-Forwarded-Groups` before injecting trusted headers from `oauth2-proxy`.
2. **Webhook Isolation:** `/api/webhooks/grafana/` bypasses `auth_request` in Nginx, applies `limit_req`, and enforces fail-closed HMAC verification via `hmac.compare_digest()`.
3. **Anti-SSRF:** All outbound webhook URLs configured in Team routes must use `https://` and cannot target `localhost`, `.local`, `.internal`, RFC1918 ranges, or cloud metadata endpoints (`169.254.169.254`).
4. **Secrets Hygiene:** `/etc/ephor/config.env` must be `chmod 600` owned by `ephor:ephor`, or backed by Vault / AWS SM / Azure KV / GCP SM.

## 3. Recommended Sizing

Ephor is engineered to consume **~350 MB RAM** in production (Nginx + `oauth2-proxy` + 2 Uvicorn workers + local PostgreSQL).

| Profile | Compute | Storage | Cloud Equivalents |
| :--- | :--- | :--- | :--- |
| **Lean** | 1 vCPU / 2 GB RAM | 20–30 GB SSD | AWS `t3.small` / Azure `B1ms` / GCP `e2-small` |
| **Comfortable** | 2 vCPU / 4 GB RAM | 30 GB SSD | AWS `t3.medium` / Azure `B2s` / GCP `e2-medium` |
