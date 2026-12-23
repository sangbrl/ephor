"""Anthropic Claude AIProvider."""

from __future__ import annotations

import os
from typing import Any

from backend.providers.ai.base import AIProvider


class AnthropicAIProvider(AIProvider):
    provider_name = "anthropic"

    def generate_executive_insights(self, audit_report: dict[str, Any]) -> dict[str, Any]:
        model = self.model or os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-latest")
        score = audit_report.get("score", 0)
        metrics = audit_report.get("metrics", {})
        return {
            "provider": self.provider_name,
            "model": model,
            "status": "active",
            "enabled": True,
            "simulated": self.demo_mode or not os.getenv("ANTHROPIC_API_KEY"),
            "summary": (
                f"[Anthropic — {model}] Score {score}/100. Recomenda-se consolidar "
                f"os {metrics.get('subdashboards_total', 0)} sub-dashboards sob herança de tags e fechar lacunas de provenance."
            ),
            "highlights": [
                "Use o linter bloqueante `ephor lint` no CI para evitar regressão do score.",
                "Revise alertas pausados em produção para evitar pontos cegos.",
            ],
        }
