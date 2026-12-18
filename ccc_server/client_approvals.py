"""Five-minute approval reminders for configured Clients panels."""
import json
import logging
import time
from urllib.parse import urlencode
from urllib.request import urlopen

ACTIONABLE_REVIEWS = {"current", "failed"}


def waiting_rows(payload):
    rows = []
    for draft in payload.get("drafts") or []:
        policy = draft.get("policy") or {}
        if not policy.get("approval_required"):
            continue
        if draft.get("review") not in ACTIONABLE_REVIEWS:
            continue
        rows.append(draft)
    rows.sort(key=lambda row: float(row.get("created") or 0))
    return rows


def format_age(seconds):
    seconds = max(0, int(seconds))
    minutes = seconds // 60
    if minutes < 1:
        return "under a minute"
    if minutes < 60:
        return f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h" if hours else f"{days}d"


def summarize(payload, now=None):
    now = time.time() if now is None else float(now)
    rows = waiting_rows(payload)
    count = len(rows)
    if not count:
        return {
            "summary": "No client replies are waiting for approval",
            "alert": False,
        }
    oldest = rows[0]
    age = format_age(now - float(oldest.get("created") or now))
    noun = "reply" if count == 1 else "replies"
    failed = sum(1 for row in rows if row.get("review") == "failed")
    detail = f"Oldest has waited {age}."
    if failed:
        detail += f" {failed} could not be relevance-checked."
    verb = "needs" if count == 1 else "need"
    title = f"{count} client {noun} {verb} approval"
    return {
        "summary": f"{title} · {detail}",
        "alert": True,
        "url": "/?" + urlencode({"clients": oldest["client"], "view": "drafts"}),
        "key": [count, oldest["client"], oldest["id"], failed],
        "notify": {
            "title": title,
            "body": detail + " Open Clients to review.",
        },
    }



def check(port, folder):
    from ccc_server import app_routines

    # Only installations with a Clients panel have the history proxy.
    # Let the previous routine finish handling reminders during migration.
    if not (folder / "panel.html").is_file() or (folder.parent / "apps/client-inbox/app.json").exists():
        return
    with urlopen(f"http://127.0.0.1:{int(port)}/proxy/client-inbox-history/api/outbox", timeout=10) as response:
        report = summarize(json.load(response))
    state = folder / "approvals.json"
    try:
        previous = json.loads(state.read_text())
    except (OSError, ValueError):
        previous = {}
    if report["alert"] and report["key"] != previous.get("key"):
        note = report["notify"]
        result = app_routines._post_json(port, "/api/notify", {
            **note, "url": report["url"], "kind": "needs_input",
        }, timeout=10)
        if not result.get("ok"):
            raise RuntimeError("Could not post approval reminder")
        try:
            from ccc_server import app_channels
        except ImportError:
            pass
        else:
            app_channels.deliver(note["title"], note["body"], report["url"])
    temporary = state.with_suffix(".tmp")
    temporary.write_text(json.dumps(dict(report, checked=time.time())))
    temporary.replace(state)


def loop(port, folder):
    while True:
        try:
            check(port, folder)
        except Exception:
            logging.exception("Reply approvals check failed")
        time.sleep(300)
