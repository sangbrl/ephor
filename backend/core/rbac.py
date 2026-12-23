"""RBAC, OIDC Team Sync, Bootstrap Admins, and 3-layer Squad isolation."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from backend.core.db import Database, utcnow_iso
from backend.core.security import SecurityError, sanitize_identifier

VALID_ROLES = ("Viewer", "Editor", "Admin")
ROLE_ORDER = {"Viewer": 1, "Editor": 2, "Admin": 3}


@dataclass
class UserContext:
    id: str
    email: str
    display_name: str
    role: str
    teams: list[str] = field(default_factory=list)  # list of team slugs

    @property
    def is_admin(self) -> bool:
        return self.role == "Admin"

    @property
    def is_editor(self) -> bool:
        return ROLE_ORDER.get(self.role, 0) >= ROLE_ORDER["Editor"]

    def can_manage_squad(self, squad_slug: str) -> bool:
        if self.is_admin:
            return True
        if not self.is_editor:
            return False
        return squad_slug in self.teams

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "email": self.email,
            "display_name": self.display_name,
            "role": self.role,
            "teams": list(self.teams),
            "permissions": {
                "can_view": True,
                "can_edit": self.is_editor,
                "can_admin": self.is_admin,
            },
        }


class RBACService:
    """PostgreSQL-backed RBAC with EPHOR_BOOTSTRAP_ADMINS and OIDC X-Forwarded-Groups sync."""

    def __init__(self, db: Database, bootstrap_admins: list[str] | None = None) -> None:
        self.db = db
        self.bootstrap_admins = {a.strip().lower() for a in (bootstrap_admins or []) if a.strip()}
        self._bootstrap_initial_admins()

    def _bootstrap_initial_admins(self) -> None:
        now = utcnow_iso()
        for email in sorted(self.bootstrap_admins):
            existing = self.db.fetchone("SELECT id, role FROM ephor_users WHERE email = %s", (email,))
            if existing is None:
                self.db.execute(
                    """
                    INSERT INTO ephor_users (id, email, display_name, role, source, created_at, updated_at)
                    VALUES (%s, %s, %s, 'Admin', 'bootstrap', %s, %s)
                    """,
                    (str(uuid.uuid4()), email, email.split("@")[0].replace(".", " ").title(), now, now),
                )
            elif existing["role"] != "Admin":
                self.db.execute(
                    "UPDATE ephor_users SET role = 'Admin', updated_at = %s WHERE id = %s",
                    (now, existing["id"]),
                )

    def ensure_team(self, slug: str, name: str, idp_group: str = "", grafana_team_id: str = "") -> dict[str, Any]:
        clean_slug = sanitize_identifier(slug, "team slug").lower()
        existing = self.db.fetchone("SELECT * FROM ephor_teams WHERE slug = %s", (clean_slug,))
        if existing:
            return existing
        team_id = str(uuid.uuid4())
        now = utcnow_iso()
        self.db.execute(
            """
            INSERT INTO ephor_teams (id, slug, name, idp_group, grafana_team_id, created_at)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (team_id, clean_slug, name.strip() or clean_slug, idp_group.strip(), grafana_team_id.strip(), now),
        )
        return {
            "id": team_id,
            "slug": clean_slug,
            "name": name.strip() or clean_slug,
            "idp_group": idp_group.strip(),
            "grafana_team_id": grafana_team_id.strip(),
            "created_at": now,
        }

    def resolve_user(
        self,
        *,
        email: str,
        display_name: str = "",
        forwarded_groups: str = "",
    ) -> UserContext:
        """Resolve or auto-provision an OIDC user and sync teams from X-Forwarded-Groups."""
        norm_email = (email or "viewer@acme.example.com").strip().lower()
        now = utcnow_iso()
        row = self.db.fetchone("SELECT * FROM ephor_users WHERE email = %s", (norm_email,))

        if row is None:
            role = "Admin" if norm_email in self.bootstrap_admins else "Viewer"
            user_id = str(uuid.uuid4())
            name = display_name.strip() or norm_email.split("@")[0].replace(".", " ").title()
            self.db.execute(
                """
                INSERT INTO ephor_users (id, email, display_name, role, source, created_at, updated_at)
                VALUES (%s, %s, %s, %s, 'oidc', %s, %s)
                """,
                (user_id, norm_email, name, role, now, now),
            )
        else:
            user_id = row["id"]
            role = row["role"]
            name = row["display_name"] or display_name.strip() or norm_email

        if forwarded_groups:
            self._sync_idp_groups(user_id, forwarded_groups)

        teams = self.get_user_team_slugs(user_id)
        return UserContext(id=user_id, email=norm_email, display_name=name, role=role, teams=teams)

    def _sync_idp_groups(self, user_id: str, forwarded_groups: str) -> None:
        """Sync OIDC X-Forwarded-Groups header against ephor_teams.idp_group."""
        groups = {g.strip() for g in forwarded_groups.split(",") if g.strip()}
        if not groups:
            return
        all_teams = self.db.fetchall("SELECT id, slug, idp_group FROM ephor_teams WHERE idp_group != ''")
        for team in all_teams:
            if team["idp_group"] in groups or team["slug"] in groups:
                exists = self.db.fetchone(
                    "SELECT 1 AS ok FROM ephor_user_teams WHERE user_id = %s AND team_id = %s",
                    (user_id, team["id"]),
                )
                if not exists:
                    self.db.execute(
                        "INSERT INTO ephor_user_teams (user_id, team_id) VALUES (%s, %s)",
                        (user_id, team["id"]),
                    )

    def get_user_team_slugs(self, user_id: str) -> list[str]:
        rows = self.db.fetchall(
            """
            SELECT t.slug
            FROM ephor_teams t
            INNER JOIN ephor_user_teams ut ON ut.team_id = t.id
            WHERE ut.user_id = %s
            ORDER BY t.slug
            """,
            (user_id,),
        )
        return [r["slug"] for r in rows]

    def set_user_role(self, user_id: str, role: str) -> dict[str, Any]:
        if role not in VALID_ROLES:
            raise SecurityError(f"Invalid role '{role}'. Must be one of {VALID_ROLES}.")
        existing = self.db.fetchone("SELECT * FROM ephor_users WHERE id = %s", (user_id,))
        if not existing:
            raise KeyError(f"User '{user_id}' not found.")
        now = utcnow_iso()
        self.db.execute(
            "UPDATE ephor_users SET role = %s, updated_at = %s WHERE id = %s",
            (role, now, user_id),
        )
        updated = self.db.fetchone("SELECT * FROM ephor_users WHERE id = %s", (user_id,))
        assert updated is not None
        updated["teams"] = self.get_user_team_slugs(user_id)
        return updated

    def set_user_teams(self, user_id: str, team_slugs: list[str]) -> list[str]:
        existing = self.db.fetchone("SELECT id FROM ephor_users WHERE id = %s", (user_id,))
        if not existing:
            raise KeyError(f"User '{user_id}' not found.")
        self.db.execute("DELETE FROM ephor_user_teams WHERE user_id = %s", (user_id,))
        assigned: list[str] = []
        for slug in team_slugs:
            team = self.db.fetchone("SELECT id, slug FROM ephor_teams WHERE slug = %s", (slug,))
            if team:
                self.db.execute(
                    "INSERT INTO ephor_user_teams (user_id, team_id) VALUES (%s, %s)",
                    (user_id, team["id"]),
                )
                assigned.append(team["slug"])
        return assigned

    def list_users(self) -> list[dict[str, Any]]:
        rows = self.db.fetchall("SELECT * FROM ephor_users ORDER BY role, email")
        for row in rows:
            row["teams"] = self.get_user_team_slugs(row["id"])
        return rows

    def list_teams(self) -> list[dict[str, Any]]:
        rows = self.db.fetchall("SELECT * FROM ephor_teams ORDER BY name")
        for row in rows:
            count_row = self.db.fetchone(
                "SELECT COUNT(*) AS cnt FROM ephor_user_teams WHERE team_id = %s",
                (row["id"],),
            )
            row["member_count"] = int(count_row["cnt"]) if count_row else 0
        return rows

    def check_git_ownership(self, user: UserContext, manifest_squad: str, target_path: str = "") -> None:
        """Layer 3 isolation: prevent Editors from overwriting another Squad's Git manifests."""
        if user.is_admin:
            return
        if not user.is_editor:
            raise PermissionError("Viewer role cannot create or modify Git manifests.")
        if manifest_squad and manifest_squad not in user.teams:
            raise PermissionError(
                f"User '{user.email}' does not own squad '{manifest_squad}' (Git ownership guardrail)."
            )
        if target_path:
            normalized = target_path.replace("\\", "/").lower()
            if manifest_squad and f"/{manifest_squad.lower()}/" not in f"/{normalized}/":
                # If path explicitly references another squad, block it
                for team in self.list_teams():
                    slug = team["slug"].lower()
                    if slug != manifest_squad.lower() and f"/{slug}/" in f"/{normalized}/":
                        raise PermissionError(
                            f"Target path '{target_path}' belongs to another squad '{slug}'."
                        )
