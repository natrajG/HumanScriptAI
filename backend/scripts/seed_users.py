"""Create/update default admin and free test users.

Usage:
  cd backend
  .venv/bin/python scripts/seed_users.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from sqlalchemy import select

sys.path.append(str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import Subscription, User


async def upsert_user(email: str, full_name: str, password: str, role: str, plan: str = "free") -> None:
    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, full_name=full_name, password_hash=hash_password(password), role=role)
            db.add(user)
            await db.flush()
        else:
            user.full_name = full_name
            user.role = role
            user.password_hash = hash_password(password)
            user.is_active = True
        sub = await db.scalar(select(Subscription).where(Subscription.user_id == user.id))
        if sub is None:
            db.add(Subscription(user_id=user.id, plan=plan, monthly_token_quota=settings.default_monthly_token_quota))
        else:
            sub.plan = plan
            sub.status = "active"
            if sub.monthly_token_quota <= 0:
                sub.monthly_token_quota = settings.default_monthly_token_quota
        await db.commit()
        print(f"Seeded {role} user: {email} (plan={plan})")


async def main() -> None:
    await upsert_user("admin@humanscriptai.local", "HumanScriptAI Admin", "AdminPass123!", "admin", "pro")
    await upsert_user("test@humanscriptai.local", "HumanScriptAI Test User", "TestPass123!", "user", "free")


if __name__ == "__main__":
    asyncio.run(main())
