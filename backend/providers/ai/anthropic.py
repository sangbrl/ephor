"""Anthropic Claude AIProvider (supports DEMO_MODE and live Messages API)."""

from __future__ import annotations

import os
from typing import Any

import httpx

from backend.providers.ai.base import AIProvider


class AnthropicAIProvider(AIProvider):
    provider_name = "anthropic"

    def generate_executive_insights(self, audit_report: dict[str, Any]) -> dict[str, Any]:
        model = self.model or os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-latest")
        api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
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
                    f"[Anthropic — {model}] Score {score}/100. Consolidate "
                    f"{metrics.get('subdashboards_total', 0)} linked sub-dashboards under parent tag inheritance and close provenance gaps."
                ),
                "highlights": [
                    "Run the blocking `ephor lint` check in CI to prevent governance score regression.",
                    "Review paused alerts in production to eliminate monitoring blind spots.",
                ],
            }

        with httpx.Client(
            timeout=25.0,
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
        ) as client:
            resp = client.post(
                "https://api.anthropic.com/v1/messages",
                json={
                    "model": model,
                    "max_tokens": 350,
                    "messages": [
                        {
                            "role": "user",
                            "content": f"Summarize this Grafana governance audit in 3 concise bullets: score={score}/100, metrics={metrics}.",
                        }
                    ],
                },
            )
            resp.raise_for_status()
            blocks = resp.json().get("content") or []
            text = blocks[0].get("text", "").strip() if blocks else ""
        return {
            "provider": self.provider_name,
            "model": model,
            "status": "active",
            "enabled": True,
            "simulated": False,
            "summary": text,
            "highlights": [line.strip("-• ") for line in text.splitlines() if line.strip()][:5],
        }
