"""The event that announces a new configuration version."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

CONFIGURATION_UPDATED = "CONFIGURATION_UPDATED"


class ConfigurationUpdated(BaseModel):
    """Says that a version exists; does not contain the configuration itself.

    Receivers compare `version` with the version they have. That one check makes
    duplicate events, late events and events in the wrong order harmless.
    """

    # Unknown fields are ignored, so that instances still running older code keep
    # working while a newer version of the backend is being rolled out.
    model_config = ConfigDict(extra="ignore")

    event_id: uuid.UUID
    event_type: Literal["CONFIGURATION_UPDATED"]
    organization_id: uuid.UUID
    environment_id: uuid.UUID
    environment: str
    # The flag that caused the version, for people reading events. Other flags may
    # have changed since, so receivers must not use it to decide what to update.
    flag_key: str | None
    version: int
    timestamp: datetime
    # Connects the log lines about this event with the request that caused it.
    request_id: str | None = None
