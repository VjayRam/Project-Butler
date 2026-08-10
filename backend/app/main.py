from fastapi import FastAPI

app = FastAPI(title="Discovery Engine")

@app.get("/health")
def health():
    return {"status": "ok"}
