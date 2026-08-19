# backend/app/services/research_agent.py
import json
import logging
from datetime import datetime, date, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.opportunity import ClusterQueryState
from app.providers.llm.base import LLMProvider
from app.providers.search.base import SearchProvider
from app.services import dedup
from app.services.dedup import normalize_url
from app.services.opportunity_upsert import upsert_opportunity

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT = """You are extracting structured grant/sponsorship opportunity data from a web page.
Return ONLY valid JSON with keys: title, funder_name, funder_type (one of "government", "corporate",
"individual" - classify based on who is offering the funding), deadline (YYYY-MM-DD or null),
description, eligibility_criteria, funding_amount, cause_tags (list of strings), geography_scope.

Page content:
{content}
"""

_VALID_FUNDER_TYPES = {"government", "corporate", "individual"}

def _normalize_funder_type(value) -> str | None:
    if isinstance(value, str) and value.lower() in _VALID_FUNDER_TYPES:
        return value.lower()
    return None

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
    successful_queries = 0
    seen_urls_this_run: set[str] = set()

    for query in queries:
        try:
            results = await _with_retry(search_provider.search, query, freshness_days=7)
        except Exception:
            logger.warning("search failed for query %r, skipping", query)
            continue

        # A query that returned results counts as "ran", even if every result is
        # a duplicate and no opportunity is written.
        successful_queries += 1

        for result in results:
            url = normalize_url(result.url)
            if url in seen_urls_this_run:
                continue
            seen_urls_this_run.add(url)

            try:
                page = await _with_retry(http_client.get, result.url, timeout=15)
                page.raise_for_status()
            except Exception:
                logger.warning("fetch failed for %s, skipping", result.url)
                continue

            content = page.text
            if await dedup.should_skip_url(session, url, content):
                continue

            try:
                raw = await _with_retry(
                    llm_provider.complete, EXTRACTION_PROMPT.format(content=content[:8000])
                )
                extracted = json.loads(raw)
            except Exception:
                logger.warning("extraction failed for %s, skipping", result.url)
                continue

            _, created = await upsert_opportunity(session, url, {
                "source_type": "ai_research",
                "funder_name": extracted.get("funder_name"),
                "funder_type": _normalize_funder_type(extracted.get("funder_type")),
                "title": extracted.get("title") or result.title,
                "description": extracted.get("description"),
                "deadline": _parse_deadline(extracted.get("deadline")),
                "eligibility_criteria": extracted.get("eligibility_criteria"),
                "funding_amount": extracted.get("funding_amount"),
                "cause_tags": extracted.get("cause_tags"),
                "geography_scope": extracted.get("geography_scope"),
            })
            if created:
                count += 1

    # Only start the cooldown if the cluster actually got a research run. If every
    # query failed (e.g. a search-provider outage) we must be free to retry
    # tomorrow rather than block this cluster for the full cooldown window.
    if successful_queries:
        await mark_cluster_run(session, cluster.id)
    else:
        logger.warning(
            "no query succeeded for cluster %s, not starting cooldown",
            getattr(cluster, "id", "?"),
        )

    return count
