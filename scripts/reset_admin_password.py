"""Reset an existing user's (e.g. admin) password from environment variables."""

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


async def reset_admin_password(
    email: str | None = None,
    new_password: str | None = None,
) -> int:
    """Update password hash for an existing user without creating or logging secrets."""
    target_email = (email if email is not None else os.getenv("ADMIN_EMAIL", "")).strip().lower()
    password = new_password if new_password is not None else os.getenv("NEW_PASSWORD", "")

    if not target_email or not password:
        print(
            "ADMIN_EMAIL and NEW_PASSWORD environment variables are required.",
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
        result = await db.execute(select(User).where(User.email == target_email))
        user = result.scalar_one_or_none()
        if user is None:
            print(f"Refusing password reset: user does not exist ({target_email}).", file=sys.stderr)
            return 1

        user.hashed_password = hash_password(password)
        db.add(user)
        await db.commit()
        print(f"Password updated for user: {target_email}")
    return 0


def main() -> int:
    """CLI entrypoint."""
    return asyncio.run(reset_admin_password())


if __name__ == "__main__":
    raise SystemExit(main())
