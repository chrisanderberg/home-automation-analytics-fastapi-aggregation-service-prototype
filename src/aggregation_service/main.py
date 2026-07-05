"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from aggregation_service.api.errors import install_error_handlers
from aggregation_service.api.routes import router
from aggregation_service.config import Settings, load_settings
from aggregation_service.storage import Store


def create_app(settings: Settings | None = None) -> FastAPI:
    """Assemble the production HTTP application around validated process settings.

    Passing settings explicitly gives tests isolated databases without creating
    a second application shape or a testing-only API.
    """

    resolved_settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Prepare canonical storage before the application accepts requests."""

        store = Store(resolved_settings.database_url)
        store.initialize()
        app.state.settings = resolved_settings
        app.state.store = store
        try:
            yield
        finally:
            store.close()

    # The application has three cross-cutting concerns: initialize canonical
    # storage, translate errors into the public contract, and expose the routes.
    app = FastAPI(
        title="Home Automation Aggregation Service",
        version="0.1.0",
        lifespan=lifespan,
    )
    install_error_handlers(app)
    app.include_router(router)
    return app
