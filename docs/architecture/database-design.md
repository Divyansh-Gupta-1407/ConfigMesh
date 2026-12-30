# Database Design

PostgreSQL 17 is the source of truth. The schema is defined by the SQLAlchemy models in each module's `models.py` and created by the Alembic migrations in `backend/migrations/versions/`.

## Tables

```mermaid
erDiagram
    organizations ||--o{ environments : has
    organizations ||--o{ feature_flags : has
    environments ||--o{ flag_environment_states : configures
    feature_flags ||--o{ flag_environment_states : "configured by"
    environments ||--|{ configuration_versions : "has history"
    organizations ||--o{ memberships : has
    users ||--o{ memberships : has
    users ||--o{ user_sessions : has
    environments ||--o{ api_keys : has
    environments ||--o{ outbox_events : has
    organizations ||--o{ audit_logs : has
    users |o--o{ audit_logs : performs
```

| Table | Purpose | Module | In use |
|---|---|---|---|
| `organizations` | Tenants | identity | Yes |
| `environments` | An organization's environments | configuration | Yes |
| `feature_flags` | What a flag is: key, type and default value | configuration | Yes |
| `flag_environment_states` | A flag's on/off state, value, percentage and rules in one environment | configuration | Yes |
| `configuration_versions` | Permanent snapshots of an environment | configuration | Yes |
| `users`, `memberships` | People and their role in each organization | identity | Yes |
| `user_sessions` | Logins; deleting a row ends one | identity | Yes |
| `api_keys` | SDK credentials for one environment | identity | Yes |
| `audit_logs` | Who did what; permanent, like versions | audit | Yes |
| `outbox_events` | Events that announce new versions; `published_at` is empty until sent | distribution | Yes |

Passwords, tokens and API keys are stored only as hashes. The values of sensitive flags are encrypted in every table. See [Security](security.md).

## Flag values

A flag has a `value_type`: `boolean`, `string`, `number` or `json` (an object or array). A user gets one of two values:

| User | Result |
|---|---|
| Receives the flag | `flag_environment_states.value`, set per environment |
| Does not receive it, or the flag is disabled | `feature_flags.default_value`, the same in every environment |

Boolean flags always use `true` and `false` for these. `rollout_percentage` and `rules` decide who receives an enabled flag; see [Feature Evaluation](evaluation.md).

## Configuration versions

Each environment has its own sequence: 1, 2, 3 and so on. The primary key is `(environment_id, version)`, so a number cannot be used twice. A version holds the complete configuration of the environment:

```json
{
  "schema_version": 2,
  "flags": {
    "payment-timeout": {
      "value_type": "number",
      "enabled": true,
      "value": 60,
      "default_value": 30,
      "rollout_percentage": 100,
      "rules": []
    }
  }
}
```

- `schema_version` describes the layout, so an SDK can recognize a format it does not support. Version 2 added `rollout_percentage` and `rules`; versions saved before that keep layout 1.
- Archived flags, names and descriptions are left out because evaluation does not need them.
- `change_type` and `flag_key` record what caused the version. For a rollback, `restored_version` names the version that was copied.
- A trigger rejects `UPDATE`, `DELETE` and `TRUNCATE`, so history is safe even from application bugs.
- A change that leaves the snapshot identical creates no version.

Complete snapshots use more storage than differences would, but any version can be read or restored with a single lookup.

## Concurrent changes

To add a version, the application reads the latest number and adds one. Two simultaneous changes could read the same number, so each change first locks its organization's row:

```text
Change A: lock ─ read v3 ─ write v4 ─ commit
Change B: lock (waits) ···················· read v4 ─ write v5 ─ commit
```

The lock covers the organization, not just the environment, because creating a flag affects every environment. It also ensures that a flag and an environment created at the same moment are connected. Reads never wait, and organizations do not block each other. The cost is that configuration changes within one organization run one at a time.

This prevents corrupted history. A separate check prevents lost edits: `feature_flags` and `flag_environment_states` have a `revision` that increases with every change, and an edit must name the one it is based on. See [Reliability](reliability.md#preventing-lost-edits).

## Tenant isolation

`flag_environment_states` refers to both its flag and its environment together with `organization_id`. The database therefore rejects a flag connected to another organization's environment.

## Other choices

| Choice | Reason |
|---|---|
| Rules stored as JSON | Always read and written together, and validated before saving |
| UUIDv7 identifiers | Unguessable, and increase over time, which keeps indexes efficient |
| Enums stored as text with a `CHECK` | Simpler to extend than PostgreSQL enum types |
| Flags are archived, not deleted | Preserves history and prevents an old key from returning with a new meaning |
