"""Async SQLAlchemy engine and session factory (Neon NullPool-safe in AWS Lambda)."""

import os
from collections.abc import AsyncGenerator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.config import get_settings


class Base(DeclarativeBase):
    """Base declarative class for all ORM models."""


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _prepare_db_url_and_args(raw_url: str) -> tuple[str, dict[str, object]]:
    """Normalize Neon Postgres URLs (`postgresql://` & `sslmode`) for asyncpg."""
    url = raw_url
    connect_args: dict[str, object] = {}
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    elif url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]

    if url.startswith("sqlite"):
        return url, {"check_same_thread": False}

    parts = urlsplit(url)
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)
    kept: list[tuple[str, str]] = []
    for k, v in query_pairs:
        kl = k.lower()
        if kl == "sslmode":
            if v.lower() in {"require", "verify-ca", "verify-full"}:
                connect_args["ssl"] = "require"
            continue
        if kl == "channel_binding":
            continue
        kept.append((k, v))
    clean_url = urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(kept), parts.fragment)
    )
    return clean_url, connect_args


def reset_engine() -> None:
    """Clear cached SQLAlchemy engine/sessionmaker (used after tests or SSM reload)."""
    global _engine, _session_factory
    _engine = None
    _session_factory = None


def get_engine() -> AsyncEngine:
    """Create or return the singleton async SQLAlchemy engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        db_url, connect_args = _prepare_db_url_and_args(settings.DATABASE_URL)
        engine_kwargs: dict[str, object] = {"echo": settings.DEBUG, "future": True}
        if connect_args:
            engine_kwargs["connect_args"] = connect_args
        if db_url.startswith("sqlite"):
            pass
        elif settings.is_aws_mode or os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
            # Serverless Lambda must not hold idle pooled connections against Neon Postgres.
            engine_kwargs["poolclass"] = NullPool
            engine_kwargs["pool_pre_ping"] = True
        else:
            engine_kwargs["pool_size"] = 10
            engine_kwargs["max_overflow"] = 20
            engine_kwargs["pool_pre_ping"] = True
        _engine = create_async_engine(db_url, **engine_kwargs)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Create or return the singleton async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async database session for request scope."""
    factory = get_session_factory()
    async with factory() as session:
        yield session
