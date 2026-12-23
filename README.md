# Ephor — Observability as Code & Governance para Grafana

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

**Ephor** é uma plataforma **100% Open Source (Apache 2.0)**, *clean-room* e **self-hosted** para levar **Observability as Code (GitOps)**, **Auditoria Multi-Cloud** e **Central de Incidentes** ao Grafana em 2 minutos — consumindo **~350 MB de RAM**.

## Quickstart em 2 Minutos (`DEMO_MODE=true`)

Explore todas as 5 abas com dados sintéticos realistas (**Acme Cloud**: ~130 dashboards, ~1.200 regras de alerta, ~150 nós de *Notification Policies*, sub-dashboards *Drill-down*, incidentes e drift) sem conectar um Grafana real:

```bash
git clone https://github.com/sangbrl/ephor.git
cd ephor
docker compose up -d
```

Acesse `http://localhost:8000`.

### Execução Local (Python 3.12)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
DEMO_MODE=true uvicorn backend.app:app --reload --port 8000
```

## 5 Módulos Core

1. **Soluções (Onboarding OaC):** Multi-instância com branding (`instances.yaml`), geração nativa de dashboards `schemaVersion: 42` (`editable: true`), regras de alerta com UID determinístico, `__dashboardUid__`/`__panelId__`, `isPaused: true` automático para `HMG`, linter bloqueante, upload ZIP seguro (<= 10 MB) e abertura de PR.
2. **Lotes PaaS & Infraestrutura:** 1 Inventário YAML → centenas de regras usando 8 Alert Packs open source (`packs/`: Prometheus Node Exporter, Blackbox, Kubernetes cAdvisor, PostgreSQL/MySQL, Zabbix, AWS CloudWatch, Azure Monitor KQL, GCP Monitoring).
3. **Central de Incidentes & Rotas por Squad:** Webhook isolado (`HTTP 202` + `BackgroundTasks`, fail-closed HMAC), deduplicação `firing` → `resolved` por `fingerprint`, *cooldown* anti-*Alert Storm*, catálogo dinâmico de rotas (`Pendente` / `Parcial` / `Completa`) com proteção Anti-SSRF e abertura de ticket em 1 clique com trava anti-duplicidade.
4. **Auditoria Profunda & Multi-Cloud:** Score Imparcial (0–100) sobre campos nativos do Grafana, detecção de sub-dashboards (`Drill-down`), Plano de Ação Priorizado, Relatório PDF A4 executivo, Remediação em Lote via PR (`remediation/<instância>/*.yaml`), Auditoria Multi-Cloud *Read-Only* (AWS, Azure, GCP, Prometheus/Zabbix), Evolução Histórica (`ephor_audit_snapshots`), Drift Detection (Git × Grafana) e `AIProvider` opcional (Standby / Ollama local / OpenAI / Gemini / Anthropic).
5. **Acessos, RBAC & Team Sync:** RBAC em PostgreSQL (`Admin` / `Editor` / `Viewer`), `EPHOR_BOOTSTRAP_ADMINS`, Team Sync via `X-Forwarded-Groups`, isolamento em 3 camadas e trilha de auditoria imutável (`ephor_audit_log`).

## CLI Standalone (`ephor`)

```bash
ephor audit --instance prod-core --pdf audit-report.pdf
ephor lint solution.yaml --instance prod-core
ephor diff --instance prod-core
ephor apply solution.yaml --instance prod-core --out ./rendered
```

## Documentação & Empacotamento

- **Rede, Firewall/NVA & Sizing:** [docs/NETWORKING.md](docs/NETWORKING.md)
- **Contribuindo & Novos Adapters:** [CONTRIBUTING.md](CONTRIBUTING.md)
- **Linux `.deb`/`.rpm` + Systemd + Nginx Hardened:** `packaging/`
- **Kubernetes Helm Chart (IRSA / Workload Identity):** `charts/ephor/`

## Branches

- `test`: desenvolvimento e validação contínua
- `staging`: homologação pré-produção
- `main`: produção / releases estáveis