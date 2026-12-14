import uuid

import jwt
import pytest

from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    hash_token,
    new_refresh_token,
    verify_password,
)


def test_password_hashing_roundtrip():
    h = hash_password("correct horse battery")
    assert h != "correct horse battery"
    assert verify_password("correct horse battery", h)
    assert not verify_password("wrong", h)


def test_access_token_roundtrip_and_tamper():
    uid = uuid.uuid4()
    tok = create_access_token(uid, "user")
    assert decode_access_token(tok)["sub"] == str(uid)
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(tok[:-2] + ("A" if tok[-1] != "A" else "B") + tok[-1])


def test_refresh_tokens_are_random_and_hashed():
    raw1, h1 = new_refresh_token()
    raw2, _ = new_refresh_token()
    assert raw1 != raw2
    assert hash_token(raw1) == h1 and raw1 not in h1
