"""Safety tests for seeding, password reset, user listing, and AWS registration controls."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts import list_users, reset_admin_password, seed, seed_admin  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.core.security import hash_password, verify_password  # noqa: E402
from app.db.models import User  # noqa: E402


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


@pytest.mark.asyncio
async def test_reset_admin_password_updates_existing_and_refuses_missing(
    db_session: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    test_factory = async_sessionmaker(bind=db_session.bind, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(reset_admin_password, "get_session_factory", lambda: test_factory)
    monkeypatch.setenv("SECRETS_BACKEND", "env")
    monkeypatch.setenv("DEPLOY_MODE", "local")
    get_settings.cache_clear()

    user = User(
        email="recover-admin@example.com",
        name="Recover Admin",
        hashed_password=hash_password("OldPassWord123!"),
        role="admin",
        department="Engineering",
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    # Refuses nonexistent user
    rc_missing = await reset_admin_password.reset_admin_password(
        email="nobody@example.com",
        new_password="NewStrongPassword123!",
    )
    assert rc_missing == 1

    # Updates existing user's hash without printing password
    secret_pw = "BrandNewStrongPass99!"
    rc_ok = await reset_admin_password.reset_admin_password(
        email="recover-admin@example.com",
        new_password=secret_pw,
    )
    assert rc_ok == 0
    captured = capsys.readouterr()
    assert secret_pw not in captured.out
    assert secret_pw not in captured.err

    db_session.expire_all()
    updated = (
        await db_session.execute(select(User).where(User.email == "recover-admin@example.com"))
    ).scalar_one()
    assert verify_password(secret_pw, updated.hashed_password)


@pytest.mark.asyncio
async def test_seed_admin_existing_points_to_reset_script(
    db_session: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    test_factory = async_sessionmaker(bind=db_session.bind, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(seed_admin, "get_session_factory", lambda: test_factory)
    monkeypatch.setenv("SECRETS_BACKEND", "env")
    monkeypatch.setenv("DEPLOY_MODE", "local")
    get_settings.cache_clear()

    existing = User(
        email="existing-admin@example.com",
        name="Existing Admin",
        hashed_password=hash_password("InitialAdminPass123!"),
        role="admin",
        department="Engineering",
        is_active=True,
    )
    db_session.add(existing)
    await db_session.commit()

    monkeypatch.setenv("ADMIN_EMAIL", "existing-admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "AnotherPassWord123!")
    rc = await seed_admin._seed_admin()
    assert rc == 0
    out = capsys.readouterr().out
    assert "reset_admin_password.py" in out


@pytest.mark.asyncio
async def test_list_users_never_prints_password_hashes(
    db_session: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    test_factory = async_sessionmaker(bind=db_session.bind, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(list_users, "get_session_factory", lambda: test_factory)
    monkeypatch.setenv("SECRETS_BACKEND", "env")
    monkeypatch.setenv("DEPLOY_MODE", "local")
    get_settings.cache_clear()

    sentinel_hash = "$argon2id$v=19$m=65536,t=3,p=4$SENTINEL_HASH_NEVER_SHOW"
    u = User(
        email="listed-user@example.com",
        name="Listed User",
        hashed_password=sentinel_hash,
        role="employee",
        department="Ops",
        is_active=True,
    )
    db_session.add(u)
    await db_session.commit()

    rc = await list_users._list_users_cli()
    assert rc == 0
    out = capsys.readouterr().out
    assert "listed-user@example.com" in out
    assert "employee" in out
    assert sentinel_hash not in out
    assert "hashed_password" not in out


@pytest.mark.asyncio
async def test_registration_disabled_in_aws_mode_and_admin_can_create_users(
    client: AsyncClient,
    seed_test_users: dict[str, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEPLOY_MODE", "aws")
    get_settings.cache_clear()
    try:
        cfg_default = await client.get("/api/v1/auth/config")
        assert cfg_default.status_code == 200
        assert cfg_default.json() == {
            "registration_enabled": True,
            "registration_mode": "approval",
        }

        monkeypatch.setenv("REGISTRATION_ENABLED", "false")
        get_settings.cache_clear()
        cfg_res = await client.get("/api/v1/auth/config")
        assert cfg_res.status_code == 200
        assert cfg_res.json() == {
            "registration_enabled": False,
            "registration_mode": "invite",
        }

        reg_res = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "blocked-public@example.com",
                "name": "Public User",
                "password": "StrongPassword123!",
                "department": "Sales",
            },
        )
        assert reg_res.status_code == 403

        login_res = await client.post(
            "/api/v1/auth/login",
            json={"email": seed_test_users["admin"].email, "password": "Admin123!"},
        )
        assert login_res.status_code == 200
        adm_token = login_res.json()["tokens"]["access_token"]

        create_res = await client.post(
            "/api/v1/admin/users",
            headers={"Authorization": f"Bearer {adm_token}"},
            json={
                "email": "created-by-admin@example.com",
                "name": "Managed Employee",
                "password": "ManagedPassword123!",
                "role": "employee",
                "department": "Engineering",
            },
        )
        assert create_res.status_code == 201
        assert create_res.json()["email"] == "created-by-admin@example.com"
    finally:
        monkeypatch.delenv("DEPLOY_MODE", raising=False)
        get_settings.cache_clear()
