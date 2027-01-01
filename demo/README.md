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

It runs the 15 steps described in [Demonstration](../docs/demonstration.md) and asks for the login of your [administrator account](../README.md#run-the-api), or reads it from `CONFIGMESH_EMAIL` and `CONFIGMESH_PASSWORD`. `--pause` waits after each step, and `--configmesh-url` selects another address.

Two switches simulate failures, and are useful for your own experiments:

- `Link` in `services.py` is a connection that can be cut and restored.
- `PUT /gateways/new` with `{"working": false}` on the Payment Service makes that gateway fail. Orders through it are then answered with 502.

## Benchmark

`benchmark.py` measures response times, updates, recovery and many connections. [Performance](../docs/performance.md) has the results and the commands.

## Tests

```bash
.venv/bin/pytest
.venv/bin/ruff check . ../sdk/python
.venv/bin/mypy
```

These cover the services and the Python module. The services run as real processes with a simulated ConfigMesh, so no database is needed. The tests confirm that a change reaches two instances, that 20 orders cause no download, that orders continue after ConfigMesh is switched off, that a failing gateway affects only its users, and that a restarted service uses its saved configuration.
