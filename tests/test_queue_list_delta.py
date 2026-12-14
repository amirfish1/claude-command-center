"""/api/queue/list?since=<version> deltas (CCC-142).

The board list is multi-MB; boards refetch it on every queue change. A client
that sends the version it holds gets only changed tickets plus the ref order,
and worker heartbeats (workers.json rewrites) never ask boards to refetch
tickets. Synthetic rows only.
"""
from contextlib import closing
import gzip
import http.client
import importlib
import json
import socket
import sys
import threading
import weakref

import pytest


def _load_server():
    sys.modules.pop("server", None)
    return importlib.import_module("server")


def _rows(n=4):
    return [{"ref": "DEMO-%d" % i, "status": "open", "title": "t%d" % i} for i in range(n)]


def test_delta_sends_only_changed_and_new_tickets():
    server = _load_server()
    scope = (None, None, True)
    v1_rows = _rows()
    v1, keys1, d1 = server._queue_list_version(scope, v1_rows, v1_rows)
    assert keys1 == ["DEMO-0", "DEMO-1", "DEMO-2", "DEMO-3"]
    v2_rows = [dict(r) for r in v1_rows]
    v2_rows[1]["status"] = "closed"
    del v2_rows[2]
    v2_rows.append({"ref": "DEMO-9", "status": "open"})
    v2, keys2, d2 = server._queue_list_version(scope, v2_rows, v2_rows)
    assert v2 != v1
    delta = server._queue_list_delta(scope, v1, v2_rows, v2, keys2, d2)
    assert delta["delta"] is True and delta["version"] == v2
    assert delta["order"] == ["DEMO-0", "DEMO-1", "DEMO-3", "DEMO-9"]
    assert sorted(delta["changed"]) == ["DEMO-1", "DEMO-9"]
    assert delta["changed"]["DEMO-1"]["status"] == "closed"


def test_same_snapshot_is_reused_and_reports_unchanged():
    server = _load_server()
    scope = (None, None, True)
    rows = _rows()
    v1, _, _ = server._queue_list_version(scope, rows, rows)
    v1b, keys, d = server._queue_list_version(scope, rows, rows)
    assert v1b == v1
    delta = server._queue_list_delta(scope, v1, rows, v1, keys, d)
    assert delta == {"delta": True, "unchanged": True, "version": v1, "count": 4}


def test_unknown_or_other_scope_version_falls_back_to_full_list():
    server = _load_server()
    rows = _rows()
    v1, keys, d = server._queue_list_version((None, None, True), rows, rows)
    assert server._queue_list_delta((None, None, True), "nope", rows, v1, keys, d) is None
    assert server._queue_list_delta(("open", None, True), v1, rows, v1, keys, d) is None


def test_owner_filter_http_cache_and_delta_are_isolated(monkeypatch):
    server = _load_server()
    from ccc_server import queue_events as events
    calls = []
    rows = _rows(16)
    rows[0]["claim_proc"] = {"engine": "codex"}
    owners = rows[:13]
    enriched_owners = [dict(owners[0], session_engine="codex"), *owners[1:]]

    def list_items(*, status, lane, needs_owner=False):
        calls.append((status, lane, needs_owner))
        return list(owners if needs_owner else rows)

    monkeypatch.setattr(server._q, "list_items", list_items)
    monkeypatch.setattr(events, "_ux_fixes_list_cache", {})
    monkeypatch.setattr(server, "_save_bg_route_cpu", lambda: None)
    httpd = server.http.server.ThreadingHTTPServer(("127.0.0.1", 0), server.CommandCenterHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        def get(query):
            with closing(http.client.HTTPConnection(*httpd.server_address, timeout=5)) as conn:
                conn.request("GET", "/api/queue/list?" + query)
                response = conn.getresponse()
                result = json.load(response)
                assert response.status == 200, result
                return result

        owner = get("needs_owner=1&slim=1&status=open&lane=express")
        board = get("needs_owner=0&slim=1&status=open&lane=express&since=" + owner["version"])
        assert owner["items"] == enriched_owners and board["items"] == rows
        owner_again = get("needs_owner=1&slim=1&status=open&lane=express&since=" + board["version"])
        assert owner_again["items"] == enriched_owners and owner_again["version"] == owner["version"]
        unchanged = get("needs_owner=1&slim=1&status=open&lane=express&since=" + owner["version"])
        assert unchanged["unchanged"] and unchanged["synced_at"] == owner["synced_at"]
        assert calls == [("open", "express", True), ("open", "express", False)]
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


def test_keyless_and_duplicate_rows_always_ship():
    server = _load_server()
    scope = (None, None, False)
    rows = [{"title": "no ref"}, {"id": "dup"}, {"id": "dup", "x": 1}]
    v1, keys, d = server._queue_list_version(scope, rows, rows)
    assert keys == ["#0", "dup", "#2"]
    rows2 = list(rows)
    v2, keys2, d2 = server._queue_list_version(scope, rows2, rows2)
    delta = server._queue_list_delta(scope, v1, rows2, v2, keys2, d2)
    assert sorted(delta["changed"]) == ["#0", "#2"]


def test_fleet_owner_waits_keep_distinct_local_refs_and_ignore_stale_peers(monkeypatch):
    from ccc_server import fleet, memory_fanout

    base = {"ref": "DEMO-1", "number": 1}
    shared = dict(base, github_repo="example/widgets")
    remote = [base, shared, {"ref": "DEMO-2"}]
    peers = [
        {"node_id": "peer-a", "name": "Reachable", "status": "ok", "result": {"items": remote}},
        {"node_id": "peer-b", "name": "Offline", "status": "timeout", "result": {"items": remote}},
    ]
    seen = []
    monkeypatch.setattr(memory_fanout, "fan_out", lambda action, args: seen.append((action, args)) or peers)
    monkeypatch.setattr(fleet, "_federation_peer_web_url", lambda node, **kw: {"web_url": "https://example.test/"})
    rows, unavailable = fleet._fleet_owner_waits(None, "express", [base, shared])
    assert seen == [("queue_owner_waits", {"status": None, "lane": "express"})]
    assert unavailable == ["Offline"]
    assert [(row["ref"], row.get("_ownerNode")) for row in rows] == [
        ("DEMO-1", None), ("DEMO-1", None), ("DEMO-1", "peer-a"), ("DEMO-2", "peer-a"),
    ]
    reads = []
    monkeypatch.setattr(fleet, "_federation_self_api", lambda method, path, **kw:
                        reads.append((method, path, kw["query"])) or
                        {"ok": True, "items": [dict(base, history=["omitted"])]})
    call = {"action": "queue_owner_waits", "args": {"scope": "all", "fresh": "1"}, "hops": 1}
    assert fleet._federation_execute_route(call, {"scopes": ["memory:read"]})[1] == 403
    result, status = fleet._federation_execute_route(call)
    assert status == 200 and result["result"]["items"] == [base]
    assert reads == [("GET", "/api/queue/list", {"needs_owner": "1"})]


def test_full_queue_representation_negotiates_and_reuses_fallback(monkeypatch):
    from ccc_server import list_encoding

    data = {"items": [{"note": "a" * 2048}]}
    raw = json.dumps(data).encode()
    calls = []

    def unavailable(body, **_options):
        calls.append(body)
        return None

    monkeypatch.setattr(list_encoding, "_zstd", unavailable)
    encoded = {}
    gzip_response = list_encoding.snapshot_representation(data, "zstd, gzip", encoded)
    assert gzip_response[1] == "gzip"
    assert gzip.decompress(gzip_response[0]) == raw
    assert list_encoding.snapshot_representation(data, "zstd, gzip;q=0.5", encoded) is gzip_response
    assert calls == [raw]
    assert list_encoding.snapshot_representation(data, "zstd;q=0, gzip;q=0", encoded) == (raw, None)

    monkeypatch.setattr(list_encoding, "_zstd", lambda body, **_options: b"zstd:" + body)
    encoded = {}
    gzip_response = list_encoding.snapshot_representation(data, "zstd;q=0.5, gzip", encoded)
    assert gzip_response[1] == "gzip"
    assert list_encoding.snapshot_representation(data, "gzip, zstd", encoded) == (b"zstd:" + raw, "zstd")
    assert list_encoding.snapshot_representation(data, "gzip", encoded) is gzip_response


def test_queue_list_releases_superseded_source_after_full_reads(monkeypatch):
    server = _load_server()

    class Rows(list):
        pass

    rows = Rows(_rows())
    older = weakref.ref(rows)
    monkeypatch.setattr(server, "_ux_fixes_list_items_cached", lambda *_a, **_kw: rows)
    monkeypatch.setattr(server, "_ux_fixes_list_synced_at", lambda *_a: 1)
    monkeypatch.setattr(server, "_save_bg_route_cpu", lambda: None)

    def read(address):
        with closing(http.client.HTTPConnection(*address, timeout=5)) as connection:
            connection.request("GET", "/api/queue/list?slim=1")
            response = connection.getresponse()
            assert response.status == 200
            return json.load(response)

    handler = server.CommandCenterHandler
    with server.http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as listener:
        thread = threading.Thread(target=listener.serve_forever, daemon=True)
        thread.start()
        try:
            first = read(listener.server_address)
            rows = Rows(_rows(2))
            second = read(listener.server_address)
            assert (first["count"], second["count"]) == (4, 2)
            assert first["version"] != second["version"]
            assert second == read(listener.server_address)
        finally:
            listener.shutdown()
            thread.join()
    assert older() is None


def test_stalled_queue_response_releases_admission(monkeypatch):
    server = _load_server()
    rows = _rows()
    rows[0]["note"] = "a" * (1 << 20)
    admission = server.ReadAdmission(1, 16)
    monkeypatch.setattr(server, "_ACCEPT_PAUSED", admission)
    monkeypatch.setattr(server, "_ux_fixes_list_items_cached", lambda *_a, **_kw: rows)
    monkeypatch.setattr(server, "_ux_fixes_list_synced_at", lambda *_: 1)
    monkeypatch.setattr(server, "_bg_route_is_cheap", lambda _: False)
    monkeypatch.setattr(server, "_save_bg_route_cpu", lambda: None)
    monkeypatch.setattr(server, "_QUEUE_LIST_WRITE_TIMEOUT", 0.4)

    class Handler(server.CommandCenterHandler):
        def setup(self):
            self.request.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 8192)
            super().setup()

        def _do_GET(self):
            if self.path == "/api/jobs":
                return self.send_json({"ok": True})
            return super()._do_GET()

    with server.http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as listener:
        thread = threading.Thread(target=listener.serve_forever, daemon=True)
        thread.start()
        try:
            with socket.socket() as stalled:
                stalled.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8192)
                stalled.settimeout(3)
                stalled.connect(listener.server_address)
                stalled.sendall(b"GET /api/queue/list HTTP/1.0\r\n\r\n")
                with closing(http.client.HTTPResponse(stalled)) as incomplete:
                    incomplete.begin()
                    assert incomplete.status == 200
                    assert incomplete.length > 1 << 20
                    # The writer still holds the queue route, while another
                    # expensive background route can use the shared slot.
                    with admission._lock:
                        assert admission._routes["/api/queue/list"].available == 0
                        assert admission._shared.available == 1
                    with closing(http.client.HTTPConnection(*listener.server_address, timeout=3)) as jobs:
                        jobs.request("GET", "/api/jobs")
                        assert json.loads(jobs.getresponse().read()) == {"ok": True}
                    # Leave the first body unread while a second board polls.
                    with closing(http.client.HTTPConnection(*listener.server_address, timeout=3)) as reader:
                        reader.request("GET", "/api/queue/list", headers={"Accept-Encoding": "gzip"})
                        response = reader.getresponse()
                        assert response.status == 200
                        assert response.getheader("Content-Encoding") == "gzip"
                        payload = json.loads(gzip.decompress(response.read()))
                        assert payload["items"] == rows
                    with pytest.raises(http.client.IncompleteRead):
                        incomplete.read()
                    with closing(http.client.HTTPConnection(*listener.server_address, timeout=3)) as alias:
                        alias.request("GET", "/api/ux-fixes/list?since=" + payload["version"])
                        delta = json.loads(alias.getresponse().read())
                        assert delta["unchanged"] is True
                        assert delta["version"] == payload["version"]
        finally:
            listener.shutdown()
            thread.join(timeout=3)


def test_worker_heartbeat_invalidates_only_changed_worker_data(monkeypatch):
    server = _load_server()
    sent = []
    monkeypatch.setattr(server, "_invalidate_dashboard",
                        lambda resource, *, reason: sent.append((resource, reason)))
    monkeypatch.setattr(server, "_load_conversation_lifecycle_sets", lambda: (set(), set()))
    monkeypatch.setattr(server, "_wt_read_config", lambda: {})
    record = {"alive": True, "pid": 123, "session_id": "session-a", "started_at": 1234,
              "queue": "TEST", "engine": "claude", "idle_seconds": 2}
    monkeypatch.setattr(server, "_wt_read_workers", lambda *, include_activity: [dict(record)])
    signature = (("store", 1), None, ("config", 1), ("workers", 1), 0)
    monkeypatch.setattr(server, "_dashboard_queue_signature", lambda: signature)
    state = server._dashboard_queue_watch_tick(None, None)

    record.update(heartbeat_at=1235, idle_seconds=10)
    signature = signature[:3] + (("workers", 2),) + signature[4:]
    state = server._dashboard_queue_watch_tick(*state)

    record["idle_seconds"] = 65
    signature = signature[:3] + (("workers", 3),) + signature[4:]
    state = server._dashboard_queue_watch_tick(*state)

    record["released_at"] = 1236
    signature = signature[:3] + (("workers", 4),) + signature[4:]
    state = server._dashboard_queue_watch_tick(*state)

    signature = (("store", 2),) + signature[1:]
    server._dashboard_queue_watch_tick(*state)
    assert sent == [
        ("workers", "worker-health-only"), ("workers", "worker-heartbeat"),
        ("workers", "worker-heartbeat"), ("queue", "external-change"),
    ]
