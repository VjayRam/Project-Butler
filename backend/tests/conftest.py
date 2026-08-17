# backend/tests/conftest.py
import pytest
from app.config import get_settings

@pytest.fixture(autouse=True)
def _default_settings_env(monkeypatch):
    """Ensure every test has the required Settings fields available, so tests
    that call the real get_settings()/get_llm_provider()/get_search_provider()
    (e.g. via app.scheduler job functions) are order-independent rather than
    relying on settings-cache state left behind by an earlier-alphabetical
    test module."""
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    monkeypatch.setenv("ENCRYPTION_KEY", "a" * 32)
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("SEARCH_PROVIDER", "tavily")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
