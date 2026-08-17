# backend/app/providers/search/base.py
from dataclasses import dataclass
from typing import Protocol

@dataclass
class SearchResult:
    url: str
    title: str
    snippet: str

class SearchProvider(Protocol):
    async def search(self, query: str, *, freshness_days: int | None = None) -> list[SearchResult]: ...
