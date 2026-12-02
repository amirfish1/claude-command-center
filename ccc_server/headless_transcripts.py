"""Short-lived launch hints for Claude transcripts awaiting the archive scan."""

from contextlib import closing
from pathlib import Path
import sqlite3
import time


_FILENAME = "headless-transcripts.sqlite3"
_RETENTION_S = 60 * 60


def record(state_dir, session_id, cwd):
    """Share a launch with the dashboard and its independent list reader."""
    sid = str(session_id or "").strip()
    if not sid or Path(sid).name != sid:
        return
    now = time.time()
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        workdir = str(Path(cwd).resolve())
        with closing(sqlite3.connect(state_dir / _FILENAME, timeout=0.1)) as con, con:
            con.execute("""CREATE TABLE IF NOT EXISTS launches (
                session_id TEXT PRIMARY KEY, cwd TEXT NOT NULL, launched_at REAL NOT NULL
            )""")
            con.execute("CREATE INDEX IF NOT EXISTS launches_time ON launches (launched_at)")
            con.execute("DELETE FROM launches WHERE launched_at < ?", (now - _RETENTION_S,))
            con.execute("INSERT OR REPLACE INTO launches VALUES (?, ?, ?)", (sid, workdir, now))
    except (OSError, RuntimeError, sqlite3.Error):
        pass  # A hint can be missed without affecting the run or archive discovery.


def recent(state_dir):
    """Read only the recent launch IDs and their working directories."""
    try:
        db = (state_dir / _FILENAME).absolute().as_uri()
        with closing(sqlite3.connect(db + "?mode=ro", uri=True, timeout=0.1)) as con:
            return con.execute(
                "SELECT session_id, cwd FROM launches WHERE launched_at >= ?",
                (time.time() - _RETENTION_S,),
            ).fetchall()
    except (OSError, sqlite3.Error):
        return []
