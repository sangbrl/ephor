"""ServiceNow Incident TicketingProvider (supports DEMO_MODE and live Table API)."""

from __future__ import annotations

import os
from typing import Any

import httpx

from backend.providers.ticketing.base import TicketingProvider


class ServiceNowTicketingProvider(TicketingProvider):
    provider_name = "servicenow"

    def create_ticket(
        self,
        *,
        project: str,
        title: str,
        description: str,
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        instance = os.getenv("SERVICENOW_INSTANCE", "https://acme.service-now.com").rstrip("/")
        token = os.getenv("SERVICENOW_TOKEN", "").strip()

        if self.demo_mode or not token:
            seq = self._demo_seq()
            inc = f"INC00{seq}"
            return {
                "provider": self.provider_name,
                "ticket_id": inc,
                "ticket_url": f"{instance}/nav_to.do?uri=incident.do?sysparm_query=number={inc}",
                "simulated": True,
            }

        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        payload = {
            "short_description": title,
            "description": description,
            "assignment_group": project,
            "category": "Monitoring",
        }
        with httpx.Client(timeout=15.0, headers=headers) as client:
            resp = client.post(f"{instance}/api/now/table/incident", json=payload)
            resp.raise_for_status()
            res = resp.json().get("result") or {}
            inc = str(res.get("number") or "INC000000")
            return {
                "provider": self.provider_name,
                "ticket_id": inc,
                "ticket_url": f"{instance}/nav_to.do?uri=incident.do?sysparm_query=number={inc}",
                "simulated": False,
            }
