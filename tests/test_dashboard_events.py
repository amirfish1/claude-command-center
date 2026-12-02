import threading
import time
import json
import urllib.error
import urllib.request
import inspect

import pytest


def _hub(*, capacity=4, boot_id="boot-test"):
    from ccc_server.events import DashboardEventHub

    return DashboardEventHub(capacity=capacity, boot_id=boot_id)


def test_publish_returns_versioned_event():
    hub = _hub()

    event = hub.publish(
        "session.patch",
        entity={"type": "session", "id": "session-1"},
        patch={"status": "idle"},
    )

    assert event["schema"] == 1
    assert event["boot_id"] == "boot-test"
    assert event["seq"] == 1
    assert event["topic"] == "session.patch"
    assert event["entity_version"] == 1
    assert event["entity"] == {"type": "session", "id": "session-1"}
    assert event["patch"] == {"status": "idle"}
    assert event["invalidate"] == []
    assert event["ts"].endswith("Z")


def test_entity_versions_advance_independently():
    hub = _hub()

    first = hub.publish(
        "conversation.patch",
        entity={"type": "conversation", "id": "one"},
        patch={"title": "First"},
    )
    other = hub.publish(
        "conversation.patch",
        entity={"type": "conversation", "id": "two"},
        patch={"title": "Other"},
    )
    second = hub.publish(
        "conversation.patch",
        entity={"type": "conversation", "id": "one"},
        patch={"title": "Second"},
    )

    assert [first["entity_version"], other["entity_version"], second["entity_version"]] == [1, 1, 2]
    assert [first["seq"], other["seq"], second["seq"]] == [1, 2, 3]


def test_snapshot_returns_copies_not_mutable_ring_records():
    hub = _hub()
    published = hub.publish(
        "queue.patch",
        entity={"type": "ticket", "id": "CCC-1"},
        patch={"state": "open"},
    )

    published["patch"]["state"] = "corrupted"
    snapshot = hub.snapshot_since(0, boot_id="boot-test")
    snapshot.events[0]["patch"]["state"] = "also-corrupted"

    fresh = hub.snapshot_since(0, boot_id="boot-test")
    assert fresh.events[0]["patch"] == {"state": "open"}


def test_snapshot_with_different_boot_requires_resync():
    hub = _hub()
    hub.publish("invalidate", invalidate=[{"resource": "archive"}])

    snapshot = hub.snapshot_since(1, boot_id="old-boot")

    assert snapshot.resync_required is True
    assert snapshot.boot_id == "boot-test"
    assert snapshot.latest_seq == 1
    assert snapshot.events == ()


def test_expired_cursor_requires_resync():
    hub = _hub(capacity=2)
    for value in range(3):
        hub.publish("invalidate", invalidate=[{"resource": "archive", "id": str(value)}])

    snapshot = hub.snapshot_since(0, boot_id="boot-test")

    assert snapshot.resync_required is True
    assert snapshot.latest_seq == 3
    assert snapshot.events == ()


def test_cursor_at_ring_boundary_can_replay():
    hub = _hub(capacity=2)
    for value in range(3):
        hub.publish("invalidate", invalidate=[{"resource": "archive", "id": str(value)}])

    snapshot = hub.snapshot_since(1, boot_id="boot-test")

    assert snapshot.resync_required is False
    assert [event["seq"] for event in snapshot.events] == [2, 3]


def test_wait_since_wakes_when_event_is_published():
    hub = _hub()
    result = {}

    def wait_for_event():
        result["snapshot"] = hub.wait_since(0, boot_id="boot-test", timeout=1.0)

    thread = threading.Thread(target=wait_for_event)
    thread.start()
    time.sleep(0.02)
    hub.publish("invalidate", invalidate=[{"resource": "queue"}])
    thread.join(timeout=1.0)

    assert thread.is_alive() is False
    assert [event["topic"] for event in result["snapshot"].events] == ["invalidate"]


def test_wait_since_times_out_without_events():
    hub = _hub()

    started = time.monotonic()
    snapshot = hub.wait_since(0, boot_id="boot-test", timeout=0.02)

    assert time.monotonic() - started >= 0.015
    assert snapshot.events == ()
    assert snapshot.resync_required is False


@pytest.mark.parametrize(
    ("topic", "kwargs"),
    [
        ("", {}),
        ("session.patch", {"entity": {"type": "session"}}),
        ("session.patch", {"entity": {"id": "one"}}),
        ("session.patch", {"entity": "one"}),
    ],
)
def test_publish_rejects_invalid_envelopes(topic, kwargs):
    hub = _hub()

    with pytest.raises((TypeError, ValueError)):
        hub.publish(topic, **kwargs)


def _read_sse_event(response):
    event_id = None
    payload = None
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and payload is None:
        line = response.readline().decode("utf-8")
        if line.startswith("id: "):
            event_id = int(line[len("id: "):].strip())
        elif line.startswith("data: "):
            payload = json.loads(line[len("data: "):])
    return event_id, payload


@pytest.fixture
def dashboard_server(monkeypatch):
    import server
    from ccc_server.events import DashboardEventHub

    monkeypatch.setattr(
        server,
        "_dashboard_events",
        DashboardEventHub(capacity=8, boot_id="http-boot"),
        raising=False,
    )
    # The SSE handler starts the shared session/queue watcher, which ticks
    # the host's real live sessions every second for ~60s after the client
    # hangs up, into later tests (CCC-274). The ticks are tested directly.
    monkeypatch.setattr(server, "_dashboard_event_watch_enter", lambda: None)
    monkeypatch.setattr(server, "_dashboard_event_watch_exit", lambda: None)
    httpd = server.http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), server.CommandCenterHandler
    )
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)


def test_dashboard_document_cursor_preserves_changes_during_page_load(dashboard_server, monkeypatch):
    server, base = dashboard_server
    hub = server._dashboard_events
    monkeypatch.setattr(server, "_SERVER_START_TS", time.time() - server._ARCHIVE_LIST_DISK_BOOT_S - 1)
    hub.publish("invalidate", invalidate=[{"resource": "archive"}])

    with urllib.request.urlopen(base + "/", timeout=5) as response:
        timings = response.headers.get_all("Server-Timing")
        assert 'ccc-event-cursor;desc="http-boot:1"' in timings

    published = hub.publish("invalidate", invalidate=[{"resource": "archive"}])
    with urllib.request.urlopen(base + "/api/events?since=1&boot_id=http-boot", timeout=2) as response:
        _, received = _read_sse_event(response)
        assert received == published

    # A disk replay from the previous process still needs stream catch-up.
    monkeypatch.setattr(server, "_SERVER_START_TS", time.time())
    with urllib.request.urlopen(base + "/", timeout=5) as response:
        assert all("ccc-event-cursor" not in metric for metric in response.headers.get_all("Server-Timing"))


def test_dashboard_events_endpoint_replays_envelope(dashboard_server):
    server, base = dashboard_server
    published = server._dashboard_events.publish(
        "session.patch",
        entity={"type": "session", "id": "session-1"},
        patch={"status": "idle"},
    )

    with urllib.request.urlopen(base + "/api/events?since=0", timeout=2) as response:
        event_id, payload = _read_sse_event(response)

    assert response.headers.get("Content-Type") == "text/event-stream"
    assert event_id == published["seq"]
    assert payload == published


def test_dashboard_events_endpoint_honors_last_event_id(dashboard_server):
    server, base = dashboard_server
    server._dashboard_events.publish("invalidate", invalidate=[{"resource": "queue"}])
    second = server._dashboard_events.publish(
        "invalidate", invalidate=[{"resource": "archive"}]
    )
    request = urllib.request.Request(
        base + "/api/events", headers={"Last-Event-ID": "1"}
    )

    with urllib.request.urlopen(request, timeout=2) as response:
        event_id, payload = _read_sse_event(response)

    assert event_id == 2
    assert payload == second


def test_dashboard_events_endpoint_emits_resync_for_expired_cursor(dashboard_server):
    server, base = dashboard_server
    server._dashboard_events = _hub(capacity=1, boot_id="http-boot")
    server._dashboard_events.publish("invalidate", invalidate=[{"resource": "one"}])
    server._dashboard_events.publish("invalidate", invalidate=[{"resource": "two"}])

    with urllib.request.urlopen(base + "/api/events?since=0", timeout=2) as response:
        event_id, payload = _read_sse_event(response)

    assert event_id == 2
    assert payload["topic"] == "resync.required"
    assert payload["boot_id"] == "http-boot"
    assert payload["seq"] == 2


def test_external_queue_signature_change_publishes_unified_invalidation(monkeypatch):
    import server
    from ccc_server.events import DashboardEventHub

    hub = DashboardEventHub(capacity=8, boot_id="watch-test")
    monkeypatch.setattr(server, "_dashboard_events", hub)
    monkeypatch.setattr(server, "_dashboard_queue_signature", lambda: (2, 1, 0, None, 0))

    current, worker_rows = server._dashboard_queue_watch_tick((1, 1, 0, None, 0), [])

    assert current == (2, 1, 0, None, 0)
    assert worker_rows == []
    events = hub.snapshot_since(0, boot_id="watch-test").events
    assert events[-1]["invalidate"] == [
        {"resource": "queue", "reason": "external-change"}
    ]


def test_external_session_state_change_publishes_patch(monkeypatch):
    import server
    from ccc_server.events import DashboardEventHub

    hub = DashboardEventHub(capacity=8, boot_id="session-watch-test")
    monkeypatch.setattr(server, "_dashboard_events", hub)
    monkeypatch.setattr(server, "_sessions_state_snapshot", lambda: {
        "session-1": {
            "state": "waiting",
            "question_waiting": True,
            "needs_approval": False,
        }
    })

    current = server._dashboard_session_watch_tick({})

    assert current["session-1"]["state"] == "waiting"
    event = hub.snapshot_since(0, boot_id="session-watch-test").events[-1]
    assert event["topic"] == "session.patch"
    assert event["entity"] == {"type": "session", "id": "session-1"}
    assert event["patch"] == {
        "state": "waiting",
        "question_waiting": True,
        "needs_approval": False,
    }


def test_shared_event_watcher_never_scans_the_full_archive_corpus():
    import server

    source = inspect.getsource(server._dashboard_event_watch_loop)
    assert "_archive_corpus_signature" not in source
    assert "_dashboard_archive_watch_tick" not in source
    assert '_invalidate_dashboard("archive", reason="subscriber-baseline")' in source


def test_queue_signature_includes_sqlite_wal_and_config_files():
    import server

    source = inspect.getsource(server._dashboard_queue_signature)
    assert 'store_path + "-wal"' in source
    assert 'store_path + "-shm"' not in source, "the -shm index tracks readers, not content"
    assert "_wt_config_path()" in source


def test_unified_stream_owns_shared_external_watch_lifetime():
    import server

    source = inspect.getsource(server.CommandCenterHandler._stream_dashboard_events)
    assert "_dashboard_event_watch_enter()" in source
    assert "_dashboard_event_watch_exit()" in source


def test_long_lived_event_stream_is_not_reported_as_a_slow_request(monkeypatch, capsys):
    from http.server import BaseHTTPRequestHandler
    import server

    current = {}
    # The real base handler sets self.path from the request line.
    monkeypatch.setattr(BaseHTTPRequestHandler, "handle_one_request",
                        lambda self: setattr(self, "path", current["path"]))
    monkeypatch.setattr(server, "SLOW_REQ_MS", 500)
    monkeypatch.setattr(server._cpu_accounting, "record", lambda *a, **k: None)
    handler = object.__new__(server.CommandCenterHandler)
    handler.command = "GET"
    for request_path, should_log in (
        ("/api/events", False), ("/api/sessions/events?cursor=1", False),
        ("/api/queue/events", False), ("/api/secrets/request", False),
        ("/api/version", True),
    ):
        clock = iter((0.0, 2.0, 2.0))
        monkeypatch.setattr(server.time, "time", lambda: next(clock))
        current["path"] = request_path
        handler.handle_one_request()
        assert ("[SLOW]" in capsys.readouterr().out) is should_log, request_path


def test_idle_keepalive_wait_is_not_reported_as_slow_repeat(monkeypatch, capsys):
    # The last handle_one_request on a keep-alive connection reads no request
    # line; it must not log the previous request's path with the idle time.
    from http.server import BaseHTTPRequestHandler
    import server

    monkeypatch.setattr(BaseHTTPRequestHandler, "handle_one_request", lambda self: None)
    monkeypatch.setattr(server, "SLOW_REQ_MS", 500)
    seen = []
    monkeypatch.setattr(server._cpu_accounting, "record", lambda *a, **k: seen.append(a))
    handler = object.__new__(server.CommandCenterHandler)
    handler.command = "GET"
    handler.path = "/api/conversations/abc"   # left over from the previous request
    clock = iter((0.0, 5.0, 5.0))
    monkeypatch.setattr(server.time, "time", lambda: next(clock))
    handler.handle_one_request()
    assert "[SLOW]" not in capsys.readouterr().out
    assert seen == []


def test_queue_signature_ignores_sqlite_sidecars_created_by_readers(monkeypatch, tmp_path):
    """A short-lived sqlite connection (any `wt` CLI read, the worker, our own
    list read) creates a 0-byte -wal and a 32 KB -shm on open and deletes both
    on close. Neither means the queue changed, yet each appearance and
    disappearance flipped the watch signature and pushed a queue invalidation
    to every dashboard, which the client escalates into a full archive
    refetch. Only a WAL with committed frames (size > 0) is a content change."""
    import server

    store = tmp_path / "queue.db"
    store.write_bytes(b"x" * 64)
    monkeypatch.setattr(server, "_queue_store_path", lambda: store)
    monkeypatch.setattr(server, "_wt_config_path", lambda: tmp_path / "queue-config.json")
    monkeypatch.setattr(server, "_wt_workers_path", lambda: tmp_path / "workers.json")
    monkeypatch.setattr(server, "gh_queue_version", lambda: 0)

    quiet = server._dashboard_queue_signature()

    (tmp_path / "queue.db-wal").write_bytes(b"")
    (tmp_path / "queue.db-shm").write_bytes(b"\0" * 32768)
    assert server._dashboard_queue_signature() == quiet, "reader-created sidecars are not a change"

    (tmp_path / "queue.db-shm").unlink()
    (tmp_path / "queue.db-wal").unlink()
    assert server._dashboard_queue_signature() == quiet, "sidecar removal is not a change"

    (tmp_path / "queue.db-wal").write_bytes(b"frame" * 100)
    assert server._dashboard_queue_signature() != quiet, "committed WAL frames are a change"


def _post_pane_open(base, payload):
    req = urllib.request.Request(
        base + "/api/pane/open", data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


def test_pane_open_publishes_event_for_dashboards(dashboard_server):
    server, base = dashboard_server
    status, body = _post_pane_open(base, {"url": "https://example.com/a", "title": "Example"})
    assert status == 200 and body["ok"] is True
    snapshot = server._dashboard_events.snapshot_since(0)
    event = snapshot.events[-1]
    assert event["topic"] == "pane.open"
    assert event["seq"] == body["seq"]
    assert event["patch"] == {"url": "https://example.com/a", "title": "Example"}


@pytest.mark.parametrize("url", ["", "javascript:alert(1)", "file:///etc/passwd", "ftp://x"])
def test_pane_open_rejects_non_http_urls(dashboard_server, url):
    server, base = dashboard_server
    status, body = _post_pane_open(base, {"url": url})
    assert status == 400 and body["ok"] is False
    assert not server._dashboard_events.snapshot_since(0).events
