"""Accounts, passwords and logins."""

import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.database import flush_or_conflict, paginate
from app.core.errors import (
    ConflictError,
    InvalidValueError,
    NotFoundError,
    UnauthenticatedError,
)
from app.core.secrets import hash_password, hash_token, new_token, verify_password
from app.modules.audit import service as audit
from app.modules.identity.models import User, UserSession
from app.modules.identity.schemas import UserUpdate
from app.modules.identity.throttle import LoginThrottle

logger = logging.getLogger(__name__)

SETUP_TOKEN_LIFETIME = timedelta(hours=72)


def _record(
    session: Session, action: str, actor: User | None, user: User, **details: object
) -> None:
    audit.record(
        session,
        action,
        actor_user_id=actor.id if actor else None,
        organization_id=None,
        resource_type="user",
        resource_id=user.email,
        details=details,
    )


# Login


def log_in(
    session: Session, throttle: LoginThrottle, email: str, password: str, lifetime: timedelta
) -> tuple[str, UserSession]:
    """Check a password and return a new session with its token."""
    throttle.count_attempt()
    # The lock makes a password reset at the same moment wait, and then end this session.
    user = session.scalar(select(User).where(User.email == email).with_for_update(key_share=True))
    is_correct = verify_password(password, user.password_hash if user else None)
    if user is None or not is_correct or user.disabled_at is not None:
        logger.warning("A login failed")
        raise UnauthenticatedError("The email or password is wrong")
    throttle.reset()

    now = datetime.now(UTC)
    session.execute(
        delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now)
    )
    token = new_token("cms")
    user_session = UserSession(
        user_id=user.id, token_hash=hash_token(token), expires_at=now + lifetime
    )
    session.add(user_session)
    _record(session, "user.logged_in", user, user)
    session.flush()
    return token, user_session


def log_out(session: Session, user_session: UserSession) -> None:
    session.delete(user_session)


def _end_sessions(session: Session, user: User, keep: uuid.UUID | None = None) -> None:
    statement = delete(UserSession).where(UserSession.user_id == user.id)
    if keep is not None:
        statement = statement.where(UserSession.id != keep)
    session.execute(statement)


# Passwords


def change_password(
    session: Session, user_session: UserSession, throttle: LoginThrottle, current: str, new: str
) -> None:
    """Change the caller's own password and end their other sessions."""
    throttle.count_attempt()
    user = _lock_user(session, user_session.user_id)
    if not verify_password(current, user.password_hash):
        raise InvalidValueError("current_password", "is wrong")
    throttle.reset()
    set_password(session, user, new, actor=user, keep_session=user_session.id)


def set_password_with_token(session: Session, token: str, password: str) -> None:
    user = session.scalar(
        select(User)
        .where(
            User.setup_token_hash == hash_token(token),
            User.setup_token_expires_at > datetime.now(UTC),
            User.disabled_at.is_(None),
        )
        .with_for_update(key_share=True)
    )
    if user is None:
        raise UnauthenticatedError("The token is wrong, used or expired")
    set_password(session, user, password, actor=user)


def set_password(
    session: Session,
    user: User,
    password: str,
    *,
    actor: User | None,
    keep_session: uuid.UUID | None = None,
) -> None:
    user.password_hash = hash_password(password)
    user.setup_token_hash = None
    user.setup_token_expires_at = None
    _end_sessions(session, user, keep_session)
    _record(session, "user.password_set", actor, user)
    session.flush()


def _issue_setup_token(user: User) -> str:
    token = new_token("cmu")
    user.setup_token_hash = hash_token(token)
    user.setup_token_expires_at = datetime.now(UTC) + SETUP_TOKEN_LIFETIME
    return token


# Administration


def create_user(
    session: Session,
    *,
    email: str,
    display_name: str,
    platform_administrator: bool,
    actor: User | None,
) -> tuple[User, str]:
    """Create an account and return the token with which its owner sets a password."""
    user = User(
        email=email, display_name=display_name, platform_administrator=platform_administrator
    )
    token = _issue_setup_token(user)
    session.add(user)
    flush_or_conflict(session, f"A user with the email '{email}' already exists")
    _record(session, "user.created", actor, user, platform_administrator=platform_administrator)
    return user, token


def list_users(session: Session, limit: int, offset: int) -> tuple[Sequence[User], int]:
    return paginate(session, select(User).order_by(User.email), limit, offset)


def find_user(session: Session, email: str) -> User:
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        raise NotFoundError("There is no user with this email")
    return user


def update_user(session: Session, actor: User, user_id: uuid.UUID, data: UserUpdate) -> User:
    user = _lock_user(session, user_id)
    if user.id == actor.id and (data.disabled or data.platform_administrator is False):
        # Also guarantees that there is always an administrator left.
        raise ConflictError("You cannot take away your own access")
    before = _properties(user)
    if data.display_name is not None:
        user.display_name = data.display_name
    if data.platform_administrator is not None:
        user.platform_administrator = data.platform_administrator
    if data.disabled is not None and data.disabled != (user.disabled_at is not None):
        user.disabled_at = datetime.now(UTC) if data.disabled else None
        _end_sessions(session, user)
    changes = audit.changes(before, _properties(user))
    if changes:
        _record(session, "user.updated", actor, user, changes=changes)
    session.flush()
    return user


def reset_password(session: Session, actor: User, user_id: uuid.UUID) -> tuple[User, str]:
    """Disable the current password at once and return a token for choosing a new one."""
    user = _lock_user(session, user_id)
    user.password_hash = None
    token = _issue_setup_token(user)
    _end_sessions(session, user)
    _record(session, "user.password_reset", actor, user)
    session.flush()
    return user, token


def _lock_user(session: Session, user_id: uuid.UUID) -> User:
    user = session.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update(key_share=True)
        # The caller may already be loaded; use the values read under the lock.
        .execution_options(populate_existing=True)
    )
    if user is None:
        raise NotFoundError("User not found")
    return user


def _properties(user: User) -> dict[str, object]:
    return {
        "display_name": user.display_name,
        "platform_administrator": user.platform_administrator,
        "disabled": user.disabled_at is not None,
    }
