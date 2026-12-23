"""Ollama 100% Local AIProvider."""

from __future__ import annotations

import os
from typing import Any

import httpx

from backend.providers.ai.base import AIProvider


class OllamaAIProvider(AIProvider):
    provider_name = "ollama"

    def generate_executive_insights(self, audit_report: dict[str, Any]) -> dict[str, Any]:
        base_url = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
        model = self.model or os.getenv("OLLAMA_MODEL", "llama3.1:8b")
        score = audit_report.get("score", 0)
        metrics = audit_report.get("metrics", {})

        if self.demo_mode:
            return {
                "provider": self.provider_name,
                "model": model,
                "status": "active",
                "enabled": True,
                "summary": (
                    f"[Ollama Local — {model}] Current governance score: {score}/100. Prioritize migrating "
                    f"{metrics.get('dashboards_total', 0) - metrics.get('dashboards_provisioned', 0)} manual dashboards "
                    f"to GitOps and linking alert rules via __dashboardUid__ to raise the score above 85."
                ),
                "highlights": [
                    f"Dashboard GitOps coverage is at {metrics.get('dashboards_provisioned_pct', 0)}%.",
                    f"{metrics.get('dashboards_legacy', 0)} legacy dashboards flagged for safe archiving.",
                    "100% local inference with zero data sent to external APIs.",
                ],
            }

        prompt = (
            f"Summarize this Grafana governance audit in 3 concise bullet points for an SRE director: "
            f"score={score}/100, metrics={metrics}."
        )
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                f"{base_url}/api/generate",
                json={"model": model, "prompt": prompt, "stream": False},
            )
            resp.raise_for_status()
            text = resp.json().get("response", "").strip()
        return {
            "provider": self.provider_name,
            "model": model,
            "status": "active",
            "enabled": True,
            "summary": text,
            "highlights": [line.strip("-• ") for line in text.splitlines() if line.strip()][:5],
        }
