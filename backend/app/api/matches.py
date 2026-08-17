# backend/app/api/matches.py
import uuid
from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from app.db import get_session
from app.models.match import Match
from app.schemas.match import MatchResponse, MatchStatusUpdateRequest

router = APIRouter(tags=["matches"])

async def list_matches_for_ngo(ngo_id: uuid.UUID) -> list[Match]:
    async with get_session() as session:
        result = await session.execute(
            select(Match).where(Match.ngo_id == ngo_id).order_by(Match.fit_score.desc())
        )
        return list(result.scalars().all())

async def update_match_status(match_id: uuid.UUID, status: str) -> bool:
    async with get_session() as session:
        result = await session.execute(select(Match).where(Match.id == match_id))
        match = result.scalar_one_or_none()
        if match is None:
            return False
        match.status = status
        await session.commit()
        return True

@router.get("/ngos/{ngo_id}/matches", response_model=list[MatchResponse])
async def get_matches(ngo_id: uuid.UUID) -> list[MatchResponse]:
    matches = await list_matches_for_ngo(ngo_id)
    return [MatchResponse.model_validate(m, from_attributes=True) for m in matches]

@router.patch("/matches/{match_id}")
async def patch_match(match_id: uuid.UUID, payload: MatchStatusUpdateRequest) -> dict:
    updated = await update_match_status(match_id, payload.status)
    if not updated:
        raise HTTPException(status_code=404, detail="Match not found")
    return {"ok": True}
