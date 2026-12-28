# Development Conventions

These cover the Python backend. C++ and frontend conventions will be added in the phases that introduce that code.

## Code

- Ruff formats and lints; line length is 100. Mypy runs in strict mode, so all functions need type hints.
- Business code belongs in the matching package under `app/modules/`. `app/core/` is only for infrastructure that several modules need.
- A module uses another module through its public functions, not by querying its tables.
- Read configuration through `app.core.config.get_settings()`, never `os.environ`.
- Comments explain why, not what.

## Configuration and secrets

- Every variable starts with `CONFIGMESH_`. Real environment variables override `backend/.env`.
- A new setting goes in `Settings` and in `.env.example`; a unit test checks that the example file loads.
- Settings without a safe default have no default, so startup fails when they are missing.
- Fields containing credentials use `repr=False` so they do not reach logs.

## Tests

| Kind | Location | Rule |
|---|---|---|
| Unit | `tests/unit/` | No network, database or developer `.env` |
| Integration | `tests/integration/` | Marked `@pytest.mark.integration`; uses real services, not mocks |

- Name tests after behaviour: `test_missing_database_url_is_rejected`.
- Cover failure cases as well as success.
- An unavailable database makes integration tests fail, not skip, so a missing check is never mistaken for a pass.

## Dependencies

`pyproject.toml` holds the version ranges we support. `requirements.txt` (runtime) and `requirements-dev.txt` (runtime plus tools) pin exact versions and are generated, so do not edit them by hand.

After changing `pyproject.toml`, run this from `backend/` (requires [uv](https://docs.astral.sh/uv/)):

```bash
export UV_CUSTOM_COMPILE_COMMAND='see docs/development/conventions.md'
uv pip compile pyproject.toml --python-version 3.14 -o requirements.txt
uv pip compile pyproject.toml --python-version 3.14 --extra dev -c requirements.txt -o requirements-dev.txt
python -m pip install -r requirements-dev.txt
```

Add `--upgrade` to both compile commands to move to newer versions. Installing does not remove packages that are no longer listed; recreate `.venv` for that.
