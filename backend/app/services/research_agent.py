# backend/app/services/research_agent.py
from datetime import datetime, date, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.opportunity import ClusterQueryState, Opportunity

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

import json
import logging
import httpx
from app.providers.search.base import SearchProvider
from app.providers.llm.base import LLMProvider
from app.services import dedup

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT = """You are extracting structured grant/sponsorship opportunity data from a web page.
Return ONLY valid JSON with keys: title, funder_name, deadline (YYYY-MM-DD or null), description,
eligibility_criteria, funding_amount, cause_tags (list of strings), geography_scope.

Page content:
{content}
"""

async def _with_retry(coro_fn, *args, max_attempts: int = 2, **kwargs):
    last_exc = None
    for attempt in range(max_attempts):
        try:
            return await coro_fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - deliberately broad, isolates one failing call
            last_exc = exc
            logger.warning("attempt %d/%d failed: %s", attempt + 1, max_attempts, exc)
    raise last_exc

def _parse_deadline(value) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        logger.warning("could not parse deadline %r, treating as no deadline", value)
        return None

async def run_cluster_research(
    session,
    cluster,
    search_provider: SearchProvider,
    llm_provider: LLMProvider,
    http_client: httpx.AsyncClient,
) -> int:
    if await is_cluster_on_cooldown(session, cluster.id):
        return 0

    queries = build_queries(cluster.cause_area, cluster.geography_bucket)
    count = 0
    seen_urls_this_run: set[str] = set()

    for query in queries:
        try:
            results = await _with_retry(search_provider.search, query, freshness_days=7)
        except Exception:
            logger.warning("search failed for query %r, skipping", query)
            continue

        for result in results:
            if result.url in seen_urls_this_run:
                continue
            seen_urls_this_run.add(result.url)

            try:
                page = await _with_retry(http_client.get, result.url, timeout=15)
                page.raise_for_status()
            except Exception:
                logger.warning("fetch failed for %s, skipping", result.url)
                continue

            content = page.text
            if await dedup.should_skip_url(session, result.url, content):
                continue

            try:
                raw = await _with_retry(
                    llm_provider.complete, EXTRACTION_PROMPT.format(content=content[:8000])
                )
                extracted = json.loads(raw)
            except Exception:
                logger.warning("extraction failed for %s, skipping", result.url)
                continue

            existing_row = await session.execute(
                select(Opportunity).where(Opportunity.source_url == result.url)
            )
            existing = existing_row.scalar_one_or_none()

            deadline = _parse_deadline(extracted.get("deadline"))

            if existing is None:
                session.add(Opportunity(
                    source_url=result.url,
                    source_type="ai_research",
                    funder_name=extracted.get("funder_name"),
                    title=extracted.get("title", result.title),
                    description=extracted.get("description"),
                    deadline=deadline,
                    eligibility_criteria=extracted.get("eligibility_criteria"),
                    funding_amount=extracted.get("funding_amount"),
                    cause_tags=extracted.get("cause_tags"),
                    geography_scope=extracted.get("geography_scope"),
                ))
                count += 1
            else:
                existing.title = extracted.get("title", existing.title)
                existing.description = extracted.get("description", existing.description)
                existing.deadline = deadline

    await mark_cluster_run(session, cluster.id)
    return count
