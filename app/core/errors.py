from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    """Base class for every error the API returns to clients."""

    status_code: int = 400
    code: str = "bad_request"
    message: str = "Request could not be processed."

    def __init__(
        self,
        message: str | None = None,
        code: str | None = None,
        status_code: int | None = None,
        details: object | None = None,
    ):
        if message is not None:
            self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        # extra context the desk can still show even though the request failed:
        # a rejected exit pass carries the bill it belongs to, so the gate
        # staff sees what the customer is carrying instead of a bare error
        self.details = details
        super().__init__(self.message)


class ValidationFailed(AppError):
    status_code = 422
    code = "validation_error"
    message = "Some fields are invalid."


class NotFound(AppError):
    status_code = 404
    code = "not_found"
    message = "Resource not found."


class Unauthorized(AppError):
    status_code = 401
    code = "unauthorized"
    message = "Authentication required."


class Forbidden(AppError):
    status_code = 403
    code = "forbidden"
    message = "You do not have access to this resource."


class Conflict(AppError):
    status_code = 409
    code = "conflict"
    message = "Resource state conflict."


class OutOfStock(AppError):
    status_code = 409
    code = "out_of_stock"
    message = "Not enough stock for one of the items."


class PriceChanged(AppError):
    status_code = 409
    code = "price_changed"
    message = "A price changed. Review your cart."


class RateLimited(AppError):
    status_code = 429
    code = "rate_limited"
    message = "Too many attempts. Try again shortly."


class PaymentError(AppError):
    status_code = 402
    code = "payment_failed"
    message = "Payment could not be completed."


def error_payload(code: str, message: str, details: object | None = None) -> dict:
    body: dict = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return body


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(exc.code, exc.message, getattr(exc, "details", None)),
    )


async def validation_error_handler(_: Request, exc: Exception) -> JSONResponse:
    errors = getattr(exc, "errors", None)
    details: list[dict] = []
    headline = "Some fields are invalid."
    if callable(errors):
        def clean(msg: str) -> str:
            msg = str(msg)
            for prefix in ("Value error, ", "Assertion failed, "):
                if msg.startswith(prefix):
                    msg = msg[len(prefix):]
            return msg.strip() or "Some fields are invalid."

        details = [
            {"field": ".".join(str(p) for p in e.get("loc", [])), "message": clean(e.get("msg", ""))}
            for e in errors()[:10]
        ]
        first = next((d["message"] for d in details if d["message"]), "")
        if first:
            headline = first
    return JSONResponse(
        status_code=422,
        content=error_payload("validation_error", headline, details or None),
    )


async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=500, content=error_payload("internal_error", "Something went wrong on our side."))