"""Bitbucket Cloud GitProvider implementation (REST API v2.0 via httpx)."""

from __future__ import annotations

import base64
import os

import httpx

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
        username = os.getenv("BITBUCKET_USERNAME", "").strip()

        if self.demo_mode or not token:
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
                simulated=True,
            )

        if username:
            auth_b64 = base64.b64encode(f"{username}:{token}".encode("utf-8")).decode("ascii")
            headers = {"Authorization": f"Basic {auth_b64}", "Accept": "application/json"}
        else:
            headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

        api_base = f"https://api.bitbucket.org/2.0/repositories/{repo}"
        with httpx.Client(timeout=20.0, headers=headers) as client:
            # 1. Commit all files directly onto a new branch from base_branch
            multipart_files = {
                path: (path, content.encode("utf-8"), "text/plain")
                for path, content in files.items()
            }
            src_resp = client.post(
                f"{api_base}/src",
                data={"branch": branch_name, "parents": base_branch, "message": title},
                files=multipart_files,
            )
            src_resp.raise_for_status()

            # 2. Open Pull Request
            pr_resp = client.post(
                f"{api_base}/pullrequests",
                json={
                    "title": title,
                    "description": description,
                    "source": {"branch": {"name": branch_name}},
                    "destination": {"branch": {"name": base_branch}},
                    "close_source_branch": True,
                },
            )
            pr_resp.raise_for_status()
            pr_data = pr_resp.json()
            pr_id = int(pr_data["id"])
            pr_url = (
                pr_data.get("links", {}).get("html", {}).get("href")
                or f"https://bitbucket.org/{repo}/pull-requests/{pr_id}"
            )
            return PullRequestResult(
                provider=self.provider_name,
                repo=repo,
                branch=branch_name,
                base_branch=base_branch,
                pr_number=pr_id,
                pr_url=pr_url,
                title=title,
                files_changed=len(files),
                simulated=False,
            )
