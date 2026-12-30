"""Errors raised by business code and their translation to HTTP responses."""

import json
import logging

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

logger = logging.getLogger(__name__)


class NotFoundError(Exception):
    """The resource does not exist in this organization."""


class ConflictError(Exception):
    """The request is valid but clashes with the current state."""


class UnauthenticatedError(Exception):
    """There is no valid token. Deliberately does not say why."""

    def __init__(self, message: str = "Log in, or use a valid key") -> None:
        super().__init__(message)


class ForbiddenError(Exception):
    """The caller is known, but may not do this."""


class TooManyAttemptsError(Exception):
    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("Too many attempts. Try again later.")
        self.retry_after_seconds = retry_after_seconds


class EncryptionError(Exception):
    """A sensitive value cannot be encrypted or decrypted with the configured keys."""


class InvalidValueError(Exception):
    """A flag value is unacceptable for its flag."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


def _not_found(_: Request, error: Exception) -> Response:
    return JSONResponse({"detail": str(error)}, status_code=404)


def _unauthenticated(_: Request, error: Exception) -> Response:
    headers = {"WWW-Authenticate": "Bearer"}
    return JSONResponse({"detail": str(error)}, status_code=401, headers=headers)


def _forbidden(_: Request, error: Exception) -> Response:
    return JSONResponse({"detail": str(error)}, status_code=403)


def _too_many_attempts(_: Request, error: Exception) -> Response:
    assert isinstance(error, TooManyAttemptsError)  # noqa: S101
    headers = {"Retry-After": str(error.retry_after_seconds)}
    return JSONResponse({"detail": str(error)}, status_code=429, headers=headers)


def _encryption_unavailable(_: Request, error: Exception) -> Response:
    logger.error("Check CONFIGMESH_ENCRYPTION_KEYS: %s", error)
    return JSONResponse({"detail": "Sensitive values are unavailable"}, status_code=503)


def _conflict(_: Request, error: Exception) -> Response:
    return JSONResponse({"detail": str(error)}, status_code=409)


def _invalid_value(_: Request, error: Exception) -> Response:
    assert isinstance(error, InvalidValueError)  # noqa: S101
    detail = {"type": "invalid_value", "loc": ["body", error.field], "msg": str(error)}
    return JSONResponse({"detail": [detail]}, status_code=422)


def _invalid_request(_: Request, error: Exception) -> Response:
    """Like FastAPI's handler, but without echoing the submitted input.

    The input may be sensitive, and may hold values such as NaN that cannot be
    written as JSON and would turn this response into a 500.
    """
    assert isinstance(error, RequestValidationError)  # noqa: S101
    details = [{key: item[key] for key in ("type", "loc", "msg")} for item in error.errors()]
    return Response(json.dumps({"detail": details}), 422, media_type="application/json")


def _database_unavailable(_: Request, error: Exception) -> Response:
    logger.error("Database operation failed", exc_info=error)
    return JSONResponse({"detail": "The database is temporarily unavailable"}, status_code=503)


def _redis_unavailable(_: Request, error: Exception) -> Response:
    logger.warning("Redis is unavailable: %s", type(error).__name__)
    return JSONResponse({"detail": "This information is temporarily unavailable"}, status_code=503)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(NotFoundError, _not_found)
    app.add_exception_handler(ConflictError, _conflict)
    app.add_exception_handler(UnauthenticatedError, _unauthenticated)
    app.add_exception_handler(ForbiddenError, _forbidden)
    app.add_exception_handler(TooManyAttemptsError, _too_many_attempts)
    app.add_exception_handler(EncryptionError, _encryption_unavailable)
    app.add_exception_handler(InvalidValueError, _invalid_value)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(OperationalError, _database_unavailable)
    app.add_exception_handler(PoolTimeoutError, _database_unavailable)
    app.add_exception_handler(RedisError, _redis_unavailable)
