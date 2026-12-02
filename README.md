# Project 019 — Payment Processing Simulator

A local FastAPI simulation of payment approval, decline and refunds using exact
integer USD cents, atomic idempotency records and SQLite transactions. **No real
money moves, and no payment provider or financial institution is contacted.**

Quality and release evidence are in [verification](docs/verification.md) and the
[project report](docs/project-report.md). Personal documentation review, walkthrough
and independent practice remain **pending**. This project makes no PCI compliance
or production-suitability claim.

## Install and run

Use Python 3.12 from the repository root:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip install --no-build-isolation -e .
payment-simulator --version
mkdir -p .local-data
payment-simulator init-db --database "$PWD/.local-data/payments.sqlite3"
payment-simulator serve --database "$PWD/.local-data/payments.sqlite3" --port 8019
```

Initialization exclusively creates a new owned database and refuses existing
targets, even empty files. Later starts use `serve` with the same path; missing or
unrelated databases are not adopted. The launcher binds only to `127.0.0.1`,
defaults to `8019` and accepts ports `1024`–`65535`. Stop with Ctrl-C. The module
entry point is `python -m payment_simulator`.

Local docs: <http://127.0.0.1:8019/docs>.
Generated schema: <http://127.0.0.1:8019/openapi.json>.
FastAPI, Pydantic and Uvicorn are runtime dependencies; SQLite uses Python's
standard library. Development requirements pin the dependency environment.

For a separate wheel installation:

```bash
python -m build --no-isolation
python3.12 -m venv .qa/wheel-venv
.qa/wheel-venv/bin/python -m pip install --constraint requirements-dev.txt dist/project100_payment_processing_simulator-1.0.0-py3-none-any.whl
.qa/wheel-venv/bin/python -m payment_simulator --version
```

## Synthetic example

With a fresh database and the server running:

```bash
curl -i http://127.0.0.1:8019/health
curl -i -X POST http://127.0.0.1:8019/payments \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: demo-payment-001' \
  -d '{"amount_cents":2500,"currency":"USD","outcome":"approve"}'
curl -i -X POST http://127.0.0.1:8019/payments/1/refunds \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: demo-refund-001' \
  -d '{"amount_cents":500}'
curl -i http://127.0.0.1:8019/payments/1
curl -i 'http://127.0.0.1:8019/payments/1/refunds?limit=10&offset=0'
```

Use returned IDs for an existing database. These amounts are synthetic integers,
not charges against an account. Never supply card numbers, CVVs, banking
credentials or real financial records; there are no supported fields for them.
[The demonstration transcript](docs/demo.txt) contains actual simulated execution.

## API and exact amounts

| Method and path | Behavior | Success |
| --- | --- | --- |
| `GET /health` | Checks database access | `200` |
| `POST /payments` | Stores an explicit simulated approval or decline | `201` new, `200` equal replay |
| `GET /payments/{id}` | Derives current state and refund totals | `200` |
| `POST /payments/{id}/refunds` | Atomically records a permitted refund | `201` new, `200` equal replay |
| `GET /payments/{id}/refunds` | Lists immutable API refund history | `200` |

Payment creation accepts `amount_cents`, optional `currency` (exactly `USD`, the
default) and required `outcome` (`approve` or `decline`). Amounts are strict positive
JSON integers from 1 to 100,000,000 cents, representing a maximum synthetic USD
1,000,000. Strings, floats, booleans, zero and negative amounts are rejected. All
calculations use integer cents, with no binary floating-point money arithmetic.

Payment responses contain `id`, `amount_cents`, `currency`, `outcome`, `state`,
`refunded_cents`, `remaining_cents` and UTC `created_at`. A simulated decline is a
stored result returned with `201`, not an HTTP transport failure.

Refund creation accepts only `amount_cents`, under the same integer bounds.
Responses contain `id`, `payment_id`, `amount_cents`, `currency` and UTC
`created_at`. Declined payments cannot be refunded. Cumulative refunds cannot
exceed the original approved amount; either conflict returns `409` without adding
a refund. Unknown request fields are rejected.

| Current payment state | Meaning |
| --- | --- |
| `declined` | Simulated decline; refunded and remaining amounts are zero |
| `approved` | Approved and no refunds recorded |
| `partially_refunded` | Positive refund total below the original amount |
| `refunded` | Refund total equals the original approved amount |

Payment and refund rows are never updated or deleted by the API. Current GET state
and totals are derived from the original payment and its refund rows. This is
application-level immutability, not a tamper-proof or independently audited ledger.

## Idempotency: saved result versus current state

Payment and refund creation each require exactly one `Idempotency-Key`: 1–64
case-sensitive ASCII alphanumeric/underscore/hyphen characters, starting with an
alphanumeric character. The namespace is global to this database. The canonical
request includes the operation, target payment where applicable and validated
payload. Reusing a key for another operation, target or payload returns `409`.

The operation and its response snapshot are stored in one transaction. A new
successful result returns `201`; an identical replay returns the **original saved
response body** with `200`. Replaying payment creation after later refunds can
therefore still show the original `approved` state and zero refunds. Use
`GET /payments/{id}` for current derived state. This contract intentionally differs
from an API that returns the latest resource on replay.

Failed validation, missing resources and rejected refunds do not store a new key
or partial operation. A simulated decline is a successful stored creation result,
so it does retain its key. Concurrent equal requests create one operation, and
concurrent competing refunds cannot exceed the approved amount.

Refund lists use `items`, `total`, `limit`, `offset` in ascending refund-ID order.
Limit defaults to 20 (1–100), offset to zero (0–10,000). An existing payment can
have an empty page; a missing payment returns `404`. There is no payment-list route.
Only refund listing accepts `limit` and `offset`; other routes accept no query
parameters. Resource IDs are positive signed 64-bit SQLite identifiers.

## Verify and learn

```bash
mkdir -p .qa
python -m ruff check .
python -m ruff format --check .
python -m pytest --cov=payment_simulator --cov-branch --cov-report=term-missing --cov-report=json --cov-report=xml
python -m pip check
python -m pip_audit --disable-pip --no-deps -r requirements-dev.txt
python -m build --no-isolation
python scripts/verify_wheel.py
# Optional: capture a fresh synthetic demonstration.
python scripts/demo.py --output .qa/demo.txt
```

Actual test counts, coverage, audit, installed-wheel smoke and published CI are in
verification. [Architecture](docs/architecture.md) explains the immutable rows,
derived view and transaction boundaries. [The learning guide](docs/learning-guide.md)
provides source order, prediction/debugging exercises and interview questions.

Bodies are capped at 16 KiB. Errors use a sanitized
`{"error":{"code":"...","message":"..."}}` envelope: `422` invalid inputs,
`404` missing payments, `409` conflicts, `413` oversized body, `503` unavailable
storage and generic `500` unexpected failure. There is no real payment data logging.

The service has no provider integration, real money, card/bank fields, authentication,
public backend, settlement, chargebacks, exchange rates, migrations, backups or
retained-data quota. SQLite serializes writers; file checks do not prevent hostile
filesystem races. **Synthetic reconciliation of approved, refunded and net amounts
over a UTC date interval** remains unimplemented as the independent challenge.
All personal learning is pending. Code uses the [MIT license](LICENSE).
