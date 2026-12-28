# Project Status

Last updated: 2026-12-28

| | |
|---|---|
| Current phase | None in progress |
| Completed phases | [Phase 0](phase-reports/phase-00-report.md), [Phase 1](phase-reports/phase-01-report.md) |
| Next phase | Phase 2, **not yet authorized** |

## Implementation status

The backend API manages organizations, environments and typed feature flags, and saves an immutable version for every configuration change. The tables for users, memberships, API keys, audit logs and outbox events exist but are unused. There is no evaluation, SDK, distribution, authentication, dashboard or deployment configuration.

## Pending phases

2. Feature evaluation and rollout engine
3. C++ SDK and demo microservices
4. Configuration distribution
5. Reliability, consistency and recovery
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
| Redis client and settings not added | Nothing uses Redis before Phase 4 |
| D1: one version sequence per environment, each a complete snapshot | The SDK downloads an environment's flags together |
| D2: `flag_environment_states` holds per-environment state | The same flag can differ between environments |
| D3: flags carry typed values | Covers dynamic configuration (FR-11) without a second system |
| D4: flags are archived and their keys never reused | Preserves history |
| D5: the API is for localhost only until Phase 6 | There is no authentication yet |
| Configuration changes lock their organization's row | Prevents duplicate version numbers and missed changes |
| Synchronous database access | Simpler, and sufficient for a management API |

## Outstanding issues

### Decide in later phases

| ID | Phase | Issue |
|---|---|---|
| D6 | 3 | The sample `is_enabled("flag")` call takes no user, but rollouts and targeting need one |
| D7 | 3 | The SDK sends an API key from Phase 3, but keys are implemented in Phase 6 |
| D8 | 5 | It is not stated whether last-known-good configuration must survive an application restart, which needs a disk copy |
| D10 | 4 | The sample event names one `flag_key`, but versions now belong to an environment; the version number should decide what to synchronize |
| D9 | 6 | There is no permission matrix, and Platform Administrator is the only administrative role, so nobody administers a single organization |

### Documentation

- FR-08 says "consistent hashing", which is a different technique (distributing keys between servers). The requirement describes *deterministic* hashing.
- The system design calls the same component both "Rollout Module" and "Rollout Engine".

## Known limitations

- The API has no authentication.
- User management (FR-02) is not assigned to any phase task. Phase 6 is the natural place.
- Simultaneous edits to the same flag are both recorded, but the later one wins without a warning until Phase 5.
- Archived flags cannot be restored, and organizations and environments cannot be deleted.
- Each version stores a complete snapshot, and old versions are never removed, so storage grows with every change.
- `libcurl` headers (Phase 3) and Node.js (Phase 7) are not installed. `nlohmann/json` and a C++ test framework are also needed for Phase 3.
- The machine has 3.3 GiB of memory, with about 1.1 GiB available while ForgeFlow is running. The complete container stack may not fit alongside it.

## Tests performed

97 tests pass: 36 unit and 61 integration tests against PostgreSQL 17. See the [Phase 1 report](phase-reports/phase-01-report.md#11-tests-performed).
