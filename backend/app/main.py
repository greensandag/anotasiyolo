"""Aplikasi FastAPI: API dan antarmuka dilayani dari satu alamat lokal."""

import base64
import binascii
import secrets
import shutil
from contextlib import asynccontextmanager
from importlib.metadata import PackageNotFoundError, version
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .api import router
from .assist import Cache
from .backup import daily_copy
from .config import Settings
from .db import current_revision, latest_revision, make_engine, migrate
from .jobs import Jobs


LOCAL_HOSTS = ["127.0.0.1", "localhost"]


class DatabaseHealth(BaseModel):
    ok: bool
    revision: str | None
    latest_revision: str | None


class ToolHealth(BaseModel):
    ultralytics: str | None


class Health(BaseModel):
    status: str
    version: str
    data_dir: str
    database: DatabaseHealth
    tools: ToolHealth


def _tool_health() -> ToolHealth:
    try:
        # Baca metadata saja: mengimpor ultralytics ikut memuat PyTorch.
        ultralytics = version("ultralytics")
    except PackageNotFoundError:
        ultralytics = None
    return ToolHealth(ultralytics=ultralytics)


def _password_matches(request: Request, password: str) -> bool:
    """Basic auth; nama pengguna bebas."""
    scheme, _, encoded = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        given = base64.b64decode(encoded, validate=True).partition(b":")[2]
    except (binascii.Error, ValueError):
        return False
    return secrets.compare_digest(given, password.encode())


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        app.state.engine = make_engine(settings.db_path)
        try:
            migrate(app.state.engine, settings.db_path)
            daily_copy(settings)
            app.state.jobs = Jobs()
            app.state.assist = Cache()
            for leftover in settings.data_dir.glob(".pulih-*"):
                shutil.rmtree(leftover, ignore_errors=True)
            for leftover in settings.data_dir.glob("projects/*/videos/*/frames-*"):
                shutil.rmtree(leftover, ignore_errors=True)
            try:
                yield
            finally:
                app.state.jobs.close()
        finally:
            app.state.engine.dispose()

    app = FastAPI(title="AnotasiYOLO", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    hosts = [*LOCAL_HOSTS, *settings.public_hosts]

    @app.middleware("http")
    async def reject_other_sites(request: Request, call_next):
        # Tanpa ini, situs mana pun yang dibuka pengguna bisa mengirim perintah ke server lokal.
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).hostname not in hosts:
            return JSONResponse({"detail": "Permintaan dari situs lain ditolak"}, 403)
        if settings.password and not _password_matches(request, settings.password):
            return Response("Butuh kata sandi", 401, {"WWW-Authenticate": 'Basic realm="AnotasiYOLO", charset="UTF-8"'})
        return await call_next(request)

    # Menolak situs luar yang mengarahkan domainnya ke 127.0.0.1 (DNS rebinding).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.get("/health", response_model=Health)
    def health(request: Request, response: Response) -> Health:
        latest = latest_revision()
        try:
            revision = current_revision(request.app.state.engine)
        except SQLAlchemyError:
            revision = None
        database_ok = revision is not None and revision == latest
        if not database_ok:
            response.status_code = 503
        return Health(
            status="ok" if database_ok else "error",
            version=__version__,
            data_dir=str(settings.data_dir),
            database=DatabaseHealth(ok=database_ok, revision=revision, latest_revision=latest),
            tools=_tool_health(),
        )

    app.include_router(router)
    if settings.frontend_dist.is_dir():
        app.mount("/", StaticFiles(directory=settings.frontend_dist, html=True), name="frontend")
    return app
