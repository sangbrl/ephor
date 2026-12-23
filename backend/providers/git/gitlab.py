"""GitLab GitProvider implementation."""

from __future__ import annotations

import os
from urllib.parse import quote

import httpx

from backend.providers.git.base import GitProvider, PullRequestResult


class GitLabProvider(GitProvider):
    provider_name = "gitlab"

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
        token = os.getenv("GITLAB_TOKEN", "").strip()
        base_url = os.getenv("GITLAB_URL", "https://gitlab.com").rstrip("/")
        if self.demo_mode or not token:
            num = self._demo_pr_number()
            return PullRequestResult(
                provider=self.provider_name,
                repo=repo,
                branch=branch_name,
                base_branch=base_branch,
                pr_number=num,
                pr_url=f"{base_url}/{repo}/-/merge_requests/{num}",
                title=title,
                files_changed=len(files),
                simulated=True,
            )

        project = quote(repo, safe="")
        headers = {"PRIVATE-TOKEN": token}
        api = f"{base_url}/api/v4/projects/{project}"
        actions = [
            {"action": "create", "file_path": p, "content": c}
            for p, c in files.items()
        ]
        with httpx.Client(timeout=20.0, headers=headers) as client:
            client.post(
                f"{api}/repository/commits",
                json={
                    "branch": branch_name,
                    "start_branch": base_branch,
                    "commit_message": title,
                    "actions": actions,
                },
            ).raise_for_status()

            mr_resp = client.post(
                f"{api}/merge_requests",
                json={
                    "source_branch": branch_name,
                    "target_branch": base_branch,
                    "title": title,
                    "description": description,
                },
            )
            mr_resp.raise_for_status()
            mr = mr_resp.json()
            return PullRequestResult(
                provider=self.provider_name,
                repo=repo,
                branch=branch_name,
                base_branch=base_branch,
                pr_number=int(mr["iid"]),
                pr_url=str(mr["web_url"]),
                title=title,
                files_changed=len(files),
                simulated=False,
            )
