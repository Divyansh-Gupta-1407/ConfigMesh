# ConfigMesh

ConfigMesh is a distributed feature flag and dynamic configuration management platform. Teams manage flags centrally, and applications evaluate them locally through a C++17 SDK instead of making a network request for every check.

> **Status:** Phase 0 (foundation) is complete. There is no runnable application yet. See [Project status](docs/PROJECT_STATUS.md).

## Repository layout

| Path | Contents |
|---|---|
| `backend/app/core/` | Shared infrastructure; currently the settings loader |
| `backend/app/modules/` | The five backend modules; currently empty packages |
| `backend/tests/` | Unit and integration tests |
| `docs/` | Requirements, architecture, conventions and phase reports |

## Backend setup

You need Python 3.14 and Docker. Run everything from `backend/`:

```bash
cd backend
python3 -m venv .venv          # skip if .venv already exists
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp -n .env.example .env        # -n keeps an existing .env
```

## Checks

```bash
ruff check .
ruff format --check .
mypy
pytest -m "not integration"
```

The integration test needs the PostgreSQL database named in `.env`. This starts a disposable one, whose data is deleted when it stops:

```bash
docker run -d --rm --name configmesh-postgres \
  -e POSTGRES_USER=configmesh -e POSTGRES_PASSWORD=configmesh_dev -e POSTGRES_DB=configmesh \
  -p 127.0.0.1:5433:5432 postgres:17-alpine
until docker exec configmesh-postgres pg_isready -h 127.0.0.1 -U configmesh; do sleep 1; done

pytest -m integration
docker stop configmesh-postgres
```

ConfigMesh uses host port **5433** so that it does not collide with another PostgreSQL on the default port, 5432.

## Documentation

- [Project brief](docs/project-brief.md)
- [Functional](docs/requirements/functional-requirements.md) and [non-functional](docs/requirements/non-functional-requirements.md) requirements
- [System design](docs/architecture/system-design.md)
- [Development conventions](docs/development/conventions.md)
- [Phase reports](docs/phase-reports/)
