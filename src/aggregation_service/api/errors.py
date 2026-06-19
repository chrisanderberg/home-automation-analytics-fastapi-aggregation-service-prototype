"""HTTP error mapping for strict shared-contract semantics."""

import json

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from aggregation_service.domain.time import TimeError
from aggregation_service.storage.errors import (
    DuplicateControlError,
    StorageIntegrityError,
    UnknownControlError,
    UnknownModelError,
)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def request_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": exc.errors()},
        )

    @app.exception_handler(json.JSONDecodeError)
    async def malformed_json(_request: Request, _exc: json.JSONDecodeError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "malformed JSON"},
        )

    @app.exception_handler(DuplicateControlError)
    async def duplicate_control(
        _request: Request,
        exc: DuplicateControlError,
    ) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})

    @app.exception_handler(UnknownControlError)
    @app.exception_handler(UnknownModelError)
    async def unknown_resource(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})

    @app.exception_handler(ValueError)
    @app.exception_handler(TimeError)
    async def invalid_domain_input(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})

    @app.exception_handler(StorageIntegrityError)
    async def storage_integrity(
        _request: Request,
        _exc: StorageIntegrityError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "stored aggregate data failed integrity validation"},
        )
