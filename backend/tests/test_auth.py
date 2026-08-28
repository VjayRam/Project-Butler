# backend/tests/test_auth.py
import uuid
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException

SECRET = "test-jwt-secret"  # matches tests/conftest.py's SUPABASE_JWT_SECRET

def _make_token(sub: str, secret: str = SECRET, **extra_claims):
    return jwt.encode({"sub": sub, "aud": "authenticated", **extra_claims}, secret, algorithm="HS256")

def test_decode_supabase_jwt_returns_claims_for_valid_token():
    from app.auth import decode_supabase_jwt
    user_id = str(uuid.uuid4())
    token = _make_token(user_id)
    claims = decode_supabase_jwt(token)
    assert claims["sub"] == user_id

def test_decode_supabase_jwt_rejects_bad_signature():
    from app.auth import decode_supabase_jwt
    token = _make_token(str(uuid.uuid4()), secret="wrong-secret")
    with pytest.raises(HTTPException) as exc_info:
        decode_supabase_jwt(token)
    assert exc_info.value.status_code == 401

def test_decode_supabase_jwt_rejects_expired_token():
    from app.auth import decode_supabase_jwt
    import time
    token = _make_token(str(uuid.uuid4()), exp=int(time.time()) - 60)
    with pytest.raises(HTTPException) as exc_info:
        decode_supabase_jwt(token)
    assert exc_info.value.status_code == 401

@pytest.mark.asyncio
async def test_get_current_user_id_extracts_uuid_from_bearer_header():
    from app.auth import get_current_user_id
    from starlette.requests import Request
    user_id = uuid.uuid4()
    token = _make_token(str(user_id))
    scope = {
        "type": "http",
        "headers": [(b"authorization", f"Bearer {token}".encode())],
    }
    request = Request(scope)
    result = await get_current_user_id(request)
    assert result == user_id

@pytest.mark.asyncio
async def test_get_current_user_id_rejects_missing_header():
    from app.auth import get_current_user_id
    from starlette.requests import Request
    request = Request({"type": "http", "headers": []})
    with pytest.raises(HTTPException) as exc_info:
        await get_current_user_id(request)
    assert exc_info.value.status_code == 401


def test_decode_supabase_jwt_verifies_asymmetric_token_via_jwks(monkeypatch):
    """Newer Supabase projects sign tokens with an asymmetric key (ES256/RS256)
    discoverable via the project's JWKS endpoint, not the legacy shared secret."""
    from app import auth as auth_module

    private_key = ec.generate_private_key(ec.SECP256R1())
    public_key = private_key.public_key()

    user_id = str(uuid.uuid4())
    token = jwt.encode(
        {"sub": user_id, "aud": "authenticated"},
        private_key,
        algorithm="ES256",
        headers={"kid": "test-key-1"},
    )

    class _FakeSigningKey:
        key = public_key

    class _FakeJwksClient:
        def get_signing_key_from_jwt(self, _token):
            return _FakeSigningKey()

    monkeypatch.setattr(auth_module, "_get_jwks_client", lambda url: _FakeJwksClient())
    # get_settings() is lru_cached; patch the cached instance's attribute
    # directly rather than the env var, so this test doesn't depend on
    # conftest's autouse fixture ordering.
    settings = auth_module.get_settings()
    monkeypatch.setattr(settings, "supabase_url", "https://example.supabase.co")

    claims = auth_module.decode_supabase_jwt(token)
    assert claims["sub"] == user_id


def test_decode_supabase_jwt_rejects_asymmetric_token_without_supabase_url(monkeypatch):
    """Without SUPABASE_URL configured, a non-HS256 token can't be verified
    at all -- must fail closed (401), never silently accept it unverified."""
    from app import auth as auth_module

    private_key = ec.generate_private_key(ec.SECP256R1())
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "aud": "authenticated"},
        private_key,
        algorithm="ES256",
    )

    settings = auth_module.get_settings()
    monkeypatch.setattr(settings, "supabase_url", None)

    with pytest.raises(HTTPException) as exc_info:
        auth_module.decode_supabase_jwt(token)
    assert exc_info.value.status_code == 401
