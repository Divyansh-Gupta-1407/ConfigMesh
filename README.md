# ConfigMesh

ConfigMesh is a distributed feature flag and dynamic configuration management platform. Teams manage flags centrally, and applications evaluate them locally through a C++17 SDK instead of making a network request for every check.

```mermaid
flowchart LR
    U[Team] --> D[Dashboard]
    D --> A[Backend API]
    A -- "versions and events,<br>saved together" --> P[(PostgreSQL)]
    A -- "a new version exists" --> R[(Redis)] --> A
    A -. "announces changes" .-> S
    subgraph App [Your application]
        S[C++ SDK<br>configuration in memory] -- "on or off?" --> C[Your code]
    end
```

- **Careful releases:** switch a feature on for 5% of users or for chosen groups, per environment, and change your mind at any time.
- **Fast and independent:** the SDK decides in memory, receives changes automatically, and keeps working while ConfigMesh is unavailable.
- **Nothing is lost:** every change is a new, permanent version. Roll back to any of them; an audit log shows who did what.
- **Access control:** login, five roles, API keys for applications, and encryption of sensitive values.

ConfigMesh is currently designed to run locally using Docker Compose. AWS deployment is a [future enhancement](docs/future/aws-deployment.md). See [Project status](docs/PROJECT_STATUS.md) for limitations and test results.

## Repository layout

| Path | Contents |
|---|---|
| `backend/app/main.py` | Application entry point |
| `backend/app/core/` | Shared infrastructure: settings, database, errors, logs and metrics |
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

### See it work

With the platform running, this shows everything in 15 steps and about a minute: a gradual rollout, an outage, a failing payment gateway and the rollback.

```bash
docker compose build demo
docker compose run --rm demo
```

[Demonstration](docs/demonstration.md) explains each step.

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
- [System design](docs/architecture/system-design.md), [database design](docs/architecture/database-design.md), [API design](docs/architecture/api-design.md), [feature evaluation](docs/architecture/evaluation.md), [configuration distribution](docs/architecture/distribution.md), [reliability](docs/architecture/reliability.md), [security](docs/architecture/security.md) and [observability](docs/architecture/observability.md)
- [Decisions](docs/architecture/decisions.md) and their reasons
- [Performance](docs/performance.md) and [failure testing](docs/failure-testing.md)
- [Dashboard](frontend/README.md), [C++ SDK](sdk/README.md) and [demo services](demo/README.md)
- [Local deployment](docs/deployment/local.md) and [demonstration](docs/demonstration.md)
- Future goal: [deployment on AWS](docs/future/aws-deployment.md)
- [Development conventions](docs/development/conventions.md)
