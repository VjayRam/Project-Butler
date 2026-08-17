# backend/app/providers/llm/factory.py
from app.config import get_settings
from app.providers.llm.base import LLMProvider
from app.providers.llm.openrouter import OpenRouterProvider
from app.providers.llm.groq import GroqProvider
from app.providers.llm.nim import NimProvider

def get_llm_provider() -> LLMProvider:
    settings = get_settings()
    if settings.llm_provider == "openrouter":
        return OpenRouterProvider(api_key=settings.openrouter_api_key or "")
    if settings.llm_provider == "groq":
        return GroqProvider(api_key=settings.groq_api_key or "")
    if settings.llm_provider == "nim":
        return NimProvider(api_key=settings.nim_api_key or "")
    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider}")
