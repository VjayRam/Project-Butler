# backend/tests/test_integration_full_run.py
import json
import pytest
import httpx
import respx
from unittest.mock import AsyncMock, MagicMock
from app.services.research_agent import run_cluster_research
from app.models.opportunity import Opportunity
from app.services.matching import top_candidates, score_and_upsert_matches
from app.services.opportunity_upsert import build_embedding
from app.providers.search.base import SearchResult

@pytest.mark.asyncio
@respx.mock
async def test_full_run_cluster_search_to_match(monkeypatch):
    cluster = MagicMock(id="cluster-1", cause_area="environment", geography_bucket="US-CA")
    ngo_profile = MagicMock(
        ngo_id="ngo-1",
        mission_statement="We provide clean water access.",
        profile_embedding=[0.1] * 384,
    )

    search_provider = AsyncMock()
    search_provider.search.return_value = [
        SearchResult(url="https://example.com/grant", title="Water Grant", snippet="Apply now")
    ]

    llm_provider = AsyncMock()
    llm_provider.complete.side_effect = [
        json.dumps({
            "title": "Water Grant", "funder_name": "Example Fund", "deadline": "2026-12-01",
            "description": "Clean water funding", "eligibility_criteria": "US nonprofits",
            "funding_amount": "$10,000", "cause_tags": ["environment"], "geography_scope": "US-CA",
        }),
        json.dumps({"fit_score": 88, "rationale": "Strong fit", "eligibility_flags": {"geography_match": True}}),
    ]

    respx.get("https://example.com/grant").mock(
        return_value=httpx.Response(200, text="Clean water funding available")
    )

    monkeypatch.setattr("app.services.research_agent.is_cluster_on_cooldown", AsyncMock(return_value=False))
    monkeypatch.setattr("app.services.research_agent.mark_cluster_run", AsyncMock())
    monkeypatch.setattr("app.services.dedup.should_skip_url", AsyncMock(return_value=False))

    upserted: list[dict] = []

    async def fake_upsert(session, url, fields):
        upserted.append({"source_url": url, **fields})
        return "opp-1", len(upserted) == 1

    monkeypatch.setattr("app.services.research_agent.upsert_opportunity", fake_upsert)

    session = AsyncMock()
    empty_result = MagicMock()
    empty_result.scalar_one_or_none.return_value = None
    session.execute.return_value = empty_result

    async with httpx.AsyncClient() as client:
        research_count = await run_cluster_research(session, cluster, search_provider, llm_provider, client)
    assert research_count == 1

    # The opportunity the research agent upserted, as it would be read back for scoring.
    fields = upserted[0]
    embedding = build_embedding(fields["title"], fields["description"])
    assert len(embedding) == 384
    created_opportunity = Opportunity(
        id="opp-1",
        source_url=fields["source_url"],
        source_type=fields["source_type"],
        title=fields["title"],
        description=fields["description"],
        eligibility_criteria=fields["eligibility_criteria"],
        description_embedding=embedding,
    )

    match_count = await score_and_upsert_matches(session, ngo_profile, [created_opportunity], llm_provider)
    assert match_count == 1

    match_added = session.add.call_args_list[-1][0][0]
    assert match_added.fit_score == 88
    assert match_added.ngo_id == "ngo-1"
