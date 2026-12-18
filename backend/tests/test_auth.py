"""Tests for authentication, JWT refresh/revocation, RBAC, and health/metrics."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_and_metrics(client: AsyncClient) -> None:
    res = await client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "healthy"
    assert body["checks"]["database"] == "ok"
    assert body["checks"]["redis"] == "ok"

    metrics_res = await client.get("/metrics")
    assert metrics_res.status_code == 200
    assert "http_requests_total" in metrics_res.text

    deep_res = await client.get("/api/v1/health/deep")
    assert deep_res.status_code == 200
    deep_body = deep_res.json()
    assert "postgres" in deep_body["checks"]
    assert "redis" in deep_body["checks"]
    assert "embeddings" in deep_body["checks"]


def test_production_secret_validation() -> None:
    from app.config import Settings, validate_runtime_settings

    bad_cfg = Settings(ENVIRONMENT="production", JWT_SECRET_KEY="dev-insecure-secret-key-123")
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        validate_runtime_settings(bad_cfg)

    ok_cfg = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY="a-very-strong-random-production-secret-key-over-32-chars",
        MINIO_SECRET_KEY="strong-minio-secret-123",
        ALLOW_LOCAL_FALLBACKS=False,
    )
    validate_runtime_settings(ok_cfg)


@pytest.mark.asyncio
async def test_register_login_refresh_logout_flow(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "newuser@company.com",
            "name": "New User",
            "password": "Password123!",
            "department": "Engineering",
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    assert data["user"]["email"] == "newuser@company.com"
    assert data["user"]["role"] == "employee"
    access = data["tokens"]["access_token"]
    refresh = data["tokens"]["refresh_token"]

    # Duplicate register fails
    dup = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "newuser@company.com",
            "name": "New User",
            "password": "Password123!",
            "department": "Engineering",
        },
    )
    assert dup.status_code == 409

    # /me works with access token
    me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == "newuser@company.com"

    # Refresh rotates token
    ref = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert ref.status_code == 200
    new_refresh = ref.json()["refresh_token"]
    assert new_refresh != refresh

    # Old refresh token is now invalid
    old_ref = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert old_ref.status_code == 401

    # Logout revokes new refresh token
    out = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": new_refresh},
        headers={"Authorization": f"Bearer {access}"},
    )
    assert out.status_code == 200

    revoked_ref = await client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh})
    assert revoked_ref.status_code == 401


@pytest.mark.asyncio
async def test_login_invalid_credentials(client: AsyncClient, seed_test_users) -> None:
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@company.com", "password": "wrong-password"},
    )
    assert res.status_code == 401

    ok = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@company.com", "password": "Admin123!"},
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["role"] == "admin"


@pytest.mark.asyncio
async def test_update_profile(client: AsyncClient, seed_test_users) -> None:
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "employee@company.com", "password": "Employee123!"},
    )
    token = login.json()["tokens"]["access_token"]

    patch_res = await client.patch(
        "/api/v1/users/me",
        json={"name": "Evan Updated", "preferences": {"theme": "dark"}},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["name"] == "Evan Updated"
    assert patch_res.json()["preferences"]["theme"] == "dark"


@pytest.mark.asyncio
async def test_admin_portal_login_and_8h_absolute_refresh_ceiling(
    client: AsyncClient, seed_test_users
) -> None:
    from datetime import UTC, datetime, timedelta

    from app.core.security import create_refresh_token, decode_token

    # Non-admin rejected with generic message on Administrator portal
    emp_admin = await client.post(
        "/api/v1/auth/login",
        json={"email": "employee@company.com", "password": "Employee123!", "portal": "admin"},
    )
    assert emp_admin.status_code == 401
    emp_msg = emp_admin.json()["error"]["message"]
    assert emp_msg == "Invalid credentials or insufficient access"

    # Unknown user returns identical generic message (no enumeration)
    unknown_admin = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@company.com", "password": "WrongPassword1!", "portal": "admin"},
    )
    assert unknown_admin.status_code == 401
    assert unknown_admin.json()["error"]["message"] == emp_msg

    # Admin user succeeds on Administrator portal and receives <= 8h refresh token with abs_exp
    ok_admin = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@company.com", "password": "Admin123!", "portal": "admin"},
    )
    assert ok_admin.status_code == 200
    assert ok_admin.json()["user"]["role"] == "admin"
    ref_tok = ok_admin.json()["tokens"]["refresh_token"]
    ref_claims = decode_token(ref_tok, expected_type="refresh")
    assert "abs_exp" in ref_claims
    assert ref_claims["exp"] - ref_claims["iat"] <= 8 * 3600 + 5

    # Expired absolute ceiling blocks refresh even if exp were not expired
    expired_abs = int((datetime.now(UTC) - timedelta(seconds=10)).timestamp())
    with pytest.raises(Exception, match="absolute limit"):
        create_refresh_token(subject=str(seed_test_users["admin"].id), abs_exp=expired_abs)
