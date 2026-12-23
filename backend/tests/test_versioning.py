"""Unit tests for single-source-of-truth versioning (SemVer 2.0.0 + PEP 440)."""

from __future__ import annotations

import pytest

from scripts.version import check_sync, compute_bump, parse_semver, semver_to_pep440


def test_parse_and_pep440_conversion() -> None:
    assert parse_semver("0.1.0-dev") == (0, 1, 0, "dev")
    assert semver_to_pep440("0.1.0-dev") == "0.1.0.dev0"
    assert semver_to_pep440("0.1.0-rc.1") == "0.1.0rc1"
    assert semver_to_pep440("0.1.0") == "0.1.0"
    assert semver_to_pep440("1.2.3-beta.4") == "1.2.3b4"

    with pytest.raises(ValueError):
        parse_semver("not-a-version")


def test_bump_transitions() -> None:
    assert compute_bump("0.1.0-dev", "rc") == "0.1.0-rc.1"
    assert compute_bump("0.1.0-rc.1", "rc") == "0.1.0-rc.2"
    assert compute_bump("0.1.0-rc.2", "release") == "0.1.0"
    assert compute_bump("0.1.0", "dev") == "0.2.0-dev"
    assert compute_bump("0.1.0", "patch") == "0.1.1"
    assert compute_bump("0.1.0", "minor") == "0.2.0"
    assert compute_bump("0.2.0", "major") == "1.0.0"


def test_repository_version_files_are_in_sync() -> None:
    assert check_sync() == []
