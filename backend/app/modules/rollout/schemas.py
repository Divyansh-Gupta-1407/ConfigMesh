from typing import Annotated

from pydantic import Field, JsonValue, field_validator

from app.core.schemas import Key, RequestModel, ResponseModel
from app.modules.rollout.engine import Reason
from app.modules.rollout.rules import USER_ID_ATTRIBUTE, AttributeName, AttributeText, Scalar

AttributeValue = Scalar | Annotated[list[Scalar], Field(max_length=100)]


class EvaluationRequest(RequestModel):
    flag_key: Key
    user_id: AttributeText | None = None
    attributes: Annotated[dict[AttributeName, AttributeValue], Field(max_length=100)] = {}

    @field_validator("attributes")
    @classmethod
    def _user_id_is_separate(
        cls, attributes: dict[str, AttributeValue]
    ) -> dict[str, AttributeValue]:
        if USER_ID_ATTRIBUTE in attributes:
            raise ValueError("send user_id as its own field, not as an attribute")
        return attributes


class EvaluationRead(ResponseModel):
    flag_key: str
    enabled: bool
    value: JsonValue
    reason: Reason
    bucket: int | None
    rollout_percentage: int | None
    rule_key: str | None
    config_version: int
