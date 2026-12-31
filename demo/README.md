# Demo Services

Three independent applications show ConfigMesh in use. The Order Service asks the C++ SDK which payment gateway to use for each order.

```mermaid
flowchart LR
    C[Customer] -- POST /orders --> O[Order Service :8002]
    O -- country, plan, groups --> U[User Service :8001]
    O -- "in memory" --> S[C++ SDK]
    O -- legacy or new gateway --> P[Payment Service :8003]
    B[ConfigMesh :8000] -. "each new snapshot, automatically" .-> S
```

Only the Order Service knows about ConfigMesh. If ConfigMesh is down when it starts, it uses its saved configuration, or the legacy gateway if there is none, until ConfigMesh returns. Set `ORDER_SERVICE_CONFIGMESH_CACHE_DIRECTORY` to save one; `run_demo.py` does not. `GET /configuration` shows the version in use and whether the service is connected for updates.

The services can also run [in Docker](../docs/deployment/local.md#add-the-demo-services), where you change the flag yourself in the dashboard. The rest of this page is about running them without Docker.

## Setup

Install the libcurl development files listed in the [SDK README](../sdk/README.md#requirements). Then, from `demo/`:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pip install ../sdk/python    # compiles the C++ SDK; takes a minute
```

After changing the SDK, reinstall it with `.venv/bin/pip install --force-reinstall --no-deps ../sdk/python`.

## Demonstration

Start the [ConfigMesh API](../README.md#run-the-api) in another terminal, then:

```bash
.venv/bin/python run_demo.py
```

It asks for the login of your [administrator account](../README.md#run-the-api), or reads it from `CONFIGMESH_EMAIL` and `CONFIGMESH_PASSWORD`. It creates a new organization with an API key and starts the services, with two instances of the Order Service (8002 and 8004). Then it changes the rollout several times and finally rolls back. After each change it prints how long both instances took to receive it, places 100 orders at each, and checks that they chose the same users.

At 20% you will see 10 of 100 users on the new gateway, not 20. That is chance: percentages are approximate for small groups. The same flag gives 19.9% for 1,000 users and 20.0% for 10,000.

## Tests

```bash
.venv/bin/pytest
.venv/bin/ruff check . ../sdk/python
.venv/bin/mypy
```

These cover the services and the Python module. The services run as real processes with a simulated ConfigMesh, so no database is needed. The tests confirm that a change reaches two instances, that 20 orders cause no download, that orders continue after ConfigMesh is switched off, and that a restarted service uses its saved configuration.
