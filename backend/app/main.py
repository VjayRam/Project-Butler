from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.api.ngo import router as ngo_router
from app.api.matches import router as matches_router
from app.scheduler import start_scheduler

@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = start_scheduler()
    yield
    scheduler.shutdown()

app = FastAPI(title="Discovery Engine", lifespan=lifespan)
app.include_router(ngo_router)
app.include_router(matches_router)

@app.get("/health")
def health():
    return {"status": "ok"}
