"""Transactional outbox: events are saved with the change and sent afterwards.

Sending directly to Redis could fail after the change was saved, or announce a
change that was then rolled back. A row in the same transaction can do neither.
"""

import uuid
from datetime import UTC, datetime

from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.distribution.events import CONFIGURATION_UPDATED, ConfigurationUpdated
from app.modules.distribution.models import OutboxEvent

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
            redis.publish(
                CHANNEL, ConfigurationUpdated.model_validate(event.payload).model_dump_json()
            )
            event.published_at = datetime.now(UTC)
        return len(events)
