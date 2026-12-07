"""Secrets providers: environment variables (local) and AWS SSM Parameter Store (cloud)."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from functools import lru_cache
from typing import Any

from app.core.logging import get_logger

logger = get_logger(__name__)

_SSM_KEY_TO_SETTING: dict[str, str] = {
    "database_url": "DATABASE_URL",
    "jwt_secret_key": "JWT_SECRET_KEY",
    "gemini_api_key": "GEMINI_API_KEY",
    "groq_api_key": "GROQ_API_KEY",
    "openai_api_key": "OPENAI_API_KEY",
    "qdrant_url": "QDRANT_URL",
    "qdrant_api_key": "QDRANT_API_KEY",
    "langfuse_public_key": "LANGFUSE_PUBLIC_KEY",
    "langfuse_secret_key": "LANGFUSE_SECRET_KEY",
    "cors_origins": "CORS_ORIGINS",
}


class SecretsProvider(ABC):
    """Interface for fetching runtime secrets."""

    @abstractmethod
    def get_secret(self, name: str, default: str = "") -> str:
        """Return secret value by logical name."""


class EnvSecretsProvider(SecretsProvider):
    """Read secrets directly from process environment variables."""

    def get_secret(self, name: str, default: str = "") -> str:
        env_key = _SSM_KEY_TO_SETTING.get(name.lower(), name.upper())
        return os.getenv(env_key, default)


class SSMParameterStoreProvider(SecretsProvider):
    """Read cached SecureString parameters from AWS SSM Parameter Store (standard tier)."""

    def __init__(
        self,
        prefix: str = "/enterprise-rag/prod",
        region_name: str = "ap-south-1",
        endpoint_url: str | None = None,
        client: Any | None = None,
    ) -> None:
        self.prefix = prefix.rstrip("/")
        self.region_name = region_name
        self.endpoint_url = endpoint_url or None
        self._client = client
        self._cache: dict[str, str] = {}

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3

            self._client = boto3.client(
                "ssm",
                region_name=self.region_name,
                endpoint_url=self.endpoint_url,
            )
        return self._client

    def get_secret(self, name: str, default: str = "") -> str:
        clean = name.lstrip("/").lower()
        if clean in self._cache:
            return self._cache[clean]
        param_name = f"{self.prefix}/{clean}"
        try:
            resp = self._get_client().get_parameter(Name=param_name, WithDecryption=True)
            val = str(resp.get("Parameter", {}).get("Value", "") or "")
            if val:
                self._cache[clean] = val
                return val
        except Exception as exc:
            logger.debug("ssm_parameter_missing_or_unreadable", name=param_name, error=str(exc))
        return EnvSecretsProvider().get_secret(name, default)

    def load_all(self) -> dict[str, str]:
        """Fetch and cache all parameters under `prefix` in batches."""
        try:
            client = self._get_client()
            next_token: str | None = None
            while True:
                kwargs: dict[str, Any] = {
                    "Path": self.prefix,
                    "Recursive": True,
                    "WithDecryption": True,
                }
                if next_token:
                    kwargs["NextToken"] = next_token
                resp = client.get_parameters_by_path(**kwargs)
                for item in resp.get("Parameters", []):
                    full = str(item.get("Name", ""))
                    rel = full[len(self.prefix) :].lstrip("/").lower()
                    val = str(item.get("Value", "") or "")
                    if rel and val:
                        self._cache[rel] = val
                next_token = resp.get("NextToken")
                if not next_token:
                    break
        except Exception as exc:
            logger.warning("ssm_load_all_failed", prefix=self.prefix, error=str(exc))
        return dict(self._cache)


@lru_cache
def get_secrets_provider(
    backend: str = "env",
    prefix: str = "/enterprise-rag/prod",
    region_name: str = "ap-south-1",
    endpoint_url: str = "",
) -> SecretsProvider:
    """Return a cached SecretsProvider instance."""
    if backend == "ssm":
        return SSMParameterStoreProvider(
            prefix=prefix,
            region_name=region_name,
            endpoint_url=endpoint_url or None,
        )
    return EnvSecretsProvider()


def _assign_setting(cfg: Any, attr: str, raw_val: str) -> None:
    """Assign a string secret onto `cfg`, coercing list fields such as `CORS_ORIGINS`."""
    if attr == "CORS_ORIGINS":
        import json

        trimmed = raw_val.strip()
        if trimmed.startswith("["):
            try:
                parsed = json.loads(trimmed)
                if isinstance(parsed, list):
                    setattr(cfg, attr, [str(x).strip() for x in parsed if str(x).strip()])
                    return
            except Exception:
                pass
        setattr(cfg, attr, [part.strip() for part in trimmed.split(",") if part.strip()])
        return
    setattr(cfg, attr, raw_val)


def load_secrets_into_settings(cfg: Any, provider: SecretsProvider | None = None) -> None:
    """Populate secret fields on a Settings instance using the configured provider."""
    prov = provider or get_secrets_provider(
        backend=getattr(cfg, "active_secrets_backend", getattr(cfg, "SECRETS_BACKEND", "env")),
        prefix=getattr(cfg, "SSM_PREFIX", "/enterprise-rag/prod"),
        region_name=getattr(cfg, "AWS_REGION", "ap-south-1"),
        endpoint_url=getattr(cfg, "AWS_ENDPOINT_URL", ""),
    )
    if isinstance(prov, SSMParameterStoreProvider):
        loaded = prov.load_all()
        for key, attr in _SSM_KEY_TO_SETTING.items():
            if key in loaded and loaded[key]:
                _assign_setting(cfg, attr, loaded[key])
                continue
            val = prov.get_secret(key, "")
            if val:
                _assign_setting(cfg, attr, val)
        return

    for key, attr in _SSM_KEY_TO_SETTING.items():
        current = getattr(cfg, attr, "")
        default = ",".join(current) if isinstance(current, list) else current
        val = prov.get_secret(key, default)
        if val:
            _assign_setting(cfg, attr, val)
