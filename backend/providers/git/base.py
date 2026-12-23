"""Abstract contract for GitProviders (GitHub, GitLab, Azure DevOps, Bitbucket)."""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class PullRequestResult:
    provider: str
    repo: str
    branch: str
    base_branch: str
    pr_number: int
    pr_url: str
    title: str
    files_changed: int
    simulated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class GitProvider(ABC):
    """Base contract for opening GitOps Pull Requests / Merge Requests."""

    provider_name: str = "base"

    def __init__(self, demo_mode: bool = True) -> None:
        self.demo_mode = demo_mode

    @abstractmethod
    def create_pull_request(
        self,
        *,
        repo: str,
        base_branch: str,
        branch_name: str,
        title: str,
        description: str,
        files: dict[str, str],
    ) -> PullRequestResult:
        """Commit files on a new branch and open a Pull/Merge Request."""

    def _demo_pr_number(self) -> int:
        return 100 + (uuid.uuid4().int % 899)
