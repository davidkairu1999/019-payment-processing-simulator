"""Exact cents, immutable snapshots and bounded cumulative simulated refunds."""

import socket
from datetime import UTC, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from payment_simulator.app import create_app

MAXIMUM = 100_000_000


def create(client, amount=101, *, outcome="approve", key="synthetic-payment"):
    response = client.post(
        "/payments",
        json={"amount_cents": amount, "outcome": outcome},
        headers={"Idempotency-Key": key},
    )
    assert response.status_code == 201
    payment = response.json()
    assert set(payment) == {
        "id",
        "amount_cents",
        "currency",
        "outcome",
        "state",
        "refunded_cents",
        "remaining_cents",
        "created_at",
    }
    return payment


def refund(client, identifier, amount, key="synthetic-refund"):
    return client.post(
        f"/payments/{identifier}/refunds",
        json={"amount_cents": amount},
        headers={"Idempotency-Key": key},
    )


def assert_error(response, status, code):
    assert response.status_code == status
    data = response.json()
    assert set(data) == {"error"}
    assert set(data["error"]) == {"code", "message"}
    assert data["error"]["code"] == code
    assert data["error"]["message"]


def test_health_docs_simulated_approval_decline_and_no_network(
    client, clock, monkeypatch
):
    def forbidden_network(*args, **kwargs):
        raise AssertionError("External payment access is forbidden.")

    monkeypatch.setattr(socket, "getaddrinfo", forbidden_network)
    monkeypatch.setattr(socket, "create_connection", forbidden_network)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/docs").status_code == 200
    assert (
        "/payments/{payment_id}/refunds" in client.get("/openapi.json").json()["paths"]
    )
    approved = create(client, 1)
    assert approved["state"] == "approved" and approved["currency"] == "USD"
    assert approved["refunded_cents"] == 0 and approved["remaining_cents"] == 1
    assert datetime.fromisoformat(approved["created_at"]) == clock.value
    declined = create(client, MAXIMUM, outcome="decline", key="synthetic-decline")
    assert declined["state"] == "declined"
    assert declined["refunded_cents"] == declined["remaining_cents"] == 0
    assert_error(refund(client, declined["id"], 1), 409, "conflict")
    assert client.get(f"/payments/{declined['id']}").json() == declined


def test_exact_partial_and_full_refunds_and_original_snapshot_replays(client, clock):
    original = create(client, 101)
    identifier = original["id"]
    first = refund(client, identifier, 33)
    assert first.status_code == 201
    first_refund = first.json()
    assert set(first_refund) == {
        "id",
        "payment_id",
        "amount_cents",
        "currency",
        "created_at",
    }
    assert first_refund["amount_cents"] == 33 and first_refund["currency"] == "USD"
    current = client.get(f"/payments/{identifier}").json()
    assert current["state"] == "partially_refunded"
    assert current["refunded_cents"] == 33 and current["remaining_cents"] == 68
    clock.value += timedelta(minutes=1)
    second = refund(client, identifier, 68, "synthetic-refund-two")
    assert second.status_code == 201
    current = client.get(f"/payments/{identifier}").json()
    assert current["state"] == "refunded"
    assert current["refunded_cents"] == 101 and current["remaining_cents"] == 0
    assert type(current["refunded_cents"]) is int
    replay = client.post(
        "/payments",
        json={"amount_cents": 101, "currency": "USD", "outcome": "approve"},
        headers={"Idempotency-Key": "synthetic-payment"},
    )
    assert replay.status_code == 200 and replay.json() == original
    repeated_refund = refund(client, identifier, 33)
    assert repeated_refund.status_code == 200 and repeated_refund.json() == first_refund
    assert_error(refund(client, identifier, 1, "synthetic-excess"), 409, "conflict")
    history = client.get(f"/payments/{identifier}/refunds").json()
    assert history == {
        "items": [first_refund, second.json()],
        "total": 2,
        "limit": 20,
        "offset": 0,
    }
    assert client.get(f"/payments/{identifier}").json() == current
    for method in (client.patch, client.delete):
        assert_error(method(f"/payments/{identifier}"), 405, "method_not_allowed")
        assert_error(
            method(f"/payments/{identifier}/refunds"), 405, "method_not_allowed"
        )


@pytest.mark.parametrize(
    "case",
    [
        "zero",
        "negative",
        "overflow",
        "boolean",
        "float",
        "decimal-string",
        "integer-string",
        "null",
    ],
)
def test_payment_and_refund_amounts_require_bounded_positive_integers(client, case):
    values = {
        "zero": 0,
        "negative": -1,
        "overflow": MAXIMUM + 1,
        "boolean": True,
        "float": 1.5,
        "decimal-string": "1.00",
        "integer-string": "1",
        "null": None,
    }
    amount = values[case]
    response = client.post(
        "/payments",
        json={"amount_cents": amount, "outcome": "approve"},
        headers={"Idempotency-Key": "synthetic-invalid"},
    )
    assert_error(response, 422, "invalid_request")
    payment = create(client)
    assert_error(refund(client, payment["id"], amount), 422, "invalid_request")
    assert client.get(f"/payments/{payment['id']}").json() == payment


@pytest.mark.parametrize(
    "case", ["currency", "outcome", "missing-outcome", "card", "cvv", "bank"]
)
def test_unsupported_currency_outcome_and_financial_fields_are_rejected(client, case):
    data = {"amount_cents": 100, "outcome": "approve"}
    changes = {
        "currency": ("currency", "EUR"),
        "outcome": ("outcome", "random"),
        "card": ("card_number", "synthetic-forbidden"),
        "cvv": ("cvv", "synthetic-forbidden"),
        "bank": ("bank_account", "synthetic-forbidden"),
    }
    if case == "missing-outcome":
        del data["outcome"]
    else:
        field, value = changes[case]
        data[field] = value
    assert_error(
        client.post(
            "/payments", json=data, headers={"Idempotency-Key": "synthetic-key"}
        ),
        422,
        "invalid_request",
    )


def test_global_keys_conflict_across_payload_operations_and_payment_targets(client):
    first = create(client, 100)
    second = create(client, 100, key="synthetic-second")
    for changes in ({"amount_cents": 101}, {"outcome": "decline"}):
        response = client.post(
            "/payments",
            json={"amount_cents": 100, "outcome": "approve"} | changes,
            headers={"Idempotency-Key": "synthetic-payment"},
        )
        assert_error(response, 409, "conflict")
    assert_error(refund(client, first["id"], 1, "synthetic-payment"), 409, "conflict")
    created_refund = refund(client, first["id"], 20)
    assert created_refund.status_code == 201
    assert_error(refund(client, first["id"], 21), 409, "conflict")
    assert_error(refund(client, second["id"], 20), 409, "conflict")
    response = client.post(
        "/payments",
        json={"amount_cents": 20, "outcome": "approve"},
        headers={"Idempotency-Key": "synthetic-refund"},
    )
    assert_error(response, 409, "conflict")
    assert client.get(f"/payments/{first['id']}").json()["refunded_cents"] == 20
    assert client.get(f"/payments/{second['id']}").json()["refunded_cents"] == 0


def test_refusals_do_not_consume_keys_but_declined_payment_does(client):
    payment = create(client, 100)
    assert_error(
        refund(client, payment["id"], 101, "synthetic-reusable"), 409, "conflict"
    )
    assert refund(client, payment["id"], 100, "synthetic-reusable").status_code == 201
    assert_error(refund(client, 99999, 1, "synthetic-missing"), 404, "not_found")
    create(client, 1, key="synthetic-missing")
    declined = create(client, 1, outcome="decline", key="synthetic-declined")
    assert_error(
        refund(client, declined["id"], 1, "synthetic-declined-refund"), 409, "conflict"
    )
    create(client, 1, key="synthetic-declined-refund")
    response = client.post(
        "/payments",
        json={"amount_cents": 1, "outcome": "approve"},
        headers={"Idempotency-Key": "synthetic-declined"},
    )
    assert_error(response, 409, "conflict")


@pytest.mark.parametrize("case", ["missing", "empty", "duplicate", "invalid", "long"])
def test_creation_and_refund_need_one_bounded_idempotency_key(client, case):
    payment = create(client)
    headers = {
        "missing": [],
        "empty": [("Idempotency-Key", "")],
        "duplicate": [("Idempotency-Key", "first"), ("Idempotency-Key", "second")],
        "invalid": [("Idempotency-Key", "bad key")],
        "long": [("Idempotency-Key", "x" * 65)],
    }
    for endpoint, payload in (
        ("/payments", {"amount_cents": 1, "outcome": "approve"}),
        (f"/payments/{payment['id']}/refunds", {"amount_cents": 1}),
    ):
        assert_error(
            client.post(endpoint, json=payload, headers=headers[case]),
            422,
            "invalid_request",
        )


def test_full_maximum_refund_utc_timestamps_and_pagination(client, clock):
    clock.value = datetime(2026, 12, 2, 15, tzinfo=timezone(timedelta(hours=3)))
    payment = create(client, MAXIMUM)
    response = refund(client, payment["id"], MAXIMUM)
    assert response.status_code == 201 and response.json()["amount_cents"] == MAXIMUM
    created = datetime.fromisoformat(response.json()["created_at"])
    assert created == datetime(2026, 12, 2, 12, tzinfo=UTC)
    assert created.utcoffset() == timedelta(0)
    page = client.get(
        f"/payments/{payment['id']}/refunds", params={"limit": 1, "offset": 1}
    ).json()
    assert page == {"items": [], "total": 1, "limit": 1, "offset": 1}
    for params in (
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"offset": 10001},
        {"unexpected": "value"},
    ):
        assert_error(
            client.get(f"/payments/{payment['id']}/refunds", params=params),
            422,
            "invalid_request",
        )
    assert_error(client.get("/payments/99999"), 404, "not_found")
    assert_error(client.get("/payments/99999/refunds"), 404, "not_found")


def test_records_and_original_idempotency_snapshots_persist_on_restart(
    client, db_path, clock
):
    payment = create(client)
    first_refund = refund(client, payment["id"], 33)
    assert first_refund.status_code == 201
    current = client.get(f"/payments/{payment['id']}").json()
    with TestClient(create_app(db_path, clock=clock)) as reopened:
        assert reopened.get(f"/payments/{payment['id']}").json() == current
        replay = reopened.post(
            "/payments",
            json={"amount_cents": 101, "outcome": "approve"},
            headers={"Idempotency-Key": "synthetic-payment"},
        )
        assert replay.status_code == 200 and replay.json() == payment
        replay_refund = refund(reopened, payment["id"], 33)
        assert (
            replay_refund.status_code == 200
            and replay_refund.json() == first_refund.json()
        )
