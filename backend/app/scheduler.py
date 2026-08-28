# backend/app/scheduler.py
import logging
import httpx
from sqlalchemy import select
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from app.db import get_session
from app.models.ngo import NgoCluster, NgoMatchingProfile
from app.services.ingestion_grants_gov import sync_grants_gov
from app.services.ingestion_sam_gov import sync_sam_gov
from app.services.research_agent import run_cluster_research
from app.services.matching import top_candidates, score_and_upsert_matches
from app.providers.llm.factory import get_llm_provider
from app.providers.search.factory import get_search_provider

logger = logging.getLogger(__name__)

async def _fetch_active_clusters(session) -> list[NgoCluster]:
    """Only clusters at least one current NGO is actually assigned to.

    `ngo_clusters` rows are never deleted (clusters are shared, dedup'd by
    cause_area+geography), so a cluster whose only NGO was later removed --
    or that was created and then abandoned -- would otherwise get researched
    forever with no NGO to ever match against. This keeps AI research scoped
    to the cause areas/geographies real, current NGOs actually have.
    """
    result = await session.execute(
        select(NgoCluster).where(
            select(NgoMatchingProfile.ngo_id)
            .where(NgoMatchingProfile.cluster_id == NgoCluster.id)
            .exists()
        )
    )
    return list(result.scalars().all())

async def _fetch_all_ngo_profiles(session) -> list[NgoMatchingProfile]:
    result = await session.execute(select(NgoMatchingProfile))
    return list(result.scalars().all())

# NOTE ON SESSION SCOPING (Global Constraint: per-unit failure isolation).
# Every unit of work below gets its OWN session, committed at the end of that
# unit. Sharing one session across the whole job would break isolation: a
# DB-level failure in one unit leaves the shared session in a rollback-required
# state, so every subsequent unit's `execute` would raise PendingRollbackError,
# and a single terminal commit would also flush the failed unit's partial writes.

async def run_daily_structured_sync() -> dict:
    processed, errors = 0, 0
    for sync_fn in (sync_grants_gov, sync_sam_gov):
        try:
            async with get_session() as session:
                async with httpx.AsyncClient() as client:
                    processed += await sync_fn(session, client)
                await session.commit()
        except Exception:
            logger.exception("structured sync source failed")
            errors += 1
    return {"processed": processed, "errors": errors}

async def run_cluster_research_job() -> dict:
    processed, errors = 0, 0
    search_provider = get_search_provider()
    llm_provider = get_llm_provider()
    async with get_session() as session:
        clusters = await _fetch_active_clusters(session)

    for cluster in clusters:
        try:
            async with get_session() as session:
                async with httpx.AsyncClient() as client:
                    processed += await run_cluster_research(
                        session, cluster, search_provider, llm_provider, client
                    )
                await session.commit()
        except Exception:
            logger.exception("cluster research failed for cluster %s", getattr(cluster, "id", "?"))
            errors += 1
    return {"processed": processed, "errors": errors}

async def run_matching_job() -> dict:
    processed, errors = 0, 0
    llm_provider = get_llm_provider()
    async with get_session() as session:
        profiles = await _fetch_all_ngo_profiles(session)

    for profile in profiles:
        try:
            async with get_session() as session:
                candidates = await top_candidates(session, profile)
                processed += await score_and_upsert_matches(session, profile, candidates, llm_provider)
                await session.commit()
        except Exception:
            logger.exception("matching failed for ngo %s", getattr(profile, "ngo_id", "?"))
            errors += 1
    return {"processed": processed, "errors": errors}

def start_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()
    scheduler.add_job(run_daily_structured_sync, "cron", hour=2, id="structured_sync")
    scheduler.add_job(run_cluster_research_job, "cron", hour=3, id="cluster_research")
    scheduler.add_job(run_matching_job, "cron", hour=4, id="matching")
    scheduler.start()
    return scheduler
