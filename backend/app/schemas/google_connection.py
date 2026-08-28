# backend/app/schemas/google_connection.py
from pydantic import BaseModel

class GoogleConnectionRequest(BaseModel):
    access_token: str
    refresh_token: str | None = None
    scopes: str

class GoogleConnectionStatusResponse(BaseModel):
    connected: bool
    connected_at: str | None = None
    scopes: str | None = None
