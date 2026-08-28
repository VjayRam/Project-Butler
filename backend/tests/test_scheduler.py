# backend/tests/test_scheduler.py
import pytest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch, MagicMock
from app.scheduler import run_daily_structured_sync, run_cluster_research_job, run_matching_job


class _SessionFactory:
    """Hands out a fresh AsyncMock session per `async with get_session()`.

    This is what lets the tests below assert C3's per-unit session scoping: a
    job that reused one session would only ever open one.
    """

    def __init__(self):
        self.sessions: list[AsyncMock] = []

    def __call__(self):
        session = AsyncMock()
        self.sessions.append(session)

        @asynccontextmanager
        async def cm():
            yield session

        return cm()


@pytest.mark.asyncio
async def test_run_daily_structured_sync_isolates_source_failure(monkeypatch):
    factory = _SessionFactory()
    with patch("app.scheduler.get_session", factory):
        monkeypatch.setattr("app.scheduler.sync_grants_gov", AsyncMock(side_effect=Exception("boom")))
        monkeypatch.setattr("app.scheduler.sync_sam_gov", AsyncMock(return_value=3))

        summary = await run_daily_structured_sync()

    assert summary["errors"] == 1
    assert summary["processed"] == 3
    # C3: one session per source, and the failed source's session is never committed.
    assert len(factory.sessions) == 2
    factory.sessions[0].commit.assert_not_awaited()
    factory.sessions[1].commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_cluster_research_job_isolates_per_cluster_failure(monkeypatch):
    clusters = [MagicMock(id="c1"), MagicMock(id="c2")]
    factory = _SessionFactory()
    with patch("app.scheduler.get_session", factory), \
         patch("app.scheduler._fetch_active_clusters", AsyncMock(return_value=clusters)):
        monkeypatch.setattr(
            "app.scheduler.run_cluster_research",
            AsyncMock(side_effect=[Exception("network down"), 5]),
        )

        summary = await run_cluster_research_job()

    assert summary["errors"] == 1
    assert summary["processed"] == 5
    # C3: one session to list clusters + one per cluster.
    assert len(factory.sessions) == 3
    assert factory.sessions[1] is not factory.sessions[2]
    factory.sessions[1].commit.assert_not_awaited()
    factory.sessions[2].commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_matching_job_isolates_per_ngo_failure(monkeypatch):
    profiles = [MagicMock(ngo_id="n1"), MagicMock(ngo_id="n2")]
    factory = _SessionFactory()
    with patch("app.scheduler.get_session", factory), \
         patch("app.scheduler._fetch_all_ngo_profiles", AsyncMock(return_value=profiles)):
        monkeypatch.setattr(
            "app.scheduler.top_candidates",
            AsyncMock(side_effect=[Exception("db exploded"), ["opp"]]),
        )
        monkeypatch.setattr("app.scheduler.score_and_upsert_matches", AsyncMock(return_value=4))

        summary = await run_matching_job()

    assert summary["errors"] == 1
    assert summary["processed"] == 4
    assert len(factory.sessions) == 3
    factory.sessions[1].commit.assert_not_awaited()
    factory.sessions[2].commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_failing_unit_session_is_never_reused_by_later_units(monkeypatch):
    """C3 regression guard: a unit that fails at the DB level must not poison the
    session the next unit uses (which is what caused cascading
    PendingRollbackError when one session was shared across the whole job)."""
    clusters = [MagicMock(id="c1"), MagicMock(id="c2")]
    factory = _SessionFactory()
    used_sessions = []

    async def research(session, cluster, *a, **kw):
        used_sessions.append(session)
        if cluster.id == "c1":
            raise Exception("flush violated a constraint")
        return 1

    with patch("app.scheduler.get_session", factory), \
         patch("app.scheduler._fetch_active_clusters", AsyncMock(return_value=clusters)):
        monkeypatch.setattr("app.scheduler.run_cluster_research", research)
        summary = await run_cluster_research_job()

    assert summary == {"processed": 1, "errors": 1}
    assert used_sessions[0] is not used_sessions[1]
