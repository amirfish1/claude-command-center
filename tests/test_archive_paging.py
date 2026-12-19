import json
import threading
import urllib.error
import urllib.request

import pytest

from ccc_server import archive_paging


def _rows():
    return [
        {"session_id": f"session-{i}", "modified": i,
         "display_name": "Old topic" if i % 2 else "Recent topic",
         "reasoning_effort": "high" if i == 0 else ""}
        for i in range(603)
    ]


def test_archive_pages_cover_sorted_snapshot_and_search_the_unloaded_tail():
    rows = _rows()
    pages = archive_paging.ArchivePages()
    build = lambda previous: (None, rows)
    first = pages.read(build)
    second = pages.read(build, cursor=first["cursor"])
    third = pages.read(build, cursor=second["cursor"])
    assert first["total_count"] == first["match_count"] == len(rows)
    assert len(first["conversations"]) == archive_paging.PAGE_SIZE
    assert not third["cursor"]
    assert first["conversations"] + second["conversations"] + third["conversations"] == tuple(reversed(rows))
    matches = pages.read(build, "old topic")
    tail = pages.read(build, "old topic", matches["cursor"])
    assert matches["match_count"] == len(rows) // 2
    assert matches["conversations"] + tail["conversations"] == tuple(reversed(rows[1::2]))
    assert pages.read(build, "effort:high")["conversations"] == (rows[0],)
    assert pages.read(build, "igh")["conversations"] == ()
    assert pages.read(build, ids=("session-0", "missing"))["conversations"] == [rows[0]]


def test_archive_cursor_keeps_its_generation_after_refresh(monkeypatch):
    rows = _rows()
    clock = 0
    monkeypatch.setattr(archive_paging.time, "monotonic", lambda: clock)
    pages = archive_paging.ArchivePages()
    first = pages.read(lambda previous: (None, rows))
    clock += archive_paging._REFRESH_SECONDS
    pages.read(lambda previous: (None, rows[:1]))
    assert pages.read(None, cursor=first["cursor"])["total_count"] == len(rows)
    clock += archive_paging._REFRESH_SECONDS
    pages.read(lambda previous: (None, []))
    with pytest.raises(archive_paging.ArchiveCursorExpired):
        pages.read(None, cursor=first["cursor"])


def test_paged_list_handler_keeps_cursor_and_read_errors_separate(monkeypatch):
    import server

    monkeypatch.setattr(server, "_ARCHIVE_PAGES", archive_paging.ArchivePages())
    monkeypatch.setattr(server, "_archive_paging_rows", lambda previous: (None, _rows()))
    monkeypatch.setattr(server.CommandCenterHandler, "_archive_page_reader_relay", lambda self: False)
    httpd = server.http.server.ThreadingHTTPServer(("127.0.0.1", 0), server.CommandCenterHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    endpoint = f"http://127.0.0.1:{httpd.server_port}/api/conversations/list?archive_page=1"
    try:
        with urllib.request.urlopen(endpoint + "&q=old+topic", timeout=5) as response:
            page = json.load(response)
        assert page["total_count"] == 603 and page["match_count"] == 301
        with urllib.request.urlopen(endpoint + "&q=old+topic&cursor=" + page["cursor"], timeout=5) as response:
            assert len(json.load(response)["conversations"]) == 51
        for cursor, status in (("invalid", 400), ("a" * 32 + ".2", 409)):
            with pytest.raises(urllib.error.HTTPError) as exc:
                urllib.request.urlopen(endpoint + "&cursor=" + cursor, timeout=5)
            assert exc.value.code == status
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)
