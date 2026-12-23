"""GitProvider contract and implementations."""

from backend.providers.git.azdo import AzureDevOpsGitProvider
from backend.providers.git.base import GitProvider, PullRequestResult
from backend.providers.git.bitbucket import BitbucketGitProvider
from backend.providers.git.github import GitHubProvider
from backend.providers.git.gitlab import GitLabProvider

__all__ = [
    "GitProvider",
    "PullRequestResult",
    "GitHubProvider",
    "GitLabProvider",
    "AzureDevOpsGitProvider",
    "BitbucketGitProvider",
]
