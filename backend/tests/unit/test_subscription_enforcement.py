"""Covers the server-side enforcement that ends free-trial/expired-subscription access:
`require_active_subscription` is what every AI/assessment/rewrite endpoint depends on
(via `ai_rate_limit`) to force a user towards the billing page once their trial lapses.
"""
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.core.deps import require_active_subscription
from app.models import Subscription, User


async def _make_user(db, *, role: str = "user") -> User:
    user = User(email=f"{role}-{datetime.now(UTC).timestamp()}@example.org", full_name="Test User",
                password_hash="x", role=role)
    db.add(user)
    await db.flush()
    return user


async def test_active_trial_is_allowed(db):
    user = await _make_user(db)
    db.add(Subscription(user_id=user.id, plan="free", status="trialing",
                        trial_ends_at=datetime.now(UTC) + timedelta(days=1)))
    await db.flush()
    assert await require_active_subscription(user, db) is user


async def test_expired_trial_is_blocked_with_payment_required(db):
    user = await _make_user(db)
    sub = Subscription(user_id=user.id, plan="free", status="trialing",
                       trial_ends_at=datetime.now(UTC) - timedelta(days=1))
    db.add(sub)
    await db.flush()
    with pytest.raises(HTTPException) as exc:
        await require_active_subscription(user, db)
    assert exc.value.status_code == 402
    assert "trial has ended" in exc.value.detail
    # The lazy flip from trialing -> expired must also be persisted, not just reported once.
    assert sub.status == "expired"


async def test_already_expired_subscription_is_blocked(db):
    user = await _make_user(db)
    db.add(Subscription(user_id=user.id, plan="free", status="expired", trial_ends_at=None))
    await db.flush()
    with pytest.raises(HTTPException) as exc:
        await require_active_subscription(user, db)
    assert exc.value.status_code == 402


async def test_active_paid_plan_is_allowed(db):
    user = await _make_user(db)
    db.add(Subscription(user_id=user.id, plan="pro", status="active", trial_ends_at=None))
    await db.flush()
    assert await require_active_subscription(user, db) is user


async def test_admins_bypass_subscription_checks(db):
    user = await _make_user(db, role="admin")
    db.add(Subscription(user_id=user.id, plan="free", status="expired", trial_ends_at=None))
    await db.flush()
    assert await require_active_subscription(user, db) is user
