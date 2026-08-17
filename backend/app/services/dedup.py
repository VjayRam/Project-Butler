# backend/app/services/dedup.py
import hashlib
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.opportunity import SeenUrl, SourceSyncState

def hash_content(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

async def should_skip_url(session: AsyncSession, url: str, content: str) -> bool:
    new_hash = hash_content(content)
    result = await session.execute(select(SeenUrl).where(SeenUrl.url == url))
    existing = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if existing is not None:
        unchanged = existing.content_hash == new_hash
        existing.content_hash = new_hash
        existing.last_checked_at = now
        if not unchanged:
            existing.last_seen_at = now
        return unchanged

    session.add(SeenUrl(url=url, content_hash=new_hash, last_seen_at=now, last_checked_at=now))
    return False

async def get_last_synced_at(session: AsyncSession, source_name: str) -> datetime | None:
    result = await session.execute(
        select(SourceSyncState.last_synced_at).where(SourceSyncState.source_name == source_name)
    )
    return result.scalar_one_or_none()

async def set_last_synced_at(session: AsyncSession, source_name: str, when: datetime) -> None:
    result = await session.execute(
        select(SourceSyncState).where(SourceSyncState.source_name == source_name)
    )
    state = result.scalar_one_or_none()
    if state is None:
        session.add(SourceSyncState(source_name=source_name, last_synced_at=when))
    else:
        state.last_synced_at = when
