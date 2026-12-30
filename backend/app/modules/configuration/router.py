from typing import Annotated

from fastapi import APIRouter, Path

from app.core.database import SessionDep
from app.core.schemas import Limit, Offset, Page, PathKey
from app.modules.configuration import service, versions
from app.modules.configuration.encryption import CipherDep
from app.modules.configuration.models import (
    ConfigurationVersion,
    Environment,
    FeatureFlag,
    FlagEnvironmentState,
)
from app.modules.configuration.schemas import (
    EnvironmentCreate,
    EnvironmentRead,
    EnvironmentUpdate,
    FlagCreate,
    FlagRead,
    FlagStateRead,
    FlagStateUpdate,
    FlagUpdate,
    RollbackRequest,
    RollbackResult,
    VersionRead,
    VersionSummary,
)
from app.modules.identity.access import (
    AdministerAccess,
    EditAccess,
    ReleaseAccess,
    ViewAccess,
)

VersionNumber = Annotated[int, Path(ge=1, le=2**31 - 1)]

ENVIRONMENT = "/environments/{environment_key}"

router = APIRouter(prefix="/organizations/{organization_id}")


@router.post(
    "/environments", status_code=201, response_model=EnvironmentRead, tags=["environments"]
)
def create_environment(
    access: AdministerAccess, data: EnvironmentCreate, session: SessionDep
) -> Environment:
    return service.create_environment(session, access, data)


@router.get("/environments", tags=["environments"])
def list_environments(
    access: ViewAccess, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> Page[EnvironmentRead]:
    items, total = service.list_environments(session, access.organization_id, limit, offset)
    return Page(items=[EnvironmentRead.model_validate(item) for item in items], total=total)


@router.get(ENVIRONMENT, response_model=EnvironmentRead, tags=["environments"])
def get_environment(
    access: ViewAccess, environment_key: PathKey, session: SessionDep
) -> Environment:
    return service.get_environment(session, access.organization_id, environment_key)


@router.patch(ENVIRONMENT, response_model=EnvironmentRead, tags=["environments"])
def update_environment(
    access: AdministerAccess,
    environment_key: PathKey,
    data: EnvironmentUpdate,
    session: SessionDep,
) -> Environment:
    return service.update_environment(session, access, environment_key, data)


@router.post("/flags", status_code=201, response_model=FlagRead, tags=["flags"])
def create_flag(
    access: EditAccess, data: FlagCreate, session: SessionDep, cipher: CipherDep
) -> FeatureFlag:
    """Create a flag, disabled in every environment."""
    return service.create_flag(session, access, data, cipher)


@router.get("/flags", tags=["flags"])
def list_flags(
    access: ViewAccess,
    session: SessionDep,
    include_archived: bool = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[FlagRead]:
    items, total = service.list_flags(
        session, access.organization_id, include_archived, limit, offset
    )
    return Page(items=[FlagRead.model_validate(item) for item in items], total=total)


@router.get("/flags/{flag_key}", response_model=FlagRead, tags=["flags"])
def get_flag(access: ViewAccess, flag_key: PathKey, session: SessionDep) -> FeatureFlag:
    return service.get_flag(session, access.organization_id, flag_key)


@router.patch("/flags/{flag_key}", response_model=FlagRead, tags=["flags"])
def update_flag(
    access: EditAccess, flag_key: PathKey, data: FlagUpdate, session: SessionDep, cipher: CipherDep
) -> FeatureFlag:
    """Update a flag's properties. A new default value affects every environment."""
    return service.update_flag(session, access, flag_key, data, cipher)


@router.delete("/flags/{flag_key}", status_code=204, tags=["flags"])
def archive_flag(access: EditAccess, flag_key: PathKey, session: SessionDep) -> None:
    """Archive a flag in every environment. Its key cannot be reused."""
    service.archive_flag(session, access, flag_key)


@router.get(f"{ENVIRONMENT}/flags", tags=["flag states"])
def list_flag_states(
    access: ViewAccess,
    environment_key: PathKey,
    session: SessionDep,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[FlagStateRead]:
    items, total = service.list_flag_states(
        session, access.organization_id, environment_key, limit, offset
    )
    return Page(items=[_read_state(item) for item in items], total=total)


@router.get(f"{ENVIRONMENT}/flags/{{flag_key}}", tags=["flag states"])
def get_flag_state(
    access: ViewAccess, environment_key: PathKey, flag_key: PathKey, session: SessionDep
) -> FlagStateRead:
    return _read_state(
        service.get_flag_state(session, access.organization_id, environment_key, flag_key)
    )


@router.patch(f"{ENVIRONMENT}/flags/{{flag_key}}", tags=["flag states"])
def update_flag_state(
    access: EditAccess,
    environment_key: PathKey,
    flag_key: PathKey,
    data: FlagStateUpdate,
    session: SessionDep,
    cipher: CipherDep,
) -> FlagStateRead:
    """Change how a flag behaves in one environment. `rules` replaces the whole list."""
    return _read_state(
        service.update_flag_state(session, access, environment_key, flag_key, data, cipher)
    )


@router.get(
    f"{ENVIRONMENT}/configuration", response_model=VersionRead, tags=["configuration versions"]
)
def get_configuration(
    access: ViewAccess, environment_key: PathKey, session: SessionDep
) -> ConfigurationVersion:
    """Return the latest version with its complete snapshot."""
    environment = service.get_environment(session, access.organization_id, environment_key)
    return versions.get_latest_version(session, environment.id)


@router.get(f"{ENVIRONMENT}/versions", tags=["configuration versions"])
def list_versions(
    access: ViewAccess,
    environment_key: PathKey,
    session: SessionDep,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[VersionSummary]:
    """List versions, newest first, without their snapshots."""
    environment = service.get_environment(session, access.organization_id, environment_key)
    items, total = versions.list_versions(session, environment.id, limit, offset)
    return Page(items=[VersionSummary.model_validate(item) for item in items], total=total)


@router.get(
    f"{ENVIRONMENT}/versions/{{version}}",
    response_model=VersionRead,
    tags=["configuration versions"],
)
def get_version(
    access: ViewAccess,
    environment_key: PathKey,
    version: VersionNumber,
    session: SessionDep,
) -> ConfigurationVersion:
    environment = service.get_environment(session, access.organization_id, environment_key)
    return versions.get_version(session, environment.id, version)


@router.post(f"{ENVIRONMENT}/rollback", tags=["configuration versions"])
def roll_back(
    access: ReleaseAccess,
    environment_key: PathKey,
    data: RollbackRequest,
    session: SessionDep,
    cipher: CipherDep,
) -> RollbackResult:
    """Restore the flag states of an earlier version by publishing them as a new version."""
    return service.roll_back(session, access, environment_key, data, cipher)


def _read_state(state: FlagEnvironmentState) -> FlagStateRead:
    return FlagStateRead(
        flag_key=state.flag.key,
        value_type=state.flag.value_type,
        enabled=state.enabled,
        value=state.value,
        default_value=state.flag.default_value,
        rollout_percentage=state.rollout_percentage,
        rules=state.rules,
        sensitive=state.flag.sensitive,
        revision=state.revision,
        updated_at=state.updated_at,
    )
