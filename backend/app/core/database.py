"""Database engine, per-request transactions and shared model helpers."""

import uuid
from collections.abc import Iterator, Sequence
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any

from fastapi import Depends, Request
from psycopg.errors import UniqueViolation
from sqlalchemy import DateTime, Engine, Enum, MetaData, Select, create_engine, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    declared_attr,
    mapped_column,
    sessionmaker,
)

from app.core.config import Settings
from app.core.errors import ConflictError


class Base(DeclarativeBase):
    # Predictable constraint names let later migrations refer to them.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True)}
    # Fetch database-generated values such as updated_at as part of each write.
    __mapper_args__ = {"eager_defaults": True}


class IdMixin:
    # UUIDv7 values increase over time, so ordering by id is ordering by creation.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid7)


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class TimestampMixin(CreatedAtMixin):
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class RevisionMixin:
    """Counts the changes of a row, so that an edit based on old data can be refused.

    SQLAlchemy increases the number whenever an UPDATE changes the row.
    """

    revision: Mapped[int] = mapped_column(server_default=text("1"))

    @declared_attr.directive
    def __mapper_args__(cls) -> dict[str, Any]:  # noqa: N805
        return {**Base.__mapper_args__, "version_id_col": cls.revision}


def text_enum(enum: type[StrEnum], name: str) -> Enum:
    """Store an enum as text plus a CHECK, which is easier to extend than a native enum."""
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=50,
        values_callable=lambda members: [member.value for member in members],
    )


def create_database_engine(settings: Settings) -> Engine:
    return create_engine(
        str(settings.database_url),
        pool_pre_ping=True,  # Replace connections that died while idle.
        hide_parameters=True,  # Keep configuration values out of error logs.
        # Fail instead of waiting for minutes when the server cannot be reached.
        pool_timeout=10,
        connect_args={"connect_timeout": 5, "tcp_user_timeout": 10_000},
    )


def _get_session(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory.begin() as session:
        yield session


# One request is one transaction: commit on success, roll back on any exception.
# scope="function" commits before the response is sent, so a failed commit is
# reported to the client instead of following a success response.
SessionDep = Annotated[Session, Depends(_get_session, scope="function")]


def flush_or_conflict(session: Session, message: str) -> None:
    """Send pending writes, reporting a duplicate key as a conflict."""
    try:
        session.flush()
    except IntegrityError as error:
        if isinstance(error.orig, UniqueViolation):
            raise ConflictError(message) from error
        raise


def paginate[T](
    session: Session, statement: Select[T], limit: int, offset: int
) -> tuple[Sequence[T], int]:
    """Return one page of results and the total number of results."""
    total = session.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    return session.scalars(statement.limit(limit).offset(offset)).all(), total or 0
