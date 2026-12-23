"""Abstract contract for TicketingProviders (Jira, GitHub Issues, Azure Boards, ServiceNow)."""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from typing import Any


class TicketingProvider(ABC):
    provider_name: str = "base"

    def __init__(self, demo_mode: bool = True) -> None:
        self.demo_mode = demo_mode

    @abstractmethod
    def create_ticket(
        self,
        *,
        project: str,
        title: str,
        description: str,
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create an incident ticket and return {ticket_id, ticket_url, provider, simulated}."""

    def _demo_seq(self) -> int:
        return 1000 + (uuid.uuid4().int % 8999)
