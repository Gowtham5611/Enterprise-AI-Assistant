"""Unit tests for structured JSON logging (request_id + user_id) and health/readiness routes."""

from __future__ import annotations

import logging

from httpx import AsyncClient

from app.core.logging import (
    _add_request_context,
    _redact_sensitive,
    request_id_ctx,
    user_id_ctx,
)


def test_structured_log_processor_includes_request_and_user_id() -> None:
    t_req = request_id_ctx.set("req-abc-123")
    t_usr = user_id_ctx.set("user-xyz-456")
    try:
        out = _add_request_context(logging.getLogger("test"), "info", {"event": "unit_check"})
        assert out["request_id"] == "req-abc-123"
        assert out["user_id"] == "user-xyz-456"
    finally:
        user_id_ctx.reset(t_usr)
        request_id_ctx.reset(t_req)


def test_log_processor_redacts_secrets_and_document_bodies() -> None:
    out = _redact_sensitive(
        logging.getLogger("test"),
        "info",
        {
            "event": "auth_attempt",
            "password": "super-secret-password",
            "document_text": "confidential text",
            "nested": {"api_key": "fake-test-api-key-value", "safe": "ok"},
        },
    )
    assert out["password"] == "[REDACTED]"
    assert out["document_text"] == "[REDACTED]"
    assert out["nested"]["api_key"] == "[REDACTED]"
    assert out["nested"]["safe"] == "ok"


def test_create_app_hides_docs_in_aws_or_production(monkeypatch) -> None:
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("DEPLOY_MODE", "aws")
    get_settings.cache_clear()
    try:
        prod_app = create_app()
        assert prod_app.docs_url is None
        assert prod_app.redoc_url is None
        assert prod_app.openapi_url is None
    finally:
        monkeypatch.delenv("DEPLOY_MODE", raising=False)
        get_settings.cache_clear()


async def test_health_and_ready_endpoints(client: AsyncClient) -> None:
    r_health = await client.get("/health")
    assert r_health.status_code == 200
    assert "status" in r_health.json()

    r_ready = await client.get("/ready")
    assert r_ready.status_code == 200
    data = r_ready.json()
    assert data["ready"] is True
    assert data["database"] == "ok"


async def test_ready_reports_qdrant_dimension_mismatch(client: AsyncClient, monkeypatch) -> None:
    from types import SimpleNamespace

    from app.config import get_settings

    class _FakeQdrant:
        def get_collections(self):
            return SimpleNamespace(collections=[SimpleNamespace(name="enterprise_chunks")])

        def get_collection(self, _name: str):
            return SimpleNamespace(
                config=SimpleNamespace(params=SimpleNamespace(vectors={"dense": SimpleNamespace(size=768)}))
            )

    monkeypatch.setenv("QDRANT_URL", "https://qdrant.example.com:6333")
    get_settings.cache_clear()
    monkeypatch.setattr("app.services.retrieval.vector_store.get_qdrant_client", lambda: _FakeQdrant())
    monkeypatch.setattr(
        "app.services.retrieval.embeddings.get_embedding_provider",
        lambda *_args, **_kwargs: SimpleNamespace(dimension=384),
    )
    try:
        r_ready = await client.get("/ready")
        assert r_ready.status_code == 503
        body = r_ready.json()
        assert body["ready"] is False
        assert body["embedding_dimension"] == 384
        assert body["qdrant_dimension"] == 768
        assert "mismatch" in body["error"].lower()
    finally:
        monkeypatch.delenv("QDRANT_URL", raising=False)
        get_settings.cache_clear()
