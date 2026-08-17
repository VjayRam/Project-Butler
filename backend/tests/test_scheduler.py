# backend/tests/test_scheduler.py
import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from app.scheduler import run_daily_structured_sync, run_cluster_research_job, run_matching_job

@pytest.mark.asyncio
async def test_run_daily_structured_sync_isolates_source_failure(monkeypatch):
    with patch("app.scheduler.get_session") as get_session_mock:
        session = AsyncMock()
        get_session_mock.return_value.__aenter__.return_value = session
        get_session_mock.return_value.__aexit__.return_value = None

        monkeypatch.setattr("app.scheduler.sync_grants_gov", AsyncMock(side_effect=Exception("boom")))
        monkeypatch.setattr("app.scheduler.sync_sam_gov", AsyncMock(return_value=3))

        summary = await run_daily_structured_sync()

    assert summary["errors"] == 1
    assert summary["processed"] == 3

@pytest.mark.asyncio
async def test_run_cluster_research_job_isolates_per_cluster_failure(monkeypatch):
    clusters = [MagicMock(id="c1"), MagicMock(id="c2")]
    with patch("app.scheduler.get_session") as get_session_mock, \
         patch("app.scheduler._fetch_all_clusters", AsyncMock(return_value=clusters)):
        session = AsyncMock()
        get_session_mock.return_value.__aenter__.return_value = session
        get_session_mock.return_value.__aexit__.return_value = None

        monkeypatch.setattr(
            "app.scheduler.run_cluster_research",
            AsyncMock(side_effect=[Exception("network down"), 5]),
        )

        summary = await run_cluster_research_job()

    assert summary["errors"] == 1
    assert summary["processed"] == 5
