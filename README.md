# ConfigMesh

ConfigMesh is a distributed feature flag and dynamic configuration management platform. Teams manage flags centrally, and applications evaluate them locally through a C++17 SDK instead of making a network request for every check.

> **Status:** ConfigMesh is currently designed to run locally using Docker Compose. AWS deployment is a [future enhancement](docs/future/aws-deployment.md). The backend manages, versions and rolls back feature flags, with login, roles, API keys and an audit log. The C++ SDK evaluates them inside applications, receives changes automatically and keeps working during outages. A web dashboard manages it all, and Docker Compose starts everything. See [Project status](docs/PROJECT_STATUS.md).

## Repository layout

| Path | Contents |
|---|---|
| `backend/app/main.py` | Application entry point |
| `backend/app/core/` | Shared infrastructure: settings, database and errors |
| `backend/app/modules/` | The five backend modules |
| `backend/migrations/` | Database migrations |
| `backend/tests/` | Unit and integration tests |
| `frontend/` | Web dashboard; see its [README](frontend/README.md) |
| `sdk/` | C++ SDK and its Python module; see its [README](sdk/README.md) |
| `demo/` | Three demo services that use the SDK; see their [README](demo/README.md) |
| `.github/workflows/` | Automatic checks on GitHub |
| `compose.yaml` | Runs everything with Docker. `compose.dev.yaml` opens the databases for development |
| `spec/` | Evaluation test data shared by all implementations |
| `docs/` | Requirements, architecture and conventions |

## Quick start with Docker

You need only Git and Docker with Compose, and no cloud account. In the folder of your clone:

```bash
cp -n .env.example .env
docker compose up --build --wait
docker compose exec backend python -m app.cli create-administrator you@example.com "Your Name"
```

Then open the dashboard at <http://127.0.0.1:8081>. `docker compose logs -f` shows what happens, and `docker compose down` stops everything but keeps your data. [Local deployment](docs/deployment/local.md) explains the demo services and settings. The rest of this page is for developing without Docker.

## Backend setup

You need Python 3.14 and Docker. The SDK and demo have further [requirements](sdk/README.md#requirements).

```bash
cd backend
python3 -m venv .venv          # skip if .venv already exists
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp -n .env.example .env        # -n keeps an existing .env
```

### Databases

From the repository root, start PostgreSQL and Redis with Docker:

```bash
cp -n .env.example .env
docker compose -f compose.yaml -f compose.dev.yaml up --wait postgres redis
```

The second file opens ports for them, which only this computer can reach: **5433** for PostgreSQL and **6380** for Redis. The usual ports, 5432 and 6379, may be taken by other projects.

This is the same database that the complete platform in Docker uses, so accounts and flags are shared. If you set an encryption key, use the same one in `.env` and `backend/.env`. A plain `docker compose up` closes the ports again.

Stop them with `docker compose stop`. The data stays.

### Run the API

In `backend/`, with the virtual environment active, create the tables and your administrator account. The last command asks for a password:

```bash
cd backend
alembic upgrade head
python -m app.cli create-administrator you@example.com "Your Name"
```

Then start the server:

```bash
uvicorn --factory app.main:create_app --reload --timeout-graceful-shutdown 3
```

The last option matters because connected SDKs keep a request open. Without it, stopping or reloading waits until they disconnect. With it, uvicorn may print a `CancelledError` for each open stream, which is harmless.

To use the dashboard, continue with its [README](frontend/README.md).

Open <http://127.0.0.1:8000/docs> to try the API. Log in with `POST /api/v1/auth/login`, choose **Authorize**, and paste the token.

> Connections are not encrypted. Do not make the server reachable from other machines without HTTPS; see [Security](docs/architecture/security.md#limits).

## Checks

These are for the backend; run them in `backend/`. The dashboard, SDK and demo READMEs describe their own. On GitHub, all of them run for every push to `main` and every pull request.

The integration tests need [PostgreSQL and Redis](#databases). They use their own databases, whose names start with `configmesh_test`, and only run a connection check against `configmesh`.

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
- [System design](docs/architecture/system-design.md), [database design](docs/architecture/database-design.md), [API design](docs/architecture/api-design.md), [feature evaluation](docs/architecture/evaluation.md), [configuration distribution](docs/architecture/distribution.md), [reliability](docs/architecture/reliability.md) and [security](docs/architecture/security.md)
- [Dashboard](frontend/README.md), [C++ SDK](sdk/README.md) and [demo services](demo/README.md)
- [Local deployment](docs/deployment/local.md)
- Future goal: [deployment on AWS](docs/future/aws-deployment.md)
- [Development conventions](docs/development/conventions.md)
