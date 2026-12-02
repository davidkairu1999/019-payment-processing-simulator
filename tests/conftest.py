"""Temporary owned storage and an injected clock; no financial providers."""

from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from payment_simulator.app import create_app
from payment_simulator.database import initialize_database


@dataclass
class MutableClock:
    value: datetime = datetime(2026, 12, 2, 12, tzinfo=UTC)

    def __call__(self):
        return self.value


@pytest.fixture
def clock():
    return MutableClock()


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "synthetic-payments.sqlite3"
    initialize_database(path)
    return path


@pytest.fixture
def app(db_path, clock):
    return create_app(db_path, clock=clock)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client
