# Learning guide — Payment Processing Simulator

All personal learning remains **pending**. Use synthetic integer amounts only;
never add real card details, banking credentials or provider integrations.

## New concepts

| Concept | Example |
| --- | --- |
| Exact representation | USD cents are bounded integers, never binary floats |
| Immutable operation | Payment/refund records are inserted, not rewritten |
| Derived view | Current payment state comes from outcome and cumulative refunds |
| Saved-result idempotency | An equal replay returns the original stored response |
| Global key scope | Operation and target distinguish requests sharing one namespace |
| Cross-row invariant | Sum of refunds cannot exceed the approved amount |

## Source-reading order

1. Run the README's synthetic approval/refund example with an isolated database.
2. Read `src/payment_simulator/models.py`: locate integer bounds, exact USD currency,
   explicit outcomes and public response shapes.
3. Read `database.py`: identify payment, refund and idempotency relationships and
   constraints.
4. Read `service.py`: trace canonical request comparison, new-operation insertion
   and saved result; then compare payment GET's derived state.
5. Trace refund sum checking and rollback under the same writer transaction.
6. Read `app.py`, `http_support.py` and `cli.py`: connect keys, statuses, body limits
   and explicit loopback configuration.
7. Read tests and scripts: identify snapshot replay, competing refunds, concurrent
   same-key requests, persistence and clean installed execution.

## Prediction exercises

Predict status, row count and totals before using synthetic cases.

1. Compare an integer amount with a numeric string, float and boolean. Which pass?
2. Create a simulated decline. Why can the HTTP response be `201`?
3. Refund an approved payment partially, then fully. Predict current state and
   remaining cents after each operation.
4. Attempt another refund after full refund. What remains unchanged?
5. Try refunding a declined payment. Is its positive original amount refundable?
6. Replay creation after later refunds. Compare the saved response with current GET.
7. Omit default currency, then replay with explicit `USD`. Should it compare equal?
8. Reuse a payment-creation key for a refund or another payment target. Why conflict?
9. Fail a refund for insufficient remaining balance. Has a new idempotency key been
   stored, or can that key identify a later valid request?
10. Let two refunds compete for a balance that only one can consume. Predict the
    allowed total and number of successful records.

## Debugging exercises

1. **Money types:** locate strict integer validation and SQL constraints. Explain
   why rounding incoming floats is not equivalent to rejecting them.
2. **Derived versus saved:** find the separate code paths for payment GET and
   creation replay. Prove a differing response can be intentional.
3. **Canonical request:** inspect operation, target and defaulted payload values.
   Explain why raw JSON text equality would be inappropriate.
4. **Atomic result:** inject a failure while saving an idempotency result after an
   operation insert. Verify neither persists through another connection.
5. **Refund race:** identify when the writer transaction begins relative to reading
   the refund sum. Describe the oversubscription race without that boundary.
6. **Concurrent replay:** inspect synchronization in a same-key test; verify one
   record without relying on sleeps.
7. **Persistence:** recreate the app and verify both current totals and saved replay
   survive, without printing any real financial information.
8. **Packaging:** explain the wheel verifier's isolated import outside the checkout.

## Interview questions

- Why represent amounts in integer cents?
- Why can a declined simulation still be a successfully created resource?
- How can immutable stored rows produce a changing current state?
- Why must operation and idempotency result commit together?
- Why does replay return an original snapshot while GET returns current totals?
- What belongs in a canonical idempotency request?
- Why must a refund cap check and refund insertion share a transaction?
- What can the local database guarantee about concurrent requests?
- What new problems would an actual external payment provider introduce?
- Why does API immutability not make a ledger tamper-proof?

## Reserved independent challenge — unimplemented

Add a synthetic reconciliation endpoint that calculates approved, refunded and net
amounts over a UTC date interval. Define inclusive/exclusive boundaries and whether
refunds are selected by their own creation time or by their parent payment's time.
State how declines and refunds of older payments affect the report.

Use integer arithmetic, parameterized queries and a consistent read snapshot.
Add focused tests for empty intervals, boundary instants, declines, partial/full
refunds, refunds crossing interval boundaries and concurrent updates. Keep the
scope synthetic and document every aggregation decision.

Run quality and installed-wheel checks and explain your implementation before
marking independent practice complete. No reconciliation endpoint exists now.

| Personal activity | Status |
| --- | --- |
| Documentation review | Pending |
| Source walkthrough | Pending |
| Independent reconciliation change | Pending |

**Implemented** describes verified engineering delivery. **Completed** requires
genuine verification of the personal learning activities above.

Primary references: [SQLite transactions](https://www.sqlite.org/lang_transaction.html),
[foreign keys](https://www.sqlite.org/foreignkeys.html) and
[Pydantic strict mode](https://docs.pydantic.dev/latest/concepts/strict_mode/).
