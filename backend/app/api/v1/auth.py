import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_db
from app.core.deps import audit, current_user
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    new_refresh_token,
    verify_password,
)
from app.models import RefreshToken, Subscription, User
from app.schemas.api import (
    ForgotPasswordIn,
    LoginIn,
    RefreshIn,
    RegisterIn,
    ResetPasswordIn,
    TokenOut,
    UserOut,
    UserUpdate,
)
from app.services.cache import rate_limit_hit
from app.services.email import send_email

router = APIRouter(prefix="/auth", tags=["auth"])

# Constant-time-ish dummy hash so unknown emails cost the same as wrong passwords
_DUMMY_HASH = hash_password("dummy-password-for-timing-0")


async def _ip_limit(request: Request, bucket: str, limit: int = 10) -> None:
    ip = request.client.host if request.client else "unknown"
    allowed, _ = await rate_limit_hit(f"{bucket}:{ip}", limit)
    if not allowed:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts, try again later")


async def _issue_tokens(db: AsyncSession, user: User, family_id: uuid.UUID | None = None) -> TokenOut:
    raw, digest = new_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=digest, family_id=family_id or uuid.uuid4(),
                        expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_days)))
    await db.commit()
    return TokenOut(access_token=create_access_token(user.id, user.role), refresh_token=raw,
                    expires_in=settings.access_token_minutes * 60)


def _trial_ends() -> datetime:
    return datetime.now(UTC) + timedelta(days=settings.free_trial_days)


async def _ensure_subscription(db: AsyncSession, user: User) -> Subscription:
    sub = await db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    if sub is None:
        sub = Subscription(
            user_id=user.id,
            plan="free",
            status="trialing",
            monthly_token_quota=settings.free_trial_monthly_quota,
            trial_ends_at=_trial_ends(),
            trial_used=True,
        )
        db.add(sub)
        await db.flush()
        return sub
    if sub.status == "trialing" and sub.trial_ends_at and sub.trial_ends_at < datetime.now(UTC):
        sub.status = "expired"
    elif sub.plan == "free" and not sub.trial_used:
        sub.status = "trialing"
        sub.monthly_token_quota = max(sub.monthly_token_quota, settings.free_trial_monthly_quota)
        sub.trial_ends_at = _trial_ends()
        sub.trial_used = True
    return sub


def _safe_next(next_path: str | None) -> str:
    if next_path and next_path.startswith("/") and not next_path.startswith("//"):
        return next_path
    return "/dashboard"


def _google_enabled() -> bool:
    return bool(settings.google_client_id and settings.google_client_secret)


def _google_state(next_path: str) -> str:
    payload = {
        "purpose": "google_oauth_state",
        "next": _safe_next(next_path),
        "exp": datetime.now(UTC) + timedelta(minutes=10),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


@router.post("/register", response_model=TokenOut, status_code=201)
async def register(body: RegisterIn, request: Request, db: AsyncSession = Depends(get_db)):
    await _ip_limit(request, "register", 5)
    email = body.email.lower()
    if await db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    user = User(email=email, full_name=body.full_name.strip(), password_hash=hash_password(body.password))
    db.add(user)
    await db.flush()
    await _ensure_subscription(db, user)
    await audit(db, request, user.id, "auth.register", "user", str(user.id))
    return await _issue_tokens(db, user)


@router.get("/providers")
async def providers():
    return {"google": {"enabled": _google_enabled()}}


@router.get("/google/start")
async def google_start(next: str | None = None):
    if not _google_enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Google sign-in is not configured")
    state = quote(_google_state(_safe_next(next)))
    redirect_uri = quote(settings.google_oauth_redirect_uri, safe="")
    client_id = quote(settings.google_client_id or "", safe="")
    url = ("https://accounts.google.com/o/oauth2/v2/auth"
           f"?client_id={client_id}"
           f"&redirect_uri={redirect_uri}"
           "&response_type=code"
           "&scope=openid%20email%20profile"
           f"&state={state}"
           "&prompt=select_account")
    return RedirectResponse(url, status_code=307)


@router.get("/google/callback")
async def google_callback(code: str | None = None, state: str | None = None, db: AsyncSession = Depends(get_db)):
    if not _google_enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Google sign-in is not configured")
    if not code or not state:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing code/state")
    try:
        payload = jwt.decode(state, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        if payload.get("purpose") != "google_oauth_state":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid state")
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired state") from None
    next_path = _safe_next(payload.get("next"))
    async with httpx.AsyncClient(timeout=20) as c:
        token = await c.post("https://oauth2.googleapis.com/token", data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": settings.google_oauth_redirect_uri,
            "grant_type": "authorization_code",
        })
        if token.status_code >= 400:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Google token exchange failed")
        access = token.json().get("access_token")
        if not access:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Google token exchange returned no access token")
        me = await c.get("https://www.googleapis.com/oauth2/v3/userinfo",
                         headers={"Authorization": f"Bearer {access}"})
        if me.status_code >= 400:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unable to fetch Google user profile")
    profile = me.json()
    email = str(profile.get("email", "")).lower()
    if not email:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Google profile did not provide an email")
    if profile.get("email_verified") is False:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Google email is not verified")
    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        name = str(profile.get("name") or profile.get("given_name") or email.split("@")[0]).strip()[:200]
        user = User(email=email, full_name=name or "Google User",
                    password_hash=hash_password(f"{uuid.uuid4().hex}Aa1!"), role="user")
        db.add(user)
        await db.flush()
    await _ensure_subscription(db, user)
    tok = await _issue_tokens(db, user)
    fragment = (f"access_token={quote(tok.access_token, safe='')}"
                f"&refresh_token={quote(tok.refresh_token, safe='')}"
                f"&expires_in={tok.expires_in}"
                f"&next={quote(next_path, safe='')}")
    return RedirectResponse(f"{settings.app_base_url}/google/callback#{fragment}", status_code=303)


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, request: Request, db: AsyncSession = Depends(get_db)):
    await _ip_limit(request, "login", 10)
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not ok or not user.is_active:
        await audit(db, request, user.id if user else None, "auth.login_failed", details_email=body.email.lower())
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    await _ensure_subscription(db, user)
    await audit(db, request, user.id, "auth.login", "user", str(user.id))
    return await _issue_tokens(db, user)


@router.post("/refresh", response_model=TokenOut)
async def refresh(body: RefreshIn, request: Request, db: AsyncSession = Depends(get_db)):
    await _ip_limit(request, "refresh", 30)
    token = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(body.refresh_token))
                            .with_for_update())
    now = datetime.now(UTC)
    if token is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")
    if token.revoked_at is not None:
        # Reuse of a rotated token: assume theft and revoke the whole family
        await db.execute(update(RefreshToken).where(RefreshToken.family_id == token.family_id,
                                                    RefreshToken.revoked_at.is_(None)).values(revoked_at=now))
        await audit(db, request, token.user_id, "auth.refresh_reuse_detected", "refresh_family",
                    str(token.family_id))
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token reuse detected; please sign in again")
    if token.expires_at < now:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token expired")
    user = await db.get(User, token.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User inactive")
    token.revoked_at = now
    return await _issue_tokens(db, user, token.family_id)


@router.post("/logout", status_code=204)
async def logout(body: RefreshIn, db: AsyncSession = Depends(get_db)):
    token = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(body.refresh_token)))
    if token is not None:
        await db.execute(update(RefreshToken).where(RefreshToken.family_id == token.family_id,
                                                    RefreshToken.revoked_at.is_(None))
                         .values(revoked_at=datetime.now(UTC)))
        await db.commit()


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(current_user)):
    return user


@router.patch("/me", response_model=UserOut)
async def update_me(body: UserUpdate, request: Request, user: User = Depends(current_user),
                    db: AsyncSession = Depends(get_db)):
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(user, k, v)
    if "training_consent" in data:
        await audit(db, request, user.id, "user.training_consent", "user", str(user.id),
                    value=data["training_consent"])
    await db.commit()
    await db.refresh(user)
    return user


def _reset_token(user: User) -> str:
    payload = {
        "purpose": "password_reset",
        "sub": str(user.id),
        "pwh": user.password_hash[:16],
        "exp": datetime.now(UTC) + timedelta(minutes=30),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


@router.post("/forgot-password")
async def forgot_password(body: ForgotPasswordIn, request: Request, db: AsyncSession = Depends(get_db)):
    await _ip_limit(request, "forgot_password", 5)
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if user is not None and user.is_active:
        token = _reset_token(user)
        reset_url = f"{settings.app_base_url.rstrip('/')}/reset-password?token={quote(token)}"
        text = (
            f"Hi {user.full_name},\n\n"
            f"Reset your HumanScriptAI password using the link below (valid for 30 minutes):\n\n"
            f"{reset_url}\n\n"
            "If you did not request this, you can safely ignore this email."
        )
        await send_email(user.email, "HumanScriptAI password reset", text)
        await audit(db, request, user.id, "auth.forgot_password", "user", str(user.id))
        await db.commit()
    return {"ok": True, "message": "If an account exists for that email, a password reset link has been sent."}


@router.post("/reset-password")
async def reset_password(body: ResetPasswordIn, request: Request, db: AsyncSession = Depends(get_db)):
    await _ip_limit(request, "reset_password", 10)
    try:
        payload = jwt.decode(body.token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        if payload.get("purpose") != "password_reset":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid reset token")
        user_id = uuid.UUID(payload["sub"])
        pwh = payload.get("pwh")
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired reset token") from None

    user = await db.get(User, user_id)
    if user is None or not user.is_active or user.password_hash[:16] != pwh:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired reset token")

    now = datetime.now(UTC)
    user.password_hash = hash_password(body.new_password)
    await db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id,
                                                RefreshToken.revoked_at.is_(None)).values(revoked_at=now))
    await audit(db, request, user.id, "auth.password_reset", "user", str(user.id))
    await db.commit()
    return {"ok": True, "message": "Password updated. You can now sign in."}
