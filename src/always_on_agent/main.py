"""FastAPI app. Optionally runs the worker in-process (AOA_EMBED_WORKER=1)
for the demo; in production run API and worker as separate processes
(see docker-compose.yml)."""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .api.routes import router
from .core.worker import worker_loop
from .db import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = None
    stop = asyncio.Event()
    if os.environ.get("AOA_EMBED_WORKER") == "1":
        task = asyncio.create_task(worker_loop(stop))
    yield
    stop.set()
    if task:
        task.cancel()


app = FastAPI(title="Always-on Agent Platform", version="0.1.0", lifespan=lifespan)
app.include_router(router, prefix="/api/v1")
app.include_router(router)  # also at root for simple demo curls


@app.get("/")
def root():
    return {"service": "always-on-agent", "docs": "/docs", "health": "/health"}
