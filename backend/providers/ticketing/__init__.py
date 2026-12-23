"""TicketingProvider contract and implementations."""

from backend.providers.ticketing.azdo_boards import AzureBoardsTicketingProvider
from backend.providers.ticketing.base import TicketingProvider
from backend.providers.ticketing.github_issues import GitHubIssuesTicketingProvider
from backend.providers.ticketing.jira import JiraTicketingProvider
from backend.providers.ticketing.servicenow import ServiceNowTicketingProvider

__all__ = [
    "TicketingProvider",
    "JiraTicketingProvider",
    "GitHubIssuesTicketingProvider",
    "AzureBoardsTicketingProvider",
    "ServiceNowTicketingProvider",
]
