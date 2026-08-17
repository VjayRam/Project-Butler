# backend/tests/test_dedup.py
import pytest
from unittest.mock import AsyncMock, MagicMock
from app.services.dedup import hash_content, should_skip_url

def test_hash_content_is_stable_and_sensitive_to_change():
    a = hash_content("Grant deadline: Dec 1")
    b = hash_content("Grant deadline: Dec 1")
    c = hash_content("Grant deadline: Dec 15")
    assert a == b
    assert a != c

@pytest.mark.asyncio
async def test_should_skip_url_when_content_hash_unchanged():
    session = AsyncMock()
    result = MagicMock()
    existing = MagicMock()
    existing.content_hash = hash_content("same content")
    result.scalar_one_or_none.return_value = existing
    session.execute.return_value = result

    skip = await should_skip_url(session, "https://example.com/grant", "same content")
    assert skip is True

@pytest.mark.asyncio
async def test_should_skip_url_when_content_changed_or_new():
    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    skip = await should_skip_url(session, "https://example.com/new-grant", "new content")
    assert skip is False
    session.add.assert_called_once()
