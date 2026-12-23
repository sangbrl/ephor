"""GitHub Issues TicketingProvider."""

from __future__ import annotations

import os
from typing import Any

import httpx

from backend.providers.ticketing.base import TicketingProvider


class GitHubIssuesTicketingProvider(TicketingProvider):
    provider_name = "github_issues"

    def create_ticket(
        self,
        *,
        project: str,
        title: str,
        description: str,
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        token = os.getenv("GITHUB_TOKEN", "").strip()
        repo = project if "/" in project else os.getenv("GITHUB_ISSUES_REPO", "acme-cloud/incidents")
        if self.demo_mode or not token:
            seq = self._demo_seq()
            return {
                "provider": self.provider_name,
                "ticket_id": f"GH-{seq}",
                "ticket_url": f"https://github.com/{repo}/issues/{seq}",
                "simulated": True,
            }

        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        }
        with httpx.Client(timeout=15.0, headers=headers) as client:
            resp = client.post(
                f"https://api.github.com/repos/{repo}/issues",
                json={"title": title, "body": description, "labels": labels or []},
            )
            resp.raise_for_status()
            issue = resp.json()
            return {
                "provider": self.provider_name,
                "ticket_id": f"GH-{issue['number']}",
                "ticket_url": str(issue["html_url"]),
                "simulated": False,
            }
