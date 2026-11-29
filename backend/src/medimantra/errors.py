"""Stable error codes. The UI maps `code` to localized text."""

from fastapi import Request
from fastapi.responses import JSONResponse


class APIError(Exception):
    def __init__(self, status: int, code: str, *, retryable: bool = False, detail: dict | None = None):
        super().__init__(code)
        self.status = status
        self.code = code
        self.retryable = retryable
        self.detail = detail or {}


def not_found(code: str = "not_found") -> APIError:
    # Uniform: never reveals whether a record exists for someone else.
    return APIError(404, code)


def conflict(code: str, **detail) -> APIError:
    return APIError(409, code, detail=detail)


async def api_error_handler(request: Request, exc: APIError) -> JSONResponse:
    from fastapi.encoders import jsonable_encoder

    body = {
        "error": {
            "code": exc.code,
            "retryable": exc.retryable,
            "request_id": getattr(request.state, "request_id", None),
            **({"detail": exc.detail} if exc.detail else {}),
        }
    }
    headers = {"Cache-Control": "no-store"}
    if exc.retryable and exc.status in (429, 503):
        headers["Retry-After"] = str(exc.detail.get("retry_after", 5))
    return JSONResponse(jsonable_encoder(body), status_code=exc.status, headers=headers)
