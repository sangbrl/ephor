"""Azure Boards TicketingProvider (Work Items REST API v7.1 via httpx)."""

from __future__ import annotations

import base64
import os
from typing import Any

import httpx

from backend.providers.ticketing.base import TicketingProvider


class AzureBoardsTicketingProvider(TicketingProvider):
    provider_name = "azdo_boards"

    def create_ticket(
        self,
        *,
        project: str,
        title: str,
        description: str,
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        org = os.getenv("AZDO_ORG", "acme-org").strip()
        proj = project.strip() or os.getenv("AZDO_PROJECT", "observability").strip()
        pat = os.getenv("AZDO_PAT", "").strip()
        work_item_type = os.getenv("AZDO_WORK_ITEM_TYPE", "Issue").strip()

        if self.demo_mode or not pat:
            seq = self._demo_seq()
            return {
                "provider": self.provider_name,
                "ticket_id": f"AB#{seq}",
                "ticket_url": f"https://dev.azure.com/{org}/{proj}/_workitems/edit/{seq}",
                "simulated": True,
            }

        auth_b64 = base64.b64encode(f":{pat}".encode("utf-8")).decode("ascii")
        headers = {
            "Authorization": f"Basic {auth_b64}",
            "Content-Type": "application/json-patch+json",
            "Accept": "application/json",
        }
        patch_ops: list[dict[str, Any]] = [
            {"op": "add", "path": "/fields/System.Title", "value": title},
            {"op": "add", "path": "/fields/System.Description", "value": description},
        ]
        if labels:
            patch_ops.append({"op": "add", "path": "/fields/System.Tags", "value": "; ".join(labels)})

        url = f"https://dev.azure.com/{org}/{proj}/_apis/wit/workitems/${work_item_type}"
        with httpx.Client(timeout=15.0, headers=headers) as client:
            resp = client.post(url, params={"api-version": "7.1"}, json=patch_ops)
            resp.raise_for_status()
            data = resp.json()
            wi_id = int(data["id"])
            web_url = (
                data.get("_links", {}).get("html", {}).get("href")
                or f"https://dev.azure.com/{org}/{proj}/_workitems/edit/{wi_id}"
            )
            return {
                "provider": self.provider_name,
                "ticket_id": f"AB#{wi_id}",
                "ticket_url": web_url,
                "simulated": False,
            }
