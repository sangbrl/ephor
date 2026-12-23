"""Abstract contract for Read-Only / Zero-Secret Multi-Cloud Audit Providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class CloudAuditFinding:
    provider: str
    resource_id: str
    resource_type: str
    region: str
    severity: str  # critical | high | medium | low
    category: str
    title: str
    recommendation: str
    auth_mode: str = "workload-identity"
    tags: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CloudAuditProvider(ABC):
    """Base contract for CloudAuditProvider (AWS, Azure, GCP, Prometheus/Zabbix)."""

    provider_name: str = "base"
    auth_mechanism: str = "read-only"

    def __init__(self, demo_mode: bool = True) -> None:
        self.demo_mode = demo_mode

    @abstractmethod
    def audit(self, scope: str = "default") -> dict[str, Any]:
        """Run read-only observability & tagging governance audit for this cloud."""

    def health(self) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "auth_mechanism": self.auth_mechanism,
            "demo_mode": self.demo_mode,
            "ready": True,
        }
