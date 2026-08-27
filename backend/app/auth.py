# backend/app/auth.py
import uuid
import jwt
from fastapi import HTTPException, Request
from app.config import get_settings

def decode_supabase_jwt(token: str) -> dict:
    """Verify and decode a Supabase-issued access token.

    Supabase Auth signs its JWTs with the project's JWT secret (HS256) and
    always sets aud="authenticated" for a logged-in user's access token.
    Raises HTTPException(401) for any invalid/expired/mis-signed token so
    route handlers never need their own try/except around this.
    """
    settings = get_settings()
    try:
        return jwt.decode(
            token,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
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
