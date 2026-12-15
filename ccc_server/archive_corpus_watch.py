# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""Watch Claude transcript directories so a one-file refresh does not stat them all.

A detached archive worker is a new process. Its in-memory signature cache is
empty, so every one-file refresh used to scandir and stat the whole corpus
(about 16k transcripts). On a cold inode cache that walk was 1.3s at load 9
and 1.8s in the CCC-897 sample. The long-lived dashboard watches the project
tree and hands the worker a signature it already computed.
"""

import ctypes
import os
import struct
import sys
import threading


_IN_MODIFY = 0x00000002
_IN_ATTRIB = 0x00000004
_IN_CLOSE_WRITE = 0x00000008
_IN_MOVED_FROM = 0x00000040
_IN_MOVED_TO = 0x00000080
_IN_CREATE = 0x00000100
_IN_DELETE = 0x00000200
_IN_DELETE_SELF = 0x00000400
_IN_MOVE_SELF = 0x00000800
_IN_Q_OVERFLOW = 0x00004000
_IN_IGNORED = 0x00008000
_IN_ISDIR = 0x40000000
_FILE_EVENTS = (
    _IN_MODIFY | _IN_ATTRIB | _IN_CLOSE_WRITE | _IN_MOVED_FROM | _IN_MOVED_TO
    | _IN_CREATE | _IN_DELETE
)
_WATCH_MASK = _FILE_EVENTS | _IN_DELETE_SELF | _IN_MOVE_SELF | _IN_ISDIR


class ArchiveCorpusWatch:
    """Kernel change list for one corpus tree. Unsupported hosts stay unarmed."""

    def __init__(self):
        self.lock = threading.Lock()
        self.files = None
        self._fd = None
        self._add = None
        self._remove = None
        self._wd_to_dir = {}
        self._dir_to_wd = {}
        self._overflow = False
        self._dirty = set()
        self._rescan = set()

    def close(self):
        with self.lock:
            self._close()

    def _close(self):
        if self._fd is not None:
            os.close(self._fd)
        self._fd = None
        self._add = None
        self._remove = None
        self._wd_to_dir.clear()
        self._dir_to_wd.clear()
        self.files = None
        self._dirty.clear()
        self._rescan.clear()

    def _open(self):
        if self._fd is not None or sys.platform != "linux":
            return self._fd is not None
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            initialize = libc.inotify_init1
            initialize.argtypes = (ctypes.c_int,)
            initialize.restype = ctypes.c_int
            add = libc.inotify_add_watch
            add.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32)
            add.restype = ctypes.c_int
            remove = libc.inotify_rm_watch
            remove.argtypes = (ctypes.c_int, ctypes.c_int)
            remove.restype = ctypes.c_int
            fd = initialize(os.O_NONBLOCK | os.O_CLOEXEC)
            if fd < 0:
                return False
            self._fd = fd
            self._add = add
            self._remove = remove
            return True
        except (AttributeError, OSError):
            self._close()
            return False

    def ensure_dirs(self, directories):
        """Watch these directories. New ones arm immediately; failures overflow."""
        with self.lock:
            if not self._open():
                self._overflow = True
                return False
            for directory in directories:
                self._watch(directory)
            return not self._overflow

    def _watch(self, directory):
        path = os.fspath(directory)
        if path in self._dir_to_wd or self._fd is None:
            return
        if not os.path.isdir(path) or os.path.islink(path):
            return
        wd = self._add(self._fd, os.fsencode(path), _WATCH_MASK)
        if wd < 0:
            self._overflow = True
            return
        self._wd_to_dir[wd] = path
        self._dir_to_wd[path] = wd

    def consume(self):
        """Return (overflow, dirty_paths, rescan_dirs) and clear the pending set.

        overflow means the kernel dropped events or the watch is unavailable.
        The caller must walk the corpus. dirty_paths are files to stat.
        rescan_dirs are directories whose children may have appeared or vanished.
        """
        with self.lock:
            return self._consume()

    def _consume(self):
        self._drain()
        overflow = self._overflow or self._fd is None
        dirty = set(self._dirty)
        rescan = set(self._rescan)
        self._overflow = False
        self._dirty.clear()
        self._rescan.clear()
        return overflow, dirty, rescan

    def _drain(self):
        while self._fd is not None:
            try:
                data = os.read(self._fd, 65536)
            except BlockingIOError:
                return
            except OSError:
                self._overflow = True
                self._close()
                return
            if not data:
                self._overflow = True
                return
            offset = 0
            while offset + 16 <= len(data):
                wd, mask, _cookie, name_len = struct.unpack_from("iIII", data, offset)
                offset += 16
                raw = data[offset:offset + name_len]
                offset += name_len
                if mask & _IN_Q_OVERFLOW:
                    self._overflow = True
                    continue
                directory = self._wd_to_dir.get(wd)
                if directory is None:
                    continue
                if mask & (_IN_IGNORED | _IN_DELETE_SELF | _IN_MOVE_SELF):
                    self._wd_to_dir.pop(wd, None)
                    self._dir_to_wd.pop(directory, None)
                    self._rescan.add(directory)
                    self._overflow = True
                    continue
                name = raw.split(b"\x00", 1)[0]
                try:
                    decoded = os.fsdecode(name)
                except UnicodeDecodeError:
                    self._overflow = True
                    continue
                if not decoded:
                    continue
                path = os.path.join(directory, decoded)
                if mask & _IN_ISDIR:
                    self._rescan.add(path)
                    if mask & (_IN_CREATE | _IN_MOVED_TO):
                        self._watch(path)
                    continue
                if mask & _FILE_EVENTS:
                    self._dirty.add(path)

    def adopt(self, files):
        with self.lock:
            self.files = dict(files)

    def armed(self):
        with self.lock:
            return self._fd is not None and self.files is not None

    def reset(self):
        with self.lock:
            self._close()
            self._overflow = False
