"""CCC-914: an abandoned CCC_EPHEMERAL server exits; a used one does not."""
import time

import pytest

from ccc_server import conv_reader, ephemeral_idle


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(ephemeral_idle, "_last_request", None)
    monkeypatch.delenv(ephemeral_idle.ENV, raising=False)
    monkeypatch.setenv("CCC_EPHEMERAL", "1")


def test_timeout_only_applies_to_ephemeral_instances(monkeypatch):
    assert ephemeral_idle.timeout_s() == ephemeral_idle.DEFAULT_TIMEOUT_S
    monkeypatch.setenv(ephemeral_idle.ENV, "7200")
    assert ephemeral_idle.timeout_s() == 7200
    monkeypatch.setenv(ephemeral_idle.ENV, "junk")
    assert ephemeral_idle.timeout_s() == ephemeral_idle.DEFAULT_TIMEOUT_S
    monkeypatch.setenv(ephemeral_idle.ENV, "0")
    assert ephemeral_idle.timeout_s() is None
    monkeypatch.delenv(ephemeral_idle.ENV)
    monkeypatch.delenv("CCC_EPHEMERAL")
    assert ephemeral_idle.timeout_s() is None
    assert ephemeral_idle.start() is None


def test_recent_request_here_or_in_the_reader_keeps_it_alive():
    long_ago = time.monotonic() - 100
    assert ephemeral_idle.idle_s(long_ago) >= 100
    assert ephemeral_idle.idle_s(long_ago, lambda: None) >= 100
    assert ephemeral_idle.idle_s(long_ago, lambda: 3.0) == 3.0
    ephemeral_idle.note_request()
    assert ephemeral_idle.idle_s(long_ago) < 1


def test_watch_stops_only_after_the_quiet_period(monkeypatch):
    monkeypatch.setenv(ephemeral_idle.ENV, "0.6")
    stopped = []
    started = time.monotonic()
    thread = ephemeral_idle.start(stop=lambda limit: stopped.append(time.monotonic()))
    time.sleep(0.4)
    ephemeral_idle.note_request()
    thread.join(5)
    assert len(stopped) == 1 and stopped[0] - started >= 0.95


def test_reader_reports_its_own_quiet_time():
    assert conv_reader._handle_op({"op": "http_idle"}) == {"ok": True, "idle": None}
    ephemeral_idle.note_request()
    assert conv_reader._handle_op({"op": "http_idle"})["idle"] < 1
