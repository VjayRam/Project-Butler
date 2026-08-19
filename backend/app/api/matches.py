# backend/app/api/matches.py
import uuid
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from app.db import get_session
from app.models.match import Match
from app.models.opportunity import Opportunity
from app.schemas.match import FunderType, MatchListResponse, MatchResponse, MatchSort, MatchStatusUpdateRequest

router = APIRouter(tags=["matches"])

_SORT_COLUMNS = {
    "fit": (Match.fit_score.desc(),),
    "updated": (Match.updated_at.desc(),),
    # NULLS-last without dialect-specific syntax: sort "has no deadline" (True) after "has one" (False).
    "deadline": (Opportunity.deadline.is_(None), Opportunity.deadline.asc()),
}

async def list_matches_for_ngo(
    ngo_id: uuid.UUID,
    sort: MatchSort = "fit",
    limit: int = 15,
    offset: int = 0,
    funder_type: FunderType | None = None,
) -> tuple[list[dict], int]:
    async with get_session() as session:
        count_query = (
            select(func.count(Match.id))
            .join(Opportunity, Match.opportunity_id == Opportunity.id)
            .where(Match.ngo_id == ngo_id)
        )
        page_query = (
            select(Match, Opportunity)
            .join(Opportunity, Match.opportunity_id == Opportunity.id)
            .where(Match.ngo_id == ngo_id)
        )
        if funder_type is not None:
            count_query = count_query.where(Opportunity.funder_type == funder_type)
            page_query = page_query.where(Opportunity.funder_type == funder_type)

        total = await session.scalar(count_query)

        result = await session.execute(
            page_query.order_by(*_SORT_COLUMNS[sort]).limit(limit).offset(offset)
        )
        items = [
            {
                "id": match.id,
                "opportunity_id": match.opportunity_id,
                "fit_score": match.fit_score,
                "rationale": match.rationale,
                "status": match.status,
                "updated_at": match.updated_at,
                "opportunity_title": opportunity.title,
                "funder_name": opportunity.funder_name,
                "funder_type": opportunity.funder_type,
                "source_url": opportunity.source_url,
                "deadline": opportunity.deadline,
            }
            for match, opportunity in result.all()
        ]
        return items, total or 0

async def update_match_status(match_id: uuid.UUID, status: str) -> bool:
    async with get_session() as session:
        result = await session.execute(select(Match).where(Match.id == match_id))
        match = result.scalar_one_or_none()
        if match is None:
            return False
        match.status = status
        await session.commit()
        return True

@router.get("/ngos/{ngo_id}/matches", response_model=MatchListResponse)
async def get_matches(
    ngo_id: uuid.UUID,
    sort: MatchSort = "fit",
    limit: int = Query(default=15, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    funder_type: FunderType | None = None,
) -> MatchListResponse:
    items, total = await list_matches_for_ngo(
        ngo_id, sort=sort, limit=limit, offset=offset, funder_type=funder_type
    )
    return MatchListResponse(items=[MatchResponse.model_validate(m) for m in items], total=total)

@router.patch("/matches/{match_id}")
async def patch_match(match_id: uuid.UUID, payload: MatchStatusUpdateRequest) -> dict:
    updated = await update_match_status(match_id, payload.status)
    if not updated:
        raise HTTPException(status_code=404, detail="Match not found")
    return {"ok": True}
