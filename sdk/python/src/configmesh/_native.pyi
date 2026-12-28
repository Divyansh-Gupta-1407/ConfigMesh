from typing import Any

class ConfigMeshError(RuntimeError):
    """The configuration could not be downloaded or is not valid."""

class Evaluation:
    @property
    def enabled(self) -> bool: ...
    @property
    def value(self) -> Any: ...
    @property
    def reason(self) -> str: ...
    @property
    def bucket(self) -> int | None: ...
    @property
    def rollout_percentage(self) -> int | None: ...
    @property
    def rule_key(self) -> str | None: ...
    @property
    def config_version(self) -> int | None: ...

class Client:
    """Create one per application and share it; it is safe to use from several threads."""

    def __init__(
        self,
        *,
        base_url: str,
        organization_id: str,
        environment: str,
        api_key: str = "",
        timeout_seconds: float = 5.0,
    ) -> None: ...
    def initialize(self) -> None:
        """Download the latest configuration. On failure, keep the current one and raise."""

    def is_enabled(
        self,
        flag_key: str,
        user_id: str | None = None,
        attributes: dict[str, Any] | None = None,
        *,
        fallback: bool = False,
    ) -> bool: ...
    def get_value(
        self,
        flag_key: str,
        user_id: str | None = None,
        attributes: dict[str, Any] | None = None,
        *,
        fallback: Any = None,
    ) -> Any: ...
    def evaluate(
        self,
        flag_key: str,
        user_id: str | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> Evaluation: ...
    @property
    def config_version(self) -> int | None: ...
