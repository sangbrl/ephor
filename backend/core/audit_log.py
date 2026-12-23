"""Immutable audit trail (ephor_audit_log) for administrative and GitOps actions."""

from __future__ import annotations

import uuid
from typing import Any

from backend.core.db import Database, dumps_json, loads_json, utcnow_iso


class AuditLogService:
    """Append-only audit trail persisted in ephor_audit_log."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def record(
        self,
        *,
        actor_email: str,
        actor_role: str,
        action: str,
        resource_type: str,
        resource_id: str = "",
        instance_id: str = "",
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entry_id = str(uuid.uuid4())
        created_at = utcnow_iso()
        self.db.execute(
            """
            INSERT INTO ephor_audit_log
                (id, actor_email, actor_role, action, resource_type, resource_id, instance_id, details_json, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                entry_id,
                actor_email.lower(),
                actor_role,
                action,
                resource_type,
                resource_id,
                instance_id,
                dumps_json(details or {}),
                created_at,
            ),
        )
        return {
            "id": entry_id,
            "actor_email": actor_email.lower(),
            "actor_role": actor_role,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "instance_id": instance_id,
            "details": details or {},
            "created_at": created_at,
        }

    def list_entries(self, limit: int = 100, instance_id: str = "") -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 500))
        if instance_id:
            rows = self.db.fetchall(
                """
                SELECT id, actor_email, actor_role, action, resource_type, resource_id,
                       instance_id, details_json, created_at
                FROM ephor_audit_log
                WHERE instance_id = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (instance_id, safe_limit),
            )
        else:
            rows = self.db.fetchall(
                """
                SELECT id, actor_email, actor_role, action, resource_type, resource_id,
                       instance_id, details_json, created_at
                FROM ephor_audit_log
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (safe_limit,),
            )

        result: list[dict[str, Any]] = []
        for row in rows:
            result.append(
                {
                    "id": row["id"],
                    "actor_email": row["actor_email"],
                    "actor_role": row["actor_role"],
                    "action": row["action"],
                    "resource_type": row["resource_type"],
                    "resource_id": row["resource_id"],
                    "instance_id": row["instance_id"],
                    "details": loads_json(row.get("details_json"), {}),
                    "created_at": str(row["created_at"]),
                }
            )
        return result
