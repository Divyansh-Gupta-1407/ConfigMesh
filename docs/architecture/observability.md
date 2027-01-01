# Observability

How to see what ConfigMesh is doing: log messages with request IDs, metrics, and the information about versions and connections in the dashboard.

## Logs

Each log message is one line. Docker Compose uses JSON, which tools can search; without Docker the default is text for people. `CONFIGMESH_LOG_FORMAT` (`json` or `text`) and `CONFIGMESH_LOG_LEVEL` change this.

```json
{"time": "2027-01-01T10:15:09.685+00:00", "level": "INFO", "logger": "app.core.requests", "message": "Request", "request_id": "ea448d…", "method": "PATCH", "path": "/api/v1/…/flags/new_payment_gateway", "status": 200, "duration_ms": 29.1}
```

- Every answered request is logged, except successful calls of `/health` and `/metrics`. An event stream is logged when it ends.
- Statuses of 500 and above are warnings; unexpected errors include the full error.
- Query parameters, bodies, passwords, tokens and flag values are never logged.

### Follow one change

Every answer has an `X-Request-ID` header, and every message about that request contains the same ID. The event about a changed configuration carries it too, so one ID connects the whole path, even between backend instances:

```bash
docker compose logs --no-log-prefix backend | grep ea448d
```

| Message | Meaning |
|---|---|
| `Request` | The change was saved |
| `Sent event` | It was announced through Redis, with its environment and version |
| `Received event` | A backend instance heard of it |

Callers may send their own `X-Request-ID` with up to 64 letters, digits, `-` and `_`. Anything else is replaced. An ID only helps with searching; it proves nothing about the sender.

## Metrics

`GET /metrics` returns numbers in the format of [Prometheus](https://prometheus.io/docs/introduction/overview/), a common monitoring tool. Each backend instance reports only its own.

```bash
curl -s http://127.0.0.1:8000/metrics | grep '^configmesh_'
```

| Metric | Meaning |
|---|---|
| `configmesh_http_requests_total` | Requests by method, route and status. Shows errors |
| `configmesh_http_request_duration_seconds` | Time until the answer started, by method and route |
| `configmesh_sdk_connections` | SDKs connected now |
| `configmesh_sdk_connections_opened_total` | Connections opened by SDKs since the start |
| `configmesh_events_published_total`, `configmesh_events_received_total` | Events sent to and received from Redis |
| `configmesh_event_delay_seconds` | Time from a change until its event was received |
| `configmesh_outbox_pending_events` | Events that wait to be sent |
| `configmesh_outbox_oldest_event_seconds` | How long the oldest of them has waited |
| `configmesh_background_failures_total` | Failed background work, by step |
| `process_resident_memory_bytes`, `process_cpu_seconds_total`, `process_open_fds` | Memory, processor time and open files |

The page needs no login, because monitoring tools have none, and it names no organization, environment, flag or user. The dashboard's address does not pass it on.

### What to watch

| Sign | Likely cause |
|---|---|
| `outbox_oldest_event_seconds` keeps growing | Redis is unavailable. Changes are saved but arrive late |
| `background_failures_total` grows | The `step` label shows which part; the log has the error |
| `sdk_connections_opened_total` grows while `sdk_connections` does not | SDKs connect but cannot stay connected |
| `process_open_fds` approaches `process_max_fds` | Too many SDKs for this instance; each needs one open file |
| Requests with status 503 | PostgreSQL is unavailable |

ConfigMesh includes no monitoring server, because that would need more memory than ConfigMesh itself on a small computer. An existing Prometheus needs only this:

```yaml
scrape_configs:
  - job_name: configmesh
    static_configs: [{ targets: ["127.0.0.1:8000"] }]
```

## Configuration versions

| Question | Where |
|---|---|
| What changed, when, and who did it? | Version history and audit log in the dashboard |
| Which version was announced to each SDK? | **SDK connections** in the dashboard |
| Which version does an application use? | `config_version()` in the SDK; `GET /configuration` in the demo's Order Service |
| Why did a user get this result? | `evaluate()` in the SDK, or the `/evaluate` endpoint |

## Limits

- The SDK writes no logs of its own, because it lives inside other applications. They can report `config_version()` and `receives_updates()`.
- Docker keeps the newest 30 MB of logs for each container, until the container is removed.
- Counters start at zero when the backend restarts.
