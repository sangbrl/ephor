"""Ephor Core API (FastAPI + psycopg_pool + /health + /metrics + DEMO_MODE + 5 Modules)."""

from __future__ import annotations

import json
import logging
import math
import uuid
from pathlib import Path
from typing import Any

import yaml
from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from backend import __version__
from backend.core.audit_log import AuditLogService
from backend.core.auditor import (
    evaluate_governance,
    generate_audit_pdf,
    list_audit_snapshots,
    save_audit_snapshot,
)
from backend.core.config import ROOT_DIR, GrafanaInstance, Settings, load_instances
from backend.core.db import Database
from backend.core.drift import compute_drift
from backend.core.grafana_client import GrafanaClient
from backend.core.incidents import IncidentService
from backend.core.onboarding import (
    discover_cloud_recommendations,
    generate_csv_template,
    generate_yaml_template,
    parse_standardized_document,
    render_batch_onboarding,
)
from backend.core.packs import get_alert_pack, list_alert_packs
from backend.core.rbac import RBACService, UserContext
from backend.core.renderer import (
    render_alert_pack_batch,
    render_remediation_manifest,
    render_service,
)
from backend.core.security import (
    SecurityError,
    SlidingWindowRateLimiter,
    escape_html,
    sanitize_identifier,
    validate_uuid,
    validate_zip_upload,
    verify_webhook_signature,
)
from backend.core.templates import get_dashboard_template, list_dashboard_templates
from backend.core.validator import lint_service_spec
from backend.demo.generator import generate_demo_grafana_state, seed_demo_database
from backend.providers.registry import (
    get_ai_provider,
    get_cloud_providers,
    get_git_provider,
    get_notify_provider,
    get_secret_provider,
    get_ticketing_provider,
)

security_logger = logging.getLogger("ephor.security")


class ServiceManifestRequest(BaseModel):
    instance_id: str = Field(default="production", min_length=1, max_length=128)
    yaml_content: str = Field(..., min_length=1, max_length=200_000)
    git_provider: str | None = Field(default=None, max_length=64)


class BatchOnboardingRequest(BaseModel):
    instance_id: str = Field(default="production", min_length=1, max_length=128)
    resources: list[dict[str, Any]] = Field(..., min_length=1, max_length=50)
    git_provider: str | None = Field(default=None, max_length=64)


class AlertPackBatchRequest(BaseModel):
    instance_id: str = Field(default="production", min_length=1, max_length=128)
    pack_id: str = Field(..., min_length=1, max_length=128)
    inventory_yaml: str = Field(..., min_length=1, max_length=200_000)
    threshold_overrides: dict[str, float] = Field(default_factory=dict)
    git_provider: str | None = Field(default=None, max_length=64)

    @field_validator("threshold_overrides")
    @classmethod
    def validate_threshold_overrides(cls, value: dict[str, float]) -> dict[str, float]:
        if len(value) > 50:
            raise ValueError("threshold_overrides cannot contain more than 50 entries.")
        for key, num in value.items():
            if not math.isfinite(num):
                raise ValueError(f"Threshold override for '{key}' must be a finite number.")
        return value


class RouteUpsertRequest(BaseModel):
    team_name: str = Field(default="", max_length=128)
    slack_webhook: str = Field(default="", max_length=2048)
    teams_webhook: str = Field(default="", max_length=2048)
    telegram_chat_id: str = Field(default="", max_length=128)
    discord_webhook: str = Field(default="", max_length=2048)
    ticketing_project: str = Field(default="", max_length=128)
    cooldown_seconds: int = Field(default=300, ge=30, le=86400)


class RemediationPRRequest(BaseModel):
    items: list[dict[str, Any]] = Field(..., min_length=1, max_length=100)
    git_provider: str | None = Field(default=None, max_length=64)


class UserUpdateRequest(BaseModel):
    role: str = Field(..., min_length=1, max_length=32)
    teams: list[str] | None = Field(default=None, max_length=50)


class TeamCreateRequest(BaseModel):
    slug: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    idp_group: str = Field(default="", max_length=128)
    grafana_team_id: str = Field(default="", max_length=64)


class RuntimeMetrics:
    def __init__(self) -> None:
        self.http_requests_total = 0
        self.webhooks_received_total = 0
        self.prs_opened_total = 0
        self.auth_failures_total = 0
        self.rbac_denials_total = 0
        self.rate_limited_total = 0
        self.security_blocks_total = 0
        self.last_audit_scores: dict[str, int] = {}


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings.from_env()
    db = Database(cfg.database_url)
    instances = load_instances(cfg.instances_file)
    instances_by_id: dict[str, GrafanaInstance] = {inst.id: inst for inst in instances}

    rbac = RBACService(db, bootstrap_admins=cfg.bootstrap_admins)
    audit_log = AuditLogService(db)
    incidents = IncidentService(db, default_cooldown_seconds=cfg.cooldown_seconds)
    metrics = RuntimeMetrics()
    rate_limiter = SlidingWindowRateLimiter(window_seconds=60)

    if cfg.demo_mode:
        seed_demo_database(db, rbac, incidents, audit_log, instances)

    app = FastAPI(
        title="Ephor — Observability as Code & Governance for Grafana",
        version=__version__,
        docs_url="/api/docs" if cfg.enable_docs else None,
        openapi_url="/openapi.json" if cfg.enable_docs else None,
        redoc_url=None,
    )

    app.state.settings = cfg
    app.state.db = db
    app.state.rbac = rbac
    app.state.audit_log = audit_log
    app.state.incidents = incidents
    app.state.instances = instances_by_id
    app.state.metrics = metrics
    app.state.rate_limiter = rate_limiter

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        error_id = uuid.uuid4().hex[:12]
        security_logger.exception(
            "Unhandled server error [%s] on %s %s", error_id, request.method, request.url.path
        )
        return JSONResponse(
            status_code=500,
            content={"detail": f"Internal server error (reference: {error_id})."},
        )

    @app.middleware("http")
    async def security_and_metrics_middleware(request: Request, call_next: Any) -> Response:
        metrics.http_requests_total += 1
        path = request.url.path
        client_ip = (
            request.headers.get("x-real-ip")
            or (request.client.host if request.client else "unknown")
        )

        # In-app sliding-window rate limiting (defense-in-depth when run without Nginx)
        if path.startswith("/api/webhooks/"):
            allowed, retry_after = rate_limiter.allow(f"wh:{client_ip}", cfg.rate_limit_webhook_per_min)
            if not allowed:
                metrics.rate_limited_total += 1
                security_logger.warning("Rate limit exceeded on webhook %s from %s", path, client_ip)
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please retry later."},
                    headers={"Retry-After": str(retry_after)},
                )
        elif path.startswith("/api/"):
            allowed, retry_after = rate_limiter.allow(f"api:{client_ip}", cfg.rate_limit_api_per_min)
            if not allowed:
                metrics.rate_limited_total += 1
                security_logger.warning("Rate limit exceeded on API %s from %s", path, client_ip)
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please retry later."},
                    headers={"Retry-After": str(retry_after)},
                )

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if not path.startswith("/api/docs"):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
                "base-uri 'self'; form-action 'self'",
            )
        return response

    def get_instance_or_404(instance_id: str) -> GrafanaInstance:
        try:
            clean_id = sanitize_identifier(instance_id, "instance_id")
        except SecurityError as exc:
            metrics.security_blocks_total += 1
            raise HTTPException(status_code=400, detail=escape_html(str(exc))) from exc
        inst = instances_by_id.get(clean_id)
        if not inst:
            raise HTTPException(status_code=404, detail=f"Instance '{escape_html(clean_id)}' not found.")
        return inst

    def get_current_user(
        request: Request,
        x_forwarded_email: str | None = Header(default=None),
        x_forwarded_user: str | None = Header(default=None),
        x_forwarded_groups: str | None = Header(default=None),
        x_ephor_demo_user: str | None = Header(default=None),
    ) -> UserContext:
        email = x_forwarded_email or ""
        display_name = x_forwarded_user or ""
        groups = x_forwarded_groups or ""

        if not email and cfg.demo_mode:
            email = x_ephor_demo_user or (
                cfg.bootstrap_admins[0] if cfg.bootstrap_admins else "admin@acme.example.com"
            )
            if not display_name:
                display_name = email.split("@")[0].replace(".", " ").title()

        if not email:
            metrics.auth_failures_total += 1
            security_logger.warning("401 Missing identity header on %s %s", request.method, request.url.path)
            raise HTTPException(
                status_code=401,
                detail="Missing authenticated identity header (X-Forwarded-Email).",
            )
        return rbac.resolve_user(email=email, display_name=display_name, forwarded_groups=groups)

    def require_editor(
        request: Request,
        user: UserContext = Depends(get_current_user),
    ) -> UserContext:
        if not user.is_editor:
            metrics.rbac_denials_total += 1
            security_logger.warning(
                "403 RBAC denial (editor required) for %s (%s) on %s %s",
                user.email,
                user.role,
                request.method,
                request.url.path,
            )
            raise HTTPException(status_code=403, detail="Editor or Admin role required.")
        return user

    def require_admin(
        request: Request,
        user: UserContext = Depends(get_current_user),
    ) -> UserContext:
        if not user.is_admin:
            metrics.rbac_denials_total += 1
            security_logger.warning(
                "403 RBAC denial (admin required) for %s (%s) on %s %s",
                user.email,
                user.role,
                request.method,
                request.url.path,
            )
            raise HTTPException(status_code=403, detail="Admin role required.")
        return user

    # ------------------------------------------------------------------
    # Observability: /health & /metrics
    # ------------------------------------------------------------------
    @app.get("/health")
    def health() -> dict[str, Any]:
        db_status = db.health_check()
        if not db_status["ok"]:
            raise HTTPException(status_code=503, detail="Database health check failed.")
        return {
            "status": "ok",
            "version": __version__,
            "demo_mode": cfg.demo_mode,
            "database": db_status,
            "instances_count": len(instances_by_id),
        }

    @app.get("/metrics", response_class=PlainTextResponse)
    def prometheus_metrics() -> str:
        firing_count = len(incidents.list_events(status="firing", limit=300))
        lines = [
            "# HELP ephor_http_requests_total Total HTTP requests served by Ephor API.",
            "# TYPE ephor_http_requests_total counter",
            f"ephor_http_requests_total {metrics.http_requests_total}",
            "# HELP ephor_webhooks_received_total Total Grafana webhooks accepted.",
            "# TYPE ephor_webhooks_received_total counter",
            f"ephor_webhooks_received_total {metrics.webhooks_received_total}",
            "# HELP ephor_prs_opened_total Total GitOps Pull Requests opened by Ephor.",
            "# TYPE ephor_prs_opened_total counter",
            f"ephor_prs_opened_total {metrics.prs_opened_total}",
            "# HELP ephor_auth_failures_total Total failed authentication attempts (401).",
            "# TYPE ephor_auth_failures_total counter",
            f"ephor_auth_failures_total {metrics.auth_failures_total}",
            "# HELP ephor_rbac_denials_total Total RBAC/ownership denials (403).",
            "# TYPE ephor_rbac_denials_total counter",
            f"ephor_rbac_denials_total {metrics.rbac_denials_total}",
            "# HELP ephor_rate_limited_total Total requests rejected by rate limiting (429).",
            "# TYPE ephor_rate_limited_total counter",
            f"ephor_rate_limited_total {metrics.rate_limited_total}",
            "# HELP ephor_security_blocks_total Total inputs blocked by Anti-SSRF/ZIP/sanitization.",
            "# TYPE ephor_security_blocks_total counter",
            f"ephor_security_blocks_total {metrics.security_blocks_total}",
            "# HELP ephor_incidents_firing Current number of firing incidents.",
            "# TYPE ephor_incidents_firing gauge",
            f"ephor_incidents_firing {firing_count}",
            "# HELP ephor_demo_mode Whether Ephor is running in synthetic DEMO_MODE.",
            "# TYPE ephor_demo_mode gauge",
            f"ephor_demo_mode {1 if cfg.demo_mode else 0}",
        ]
        for inst_id, score in metrics.last_audit_scores.items():
            lines.append(f'ephor_audit_score{{instance="{inst_id}"}} {score}')
        return "\n".join(lines) + "\n"

    # ------------------------------------------------------------------
    # Meta & Context
    # ------------------------------------------------------------------
    @app.get("/api/me")
    def api_me(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
        return {
            "user": user.to_dict(),
            "demo_mode": cfg.demo_mode,
            "version": __version__,
            "providers": {
                "git": cfg.git_provider,
                "notify": cfg.notify_provider,
                "ticketing": cfg.ticketing_provider,
                "secrets": cfg.secret_provider,
                "ai": cfg.ai_provider,
            },
        }

    @app.get("/api/instances")
    def api_instances(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
        return {"instances": [i.to_dict() for i in instances_by_id.values()]}

    # ------------------------------------------------------------------
    # Tab 1: Service Onboarding (Observability as Code)
    # ------------------------------------------------------------------
    def _parse_yaml_or_400(raw_yaml: str) -> dict[str, Any]:
        try:
            parsed = yaml.safe_load(raw_yaml)
        except yaml.YAMLError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid YAML: {escape_html(str(exc))}") from exc
        if not isinstance(parsed, dict):
            raise HTTPException(status_code=400, detail="YAML manifest must be a mapping/object.")
        return parsed

    @app.get("/api/templates")
    def api_list_templates(
        provider: str = "",
        category: str = "",
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        templates = list_dashboard_templates(provider=provider, category=category)
        by_provider: dict[str, int] = {}
        for t in templates:
            by_provider[t["provider"]] = by_provider.get(t["provider"], 0) + 1
        return {
            "templates": templates,
            "count": len(templates),
            "by_provider": by_provider,
        }

    @app.get("/api/templates/{template_id}")
    def api_get_template(
        template_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        tpl = get_dashboard_template(template_id)
        if not tpl:
            raise HTTPException(status_code=404, detail=f"Template '{escape_html(template_id)}' not found.")
        return {"template": tpl}

    @app.post("/api/services/lint")
    def api_services_lint(
        req: ServiceManifestRequest,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(req.instance_id)
        spec = _parse_yaml_or_400(req.yaml_content)
        return lint_service_spec(spec, inst)

    @app.post("/api/services/render")
    def api_services_render(
        req: ServiceManifestRequest,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(req.instance_id)
        spec = _parse_yaml_or_400(req.yaml_content)
        lint = lint_service_spec(spec, inst)
        rendered = render_service(spec, inst)
        return {"lint": lint, "rendered": rendered}

    @app.post("/api/services/pr")
    def api_services_pr(
        req: ServiceManifestRequest,
        user: UserContext = Depends(require_editor),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(req.instance_id)
        spec = _parse_yaml_or_400(req.yaml_content)
        lint = lint_service_spec(spec, inst)
        if not lint["valid"]:
            raise HTTPException(
                status_code=422,
                detail={"message": "Blocking governance lint errors detected.", "lint": lint},
            )

        team = str(spec.get("team", "")).strip().lower()
        try:
            rbac.check_git_ownership(user, team)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=escape_html(str(exc))) from exc

        rendered = render_service(spec, inst)
        git = get_git_provider(req.git_provider or cfg.git_provider, demo_mode=cfg.demo_mode)
        branch = f"ephor/{team}/{spec['service']}-{uuid.uuid4().hex[:6]}"
        pr = git.create_pull_request(
            repo=inst.git_repo,
            base_branch=inst.git_branch,
            branch_name=branch,
            title=f"feat(oac): onboard {spec['service']} ({inst.environment})",
            description=(
                f"Automated Observability as Code onboarding by Ephor.\n"
                f"- Instance: `{inst.id}` ({inst.environment})\n"
                f"- Team: `{team}`\n"
                f"- Dashboard UID: `{rendered['dashboard_uid']}` (schemaVersion 42)\n"
                f"- Alert Rules: {rendered['rules_count']} (isPaused={rendered['alerts_paused_by_env']})"
            ),
            files=rendered["files"],
        )
        metrics.prs_opened_total += 1
        audit_log.record(
            actor_email=user.email,
            actor_role=user.role,
            action="service.pr_opened",
            resource_type="pull_request",
            resource_id=f"PR#{pr.pr_number}",
            instance_id=inst.id,
            details={"service": spec["service"], "team": team, "pr_url": pr.pr_url},
        )
        return {"pull_request": pr.to_dict(), "rendered": rendered, "lint": lint}

    @app.post("/api/services/upload-zip")
    async def api_services_upload_zip(
        file: UploadFile = File(...),
        user: UserContext = Depends(require_editor),
    ) -> dict[str, Any]:
        raw = await file.read()
        try:
            extracted = validate_zip_upload(raw)
        except SecurityError as exc:
            metrics.security_blocks_total += 1
            security_logger.warning("400 ZIP upload blocked for %s: %s", user.email, exc)
            raise HTTPException(status_code=400, detail=escape_html(str(exc))) from exc
        return {
            "filename": escape_html(file.filename or "upload.zip"),
            "files_count": len(extracted),
            "files": [{"filename": f["filename"], "size": f["size"]} for f in extracted],
        }

    @app.get("/api/onboarding/template/{fmt}")
    def api_onboarding_download_template(
        fmt: str,
        user: UserContext = Depends(get_current_user),
    ) -> Response:
        clean_fmt = fmt.strip().lower()
        if clean_fmt == "csv":
            return Response(
                content=generate_csv_template().encode("utf-8"),
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="ephor-resources-template.csv"'},
            )
        if clean_fmt in {"yaml", "yml"}:
            return Response(
                content=generate_yaml_template().encode("utf-8"),
                media_type="application/x-yaml; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="ephor-resources-template.yaml"'},
            )
        raise HTTPException(status_code=400, detail="Unsupported template format. Use 'csv' or 'yaml'.")

    @app.post("/api/onboarding/import")
    async def api_onboarding_import_doc(
        file: UploadFile = File(...),
        default_team: str = "platform-sre",
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        raw = await file.read()
        try:
            clean_team = sanitize_identifier(default_team or "platform-sre", "default_team").lower()
            parsed = parse_standardized_document(file.filename or "upload.yaml", raw, default_team=clean_team)
        except SecurityError as exc:
            metrics.security_blocks_total += 1
            security_logger.warning("400 Document import blocked for %s: %s", user.email, exc)
            raise HTTPException(status_code=400, detail=escape_html(str(exc))) from exc
        except (ValueError, yaml.YAMLError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail=f"Failed to parse document: {escape_html(str(exc))}") from exc
        return parsed

    @app.get("/api/onboarding/discover/{instance_id}")
    def api_onboarding_discover(
        instance_id: str,
        provider: str = "all",
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(instance_id)
        providers = get_cloud_providers(demo_mode=cfg.demo_mode)
        if provider != "all" and provider in providers:
            selected = {provider: providers[provider]}
        else:
            selected = providers
        cloud_results = {name: p.audit(scope=inst.id) for name, p in selected.items()}
        discovery = discover_cloud_recommendations(cloud_results)
        return {
            "instance_id": inst.id,
            "provider_filter": provider,
            "demo_mode": cfg.demo_mode,
            **discovery,
        }

    @app.post("/api/onboarding/batch/render")
    def api_onboarding_batch_render(
        req: BatchOnboardingRequest,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(req.instance_id)
        try:
            return render_batch_onboarding(req.resources, inst)
        except SecurityError as exc:
            metrics.security_blocks_total += 1
            raise HTTPException(status_code=400, detail=escape_html(str(exc))) from exc

    @app.post("/api/onboarding/batch/pr")
    def api_onboarding_batch_pr(
        req: BatchOnboardingRequest,
        user: UserContext = Depends(require_editor),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(req.instance_id)
        try:
            rendered = render_batch_onboarding(req.resources, inst)
        except SecurityError as exc:
            metrics.security_blocks_total += 1
            raise HTTPException(status_code=400, detail=escape_html(str(exc))) from exc

        if not rendered["valid"]:
            raise HTTPException(
                status_code=422,
                detail={"message": "Blocking lint errors in batch onboarding.", "lint_errors": rendered["lint_errors"]},
            )

        teams = sorted({s["team"] for s in rendered["summaries"]})
        for team in teams:
            try:
                rbac.check_git_ownership(user, team)
            except PermissionError as exc:
                metrics.rbac_denials_total += 1
                security_logger.warning("403 Batch PR ownership denied for %s on team '%s'", user.email, team)
                raise HTTPException(status_code=403, detail=escape_html(str(exc))) from exc

        git = get_git_provider(req.git_provider or cfg.git_provider, demo_mode=cfg.demo_mode)
        branch_team = teams[0] if len(teams) == 1 else "multi-team"
        branch = f"ephor/onboard/{branch_team}-{uuid.uuid4().hex[:6]}"
        pr = git.create_pull_request(
            repo=inst.git_repo,
            base_branch=inst.git_branch,
            branch_name=branch,
            title=f"feat(oac): onboard {rendered['resources_count']} resources ({inst.environment})",
            description=(
                f"Automated Multi-Resource Observability Onboarding by Ephor.\n"
                f"- Instance: `{inst.id}` ({inst.environment})\n"
                f"- Resources: {rendered['resources_count']} ({rendered['dashboards_count']} dashboards, {rendered['rules_count']} alert rules)\n"
                f"- Teams: {', '.join(f'`{t}`' for t in teams)}\n"
                f"- Alerts Auto-Paused: `{rendered['alerts_paused_by_env']}`"
            ),
            files=rendered["files"],
        )
        metrics.prs_opened_total += 1
        audit_log.record(
            actor_email=user.email,
            actor_role=user.role,
            action="onboarding.batch_pr_opened",
            resource_type="pull_request",
            resource_id=f"PR#{pr.pr_number}",
            instance_id=inst.id,
            details={
                "resources_count": rendered["resources_count"],
                "dashboards_count": rendered["dashboards_count"],
                "rules_count": rendered["rules_count"],
                "teams": teams,
                "pr_url": pr.pr_url,
            },
        )
        return {"pull_request": pr.to_dict(), "batch": rendered}

    # ------------------------------------------------------------------
    # Tab 2: Alert Packs & Bulk Provisioning
    # ------------------------------------------------------------------
    @app.get("/api/packs")
    def api_list_packs(
        provider: str = "",
        category: str = "",
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        packs = list_alert_packs(provider=provider, category=category)
        by_provider: dict[str, int] = {}
        total_rules = 0
        for p in packs:
            prov = p.get("provider", "custom")
            by_provider[prov] = by_provider.get(prov, 0) + 1
            total_rules += len(p.get("rules") or [])
        return {
            "packs": packs,
            "count": len(packs),
            "total_rules": total_rules,
            "by_provider": by_provider,
        }

    @app.post("/api/packs/render")
    def api_packs_render(
        req: AlertPackBatchRequest,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(req.instance_id)
        pack = get_alert_pack(req.pack_id)
        if not pack:
            raise HTTPException(status_code=404, detail=f"Alert pack '{escape_html(req.pack_id)}' not found.")
        inventory = _parse_yaml_or_400(req.inventory_yaml)
        return render_alert_pack_batch(inventory, pack, inst, req.threshold_overrides)

    @app.post("/api/packs/pr")
    def api_packs_pr(
        req: AlertPackBatchRequest,
        user: UserContext = Depends(require_editor),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(req.instance_id)
        pack = get_alert_pack(req.pack_id)
        if not pack:
            raise HTTPException(status_code=404, detail=f"Alert pack '{escape_html(req.pack_id)}' not found.")
        inventory = _parse_yaml_or_400(req.inventory_yaml)
        team = str(inventory.get("team", "platform-sre")).strip().lower()
        try:
            rbac.check_git_ownership(user, team)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=escape_html(str(exc))) from exc

        rendered = render_alert_pack_batch(inventory, pack, inst, req.threshold_overrides)
        git = get_git_provider(req.git_provider or cfg.git_provider, demo_mode=cfg.demo_mode)
        branch = f"ephor/packs/{team}/{pack['id']}-{uuid.uuid4().hex[:6]}"
        pr = git.create_pull_request(
            repo=inst.git_repo,
            base_branch=inst.git_branch,
            branch_name=branch,
            title=f"feat(packs): provision {rendered['rules_count']} rules ({pack['id']} / {team})",
            description=(
                f"Generated {rendered['rules_count']} alert rules across {rendered['targets_count']} targets "
                f"using Ephor Alert Pack `{pack['id']}`."
            ),
            files=rendered["files"],
        )
        metrics.prs_opened_total += 1
        audit_log.record(
            actor_email=user.email,
            actor_role=user.role,
            action="packs.batch_pr_opened",
            resource_type="pull_request",
            resource_id=f"PR#{pr.pr_number}",
            instance_id=inst.id,
            details={"pack_id": pack["id"], "team": team, "rules_count": rendered["rules_count"]},
        )
        return {"pull_request": pr.to_dict(), "batch": rendered}

    # ------------------------------------------------------------------
    # Tab 3: Incident Center & Team Routing
    # ------------------------------------------------------------------
    @app.post("/api/webhooks/grafana/{instance_id}", status_code=202)
    async def api_grafana_webhook(
        instance_id: str,
        request: Request,
        background_tasks: BackgroundTasks,
        x_ephor_signature: str | None = Header(default=None),
        x_ephor_webhook_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        """Isolated Grafana Webhook endpoint: fail-closed HMAC auth, HTTP 202 + BackgroundTasks."""
        inst = get_instance_or_404(instance_id)
        body = await request.body()

        authenticated = verify_webhook_signature(
            secret=cfg.webhook_secret,
            payload=body,
            provided_signature=x_ephor_signature,
            provided_token=x_ephor_webhook_token or authorization,
        )
        if not authenticated:
            metrics.auth_failures_total += 1
            security_logger.warning(
                "401 Invalid webhook signature/token on instance '%s' from %s",
                inst.id,
                request.client.host if request.client else "unknown",
            )
            raise HTTPException(status_code=401, detail="Invalid or missing webhook signature/token.")

        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Webhook payload must be valid JSON.") from exc

        metrics.webhooks_received_total += 1
        background_tasks.add_task(
            incidents.process_grafana_webhook,
            inst.id,
            payload,
            None,
            lambda channel, target: get_notify_provider(channel, target=target, demo_mode=cfg.demo_mode),
        )
        return {
            "accepted": True,
            "status": "queued",
            "instance_id": inst.id,
        }

    @app.get("/api/incidents")
    def api_list_incidents(
        instance_id: str = "",
        status: str = "",
        limit: int = 100,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        events = incidents.list_events(instance_id=instance_id, status=status, limit=limit)
        return {"incidents": events, "count": len(events)}

    @app.post("/api/incidents/{event_id}/ticket")
    def api_open_incident_ticket(
        event_id: str,
        provider: str = "",
        user: UserContext = Depends(require_editor),
    ) -> dict[str, Any]:
        try:
            clean_event_id = validate_uuid(event_id)
        except SecurityError as exc:
            metrics.security_blocks_total += 1
            raise HTTPException(status_code=400, detail=escape_html(str(exc))) from exc

        event = incidents.get_event(clean_event_id)
        if not event:
            raise HTTPException(status_code=404, detail=f"Incident event '{escape_html(clean_event_id)}' not found.")

        if not user.can_manage_team(str(event.get("team_slug") or "")):
            metrics.rbac_denials_total += 1
            security_logger.warning(
                "403 IDOR block: %s attempted to open ticket for team '%s' incident '%s'",
                user.email,
                event.get("team_slug"),
                clean_event_id,
            )
            raise HTTPException(
                status_code=403,
                detail=f"You do not have permission to open tickets for team '{escape_html(str(event.get('team_slug') or ''))}'.",
            )

        ticketing = get_ticketing_provider(provider or cfg.ticketing_provider, demo_mode=cfg.demo_mode)
        try:
            result = incidents.open_ticket_for_event(
                event_id=clean_event_id,
                ticketing_provider=ticketing,
                actor_email=user.email,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=escape_html(str(exc))) from exc
        except SecurityError as exc:
            metrics.security_blocks_total += 1
            raise HTTPException(status_code=400, detail=escape_html(str(exc))) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=escape_html(str(exc))) from exc

        audit_log.record(
            actor_email=user.email,
            actor_role=user.role,
            action="incident.ticket_opened",
            resource_type="ticket",
            resource_id=result["ticket_id"],
            details=result,
        )
        return result

    @app.get("/api/routes")
    def api_list_routes(
        instance_id: str = "",
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        routes = incidents.list_routes(instance_id=instance_id, mask_secrets=True)
        summary = {
            "total": len(routes),
            "complete": sum(1 for r in routes if r["status"] == "Complete"),
            "partial": sum(1 for r in routes if r["status"] == "Partial"),
            "pending": sum(1 for r in routes if r["status"] == "Pending"),
        }
        return {"routes": routes, "summary": summary}

    @app.put("/api/routes/{instance_id}/{team_slug}")
    def api_upsert_route(
        instance_id: str,
        team_slug: str,
        req: RouteUpsertRequest,
        user: UserContext = Depends(require_editor),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(instance_id)
        clean_slug = sanitize_identifier(team_slug, "team_slug").lower()
        if not user.can_manage_team(clean_slug):
            metrics.rbac_denials_total += 1
            security_logger.warning(
                "403 Route edit denied: %s attempted to edit team '%s' route",
                user.email,
                clean_slug,
            )
            raise HTTPException(
                status_code=403,
                detail=f"You do not have permission to edit route for team '{escape_html(clean_slug)}'.",
            )
        try:
            route = incidents.upsert_route(
                instance_id=inst.id,
                team_slug=clean_slug,
                team_name=req.team_name or clean_slug,
                slack_webhook=req.slack_webhook,
                teams_webhook=req.teams_webhook,
                telegram_chat_id=req.telegram_chat_id,
                discord_webhook=req.discord_webhook,
                ticketing_project=req.ticketing_project,
                cooldown_seconds=req.cooldown_seconds,
                updated_by=user.email,
            )
        except SecurityError as exc:
            metrics.security_blocks_total += 1
            security_logger.warning(
                "400 Security block on route update for '%s/%s' by %s: %s",
                inst.id,
                clean_slug,
                user.email,
                exc,
            )
            raise HTTPException(status_code=400, detail=escape_html(str(exc))) from exc

        audit_log.record(
            actor_email=user.email,
            actor_role=user.role,
            action="route.updated",
            resource_type="alert_route",
            resource_id=f"{inst.id}/{clean_slug}",
            instance_id=inst.id,
            details={"status": route["status"], "missing_channels": route["missing_channels"]},
        )
        return {"route": route}

    @app.post("/api/routes/{instance_id}/sync-grafana")
    def api_sync_routes_from_grafana(
        instance_id: str,
        admin: UserContext = Depends(require_admin),
    ) -> dict[str, Any]:
        """Sync real Grafana Teams into the Team Route Catalog (or demo teams in DEMO_MODE)."""
        inst = get_instance_or_404(instance_id)
        if cfg.demo_mode:
            synced = rbac.list_teams()
        else:
            secret_provider = get_secret_provider(cfg.secret_provider)
            gf = GrafanaClient(inst, secret_provider)
            gf_teams = gf.fetch_teams()
            synced = []
            for t in gf_teams:
                rbac.ensure_team(
                    slug=t["slug"],
                    name=t["name"],
                    grafana_team_id=t["grafana_team_id"],
                )
                existing = db.fetchone(
                    "SELECT id FROM ephor_alert_routes WHERE instance_id = %s AND team_slug = %s",
                    (inst.id, t["slug"]),
                )
                if not existing:
                    incidents.upsert_route(
                        instance_id=inst.id,
                        team_slug=t["slug"],
                        team_name=t["name"],
                        updated_by=admin.email,
                    )
                synced.append(t)
        audit_log.record(
            actor_email=admin.email,
            actor_role=admin.role,
            action="routes.synced_from_grafana",
            resource_type="alert_route",
            resource_id=inst.id,
            instance_id=inst.id,
            details={"teams_synced": len(synced)},
        )
        return {"instance_id": inst.id, "teams_synced": len(synced)}

    # ------------------------------------------------------------------
    # Tab 4: Governance Audit, Multi-Cloud, Drift, PDF & AI Insights
    # ------------------------------------------------------------------
    def _build_audit_report(inst: GrafanaInstance) -> tuple[dict[str, Any], dict[str, Any]]:
        if cfg.demo_mode:
            state = generate_demo_grafana_state(inst.id)
        else:
            secret_provider = get_secret_provider(cfg.secret_provider)
            gf = GrafanaClient(inst, secret_provider)
            state = gf.fetch_live_state()
        report = evaluate_governance(
            inst.id,
            state["dashboards"],
            state["alerts"],
            state["notification_policies"],
        )
        metrics.last_audit_scores[inst.id] = report["score"]
        return report, state

    @app.get("/api/audit/{instance_id}")
    def api_audit(
        instance_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(instance_id)
        report, _ = _build_audit_report(inst)
        snapshots = list_audit_snapshots(db, inst.id)
        return {
            "instance": inst.to_dict(),
            "report": report,
            "snapshots": snapshots,
        }

    @app.post("/api/audit/{instance_id}/snapshot")
    def api_audit_snapshot(
        instance_id: str,
        user: UserContext = Depends(require_editor),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(instance_id)
        report, _ = _build_audit_report(inst)
        snap = save_audit_snapshot(db, report)
        audit_log.record(
            actor_email=user.email,
            actor_role=user.role,
            action="audit.snapshot_saved",
            resource_type="audit_snapshot",
            resource_id=snap["id"],
            instance_id=inst.id,
            details={"score": snap["score"]},
        )
        return {"snapshot": snap}

    @app.get("/api/audit/{instance_id}/pdf")
    def api_audit_pdf(
        instance_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> Response:
        inst = get_instance_or_404(instance_id)
        report, _ = _build_audit_report(inst)
        pdf_bytes = generate_audit_pdf(report, instance_name=inst.name)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="ephor-audit-{inst.id}.pdf"'
            },
        )

    @app.get("/api/audit/{instance_id}/multicloud")
    def api_audit_multicloud(
        instance_id: str,
        provider: str = "all",
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(instance_id)
        providers = get_cloud_providers(demo_mode=cfg.demo_mode)
        if provider != "all" and provider in providers:
            selected = {provider: providers[provider]}
        else:
            selected = providers
        results = {name: p.audit(scope=inst.id) for name, p in selected.items()}
        return {"instance_id": inst.id, "clouds": results}

    @app.get("/api/audit/{instance_id}/drift")
    def api_audit_drift(
        instance_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(instance_id)
        _, state = _build_audit_report(inst)
        return compute_drift(
            inst.id,
            git_dashboards=state["git_dashboards"],
            live_dashboards=state["dashboards"],
            git_alerts=state["git_alerts"],
            live_alerts=state["alerts"],
        )

    @app.get("/api/audit/{instance_id}/ai-insights")
    def api_audit_ai_insights(
        instance_id: str,
        provider: str = "",
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(instance_id)
        report, _ = _build_audit_report(inst)
        ai = get_ai_provider(provider or cfg.ai_provider, model=cfg.ai_model, demo_mode=cfg.demo_mode)
        return ai.generate_executive_insights(report)

    @app.post("/api/audit/{instance_id}/remediation-pr")
    def api_audit_remediation_pr(
        instance_id: str,
        req: RemediationPRRequest,
        user: UserContext = Depends(require_editor),
    ) -> dict[str, Any]:
        inst = get_instance_or_404(instance_id)
        if not user.is_admin:
            if not user.teams:
                metrics.rbac_denials_total += 1
                security_logger.warning(
                    "403 Remediation PR denied: %s has no assigned teams",
                    user.email,
                )
                raise HTTPException(
                    status_code=403,
                    detail="Editor must belong to at least one team to open remediation PRs.",
                )
            for item in req.items:
                item_team = str(item.get("team") or "").strip().lower()
                if item_team and not user.can_manage_team(item_team):
                    metrics.rbac_denials_total += 1
                    security_logger.warning(
                        "403 Remediation PR IDOR block: %s attempted to remediate team '%s'",
                        user.email,
                        item_team,
                    )
                    raise HTTPException(
                        status_code=403,
                        detail=f"You do not have permission to remediate findings for team '{escape_html(item_team)}'.",
                    )

        remediation = render_remediation_manifest(inst.id, req.items, user.email)
        git = get_git_provider(req.git_provider or cfg.git_provider, demo_mode=cfg.demo_mode)
        branch = f"ephor/remediation/{inst.id}-{uuid.uuid4().hex[:6]}"
        pr = git.create_pull_request(
            repo=inst.git_repo,
            base_branch=inst.git_branch,
            branch_name=branch,
            title=f"fix(governance): remediate {remediation['item_count']} findings on {inst.id}",
            description=(
                f"Batch governance remediation generated by Ephor Auditor.\n"
                f"- Instance: `{inst.id}`\n"
                f"- Files: {', '.join(remediation['files'].keys())}"
            ),
            files=remediation["files"],
        )
        metrics.prs_opened_total += 1
        audit_log.record(
            actor_email=user.email,
            actor_role=user.role,
            action="audit.remediation_pr_opened",
            resource_type="pull_request",
            resource_id=f"PR#{pr.pr_number}",
            instance_id=inst.id,
            details={"items": remediation["item_count"], "files": list(remediation["files"].keys())},
        )
        return {"pull_request": pr.to_dict(), "remediation": remediation}

    # ------------------------------------------------------------------
    # Tab 5: Access, RBAC, Team Sync & Immutable Audit Trail
    # ------------------------------------------------------------------
    @app.get("/api/access/users")
    def api_access_users(admin: UserContext = Depends(require_admin)) -> dict[str, Any]:
        return {"users": rbac.list_users()}

    @app.put("/api/access/users/{user_id}")
    def api_access_update_user(
        user_id: str,
        req: UserUpdateRequest,
        admin: UserContext = Depends(require_admin),
    ) -> dict[str, Any]:
        try:
            clean_uid = validate_uuid(user_id)
            updated = rbac.set_user_role(clean_uid, req.role)
            if req.teams is not None:
                updated["teams"] = rbac.set_user_teams(clean_uid, req.teams)
        except SecurityError as exc:
            metrics.security_blocks_total += 1
            raise HTTPException(status_code=400, detail=escape_html(str(exc))) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=escape_html(str(exc))) from exc

        audit_log.record(
            actor_email=admin.email,
            actor_role=admin.role,
            action="rbac.user_updated",
            resource_type="user",
            resource_id=clean_uid,
            details={"role": req.role, "teams": updated["teams"]},
        )
        return {"user": updated}

    @app.get("/api/access/teams")
    def api_access_teams(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
        return {"teams": rbac.list_teams()}

    @app.post("/api/access/teams")
    def api_access_create_team(
        req: TeamCreateRequest,
        admin: UserContext = Depends(require_admin),
    ) -> dict[str, Any]:
        try:
            team = rbac.ensure_team(
                slug=req.slug,
                name=req.name,
                idp_group=req.idp_group,
                grafana_team_id=req.grafana_team_id,
            )
        except SecurityError as exc:
            metrics.security_blocks_total += 1
            raise HTTPException(status_code=400, detail=escape_html(str(exc))) from exc

        audit_log.record(
            actor_email=admin.email,
            actor_role=admin.role,
            action="rbac.team_created",
            resource_type="team",
            resource_id=team["slug"],
            details={"idp_group": team["idp_group"]},
        )
        return {"team": team}

    @app.get("/api/access/audit-log")
    def api_access_audit_log(
        limit: int = 100,
        instance_id: str = "",
        admin: UserContext = Depends(require_admin),
    ) -> dict[str, Any]:
        return {"entries": audit_log.list_entries(limit=limit, instance_id=instance_id)}

    # ------------------------------------------------------------------
    # Local/Offline SPA Frontend (Zero External CDN)
    # ------------------------------------------------------------------
    frontend_dir = ROOT_DIR / "frontend"
    if (frontend_dir / "css").is_dir():
        app.mount("/css", StaticFiles(directory=str(frontend_dir / "css")), name="css")
    if (frontend_dir / "js").is_dir():
        app.mount("/js", StaticFiles(directory=str(frontend_dir / "js")), name="js")

    @app.get("/", include_in_schema=False)
    def serve_index() -> Response:
        index_path = Path(frontend_dir / "index.html")
        if index_path.is_file():
            return FileResponse(str(index_path))
        return PlainTextResponse("Ephor API running. Frontend not built yet.")

    return app


app = create_app()
