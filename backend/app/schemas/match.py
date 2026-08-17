# backend/app/schemas/match.py
import uuid
from pydantic import BaseModel

class MatchResponse(BaseModel):
    id: uuid.UUID
    opportunity_id: uuid.UUID
    fit_score: int
    rationale: str
    status: str

class MatchStatusUpdateRequest(BaseModel):
    status: str
