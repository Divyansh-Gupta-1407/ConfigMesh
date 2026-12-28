# Project Status

Last updated: 2026-12-28

| | |
|---|---|
| Current phase | None in progress |
| Completed phases | [Phase 0](phase-reports/phase-00-report.md) |
| Next phase | Phase 1, **not yet authorized** |

## Implementation status

The backend has its package structure, pinned dependencies, a tested settings loader and quality tooling. There is no API, database schema, SDK, dashboard or deployment configuration.

## Pending phases

1. Core backend and configuration management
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

## Outstanding issues

### Decide before or during Phase 1

| ID | Issue | Recommendation |
|---|---|---|
| D1 | The scope of a version number is undefined. The sample event has both a `flag_key` and a `version`, but the SDK downloads whole snapshots. | One increasing version per environment, covering all its flags |
| D2 | Flags belong to an organization but are configured per environment (FR-04), and no listed entity holds per-environment state. | Keep flag identity in `feature_flags`; add a table for its state in each environment |
| D3 | FR-11 requires non-boolean values such as timeouts, but no phase or entity covers them. | Decide in Phase 1 whether flags carry typed values or configuration is a separate entity |
| D4 | FR-05 says "delete"; Phase 1 says "deletion or deactivation"; FR-12 forbids losing history. | Archive flags instead of deleting rows |
| D5 | APIs exist from Phase 1, but authentication arrives in Phase 6. | Bind to localhost only until Phase 6 |

### Decide in later phases

| ID | Phase | Issue |
|---|---|---|
| D6 | 3 | The sample `is_enabled("flag")` call takes no user, but rollouts and targeting need one |
| D7 | 3 | The SDK sends an API key from Phase 3, but keys are implemented in Phase 6 |
| D8 | 5 | It is not stated whether last-known-good configuration must survive an application restart, which needs a disk copy |
| D9 | 6 | There is no permission matrix, and Platform Administrator is the only administrative role, so nobody administers a single organization |

### Documentation

- The master prompt refers to `database-design.md` and `api-design.md`, which do not exist. They should be created in Phase 1 with the real schema and API.
- FR-08 says "consistent hashing", which is a different technique (distributing keys between servers). The requirement describes *deterministic* hashing.
- The system design calls the same component both "Rollout Module" and "Rollout Engine".

## Known limitations

- `libcurl` headers (Phase 3) and Node.js (Phase 7) are not installed. `nlohmann/json` and a C++ test framework are also needed for Phase 3.
- The machine has 3.3 GiB of memory, with about 1.1 GiB available while ForgeFlow is running. The complete container stack may not fit alongside it.

## Tests performed

8 unit tests and 1 PostgreSQL integration test pass. See the [Phase 0 report](phase-reports/phase-00-report.md#11-tests-performed).
