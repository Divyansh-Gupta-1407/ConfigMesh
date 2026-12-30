"""Tells the SDK connections of this backend instance about new versions."""

import asyncio
import uuid
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime


class _Watched:
    def __init__(self) -> None:
        self.version = 0
        self.subscriptions: set[Subscription] = set()


class Subscription:
    """One connected SDK."""

    def __init__(self, watched: _Watched, api_key_id: uuid.UUID) -> None:
        self._watched = watched
        self.api_key_id = api_key_id
        self.closed = False
        self._seen = 0
        self.id = uuid.uuid4()
        self.connected_at = datetime.now(UTC)
        self.changed = asyncio.Event()

    @property
    def announced_version(self) -> int:
        """The newest version this subscriber was told about; 0 before the first."""
        return self._seen

    async def next_version(self) -> int | None:
        """Wait for a version this subscriber has not seen.

        A slow subscriber skips to the newest version, so nothing queues up for it.
        Returns None once the subscription has been closed.
        """
        while not self.closed and self._watched.version <= self._seen:
            self.changed.clear()
            await self.changed.wait()
        if self.closed:
            return None
        self._seen = self._watched.version
        return self._seen


class Hub:
    """Knows the newest version of each environment that has a connected SDK.

    Must only be used from the event loop, which is why it needs no locks.
    """

    def __init__(self) -> None:
        self._environments: dict[uuid.UUID, _Watched] = {}

    @contextmanager
    def subscribe(self, environment_id: uuid.UUID, api_key_id: uuid.UUID) -> Iterator[Subscription]:
        watched = self._environments.setdefault(environment_id, _Watched())
        subscription = Subscription(watched, api_key_id)
        watched.subscriptions.add(subscription)
        try:
            yield subscription
        finally:
            watched.subscriptions.discard(subscription)
            if not watched.subscriptions:
                del self._environments[environment_id]

    def announce(self, environment_id: uuid.UUID, version: int) -> None:
        """Pass on a version. Ignores duplicates, older versions and unwatched environments."""
        watched = self._environments.get(environment_id)
        if watched is None or version <= watched.version:
            return
        watched.version = version
        for subscription in watched.subscriptions:
            subscription.changed.set()

    def close_subscriptions(self, api_key_ids: Collection[uuid.UUID]) -> None:
        """End the connections that were opened with these keys."""
        for watched in self._environments.values():
            for subscription in watched.subscriptions:
                if subscription.api_key_id in api_key_ids:
                    subscription.closed = True
                    subscription.changed.set()

    def api_key_ids(self) -> set[uuid.UUID]:
        return {
            subscription.api_key_id
            for watched in self._environments.values()
            for subscription in watched.subscriptions
        }

    def subscriptions(self) -> list[tuple[uuid.UUID, Subscription]]:
        """Every open connection with its environment."""
        return [
            (environment_id, subscription)
            for environment_id, watched in self._environments.items()
            for subscription in watched.subscriptions
        ]

    def watched_environments(self) -> list[uuid.UUID]:
        return list(self._environments)
