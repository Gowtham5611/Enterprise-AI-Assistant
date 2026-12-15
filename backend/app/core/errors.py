"""Global application exceptions and FastAPI exception handlers."""

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger, request_id_ctx

logger = get_logger(__name__)


class AppError(Exception):
    """Base application exception with HTTP status and machine-readable code."""

    def __init__(
        self,
        message: str,
        code: str = "APP_ERROR",
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details


class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    def __init__(self, message: str = "Resource not found", details: Any = None) -> None:
        super().__init__(
            message, code="NOT_FOUND", status_code=status.HTTP_404_NOT_FOUND, details=details
        )


class UnauthorizedError(AppError):
    """Raised when authentication fails or credentials are missing."""

    def __init__(self, message: str = "Authentication required", details: Any = None) -> None:
        super().__init__(
            message, code="UNAUTHORIZED", status_code=status.HTTP_401_UNAUTHORIZED, details=details
        )


class ForbiddenError(AppError):
    """Raised when the authenticated user lacks permission."""

    def __init__(
        self,
        message: str = "Permission denied",
        details: Any = None,
        code: str = "FORBIDDEN",
    ) -> None:
        super().__init__(
            message, code=code, status_code=status.HTTP_403_FORBIDDEN, details=details
        )


class ConflictError(AppError):
    """Raised when a resource conflicts with existing state."""

    def __init__(self, message: str = "Resource already exists", details: Any = None) -> None:
        super().__init__(
            message, code="CONFLICT", status_code=status.HTTP_409_CONFLICT, details=details
        )


class RateLimitError(AppError):
    """Raised when a user or IP exceeds rate limits."""

    def __init__(self, message: str = "Rate limit exceeded", details: Any = None) -> None:
        super().__init__(
            message,
            code="RATE_LIMIT_EXCEEDED",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            details=details,
        )


def _error_payload(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": request_id_ctx.get(),
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Attach global exception handlers to the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_error_payload("VALIDATION_ERROR", "Request validation failed", exc.errors()),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_exception", path=str(request.url.path), error=str(exc))
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_error_payload("INTERNAL_ERROR", "An unexpected error occurred"),
        )
