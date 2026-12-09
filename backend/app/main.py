"""FastAPI application entrypoint."""

import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    admin,
    agents,
    auth,
    chat,
    datasets,
    documents,
    feedback,
    health,
    research,
    users,
)
from app.config import get_settings, validate_runtime_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger, request_id_ctx, user_id_ctx

settings = get_settings()
configure_logging(settings.LOG_LEVEL)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Application startup and shutdown lifecycle."""
    validate_runtime_settings(settings)
    from app.services.llm.provider import check_llm_available

    llm_ok, llm_model, llm_detail = await check_llm_available()
    logger.info(
        "app_starting",
        environment=settings.ENVIRONMENT,
        llm_provider=settings.LLM_PROVIDER,
        llm_model=llm_model,
        llm_available=llm_ok,
        llm_detail=llm_detail,
        embedding_model=settings.EMBEDDING_MODEL,
        reranker_model=settings.RERANKER_MODEL,
        allow_local_fallbacks=settings.ALLOW_LOCAL_FALLBACKS,
    )
    if not llm_ok:
        logger.warning("startup_llm_unavailable", detail=llm_detail)
    if not settings.ALLOW_LOCAL_FALLBACKS:
        try:
            from app.services.retrieval.embeddings import get_embedding_provider
            from app.services.retrieval.reranker import _load_cross_encoder

            get_embedding_provider()
            _load_cross_encoder(settings.RERANKER_MODEL)
            logger.info("startup_models_warmed")
        except Exception as exc:
            logger.warning("startup_model_warmup_failed", error=str(exc))

    from app.workers.local_worker import (
        is_dev_mode,
        recover_stuck_documents,
        start_local_worker,
        stop_local_worker,
    )

    if is_dev_mode():
        await start_local_worker()
    else:
        await recover_stuck_documents(max_age_minutes=10, include_recent=False)
    yield
    await stop_local_worker()
    logger.info("app_stopping")


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    current_settings = get_settings()
    hide_docs = current_settings.is_aws_mode or current_settings.ENVIRONMENT.lower() == "production"
    app = FastAPI(
        title=current_settings.APP_NAME,
        version="0.1.0",
        docs_url=None if hide_docs else "/docs",
        redoc_url=None if hide_docs else "/redoc",
        openapi_url=None if hide_docs else "/openapi.json",
        lifespan=lifespan,
    )

    cors_origins = list(current_settings.CORS_ORIGINS)
    custom_dom = (
        (current_settings.CUSTOM_DOMAIN or "")
        .strip()
        .removeprefix("https://")
        .removeprefix("http://")
        .rstrip("/")
    )
    if custom_dom:
        custom_origin = f"https://{custom_dom}"
        if custom_origin not in cors_origins:
            cors_origins.append(custom_origin)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next: object) -> Response:
        req_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        user_token = user_id_ctx.set(None)
        start = time.perf_counter()
        try:
            response: Response = await call_next(request)  # type: ignore[operator]
        finally:
            user_id_ctx.reset(user_token)
            request_id_ctx.reset(token)
        elapsed = time.perf_counter() - start
        path = request.url.path
        health.REQUEST_COUNT.labels(
            method=request.method,
            path=path,
            status=str(response.status_code),
        ).inc()
        health.REQUEST_LATENCY.labels(method=request.method, path=path).observe(elapsed)
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        if path.startswith("/api/v1/auth"):
            response.headers["Cache-Control"] = "no-store"
        return response

    register_exception_handlers(app)

    from app.api import jobs

    app.include_router(health.router)
    app.include_router(health.router, prefix="/api")
    app.include_router(health.deep_router, prefix="/api/v1")
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(users.router, prefix="/api/v1")
    app.include_router(documents.router, prefix="/api/v1")
    app.include_router(datasets.router, prefix="/api/v1")
    app.include_router(chat.router, prefix="/api/v1")
    app.include_router(feedback.router, prefix="/api/v1")
    app.include_router(agents.router, prefix="/api/v1")
    app.include_router(research.router, prefix="/api/v1")
    app.include_router(jobs.router, prefix="/api/v1")
    app.include_router(admin.router, prefix="/api/v1")

    return app


app = create_app()
