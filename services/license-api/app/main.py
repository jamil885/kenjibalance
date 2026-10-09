from fastapi import FastAPI

from app.api.licenses import router as licenses_router
from app.api.trials import router as trials_router
from app.api.webhooks import router as webhooks_router


app = FastAPI(
    title="Kenji License API",
    version="0.1.0",
    docs_url="/docs",
    redoc_url=None,
)
app.include_router(trials_router)
app.include_router(licenses_router)
app.include_router(webhooks_router)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}
