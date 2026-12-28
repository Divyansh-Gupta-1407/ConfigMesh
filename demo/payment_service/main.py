"""Payment Service: offers two simulated payment gateways. The caller chooses one."""

from enum import StrEnum
from uuid import uuid4

from fastapi import FastAPI
from pydantic import BaseModel, Field


class Gateway(StrEnum):
    LEGACY = "legacy"
    NEW = "new"


class PaymentRequest(BaseModel):
    order_id: str
    amount_cents: int = Field(gt=0)


class Payment(BaseModel):
    id: str
    order_id: str
    amount_cents: int
    gateway: Gateway
    status: str


app = FastAPI(title="Payment Service")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/gateways/{gateway}/payments", status_code=201)
def create_payment(gateway: Gateway, request: PaymentRequest) -> Payment:
    return Payment(
        id=f"{gateway}-{uuid4().hex[:12]}",
        order_id=request.order_id,
        amount_cents=request.amount_cents,
        gateway=gateway,
        status="approved",
    )
