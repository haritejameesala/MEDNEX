"""Create the first MEDNEX Super Admin account from a trusted local terminal.

Run from the backend directory:
    python scripts/create_super_admin.py
"""

from __future__ import annotations

import asyncio
import getpass
import re
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import select

from app.core.database import db_session_context
from app.models import User
from app.utils.security import get_password_hash


async def main() -> None:
    full_name = input("Super Admin full name: ").strip()
    email = input("Super Admin email: ").strip().lower()
    password = getpass.getpass("Password (minimum 12 characters): ")
    confirm = getpass.getpass("Confirm password: ")

    if not full_name:
        raise SystemExit("Full name is required.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise SystemExit("Enter a valid email address.")
    if len(password) < 12:
        raise SystemExit("Use a password with at least 12 characters.")
    if password != confirm:
        raise SystemExit("Passwords do not match.")

    async with db_session_context() as db:
        existing = await db.scalar(select(User).where(User.email == email))
        if existing is not None:
            raise SystemExit("That email already exists. Use a different email; this script will not silently change an account's role.")
        user = User(
            email=email,
            full_name=full_name,
            password_hash=get_password_hash(password),
            role="super_admin",
        )
        db.add(user)
        await db.flush()
        print(f"Created Super Admin account for {email}. No password was printed or stored in plaintext.")


if __name__ == "__main__":
    asyncio.run(main())
