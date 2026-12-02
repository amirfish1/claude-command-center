"""Continuation handoff fields of `ccc brief`: the newest ask is kept in
full, footer JSON does not eat the last-reply budget, and the footer's
unfinished work is listed as open items."""

import json

import ccc_server.session_brief as session_brief

SEP = "\n---\n"


def _reply_with_footer(body, next_step="None.", actions=()):
    completion = {"version": 1, "remaining_actions": [
        {"text": t, "confidence": 0.9, "downside": 0.1, "reversible": True, "within_scope": True}
        for t in actions]}
    return (body + "\n<session-state>\nDID: x\nINSIGHT: y\nNEXT_STEP_USER: " + next_step
            + "\n<!--\nNEXT_ACTION: null\nCOMPLETION: " + json.dumps(completion) + "\n-->\n</session-state>")


def test_newest_ask_is_kept_far_past_the_old_150_char_stub():
    newest = "Okay yeah, I really like the plan. " + "We must check the API for the release. " * 20
    asks = session_brief._last_user_asks(SEP.join(["older ask " * 80, newest]))
    assert len(asks) == 2
    assert "check the API" in asks[-1]
    assert len(asks[-1]) > 600
    assert len(asks[0]) <= session_brief.ASK_CHARS + 1


def test_open_items_lists_remaining_actions_and_user_step():
    report = SEP.join(["earlier", _reply_with_footer(
        "Draft is ready.", next_step="Approve sending the Tony recap draft.",
        actions=["Send Tony recap draft (Gmail draft r-123)", "Port number after A2P approval"])])
    items = session_brief._open_items(report)
    assert items[0].startswith("user: Approve sending the Tony recap draft")
    assert "Send Tony recap draft (Gmail draft r-123)" in items
    assert "Port number after A2P approval" in items


def test_open_items_empty_without_footer_or_when_nothing_pending():
    assert session_brief._open_items("plain reply, no footer") == []
    assert session_brief._open_items(_reply_with_footer("done", actions=())) == []


def test_last_reply_drops_footer_json_but_keeps_visible_lines():
    body = "The fix is live. " * 10
    reply = session_brief._last_reply(_reply_with_footer(body, actions=["a" * 3000]))
    assert "COMPLETION" not in reply
    assert "NEXT_ACTION" not in reply
    assert "The fix is live." in reply
    assert "NEXT_STEP_USER: None." in reply


BOILER = ("You are continuing a task from an earlier Claude session, which ran long.\n\n"
          "Origin session id: 1ecf209c-75d4-4e01-b61d-60d208be6756\nnote\n  ls x\n\n"
          "Task: {task}\n\nRetrieve context SELECTIVELY. Never open or Read the whole transcript")


def test_continuation_boilerplate_is_reduced_to_the_users_request():
    prompts = SEP.join([BOILER.format(task="show used and week-elapsed as two separate bars"),
                        "looks good", "ship it"])
    assert session_brief._first_user_ask(prompts) == "show used and week-elapsed as two separate bars"
    asks = session_brief._last_user_asks(SEP.join([BOILER.format(task="check the robinhood mcp"), "ok"]))
    assert asks == ["check the robinhood mcp", "ok"]


def test_first_ask_skips_injected_messages():
    prompts = SEP.join(["[watchtower] BECKY-1:run queued", "build the analytics page"])
    assert session_brief._first_user_ask(prompts) == "build the analytics page"
