# backend/tests/test_clustering.py
import pytest
from unittest.mock import AsyncMock, MagicMock
from app.services.clustering import assign_cluster

@pytest.mark.asyncio
async def test_assign_cluster_reuses_existing_cluster():
    session = AsyncMock()
    existing_cluster_id = "existing-id"
    result = MagicMock()
    result.scalar_one_or_none.return_value = existing_cluster_id
    session.execute.return_value = result

    cluster_id = await assign_cluster(session, "environment", "US-CA")

    assert cluster_id == existing_cluster_id
    session.add.assert_not_called()

@pytest.mark.asyncio
async def test_assign_cluster_creates_new_cluster_when_none_exists():
    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    cluster_id = await assign_cluster(session, "education", "US-NY")

    session.add.assert_called_once()
    added = session.add.call_args[0][0]
    assert added.cause_area == "education"
    assert added.geography_bucket == "US-NY"
