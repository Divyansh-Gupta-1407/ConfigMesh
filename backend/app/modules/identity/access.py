"""Who is calling, and what they may do. Every endpoint declares one of these dependencies."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionDep
from app.core.errors import ForbiddenError, NotFoundError, UnauthenticatedError
from app.core.secrets import hash_token
from app.modules.identity.models import Membership, Role, User, UserSession


class Permission(StrEnum):
    # See everything in the organization except API keys and the audit log.
    VIEW = "view"
    # Create and edit flags, and change their state where no protected environment is affected.
    EDIT = "edit"
    # Affect protected environments, and roll back.
    RELEASE = "release"
    # Manage the organization, its environments, members and API keys; read the audit log.
    ADMINISTER = "administer"


# Each role can do everything the previous one can.
ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.VIEWER: frozenset({Permission.VIEW}),
    Role.DEVELOPER: frozenset({Permission.VIEW, Permission.EDIT}),
    Role.RELEASE_MANAGER: frozenset({Permission.VIEW, Permission.EDIT, Permission.RELEASE}),
    Role.ORGANIZATION_ADMINISTRATOR: frozenset(Permission),
}


@dataclass(frozen=True)
class Access:
    """A user acting inside one organization."""

    user: User
    organization_id: uuid.UUID
    permissions: frozenset[Permission]

    def require(self, permission: Permission) -> None:
        if permission not in self.permissions:
            raise ForbiddenError(f"Your role does not include the permission '{permission}'")


# auto_error is off because the default answers differ between missing and wrong tokens.
_bearer = HTTPBearer(auto_error=False, description="A session token from /auth/login")
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]

SESSION_COOKIE = "configmesh_session"
# Browsers send cookies with every request, even one that another website triggers. But
# a website can add this header only to requests to itself, unless the server allows
# more (CORS), which this one does not. So the header proves that our dashboard asked.
DASHBOARD_HEADER = "X-ConfigMesh-Dashboard"


def is_from_dashboard(request: Request) -> bool:
    return DASHBOARD_HEADER in request.headers


def _get_session_token(request: Request, credentials: Credentials) -> str:
    if credentials is not None:
        return credentials.credentials
    token = request.cookies.get(SESSION_COOKIE)
    if token is None or not is_from_dashboard(request):
        raise UnauthenticatedError
    return token


def get_user_session(
    session: SessionDep, token: Annotated[str, Depends(_get_session_token)]
) -> UserSession:
    found = session.scalar(
        select(UserSession)
        .join(UserSession.user)
        .where(
            UserSession.token_hash == hash_token(token),
            UserSession.expires_at > datetime.now(UTC),
            User.disabled_at.is_(None),
        )
    )
    if found is None:
        raise UnauthenticatedError
    return found


UserSessionDep = Annotated[UserSession, Depends(get_user_session)]


def _get_current_user(user_session: UserSessionDep) -> User:
    return user_session.user


CurrentUser = Annotated[User, Depends(_get_current_user)]


def _require_platform_administrator(user: CurrentUser) -> User:
    if not user.platform_administrator:
        raise ForbiddenError("Only platform administrators may do this")
    return user


PlatformAdministrator = Annotated[User, Depends(_require_platform_administrator)]


def get_permissions(
    session: Session, user: User, organization_id: uuid.UUID
) -> frozenset[Permission]:
    """Return an empty set for someone who is not a member."""
    if user.platform_administrator:
        return frozenset(Permission)
    membership = session.get(Membership, (organization_id, user.id))
    return ROLE_PERMISSIONS[membership.role] if membership else frozenset()


def _require(permission: Permission) -> Callable[..., Access]:
    def get_access(organization_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Access:
        permissions = get_permissions(session, user, organization_id)
        if not permissions:
            # The same answer as for an unknown one, so that outsiders learn nothing.
            raise NotFoundError("Organization not found")
        access = Access(user, organization_id, permissions)
        access.require(permission)
        return access

    return get_access


ViewAccess = Annotated[Access, Depends(_require(Permission.VIEW))]
EditAccess = Annotated[Access, Depends(_require(Permission.EDIT))]
ReleaseAccess = Annotated[Access, Depends(_require(Permission.RELEASE))]
AdministerAccess = Annotated[Access, Depends(_require(Permission.ADMINISTER))]
