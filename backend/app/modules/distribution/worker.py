"""Background work that every backend instance runs beside its API."""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import redis.asyncio
import redis.asyncio.retry
from pydantic import ValidationError
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.metrics import Metrics
from app.modules.configuration.versions import get_latest_version_numbers
from app.modules.distribution.connections import Connection, save_connections
from app.modules.distribution.events import ConfigurationUpdated
from app.modules.distribution.hub import Hub
from app.modules.distribution.outbox import (
    BATCH_SIZE,
    CHANNEL,
    describe,
    measure_pending,
    publish_pending,
)
from app.modules.identity.api_keys import find_revoked

logger = logging.getLogger(__name__)

MAX_RETRY_SECONDS = 5.0


@asynccontextmanager
async def distribution(
    settings: Settings, factory: sessionmaker[Session], hub: Hub, metrics: Metrics
) -> AsyncIterator[None]:
    """Run the background work until the block ends."""
    worker = _Worker(settings, factory, hub, metrics)
    tasks = [
        asyncio.create_task(_keep_running(step, metrics))
        for step in (
            worker.publish,
            worker.listen,
            worker.reconcile,
            worker.report,
            worker.measure,
        )
    ]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        worker.close()


async def _keep_running(step: Callable[[], Awaitable[None]], metrics: Metrics) -> None:
    """Repeat a step forever. A failure delays it but never ends it."""
    name = step.__name__
    delay = 0.0
    while True:
        try:
            await step()
            if delay:
                logger.info("Distribution step '%s' works again", name)
            delay = 0.0
        except Exception as error:
            metrics.background_failures.labels(name).inc()
            if not delay:  # Report an outage once, not at every attempt.
                expected = isinstance(error, RedisError | OperationalError | OSError)
                logger.warning(
                    "Distribution step '%s' failed and will be retried: %s",
                    *(name, type(error).__name__),
                    exc_info=None if expected else error,
                )
            delay = min(max(delay * 2, 0.25), MAX_RETRY_SECONDS)
            await asyncio.sleep(delay)


class _Worker:
    def __init__(
        self, settings: Settings, factory: sessionmaker[Session], hub: Hub, metrics: Metrics
    ) -> None:
        self._settings = settings
        self._factory = factory
        self._hub = hub
        self._metrics = metrics
        self._reported: dict[uuid.UUID, Connection] = {}
        self._redis = Redis.from_url(str(settings.redis_url), socket_timeout=2)

    def close(self) -> None:
        self._redis.close()

    async def publish(self) -> None:
        """Send waiting outbox events to Redis."""
        sent = await asyncio.to_thread(publish_pending, self._factory, self._redis)
        self._metrics.events_published.inc(sent)
        if sent < BATCH_SIZE:
            await asyncio.sleep(self._settings.outbox_poll_seconds)

    async def listen(self) -> None:
        """Receive events from all instances, this one included, until the connection fails."""
        # By default the client reconnects silently, which would hide lost messages.
        client = redis.asyncio.Redis.from_url(
            str(self._settings.redis_url),
            retry=redis.asyncio.retry.Retry(NoBackoff(), 0),
            health_check_interval=10,
        )
        async with client, client.pubsub() as pubsub:
            await pubsub.subscribe(CHANNEL)
            # Events may have been missed while there was no subscription.
            await self._check_versions()
            while True:
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if message is not None:
                    self._receive(message["data"])

    async def reconcile(self) -> None:
        """Regularly compare with PostgreSQL: lost events and revoked API keys."""
        await asyncio.sleep(self._settings.reconcile_seconds)
        await self._check_versions()
        await self._check_api_keys()

    async def report(self) -> None:
        """Tell the dashboard, through Redis, which SDKs are connected to this instance."""
        open_now = {
            subscription.id: Connection(
                environment_id=environment_id,
                id=subscription.id,
                api_key_id=subscription.api_key_id,
                connected_at=subscription.connected_at,
                version=subscription.announced_version,
            )
            for environment_id, subscription in self._hub.subscriptions()
        }
        ended = [item for id_, item in self._reported.items() if id_ not in open_now]
        await asyncio.to_thread(save_connections, self._redis, list(open_now.values()), ended)
        self._reported = open_now
        await asyncio.sleep(self._settings.report_seconds)

    async def measure(self) -> None:
        """Notice events that wait too long, for example because Redis is unavailable."""

        def read() -> tuple[int, float]:
            with self._factory() as session:
                return measure_pending(session)

        count, seconds = await asyncio.to_thread(read)
        self._metrics.outbox_pending.set(count)
        self._metrics.outbox_oldest_seconds.set(seconds)
        await asyncio.sleep(self._settings.report_seconds)

    async def _check_api_keys(self) -> None:
        api_key_ids = self._hub.api_key_ids()
        if not api_key_ids:
            return

        def read() -> Sequence[uuid.UUID]:
            with self._factory() as session:
                return find_revoked(session, api_key_ids)

        self._hub.close_subscriptions(await asyncio.to_thread(read))

    async def _check_versions(self) -> None:
        environment_ids = self._hub.watched_environments()
        if not environment_ids:
            return

        def read() -> dict[uuid.UUID, int]:
            with self._factory() as session:
                return get_latest_version_numbers(session, environment_ids)

        for environment_id, version in (await asyncio.to_thread(read)).items():
            self._hub.announce(environment_id, version)

    def _receive(self, data: bytes) -> None:
        try:
            event = ConfigurationUpdated.model_validate_json(data)
        except ValidationError:
            logger.warning("Ignored an event that could not be read")
            return
        delay = (datetime.now(UTC) - event.timestamp).total_seconds()
        self._metrics.events_received.inc()
        self._metrics.event_delay_seconds.observe(max(delay, 0))
        logger.info("Received event", extra=describe(event))
        self._hub.announce(event.environment_id, event.version)
