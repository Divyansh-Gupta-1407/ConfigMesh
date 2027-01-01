# Configuration Distribution

This page explains how a change reaches running applications, and why no failure along the way loses it.

## The path of a change

```mermaid
sequenceDiagram
    participant U as User
    participant A as Backend 1
    participant P as PostgreSQL
    participant R as Redis
    participant B as Backend 2
    participant S as SDK
    S->>B: GET /sdk/events (stays open)
    U->>A: PATCH flag
    A->>P: One transaction: version 8 and its outbox event
    A-->>U: 200
    A->>P: Read waiting events
    A->>R: Publish "version 8 exists"
    R->>B: Deliver to every instance
    B->>S: SSE: {"version": 8}
    S->>B: GET /sdk/configuration
    B-->>S: Snapshot 8
    Note over S: Check it, then swap it in
```

Messages only say *that* a version exists. The configuration itself always comes from PostgreSQL, the source of truth.

## The parts

| Part | File | What it does |
|---|---|---|
| Event | `events.py` | Defines the message |
| Outbox | `outbox.py` | Saves events with the change; sends waiting ones to Redis |
| Worker | `worker.py` | Runs publishing, listening and the regular check in every backend instance |
| Hub | `hub.py` | Remembers the newest version of each environment with a connected SDK |
| Connection status | `connections.py`, `connections_router.py` | Lists connected SDKs for the dashboard |
| Event stream | `router.py` | Keeps one HTTP response open for each SDK |

The files are in `backend/app/modules/distribution/`. The SDK's half is in `sdk/src/client.cpp` and `sdk/src/event_stream.cpp`.

### Why an outbox

Saving to PostgreSQL and then sending to Redis can fail between the two steps, and the message is lost. Sending first can announce a change that is then rolled back. The outbox avoids both: the event is a row in the same transaction, so it exists exactly when the change does. A background step sends it afterwards and retries until that works.

### The event

```json
{
  "event_id": "01a2c77e-e18d-7055-806f-7640ddb693d1",
  "event_type": "CONFIGURATION_UPDATED",
  "organization_id": "…",
  "environment_id": "…",
  "environment": "production",
  "flag_key": "new_payment_gateway",
  "version": 8,
  "timestamp": "2026-12-30T10:00:00Z",
  "request_id": "ea448d…"
}
```

`flag_key` is information for people. Versions belong to an environment, so only `version` decides what to load. `request_id` connects the [log messages](observability.md#follow-one-change) about one change.

## Version numbers make messages safe

Every receiver applies one rule: **ignore a version that is not higher than the one you have.** The backend hub applies it to messages, and the SDK applies it to messages and to downloaded snapshots.

| Problem | Result |
|---|---|
| The same event arrives twice | The second is ignored |
| Events arrive in the wrong order | The older one is ignored |
| Several changes in quick succession | A slow SDK skips to the newest; snapshots are complete, so nothing is missing |

## When something fails

| Failure | What happens | Found again by |
|---|---|---|
| Redis is down | Changes are still saved; events wait in the outbox | Publishing resumes, retrying at least every 5 seconds; the regular check works meanwhile |
| A backend loses its Redis connection briefly | Messages in that time are lost, because Redis Pub/Sub stores nothing | A version check after every new subscription |
| The publisher stops after sending, before saving that it did | The event is sent again | Not needed: duplicates are ignored |
| An SDK loses its stream | It keeps its configuration | A new connection, usually within seconds, which starts with the current version |
| A connection breaks silently | The backend sends a heartbeat every 15 seconds; the SDK gives up after 45 seconds without one | A new connection |
| PostgreSQL is down | Nothing can be changed; SDKs keep their configuration | Publishing and checks resume by themselves |

See [Reliability and Recovery](reliability.md) for reconnection and the copy on disk.

## Timing

A change normally arrives in well under a second. Most of that is waiting for the publisher, which looks for events every 0.5 seconds. These are settings in `backend/.env`:

| Setting | Default | Meaning |
|---|---|---|
| `CONFIGMESH_OUTBOX_POLL_SECONDS` | 0.5 | Pause between looks at the outbox |
| `CONFIGMESH_RECONCILE_SECONDS` | 30 | Pause between a backend's version checks |
| `CONFIGMESH_HEARTBEAT_SECONDS` | 15 | Pause between heartbeats; at most 20, to stay clear of the SDK's 45-second limit |

## Which SDKs are connected

An SDK is connected to one backend instance, but the dashboard may ask another. So every instance reports its connections to Redis every 5 seconds (`CONFIGMESH_REPORT_SECONDS`), and any instance can read all of them.

- A connection that closes is removed with the next report. If an instance crashes, its connections disappear after 30 seconds.
- The version shown is the newest one *announced* to the SDK. SDKs do not confirm that they loaded it.
- This is only for display. If Redis is down, the list is unavailable, but distribution continues as described above.

## Choices

| Choice | Alternative | Reason |
|---|---|---|
| Redis Pub/Sub | Kafka | Kafka stores messages durably, but PostgreSQL already does, and only the newest version matters. It would add a large service for no benefit here |
| Look at the outbox regularly | PostgreSQL `LISTEN`/`NOTIFY` | Simpler, and needed anyway as the fallback |
| Worker inside the API process | A separate service | One less thing to run. Several instances share the work, because each locks the rows it sends |
| Server-Sent Events | WebSockets | Messages go only one way, and SSE is plain HTTP |
| Send only the version number | Send the snapshot | Small messages, and a single way to load a configuration |

## Limits

- Sent events stay in `outbox_events`; nothing deletes them yet.
- An event that can never be read would block the ones after it. The backend writes and reads events with the same definition, so this needs a manual change to the table.
- Each SDK keeps one connection open, which needs memory and one open file in the backend. See [Performance](../performance.md).
