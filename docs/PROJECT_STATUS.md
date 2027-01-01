# Project Status

Last updated: 2027-01-01

| | |
|---|---|
| Direction | Runs locally using Docker Compose. AWS deployment is a future enhancement |
| Current work | None. The project is complete in its local form |
| Completed phases | Phase 0, Phase 1, Phase 2, Phase 3, Phase 4, Phase 5, Phase 6, Phase 7, Phase 8, Phase 10 |
| Deferred | Phase 9, AWS deployment |

## Implementation status

The backend API manages organizations, environments and typed feature flags, and saves an immutable version for every configuration change. It evaluates flags using percentage rollouts and targeting rules. The C++ SDK downloads a configuration and evaluates flags in memory, also from Python, and three demo services use it. Changes reach connected SDKs automatically, usually within a second, through an outbox, Redis and Server-Sent Events. Edits based on outdated data are refused, and an environment can be rolled back to any version. The SDK reconnects by itself and can start from a copy on disk. People log in and have a role in each organization; SDKs use API keys. Every change is recorded in an audit log, and sensitive values are encrypted. A web dashboard manages flags, rollouts, targeting rules and environments, and shows the history, audit log and connected SDKs. Docker Compose runs the platform and the demo services locally. Logs with request IDs and metrics show what the backend does. A [demonstration](demonstration.md) in 15 steps checks the complete platform. GitHub checks the code without a cloud account.

## Decisions

See [Decisions](architecture/decisions.md).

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
- The SDK has been tested only on Linux, with GCC 13, 14 and 15.
- Without Docker, building the SDK needs `libcurl4-openssl-dev`, and the dashboard needs Node.js 24.
- The machine has 3.3 GiB of memory. It can run ConfigMesh next to ForgeFlow, but is then slow while building.

## Tests performed

All on 2027-01-01, without any AWS settings:

- Backend: 354 tests pass, with PostgreSQL 17 and Redis 7.4. Linting and type checks are clean.
- Dashboard: 43 tests, linting and the build pass. Its code has not changed since it was last tested in a real browser, earlier the same day.
- C++ SDK: 50 tests pass. Tests with address, undefined behaviour and thread sanitizers passed in Phase 6.
- Python module and demo services: 97 tests pass.
- [Performance](performance.md) was measured twice. [Failure testing](failure-testing.md) lists the failures that are covered.
- Docker: a fresh copy started with the README's commands, and all 15 steps of the demonstration succeeded there.

The checks on GitHub use the same commands. Their results there have to be looked up on GitHub.
