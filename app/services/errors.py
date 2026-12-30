from typing import Self

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError


class AppError(Exception):
    status_code: int = 500
    code: str = "internal_error"


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


# Well-formed, but breaks a rule: a duplicate, a cycle, or an inconsistent tree.
class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class TooManyRequestsError(AppError):
    status_code = 429
    code = "too_many_requests"


# The requested changes would leave the document invalid, e.g. a required field set to null.
class InvalidError(AppError):
    status_code = 422
    code = "invalid"

    @classmethod
    def from_validation_error(cls, error: ValidationError | RequestValidationError) -> Self:
        issues = (f"{'.'.join(map(str, issue['loc']))}: {issue['msg']}" for issue in error.errors())
        return cls("; ".join(issues))


async def handle_app_error(request: Request, error: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code, content={"code": error.code, "detail": str(error)}
    )


# FastAPI's own 422s send detail as a list; this gives them the same readable string as ours.
async def handle_request_validation_error(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    return await handle_app_error(request, InvalidError.from_validation_error(error))
