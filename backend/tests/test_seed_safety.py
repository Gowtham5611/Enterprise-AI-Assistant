"""Safety tests verifying demo credentials are never seeded in AWS/production mode."""

from __future__ import annotations

import pytest
from scripts import seed

from app.config import get_settings


@pytest.mark.asyncio
async def test_seed_users_refuses_aws_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEPLOY_MODE", "aws")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="Refusing to seed hardcoded demo accounts"):
            await seed.seed_users()
    finally:
        monkeypatch.delenv("DEPLOY_MODE", raising=False)
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_seed_users_refuses_production_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="Refusing to seed hardcoded demo accounts"):
            await seed.seed_users()
    finally:
        monkeypatch.delenv("ENVIRONMENT", raising=False)
        get_settings.cache_clear()
