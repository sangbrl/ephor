"""Comprehensive tests for all 41 provider dashboard templates across AWS, Azure, GCP, Prometheus/K8s, and Zabbix."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.core.config import GrafanaInstance, Settings
from backend.core.renderer import render_service
from backend.core.templates import get_dashboard_template, list_dashboard_templates


def test_all_provider_templates_loaded_and_balanced() -> None:
    templates = list_dashboard_templates()
    assert len(templates) == 41

    counts: dict[str, int] = {}
    for tpl in templates:
        counts[tpl["provider"]] = counts.get(tpl["provider"], 0) + 1

    assert counts == {
        "aws": 10,
        "azure": 10,
        "gcp": 8,
        "prometheus": 10,
        "zabbix": 3,
    }


def test_every_template_renders_valid_enriched_schema42_dashboard() -> None:
    inst = GrafanaInstance(id="production", name="Prod", environment="production")
    for tpl in list_dashboard_templates():
        rendered = render_service(
            {
                "service": f"{tpl['id']}-svc",
                "team": "platform-sre",
                "template": tpl["id"],
            },
            inst,
        )
        dash = rendered["dashboard"]
        assert dash["schemaVersion"] == 42
        assert dash["editable"] is True
        assert f"template:{tpl['id']}" in dash["tags"]

        panels = dash["panels"]
        assert len(panels) == 8, f"Template {tpl['id']} must have 8 panels (4 stat + 4 timeseries)"
        stats = [p for p in panels if p["type"] == "stat"]
        charts = [p for p in panels if p["type"] == "timeseries"]
        assert len(stats) == 4
        assert len(charts) == 4

        # Verify 24-column Grafana grid coverage without gaps
        assert sum(p["gridPos"]["w"] for p in stats) == 24
        assert sum(p["gridPos"]["w"] for p in charts[:2]) == 24
        assert sum(p["gridPos"]["w"] for p in charts[2:]) == 24

        # Verify default alerts bind to valid timeseries panels (5..8)
        rules = rendered["alerting"]["groups"][0]["rules"]
        assert len(rules) >= 1
        for rule in rules:
            pid = int(rule["annotations"]["__panelId__"])
            assert 5 <= pid <= 8, f"Template {tpl['id']} alert must bind to timeseries panel 5..8"
            assert rule["annotations"]["__dashboardUid__"] == rendered["dashboard_uid"]


def test_templates_api_endpoints() -> None:
    client = TestClient(create_app(Settings(demo_mode=True, database_url="sqlite:///:memory:")))

    all_resp = client.get("/api/templates")
    assert all_resp.status_code == 200
    body = all_resp.json()
    assert body["count"] == 41
    assert body["by_provider"]["aws"] == 10

    aws_resp = client.get("/api/templates?provider=aws")
    assert aws_resp.status_code == 200
    assert aws_resp.json()["count"] == 10

    one_resp = client.get("/api/templates/aws-rds")
    assert one_resp.status_code == 200
    assert one_resp.json()["template"]["id"] == "aws-rds"
    assert get_dashboard_template("azure-aks") is not None

    missing = client.get("/api/templates/nonexistent-tpl")
    assert missing.status_code == 404
