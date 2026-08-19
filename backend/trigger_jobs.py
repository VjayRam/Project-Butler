"""Manually run the discovery engine's three scheduled jobs once, instead of
waiting for the daily cron (2am/3am/4am). Run from the backend/ directory:

    uv run python trigger_jobs.py

Requires backend/.env to have a real DATABASE_URL, ENCRYPTION_KEY, and at
least one LLM/search provider key configured (see .env.example).
"""
import asyncio

from app.scheduler import run_daily_structured_sync, run_cluster_research_job, run_matching_job


async def main():
    print("Structured feed sync (Grants.gov, SAM.gov)...")
    print("  ", await run_daily_structured_sync())

    print("AI cluster research...")
    print("  ", await run_cluster_research_job())

    print("Matching...")
    print("  ", await run_matching_job())


if __name__ == "__main__":
    asyncio.run(main())
