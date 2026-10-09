from fastapi import FastAPI

from app.api.trials import router as trials_router


app = FastAPI(
    title="Kenji License API",
    version="0.1.0",
    docs_url="/docs",
    redoc_url=None,
)
app.include_router(trials_router)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}
