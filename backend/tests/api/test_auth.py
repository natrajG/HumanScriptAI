from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from app.core.config import settings
from tests.conftest import hdr, register

API = "/api/v1"


async def test_register_login_me(client):
    h = await register(client, "a@example.org")
    r = await client.get(f"{API}/auth/me", headers=hdr(h))
    assert r.status_code == 200 and r.json()["email"] == "a@example.org"
    assert (await client.post(f"{API}/auth/register", json={
        "email": "a@example.org", "password": "Another1!passw", "full_name": "x"})).status_code == 409
    bad = await client.post(f"{API}/auth/login", json={"email": "a@example.org", "password": "wrongwrongwrong"})
    assert bad.status_code == 401
    ok = await client.post(f"{API}/auth/login", json={"email": "a@example.org", "password": "Sup3rSecret!pw"})
    assert ok.status_code == 200 and ok.json()["access_token"]


async def test_password_reset_over_smtp(client, monkeypatch):
    address = "researcher@example.org"
    await register(client, address)
    monkeypatch.setattr(settings, "smtp_host", "smtp.resend.com")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_use_tls", True)
    monkeypatch.setattr(settings, "smtp_user", "resend")
    monkeypatch.setattr(settings, "smtp_password", "test-only")
    monkeypatch.setattr(settings, "mail_from", "support@example.org")
    with patch("app.services.email.smtplib.SMTP") as connect:
        smtp = connect.return_value.__enter__.return_value
        path = f"{API}/auth/forgot-password"
        unknown = await client.post(path, json={"email": "unknown@example.org"})
        connect.assert_not_called()
        known = await client.post(path, json={"email": address})
        assert known.status_code == unknown.status_code == 200
        assert known.json() == unknown.json()
        connect.assert_called_once_with("smtp.resend.com", 587, timeout=15)
        smtp.starttls.assert_called_once()
        smtp.login.assert_called_once_with("resend", "test-only")
        smtp.send_message.assert_called_once()
        message = smtp.send_message.call_args.args[0]
    assert message["To"] == address and message["From"] == "support@example.org"
    link = next(line for line in message.get_content().splitlines() if "/reset-password?" in line)
    assert link.startswith(f"{settings.app_base_url.rstrip('/')}/reset-password?token=")
    token = parse_qs(urlsplit(link).query)["token"][0]
    reset = await client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "Changed1!passw"})
    assert reset.status_code == 200


async def test_weak_password_rejected(client):
    r = await client.post(f"{API}/auth/register", json={"email": "b@example.org", "password": "short",
                                                        "full_name": "B"})
    assert r.status_code == 422


async def test_refresh_rotation_and_reuse_detection(client):
    h = await register(client, "c@example.org")
    r1 = await client.post(f"{API}/auth/refresh", json={"refresh_token": h["_refresh"]})
    assert r1.status_code == 200
    new_refresh = r1.json()["refresh_token"]
    assert new_refresh != h["_refresh"]
    # Re-using the rotated token is treated as theft: the whole family is revoked.
    reuse = await client.post(f"{API}/auth/refresh", json={"refresh_token": h["_refresh"]})
    assert reuse.status_code == 401
    after = await client.post(f"{API}/auth/refresh", json={"refresh_token": new_refresh})
    assert after.status_code == 401


async def test_requires_auth(client):
    assert (await client.get(f"{API}/projects")).status_code == 401
    r = await client.get(f"{API}/projects", headers={"Authorization": "Bearer not-a-token"})
    assert r.status_code == 401


async def test_health_and_security_headers(client):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-request-id")


async def test_login_rate_limited(client):
    await register(client, "rl@example.org")
    codes = []
    for _ in range(25):
        r = await client.post(f"{API}/auth/login", json={"email": "rl@example.org", "password": "wrong-password"})
        codes.append(r.status_code)
    assert 429 in codes, codes


async def test_auth_providers_exposed(client):
    r = await client.get(f"{API}/auth/providers")
    assert r.status_code == 200
    data = r.json()
    assert "google" in data and isinstance(data["google"]["enabled"], bool)


async def test_local_domain_email_allowed_for_auth(client):
    r = await client.post(f"{API}/auth/register", json={
        "email": "test@humanscriptai.local", "password": "Sup3rSecret!pw", "full_name": "Test User"})
    assert r.status_code == 201
