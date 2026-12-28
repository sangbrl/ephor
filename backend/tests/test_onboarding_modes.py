"""Tests for the 3 Unified Onboarding Modes: Visual Builder Batch, Standardized Doc Import (CSV/YAML/TF/ZIP), and Cloud Discovery."""

from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.core.config import Settings


def _make_client() -> TestClient:
    settings = Settings(
        demo_mode=True,
        database_url="sqlite:///:memory:",
        bootstrap_admins=["admin@acme.example.com"],
        webhook_secret="onboard-test-secret",
    )
    return TestClient(create_app(settings))


def test_download_and_import_csv_yaml_terraform_and_zip() -> None:
    client = _make_client()

    # 1. Download CSV template and re-upload it directly
    csv_resp = client.get("/api/onboarding/template/csv")
    assert csv_resp.status_code == 200
    assert "orders-postgres" in csv_resp.text

    imp_csv = client.post(
        "/api/onboarding/import",
        files={"file": ("inventory.csv", csv_resp.content, "text/csv")},
    )
    assert imp_csv.status_code == 200
    csv_data = imp_csv.json()
    assert csv_data["resources_count"] == 3
    assert {r["service"] for r in csv_data["resources"]} == {"orders-api", "orders-postgres", "payments-redis"}

    # 2. Download YAML template and re-upload it directly
    yaml_resp = client.get("/api/onboarding/template/yaml")
    assert yaml_resp.status_code == 200
    imp_yaml = client.post(
        "/api/onboarding/import",
        files={"file": ("resources.yaml", yaml_resp.content, "application/x-yaml")},
    )
    assert imp_yaml.status_code == 200
    assert imp_yaml.json()["resources_count"] == 3

    # 3. Upload Terraform .tf file -> auto-maps aws_db_instance & google_cloud_run_service
    tf_content = (
        'resource "aws_db_instance" "orders_db" {\n  engine = "postgres"\n}\n'
        'resource "azurerm_kubernetes_cluster" "core_aks" {\n  name = "aks"\n}\n'
    )
    imp_tf = client.post(
        "/api/onboarding/import?default_team=checkout",
        files={"file": ("main.tf", tf_content.encode("utf-8"), "text/plain")},
    )
    assert imp_tf.status_code == 200
    tf_res = imp_tf.json()["resources"]
    assert len(tf_res) == 2
    assert tf_res[0]["template_id"] == "aws-rds"
    assert tf_res[0]["pack_id"] == "aws-rds"
    assert tf_res[0]["team"] == "checkout"
    assert tf_res[1]["template_id"] == "azure-aks"

    # 4. Upload ZIP containing a YAML manifest
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("team/resources.yaml", yaml_resp.text)
    imp_zip = client.post(
        "/api/onboarding/import",
        files={"file": ("bundle.zip", zbuf.getvalue(), "application/zip")},
    )
    assert imp_zip.status_code == 200
    assert imp_zip.json()["resources_count"] == 3


def test_cloud_discovery_suggestions_and_batch_pr_with_rbac() -> None:
    client = _make_client()

    # 1. Discover across all cloud providers
    disc = client.get("/api/onboarding/discover/production?provider=all")
    assert disc.status_code == 200
    disc_data = disc.json()
    assert disc_data["count"] >= 6
    providers_found = {r["provider"] for r in disc_data["recommendations"]}
    assert {"aws", "azure", "gcp"}.issubset(providers_found)
    assert any(r["template_id"] == "aws-rds" and r["pack_id"] == "aws-rds" for r in disc_data["recommendations"])
    assert any(r["template_id"] == "azure-postgresql" for r in disc_data["recommendations"])
    assert any(r["template_id"] == "gcp-cloud-sql" for r in disc_data["recommendations"])

    # 2. Batch render on staging automatically pauses alert rules
    sample_batch = disc_data["recommendations"][:2]
    render_resp = client.post(
        "/api/onboarding/batch/render",
        json={"instance_id": "staging", "resources": sample_batch},
    )
    assert render_resp.status_code == 200
    rendered = render_resp.json()
    assert rendered["dashboards_count"] == 2
    assert rendered["rules_count"] >= 4
    assert rendered["alerts_paused_by_env"] is True

    # 3. RBAC Layer 3 guardrail: Editor of 'checkout' cannot open batch PR containing 'billing'
    editor_hdr = {"X-Forwarded-Email": "sre.editor@acme.example.com"}
    cross_team = client.post(
        "/api/onboarding/batch/pr",
        headers=editor_hdr,
        json={
            "instance_id": "production",
            "resources": [
                {"service": "orders-db", "team": "checkout", "provider": "aws", "template_id": "aws-rds", "pack_id": "aws-rds"},
                {"service": "invoice-fn", "team": "billing", "provider": "aws", "template_id": "aws-lambda", "pack_id": "aws-lambda"},
            ],
        },
    )
    assert cross_team.status_code == 403

    # 4. Editor succeeds for their own team ('checkout')
    own_team = client.post(
        "/api/onboarding/batch/pr",
        headers=editor_hdr,
        json={
            "instance_id": "production",
            "resources": [
                {"service": "orders-db", "team": "checkout", "provider": "aws", "template_id": "aws-rds", "pack_id": "aws-rds"},
                {"service": "orders-api", "team": "checkout", "provider": "prometheus", "template_id": "k8s-workload", "pack_id": "kubernetes-cadvisor"},
            ],
        },
    )
    assert own_team.status_code == 200
    assert own_team.json()["pull_request"]["files_changed"] >= 6
    assert own_team.json()["batch"]["dashboards_count"] == 2
