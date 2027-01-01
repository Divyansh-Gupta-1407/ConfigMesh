"""Log lines for people ("text") or programs ("json"), each with the ID of its request."""

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from app.core.config import LogFormat, Settings

# Follows a request into the threads that work for it. Set by RequestMiddleware.
request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def details(**values: Any) -> dict[str, Any]:
    """Facts for a log line: logger.info("Something happened", extra=details(version=3)).

    Never pass passwords, tokens or flag values.
    """
    return {"details": values}


def _facts(record: logging.LogRecord) -> dict[str, Any]:
    return {"request_id": request_id.get(), **getattr(record, "details", {})}


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            **{name: value for name, value in _facts(record).items() if value is not None},
        }
        if record.exc_info:
            line["exception"] = self.formatException(record.exc_info)
        return json.dumps(line, default=str)


class _TextFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)-7s %(message)s")

    def formatMessage(self, record: logging.LogRecord) -> str:
        facts = [f"{name}={value}" for name, value in _facts(record).items() if value is not None]
        return " ".join([super().formatMessage(record), *facts])


class _Handler(logging.StreamHandler[Any]):
    def emit(self, record: logging.LogRecord) -> None:
        self.stream = sys.stderr  # Tests replace it.
        super().emit(record)


def configure_logging(settings: Settings) -> None:
    """Send all log messages, including those of uvicorn, through one format."""
    root = logging.getLogger()
    for handler in [handler for handler in root.handlers if isinstance(handler, _Handler)]:
        root.removeHandler(handler)
    handler = _Handler()
    is_json = settings.log_format is LogFormat.JSON
    handler.setFormatter(_JsonFormatter() if is_json else _TextFormatter())
    root.addHandler(handler)
    root.setLevel(settings.log_level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    # RequestMiddleware writes a better line for each request.
    logging.getLogger("uvicorn.access").disabled = True
