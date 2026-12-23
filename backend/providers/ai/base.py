"""Abstract contract for optional AIProvider (Standby when disabled; supports Ollama, OpenAI, Gemini, Anthropic)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class AIProvider(ABC):
    provider_name: str = "disabled"

    def __init__(self, model: str = "", demo_mode: bool = True) -> None:
        self.model = model
        self.demo_mode = demo_mode

    @abstractmethod
    def generate_executive_insights(self, audit_report: dict[str, Any]) -> dict[str, Any]:
        """Generate concise executive insights from a governance audit report."""


class StandbyAIProvider(AIProvider):
    """Graceful standby provider when AI is disabled."""

    provider_name = "disabled"

    def generate_executive_insights(self, audit_report: dict[str, Any]) -> dict[str, Any]:
        return {
            "provider": "disabled",
            "status": "standby",
            "enabled": False,
            "summary": (
                "AI Executive Insights está em modo Standby (opcional). "
                "Configure EPHOR_AI_PROVIDER=ollama (100% local), openai, gemini ou anthropic para ativar."
            ),
            "highlights": [],
        }
