import os
import pytest
import asyncpg

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="requires TEST_DATABASE_URL (Supabase test project)"
)

@pytest.mark.asyncio
async def test_migration_creates_expected_tables():
    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    try:
        sql = open("db/migrations/0001_init.sql").read()
        sql += open("db/migrations/0002_add_ngo_website.sql").read()
        sql += open("db/migrations/0003_hash_ngo_ein.sql").read()
        sql += open("db/migrations/0004_add_opportunity_funder_type.sql").read()
        sql += open("db/migrations/0005_add_auth_and_google_connection.sql").read()
        await conn.execute(sql)
        rows = await conn.fetch(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
        )
        names = {r["table_name"] for r in rows}
        expected = {
            "ngo_identity", "ngo_matching_profile", "ngo_clusters",
            "opportunities", "matches", "seen_urls", "source_sync_state",
            "cluster_query_state", "ngo_google_connection",
        }
        assert expected.issubset(names)
    finally:
        await conn.close()
