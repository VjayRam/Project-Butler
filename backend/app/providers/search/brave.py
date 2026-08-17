# backend/app/providers/search/brave.py
import httpx
from app.providers.search.base import SearchResult

class BraveProvider:
    def __init__(self, api_key: str):
        self.api_key = api_key

    async def search(self, query: str, *, freshness_days: int | None = None) -> list[SearchResult]:
        params = {"q": query, "count": 10}
        if freshness_days:
            params["freshness"] = f"pd{freshness_days}"
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                "https://api.search.brave.com/res/v1/web/search",
                headers={"X-Subscription-Token": self.api_key},
                params=params,
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
        return [
            SearchResult(url=r["url"], title=r.get("title", ""), snippet=r.get("description", ""))
            for r in data.get("web", {}).get("results", [])
        ]
