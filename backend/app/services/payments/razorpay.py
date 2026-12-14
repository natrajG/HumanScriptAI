from __future__ import annotations

import base64
import hashlib
import hmac
import uuid

import httpx

from app.core.config import settings
from app.services.llm.base import LLMError


def is_configured() -> bool:
    return bool(settings.razorpay_key_id and settings.razorpay_key_secret)


def _auth_header() -> dict[str, str]:
    token = base64.b64encode(f"{settings.razorpay_key_id}:{settings.razorpay_key_secret}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


async def create_order(*, amount_minor: int, currency: str, receipt: str, notes: dict[str, str] | None = None) -> dict:
    if not is_configured():
        raise LLMError("Razorpay is not configured", retryable=False)
    payload = {"amount": amount_minor, "currency": currency, "receipt": receipt, "notes": notes or {}}
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post("https://api.razorpay.com/v1/orders", json=payload, headers=_auth_header())
    if r.status_code >= 400:
        raise LLMError(f"Razorpay order creation failed: HTTP {r.status_code}", retryable=False)
    return r.json()


def verify_signature(*, order_id: str, payment_id: str, signature: str) -> bool:
    secret = settings.razorpay_key_secret or ""
    expected = hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def new_receipt() -> str:
    return f"hsai_{uuid.uuid4().hex[:20]}"
