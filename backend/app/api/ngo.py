# backend/app/api/ngo.py
import uuid
from fastapi import APIRouter, Depends
from app.auth import get_current_user_id
from app.db import get_session
from app.crypto import encrypt_field, hash_field
from app.models.ngo import NgoIdentity, NgoMatchingProfile
from app.schemas.ngo import NgoOnboardingRequest, NgoOnboardingResponse
from app.services.clustering import assign_cluster
from app.services.matching import embed_text

router = APIRouter(prefix="/ngos", tags=["ngo"])

async def create_ngo(payload: NgoOnboardingRequest, auth_user_id: uuid.UUID) -> uuid.UUID:
    async with get_session() as session:
        profile = NgoMatchingProfile(
            auth_user_id=auth_user_id,
            mission_statement=payload.mission_statement,
            cause_area=payload.cause_area,
            geography_bucket=payload.geography_bucket,
            org_type=payload.org_type,
            budget_range=payload.budget_range,
            org_size_bucket=payload.org_size_bucket,
            past_grants=payload.past_grants,
            website=payload.website,
            profile_embedding=embed_text(payload.mission_statement),
        )
        session.add(profile)
        await session.flush()

        profile.cluster_id = await assign_cluster(session, payload.cause_area, payload.geography_bucket)

        identity = NgoIdentity(
            ngo_id=profile.ngo_id,
            legal_name_enc=encrypt_field(payload.legal_name),
            ein_hash=hash_field(payload.ein) if payload.ein else None,
            address_enc=encrypt_field(payload.address) if payload.address else None,
            contact_email_enc=encrypt_field(payload.contact_email) if payload.contact_email else None,
            contact_phone_enc=encrypt_field(payload.contact_phone) if payload.contact_phone else None,
            exact_budget_enc=encrypt_field(payload.exact_budget) if payload.exact_budget else None,
        )
        session.add(identity)
        await session.commit()
        return profile.ngo_id

@router.post("", response_model=NgoOnboardingResponse, status_code=201)
async def onboard_ngo(
    payload: NgoOnboardingRequest,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> NgoOnboardingResponse:
    ngo_id = await create_ngo(payload, auth_user_id)
    return NgoOnboardingResponse(ngo_id=ngo_id)
