# backend/app/providers/search/tavily.py
import httpx
from app.providers.search.base import SearchResult

class TavilyProvider:
    def __init__(self, api_key: str):
        self.api_key = api_key

    async def search(self, query: str, *, freshness_days: int | None = None) -> list[SearchResult]:
        payload = {"api_key": self.api_key, "query": query, "max_results": 10}
        if freshness_days:
            payload["days"] = freshness_days
        async with httpx.AsyncClient() as client:
            resp = await client.post("https://api.tavily.com/search", json=payload, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        return [
            SearchResult(url=r["url"], title=r.get("title", ""), snippet=r.get("content", ""))
            for r in data.get("results", [])
        ]
