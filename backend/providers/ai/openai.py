"""OpenAI AIProvider (supports DEMO_MODE and live Chat Completions API)."""

from __future__ import annotations

import os
from typing import Any

import httpx

from backend.providers.ai.base import AIProvider


class OpenAIAIProvider(AIProvider):
    provider_name = "openai"

    def generate_executive_insights(self, audit_report: dict[str, Any]) -> dict[str, Any]:
        model = self.model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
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
                    f"[OpenAI — {model}] Score de governança em {score}/100. "
                    f"Foco imediato: GitOps nos dashboards ({metrics.get('dashboards_provisioned_pct', 0)}%) "
                    f"e vínculo de alertas ({metrics.get('alerts_linked_pct', 0)}%)."
                ),
                "highlights": [
                    "Adote remediação em lote via PR para reduzir drift operacional.",
                    "Padronize tags obrigatórias nos dashboards principais e herança em sub-dashboards.",
                ],
            }

        with httpx.Client(
            timeout=25.0,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        ) as client:
            resp = client.post(
                "https://api.openai.com/v1/chat/completions",
                json={
                    "model": model,
                    "messages": [
                        {
                            "role": "system",
                            "content": "You are an SRE governance advisor. Summarize Grafana audit results concisely.",
                        },
                        {
                            "role": "user",
                            "content": f"Score={score}/100, metrics={metrics}. Return 3 short executive bullet points.",
                        },
                    ],
                },
            )
            resp.raise_for_status()
            text = resp.json()["choices"][0]["message"]["content"].strip()
        return {
            "provider": self.provider_name,
            "model": model,
            "status": "active",
            "enabled": True,
            "simulated": False,
            "summary": text,
            "highlights": [line.strip("-• ") for line in text.splitlines() if line.strip()][:5],
        }
