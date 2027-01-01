# Failure Testing

Which failures are tested automatically, and what must happen. All of these run with the normal test commands and on GitHub. They use real processes and connections: PostgreSQL and Redis are cut off through a proxy, and SDKs talk to a real HTTP server.

[Reliability](architecture/reliability.md) explains the design, and [Performance](performance.md#recovery) has the measured recovery times.

## Backend

In `backend/tests/integration/`:

| Failure | Expected | Test |
|---|---|---|
| PostgreSQL is unavailable | 503; works again without a restart | `test_postgres_outage` |
| PostgreSQL stops answering | New requests give up instead of waiting forever | `test_unresponsive_postgres_does_not_block_requests_forever` |
| Redis is unavailable | Changes are saved and announced later | `test_redis_outage`, `test_events_wait_while_redis_is_down` |
| Both at once | Full recovery | `test_simultaneous_outage` |
| The backend stops before sending an event | The event is sent after the restart | `test_events_survive_a_restart` |
| A message is lost while Redis reconnects | The change is found anyway | `test_change_during_a_redis_disconnection_is_found` |
| Duplicate, old or unreadable messages | Ignored | `test_duplicate_old_and_unreadable_events_are_ignored` |
| Events cannot be sent | The metrics show it | `test_metrics_reveal_events_that_cannot_be_sent` |
| Many people change flags at once | No change is lost, no version skipped | `test_simultaneous_updates_lose_no_change_and_skip_no_version` |
| An API key is revoked while in use | Its open streams end | `test_revoked_key_ends_open_streams` |

## SDK

In `sdk/tests/`:

| Failure | Expected | Test |
|---|---|---|
| The backend is down at the start | Uses the copy on disk | `StartsFromTheCopyWithoutBackend` |
| No copy either | Fallback values; recovers by itself | `RecoversByItselfAfterAFailedStart` |
| The connection is lost | Reconnects soon and finds missed changes | `LostStreamIsOpenedAgainSoon`, `FindsChangeMadeWhileDisconnected` |
| The connection ends between two checks | Noticed at once | `EndBetweenWaitsIsReportedAtOnce` |
| The connection goes silent | Closed, then opened again | `ClosesWhenNothingArrives` |
| A download is cut off or invalid | The old configuration stays, in memory and on disk | `FailedDownloadKeepsExistingConfiguration`, `InvalidDownloadDoesNotReplaceTheCopy` |
| The copy on disk is damaged | Ignored and replaced | `DamagedCopyIsIgnoredAndReplaced` |
| The copy cannot be saved | The update is used anyway | `FailureToSaveDoesNotPreventAnUpdate` |
| The backend keeps failing | Attempts become rarer | `DoesNotFloodAFailingBackend` |
| An older version arrives late | Ignored | `OlderConfigurationNeverReplacesNewer` |
| The application ends during an outage | Ends quickly | `DestructionIsQuickDuringAnOutage` |

## Applications

In `demo/tests/`:

| Failure | Expected | Test |
|---|---|---|
| ConfigMesh is unavailable | Orders continue | `test_orders_need_no_request_and_survive_an_outage` |
| An application restarts during the outage | Uses its saved configuration | `test_restart_during_an_outage_uses_the_saved_configuration` |
| ConfigMesh starts after the application | The application picks it up | `test_configmesh_may_start_after_the_order_service` |
| The new payment gateway fails | Only its users are affected | `test_failing_gateway_affects_only_its_users` |

The [demonstration](demonstration.md) runs an outage and a failing gateway against the real platform and checks the results.

## A defect found this way

While recovery times were being measured, one SDK in a hundred took 23 seconds after an outage of one second. If the connection ended at a certain moment, the SDK noticed that, but then paused until its next regular check instead of reconnecting. It kept its configuration during that time, so it was late but never wrong. The SDK now reports the end at once, and `EndBetweenWaitsIsReportedAtOnce` covers it.

## Not tested

- Full disks and failing disks of the database.
- PostgreSQL or Redis with copies on several computers; ConfigMesh runs on one.
- Long tests over many hours.
