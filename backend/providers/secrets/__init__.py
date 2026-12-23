"""SecretProvider contract and implementations."""

from backend.providers.secrets.aws_sm import AWSSecretsManagerProvider
from backend.providers.secrets.azure_kv import AzureKeyVaultProvider
from backend.providers.secrets.base import SecretProvider
from backend.providers.secrets.env import EnvSecretProvider
from backend.providers.secrets.gcp_sm import GCPSecretManagerProvider
from backend.providers.secrets.vault import HashiCorpVaultProvider

__all__ = [
    "SecretProvider",
    "EnvSecretProvider",
    "HashiCorpVaultProvider",
    "AWSSecretsManagerProvider",
    "AzureKeyVaultProvider",
    "GCPSecretManagerProvider",
]
