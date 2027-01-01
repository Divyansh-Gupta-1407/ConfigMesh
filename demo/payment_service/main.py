"""Payment Service: offers two simulated payment gateways. The caller chooses one."""

from enum import StrEnum
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field


class Gateway(StrEnum):
    LEGACY = "legacy"
    NEW = "new"


class PaymentRequest(BaseModel):
    order_id: str
    amount_cents: int = Field(gt=0)


class GatewayStatus(BaseModel):
    working: bool


class Payment(BaseModel):
    id: str
    order_id: str
    amount_cents: int
    gateway: Gateway
    status: str


broken: set[Gateway] = set()

app = FastAPI(title="Payment Service")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.put("/gateways/{gateway}")
def set_gateway_status(gateway: Gateway, status: GatewayStatus) -> GatewayStatus:
    """Simulate that a gateway fails, or works again."""
    (broken.discard if status.working else broken.add)(gateway)
    return status


@app.post("/gateways/{gateway}/payments", status_code=201)
def create_payment(gateway: Gateway, request: PaymentRequest) -> Payment:
    if gateway in broken:
        raise HTTPException(503, f"The {gateway} gateway does not answer")
    return Payment(
        id=f"{gateway}-{uuid4().hex[:12]}",
        order_id=request.order_id,
        amount_cents=request.amount_cents,
        gateway=gateway,
        status="approved",
    )
