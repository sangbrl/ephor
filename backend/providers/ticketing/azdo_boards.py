"""Azure Boards TicketingProvider."""

from __future__ import annotations

import os
from typing import Any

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
        seq = self._demo_seq()
        return {
            "provider": self.provider_name,
            "ticket_id": f"AB#{seq}",
            "ticket_url": f"https://dev.azure.com/{org}/{project}/_workitems/edit/{seq}",
            "simulated": self.demo_mode or not os.getenv("AZDO_PAT"),
        }
