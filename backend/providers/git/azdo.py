"""Azure DevOps Repos GitProvider implementation (REST API v7.1 via httpx)."""

from __future__ import annotations

import base64
import os

import httpx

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
        repo_name = repo.split("/")[-1] if "/" in repo else repo

        if self.demo_mode or not pat:
            num = self._demo_pr_number()
            return PullRequestResult(
                provider=self.provider_name,
                repo=repo,
                branch=branch_name,
                base_branch=base_branch,
                pr_number=num,
                pr_url=f"https://dev.azure.com/{org}/{project}/_git/{repo_name}/pullrequest/{num}",
                title=title,
                files_changed=len(files),
                simulated=True,
            )

        auth_b64 = base64.b64encode(f":{pat}".encode("utf-8")).decode("ascii")
        headers = {
            "Authorization": f"Basic {auth_b64}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        api_base = f"https://dev.azure.com/{org}/{project}/_apis/git/repositories/{repo_name}"

        with httpx.Client(timeout=20.0, headers=headers) as client:
            # 1. Resolve base branch commit SHA
            refs_resp = client.get(
                f"{api_base}/refs",
                params={"filter": f"heads/{base_branch}", "api-version": "7.1"},
            )
            refs_resp.raise_for_status()
            refs = refs_resp.json().get("value") or []
            if not refs:
                raise RuntimeError(f"Base branch 'heads/{base_branch}' not found in Azure DevOps repo '{repo_name}'.")
            base_sha = refs[0]["objectId"]

            # 2. Push new branch + commit all manifest files
            changes = [
                {
                    "changeType": "add",
                    "item": {"path": path if path.startswith("/") else f"/{path}"},
                    "newContent": {"content": content, "contentType": "rawtext"},
                }
                for path, content in files.items()
            ]
            push_resp = client.post(
                f"{api_base}/pushes",
                params={"api-version": "7.1"},
                json={
                    "refUpdates": [{"name": f"refs/heads/{branch_name}", "oldObjectId": base_sha}],
                    "commits": [{"comment": title, "changes": changes}],
                },
            )
            push_resp.raise_for_status()

            # 3. Open Pull Request
            pr_resp = client.post(
                f"{api_base}/pullrequests",
                params={"api-version": "7.1"},
                json={
                    "sourceRefName": f"refs/heads/{branch_name}",
                    "targetRefName": f"refs/heads/{base_branch}",
                    "title": title,
                    "description": description,
                },
            )
            pr_resp.raise_for_status()
            pr_data = pr_resp.json()
            pr_id = int(pr_data["pullRequestId"])
            pr_url = (
                pr_data.get("_links", {}).get("web", {}).get("href")
                or f"https://dev.azure.com/{org}/{project}/_git/{repo_name}/pullrequest/{pr_id}"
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
