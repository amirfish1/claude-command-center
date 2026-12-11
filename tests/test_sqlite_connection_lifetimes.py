import sqlite3
from datetime import datetime, timezone

import pytest

from ccc_server.cloud_relay import IdempotencyStore
from productivity import ProductivityStore


@pytest.fixture
def opened_connections(monkeypatch):
    def capture(store_class):
        connect = store_class._connect
        connections = []

        def tracked_connect(store):
            conn = connect(store)
            # Keep a reference so garbage collection cannot mask a leak.
            connections.append(conn)
            return conn

        monkeypatch.setattr(store_class, "_connect", tracked_connect)
        return connections

    return capture


def assert_closed(connections):
    assert connections
    for conn in connections:
        with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
            conn.execute("SELECT 1")


def test_productivity_releases_connections(opened_connections, tmp_path):
    connections = opened_connections(ProductivityStore)
    database = tmp_path / "productivity.db"
    store = ProductivityStore(database)
    now = datetime.now(timezone.utc)
    store.save_payload({"ok": True})
    store.record_presence(now, active=True, idle_seconds=0)
    store.prune_presence(now=now)

    reopened = ProductivityStore(database)
    assert reopened.load_payload()["payload"] == {"ok": True}
    assert len(reopened.load_presence(now.date(), now.date(), tzinfo=timezone.utc)) == 1
    assert_closed(connections)


def test_relay_releases_connections(opened_connections, tmp_path):
    connections = opened_connections(IdempotencyStore)
    database = str(tmp_path / "relay.db")
    store = IdempotencyStore(database)
    assert store.reserve("demo")
    assert store.is_reserved("demo")
    store.set_last_seq(7)
    store.record_result("demo", {"status": "ok"})

    reopened = IdempotencyStore(database)
    assert reopened.get_last_seq() == 7
    assert reopened.get_result("demo") == {"status": "ok"}
    assert not reopened.is_reserved("demo")
    assert_closed(connections)
