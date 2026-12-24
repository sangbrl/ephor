"""Live-mode (DEMO_MODE=false) tests for multi-channel incident dispatch and live provider REST APIs."""

from __future__ import annotations

import base64
from typing import Any

import httpx

from backend.core.db import Database
from backend.core.incidents import IncidentService
from backend.providers.cloud.azure import AzureAuditProvider
from backend.providers.cloud.gcp import GCPAuditProvider
from backend.providers.git.azdo import AzureDevOpsGitProvider
from backend.providers.git.bitbucket import BitbucketGitProvider
from backend.providers.secrets.azure_kv import AzureKeyVaultProvider
from backend.providers.secrets.gcp_sm import GCPSecretManagerProvider
from backend.providers.ticketing.azdo_boards import AzureBoardsTicketingProvider


def test_phase1_multichannel_per_team_dispatch_and_error_isolation() -> None:
    db = Database("sqlite:///:memory:")
    svc = IncidentService(db, default_cooldown_seconds=300)
    svc.upsert_route(
        instance_id="production",
        team_slug="payments",
        team_name="Payments",
        slack_webhook="https://hooks.slack.com/services/T1/B1/SECRET1",
        teams_webhook="https://outlook.office.com/webhook/T2/SECRET2",
        discord_webhook="https://discord.com/api/webhooks/123/SECRET3",
        telegram_chat_id="-100999888",
        ticketing_project="PAY",
    )

    dispatched: list[tuple[str, str, str]] = []

    class _FakeChannelProvider:
        def __init__(self, channel: str, target: str) -> None:
            self.channel = channel
            self.target = target

        def send(self, *, title: str, message: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
            if self.channel == "teams":
                raise RuntimeError("Simulated Teams transient error")
            dispatched.append((self.channel, self.target, title))
            return {"provider": self.channel, "delivered": True, "simulated": False}

    result = svc.process_grafana_webhook(
        "production",
        {
            "status": "firing",
            "alerts": [
                {
                    "status": "firing",
                    "fingerprint": "fp-live-dispatch-1",
                    "labels": {"alertname": "Checkout 5xx Spike", "team": "payments", "severity": "critical"},
                    "annotations": {"summary": "Error rate > 5%"},
                }
            ],
        },
        notifier_factory=lambda ch, target: _FakeChannelProvider(ch, target),
    )

    # 3 succeeded (slack, telegram, discord) and 1 isolated failure (teams)
    assert result["notified_count"] == 3
    assert len(result["delivery_errors"]) == 1
    assert result["delivery_errors"][0]["channel"] == "teams"
    assert ("slack", "https://hooks.slack.com/services/T1/B1/SECRET1", "[CRITICAL] Checkout 5xx Spike") in dispatched
    assert ("discord", "https://discord.com/api/webhooks/123/SECRET3", "[CRITICAL] Checkout 5xx Spike") in dispatched
    assert ("telegram", "-100999888", "[CRITICAL] Checkout 5xx Spike") in dispatched


def _patch_httpx_client(monkeypatch, handler) -> None:
    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    def _mock_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", _mock_client)


def test_phase2_live_azdo_bitbucket_and_boards(monkeypatch) -> None:
    monkeypatch.setenv("AZDO_ORG", "acme")
    monkeypatch.setenv("AZDO_PROJECT", "obs")
    monkeypatch.setenv("AZDO_PAT", "fake-pat")
    monkeypatch.setenv("BITBUCKET_TOKEN", "fake-bb-token")

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "dev.azure.com" in url and "/refs" in url:
            return httpx.Response(200, json={"value": [{"objectId": "abc123def456"}]})
        if "dev.azure.com" in url and "/pushes" in url:
            return httpx.Response(201, json={"pushId": 10})
        if "dev.azure.com" in url and "/pullrequests" in url:
            return httpx.Response(
                201,
                json={
                    "pullRequestId": 77,
                    "_links": {"web": {"href": "https://dev.azure.com/acme/obs/_git/repo/pullrequest/77"}},
                },
            )
        if "dev.azure.com" in url and "/workitems/" in url:
            return httpx.Response(
                200,
                json={"id": 404, "_links": {"html": {"href": "https://dev.azure.com/acme/obs/_workitems/edit/404"}}},
            )
        if "api.bitbucket.org" in url and url.endswith("/src"):
            return httpx.Response(201, json={"ok": True})
        if "api.bitbucket.org" in url and url.endswith("/pullrequests"):
            return httpx.Response(
                201,
                json={"id": 88, "links": {"html": {"href": "https://bitbucket.org/acme/obs/pull-requests/88"}}},
            )
        return httpx.Response(404)

    _patch_httpx_client(monkeypatch, handler)

    azdo_pr = AzureDevOpsGitProvider(demo_mode=False).create_pull_request(
        repo="acme/obs",
        base_branch="main",
        branch_name="ephor/test",
        title="feat: onboard",
        description="desc",
        files={"dashboards/a.json": "{}"},
    )
    assert azdo_pr.simulated is False
    assert azdo_pr.pr_number == 77

    bb_pr = BitbucketGitProvider(demo_mode=False).create_pull_request(
        repo="acme/obs",
        base_branch="main",
        branch_name="ephor/test",
        title="feat: onboard",
        description="desc",
        files={"dashboards/a.json": "{}"},
    )
    assert bb_pr.simulated is False
    assert bb_pr.pr_number == 88

    board_ticket = AzureBoardsTicketingProvider(demo_mode=False).create_ticket(
        project="obs",
        title="High 5xx",
        description="Alert firing",
        labels=["payments", "critical"],
    )
    assert board_ticket["simulated"] is False
    assert board_ticket["ticket_id"] == "AB#404"


def test_phase2_live_azure_and_gcp_secrets_and_cloud_audits(monkeypatch) -> None:
    monkeypatch.setenv("AZURE_KEYVAULT_URL", "https://ephor-kv.vault.azure.net")
    monkeypatch.setenv("AZURE_KEYVAULT_TOKEN", "az-token")
    monkeypatch.setenv("AZURE_ACCESS_TOKEN", "az-token")
    monkeypatch.setenv("AZURE_SUBSCRIPTION_ID", "sub-123")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "gcp-prod")
    monkeypatch.setenv("GCP_ACCESS_TOKEN", "gcp-token")

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "ephor-kv.vault.azure.net/secrets/GRAFANA-API-TOKEN" in url:
            return httpx.Response(200, json={"value": "kv-secret-value"})
        if "secretmanager.googleapis.com" in url:
            encoded = base64.b64encode(b"gcp-secret-value").decode("ascii")
            return httpx.Response(200, json={"payload": {"data": encoded}})
        if "management.azure.com" in url and "/resources" in url:
            return httpx.Response(
                200,
                json={"value": [{"id": "/sub/1/rg/a", "name": "pg-1", "type": "Microsoft.DB", "location": "eastus", "tags": {}}]},
            )
        if "management.azure.com" in url and "metricAlerts" in url:
            return httpx.Response(
                200,
                json={"value": [{"id": "/sub/1/alert/1", "name": "cpu-alert", "location": "global", "properties": {"enabled": False, "actions": []}}]},
            )
        if "monitoring.googleapis.com" in url and "alertPolicies" in url:
            return httpx.Response(
                200,
                json={"alertPolicies": [{"name": "projects/gcp-prod/alertPolicies/1", "displayName": "SQL Disk", "enabled": True, "notificationChannels": []}]},
            )
        return httpx.Response(404)

    _patch_httpx_client(monkeypatch, handler)

    assert AzureKeyVaultProvider().get_secret("GRAFANA_API_TOKEN") == "kv-secret-value"
    assert GCPSecretManagerProvider().get_secret("GRAFANA_API_TOKEN") == "gcp-secret-value"

    az_audit = AzureAuditProvider(demo_mode=False).audit("production")
    assert az_audit["resources_scanned"] == 2
    assert len(az_audit["findings"]) == 2

    gcp_audit = GCPAuditProvider(demo_mode=False).audit("production")
    assert gcp_audit["resources_scanned"] == 1
    assert len(gcp_audit["findings"]) == 1
