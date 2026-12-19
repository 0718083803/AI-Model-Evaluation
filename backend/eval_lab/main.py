"""FastAPI application factory."""
from __future__ import annotations

import logging
import logging.handlers
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import PROJECT_MARKER, PROJECT_ROOT, data_dir, get_settings
from .secrets import RedactingFilter

FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "testserver"}


def setup_logging() -> None:
    logs = data_dir() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    target = str(logs / "app.log")
    for h in list(root.handlers):
        if getattr(h, "_eval_lab", False):
            if getattr(h, "baseFilename", None) == target:
                return
            root.removeHandler(h)
            h.close()
    fh = logging.handlers.RotatingFileHandler(target, maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(logging.Formatter('{"t":"%(asctime)s","lvl":"%(levelname)s","log":"%(name)s","msg":%(message)r}'))
    fh.addFilter(RedactingFilter())
    fh._eval_lab = True  # type: ignore[attr-defined]
    root.addHandler(fh)
    root.setLevel(logging.INFO)
    for h in root.handlers:
        h.addFilter(RedactingFilter())


def startup() -> None:
    from . import jobs
    from .db import migrate, session_scope
    from .evaluation.templates import seed_defaults

    # register job handlers
    from .benchmarks import service as _b  # noqa: F401
    from .dataset import batches as _gb  # noqa: F401
    from .dataset import service as _d  # noqa: F401
    from .documents import service as _doc  # noqa: F401
    from .evaluation import runner as _r  # noqa: F401
    from .modellab import service as _m  # noqa: F401
    from .platform import generic_experiments as _ge  # noqa: F401

    (PROJECT_ROOT / PROJECT_MARKER).touch(exist_ok=True)
    migrate()
    with session_scope() as s:
        seed_defaults(s)
    rec = jobs.recover_interrupted_jobs()
    rec_model = _m.reconcile_managed_models()
    logging.getLogger(__name__).info("Startup: jobs recovered %s; model files reconciled %s", rec, rec_model)
    jobs.runner.start()


def shutdown() -> None:
    from .jobs import runner
    from .providers.llamacpp import loaded_models

    loaded_models.unload()
    runner.stop()


def create_app(start_background: bool = True) -> FastAPI:
    setup_logging()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if start_background:
            startup()
        yield
        if start_background:
            shutdown()

    app = FastAPI(title="Eval Lab", version=__version__, lifespan=lifespan, docs_url="/api/docs", redoc_url=None)

    @app.middleware("http")
    async def local_guard(request: Request, call_next):  # noqa: ANN001
        # 1) DNS-rebinding protection: only loopback host names unless LAN access is enabled.
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        if not get_settings().allow_lan and host not in LOCAL_HOSTS:
            return JSONResponse({"detail": "Host not allowed"}, status_code=403)
        # 2) CSRF protection: state-changing API calls must carry a custom header, which browsers
        #    only send from this app's own pages (cross-site requests would need a CORS preflight,
        #    and no CORS is enabled).
        if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
            # Accept the pre-rename header until cached browser bundles are refreshed.
            client = request.headers.get("x-eval-client") or request.headers.get("x-nexora-client")
            if client != "1":
                return JSONResponse({"detail": "Missing X-Eval-Client header"}, status_code=403)
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; "
            "form-action 'self'; frame-ancestors 'self'"
        )
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        return resp

    from .api import benchmarks, devices, documents, experiments, generation, models, platform, questions, remote, subjects, system

    for r in (system.router, documents.router, questions.router, benchmarks.router, models.router, experiments.router, devices.router,
              generation.router, platform.router, subjects.router, remote.router):
        app.include_router(r)

    if (FRONTEND_DIST / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):  # noqa: ANN202
            if full_path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            f = (FRONTEND_DIST / full_path).resolve()
            if full_path and f.is_file() and f.is_relative_to(FRONTEND_DIST.resolve()):
                return FileResponse(f)
            return FileResponse(FRONTEND_DIST / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        def no_frontend() -> JSONResponse:
            return JSONResponse({"detail": "Frontend not built. Run: cd frontend && npm install && npm run build"})

    return app


def _app_path() -> Path:
    return Path(__file__)
