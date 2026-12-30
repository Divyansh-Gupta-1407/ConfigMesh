import uuid
from datetime import timedelta

from fastapi import APIRouter, Request, Response

from app.core.config import AppEnvironment, Settings
from app.core.database import SessionDep
from app.core.errors import ForbiddenError
from app.core.schemas import Limit, Offset, Page
from app.modules.identity import service, users
from app.modules.identity.access import (
    DASHBOARD_HEADER,
    ROLE_PERMISSIONS,
    SESSION_COOKIE,
    AdministerAccess,
    CurrentUser,
    PlatformAdministrator,
    UserSessionDep,
    ViewAccess,
    is_from_dashboard,
)
from app.modules.identity.models import Membership, Organization, User
from app.modules.identity.schemas import (
    CurrentUserRead,
    LoginRequest,
    LoginResult,
    MemberAdd,
    MemberRead,
    MemberUpdate,
    OrganizationCreate,
    OrganizationRead,
    OrganizationUpdate,
    OwnMembership,
    PasswordChange,
    PasswordSetup,
    SetupToken,
    UserCreate,
    UserRead,
    UserUpdate,
)
from app.modules.identity.throttle import LoginThrottle

router = APIRouter()

# Login

COOKIE_PATH = "/api"


def _throttle(request: Request, email: str) -> LoginThrottle:
    address = request.client.host if request.client else "unknown"
    return LoginThrottle(request.app.state.redis, email, address)


@router.post("/auth/login", tags=["login"])
def log_in(
    data: LoginRequest, request: Request, response: Response, session: SessionDep
) -> LoginResult:
    """Exchange an email and password for a session token."""
    if data.cookie and not is_from_dashboard(request):
        raise ForbiddenError(f"A cookie login needs the header {DASHBOARD_HEADER}")
    settings: Settings = request.app.state.settings
    lifetime = timedelta(hours=settings.session_hours)
    token, user_session = users.log_in(
        session, _throttle(request, data.email), data.email, data.password, lifetime
    )
    if not data.cookie:
        return LoginResult(token=token, expires_at=user_session.expires_at)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(lifetime.total_seconds()),
        path=COOKIE_PATH,
        httponly=True,
        samesite="strict",
        # Local development uses http://, for which browsers would refuse the cookie.
        secure=settings.app_env in (AppEnvironment.STAGING, AppEnvironment.PRODUCTION),
    )
    return LoginResult(token=None, expires_at=user_session.expires_at)


@router.post("/auth/logout", status_code=204, tags=["login"])
def log_out(user_session: UserSessionDep, response: Response, session: SessionDep) -> None:
    """End this session."""
    users.log_out(session, user_session)
    response.delete_cookie(SESSION_COOKIE, path=COOKIE_PATH)


@router.get("/auth/me", tags=["login"])
def get_current_user(user: CurrentUser, session: SessionDep) -> CurrentUserRead:
    """Return the caller with their organizations and permissions."""
    return CurrentUserRead(
        user=UserRead.model_validate(user),
        memberships=[
            OwnMembership(
                organization=OrganizationRead.model_validate(organization),
                role=role,
                permissions=sorted(ROLE_PERMISSIONS[role]),
            )
            for organization, role in service.list_own_memberships(session, user)
        ],
    )


@router.post("/auth/password", status_code=204, tags=["login"])
def change_password(
    data: PasswordChange, request: Request, user_session: UserSessionDep, session: SessionDep
) -> None:
    """Change your password. Ends your other sessions."""
    throttle = _throttle(request, user_session.user.email)
    users.change_password(session, user_session, throttle, data.current_password, data.new_password)


@router.post("/auth/password-setup", status_code=204, tags=["login"])
def set_up_password(data: PasswordSetup, session: SessionDep) -> None:
    """Choose a password with the one-time token received from an administrator."""
    users.set_password_with_token(session, data.token, data.password)


# Users


@router.post("/users", status_code=201, tags=["users"])
def create_user(
    data: UserCreate, administrator: PlatformAdministrator, session: SessionDep
) -> SetupToken:
    """Create an account. Pass the token on to its owner, who sets the password."""
    user, token = users.create_user(
        session,
        email=data.email,
        display_name=data.display_name,
        platform_administrator=data.platform_administrator,
        actor=administrator,
    )
    return _setup_token(user, token)


@router.get("/users", tags=["users"])
def list_users(
    _: PlatformAdministrator, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> Page[UserRead]:
    items, total = users.list_users(session, limit, offset)
    return Page(items=[UserRead.model_validate(item) for item in items], total=total)


@router.patch("/users/{user_id}", response_model=UserRead, tags=["users"])
def update_user(
    user_id: uuid.UUID,
    data: UserUpdate,
    administrator: PlatformAdministrator,
    session: SessionDep,
) -> User:
    """Change or disable an account. Disabling ends its sessions."""
    return users.update_user(session, administrator, user_id, data)


@router.post("/users/{user_id}/password-reset", tags=["users"])
def reset_password(
    user_id: uuid.UUID, administrator: PlatformAdministrator, session: SessionDep
) -> SetupToken:
    """Invalidate a user's password and sessions, and return a new one-time token."""
    user, token = users.reset_password(session, administrator, user_id)
    return _setup_token(user, token)


def _setup_token(user: User, token: str) -> SetupToken:
    assert user.setup_token_expires_at is not None  # noqa: S101
    return SetupToken(
        user=UserRead.model_validate(user),
        setup_token=token,
        expires_at=user.setup_token_expires_at,
    )


# Organizations


@router.post(
    "/organizations", status_code=201, response_model=OrganizationRead, tags=["organizations"]
)
def create_organization(
    data: OrganizationCreate, administrator: PlatformAdministrator, session: SessionDep
) -> Organization:
    return service.create_organization(session, administrator, data)


@router.get("/organizations", tags=["organizations"])
def list_organizations(
    user: CurrentUser, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> Page[OrganizationRead]:
    """List your organizations, or all for a platform administrator."""
    items, total = service.list_organizations(session, user, limit, offset)
    return Page(items=[OrganizationRead.model_validate(item) for item in items], total=total)


@router.get(
    "/organizations/{organization_id}", response_model=OrganizationRead, tags=["organizations"]
)
def get_organization(access: ViewAccess, session: SessionDep) -> Organization:
    return service.get_organization(session, access.organization_id)


@router.patch(
    "/organizations/{organization_id}", response_model=OrganizationRead, tags=["organizations"]
)
def update_organization(
    data: OrganizationUpdate, access: AdministerAccess, session: SessionDep
) -> Organization:
    return service.update_organization(session, access, data)


# Members

MEMBERS = "/organizations/{organization_id}/members"


@router.post(MEMBERS, status_code=201, tags=["members"])
def add_member(data: MemberAdd, access: AdministerAccess, session: SessionDep) -> MemberRead:
    """Give an existing user a role. Platform administrators create accounts."""
    return _read_member(service.add_member(session, access, data.email, data.role))


@router.get(MEMBERS, tags=["members"])
def list_members(
    access: AdministerAccess, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> Page[MemberRead]:
    items, total = service.list_members(session, access.organization_id, limit, offset)
    return Page(items=[_read_member(item) for item in items], total=total)


@router.patch(f"{MEMBERS}/{{user_id}}", tags=["members"])
def update_member(
    user_id: uuid.UUID, data: MemberUpdate, access: AdministerAccess, session: SessionDep
) -> MemberRead:
    return _read_member(service.update_member(session, access, user_id, data.role))


@router.delete(f"{MEMBERS}/{{user_id}}", status_code=204, tags=["members"])
def remove_member(user_id: uuid.UUID, access: AdministerAccess, session: SessionDep) -> None:
    service.remove_member(session, access, user_id)


def _read_member(member: Membership) -> MemberRead:
    return MemberRead(
        user_id=member.user_id,
        email=member.user.email,
        display_name=member.user.display_name,
        role=member.role,
        created_at=member.created_at,
    )
