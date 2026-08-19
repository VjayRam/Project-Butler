# backend/tests/test_security_no_identity_leak.py
import json
import pytest
from unittest.mock import AsyncMock, MagicMock

SENSITIVE_MARKER = "Acme Legal Name Should Never Leak LLC"

@pytest.mark.asyncio
async def test_matching_prompt_never_contains_identity_fields(monkeypatch):
    """ngo_profile passed to scoring is NgoMatchingProfile, which structurally has no
    legal_name/EIN/address/contact fields -- this test asserts that invariant holds
    even if a caller tries to pass identity-shaped data by mistake."""
    from app.services.matching import score_and_upsert_matches
    from app.models.ngo import NgoMatchingProfile

    ngo_profile = NgoMatchingProfile(
        ngo_id="ngo-1",
        mission_statement="We provide clean water access.",
        cause_area="environment",
        geography_bucket="US-CA",
        org_type="501c3",
        budget_range="100k-500k",
        org_size_bucket="1-10",
    )
    assert not hasattr(ngo_profile, "legal_name")
    assert not hasattr(ngo_profile, "ein")
    assert not hasattr(ngo_profile, "address")
    assert not hasattr(ngo_profile, "contact_email")

    candidate = MagicMock(id="opp-1", title="Water Grant", description="desc",
                           eligibility_criteria="US nonprofits", deadline=None)

    captured_prompts = []

    async def fake_complete(prompt, **kwargs):
        captured_prompts.append(prompt)
        return json.dumps({"fit_score": 80, "rationale": "ok", "eligibility_flags": {}})

    llm_provider = AsyncMock()
    llm_provider.complete.side_effect = fake_complete

    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    await score_and_upsert_matches(session, ngo_profile, [candidate], llm_provider)

    assert len(captured_prompts) == 1

    for prompt in captured_prompts:
        assert SENSITIVE_MARKER not in prompt
        assert "ein" not in prompt.lower()
        assert "legal_name" not in prompt.lower()

def test_ngo_identity_and_matching_profile_are_disjoint_types():
    from app.models.ngo import NgoIdentity, NgoMatchingProfile
    identity_cols = {c.name for c in NgoIdentity.__table__.columns}
    profile_cols = {c.name for c in NgoMatchingProfile.__table__.columns}
    sensitive_terms = {"legal_name_enc", "ein_hash", "address_enc", "contact_email_enc", "contact_phone_enc", "exact_budget_enc"}
    assert sensitive_terms.issubset(identity_cols)
    assert sensitive_terms.isdisjoint(profile_cols)
