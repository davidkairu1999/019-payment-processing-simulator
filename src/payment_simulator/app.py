"""Application factory for simulated payments without payment-provider access."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path as FilePath
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Path, Query, Response

from .database import Database
from .http_support import error_response, install_handlers
from .models import (
    MAX_ID,
    ErrorResponse,
    Health,
    KeyValue,
    NoQuery,
    Pagination,
    Payment,
    PaymentCreate,
    Refund,
    RefundCreate,
    RefundPage,
)
from .service import PaymentError, PaymentService, utcnow

RecordId = Annotated[int, Path(ge=1, le=MAX_ID)]


def no_query_parameters(query: Annotated[NoQuery, Query()]) -> None:
    """Reject unsupported query parameters through the shared safe handler."""


def operation_key(
    values: Annotated[
        list[KeyValue], Header(alias="Idempotency-Key", min_length=1, max_length=1)
    ],
) -> str:
    return values[0]


OperationKey = Annotated[str, Depends(operation_key)]


def create_app(
    database_path: str | FilePath,
    *,
    clock: Callable[[], datetime] = utcnow,
) -> FastAPI:
    database = Database(database_path)
    service = PaymentService(database, clock=clock)
    app = FastAPI(
        title="Project 019 — Payment Processing Simulator",
        version="1.0.0",
        description="Synthetic integer-cent records only. No actual money is moved.",
        responses={
            status: {"model": ErrorResponse}
            for status in (404, 409, 413, 422, 500, 503)
        },
    )
    app.state.database = database
    app.state.service = service
    install_handlers(app)
    no_query = [Depends(no_query_parameters)]

    @app.exception_handler(PaymentError)
    async def payment_error(request, error):
        return error_response(
            error.status_code,
            {404: "not_found", 409: "conflict"}[error.status_code],
            error.message,
        )

    @app.get("/health", response_model=Health, dependencies=no_query)
    def health():
        with database.connection() as connection:
            connection.execute("SELECT 1")
        return {"status": "ok"}

    @app.post(
        "/payments",
        response_model=Payment,
        status_code=201,
        responses={200: {"model": Payment, "description": "Original saved response"}},
        dependencies=no_query,
    )
    def create_payment(data: PaymentCreate, key: OperationKey, response: Response):
        payment, created = service.create_payment(data, key)
        response.status_code = 201 if created else 200
        return payment

    @app.get("/payments/{payment_id}", response_model=Payment, dependencies=no_query)
    def get_payment(payment_id: RecordId):
        return service.get_payment(payment_id)

    @app.post(
        "/payments/{payment_id}/refunds",
        response_model=Refund,
        status_code=201,
        responses={200: {"model": Refund, "description": "Original saved response"}},
        dependencies=no_query,
    )
    def create_refund(
        payment_id: RecordId, data: RefundCreate, key: OperationKey, response: Response
    ):
        refund, created = service.create_refund(payment_id, data, key)
        response.status_code = 201 if created else 200
        return refund

    @app.get("/payments/{payment_id}/refunds", response_model=RefundPage)
    def list_refunds(payment_id: RecordId, query: Annotated[Pagination, Query()]):
        return service.list_refunds(payment_id, query)

    return app
