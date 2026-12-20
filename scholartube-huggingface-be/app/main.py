from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.core.config import get_settings
from app.db.migrate import upgrade_database
from app.db.session import engine
from app.services.seed import seed_demo_data

settings = get_settings()

logging.basicConfig(level=settings.log_level.upper(), format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings.validate_runtime()
    if settings.secret_key_is_ephemeral:
        logger.warning("SECRET_KEY is a placeholder: using a random key for this process; sessions end on restart.")
    if settings.db_auto_migrate:
        upgrade_database(engine)
    if settings.should_seed_demo_data:
        logger.warning("Demo accounts with the public password are enabled (SEED_DEMO_DATA). Do not use this on a public server.")
        seed_demo_data()
    yield


docs_enabled = settings.api_docs_enabled
app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if docs_enabled else None,
    redoc_url="/redoc" if docs_enabled else None,
    openapi_url="/openapi.json" if docs_enabled else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

app.include_router(router, prefix="/api")
