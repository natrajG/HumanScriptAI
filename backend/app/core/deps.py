import uuid
from datetime import UTC, datetime

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_db
from app.core.security import decode_access_token
from app.models import AuditLog, ProjectAuthor, ResearchProject, ResearchSection, Subscription, User
from app.services.cache import rate_limit_hit

bearer = HTTPBearer(auto_error=False)

ROLE_RANK = {"viewer": 0, "reviewer": 1, "editor": 2, "owner": 3}


async def current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = decode_access_token(creds.credentials)
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token",
                            headers={"WWW-Authenticate": "Bearer"}) from None
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User inactive")
    allowed, remaining = await rate_limit_hit(f"user:{user.id}", settings.rate_limit_per_minute)
    if not allowed:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Rate limit exceeded", headers={"Retry-After": "60"})
    request.state.user_id = user.id
    return user


async def require_active_subscription(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    if user.role == "admin":
        return user
    sub = await db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    if sub is None:
        return user
    if sub.status == "trialing" and sub.trial_ends_at and sub.trial_ends_at < datetime.now(UTC):
        sub.status = "expired"
        await db.commit()
    if sub.status not in ("active", "trialing"):
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            "Your free trial has ended. Please subscribe to a plan in Settings to continue.",
        )
    return user


async def ai_rate_limit(user: User = Depends(require_active_subscription)) -> User:
    allowed, _ = await rate_limit_hit(f"ai:{user.id}", settings.ai_rate_limit_per_minute)
    if not allowed:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "AI rate limit exceeded",
                            headers={"Retry-After": "60"})
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin only")
    return user


async def project_role(db: AsyncSession, project: ResearchProject, user: User) -> str | None:
    if project.owner_id == user.id:
        return "owner"
    if user.role == "admin":
        return "owner"
    return await db.scalar(select(ProjectAuthor.role).where(ProjectAuthor.project_id == project.id,
                                                            ProjectAuthor.user_id == user.id))


async def load_project(db: AsyncSession, project_id: uuid.UUID, user: User, min_role: str = "viewer"
                       ) -> ResearchProject:
    project = await db.get(ResearchProject, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    role = await project_role(db, project, user)
    if role is None:
        # Do not reveal existence of projects the user cannot access
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    if ROLE_RANK[role] < ROLE_RANK[min_role]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires {min_role} role on this project")
    return project


async def load_section(db: AsyncSession, section_id: uuid.UUID, user: User, min_role: str = "viewer"
                       ) -> tuple[ResearchSection, ResearchProject]:
    section = await db.get(ResearchSection, section_id)
    if section is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Section not found")
    project = await load_project(db, section.project_id, user, min_role)
    return section, project


async def audit(db: AsyncSession, request: Request | None, user_id: uuid.UUID | None, action: str,
                resource_type: str | None = None, resource_id: str | None = None, **details) -> None:
    ip = request.client.host if request and request.client else None
    db.add(AuditLog(user_id=user_id, action=action, resource_type=resource_type, resource_id=resource_id, ip=ip,
                    details=details))
