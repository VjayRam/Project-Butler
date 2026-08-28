# backend/app/auth.py
import uuid
import jwt
from jwt import PyJWKClient
from fastapi import HTTPException, Request
from app.config import get_settings

# Supabase projects sign access tokens either with a legacy shared HS256
# secret, or (newer projects) with an asymmetric key discoverable via the
# project's public JWKS endpoint. The token's own header names which; this
# client is cached per JWKS URL so repeated verifications don't re-fetch it.
_jwks_client_cache: dict[str, PyJWKClient] = {}

def _get_jwks_client(jwks_url: str) -> PyJWKClient:
    client = _jwks_client_cache.get(jwks_url)
    if client is None:
        client = PyJWKClient(jwks_url)
        _jwks_client_cache[jwks_url] = client
    return client

def decode_supabase_jwt(token: str) -> dict:
    """Verify and decode a Supabase-issued access token.

    Supabase Auth always sets aud="authenticated" for a logged-in user's
    access token. Raises HTTPException(401) for any invalid/expired/
    mis-signed token so route handlers never need their own try/except
    around this.
    """
    settings = get_settings()
    try:
        alg = jwt.get_unverified_header(token).get("alg", "HS256")
        if alg == "HS256":
            return jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience="authenticated",
            )
        if not settings.supabase_url:
            raise HTTPException(status_code=401, detail="Invalid or expired token")
        jwks_url = f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
        signing_key = _get_jwks_client(jwks_url).get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=[alg],
            audience="authenticated",
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from exc

async def get_current_user_id(request: Request) -> uuid.UUID:
    """FastAPI dependency: extracts and verifies the Supabase auth user id
    from the request's Authorization: Bearer header."""
    auth_header = request.headers.get("authorization", "")
    if not auth_header.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = auth_header[len("Bearer "):]
    claims = decode_supabase_jwt(token)
    try:
        return uuid.UUID(claims["sub"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Token missing valid sub claim") from exc
