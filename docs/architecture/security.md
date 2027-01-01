# Security

This page explains who can access ConfigMesh, what they may do, and how secrets are stored.

## Two kinds of callers

| Caller | Proves its identity with | May use |
|---|---|---|
| A person | A session token (`cms_…`), received after logging in | Everything except `/api/v1/sdk` |
| An application, through the SDK | An API key (`cmk_…`) | Only `/api/v1/sdk`, and only one environment |

Both are sent as `Authorization: Bearer …`, except by the [dashboard](#the-dashboards-login). A stolen API key can therefore read one environment's configuration, but never change anything.

## Roles

A person has one role in each organization. Each role includes everything above it in this table:

| Role | Can additionally |
|---|---|
| Viewer | See flags, configurations and version history; evaluate flags |
| Developer | Create and edit flags; change flag states, unless a protected environment is affected |
| Release Manager | Make changes that affect protected environments; roll back |
| Organization Administrator | Manage environments, members and API keys; rename the organization; read its audit log |

A **Platform Administrator** may do everything in every organization. Only they create organizations and user accounts. This is a property of the user, not a role in an organization.

### Protected environments

Developers need freedom in development and staging, but not every developer should be able to change production. An Organization Administrator can therefore mark an environment as protected:

```json
PATCH /api/v1/organizations/{org}/environments/production
{"protected": true}
```

One rule follows: **a change that affects a protected environment needs a Release Manager.** Default values and archiving affect every environment, so they need one as soon as any environment is protected. New environments are not protected unless you say so.

### How it is enforced

- Every endpoint declares the permission it needs, in [access.py](../../backend/app/modules/identity/access.py). A test goes through all endpoints and fails if one accepts a caller without a valid token.
- An outsider gets 404 for an organization, exactly as if it did not exist. A member without the permission gets 403.
- Roles are read from the database for each request, so changes apply immediately.

## Accounts and login

1. A Platform Administrator creates the account and receives a one-time token, valid for 72 hours.
2. The user chooses a password with it. Administrators never know passwords.
3. An Organization Administrator adds the user to the organization by email.

The first Platform Administrator is created on the server, with `python -m app.cli create-administrator`. `reset-password` there helps if nobody can log in anymore.

| Topic | Choice | Reason |
|---|---|---|
| Passwords | Argon2id, at least 12 characters | Slow and memory-hungry, so stolen hashes are expensive to guess |
| Sessions | Random tokens in the database, for 12 hours | Can be ended at once. Signed tokens (JWT) stay valid until they expire, unless every request checks a list anyway |
| Token storage | SHA-256 hashes only | Reading the database does not reveal a usable token |
| Guessing | 10 attempts in 15 minutes per account and address; 100 per account | The first limit does not lock out the owner; the second stops an attacker with many addresses |
| Wrong email or password | The same answer, after the same time | Does not reveal which accounts exist |
| Accounts created only by Platform Administrators | | Without checking emails, anyone else could claim a stranger's address and wait for another organization to invite it |

Changing or resetting a password and disabling an account end the user's sessions.

## The dashboard's login

A web page has to keep the session token somewhere. Anything that scripts can read could be stolen by a malicious script, so the dashboard logs in with `"cookie": true`. The backend then puts the token into a cookie and leaves it out of the answer.

| Protection | Against |
|---|---|
| `HttpOnly` | Scripts reading the token |
| `SameSite=Strict` | Browsers sending the cookie with requests from other websites |
| The header `X-ConfigMesh-Dashboard`, without which the cookie is ignored | The same, independently. Another website can add a header only if the server allows it (CORS), which ConfigMesh does not |
| `Secure`, in staging and production | Sending the cookie without HTTPS |

Never enable CORS for this API without reconsidering this. A malicious script inside the dashboard itself could still act as the user while the page is open.

## API keys

A key looks like `cmk_<id>_<secret>`. The id is public and appears in lists and logs. The complete key is shown once, when it is created, and only its hash is stored.

To replace a key, create a new one, update the application, then revoke the old one. A revoked key is refused immediately; connections that are already open end at the backend's next check, within 30 seconds by default. The application keeps its last configuration.

## Sensitive values

A flag created with `"sensitive": true` has its values protected:

- **Encrypted in PostgreSQL**, including in version history, with a key that is not in the database.
- **Never shown** by the management API or the audit log. They appear as `null` or `(hidden)`, even to administrators.
- **Delivered** only to SDKs with a key for that environment.

This cannot be changed after creation, and boolean flags cannot be sensitive. It needs a key in the server's settings:

```bash
python -m app.cli new-key      # put the result into CONFIGMESH_ENCRYPTION_KEYS
```

**Do not lose this key**: without it, SDKs get no configuration from environments with sensitive flags. To rotate it, put a new key in front, separated by a comma, and keep the old one. Saved versions are permanent, so old keys remain necessary.

ConfigMesh is not a replacement for a secrets manager. Applications hold the values in memory, and in the SDK's file if `cache_directory` is set.

## Audit log

Every change is recorded with its time, actor, and old and new values. The entry is saved in the same transaction, so there is no change without an entry. A database trigger rejects edits and deletions.

- `GET /organizations/{org}/audit-log` for Organization Administrators.
- `GET /audit-log` for Platform Administrators; includes accounts and logins.

Failed logins appear only in the server's log.

## Containers

In [Docker](../deployment/local.md), only the backend can reach the databases, unless `compose.dev.yaml` opens them to your own computer. Applications run without root rights, and no image contains a secret. The dashboard's nginx also sends a Content Security Policy: browsers run only the dashboard's own scripts, and other websites cannot show it in a frame.

## Limits

- **HTTPS is not built in.** Outside your own machine, put a proxy with HTTPS in front; otherwise passwords and keys can be read on the way.
- Behind a proxy, all users share one address unless uvicorn is told to trust the proxy (`--forwarded-allow-ips` or `FORWARDED_ALLOW_IPS`). The stricter login limit then applies to each account as a whole.
- If Redis is unavailable, login attempts are not limited.
- ConfigMesh sends no email. Administrators pass on one-time tokens themselves.
- There is no two-factor login, single sign-on, or check for commonly used passwords.
- `/metrics` needs no login. It names no customers, but shows how busy the platform is.
- API keys do not expire, and their last use is not recorded.
- Someone with full control over the database can remove the trigger that protects the audit log.
