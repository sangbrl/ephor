"""Continuous Drift Detection engine: Git manifests vs Live Grafana state."""

from __future__ import annotations

from typing import Any


def compute_drift(
    instance_id: str,
    git_dashboards: list[dict[str, Any]],
    live_dashboards: list[dict[str, Any]],
    git_alerts: list[dict[str, Any]] | None = None,
    live_alerts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compare desired state in Git against live Grafana objects."""
    git_dash_map = {d["uid"]: d for d in git_dashboards if d.get("uid")}
    live_dash_map = {d["uid"]: d for d in live_dashboards if d.get("uid")}

    drifts: list[dict[str, Any]] = []

    # 1. Live dashboards not tracked in Git (unmanaged/orphan)
    for uid, live in live_dash_map.items():
        if uid not in git_dash_map:
            drifts.append(
                {
                    "resource_type": "dashboard",
                    "uid": uid,
                    "title": live.get("title", uid),
                    "drift_type": "unmanaged_in_grafana",
                    "severity": "high",
                    "detail": "Dashboard exists live in Grafana but has no corresponding Git manifest.",
                }
            )
        else:
            git_item = git_dash_map[uid]
            live_tags = sorted(set(live.get("tags") or []))
            git_tags = sorted(set(git_item.get("tags") or []))
            if live.get("title") != git_item.get("title") or live_tags != git_tags or (
                live.get("version") and git_item.get("version") and live["version"] != git_item["version"]
            ):
                drifts.append(
                    {
                        "resource_type": "dashboard",
                        "uid": uid,
                        "title": live.get("title", uid),
                        "drift_type": "modified_in_grafana",
                        "severity": "medium",
                        "detail": "Live dashboard diverged from Git (title, tags, or version mismatch).",
                        "git_state": {"title": git_item.get("title"), "tags": git_tags},
                        "live_state": {"title": live.get("title"), "tags": live_tags},
                    }
                )

    # 2. Git dashboards missing in live Grafana
    for uid, git_item in git_dash_map.items():
        if uid not in live_dash_map:
            drifts.append(
                {
                    "resource_type": "dashboard",
                    "uid": uid,
                    "title": git_item.get("title", uid),
                    "drift_type": "missing_in_grafana",
                    "severity": "high",
                    "detail": "Dashboard is declared in Git but missing from live Grafana instance.",
                }
            )

    # 3. Alert rules drift
    git_alert_map = {a["uid"]: a for a in (git_alerts or []) if a.get("uid")}
    live_alert_map = {a["uid"]: a for a in (live_alerts or []) if a.get("uid")}

    for uid, live_a in live_alert_map.items():
        if uid not in git_alert_map:
            drifts.append(
                {
                    "resource_type": "alert_rule",
                    "uid": uid,
                    "title": live_a.get("title", uid),
                    "drift_type": "unmanaged_in_grafana",
                    "severity": "medium",
                    "detail": "Alert rule exists in Grafana without Git provisioning.",
                }
            )
        else:
            git_a = git_alert_map[uid]
            if bool(live_a.get("isPaused")) != bool(git_a.get("isPaused")):
                drifts.append(
                    {
                        "resource_type": "alert_rule",
                        "uid": uid,
                        "title": live_a.get("title", uid),
                        "drift_type": "pause_state_drift",
                        "severity": "high",
                        "detail": (
                            f"Alert pause state drifted: Git expects isPaused={bool(git_a.get('isPaused'))}, "
                            f"live Grafana has isPaused={bool(live_a.get('isPaused'))}."
                        ),
                    }
                )

    summary = {
        "total_drifts": len(drifts),
        "unmanaged_in_grafana": sum(1 for d in drifts if d["drift_type"] == "unmanaged_in_grafana"),
        "modified_in_grafana": sum(1 for d in drifts if d["drift_type"] == "modified_in_grafana"),
        "missing_in_grafana": sum(1 for d in drifts if d["drift_type"] == "missing_in_grafana"),
        "pause_state_drift": sum(1 for d in drifts if d["drift_type"] == "pause_state_drift"),
    }

    return {
        "instance_id": instance_id,
        "in_sync": len(drifts) == 0,
        "summary": summary,
        "drifts": drifts[:200],
    }
