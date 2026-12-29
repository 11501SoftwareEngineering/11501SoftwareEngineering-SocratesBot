import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from app.api.v1.router import api_router
from app.core.api_paths import API_V1_PREFIX
from app.core.config import settings
from app.core.cookies import clear_auth_cookies
from app.core.database import engine
from app.core.exceptions import AuthRequired
from app.core.metrics import setup_metrics
from app.core.migration import run_migrations
from app.core.presence import watch_presence
from app.core.redis import close_redis
from app.core.telemetry import current_trace_id, setup_telemetry, shutdown_telemetry
from app.core.validation_errors import sanitize_validation_errors
from app.middleware import CsrfMiddleware, RequestLoggingMiddleware
from app.services.ai_usage import watch_payload_retention
from app.services.attempt_lease import reclaim_open_attempts, watch_leases
from app.services.key_pool import server_key_pool
from scripts.seed.runner import run_seed_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    if server_key_pool() is None:
        logger.warning(
            "OPENROUTER_API_KEYS is not set: AI calls that use the system key will fail"
        )
    # 開發環境自動執行 migration
    # 正式環境請於部署流程執行: make -C backend db-upgrade
    if settings.APP_ENV == "development":
        await run_migrations()
        # Opt-in only; never writes config.yaml (use `make seed` for that).
        if settings.SEED_DEV_DATA:
            # No credential dump on hot reload; use `make seed` for the summary.
            await run_seed_db(print_summary=False)
    await reclaim_open_attempts()
    watchers = [
        asyncio.create_task(watch_leases()),
        asyncio.create_task(watch_presence()),
        asyncio.create_task(watch_payload_retention()),
    ]
    try:
        yield
    finally:
        for watcher in watchers:
            watcher.cancel()
        for watcher in watchers:
            with suppress(asyncio.CancelledError):
                await watcher
        await close_redis()
        await engine.dispose()
        shutdown_telemetry()


app = FastAPI(
    title=settings.APP_NAME,
    lifespan=lifespan,
    # Without a schema URL, FastAPI turns off /docs and /redoc too.
    openapi_url="/openapi.json" if settings.is_local else None,
)
setup_telemetry(app)


@app.exception_handler(AuthRequired)
async def auth_required_handler(_request: Request, exc: AuthRequired) -> JSONResponse:
    """Return 401; clear auth cookies only when refresh session is dead."""
    response = JSONResponse(
        status_code=401,
        content={"detail": exc.detail},
        headers={"WWW-Authenticate": "Bearer"},
    )
    if exc.clear_cookies:
        clear_auth_cookies(response)
    return response


@app.exception_handler(RequestValidationError)
async def request_validation_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Return 422 without echoing password ``input`` values."""
    return JSONResponse(
        status_code=422,
        content={
            "detail": sanitize_validation_errors(jsonable_encoder(exc.errors())),
        },
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(
    request: Request, exc: Exception
) -> PlainTextResponse:
    """Log the traceback while the request span is active.

    uvicorn also logs it, but after the span ends and without the trace id.
    """
    logger.error(
        "unhandled %s on %s %s",
        type(exc).__name__,
        request.method,
        request.url.path,
        exc_info=exc,
    )
    trace_id = current_trace_id()
    return PlainTextResponse(
        "Internal Server Error",
        status_code=500,
        headers={"X-Request-ID": trace_id} if trace_id else None,
    )


# Last added = outermost. CSRF runs inside CORS so preflight is not blocked.
app.add_middleware(CsrfMiddleware)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Authorization", "Retry-After", "X-Request-ID"],
)

app.include_router(api_router, prefix=API_V1_PREFIX)
setup_metrics(app)


@app.get("/")
def read_root():
    return {"status": "ok"}
