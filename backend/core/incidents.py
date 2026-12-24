"""Incident Center: async webhook processing, deduplication, anti-storm cooldown, Team route catalog, 1-click ticketing."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.core.db import Database, dumps_json, loads_json, utcnow_iso
from backend.core.security import (
    MASKED_SECRET_SENTINEL,
    SecurityError,
    mask_secret_url,
    sanitize_identifier,
    validate_webhook_url,
)


def _mask_route_secrets(row: dict[str, Any]) -> dict[str, Any]:
    """Mask sensitive webhook URLs before returning route records to API callers."""
    masked = dict(row)
    for field in ("slack_webhook", "teams_webhook", "discord_webhook"):
        raw = str(masked.get(field) or "").strip()
        masked[f"has_{field.split('_')[0]}"] = bool(raw)
        masked[field] = mask_secret_url(raw) if raw else ""
    return masked


def compute_route_status(route: dict[str, Any]) -> tuple[str, list[str]]:
    """Classify a team route as Pending / Partial / Complete and list missing channels."""
    channels = {
        "slack_webhook": "Slack",
        "teams_webhook": "Teams",
        "telegram_chat_id": "Telegram",
        "discord_webhook": "Discord",
        "ticketing_project": "Ticketing",
    }
    configured = [label for field, label in channels.items() if str(route.get(field) or "").strip()]
    missing = [label for field, label in channels.items() if not str(route.get(field) or "").strip()]

    has_notify = any(
        str(route.get(f) or "").strip()
        for f in ("slack_webhook", "teams_webhook", "telegram_chat_id", "discord_webhook")
    )
    has_ticket = bool(str(route.get("ticketing_project") or "").strip())

    if not configured:
        return "Pending", missing
    if has_notify and has_ticket:
        return "Complete", missing
    return "Partial", missing


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


class IncidentService:
    """Manages Team notification routes, deduplicated alert events, anti-storm cooldown, and ticketing."""

    def __init__(self, db: Database, default_cooldown_seconds: int = 300) -> None:
        self.db = db
        self.default_cooldown_seconds = default_cooldown_seconds

    def upsert_route(
        self,
        *,
        instance_id: str,
        team_slug: str,
        team_name: str,
        slack_webhook: str = "",
        teams_webhook: str = "",
        telegram_chat_id: str = "",
        discord_webhook: str = "",
        ticketing_project: str = "",
        cooldown_seconds: int = 300,
        updated_by: str = "system",
    ) -> dict[str, Any]:
        clean_instance = sanitize_identifier(instance_id, "instance_id")
        clean_slug = sanitize_identifier(team_slug, "team_slug").lower()
        safe_cooldown = max(30, min(int(cooldown_seconds), 86400))

        existing = self.db.fetchone(
            "SELECT * FROM ephor_alert_routes WHERE instance_id = %s AND team_slug = %s",
            (clean_instance, clean_slug),
        )

        # Preserve existing secret webhook URLs if caller echoed back the masked sentinel
        def _resolve_webhook(new_val: str, field_name: str) -> str:
            cleaned = (new_val or "").strip()
            if not cleaned:
                return ""
            if MASKED_SECRET_SENTINEL in cleaned:
                if existing and str(existing.get(field_name) or "").strip():
                    return str(existing[field_name]).strip()
                return ""
            validate_webhook_url(cleaned, resolve_dns=False)
            return cleaned

        final_slack = _resolve_webhook(slack_webhook, "slack_webhook")
        final_teams = _resolve_webhook(teams_webhook, "teams_webhook")
        final_discord = _resolve_webhook(discord_webhook, "discord_webhook")

        now = utcnow_iso()
        if existing:
            route_id = existing["id"]
            self.db.execute(
                """
                UPDATE ephor_alert_routes
                SET team_name = %s, slack_webhook = %s, teams_webhook = %s,
                    telegram_chat_id = %s, discord_webhook = %s, ticketing_project = %s,
                    cooldown_seconds = %s, updated_by = %s, updated_at = %s
                WHERE id = %s
                """,
                (
                    team_name.strip() or clean_slug,
                    final_slack,
                    final_teams,
                    telegram_chat_id.strip(),
                    final_discord,
                    ticketing_project.strip(),
                    safe_cooldown,
                    updated_by,
                    now,
                    route_id,
                ),
            )
        else:
            route_id = str(uuid.uuid4())
            self.db.execute(
                """
                INSERT INTO ephor_alert_routes
                    (id, instance_id, team_slug, team_name, slack_webhook, teams_webhook,
                     telegram_chat_id, discord_webhook, ticketing_project, cooldown_seconds,
                     updated_by, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    route_id,
                    clean_instance,
                    clean_slug,
                    team_name.strip() or clean_slug,
                    final_slack,
                    final_teams,
                    telegram_chat_id.strip(),
                    final_discord,
                    ticketing_project.strip(),
                    safe_cooldown,
                    updated_by,
                    now,
                ),
            )

        row = self.db.fetchone("SELECT * FROM ephor_alert_routes WHERE id = %s", (route_id,))
        assert row is not None
        status, missing = compute_route_status(row)
        masked = _mask_route_secrets(row)
        masked["status"] = status
        masked["missing_channels"] = missing
        return masked

    def list_routes(self, instance_id: str = "", mask_secrets: bool = True) -> list[dict[str, Any]]:
        if instance_id:
            rows = self.db.fetchall(
                "SELECT * FROM ephor_alert_routes WHERE instance_id = %s ORDER BY team_name",
                (instance_id,),
            )
        else:
            rows = self.db.fetchall("SELECT * FROM ephor_alert_routes ORDER BY instance_id, team_name")

        result: list[dict[str, Any]] = []
        for row in rows:
            status, missing = compute_route_status(row)
            item = _mask_route_secrets(row) if mask_secrets else dict(row)
            item["status"] = status
            item["missing_channels"] = missing
            item["updated_at"] = str(item["updated_at"])
            result.append(item)
        return result

    def get_event(self, event_id: str) -> dict[str, Any] | None:
        return self.db.fetchone("SELECT * FROM ephor_alert_events WHERE id = %s", (event_id,))

    def process_grafana_webhook(
        self,
        instance_id: str,
        payload: dict[str, Any],
        notifier: Any | None = None,
        notifier_factory: Any | None = None,
    ) -> dict[str, Any]:
        """Process Grafana Unified Alerting webhook payload with deduplication and anti-storm cooldown."""
        import logging

        notify_logger = logging.getLogger("ephor.incidents")
        alerts = payload.get("alerts")
        if not isinstance(alerts, list) or not alerts:
            alerts = [payload]

        processed: list[dict[str, Any]] = []
        suppressed = 0
        notified = 0
        delivery_errors: list[dict[str, str]] = []

        for item in alerts:
            labels = dict(item.get("labels") or {})
            annotations = dict(item.get("annotations") or {})
            status = str(item.get("status") or payload.get("status") or "firing").lower()
            if status not in {"firing", "resolved"}:
                status = "firing"

            alert_name = str(
                labels.get("alertname")
                or item.get("title")
                or payload.get("title")
                or "Grafana Alert"
            )
            team_slug = str(labels.get("team") or "platform-sre").strip().lower()
            severity = str(labels.get("severity") or "warning").strip().lower()
            summary = str(annotations.get("summary") or annotations.get("description") or alert_name)
            dash_uid = str(annotations.get("__dashboardUid__") or "")
            try:
                panel_id = int(annotations.get("__panelId__") or 0)
            except (ValueError, TypeError):
                panel_id = 0

            fingerprint = str(item.get("fingerprint") or "").strip()
            if not fingerprint:
                fp_seed = f"{instance_id}:{team_slug}:{alert_name}:{sorted(labels.items())}"
                fingerprint = hashlib.sha256(fp_seed.encode("utf-8")).hexdigest()[:16]

            route = self.db.fetchone(
                "SELECT * FROM ephor_alert_routes WHERE instance_id = %s AND team_slug = %s",
                (instance_id, team_slug),
            )
            cooldown = int(route["cooldown_seconds"]) if route else self.default_cooldown_seconds

            existing = self.db.fetchone(
                """
                SELECT * FROM ephor_alert_events
                WHERE fingerprint = %s AND instance_id = %s
                ORDER BY first_seen_at DESC
                LIMIT 1
                """,
                (fingerprint, instance_id),
            )

            now_dt = datetime.now(timezone.utc)
            now_iso = now_dt.isoformat()

            if existing and existing["status"] == "firing":
                if status == "resolved":
                    self.db.execute(
                        """
                        UPDATE ephor_alert_events
                        SET status = 'resolved', last_seen_at = %s, resolved_at = %s
                        WHERE id = %s
                        """,
                        (now_iso, now_iso, existing["id"]),
                    )
                    processed.append({"id": existing["id"], "fingerprint": fingerprint, "action": "resolved"})
                    continue

                # Anti-Alert Storm cooldown check
                last_dt = _parse_iso(existing.get("last_seen_at"))
                if last_dt and (now_dt - last_dt).total_seconds() < cooldown:
                    new_suppressed = int(existing.get("suppressed_count") or 0) + 1
                    self.db.execute(
                        "UPDATE ephor_alert_events SET suppressed_count = %s WHERE id = %s",
                        (new_suppressed, existing["id"]),
                    )
                    suppressed += 1
                    processed.append(
                        {
                            "id": existing["id"],
                            "fingerprint": fingerprint,
                            "action": "suppressed_cooldown",
                            "suppressed_count": new_suppressed,
                        }
                    )
                    continue

                self.db.execute(
                    "UPDATE ephor_alert_events SET last_seen_at = %s WHERE id = %s",
                    (now_iso, existing["id"]),
                )
                event_id = existing["id"]
                action = "updated"
            else:
                event_id = str(uuid.uuid4())
                channel_targets: list[tuple[str, str]] = []
                if route:
                    for ch_name, col_name in (
                        ("slack", "slack_webhook"),
                        ("teams", "teams_webhook"),
                        ("telegram", "telegram_chat_id"),
                        ("discord", "discord_webhook"),
                    ):
                        target_val = str(route.get(col_name) or "").strip()
                        if target_val:
                            channel_targets.append((ch_name, target_val))

                channels_sent = [ch for ch, _ in channel_targets]

                self.db.execute(
                    """
                    INSERT INTO ephor_alert_events
                        (id, fingerprint, instance_id, team_slug, alert_name, severity, status,
                         summary, dashboard_uid, panel_id, labels_json, annotations_json,
                         notified_channels_json, suppressed_count, ticket_id, ticket_url,
                         first_seen_at, last_seen_at, resolved_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0, '', '', %s, %s, %s)
                    """,
                    (
                        event_id,
                        fingerprint,
                        instance_id,
                        team_slug,
                        alert_name,
                        severity,
                        status,
                        summary,
                        dash_uid,
                        panel_id,
                        dumps_json(labels),
                        dumps_json(annotations),
                        dumps_json(channels_sent),
                        now_iso,
                        now_iso,
                        now_iso if status == "resolved" else None,
                    ),
                )

                notif_title = f"[{severity.upper()}] {alert_name}"
                notif_meta = {"instance_id": instance_id, "team": team_slug, "fingerprint": fingerprint}
                if notifier_factory and channel_targets:
                    for ch_name, target_val in channel_targets:
                        try:
                            ch_provider = notifier_factory(ch_name, target_val)
                            ch_provider.send(title=notif_title, message=summary, metadata=notif_meta)
                            notified += 1
                        except Exception as exc:
                            notify_logger.warning(
                                "Notification delivery failed on channel '%s' for team '%s': %s",
                                ch_name,
                                team_slug,
                                exc,
                            )
                            delivery_errors.append({"channel": ch_name, "team": team_slug, "error": type(exc).__name__})
                elif notifier and channels_sent:
                    try:
                        notifier.send(title=notif_title, message=summary, metadata=notif_meta)
                        notified += 1
                    except Exception as exc:
                        notify_logger.warning("Notification delivery failed for team '%s': %s", team_slug, exc)
                        delivery_errors.append({"channel": "default", "team": team_slug, "error": type(exc).__name__})
                action = "created"

            processed.append({"id": event_id, "fingerprint": fingerprint, "action": action})

        return {
            "instance_id": instance_id,
            "processed_count": len(processed),
            "suppressed_count": suppressed,
            "notified_count": notified,
            "delivery_errors": delivery_errors,
            "events": processed,
        }

    def list_events(self, instance_id: str = "", status: str = "", limit: int = 100) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 300))
        clauses: list[str] = []
        params: list[Any] = []
        if instance_id:
            clauses.append("instance_id = %s")
            params.append(instance_id)
        if status in {"firing", "resolved"}:
            clauses.append("status = %s")
            params.append(status)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(safe_limit)
        rows = self.db.fetchall(
            f"SELECT * FROM ephor_alert_events {where} ORDER BY last_seen_at DESC LIMIT %s",
            tuple(params),
        )
        result: list[dict[str, Any]] = []
        for row in rows:
            row["labels"] = loads_json(row.pop("labels_json", "{}"), {})
            row["annotations"] = loads_json(row.pop("annotations_json", "{}"), {})
            row["notified_channels"] = loads_json(row.pop("notified_channels_json", "[]"), [])
            row["first_seen_at"] = str(row["first_seen_at"])
            row["last_seen_at"] = str(row["last_seen_at"])
            row["resolved_at"] = str(row["resolved_at"]) if row.get("resolved_at") else None
            result.append(row)
        return result

    def open_ticket_for_event(
        self,
        *,
        event_id: str,
        ticketing_provider: Any,
        actor_email: str,
    ) -> dict[str, Any]:
        """1-click ticket opening with anti-duplicate lock and resolved-alert block."""
        event = self.db.fetchone("SELECT * FROM ephor_alert_events WHERE id = %s", (event_id,))
        if not event:
            raise KeyError(f"Incident event '{event_id}' not found.")

        if event["status"] == "resolved":
            raise SecurityError("Cannot open a ticket for an alert that is already resolved.")

        if str(event.get("ticket_id") or "").strip():
            raise ValueError(
                f"Ticket '{event['ticket_id']}' already exists for this incident (anti-duplicate lock)."
            )

        route = self.db.fetchone(
            "SELECT ticketing_project FROM ephor_alert_routes WHERE instance_id = %s AND team_slug = %s",
            (event["instance_id"], event["team_slug"]),
        )
        project_key = (route["ticketing_project"] if route and route.get("ticketing_project") else "OPS")

        ticket = ticketing_provider.create_ticket(
            project=project_key,
            title=f"[{event['severity'].upper()}] {event['alert_name']} ({event['instance_id']})",
            description=(
                f"Opened from Ephor Incident Center by {actor_email}.\n"
                f"Instance: {event['instance_id']}\n"
                f"Team: {event['team_slug']}\n"
                f"Fingerprint: {event['fingerprint']}\n"
                f"Summary: {event['summary']}"
            ),
            labels=[event["team_slug"], event["severity"], "ephor-incident"],
        )

        self.db.execute(
            "UPDATE ephor_alert_events SET ticket_id = %s, ticket_url = %s WHERE id = %s",
            (ticket["ticket_id"], ticket["ticket_url"], event_id),
        )
        return {
            "event_id": event_id,
            "ticket_id": ticket["ticket_id"],
            "ticket_url": ticket["ticket_url"],
            "provider": ticket.get("provider", "ticketing"),
        }
