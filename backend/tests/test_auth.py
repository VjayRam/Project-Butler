# backend/tests/test_auth.py
import uuid
import jwt
import pytest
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
