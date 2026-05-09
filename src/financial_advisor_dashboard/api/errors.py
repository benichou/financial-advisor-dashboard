"""RFC 7807 Problem Details error model.

Single middleware emits all errors as `application/problem+json` with the
{type, title, status, detail, instance} envelope.
"""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class APIError(Exception):
    """Base error type for the API. Subclasses set status/slug/title."""

    status: int = 500
    slug: str = "internal"
    title: str = "Internal Server Error"

    def __init__(self, detail: str = "") -> None:
        self.detail = detail
        super().__init__(detail)


class AdvisorNotFound(APIError):
    status = 404
    slug = "advisor-not-found"
    title = "Advisor not found"


class AccountNotFound(APIError):
    status = 404
    slug = "account-not-found"
    title = "Account not found"


class SecurityNotFound(APIError):
    status = 404
    slug = "security-not-found"
    title = "Security not found"


class CustodianNotFound(APIError):
    status = 404
    slug = "custodian-not-found"
    title = "Custodian not found"


class DatabaseUnavailable(APIError):
    status = 503
    slug = "database-unavailable"
    title = "Database unavailable"


class LLMUnavailableError(APIError):
    status = 503
    slug = "llm-unavailable"
    title = "AI assistant unavailable"


class LLMTimeoutError(APIError):
    status = 504
    slug = "llm-timeout"
    title = "AI assistant timed out"


class LLMRateLimitedError(APIError):
    status = 429
    slug = "llm-rate-limited"
    title = "AI assistant rate-limited"

    def __init__(self, detail: str = "", retry_after: str | None = None) -> None:
        self.retry_after = retry_after
        super().__init__(detail)


class LLMIterationCapError(APIError):
    status = 500
    slug = "llm-iteration-cap"
    title = "AI assistant exceeded tool iteration cap"


class LLMUnverifiedFigureError(APIError):
    status = 502
    slug = "llm-unverified-figure"
    title = "AI assistant produced an unverified numeric figure"


def _problem_response(
    *,
    status: int,
    slug: str,
    title: str,
    detail: str,
    instance: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "type": f"/errors/{slug}",
            "title": title,
            "status": status,
            "detail": detail,
            "instance": instance,
        },
        media_type="application/problem+json",
        headers=headers,
    )


async def api_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, APIError):
        raise exc  # let FastAPI handle non-APIError types
    headers: dict[str, str] | None = None
    if isinstance(exc, LLMRateLimitedError) and exc.retry_after:
        headers = {"Retry-After": exc.retry_after}
    return _problem_response(
        status=exc.status,
        slug=exc.slug,
        title=exc.title,
        detail=exc.detail,
        instance=str(request.url.path),
        headers=headers,
    )


async def validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, RequestValidationError):
        detail = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
    else:
        detail = str(exc)
    return _problem_response(
        status=422,
        slug="validation-error",
        title="Validation failed",
        detail=detail,
        instance=str(request.url.path),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return _problem_response(
        status=500,
        slug="internal",
        title="Internal Server Error",
        detail=type(exc).__name__,
        instance=str(request.url.path),
    )
