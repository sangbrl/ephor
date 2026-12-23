"""GitHub GitProvider implementation."""

from __future__ import annotations

import base64
import os

import httpx

from backend.providers.git.base import GitProvider, PullRequestResult


class GitHubProvider(GitProvider):
    provider_name = "github"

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
        token = os.getenv("GITHUB_TOKEN", "").strip()
        if self.demo_mode or not token:
            num = self._demo_pr_number()
            return PullRequestResult(
                provider=self.provider_name,
                repo=repo,
                branch=branch_name,
                base_branch=base_branch,
                pr_number=num,
                pr_url=f"https://github.com/{repo}/pull/{num}",
                title=title,
                files_changed=len(files),
                simulated=True,
            )

        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        api = f"https://api.github.com/repos/{repo}"
        with httpx.Client(timeout=20.0, headers=headers) as client:
            ref_resp = client.get(f"{api}/git/ref/heads/{base_branch}")
            ref_resp.raise_for_status()
            base_sha = ref_resp.json()["object"]["sha"]

            client.post(
                f"{api}/git/refs",
                json={"ref": f"refs/heads/{branch_name}", "sha": base_sha},
            ).raise_for_status()

            for path, content in files.items():
                encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
                client.put(
                    f"{api}/contents/{path}",
                    json={
                        "message": f"chore(ephor): update {path}",
                        "content": encoded,
                        "branch": branch_name,
                    },
                ).raise_for_status()

            pr_resp = client.post(
                f"{api}/pulls",
                json={
                    "title": title,
                    "body": description,
                    "head": branch_name,
                    "base": base_branch,
                },
            )
            pr_resp.raise_for_status()
            pr = pr_resp.json()
            return PullRequestResult(
                provider=self.provider_name,
                repo=repo,
                branch=branch_name,
                base_branch=base_branch,
                pr_number=int(pr["number"]),
                pr_url=str(pr["html_url"]),
                title=title,
                files_changed=len(files),
                simulated=False,
            )
