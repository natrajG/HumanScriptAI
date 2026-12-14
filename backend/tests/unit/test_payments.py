import hashlib
import hmac

from app.core.config import settings
from app.services.payments.razorpay import verify_signature


def test_razorpay_signature_verification():
    order_id = "order_123"
    payment_id = "pay_456"
    secret = settings.razorpay_key_secret or ""
    sig = hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    assert verify_signature(order_id=order_id, payment_id=payment_id, signature=sig)
