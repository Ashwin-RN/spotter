"""Several entries in one call, below the published functions: the count and the write limit, the weigh-ins that wait
in one question, the restore that sets nothing aside, the foods looked up before the lock, and the runner
(app/items.py). Every store switched, on SQLite files of the test's own. Synthetic data only; no network: a USDA food
is a stand-in, and the calls go through the services, never through the published functions."""

import dataclasses
import json
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import calllog, db, import_store, items, log_shape, mcp_server, services
from app.models import Base, CallLog, UsdaFood
from app.fitness_store import ActivityCardio, FoodLog
from app.measure_store import Event
from app.services import common, entries, usda, weight
from app.services.context_queries import MAX_QUERIES
from app.weight_store import Weight, pending, receipt_key, receipts, writer
from tests.test_rebirth_memory import DAY, NOW, ok, person, switched  # noqa: F401 - fixtures

KEY = "call-of-items-01"
WINDOW = common.WRITE_WINDOW_MINUTES * 60


def day(back: int = 0) -> str:
    return (DAY - timedelta(days=back)).isoformat()


# ---------------------------------------------------------------- the count (T10)

def rows_of(uid, n, function="set_goal", tried=None, code=None, caller="claude"):
    """n finished rows of the call log, as calls before this process left them."""
    with db.session_scope() as s:
        s.add_all(CallLog(user_id=uid, function=function, started_at=db.utcnow(), ms=1, ok=code is None,
                          error_code=code, result_bytes=1, caller=caller, tried=tried) for _ in range(n))


def on_the_rows(uid) -> int:
    """What the write limit counts from the rows now."""
    with db.new_session() as s:
        return common.write_count(s, uid)[0]


def limited(uid, room=0):
    with db.new_session() as s:
        return common.check_write_limit(s, uid, room)


def test_one_table_says_what_a_call_counts_as(switched):
    assert common.COUNTED["get_data"]["queries"] == common.COUNTED["query_context"]["queries"] == MAX_QUERIES
    assert {f: common.COUNTED[f] for f in ("log", "edit_entry", "restore_entry")} == dict.fromkeys(
        ("log", "edit_entry", "restore_entry"), {"items": 20})
    seven = [{"kind": "food"}] * 7
    for function in ("log", "edit_entry", "restore_entry"):
        assert common.counted(function, {"items": seven}) == 7
        assert common.counted(function, {"items": json.dumps(seven)}) == 7  # sent as JSON text
        assert common.counted(function, {"items": seven * 10}) == 20  # as many as could run
        for nothing in ([], None, "", "seven", "[", "7", 7, {}, {"a": 1}):
            assert common.counted(function, {"items": nothing}) == 1, nothing
        assert common.counted(function, {"kind": "food"}) == common.counted(function, None) == 1
    assert common.counted("save_food", {"items": seven}) == 1  # a meal's parts: one food saved
    assert common.counted("get_data", {"queries": [{}] * 9}) == 5
    assert common.counted("get_figures", {"show": ["body"] * 12}) == 10
    assert common.counted("delete_entry", {"items": seven}) == 1


def test_off_the_folded_surface_every_call_counts_as_one(person, monkeypatch):
    monkeypatch.setattr(import_store, "folded", lambda: False)
    assert common.counted("log", {"items": [{}] * 7}) == common.counted("query_context", {"queries": [{}] * 4}) == 1
    rows_of(person, 1, "log", "items[7]{kind}")
    assert on_the_rows(person) == 1


def test_the_rows_count_each_item_and_a_limits_refusal_counts_one(person):
    rows_of(person, 2, "log", "items[6]{details,kind}")
    rows_of(person, 1, "edit_entry", "items[3]{entry_id} key")
    rows_of(person, 1, "restore_entry", "items[2]", code="day_taken")  # refused for anything else: in full
    rows_of(person, 1, "save_food", "items[5]{kcal} name")
    rows_of(person, 1, "log", "kind=food_entry")
    assert on_the_rows(person) == 6 + 6 + 3 + 2 + 1 + 1
    rows_of(person, 1, "log", "items[20]", code="too_many_writes")  # let in by memory, refused by the rows
    assert on_the_rows(person) == 20
    rows_of(person, 1, "log", "items[20]", code="too_many_writes", caller=None)  # refused at the door: its short row
    assert on_the_rows(person) == 20
    rows_of(person, 1, "log", "items[99]")  # more than a call may hold: as memory counts it
    assert on_the_rows(person) == 40


def test_the_newest_times_are_given_back(switched, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(common, "admission_clock", lambda: clock[0])
    admission = common.Admission(8, 1)
    assert admission.count("w", 1, 10, 600, 4) is None
    clock[0] += 300
    assert admission.count("w", 1, 10, 600, 6) is None
    admission.give_back("w", 1, 5)
    assert admission.count("w", 1, 10, 600, 6) == (11, 5)  # 4 old and 1 new are left
    clock[0] += 300  # the 4 old have left: it was the newest that went
    assert admission.count("w", 1, 10, 600, 9) is None
    assert admission.count("w", 1, 10, 600, 1) == (11, 5)
    admission.give_back("w", 1, 50)
    admission.give_back("w", 2, 3)  # an account with no window
    admission.give_back("w", 1, 0)
    assert admission.count("w", 1, 10, 600, 10) is None


def test_the_count_of_items_is_on_the_row_when_every_other_name_is_cut(switched):
    everything = {name: 1 for name in calllog.KNOWN_NAMES}
    tried = calllog.tried("log", {"items": [everything] * 20, **everything, "items": [everything] * 20},
                          counted=("items",))
    assert len(tried) <= calllog.TRIED_MAX and tried.startswith("items[20]") and tried.endswith("+more")


def test_only_a_yes_or_a_no_has_room_over_the_limit(person):
    rows_of(person, common.WRITE_LIMIT + common.YES_ROOM)
    assert limited(person)["error"] == "too_many_writes"
    assert limited(person, common.YES_ROOM) is None
    rows_of(person, 1)
    assert limited(person, common.YES_ROOM)["error"] == "too_many_writes"
    yes = {"kind": "bodyweight", "details": {"action": "confirm", "proposal": "x"}, "key": KEY}
    assert common.room_for("log", yes) == common.room_for("log", {**yes, "kind": "weight"}) == common.YES_ROOM == 10
    assert common.room_for("log", {**yes, "details": json.dumps({"action": "cancel", "proposal": "x"})}) == 10
    for function, other in (("log", {**yes, "kind": "food"}), ("log", {"kind": "bodyweight", "details": {"kg": 80}}),
                            ("log", {**yes, "details": {"action": "confirm"}}), ("log", {"items": [yes]}),
                            ("log", {**yes, "details": {**yes["details"], "action": "later"}}),
                            ("edit_entry", yes), ("log", None), ("log", {**yes, "details": 5})):
        assert common.room_for(function, other) == 0, other


def test_a_yes_with_no_key_is_told_to_send_one_and_no_other_refusal_moves(person, monkeypatch):
    before = {"error": "invalid_key", "message": "key must be 8 to 64 letters, digits, - or _.",
              "fix": "Send 8 to 64 letters, digits, - or _, or leave the key out."}
    assert common.invalid_key() == before
    assert common.key_missing() == {**before,
                                    "fix": "Send the same call with a key of 8 to 64 letters, digits, - or _."}
    monkeypatch.setattr(import_store, "folded", lambda: False)
    assert common.key_missing() == before


# ---------------------------------------------------------------- the question of the weigh-ins that wait (T9)

HELD = ("Nothing is written yet. Tell the person the weight and its date, and ask if it is right. After their answer, "
        "send log with kind bodyweight, details.action confirm or cancel, and details.proposal as given.")
CLOSED = "The question about the weigh-ins is closed: read the day with get_log."


def send(uid, function, sent, work, key=KEY, **options):
    """A write as the published functions send it: one transaction under the lock, its answer kept for its key."""
    return weight.atomic(uid, function, key, sent, work, **options)


def weigh(uid, key=None, **details):
    """One weigh-in through log's own path."""
    return send(uid, "log", {"details": details}, lambda: services.log_bodyweight(uid, details, "claude"), key)


def history_of(uid, *kgs):
    """One reading a day before today, the newest last."""
    for back, kg in enumerate(reversed(kgs), start=1):
        ok(services.log_bodyweight(uid, {"kg": kg, "date": day(back), "mode": "reading"}, "web"))


def weights(uid) -> list:
    with db.new_session() as s:
        return [tuple(r) for r in s.execute(select(Weight.date, Weight.kg).where(
            Weight.user_id == uid, Weight.deleted_at.is_(None)).order_by(Weight.date, Weight.id))]


def count(table, uid) -> int:
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(table).where(table.c.user_id == uid))


def receipt(uid, key=KEY):
    with db.new_session() as s:
        return s.execute(select(receipts).where(receipts.c.user_id == uid, receipts.c.key == receipt_key(key))).first()


def two_that_wait(uid, key=KEY):
    """A call whose answer has results and one question for two far-off weigh-ins, put together by hand."""
    def work():
        s = db.transaction.get()
        token, ends = weight.hold_all(s, s.info["locked_account"], "claude", [
            {"item": 1, "date": day(), "new": {"kg": 95, "mode": "reading"}},
            {"item": 3, "date": day(1), "new": {"lb": 210, "mode": "reading"}}])
        return {"results": [{"item": 1, "waiting": True}, {"item": 3, "waiting": True}], "undo": [{"entry_id": 5}],
                "summary": "Two wait.", "proposal": token, "expires_at": ends.isoformat(), "note": HELD}
    return send(uid, "log", {"items": "two"}, work, key)


def answer_to(uid, first, action="confirm", key="answer-to-items-1"):
    details = {"action": action, "proposal": first["proposal"]}
    return weigh(uid, key, **details)


def closed(first) -> dict:
    return {**{k: v for k, v in first.items() if k not in ("proposal", "expires_at")}, "note": CLOSED}


def no_token_is_left(uid, *tokens):
    with db.new_session() as s:
        kept = s.execute(select(receipts.c.proposal, receipts.c.answer).where(receipts.c.user_id == uid)).all()
    assert all(row.proposal is None for row in kept), kept
    assert not any(token in (row.answer or "") for row in kept for token in tokens)


def test_the_words_of_a_held_weigh_in_name_the_person_and_the_call(person, monkeypatch):
    history_of(person, 80, 80)
    held = weigh(person, kg=95, mode="reading")
    assert held["error"] == "ask_first" and held["fix"] == HELD and held["proposal"]
    entry = ok(weigh(person, kg=80, mode="reading"))["id"]
    changed = send(person, "edit_entry", {}, lambda: services.edit_entry(
        person, "bodyweight", entry, {"kg": 95, "revision": 1}, "claude"), None)
    assert changed["error"] == "ask_first" and changed["fix"] == HELD
    before = "Confirm the exact proposed change or cancel it."
    assert services.log_bodyweight(person, {"kg": 95, "mode": "reading"}, "web")["fix"] == before  # its form asks
    monkeypatch.setattr(import_store, "folded", lambda: False)
    assert weigh(person, kg=95, mode="reading")["fix"] == before


def test_the_first_answer_keeps_its_question_until_it_ends(person):
    history_of(person, 80, 80)
    first = two_that_wait(person)
    kept = receipt(person)
    assert kept.proposal == first["proposal"] and kept.held_until is not None and kept.answer is not None
    assert two_that_wait(person) == first and count(pending, person) == 1


@pytest.mark.parametrize("end", ["yes", "no", "5 minutes", "5 minutes and another write", "the sweep"])
def test_a_closed_question_leaves_the_rest_of_the_first_answer(person, switched, end, monkeypatch):
    _, clock = switched
    monkeypatch.setattr(calllog, "_swept_keys", None)  # due, whatever another test's sweep left in this process
    monkeypatch.setattr(calllog, "_retry_keys", None)
    history_of(person, 80, 80)
    first, single = two_that_wait(person), weigh(person, "a-single-weigh-in", kg=96, mode="reading")
    assert single["error"] == "ask_first"
    if end == "yes":
        ok(answer_to(person, first))
    elif end == "no":
        assert answer_to(person, first, "cancel")["cancelled"]
    else:
        clock[0] = NOW + timedelta(minutes=5)
        if end == "5 minutes and another write":
            ok(services.log_measurement(person, {"kind": "waist", "value": 84}, "web"))
            send(person, "log", {"other": 1}, lambda: {"done": True}, "another-write-1")
        elif end == "the sweep":
            calllog.sweep()
            assert count(pending, person) == 0
    if end != "5 minutes":  # nothing has written since: the first look itself closes it
        assert receipt(person).proposal is None and first["proposal"] not in receipt(person).answer
        if end not in ("yes", "no"):  # the single question ended too
            no_token_is_left(person, first["proposal"], single["proposal"])
    assert two_that_wait(person) == closed(first)
    if end not in ("yes", "no"):
        assert weigh(person, "a-single-weigh-in", kg=96, mode="reading")["error"] == "proposal_expired"


def test_a_change_of_what_the_account_allows_gives_no_kept_answer_back(person):
    history_of(person, 80, 80)
    two_that_wait(person)
    two_that_wait(person, "the-second-key-1")
    ok(services.update_settings(person, {"time_zone": "Asia/Kolkata"}, "web"))  # the authority both were kept under
    assert two_that_wait(person)["error"] == "already_done"  # what it wrote is written: never "review it again"
    with db.session_scope() as s:
        weight.invalidate(s, person)
    assert receipt(person, "the-second-key-1").answer is None
    assert two_that_wait(person, "the-second-key-1")["error"] == "already_done"
    no_token_is_left(person)


def test_one_yes_writes_every_weigh_in_and_one_no_writes_none(person):
    history_of(person, 80, 80)
    before = weights(person)
    first = two_that_wait(person)
    assert answer_to(person, first, "cancel", "the-no-to-both")["cancelled"] and weights(person) == before
    again = two_that_wait(person, "the-second-key-1")
    done = ok(answer_to(person, again))
    assert sorted(kg for _, kg in weights(person)) == [80, 80, 95, pytest.approx(95.25, abs=0.01)]
    assert [(r["item"], r["kind"], r["revision"]) for r in done["results"]] == [(1, "bodyweight", 1),
                                                                               (3, "bodyweight", 1)]
    assert "proposal" not in done and "undo" not in done and answer_to(person, again) == done


def test_a_yes_that_no_longer_fits_writes_none_and_is_spent(person, monkeypatch):
    history_of(person, 80, 80)
    first = two_that_wait(person)
    ok(services.log_bodyweight(person, {"kg": 80.5, "mode": "reading"}, "web"))  # another weigh-in in between
    before = weights(person)
    assert answer_to(person, first)["error"] == "proposal_expired" and weights(person) == before
    # The second of the two refused at the yes: the first goes back with it
    again = two_that_wait(person, "the-second-key-1")
    real = weight.record

    def second_refused(s, user, data, by, **more):
        return weight._refused() if "lb" in data else real(s, user, data, by, **more)
    monkeypatch.setattr(weight, "record", second_refused)
    assert answer_to(person, again, key="the-yes-to-both")["error"] == "proposal_expired"
    assert weights(person) == before and count(pending, person) == 0
    no_token_is_left(person, first["proposal"], again["proposal"])


def test_an_edited_entry_that_changed_since_ends_the_question(person):
    history_of(person, 80, 80)
    with db.new_session() as s:
        entry = s.scalar(select(Weight).where(Weight.user_id == person, Weight.date == DAY - timedelta(days=2)))

    def work():
        s = db.transaction.get()
        token, ends = weight.hold_all(s, s.info["locked_account"], "claude", [
            {"item": 0, "date": day(400), "entry_id": entry.id,  # its readings are of a day the entry is not on
             "changes": {"date": day(400), "kg": 95, "revision": 1}}])
        return {"results": [], "summary": "One waits.", "proposal": token, "expires_at": ends.isoformat()}
    first = send(person, "edit_entry", {}, work)
    ok(services.edit_entry(person, "bodyweight", entry.id, {"notes": "after breakfast"}, "web"))
    assert answer_to(person, first)["error"] == "proposal_expired"


def test_a_yes_has_room_over_the_limit_and_the_eleventh_does_not(person):
    history_of(person, 80, 80)
    rows_of(person, common.WRITE_LIMIT + common.YES_ROOM)
    single = None
    with db.session_scope() as s:
        user = common.lock_user(s, person)
        single = weight.hold(s, user, "claude", {"kg": 95, "mode": "reading", "date": day()}, weight.baseline(
            s, person, DAY))
    rows_of(person, 1)
    assert answer_to(person, single)["error"] == "too_many_writes"
    with db.session_scope() as s:  # one call fewer in the window
        s.delete(s.scalar(select(CallLog).where(CallLog.user_id == person).limit(1)))
    assert ok(answer_to(person, single))["weigh_in"]["kg"] == 95  # the refusal spent nothing


# ---------------------------------------------------------------- a restore in a list, and an old revision

def waist(uid, value=84, back=0, by="claude"):
    return ok(services.log_measurement(uid, {"kind": "waist", "value": value, "date": day(back)}, by))["id"]


def deleted(uid, kind, entry_id):
    ok(services.delete_entry(uid, kind, entry_id, "web"))
    return entry_id


def test_a_restore_that_is_one_of_several_sets_no_entry_aside(person):
    old = deleted(person, "measurement", waist(person, 84))
    live = waist(person, 85)
    refused = services.restore_entry(person, "measurement", old, "claude", revision=2, take_place=False)
    assert refused["error"] == "day_taken" and refused["entry_id"] == live
    assert [r["id"] for r in ok(services.restore_entry(person, "measurement", old, "claude", revision=2))[
        "replaced"]] == [live]  # alone: as before


def test_an_old_revision_is_answered_with_the_entry_as_it_stands_and_an_undo_is_never_asked_for_again(person):
    entry = waist(person)
    ok(services.edit_entry(person, "measurement", entry, {"value": 85, "revision": 1}, "web"))
    stale = services.edit_entry(person, "measurement", entry, {"value": 86, "revision": 1}, "claude")
    out = entries.as_it_stands(stale, person, "edit_entry", "measurement", entry)
    assert (out["error"], out["kind"], out["id"], out["revision"], out["entry"]["value"]) == (
        "stale_revision", "measurement", entry, 2, 85)
    assert f"{out['message']} {out['fix']}" == ("It changed since. This is how it stands now. If the change still "
                                                "fits, send it again with this revision.")
    out = entries.as_it_stands(stale, person, "restore_entry", "measurement", entry, undo_edit=True)
    assert out["entry"]["value"] == 85 and f"{out['message']} {out['fix']}" == (
        "It changed since, so an undo now would take back that later change. This is how it stands now. Change what "
        "the person names with edit_entry.")
    assert entries.as_it_stands(stale, person, "edit_entry", "measurement", 999) == stale  # nothing to show
    other = {"error": "day_taken", "message": "x", "fix": "y"}
    assert entries.as_it_stands(other, person, "edit_entry", "measurement", entry) is other


# ---------------------------------------------------------------- calls of several items, as the functions will send them

SQUAT = {"movement": "Back Squat", "weight_kg": 100, "reps": 5}
BENCH = {"movement": "Bench Press", "weight_kg": 60, "reps": 5}


def lift(*parts, back=0, **details):
    return {"kind": "lifts", "date": day(back), "parts": list(parts or (SQUAT,)), "details": details}


def scale(kg, back=0, **details):
    return {"kind": "bodyweight", "date": day(back), "details": {"kg": kg, **details}}


def tape(value, kind="waist", back=0, **details):
    return {"kind": "measurement", "date": day(back), "details": {"kind": kind, "value": value, **details}}


def meal(*eaten, back=0):
    return {"kind": "food", "date": day(back), "details": {"entries": list(eaten)}}


def rice(kcal=300, **more):
    return {"description": "Rice", "kcal": kcal, "meal": "lunch", **more}


def usda_food(fdc_id, grams=100):
    return {"usda_fdc_id": fdc_id, "grams": grams, "meal": "lunch"}


def run_of(minutes=30, back=0, **part):
    return {"kind": "cardio", "date": day(back), "parts": [{"movement": "Outdoor Run", "minutes": minutes, **part}]}


def change(kind, entry_id, revision=1, **fields):
    return {"kind": kind, "entry_id": entry_id, "revision": revision, **fields}


def step_of(uid, function, foods):
    """One item, run as the single call runs it: what the published functions will hand the runner."""
    def log(item):
        routed = items._routed(item)
        if routed.refusal is not None:
            return routed.refusal
        if routed.kind == "food":
            out = services.log_food(uid, items._food(routed), "claude", foods=foods)
            return log_shape.said_as_sent(out, routed.kind, routed.converted)
        arguments = dict(routed.arguments)
        own, kept = arguments.pop("own", None), {"said": []}
        if own is not None:
            kept = mcp_server.keep_own(uid, routed.kind, arguments, own)
            if "error" in kept:
                return kept
        return {**mcp_server._log_step(dataclasses.replace(routed, arguments=arguments), uid), "said": kept["said"]}

    def edited(item):
        fields = {k: v for k, v in item.items() if k not in ("kind", "entry_id")}
        return services.edit_entry(uid, item["kind"], item["entry_id"], fields, "claude")

    def restored(item):
        fields = {k: v for k, v in item.items() if k not in ("kind", "entry_id")}
        return services.restore_entry(uid, item["kind"], item["entry_id"], "claude", take_place=False, **fields)
    return {"log": log, "edit_entry": edited, "restore_entry": restored}[function]


def several(uid, function, sent, key=None):
    """A call with items: its shape, its look-ups, then the runner under the lock."""
    refused = items.shape(function, sent)
    if refused is not None:
        return refused
    held = common.listed(sent)

    def work(foods):
        s = db.transaction.get()
        return items.run(s, s.info["locked_account"], function, held, step_of(uid, function, foods), foods)
    return items.write(uid, function, key, {"items": sent}, held, work)


def log(uid, *sent, key=None):
    return several(uid, "log", list(sent), key)


def everything() -> dict:
    """Every row of every table."""
    with db.new_session() as s:
        return {name: sorted(map(repr, s.execute(select(table)).all())) for name, table in Base.metadata.tables.items()
                if name != "call_log"}


def refused_items(out) -> list:
    return [e["item"] for e in out["errors"]]


def test_every_kind_in_one_call(person):
    history_of(person, 80, 80)
    out = ok(log(person, lift(SQUAT, SQUAT, BENCH), scale(80.4), tape(84), tape(500, "water_ml", mode="increment"),
                 meal(rice(), rice(310, estimated=True, portion="a bowl")), run_of(distance_km=5), key=KEY))
    assert [(r["item"], r["kind"], r["revision"]) for r in out["results"]] == [
        (0, "lift_session", 1), (1, "bodyweight", 1), (2, "measurement", 1), (3, "measurement", 1),
        (4, "food_entry", 1), (5, "cardio_entry", 1)]
    said = [r["summary"] for r in out["results"]]
    assert said[0].startswith("Back Squat 2 ") and said[0].endswith("Bench Press 1 \u00d7 5 at 60 kg on Thu 17 Dec.")
    assert said[1:5] == ["80.4 kg on Thu 17 Dec.", "Waist 84 cm on Thu 17 Dec.",
                         "Water 500 ml added on Thu 17 Dec.",
                         "2 foods, 610 kcal, 310 kcal of it estimated, on Thu 17 Dec."]
    assert said[5].startswith("Outdoor Run on Thu 17 Dec for 30:00, 5 km") and len(out["results"][4]["ids"]) == 2
    assert out["summary"].startswith("7 entries written for Thu 17 Dec. ")
    assert out["summary"].count("Day total 610 kcal") == out["summary"].count("Water on Thu 17 Dec: 500 ml") == 1
    assert set(out) == {"results", "summary"}
    assert log(person, lift(SQUAT, SQUAT, BENCH), scale(80.4), tape(84), tape(500, "water_ml", mode="increment"),
               meal(rice(), rice(310, estimated=True, portion="a bowl")), run_of(distance_km=5), key=KEY) == out


# ---------------------------------------------------------------- all or none (T4)

def three(uid, function):
    """(three items that pass, one that is refused) for the function."""
    if function == "log":
        return [lift({**SQUAT, "movement": "Zorb Press"}, own=["Zorb Press"]), tape(84), meal(rice())], tape(9999)
    ids = [("measurement", waist(uid)), ("food_entry", ok(services.log_food(uid, {"entries": [rice()]}, "claude"))["ids"][0]),
           ("bodyweight", ok(services.log_bodyweight(uid, {"kg": 80}, "claude"))["id"])]
    if function == "edit_entry":
        fields = ({"value": 85}, {"kcal": 250}, {"notes": "after breakfast"})
        return [change(k, i, **f) for (k, i), f in zip(ids, fields)], change("measurement", 999, value=80)
    revisions = [1, 1, 1]
    for n, (kind, entry_id) in enumerate(ids):
        revisions[n] = 2
        deleted(uid, kind, entry_id)
    return [change(k, i, r) for (k, i), r in zip(ids, revisions)], change("measurement", 999)


@pytest.mark.parametrize("function", ["log", "edit_entry", "restore_entry"])
@pytest.mark.parametrize("place", [0, 1, 2, 3])
def test_a_refused_item_at_any_place_leaves_nothing_and_frees_the_key(person, function, place):
    good, bad = three(person, function)
    before = everything()
    out = several(person, function, [*good[:place], bad, *good[place:]], KEY)
    assert refused_items(out) == [place] and out["errors"][0]["message"].startswith(f"items[{place}]: ")
    assert out["message"] == out["errors"][0]["message"] and out["fix"].endswith(items.AGAIN)
    assert everything() == before
    done = ok(several(person, function, good, KEY))
    assert [r["item"] for r in done["results"]] == [0, 1, 2] and several(person, function, good, KEY) == done


def test_every_refused_item_is_named_once_and_the_right_ones_are_not(person):
    sent = [tape(84), tape(9999), scale(80), {"kind": "bodyweight", "details": {"kg": "a lot"}}, {"kind": "yoga"}, meal()]
    before = everything()
    out = log(person, *sent)
    assert refused_items(out) == [1, 3, 4, 5] and everything() == before
    assert [out["message"].count(f"items[{i}]: ") for i in range(6)] == [0, 1, 0, 1, 1, 1]


def test_a_lift_item_that_needs_the_name_an_earlier_one_makes(person):
    zorb = {**SQUAT, "movement": "Zorb Press"}
    out = ok(log(person, lift(zorb), lift(zorb, own="Zorb Press")))  # refused at its turn, tried again after the other
    assert all("Zorb Press" in r["summary"] for r in out["results"]) and "own" in out["results"][1]["summary"]
    before = everything()
    out = log(person, lift({**zorb, "movement": "Quxx Row"}, {**zorb, "reps": -4, "movement": "Quxx Row"}, own="Quxx Row"),
              lift({**zorb, "movement": "Quxx Row"}))
    assert refused_items(out) == [0, 1] and everything() == before


def test_what_is_there_already_is_said_and_the_rest_is_written(person):
    ok(log(person, meal(rice())))
    out = ok(log(person, meal(rice()), tape(84), tape(84)))
    assert [r.get("duplicate") for r in out["results"]] == [True, None, True]
    assert out["results"][1]["id"] == out["results"][2]["id"]  # the same item twice: written once, as two calls would
    assert out["summary"].startswith("1 entry written for Thu 17 Dec. 2 items were there already.")


@pytest.mark.parametrize("function", ["log", "edit_entry", "restore_entry"])
def test_the_shape_of_the_list_is_refused_before_anything_is_read(function, switched):
    fine = tape(84) if function == "log" else change("measurement", 1)
    for wrong in ([], [fine] * 21, "seven", None, {"items": [fine]}, 5, "[]"):
        out = items.shape(function, wrong)
        assert out["error"] == "invalid_field" and "1 to 20" in out["message"], wrong
    twenty = [fine] * 20 if function == "log" else [change("measurement", n) for n in range(1, 21)]
    assert items.shape(function, twenty) is None and items.shape(function, json.dumps(twenty)) is None
    out = items.shape(function, [5, fine, {"kind": "context", "text": "x"}, {**fine, "entry_id": 7, "key": KEY},
                                 {"kind": "Context "}])
    assert refused_items(out) == [0, 2, 3, 4]


def test_the_shape_of_a_logged_item(switched):
    def why(item):
        out = items.shape("log", [tape(84), item])
        return out and out["errors"][0]["message"]
    assert "a yes or a no" in why({"kind": "bodyweight", "details": {"action": "confirm", "proposal": "x"}})
    assert "a yes or a no" in why({"kind": "bodyweight", "details": json.dumps({"proposal": "x"})})
    assert "replaces no other" in why(scale(80, mode="legacy"))
    assert why(scale(80, mode="reading")) is why(scale(80)) is why({"kind": "nothing"}) is None  # its step's to say
    thirty = [usda_food(n) for n in range(1, 31)]
    assert items.shape("log", [meal(*thirty[:20]), meal(*thirty[10:])]) is None
    out = items.shape("log", [meal(*thirty), meal(usda_food(31)), 5])
    assert "31 different USDA foods" in out["message"] and "items[2]" in out["message"] and len(out["errors"]) == 2


def test_the_shape_of_a_change(switched):
    for revision in (None, "1", 1.0, True):
        out = items.shape("edit_entry", [change("measurement", 1, revision, value=84)])
        assert out["error"] == "missing_field" and refused_items(out) == [0], revision
    out = items.shape("edit_entry", [change("food", 7, kcal=1), change("measurement", 7, value=1),
                                     change("food_entry", "7", kcal=2)])
    assert refused_items(out) == [2] and "items[0] names the same entry" in out["message"]
    for kind in ("goal", "target", "saved_food", "routine", "program", "yoga", None, 5, ["food"]):
        assert items.shape("restore_entry", [change(kind, 1)])["error"] == "unknown_kind", kind


def test_twenty_refused_items_and_sixty_sets_twice(person):
    before = everything()
    assert refused_items(log(person, *[tape(9000 + n) for n in range(20)])) == list(range(20))
    out = log(person, lift(*[SQUAT] * 60), lift(*[BENCH] * 60))
    assert refused_items(out) == [1] and "new_session" in out["fix"] and "60 sets" in out["message"]
    assert everything() == before


# ---------------------------------------------------------------- the same rows as calls one by one (T5)

GONE = ("id", "user_id", "session_id", "entry_id", "created_at", "updated_at", "at", "request_id", "last_id")


def rows_left(uid) -> dict:
    """What a person holds, less ids and times."""
    out = {}
    with db.new_session() as s:
        for name, table in Base.metadata.tables.items():
            if "user_id" in table.c and name not in ("call_log", "fitness_receipt"):
                kept = [c for c in table.c if c.name not in GONE]
                out[name] = sorted(map(repr, s.execute(select(*kept).where(table.c.user_id == uid)).all()))
    return out


def test_items_leave_the_rows_the_same_calls_one_by_one_leave(person, make_user):
    other = make_user(time_zone="UTC").id
    sent = [scale(80), meal(rice(), rice(200)), lift(SQUAT, back=1), run_of(), lift(BENCH, back=1), tape(84),
            tape(300, "water_ml", mode="increment"), tape(200, "water_ml", mode="increment"), meal(rice(150), back=2)]
    ok(log(person, *sent))
    for item in sent:
        ok(log(other, item))
    assert rows_left(person) == rows_left(other)


# ---------------------------------------------------------------- judged by the final state (T14)

def test_two_values_for_one_place_are_refused_and_both_items_named(person):
    before = everything()
    out = log(person, tape(84), lift(), tape(85))
    assert refused_items(out) == [0] and "items[2]" in out["message"] and out["error"] == "day_taken"
    assert everything() == before
    # An entry the call did not write is replaced, as a single log replaces it, and is named
    held = waist(person, 83)
    out = ok(log(person, tape(84), lift()))
    assert out["results"][0]["summary"] == f"Waist 84 cm on Thu 17 Dec. It took the place of 83 cm, id {held}."


def test_two_deleted_waists_of_one_day_are_not_both_restored(person):
    first = deleted(person, "measurement", waist(person, 84))
    second = deleted(person, "measurement", waist(person, 85))
    before = everything()
    out = several(person, "restore_entry", [change("measurement", first, 2), change("measurement", second, 2)])
    assert refused_items(out) == [1] and "items[0]" in out["message"] and out["errors"][0]["fix"] == items.ONE_PLACE
    assert everything() == before
    ok(several(person, "restore_entry", [change("measurement", second, 2)]))
    out = several(person, "restore_entry", [change("measurement", first, 2)])  # the day is held by one not named
    assert out["error"] == "day_taken" and str(second) in out["message"]


@pytest.mark.parametrize("turned", [False, True])
def test_an_entry_moves_to_the_day_another_item_leaves_whichever_is_sent_first(person, turned):
    monday, tuesday = waist(person, 84, 3), waist(person, 85, 2)
    sent = [change("measurement", monday, date=day(1)), change("measurement", tuesday, date=day(3))]
    out = ok(several(person, "edit_entry", sent[::-1] if turned else sent))
    ran_last = tuesday  # Monday's had to go first, in either order
    assert out["undo"][0]["entry_id"] == ran_last and out["summary"].startswith("2 entries changed over 2 days.")
    back = ok(several(person, "restore_entry", out["undo"]))
    assert back["summary"].startswith("2 edits undone")
    with db.new_session() as s:
        assert {e.id: e.date for e in s.scalars(select(Event))} == {monday: DAY - timedelta(days=3),
                                                                    tuesday: DAY - timedelta(days=2)}


def test_two_entries_that_trade_days_are_refused_and_both_named(person):
    a, b = waist(person, 84, 3), waist(person, 85, 2)
    before = everything()
    out = several(person, "edit_entry", [change("measurement", a, date=day(2)), change("measurement", b, date=day(3))])
    assert refused_items(out) == [0, 1] and everything() == before
    assert "of items[1]" in out["errors"][0]["message"] and "of items[0]" in out["errors"][1]["message"]


def test_two_lifts_items_of_one_day_are_one_session_said_once(person):
    ok(services.log_lifts(person, {"date": day(7), "sets": [{"exercise": "Back Squat", "weight_kg": 90, "reps": 5}]}, "web"))
    out = ok(log(person, lift(SQUAT, SQUAT), tape(84), lift({**SQUAT, "weight_kg": 105}, BENCH)))
    first, second = out["results"][0], out["results"][2]
    assert first["id"] == second["id"] and first["revision"] == second["revision"] == 2
    assert "Bench" not in first["summary"] and "105" in second["summary"] and "sets" not in second["summary"]
    assert out["summary"].count("now has 4 sets") == 1 and out["summary"].startswith("2 entries written")
    assert out["summary"].count("New best: ") == 2 and "105 kg" in out["summary"]  # the estimate and the weight, once each
    assert out["summary"].count("First workout since Monday") == 1


def test_a_best_that_an_earlier_day_of_the_same_call_beats_is_not_said(person):
    ok(services.log_lifts(person, {"date": day(9), "sets": [{"exercise": "Back Squat", "weight_kg": 90, "reps": 5}]}, "web"))
    out = ok(log(person, lift(SQUAT), lift({**SQUAT, "weight_kg": 120}, back=3)))
    assert "120 kg" in out["summary"] and "100 kg" not in out["summary"]


def test_a_weigh_in_sent_after_a_cardio_session_is_what_its_calories_read(person, make_user):
    other = make_user(time_zone="UTC").id
    for uid in (person, other):
        ok(services.log_bodyweight(uid, {"kg": 80, "date": day(9)}, "web"))
    late = ok(log(person, run_of(), scale(60)))
    ok(log(other, run_of()))
    ok(log(other, scale(60)))
    with db.new_session() as s:
        used = {c.user_id: c.estimate_weight_kg for c in s.scalars(select(ActivityCardio))}
    assert used[person] == 60 and used[other] == 80 and [r["item"] for r in late["results"]] == [0, 1]


# ---------------------------------------------------------------- edits, their undo and an old revision

def test_an_edit_says_what_changed_and_gives_what_puts_it_back(person):
    history_of(person, 80, 80)
    eaten = ok(services.log_food(person, {"entries": [rice()]}, "claude"))["ids"][0]
    tapes, kg = waist(person), ok(services.log_bodyweight(person, {"kg": 80.4, "mode": "reading"}, "web"))["id"]
    before = rows_left(person)
    sent = [change("food_entry", eaten, kcal=250), change("measurement", tapes, value=84), change("weight", kg, kg=80.6)]
    sent[2]["kind"] = "bodyweight"
    out = ok(several(person, "edit_entry", sent))
    assert [r["changed"] for r in out["results"]] == [True, False, True]
    assert "kcal from 300 to 250" in out["results"][0]["summary"] and "nothing changed" in out["results"][1]["summary"]
    assert out["results"][2]["summary"] == "Weigh-in changed: weight from 80.4 kg to 80.6 kg."
    assert [r["revision"] for r in out["results"]] == [2, 1, 2]
    assert out["undo"] == [{"kind": "food_entry", "entry_id": eaten, "revision": 2, "undo_edit": True},
                           {"kind": "bodyweight", "entry_id": kg, "revision": 2, "undo_edit": True}]
    assert "1 item changed nothing." in out["summary"]
    back = ok(several(person, "restore_entry", out["undo"]))
    assert "undo" not in back and back["results"][0]["summary"].startswith("The edit was undone: Rice, 300 kcal")
    after = rows_left(person)
    for table in ("food_log", "weight_reading", "measurement_event"):
        assert [r.replace(", 3,", ", N,").replace(", 1,", ", N,") for r in after[table]] == [
            r.replace(", 3,", ", N,").replace(", 1,", ", N,") for r in before[table]], table
    assert ok(several(person, "restore_entry", [{**u, "revision": 3} for u in out["undo"]]))["results"][0]["duplicate"]


def test_a_stale_item_comes_back_as_it_stands_and_works_with_that_revision(person):
    a, b = waist(person, 84, 1), waist(person, 85, 2)
    ok(services.edit_entry(person, "measurement", b, {"value": 86, "revision": 1}, "web"))
    before = everything()
    sent = [change("measurement", a, value=80), change("measurement", b, value=81), change("measurement", 999, value=1)]
    out = several(person, "edit_entry", sent)
    assert refused_items(out) == [1, 2] and everything() == before
    stale = out["errors"][0]
    assert (stale["error"], stale["revision"], stale["entry"]["value"]) == ("stale_revision", 2, 86)
    assert "If the change still fits" in stale["fix"] and "entry" not in out["errors"][1]
    ok(several(person, "edit_entry", [sent[0], {**sent[1], "revision": stale["revision"]}]))
    out = several(person, "restore_entry", [change("measurement", b, 2, undo_edit=True)])
    assert "an undo now would take back that later change" in out["message"] and "send it again" not in out["message"]


def test_another_accounts_entry_is_not_found_and_shows_nothing(person, make_user):
    theirs = waist(make_user(time_zone="UTC").id)
    for function, sent in (("edit_entry", change("measurement", theirs, 7, value=80)),
                           ("restore_entry", change("measurement", theirs, 7, undo_edit=True))):
        out, unknown = (several(person, function, [{**sent, "entry_id": i}]) for i in (theirs, 999))
        assert out == unknown and out["error"] == "not_found" and "entry" not in out["errors"][0]


def test_the_entries_a_refusal_shows_are_limited(person, monkeypatch):
    ids = [waist(person, 80, n) for n in range(4)]
    one = items._bytes(ok(services.get_entry(person, "measurement", ids[0]))["entry"])
    monkeypatch.setattr(items, "ENTRIES_BYTES", int(2.5 * one))
    out = several(person, "edit_entry", [change("measurement", i, 7, value=1) for i in ids])
    shown = ["entry" in e for e in out["errors"]]
    assert shown[0] and not shown[-1] and out["errors"][-1]["fix"] == "Read it again before making a change."


# ---------------------------------------------------------------- weigh-ins that wait, through the runner (T9)

def test_a_far_off_weigh_in_waits_and_the_rest_is_written(person):
    history_of(person, 80, 80)
    entry = ok(services.log_bodyweight(person, {"kg": 80.2, "mode": "reading"}, "web"))["id"]
    before = weights(person)
    out = ok(log(person, scale(95), run_of(), scale(210 / 2.5, 1), tape(84), key=KEY))
    assert [r.get("waiting") for r in out["results"]] == [True, None, True, None]
    assert out["note"] == weight.HELD_BESIDE and out["proposal"] and out["expires_at"] and count(pending, person) == 1
    assert out["summary"].startswith("2 entries written for Thu 17 Dec. 2 weigh-ins wait for the person's answer.")
    assert out["results"][0]["summary"].startswith("95 kg on Thu 17 Dec: more than 3%")
    assert weights(person) == before
    with db.new_session() as s:
        assert s.scalar(select(ActivityCardio)).estimate_weight_kg == 80.07  # the 7-day mean, without the ones that wait
    yes = ok(answer_to(person, out))
    assert [r["item"] for r in yes["results"]] == [0, 2] and yes["summary"].startswith("2 entries written")
    assert len(weights(person)) == len(before) + 2
    assert log(person, scale(95), run_of(), scale(210 / 2.5, 1), tape(84), key=KEY) == closed(out)
    # An edit that waits: the entry as it was until the yes, and the yes gives what undoes it
    out = ok(several(person, "edit_entry", [change("bodyweight", entry, kg=120)], KEY + "-2"))
    assert out["results"][0]["id"] == entry and "undo" not in out
    assert out["summary"].startswith("Nothing is written yet. 1 weigh-in waits")
    yes = ok(answer_to(person, out, key="answer-to-items-2"))
    assert yes["results"][0]["changed"] and yes["undo"][0]["entry_id"] == entry


def test_a_call_of_nothing_but_weigh_ins_that_wait_cancelled(person):
    history_of(person, 80, 80)
    before = weights(person)
    sent = [scale(95), scale(96, 1), scale(60, 2)]
    out = ok(log(person, *sent, key=KEY))
    assert len(out["results"]) == 3 and "entries written" not in out["summary"]
    assert answer_to(person, out, "cancel")["cancelled"] and weights(person) == before
    assert log(person, *sent, key=KEY) == closed(out)
    no_token_is_left(person, out["proposal"])


def test_a_refused_item_asks_nothing(person):
    history_of(person, 80, 80)
    before = everything()
    assert refused_items(log(person, scale(95), tape(9999), key=KEY)) == [1] and everything() == before


def test_a_weigh_in_in_a_list_takes_no_others_place(person):
    ok(services.log_bodyweight(person, {"kg": 80}, "web"))
    ok(log(person, scale(80.5), scale(80.6)))
    assert [kg for _, kg in weights(person)] == [80, 80.5, 80.6]


# ---------------------------------------------------------------- the write limit, through a call (T10)

class Door:
    """The published functions' own counts around a call, as they will be: the window in memory, then the call's row."""

    def __init__(self, uid, monkeypatch, start=0):
        self.uid = uid
        self.restart(monkeypatch)
        if start:
            assert self.admission.count("w", uid, common.WRITE_LIMIT, WINDOW, start) is None

    def restart(self, monkeypatch):
        self.admission = common.Admission(8, 1)

    @property
    def window(self) -> int:
        return len(self.admission._times.get(("w", self.uid), ()))

    def call(self, function, sent, work):
        over = self.admission.count("w", self.uid, common.WRITE_LIMIT + common.room_for(function, sent), WINDOW,
                                    common.counted(function, sent))
        if over is not None:
            rows_of(self.uid, 1, function, code="too_many_writes", caller=None)
            return common.too_many_writes(*over)
        row = calllog.start(function, db.utcnow(), self.uid, "claude", calllog.tried(function, sent, counted=("items",)))
        held = common.ADMISSION.set(self.admission)
        try:
            out = work()
        finally:
            common.ADMISSION.reset(held)
        calllog.finish(row, 1, "error" not in out, out.get("error"), 1)
        return out

    def waters(self, n):
        sent = [tape(100 + k, "water_ml", mode="increment") for k in range(n)]
        return self.call("log", {"items": sent}, lambda: log(self.uid, *sent))


def test_a_new_process_counts_a_refused_call_as_one_in_memory_and_on_the_rows(person, monkeypatch):
    rows_of(person, 115)
    door = Door(person, monkeypatch, 115)  # memory as the rows have it, but for what the rows alone refuse
    door.admission._times.clear()  # a new process
    assert door.waters(6)["message"].startswith("121 write calls") and on_the_rows(person) == 116 and door.window == 1
    assert door.waters(5)["message"].startswith("121 write calls") and on_the_rows(person) == 117 and door.window == 2
    ok(door.waters(3))
    assert on_the_rows(person) == 120 and door.window == 5
    door.restart(monkeypatch)
    assert on_the_rows(person) == 120 and door.waters(1)["error"] == "too_many_writes"


def test_a_refused_six_leaves_room_for_four(person, monkeypatch):
    rows_of(person, 115)
    door = Door(person, monkeypatch)
    assert door.waters(6)["error"] == "too_many_writes"
    ok(door.waters(4))
    assert on_the_rows(person) == 120


def test_with_no_restart_a_call_refused_at_the_door_counts_nothing(person, monkeypatch):
    rows_of(person, 115)
    door = Door(person, monkeypatch, 115)
    assert door.waters(6)["message"].startswith("121 write calls") and door.window == on_the_rows(person) == 115
    ok(door.waters(5))
    assert door.window == on_the_rows(person) == 120


def test_a_limit_before_a_look_up_is_given_back_too(person, monkeypatch, foods_of_usda):
    rows_of(person, 119)
    door = Door(person, monkeypatch)
    sent = [meal(usda_food(1)), meal(usda_food(2))]
    assert door.call("log", {"items": sent}, lambda: log(person, *sent))["error"] == "too_many_writes"
    assert door.window == 1 and foods_of_usda.asked == []


def test_a_call_of_twenty_asks_the_limit_once_under_the_lock(person, monkeypatch):
    asked, real = [], common.write_count
    monkeypatch.setattr(common, "write_count", lambda s, uid: asked.append(uid) or real(s, uid))
    ok(log(person, *[tape(100 + k, "water_ml", mode="increment") for k in range(20)]))
    assert asked == [person]
    ok(services.log_measurement(person, {"kind": "waist", "value": 84}, "claude"))
    assert len(asked) == 2  # the next call asks for itself


def test_a_refusal_for_anything_else_counts_in_full(person, monkeypatch):
    door = Door(person, monkeypatch)
    sent = [tape(9999), tape(84), tape(100, "water_ml")]
    assert door.call("log", {"items": sent}, lambda: log(person, *sent))["error"] == "invalid_field"
    assert door.window == on_the_rows(person) == 3


def test_a_question_asked_near_the_limit_can_be_answered(person, monkeypatch):
    history_of(person, 80, 80)
    rows_of(person, 118)
    door = Door(person, monkeypatch, 118)
    sent = [scale(95), scale(96, 1)]
    out = ok(door.call("log", {"items": sent}, lambda: log(person, *sent, key=KEY)))
    assert door.window == on_the_rows(person) == 120 and door.waters(1)["error"] == "too_many_writes"
    yes = {"kind": "bodyweight", "details": {"action": "confirm", "proposal": out["proposal"]}}
    assert len(ok(door.call("log", yes, lambda: answer_to(person, out)))["results"]) == 2
    assert door.window == on_the_rows(person) == 121 and len(weights(person)) == 4


# ---------------------------------------------------------------- USDA before the lock (T13)

class Usda:
    """Stands in for usda.food: every food it is asked for, once each time, never under a lock."""

    def __init__(self):
        self.asked, self.missing, self.kept = [], set(), True

    def __call__(self, fdc_id):
        assert db.transaction.get() is None, "fetched under the account's lock"
        self.asked.append(fdc_id)
        if fdc_id in self.missing:
            return None, usda.unavailable()
        found = {"fdc_id": fdc_id, "description": f"Food {fdc_id}", "data_type": "Foundation", "kcal_per_100g": 100.0,
                 **dict.fromkeys(usda.MACRO_COLUMNS)}
        with db.session_scope() as s:
            if self.kept and s.get(UsdaFood, fdc_id) is None:
                s.add(UsdaFood(**found, fetched_at=db.utcnow(), macros_read=True))
        return found, None


@pytest.fixture
def foods_of_usda(monkeypatch):
    stand_in = Usda()
    monkeypatch.setattr(usda, "food", stand_in)
    return stand_in


def test_the_foods_of_a_call_are_looked_up_once_each_and_never_under_the_lock(person, foods_of_usda):
    sent = [meal(usda_food(3), usda_food(1)), tape(84), meal(usda_food(1, 50), back=1)]
    out = ok(log(person, *sent, key=KEY))
    assert foods_of_usda.asked == [3, 1] and out["results"][0]["summary"].startswith("2 foods, 200 kcal")
    assert log(person, *sent, key=KEY) == out and foods_of_usda.asked == [3, 1]  # sent again: nothing is fetched


def test_a_single_log_is_looked_up_before_the_lock_too(person, foods_of_usda):
    one = meal(usda_food(3), usda_food(1))

    def send_one(key=KEY):
        return items.write(person, "log", key, one, [one], step_all(person, one))
    out = ok(send_one())
    assert out["kind"] == "food_entry" and foods_of_usda.asked == [3, 1] and send_one() == out
    assert foods_of_usda.asked == [3, 1]
    foods_of_usda.missing = {9}
    one = meal(usda_food(9))
    alone = services.log_food(person, {"entries": [usda_food(9)], "date": day()}, "claude")
    assert send_one("another-key-01") == log_shape.said_as_sent(alone, "food")  # the words of a single call


def step_all(uid, item):
    return lambda foods: step_of(uid, "log", foods)(item)


def test_a_refused_item_stops_the_look_up(person, foods_of_usda):
    out = log(person, meal(usda_food(1)), meal({"usda_fdc_id": 2}), meal(rice(-5)))
    assert foods_of_usda.asked == [] and refused_items(out) == [1, 2]
    foods_of_usda.missing = {2}
    before = everything()
    out = log(person, meal(usda_food(1)), meal(usda_food(2), usda_food(3)), meal(usda_food(4)))
    assert foods_of_usda.asked == [1, 2] and refused_items(out) == [1] and out["error"] == "usda_unavailable"
    assert everything()["food_log"] == before["food_log"]


@pytest.mark.parametrize("single", [False, True])
def test_a_food_gone_from_the_cache_in_between_is_looked_up_again_once(person, foods_of_usda, monkeypatch, single):
    sent = [meal(usda_food(1))] if single else [tape(84), meal(usda_food(1))]
    foods_of_usda.kept = False  # it never reaches the cache: gone at the first run and at the second
    if single:
        out = ok(items.write(person, "log", KEY, sent[0], sent, step_all(person, sent[0])))
    else:
        out = ok(log(person, *sent, key=KEY))
        assert len(out["results"]) == 2
    assert foods_of_usda.asked == [1, 1] and receipt(person) is not None
    with db.new_session() as s:
        assert [e.kcal for e in s.scalars(select(FoodLog))] == [100]


# ---------------------------------------------------------------- how large an answer can be (T4)

WIDE = "\u00e9" * 64  # two bytes a letter


@pytest.fixture
def long_ids(person):
    """Ids of 10 digits, the longest there are, from here on."""
    with db.session_scope() as s:
        s.execute(writer.update().values(last_id=2_000_000_000))
    return person


def test_the_longest_answers_are_kept_and_come_back(long_ids):
    person = long_ids
    names = [f"{k:02d} {WIDE}"[:64] for k in range(20)]
    parts = [{"movement": n, "weight_kg": 100 + k / 7, "reps": 5} for k, n in enumerate(names)]
    ok(log(person, lift(*parts, own=names, back=30)))
    long = {"description": WIDE * 3, "portion": WIDE, "kcal": 4999, "estimated": True, "notes": WIDE * 10}
    for sent in ([lift(*[{**p, "weight_kg": p["weight_kg"] + n} for p in parts for _ in range(3)], back=n)
                  for n in range(20)],
                 [meal(*[{**long, "kcal": 1000 + 30 * n + k} for k in range(30)], back=n) for n in range(20)],
                 [run_of(30 + n, distance_mi=3, back=n) for n in range(20)]):
        key = f"longest-{sent[0]['kind']}"
        out = ok(log(person, *sent, key=key))
        measure_of(out)
        assert receipt(person, key).answer is not None and log(person, *sent, key=key) == out


def measure_of(out) -> int:
    size = len(weight._json(out).encode())
    assert size <= 29_215 and len(out["results"]) == 20
    for row in [*out["results"], out]:
        assert items._bytes(row["summary"]) - 2 <= items.SUMMARY_BYTES
        assert items._bytes(row.get("note", "")) - 2 <= items.NOTE_BYTES
    return size


def test_the_longest_changes_are_kept_too(long_ids):
    person = long_ids
    ids = [ok(services.log_food(person, {"entries": [{**rice(), "description": WIDE + str(n)}], "date": day(n)},
                                "claude"))["ids"][0] for n in range(20)]
    sent = [change("food_entry", i, description=WIDE * 3 + str(n), portion=WIDE, kcal=1000 + n, protein_g=1.5,
                   carbs_g=2.5, fat_g=3.5, notes=WIDE * 9, meal="dinner", date=day(n + 1)) for n, i in enumerate(ids)]
    out = ok(several(person, "edit_entry", sent, KEY))
    assert measure_of(out) <= 19_744 and len(out["undo"]) == 20 and several(person, "edit_entry", sent, KEY) == out
    assert out["results"][0]["summary"].endswith(" fields.")
    ok(several(person, "restore_entry", out["undo"]))
