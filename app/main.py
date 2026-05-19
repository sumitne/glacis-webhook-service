import logging

from fastapi import FastAPI

from app.api.routes import webhooks
from app.config import settings

logging.basicConfig(level=settings.log_level.upper())

app = FastAPI(
    title="Glacis Webhook Ingestion Service",
    description="AI-powered vendor webhook classification and normalization",
    version="0.1.0",
)

app.include_router(webhooks.router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
