import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.api.routes import UploadLimit, router
from app.store import Store

BASE = Path(__file__).resolve().parents[1]
load_dotenv(BASE / ".env")


def create_app(root=BASE / "data" / "jobs", mode=None):
    @asynccontextmanager
    async def lifespan(app):
        selected = mode or os.getenv("CLIP_MODE", "mock")
        if selected not in ("mock", "real"):
            raise ValueError("CLIP_MODE 仅支持 mock 或 real")
        app.state.mock = selected == "mock"
        app.state.store = Store(root)
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="clip") as pool:
            app.state.pool = pool
            yield

    app = FastAPI(title="智剪 AI", version="1.0", lifespan=lifespan)
    app.add_middleware(UploadLimit)
    app.include_router(router)

    @app.get("/", include_in_schema=False)
    def index():
        return RedirectResponse("/docs")

    return app


app = create_app()
