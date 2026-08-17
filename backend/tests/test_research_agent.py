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
from app.services import research_agent
from app.services.research_agent import run_cluster_research
from app.providers.search.base import SearchResult

EXTRACTED = (
    '{"title": "Water Grant", "funder_name": "Example Fund", "deadline": "2026-12-01", '
    '"description": "Apply for clean water funding", "eligibility_criteria": "US nonprofits", '
    '"funding_amount": "$10,000", "cause_tags": ["environment"], "geography_scope": "US-CA"}'
)


def _providers(search_side_effect=None):
    search_provider = AsyncMock()
    if search_side_effect is not None:
        search_provider.search.side_effect = search_side_effect
    else:
        search_provider.search.return_value = [
            SearchResult(url="https://example.com/grant", title="Water Grant",
                         snippet="Apply for clean water funding")
        ]
    llm_provider = AsyncMock()
    llm_provider.complete.return_value = EXTRACTED
    return search_provider, llm_provider


@pytest.mark.asyncio
@respx.mock
async def test_run_cluster_research_upserts_new_opportunity(monkeypatch):
    cluster = MagicMock(id="cluster-1", cause_area="environment", geography_bucket="US-CA")
    search_provider, llm_provider = _providers()

    respx.get("https://example.com/grant").mock(
        return_value=httpx.Response(200, text="<html>Apply for clean water funding</html>")
    )

    monkeypatch.setattr(
        "app.services.research_agent.is_cluster_on_cooldown", AsyncMock(return_value=False)
    )
    mark_run = AsyncMock()
    monkeypatch.setattr("app.services.research_agent.mark_cluster_run", mark_run)
    monkeypatch.setattr("app.services.dedup.should_skip_url", AsyncMock(return_value=False))

    upsert = AsyncMock(side_effect=[("opp-1", True), ("opp-1", False), ("opp-1", False)])
    monkeypatch.setattr(research_agent, "upsert_opportunity", upsert)

    session = AsyncMock()
    async with httpx.AsyncClient() as client:
        count = await run_cluster_research(session, cluster, search_provider, llm_provider, client)

    assert count == 1
    _, url, fields = upsert.await_args_list[0][0]
    assert url == "https://example.com/grant"
    assert fields["source_type"] == "ai_research"
    assert fields["deadline"] == date(2026, 12, 1)
    mark_run.assert_awaited_once()


@pytest.mark.asyncio
@respx.mock
async def test_run_cluster_research_writes_description_embedding(monkeypatch):
    """C1: the real upsert path must populate description_embedding."""
    from sqlalchemy.dialects import postgresql

    cluster = MagicMock(id="cluster-1", cause_area="environment", geography_bucket="US-CA")
    search_provider, llm_provider = _providers()

    respx.get("https://example.com/grant").mock(
        return_value=httpx.Response(200, text="<html>Apply for clean water funding</html>")
    )
    monkeypatch.setattr(
        "app.services.research_agent.is_cluster_on_cooldown", AsyncMock(return_value=False)
    )
    monkeypatch.setattr("app.services.research_agent.mark_cluster_run", AsyncMock())
    monkeypatch.setattr("app.services.dedup.should_skip_url", AsyncMock(return_value=False))

    captured = {}

    async def fake_execute(stmt, *a, **kw):
        captured["params"] = stmt.compile(dialect=postgresql.dialect()).params
        raise AssertionError("stop-after-capture")

    session = AsyncMock()
    session.execute = fake_execute

    async with httpx.AsyncClient() as client:
        with pytest.raises(AssertionError):
            await run_cluster_research(session, cluster, search_provider, llm_provider, client)

    embedding = captured["params"]["description_embedding"]
    assert len(embedding) == 384
    assert any(v != 0.0 for v in embedding)


@pytest.mark.asyncio
async def test_run_cluster_research_does_not_cooldown_when_every_query_fails(monkeypatch):
    """I13: a total search-provider outage must not block the cluster for 2 days."""
    cluster = MagicMock(id="cluster-1", cause_area="environment", geography_bucket="US-CA")
    search_provider, llm_provider = _providers(search_side_effect=Exception("provider down"))

    monkeypatch.setattr(
        "app.services.research_agent.is_cluster_on_cooldown", AsyncMock(return_value=False)
    )
    mark_run = AsyncMock()
    monkeypatch.setattr("app.services.research_agent.mark_cluster_run", mark_run)

    session = AsyncMock()
    async with httpx.AsyncClient() as client:
        count = await run_cluster_research(session, cluster, search_provider, llm_provider, client)

    assert count == 0
    mark_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_cluster_research_marks_run_when_query_succeeds_with_no_new_opportunities(monkeypatch):
    """I13: 'ran successfully' is distinct from 'found something'."""
    cluster = MagicMock(id="cluster-1", cause_area="environment", geography_bucket="US-CA")
    search_provider = AsyncMock()
    search_provider.search.return_value = []
    llm_provider = AsyncMock()

    monkeypatch.setattr(
        "app.services.research_agent.is_cluster_on_cooldown", AsyncMock(return_value=False)
    )
    mark_run = AsyncMock()
    monkeypatch.setattr("app.services.research_agent.mark_cluster_run", mark_run)

    session = AsyncMock()
    async with httpx.AsyncClient() as client:
        count = await run_cluster_research(session, cluster, search_provider, llm_provider, client)

    assert count == 0
    mark_run.assert_awaited_once()
