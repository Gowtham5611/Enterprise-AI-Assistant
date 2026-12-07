"""Unit tests for EnvSecretsProvider and SSMParameterStoreProvider."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.config import Settings
from app.core.secrets import (
    EnvSecretsProvider,
    SSMParameterStoreProvider,
    load_secrets_into_settings,
)


def test_env_secrets_provider_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "env-secret-value-1234567890123456")
    prov = EnvSecretsProvider()
    assert prov.get_secret("jwt_secret_key") == "env-secret-value-1234567890123456"
    assert prov.get_secret("nonexistent_var", "fallback") == "fallback"


def test_ssm_secrets_provider_caches_and_populates_settings() -> None:
    mock_ssm = MagicMock()
    mock_ssm.get_parameters_by_path.return_value = {
        "Parameters": [
            {"Name": "/enterprise-rag/prod/jwt_secret_key", "Value": "ssm-jwt-secret-00000000000000000000"},
            {"Name": "/enterprise-rag/prod/gemini_api_key", "Value": "ssm-gemini-dummy-value"},
            {"Name": "/enterprise-rag/prod/database_url", "Value": "postgresql+asyncpg://user:pass@ep.neon.tech/neondb"},
        ]
    }
    mock_ssm.get_parameter.return_value = {"Parameter": {"Value": "extra-secret"}}

    prov = SSMParameterStoreProvider(prefix="/enterprise-rag/prod", client=mock_ssm)
    cfg = Settings(SECRETS_BACKEND="ssm")
    load_secrets_into_settings(cfg, provider=prov)

    assert cfg.JWT_SECRET_KEY == "ssm-jwt-secret-00000000000000000000"
    assert cfg.GEMINI_API_KEY == "ssm-gemini-dummy-value"
    assert "neon.tech" in cfg.DATABASE_URL

    # Second read of cached parameter hits memory cache, not AWS SSM
    calls_before = mock_ssm.get_parameter.call_count
    assert prov.get_secret("jwt_secret_key") == "ssm-jwt-secret-00000000000000000000"
    assert mock_ssm.get_parameter.call_count == calls_before
