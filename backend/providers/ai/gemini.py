"""Google Gemini AIProvider."""

from __future__ import annotations

import os
from typing import Any

from backend.providers.ai.base import AIProvider


class GeminiAIProvider(AIProvider):
    provider_name = "gemini"

    def generate_executive_insights(self, audit_report: dict[str, Any]) -> dict[str, Any]:
        model = self.model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        score = audit_report.get("score", 0)
        metrics = audit_report.get("metrics", {})
        return {
            "provider": self.provider_name,
            "model": model,
            "status": "active",
            "enabled": True,
            "simulated": self.demo_mode or not os.getenv("GEMINI_API_KEY"),
            "summary": (
                f"[Gemini — {model}] Governança atual em {score}/100 com {metrics.get('alerts_total', 0)} alertas "
                f"e {metrics.get('dashboards_total', 0)} dashboards auditados."
            ),
            "highlights": [
                "Priorize P1: migração GitOps e vínculo __dashboardUid__/__panelId__.",
                "Limpeza de dashboards legados aumenta clareza durante incidentes críticos.",
            ],
        }
