# backend/app/services/matching.py
import hashlib
import json
import logging
import math
from datetime import date
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.ngo import NgoMatchingProfile
from app.models.opportunity import Opportunity
from app.models.match import Match
from app.providers.llm.base import LLMProvider

logger = logging.getLogger(__name__)

EMBED_DIM = 384

def embed_text(text: str) -> list[float]:
    """Deterministic hashed bag-of-words embedding (no external model dependency).
    Swappable for a real sentence-transformers model later without changing callers."""
    vec = [0.0] * EMBED_DIM
    for token in text.lower().split():
        idx = int(hashlib.sha256(token.encode()).hexdigest(), 16) % EMBED_DIM
        vec[idx] += 1.0
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]

async def top_candidates(session: AsyncSession, ngo_profile: NgoMatchingProfile, limit: int = 10) -> list[Opportunity]:
    embedding = ngo_profile.profile_embedding or embed_text(ngo_profile.mission_statement)
    result = await session.execute(
        select(Opportunity)
        .where(Opportunity.deadline.is_(None) | (Opportunity.deadline >= date.today()))
        .order_by(Opportunity.description_embedding.cosine_distance(embedding))
        .limit(limit)
    )
    return list(result.scalars().all())

SCORING_PROMPT = """You are scoring how well a nonprofit fits a funding opportunity.
Nonprofit mission: {mission}
Opportunity title: {title}
Opportunity description: {description}
Opportunity eligibility criteria: {eligibility}

Return ONLY valid JSON: {{"fit_score": <0-100 int>, "rationale": "<one sentence>",
"eligibility_flags": {{"geography_match": <bool>, "org_type_match": <bool>}}}}
"""

async def score_and_upsert_matches(
    session: AsyncSession,
    ngo_profile: NgoMatchingProfile,
    candidates: list[Opportunity],
    llm_provider: LLMProvider,
) -> int:
    count = 0
    for opp in candidates:
        try:
            raw = await llm_provider.complete(SCORING_PROMPT.format(
                mission=ngo_profile.mission_statement,
                title=opp.title,
                description=opp.description or "",
                eligibility=opp.eligibility_criteria or "",
            ))
            parsed = json.loads(raw)
        except Exception as exc:
            logger.warning("scoring failed for opportunity %s, skipping: %s", opp.id, exc)
            continue

        existing_row = await session.execute(
            select(Match).where(Match.ngo_id == ngo_profile.ngo_id, Match.opportunity_id == opp.id)
        )
        existing = existing_row.scalar_one_or_none()

        if existing is None:
            session.add(Match(
                ngo_id=ngo_profile.ngo_id,
                opportunity_id=opp.id,
                fit_score=parsed["fit_score"],
                rationale=parsed["rationale"],
                eligibility_flags=parsed.get("eligibility_flags", {}),
            ))
            count += 1
        else:
            existing.fit_score = parsed["fit_score"]
            existing.rationale = parsed["rationale"]
            existing.eligibility_flags = parsed.get("eligibility_flags", {})

    return count
