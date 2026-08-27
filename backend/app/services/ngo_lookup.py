# backend/app/services/ngo_lookup.py
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.ngo import NgoMatchingProfile

async def get_ngo_id_for_auth_user(session: AsyncSession, auth_user_id: uuid.UUID) -> uuid.UUID | None:
    result = await session.execute(
        select(NgoMatchingProfile.ngo_id).where(NgoMatchingProfile.auth_user_id == auth_user_id)
    )
    return result.scalar_one_or_none()
