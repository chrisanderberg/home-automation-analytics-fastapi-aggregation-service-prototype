"""HTTP error mapping for strict shared-contract semantics."""

import json

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from aggregation_service.domain.timestamps import TimeError
from aggregation_service.storage.errors import (
    DuplicateControlError,
    StorageIntegrityError,
    UnknownControlError,
    UnknownModelError,
)


def install_error_handlers(app: FastAPI) -> None:
    """Make framework and domain failures conform to the public HTTP contract."""

    @app.exception_handler(RequestValidationError)
    async def request_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        """Report structurally invalid requests as client errors."""

        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": exc.errors()},
        )

    @app.exception_handler(json.JSONDecodeError)
    async def malformed_json(_request: Request, _exc: json.JSONDecodeError) -> JSONResponse:
        """Give malformed JSON a stable client-facing response."""

        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "malformed JSON"},
        )

    @app.exception_handler(DuplicateControlError)
    async def duplicate_control(
        _request: Request,
        exc: DuplicateControlError,
    ) -> JSONResponse:
        """Distinguish create-only conflicts from ordinary validation errors."""

        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})

    @app.exception_handler(UnknownControlError)
    @app.exception_handler(UnknownModelError)
    async def unknown_resource(_request: Request, exc: Exception) -> JSONResponse:
        """Hide storage details while identifying absent controls or models."""

        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})

    @app.exception_handler(ValueError)
    @app.exception_handler(TimeError)
    async def invalid_domain_input(_request: Request, exc: Exception) -> JSONResponse:
        """Expose safe domain validation messages as bad requests."""

        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})

    @app.exception_handler(StorageIntegrityError)
    async def storage_integrity(
        _request: Request,
        _exc: StorageIntegrityError,
    ) -> JSONResponse:
        """Prevent corrupt persisted bytes from leaking implementation details."""

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "stored aggregate data failed integrity validation"},
        )
