"""Jira TicketingProvider (supports DEMO_MODE and live Jira Cloud/Server REST API v3)."""

from __future__ import annotations

import base64
import os
from typing import Any

import httpx

from backend.providers.ticketing.base import TicketingProvider


class JiraTicketingProvider(TicketingProvider):
    provider_name = "jira"

    def create_ticket(
        self,
        *,
        project: str,
        title: str,
        description: str,
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        base_url = os.getenv("JIRA_URL", "https://acme.atlassian.net").rstrip("/")
        token = os.getenv("JIRA_API_TOKEN", "").strip()
        email = os.getenv("JIRA_EMAIL", "").strip()

        if self.demo_mode or not token or not email:
            seq = self._demo_seq()
            key = f"{project.upper()}-{seq}"
            return {
                "provider": self.provider_name,
                "ticket_id": key,
                "ticket_url": f"{base_url}/browse/{key}",
                "simulated": True,
            }

        auth_b64 = base64.b64encode(f"{email}:{token}".encode("utf-8")).decode("ascii")
        headers = {
            "Authorization": f"Basic {auth_b64}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        payload = {
            "fields": {
                "project": {"key": project.upper()},
                "summary": title,
                "issuetype": {"name": os.getenv("JIRA_ISSUE_TYPE", "Incident")},
                "labels": labels or [],
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": description}],
                        }
                    ],
                },
            }
        }
        with httpx.Client(timeout=15.0, headers=headers) as client:
            resp = client.post(f"{base_url}/rest/api/3/issue", json=payload)
            resp.raise_for_status()
            issue = resp.json()
            key = str(issue["key"])
            return {
                "provider": self.provider_name,
                "ticket_id": key,
                "ticket_url": f"{base_url}/browse/{key}",
                "simulated": False,
            }
