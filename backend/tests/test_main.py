# backend/tests/test_main.py
import pytest
from fastapi.middleware.cors import CORSMiddleware
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.config import Settings


def test_cors_middleware_is_installed():
    """C2: without this the SPA on :5173 cannot call the API at all."""
    installed = [m for m in app.user_middleware if m.cls is CORSMiddleware]
    assert installed, "CORSMiddleware is not installed on the app"


def test_cors_origins_are_env_driven(monkeypatch):
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://a.example.com, https://b.example.com")
    settings = Settings()
    assert settings.cors_allowed_origins_list == ["https://a.example.com", "https://b.example.com"]


def test_cors_default_allows_the_vite_dev_server(monkeypatch):
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    assert "http://localhost:5173" in Settings().cors_allowed_origins_list


@pytest.mark.asyncio
async def test_preflight_returns_allow_origin_header():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.options(
            "/ngos",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
            },
        )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"
