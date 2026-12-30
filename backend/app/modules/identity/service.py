"""Organizations and their members."""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.database import flush_or_conflict, paginate
from app.core.errors import NotFoundError
from app.modules.audit import service as audit
from app.modules.identity.access import Access
from app.modules.identity.models import Membership, Organization, Role, User
from app.modules.identity.schemas import OrganizationCreate, OrganizationUpdate
from app.modules.identity.users import find_user


def create_organization(session: Session, actor: User, data: OrganizationCreate) -> Organization:
    organization = Organization(key=data.key, name=data.name)
    session.add(organization)
    flush_or_conflict(session, f"Organization '{data.key}' already exists")
    audit.record(
        session,
        "organization.created",
        actor_user_id=actor.id,
        organization_id=organization.id,
        resource_type="organization",
        resource_id=organization.key,
        details={"name": organization.name},
    )
    return organization


def list_organizations(
    session: Session, user: User, limit: int, offset: int
) -> tuple[Sequence[Organization], int]:
    """Return the organizations that the user may see."""
    statement = select(Organization).order_by(Organization.key)
    if not user.platform_administrator:
        statement = statement.join(Membership, Membership.organization_id == Organization.id).where(
            Membership.user_id == user.id
        )
    return paginate(session, statement, limit, offset)


def get_organization(session: Session, organization_id: uuid.UUID) -> Organization:
    organization = session.get(Organization, organization_id)
    if organization is None:
        raise NotFoundError("Organization not found")
    return organization


def update_organization(session: Session, access: Access, data: OrganizationUpdate) -> Organization:
    organization = get_organization(session, access.organization_id)
    changes = audit.changes({"name": organization.name}, {"name": data.name})
    if changes:
        organization.name = data.name
        audit.record_change(
            session,
            access,
            "organization.updated",
            "organization",
            organization.key,
            {"changes": changes},
        )
    session.flush()
    return organization


def lock_organization(session: Session, organization_id: uuid.UUID) -> None:
    """Make other configuration writers in this organization wait for this transaction.

    Call this before reading anything the change depends on: data read earlier may
    be out of date by the time the lock is granted. Reads are never blocked.
    """
    statement = (
        select(Organization.id)
        .where(Organization.id == organization_id)
        .with_for_update(key_share=True)
    )
    if session.scalar(statement) is None:
        raise NotFoundError("Organization not found")


# Members


def list_own_memberships(session: Session, user: User) -> Sequence[tuple[Organization, Role]]:
    rows = session.execute(
        select(Organization, Membership.role)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user.id)
        .order_by(Organization.key)
    )
    return [(organization, role) for organization, role in rows]


def list_members(
    session: Session, organization_id: uuid.UUID, limit: int, offset: int
) -> tuple[Sequence[Membership], int]:
    get_organization(session, organization_id)
    return paginate(
        session,
        select(Membership)
        .join(Membership.user)
        .options(joinedload(Membership.user))
        .where(Membership.organization_id == organization_id)
        .order_by(User.email),
        limit,
        offset,
    )


def add_member(session: Session, access: Access, email: str, role: Role) -> Membership:
    get_organization(session, access.organization_id)
    user = find_user(session, email)
    member = Membership(organization_id=access.organization_id, user_id=user.id, role=role)
    session.add(member)
    flush_or_conflict(session, f"'{email}' is already a member")
    session.refresh(member, ["user"])
    audit.record_change(session, access, "member.added", "member", email, {"role": role})
    return member


def update_member(session: Session, access: Access, user_id: uuid.UUID, role: Role) -> Membership:
    member = _lock_member(session, access.organization_id, user_id)
    changes = audit.changes({"role": member.role}, {"role": role})
    if changes:
        member.role = role
        audit.record_change(
            session,
            access,
            "member.updated",
            "member",
            member.user.email,
            {"changes": changes},
        )
    session.flush()
    return member


def remove_member(session: Session, access: Access, user_id: uuid.UUID) -> None:
    member = _lock_member(session, access.organization_id, user_id)
    audit.record_change(
        session, access, "member.removed", "member", member.user.email, {"role": member.role}
    )
    session.delete(member)


def _lock_member(session: Session, organization_id: uuid.UUID, user_id: uuid.UUID) -> Membership:
    member = session.get(
        Membership, (organization_id, user_id), with_for_update=True, populate_existing=True
    )
    if member is None:
        raise NotFoundError("Member not found")
    return member
