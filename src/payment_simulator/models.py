"""Strict integer-cent synthetic payment and refund contracts."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
)

MAX_AMOUNT_CENTS = 100_000_000
MAX_ID = 2**63 - 1
Amount = Annotated[StrictInt, Field(ge=1, le=MAX_AMOUNT_CENTS)]
Balance = Annotated[StrictInt, Field(ge=0, le=MAX_AMOUNT_CENTS)]
Identifier = Annotated[StrictInt, Field(ge=1, le=MAX_ID)]
Outcome = Literal["approve", "decline"]
PaymentState = Literal["approved", "declined", "partially_refunded", "refunded"]
KeyValue = Annotated[
    str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
]


def to_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


UTCDateTime = Annotated[AwareDatetime, AfterValidator(to_utc)]


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoQuery(APIModel):
    """Creation and single-payment routes accept no query parameters."""


class PaymentCreate(APIModel):
    amount_cents: Amount
    currency: Literal["USD"] = "USD"
    outcome: Outcome


class Payment(PaymentCreate):
    id: Identifier
    state: PaymentState
    refunded_cents: Balance
    remaining_cents: Balance
    created_at: UTCDateTime


class RefundCreate(APIModel):
    amount_cents: Amount


class Refund(RefundCreate):
    id: Identifier
    payment_id: Identifier
    currency: Literal["USD"]
    created_at: UTCDateTime


class Pagination(APIModel):
    limit: Annotated[int, Field(ge=1, le=100)] = 20
    offset: Annotated[int, Field(ge=0, le=10000)] = 0


class RefundPage(APIModel):
    items: list[Refund]
    total: Annotated[StrictInt, Field(ge=0)]
    limit: Annotated[StrictInt, Field(ge=1, le=100)]
    offset: Annotated[StrictInt, Field(ge=0, le=10000)]


class Health(APIModel):
    status: Literal["ok"]


class ErrorDetail(APIModel):
    code: str
    message: str


class ErrorResponse(APIModel):
    error: ErrorDetail
