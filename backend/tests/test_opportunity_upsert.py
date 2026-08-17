# backend/tests/test_opportunity_upsert.py
import pytest
from unittest.mock import AsyncMock, MagicMock
from sqlalchemy.dialects import postgresql
from app.services.opportunity_upsert import upsert_opportunity


def _capture_session(returned_row=("opp-id", True)):
    """Session whose execute() records the statement and returns a row."""
    captured = {}
    session = AsyncMock()

    async def execute(stmt, *a, **kw):
        captured["stmt"] = stmt
        captured["sql"] = str(stmt.compile(dialect=postgresql.dialect()))
        captured["params"] = stmt.compile(dialect=postgresql.dialect()).params
        result = MagicMock()
        result.first.return_value = returned_row
        return result

    session.execute = execute
    return session, captured


@pytest.mark.asyncio
async def test_upsert_emits_atomic_on_conflict_do_update():
    """I5: no check-then-insert - one atomic statement keyed on source_url."""
    session, captured = _capture_session()

    opp_id, created = await upsert_opportunity(session, "https://example.com/g", {
        "source_type": "ai_research",
        "title": "Water Grant",
        "description": "Clean water funding",
    })

    sql = captured["sql"]
    assert "INSERT INTO opportunities" in sql
    assert "ON CONFLICT (source_url) DO UPDATE" in sql
    assert "RETURNING" in sql
    assert "xmax = 0" in sql
    assert opp_id == "opp-id"
    assert created is True


@pytest.mark.asyncio
async def test_upsert_normalizes_source_url():
    """I4: the unique key is always the normalized URL."""
    session, captured = _capture_session()

    await upsert_opportunity(session, "HTTPS://Example.com/Grant/?utm_source=news#apply", {
        "source_type": "ai_research",
        "title": "Water Grant",
    })

    assert captured["params"]["source_url"] == "https://example.com/Grant"


@pytest.mark.asyncio
async def test_upsert_computes_description_embedding_from_title_and_description():
    """C1: nothing else populates description_embedding, so this must."""
    session, captured = _capture_session()

    await upsert_opportunity(session, "https://example.com/g", {
        "source_type": "structured_feed",
        "title": "Water Grant",
        "description": "Clean water funding",
    })

    embedding = captured["params"]["description_embedding"]
    assert len(embedding) == 384
    assert any(v != 0.0 for v in embedding)

    # Different content -> different vector (i.e. it is not a constant).
    session2, captured2 = _capture_session()
    await upsert_opportunity(session2, "https://example.com/other", {
        "source_type": "structured_feed",
        "title": "Youth Literacy Grant",
        "description": "Books for schools",
    })
    assert captured2["params"]["description_embedding"] != embedding


@pytest.mark.asyncio
async def test_upsert_never_overwrites_insert_only_columns():
    session, captured = _capture_session(returned_row=("opp-id", False))

    _, created = await upsert_opportunity(session, "https://example.com/g", {
        "source_type": "structured_feed",
        "title": "Water Grant",
    })

    assert created is False
    set_clause = captured["sql"].split("DO UPDATE SET")[1]
    for column in ("id =", "created_at =", "source_url ="):
        assert column not in set_clause
