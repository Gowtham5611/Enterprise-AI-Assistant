"""Tests for M8: admin RBAC, user management, usage stats, evals, models, and MCP."""

import pytest
from httpx import AsyncClient

from app.db.models import User


@pytest.mark.asyncio
async def test_admin_rbac_and_endpoints(
    client: AsyncClient,
    seed_test_users: dict[str, User],
) -> None:
    emp_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "employee@company.com", "password": "Employee123!"},
    )
    emp_token = emp_login.json()["tokens"]["access_token"]

    # Employee cannot access admin routes
    denied = await client.get(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert denied.status_code == 403

    # Employee CAN access /admin/overview for dashboard
    overview = await client.get(
        "/api/v1/admin/overview",
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert overview.status_code == 200
    assert "total_documents" in overview.json()

    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@company.com", "password": "Admin123!"},
    )
    admin_token = admin_login.json()["tokens"]["access_token"]
    headers = {"Authorization": f"Bearer {admin_token}"}

    users_res = await client.get("/api/v1/admin/users", headers=headers)
    assert users_res.status_code == 200
    assert len(users_res.json()) == 3

    usage_res = await client.get("/api/v1/admin/usage", headers=headers)
    assert usage_res.status_code == 200
    assert "cache_hit_rate" in usage_res.json()

    err_res = await client.get("/api/v1/admin/errors", headers=headers)
    assert err_res.status_code == 200

    evals_res = await client.get("/api/v1/admin/evals", headers=headers)
    assert evals_res.status_code == 200

    mcp_res = await client.post("/api/v1/admin/mcp/test", headers=headers)
    assert mcp_res.status_code == 200
    assert mcp_res.json()["status"] == "success"

    settings_res = await client.patch(
        "/api/v1/admin/settings",
        headers=headers,
        json={"key": "pii_masking_enabled", "value": {"enabled": True}},
    )
    assert settings_res.status_code == 200
    get_set = await client.get("/api/v1/admin/settings", headers=headers)
    assert get_set.json()["pii_masking_enabled"] is True
