# Project 019 — Payment Processing Simulator

**Local application verification: PASS. Publication and shared integration: pending verification.**
Personal documentation review, walkthrough and independent practice remain pending.

## Implemented endpoints and behavior

- GET /health, generated /openapi.json and local /docs.
- POST /payments and GET /payments/{id} with strict positive amounts of 1–100,000,000 USD cents and explicit simulated approve/decline outcomes.
- POST/GET /payments/{id}/refunds with partial/full refunds, immutable API records, bounded ordered history and rejection of declines or cumulative excess.
- Global Idempotency-Key scope includes operation and target: new results return 201, equal replays return the original saved snapshot with 200, differing requests return 409.
- Current GET state derives approved, declined, partially_refunded or refunded from stored records; operation and idempotency snapshot commit together.

## Database, architecture and safety

FastAPI/Pydantic contracts call a synthetic payment service using scoped SQLite transactions. Immutable API payment/refund rows produce current derived totals, while global idempotency records store canonical operation/target requests and original response snapshots atomically. An injected UTC clock and owned-database checks support deterministic local operation.

- Use strict bounded USD integer cents only; never accept card, CVV, bank credential or provider fields.
- Keep payment/refund records unchanged through the API and derive current totals; avoid tamper-proof or audited-ledger claims.
- Include operation/target in canonical key comparisons and persist original result snapshots in the same BEGIN IMMEDIATE transaction as the operation.
- Bind to 127.0.0.1, require exclusive owned database initialization, cap bodies at 16 KiB and simulate every outcome without external providers.

## Actual quality evidence

| Check | Actual result |
|---|---|
| Ruff lint / formatting | Passed |
| Automated pytest tests | 51 passed |
| Statement coverage | 407/455 = 89.45% |
| Branch coverage | 67/90 = 74.44% |
| Combined coverage | 86.97% |
| Dependency consistency | No broken requirements |
| Vulnerability audit | Zero known findings across 53 pinned dependencies |
| Source distribution / wheel | Built successfully |
| Clean installed wheel | Passed outside the source checkout; isolated import and both entry points |
| Installed loopback HTTP smoke | Passed with actual local servers |

Tests cover strict bounded integer USD cents and exact arithmetic, approval/decline and rejected financial fields, saved original payment/refund response snapshots versus current GET totals, global operation/target key conflicts, synchronized duplicate payment requests (201 and 200) and competing refunds (201 and 409), operation/key insertion and late-commit rollback, retry after failure and restart persistence.


Actual clean installed-wheel HTTP demo verified a synthetic 1500-cent approval, normalized original-response replay, conflicting key reuse (409), exact 400-cent and 1100-cent refunds, current partial/full refund totals, and replay of the original approved snapshot after full refund. Excessive and declined-payment refunds were rejected (409), and a non-integer amount was rejected (422). No real money, card data or provider was used.

See [verification.md](verification.md), [actual HTTP transcript](demo.txt) and
[demonstration image](demo.png). These results use synthetic data only.

## Learning artifacts and reserved challenge

Read [architecture.md](architecture.md) and [learning-guide.md](learning-guide.md).
The guide contains source-reading order, explanations, prediction/debugging
exercises and interview questions.

Reserved change: **Add a synthetic reconciliation endpoint calculating approved, refunded and net amounts over a UTC date interval.** It is deliberately not implemented.
No personal learning completion is claimed.

## Draft résumé evidence

Built a local FastAPI payment simulator with exact integer-cent arithmetic, atomic saved-response idempotency and transactional refund caps under concurrent requests. Verified with 51 automated tests, including synchronized duplicate payments, competing refunds and transaction rollback, plus a clean installed-wheel loopback demo; personal learning remains pending.

Review this wording against personal understanding before using it. It describes
implemented evidence, not personal mastery or production experience.

## Limitations and release status

Trusted local simulation only; no real money, card/bank data, payment providers, authentication, public backend, settlement, chargebacks, exchange rates, automatic migrations, backups or retained-data quota. API immutability is not tamper-proof storage. No PCI compliance or production-suitability claim. SQLite serializes writers; file checks do not eliminate hostile races. Reconciliation remains unimplemented.

Intended authorized repository: [davidkairu1999/019-payment-processing-simulator](https://github.com/davidkairu1999/019-payment-processing-simulator).
No local application blocker remains. Actual publication, matching CI, portfolio
deployment/live checks and index synchronization will be recorded after verification.
