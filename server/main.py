"""จุดเริ่มต้น FastAPI: สร้างแอป ตั้งค่า middleware และเชื่อม router."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from routes import api_router
from services.summary_service import upload_pending_forever

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# Comma-separated list in .env, e.g. CORS_ORIGINS=https://classlens.vercel.app
# Never "*": login uses cookies, and "*" would let any website call this API.
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]

# How often leftover session files are uploaded (0 turns the job off).
UPLOAD_INTERVAL_SECONDS = float(os.getenv("UPLOAD_INTERVAL_SECONDS", "600"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task = None
    if UPLOAD_INTERVAL_SECONDS > 0:
        # Uploads sessions left in jsonlogs/ by a closed browser or a crash.
        task = asyncio.create_task(upload_pending_forever(UPLOAD_INTERVAL_SECONDS))
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    title="Behavior Detection API",
    version="1.0.0",
    description="Real-time classroom behavior detection system",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/health", tags=["Health"])
async def health() -> dict:
    """For uptime monitors: answers fast and touches no camera or database."""
    return {"status": "ok"}
