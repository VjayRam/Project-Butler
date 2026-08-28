# backend/app/api/google_connection.py
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from app.auth import get_current_user_id
from app.crypto import encrypt_field
from app.db import get_session
from app.models.google_connection import NgoGoogleConnection
from app.schemas.google_connection import GoogleConnectionRequest, GoogleConnectionStatusResponse
from app.services.ngo_lookup import get_ngo_id_for_auth_user

router = APIRouter(prefix="/ngos/me", tags=["google-connection"])

async def store_google_connection(
    ngo_id: uuid.UUID, access_token: str, refresh_token: str | None, scopes: str
) -> None:
    async with get_session() as session:
        connection = NgoGoogleConnection(
            ngo_id=ngo_id,
            access_token_enc=encrypt_field(access_token),
            refresh_token_enc=encrypt_field(refresh_token) if refresh_token else None,
            scopes=scopes,
        )
        await session.merge(connection)
        await session.commit()

async def fetch_google_connection(ngo_id: uuid.UUID) -> NgoGoogleConnection | None:
    async with get_session() as session:
        result = await session.execute(
            select(NgoGoogleConnection).where(NgoGoogleConnection.ngo_id == ngo_id)
        )
        return result.scalar_one_or_none()

@router.post("/google-connection", status_code=201)
async def connect_google(
    payload: GoogleConnectionRequest,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> dict:
    async with get_session() as session:
        ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
    if ngo_id is None:
        raise HTTPException(status_code=404, detail="No NGO profile for this account")

    await store_google_connection(ngo_id, payload.access_token, payload.refresh_token, payload.scopes)
    return {"ok": True}

@router.get("/google-connection", response_model=GoogleConnectionStatusResponse)
async def get_google_connection_status(
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> GoogleConnectionStatusResponse:
    async with get_session() as session:
        ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
    if ngo_id is None:
        raise HTTPException(status_code=404, detail="No NGO profile for this account")

    connection = await fetch_google_connection(ngo_id)
    if connection is None:
        return GoogleConnectionStatusResponse(connected=False)

    return GoogleConnectionStatusResponse(
        connected=True,
        connected_at=connection.connected_at.isoformat(),
        scopes=connection.scopes,
    )
