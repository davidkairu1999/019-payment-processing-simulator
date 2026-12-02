"""Exact synthetic amounts, append-only operations and durable replay snapshots."""

import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime

from .database import Database
from .models import Pagination, PaymentCreate, RefundCreate


def utcnow() -> datetime:
    return datetime.now(UTC)


class PaymentError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _json(value: dict) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _replay(
    connection: sqlite3.Connection, key: str, operation: str, request_json: str
) -> dict | None:
    row = connection.execute(
        "SELECT operation, request_json, response_json FROM idempotency_records "
        "WHERE key = ?",
        (key,),
    ).fetchone()
    if row is None:
        return None
    if row["operation"] != operation or row["request_json"] != request_json:
        raise PaymentError(409, "Idempotency key belongs to another request.")
    # This is the original response snapshot, never a recomputed current view.
    return json.loads(row["response_json"])


def _remember(
    connection: sqlite3.Connection,
    key: str,
    operation: str,
    request_json: str,
    response: dict,
    created_at: str,
) -> None:
    connection.execute(
        "INSERT INTO idempotency_records "
        "(key, operation, request_json, response_json, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (key, operation, request_json, _json(response), created_at),
    )


def _payment(connection: sqlite3.Connection, payment_id: int) -> dict:
    row = connection.execute(
        "SELECT id, amount_cents, currency, outcome, created_at "
        "FROM payments WHERE id = ?",
        (payment_id,),
    ).fetchone()
    if row is None:
        raise PaymentError(404, "Payment not found.")
    payment = dict(row)
    refunded = connection.execute(
        "SELECT COALESCE(sum(amount_cents), 0) FROM refunds WHERE payment_id = ?",
        (payment_id,),
    ).fetchone()[0]
    payment["refunded_cents"] = refunded
    if payment["outcome"] == "decline":
        payment["state"] = "declined"
        payment["remaining_cents"] = 0
    else:
        payment["remaining_cents"] = payment["amount_cents"] - refunded
        payment["state"] = (
            "refunded"
            if refunded == payment["amount_cents"]
            else "partially_refunded"
            if refunded
            else "approved"
        )
    return payment


class PaymentService:
    def __init__(self, database: Database, *, clock: Callable[[], datetime] = utcnow):
        self.database = database
        self.clock = clock

    def _now(self) -> datetime:
        now = self.clock()
        if (
            not isinstance(now, datetime)
            or now.tzinfo is None
            or now.utcoffset() is None
        ):
            raise ValueError("Clock must return an aware datetime.")
        return now.astimezone(UTC)

    def create_payment(self, data: PaymentCreate, key: str) -> tuple[dict, bool]:
        operation = "create_payment"
        request_json = _json({"operation": operation, "payload": data.model_dump()})
        with self.database.connection(write=True) as connection:
            original = _replay(connection, key, operation, request_json)
            if original is not None:
                return original, False
            now = self._now().isoformat(timespec="microseconds")
            inserted = connection.execute(
                "INSERT INTO payments (amount_cents, currency, outcome, created_at) "
                "VALUES (?, ?, ?, ?)",
                (data.amount_cents, data.currency, data.outcome, now),
            )
            payment = _payment(connection, inserted.lastrowid)
            _remember(connection, key, operation, request_json, payment, now)
            return payment, True

    def get_payment(self, payment_id: int) -> dict:
        with self.database.connection() as connection:
            return _payment(connection, payment_id)

    def create_refund(
        self, payment_id: int, data: RefundCreate, key: str
    ) -> tuple[dict, bool]:
        operation = "create_refund"
        request_json = _json(
            {
                "operation": operation,
                "payment_id": payment_id,
                "payload": data.model_dump(),
            }
        )
        with self.database.connection(write=True) as connection:
            original = _replay(connection, key, operation, request_json)
            if original is not None:
                return original, False
            payment = _payment(connection, payment_id)
            if payment["outcome"] == "decline":
                raise PaymentError(409, "Declined payments cannot be refunded.")
            if data.amount_cents > payment["remaining_cents"]:
                raise PaymentError(409, "Refund exceeds the remaining payment amount.")
            # The writer lock protects both the sum above and this insert from
            # competing refunds. All arithmetic remains integer cents.
            now = self._now()
            if now < datetime.fromisoformat(payment["created_at"]):
                raise ValueError("Clock cannot precede payment creation.")
            created_at = now.isoformat(timespec="microseconds")
            inserted = connection.execute(
                "INSERT INTO refunds (payment_id, amount_cents, created_at) "
                "VALUES (?, ?, ?)",
                (payment_id, data.amount_cents, created_at),
            )
            refund = {
                "id": inserted.lastrowid,
                "payment_id": payment_id,
                "amount_cents": data.amount_cents,
                "currency": "USD",
                "created_at": created_at,
            }
            _remember(connection, key, operation, request_json, refund, created_at)
            return refund, True

    def list_refunds(self, payment_id: int, query: Pagination) -> dict:
        with self.database.connection() as connection:
            _payment(connection, payment_id)
            total = connection.execute(
                "SELECT count(*) FROM refunds WHERE payment_id = ?", (payment_id,)
            ).fetchone()[0]
            rows = connection.execute(
                "SELECT id, payment_id, amount_cents, created_at FROM refunds "
                "WHERE payment_id = ? ORDER BY id LIMIT ? OFFSET ?",
                (payment_id, query.limit, query.offset),
            ).fetchall()
            return {
                "items": [{**dict(row), "currency": "USD"} for row in rows],
                "total": total,
                "limit": query.limit,
                "offset": query.offset,
            }
