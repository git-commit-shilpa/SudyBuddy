from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import update

from .config import get_settings
from .db import init_engine, session_factory
from .models import Job, Material
from .routers import content, core

log = logging.getLogger("studybuddy")
DIST = get_settings().frontend_dist
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_engine()
    # Jobs that were running when the server stopped can never finish: mark them failed.
    with session_factory()() as db:
        db.execute(update(Job).where(Job.status.in_(["queued", "running"])).values(
            status="failed", error="The server restarted while this was running. Please generate again."))
        # Files whose images/videos were being read when the server stopped: keep the text, flag the rest.
        for mat in db.query(Material).filter(Material.status == "processing").all():
            usable = sum(1 for u in mat.units if len(u.full_text) >= get_settings().min_unit_chars)
            mat.usable_units, mat.status = usable, ("ready" if usable else "failed")
            mat.error = None if usable else "Reading was interrupted by a restart. Use 'Read again'."
            mat.warnings = [*mat.warnings, "Images & video: reading was interrupted by a restart. Use 'Read again'."]
        db.commit()
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="StudyBuddy API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware, allow_origins=s.cors_origins, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=s.allowed_hosts)

    @app.middleware("http")
    async def block_cross_site_writes(request: Request, call_next):
        """CORS only stops a page from *reading* a response. A multipart POST is a "simple" request that
        the browser sends anyway, so refuse state-changing requests from any origin that isn't ours."""
        origin = request.headers.get("origin")
        if origin and request.method not in SAFE_METHODS:
            same_origin = urlparse(origin).netloc == request.headers.get("host")
            if not same_origin and origin not in s.cors_origins:
                return JSONResponse(status_code=403, content={"detail": "Cross-site request refused."})
        return await call_next(request)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        if not request.url.path.startswith(("/docs", "/redoc", "/openapi")):
            resp.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        return resp

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_r: Request, exc: RequestValidationError):
        fields = "; ".join(f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in exc.errors()[:5])
        return JSONResponse(status_code=422, content={"detail": f"Invalid input — {fields}"})

    @app.exception_handler(Exception)
    async def unhandled(_r: Request, exc: Exception):
        log.exception("unhandled error", exc_info=exc)
        return JSONResponse(status_code=500, content={"detail": "Something went wrong on the server."})

    app.include_router(core.router, prefix="/api/v1")
    app.include_router(content.router, prefix="/api/v1")

    if DIST.is_dir():  # production / Docker: serve the built SPA from the same port
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            f = (DIST / path).resolve()
            if path and f.is_file() and DIST.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(DIST / "index.html")

    return app


app = create_app()
