"""Google Gemini AIProvider (supports DEMO_MODE and live Generative Language API)."""

from __future__ import annotations

import os
from typing import Any

import httpx

from backend.providers.ai.base import AIProvider


class GeminiAIProvider(AIProvider):
    provider_name = "gemini"

    def generate_executive_insights(self, audit_report: dict[str, Any]) -> dict[str, Any]:
        model = self.model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        score = audit_report.get("score", 0)
        metrics = audit_report.get("metrics", {})

        if self.demo_mode or not api_key:
            return {
                "provider": self.provider_name,
                "model": model,
                "status": "active",
                "enabled": True,
                "simulated": True,
                "summary": (
                    f"[Gemini — {model}] Current governance score is {score}/100 across {metrics.get('alerts_total', 0)} alert rules "
                    f"and {metrics.get('dashboards_total', 0)} audited dashboards."
                ),
                "highlights": [
                    "Prioritize P1 items: GitOps migration and __dashboardUid__/__panelId__ binding.",
                    "Archiving legacy dashboards improves clarity during critical incidents.",
                ],
            }

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(
                url,
                params={"key": api_key},
                json={
                    "contents": [
                        {
                            "parts": [
                                {
                                    "text": (
                                        f"Summarize this Grafana governance audit in 3 concise bullet points: "
                                        f"score={score}/100, metrics={metrics}."
                                    )
                                }
                            ]
                        }
                    ]
                },
            )
            resp.raise_for_status()
            candidates = resp.json().get("candidates") or []
            parts = candidates[0]["content"]["parts"] if candidates else []
            text = parts[0].get("text", "").strip() if parts else ""
        return {
            "provider": self.provider_name,
            "model": model,
            "status": "active",
            "enabled": True,
            "simulated": False,
            "summary": text,
            "highlights": [line.strip("-•* ") for line in text.splitlines() if line.strip()][:5],
        }
