import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, Field, StringConstraints

from app.core.schemas import Key, Name, PatchModel, RequestModel, ResponseModel, reject_nul
from app.modules.identity.access import Permission
from app.modules.identity.models import Role

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=254,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    ),
    AfterValidator(reject_nul),
]
MIN_PASSWORD_LENGTH = 12
NewPassword = Annotated[str, StringConstraints(min_length=MIN_PASSWORD_LENGTH, max_length=128)]
# Not checked against the rules for new ones; the limit keeps hashing cheap.
AnyPassword = Annotated[str, StringConstraints(max_length=128)]
Token = Annotated[str, StringConstraints(max_length=200)]


# Organizations


class OrganizationCreate(RequestModel):
    key: Key
    name: Name


class OrganizationUpdate(PatchModel):
    name: Name


class OrganizationRead(ResponseModel):
    id: uuid.UUID
    key: str
    name: str
    created_at: datetime
    updated_at: datetime


# Login


class LoginRequest(RequestModel):
    email: Email
    password: AnyPassword
    cookie: bool = Field(
        default=False,
        strict=True,
        description="For the dashboard: keep the token in a cookie that scripts cannot read.",
    )


class LoginResult(ResponseModel):
    token: str | None = Field(
        description="Send it as `Authorization: Bearer <token>`. Null if it is in a cookie."
    )
    expires_at: datetime


class PasswordSetup(RequestModel):
    token: Token
    password: NewPassword


class PasswordChange(RequestModel):
    current_password: AnyPassword
    new_password: NewPassword


# Users


class UserCreate(RequestModel):
    email: Email
    display_name: Name
    platform_administrator: bool = Field(default=False, strict=True)


class UserUpdate(PatchModel):
    display_name: Name | None = None
    platform_administrator: bool | None = Field(default=None, strict=True)
    disabled: bool | None = Field(default=None, strict=True)


class UserRead(ResponseModel):
    id: uuid.UUID
    email: str
    display_name: str
    platform_administrator: bool
    disabled_at: datetime | None
    created_at: datetime


class SetupToken(ResponseModel):
    user: UserRead
    setup_token: str = Field(
        description="Shown only once. Give it to the user, who chooses a password with it."
    )
    expires_at: datetime


class OwnMembership(ResponseModel):
    organization: OrganizationRead
    role: Role
    permissions: list[Permission]


class CurrentUserRead(ResponseModel):
    user: UserRead
    memberships: list[OwnMembership]


# Members


class MemberAdd(RequestModel):
    email: Email
    role: Role


class MemberUpdate(PatchModel):
    role: Role


class MemberRead(ResponseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    role: Role
    created_at: datetime


# API keys


class ApiKeyCreate(RequestModel):
    name: Name


class ApiKeyRead(ResponseModel):
    id: uuid.UUID
    name: str
    key_prefix: str
    created_at: datetime
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyRead):
    key: str = Field(description="Shown only once. It cannot be recovered.")
