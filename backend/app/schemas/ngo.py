# backend/app/schemas/ngo.py
import uuid
from pydantic import BaseModel

class NgoOnboardingRequest(BaseModel):
    legal_name: str
    ein: str | None = None
    address: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    exact_budget: str | None = None
    website: str | None = None
    mission_statement: str
    cause_area: str
    geography_bucket: str
    org_type: str
    budget_range: str
    org_size_bucket: str
    past_grants: str | None = None

class NgoOnboardingResponse(BaseModel):
    ngo_id: uuid.UUID

class NgoProfileResponse(BaseModel):
    legal_name: str
    has_ein: bool
    address: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    exact_budget: str | None = None
    website: str | None = None
    mission_statement: str
    cause_area: str
    geography_bucket: str
    org_type: str
    budget_range: str
    org_size_bucket: str
    past_grants: str | None = None

class NgoProfileUpdateRequest(BaseModel):
    legal_name: str
    ein: str | None = None
    address: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    exact_budget: str | None = None
    website: str | None = None
    mission_statement: str
    cause_area: str
    geography_bucket: str
    org_type: str
    budget_range: str
    org_size_bucket: str
    past_grants: str | None = None
