import pytest
import respx
import httpx
from app.providers.search.tavily import TavilyProvider
from app.providers.search.brave import BraveProvider
from app.providers.search.factory import get_search_provider

@pytest.mark.asyncio
@respx.mock
async def test_tavily_search_returns_results():
    respx.post("https://api.tavily.com/search").mock(
        return_value=httpx.Response(200, json={
            "results": [{"url": "https://example.com/grant", "title": "Grant", "content": "Apply now"}]
        })
    )
    provider = TavilyProvider(api_key="k")
    results = await provider.search("environment grants California")
    assert results[0].url == "https://example.com/grant"

@pytest.mark.asyncio
@respx.mock
async def test_brave_search_returns_results():
    respx.get("https://api.search.brave.com/res/v1/web/search").mock(
        return_value=httpx.Response(200, json={
            "web": {"results": [{"url": "https://example.org/fund", "title": "Fund", "description": "Open now"}]}
        })
    )
    provider = BraveProvider(api_key="k")
    results = await provider.search("education grants New York")
    assert results[0].url == "https://example.org/fund"

def test_factory_selects_provider_from_settings(monkeypatch):
    monkeypatch.setenv("SEARCH_PROVIDER", "brave")
    monkeypatch.setenv("BRAVE_API_KEY", "k")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    monkeypatch.setenv("ENCRYPTION_KEY", "a" * 32)
    from app.config import get_settings
    get_settings.cache_clear()
    provider = get_search_provider()
    assert isinstance(provider, BraveProvider)
