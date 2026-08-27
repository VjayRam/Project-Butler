from app.config import get_settings

def test_settings_load_from_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("SEARCH_PROVIDER", "tavily")
    monkeypatch.setenv("ENCRYPTION_KEY", "a" * 32)
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.database_url == "postgresql+asyncpg://u:p@localhost/db"
    assert settings.llm_provider == "openrouter"
    assert settings.search_provider == "tavily"

def test_settings_requires_supabase_jwt_secret(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    monkeypatch.setenv("ENCRYPTION_KEY", "a" * 32)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "test-jwt-secret")
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.supabase_jwt_secret == "test-jwt-secret"
