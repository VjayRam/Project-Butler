# backend/tests/test_dedup.py
import pytest
from unittest.mock import AsyncMock, MagicMock
from app.services.dedup import hash_content, normalize_url, should_skip_url


def test_normalize_url_canonicalises_host_slash_tracking_and_fragment():
    assert normalize_url("HTTPS://Example.COM/Grants/") == "https://example.com/Grants"
    assert normalize_url("https://example.com:443/grants") == "https://example.com/grants"
    assert normalize_url("https://example.com/g#apply") == "https://example.com/g"
    assert (
        normalize_url("https://example.com/g?utm_source=x&id=7&fbclid=abc")
        == "https://example.com/g?id=7"
    )


def test_normalize_url_is_idempotent_and_collapses_variants():
    variants = [
        "https://example.com/grant/",
        "https://Example.com/grant?utm_campaign=spring",
        "https://example.com/grant#deadline",
    ]
    normalized = {normalize_url(v) for v in variants}
    assert normalized == {"https://example.com/grant"}
    assert normalize_url(normalize_url(variants[0])) == normalize_url(variants[0])


@pytest.mark.asyncio
async def test_should_skip_url_writes_normalized_url():
    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    await should_skip_url(session, "https://Example.com/grant/?utm_source=news", "content")
    added = session.add.call_args[0][0]
    assert added.url == "https://example.com/grant"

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
