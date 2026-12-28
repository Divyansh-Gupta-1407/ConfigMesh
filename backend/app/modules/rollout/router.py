import uuid
from dataclasses import asdict

from fastapi import APIRouter

from app.core.database import SessionDep
from app.core.schemas import PathKey
from app.modules.configuration.service import get_environment
from app.modules.configuration.versions import get_latest_version
from app.modules.rollout.engine import User, evaluate
from app.modules.rollout.schemas import EvaluationRead, EvaluationRequest

router = APIRouter(
    prefix="/organizations/{organization_id}/environments/{environment_key}", tags=["evaluation"]
)


@router.post("/evaluate")
def evaluate_flag(
    organization_id: uuid.UUID,
    environment_key: PathKey,
    data: EvaluationRequest,
    session: SessionDep,
) -> EvaluationRead:
    """Evaluate a flag for a user and explain the result.

    For testing and troubleshooting. It loads the latest snapshot on every call;
    applications will evaluate locally through the SDK instead.
    """
    environment = get_environment(session, organization_id, environment_key)
    latest = get_latest_version(session, environment.id)
    user = User(id=data.user_id, attributes=data.attributes)
    result = evaluate(latest.snapshot, data.flag_key, user)
    return EvaluationRead(flag_key=data.flag_key, config_version=latest.version, **asdict(result))
