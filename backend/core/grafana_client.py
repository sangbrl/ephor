"""Real Grafana HTTP API client for DEMO_MODE=false (read-only audit, teams sync, and drift)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import yaml

from backend.core.config import GrafanaInstance
from backend.providers.secrets.base import SecretProvider


class GrafanaClient:
    """Read-only HTTP client for native Grafana APIs (Dashboards, Alerting Provisioning, Policies, Teams)."""

    def __init__(
        self,
        instance: GrafanaInstance,
        secret_provider: SecretProvider,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.instance = instance
        self.base_url = instance.url.rstrip("/")
        self.token = secret_provider.get_secret(instance.api_token_env, "").strip()
        self.timeout = timeout
        self.transport = transport

    def _client(self) -> httpx.Client:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return httpx.Client(
            base_url=self.base_url,
            headers=headers,
            timeout=self.timeout,
            transport=self.transport,
        )

    def fetch_dashboards(self, limit: int = 500) -> list[dict[str, Any]]:
        """Fetch dashboards via /api/search and enrich with /api/dashboards/uid/{uid} metadata."""
        with self._client() as client:
            resp = client.get("/api/search", params={"type": "dash-db", "limit": limit})
            resp.raise_for_status()
            items = resp.json() or []
            dashboards: list[dict[str, Any]] = []
            for item in items:
                uid = item.get("uid", "")
                if not uid:
                    continue
                detail: dict[str, Any] = {}
                try:
                    d_resp = client.get(f"/api/dashboards/uid/{uid}")
                    if d_resp.status_code == 200:
                        detail = d_resp.json() or {}
                except httpx.HTTPError:
                    detail = {}

                meta = detail.get("meta") or {}
                dash_body = detail.get("dashboard") or {}
                dashboards.append(
                    {
                        "uid": uid,
                        "title": item.get("title") or dash_body.get("title") or uid,
                        "folderTitle": item.get("folderTitle") or meta.get("folderTitle") or "General",
                        "tags": list(item.get("tags") or dash_body.get("tags") or []),
                        "provisioned": bool(meta.get("provisioned")),
                        "provenance": str(meta.get("provenance") or ("file" if meta.get("provisioned") else "")),
                        "version": int(dash_body.get("version") or 1),
                        "links": list(dash_body.get("links") or []),
                    }
                )
            return dashboards

    def fetch_alert_rules(self) -> list[dict[str, Any]]:
        """Fetch Grafana Unified Alerting rules via /api/v1/provisioning/alert-rules."""
        with self._client() as client:
            resp = client.get("/api/v1/provisioning/alert-rules")
            resp.raise_for_status()
            raw_rules = resp.json() or []
            rules: list[dict[str, Any]] = []
            for r in raw_rules:
                rules.append(
                    {
                        "uid": str(r.get("uid") or ""),
                        "title": str(r.get("title") or "Unnamed Alert"),
                        "provenance": str(r.get("provenance") or ""),
                        "isPaused": bool(r.get("isPaused", False)),
                        "annotations": dict(r.get("annotations") or {}),
                        "labels": dict(r.get("labels") or {}),
                    }
                )
            return rules

    def fetch_notification_policies(self) -> dict[str, Any]:
        """Fetch Notification Policy tree via /api/v1/provisioning/policies."""
        with self._client() as client:
            resp = client.get("/api/v1/provisioning/policies")
            resp.raise_for_status()
            return dict(resp.json() or {})

    def fetch_teams(self) -> list[dict[str, Any]]:
        """Fetch Grafana Teams for dynamic Squad Route Catalog synchronization."""
        with self._client() as client:
            resp = client.get("/api/teams/search", params={"perpage": 200})
            resp.raise_for_status()
            body = resp.json() or {}
            teams = body.get("teams") if isinstance(body, dict) else body
            result: list[dict[str, Any]] = []
            for t in teams or []:
                name = str(t.get("name") or "").strip()
                if not name:
                    continue
                slug = "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-")
                result.append(
                    {
                        "grafana_team_id": str(t.get("id") or ""),
                        "name": name,
                        "slug": slug,
                    }
                )
            return result

    def fetch_live_state(self, git_repo_dir: str = "") -> dict[str, Any]:
        """Collect complete live Grafana state + optional local Git manifests for Drift Detection."""
        dashboards = self.fetch_dashboards()
        alerts = self.fetch_alert_rules()
        policies = self.fetch_notification_policies()
        git_dashboards, git_alerts = load_git_manifests(git_repo_dir)
        return {
            "instance_id": self.instance.id,
            "dashboards": dashboards,
            "git_dashboards": git_dashboards,
            "alerts": alerts,
            "git_alerts": git_alerts,
            "notification_policies": policies,
        }


def load_git_manifests(repo_dir: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load desired-state Grafana dashboards (JSON) and alerting rules (YAML) from a local Git checkout."""
    if not repo_dir:
        return [], []
    base = Path(repo_dir)
    if not base.is_dir():
        return [], []

    git_dashboards: list[dict[str, Any]] = []
    dash_dir = base / "dashboards"
    if dash_dir.is_dir():
        for path in sorted(dash_dir.rglob("*.json")):
            try:
                raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except Exception:
                continue
            if isinstance(raw, dict) and raw.get("uid"):
                git_dashboards.append(
                    {
                        "uid": raw["uid"],
                        "title": raw.get("title", raw["uid"]),
                        "tags": list(raw.get("tags") or []),
                        "version": raw.get("version"),
                        "provisioned": True,
                        "provenance": "file",
                    }
                )

    git_alerts: list[dict[str, Any]] = []
    alert_dir = base / "alerting"
    if alert_dir.is_dir():
        for path in sorted(alert_dir.rglob("*.y*ml")):
            try:
                raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except Exception:
                continue
            for group in raw.get("groups") or []:
                for rule in group.get("rules") or []:
                    if rule.get("uid"):
                        git_alerts.append(
                            {
                                "uid": rule["uid"],
                                "title": rule.get("title", rule["uid"]),
                                "isPaused": bool(rule.get("isPaused", False)),
                                "provenance": "file",
                            }
                        )

    return git_dashboards, git_alerts
