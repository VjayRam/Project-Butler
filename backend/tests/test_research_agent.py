# backend/tests/test_research_agent.py
import pytest
from datetime import datetime, date, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from app.services.research_agent import build_queries, is_cluster_on_cooldown, mark_cluster_run

def test_build_queries_includes_cause_and_geography():
    queries = build_queries("environment", "US-CA")
    assert any("environment" in q.lower() for q in queries)
    assert any("US-CA" in q or "california" in q.lower() for q in queries)
    assert len(queries) >= 2

@pytest.mark.asyncio
async def test_is_cluster_on_cooldown_true_when_recently_run():
    session = AsyncMock()
    result = MagicMock()
    recent = datetime.now(timezone.utc) - timedelta(hours=12)
    result.scalar_one_or_none.return_value = recent
    session.execute.return_value = result

    on_cooldown = await is_cluster_on_cooldown(session, "cluster-1", cooldown_days=2)
    assert on_cooldown is True

@pytest.mark.asyncio
async def test_is_cluster_on_cooldown_false_when_never_run():
    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    on_cooldown = await is_cluster_on_cooldown(session, "cluster-1", cooldown_days=2)
    assert on_cooldown is False

import httpx
import respx
from unittest.mock import AsyncMock, MagicMock, patch
from app.services.research_agent import run_cluster_research
from app.providers.search.base import SearchResult

@pytest.mark.asyncio
@respx.mock
async def test_run_cluster_research_upserts_new_opportunity(monkeypatch):
    cluster = MagicMock(id="cluster-1", cause_area="environment", geography_bucket="US-CA")

    search_provider = AsyncMock()
    search_provider.search.return_value = [
        SearchResult(url="https://example.com/grant", title="Water Grant", snippet="Apply for clean water funding")
    ]

    llm_provider = AsyncMock()
    llm_provider.complete.return_value = (
        '{"title": "Water Grant", "funder_name": "Example Fund", "deadline": "2026-12-01", '
        '"description": "Apply for clean water funding", "eligibility_criteria": "US nonprofits", '
        '"funding_amount": "$10,000", "cause_tags": ["environment"], "geography_scope": "US-CA"}'
    )

    respx.get("https://example.com/grant").mock(
        return_value=httpx.Response(200, text="<html>Apply for clean water funding</html>")
    )

    monkeypatch.setattr(
        "app.services.research_agent.is_cluster_on_cooldown", AsyncMock(return_value=False)
    )
    monkeypatch.setattr("app.services.research_agent.mark_cluster_run", AsyncMock())
    monkeypatch.setattr(
        "app.services.dedup.should_skip_url", AsyncMock(return_value=False)
    )

    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    async with httpx.AsyncClient() as client:
        count = await run_cluster_research(session, cluster, search_provider, llm_provider, client)

    assert count == 1
    session.add.assert_called_once()
    added = session.add.call_args[0][0]
    assert added.source_url == "https://example.com/grant"
    assert added.source_type == "ai_research"
    assert added.deadline == date(2026, 12, 1)
