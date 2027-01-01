# Local Deployment with Docker

Docker Compose runs all of ConfigMesh on your computer. You need only Docker with Compose; Python, Node.js, a compiler and libcurl are inside the images.

## Start the platform

From the repository root:

```bash
cp -n .env.example .env
docker compose up --build --wait
```

The first build takes a few minutes. `--wait` returns when everything is ready; without it, `docker compose up --build` shows the logs until you press Ctrl+C, which also stops everything. Then create your account, which asks for a password:

```bash
docker compose exec backend python -m app.cli create-administrator you@example.com "Your Name"
```

| Address | What |
|---|---|
| <http://127.0.0.1:8081> | Dashboard |
| <http://127.0.0.1:8000/docs> | API and its documentation |

These addresses work only on this computer.

## Add the demo services

The Order Service needs an API key. This step asks for your login, creates an organization called Demo, and saves a key where only the Order Service reads it:

```bash
docker compose build demo-setup order-service
docker compose run --rm demo-setup
docker compose --profile demo up --wait
```

Building the C++ SDK takes a minute or two. Then place an order:

```bash
curl -s -H 'Content-Type: application/json' \
  -d '{"user_id": "user_1", "amount_cents": 500}' http://127.0.0.1:8002/orders
```

The answer says `"gateway": "legacy"`. In the dashboard, open the organization Demo, switch the flag "New payment gateway" on, and order again: the gateway is now `new`. **SDK connections** shows the Order Service.

You can repeat the setup step at any time. It replaces the key, so run `docker compose restart order-service` afterwards.

## Run the demonstration

```bash
docker compose build demo
docker compose run --rm demo
```

This is separate from the services above and needs none of them. [Demonstration](../demonstration.md) explains its 15 steps.

## Logs

```bash
docker compose ps -a                  # what runs, and whether it is healthy
docker compose logs backend           # one service
docker compose logs -f --tail 50      # everything, and what follows; Ctrl+C ends only the view
```

Messages of the backend are JSON; set `CONFIGMESH_LOG_FORMAT=text` in `.env` for simpler ones. [Observability](../architecture/observability.md) explains how to follow one change, and the metrics.

## Stop

| Command | Effect |
|---|---|
| `docker compose --profile demo stop` | Stops everything; `docker compose --profile demo up --wait` continues |
| `docker compose --profile demo down` | Also removes the containers and networks. The data stays |
| `docker compose --profile demo --profile setup down --volumes` | **Also deletes all data**, including the database |

After changing code, run `docker compose up --build --wait` again (with `--profile demo`, if you use it). Database migrations run by themselves.

## What runs

```mermaid
flowchart LR
    B[Browser] -- ":8081" --> D[dashboard<br>nginx]
    D -- "/api" --> A[backend]
    M[migrate] --> P[(postgres)]
    A --> P
    A --> R[(redis)]
    C[curl] -- ":8002" --> O[order-service<br>with C++ SDK]
    O -- configuration --> A
    O --> U[user-service]
    O --> Y[payment-service]
```

| Network | Connects | Why separate |
|---|---|---|
| `data` | postgres, redis, migrate, backend | Nothing else can reach the databases, and they cannot reach the internet |
| `api` | backend, dashboard, order-service | |
| `demo` | The three demo services | They know nothing about the platform, except the Order Service |

Containers reach each other by service name, such as `http://backend:8000`.

### Start and stop order

Compose waits for each health check: PostgreSQL first, then `migrate`, which updates the tables and ends, then the backend, then the dashboard. It stops them in the opposite order. A container that crashes is started again, but nothing starts by itself when you turn on the computer.

The health checks test only the container itself. A backend without its database still counts as healthy, because restarting it would not help.

### Images

| Image | Built from | Contents |
|---|---|---|
| `configmesh-backend` | `backend/Dockerfile` | The API; also used by `migrate` |
| `configmesh-dashboard` | `frontend/Dockerfile` | nginx with the built page. Node.js is used only while building |
| `configmesh-demo-service` | `demo/Dockerfile` | User Service, Payment Service and the setup step |
| `configmesh-demo-order-service` | `demo/Dockerfile` | Additionally the compiled SDK, without the compiler |

- Base images and packages have fixed versions, so builds are repeatable. Debian and Alpine packages inside them are the exception.
- Applications run without root rights or Linux capabilities, and cannot change their own code.
- `.dockerignore` files list what may enter an image. Everything else, such as `.env`, stays out.

## Settings

Compose reads `.env` in the repository root. This file is separate from `backend/.env`, which is for running the backend without Docker.

| Setting | Default | Meaning |
|---|---|---|
| `CONFIGMESH_POSTGRES_PASSWORD` | required | Set when the database is created; later changes have no effect on it |
| `CONFIGMESH_ENCRYPTION_KEYS` | empty | Needed for sensitive flags |
| `CONFIGMESH_LOG_FORMAT` | json | `text` is easier to read |
| `CONFIGMESH_DASHBOARD_PORT` | 8081 | Port on this computer |
| `CONFIGMESH_API_PORT` | 8000 | Port on this computer |
| `CONFIGMESH_ORDER_SERVICE_PORT` | 8002 | Port on this computer |
| `CONFIGMESH_POSTGRES_PORT`, `CONFIGMESH_REDIS_PORT` | 5433, 6380 | Only with `compose.dev.yaml`; see [Databases](../../README.md#databases) |

### Encryption key

ConfigMesh encrypts the values of flags marked as sensitive. Without a key, it refuses to create such flags; everything else works. To set one up:

1. Create a key. This only prints it:

   ```bash
   docker compose run --rm --no-deps backend python -m app.cli new-key
   ```

2. Put it into `.env`, after `CONFIGMESH_ENCRYPTION_KEYS=`.
3. Run `docker compose up --wait` again, which restarts the backend with the key.

**Save the key somewhere safe as well.** If it is lost, the sensitive values are lost, and nobody can recover them. To change it, put the new key in front of the old one, separated by a comma. Never remove a key that was used, because old versions still need it.

## Problems

| Problem | Solution |
|---|---|
| `Copy .env.example to .env first` | Do that |
| Programs outside Docker cannot reach PostgreSQL or Redis | This is intended. For development, add [`compose.dev.yaml`](../../README.md#databases) |
| A port is already in use | Stop the other program, or choose another port in `.env`. A backend started with uvicorn also uses 8000 |
| `order-service is unhealthy`, and its log says `configmesh_api_key Field required` | Run the setup step, then start again |
| `password authentication failed` | The password in `.env` differs from the one the database was created with |
| `buildx isn't installed` | Harmless |
| Anything else | `docker compose ps -a` and `docker compose logs backend` |

To look into the database: `docker compose exec postgres psql -U configmesh`.

## Limits

- This is for local use: there is no HTTPS, and the backend runs with `CONFIGMESH_APP_ENV=development`.
- The backend sees all dashboard users under the address of nginx. The limit for login attempts therefore applies to each account as a whole.
- One instance of each service runs. Several backend instances are supported, but would need another way to share port 8000.
