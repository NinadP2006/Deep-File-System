from fastapi import Request
from fastapi.responses import JSONResponse


class ApiError(Exception):
    """Base error carrying a stable machine-readable code (design doc §3, developer story)."""

    status_code = 500
    code = "internal_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(ApiError):
    status_code = 404
    code = "file_not_found"


class ForbiddenError(ApiError):
    status_code = 403
    code = "forbidden"


class UnauthorizedError(ApiError):
    status_code = 401
    code = "unauthorized"


class ConflictError(ApiError):
    status_code = 409
    code = "invalid_state"


class ValidationError(ApiError):
    status_code = 400
    code = "invalid_request"


class UploadIncompleteError(ApiError):
    status_code = 409
    code = "upload_incomplete"


async def api_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
    )
