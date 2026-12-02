"""Actual concurrent requests and atomic operation/idempotency persistence."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier


def synchronize_writers(app, monkeypatch):
    original = app.state.database.connection
    ready = Barrier(2)

    @contextmanager
    def synchronized(*, write=False):
        if write:
            ready.wait(timeout=10)
        with original(write=write) as connection:
            yield connection

    monkeypatch.setattr(app.state.database, "connection", synchronized)
    return original


def test_actual_concurrent_identical_requests_create_one_payment_and_key(
    client, app, monkeypatch
):
    original = synchronize_writers(app, monkeypatch)

    def submit(_):
        return client.post(
            "/payments",
            json={"amount_cents": 100, "outcome": "approve"},
            headers={"Idempotency-Key": "synthetic-shared"},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(submit, range(2)))
    assert sorted(response.status_code for response in responses) == [200, 201]
    assert responses[0].json() == responses[1].json()
    with original() as connection:
        assert connection.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 1
        assert (
            connection.execute("SELECT COUNT(*) FROM idempotency_records").fetchone()[0]
            == 1
        )


def test_competing_refunds_cannot_exceed_original_amount(client, app, monkeypatch):
    response = client.post(
        "/payments",
        json={"amount_cents": 100, "outcome": "approve"},
        headers={"Idempotency-Key": "synthetic-payment"},
    )
    assert response.status_code == 201
    identifier = response.json()["id"]
    original = synchronize_writers(app, monkeypatch)

    def submit(index):
        return client.post(
            f"/payments/{identifier}/refunds",
            json={"amount_cents": 70},
            headers={"Idempotency-Key": f"synthetic-refund-{index}"},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(submit, range(2)))
    assert sorted(response.status_code for response in responses) == [201, 409]
    current = client.get(f"/payments/{identifier}").json()
    assert current["refunded_cents"] == 70 and current["remaining_cents"] == 30
    with original() as connection:
        assert connection.execute(
            "SELECT COUNT(*),SUM(amount_cents) FROM refunds"
        ).fetchone()[:] == (1, 70)
        assert (
            connection.execute("SELECT COUNT(*) FROM idempotency_records").fetchone()[0]
            == 2
        )


def test_idempotency_insert_failure_rolls_back_payment_and_refund_records(
    client, app, monkeypatch
):
    original = app.state.database.connection

    class FailingKeyInsert:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, statement, parameters=()):
            if "INSERT INTO idempotency_records" in statement:
                raise sqlite3.OperationalError("synthetic-private-key-write-detail")
            return self.connection.execute(statement, parameters)

    @contextmanager
    def failing(*, write=False):
        with original(write=write) as connection:
            yield FailingKeyInsert(connection) if write else connection

    monkeypatch.setattr(app.state.database, "connection", failing)
    payment_request = {"amount_cents": 100, "outcome": "approve"}
    payment_headers = {"Idempotency-Key": "synthetic-payment"}
    failed = client.post("/payments", json=payment_request, headers=payment_headers)
    assert failed.status_code == 503
    with original() as connection:
        assert connection.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 0
        assert (
            connection.execute("SELECT COUNT(*) FROM idempotency_records").fetchone()[0]
            == 0
        )
    monkeypatch.setattr(app.state.database, "connection", original)
    created = client.post("/payments", json=payment_request, headers=payment_headers)
    assert created.status_code == 201
    identifier = created.json()["id"]
    monkeypatch.setattr(app.state.database, "connection", failing)
    failed = client.post(
        f"/payments/{identifier}/refunds",
        json={"amount_cents": 50},
        headers={"Idempotency-Key": "synthetic-refund"},
    )
    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "database_unavailable"
    assert "synthetic-private" not in failed.text
    assert client.get(f"/payments/{identifier}").json() == created.json()
    with original() as connection:
        assert connection.execute("SELECT COUNT(*) FROM refunds").fetchone()[0] == 0
        assert (
            connection.execute("SELECT COUNT(*) FROM idempotency_records").fetchone()[0]
            == 1
        )
    monkeypatch.setattr(app.state.database, "connection", original)
    assert (
        client.post(
            f"/payments/{identifier}/refunds",
            json={"amount_cents": 50},
            headers={"Idempotency-Key": "synthetic-refund"},
        ).status_code
        == 201
    )


def test_late_commit_failure_rolls_back_both_record_and_key(client, app, monkeypatch):
    original = app.state.database.connection

    @contextmanager
    def failing(*, write=False):
        with original(write=write) as connection:
            yield connection
            if write:
                raise sqlite3.OperationalError("synthetic-private-commit-detail")

    monkeypatch.setattr(app.state.database, "connection", failing)
    response = client.post(
        "/payments",
        json={"amount_cents": 100, "outcome": "approve"},
        headers={"Idempotency-Key": "synthetic-payment"},
    )
    assert response.status_code == 503
    with original() as connection:
        assert connection.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 0
        assert (
            connection.execute("SELECT COUNT(*) FROM idempotency_records").fetchone()[0]
            == 0
        )
