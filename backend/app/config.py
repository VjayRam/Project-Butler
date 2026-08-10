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
    encryption_key: str

@lru_cache
def get_settings() -> Settings:
    return Settings()
