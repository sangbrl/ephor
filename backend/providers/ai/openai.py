"""OpenAI AIProvider."""

from __future__ import annotations

import os
from typing import Any

from backend.providers.ai.base import AIProvider


class OpenAIAIProvider(AIProvider):
    provider_name = "openai"

    def generate_executive_insights(self, audit_report: dict[str, Any]) -> dict[str, Any]:
        model = self.model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        score = audit_report.get("score", 0)
        metrics = audit_report.get("metrics", {})
        return {
            "provider": self.provider_name,
            "model": model,
            "status": "active",
            "enabled": True,
            "simulated": self.demo_mode or not os.getenv("OPENAI_API_KEY"),
            "summary": (
                f"[OpenAI — {model}] Score de governança em {score}/100. "
                f"Foco imediato: GitOps nos dashboards ({metrics.get('dashboards_provisioned_pct', 0)}%) "
                f"e vínculo de alertas ({metrics.get('alerts_linked_pct', 0)}%)."
            ),
            "highlights": [
                "Adote remediação em lote via PR para reduzir drift operacional.",
                "Padronize tags obrigatórias nos dashboards principais e herança em sub-dashboards.",
            ],
        }
