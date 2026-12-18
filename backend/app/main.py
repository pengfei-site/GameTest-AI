from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.ai_configuration import router as ai_configuration_router
from app.api.ai_metrics import router as ai_metrics_router
from app.api.ai_tasks import router as ai_tasks_router
from app.api.health import router as health_router
from app.api.identity import router as identity_router
from app.api.projects import router as projects_router
from app.api.requirements import router as requirements_router
from app.api.test_cases import router as test_cases_router
from app.api.test_points import router as test_points_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.infrastructure.db import models as _models  # noqa: F401
from app.infrastructure.db.session import create_engine, create_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        active_settings = settings or get_settings()
        configure_logging(active_settings.log_level)
        engine = create_engine(active_settings)
        app.state.db_engine = engine
        app.state.session_factory = create_session_factory(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app_title = settings.app_name if settings else "GameTest AI API"
    app = FastAPI(title=app_title, version="2.0.0", lifespan=lifespan)
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: settings
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(identity_router, prefix="/api/v1")
    app.include_router(projects_router, prefix="/api/v1")
    app.include_router(requirements_router, prefix="/api/v1")
    app.include_router(test_points_router, prefix="/api/v1")
    app.include_router(test_cases_router, prefix="/api/v1")
    app.include_router(ai_tasks_router, prefix="/api/v1")
    app.include_router(ai_configuration_router, prefix="/api/v1")
    app.include_router(ai_metrics_router)
    return app


app = create_app()
