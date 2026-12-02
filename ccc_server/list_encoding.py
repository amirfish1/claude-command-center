"""Optional compression of canonical list JSON without changing its payload."""

import ctypes
import ctypes.util
from functools import lru_cache
import gzip
import hashlib
import json
import threading

from .bounded_cache import ByteBudgetCache
from . import archive_list_replay, static_encoding


_CACHE = ByteBudgetCache(8 << 20, 32)
_HISTORY_CACHE = ByteBudgetCache(12 << 20, 4)
_LOCK = threading.Lock()
_FLIGHTS = {}


@lru_cache(maxsize=1)
def _zstd_encoder():
    try:
        name = ctypes.util.find_library("zstd")
        if not name:
            return None
        library = ctypes.CDLL(name)
        size, ptr, integer = ctypes.c_size_t, ctypes.c_void_p, ctypes.c_int
        for symbol, result, args in (
            ("createCCtx", ptr, ()),
            ("freeCCtx", size, (ptr,)),
            ("compressBound", size, (size,)),
            ("isError", ctypes.c_uint, (size,)),
            ("CCtx_setParameter", size, (ptr, integer, integer)),
            ("compress2", size, (ptr, ptr, size, ptr, size)),
        ):
            function = getattr(library, "ZSTD_" + symbol)
            function.argtypes = args
            function.restype = result
        return library
    except (AttributeError, OSError):
        return None


def _zstd(raw, *, level=3):
    library = _zstd_encoder()
    if library is None:
        return None
    context = library.ZSTD_createCCtx()
    if not context:
        return None
    try:
        # ZSTD_c_compressionLevel and ZSTD_c_windowLog. RFC 9659 caps the
        # window at 8 MiB for HTTP content encoding.
        for parameter, value in ((100, level), (101, 23)):
            if library.ZSTD_isError(library.ZSTD_CCtx_setParameter(context, parameter, value)):
                return None
        capacity = library.ZSTD_compressBound(len(raw))
        if not capacity or library.ZSTD_isError(capacity):
            return None
        output = ctypes.create_string_buffer(capacity)
        length = library.ZSTD_compress2(context, output, capacity, raw, len(raw))
        return None if library.ZSTD_isError(length) else output[:length]
    finally:
        library.ZSTD_freeCCtx(context)


def _encoded_list(raw, encoding):
    key = (encoding, hashlib.sha256(raw).digest())
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    # Coalesce only identical bodies. A large full response must not hold up
    # an unrelated incremental response while the optional encoder runs.
    with _LOCK:
        flight = _FLIGHTS.setdefault(key, [threading.Lock(), 0])
        flight[1] += 1
    try:
        with flight[0]:
            cached = _CACHE.get(key)
            if cached is not None:
                return cached
            if encoding == "zstd":
                compressed = _zstd(raw)
            elif encoding == "gzip":
                compressed = gzip.compress(raw, compresslevel=1)
            else:
                # A 1 MiB window keeps Brotli CPU bounded on large changing lists.
                compressed = static_encoding.brotli(raw, quality=5, window_bits=20)
            if compressed is not None:
                _CACHE.put(key, compressed, len(compressed))
            return compressed
    finally:
        with _LOCK:
            flight[1] -= 1
            if not flight[1]:
                del _FLIGHTS[key]


def accepted_list_encodings(accept):
    supports_zstd = any(item.partition(";")[0].strip().lower() == "zstd"
                        for item in (accept or "").split(","))
    # Full list misses have already paid to project and encode the rows.
    # Prefer the faster encoder on equal client quality weights.
    supported = ("zstd", "br", "gzip") if supports_zstd else ("br", "gzip")
    return static_encoding.accepted_encodings(accept, supported=supported)


def gzip_list(raw):
    """Share fallback encodings with the disk writer for the same body."""
    return _encoded_list(raw, "gzip")


def zstd_list(raw):
    """Share the encoded boot replay with the foreground list sender."""
    return _encoded_list(raw, "zstd")


def representation(raw, gzip_body, accept, *, encode_gzip=None, encodings=None):
    """Choose a supported representation, preserving gzip on optional failure."""
    if len(raw) >= 1024:
        if encodings is None:
            encodings = accepted_list_encodings(accept)
        for encoding in encodings:
            if encoding == "gzip":
                if gzip_body is not None:
                    return gzip_body, "gzip"
                if encode_gzip is not None:
                    return encode_gzip(), "gzip"
            else:
                try:
                    body = _encoded_list(raw, encoding)
                except Exception:
                    body = None
                if body is not None:
                    return body, encoding
    return raw, None


def snapshot_representation(payload, accept, encoded=None, *, zstd_level=3):
    """Negotiate a full JSON snapshot, reusing encodings when retained."""
    if encoded is None:
        encoded = {}
    accepted = static_encoding.accepted_encodings(accept, supported=("zstd", "gzip"))
    raw = None
    for encoding in (*accepted, None):
        if encoding in encoded:
            if encoded[encoding] is not None:
                return encoded[encoding]
            continue
        if raw is None:
            cached_raw = encoded.get(None)
            raw = cached_raw[0] if cached_raw is not None else json.dumps(payload).encode()
        if len(raw) < 1024:
            encoding = None
        if encoding is None:
            body = raw
        else:
            try:
                body = _zstd(raw, level=zstd_level) if encoding == "zstd" else gzip.compress(raw, compresslevel=5)
            except Exception:
                body = None
        if body is not None:
            result = (body, encoding)
            encoded[encoding] = result
            return result
        # An optional encoder can be absent. Avoid rebuilding the raw list
        # on each poll while this same snapshot has a cached fallback.
        encoded[encoding] = None


def history_representation(payload, accept, validator, *, diagnostics=None, fingerprint=None,
                           row_layouts=False, packed_rows=None, packed_runs=None, prefer_zstd=False,
                           check_client=None):
    """Reuse encoded bytes after a fresh full-history projection."""
    supported = ("zstd", "br", "gzip") if prefer_zstd else ("br", "gzip")
    accepted = static_encoding.accepted_encodings(accept, supported=supported)
    if not accepted:
        fingerprint = None
    elif fingerprint is None:
        fingerprint = archive_list_replay.payload_fingerprint(payload)
    key = (fingerprint, accepted, row_layouts)
    cached = _HISTORY_CACHE.get(key) if fingerprint is not None else None
    if diagnostics is not None:
        diagnostics["encoding_hit"] = cached is not None
        diagnostics["row_layouts"] = row_layouts
    if cached is not None:
        body, encoding, etag = cached
        return (None, None, etag) if validator == etag else cached

    if row_layouts:
        layouts, rows = (packed_rows if packed_rows is not None
                         else archive_list_replay.pack_row_layouts(
                             payload["conversations"], check_client=check_client))
        payload = dict(payload, conversations=rows, row_layouts=layouts)
    raw = archive_list_replay.encode_payload(
        payload, packed_runs=packed_runs if row_layouts and packed_rows is not None else None,
        compact=row_layouts, check_client=check_client)
    if check_client is not None:
        check_client()
    etag = '"' + hashlib.sha1(raw).hexdigest() + '"'
    if validator == etag:
        return None, None, etag

    def encode_gzip():
        return (archive_list_replay.encode_gzip_payload(payload, raw)
                or gzip.compress(raw, compresslevel=1))

    body, encoding = representation(raw, None, accept, encode_gzip=encode_gzip, encodings=accepted)
    if fingerprint is not None and encoding:
        _HISTORY_CACHE.put(key, (body, encoding, etag), len(body) + 256)
    return body, encoding, etag
