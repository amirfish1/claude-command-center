"""Read filesystem creation times without spawning a process."""

import ctypes
import os
import sys
from functools import lru_cache


_AT_FDCWD = -100
_STATX_BTIME = 0x0800


class _Statx(ctypes.Structure):
    # Linux's 256-byte statx ABI places stx_btime at byte 80. Only the
    # result mask and birth timestamp are needed here.
    _fields_ = [
        ("mask", ctypes.c_uint32),
        ("before_birth", ctypes.c_byte * 76),
        ("birth_seconds", ctypes.c_int64),
        ("birth_nanoseconds", ctypes.c_uint32),
        ("after_birth", ctypes.c_byte * 164),
    ]


@lru_cache(maxsize=1)
def _linux_statx():
    try:
        statx = ctypes.CDLL(None).statx
    except (AttributeError, OSError):
        return None
    statx.argtypes = (
        ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_uint,
        ctypes.POINTER(_Statx),
    )
    statx.restype = ctypes.c_int
    return statx


def birthtime(path):
    """Return creation time in Unix seconds, or None when unavailable."""
    if sys.platform == "linux":
        statx = _linux_statx()
        if statx is None:
            return None
        result = _Statx()
        status = statx(_AT_FDCWD, os.fsencode(path), 0, _STATX_BTIME, ctypes.byref(result))
        if status != 0 or not (result.mask & _STATX_BTIME):
            return None
        stamp = result.birth_seconds + result.birth_nanoseconds / 1_000_000_000
    else:
        try:
            stamp = getattr(os.stat(path), "st_birthtime", 0)
        except OSError:
            return None
    return stamp if stamp > 0 else None
