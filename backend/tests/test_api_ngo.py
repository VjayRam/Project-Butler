# backend/tests/test_api_ngo.py
import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app

@pytest.mark.asyncio
async def test_onboarding_creates_ngo_and_returns_id(monkeypatch):
    async def fake_create(payload):
        import uuid
        return uuid.uuid4()

    from app.api import ngo as ngo_module
    monkeypatch.setattr(ngo_module, "create_ngo", fake_create)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/ngos", json={
            "legal_name": "Acme Foundation",
            "mission_statement": "We provide clean water access.",
            "cause_area": "environment",
            "geography_bucket": "US-CA",
            "org_type": "501c3",
            "budget_range": "100k-500k",
            "org_size_bucket": "1-10",
        })
    assert resp.status_code == 201
    assert "ngo_id" in resp.json()
