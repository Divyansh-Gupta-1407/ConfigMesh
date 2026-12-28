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
| `flag_environment_states` | Whether a flag is on, and its value, in one environment | configuration | Yes |
| `configuration_versions` | Permanent snapshots of an environment | configuration | Yes |
| `users`, `memberships`, `api_keys` | People, roles and SDK credentials | identity | Phase 6 |
| `audit_logs` | Who did what | audit | Phase 6 |
| `outbox_events` | Events waiting to be published | distribution | Phase 4 |

Tables marked with a later phase exist but are empty. That phase may change their columns.

## Flag values

A flag has a `value_type`: `boolean`, `string`, `number` or `json` (an object or array). Its result depends on its state in the environment:

| State | Result |
|---|---|
| Disabled | `feature_flags.default_value`, the same in every environment |
| Enabled | `flag_environment_states.value`, set per environment |

Boolean flags always use `false` and `true` for these, so `enabled` alone is the answer.

## Configuration versions

Each environment has its own sequence: 1, 2, 3 and so on. The primary key is `(environment_id, version)`, so a number cannot be used twice. A version holds the complete configuration of the environment:

```json
{
  "schema_version": 1,
  "flags": {
    "payment-timeout": {
      "value_type": "number",
      "enabled": true,
      "value": 60,
      "default_value": 30
    }
  }
}
```

- `schema_version` describes the layout, so an SDK can recognize a format it does not support.
- Archived flags, names and descriptions are left out because evaluation does not need them.
- `change_type` and `flag_key` record what caused the version.
- A trigger rejects `UPDATE`, `DELETE` and `TRUNCATE`, so history is safe even from application bugs.
- A change that leaves the snapshot identical creates no version.

Complete snapshots use more storage than differences would, but any version can be read, and later restored, with a single lookup.

## Concurrent changes

To add a version, the application reads the latest number and adds one. Two simultaneous changes could read the same number, so each change first locks its organization's row:

```text
Change A: lock ─ read v3 ─ write v4 ─ commit
Change B: lock (waits) ···················· read v4 ─ write v5 ─ commit
```

The lock covers the organization, not just the environment, because creating a flag affects every environment. It also ensures that a flag and an environment created at the same moment are connected. Reads never wait, and organizations do not block each other. The cost is that configuration changes within one organization run one at a time.

This prevents corrupted history. It does not warn a user that they are replacing someone else's recent change to the same flag; Phase 5 adds that.

## Tenant isolation

`flag_environment_states` refers to both its flag and its environment together with `organization_id`. The database therefore rejects a flag connected to another organization's environment.

## Other choices

| Choice | Reason |
|---|---|
| UUIDv7 identifiers | Unguessable, and increase over time, which keeps indexes efficient |
| Enums stored as text with a `CHECK` | Simpler to extend than PostgreSQL enum types |
| Flags are archived, not deleted | Preserves history and prevents an old key from returning with a new meaning |
