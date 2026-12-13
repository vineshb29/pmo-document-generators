# backend/app/main.py
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.api.router import api_router
from app.core.cors import configure_cors
from app.core.config import settings  # keep using your existing core/config

# Configure logging to show INFO level messages
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # warmups / teardown if needed
    yield

def create_app() -> FastAPI:
    app = FastAPI(title="PMO Document Generators API", version="1.0.0", lifespan=lifespan)
    configure_cors(app, settings.allowed_origins_list if hasattr(settings, "allowed_origins_list") else ["*"])
    # Mount API under both /api and root to avoid prefix mismatches during local/dev runs
    app.include_router(api_router, prefix="/api")
    app.include_router(api_router)  # also expose at root (e.g., /chat, /ppt, /agent, ...)

    @app.get("/", include_in_schema=False)
    async def root() -> RedirectResponse:
        """Send browsers hitting the API domain to the actual web app."""
        return RedirectResponse(
            url=os.getenv("FRONTEND_URL", "https://your-app.vercel.app")
        )

    return app

app = create_app()
