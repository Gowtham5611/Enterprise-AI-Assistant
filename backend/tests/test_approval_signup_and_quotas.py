"""Tests for approval-based sign-up, password policy, honeypot, domain rules, and user quotas."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import AuditLog, Document, User


@pytest.mark.asyncio
async def test_approval_signup_honeypot_domains_and_admin_queue(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("REGISTRATION_MODE", "approval")
    monkeypatch.setenv("ALLOWED_SIGNUP_DOMAINS", '["acme.org","trusted.io"]')
    monkeypatch.setenv("AUTO_APPROVE_DOMAINS", '["trusted.io"]')
    get_settings.cache_clear()
    try:
        # 1. Password policy rejects short (<10), missing complexity, and common passwords
        for bad_pw in ("Abc12345!", "alllowercase123", "1234567890A", "Password1234"):
            res = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "worker1@acme.org",
                    "name": "Worker One",
                    "password": bad_pw,
                    "department": "Finance",
                    "terms_accepted": True,
                },
            )
            assert res.status_code in (400, 422), f"Expected reject for {bad_pw}, got {res.status_code}"

        # 2. Disallowed domain rejected
        bad_dom = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "stranger@other.net",
                "name": "Stranger",
                "password": "StrongPass99!Long",
                "department": "Sales",
                "terms_accepted": True,
            },
        )
        assert bad_dom.status_code == 403

        # 3. Honeypot returns generic 202 without creating a user row
        hp = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "bot@acme.org",
                "name": "Bot User",
                "password": "StrongPass99!Long",
                "department": "Sales",
                "terms_accepted": True,
                "website": "https://spam.example",
            },
        )
        assert hp.status_code == 202
        bot_row = (await db_session.execute(select(User).where(User.email == "bot@acme.org"))).scalar_one_or_none()
        assert bot_row is None

        # 4. Valid signup creates pending employee user and hides existence on duplicate
        req1 = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "applicant@acme.org",
                "name": "Applicant One",
                "password": "StrongPass99!Long",
                "department": "Security",
                "terms_accepted": True,
            },
        )
        assert req1.status_code == 202
        assert req1.json()["status"] == "pending"

        req_dup = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "applicant@acme.org",
                "name": "Applicant One",
                "password": "StrongPass99!Long",
                "department": "Security",
                "terms_accepted": True,
            },
        )
        assert req_dup.status_code == 202
        assert req_dup.json() == req1.json()

        # 5. Pending user receives clear message on valid password, invalid pw returns 401
        bad_pw_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "applicant@acme.org", "password": "WrongPassword999"},
        )
        assert bad_pw_login.status_code == 401

        pending_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "applicant@acme.org", "password": "StrongPass99!Long"},
        )
        assert pending_login.status_code == 403
        assert "awaiting administrator approval" in pending_login.json()["error"]["message"].lower()

        # 6. Auto-approved domain activates immediately
        auto_res = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "fast@trusted.io",
                "name": "Fast Path",
                "password": "StrongPass99!Long",
                "department": "Research",
                "terms_accepted": True,
            },
        )
        assert auto_res.status_code == 201
        assert "tokens" in auto_res.json()

        # 7. Admin sees pending user, approves with role + custom quota, audit logged, then login succeeds
        adm_login = await client.post(
            "/api/v1/auth/login",
            json={"email": seed_test_users["admin"].email, "password": "Admin123!"},
        )
        adm_tok = adm_login.json()["tokens"]["access_token"]
        adm_hdr = {"Authorization": f"Bearer {adm_tok}"}

        pending_list = await client.get("/api/v1/admin/users?status=pending", headers=adm_hdr)
        assert pending_list.status_code == 200
        assert any(u["email"] == "applicant@acme.org" for u in pending_list.json())
        target_id = next(u["id"] for u in pending_list.json() if u["email"] == "applicant@acme.org")

        app_res = await client.post(
            f"/api/v1/admin/users/{target_id}/approve",
            headers=adm_hdr,
            json={"role": "manager", "department": "Compliance", "quota_max_documents": 12},
        )
        assert app_res.status_code == 200
        assert app_res.json()["status"] == "active"
        assert app_res.json()["role"] == "manager"
        assert app_res.json()["department"] == "Compliance"
        assert app_res.json()["quota_max_documents"] == 12

        audits = (
            await db_session.execute(
                select(AuditLog).where(AuditLog.action == "admin.user.approve")
            )
        ).scalars().all()
        assert len(audits) >= 1

        now_ok = await client.post(
            "/api/v1/auth/login",
            json={"email": "applicant@acme.org", "password": "StrongPass99!Long"},
        )
        assert now_ok.status_code == 200
        tok_app = now_ok.json()["tokens"]["access_token"]

        quotas_res = await client.get(
            "/api/v1/users/me/quotas",
            headers={"Authorization": f"Bearer {tok_app}"},
        )
        assert quotas_res.status_code == 200
        assert quotas_res.json()["limits"]["max_documents"] == 12
    finally:
        monkeypatch.delenv("REGISTRATION_MODE", raising=False)
        monkeypatch.delenv("ALLOWED_SIGNUP_DOMAINS", raising=False)
        monkeypatch.delenv("AUTO_APPROVE_DOMAINS", raising=False)
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_per_user_quotas_enforced_for_docs_chat_and_research(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
) -> None:
    emp = seed_test_users["employee"]
    emp.quota_max_documents = 1
    emp.quota_daily_chat_messages = 1
    emp.quota_daily_research_jobs = 1
    db_session.add(
        Document(
            owner_id=emp.id,
            filename="already.txt",
            mime="text/plain",
            size=1024,
            status="indexed",
            visibility="private",
            department="Engineering",
            storage_key=f"uploads/{emp.id}/already.txt",
        )
    )
    await db_session.commit()

    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": emp.email, "password": "Employee123!"},
    )
    tok = login_res.json()["tokens"]["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    # Document cap exceeded -> 403 clear message
    up_res = await client.post(
        "/api/v1/documents/upload",
        headers=hdr,
        files={"files": ("second.txt", b"Hello enterprise world", "text/plain")},
    )
    assert up_res.status_code == 403
    assert "limit reached" in up_res.json()["error"]["message"].lower()

    # Chat quota: first succeeds, second hits 429
    c1 = await client.post(
        "/api/v1/chat",
        headers=hdr,
        json={"question": "First question", "mode": "concise"},
    )
    assert c1.status_code == 200
    c2 = await client.post(
        "/api/v1/chat",
        headers=hdr,
        json={"question": "Second question", "mode": "concise"},
    )
    assert c2.status_code == 429
    assert "daily chat message usage limit" in c2.json()["error"]["message"].lower()

    # Research quota: first succeeds, second hits 429
    r1 = await client.post(
        "/api/v1/agents/run",
        headers=hdr,
        json={"task": "Summarize status", "stream": False},
    )
    assert r1.status_code == 200
    r2 = await client.post(
        "/api/v1/agents/run",
        headers=hdr,
        json={"task": "Second research task", "stream": False},
    )
    assert r2.status_code == 429
    assert "daily research job usage limit" in r2.json()["error"]["message"].lower()
