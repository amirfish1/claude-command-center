"""The status rail resize handle must stack above panels inside the rail."""
import pathlib
import re

CSS = (pathlib.Path(__file__).resolve().parent.parent / "static" / "app.css").read_text(encoding="utf-8")


def _z_index(selector):
    block = re.search(r"^[ \t]*%s \{([^}]*)\}" % re.escape(selector), CSS, re.M)
    assert block, selector
    return int(re.search(r"z-index:\s*(\d+)", block.group(1)).group(1))


def test_resize_handle_is_above_queue_picker():
    handle = _z_index(".status-rail-resizer")
    assert handle > _z_index(".fq-qp")
    assert handle > _z_index(".fq-qp-card")
