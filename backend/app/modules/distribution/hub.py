"""Tells the SDK connections of this backend instance about new versions."""

import asyncio
import uuid
from collections.abc import Iterator
from contextlib import contextmanager


class _Watched:
    def __init__(self) -> None:
        self.version = 0
        self.subscriptions: set[Subscription] = set()


class Subscription:
    """One connected SDK."""

    def __init__(self, watched: _Watched) -> None:
        self._watched = watched
        self._seen = 0
        self.changed = asyncio.Event()

    async def next_version(self) -> int:
        """Wait for a version this subscriber has not seen.

        A slow subscriber skips to the newest version, so nothing queues up for it.
        """
        while self._watched.version <= self._seen:
            self.changed.clear()
            await self.changed.wait()
        self._seen = self._watched.version
        return self._seen


class Hub:
    """Knows the newest version of each environment that has a connected SDK.

    Must only be used from the event loop, which is why it needs no locks.
    """

    def __init__(self) -> None:
        self._environments: dict[uuid.UUID, _Watched] = {}

    @contextmanager
    def subscribe(self, environment_id: uuid.UUID) -> Iterator[Subscription]:
        watched = self._environments.setdefault(environment_id, _Watched())
        subscription = Subscription(watched)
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

    def watched_environments(self) -> list[uuid.UUID]:
        return list(self._environments)
