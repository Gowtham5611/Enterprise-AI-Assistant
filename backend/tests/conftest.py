"""Pytest fixtures for async FastAPI + SQLite + FakeRedis testing."""

import asyncio
import os
from collections.abc import AsyncGenerator

os.environ.setdefault("ALLOW_LOCAL_FALLBACKS", "true")
os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("MINIO_ENDPOINT", "local")

import fakeredis.aioredis
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.security import hash_password
from app.db.models import User
from app.db.session import Base
from app.deps import get_db, get_redis, set_redis_client
from app.main import app


@pytest.fixture(scope="session")
def event_loop():
    """Provide a session-scoped event loop."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture()
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Create a fresh in-memory SQLite database per test."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session

    await engine.dispose()


@pytest.fixture()
async def fake_redis():
    """Provide an isolated in-memory FakeRedis client."""
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    yield client
    await client.aclose()


@pytest.fixture()
async def client(db_session: AsyncSession, fake_redis) -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP test client wired to test DB and FakeRedis."""

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    async def _override_get_redis():
        return fake_redis

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_redis] = _override_get_redis
    set_redis_client(fake_redis)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()
    set_redis_client(None)


@pytest.fixture()
async def seed_test_users(db_session: AsyncSession) -> dict[str, User]:
    """Create admin, manager, and employee users in the test DB."""
    users = {
        "admin": User(
            email="admin@company.com",
            name="Alice Admin",
            hashed_password=hash_password("Admin123!"),
            role="admin",
            department="HR",
            is_active=True,
        ),
        "manager": User(
            email="manager@company.com",
            name="Morgan Manager",
            hashed_password=hash_password("Manager123!"),
            role="manager",
            department="Finance",
            is_active=True,
        ),
        "employee": User(
            email="employee@company.com",
            name="Evan Employee",
            hashed_password=hash_password("Employee123!"),
            role="employee",
            department="HR",
            is_active=True,
        ),
    }
    for u in users.values():
        db_session.add(u)
    await db_session.commit()
    for u in users.values():
        await db_session.refresh(u)
    return users
