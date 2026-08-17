# backend/app/services/research_agent.py
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.opportunity import ClusterQueryState

def build_queries(cause_area: str, geography_bucket: str) -> list[str]:
    return [
        f"{cause_area} grants {geography_bucket} 2026",
        f"corporate sponsorship {cause_area} nonprofits {geography_bucket}",
        f"foundation funding {cause_area} {geography_bucket} apply",
    ]

async def is_cluster_on_cooldown(session: AsyncSession, cluster_id, cooldown_days: int = 2) -> bool:
    result = await session.execute(
        select(ClusterQueryState.last_run_at).where(ClusterQueryState.cluster_id == cluster_id)
    )
    last_run_at = result.scalar_one_or_none()
    if last_run_at is None:
        return False
    return datetime.now(timezone.utc) - last_run_at < timedelta(days=cooldown_days)

async def mark_cluster_run(session: AsyncSession, cluster_id) -> None:
    result = await session.execute(
        select(ClusterQueryState).where(ClusterQueryState.cluster_id == cluster_id)
    )
    state = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if state is None:
        session.add(ClusterQueryState(cluster_id=cluster_id, last_run_at=now))
    else:
        state.last_run_at = now
