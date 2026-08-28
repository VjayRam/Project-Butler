# backend/tests/test_scheduler_active_clusters.py
"""Real-DB integration test for `_fetch_active_clusters`'s filtering SQL.

The existing tests in test_scheduler.py fully mock `_fetch_active_clusters`
out, so they only prove the job calls *some* function by that name -- they
say nothing about whether the EXISTS-correlated-subquery it actually runs
filters `ngo_clusters` down to clusters with a current NGO assigned via
`cluster_id`. A subtle SQLAlchemy mistake (e.g. an uncorrelated subquery that
always evaluates true) would pass every mocked test while silently defeating
the whole point of the fix. This test runs the real query against a real
Postgres test database, gated the same way test_db_schema.py gates its own
DB-integration test.
"""
import os
import uuid
import pytest
import asyncpg

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="requires TEST_DATABASE_URL (Supabase test project)"
)


@pytest.mark.asyncio
async def test_fetch_active_clusters_excludes_orphaned_clusters():
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
    from app.scheduler import _fetch_active_clusters

    # asyncpg driver URL for direct raw-SQL setup, and a separate
    # SQLAlchemy async engine (postgresql+asyncpg) for exercising the real
    # ORM code path under test -- mirrors how app/db.py builds its engine.
    raw_url = os.environ["TEST_DATABASE_URL"]
    conn = await asyncpg.connect(raw_url)
    try:
        sql = open("db/migrations/0001_init.sql").read()
        sql += open("db/migrations/0002_add_ngo_website.sql").read()
        sql += open("db/migrations/0003_hash_ngo_ein.sql").read()
        sql += open("db/migrations/0004_add_opportunity_funder_type.sql").read()
        sql += open("db/migrations/0005_add_auth_and_google_connection.sql").read()
        await conn.execute(sql)

        linked_cluster_id = uuid.uuid4()
        orphaned_cluster_id = uuid.uuid4()
        ngo_id = uuid.uuid4()

        await conn.execute(
            "INSERT INTO ngo_clusters (id, cause_area, geography_bucket) VALUES ($1, $2, $3)",
            linked_cluster_id, "environment", "US-CA",
        )
        await conn.execute(
            "INSERT INTO ngo_clusters (id, cause_area, geography_bucket) VALUES ($1, $2, $3)",
            orphaned_cluster_id, "education", "US-TX",
        )
        await conn.execute(
            """
            INSERT INTO ngo_matching_profile
                (ngo_id, mission_statement, cause_area, geography_bucket, org_type,
                 budget_range, org_size_bucket, cluster_id)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            """,
            ngo_id, "We help.", "environment", "US-CA", "501c3",
            "100k-500k", "1-10", linked_cluster_id,
        )

        engine = create_async_engine(
            raw_url.replace("postgresql://", "postgresql+asyncpg://", 1)
            if raw_url.startswith("postgresql://")
            else raw_url
        )
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with session_factory() as session:
                clusters = await _fetch_active_clusters(session)
        finally:
            await engine.dispose()

        returned_ids = {c.id for c in clusters}
        assert linked_cluster_id in returned_ids
        assert orphaned_cluster_id not in returned_ids
    finally:
        await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        await conn.close()
