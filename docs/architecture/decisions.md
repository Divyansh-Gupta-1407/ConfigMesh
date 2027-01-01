# Decisions

What was decided while building ConfigMesh, and why. D1 to D11 are questions that the original requirements left open.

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
| In Docker, the databases have no ports on the host; `compose.dev.yaml` opens them | Only development without Docker needs them. Otherwise they stay isolated |
| AWS deployment deferred; Docker Compose is the way to run ConfigMesh | Account restrictions blocked it, and the application does not need it. See [the future goal](../future/aws-deployment.md) |
| Synchronous database access | Simpler, and sufficient for a management API |
| Metrics use `prometheus-client` and its text format | The common standard; writing it ourselves would save one small package and risk mistakes |
| No monitoring server or tracing system is included | They would need more memory than ConfigMesh itself. Logs and metrics are ready for them |
| The request ID travels inside the event | One search follows a change through every backend instance |
| `/metrics` needs no login and names no customers | Monitoring tools have no login, and labels for each customer would also be slow |
| The demonstration interrupts the network instead of stopping ConfigMesh | It needs no control over Docker, and a running platform is not disturbed |
| The backend container may open 65,536 files | Each connected SDK needs one, and the usual limit of 1,024 stopped the thousandth |
