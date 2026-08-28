# backend/app/schemas/match.py
import uuid
from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel

# Mirrors the CHECK constraint on matches.status.
MatchStatus = Literal["new", "reviewed", "applied", "dismissed"]

# Sort keys the dashboard's left panel offers.
MatchSort = Literal["fit", "updated", "deadline"]

# Mirrors the CHECK constraint on opportunities.funder_type.
FunderType = Literal["government", "corporate", "individual"]

class MatchResponse(BaseModel):
    id: uuid.UUID
    opportunity_id: uuid.UUID
    fit_score: int
    rationale: str
    status: str
    opportunity_title: str
    funder_name: str | None = None
    funder_type: str | None = None
    source_url: str
    source_type: str
    deadline: date | None = None
    updated_at: datetime

class MatchListResponse(BaseModel):
    items: list[MatchResponse]
    total: int

class MatchStatusUpdateRequest(BaseModel):
    status: MatchStatus
