# Feature Evaluation Specification

This defines how ConfigMesh decides whether a user receives a flag. Every implementation must follow it exactly; otherwise the same user could get different answers from different services.

- Python implementation: `backend/app/modules/rollout/`
- C++ implementation: `sdk/src/`
- Shared test data for all implementations: `spec/hash-vectors.json` and `spec/evaluation-cases.json`

Evaluation uses only a [configuration snapshot](database-design.md#configuration-versions), a flag key, an optional user ID and optional user attributes. It needs no database or network access.

## Steps

```mermaid
flowchart TD
    A{Flag in snapshot?} -- no --> NF[FLAG_NOT_FOUND]
    A -- yes --> B{Flag enabled?}
    B -- no --> D[FLAG_DISABLED]
    B -- yes --> C{Does a rule match?}
    C -- "yes, use the first" --> R[Apply the rule's percentage: TARGETING_RULE]
    C -- no --> P[Apply the flag's percentage: PERCENTAGE_ROLLOUT]
```

A user who receives the flag gets `value`; everyone else gets `default_value`. For an unknown flag the value is `null`, and the application should use its own fallback.

- A disabled flag is off for everyone, including users matched by a rule. This makes `enabled` a dependable off switch.
- The first matching rule is final. A user it excludes does not fall through to later rules or to the flag's percentage. A rule with 0% therefore blocks its users.
- Snapshots with `schema_version` 1 have no `rules` or `rollout_percentage`. Treat them as no rules and 100%.

## Percentages and buckets

```text
bucket  = murmur3_32(utf8(flag_key + ":" + user_id)) mod 100
enabled = bucket < rollout_percentage
```

`murmur3_32` is MurmurHash3_x86_32 with seed 0, read as an unsigned 32-bit integer. For example, `new_payment_gateway:user_123` gives bucket 30, so this user is included from 31% upwards.

- **Stable:** a bucket depends only on the flag key and user ID, so it is the same in every environment, service and version.
- **Growing:** raising 5% to 20% keeps buckets 0 to 4 and adds 5 to 19.
- **Independent:** the flag key is part of the hash, so different flags choose different users.
- **Approximate for small groups:** 20% of 100 users is typically between 12 and 28 people. The share approaches 20% as the number of users grows.
- **Exact:** user IDs are hashed as they are. `User_1`, `user_1` and `user_1` with a trailing space are three users.

If the user ID is missing or empty, there is no bucket. 0% and 100% still work; any other percentage gives "not enabled" with the reason `USER_ID_REQUIRED`.

**Never change the algorithm.** It would move users in and out of every running rollout.

| Alternative | Why not |
|---|---|
| Random choice, stored per user | Needs storage and a lookup for every evaluation |
| Python's `hash()` | Differs between processes and does not exist in C++ |
| SHA-256 | Works, but C++ would need a library or much more code, and its security is not needed here |
| 0.1% steps | Finer control, but the project specifies whole percentages |

## Targeting rules

```json
{
  "key": "india-adults-or-pro",
  "condition": {
    "all": [
      {"attribute": "country", "operator": "equals", "value": "IN"},
      {"any": [
        {"attribute": "age", "operator": "greater_than_or_equal", "value": 18},
        {"attribute": "plan", "operator": "in", "value": ["pro", "team"]}
      ]}
    ]
  },
  "rollout_percentage": 50
}
```

`all` means AND, `any` means OR, and they can be nested. The attribute `user_id` refers to the user ID, so specific users can be targeted with `in`.

| Operator | Matches when the user's attribute |
|---|---|
| `equals`, `not_equals` | equals the value, or does not |
| `in`, `not_in` | equals one of the listed values, or none of them |
| `contains` | is a list that includes the value |
| `greater_than`, `greater_than_or_equal`, `less_than`, `less_than_or_equal` | is a number that compares accordingly |

Comparison rules:

- **A missing attribute never matches**, even with `not_equals` or `not_in`. A rule for "not in India" must not include users whose country is unknown.
- Types are never converted: `"18"`, `18` and `true` are all different. `18` and `18.0` are equal.
- Text is compared exactly, including upper and lower case.
- A list is not equal to any single value.

Limits: 50 rules per flag and environment, 64 KiB in total, 5 levels of nesting, 50 conditions per group and 1,000 values per list.

## Reasons

| Reason | Meaning |
|---|---|
| `FLAG_NOT_FOUND` | The flag does not exist or is archived |
| `FLAG_DISABLED` | The flag is off in this environment |
| `TARGETING_RULE` | The rule named by `rule_key` decided |
| `PERCENTAGE_ROLLOUT` | No rule matched; the flag's percentage decided |
| `USER_ID_REQUIRED` | A partial rollout needs a user ID, and none was given |

The reason names the step that decided, not the outcome. `PERCENTAGE_ROLLOUT` appears with both `enabled: true` and `enabled: false`; compare `bucket` with `rollout_percentage` to see why.
