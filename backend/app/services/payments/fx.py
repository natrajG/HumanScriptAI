from __future__ import annotations

import logging

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

# Last successfully fetched rate, kept only as a resilience fallback if a later
# live lookup fails (e.g. provider outage). Never used in place of a fresh fetch
# when the live lookup succeeds.
_last_known_usd_inr_rate: float | None = None


async def get_usd_to_inr_rate() -> float:
    """Return the current USD->INR exchange rate, fetched live on every call.

    Payments must always use today's rate rather than a stale/hardcoded one.
    If the live provider is unreachable, falls back to the last rate this
    process fetched successfully, and finally to a static configured rate, so
    checkout never hard-fails purely because of an FX-provider outage.
    """
    global _last_known_usd_inr_rate
    try:
        async with httpx.AsyncClient(timeout=settings.fx_rate_http_timeout_s) as client:
            resp = await client.get(settings.fx_rate_provider_url)
        resp.raise_for_status()
        rate = float(resp.json()["rates"]["INR"])
        if rate <= 0:
            raise ValueError(f"non-positive USD->INR rate: {rate}")
        _last_known_usd_inr_rate = rate
        return rate
    except Exception as exc:  # noqa: BLE001 - any network/parse failure falls back
        fallback = _last_known_usd_inr_rate or settings.fx_rate_fallback_usd_inr
        logger.warning("Live USD->INR rate fetch failed (%s); using fallback rate %s", exc, fallback)
        return fallback
