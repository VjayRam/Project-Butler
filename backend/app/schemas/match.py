# backend/app/schemas/match.py
import uuid
from typing import Literal
from pydantic import BaseModel

# Mirrors the CHECK constraint on matches.status.
MatchStatus = Literal["new", "reviewed", "applied", "dismissed"]

class MatchResponse(BaseModel):
    id: uuid.UUID
    opportunity_id: uuid.UUID
    fit_score: int
    rationale: str
    status: str

class MatchStatusUpdateRequest(BaseModel):
    status: MatchStatus
