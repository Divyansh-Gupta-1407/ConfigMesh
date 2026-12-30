import asyncio
from uuid import uuid4

import pytest

from app.modules.distribution.hub import Hub, Subscription


async def next_version(subscription: Subscription) -> int | None:
    """Return the next version, or None if there is nothing new."""
    try:
        async with asyncio.timeout(0.01):
            return await subscription.next_version()
    except TimeoutError:
        return None


def test_duplicate_and_older_versions_are_ignored() -> None:
    async def scenario() -> None:
        hub, environment = Hub(), uuid4()
        with hub.subscribe(environment, uuid4()) as subscription:
            received = []
            for version in (3, 3, 2, 4, 1):
                hub.announce(environment, version)
                received.append(await next_version(subscription))
            assert received == [3, None, None, 4, None]

            # Someone who connects now must not be told the older version either.
            with hub.subscribe(environment, uuid4()) as late:
                assert await next_version(late) == 4

    asyncio.run(scenario())


def test_slow_subscriber_skips_to_the_newest_version() -> None:
    async def scenario() -> None:
        hub, environment = Hub(), uuid4()
        with hub.subscribe(environment, uuid4()) as subscription:
            for version in range(1, 1001):
                hub.announce(environment, version)
            assert await next_version(subscription) == 1000
            assert await next_version(subscription) is None

    asyncio.run(scenario())


def test_every_subscriber_of_only_that_environment_is_told() -> None:
    async def scenario() -> None:
        hub, environment, other = Hub(), uuid4(), uuid4()
        with (
            hub.subscribe(environment, uuid4()) as first,
            hub.subscribe(environment, uuid4()) as second,
            hub.subscribe(other, uuid4()) as unrelated,
        ):
            waiting = asyncio.create_task(first.next_version())
            await asyncio.sleep(0)
            hub.announce(environment, 5)
            assert await waiting == 5
            assert await next_version(second) == 5
            assert await next_version(unrelated) is None

            with hub.subscribe(environment, uuid4()) as late:
                assert await next_version(late) == 5

    asyncio.run(scenario())


def test_environments_are_forgotten_without_subscribers() -> None:
    hub, environment = Hub(), uuid4()
    with pytest.raises(RuntimeError), hub.subscribe(environment, uuid4()):
        assert hub.watched_environments() == [environment]
        raise RuntimeError
    assert hub.watched_environments() == []
    hub.announce(environment, 1)
    assert hub.watched_environments() == []


def test_closing_ends_only_connections_with_these_keys() -> None:
    async def scenario() -> None:
        hub, environment, revoked, valid = Hub(), uuid4(), uuid4(), uuid4()
        with (
            hub.subscribe(environment, revoked) as ended,
            hub.subscribe(environment, valid) as open_,
        ):
            assert hub.api_key_ids() == {revoked, valid}
            waiting = asyncio.create_task(ended.next_version())
            await asyncio.sleep(0)
            hub.close_subscriptions([revoked])
            assert await waiting is None
            hub.announce(environment, 1)
            assert await next_version(open_) == 1

    asyncio.run(scenario())
