"""Idempotently create or update a read-only viewer user from environment variables."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.core.secrets import load_secrets_into_settings  # noqa: E402
from app.core.security import hash_password, validate_password_policy  # noqa: E402
from app.db.models import User  # noqa: E402
from app.db.session import get_session_factory, reset_engine  # noqa: E402


async def _seed_viewer() -> int:
    email = os.getenv("VIEWER_EMAIL", "").strip().lower()
    name = os.getenv("VIEWER_NAME", "Read-Only Viewer").strip()
    password = os.getenv("VIEWER_PASSWORD", "")

    if not email or not password:
        print(
            "VIEWER_EMAIL and VIEWER_PASSWORD environment variables are required.",
            file=sys.stderr,
        )
        return 1

    validate_password_policy(password)

    settings = get_settings()
    if settings.active_secrets_backend == "ssm":
        load_secrets_into_settings(settings)
        reset_engine()

    session_factory = get_session_factory()
    async with session_factory() as db:
        result = await db.execute(select(User).where(User.email == email))
        existing = result.scalar_one_or_none()
        if existing is not None:
            existing.role = "viewer"
            existing.is_active = True
            await db.commit()
            print(f"Viewer account updated: {email} (role=viewer)")
            return 0

        viewer = User(
            email=email,
            name=name or "Read-Only Viewer",
            hashed_password=hash_password(password),
            role="viewer",
            department="General",
            is_active=True,
        )
        db.add(viewer)
        await db.commit()
        print(f"Created viewer account: {email}")
    return 0


def main() -> int:
    """CLI entrypoint."""
    return asyncio.run(_seed_viewer())


if __name__ == "__main__":
    raise SystemExit(main())
