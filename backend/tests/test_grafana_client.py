"""Unit tests for real GrafanaClient (HTTP API) and local Git manifest loader."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import yaml

from backend.core.auditor import evaluate_governance
from backend.core.config import GrafanaInstance
from backend.core.drift import compute_drift
from backend.core.grafana_client import GrafanaClient, load_git_manifests
from backend.providers.secrets.env import EnvSecretProvider


def _mock_grafana_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/search":
            return httpx.Response(
                200,
                json=[
                    {"uid": "dash-main", "title": "Orders API — Golden Signals", "folderTitle": "Checkout", "tags": ["team:checkout", "env:production"]},
                    {"uid": "dash-sub", "title": "Orders API — Detailed View", "folderTitle": "Checkout", "tags": []},
                ],
            )
        if path == "/api/dashboards/uid/dash-main":
            return httpx.Response(
                200,
                json={
                    "meta": {"provisioned": True, "provenance": "file", "folderTitle": "Checkout"},
                    "dashboard": {
                        "uid": "dash-main",
                        "title": "Orders API — Golden Signals",
                        "version": 3,
                        "tags": ["team:checkout", "env:production"],
                        "links": [{"title": "Detailed View", "url": "/d/dash-sub"}],
                    },
                },
            )
        if path == "/api/dashboards/uid/dash-sub":
            return httpx.Response(
                200,
                json={
                    "meta": {"provisioned": False, "provenance": "", "folderTitle": "Checkout"},
                    "dashboard": {"uid": "dash-sub", "title": "Orders API — Detailed View", "version": 1, "tags": []},
                },
            )
        if path == "/api/v1/provisioning/alert-rules":
            return httpx.Response(
                200,
                json=[
                    {
                        "uid": "alr-1",
                        "title": "Orders API 5xx",
                        "provenance": "file",
                        "isPaused": False,
                        "annotations": {"__dashboardUid__": "dash-main", "__panelId__": "2"},
                        "labels": {"team": "checkout", "severity": "critical"},
                    }
                ],
            )
        if path == "/api/v1/provisioning/policies":
            return httpx.Response(
                200,
                json={
                    "receiver": "ephor-default",
                    "routes": [{"receiver": "ephor-checkout", "object_matchers": [["team", "=", "checkout"]]}],
                },
            )
        if path == "/api/teams/search":
            return httpx.Response(
                200,
                json={"teams": [{"id": 7, "name": "Checkout SRE"}, {"id": 8, "name": "Payments Core"}]},
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_grafana_client_live_audit_teams_and_git_drift(tmp_path: Path) -> None:
    # Prepare local Git manifests
    (tmp_path / "dashboards").mkdir()
    (tmp_path / "dashboards" / "orders.json").write_text(
        json.dumps({"uid": "dash-main", "title": "Orders API — Golden Signals", "tags": ["team:checkout", "env:production"], "version": 3}),
        encoding="utf-8",
    )
    (tmp_path / "alerting").mkdir()
    (tmp_path / "alerting" / "orders.yaml").write_text(
        yaml.safe_dump({"apiVersion": 1, "groups": [{"name": "g1", "rules": [{"uid": "alr-1", "title": "Orders API 5xx", "isPaused": False}]}]}),
        encoding="utf-8",
    )

    inst = GrafanaInstance(id="prod-real", name="Real Prod", url="https://grafana.real.example")
    client = GrafanaClient(inst, EnvSecretProvider(), transport=_mock_grafana_transport())

    state = client.fetch_live_state(git_repo_dir=str(tmp_path))
    assert len(state["dashboards"]) == 2
    assert len(state["alerts"]) == 1
    assert len(state["git_dashboards"]) == 1
    assert len(state["git_alerts"]) == 1

    report = evaluate_governance(inst.id, state["dashboards"], state["alerts"], state["notification_policies"])
    assert report["metrics"]["primary_dashboards"] == 1
    assert report["metrics"]["subdashboards_total"] == 1
    assert report["metrics"]["notification_policy_nodes"] == 2

    drift = compute_drift(
        inst.id,
        git_dashboards=state["git_dashboards"],
        live_dashboards=state["dashboards"],
        git_alerts=state["git_alerts"],
        live_alerts=state["alerts"],
    )
    assert drift["summary"]["unmanaged_in_grafana"] == 1

    teams = client.fetch_teams()
    assert [t["slug"] for t in teams] == ["checkout-sre", "payments-core"]

    gd, ga = load_git_manifests(str(tmp_path))
    assert len(gd) == 1 and len(ga) == 1
