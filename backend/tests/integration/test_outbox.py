from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

import pytest
from redis import Redis
from redis.exceptions import ConnectionError
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.modules.distribution.events import ConfigurationUpdated
from app.modules.distribution.models import OutboxEvent
from app.modules.distribution.outbox import CHANNEL, publish_pending
from tests.integration.conftest import Tenant

UNREACHABLE = "redis://127.0.0.1:1"


@pytest.fixture
def factory(engine: Engine) -> sessionmaker[Session]:
    """Sessions for an outbox without events left over from other tests."""
    factory = sessionmaker(engine)
    with factory.begin() as session:
        session.execute(update(OutboxEvent).values(published_at=datetime.now(UTC)))
    return factory


@pytest.fixture
def redis(settings: Settings) -> Iterator[Redis]:
    with Redis.from_url(str(settings.redis_url)) as redis:
        yield redis


def pending(factory: sessionmaker[Session]) -> list[dict[str, Any]]:
    with factory() as session:
        statement = select(OutboxEvent).where(OutboxEvent.published_at.is_(None))
        return [event.payload for event in session.scalars(statement.order_by(OutboxEvent.id))]


def test_each_new_version_has_one_event(factory: sessionmaker[Session], tenant: Tenant) -> None:
    production = tenant.add_environment("production")
    tenant.add_environment("staging")
    tenant.add_flag("flag")
    tenant.patch("/environments/production/flags/flag", {"enabled": True})

    events = pending(factory)
    assert [(event["environment"], event["version"], event["flag_key"]) for event in events] == [
        ("production", 1, None),
        ("staging", 1, None),
        *sorted([("production", 2, "flag"), ("staging", 2, "flag")]),
        ("production", 3, "flag"),
    ]
    last = ConfigurationUpdated.model_validate(events[-1])
    assert last.event_type == "CONFIGURATION_UPDATED"
    assert last.organization_id == UUID(tenant.id)
    assert last.environment_id == UUID(production["id"])


def test_failed_and_ineffective_changes_have_no_event(
    factory: sessionmaker[Session], tenant: Tenant
) -> None:
    tenant.add_environment("production")
    tenant.add_flag("flag")
    before = pending(factory)
    tenant.patch("/environments/production/flags/flag", {"enabled": False})
    tenant.patch("/environments/production/flags/flag", {"enabled": True, "rules": [{}]}, 422)
    tenant.post("/flags", {"key": "flag", "name": "Duplicate"}, 409)
    assert pending(factory) == before


def test_publishing_sends_events_and_marks_them(
    factory: sessionmaker[Session], redis: Redis, tenant: Tenant
) -> None:
    environment_id = UUID(tenant.add_environment("production")["id"])
    with redis.pubsub(ignore_subscribe_messages=True) as pubsub:
        pubsub.subscribe(CHANNEL)
        pubsub.get_message(timeout=2)  # The confirmation of the subscription.
        assert publish_pending(factory, redis) == 1
        message = pubsub.get_message(timeout=2)
    assert message is not None
    event = ConfigurationUpdated.model_validate_json(message["data"])
    assert (event.environment_id, event.version) == (environment_id, 1)
    assert pending(factory) == []
    assert publish_pending(factory, redis) == 0


def test_events_wait_while_redis_is_down(
    factory: sessionmaker[Session], redis: Redis, tenant: Tenant
) -> None:
    tenant.add_environment("production")
    with pytest.raises(ConnectionError), Redis.from_url(UNREACHABLE) as unreachable:
        publish_pending(factory, unreachable)
    assert len(pending(factory)) == 1
    assert publish_pending(factory, redis) == 1


def test_several_publishers_share_the_work(
    factory: sessionmaker[Session], redis: Redis, tenant: Tenant
) -> None:
    environment_id = UUID(tenant.add_environment("production")["id"])
    with factory.begin() as session:
        payload = session.scalars(
            select(OutboxEvent.payload).where(OutboxEvent.environment_id == environment_id)
        ).one()
        for _ in range(499):
            session.add(
                OutboxEvent(
                    id=uuid7(),
                    environment_id=environment_id,
                    event_type="CONFIGURATION_UPDATED",
                    payload=payload,
                )
            )

    def publish_everything(_: int) -> int:
        total = 0
        while sent := publish_pending(factory, redis):
            total += sent
        return total

    with ThreadPoolExecutor(4) as executor:
        assert sum(executor.map(publish_everything, range(4))) == 500
    assert pending(factory) == []
