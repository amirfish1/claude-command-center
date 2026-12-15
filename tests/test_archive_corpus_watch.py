"""CCC-897: one-file archive refresh must not restat the corpus or reread stored Codex lineage."""

import hashlib
import os

import pytest

import server
from ccc_server.archive_corpus_watch import ArchiveCorpusWatch


def test_signature_digest_matches_historical_part_hash(tmp_path):
    project = tmp_path / "proj"
    sub = project / "sess" / "subagents"
    sub.mkdir(parents=True)
    (project / "main.jsonl").write_text("{}\n")
    (sub / "agent-a.jsonl").write_text("{}\n")
    (sub / "notes.jsonl").write_text("skip\n")
    files = server._archive_claude_transcript_files(tmp_path)
    names = {os.path.basename(path) for path in files}
    assert names == {"main.jsonl", "agent-a.jsonl"}
    extras = {"/engine": 5, "ccc-codex-captures": "ab" * 32}
    digest = server._archive_signature_digest(files, extras)
    parts = [f"{path}|{mtime}|{size}" for path, (mtime, size) in files.items()]
    parts.extend(f"{extra}|{mtime}" for extra, mtime in extras.items())
    parts.sort()
    expected = hashlib.sha1()
    for part in parts:
        expected.update(part.encode("utf-8"))
        expected.update(b"\n")
    expected.update(str(len(parts)).encode())
    assert digest == expected.hexdigest()


def test_subagent_rescan_does_not_admit_other_jsonl(tmp_path):
    project = tmp_path / "proj"
    sub = project / "sess" / "subagents"
    sub.mkdir(parents=True)
    transcript = project / "main.jsonl"
    transcript.write_text("{}\n")
    (sub / "agent-a.jsonl").write_text("{}\n")
    (sub / "notes.jsonl").write_text("nope\n")
    files = server._archive_claude_transcript_files(tmp_path)
    updated = server._apply_claude_transcript_delta(files, [], [str(sub)], tmp_path)
    names = {os.path.basename(path) for path in updated}
    assert "notes.jsonl" not in names
    assert "agent-a.jsonl" in names
    assert "main.jsonl" in names
    transcript.write_text("{}\n{}\n")
    dirty = server._apply_claude_transcript_delta(updated, [str(transcript)], [], tmp_path)
    assert dirty[str(transcript)][1] == transcript.stat().st_size


def test_seeded_incremental_signature_does_not_walk(monkeypatch):
    monkeypatch.setattr(server, "_archive_seeded_corpus", None)
    monkeypatch.setattr(server, "_archive_sig_cache", {"ts": 0, "sig": None})

    def walk():
        raise AssertionError("corpus walk")

    monkeypatch.setattr(server, "_archive_corpus_signature_parts", walk)
    corpus = {
        "incremental": True,
        "sig": "ccc897-seed",
        "files": [["/tmp/ccc897-a.jsonl", 11, 22]],
        "extras": {"/engine": 7, "ccc-codex-captures": "cd" * 32},
    }
    try:
        assert server._install_corpus_snapshot(corpus) is True
        assert server._archive_corpus_signature() == "ccc897-seed"
        files, extras = server._ARCHIVE_STATMAP_BY_SIG["ccc897-seed"]
        assert files == {"/tmp/ccc897-a.jsonl": (11, 22)}
        assert extras["/engine"] == 7
        assert server._install_corpus_snapshot({"incremental": False, "sig": "nope", "files": [], "extras": {}}) is False
    finally:
        server._ARCHIVE_STATMAP_BY_SIG.pop("ccc897-seed", None)
        server._archive_seeded_corpus = None


def test_watch_reports_one_new_transcript(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    watch = ArchiveCorpusWatch()
    try:
        if not watch.ensure_dirs([project]):
            pytest.skip("inotify did not arm")
        (project / "a.jsonl").write_text("1\n")
        overflow, dirty, rescan = watch.consume()
        assert overflow is False
        assert str(project / "a.jsonl") in dirty
    finally:
        watch.close()


def _overlay(monkeypatch, registry):
    monkeypatch.setattr(server, "_spawn_registry_entries_by_session", lambda *args, **kwargs: registry)
    monkeypatch.setattr(server, "_codex_archive_titles", lambda *args, **kwargs: {})
    monkeypatch.setattr(server, "_codex_titles_snapshot", lambda *args, **kwargs: {})
    monkeypatch.setattr(server, "_auto_titled_session_ids", lambda *args, **kwargs: {})


def test_codex_thread_registry_keeps_stored_lineage(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("transcript lineage")

    monkeypatch.setattr(server, "_parent_session_id_from_transcript_return_address", boom)
    monkeypatch.setattr(server, "_continued_from_session_id_from_transcript", boom)
    _overlay(monkeypatch, {
        "cx": {
            "session_id": "cx",
            "engine": "codex",
            "codex_thread_registry": True,
            "parent_session_id": "",
        },
    })
    rows = server._rehydrate_archive_hot_rows([{
        "session_id": "cx",
        "engine": "codex",
        "jsonl_path": "/tmp/ccc897-codex.jsonl",
        "mtime": 1,
        "parent_session_id": "",
        "continued_from_session_id": "",
        "first_message": "",
    }])
    assert rows[0]["parent_session_id"] == ""
    assert rows[0]["continued_from_session_id"] == ""


def test_legacy_spawn_still_reads_transcript_parent(monkeypatch):
    seen = []
    monkeypatch.setattr(
        server, "_parent_session_id_from_transcript_return_address",
        lambda path: seen.append(path) or "parent-1",
    )
    monkeypatch.setattr(server, "_continued_from_session_id_from_transcript", lambda path: "")
    _overlay(monkeypatch, {"ch": {"session_id": "ch", "engine": "claude", "parent_session_id": ""}})
    rows = server._rehydrate_archive_hot_rows([{
        "session_id": "ch",
        "engine": "claude",
        "jsonl_path": "/tmp/ccc897-claude.jsonl",
        "mtime": 1,
        "parent_session_id": "",
        "first_message": "review this",
    }])
    assert seen == ["/tmp/ccc897-claude.jsonl"]
    assert rows[0]["parent_session_id"] == "parent-1"


def test_registry_parent_wins_without_a_transcript_read(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("transcript lineage")

    monkeypatch.setattr(server, "_parent_session_id_from_transcript_return_address", boom)
    monkeypatch.setattr(server, "_continued_from_session_id_from_transcript", lambda path: "")
    _overlay(monkeypatch, {"ch": {"session_id": "ch", "engine": "claude", "parent_session_id": "from-reg"}})
    rows = server._rehydrate_archive_hot_rows([{
        "session_id": "ch",
        "engine": "claude",
        "jsonl_path": "/tmp/ccc897-claude.jsonl",
        "mtime": 1,
        "parent_session_id": "",
        "continued_from_session_id": "",
        "first_message": "",
    }])
    assert rows[0]["parent_session_id"] == "from-reg"


