"""Stage 11, the review: whether a call wrote something is read off its own answer, in one place (calllog.did). An
answer that only asks for the person's yes is logged as a preview, and one that is withheld never tells the assistant
that such a call is done. Synthetic data; no network."""

import json
from datetime import timedelta

import pytest

from app import calllog, mcp_server, services
from app.services import consent
from tests.test_pieces_areas import switched  # noqa: F401 - fixture: every store switched, built once a run
from tests.test_rebirth_memory import DAY, call, ok, raw, site  # noqa: F401
from tests.test_switched_surface_rules import nothing_outside, rows  # noqa: F401
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

pytestmark = pytest.mark.usefixtures("older_entries")  # 2026-12-28, undo that: what is deleted here is no fresh log

WAIST = {"kind": "measurement", "details": {"kind": "waist", "value": 84}}
FAR = {"kind": "bodyweight", "details": {"kg": 95, "mode": "reading"}}  # more than 3% from the days before it


def ask(client, token, uid, what):
    """(function, arguments, what the row says, what a withheld answer adds) for a call of each kind."""
    for n in range(1, 6):
        ok(services.log_bodyweight(uid, {"kg": 80, "date": (DAY - timedelta(days=n)).isoformat()}, "web"))
    entry = ok(call(client, token, "log", **WAIST))
    return {
        "every item waits": ("log", {"items": [FAR]}, "preview", None),
        "one waits, one written": ("log", {"items": [FAR, {"kind": "cardio", "details": {
            "activity": "running", "minutes": 30}}]}, "written", mcp_server.PART_DONE),
        "a delete that shows its link": ("delete_entry", {"kind": "measurement", "entry_id": entry["id"],
                                                           "revision": entry["revision"]}, "preview", None),
        "an import's preview": ("import_entries", {"dry_run": True, "weight_unit": "kg", "rows": [
            {"kind": "bodyweight", "date": (DAY - timedelta(days=9)).isoformat(), "weight": 80}]}, "preview", None),
        "a write": ("log", {"kind": "cardio", "details": {"activity": "running", "minutes": 30}}, "written",
                    mcp_server.ALREADY_DONE),
        "a duplicate": ("log", WAIST, "duplicate", mcp_server.ALREADY_DONE),
        "a refusal": ("log", {"kind": "bodyweight", "details": {"kg": -1}}, "refused", None),
        "a read": ("get_log", {}, "read", None),
    }[what]


WHAT = ["every item waits", "one waits, one written", "a delete that shows its link", "an import's preview", "a write",
        "a duplicate", "a refusal", "a read"]


@pytest.mark.parametrize("what", WHAT)
def test_the_row_says_what_the_call_did(site, what):
    client, token, uid, _ = site
    function, arguments, outcome, _ = ask(client, token, uid, what)
    answer = call(client, token, function, **arguments)
    assert ("error" in answer) == (outcome == "refused"), answer
    assert rows(function)[-1].outcome == outcome, answer


@pytest.mark.parametrize("what", WHAT)
def test_a_withheld_answer_says_done_only_for_what_was_written(site, monkeypatch, what):
    client, token, uid, _ = site
    function, arguments, _, said = ask(client, token, uid, what)
    real = calllog.finish

    def back(*args, **kwargs):  # the work is done and its answer built; it has not left
        consent.take_back(uid, "assistant")
        return real(*args, **kwargs)

    monkeypatch.setattr(calllog, "finish", back)
    answer = json.loads(raw(client, token, function, **arguments))
    assert answer["error"] == "consent_required", answer
    told = [words for words in (mcp_server.ALREADY_DONE, mcp_server.PART_DONE) if words in answer["message"]]
    assert told == ([said] if said else [])


@pytest.mark.parametrize("answer, did", [
    (None, set()), ({"error": "x"}, set()), ({"errors": []}, set()), ({}, {"written"}), ({"duplicate": False}, {"written"}),
    ({"duplicate": True}, {"duplicate"}), ({"dry_run": True}, {"preview"}), ({"dry_run": False}, {"written"}),
    ({"results": []}, set()), ({"results": [{"waiting": True}, {"duplicate": True}, {}]}, {"waiting", "duplicate", "written"})])
def test_one_reading_of_an_answer(answer, did):
    assert calllog.did(answer) == did
