# Architecture — Payment Processing Simulator

## Simulation and layers

This service manipulates synthetic database records only. Explicit `approve` and
`decline` inputs determine the simulated outcome; no card network, bank or payment
provider is called. There are no card, CVV, bank credential or customer fields.

`app.py` adapts FastAPI requests, `models.py` validates strict bounded values,
`service.py` coordinates operations/idempotency and `database.py` owns SQLite
schema/file checks and transaction cleanup. The factory accepts an initialized
database and injected UTC clock. `http_support.py` caps bodies and sanitizes errors;
the CLI binds to `127.0.0.1` only.

## Records and derived state

Payments store their original amount, USD currency, simulated outcome and creation
time. Refunds are separate rows related to a payment, with positive amounts and
creation times. Service operations never update or delete either kind of row.
Idempotency records associate one global key with its canonical request and saved
response. This preserves application history but is not a tamper-evident ledger.
The tables are `payments`, `refunds` and `idempotency_records`; the
`refunds_payment(payment_id, id)` index supports ordered refund history. Canonical
requests and response snapshots are bounded JSON with sorted object keys.

The current payment view derives `refunded_cents` by summing refund rows. An
approved payment is approved, partially refunded or refunded according to that
sum. Its remaining amount is original minus refunded. A declined payment has
zero refunded/remaining amounts and cannot accept refunds. The original outcome
never changes when the derived state changes.

Amounts are strict integers from 1 to 100,000,000 USD cents. Integer arithmetic
makes operations exact within these bounds and avoids binary floating-point
rounding. SQLite constraints reinforce positive bounded amounts and foreign-key
relationships; service transactions enforce the cross-row cumulative refund cap.

## Atomic creation and saved-response replay

Payment and refund endpoints share one database-wide idempotency namespace. The
canonical comparison includes operation, target payment when present and validated
payload, including defaults. Equal keys with unequal requests produce `409`.

Within `BEGIN IMMEDIATE`, an operation first handles an existing key or performs
the permitted insertion and saves its result snapshot. These writes commit
together. A crash/failure before commit cannot leave an operation without its
idempotency result or a result without the operation.

The first stored result returns `201`; equal replay returns the saved original
body with `200`. A later GET derives current payment state independently. For
example, a payment's creation replay can still show zero refunded cents after a
refund, while GET correctly reports its current total. This is the documented
snapshot-replay contract rather than stale GET data.

Simulated declines are persisted creation results and retain keys. Rejected refund
attempts, invalid requests or missing targets do not reserve a new key. There is
no key expiry/pruning policy or user-specific namespace in this local MVP.

## Concurrent refund protection

A refund transaction verifies the payment is approved, sums existing refunds and
checks whether the new amount fits the remaining balance. It inserts the refund
and its saved idempotency result before committing. Missing payments return `404`;
declined or excessive refunds return `409` without mutation.

The sum check occurs under the writer transaction. Two requests cannot both read
the same remaining balance and independently commit refunds exceeding the original
amount. The second writer observes the first commit and reevaluates the cap.
Concurrent identical keys resolve to one operation instead of duplicate payments
or refunds. Any later insertion failure rolls back the complete operation.

This is local transactional consistency, not a real-world payment settlement or
distributed exactly-once claim. A real provider introduces external side effects
and failure modes that this simulator deliberately does not model.

## Lifecycle, bounds and safety

Each synchronous operation opens, uses and closes its own connection. Foreign keys
are enabled per connection, reads use a snapshot and mutations use
`BEGIN IMMEDIATE`. A 5,000 ms busy timeout bounds lock waiting. SQL values are
parameterized; public errors never contain raw request, SQL or path details.
See [SQLite transactions](https://www.sqlite.org/lang_transaction.html).

Initialization exclusively creates a new `0600` database and refuses existing
targets/reserved companions. Opening validates application ID `0x50313013`, schema
version `1` and exact schema through a read-only connection. Operations recheck
file properties and device/inode identity before read/write opening without
implicit creation. Paths reject traversal and symlink parents; files must be
regular, singly linked and, on POSIX, current-user-owned with owner-only access.
These checks assume a trusted containing directory and do not defeat hostile races.

Requests are limited to 16 KiB, refund pages to 100 items and offsets to 10,000.
UTC times come from the injected aware clock. The launcher disables access logs
and serves only on loopback. The service accepts synthetic amounts/outcomes, never
actual financial credentials or provider configuration.

## Scope and verification

Meaningful verification covers integer type/range rejection, approval/decline,
partial/full refunds, saved-snapshot replay, global-key conflicts, simultaneous
duplicate operations, competing refunds, rollback and restart persistence. Actual
metrics and installed-loopback evidence belong in verification.

There is no authentication, public hosting, card processing, settlement, chargeback
handling, exchange conversion, automatic migration, backups or retained-data quota.
The project makes no PCI compliance or production-suitability claim. Synthetic
reconciliation over a UTC interval remains the independent learner challenge.
