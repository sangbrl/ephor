# Contributing to Ephor

Thank you for contributing to **Ephor** (Apache 2.0)!

## Architecture: How to Add a New Adapter in 1 File

Ephor keeps its core decoupled from external vendors through **6 abstract contracts** under `backend/providers/`:

| Contract | Directory | Base Class |
| :--- | :--- | :--- |
| Multi-Cloud Audit | `backend/providers/cloud/` | `CloudAuditProvider` |
| GitOps Pull Requests | `backend/providers/git/` | `GitProvider` |
| Incident Notifications | `backend/providers/notify/` | `NotificationProvider` |
| Incident Ticketing | `backend/providers/ticketing/` | `TicketingProvider` |
| Secrets Retrieval | `backend/providers/secrets/` | `SecretProvider` |
| Executive AI Insights | `backend/providers/ai/` | `AIProvider` |

### Adding a New Adapter (Example: PagerDuty NotificationProvider)

1. Create `backend/providers/notify/pagerduty.py`:
```python
from typing import Any
from backend.providers.notify.base import NotificationProvider

class PagerDutyNotificationProvider(NotificationProvider):
    provider_name = "pagerduty"

    def send(self, *, title: str, message: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.target:
            self.validate_target_url(resolve_dns=not self.demo_mode)
        if self.demo_mode or not self.target:
            return {"provider": self.provider_name, "delivered": True, "simulated": True, "title": title}
        # Perform HTTPS POST with httpx
        ...
```
2. Export it in `backend/providers/notify/__init__.py` and register it in `backend/providers/registry.py`.
3. Add unit tests under `backend/tests/` and run:
```bash
ruff check backend/
pytest -v
```

## Clean-Room & Security Rules

- Never commit corporate URLs, real credentials, internal subscription IDs, or proprietary dashboards.
- All outbound URL inputs must pass `validate_webhook_url()` (Anti-SSRF).
- All webhook authentication must be fail-closed with `hmac.compare_digest()`.
- Keep the frontend 100% offline/local (zero external CDN links).

## Branch Workflow

- `test` — Active development & integration testing
- `staging` — Pre-release validation
- `main` — Production / release branch
