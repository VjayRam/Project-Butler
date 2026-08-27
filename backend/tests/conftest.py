# backend/tests/conftest.py
import os
import pytest

# Set at import time, before any test module imports `app.main`: the app now
# reads settings at import (CORS origins), so collection needs valid config.
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
os.environ.setdefault("ENCRYPTION_KEY", "a" * 32)
os.environ.setdefault("SUPABASE_JWT_SECRET", "test-jwt-secret")

from app.config import get_settings  # noqa: E402

@pytest.fixture(autouse=True)
def _default_settings_env(monkeypatch):
    """Ensure every test has the required Settings fields available, so tests
    that call the real get_settings()/get_llm_provider()/get_search_provider()
    (e.g. via app.scheduler job functions) are order-independent rather than
    relying on settings-cache state left behind by an earlier-alphabetical
    test module."""
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    monkeypatch.setenv("ENCRYPTION_KEY", "a" * 32)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "test-jwt-secret")
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("SEARCH_PROVIDER", "tavily")
    monkeypatch.setenv("SAM_GOV_API_KEY", "test-sam-gov-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
