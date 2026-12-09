"""Idempotently create or update the initial administrator account."""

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


async def _seed_admin() -> int:
    email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    name = os.getenv("ADMIN_NAME", "Administrator").strip()
    password = os.getenv("ADMIN_PASSWORD", "")

    if not email or not password:
        print(
            "ADMIN_EMAIL and ADMIN_PASSWORD environment variables are required.",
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
            changed = False
            if existing.role != "admin":
                existing.role = "admin"
                changed = True
            if not existing.is_active:
                existing.is_active = True
                changed = True
            await db.commit()
            print(
                f"Admin user already exists: {email} (role={existing.role}, updated={changed}). "
                "To change their password, run scripts/reset_admin_password.py with "
                "ADMIN_EMAIL and NEW_PASSWORD."
            )
            return 0

        admin = User(
            email=email,
            name=name or "Administrator",
            hashed_password=hash_password(password),
            role="admin",
            department="Engineering",
            is_active=True,
        )
        db.add(admin)
        await db.commit()
        print(f"Created admin account: {email}")
    return 0


def main() -> int:
    """CLI entrypoint."""
    return asyncio.run(_seed_admin())


if __name__ == "__main__":
    raise SystemExit(main())
