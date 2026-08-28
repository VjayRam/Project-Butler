# backend/app/api/ngo.py
import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from app.auth import get_current_user_id
from app.db import get_session
from app.crypto import decrypt_field, encrypt_field, hash_field
from app.models.ngo import NgoIdentity, NgoMatchingProfile
from app.schemas.ngo import (
    NgoOnboardingRequest,
    NgoOnboardingResponse,
    NgoProfileResponse,
    NgoProfileUpdateRequest,
)
from app.services.clustering import assign_cluster
from app.services.matching import embed_text
from app.services.ngo_lookup import get_ngo_id_for_auth_user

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

async def fetch_ngo_profile(ngo_id: uuid.UUID) -> NgoProfileResponse | None:
    async with get_session() as session:
        profile_result = await session.execute(
            select(NgoMatchingProfile).where(NgoMatchingProfile.ngo_id == ngo_id)
        )
        profile = profile_result.scalar_one_or_none()
        if profile is None:
            return None

        identity_result = await session.execute(
            select(NgoIdentity).where(NgoIdentity.ngo_id == ngo_id)
        )
        identity = identity_result.scalar_one_or_none()

    return NgoProfileResponse(
        legal_name=decrypt_field(identity.legal_name_enc) if identity else "",
        has_ein=bool(identity and identity.ein_hash),
        address=decrypt_field(identity.address_enc) if identity and identity.address_enc else None,
        contact_email=decrypt_field(identity.contact_email_enc) if identity and identity.contact_email_enc else None,
        contact_phone=decrypt_field(identity.contact_phone_enc) if identity and identity.contact_phone_enc else None,
        exact_budget=decrypt_field(identity.exact_budget_enc) if identity and identity.exact_budget_enc else None,
        website=profile.website,
        mission_statement=profile.mission_statement,
        cause_area=profile.cause_area,
        geography_bucket=profile.geography_bucket,
        org_type=profile.org_type,
        budget_range=profile.budget_range,
        org_size_bucket=profile.org_size_bucket,
        past_grants=profile.past_grants,
    )

async def update_ngo_profile(ngo_id: uuid.UUID, payload: NgoProfileUpdateRequest) -> None:
    async with get_session() as session:
        profile_result = await session.execute(
            select(NgoMatchingProfile).where(NgoMatchingProfile.ngo_id == ngo_id)
        )
        profile = profile_result.scalar_one_or_none()

        identity_result = await session.execute(
            select(NgoIdentity).where(NgoIdentity.ngo_id == ngo_id)
        )
        identity = identity_result.scalar_one_or_none()

        profile.mission_statement = payload.mission_statement
        profile.cause_area = payload.cause_area
        profile.geography_bucket = payload.geography_bucket
        profile.cluster_id = await assign_cluster(session, payload.cause_area, payload.geography_bucket)
        profile.org_type = payload.org_type
        profile.budget_range = payload.budget_range
        profile.org_size_bucket = payload.org_size_bucket
        profile.past_grants = payload.past_grants
        profile.website = payload.website
        profile.profile_embedding = embed_text(payload.mission_statement)
        profile.updated_at = datetime.utcnow()

        identity.legal_name_enc = encrypt_field(payload.legal_name)
        identity.address_enc = encrypt_field(payload.address) if payload.address else None
        identity.contact_email_enc = encrypt_field(payload.contact_email) if payload.contact_email else None
        identity.contact_phone_enc = encrypt_field(payload.contact_phone) if payload.contact_phone else None
        identity.exact_budget_enc = encrypt_field(payload.exact_budget) if payload.exact_budget else None
        # EIN is one-way hashed and never displayed back to the user, so an
        # omitted field means "leave the existing hash as-is", not "clear it".
        if payload.ein:
            identity.ein_hash = hash_field(payload.ein)

        await session.commit()

@router.get("/me/profile", response_model=NgoProfileResponse)
async def get_my_profile(
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> NgoProfileResponse:
    async with get_session() as session:
        ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
    if ngo_id is None:
        raise HTTPException(status_code=404, detail="No NGO profile for this account")

    profile = await fetch_ngo_profile(ngo_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="No NGO profile for this account")
    return profile

@router.patch("/me/profile")
async def patch_my_profile(
    payload: NgoProfileUpdateRequest,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> dict:
    async with get_session() as session:
        ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
    if ngo_id is None:
        raise HTTPException(status_code=404, detail="No NGO profile for this account")

    await update_ngo_profile(ngo_id, payload)
    return {"ok": True}
