# Reliability and Recovery

This page explains how ConfigMesh behaves during failures, how it prevents lost edits, and how to undo a change. [Configuration Distribution](distribution.md) covers how changes travel.

## Failures

| Failure | What happens | Recovery |
|---|---|---|
| ConfigMesh is unavailable | Applications keep evaluating with the configuration in memory | The SDK reconnects by itself |
| An application starts while ConfigMesh is unavailable | The SDK uses its copy on disk, if `cache_directory` is set; otherwise fallback values | The first successful download replaces the copy |
| The SDK loses its connection | As above | A new connection starts with the current version, so missed changes are noticed |
| A download fails, is cut off or is not understood | It is discarded completely | The SDK tries again |
| Redis is unavailable | Changes are saved; their events wait in PostgreSQL | Events are sent when Redis returns |
| PostgreSQL is unavailable | The API answers 503 and changes nothing; open SDK connections stay open | Requests work again without a restart |
| Repeated, late or reordered events | Ignored, because the version is not higher | Not needed |

## The SDK's last-known-good configuration

The configuration in memory is replaced only by a complete, valid, newer one. Evaluations never wait for the network.

With `cache_directory` set, each downloaded configuration is also saved to a file:

- **Written in one step.** The SDK writes a temporary file and then renames it. After a crash the file holds the old or the new configuration, never a part.
- **Private.** Only the user running the application can read it. It is not encrypted.
- **Separate.** Each environment has its own file, and several processes can share the directory.
- **Temporary authority.** The first successful download replaces the copy *whatever its version*. If PostgreSQL is restored from an older backup, version numbers go back; restarting an application is then enough to load the restored configuration.

The copy is off by default, because the SDK cannot know a suitable place, and configurations may be sensitive.

### Reconnecting

After a failure the SDK pauses for up to 0.5 seconds, then up to 1, 2, 4 and so on, to a limit of 30. Half of each pause is random. Without that, all applications disconnected by one failure would return at the same moment and could overload the backend while it starts.

## Preventing lost edits

Suppose Ana and Ben both open a flag at 5%. Ana saves 20%, then Ben saves 50%. Without protection, Ana's change disappears and nobody is told.

Each flag, and each flag's state in an environment, therefore has a `revision` that increases with every change. An edit must include the revision it is based on:

```text
Ana: read revision 3 ─ save (expects 3) ─ 200, now revision 4
Ben: read revision 3 ─ save (expects 3) ─ 409: load it again
```

This is called *optimistic* concurrency control: nobody is locked out while editing, and a clash is detected when saving.

| Choice | Reason |
|---|---|
| The revision is required | If it were optional, forgetting it would silently overwrite again |
| One revision per flag and environment, not the environment's version | Edits of different flags do not clash |
| The organization lock remains | It keeps version numbers in order, and makes check and save one step |

Renaming an organization or environment and archiving a flag are not checked: there is no other edit that they could silently undo.

## Rollback

```json
POST /api/v1/organizations/{org}/environments/production/rollback
{"version": 4, "expected_version": 5}

{"version": 6, "restored_version": 4, "differences": []}
```

A rollback copies the flag states of version 4 into a **new** version, 6. Versions 4 and 5 stay unchanged, so a rollback can itself be rolled back. It reaches applications like any other change.

`expected_version` is the environment's version when you decided. If someone has changed the environment since, the answer is 409, so that you do not undo a change you have not seen.

A rollback affects one environment. Some properties belong to all environments, so it leaves them alone and lists them in `differences`:

| `reason` | Meaning |
|---|---|
| `created_later` | The flag did not exist in that version. It is now disabled |
| `archived` | The flag has been archived since. It stays archived |
| `default_value_changed` | The flag has a different default value now. It is kept |

If the states are already the same, no version is created, and `version` is the current one.

## Limits

- If PostgreSQL accepts connections but stops answering, for example because its machine is frozen, requests that already have a connection wait until it answers. New connections give up after 5 seconds.
- During a long outage an SDK may need up to 30 seconds to notice that ConfigMesh has returned.
- After PostgreSQL is restored from an older backup, applications must be restarted.
- If the disk is full, the SDK keeps running without saving a copy and does not report it.
