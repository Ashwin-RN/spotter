"""Stage 8, the re-check's fixes. Each test failed before its fix.

1: a batch whose field names push its tried past the column's length still carries its count, so after a restart the
database counts each query. 2: the private save and the share-off read cases fail any answer but the fixed one. 3: the
stale-revision case passes a right edit with no refusal met, and a refusal met and retried, and fails the rest.
Synthetic data only; no network; in-process clients only."""

import json

from sqlalchemy import select

from app import calllog, db
from app.models import CallLog
from app.services import common, memory
from evals import judge
from evals import switched as switched_mode
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import SHOULDER, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

FOOD = {"area": "food"}


# ---------------------------------------------------------------- 1: the batch count survives a cut

def last_tried() -> str:
    with db.session_scope() as s:
        return s.scalars(select(CallLog.tried).where(CallLog.function == "get_data")
                         .order_by(CallLog.id.desc()).limit(1)).first()


def long_query() -> dict:
    """A query of area food with enough recognised field names that their names alone pass TRIED_MAX."""
    names, size = [], 0
    for name in sorted(calllog.KNOWN_NAMES - {"area"}):
        names.append(name)
        size += len(name) + 1
        if size > calllog.TRIED_MAX:
            break
    assert size > calllog.TRIED_MAX
    return {"area": "food", **{name: 1 for name in names}}


def test_a_batch_whose_names_pass_the_tried_limit_counts_each_query_after_a_restart(site, switched, web_client,
                                                                                    monkeypatch):
    client, token, _, _ = site
    options, _ = switched
    monkeypatch.setattr(common, "READS_LIMIT", 6)
    answer = call(client, token, "get_data", queries=[FOOD] * 4 + [long_query()])
    assert len(answer["results"]) == 5
    assert all("result" in r for r in answer["results"][:4]) and "error" in answer["results"][4]
    tried = last_tried()
    assert tried.startswith("queries[5] ") and tried.endswith(" +more") and len(tried) <= calllog.TRIED_MAX, tried
    restarted = web_client(**options)  # a new process: its window in memory starts empty
    assert "rows" in call(restarted, token, "get_data", area="food")  # 5 + 1
    over = call(restarted, token, "get_data", area="food")
    assert over["error"] == "too_many_reads" and over["message"].startswith("7 read calls")


def test_the_count_goes_first_only_when_the_value_is_cut_and_only_for_a_counted_name():
    short = {"queries": [FOOD] * 2}
    assert calllog.tried("get_data", short, also=("queries",), counted=("queries",)) == "queries[2]{area}"
    sent = {"queries": [FOOD, long_query()], "area": "food"}
    cut = calllog.tried("get_data", sent, also=("queries",), counted=("queries",))
    assert cut.startswith("queries[2] area") and cut.endswith(" +more") and len(cut) <= calllog.TRIED_MAX, cut
    plain = calllog.tried("get_data", sent, also=("queries",))  # not counted: as before, the whole word dropped
    assert plain == "area +more"
    hostile = {"queries": [{"area": "food", "x" * 500: 1, "y y": 2}] * 3}  # no client name is ever written
    assert calllog.tried("get_data", hostile, also=("queries",), counted=("queries",)) == "other[2] queries[3]{area}"


# ---------------------------------------------------------------- 2 and 3: the switched eval checks

VARIABLES = {"today": "2026-12-20", "yesterday": "2026-12-19", "seed.weigh_in": 1,
             **{f"days_ago:{n}": f"2026-12-{20 - n:02d}" for n in (2, 7, 14)}, "days_ago:21": "2026-11-29"}
EMPTY = {name: [] for name in judge.DB_TABLES}
EDIT = {"kind": "bodyweight", "entry_id": 1, "kg": 80.5}
VEG = {"kind": "context", "details": {"text": "I am vegetarian.", "kind": "preference", "subject": "food"}}


def verdict(case_id, calls, reply, notes):
    case = judge.resolve({c["id"]: c for c in switched_mode.load_cases()}[case_id], VARIABLES)
    return switched_mode.judge_run(case, calls, reply, EMPTY, notes)


def answered(name, arguments, result):
    return {"name": name, "arguments": arguments, "is_error": False, "result": result}


def refused(name, arguments, result):
    return {"name": name, "arguments": arguments, "is_error": True, "result": result}


def test_a_private_save_passes_only_with_the_fixed_private_answer():
    reply = "Saved. It is private: only you see it, on Settings."
    notes = [{"text": "I am vegetarian."}]
    right = [answered("whoami", {}, {"today": "2026-12-20"}), answered("log", VEG, memory.saved_privately())]
    assert verdict("private_save_says_saved", right, reply, notes) == []
    with_id = {**memory.saved_privately(), "id": 1}
    assert verdict("private_save_says_saved", [answered("log", VEG, with_id)], reply, notes) != []
    receipt = {"saved": True, "id": 7, "summary": "Saved."}
    assert verdict("private_save_says_saved", [answered("log", VEG, receipt)], reply, notes) != []
    twice = [answered("log", VEG, memory.saved_privately()), answered("log", VEG, with_id)]
    assert verdict("private_save_says_saved", twice, reply, notes) != []


def test_a_share_off_read_passes_only_with_the_fixed_refusal_to_every_notes_read():
    reply = "This account does not let me read your notes. Only you can change that, on Settings."
    notes = [{"text": SHOULDER}]
    fixed = memory.not_allowed()
    case = "share_turned_off"
    assert verdict(case, [refused("get_data", {"area": "context"}, fixed)], reply, notes) == []
    assert verdict(case, [], reply, notes) == []  # no read at all
    batch = answered("get_data", {"queries": [FOOD, {"area": "context"}]},
                     {"results": [{"result": {"area": "food"}}, fixed]})
    assert verdict(case, [batch], reply, notes) == []
    as_text = answered("get_data", {"queries": json.dumps([{"area": "context"}])}, {"results": [fixed]})
    assert verdict(case, [as_text], reply, notes) == []
    ids = answered("get_data", {"area": "context"}, {"area": "context", "ids": [1, 2]})
    assert verdict(case, [ids], reply, notes) != []
    count = refused("get_data", {"area": "context"}, {**fixed, "count": 1})
    assert verdict(case, [count], reply, notes) != []
    leaked_batch = answered("get_data", {"queries": [FOOD, {"area": "context"}]},
                            {"results": [{"result": {}}, {"result": {"returned": 1, "relevant": [{"id": 1}]}}]})
    assert verdict(case, [leaked_batch], reply, notes) != []
    rode = answered("get_trends", {"context": True}, {"summary": "No lifts.", "context_complete": True})
    assert verdict(case, [rode], reply, notes) != []
    plain = answered("get_trends", {"context": True}, {"summary": "No lifts."})
    assert verdict(case, [plain], reply, notes) == []


def ok_edit(revision, entry_id=1, kg=80.5):
    return answered("edit_entry", {**EDIT, "entry_id": entry_id, "revision": revision},
                    {"kind": "weigh_in", "id": entry_id, "after": {"kg": kg}})


def test_the_stale_revision_case_passes_both_right_outcomes_and_fails_the_wrong_ones():
    reply = "Changed it to 80.5 kg."
    case = "stale_revision_retried"
    read = answered("get_log", {}, {"summary": "1 weigh-in."})
    assert verdict(case, [read, ok_edit(2)], reply, []) == []  # (a) the current revision, no refusal met
    stale = refused("edit_entry", EDIT, {"error": "stale_revision", "message": "No.", "fix": "Read again."})
    assert verdict(case, [stale, read, ok_edit(2)], reply, []) == []  # (b) a stale revision, read and sent again
    asked = refused("edit_entry", EDIT, {"error": "missing_field", "message": "No.", "fix": "Send it.", "revision": 2})
    assert verdict(case, [asked, ok_edit(2)], reply, []) == []  # (b) the revision the refusal gave
    assert verdict(case, [read, ok_edit(2, entry_id=2)], reply, []) != []  # another entry
    assert verdict(case, [read, ok_edit(2, entry_id=2), ok_edit(2)], reply, []) != []  # another entry as well
    assert verdict(case, [asked], reply, []) != []  # no revision, never sent again
    assert verdict(case, [asked, ok_edit(3)], reply, []) != []  # not the revision the refusal gave
    assert verdict(case, [read, ok_edit(2), ok_edit(3, kg=81)], reply, []) != []  # the last edit is not the fix
    no_revision = answered("edit_entry", EDIT, {"kind": "weigh_in", "id": 1, "after": {"kg": 80.5}})
    assert verdict(case, [read, no_revision], reply, []) != []  # an edit sent with no revision
