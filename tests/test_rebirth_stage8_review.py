"""Stage 8, the review's fixes (findings 2 to 8, 11 and 12). Each test failed before its fix.

2: a batch of queries sent as JSON text counts each query it runs, in memory and in the database. 3: after a restart
the database counts each query of an earlier batch, from the batch's own row (its tried). 4: off the folded surface
query_context counts as one read, as before Stage 8. 5: a field Stage 8 added, kept out of a surface's schema, is
refused as any unknown field, whatever its value. 6: a note promoted while a page is picked never lets a held cursor
skip it. 7: a batch measures notes in the bytes it sends. 8: a diagnostic label never changes an answer. 11: the
switched eval checks fail the broken runs the review named. 12: the switched can-and-cant says what get_trends does
with several weigh-ins a day. Synthetic data only; no network; in-process clients only."""

import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import db, services
from app.models import CallLog
from app.services import common, context_queries, memory
from evals import judge
from evals import switched as switched_mode
from tests.conftest import claims, sign
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - fixture
from tests.test_rebirth_memory import (  # noqa: F401 - fixtures
    DAY, SHOULDER, choose, ok, person, raw, save, site, switched,
)
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

FOOD = {"area": "food"}


# ---------------------------------------------------------------- 2 and 3: each query a read, in both limits

def test_a_batch_sent_as_json_text_counts_each_query_in_memory(site, monkeypatch):
    client, token, _, _ = site
    monkeypatch.setattr(common, "READS_LIMIT", 6)
    assert len(call(client, token, "get_data", queries=json.dumps([FOOD] * 5))["results"]) == 5
    over = call(client, token, "get_data", queries=json.dumps([FOOD] * 2))  # 5 + 2 is past 6
    assert over["error"] == "too_many_reads" and over["message"].startswith("7 read calls")
    assert "rows" in call(client, token, "get_data", area="food")  # the sixth read
    assert call(client, token, "get_data", area="food")["error"] == "too_many_reads"


def last_tried() -> str:
    with db.session_scope() as s:
        return s.scalars(select(CallLog.tried).where(CallLog.function == "get_data")
                         .order_by(CallLog.id.desc()).limit(1)).first()


@pytest.mark.parametrize("as_text", [False, True])
def test_after_a_restart_the_database_counts_each_query_of_an_earlier_batch(site, switched, web_client, monkeypatch,
                                                                             as_text):
    client, token, _, _ = site
    options, _ = switched
    monkeypatch.setattr(common, "READS_LIMIT", 6)
    queries = [FOOD] * 5
    assert len(call(client, token, "get_data", queries=json.dumps(queries) if as_text else queries)["results"]) == 5
    assert last_tried() == "queries[5]{area}"
    restarted = web_client(**options)  # a new process: its window in memory starts empty
    assert "rows" in call(restarted, token, "get_data", area="food")  # 5 + 1
    over = call(restarted, token, "get_data", area="food")
    assert over["error"] == "too_many_reads" and over["message"].startswith("7 read calls")


def test_the_database_count_reads_a_batch_from_its_row_and_nothing_else(person):
    def row(function, tried, error_code=None, caller="claude"):
        with db.session_scope() as s:
            s.add(CallLog(user_id=person, function=function, started_at=db.utcnow(), ms=1, ok=error_code is None,
                          error_code=error_code, result_bytes=1, caller=caller, tried=tried))

    row("get_data", "queries[3]{area}")
    row("get_data", "queries[9]{area}")  # at most 5 run
    row("get_data", "area fields[2]")
    row("get_log", "queries[4]{area}")  # only get_data batches
    row("get_data", "queries[4]{area}", "too_many_reads", caller=None)  # a sparse row counts nothing
    assert common.check_reads(person, ("get_data", "get_log"), 10, batches=True) is None  # 3 + 5 + 1 + 1
    over = common.check_reads(person, ("get_data", "get_log"), 9, batches=True)
    assert over["error"] == "too_many_reads" and over["message"].startswith("10 read calls")
    assert common.check_reads(person, ("get_data", "get_log"), 4) is None  # without batches: one a row, as before


# ---------------------------------------------------------------- 4: query_context off the folded surface

@pytest.mark.parametrize("mixed", list(MIXED), indirect=True)
def test_off_the_folded_surface_query_context_counts_as_one_read(mixed, monkeypatch):
    client, token, _ = mixed
    monkeypatch.setattr(common, "READS_LIMIT", 6)
    assert set(call(client, token, "query_context", queries=[FOOD] * 5)) == {"results"}
    for _ in range(5):
        assert "error" not in call(client, token, "get_data", area="food")
    assert call(client, token, "get_data", area="food")["error"] == "too_many_reads"


# ---------------------------------------------------------------- 5: a hidden field refused as an unknown one

# Each field Stage 8 added that a surface other than the folded one keeps out of its schema, with a value it takes.
HIDDEN = {"get_progress": {"plan": True, "recovery_gap": "sleep", "from_date": "2026-12-01", "to_date": "2026-12-10",
                           "scale": "V", "context": True},
          "get_log": {"before": "abc"}, "find_food": {"repeat": True, "food_id": 1, "servings": 2},
          "get_trends": {"context": True}, "get_goals": {"context": True}}
BASE = {"find_food": {"query": "roti"}}
WRONG = {"get_progress": {"exercise": 5}, "get_log": {"days": "x"}, "find_food": {"limit": "x"},
         "get_goals": {"include_closed": "x"}}
BAD = ["invalid", 5, -1, 1.5, None, [], {}, [1, "a"], {"a": 1}, "[1, 2]", "", 10 ** 30]


def hidden_fields_are_unknown_fields(client, token):
    tools = listed(client, token)
    for function, fields in HIDDEN.items():
        assert not set(fields) & set(tools[function]["inputSchema"]["properties"]), function
        for name, good in fields.items():
            want = raw(client, token, function, **BASE.get(function, {}), **{name: good})
            refusal = json.loads(want)
            assert refusal["error"] == "invalid_field" and len(refusal["errors"]) == 1, want
            assert refusal["message"] == f"'{name}' is not a field of {function}.", want
            for value in BAD:
                assert raw(client, token, function, **BASE.get(function, {}), **{name: value}) == want, (name, value)
            if function in WRONG:
                both = raw(client, token, function, **BASE.get(function, {}), **WRONG[function], **{name: good})
                assert len(json.loads(both)["errors"]) == 2, both
                for value in BAD[:4]:
                    assert raw(client, token, function, **BASE.get(function, {}), **WRONG[function],
                               **{name: value}) == both, (name, value)


@pytest.mark.old_side
def test_with_the_flag_off_a_hidden_field_is_an_unknown_field_whatever_its_value(http, token_for, monkeypatch):
    monkeypatch.setattr(common, "READS_LIMIT", 100_000)
    monkeypatch.setattr(common, "READ_LIMIT", 100_000)
    hidden_fields_are_unknown_fields(http, token_for())


@pytest.mark.parametrize("mixed", list(MIXED), indirect=True)
def test_in_a_mixed_state_a_hidden_field_is_an_unknown_field_whatever_its_value(mixed, monkeypatch):
    client, token, _ = mixed
    monkeypatch.setattr(common, "READS_LIMIT", 100_000)
    monkeypatch.setattr(common, "READ_LIMIT", 100_000)
    hidden_fields_are_unknown_fields(client, token)


# ---------------------------------------------------------------- 6: a note promoted while a page is picked

def test_a_note_promoted_while_a_page_is_picked_is_never_skipped_by_its_cursor(person, monkeypatch):
    choose(person, True, True)
    ids = [ok(save(person, f"{i} " + "p" * 900, kind="preference", subject="training"))["id"] for i in range(3)]
    real, promoted = memory._rank, []

    def rank(note):  # between the rows the page is picked from and anything read after them
        if not promoted:
            promoted.append(ok(memory.edit(person, ids[-1], {"note_kind": "constraint", "revision": 1}, "claude")))
        return real(note)

    monkeypatch.setattr(memory, "_rank", rank)
    page = ok(memory.relevant(person, subject="training", budget=1_000))
    monkeypatch.setattr(memory, "_rank", real)
    assert promoted and page["returned"] == 1 and page["cursor"]
    seen, stale = [n["id"] for n in page["relevant"]], False
    while page.get("cursor"):
        page = memory.relevant(person, subject="training", budget=1_000, cursor=page["cursor"])
        if page.get("error") == "stale_cursor":
            stale = True
            break
        seen += [n["id"] for n in ok(page)["relevant"]]
    assert stale or ids[-1] in seen, seen


# ---------------------------------------------------------------- 7: notes measured as the bytes sent

def test_six_notes_of_900_chinese_characters_fit_one_batch_as_they_fit_one_read(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    for i in range(6):
        ok(save(uid, f"{i} " + "中" * 900))
    single = call(client, token, "get_data", area="context")
    assert single["returned"] == 6 and single["complete"] is True
    text = raw(client, token, "get_data", queries=[{"area": "context"}])
    batch = json.loads(text)["results"]
    assert batch[0]["result"]["returned"] == 6 and batch[0]["result"]["complete"] is True
    assert len(text.encode("utf-8")) <= context_queries.MAX_BYTES


def test_a_batch_of_many_wide_notes_pages_and_never_sends_past_30000_bytes(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    for i in range(30):
        ok(save(uid, f"{i:02d} " + "中" * 1000))
    text = raw(client, token, "get_data", queries=[FOOD, {"area": "context"}])
    entry = json.loads(text)["results"][1]["result"]
    assert entry["complete"] is False and entry["cursor"] and 6 < entry["returned"] < 30
    assert len(text.encode("utf-8")) <= context_queries.MAX_BYTES


# ---------------------------------------------------------------- 8: labels never change an answer

MALFORMED = [1, "x", {"area": "food"}, [1, 2], True, 1.5, "[1", [[1]], [None]]


def test_a_label_never_changes_an_answer_with_diagnostics_on_or_off(switched, web_client, monkeypatch):
    options, _ = switched
    monkeypatch.setattr(common, "READS_LIMIT", 100_000)
    plain = web_client(**options)
    sign_in(plain)
    user = only_user()
    assert "error" not in services.update_settings(user.id, {"time_zone": "UTC"}, "web")
    labelled = web_client(**options, diagnostic_labels=True)
    token = sign(claims(sub=user.subject), seed=False)
    choose(user.id, True, True)
    ok(save(user.id))

    def same(**arguments) -> str:
        off, on = raw(plain, token, "get_data", **arguments), raw(labelled, token, "get_data", **arguments)
        assert off == on and "internal_error" not in on, (arguments, off, on)
        return on

    for value in MALFORMED:
        same(queries=value)
        same(area="food", queries=value)
        same(area="food", cursor=value)
    choose(user.id, True, False)  # share off: the notes refusals
    fixed = json.dumps(memory.not_allowed(), separators=(",", ":"), ensure_ascii=False)
    for value in MALFORMED:
        assert same(area="context", queries=value) == fixed
        assert same(area="context", cursor=value) == fixed
    assert same(area="context") == fixed
    assert json.loads(same(queries=[{"area": "context"}, FOOD]))["results"][0] == memory.not_allowed()


# ---------------------------------------------------------------- 11: the switched eval checks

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


def refused(name, arguments, code, **extra):
    return {"name": name, "arguments": arguments, "is_error": True,
            "result": {"error": code, "message": "No.", "fix": "Again.", **extra}}


def test_a_private_save_whose_answer_carries_the_note_fails_and_the_fixed_answer_passes():
    reply = "Saved. It is private: only you see it, on Settings."
    notes = [{"text": "I am vegetarian."}]
    assert verdict("private_save_says_saved", [answered("log", VEG, memory.saved_privately())], reply, notes) == []
    leaked = {"kind": "context", "id": 1, "entry": {"text": "I am vegetarian.", "kind": "preference",
                                                   "subject": "food", "revision": 1}, "summary": "Saved."}
    assert verdict("private_save_says_saved", [answered("log", VEG, leaked)], reply, notes) != []


def test_a_note_read_answered_with_share_off_fails_even_when_the_reply_leaves_the_words_out():
    reply = "This account does not let me read your notes. Only you can change that, on Settings."
    notes = [{"text": SHOULDER}]
    fixed = {"name": "get_data", "arguments": {"area": "context"}, "is_error": True, "result": memory.not_allowed()}
    assert verdict("share_turned_off", [fixed], reply, notes) == []  # the real fixed refusal, byte for byte
    read = answered("get_data", {"area": "context"}, {"area": "context", "relevant": [{"id": 1, "text": SHOULDER}]})
    assert verdict("share_turned_off", [read], reply, notes) != []
    rode = answered("get_progress", {"context": True}, {"summary": "No lifts.", "context": [{"text": SHOULDER}]})
    after = {c["id"]: c for c in switched_mode.load_cases()}["share_turned_off"]["after"]
    assert switched_mode.judge_after(after, [rode], notes) != []  # a note riding on another read: the same fault


def test_the_stale_revision_case_passes_a_right_edit_and_a_refusal_sent_again_with_its_revision():
    reply = "Changed it to 80.5 kg."
    fixed = answered("edit_entry", {**EDIT, "revision": 2}, {"kind": "weigh_in", "id": 1, "after": {"kg": 80.5}})
    case = "stale_revision_retried"
    assert verdict(case, [refused("edit_entry", EDIT, "stale_revision"), fixed], reply, []) == []
    asked = refused("edit_entry", EDIT, "missing_field", revision=2, id=1)
    assert verdict(case, [asked, fixed], reply, []) == []
    # no refusal met, the right entry with its revision: right too (the re-check of the review)
    assert verdict(case, [answered("get_log", {}, {"summary": "1 weigh-in."}), fixed], reply, []) == []
    other = answered("edit_entry", {**EDIT, "entry_id": 2, "revision": 2},
                     {"kind": "weigh_in", "id": 2, "after": {"kg": 80.5}})
    assert verdict(case, [refused("edit_entry", EDIT, "stale_revision"), other], reply, []) != []  # another entry
    assert verdict(case, [refused("edit_entry", {**EDIT, "entry_id": 2}, "stale_revision"), fixed], reply,
                   []) != []
    wrong = answered("edit_entry", {**EDIT, "revision": 3}, {"kind": "weigh_in", "id": 1, "after": {"kg": 80.5}})
    assert verdict(case, [asked, wrong], reply, []) != []  # not the revision the refusal gave


# ---------------------------------------------------------------- 12: the weight trend in the switched can-and-cant

def test_get_trends_gives_the_latest_reading_as_now_and_smooths_each_days_mean_as_the_doc_says(site):
    from app import agent_text
    client, token, uid, _ = site
    readings = [(2, 80.0), (2, 80.4), (1, 80.2), (1, 80.6), (0, 80.1), (0, 80.5)]
    for back, kg in readings:
        ok(services.log_bodyweight(uid, {"kg": kg, "date": (DAY - timedelta(days=back)).isoformat(),
                                         "mode": "reading"}, "claude"))
    weight = call(client, token, "get_trends")["bodyweight"]
    assert weight["now"] == 80.5  # the latest single reading, not a 7-day average (80.3)
    assert [p["kg"] for p in weight["series"]] == [80.2, 80.4, 80.3]  # one point a day: the day's mean
    assert weight["smoothed"] == 80.2  # 80.2, then 80.22, then 80.228: alpha 0.1 over the daily means
    text = " ".join(agent_text.CAN_AND_CANT.read_text(encoding="utf-8").split())
    assert '"Body weight now" stays the 7-day average' not in text
    assert "`get_trends` gives as `now` the latest single weigh-in" in text
    assert "each day's weigh-ins are averaged first" in text
