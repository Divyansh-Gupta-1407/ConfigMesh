import json
import logging
import sys

import pytest

from app.core.config import LogFormat, Settings
from app.core.logs import configure_logging, details, request_id


def log(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, format: LogFormat
) -> str:
    monkeypatch.setattr(logging.getLogger(), "handlers", [])
    url = "postgresql+psycopg://user@localhost/configmesh"
    settings = Settings.model_validate(
        {"database_url": url, "redis_url": "redis://localhost", "log_format": format}
    )
    configure_logging(settings)
    configure_logging(settings)  # Must not write every line twice.
    token = request_id.set("r1")
    try:
        raise ValueError("first\nsecond")
    except ValueError:
        logging.getLogger("x").error(
            "It %s", "failed", exc_info=sys.exc_info(), extra=details(version=3, other=None)
        )
    finally:
        request_id.reset(token)
    return capsys.readouterr().err


def test_json(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    (line,) = log(capsys, monkeypatch, LogFormat.JSON).splitlines()
    data = json.loads(line)
    assert data.pop("time").endswith("+00:00")
    assert "ValueError: first\nsecond" in data.pop("exception")
    expected = {"level": "ERROR", "logger": "x", "message": "It failed"}
    assert data == {**expected, "request_id": "r1", "version": 3}


def test_text(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    first, *rest = log(capsys, monkeypatch, LogFormat.TEXT).splitlines()
    assert first.endswith("ERROR   It failed request_id=r1 version=3")
    assert rest[-2:] == ["ValueError: first", "second"]
