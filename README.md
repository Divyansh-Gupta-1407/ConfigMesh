# ConfigMesh

ConfigMesh is a distributed feature flag and dynamic configuration management platform. Teams manage flags centrally, and applications evaluate them locally through a C++17 SDK instead of making a network request for every check.

> **Status:** Phase 5 is complete. The backend manages, versions and rolls back feature flags. The C++ SDK evaluates them inside applications, receives changes automatically and keeps working during outages. Authentication and the dashboard are not built yet. See [Project status](docs/PROJECT_STATUS.md).

## Repository layout

| Path | Contents |
|---|---|
| `backend/app/main.py` | Application entry point |
| `backend/app/core/` | Shared infrastructure: settings, database and errors |
| `backend/app/modules/` | The five backend modules |
| `backend/migrations/` | Database migrations |
| `backend/tests/` | Unit and integration tests |
| `sdk/` | C++ SDK and its Python module; see its [README](sdk/README.md) |
| `demo/` | Three demo services that use the SDK; see their [README](demo/README.md) |
| `spec/` | Evaluation test data shared by all implementations |
| `docs/` | Requirements, architecture, conventions and phase reports |

## Backend setup

You need Python 3.14 and Docker. The SDK and demo have further [requirements](sdk/README.md#requirements). Run everything from `backend/`:

```bash
cd backend
python3 -m venv .venv          # skip if .venv already exists
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp -n .env.example .env        # -n keeps an existing .env
```

### Database

Create a PostgreSQL container. Its data is kept in the `configmesh-pgdata` volume:

```bash
docker run -d --name configmesh-postgres \
  -e POSTGRES_USER=configmesh -e POSTGRES_PASSWORD=configmesh_dev -e POSTGRES_DB=configmesh \
  -v configmesh-pgdata:/var/lib/postgresql/data \
  -p 127.0.0.1:5433:5432 postgres:17-alpine
until docker exec configmesh-postgres pg_isready -h 127.0.0.1 -U configmesh; do sleep 1; done
```

Later, use `docker stop configmesh-postgres` and `docker start configmesh-postgres`.

ConfigMesh uses host port **5433** so that it does not collide with another PostgreSQL on the default port, 5432.

### Redis

Backend instances use Redis to tell each other about changes. It stores nothing that must be kept:

```bash
docker run -d --name configmesh-redis -p 127.0.0.1:6380:6379 redis:7.4-alpine
```

Host port **6380** avoids a collision with another Redis on 6379. If you have a `.env` from before Phase 4, add the `CONFIGMESH_REDIS_URL` line from `.env.example`; the API does not start without it.

### Run the API

```bash
alembic upgrade head
uvicorn --factory app.main:create_app --reload --timeout-graceful-shutdown 3
```

The last option matters because connected SDKs keep a request open. Without it, stopping or reloading waits until they disconnect. With it, uvicorn may print a `CancelledError` for each open stream, which is harmless.

Open <http://127.0.0.1:8000/docs> to try the API.

> There is no authentication until Phase 6. Do not make the server reachable from other machines.

## Checks

These are for the backend. The SDK and demo READMEs describe their own.

The integration tests need the PostgreSQL and Redis containers. They use their own databases, whose names start with `configmesh_test`, and only run a connection check against `configmesh`.

```bash
ruff check .
ruff format --check .
mypy
pytest                         # everything
pytest -m "not integration"    # without PostgreSQL and Redis
```

## Documentation

- [Project brief](docs/project-brief.md)
- [Functional](docs/requirements/functional-requirements.md) and [non-functional](docs/requirements/non-functional-requirements.md) requirements
- [System design](docs/architecture/system-design.md), [database design](docs/architecture/database-design.md), [API design](docs/architecture/api-design.md), [feature evaluation](docs/architecture/evaluation.md), [configuration distribution](docs/architecture/distribution.md) and [reliability](docs/architecture/reliability.md)
- [C++ SDK](sdk/README.md) and [demo services](demo/README.md)
- [Development conventions](docs/development/conventions.md)
- [Phase reports](docs/phase-reports/)
