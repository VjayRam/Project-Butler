from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    llm_provider: str = "openrouter"
    search_provider: str = "tavily"
    openrouter_api_key: str | None = None
    groq_api_key: str | None = None
    nim_api_key: str | None = None
    tavily_api_key: str | None = None
    brave_api_key: str | None = None
    sam_gov_api_key: str | None = None
    encryption_key: str
    supabase_jwt_secret: str
    # Comma-separated list of browser origins allowed to call this API.
    cors_allowed_origins: str = "http://localhost:5173"

    @property
    def cors_allowed_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]

@lru_cache
def get_settings() -> Settings:
    return Settings()
