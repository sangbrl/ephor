"""Azure DevOps Repos GitProvider implementation."""

from __future__ import annotations

import os

from backend.providers.git.base import GitProvider, PullRequestResult


class AzureDevOpsGitProvider(GitProvider):
    provider_name = "azdo"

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
        org = os.getenv("AZDO_ORG", "acme-org").strip()
        project = os.getenv("AZDO_PROJECT", "observability").strip()
        pat = os.getenv("AZDO_PAT", "").strip()
        num = self._demo_pr_number()
        return PullRequestResult(
            provider=self.provider_name,
            repo=repo,
            branch=branch_name,
            base_branch=base_branch,
            pr_number=num,
            pr_url=f"https://dev.azure.com/{org}/{project}/_git/{repo}/pullrequest/{num}",
            title=title,
            files_changed=len(files),
            simulated=self.demo_mode or not pat,
        )
