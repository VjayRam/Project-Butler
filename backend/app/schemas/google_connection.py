# backend/app/schemas/google_connection.py
from pydantic import BaseModel

class GoogleConnectionRequest(BaseModel):
    access_token: str
    refresh_token: str | None = None
    scopes: str
