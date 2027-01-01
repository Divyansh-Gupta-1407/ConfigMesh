# Project Status

Last updated: 2027-01-01

| | |
|---|---|
| Direction | Runs locally using Docker Compose. AWS deployment is a future enhancement |
| Current work | Removing AWS and completing the local setup, in five phases. 1 (audit) and 2 (remove AWS) are done |
| Completed phases | [Phase 0](phase-reports/phase-00-report.md), [Phase 1](phase-reports/phase-01-report.md), [Phase 2](phase-reports/phase-02-report.md), [Phase 3](phase-reports/phase-03-report.md), [Phase 4](phase-reports/phase-04-report.md), [Phase 5](phase-reports/phase-05-report.md), [Phase 6](phase-reports/phase-06-report.md), [Phase 7](phase-reports/phase-07-report.md), [Phase 8](phase-reports/phase-08-report.md) |
| Deferred | [Phase 9](phase-reports/phase-09-report.md), AWS deployment |
| Next | Local phase 3, **not yet authorized** |

## Implementation status

The backend API manages organizations, environments and typed feature flags, and saves an immutable version for every configuration change. It evaluates flags using percentage rollouts and targeting rules. The C++ SDK downloads a configuration and evaluates flags in memory, also from Python, and three demo services use it. Changes reach connected SDKs automatically, usually within a second, through an outbox, Redis and Server-Sent Events. Edits based on outdated data are refused, and an environment can be rolled back to any version. The SDK reconnects by itself and can start from a copy on disk. People log in and have a role in each organization; SDKs use API keys. Every change is recorded in an audit log, and sensitive values are encrypted. A web dashboard manages flags, rollouts, targeting rules and environments, and shows the history, audit log and connected SDKs. Docker Compose runs the platform and the demo services locally. GitHub checks the code without a cloud account.

## Pending phases

Local completion:

3. Local setup: database ports, settings, encryption key and health checks
4. Documentation
5. Verification

Afterwards, Phase 10: testing, optimization and finalization.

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
| Configuration changes lock their organization's row | Prevents duplicate version numbers and missed changes |
| Buckets use MurmurHash3 of `flag_key:user_id`, modulo 100 | Standard, stable and short enough to write identically in C++ |
| The first matching rule decides, using its own percentage | Predictable, and covers group rollouts and blocking |
| D6: the SDK takes an optional user | Rollouts and targeting depend on the user |
| D7: the API key alone identifies the SDK's environment | Nothing else to configure, and nothing to mix up |
| D9: a fifth role, Organization Administrator | Otherwise only the platform's administrators could manage an organization |
| User management (FR-02) is part of Phase 6 | Login and roles need it |
| Changes that affect a protected environment need a Release Manager | Separates developers from releases without restricting staging |
| Sessions in the database, not JWT | Can be ended immediately, without a signing secret |
| Only Platform Administrators create accounts | Emails are not verified, so others could claim a stranger's address |
| Sensitive values are never shown to people | Simpler and safer than deciding who may see them |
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
| D11: the dashboard's session token is in a cookie that scripts cannot read | Survives reloading the page, and malicious scripts cannot steal it |
| Connected SDKs are reported through Redis | Each backend instance knows only its own; the information is worthless after a restart, so PostgreSQL is not needed |
| The dashboard's API types are generated | Changes to the API show up as type errors |
| TypeScript 6 rather than 7 | The lint tools do not support version 7 yet |
| Demo services are an optional Compose profile | The platform is useful alone, and memory is limited |
| Migrations run in their own container before the backend | Several backend instances would otherwise migrate at the same time |
| A setup step creates the Order Service's API key and saves it in a volume | A key cannot exist before the first login, and copying it by hand is error-prone |
| In Docker, the databases have no ports on the host | Avoids conflicts, and nothing outside needs them |
| AWS deployment deferred; Docker Compose is the way to run ConfigMesh | Account restrictions blocked it, and the application does not need it. See [the future goal](future/aws-deployment.md) |
| Synchronous database access | Simpler, and sufficient for a management API |

## Outstanding issues

### Documentation

- FR-08 says "consistent hashing", which is a different technique (distributing keys between servers). The requirement describes *deterministic* hashing, which is what was built.
- The system design calls the same component both "Rollout Module" and "Rollout Engine".

## Known limitations

- It runs only locally. There is no supported cloud deployment.
- HTTPS is not built in. See [Security](architecture/security.md#limits) for this and other security limits.
- The dashboard does not manage members, user accounts or API keys, and cannot change your password. Use `/docs` for these.
- The list of connected SDKs can be some seconds behind, and is unavailable without Redis.
- The `/evaluate` endpoint reads the database on every call and is meant for testing only.
- Rollout percentages are whole numbers.
- Archived flags cannot be restored, and organizations and environments cannot be deleted.
- Each version stores a complete snapshot, and old versions are never removed, so storage grows with every change.
- If PostgreSQL freezes without closing its connections, requests wait until it answers.
- After PostgreSQL is restored from an older backup, applications must be restarted to accept the lower version numbers.
- The SDK's copy on disk is not encrypted, and a failure to save it is not reported.
- Published outbox events are never deleted.
- The SDK has been tested only on Linux with GCC 15.
- Without Docker, building the SDK needs `libcurl4-openssl-dev`, and the dashboard needs Node.js 24.
- The machine has 3.3 GiB of memory. All containers together use about 300 MB, which fits next to ForgeFlow; building needs more for a short time.

## Tests performed

- Backend: 339 tests pass, 156 of them against PostgreSQL 17 and Redis 7.4.
- Dashboard: 43 tests pass, and a complete session in a real browser with the real backend.
- C++ SDK: 49 tests pass, also with address, undefined behaviour and thread sanitizers (Phase 6; unchanged since).
- Python module and demo services: 95 tests pass.
- Docker: start, stop, outages of each part, a crash, and the dashboard in a real browser.

See the [Phase 8 report](phase-reports/phase-08-report.md#11-tests-performed).
