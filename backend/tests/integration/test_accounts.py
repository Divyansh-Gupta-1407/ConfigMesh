"""Login, passwords and accounts."""

import io
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app import cli
from app.core.config import AppEnvironment, Settings
from app.main import create_app
from app.modules.identity import throttle
from tests.integration.conftest import add_user, bearer

PASSWORD = "correct horse battery"
API = "/api/v1"


@pytest.fixture
def anonymous(client: TestClient) -> Iterator[TestClient]:
    yield TestClient(client.app)


def create_user(client: TestClient, **fields: Any) -> Any:
    body = {"email": f"{uuid4().hex}@example.com", "display_name": "Ana", **fields}
    response = client.post(f"{API}/users", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def set_up(client: TestClient, token: str, password: str = PASSWORD) -> int:
    body = {"token": token, "password": password}
    return client.post(f"{API}/auth/password-setup", json=body).status_code


def log_in(client: TestClient, email: str, password: str = PASSWORD) -> Any:
    return client.post(f"{API}/auth/login", json={"email": email, "password": password})


def me(client: TestClient, token: str) -> int:
    return client.get(f"{API}/auth/me", headers=bearer(token)).status_code


@pytest.fixture
def email(client: TestClient, anonymous: TestClient) -> str:
    """The email of a user who can log in."""
    created = create_user(client)
    assert set_up(anonymous, created["setup_token"]) == 204
    email: str = created["user"]["email"]
    return email


def test_new_user_chooses_a_password_once(client: TestClient, anonymous: TestClient) -> None:
    created = create_user(client, email=f"  Ana.{uuid4().hex}@Example.COM ")
    email, token = created["user"]["email"], created["setup_token"]
    assert email == email.strip().lower()
    assert log_in(anonymous, email).status_code == 401
    assert set_up(anonymous, token, "too short") == 422
    assert set_up(anonymous, "cmu_wrong") == 401
    assert set_up(anonymous, token) == 204
    assert set_up(anonymous, token, "another password") == 401, "the token works once"

    result = log_in(anonymous, email.upper()).json()
    assert me(anonymous, result["token"]) == 200
    assert (
        client.post(
            f"{API}/users", json={"email": email.upper(), "display_name": "Copy"}
        ).status_code
        == 409
    )


def test_wrong_password_and_unknown_email_look_the_same(anonymous: TestClient, email: str) -> None:
    wrong = log_in(anonymous, email, "wrong password")
    unknown = log_in(anonymous, f"{uuid4().hex}@example.com")
    assert (wrong.status_code, wrong.json()) == (unknown.status_code, unknown.json())
    assert wrong.status_code == 401
    assert wrong.headers["www-authenticate"] == "Bearer"


def test_logout_ends_only_this_session(anonymous: TestClient, email: str) -> None:
    first, second = (log_in(anonymous, email).json()["token"] for _ in range(2))
    assert anonymous.post(f"{API}/auth/logout", headers=bearer(first)).status_code == 204
    assert (me(anonymous, first), me(anonymous, second)) == (401, 200)


def test_session_expires(anonymous: TestClient, email: str, engine: Engine) -> None:
    result = log_in(anonymous, email).json()
    expires_at = datetime.fromisoformat(result["expires_at"])
    assert timedelta(hours=11) < expires_at - datetime.now(UTC) <= timedelta(hours=12)
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE user_sessions SET expires_at = now() - interval '1 second' WHERE user_id ="
                " (SELECT id FROM users WHERE email = :email)"
            ),
            {"email": email},
        )
    assert me(anonymous, result["token"]) == 401


def test_changing_the_password_ends_other_sessions(anonymous: TestClient, email: str) -> None:
    mine, other = (log_in(anonymous, email).json()["token"] for _ in range(2))

    def change(current: str) -> int:
        body = {"current_password": current, "new_password": "a new long password"}
        return anonymous.post(f"{API}/auth/password", json=body, headers=bearer(mine)).status_code

    assert change("wrong password") == 422
    assert me(anonymous, other) == 200
    assert change(PASSWORD) == 204
    assert (me(anonymous, mine), me(anonymous, other)) == (200, 401)
    assert log_in(anonymous, email).status_code == 401
    assert log_in(anonymous, email, "a new long password").status_code == 200


# The dashboard's cookie

DASHBOARD = {"X-ConfigMesh-Dashboard": "1"}


def cookie_login(client: TestClient, email: str, headers: dict[str, str]) -> Any:
    body = {"email": email, "password": PASSWORD, "cookie": True}
    return client.post(f"{API}/auth/login", json=body, headers=headers)


def test_cookie_login(anonymous: TestClient, email: str) -> None:
    response = cookie_login(anonymous, email, DASHBOARD)
    assert response.json()["token"] is None, "scripts must not see it"
    cookie = response.headers["set-cookie"]
    for attribute in ("HttpOnly", "SameSite=strict", "Path=/api", "Max-Age=43200"):
        assert attribute in cookie
    assert "Secure" not in cookie

    token = response.cookies["configmesh_session"]
    assert anonymous.get(f"{API}/auth/me", headers=DASHBOARD).status_code == 200
    assert anonymous.post(f"{API}/auth/logout", headers=DASHBOARD).status_code == 204
    assert "configmesh_session" not in anonymous.cookies
    assert me(anonymous, token) == 401


def test_other_websites_cannot_use_the_cookie(anonymous: TestClient, email: str) -> None:
    """They can make the browser send the cookie, but not the header."""
    assert cookie_login(anonymous, email, {}).status_code == 403
    cookie_login(anonymous, email, DASHBOARD)
    assert anonymous.get(f"{API}/auth/me").status_code == 401
    assert anonymous.post(f"{API}/auth/logout").status_code == 401
    preflight = anonymous.options(
        f"{API}/auth/logout",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-configmesh-dashboard",
        },
    )
    assert "access-control-allow-origin" not in preflight.headers


def test_cookie_needs_https_in_production(settings: Settings, email: str) -> None:
    production = settings.model_copy(update={"app_env": AppEnvironment.PRODUCTION})
    response = cookie_login(TestClient(create_app(production)), email, DASHBOARD)
    assert "Secure" in response.headers["set-cookie"]


def find_id(client: TestClient, token: str) -> str:
    user_id: str = client.get(f"{API}/auth/me", headers=bearer(token)).json()["user"]["id"]
    return user_id


def test_password_reset_locks_out_whoever_knew_the_old_one(
    client: TestClient, anonymous: TestClient, email: str
) -> None:
    token = log_in(anonymous, email).json()["token"]
    reset = client.post(f"{API}/users/{find_id(client, token)}/password-reset").json()
    assert me(anonymous, token) == 401
    assert log_in(anonymous, email).status_code == 401
    assert set_up(anonymous, reset["setup_token"], "a new long password") == 204
    assert log_in(anonymous, email, "a new long password").status_code == 200


def test_disabled_user_loses_access_at_once(
    client: TestClient, anonymous: TestClient, email: str
) -> None:
    token = log_in(anonymous, email).json()["token"]
    path = f"{API}/users/{find_id(client, token)}"
    assert client.patch(path, json={"disabled": True}).json()["disabled_at"] is not None
    assert me(anonymous, token) == 401
    assert log_in(anonymous, email).status_code == 401
    client.patch(path, json={"disabled": False})
    assert me(anonymous, token) == 401, "old sessions do not return"
    assert log_in(anonymous, email).status_code == 200


def test_administrators_cannot_lock_themselves_out(client: TestClient, settings: Settings) -> None:
    user, headers = add_user(settings, platform_administrator=True)
    for body in ({"disabled": True}, {"platform_administrator": False}):
        response = client.patch(f"{API}/users/{user.id}", json=body, headers=headers)
        assert response.status_code == 409


def test_guessing_is_limited(anonymous: TestClient, email: str) -> None:
    for _ in range(throttle.ATTEMPTS_PER_ADDRESS):
        assert log_in(anonymous, email, "wrong password").status_code == 401
    blocked = log_in(anonymous, email)
    assert blocked.status_code == 429, "even the right password must wait"
    assert int(blocked.headers["retry-after"]) > 0


def test_login_works_without_redis(client: TestClient, settings: Settings, email: str) -> None:
    without_redis = settings.model_copy(update={"redis_url": "redis://127.0.0.1:1"})
    assert log_in(TestClient(create_app(without_redis)), email).status_code == 200


def test_successful_login_resets_the_limit(anonymous: TestClient, email: str) -> None:
    for _ in range(2):
        for _ in range(throttle.ATTEMPTS_PER_ADDRESS - 1):
            log_in(anonymous, email, "wrong password")
        assert log_in(anonymous, email).status_code == 200


def test_secrets_are_stored_only_as_hashes(
    client: TestClient, anonymous: TestClient, email: str, engine: Engine
) -> None:
    token = log_in(anonymous, email).json()["token"]
    setup_token = create_user(client)["setup_token"]
    with engine.connect() as connection:
        stored = str(
            [
                connection.scalars(text("SELECT u::text FROM users u")).all(),
                connection.scalars(text("SELECT s::text FROM user_sessions s")).all(),
            ]
        )
    assert "$argon2id$" in stored
    for secret in (token, setup_token, PASSWORD):
        assert secret not in stored


# Command line


def run_cli(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, *arguments: str, password: str = PASSWORD
) -> None:
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["cli", *arguments])
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"{password}\n"))
    cli.main()


def test_first_administrator_is_created_on_the_command_line(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, anonymous: TestClient
) -> None:
    email = f"{uuid4().hex}@example.com"
    run_cli(monkeypatch, settings, "create-administrator", email, "Ana")
    token = log_in(anonymous, email).json()["token"]
    assert anonymous.get(f"{API}/users", headers=bearer(token)).status_code == 200

    with pytest.raises(SystemExit, match="already exists"):
        run_cli(monkeypatch, settings, "create-administrator", email, "Ana")
    with pytest.raises(SystemExit, match="12 to 128"):
        run_cli(monkeypatch, settings, "reset-password", email, password="short")
    run_cli(monkeypatch, settings, "reset-password", email, password="a new long password")
    assert me(anonymous, token) == 401
    assert log_in(anonymous, email, "a new long password").status_code == 200
