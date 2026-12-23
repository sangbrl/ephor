"""Standalone Ephor CLI: ephor audit | ephor lint | ephor diff | ephor apply."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

import yaml

from backend.core.auditor import evaluate_governance, generate_audit_pdf
from backend.core.config import Settings, load_instances
from backend.core.drift import compute_drift
from backend.core.grafana_client import GrafanaClient
from backend.core.renderer import render_service
from backend.core.validator import lint_service_spec
from backend.demo.generator import generate_demo_grafana_state
from backend.providers.registry import get_secret_provider


def _select_instance(instance_id: str):
    cfg = Settings.from_env()
    instances = {i.id: i for i in load_instances(cfg.instances_file)}
    if instance_id not in instances:
        available = ", ".join(instances.keys())
        raise SystemExit(f"Error: instance '{instance_id}' not found. Available: {available}")
    return cfg, instances[instance_id]


def _load_grafana_state(cfg: Settings, inst, git_dir: str = "") -> dict:
    if cfg.demo_mode:
        return generate_demo_grafana_state(inst.id)
    secret_provider = get_secret_provider(cfg.secret_provider)
    return GrafanaClient(inst, secret_provider).fetch_live_state(git_repo_dir=git_dir)


def cmd_audit(args: argparse.Namespace) -> int:
    cfg, inst = _select_instance(args.instance)
    state = _load_grafana_state(cfg, inst)
    report = evaluate_governance(
        inst.id,
        state["dashboards"],
        state["alerts"],
        state["notification_policies"],
    )

    if args.pdf:
        pdf_path = Path(args.pdf)
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        pdf_path.write_bytes(generate_audit_pdf(report, instance_name=inst.name))
        print(f"PDF report saved to {pdf_path}")

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    m = report["metrics"]
    print(f"Ephor Governance Audit — {inst.name} ({inst.id})")
    print("=" * 60)
    print(f"Governance Score : {report['score']} / 100")
    print(
        f"Dashboards       : {m['dashboards_total']} total "
        f"({m['primary_dashboards']} primary, {m['subdashboards_total']} sub-dashboards, "
        f"{m['dashboards_provisioned_pct']}% GitOps)"
    )
    print(
        f"Alert Rules      : {m['alerts_total']} total "
        f"({m['alerts_linked_pct']}% panel-linked, {m['alerts_paused']} paused)"
    )
    print(f"Policy Nodes     : {m['notification_policy_nodes']}")
    print(f"Findings         : {report['findings_count']}")
    print("\nTop Prioritized Actions:")
    for act in report["action_plan"]:
        print(f"  [{act['priority']}] {act['title']} — {act['impact']}")
    return 0


def cmd_lint(args: argparse.Namespace) -> int:
    _cfg, inst = _select_instance(args.instance)
    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        print(f"Error: file not found: {manifest_path}", file=sys.stderr)
        return 2

    spec = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    result = lint_service_spec(spec, inst)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if result["valid"] else "FAIL"
        print(f"ephor lint [{status}] — {manifest_path} (instance={inst.id})")
        for issue in result["issues"]:
            print(f"  [{issue['severity'].upper()}] {issue['code']} ({issue['field']}): {issue['message']}")
    return 0 if result["valid"] else 1


def cmd_diff(args: argparse.Namespace) -> int:
    cfg, inst = _select_instance(args.instance)
    state = _load_grafana_state(cfg, inst, git_dir=getattr(args, "git_dir", ""))
    drift = compute_drift(
        inst.id,
        git_dashboards=state["git_dashboards"],
        live_dashboards=state["dashboards"],
        git_alerts=state["git_alerts"],
        live_alerts=state["alerts"],
    )
    if args.json:
        print(json.dumps(drift, indent=2, ensure_ascii=False))
        return 0 if drift["in_sync"] else 1

    s = drift["summary"]
    print(f"Ephor Drift Detection — {inst.name} ({inst.id})")
    print("=" * 60)
    print(f"In Sync              : {drift['in_sync']}")
    print(f"Total Drifts         : {s['total_drifts']}")
    print(f"Unmanaged in Grafana : {s['unmanaged_in_grafana']}")
    print(f"Modified in Grafana  : {s['modified_in_grafana']}")
    print(f"Missing in Grafana   : {s['missing_in_grafana']}")
    print(f"Pause State Drift    : {s['pause_state_drift']}")
    return 0 if drift["in_sync"] else 1


def cmd_apply(args: argparse.Namespace) -> int:
    _cfg, inst = _select_instance(args.instance)
    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        print(f"Error: file not found: {manifest_path}", file=sys.stderr)
        return 2

    spec = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    lint = lint_service_spec(spec, inst)
    if not lint["valid"]:
        print("Blocking governance errors found; aborting apply:", file=sys.stderr)
        for issue in lint["issues"]:
            if issue["severity"] == "error":
                print(f"  {issue['code']} ({issue['field']}): {issue['message']}", file=sys.stderr)
        return 1

    rendered = render_service(spec, inst)
    out_dir = Path(args.out)
    for rel_path, content in rendered["files"].items():
        target = out_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        print(f"Wrote {target}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ephor",
        description="Ephor CLI — Observability as Code & Governance for Grafana",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="Run read-only Grafana governance audit")
    p_audit.add_argument("--instance", default="production", help="Target Grafana instance ID")
    p_audit.add_argument("--pdf", default="", help="Optional output path for executive A4 PDF report")
    p_audit.add_argument("--json", action="store_true", help="Output raw JSON")
    p_audit.set_defaults(func=cmd_audit)

    p_lint = sub.add_parser("lint", help="Validate a Service YAML manifest against governance rules")
    p_lint.add_argument("manifest", help="Path to Service YAML manifest")
    p_lint.add_argument("--instance", default="production", help="Target Grafana instance ID")
    p_lint.add_argument("--json", action="store_true", help="Output raw JSON")
    p_lint.set_defaults(func=cmd_lint)

    p_diff = sub.add_parser("diff", help="Detect drift between Git manifests and live Grafana state")
    p_diff.add_argument("--instance", default="production", help="Target Grafana instance ID")
    p_diff.add_argument("--git-dir", default="", help="Optional local Git repository directory with dashboards/ and alerting/")
    p_diff.add_argument("--json", action="store_true", help="Output raw JSON")
    p_diff.set_defaults(func=cmd_diff)

    p_apply = sub.add_parser("apply", help="Render validated Grafana artifacts (schemaVersion 42 + Alerts + Terraform)")
    p_apply.add_argument("manifest", help="Path to Service YAML manifest")
    p_apply.add_argument("--instance", default="production", help="Target Grafana instance ID")
    p_apply.add_argument("--out", default="./ephor-out", help="Output directory for generated artifacts")
    p_apply.set_defaults(func=cmd_apply)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
