# backend/app/services/clustering.py
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.ngo import NgoCluster

async def assign_cluster(session: AsyncSession, cause_area: str, geography_bucket: str) -> uuid.UUID:
    result = await session.execute(
        select(NgoCluster.id).where(
            NgoCluster.cause_area == cause_area,
            NgoCluster.geography_bucket == geography_bucket,
        )
    )
    existing = result.scalar_one_or_none()
    if existing is not None:
        return existing

    cluster = NgoCluster(cause_area=cause_area, geography_bucket=geography_bucket)
    session.add(cluster)
    await session.flush()
    return cluster.id
