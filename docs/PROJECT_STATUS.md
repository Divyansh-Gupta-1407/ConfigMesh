# Project Status

Last updated: 2026-12-30

| | |
|---|---|
| Current phase | None in progress |
| Completed phases | [Phase 0](phase-reports/phase-00-report.md), [Phase 1](phase-reports/phase-01-report.md), [Phase 2](phase-reports/phase-02-report.md), [Phase 3](phase-reports/phase-03-report.md), [Phase 4](phase-reports/phase-04-report.md), [Phase 5](phase-reports/phase-05-report.md) |
| Next phase | Phase 6, **not yet authorized** |

## Implementation status

The backend API manages organizations, environments and typed feature flags, and saves an immutable version for every configuration change. It evaluates flags using percentage rollouts and targeting rules. The tables for users, memberships, API keys and audit logs exist but are unused. The C++ SDK downloads a configuration and evaluates flags in memory, also from Python, and three demo services use it. Changes reach connected SDKs automatically, usually within a second, through an outbox, Redis and Server-Sent Events. Edits based on outdated data are refused, and an environment can be rolled back to any version. The SDK reconnects by itself and can start from a copy on disk. There is no authentication, dashboard or deployment configuration.

## Pending phases

6. Security, authentication and RBAC
7. React management dashboard
8. Local deployment and containerization
9. AWS deployment and cloud infrastructure
10. Testing, optimization and finalization

## Decisions

| Decision | Reason |
|---|---|
| PostgreSQL uses host port 5433 | Another local project uses 5432; sharing it risks changing the wrong database |
| Ranges in `pyproject.toml`, exact pins in `requirements*.txt` | Reproducible installs that need only pip |
| Settings fail at startup when invalid | Finds mistakes before the application serves traffic |
| `httpx2` for API tests | The installed Starlette deprecates `httpx` for its test client |
| Redis uses host port 6380 | Another local project uses 6379 |
| D1: one version sequence per environment, each a complete snapshot | The SDK downloads an environment's flags together |
| D2: `flag_environment_states` holds per-environment state | The same flag can differ between environments |
| D3: flags carry typed values | Covers dynamic configuration (FR-11) without a second system |
| D4: flags are archived and their keys never reused | Preserves history |
| D5: the API is for localhost only until Phase 6 | There is no authentication yet |
| Configuration changes lock their organization's row | Prevents duplicate version numbers and missed changes |
| Buckets use MurmurHash3 of `flag_key:user_id`, modulo 100 | Standard, stable and short enough to write identically in C++ |
| The first matching rule decides, using its own percentage | Predictable, and covers group rollouts and blocking |
| D6: the SDK takes an optional user | Rollouts and targeting depend on the user |
| D7: the SDK sends the API key but needs `organization_id` until Phase 6 | The backend cannot check keys yet |
| Python uses the C++ SDK through pybind11 | Runs the real SDK inside the application, without a second implementation |
| The SDK rejects snapshots it does not fully understand | A guess could enable a feature for the wrong users |
| D10: the version number decides what to synchronize; `flag_key` in events is informational | Versions belong to an environment |
| Kafka not adopted | PostgreSQL already stores events, and only the newest version matters |
| The outbox publisher runs inside each API process | No extra service; row locks let instances share the work |
| SDKs are sent version numbers, not configurations | One way to load a configuration, always from PostgreSQL |
| D8: the SDK can save its configuration on disk; off unless a directory is given | Applications can restart during an outage. The SDK cannot know a suitable place |
| The first download replaces the copy on disk, whatever its version | Otherwise a database restored from a backup would never be accepted |
| Editing a flag requires its `revision` | An optional check would still allow silent overwrites |
| A rollback restores one environment's flag states and reports other differences | Default values and archiving affect all environments |
| Synchronous database access | Simpler, and sufficient for a management API |

## Outstanding issues

### Decide in later phases

| ID | Phase | Issue |
|---|---|---|
| D9 | 6 | There is no permission matrix, and Platform Administrator is the only administrative role, so nobody administers a single organization |

### Documentation

- FR-08 says "consistent hashing", which is a different technique (distributing keys between servers). The requirement describes *deterministic* hashing, which is what was built.
- The system design calls the same component both "Rollout Module" and "Rollout Engine".

## Known limitations

- The API has no authentication.
- User management (FR-02) is not assigned to any phase task. Phase 6 is the natural place.
- The `/evaluate` endpoint reads the database on every call and is meant for testing only.
- Rollout percentages are whole numbers.
- Archived flags cannot be restored, and organizations and environments cannot be deleted.
- Each version stores a complete snapshot, and old versions are never removed, so storage grows with every change.
- If PostgreSQL freezes without closing its connections, requests wait until it answers.
- After PostgreSQL is restored from an older backup, applications must be restarted to accept the lower version numbers.
- The SDK's copy on disk is not encrypted, and a failure to save it is not reported.
- Published outbox events are never deleted.
- The SDK has been tested only on Linux with GCC 15.
- Building the SDK needs `libcurl4-openssl-dev`. Phase 7 needs Node.js. Neither is installed.
- The machine has 3.3 GiB of memory, with about 1.1 GiB available while ForgeFlow is running. The complete container stack may not fit alongside it.

## Tests performed

- Backend: 287 tests pass, 114 of them against PostgreSQL 17 and Redis 7.4.
- C++ SDK: 48 tests pass, also with address, undefined behaviour and thread sanitizers.
- Python module and demo services: 94 tests pass.

See the [Phase 5 report](phase-reports/phase-05-report.md#11-tests-performed).
