"""Which SDKs are connected, collected in Redis from all backend instances.

This is only for display. It is not kept, and nothing depends on it.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from redis import Redis

# After this time without a report, the instance has probably stopped.
MAX_AGE = timedelta(seconds=30)


class Connection(BaseModel):
    environment_id: uuid.UUID
    id: uuid.UUID
    api_key_id: uuid.UUID
    connected_at: datetime
    version: int


class _Report(BaseModel):
    connection: Connection
    reported_at: datetime


def _key(environment_id: uuid.UUID) -> str:
    return f"configmesh:connections:{environment_id}"


def save_connections(
    redis: Redis, connections: Sequence[Connection], ended: Sequence[Connection]
) -> None:
    if not connections and not ended:
        return
    now = datetime.now(UTC)
    with redis.pipeline(transaction=False) as pipeline:
        for connection in ended:
            pipeline.hdel(_key(connection.environment_id), str(connection.id))
        for connection in connections:
            report = _Report(connection=connection, reported_at=now)
            key = _key(connection.environment_id)
            pipeline.hset(key, str(connection.id), report.model_dump_json())
            pipeline.expire(key, 2 * MAX_AGE)
        pipeline.execute()


def load_connections(redis: Redis, environment_id: uuid.UUID) -> list[Connection]:
    """Return the connections, oldest first, and forget those of stopped instances."""
    key = _key(environment_id)
    oldest = datetime.now(UTC) - MAX_AGE
    current, outdated = [], []
    for value in redis.hvals(key):
        report = _Report.model_validate_json(value)
        if report.reported_at >= oldest:
            current.append(report.connection)
        else:
            outdated.append(str(report.connection.id))
    if outdated:
        redis.hdel(key, *outdated)
    return sorted(current, key=lambda connection: connection.connected_at)
