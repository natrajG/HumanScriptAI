"""FastAPI application entrypoint."""

from __future__ import annotations

import asyncio
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from app.api.v1 import ai, assessments, assets, auth, output, projects, references, research, rewrite
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.logging import configure_logging, get_logger
from app.core.metrics import HTTP_LATENCY
from app.services.cache import get_redis, rate_limit_hit
from app.services.dispatch import InlineDispatcher, set_dispatcher

log = get_logger(__name__)


def inline_runner(sessionmaker):
    """Background execution inside the API process (dev without Celery). Never blocks the request."""
    from app.services import jobs

    tasks: set[asyncio.Task] = set()

    async def run(kind: str, obj_id: uuid.UUID) -> None:
        async def go():
            if kind == "assessment":
                from app.services.assessment.jobs import run_assessment

                await run_assessment(sessionmaker, obj_id)
                return
            if kind == "workflow":
                await jobs.run_workflow(sessionmaker, obj_id)
                return
            async with sessionmaker() as db:
                if kind == "document":
                    await jobs.process_document(db, obj_id)
                else:
                    await jobs.run_export(db, obj_id)

        t = asyncio.create_task(go())
        tasks.add(t)
        t.add_done_callback(tasks.discard)

    return run


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    app.state.sessionmaker = getattr(app.state, "sessionmaker", SessionLocal)
    if settings.celery_eager:
        set_dispatcher(InlineDispatcher(inline_runner(app.state.sessionmaker)))
    if settings.environment != "test":
        try:
            from app.services.storage import ensure_bucket

            await asyncio.to_thread(ensure_bucket)
        except Exception as e:  # noqa: BLE001
            log.warning("object_storage_unavailable", error=str(e))
    log.info("startup", environment=settings.environment, llm_policy=settings.llm_routing_policy)
    yield


app = FastAPI(title="HumanScriptAI API", version="1.0.0", lifespan=lifespan,
              docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
app.state.sessionmaker = SessionLocal

app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    t0 = time.perf_counter()
    # Coarse global per-IP limit protects unauthenticated endpoints; per-user limits live in dependencies.
    if request.url.path.startswith(settings.api_prefix):
        ip = request.client.host if request.client else "unknown"
        allowed, _ = await rate_limit_hit(f"ip:{ip}", settings.rate_limit_per_minute * 5)
        if not allowed:
            return JSONResponse({"detail": "Too many requests"}, status_code=429, headers={"Retry-After": "60"})
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(route, "path", "unmatched")
    HTTP_LATENCY.labels(method=request.method, route=path, status=str(response.status_code)).observe(
        time.perf_counter() - t0)
    response.headers["X-Request-ID"] = rid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    errors = [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
    return JSONResponse({"detail": "Validation error", "errors": errors}, status_code=422)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled_error", path=request.url.path)
    return JSONResponse({"detail": "Internal server error"}, status_code=500)


for r in (auth.router, projects.router, research.router, ai.router, references.router, output.router,
          rewrite.router, assessments.router, assets.router):
    app.include_router(r, prefix=settings.api_prefix)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/health/ready")
async def ready():
    checks = {}
    try:
        async with app.state.sessionmaker() as s:
            await s.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as e:  # noqa: BLE001
        checks["database"] = f"error: {e.__class__.__name__}"
    try:
        await get_redis().ping()
        checks["redis"] = "ok"
    except Exception as e:  # noqa: BLE001
        checks["redis"] = f"error: {e.__class__.__name__}"
    ok = all(v == "ok" for v in checks.values())
    return JSONResponse({"status": "ok" if ok else "degraded", "checks": checks}, status_code=200 if ok else 503)


@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
