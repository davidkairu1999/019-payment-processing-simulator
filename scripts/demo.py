"""Exercise an installed service over owned loopback HTTP using synthetic data."""

import argparse
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


def demonstrate(python: Path, output: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    qa = root / ".qa"
    qa.mkdir(exist_ok=True)
    lines = [
        "PROJECT 019 — ACTUAL INSTALLED SYNTHETIC HTTP DEMONSTRATION",
        "Loopback only. Synthetic USD integer cents; no real money or providers.",
        "UTC timestamps are actual observations, not benchmarks.",
        "",
    ]
    with tempfile.TemporaryDirectory(prefix="smoke-", dir=qa) as temporary:
        database = Path(temporary) / "payments.sqlite3"
        subprocess.run(
            [
                str(python),
                "-I",
                "-m",
                "payment_simulator",
                "init-db",
                "--database",
                str(database),
            ],
            cwd=root.parent,
            check=True,
            capture_output=True,
        )
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        process = subprocess.Popen(
            [
                str(python),
                "-I",
                "-m",
                "payment_simulator",
                "serve",
                "--database",
                str(database),
                "--port",
                str(port),
            ],
            cwd=root.parent,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        base = f"http://127.0.0.1:{port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def request(method, path, expected, payload=None, record=True, headers=None):
            data = json.dumps(payload).encode() if payload is not None else None
            req = urllib.request.Request(
                base + path,
                data=data,
                method=method,
                headers={"Content-Type": "application/json", **(headers or {})},
            )
            try:
                response = opener.open(req, timeout=2)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                status, body = response.status, response.read(65536)
            assert status == expected, (method, path, status)
            result = json.loads(body) if body else None
            if record:
                lines.extend(
                    [
                        f"{method} {path}"
                        + (" headers=" + json.dumps(headers) if headers else "")
                        + (" " + json.dumps(payload) if payload is not None else ""),
                        f"HTTP {status}",
                        json.dumps(result, ensure_ascii=False, sort_keys=True)
                        if result is not None
                        else "(empty body)",
                        "",
                    ]
                )
            return result

        try:
            deadline = time.monotonic() + 10
            while True:
                if process.poll() is not None:
                    raise RuntimeError("Synthetic server exited before readiness.")
                try:
                    request("GET", "/health", 200, record=False)
                    break
                except (urllib.error.URLError, TimeoutError):
                    if time.monotonic() >= deadline:
                        raise RuntimeError(
                            "Synthetic server did not become ready."
                        ) from None
                    time.sleep(0.03)
            assert request("GET", "/health", 200) == {"status": "ok"}
            key = {"Idempotency-Key": "demo-payment-one"}
            payload = {"amount_cents": 1500, "outcome": "approve"}
            payment = request("POST", "/payments", 201, payload, headers=key)
            ident = payment["id"]
            assert payment["state"] == "approved" and payment["remaining_cents"] == 1500
            assert (
                request(
                    "POST",
                    "/payments",
                    200,
                    {**payload, "currency": "USD"},
                    headers=key,
                )
                == payment
            )
            request(
                "POST", "/payments", 409, {**payload, "amount_cents": 1501}, headers=key
            )
            first_key = {"Idempotency-Key": "demo-refund-one"}
            first = request(
                "POST",
                f"/payments/{ident}/refunds",
                201,
                {"amount_cents": 400},
                headers=first_key,
            )
            partial = request("GET", f"/payments/{ident}", 200)
            assert (
                partial["state"] == "partially_refunded"
                and partial["refunded_cents"] == 400
                and partial["remaining_cents"] == 1100
            )
            request(
                "POST",
                f"/payments/{ident}/refunds",
                201,
                {"amount_cents": 1100},
                headers={"Idempotency-Key": "demo-refund-two"},
            )
            complete = request("GET", f"/payments/{ident}", 200)
            assert (
                complete["state"] == "refunded"
                and complete["refunded_cents"] == 1500
                and complete["remaining_cents"] == 0
            )
            assert request("POST", "/payments", 200, payload, headers=key) == payment
            assert (
                request(
                    "POST",
                    f"/payments/{ident}/refunds",
                    200,
                    {"amount_cents": 400},
                    headers=first_key,
                    record=False,
                )
                == first
            )
            request(
                "POST",
                f"/payments/{ident}/refunds",
                409,
                {"amount_cents": 1},
                headers={"Idempotency-Key": "demo-excess-refund"},
            )
            declined = request(
                "POST",
                "/payments",
                201,
                {"amount_cents": 1000, "outcome": "decline"},
                headers={"Idempotency-Key": "demo-declined"},
            )
            assert declined["state"] == "declined" and declined["remaining_cents"] == 0
            request(
                "POST",
                f"/payments/{declined['id']}/refunds",
                409,
                {"amount_cents": 1},
                headers={"Idempotency-Key": "demo-declined-refund"},
            )
            request(
                "POST",
                "/payments",
                422,
                {"amount_cents": 1.5, "outcome": "approve"},
                headers={"Idempotency-Key": "demo-invalid-amount"},
            )
            page = request(
                "GET", f"/payments/{ident}/refunds?limit=1", 200, record=False
            )
            assert page["total"] == 2 and page["items"][0] == first
            request("GET", "/payments/99999", 404)
            request("GET", "/openapi.json", 200, record=False)
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.stderr:
                process.stderr.close()
    output.parent.mkdir(exist_ok=True)
    output.write_text("\n".join(lines), encoding="utf-8")
    print(
        "PASS: installed loopback synthetic payments, original idempotency replay, "
        "exact partial/full refunds, conflicts and integer validation"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--output", type=Path, default=Path(".qa/demo.txt"))
    args = parser.parse_args()
    demonstrate(args.python.absolute(), args.output.absolute())
