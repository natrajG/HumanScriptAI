import hashlib
import hmac

import httpx
import respx

from app.core.config import settings
from app.services.payments import fx
from app.services.payments.razorpay import verify_signature


def test_razorpay_signature_verification():
    order_id = "order_123"
    payment_id = "pay_456"
    secret = settings.razorpay_key_secret or ""
    sig = hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    assert verify_signature(order_id=order_id, payment_id=payment_id, signature=sig)


async def test_usd_to_inr_rate_fetched_live_every_call():
    fx._last_known_usd_inr_rate = None
    with respx.mock(assert_all_called=True) as router:
        route = router.get(settings.fx_rate_provider_url).mock(
            return_value=httpx.Response(200, json={"rates": {"INR": 87.5}}))
        rate = await fx.get_usd_to_inr_rate()
        assert rate == 87.5
        assert route.call_count == 1
        # A second call must hit the provider again rather than reuse a cached value.
        router.get(settings.fx_rate_provider_url).mock(
            return_value=httpx.Response(200, json={"rates": {"INR": 88.1}}))
        rate2 = await fx.get_usd_to_inr_rate()
        assert rate2 == 88.1


async def test_usd_to_inr_rate_falls_back_on_provider_failure():
    fx._last_known_usd_inr_rate = 85.0
    with respx.mock(assert_all_called=True) as router:
        router.get(settings.fx_rate_provider_url).mock(return_value=httpx.Response(500))
        rate = await fx.get_usd_to_inr_rate()
        assert rate == 85.0


async def test_usd_to_inr_rate_uses_static_fallback_when_no_cache():
    fx._last_known_usd_inr_rate = None
    with respx.mock(assert_all_called=True) as router:
        router.get(settings.fx_rate_provider_url).mock(return_value=httpx.Response(500))
        rate = await fx.get_usd_to_inr_rate()
        assert rate == settings.fx_rate_fallback_usd_inr

