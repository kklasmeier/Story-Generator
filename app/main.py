"""Story Builder FastAPI entrypoint — run on piOther."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import config
from app.api.routes import router
from app.ops_log import configure, ops_log
from app.services.cutover import wipe_pre_segment_stories
from app.services.sessions import store

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure(sink_only=False)
    config.ensure_data_dirs()
    wipe_pre_segment_stories()
    ops_log(event="startup", msg="startup", ok=True)
    stop = asyncio.Event()

    async def idle_watcher() -> None:
        while not stop.is_set():
            try:
                store.sweep_idle()
            except Exception:
                pass
            try:
                await asyncio.wait_for(stop.wait(), timeout=15.0)
            except asyncio.TimeoutError:
                continue

    task = asyncio.create_task(idle_watcher())
    try:
        yield
    finally:
        stop.set()
        task.cancel()
        ops_log(event="shutdown", msg="shutdown", ok=True)


app = FastAPI(title="Story Builder", version="0.1.0", lifespan=lifespan)
app.include_router(router)


@app.middleware("http")
async def ops_request_log(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        ops_log(
            event="http",
            msg="request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            ok=response.status_code < 400,
        )
    return response


@app.get("/")
def index() -> FileResponse:
    # Always revalidate so a CSS/JS query-string bump is picked up without a hard refresh.
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-cache"},
    )


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def run() -> None:
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=config.HOST,
        port=config.PORT,
        reload=False,
    )


if __name__ == "__main__":
    run()
