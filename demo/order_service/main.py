"""Order Service: uses the ConfigMesh C++ SDK to choose a payment gateway for each order."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import httpx2
from configmesh import Client, ConfigMeshError
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

FLAG_KEY = "new_payment_gateway"

logger = logging.getLogger("uvicorn.error")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ORDER_SERVICE_",
        # Docker provides the API key as a file in this directory, named like the setting.
        secrets_dir=os.environ.get("ORDER_SERVICE_SECRETS_DIRECTORY"),
    )

    user_service_url: str = "http://127.0.0.1:8001"
    payment_service_url: str = "http://127.0.0.1:8003"
    configmesh_url: str = "http://127.0.0.1:8000"
    configmesh_api_key: SecretStr
    # Where the SDK keeps a copy of the configuration. Empty: nowhere.
    configmesh_cache_directory: str = ""


class OrderRequest(BaseModel):
    # Restricted because it becomes part of a URL.
    user_id: str = Field(pattern=r"^[A-Za-z0-9_-]+$", max_length=100)
    amount_cents: int = Field(gt=0)


class Decision(BaseModel):
    """Why this gateway was chosen."""

    reason: str
    bucket: int | None
    rollout_percentage: int | None
    config_version: int | None


class Order(BaseModel):
    id: str
    user_id: str
    amount_cents: int
    gateway: str
    payment_id: str
    decision: Decision


class ConfigurationStatus(BaseModel):
    config_version: int | None
    receives_updates: bool


settings = Settings()
http = httpx2.Client(timeout=5)
flags = Client(
    base_url=settings.configmesh_url,
    api_key=settings.configmesh_api_key.get_secret_value(),
    cache_directory=settings.configmesh_cache_directory,
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    try:
        flags.initialize()
    except ConfigMeshError as error:
        # Taking orders matters more than flags, so start anyway. Without a saved
        # configuration, orders use the legacy gateway until the SDK gets one.
        saved = flags.config_version
        source = "without a configuration" if saved is None else f"with saved version {saved}"
        logger.warning("Starting %s: %s", source, error)
    yield
    http.close()


app = FastAPI(title="Order Service", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/configuration")
def get_configuration() -> ConfigurationStatus:
    """Show the configuration in use. The SDK updates it in the background."""
    return ConfigurationStatus(
        config_version=flags.config_version, receives_updates=flags.receives_updates
    )


@app.post("/orders", status_code=201)
def create_order(request: OrderRequest) -> Order:
    user = _call("GET", f"{settings.user_service_url}/users/{request.user_id}")
    attributes = {name: user[name] for name in ("country", "plan", "groups")}

    # Runs inside this process, in C++. No request to ConfigMesh is made here.
    evaluation = flags.evaluate(FLAG_KEY, user["id"], attributes)
    # Without a configuration or the flag, `enabled` is false: the safe, legacy choice.
    gateway = "new" if evaluation.enabled else "legacy"

    order_id = uuid4().hex
    payment = _call(
        "POST",
        f"{settings.payment_service_url}/gateways/{gateway}/payments",
        {"order_id": order_id, "amount_cents": request.amount_cents},
    )
    return Order(
        id=order_id,
        user_id=user["id"],
        amount_cents=request.amount_cents,
        gateway=payment["gateway"],
        payment_id=payment["id"],
        decision=Decision(
            reason=evaluation.reason,
            bucket=evaluation.bucket,
            rollout_percentage=evaluation.rollout_percentage,
            config_version=evaluation.config_version,
        ),
    )


def _call(method: str, url: str, body: dict[str, Any] | None = None) -> Any:
    try:
        response = http.request(method, url, json=body)
    except httpx2.HTTPError as error:
        raise HTTPException(502, "A required service is unavailable") from error
    if response.status_code == 404:
        raise HTTPException(404, response.json()["detail"])
    if response.is_error:
        raise HTTPException(502, "A required service returned an error")
    return response.json()
