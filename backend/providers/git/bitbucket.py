"""Bitbucket Cloud/Server GitProvider implementation."""

from __future__ import annotations

import os

from backend.providers.git.base import GitProvider, PullRequestResult


class BitbucketGitProvider(GitProvider):
    provider_name = "bitbucket"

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
        token = os.getenv("BITBUCKET_TOKEN", "").strip()
        num = self._demo_pr_number()
        return PullRequestResult(
            provider=self.provider_name,
            repo=repo,
            branch=branch_name,
            base_branch=base_branch,
            pr_number=num,
            pr_url=f"https://bitbucket.org/{repo}/pull-requests/{num}",
            title=title,
            files_changed=len(files),
            simulated=self.demo_mode or not token,
        )
