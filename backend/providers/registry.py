"""Central provider registry resolving all 6 pluggable adapter contracts."""

from __future__ import annotations

from backend.providers.ai import (
    AIProvider,
    AnthropicAIProvider,
    GeminiAIProvider,
    OllamaAIProvider,
    OpenAIAIProvider,
    StandbyAIProvider,
)
from backend.providers.cloud import (
    AWSAuditProvider,
    AzureAuditProvider,
    CloudAuditProvider,
    GCPAuditProvider,
    PrometheusZabbixAuditProvider,
)
from backend.providers.git import (
    AzureDevOpsGitProvider,
    BitbucketGitProvider,
    GitHubProvider,
    GitLabProvider,
    GitProvider,
)
from backend.providers.notify import (
    DiscordNotificationProvider,
    NotificationProvider,
    SlackNotificationProvider,
    TeamsNotificationProvider,
    TelegramNotificationProvider,
)
from backend.providers.secrets import (
    AWSSecretsManagerProvider,
    AzureKeyVaultProvider,
    EnvSecretProvider,
    GCPSecretManagerProvider,
    HashiCorpVaultProvider,
    SecretProvider,
)
from backend.providers.ticketing import (
    AzureBoardsTicketingProvider,
    GitHubIssuesTicketingProvider,
    JiraTicketingProvider,
    ServiceNowTicketingProvider,
    TicketingProvider,
)


def get_cloud_providers(demo_mode: bool = True) -> dict[str, CloudAuditProvider]:
    return {
        "aws": AWSAuditProvider(demo_mode=demo_mode),
        "azure": AzureAuditProvider(demo_mode=demo_mode),
        "gcp": GCPAuditProvider(demo_mode=demo_mode),
        "prometheus": PrometheusZabbixAuditProvider(demo_mode=demo_mode),
    }


def get_git_provider(name: str = "github", demo_mode: bool = True) -> GitProvider:
    mapping: dict[str, type[GitProvider]] = {
        "github": GitHubProvider,
        "gitlab": GitLabProvider,
        "azdo": AzureDevOpsGitProvider,
        "bitbucket": BitbucketGitProvider,
    }
    cls = mapping.get(name.lower(), GitHubProvider)
    return cls(demo_mode=demo_mode)


def get_notify_provider(name: str = "slack", target: str = "", demo_mode: bool = True) -> NotificationProvider:
    mapping: dict[str, type[NotificationProvider]] = {
        "slack": SlackNotificationProvider,
        "teams": TeamsNotificationProvider,
        "telegram": TelegramNotificationProvider,
        "discord": DiscordNotificationProvider,
    }
    cls = mapping.get(name.lower(), SlackNotificationProvider)
    return cls(target=target, demo_mode=demo_mode)


def get_ticketing_provider(name: str = "github_issues", demo_mode: bool = True) -> TicketingProvider:
    mapping: dict[str, type[TicketingProvider]] = {
        "jira": JiraTicketingProvider,
        "github_issues": GitHubIssuesTicketingProvider,
        "azdo_boards": AzureBoardsTicketingProvider,
        "servicenow": ServiceNowTicketingProvider,
    }
    cls = mapping.get(name.lower(), GitHubIssuesTicketingProvider)
    return cls(demo_mode=demo_mode)


def get_secret_provider(name: str = "env") -> SecretProvider:
    mapping: dict[str, type[SecretProvider]] = {
        "env": EnvSecretProvider,
        "vault": HashiCorpVaultProvider,
        "aws_sm": AWSSecretsManagerProvider,
        "azure_kv": AzureKeyVaultProvider,
        "gcp_sm": GCPSecretManagerProvider,
    }
    cls = mapping.get(name.lower(), EnvSecretProvider)
    return cls()


def get_ai_provider(name: str = "disabled", model: str = "", demo_mode: bool = True) -> AIProvider:
    mapping: dict[str, type[AIProvider]] = {
        "disabled": StandbyAIProvider,
        "standby": StandbyAIProvider,
        "ollama": OllamaAIProvider,
        "openai": OpenAIAIProvider,
        "gemini": GeminiAIProvider,
        "anthropic": AnthropicAIProvider,
    }
    cls = mapping.get(name.lower(), StandbyAIProvider)
    return cls(model=model, demo_mode=demo_mode)
