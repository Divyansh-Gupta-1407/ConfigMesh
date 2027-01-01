# Development Conventions

These cover the Python backend, the C++ SDK and the dashboard.

## Code

- Ruff formats and lints; line length is 100. Mypy runs in strict mode, so all functions need type hints.
- Business code belongs in the matching package under `app/modules/`. `app/core/` is only for infrastructure that several modules need.
- A module uses another module through its public functions, not by querying its tables.
- Read configuration through `app.core.config.get_settings()`, never `os.environ`.
- Comments explain why, not what.

## Module files

| File | Contains |
|---|---|
| `models.py` | Database tables |
| `schemas.py` | Request and response formats |
| `service.py` | Business rules; knows nothing about HTTP |
| `router.py` | HTTP endpoints; calls the service and contains no rules |

Services raise the errors in `app/core/errors.py`, which become HTTP responses there.

## Database

- One request is one transaction, committed by `SessionDep`. Services call `flush()`, never `commit()`.
- Code that can change a snapshot must call `lock_organization()` before reading, and `publish_version()` after writing. The latter also records the event that announces the change.
- Code that edits a flag or its state must check `expected_revision` while holding the lock. A new item that people edit needs the same: use `RevisionMixin` and `RevisionedPatchModel`.
- Compare JSON values with `canonical_json()`, because Python treats `1` and `True` as equal.

To change the schema, edit the models, then create and review a migration:

```bash
alembic revision --autogenerate --rev-id 0002 -m "describe the change"
alembic upgrade head
```

Autogenerate misses triggers and `CHECK` constraints on existing tables. Never edit a migration that has been committed; add another.

## Security

- Every endpoint takes one of the dependencies in `identity/access.py`, such as `ViewAccess`, or `SdkAccessDep`. A test fails for endpoints without one. Truly public ones must be listed in `test_access.py`.
- Use `access.organization_id`, never an organization from the request body.
- Services that change something take the `Access`, check rules that depend on data while holding the lock, and call `audit.record_change()` in the same transaction.
- Never log or record passwords, tokens or sensitive values. Return flag values to people only through the schemas that hide them.

## Distribution

- Never send to Redis from a request. Record an outbox event in the transaction instead.
- Code that receives a version must ignore it unless it is higher than the current one.
- `Hub` belongs to the event loop. Call it from `async` code only, and run database access there through `asyncio.to_thread`.
- A streaming endpoint must not hold a database connection while it waits.

## Logs and metrics

- Log with `logger.info("Short text", extra=details(version=8))`, so that JSON output has separate fields. The request ID is added automatically.
- Metrics belong in `app/core/metrics.py`. Labels must have few possible values and never name customers.
- Describe a new metric in [Observability](../architecture/observability.md).

## Configuration and secrets

- Every variable starts with `CONFIGMESH_`. Real environment variables override `backend/.env`.
- A new setting goes in `Settings` and in `.env.example`; a unit test checks that the example file loads.
- Settings without a safe default have no default, so startup fails when they are missing.
- Fields containing credentials use `repr=False` so they do not reach logs.

## Tests

| Kind | Location | Rule |
|---|---|---|
| Unit | `tests/unit/` | No network, database or developer `.env` |
| Integration | `tests/integration/` | Marked `integration` automatically; uses real services, not mocks |

- Evaluation behaviour is tested with the shared files in `spec/`. Change the specification, those files and every implementation together.
- Integration tests use the `tenant` fixture, which gives each test its own organization. `tenant.edit()` adds the current revision to an edit.
- To test an outage, connect through `Proxy` in `tests/integration/servers.py`, which can cut connections.
- Name tests after behaviour: `test_missing_database_url_is_rejected`.
- Cover failure cases as well as success.
- An unavailable database or Redis makes integration tests fail, not skip, so a missing check is never mistaken for a pass.

## C++

- C++17, in the style of the existing files: `PascalCase` types, `snake_case` functions and `kPascalCase` constants.
- Resources are owned by objects (RAII); no manual `delete` or `curl_easy_cleanup`.
- `include/configmesh/` is the public interface. Everything in `src/` is internal and in the namespace `configmesh::detail`.
- Snapshots are never modified after parsing. Share them through `std::shared_ptr<const Snapshot>`.
- `python/bindings.cpp` only converts types; behaviour belongs in C++.
- The code must compile without warnings. After changing threading or memory handling, also test with sanitizers:

```bash
cmake -S sdk -B sdk/build/tsan -DCMAKE_BUILD_TYPE=Debug -DCMAKE_CXX_FLAGS="-fsanitize=thread"
cmake --build sdk/build/tsan -j2 && sdk/build/tsan/tests/configmesh_tests
```

Use `-fsanitize=address,undefined` in the same way for memory errors.

## Dashboard

- Requests belong in `src/api/queries.ts`; pages use its hooks and never call `fetch`.
- `src/api/schema.ts` is generated by `npm run api-types`. Give the types you need a short name in `types.ts`.
- Show loaded data through `Loaded`, which handles loading and errors. Give every list a message for when it is empty.
- Use `may()` to decide what to offer, and never rely on it for security.
- Logic that does not need React goes in `src/logic/`, where it is easy to test.
- Tests find elements as a user would, by label or role, and check the requests that were sent.

## Docker

- A file that an image needs must be allowed in the matching `.dockerignore`.
- A new backend setting that Compose users need goes in `compose.yaml` and the `.env.example` in the root.
- `compose.yaml` must work on its own. What only developers need, such as open database ports, goes in `compose.dev.yaml`.
- Use exact versions for base images. When changing one, rebuild and start everything once.
- Applications run as user 10001. Create directories they write to in the Dockerfile, with that owner.

## GitHub workflows

- Workflows only check the code. They must not need a cloud account or stored secrets.
- Actions are pinned to a commit, with the version in a comment.

## Dependencies

`pyproject.toml` holds the version ranges we support. `requirements.txt` (runtime) and `requirements-dev.txt` (runtime plus tools) pin exact versions and are generated, so do not edit them by hand.

After changing `pyproject.toml`, run this from `backend/` (requires [uv](https://docs.astral.sh/uv/)):

```bash
export UV_CUSTOM_COMPILE_COMMAND='see docs/development/conventions.md'
uv pip compile pyproject.toml --python-version 3.14 -o requirements.txt
uv pip compile pyproject.toml --python-version 3.14 --extra dev -c requirements.txt -o requirements-dev.txt
python -m pip install -r requirements-dev.txt
```

`demo/` works the same way. The dashboard uses `package.json` and `package-lock.json`; `npm install` updates the latter. C++ dependencies are pinned by version and checksum in the `CMakeLists.txt` files.

Add `--upgrade` to both compile commands to move to newer versions. Installing does not remove packages that are no longer listed; recreate `.venv` for that.
