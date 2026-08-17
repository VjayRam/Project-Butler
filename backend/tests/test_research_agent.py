# backend/tests/test_research_agent.py
import pytest
from datetime import datetime, timedelta, timezone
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
