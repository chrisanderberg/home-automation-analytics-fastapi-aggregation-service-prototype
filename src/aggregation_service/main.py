"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from aggregation_service.api.errors import install_error_handlers
from aggregation_service.api.routes import router
from aggregation_service.config import Settings, load_settings
from aggregation_service.storage import Store


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build an application whose dependencies can be replaced in tests."""

    resolved_settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Prepare canonical storage before the application accepts requests."""

        store = Store(resolved_settings.db_path)
        store.initialize()
        app.state.settings = resolved_settings
        app.state.store = store
        yield

    app = FastAPI(
        title="Home Automation Aggregation Service",
        version="0.1.0",
        lifespan=lifespan,
    )
    install_error_handlers(app)
    app.include_router(router)
    return app
