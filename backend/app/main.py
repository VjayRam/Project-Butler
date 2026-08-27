from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.ngo import router as ngo_router
from app.api.matches import router as matches_router
from app.api.google_connection import router as google_connection_router
from app.config import get_settings
from app.scheduler import start_scheduler

@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = start_scheduler()
    yield
    scheduler.shutdown()

app = FastAPI(title="Discovery Engine", lifespan=lifespan)

# The SPA is served from a different origin (Vite dev server on :5173), so the
# browser needs explicit CORS headers. Origins are env-driven via
# CORS_ALLOWED_ORIGINS (comma-separated) for per-deployment configuration.
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ngo_router)
app.include_router(matches_router)
app.include_router(google_connection_router)

@app.get("/health")
def health():
    return {"status": "ok"}
