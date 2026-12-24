# Installing & Running Ephor in Production (`DEMO_MODE=false`)

Ephor is **fail-closed by default** (`DEMO_MODE=false`, Swagger UI disabled, rate limiting enabled, security headers enforced).

---

## 1. Docker (Production)

Build from source (or pull `ghcr.io/sangbrl/ephor:<version>` once a release tag is published):

```bash
docker build -t ephor:local .
docker run -d --name ephor \
  -p 127.0.0.1:8000:8000 \
  -e DEMO_MODE=false \
  -e DATABASE_URL="postgresql://ephor:<STRONG_PASSWORD>@postgres:5432/ephor" \
  -e EPHOR_BOOTSTRAP_ADMINS="sre-lead@company.com" \
  -e EPHOR_WEBHOOK_SECRET="$(openssl rand -hex 32)" \
  -e GRAFANA_API_TOKEN="<GRAFANA_READONLY_SERVICE_ACCOUNT_TOKEN>" \
  -e GITHUB_TOKEN="<GITHUB_PAT_OR_APP_TOKEN>" \
  -v $(pwd)/instances.yaml:/opt/ephor/instances.yaml:ro \
  ephor:local
```

> **Reverse Proxy + OIDC:** Always deploy Ephor behind the hardened Nginx + `oauth2-proxy` template in [`packaging/nginx/ephor.conf`](../packaging/nginx/ephor.conf) so `X-Forwarded-Email` / `X-Forwarded-Groups` cannot be spoofed by clients.

---

## 2. Python / CLI (`pip`)

```bash
git clone https://github.com/sangbrl/ephor.git
cd ephor
python3 -m venv .venv && source .venv/bin/activate
pip install -e .              # Core + GitHub/GitLab/AzDO/Bitbucket + Jira/ServiceNow + Azure/GCP/Prometheus + Vault
pip install -e ".[aws]"       # Optional: adds boto3 for live AWS Tagging, CloudWatch & Secrets Manager

# Run live governance audit via CLI
DEMO_MODE=false GRAFANA_API_TOKEN="<token>" ephor audit --instance production --pdf audit.pdf

# Start production API server
DEMO_MODE=false DATABASE_URL="postgresql://..." uvicorn backend.app:app --host 127.0.0.1 --port 8000 --workers 2
```

---

## 3. Linux VM (`.deb` / `.rpm` + systemd + Nginx)

Packages are built with [`packaging/nfpm.yaml`](../packaging/nfpm.yaml) and install:
- App into `/opt/ephor`
- Config into `/etc/ephor/config.env` (`0600`) and `/etc/ephor/instances.yaml`
- `systemd` units (`ephor.service`, `oauth2-proxy.service`, `ephor-pg-backup.timer`)
- Hardened Nginx template in `/etc/nginx/sites-available/ephor.conf`

```bash
# Ubuntu / Debian
sudo dpkg -i ephor_<version>_amd64.deb

# RHEL / Rocky / AlmaLinux
sudo rpm -ivh ephor_<version>_amd64.rpm

# Edit secrets & instances, then start
sudo nano /etc/ephor/config.env
sudo nano /etc/ephor/instances.yaml
sudo systemctl enable --now ephor oauth2-proxy ephor-pg-backup.timer
```

---

## 4. Kubernetes (Helm Chart)

```bash
helm upgrade --install ephor ./charts/ephor \
  --namespace observability --create-namespace \
  --set env.DEMO_MODE="false" \
  --set env.EPHOR_BOOTSTRAP_ADMINS="sre-lead@company.com" \
  --set existingSecret="ephor-secrets"
```

---

## 5. Live Provider Environment Variables

| Category | Provider (`EPHOR_*_PROVIDER`) | Required Environment Variables |
|---|---|---|
| **Grafana** | `instances.yaml` | `GRAFANA_API_TOKEN` (or custom `api_token_env` per instance) |
| **Git** | `github` | `GITHUB_TOKEN` |
| **Git** | `gitlab` | `GITLAB_TOKEN`, `GITLAB_URL` (optional) |
| **Git** | `azdo` | `AZDO_ORG`, `AZDO_PROJECT`, `AZDO_PAT` |
| **Git** | `bitbucket` | `BITBUCKET_TOKEN`, `BITBUCKET_USERNAME` (optional for App Password) |
| **Notify** | `slack` / `teams` / `discord` | Configured per team in Incident Center Team Route Catalog |
| **Notify** | `telegram` | `TELEGRAM_BOT_TOKEN` + per-team `telegram_chat_id` |
| **Ticketing** | `github_issues` | `GITHUB_TOKEN`, `GITHUB_REPO` |
| **Ticketing** | `jira` | `JIRA_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN` |
| **Ticketing** | `azdo_boards` | `AZDO_ORG`, `AZDO_PROJECT`, `AZDO_PAT` |
| **Ticketing** | `servicenow` | `SERVICENOW_URL`, `SERVICENOW_TOKEN` |
| **Secrets** | `vault` | `VAULT_ADDR`, `VAULT_TOKEN`, `VAULT_MOUNT` |
| **Secrets** | `aws_sm` | `AWS_REGION` (+ `pip install ".[aws]"` + IRSA/IAM Role) |
| **Secrets** | `azure_kv` | `AZURE_KEYVAULT_URL`, `AZURE_KEYVAULT_TOKEN` (or `AZURE_USE_IMDS=true`) |
| **Secrets** | `gcp_sm` | `GOOGLE_CLOUD_PROJECT`, `GCP_ACCESS_TOKEN` (or `GCP_USE_METADATA=true`) |
| **Cloud Audit** | `aws` | `AWS_REGION`, `AWS_ROLE_ARN` (+ `pip install ".[aws]"`) |
| **Cloud Audit** | `azure` | `AZURE_SUBSCRIPTION_ID`, `AZURE_ACCESS_TOKEN` (or `AZURE_USE_IMDS=true`) |
| **Cloud Audit** | `gcp` | `GOOGLE_CLOUD_PROJECT`, `GCP_ACCESS_TOKEN` (or `GCP_USE_METADATA=true`) |
| **Cloud Audit** | `prometheus` | `PROMETHEUS_URL`, `PROMETHEUS_TOKEN` (optional) |
| **AI Insights** | `ollama` / `openai` / `gemini` / `anthropic` | `OLLAMA_URL` / `OPENAI_API_KEY` / `GEMINI_API_KEY` / `ANTHROPIC_API_KEY` |
