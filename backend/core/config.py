"""Application configuration and multi-instance loader for Ephor."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT_DIR = Path(__file__).resolve().parents[2]


@dataclass
class InstanceBranding:
    primary_color: str = "#2563eb"
    accent_color: str = "#0ea5e9"
    badge: str = "PROD"
    logo_text: str = "GRAFANA"


@dataclass
class GrafanaInstance:
    id: str
    name: str
    environment: str = "production"
    url: str = "https://grafana.example.com"
    api_token_env: str = "GRAFANA_API_TOKEN"
    default_folder: str = "General"
    git_repo: str = "org/observability"
    git_branch: str = "main"
    branding: InstanceBranding = field(default_factory=InstanceBranding)
    allowed_datasources: list[str] = field(default_factory=list)
    required_tags: list[str] = field(default_factory=lambda: ["team", "env", "managed-by:ephor"])

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "environment": self.environment,
            "url": self.url,
            "api_token_env": self.api_token_env,
            "default_folder": self.default_folder,
            "git_repo": self.git_repo,
            "git_branch": self.git_branch,
            "branding": {
                "primary_color": self.branding.primary_color,
                "accent_color": self.branding.accent_color,
                "badge": self.branding.badge,
                "logo_text": self.branding.logo_text,
            },
            "allowed_datasources": list(self.allowed_datasources),
            "required_tags": list(self.required_tags),
        }


def parse_conf_file(path: Path) -> dict[str, str]:
    """Parse an INI/KEY=VALUE ephor.conf file (ignoring # comments and [section] headers)."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";") or (line.startswith("[") and line.endswith("]")):
            continue
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            values[key] = val
    return values


def _load_conf_defaults() -> dict[str, str]:
    """Load configuration from EPHOR_CONFIG_FILE, ./ephor.conf, or /etc/ephor/ephor.conf."""
    explicit = os.getenv("EPHOR_CONFIG_FILE", "").strip()
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    else:
        candidates.extend([ROOT_DIR / "ephor.conf", Path("/etc/ephor/ephor.conf")])
    for path in candidates:
        if path.is_file():
            return parse_conf_file(path)
    return {}


@dataclass
class Settings:
    demo_mode: bool = False
    database_url: str = ""
    bootstrap_admins: list[str] = field(default_factory=list)
    webhook_secret: str = ""
    instances_file: str = ""
    cooldown_seconds: int = 300
    git_provider: str = "github"
    notify_provider: str = "slack"
    ticketing_provider: str = "github_issues"
    secret_provider: str = "env"
    ai_provider: str = "disabled"
    ai_model: str = ""
    log_level: str = "INFO"
    enable_docs: bool = False
    rate_limit_api_per_min: int = 120
    rate_limit_webhook_per_min: int = 30

    @classmethod
    def from_env(cls) -> Settings:
        file_cfg = _load_conf_defaults()

        def _get(key: str, default: str = "") -> str:
            env_val = os.getenv(key)
            if env_val is not None:
                return env_val
            return file_cfg.get(key, default)

        demo_raw = _get("DEMO_MODE", "false").strip().lower()
        demo_mode = demo_raw in {"1", "true", "yes", "on"}
        docs_raw = _get("EPHOR_ENABLE_DOCS", "true" if demo_mode else "false").strip().lower()
        enable_docs = docs_raw in {"1", "true", "yes", "on"}
        admins_raw = _get("EPHOR_BOOTSTRAP_ADMINS", "admin@acme.example.com" if demo_mode else "")
        bootstrap_admins = [a.strip().lower() for a in admins_raw.split(",") if a.strip()]
        return cls(
            demo_mode=demo_mode,
            database_url=_get("DATABASE_URL", "").strip(),
            bootstrap_admins=bootstrap_admins,
            webhook_secret=_get("EPHOR_WEBHOOK_SECRET", "ephor-demo-webhook-secret" if demo_mode else "").strip(),
            instances_file=_get("EPHOR_INSTANCES_FILE", "").strip(),
            cooldown_seconds=max(30, min(int(_get("EPHOR_COOLDOWN_SECONDS", "300")), 86400)),
            git_provider=_get("EPHOR_GIT_PROVIDER", "github").strip().lower(),
            notify_provider=_get("EPHOR_NOTIFY_PROVIDER", "slack").strip().lower(),
            ticketing_provider=_get("EPHOR_TICKETING_PROVIDER", "github_issues").strip().lower(),
            secret_provider=_get("EPHOR_SECRET_PROVIDER", "env").strip().lower(),
            ai_provider=_get("EPHOR_AI_PROVIDER", "disabled").strip().lower(),
            ai_model=_get("EPHOR_AI_MODEL", "").strip(),
            log_level=_get("EPHOR_LOG_LEVEL", "INFO").strip().upper(),
            enable_docs=enable_docs,
            rate_limit_api_per_min=max(0, int(_get("EPHOR_RATE_LIMIT_API_PER_MIN", "120"))),
            rate_limit_webhook_per_min=max(0, int(_get("EPHOR_RATE_LIMIT_WEBHOOK_PER_MIN", "30"))),
        )


def load_instances(instances_file: str = "") -> list[GrafanaInstance]:
    """Load Grafana instances from YAML file, falling back to instances.example.yaml."""
    candidates: list[Path] = []
    if instances_file:
        candidates.append(Path(instances_file))
    candidates.extend([
        ROOT_DIR / "instances.yaml",
        ROOT_DIR / "instances.example.yaml",
    ])

    selected: Path | None = None
    for path in candidates:
        if path.is_file():
            selected = path
            break

    if selected is None:
        return [GrafanaInstance(id="production", name="Default Production")]

    raw = yaml.safe_load(selected.read_text(encoding="utf-8")) or {}
    items = raw.get("instances", [])
    result: list[GrafanaInstance] = []
    for item in items:
        env = str(item.get("environment", "production")).strip().lower()
        branding_raw = item.get("branding") or {}
        branding = InstanceBranding(
            primary_color=branding_raw.get("primary_color", "#2563eb"),
            accent_color=branding_raw.get("accent_color", "#0ea5e9"),
            badge=branding_raw.get("badge", env.upper()),
            logo_text=branding_raw.get("logo_text", item.get("id", "GRAFANA").upper()),
        )
        result.append(
            GrafanaInstance(
                id=str(item["id"]),
                name=str(item.get("name", item["id"])),
                environment=env,
                url=str(item.get("url", "https://grafana.example.com")),
                api_token_env=str(item.get("api_token_env", "GRAFANA_API_TOKEN")),
                default_folder=str(item.get("default_folder", "General")),
                git_repo=str(item.get("git_repo", "org/observability")),
                git_branch=str(item.get("git_branch", "main")),
                branding=branding,
                allowed_datasources=list(item.get("allowed_datasources") or []),
                required_tags=list(item.get("required_tags") or ["team", "env", "managed-by:ephor"]),
            )
        )
    return result
