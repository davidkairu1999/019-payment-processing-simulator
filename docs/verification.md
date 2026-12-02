# Verification — Project 019

Observed with Python 3.12 and the pinned project-local environment. Evidence recorded at 2026-12-02T07:33:17.375612+00:00.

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

The [actual installed HTTP transcript](demo.txt) and rendered image use synthetic data.
Tests and demonstrations use only in-process or owned loopback services. Dependency
installation and vulnerability auditing are separate network-enabled development steps.
The reproducible quality commands are in README and `.github/workflows/ci.yml`.

Coverage measures in-process execution. Installed subprocess paths are verified
separately and are not added to the percentages. Uncovered defensive/error paths
remain visible in the generated coverage report; no arbitrary target was imposed.
Starlette emits an observed deprecation warning for its HTTPX-based TestClient
compatibility; the pinned supported combination passes and the warning is not
suppressed. Dependency versions are pinned, not hash locked. Audit results describe
known advisories at execution time and do not guarantee future vulnerability absence.

Public release, matching CI and consolidated portfolio/index evidence are recorded
in [project-report.md](project-report.md). Personal documentation review, code
walkthrough and the reserved independent challenge remain pending.
