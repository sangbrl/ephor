"""Unified Service Onboarding Engine: Manual Visual Builder, Standardized Doc Import (CSV/YAML/TF/ZIP), and Cloud Discovery Recommendations."""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

import yaml

from backend.core.config import GrafanaInstance
from backend.core.packs import get_alert_pack, list_alert_packs
from backend.core.renderer import render_alert_pack_batch, render_service
from backend.core.security import (
    MAX_ZIP_BYTES,
    SecurityError,
    sanitize_identifier,
    validate_zip_upload,
)
from backend.core.templates import get_dashboard_template, list_dashboard_templates
from backend.core.validator import lint_service_spec

MAX_IMPORT_BYTES = MAX_ZIP_BYTES  # 10 MB
MAX_BATCH_RESOURCES = 50

# Maps cloud resource types / Terraform resource types to (dashboard_template_id, alert_pack_id, default_datasource)
RESOURCE_CATALOG_MAP: list[tuple[tuple[str, ...], str, str, str]] = [
    # AWS
    (("aws_db_instance", "aws_rds", "rds", "aurora"), "aws-rds", "aws-rds", "cloudwatch-prod"),
    (("aws_eks", "eks"), "aws-eks", "aws-eks", "cloudwatch-prod"),
    (("aws_lambda", "lambda"), "aws-lambda", "aws-lambda", "cloudwatch-prod"),
    (("aws_ecs", "ecs"), "aws-ecs", "aws-ecs", "cloudwatch-prod"),
    (("aws_elasticache", "elasticache"), "aws-elasticache", "aws-elasticache", "cloudwatch-prod"),
    (("aws_sqs", "sqs"), "aws-sqs", "aws-sqs", "cloudwatch-prod"),
    (("aws_lb", "aws_alb", "alb", "elb"), "aws-alb", "aws-alb", "cloudwatch-prod"),
    (("aws_dynamodb", "dynamodb"), "aws-dynamodb", "aws-dynamodb", "cloudwatch-prod"),
    (("aws_instance", "ec2"), "aws-ec2", "aws-ec2", "cloudwatch-prod"),
    (("aws_api_gateway", "apigateway"), "aws-apigateway", "aws-apigateway", "cloudwatch-prod"),
    # Azure
    (("azurerm_postgresql", "microsoft.dbforpostgresql", "azure database for postgresql"), "azure-postgresql", "azure-postgresql", "azure-monitor-prod"),
    (("azurerm_kubernetes", "microsoft.containerservice", "aks"), "azure-aks", "azure-aks", "azure-monitor-prod"),
    (("azurerm_mssql", "microsoft.sql", "azure sql"), "azure-sql", "azure-sql", "azure-monitor-prod"),
    (("azurerm_cosmosdb", "cosmos"), "azure-cosmosdb", "azure-cosmosdb", "azure-monitor-prod"),
    (("azurerm_redis", "azure cache for redis"), "azure-redis", "azure-redis", "azure-monitor-prod"),
    (("azurerm_servicebus", "service bus"), "azure-service-bus", "azure-service-bus", "azure-monitor-prod"),
    (("azurerm_linux_web_app", "azurerm_app_service", "app service"), "azure-app-service", "azure-app-service", "azure-monitor-prod"),
    (("azurerm_linux_function_app", "azure functions"), "azure-functions", "azure-functions", "azure-monitor-prod"),
    (("azurerm_application_gateway", "application gateway"), "azure-app-gateway", "azure-app-gateway", "azure-monitor-prod"),
    (("azurerm_virtual_machine", "azure vm"), "azure-vm", "azure-vm", "azure-monitor-prod"),
    # GCP
    (("google_sql_database_instance", "cloud sql", "sqladmin"), "gcp-cloud-sql", "gcp-cloud-sql", "google-cloud-monitoring"),
    (("google_container_cluster", "gke", "container.googleapis.com"), "gcp-gke", "gcp-gke", "google-cloud-monitoring"),
    (("google_cloud_run", "cloud run"), "gcp-cloud-run", "gcp-cloud-run", "google-cloud-monitoring"),
    (("google_pubsub", "pub/sub", "pubsub"), "gcp-pubsub", "gcp-pubsub", "google-cloud-monitoring"),
    (("google_compute_instance", "compute engine"), "gcp-gce", "gcp-gce", "google-cloud-monitoring"),
    (("google_redis_instance", "memorystore"), "gcp-memorystore", "gcp-memorystore", "google-cloud-monitoring"),
    (("google_cloudfunctions", "cloud functions"), "gcp-cloud-functions", "gcp-cloud-functions", "google-cloud-monitoring"),
    (("google_bigquery", "bigquery"), "gcp-bigquery", "gcp-bigquery", "google-cloud-monitoring"),
    # Prometheus / Kubernetes / Open Source
    (("node-exporter", "node_exporter", "linux", "host"), "prometheus-node-exporter", "prometheus-node-exporter", "prometheus-prod"),
    (("postgres", "postgresql", "mysql"), "prometheus-postgresql", "postgresql-mysql", "prometheus-prod"),
    (("redis",), "prometheus-redis", "prometheus-redis", "prometheus-prod"),
    (("kafka",), "prometheus-kafka", "prometheus-kafka", "prometheus-prod"),
    (("nginx", "ingress"), "prometheus-nginx", "prometheus-nginx", "prometheus-prod"),
    (("blackbox", "http", "endpoint"), "prometheus-blackbox", "prometheus-blackbox", "prometheus-prod"),
    (("kubernetes", "cadvisor", "k8s"), "k8s-workload", "kubernetes-cadvisor", "prometheus-prod"),
    # Zabbix
    (("zabbix", "switch", "router", "firewall"), "zabbix-network", "zabbix-infra", "zabbix-prod"),
]

TF_RESOURCE_RE = re.compile(r'resource\s+"([a-zA-Z0-9_]+)"\s+"([a-zA-Z0-9_-]+)"')


def _slugify(value: str, fallback: str = "service") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9-]+", "-", str(value or "").strip().lower()).strip("-")
    return cleaned[:64] or fallback


def _match_catalog(resource_hint: str, provider_hint: str = "") -> tuple[str, str, str]:
    """Match a resource type/hint to (dashboard_template_id, alert_pack_id, default_datasource)."""
    haystack = f"{provider_hint} {resource_hint}".lower()
    for keywords, tpl_id, pack_id, ds in RESOURCE_CATALOG_MAP:
        if any(kw in haystack for kw in keywords):
            return tpl_id, pack_id, ds

    # Fallback by provider
    prov = provider_hint.lower().strip()
    if prov == "aws":
        return "aws-ec2", "aws-ec2", "cloudwatch-prod"
    if prov == "azure":
        return "azure-vm", "azure-vm", "azure-monitor-prod"
    if prov == "gcp":
        return "gcp-gce", "gcp-gce", "google-cloud-monitoring"
    if prov == "zabbix":
        return "zabbix-linux", "zabbix-infra", "zabbix-prod"
    return "k8s-workload", "prometheus-node-exporter", "prometheus-prod"


def normalize_onboarding_item(raw: dict[str, Any], default_source: str = "manual") -> dict[str, Any]:
    """Validate and normalize a single resource onboarding specification."""
    service = _slugify(str(raw.get("service") or raw.get("name") or raw.get("resource") or ""), "")
    if not service:
        raise SecurityError("Each resource must include a valid 'service' (or 'name') identifier.")
    sanitize_identifier(service, "service")

    team = _slugify(str(raw.get("team") or "platform-sre"), "platform-sre")
    sanitize_identifier(team, "team")

    provider = str(raw.get("provider") or "").strip().lower()
    resource_type = str(raw.get("resource_type") or "").strip()
    inferred_tpl, inferred_pack, inferred_ds = _match_catalog(resource_type or service, provider)

    template_id = str(raw.get("template_id") or raw.get("template") or inferred_tpl).strip()
    if not get_dashboard_template(template_id):
        template_id = inferred_tpl

    pack_id = str(raw.get("pack_id") or raw.get("alert_pack") or inferred_pack).strip()
    if pack_id and not get_alert_pack(pack_id):
        pack_id = inferred_pack

    tpl = get_dashboard_template(template_id)
    final_provider = provider or (tpl["provider"] if tpl else "prometheus")
    datasource = str(raw.get("datasource") or inferred_ds).strip() or inferred_ds
    folder = str(raw.get("folder") or team.replace("-", " ").title()).strip()
    title = str(raw.get("title") or f"{service.replace('-', ' ').title()} — Observability").strip()

    def _to_bool(val: Any, default: bool = True) -> bool:
        if val is None or val == "":
            return default
        if isinstance(val, bool):
            return val
        return str(val).strip().lower() in {"1", "true", "yes", "y", "on"}

    return {
        "service": service,
        "team": team,
        "provider": final_provider,
        "resource_type": resource_type or (tpl["category"] if tpl else "Service"),
        "template_id": template_id,
        "pack_id": pack_id,
        "datasource": datasource,
        "folder": folder,
        "title": title,
        "include_dashboard": _to_bool(raw.get("include_dashboard"), True),
        "include_alerts": _to_bool(raw.get("include_alerts"), True),
        "source": str(raw.get("source") or default_source),
        "reason": str(raw.get("reason") or ""),
    }


def generate_csv_template() -> str:
    """Return a standardized CSV template for bulk resource onboarding."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "service",
        "team",
        "provider",
        "template_id",
        "pack_id",
        "datasource",
        "folder",
        "title",
        "include_dashboard",
        "include_alerts",
    ])
    writer.writerow([
        "orders-api",
        "checkout",
        "prometheus",
        "k8s-workload",
        "kubernetes-cadvisor",
        "prometheus-prod",
        "Checkout",
        "Orders API — Golden Signals",
        "true",
        "true",
    ])
    writer.writerow([
        "orders-postgres",
        "checkout",
        "aws",
        "aws-rds",
        "aws-rds",
        "cloudwatch-prod",
        "Checkout",
        "Orders RDS PostgreSQL",
        "true",
        "true",
    ])
    writer.writerow([
        "payments-redis",
        "payments",
        "azure",
        "azure-redis",
        "azure-redis",
        "azure-monitor-prod",
        "Payments",
        "Payments Redis Cache",
        "true",
        "true",
    ])
    return buf.getvalue()


def generate_yaml_template() -> str:
    """Return a standardized YAML inventory template for bulk resource onboarding."""
    return (
        "# Ephor Standardized Resource Onboarding Manifest (v1)\n"
        "# Upload this file in Tab 1 -> Import Standardized Doc to generate dashboards + alert rules in 1 PR.\n"
        "version: 1\n"
        "resources:\n"
        "  - service: orders-api\n"
        "    team: checkout\n"
        "    provider: prometheus\n"
        "    template_id: k8s-workload\n"
        "    pack_id: kubernetes-cadvisor\n"
        "    datasource: prometheus-prod\n"
        "    folder: Checkout\n"
        "    title: Orders API — Golden Signals\n"
        "    include_dashboard: true\n"
        "    include_alerts: true\n"
        "\n"
        "  - service: orders-postgres\n"
        "    team: checkout\n"
        "    provider: aws\n"
        "    template_id: aws-rds\n"
        "    pack_id: aws-rds\n"
        "    datasource: cloudwatch-prod\n"
        "    folder: Checkout\n"
        "    title: Orders RDS PostgreSQL\n"
        "    include_dashboard: true\n"
        "    include_alerts: true\n"
        "\n"
        "  - service: analytics-sql\n"
        "    team: data-platform\n"
        "    provider: gcp\n"
        "    template_id: gcp-cloud-sql\n"
        "    pack_id: gcp-cloud-sql\n"
        "    datasource: google-cloud-monitoring\n"
        "    folder: Data Platform\n"
        "    title: Analytics Cloud SQL\n"
        "    include_dashboard: true\n"
        "    include_alerts: true\n"
    )


def _parse_single_text_doc(filename: str, text: str, default_team: str = "platform-sre") -> list[dict[str, Any]]:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    items: list[dict[str, Any]] = []

    if ext == ".csv":
        reader = csv.DictReader(io.StringIO(text))
        for row in reader:
            if not any((v or "").strip() for v in row.values()):
                continue
            items.append(normalize_onboarding_item(row, default_source=f"csv:{filename}"))
        return items

    if ext in {".yaml", ".yml", ".json"}:
        parsed = json.loads(text) if ext == ".json" else yaml.safe_load(text)
        if isinstance(parsed, list):
            for entry in parsed:
                if isinstance(entry, dict):
                    items.append(normalize_onboarding_item(entry, default_source=f"doc:{filename}"))
        elif isinstance(parsed, dict):
            if isinstance(parsed.get("resources"), list):
                for entry in parsed["resources"]:
                    if isinstance(entry, dict):
                        items.append(normalize_onboarding_item(entry, default_source=f"doc:{filename}"))
            elif parsed.get("service") or parsed.get("name"):
                items.append(normalize_onboarding_item(parsed, default_source=f"doc:{filename}"))
            else:
                raise SecurityError("Document must contain a 'resources' list or a 'service' field.")
        else:
            raise SecurityError("Unsupported YAML/JSON root structure.")
        return items

    if ext == ".tf":
        matches = TF_RESOURCE_RE.findall(text)
        for tf_type, tf_name in matches:
            tpl_id, pack_id, ds = _match_catalog(tf_type)
            prov = "aws" if tf_type.startswith("aws_") else "azure" if tf_type.startswith("azurerm_") else "gcp" if tf_type.startswith("google_") else "prometheus"
            items.append(
                normalize_onboarding_item(
                    {
                        "service": tf_name,
                        "team": default_team,
                        "provider": prov,
                        "resource_type": tf_type,
                        "template_id": tpl_id,
                        "pack_id": pack_id,
                        "datasource": ds,
                        "reason": f"Parsed from Terraform resource {tf_type}.{tf_name}",
                    },
                    default_source=f"terraform:{filename}",
                )
            )
        return items

    raise SecurityError(f"Unsupported file format '{ext}'. Allowed: .csv, .yaml, .yml, .json, .tf, .zip.")


def parse_standardized_document(
    filename: str,
    raw_bytes: bytes,
    default_team: str = "platform-sre",
) -> dict[str, Any]:
    """Parse an uploaded CSV, YAML, JSON, Terraform (.tf), or ZIP into normalized onboarding resources."""
    if not raw_bytes:
        raise SecurityError("Uploaded file is empty.")
    if len(raw_bytes) > MAX_IMPORT_BYTES:
        raise SecurityError("Uploaded file exceeds 10 MB maximum size.")

    clean_name = (filename or "upload.yaml").replace("\\", "/").rsplit("/", 1)[-1]
    ext = "." + clean_name.rsplit(".", 1)[-1].lower() if "." in clean_name else ""

    resources: list[dict[str, Any]] = []
    files_processed: list[str] = []

    if ext == ".zip":
        extracted = validate_zip_upload(raw_bytes)
        for entry in extracted:
            files_processed.append(entry["filename"])
            resources.extend(_parse_single_text_doc(entry["filename"], entry["content"], default_team=default_team))
    else:
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise SecurityError("Uploaded file must be valid UTF-8 text.") from exc
        files_processed.append(clean_name)
        resources.extend(_parse_single_text_doc(clean_name, text, default_team=default_team))

    if not resources:
        raise SecurityError("No valid resources found in uploaded document.")
    if len(resources) > MAX_BATCH_RESOURCES:
        raise SecurityError(f"Import exceeds maximum of {MAX_BATCH_RESOURCES} resources per batch.")

    return {
        "filename": clean_name,
        "files_processed": files_processed,
        "resources_count": len(resources),
        "resources": resources,
    }


def discover_cloud_recommendations(
    cloud_results: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Convert cloud provider audit discoveries into actionable Dashboard + Alert Pack PR suggestions."""
    recommendations: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    by_provider: dict[str, int] = {}

    for provider_name, payload in cloud_results.items():
        findings = payload.get("findings") or []
        for idx, f in enumerate(findings):
            res_id = str(f.get("resource_id") or f"resource-{idx + 1}")
            res_type = str(f.get("resource_type") or provider_name)
            tags = f.get("tags") or {}
            team = _slugify(str(tags.get("team") or "platform-sre"), "platform-sre")

            # Extract readable short resource name from ARN / Azure ID / GCP path / host
            short_raw = res_id.rstrip("/").split("/")[-1].split(":")[-1]
            service_name = _slugify(short_raw, f"{provider_name}-svc-{idx + 1}")
            tpl_id, pack_id, ds = _match_catalog(res_type, provider_name)

            dedup_key = (provider_name, service_name)
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            item = normalize_onboarding_item(
                {
                    "service": service_name,
                    "team": team,
                    "provider": provider_name,
                    "resource_type": res_type,
                    "template_id": tpl_id,
                    "pack_id": pack_id,
                    "datasource": ds,
                    "title": f"{service_name.replace('-', ' ').title()} ({res_type})",
                    "include_dashboard": True,
                    "include_alerts": True,
                    "source": f"discovery:{provider_name}",
                    "reason": str(f.get("title") or f.get("recommendation") or "Discovered cloud resource without full observability"),
                },
                default_source=f"discovery:{provider_name}",
            )
            item["severity"] = str(f.get("severity") or "medium")
            item["region"] = str(f.get("region") or "global")
            item["resource_id"] = res_id
            recommendations.append(item)
            by_provider[provider_name] = by_provider.get(provider_name, 0) + 1

    return {
        "recommendations": recommendations,
        "count": len(recommendations),
        "by_provider": by_provider,
        "catalog_templates_available": len(list_dashboard_templates()),
        "catalog_packs_available": len(list_alert_packs()),
    }


def render_batch_onboarding(
    raw_resources: list[dict[str, Any]],
    instance: GrafanaInstance,
) -> dict[str, Any]:
    """Render dashboards (schemaVersion 42), alert rules, and Terraform for a batch of 1..50 resources."""
    if not raw_resources:
        raise SecurityError("At least one resource is required.")
    if len(raw_resources) > MAX_BATCH_RESOURCES:
        raise SecurityError(f"Batch cannot exceed {MAX_BATCH_RESOURCES} resources.")

    normalized = [normalize_onboarding_item(r) for r in raw_resources]
    files: dict[str, str] = {}
    dashboards_count = 0
    rules_count = 0
    lint_errors: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []

    for item in normalized:
        spec = {
            "instance_id": instance.id,
            "environment": instance.environment,
            "template": item["template_id"],
            "service": item["service"],
            "team": item["team"],
            "title": item["title"],
            "folder": item["folder"],
            "datasource": item["datasource"],
            "tags": [f"provider:{item['provider']}", f"source:{item['source'].split(':')[0]}"],
        }
        lint = lint_service_spec(spec, instance)
        if not lint["valid"]:
            lint_errors.append({"service": item["service"], "issues": lint["issues"]})

        rendered = render_service(spec, instance)
        item_files: list[str] = []

        if item["include_dashboard"]:
            for path, content in rendered["files"].items():
                if path.startswith("dashboards/") or path.startswith("terraform/"):
                    files[path] = content
                    item_files.append(path)
            dashboards_count += 1

        if item["include_alerts"]:
            pack = get_alert_pack(item["pack_id"]) if item["pack_id"] else None
            if pack:
                inv = {
                    "team": item["team"],
                    "environment": instance.environment,
                    "datasource": item["datasource"],
                    "targets": [{"name": item["service"], "dashboard_uid": rendered["dashboard_uid"]}],
                }
                batch_pack = render_alert_pack_batch(inv, pack, instance)
                for _path, content in batch_pack["files"].items():
                    scoped_path = f"alerting/{item['team']}/{item['service']}-{pack['id']}.yaml"
                    files[scoped_path] = content
                    item_files.append(scoped_path)
                rules_count += batch_pack["rules_count"]
            else:
                for path, content in rendered["files"].items():
                    if path.startswith("alerting/"):
                        files[path] = content
                        item_files.append(path)
                rules_count += rendered["rules_count"]

        summaries.append({
            "service": item["service"],
            "team": item["team"],
            "provider": item["provider"],
            "template_id": item["template_id"],
            "pack_id": item["pack_id"],
            "dashboard_uid": rendered["dashboard_uid"] if item["include_dashboard"] else "",
            "files": item_files,
        })

    return {
        "instance_id": instance.id,
        "environment": instance.environment,
        "resources_count": len(normalized),
        "dashboards_count": dashboards_count,
        "rules_count": rules_count,
        "alerts_paused_by_env": instance.environment != "production",
        "files_count": len(files),
        "files": files,
        "summaries": summaries,
        "lint_errors": lint_errors,
        "valid": len(lint_errors) == 0,
    }
