#!/usr/bin/env python3
"""Single-source-of-truth versioning tool for Ephor (SemVer 2.0.0 + PEP 440 sync).

Usage:
  python3 scripts/version.py show
  python3 scripts/version.py check
  python3 scripts/version.py set 0.1.0-rc.1
  python3 scripts/version.py bump patch|minor|major|rc|release|dev
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / "VERSION"
PYPROJECT_FILE = ROOT / "pyproject.toml"
BACKEND_INIT_FILE = ROOT / "backend" / "__init__.py"
CHART_FILE = ROOT / "charts" / "ephor" / "Chart.yaml"
FRONTEND_PKG_FILE = ROOT / "frontend" / "package.json"
NFPM_FILE = ROOT / "packaging" / "nfpm.yaml"

SEMVER_RE = re.compile(
    r"^(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<pre>(?:dev|rc\.(?:[1-9]\d*)|alpha\.(?:[1-9]\d*)|beta\.(?:[1-9]\d*))))?$"
)


def parse_semver(raw: str) -> tuple[int, int, int, str]:
    cleaned = raw.strip().lstrip("v")
    match = SEMVER_RE.match(cleaned)
    if not match:
        raise ValueError(
            f"Invalid version '{raw}'. Expected X.Y.Z, X.Y.Z-dev, or X.Y.Z-rc.N (e.g. 0.1.0-rc.1)."
        )
    return (
        int(match.group("major")),
        int(match.group("minor")),
        int(match.group("patch")),
        match.group("pre") or "",
    )


def semver_to_pep440(version: str) -> str:
    """Convert SemVer 2.0.0 string to PEP 440 for pyproject.toml."""
    major, minor, patch, pre = parse_semver(version)
    base = f"{major}.{minor}.{patch}"
    if not pre:
        return base
    if pre == "dev":
        return f"{base}.dev0"
    if pre.startswith("rc."):
        return f"{base}rc{pre.split('.', 1)[1]}"
    if pre.startswith("alpha."):
        return f"{base}a{pre.split('.', 1)[1]}"
    if pre.startswith("beta."):
        return f"{base}b{pre.split('.', 1)[1]}"
    return base


def compute_bump(current: str, mode: str) -> str:
    major, minor, patch, pre = parse_semver(current)
    if mode == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if mode == "minor":
        return f"{major}.{minor + 1}.0"
    if mode == "major":
        return f"{major + 1}.0.0"
    if mode == "release":
        return f"{major}.{minor}.{patch}"
    if mode == "dev":
        if pre:
            return f"{major}.{minor}.{patch}-dev"
        return f"{major}.{minor + 1}.0-dev"
    if mode == "rc":
        if pre.startswith("rc."):
            rc_num = int(pre.split(".", 1)[1]) + 1
            return f"{major}.{minor}.{patch}-rc.{rc_num}"
        if pre == "dev":
            return f"{major}.{minor}.{patch}-rc.1"
        return f"{major}.{minor + 1}.0-rc.1"
    raise ValueError(f"Unsupported bump mode: {mode}")


def read_current_version() -> str:
    return VERSION_FILE.read_text(encoding="utf-8").strip()


def sync_all_files(version: str) -> None:
    """Write normalized version across VERSION and all project manifests."""
    parse_semver(version)
    pep440 = semver_to_pep440(version)

    VERSION_FILE.write_text(f"{version}\n", encoding="utf-8")

    # pyproject.toml (PEP 440)
    py_text = PYPROJECT_FILE.read_text(encoding="utf-8")
    py_updated, count = re.subn(
        r'(?m)^version\s*=\s*"[^"]+"',
        f'version = "{pep440}"',
        py_text,
        count=1,
    )
    if count != 1:
        raise RuntimeError("Could not update version in pyproject.toml")
    PYPROJECT_FILE.write_text(py_updated, encoding="utf-8")

    # backend/__init__.py (SemVer)
    init_text = BACKEND_INIT_FILE.read_text(encoding="utf-8")
    init_updated, count = re.subn(
        r'(?m)^__version__\s*=\s*"[^"]+"',
        f'__version__ = "{version}"',
        init_text,
        count=1,
    )
    if count != 1:
        raise RuntimeError("Could not update __version__ in backend/__init__.py")
    BACKEND_INIT_FILE.write_text(init_updated, encoding="utf-8")

    # charts/ephor/Chart.yaml (SemVer)
    chart_text = CHART_FILE.read_text(encoding="utf-8")
    chart_updated = re.sub(r"(?m)^version:\s*.*$", f"version: {version}", chart_text, count=1)
    chart_updated = re.sub(r'(?m)^appVersion:\s*"[^"]+"', f'appVersion: "{version}"', chart_updated, count=1)
    CHART_FILE.write_text(chart_updated, encoding="utf-8")

    # frontend/package.json (SemVer)
    pkg = json.loads(FRONTEND_PKG_FILE.read_text(encoding="utf-8"))
    pkg["version"] = version
    FRONTEND_PKG_FILE.write_text(json.dumps(pkg, indent=2) + "\n", encoding="utf-8")

    # packaging/nfpm.yaml default fallback version
    nfpm_text = NFPM_FILE.read_text(encoding="utf-8")
    nfpm_updated, count = re.subn(
        r'(?m)^version:\s*"\$\{EPHOR_VERSION:-[^}]+\}"',
        f'version: "${{EPHOR_VERSION:-{version}}}"',
        nfpm_text,
        count=1,
    )
    if count != 1:
        raise RuntimeError("Could not update version in packaging/nfpm.yaml")
    NFPM_FILE.write_text(nfpm_updated, encoding="utf-8")


def check_sync() -> list[str]:
    """Verify all version-bearing files match VERSION. Returns list of mismatches."""
    version = read_current_version()
    parse_semver(version)
    expected_pep440 = semver_to_pep440(version)
    errors: list[str] = []

    py_match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', PYPROJECT_FILE.read_text(encoding="utf-8"))
    if not py_match or py_match.group(1) != expected_pep440:
        errors.append(
            f"pyproject.toml has '{py_match.group(1) if py_match else 'missing'}', expected '{expected_pep440}'"
        )

    init_match = re.search(r'(?m)^__version__\s*=\s*"([^"]+)"', BACKEND_INIT_FILE.read_text(encoding="utf-8"))
    if not init_match or init_match.group(1) != version:
        errors.append(
            f"backend/__init__.py has '{init_match.group(1) if init_match else 'missing'}', expected '{version}'"
        )

    chart_text = CHART_FILE.read_text(encoding="utf-8")
    c_ver = re.search(r"(?m)^version:\s*(\S+)", chart_text)
    c_app = re.search(r'(?m)^appVersion:\s*"([^"]+)"', chart_text)
    if not c_ver or c_ver.group(1) != version:
        errors.append(f"Chart.yaml version has '{c_ver.group(1) if c_ver else 'missing'}', expected '{version}'")
    if not c_app or c_app.group(1) != version:
        errors.append(f"Chart.yaml appVersion has '{c_app.group(1) if c_app else 'missing'}', expected '{version}'")

    pkg = json.loads(FRONTEND_PKG_FILE.read_text(encoding="utf-8"))
    if pkg.get("version") != version:
        errors.append(f"frontend/package.json has '{pkg.get('version')}', expected '{version}'")

    nfpm_match = re.search(r'(?m)^version:\s*"\$\{EPHOR_VERSION:-([^}]+)\}"', NFPM_FILE.read_text(encoding="utf-8"))
    if not nfpm_match or nfpm_match.group(1) != version:
        errors.append(
            f"packaging/nfpm.yaml has '{nfpm_match.group(1) if nfpm_match else 'missing'}', expected '{version}'"
        )

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ephor single-source-of-truth version manager")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("show", help="Print current VERSION and PEP 440 equivalent")
    sub.add_parser("check", help="Verify all files are synchronized with VERSION")

    p_set = sub.add_parser("set", help="Set explicit SemVer version across all files")
    p_set.add_argument("version", help="Target SemVer version (e.g. 0.1.0-dev, 0.1.0-rc.1, 0.1.0)")

    p_bump = sub.add_parser("bump", help="Bump current version and sync all files")
    p_bump.add_argument("mode", choices=["patch", "minor", "major", "rc", "release", "dev"])

    args = parser.parse_args(argv)

    if args.cmd == "show":
        cur = read_current_version()
        print(f"SemVer : {cur}")
        print(f"PEP440 : {semver_to_pep440(cur)}")
        return 0

    if args.cmd == "check":
        errors = check_sync()
        if errors:
            print("Version sync check FAILED:", file=sys.stderr)
            for err in errors:
                print(f"  - {err}", file=sys.stderr)
            return 1
        print(f"Version sync check PASSED ({read_current_version()})")
        return 0

    if args.cmd == "set":
        target = args.version.strip().lstrip("v")
        sync_all_files(target)
        print(f"Synchronized all files to {target} (PEP 440: {semver_to_pep440(target)})")
        return 0

    if args.cmd == "bump":
        cur = read_current_version()
        nxt = compute_bump(cur, args.mode)
        sync_all_files(nxt)
        print(f"Bumped {cur} -> {nxt} (PEP 440: {semver_to_pep440(nxt)})")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
