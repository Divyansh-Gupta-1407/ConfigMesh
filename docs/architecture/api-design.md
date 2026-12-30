# API Design

With the server running, interactive documentation is at <http://127.0.0.1:8000/docs> and the OpenAPI document is at `/openapi.json`. Both are generated from the code. This page explains the conventions.

> **There is no authentication until Phase 6.** Anyone who can reach the API can read and change everything. Keep it bound to `127.0.0.1`.

## Endpoints

Paths start with `/api/v1/organizations`. `{org}` is an organization's UUID; `{env}` and `{flag}` are keys such as `production` and `new_payment_gateway`.

| Method and path | Purpose |
|---|---|
| `POST /`, `GET /` (without the trailing slash) | Create or list organizations |
| `GET`, `PATCH /{org}` | Read or rename an organization |
| `POST`, `GET /{org}/environments` | Create or list environments |
| `GET`, `PATCH /{org}/environments/{env}` | Read or rename an environment |
| `POST`, `GET /{org}/flags` | Create or list flags (`?include_archived=true`) |
| `GET`, `PATCH`, `DELETE /{org}/flags/{flag}` | Read, update or archive a flag |
| `GET /{org}/environments/{env}/flags` | List flag states in an environment |
| `GET`, `PATCH /{org}/environments/{env}/flags/{flag}` | Read or change one flag's state |
| `POST /{org}/environments/{env}/evaluate` | Evaluate a flag for a user and explain the result |
| `GET /{org}/environments/{env}/configuration` | Latest version with its snapshot; used by the SDK |
| `GET /{org}/environments/{env}/events` | Announces new versions while the connection stays open; used by the SDK |
| `POST /{org}/environments/{env}/rollback` | Restore an earlier version as a new one |
| `GET /{org}/environments/{env}/versions` | Version history, newest first, without snapshots |
| `GET /{org}/environments/{env}/versions/{number}` | One version with its snapshot |

`GET /health` reports that the process is running. It does not check the database.

## Conventions

- **Keys** start with a lowercase letter and contain lowercase letters, digits, `_` and `-`, up to 100 characters. They cannot be changed.
- **PATCH** changes only the fields sent. `null` and unknown fields are rejected.
- **Editing a flag or its state** requires `expected_revision`: the `revision` you received when reading it. If it has changed since, the answer is 409. See [Reliability](reliability.md#preventing-lost-edits).
- **Lists** return `{"items": [...], "total": n}` and accept `limit` (1 to 100, default 50) and `offset`.
- **DELETE** on a flag archives it. Repeating the request also returns 204.
- Organizations and environments cannot be deleted.

## Flags

```json
POST /api/v1/organizations/{org}/flags
{"key": "payment-timeout", "name": "Payment timeout", "value_type": "number", "default_value": 30}

PATCH /api/v1/organizations/{org}/environments/production/flags/payment-timeout
{"expected_revision": 1, "enabled": true, "value": 60}
```

`value_type` defaults to `boolean`. `default_value` is required for every other type. A new flag is disabled in every environment, with a rollout of 100% and no rules, so enabling it reaches everyone.

To start small, set the percentage when enabling the flag. `rules` replaces the complete list:

```json
PATCH /api/v1/organizations/{org}/environments/production/flags/new_payment_gateway
{
  "expected_revision": 1,
  "enabled": true,
  "rollout_percentage": 5,
  "rules": [
    {
      "key": "beta-testers",
      "condition": {"attribute": "groups", "operator": "contains", "value": "beta"},
      "rollout_percentage": 100
    }
  ]
}
```

Values are limited to what PostgreSQL, Python, C++ and JavaScript all represent identically:

- At most 32 KiB, and 20 levels of nesting.
- Numbers within ±(2^53 − 1); no `NaN` or infinity.
- No NUL characters or incomplete Unicode characters.

## Evaluation

```json
POST /api/v1/organizations/{org}/environments/production/evaluate
{"flag_key": "new_payment_gateway", "user_id": "user_123", "attributes": {"country": "IN"}}

{
  "flag_key": "new_payment_gateway",
  "enabled": false,
  "value": false,
  "reason": "PERCENTAGE_ROLLOUT",
  "bucket": 30,
  "rollout_percentage": 5,
  "rule_key": null,
  "config_version": 3
}
```

This endpoint is for testing and troubleshooting. It reads the database on every call, so applications should use the [SDK](../../sdk/README.md) instead, which evaluates locally. An unknown flag returns 200 with the reason `FLAG_NOT_FOUND`, as the SDK will. See [Feature Evaluation](evaluation.md) for the rules and reasons.

## Rollback

`POST …/rollback` with `{"version": 4, "expected_version": 5}` publishes the flag states of version 4 as a new version. See [Reliability](reliability.md#rollback) for what it does not restore.

## Following changes

`GET …/configuration` returns the version number as its `ETag`. Send it back to download only if there is something newer; otherwise the answer is 304 without a body:

```
If-None-Match: "7"
```

`GET …/events` is a stream of [Server-Sent Events](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events). It sends the current version immediately, then each newer one, and a comment every 15 seconds to show that the connection works:

```
event: configuration_updated
id: 8
data: {"version": 8}

: heartbeat
```

A slow client receives only the newest version. Try it with `curl -N`; the page at `/docs` cannot display a response that never ends. See [Configuration Distribution](distribution.md).

## Statuses and errors

| Status | Meaning |
|---|---|
| 304 | The client already has the latest configuration |
| 400 | The body cannot be parsed |
| 404 | Not found in this organization |
| 409 | The key is taken, the flag is archived, or someone else changed the item first |
| 422 | Validation failed |
| 503 | The database is unavailable |

`detail` is a message, except for 422, where it is a list of problems:

```json
{"detail": [{"type": "invalid_value", "loc": ["body", "value"], "msg": "must be a number"}]}
```

Rejected input is not repeated in the response, because it may be sensitive.
