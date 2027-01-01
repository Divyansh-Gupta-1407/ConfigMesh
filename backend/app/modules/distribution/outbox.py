"""Transactional outbox: events are saved with the change and sent afterwards.

Sending directly to Redis could fail after the change was saved, or announce a
change that was then rolled back. A row in the same transaction can do neither.
"""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from redis import Redis
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.logs import details, request_id
from app.modules.distribution.events import CONFIGURATION_UPDATED, ConfigurationUpdated
from app.modules.distribution.models import OutboxEvent

logger = logging.getLogger(__name__)

# Pub/Sub channels are shared by all databases of a Redis server, hence the prefix.
CHANNEL = "configmesh:configuration-updated"
BATCH_SIZE = 100


def record_configuration_updated(
    session: Session,
    *,
    organization_id: uuid.UUID,
    environment_id: uuid.UUID,
    environment: str,
    flag_key: str | None,
    version: int,
) -> None:
    """Add an event to the caller's transaction."""
    event = ConfigurationUpdated(
        event_id=uuid.uuid7(),
        event_type=CONFIGURATION_UPDATED,
        organization_id=organization_id,
        environment_id=environment_id,
        environment=environment,
        flag_key=flag_key,
        version=version,
        timestamp=datetime.now(UTC),
        request_id=request_id.get(),
    )
    session.add(
        OutboxEvent(
            id=event.event_id,
            environment_id=environment_id,
            event_type=event.event_type,
            payload=event.model_dump(mode="json"),
        )
    )


def publish_pending(factory: sessionmaker[Session], redis: Redis) -> int:
    """Send one batch of waiting events and return how many were sent.

    If Redis fails, the transaction rolls back and the events stay in the outbox. If
    the process stops after sending but before committing, they are sent again:
    delivery to Redis is "at least once".
    """
    sent = []
    with factory.begin() as session:
        events = session.scalars(
            select(OutboxEvent)
            .where(OutboxEvent.published_at.is_(None))
            .order_by(OutboxEvent.id)
            .limit(BATCH_SIZE)
            # Several backend instances may publish; each takes different rows.
            .with_for_update(skip_locked=True)
        ).all()
        for event in events:
            message = ConfigurationUpdated.model_validate(event.payload)
            redis.publish(CHANNEL, message.model_dump_json())
            event.published_at = datetime.now(UTC)
            sent.append(message)
    for message in sent:
        logger.info("Sent event", extra=describe(message))
    return len(sent)


def measure_pending(session: Session) -> tuple[int, float]:
    """Return how many events are waiting, and for how many seconds the oldest has."""
    age = func.extract("epoch", func.now() - func.min(OutboxEvent.created_at))
    statement = select(func.count(), age).where(OutboxEvent.published_at.is_(None))
    count, seconds = session.execute(statement).one()
    return count, float(seconds or 0)


def describe(event: ConfigurationUpdated) -> dict[str, Any]:
    return details(
        request_id=event.request_id,
        event_id=event.event_id,
        environment_id=event.environment_id,
        version=event.version,
    )
