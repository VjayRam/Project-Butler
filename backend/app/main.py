from fastapi import FastAPI
from app.api.ngo import router as ngo_router

app = FastAPI(title="Discovery Engine")
app.include_router(ngo_router)

@app.get("/health")
def health():
    return {"status": "ok"}
