"""NotificationProvider contract and implementations."""

from backend.providers.notify.base import NotificationProvider
from backend.providers.notify.discord import DiscordNotificationProvider
from backend.providers.notify.slack import SlackNotificationProvider
from backend.providers.notify.teams import TeamsNotificationProvider
from backend.providers.notify.telegram import TelegramNotificationProvider

__all__ = [
    "NotificationProvider",
    "SlackNotificationProvider",
    "TeamsNotificationProvider",
    "TelegramNotificationProvider",
    "DiscordNotificationProvider",
]
