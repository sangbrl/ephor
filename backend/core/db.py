"""Database layer for Ephor: PostgreSQL (psycopg_pool) with SQLite fallback for DEMO_MODE/tests."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

try:
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool
except ImportError:  # pragma: no cover
    ConnectionPool = None  # type: ignore[assignment]
    dict_row = None  # type: ignore[assignment]


POSTGRES_SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS ephor_users (
        id TEXT PRIMARY KEY,
        email TEXT UNIQUE NOT NULL,
        display_name TEXT NOT NULL DEFAULT '',
        role TEXT NOT NULL DEFAULT 'Viewer',
        source TEXT NOT NULL DEFAULT 'oidc',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ephor_teams (
        id TEXT PRIMARY KEY,
        slug TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        idp_group TEXT NOT NULL DEFAULT '',
        grafana_team_id TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ephor_user_teams (
        user_id TEXT NOT NULL REFERENCES ephor_users(id) ON DELETE CASCADE,
        team_id TEXT NOT NULL REFERENCES ephor_teams(id) ON DELETE CASCADE,
        PRIMARY KEY (user_id, team_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ephor_audit_log (
        id TEXT PRIMARY KEY,
        actor_email TEXT NOT NULL,
        actor_role TEXT NOT NULL,
        action TEXT NOT NULL,
        resource_type TEXT NOT NULL,
        resource_id TEXT NOT NULL DEFAULT '',
        instance_id TEXT NOT NULL DEFAULT '',
        details_json TEXT NOT NULL DEFAULT '{}',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ephor_audit_snapshots (
        id TEXT PRIMARY KEY,
        instance_id TEXT NOT NULL,
        score INTEGER NOT NULL,
        dashboards_total INTEGER NOT NULL DEFAULT 0,
        subdashboards_total INTEGER NOT NULL DEFAULT 0,
        alerts_total INTEGER NOT NULL DEFAULT 0,
        provisioned_pct DOUBLE PRECISION NOT NULL DEFAULT 0,
        findings_count INTEGER NOT NULL DEFAULT 0,
        summary_json TEXT NOT NULL DEFAULT '{}',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ephor_alert_routes (
        id TEXT PRIMARY KEY,
        instance_id TEXT NOT NULL,
        team_slug TEXT NOT NULL,
        team_name TEXT NOT NULL,
        slack_webhook TEXT NOT NULL DEFAULT '',
        teams_webhook TEXT NOT NULL DEFAULT '',
        telegram_chat_id TEXT NOT NULL DEFAULT '',
        discord_webhook TEXT NOT NULL DEFAULT '',
        ticketing_project TEXT NOT NULL DEFAULT '',
        cooldown_seconds INTEGER NOT NULL DEFAULT 300,
        updated_by TEXT NOT NULL DEFAULT 'system',
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (instance_id, team_slug)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ephor_alert_events (
        id TEXT PRIMARY KEY,
        fingerprint TEXT NOT NULL,
        instance_id TEXT NOT NULL,
        team_slug TEXT NOT NULL DEFAULT 'platform-sre',
        alert_name TEXT NOT NULL,
        severity TEXT NOT NULL DEFAULT 'warning',
        status TEXT NOT NULL DEFAULT 'firing',
        summary TEXT NOT NULL DEFAULT '',
        dashboard_uid TEXT NOT NULL DEFAULT '',
        panel_id INTEGER NOT NULL DEFAULT 0,
        labels_json TEXT NOT NULL DEFAULT '{}',
        annotations_json TEXT NOT NULL DEFAULT '{}',
        notified_channels_json TEXT NOT NULL DEFAULT '[]',
        suppressed_count INTEGER NOT NULL DEFAULT 0,
        ticket_id TEXT NOT NULL DEFAULT '',
        ticket_url TEXT NOT NULL DEFAULT '',
        first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        resolved_at TIMESTAMPTZ
    )
    """,
]

SQLITE_SCHEMA_STATEMENTS = [
    stmt.replace("TIMESTAMPTZ", "TEXT").replace("NOW()", "CURRENT_TIMESTAMP").replace("DOUBLE PRECISION", "REAL")
    for stmt in POSTGRES_SCHEMA_STATEMENTS
]


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Unified database adapter: PostgreSQL via psycopg_pool or local SQLite fallback."""

    def __init__(self, database_url: str = "") -> None:
        self.database_url = database_url.strip()
        self.is_postgres = self.database_url.startswith(("postgresql://", "postgres://"))
        self._pool: Any = None
        self._sqlite_conn: sqlite3.Connection | None = None
        self._sqlite_lock = threading.RLock()

        if self.is_postgres:
            if ConnectionPool is None:
                raise RuntimeError("psycopg_pool is required for PostgreSQL connections.")
            self._pool = ConnectionPool(
                conninfo=self.database_url,
                min_size=1,
                max_size=10,
                kwargs={"row_factory": dict_row},
            )
        else:
            if self.database_url.startswith("sqlite:///"):
                sqlite_path = self.database_url.removeprefix("sqlite:///")
                if sqlite_path != ":memory:":
                    Path(sqlite_path).parent.mkdir(parents=True, exist_ok=True)
            else:
                sqlite_path = ":memory:"
            self._sqlite_conn = sqlite3.connect(sqlite_path, check_same_thread=False)
            self._sqlite_conn.row_factory = sqlite3.Row
            self._sqlite_conn.execute("PRAGMA foreign_keys = ON")

        self.init_schema()

    def init_schema(self) -> None:
        statements = POSTGRES_SCHEMA_STATEMENTS if self.is_postgres else SQLITE_SCHEMA_STATEMENTS
        with self.connection() as conn:
            if self.is_postgres:
                with conn.cursor() as cur:
                    for stmt in statements:
                        cur.execute(stmt)
                conn.commit()
            else:
                for stmt in statements:
                    conn.execute(stmt)
                conn.commit()

    @contextmanager
    def connection(self) -> Iterator[Any]:
        if self.is_postgres:
            with self._pool.connection() as conn:
                yield conn
        else:
            with self._sqlite_lock:
                assert self._sqlite_conn is not None
                yield self._sqlite_conn

    def _adapt_sql(self, sql: str) -> str:
        if self.is_postgres:
            return sql
        return sql.replace("%s", "?")

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        query = self._adapt_sql(sql)
        with self.connection() as conn:
            if self.is_postgres:
                with conn.cursor() as cur:
                    cur.execute(query, params)
                conn.commit()
            else:
                conn.execute(query, params)
                conn.commit()

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        query = self._adapt_sql(sql)
        with self.connection() as conn:
            if self.is_postgres:
                with conn.cursor() as cur:
                    cur.execute(query, params)
                    row = cur.fetchone()
                    return dict(row) if row else None
            else:
                cur = conn.execute(query, params)
                row = cur.fetchone()
                return dict(row) if row else None

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        query = self._adapt_sql(sql)
        with self.connection() as conn:
            if self.is_postgres:
                with conn.cursor() as cur:
                    cur.execute(query, params)
                    rows = cur.fetchall()
                    return [dict(r) for r in rows]
            else:
                cur = conn.execute(query, params)
                rows = cur.fetchall()
                return [dict(r) for r in rows]

    def health_check(self) -> dict[str, Any]:
        """Real database probe for /health endpoint."""
        try:
            row = self.fetchone("SELECT 1 AS ok")
            ok = bool(row and row.get("ok") == 1)
            return {
                "ok": ok,
                "engine": "postgresql" if self.is_postgres else "sqlite",
            }
        except Exception:  # pragma: no cover
            return {
                "ok": False,
                "engine": "postgresql" if self.is_postgres else "sqlite",
                "error": "database_unavailable",
            }

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
        if self._sqlite_conn is not None:
            self._sqlite_conn.close()


def dumps_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def loads_json(raw: str | None, default: Any = None) -> Any:
    if not raw:
        return {} if default is None else default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {} if default is None else default
