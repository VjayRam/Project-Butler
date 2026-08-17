import pytest
import respx
import httpx
from app.providers.llm.openrouter import OpenRouterProvider
from app.providers.llm.groq import GroqProvider
from app.providers.llm.nim import NimProvider
from app.providers.llm.factory import get_llm_provider

@pytest.mark.asyncio
@respx.mock
async def test_openrouter_complete_returns_text():
    respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]})
    )
    provider = OpenRouterProvider(api_key="k", model="meta-llama/llama-3.1-8b-instruct:free")
    result = await provider.complete("say hi")
    assert result == "hello"

@pytest.mark.asyncio
@respx.mock
async def test_groq_complete_returns_text():
    respx.post("https://api.groq.com/openai/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={"choices": [{"message": {"content": "hi there"}}]})
    )
    provider = GroqProvider(api_key="k", model="llama-3.1-8b-instant")
    result = await provider.complete("say hi")
    assert result == "hi there"

@pytest.mark.asyncio
@respx.mock
async def test_nim_complete_returns_text():
    respx.post("https://integrate.api.nvidia.com/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={"choices": [{"message": {"content": "yo"}}]})
    )
    provider = NimProvider(api_key="k", model="meta/llama-3.1-8b-instruct")
    result = await provider.complete("say hi")
    assert result == "yo"

def test_factory_selects_provider_from_settings(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    monkeypatch.setenv("ENCRYPTION_KEY", "a" * 32)
    from app.config import get_settings
    get_settings.cache_clear()
    provider = get_llm_provider()
    assert isinstance(provider, GroqProvider)
