# backend/app/providers/search/factory.py
from app.config import get_settings
from app.providers.search.base import SearchProvider
from app.providers.search.tavily import TavilyProvider
from app.providers.search.brave import BraveProvider

def get_search_provider() -> SearchProvider:
    settings = get_settings()
    if settings.search_provider == "tavily":
        return TavilyProvider(api_key=settings.tavily_api_key or "")
    if settings.search_provider == "brave":
        return BraveProvider(api_key=settings.brave_api_key or "")
    raise ValueError(f"Unknown SEARCH_PROVIDER: {settings.search_provider}")
