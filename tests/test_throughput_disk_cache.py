import json

from ccc_server import usage_stats


def test_turn_cache_round_trips_legacy_text_and_compressed_rows(tmp_path, monkeypatch):
    database = tmp_path / "turns.db"
    monkeypatch.setattr(usage_stats, "_THROUGHPUT_DISK_CACHE_DIR", tmp_path)
    monkeypatch.setattr(usage_stats, "_THROUGHPUT_DISK_CACHE_DB", database)
    monkeypatch.setattr(usage_stats, "_throughput_disk_conn", None)
    monkeypatch.setattr(usage_stats, "_throughput_disk_available", None)
    connection = usage_stats._throughput_disk_connection()
    try:
        connection.execute(
            "INSERT INTO turns_cache VALUES (?, ?, ?, ?)",
            ("legacy", 1.0, 64, '[{"engine":"claude"}]'),
        )
        connection.commit()
        assert usage_stats._throughput_disk_get("legacy", 1.0, 64) == [{"engine": "claude"}]

        turns = [{"engine": "codex", "model": "test-model", "input_tokens": 100}] * 100
        usage_stats._throughput_disk_put("new", 2.0, 4096, turns)
        (encoded_size,) = connection.execute(
            "SELECT length(CAST(turns_json AS BLOB)) FROM turns_cache WHERE path = 'new'"
        ).fetchone()
        assert encoded_size < len(json.dumps(turns, separators=(",", ":")).encode()) // 2
        assert usage_stats._throughput_disk_get("new", 2.0, 4096) == turns
        assert usage_stats._throughput_disk_get("new", 3.0, 4096) is None
    finally:
        connection.close()
