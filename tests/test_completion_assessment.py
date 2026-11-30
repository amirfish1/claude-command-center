"""Evidence-backed completion gates and backwards-compatible footer parsing."""
import json

import pytest
import server  # Initialize the shared core before extracted modules.

from ccc_server.session_graph import (
    _CCC_SESSION_STATE_SYSTEM_PROMPT,
    _claude_session_state_args,
    _completion_assessment,
    _parse_session_state,
)


def completed():
    return {
        "version": 1,
        "resolution": {"score": 0.9, "evidence": "Original requested behavior implemented."},
        "verification": {"score": 0.8, "evidence": "Original reproduction and regression checks passed."},
        "delivery": {"score": 1, "evidence": "Remote ref matches the delivered commit."},
        "decision_dependency": {"score": 0, "evidence": "No consequential decision remains."},
        "caveats": [], "remaining_actions": [],
    }


def footer(assessment):
    return '<session-state>\nDID: Implemented the request.\nINSIGHT: Verified the original failure.\nNEXT_STEP_USER: None.\nCOMPLETION: ' + json.dumps(assessment) + '\n</session-state>'


def test_boundary_scores_pass_without_averaging():
    state = _parse_session_state(footer(completed()))
    assert state["did"] == "Implemented the request."
    assert state["completion"]["ready_to_close"] is True
    assert state["completion"]["reasons"] == []


def topic_scope(closure_met=False):
    return {"goal": "Make session rows reliable for tracking an ongoing experiment.",
        "done_when": "Actions and status remain accurate across real follow-ups.",
        "closure_met": closure_met,
        "evidence": "One chip fix shipped; the broader workflow is still being evaluated."}


def test_shipped_milestone_cannot_close_an_open_topic_even_with_passing_scores():
    assessment = completed()
    assessment["scope"] = topic_scope()
    assessment["ready_to_close"] = True
    state = _parse_session_state(footer(assessment))
    assert state["completion"]["valid"] is True
    assert state["completion"]["scope"] == assessment["scope"]
    assert state["completion"]["ready_to_close"] is False
    assert state["completion"]["reasons"] == ["Topic goal is not yet met."]
    assert state["next_step_user"] == "None."
    assert "next_action" not in state


def test_met_topic_criteria_still_require_all_existing_completion_gates():
    assessment = completed()
    assessment["scope"] = topic_scope(True)
    assessment["scope"]["evidence"] = "Original workflow and follow-up cases passed."
    assert _completion_assessment(assessment)["ready_to_close"] is True
    assessment["verification"]["score"] = 0.5
    assert _completion_assessment(assessment)["ready_to_close"] is False


@pytest.mark.parametrize("scope", [None, {}, [], "ongoing",
    {**topic_scope(), "closure_met": "false"}, {**topic_scope(), "closure_met": 0},
    {**topic_scope(), "goal": " "}, {**topic_scope(), "done_when": None},
    {**topic_scope(), "evidence": ""}])
def test_explicit_malformed_scope_fails_closed(scope):
    assessment = completed()
    assessment["scope"] = scope
    result = _completion_assessment(assessment)
    assert result["valid"] is False
    assert result["ready_to_close"] is False


@pytest.mark.parametrize("axis,score", [
    ("resolution", 0.899), ("verification", 0.799), ("delivery", 0.999),
    ("decision_dependency", 0.001),
])
def test_each_gate_independently_blocks_completion(axis, score):
    assessment = completed()
    assessment[axis]["score"] = score
    assessment["ready_to_close"] = True  # A model verdict cannot override the gates.
    result = _completion_assessment(assessment)
    assert result["valid"] is True
    assert result["ready_to_close"] is False
    assert result["reasons"]


@pytest.mark.parametrize("bad", [True, "1", None, -0.1, 1.1, float('nan'), float('inf'), 10**400])
def test_scores_must_be_finite_real_numbers_in_range(bad):
    assessment = completed()
    assessment["resolution"]["score"] = bad
    assert _completion_assessment(assessment)["valid"] is False


@pytest.mark.parametrize("delivery_score", [0, 1])
def test_delivery_not_applicable_blocks_close_and_still_requires_valid_metadata(delivery_score):
    assessment = completed()
    assessment["delivery"] = {"score": delivery_score, "applicable": False, "evidence": "Analysis-only request; no artifact to deliver."}
    result = _completion_assessment(assessment)
    assert result["valid"] is True
    assert result["ready_to_close"] is False
    assert "Delivery is incomplete." in result["reasons"]
    assessment["delivery"]["applicable"] = "false"
    assert _completion_assessment(assessment)["valid"] is False
    assessment["delivery"] = {"score": 0, "applicable": False, "evidence": " "}
    assert _completion_assessment(assessment)["valid"] is False


@pytest.mark.parametrize("key", ["resolution", "verification", "delivery", "decision_dependency", "caveats", "remaining_actions"])
def test_missing_assessment_fields_fail_closed(key):
    assessment = completed()
    del assessment[key]
    assert _completion_assessment(assessment)["ready_to_close"] is False


def test_caveats_must_be_disclosed_and_blocking_caveats_prevent_close():
    assessment = completed()
    assessment["caveats"] = [{"text": "Optional enhancement tracked in TEST-12.", "blocking": False}]
    assert _completion_assessment(assessment)["ready_to_close"] is True
    assessment["caveats"][0]["blocking"] = True
    assert _completion_assessment(assessment)["ready_to_close"] is False
    del assessment["caveats"][0]["blocking"]
    assert _completion_assessment(assessment)["valid"] is False


def test_pending_low_downside_work_does_not_become_complete_by_scoring_it_highly():
    assessment = completed()
    assessment["remaining_actions"] = [{"text": "Run the original reproduction.", "confidence": 0.95,
        "downside": 0.05, "within_scope": True, "reversible": True}]
    result = _completion_assessment(assessment)
    assert result["ready_to_close"] is False
    assert "Unfinished actions remain." in result["reasons"]
    assessment["remaining_actions"][0]["downside"] = "low"
    assert _completion_assessment(assessment)["valid"] is False


@pytest.mark.parametrize("owner", ["agent", "user", "external"])
def test_plan_owner_is_preserved_without_becoming_a_user_approval(owner):
    assessment = completed()
    assessment["remaining_actions"] = [{"text": "At the next continuation, compare the restored goal with the saved goal.",
        "owner": owner, "confidence": 0.9, "downside": 0.05, "within_scope": True, "reversible": True}]
    state = _parse_session_state(footer(assessment))
    assert state["completion"]["valid"] is True
    assert state["completion"]["remaining_actions"][0]["owner"] == owner
    assert state["completion"]["ready_to_close"] is False
    assert state["next_step_user"] == "None."
    assert "next_action" not in state


@pytest.mark.parametrize("owner", [None, "", "assistant", False, [], {}])
def test_malformed_explicit_plan_owner_fails_closed(owner):
    assessment = completed()
    assessment["remaining_actions"] = [{"text": "Check the restored goal.", "owner": owner,
        "confidence": 0.9, "downside": 0.05, "within_scope": True, "reversible": True}]
    result = _completion_assessment(assessment)
    assert result["valid"] is False
    assert result["ready_to_close"] is False


@pytest.mark.parametrize("requires_approval", [False, True])
def test_diagnosed_malfunction_stays_open_until_the_remedy_is_handled(requires_approval):
    assessment = completed()
    assessment["resolution"] = {"score": 0.5, "evidence": "Found a disabled integration; it still fails."}
    assessment["decision_dependency"] = {"score": 1 if requires_approval else 0,
        "evidence": "Repair needs new authorization." if requires_approval else "Repair already authorized."}
    assessment["remaining_actions"] = [{"text": "Connect the existing integration and verify the original failure.",
        "confidence": 0.95, "downside": 0.1, "within_scope": not requires_approval, "reversible": True}]
    text = footer(assessment)
    if requires_approval:
        text = text.replace("NEXT_STEP_USER: None.",
            'NEXT_STEP_USER: Approve connecting the disabled integration.\n'
            'NEXT_ACTION: {"label":"Connect","reply":"Connect the disabled integration and verify it."}')
    state = _parse_session_state(text)
    assert state["completion"]["ready_to_close"] is False
    assert "Unfinished actions remain." in state["completion"]["reasons"]
    if requires_approval:
        assert state["next_action"]["label"] == "Connect"
        assert "A user decision remains." in state["completion"]["reasons"]
    else:
        assert state["next_step_user"] == "None."
        assert "next_action" not in state


def test_explicit_explanation_only_keeps_unbuilt_topic_open_without_fabricated_approval():
    assessment = completed()
    assessment["resolution"]["evidence"] = "Answered the explicit explanation-only request with the verified cause."
    assessment["delivery"] = {"applicable": False, "score": 0,
        "evidence": "User explicitly requested an explanation without changes."}
    state = _parse_session_state(footer(assessment))
    assert state["completion"]["ready_to_close"] is False
    assert "Delivery is incomplete." in state["completion"]["reasons"]
    assert state["next_step_user"] == "None."
    assert "next_action" not in state


@pytest.mark.parametrize("raw", ["not JSON", '{"version":1}', 'null', '[]', 'true'])
def test_invalid_json_does_not_erase_the_legacy_summary_or_recommend_close(raw):
    text = '<session-state>\nDID: Partial work.\nCOMPLETION: ' + raw + '\n</session-state>'
    state = _parse_session_state(text)
    assert state["did"] == "Partial work."
    assert state["completion"]["ready_to_close"] is False


def test_last_footer_wins_and_legacy_response_shape_is_preserved():
    legacy = '<session-state>\nDID: More work remains.\nINSIGHT: Found a gap.\nNEXT_STEP_USER: None.\n</session-state>'
    expected = {"did": "More work remains.", "insight": "Found a gap.", "next_step_user": "None."}
    assert _parse_session_state(legacy) == expected
    assert _parse_session_state(footer(completed()) + '\n' + legacy) == expected


def test_prompt_is_delivered_through_existing_system_instruction_channel():
    assert _CCC_SESSION_STATE_SYSTEM_PROMPT in _claude_session_state_args()[1]
    for term in ("COMPLETION:", "remaining_actions", "decision_dependency", "Never infer authorization", "manual archive", "instead of asking"):
        assert term in _CCC_SESSION_STATE_SYSTEM_PROMPT


def test_prompt_forbids_narrowing_an_open_ended_goal():
    # CCC-234: "maybe we don't need all of these jobs?" was closed after
    # disabling two leftovers while the reply itself proposed the next cut.
    for term in ("never a narrower subset", "targets the whole set", "the next useful reduction", "caveat is\nblocking"):
        assert term in _CCC_SESSION_STATE_SYSTEM_PROMPT


def test_prompt_keeps_theoretical_answers_open_until_a_working_result_is_delivered():
    for term in ("Answering a theoretical or design question", "If nothing has been built",
                 "keep closure_met false", "next concrete implementation step",
                 "never bypasses the delivery", "explanation\nonly or no changes"):
        assert term in _CCC_SESSION_STATE_SYSTEM_PROMPT
    assert "complete without implementation" not in _CCC_SESSION_STATE_SYSTEM_PROMPT


def _pushed_awaiting_deploy():
    assessment = completed()
    assessment["scope"] = {"goal": "Fix false alert", "done_when": "Production has the fix",
                           "closure_met": False, "evidence": "Pushed; not deployed"}
    assessment["delivery"] = {"score": 0.5, "evidence": "Pushed to origin/next; not yet deployed"}
    assessment["caveats"] = [{"text": "Production alert remains until the scheduled release deploys.", "blocking": True}]
    assessment["remaining_actions"] = [
        {"text": "external: Scheduled release deploys commit abc123.", "confidence": 0.95, "downside": 0.1,
         "reversible": True, "within_scope": True, "owner": "external"},
        {"text": "After deployment, verify the alert is gone.", "confidence": 0.98, "downside": 0,
         "reversible": True, "within_scope": True, "owner": "agent"}]
    return assessment


def test_pushed_work_waiting_only_on_a_deploy_is_ready_to_close():
    result = _completion_assessment(_pushed_awaiting_deploy())
    assert result["ready_to_close"] is True and result["remaining_actions"] == []
    # The lifted waits stay visible for the transcript's "Waiting on" strip.
    assert result["deploy_waits"] == ["external: Scheduled release deploys commit abc123.",
                                      "After deployment, verify the alert is gone."]


def test_deploy_wait_does_not_excuse_unpushed_or_other_open_work():
    unpushed = _pushed_awaiting_deploy()
    unpushed["delivery"]["score"] = 0.2
    assert _completion_assessment(unpushed)["ready_to_close"] is False
    other = _pushed_awaiting_deploy()
    other["remaining_actions"].append({"text": "Write the missing regression test.", "confidence": 0.9,
        "downside": 0, "reversible": True, "within_scope": True, "owner": "agent"})
    assert _completion_assessment(other)["ready_to_close"] is False


def test_captured_joyce_completion_replay_is_ready_to_close():
    captured = {"version": 1,
        "scope": {"goal": "Resolve incorrect $95 price alert", "done_when": "Production excludes standalone payments",
                  "closure_met": False, "evidence": "Fix pushed to next; production deployment remains pending"},
        "resolution": {"score": 0.85, "evidence": "Comparison fixed and stale approval guarded"},
        "verification": {"score": 0.85, "evidence": "59 tests passed; replay of 608 purchases"},
        "delivery": {"score": 0.5, "evidence": "1173a1b9b pushed to origin/next; not yet deployed", "applicable": True},
        "decision_dependency": {"score": 0, "evidence": "No user decision required"},
        "caveats": [{"text": "Production alert remains until the scheduled release deploys.", "blocking": True}],
        "remaining_actions": [
            {"text": "external: Scheduled release deploys commit 1173a1b9b; success is a healthy production deployment containing the fix.",
             "confidence": 0.95, "downside": 0.1, "reversible": True, "within_scope": True},
            {"text": "agent: After deployment, verify LCPP's price-review response no longer includes the false alert.",
             "confidence": 0.98, "downside": 0, "reversible": True, "within_scope": True}]}
    result = _completion_assessment(captured)
    assert result["ready_to_close"] is True, result["reasons"]
    captured["resolution"]["score"] = 0.7
    assert _completion_assessment(captured)["ready_to_close"] is False
