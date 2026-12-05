"""Keep long-lived dashboard heaps out of request-blocking GC passes."""

import gc
import weakref

import pytest

import server


class Node:
    pass


@pytest.fixture(autouse=True)
def unfrozen():
    yield
    gc.unfreeze()


def _aged_cycle():
    """Only a gen-2 pass can find a dead cycle that outlived young passes."""
    node = Node()
    node.me = node
    ref = weakref.ref(node)
    gc.collect(1)
    gc.collect(1)
    del node
    gc.collect(1)
    assert ref() is not None
    return ref


def test_tick_takes_the_heap_out_of_later_passes():
    gc.unfreeze()
    server._gc_freeze_tick()
    assert gc.get_freeze_count() > 0


def test_frozen_objects_are_still_freed_by_refcount():
    node = Node()
    ref = weakref.ref(node)
    server._gc_freeze_tick()
    del node
    assert ref() is None


def test_tick_reclaims_cycles_that_died_before_the_freeze():
    ref = _aged_cycle()
    server._gc_freeze_tick()
    assert ref() is None


def test_tick_never_walks_the_frozen_generation(monkeypatch):
    node = Node()
    node.me = node
    frozen_cycle = weakref.ref(node)
    server._gc_freeze_tick()
    del node

    rows = []
    monkeypatch.setattr(server, "_GC_PAUSE_RECORD_MS", 0)
    monkeypatch.setattr(server, "record_diag", lambda kind, ms, detail: rows.append(detail))
    callback_count = len(gc.callbacks)
    server._install_gc_pause_diag()
    try:
        gc.collect()
        server._gc_freeze_tick()
        server._gc_freeze_tick()
    finally:
        del gc.callbacks[callback_count:]

    assert frozen_cycle() is not None
    assert [row.get("pass") for row in rows if row["generation"] == 2] == [None, "young", "young"]
    assert server._gc_freeze_collector is None
