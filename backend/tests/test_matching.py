# backend/tests/test_matching.py
import pytest
import json
from unittest.mock import AsyncMock, MagicMock
from app.services.matching import embed_text, score_and_upsert_matches

def test_embed_text_is_deterministic_and_normalized():
    v1 = embed_text("clean water access nonprofit")
    v2 = embed_text("clean water access nonprofit")
    assert v1 == v2
    assert len(v1) == 384
    norm = sum(x * x for x in v1) ** 0.5
    assert abs(norm - 1.0) < 1e-6

@pytest.mark.asyncio
async def test_score_and_upsert_matches_writes_new_match():
    ngo_profile = MagicMock(ngo_id="ngo-1", mission_statement="We provide clean water access.")
    candidate = MagicMock(id="opp-1", title="Water Grant", description="Funding for water projects",
                           eligibility_criteria="US nonprofits", deadline=None)

    llm_provider = AsyncMock()
    llm_provider.complete.return_value = json.dumps({
        "fit_score": 85,
        "rationale": "Strong alignment with clean water mission.",
        "eligibility_flags": {"geography_match": True, "org_type_match": True},
    })

    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    count = await score_and_upsert_matches(session, ngo_profile, [candidate], llm_provider)

    assert count == 1
    session.add.assert_called_once()
    added = session.add.call_args[0][0]
    assert added.fit_score == 85
    assert added.ngo_id == "ngo-1"
    assert added.opportunity_id == "opp-1"
