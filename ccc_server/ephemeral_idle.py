"""Stop an abandoned CCC_EPHEMERAL server (CCC-914).

Verification servers are started by agents and are easy to leave running; one
held ~4.5 GB for ten hours. An ephemeral instance with no HTTP request for
CCC_EPHEMERAL_IDLE_TIMEOUT_S seconds (default 1800, 0 disables) sends itself
SIGTERM. Its conv-reader and background helpers exit when their parent does.

Only requests parsed off a socket count, so warm loops inside the server never
keep it alive. The conv-reader serves browsers on its own port, so the
dashboard also asks it how long it has been quiet.
"""

import os
import signal
import threading
import time

ENV = "CCC_EPHEMERAL_IDLE_TIMEOUT_S"
DEFAULT_TIMEOUT_S = 1800.0
# A stuck non-daemon thread must not keep a stopped server resident.
FORCE_EXIT_S = 60.0

_last_request = None  # time.monotonic() of the latest request in this process


def note_request():
    global _last_request
    _last_request = time.monotonic()


def seconds_since_request():
    """None when this process has not served a request."""
    last = _last_request
    return None if last is None else time.monotonic() - last


def timeout_s():
    """Idle limit for this process, or None when it should never stop."""
    if not os.environ.get("CCC_EPHEMERAL"):
        return None
    try:
        value = float(os.environ.get(ENV, "").strip() or DEFAULT_TIMEOUT_S)
    except ValueError:
        value = DEFAULT_TIMEOUT_S
    return value if value > 0 else None


def idle_s(started, reader_idle=None):
    """Seconds since the last request anywhere, or since `started`."""
    idle = time.monotonic() - started
    for quiet in (seconds_since_request(), reader_idle() if reader_idle else None):
        if quiet is not None:
            idle = min(idle, quiet)
    return idle


def _stop(limit):
    print(f"[ephemeral] no HTTP request for {limit:.0f}s; exiting "
          f"(set {ENV} to change, 0 disables)", flush=True)
    force = threading.Timer(FORCE_EXIT_S, os._exit, args=(0,))
    force.daemon = True
    force.start()
    os.kill(os.getpid(), signal.SIGTERM)


def _watch(limit, started, reader_idle, stop):
    while True:
        remaining = limit - idle_s(started, reader_idle)
        if remaining <= 0:
            stop(limit)
            return
        time.sleep(min(30.0, max(0.2, remaining)))


def start(reader_idle=None, stop=_stop):
    """Watch for idleness. No-op outside ephemeral mode."""
    limit = timeout_s()
    if limit is None:
        return None
    thread = threading.Thread(target=_watch, args=(limit, time.monotonic(), reader_idle, stop),
                              name="ephemeral-idle-exit", daemon=True)
    thread.start()
    return thread
