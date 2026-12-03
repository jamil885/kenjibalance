from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.nitrosend_test import router as nitrosend_test_router
from app.api.paddle_worker import router as paddle_worker_router
from app.api.licenses import router as licenses_router
from app.api.trials import router as trials_router
from app.api.webhooks import router as webhooks_router
from app.db.session import get_db


app = FastAPI(
    title="Kenji License API",
    version="0.1.0",
    docs_url="/docs",
    redoc_url=None,
)
app.include_router(trials_router)
app.include_router(licenses_router)
app.include_router(webhooks_router)
app.include_router(paddle_worker_router)
app.include_router(nitrosend_test_router)

# The public KenjiNexa site calls the checkout endpoint from the browser.
# Keep this allowlist exact; internal worker routes are not exposed to browsers.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://kenjinexa.kesug.com"],
    allow_credentials=False,
    allow_methods=["POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready", tags=["system"])
def ready(db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ready"}
