# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""All-window delta tokens that survive a restart (CCC-748).

An All sidebar page holds a ``layer-view.<uuid>`` token: the exact
projection guards (row order, per-row sources, overlay and ticket guards,
ancestry edges) of the response it last received. Those Views lived only in
the minting process's ``_ARCHIVE_HISTORY_STATE["views"]`` (the newest three),
so after a dashboard restart, or once three newer views were minted, the
page's next read got the whole list again: 23k rows, ~3.9 MB, ~4 s over a
remote link.

One View is ~13 MB as JSON, so saving every View in full is out. Each
process instead writes a *checkpoint* (one full View, chunked JSON lines,
zlib) and then appends one small line per minted View to the checkpoint's
log: that View's difference from the checkpoint (changed and removed sources,
overlay and effect entries, edge set changes, order as slices of the
checkpoint order). A diff that grows past ``MAX_DIFF_BYTES`` starts a new
checkpoint. A later process that receives an unknown view token finds its
line, rebuilds the View exactly and answers with a normal delta, so nothing
is trusted beyond what the minting process itself would have used.

Saving runs on a background thread from a small queue; serving only enqueues.
Records are scoped by the history scope (schema/build/fields) and the row
projection code fingerprint, so a projection change gets a full body.
"""

from __future__ import annotations

import collections
import json
import os
import re
import threading
import time
import uuid
import zlib
from pathlib import Path

SCHEMA = 1
MAX_AGE_S = 2 * 86400
MAX_TOTAL_BYTES = 256 << 20
MAX_DIFF_BYTES = 1 << 20
MAX_LOG_BYTES = 64 << 20
SAVE_INTERVAL_S = 1.0
PRUNE_INTERVAL_S = 3600.0
_CHUNK_ITEMS = 2048
_PENDING_MAX = 16
_ENCODE = json.JSONEncoder(separators=(",", ":")).encode
_TOKEN_RE = re.compile(rb'^\{"t":"([^"\\]{1,200})"')
_MISSING = object()

_lock = threading.Lock()
_save_lock = threading.Lock()  # one writer: checkpoint state and log appends
_wake = threading.Event()
_pending = collections.deque(maxlen=_PENDING_MAX)
_state = {"thread": False, "checkpoint": None, "directory": None, "last_prune": 0.0}
_stats = {"saved": 0, "checkpoints": 0, "dropped": 0, "errors": 0, "last_error": None,
          "save_ms": None, "restored": 0, "restore_misses": 0, "restore_ms": None}
_index = {}  # log path -> (size, mtime_ns, {token: offset})


def directory(cache_file):
    cache = Path(cache_file)
    return cache.parent / (cache.stem + ".view-lineage")


def status():
    with _lock:
        return dict(_stats, pending=len(_pending))


# ------------------------------------------------------------------ encoding

def _dict_diff(old, new):
    """Changed/added entries and removed keys of ``new`` against ``old``."""
    if old is new:
        return None
    changed = {}
    get = old.get
    for key, value in new.items():
        previous = get(key, _MISSING)
        if previous is not value and previous != value:
            changed[key] = value
    removed = sorted(old.keys() - new.keys())
    return [changed, removed] if changed or removed else None


def _apply_dict(base, diff, convert=None):
    if diff is None:
        return dict(base)
    changed, removed = diff
    result = dict(base)
    for key in removed:
        result.pop(key, None)
    for key, value in changed.items():
        result[key] = convert(value) if convert is not None else value
    return result


def order_spans(previous, current):
    """``current`` as slices of ``previous`` ([start, count]) and new IDs."""
    positions = {sid: index for index, sid in enumerate(previous)}
    spans = []
    for sid in current:
        index = positions.get(sid)
        last = spans[-1] if spans else None
        if index is None:
            spans.append(sid)
        elif type(last) is list and index == last[0] + last[1]:
            last[1] += 1
        else:
            spans.append([index, 1])
    return spans


def apply_order_spans(previous, spans):
    result = []
    for span in spans:
        if type(span) is str:
            result.append(span)
        else:
            start, count = span
            if start < 0 or count < 1 or start + count > len(previous):
                raise ValueError("order span out of range")
            result.extend(previous[start:start + count])
    return tuple(result)


def _edge_set(edges):
    return {tuple(edge) for edge in edges}


def _view_diff(base, view):
    """A JSON-ready description of ``view`` relative to checkpoint ``base``."""
    old, new = base.inputs, view.inputs
    if len(old.overlays) != len(new.overlays):
        return None
    diff = {"token": view.token, "working": sorted(view.working),
            "activity": view.activity, "metadata": view.metadata}
    if old.order != new.order:
        diff["order"] = order_spans(old.order, new.order)
    if (sources := _dict_diff(old.sources, new.sources)) is not None:
        diff["sources"] = sources
    overlays = [_dict_diff(a, b) for a, b in zip(old.overlays, new.overlays)]
    if any(item is not None for item in overlays):
        diff["overlays"] = overlays
    if old.edges is not new.edges:
        before, after = _edge_set(old.edges), _edge_set(new.edges)
        if before != after:
            diff["edges"] = [sorted(after - before), sorted(before - after)]
    if (effects := _dict_diff(base.effect_rows, view.effect_rows)) is not None:
        diff["effects"] = effects
    return diff


def _apply_view_diff(layer, base, diff):
    old = base.inputs
    order = apply_order_spans(old.order, diff["order"]) if "order" in diff else old.order
    changed = _apply_dict(old.sources, diff.get("sources"), tuple)
    if len(changed) != len(order) or changed.keys() != set(order):
        raise ValueError("restored sources do not match the order")
    sources = {sid: changed[sid] for sid in order}
    overlay_diffs = diff.get("overlays") or [None] * len(old.overlays)
    if len(overlay_diffs) != len(old.overlays):
        raise ValueError("overlay count changed")
    overlays = tuple(_apply_dict(values, item) for values, item in zip(old.overlays, overlay_diffs))
    edges = old.edges
    if "edges" in diff:
        added, removed = diff["edges"]
        edge_set = _edge_set(old.edges)
        edge_set.difference_update(map(tuple, removed))
        edge_set.update(map(tuple, added))
        edges = tuple(sorted(edge_set))
    effects = _apply_dict(base.effect_rows, diff.get("effects"))
    inputs = layer.Inputs(order, sources, overlays, edges)
    return layer.View(inputs, frozenset(diff["working"]), dict(diff["activity"]), diff["token"],
                      dict(diff["metadata"]), effects)


def _chunks(name, items):
    """JSON lines of at most _CHUNK_ITEMS items, so no single encode or
    decode holds the GIL for the whole ~13 MB view."""
    items = list(items)
    for start in range(0, len(items), _CHUNK_ITEMS):
        yield _ENCODE([name, items[start:start + _CHUNK_ITEMS]]).encode("ascii")


def _checkpoint_lines(scope, fingerprint, view):
    inputs = view.inputs
    header = {"schema": SCHEMA, "scope": scope, "fp": fingerprint, "token": view.token,
              "overlays": len(inputs.overlays), "working": sorted(view.working),
              "activity": view.activity, "metadata": view.metadata}
    yield _ENCODE(header).encode("ascii")
    yield from _chunks("order", inputs.order)
    yield from _chunks("sources", inputs.sources.items())
    for index, values in enumerate(inputs.overlays):
        yield from _chunks(f"overlay:{index}", values.items())
    yield from _chunks("edges", sorted(_edge_set(inputs.edges)))
    yield from _chunks("effects", view.effect_rows.items())


def _read_checkpoint(layer, path, scope, fingerprint):
    with open(path, "rb") as stream:
        raw = zlib.decompress(stream.read())
    lines = raw.split(b"\n")
    header = json.loads(lines[0])
    if (header.get("schema") != SCHEMA or header.get("scope") != scope
            or header.get("fp") != fingerprint):
        return None
    order, sources, edges, effects = [], {}, [], {}
    overlays = [{} for _ in range(int(header["overlays"]))]
    for line in lines[1:]:
        if not line:
            continue
        name, items = json.loads(line)
        if name == "order":
            order.extend(items)
        elif name == "sources":
            sources.update((sid, tuple(value)) for sid, value in items)
        elif name == "edges":
            edges.extend(map(tuple, items))
        elif name == "effects":
            effects.update(items)
        elif name.startswith("overlay:"):
            overlays[int(name.split(":", 1)[1])].update(items)
        else:
            raise ValueError("unknown checkpoint section")
    if len(order) != len(sources) or set(order) != sources.keys():
        raise ValueError("checkpoint order does not match its sources")
    inputs = layer.Inputs(tuple(order), sources, tuple(overlays), tuple(edges))
    return layer.View(inputs, frozenset(header["working"]), dict(header["activity"]),
                      header["token"], dict(header["metadata"]), effects)


# -------------------------------------------------------------------- saving

def note(cache_file, scope, fingerprint, view):
    """Queue one newly minted View for saving. Never blocks on disk."""
    from ccc_server import archive_history_layer as layer

    if not view.token.startswith(layer.VIEW_TOKEN_PREFIX):
        return
    with _lock:
        if len(_pending) == _pending.maxlen:
            _stats["dropped"] += 1
        _pending.append((Path(cache_file), scope, fingerprint, view))
        start = not _state["thread"]
        _state["thread"] = True
    if start:
        try:
            threading.Thread(target=_run, name="ccc-all-view-lineage", daemon=True).start()
        except RuntimeError:
            with _lock:
                _state["thread"] = False
    _wake.set()


def _run():
    while True:
        _wake.wait(timeout=60.0)
        _wake.clear()
        flush()
        # Coalesce bursts: at most one save pass per interval.
        time.sleep(SAVE_INTERVAL_S)


def flush():
    """Write every queued View (also the final save when a process hands off)."""
    with _save_lock:
        _flush_locked()


def _flush_locked():
    while True:
        with _lock:
            if not _pending:
                return
            item = _pending.popleft()
        started = time.perf_counter()
        try:
            _save(*item)
            with _lock:
                _stats["saved"] += 1
                _stats["save_ms"] = round((time.perf_counter() - started) * 1000.0, 1)
        except Exception as exc:  # never let a save break serving
            with _lock:
                _stats["errors"] += 1
                _stats["last_error"] = repr(exc)[:300]


def _save(cache_file, scope, fingerprint, view):
    target = directory(cache_file)
    checkpoint = _state["checkpoint"]
    line = None
    if (checkpoint is not None and checkpoint["dir"] == target and checkpoint["scope"] == scope
            and checkpoint["fp"] == fingerprint and checkpoint["log"].exists()
            and checkpoint["log"].stat().st_size < MAX_LOG_BYTES):
        diff = _view_diff(checkpoint["view"], view)
        if diff is not None:
            encoded = _ENCODE(diff["token"]).encode("ascii")
            body = _ENCODE({key: value for key, value in diff.items() if key != "token"}).encode("ascii")
            if len(body) <= MAX_DIFF_BYTES:
                line = b'{"t":' + encoded + b',"d":' + body + b"}\n"
    if line is None:
        checkpoint = _write_checkpoint(target, scope, fingerprint, view)
        line = b'{"t":' + _ENCODE(view.token).encode("ascii") + b',"d":{}}\n'
    with open(checkpoint["log"], "ab") as stream:
        stream.write(line)
    _maybe_prune(target)


def _write_checkpoint(target, scope, fingerprint, view):
    target.mkdir(parents=True, exist_ok=True)
    name = f"{int(time.time())}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    path = target / f"{name}.ckpt"
    compressor = zlib.compressobj(1)
    parts = []
    for part in _checkpoint_lines(scope, fingerprint, view):
        parts.append(compressor.compress(part + b"\n"))
    parts.append(compressor.flush())
    tmp = path.with_name(f".{path.name}.tmp")
    with open(tmp, "wb") as stream:
        stream.writelines(parts)
    os.replace(tmp, path)
    log = target / f"{name}.log"
    log.touch()
    checkpoint = {"dir": target, "scope": scope, "fp": fingerprint, "view": view,
                  "path": path, "log": log}
    _state["checkpoint"] = checkpoint
    with _lock:
        _stats["checkpoints"] += 1
    return checkpoint


def _maybe_prune(target, now=None):
    now = time.time() if now is None else now
    if now - _state["last_prune"] < PRUNE_INTERVAL_S:
        return
    _state["last_prune"] = now
    prune(target, now=now)


def prune(target, now=None):
    """Drop checkpoint pairs older than MAX_AGE_S, then the oldest pairs
    beyond MAX_TOTAL_BYTES. The current checkpoint is always kept."""
    now = time.time() if now is None else now
    current = _state["checkpoint"]
    keep = current["path"].stem if current is not None else None
    groups = {}
    try:
        entries = list(os.scandir(target))
    except OSError:
        return
    for entry in entries:
        stem, _, suffix = entry.name.rpartition(".")
        if suffix not in ("ckpt", "log") or entry.name.startswith("."):
            continue
        try:
            stat = entry.stat()
        except OSError:
            continue
        size, newest = groups.get(stem, (0, 0.0))
        groups[stem] = size + stat.st_size, max(newest, stat.st_mtime)
    total = sum(size for size, _ in groups.values())
    for stem, (size, newest) in sorted(groups.items(), key=lambda item: item[1][1]):
        if stem == keep:
            continue
        if now - newest > MAX_AGE_S or total > MAX_TOTAL_BYTES:
            for suffix in ("ckpt", "log"):
                try:
                    os.unlink(target / f"{stem}.{suffix}")
                except OSError:
                    pass
            total -= size


# ----------------------------------------------------------------- restoring

def _log_offsets(log):
    """{token: line offset} for one append-only log, read incrementally."""
    try:
        size = log.stat().st_size
    except OSError:
        _index.pop(log, None)
        return {}
    consumed, offsets = _index.get(log, (0, {}))
    if size < consumed:  # replaced: start over
        consumed, offsets = 0, {}
    if size > consumed:
        try:
            with open(log, "rb") as stream:
                stream.seek(consumed)
                data = stream.read(size - consumed)
        except OSError:
            return offsets
        for raw in data.splitlines(keepends=True):
            if not raw.endswith(b"\n"):
                break  # an unfinished append; read it next time
            match = _TOKEN_RE.match(raw)
            if match is not None:
                offsets[match.group(1)] = consumed
            consumed += len(raw)
        _index[log] = consumed, offsets
    return offsets


def _find(target, token):
    """(checkpoint path, log line bytes) for ``token``, newest logs first."""
    try:
        logs = sorted(target.glob("*.log"), key=lambda path: path.stat().st_mtime_ns, reverse=True)
    except OSError:
        return None
    for stale in [path for path in _index if path.parent == target and path not in logs]:
        _index.pop(stale, None)
    wanted = token.encode("ascii", "replace")
    for log in logs:
        offset = _log_offsets(log).get(wanted)
        if offset is None:
            continue
        try:
            with open(log, "rb") as stream:
                stream.seek(offset)
                line = stream.readline()
        except OSError:
            return None
        return log.with_suffix(".ckpt"), line
    return None


def load(cache_file, scope, fingerprint, token):
    """The saved View for ``token``, or None when it cannot be rebuilt exactly."""
    from ccc_server import archive_history_layer as layer

    if not token.startswith(layer.VIEW_TOKEN_PREFIX):
        return None
    started = time.perf_counter()
    view = None
    try:
        found = _find(directory(cache_file), token)
        if found is not None:
            checkpoint_path, line = found
            record = json.loads(line)
            if record.get("t") == token:
                base = _read_checkpoint(layer, checkpoint_path, scope, fingerprint)
                if base is not None:
                    diff = record["d"]
                    if not diff:
                        view = base if base.token == token else None
                    else:
                        view = _apply_view_diff(layer, base, dict(diff, token=token))
    except (OSError, ValueError, TypeError, KeyError, IndexError, zlib.error) as exc:
        with _lock:
            _stats["last_error"] = repr(exc)[:300]
        view = None
    with _lock:
        _stats["restored" if view is not None else "restore_misses"] += 1
        _stats["restore_ms"] = round((time.perf_counter() - started) * 1000.0, 1)
    return view if view is not None and view.token == token else None


def reset_for_tests():
    with _save_lock, _lock:
        _pending.clear()
        _state.update(checkpoint=None, last_prune=0.0)
        _index.clear()
