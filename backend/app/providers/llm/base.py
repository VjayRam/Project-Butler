# backend/app/providers/llm/base.py
from typing import Protocol

class LLMProvider(Protocol):
    async def complete(self, prompt: str, *, system: str | None = None) -> str: ...
