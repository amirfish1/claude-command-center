"""The resume-cursor backfill scans the whole metadata cache, so it runs once
per cache schema, not in every archive refresh worker (CCC-905)."""

import server
from ccc_server import conv_meta_store, log_parse, wait_probe


class _CountingConnection:
    def __init__(self, connection):
        self.connection, self.scans = connection, 0

    def execute(self, sql, *args):
        self.scans += "json_extract" in sql
        return self.connection.execute(sql, *args)


def test_backfill_scans_once_across_workers(tmp_path, monkeypatch):
    target = tmp_path / "conv_meta_cache.json"
    version = log_parse._CONV_META_SCHEMA_VERSION
    conv_meta_store.save(target, version, {"/gone.jsonl": {"cache_key": (1.0, 2_000_000)}})
    monkeypatch.setattr(server, "_CONV_META_CACHE_FILE", target)
    monkeypatch.setattr(server, "_conv_meta_cache_dirty", False)
    scans = 0
    for _worker in range(3):
        counting = _CountingConnection(conv_meta_store.open_reader(target))
        cache = log_parse._DetachedConvMetaCache(counting.connection)
        cache.connection = counting
        monkeypatch.setattr(server, "_conv_meta_cache", cache)
        monkeypatch.setattr(log_parse, "_tail_resume_backfill_done", False)
        log_parse._backfill_unchanged_tail_cursors()
        scans += counting.scans
        counting.connection.close()
    assert scans == 1
    assert target.with_suffix(".tail-cursors").read_text() == str(version)


def test_wait_probe_reports_changes_only_for_readable_counters():
    delta = wait_probe.since(wait_probe.snapshot())
    assert all(value >= 0 for value in delta.values())
    assert wait_probe.since({}) == {}
