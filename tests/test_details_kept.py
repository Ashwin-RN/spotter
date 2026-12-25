"""A detail is kept wherever its set or its entry is (contract figures-phase-2.md, 2a, 2b and the counts of 2c): logged, added
to, edited, undone, deleted, restored, kept waiting for a yes, brought in, merged and erased, on the real functions. Made-up
records with fixed seeds. No network."""
import ast
import json
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select, update

from app import db, details, fitness_store, lifting, services
from app.config import ROOT
from app.models import Base
from app.services import account, common, exercises_own, imports, lifts, log, weight
from tests.live import Climb, EntryVersion, LiftSession, LiftSet, brought_in

BENCH, SQUAT, ROW = "Bench Press", "Back Squat", "Barbell Row"
LEFT, RIGHT = {"side": "left"}, {"side": "right"}


@pytest.fixture
def uid(make_user):
    return make_user(weight_unit="kg", distance_unit="km").id


def ok(out: dict) -> dict:
    assert "error" not in out, out
    return out


def one(kg, reps=5, said=None, lift=BENCH, **more) -> dict:
    return {"exercise": lift, "weight_kg": kg, "reps": reps, **({"details": said} if said else {}), **more}


def logged(uid, *sets, by="web", **more) -> dict:
    return services.log_lifts(uid, {"sets": list(sets), **more}, by)


def edited(uid, entry, changes, kind="lift_session", by="web") -> dict:
    return services.edit_entry(uid, kind, entry, changes, by)


def undone(uid, entry, kind="lift_session") -> dict:
    out = ok(services.restore_entry(uid, kind, entry, "web", undo_edit=True))
    assert out["undone"]
    return out


def stands(entry) -> list[tuple]:
    """The sets of a session as the store has them: (lift, number, kg, reps, details)."""
    with db.new_session() as s:
        return [(x.exercise.name, x.set_number, x.weight_kg, x.reps, details.load(x.details)) for x in s.scalars(
            select(LiftSet).where(LiftSet.session_id == entry).order_by(LiftSet.id))]


def said(entry) -> list[dict]:
    return [row[-1] for row in stands(entry)]


def of_all(entry, model=LiftSession) -> dict:
    with db.new_session() as s:
        return details.load(s.get(model, entry).details)


# ---------------------------------------------------------------- one set, one list of its fields

def _builds(tree) -> set[str]:
    """The functions that build a set: by its class, under whatever name it was imported, or as a row to insert."""
    names = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names
             if a.name == "ActivitySet"} | {"ActivitySet"}
    found = set()
    for f in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)):
        for call in (n for n in ast.walk(f) if isinstance(n, ast.Call)):
            called = getattr(call.func, "id", None) or getattr(call.func, "attr", None)
            fields = {k.arg for k in call.keywords}
            if called in names or called == "dict" and {"session_id", "exercise_id", "set_number"} <= fields:
                found.add(f.name)
        for row in (n for n in ast.walk(f) if isinstance(n, ast.Dict)):
            if {"session_id", "exercise_id", "set_number"} <= {getattr(k, "value", None) for k in row.keys}:
                found.add(f.name)
    return found


def test_every_place_that_builds_a_set_is_known_and_the_one_of_the_services_writes_every_field():
    """A new place is red here: it goes through common.new_set, or its row is common.set_values'. The import's own rows are the
    second place, which takes no details yet."""
    found = {(path.name, name) for path in sorted((Path(ROOT) / "app").rglob("*.py"))
             for name in _builds(ast.parse(path.read_text(encoding="utf-8")))}
    assert ("common.py", "new_set") in found and found <= {("common.py", "new_set"), ("imports.py", "_session_rows")}
    held = {c.name for c in LiftSet.__table__.columns} - {"id", "user_id", "session_id"}
    assert held == {*common.SET_FIELDS, "details"}
    for row in ((1, 2, 60.0, 5, None, None), (1, 2, None, None, 45, 20.0, {"reps_left": 2, "technique": ["paused"]})):
        assert common.set_row(common.new_set(row)) == row


def test_with_nothing_said_the_answer_the_version_and_the_key_are_what_they_were(uid):
    out = ok(logged(uid, one(60), one(62.5)))
    assert "details" not in out["session"] and all(set(x) == {
        "exercise", "set_number", "weight_kg", "reps", "time_s", "distance_m"} for x in out["session"]["sets"])
    with db.new_session() as s:
        row = s.get(LiftSession, out["id"])
        lift = row.sets[0].exercise_id
        assert common.version_of(row)["sets"] == [[lift, 1, 60, 5, None, None], [lift, 2, 62.5, 5, None, None]]
        assert "details" not in common.version_of(row)
        key = row.dedupe_key
    other = ok(logged(uid, one(60, said={"reps_left": 2}), one(62.5, said=LEFT), new_session=True, details={"effort": 7}))
    with db.new_session() as s:
        assert s.get(LiftSession, other["id"]).dedupe_key == key  # what was said is in no key
    assert said(other["id"]) == [{"reps_left": 2}, LEFT] and said(out["id"]) == [{}, {}]


# ---------------------------------------------------------------- the table of 2a, a test a row

def test_log_and_add_sets_later(uid):
    out = ok(logged(uid, one(100, said={"reps_left": 2, "technique": "paused"}), one(100), details={"effort": 7, "minutes": 50}))
    assert out["session"]["sets"][0]["details"] == {"reps_left": 2, "technique": ["paused"]}
    assert "details" not in out["session"]["sets"][1] and out["session"]["details"] == {"effort": 7, "minutes": 50}
    assert out["summary"].startswith(f"{BENCH} 1 × 5 at 100 kg, 2 reps left, paused; 1 × 5 at 100 kg on ")
    assert "The workout: effort 7 of 10, 50 min." in out["summary"]
    more = ok(logged(uid, one(105, said={"reps_left": 0}), details={"effort": 8}))
    assert more["id"] == out["id"] and said(out["id"]) == [{"reps_left": 2, "technique": ["paused"]}, {}, {"reps_left": 0}]
    assert of_all(out["id"]) == {"effort": 8, "minutes": 50}  # an add is an edit: a name sent replaces that one
    undone(uid, out["id"])
    assert said(out["id"]) == [{"reps_left": 2, "technique": ["paused"]}, {}] and of_all(out["id"])["effort"] == 7


def test_edit_another_field(uid):
    out = ok(logged(uid, one(100, said={"reps_left": 2}), details={"effort": 7}))
    after = ok(edited(uid, out["id"], {"notes": "heavy"}))["after"]
    assert after["sets"][0]["details"] == {"reps_left": 2} and after["details"] == {"effort": 7}
    ok(edited(uid, out["id"], {"date": (db.utcnow().date() - timedelta(days=1)).isoformat()}))
    assert said(out["id"]) == [{"reps_left": 2}] and of_all(out["id"]) == {"effort": 7}


def test_edit_the_sets_and_an_undo_gives_every_set_its_details_back(uid):
    had = [one(80, 8, {"warm_up": True}), one(100, 5, {"reps_left": 2}), one(105, 3, {"reps_left": 1, "rest_s": 180}), one(60, 10, lift=ROW)]
    entry = ok(logged(uid, *had, details={"effort": 7}))["id"]
    was = stands(entry)
    # 100 kg is taken out, 105 is put right to 107.5, and the row comes first
    out = ok(edited(uid, entry, {"sets": [one(60, 10, lift=ROW), one(80, 8), one(107.5, 3, set_number=3)]}))
    assert stands(entry) == [(ROW, 1, 60, 10, {}), (BENCH, 1, 80, 8, {"warm_up": True}),
                             (BENCH, 2, 107.5, 3, {"reps_left": 1, "rest_s": 180})]
    assert out["summary"].endswith("The set of 100 kg with 2 reps left was taken out.")
    back = undone(uid, entry)
    assert stands(entry) == was and of_all(entry) == {"effort": 7}
    assert [x.get("details", {}) for x in back["entry"]["sets"]] == [row[-1] for row in was]


def test_an_edit_names_a_detail_and_a_null_clears_one(uid):
    entry = ok(logged(uid, one(100, 5, {"reps_left": 2, "side": "left"}), one(100, 5, {"reps_left": 1})))["id"]
    out = ok(edited(uid, entry, {"sets": [one(100, 5, {"reps_left": 3, "side": None}), one(100)]}))
    assert out["changed"] == ["sets"] and said(entry) == [{"reps_left": 3}, {"reps_left": 1}]
    assert ok(edited(uid, entry, {"sets": [one(100), one(100)]}))["changed"] == []  # nothing said is nothing changed
    wrong = edited(uid, entry, {"sets": [one(100, 5, {"reps_left": 11}), one(100, 5, {"mood": "good"})]})
    assert [e["message"][:6] for e in wrong["errors"]] == ["Set 1:", "Set 2:"] and said(entry) == [{"reps_left": 3}, {"reps_left": 1}]


def test_an_undo_takes_the_first_detail_away_and_a_version_of_four_or_six_items_reads(uid):
    entry = ok(logged(uid, one(100), one(100)))["id"]
    ok(edited(uid, entry, {"set_details": [{"exercise": "bench", "set_number": 2, "reps_left": 2}], "details": {"effort": 9}}))
    assert said(entry) == [{}, {"reps_left": 2}] and of_all(entry) == {"effort": 9}
    undone(uid, entry)
    assert said(entry) == [{}, {}] and of_all(entry) == {}
    ok(edited(uid, entry, {"sets": [one(90, 5, {"reps_left": 4})]}))
    with db.session_scope() as s:
        version = s.scalars(select(EntryVersion).where(EntryVersion.entry_id == entry).order_by(EntryVersion.id.desc())).first()
        before = json.loads(version.before)
        before["sets"] = [before["sets"][0][:4], before["sets"][1]]
        assert [len(x) for x in before["sets"]] == [4, 6]
        s.execute(update(EntryVersion).where(EntryVersion.id == version.id).values(before=json.dumps(before)))
    undone(uid, entry)
    assert stands(entry) == [(BENCH, 1, 100, 5, {}), (BENCH, 2, 100, 5, {})]


def test_delete_and_restore(uid):
    entry = ok(logged(uid, one(100, said={"reps_left": 2}), details={"effort": 7}))["id"]
    out = ok(services.delete_entry(uid, "lift_session", entry, "web"))
    assert "2 reps left" in out["summary"] and out["entry"]["sets"][0]["details"] == {"reps_left": 2}
    back = ok(services.restore_entry(uid, "lift_session", entry, "web"))["entry"]
    assert back["sets"][0]["details"] == {"reps_left": 2} and back["details"] == {"effort": 7}


def answer(uid, out, action="confirm") -> dict:
    sent = {"action": action, "token": out["held"][0]["log_if_yes"]["details"]["proposal"]}
    return weight.atomic(uid, "log", None, sent, lambda: weight.resolve(uid, sent["token"], action, "claude", "lifts"))


def test_sets_that_wait_for_a_yes_keep_theirs_with_what_was_said_of_the_workout(uid):
    ok(logged(uid, one(70), date="2026-01-05"))
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    whole = logged(uid, one(171, said={"reps_left": 1}), by="claude", details={"effort": 9}, occurred_at=now)
    assert whole["error"] == "ask_first"
    entry = ok(answer(uid, whole))["id"]
    assert said(entry) == [{"reps_left": 1}] and of_all(entry) == {"effort": 9}
    with db.new_session() as s:
        assert s.get(LiftSession, entry).original_time == now
    part = logged(uid, one(60, said={"warm_up": True}), one(300, said={"reps_left": 0}), by="claude", details={"minutes": 40})
    assert said(entry) == [{"reps_left": 1}, {"warm_up": True}] and of_all(entry) == {"effort": 9, "minutes": 40}
    ok(answer(uid, part))
    assert said(entry) == [{"reps_left": 1}, {"warm_up": True}, {"reps_left": 0}]


def test_an_edit_that_waits_is_run_again_on_the_yes_and_a_no_leaves_all_as_it_was(uid):
    entry = ok(logged(uid, one(60, said={"warm_up": True}), one(70, said={"reps_left": 2, "side": "left"})))["id"]
    change = {"sets": [one(60), one(171, 5, {"side": None, "rest_s": 60}, set_number=2)], "details": {"effort": 9}}
    answer(uid, edited(uid, entry, change, by="claude"), "cancel")
    assert said(entry) == [{"warm_up": True}, {"reps_left": 2, "side": "left"}] and of_all(entry) == {}
    ok(answer(uid, edited(uid, entry, change, by="claude")))
    assert stands(entry) == [(BENCH, 1, 60, 5, {"warm_up": True}), (BENCH, 2, 171, 5, {"reps_left": 2, "rest_s": 60})]
    assert of_all(entry) == {"effort": 9}


FILE = {"weight_unit": "kg", "distance_unit": "km", "rows": [
    {"kind": "lift_session", "date": "2026-03-02", "sets": [{"exercise": BENCH, "weight": 60, "reps": 5}, {"exercise": BENCH, "weight": 65, "reps": 5}]},
    {"kind": "cardio_entry", "date": "2026-03-03", "exercise": "Outdoor Run", "minutes": 30}]}


def test_an_import_sent_twice_finds_its_entry_and_leaves_the_details_said_since(uid):
    first = brought_in(uid, FILE)
    assert "error" not in first, first
    with db.new_session() as s:
        entry = s.scalar(select(LiftSession.id).where(LiftSession.user_id == uid))
        run = s.scalar(select(fitness_store.ActivityCardio.id).where(fitness_store.ActivityCardio.user_id == uid))
    ok(edited(uid, entry, {"set_details": [{"exercise": BENCH, "set_number": 1, "reps_left": 3}], "details": {"effort": 6}}))
    ok(edited(uid, run, {"details": {"route": "river loop"}}, "cardio_entry"))
    brought_in(uid, FILE)
    with db.new_session() as s:
        assert s.scalars(select(LiftSession.id).where(LiftSession.user_id == uid)).all() == [entry]
    assert said(entry) == [{"reps_left": 3}, {}] and of_all(entry) == {"effort": 6}
    assert of_all(run, fitness_store.ActivityCardio) == {"route": ["river loop"]}


def test_an_import_in_parts_freezes_a_sets_details_with_its_numbers():
    by_name = {BENCH: SimpleNamespace(id=7)}
    rows = [{k: v for k, v in one(60, said=x).items()} for x in (None, {"reps_left": 2})]
    bare = [one(60), one(60)]
    row = {"kind": "lift_session", "date": date(2026, 3, 2), "notes": ""}
    frozen, plain = (imports.unit_values({**row, "keyed": lifts.number_sets(sets, by_name)}) for sets in (rows, bare))
    assert json.loads(json.dumps(frozen))["sets"] == [[7, 1, 60, 5, None, None], [7, 2, 60, 5, None, None, {"reps_left": 2}]]
    assert frozen["dedupe_key"] == plain["dedupe_key"] and [len(x) for x in plain["sets"]] == [6, 6]


def test_two_exercises_made_one(uid):
    mine = ok(exercises_own.create(uid, "Floor thing", "reps", by="web"))["exercise"]
    entry = ok(logged(uid, one(60, said={"reps_left": 1}, lift="Floor thing"), one(80, said={"reps_left": 2})))["id"]
    ok(exercises_own.merge_into(uid, mine["id"], BENCH, "web"))
    assert sorted((x[0], x[2], x[4]["reps_left"]) for x in stands(entry)) == [(BENCH, 60, 1), (BENCH, 80, 2)]


@pytest.mark.parametrize("clean", ["the account goes", "the health data goes", "the old versions go"])
def test_a_clean_up_takes_the_details_with_their_rows(uid, make_user, clean):
    word = "zebra grip"
    other = make_user(weight_unit="kg").id
    for person in (uid, other):
        ok(logged(person, one(60, said={"technique": word}), date="2026-01-05", details={"gear": word}))
        entry = ok(logged(person, one(60, said={"technique": word})))["id"]
        ok(edited(person, entry, {"sets": [one(62.5)]}))  # a version holds the word
        assert logged(person, one(300, said={"setup": word}), by="claude")["error"] == "ask_first"
    places = lambda person: {t.name for t in Base.metadata.sorted_tables if "user_id" in t.c  # noqa: E731
                             for row in rows_of(t, person) if word in str(row)}

    def rows_of(table, person):
        with db.new_session() as s:
            return s.execute(select(table).where(table.c.user_id == person)).all()

    every = {"activity_set", "activity_session", "fitness_revision", "weight_proposal"}
    assert places(uid) == places(other) == every
    if clean == "the old versions go":
        ok(edited(uid, entry_of(uid), {"set_details": [{"exercise": BENCH, "set_number": 1, "technique": None}]}))
        for n in range(common.VERSIONS_KEPT + 1):
            ok(edited(uid, entry_of(uid), {"notes": f"note {n}"}))
        with db.new_session() as s:
            assert not [x for x in s.scalars(select(EntryVersion.before).where(EntryVersion.user_id == uid)) if word in x]
    else:
        ok(services.delete_account(uid) if clean == "the account goes" else account.purge(uid))
        assert places(uid) == set()
    assert places(other) == every


def entry_of(uid) -> int:
    with db.new_session() as s:
        return s.scalar(select(LiftSession.id).where(LiftSession.user_id == uid).order_by(LiftSession.id.desc()).limit(1))


# ---------------------------------------------------------------- set_details, and a repeat

def test_set_details_says_something_of_one_set_and_touches_no_number(uid):
    entry = ok(logged(uid, one(100), one(100), one(80, lift=SQUAT), one(100, said={"rest_s": 120})))["id"]
    with db.new_session() as s:
        ids = s.scalars(select(LiftSet.id).where(LiftSet.session_id == entry).order_by(LiftSet.id)).all()
    out = ok(edited(uid, entry, {"set_details": [{"exercise": "bench", "set_number": 3, "reps_left": 2},
                                                 {"exercise": SQUAT, "set_number": 1, "details": {"warm_up": True}}]}))
    assert out["changed"] == ["set_details"] and said(entry) == [{}, {}, {"warm_up": True}, {"reps_left": 2, "rest_s": 120}]
    assert out["summary"] == ("Lift session changed: Back Squat set 1 set to warm-up; "
                              "Bench Press set 3 from 2 min rest to 2 reps left, 2 min rest.")
    with db.new_session() as s:
        assert s.scalars(select(LiftSet.id).where(LiftSet.session_id == entry).order_by(LiftSet.id)).all() == ids
    ok(edited(uid, entry, {"set_details": [{"exercise": "bench", "set_number": 3, "rest_s": None}]}))
    assert said(entry)[-1] == {"reps_left": 2}
    undone(uid, entry)
    assert said(entry)[-1] == {"reps_left": 2, "rest_s": 120}


@pytest.mark.parametrize("sent, words", [
    ([{"exercise": BENCH, "set_number": 4, "reps_left": 2}], "has no Bench Press set 4"),
    ([{"exercise": SQUAT, "set_number": 1, "reps_left": 2}], "has no Back Squat set 1"),
    ([{"exercise": BENCH, "set_number": True, "reps_left": 2}], "has no Bench Press set True"),
    ([{"exercise": BENCH, "set_number": 1, "reps_left": 2}, {"exercise": BENCH, "set_number": 1, "side": "left"}], "in two rows"),
    ([{"exercise": BENCH, "set_number": 1, "weight_kg": 90}], "'weight_kg' is not a detail"),
    ([{"exercise": BENCH, "set_number": 1, "reps_left": 12}], "not in its range"), ([], "not a list of 1 to 60"), ("2 left", "not a list")])
def test_set_details_that_do_not_read_are_refused_and_nothing_changes(uid, sent, words):
    entry = ok(logged(uid, one(100), one(100)))["id"]
    out = edited(uid, entry, {"set_details": sent})
    assert words in out["message"] and said(entry) == [{}, {}]


def test_sets_and_set_details_together_are_refused(uid):
    entry = ok(logged(uid, one(100)))["id"]
    out = edited(uid, entry, {"set_details": [{"exercise": BENCH, "set_number": 1, "reps_left": 2}], "sets": [one(90)]})
    assert "both sent" in out["message"] and stands(entry) == [(BENCH, 1, 100, 5, {})]


def the_edit(text: str) -> dict:
    """The edit_entry a sentence gives to send, as an assistant reads it."""
    return json.loads(text.split("send edit_entry with ", 1)[1].rstrip(" .").removesuffix("."))


def test_a_numbered_set_sent_again_with_more_said_writes_nothing_and_gives_the_edit(uid):
    entry = ok(logged(uid, one(100, said={"reps_left": 2}), one(100)))["id"]
    again = {"session_id": entry, "sets": [one(100, set_number=1, said={"reps_left": 2}), one(100, set_number=2, said={"reps_left": 1})]}
    out = ok(services.log_lifts(uid, {**again, "details": {"effort": 8}}, "web"))
    assert out["duplicate"] and said(entry) == [{"reps_left": 2}, {}]
    assert "Not added to what was there already: Bench Press set 2, 1 rep left; The workout: effort 8 of 10." in out["summary"]
    sent = the_edit(out["summary"])
    assert sent == {"kind": "lift_session", "entry_id": entry, "revision": 1, "details": {"effort": 8},
                    "set_details": [{"exercise": BENCH, "set_number": 2, "reps_left": 1}]}
    ok(edited(uid, entry, {k: v for k, v in sent.items() if k not in ("kind", "entry_id")}))
    assert said(entry) == [{"reps_left": 2}, {"reps_left": 1}] and of_all(entry) == {"effort": 8}
    same = ok(services.log_lifts(uid, {**again, "details": {"effort": 8}}, "web"))
    assert same["summary"] == "Those sets are already logged."
    more = {"session_id": entry, "sets": [one(100, set_number=2, said={"reps_left": 3}), one(105, set_number=3)]}
    out = ok(services.log_lifts(uid, more, "web"))  # one there and one new: the new is written, the other named
    assert len(stands(entry)) == 3 and the_edit(out["summary"])["set_details"] == [{"exercise": BENCH, "set_number": 2, "reps_left": 3}]
    more["sets"][1] = one(300, set_number=4)
    out = services.log_lifts(uid, more, "claude")  # and when the new one waits for a yes
    assert out["error"] == "ask_first" and the_edit(out["message"])["set_details"] == [{"exercise": BENCH, "set_number": 2, "reps_left": 3}]


def test_a_set_that_waits_said_again_with_more_is_one_question_and_says_what_it_lacks(uid):
    ok(logged(uid, one(70), date="2026-01-05"))
    first = logged(uid, one(171), by="claude")
    again = logged(uid, one(171, said={"reps_left": 1}), by="claude")
    assert first["held"][0]["log_if_yes"] == again["held"][0]["log_if_yes"] and "note" not in first["held"][0]
    sent = the_edit(again["held"][0]["note"])
    entry = ok(answer(uid, again))["id"]
    assert said(entry) == [{}] and sent["entry_id"] == entry
    ok(edited(uid, entry, {"set_details": sent["set_details"]}))
    assert said(entry) == [{"reps_left": 1}]


def test_a_repeated_cardio_entry_with_more_said_writes_nothing_and_gives_the_edit(uid):
    run = {"exercise": "Outdoor Run", "minutes": 50, "distance_km": 8}
    entry = ok(services.log_cardio(uid, {**run, "details": {"moving_min": 45}}, "web"))["id"]
    again = ok(services.log_cardio(uid, {**run, "details": {"moving_min": 45, "gear": "blue Pegasus"}}, "web"))
    assert (again["id"], again["duplicate"]) == (entry, True)
    assert of_all(entry, fitness_store.ActivityCardio) == {"moving_min": 45}
    assert common.left_out(again["summary"]) == again["summary"][again["summary"].index(common.SAID_LEFT_OUT):]
    sent = the_edit(again["summary"])
    assert sent["details"] == {"gear": ["blue Pegasus"]} and sent["entry_id"] == entry
    ok(edited(uid, entry, {"details": sent["details"], "revision": sent["revision"]}, "cardio_entry"))
    assert of_all(entry, fitness_store.ActivityCardio) == {"moving_min": 45, "gear": ["blue Pegasus"]}
    assert "Not added" not in ok(services.log_cardio(uid, {**run, "details": {"moving_min": 45}}, "web"))["summary"]


# ---------------------------------------------------------------- a cardio entry and a climb

def test_cardio_keeps_its_details_through_all_that_is_done_to_it(uid):
    C = fitness_store.ActivityCardio
    out = ok(services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 50, "details": {
        "moving_min": 45, "climbed_ft": 1000, "effort": 6, "route": "river loop"}}, "web"))
    entry, had = out["id"], {"effort": 6, "moving_min": 45, "climbed_m": 304.8, "route": ["river loop"]}
    assert out["entry"]["details"] == had == of_all(entry, C) and "45 min moving" in out["summary"]
    ok(edited(uid, entry, {"notes": "windy", "exercise": "Hiking"}, "cardio_entry"))
    assert of_all(entry, C) == had
    after = ok(edited(uid, entry, {"details": {"effort": 7, "route": None}}, "cardio_entry"))
    assert after["changed"] == ["details"] and after["after"]["details"] == {"effort": 7, "moving_min": 45, "climbed_m": 304.8}
    undone(uid, entry, "cardio_entry")
    assert of_all(entry, C) == had
    ok(services.delete_entry(uid, "cardio_entry", entry, "web"))
    assert ok(services.restore_entry(uid, "cardio_entry", entry, "web"))["entry"]["details"] == had


def test_the_time_moving_is_checked_again_whichever_way_the_minutes_change(uid):
    C = fitness_store.ActivityCardio
    entry = ok(services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 50, "details": {"moving_min": 45}}, "web"))["id"]
    ok(edited(uid, entry, {"minutes": 60}, "cardio_entry"))
    ok(edited(uid, entry, {"minutes": 45}, "cardio_entry"))  # just as long is no longer
    out = edited(uid, entry, {"minutes": 44}, "cardio_entry")
    assert out["message"] == "moving_min '45' is more than minutes, 44." and "null" in out["fix"]
    assert ok(services.get_entry(uid, "cardio_entry", entry))["entry"]["minutes"] == 45
    assert "more than minutes" in edited(uid, entry, {"details": {"moving_min": 46}}, "cardio_entry")["message"]
    ok(edited(uid, entry, {"minutes": 40, "details": {"moving_min": 38}}, "cardio_entry"))
    ok(edited(uid, entry, {"minutes": 30, "details": {"moving_min": None}}, "cardio_entry"))
    assert of_all(entry, C) == {}
    undone(uid, entry, "cardio_entry")
    assert of_all(entry, C) == {"moving_min": 38}
    assert "more than minutes" in services.log_cardio(
        uid, {"exercise": "Hiking", "minutes": 30, "details": {"moving_min": 31}}, "web")["message"]


def test_a_climb_takes_details_by_an_edit_and_an_undo_takes_them_back(uid):
    with db.session_scope() as s:
        row = Climb(user_id=uid, date=db.utcnow().date(), scale="V", grade="V4", attempts=2, completed=True, logged_by="web", dedupe_key="a")
        s.add(row)
        s.flush()
        entry = row.id
    after = ok(edited(uid, entry, {"details": {"climb": "The Nose", "style": ["slab", "crimps"]}}, "climb"))["after"]
    assert after["details"] == {"climb": ["The Nose"], "style": ["slab", "crimps"]}
    ok(edited(uid, entry, {"attempts": 3}, "climb"))
    assert of_all(entry, Climb) == after["details"]
    ok(edited(uid, entry, {"details": {"climb": None}}, "climb"))
    undone(uid, entry, "climb")
    assert of_all(entry, Climb) == after["details"]
    weighed = ok(services.log_bodyweight(uid, {"kg": 80}, "web"))["id"]  # a kind of which nothing can be said takes none
    assert "'details' cannot be edited" in edited(uid, weighed, {"details": {"effort": 5}}, "bodyweight")["message"]


# ---------------------------------------------------------------- when a workout started

def test_a_workout_keeps_when_it_started_and_an_add_keeps_the_earlier(uid):
    day = db.utcnow().date()
    at = lambda hour: f"{day}T{hour:02}:30:00+00:00"  # noqa: E731
    entry = ok(logged(uid, one(60), occurred_at=at(9)))["id"]
    began = lambda: ok(services.get_entry(uid, "lift_session", entry))["entry"]["original_time"]  # noqa: E731
    assert began() == at(9)
    ok(logged(uid, one(60), occurred_at=at(10)))
    assert began() == at(9)
    ok(logged(uid, one(60), occurred_at=at(8)))
    assert began() == at(8)
    undone(uid, entry)
    assert began() == at(9)
    assert logged(uid, one(60), occurred_at="09:30")["error"] == "invalid_date" and len(stands(entry)) == 2


# ---------------------------------------------------------------- the counts of 2c

def sums(uid, entry) -> tuple:
    """The sets and the volume of a stored session, by the one rule, on the sum of a lift done one side at a time."""
    with db.new_session() as s:
        held = [SimpleNamespace(weight_kg=x.weight_kg, reps=x.reps, details=details.load(x.details)) for x in s.scalars(
            select(LiftSet).where(LiftSet.session_id == entry).order_by(LiftSet.id))]
    return lifting.counted(held), sum(lifting.volume(x, one_side=True) for x in held)


def test_three_sets_a_side_are_three_sets_however_they_are_written(uid):
    lift = "Dumbbell Row"
    sides = [one(30, 10, side, lift=lift) for _ in range(3) for side in (LEFT, RIGHT)]
    as_said = ok(logged(uid, *[one(30, 10, lift=lift)] * 3))["id"]
    side_by_side = ok(logged(uid, *sides, new_session=True))["id"]
    assert len(stands(side_by_side)) == 6 and sums(uid, as_said) == sums(uid, side_by_side) == (3, 1800)


def test_an_add_says_how_many_sets_there_are_with_the_warm_ups_left_out(uid):
    ok(logged(uid, *[one(40, said={"warm_up": True})] * 6, one(100)))
    out = ok(logged(uid, one(100), one(100, said=LEFT)))
    assert "It now has 2.5 sets, 6 warm-ups left out." in out["summary"]
    plain = ok(logged(uid, one(100), new_session=True))["id"]
    assert plain and "It now has 2 sets." in ok(logged(uid, one(100)))["summary"]
    assert lifts.counted_text([(1, 1, 60, 5, None, None), (1, 2, 60, 5, None, None, {"warm_up": True})]) == "1 set, 1 warm-up left out"


def test_a_warm_up_stays_in_the_list_and_in_the_bests(uid):
    ok(logged(uid, one(60), date="2026-01-05"))
    out = ok(logged(uid, one(80, said={"warm_up": True})))
    [x] = out["session"]["sets"]
    assert (x["weight_kg"], x["details"]) == (80, {"warm_up": True}) and {b["kind"] for b in out["new_bests"]} == {"estimated_max", "weight"}


# ---------------------------------------------------------------- the trials of 2a and 2b, on the real functions

def numbers(pick) -> tuple:
    return pick.choice([60.0, 62.5, 65.0, 70.0, 80.0]), pick.randint(3, 10)


def marks(entry) -> dict[str, tuple]:
    """{what was said of a set, each its own word: its lift and numbers}. One said of two sets is a fault."""
    held = [(x[-1]["technique"][0], (x[0], x[2], x[3])) for x in stands(entry) if x[-1]]
    assert len(dict(held)) == len(held)
    return dict(held)


def plain(rows) -> list[dict]:
    return [one(kg, reps, lift=lift) for lift, kg, reps in rows]


def test_96_edits_undone_made_again_deleted_restored_and_given_a_note_lose_double_and_move_none(make_user):
    pick, person, moved = random.Random(96), make_user(weight_unit="kg").id, 0
    for turn in range(96):
        rows = [(lift, *numbers(pick)) for lift in (BENCH, ROW, SQUAT) for _ in range(pick.randint(1, 5))]
        pick.shuffle(rows)
        sets = [{**x, **({"details": {"technique": [f"word {n}"]}} if pick.random() < 0.5 else {})} for n, x in enumerate(plain(rows))]
        entry = ok(logged(person, *sets, new_session=True))["id"]
        was, had = stands(entry), marks(entry)
        kind, at, now = pick.choice(["change", "remove", "add", "order"]), pick.randrange(len(rows)), list(rows)
        if kind == "change":
            now[at] = (now[at][0], now[at][1] + 1.25, now[at][2])
        elif kind == "remove":
            del now[at]
        elif kind == "add":
            now.insert(at, (SQUAT, 7.5, 12))
        else:
            pick.shuffle(now)
        out = ok(edited(person, entry, {"sets": plain(now)}))
        got, after = marks(entry), stands(entry)
        assert [row[:1] + row[2:4] for row in after] == now, turn
        lost = had.keys() - got.keys()
        assert len(lost) <= (kind == "remove") and out["summary"].count("was taken out.") == len(lost), (turn, kind)
        away = [word for word in got if got[word] != had[word]]
        assert len(away) <= (kind == "change"), (turn, kind)
        moved += len(away)
        if out["changed"]:
            undone(person, entry)
            assert stands(entry) == was, turn
            ok(edited(person, entry, {"sets": plain(now)}))
            assert stands(entry) == after, turn
        ok(services.delete_entry(person, "lift_session", entry, "web"))
        ok(services.restore_entry(person, "lift_session", entry, "web"))
        ok(edited(person, entry, {"notes": "windy"}))
        assert stands(entry) == after, turn
    assert moved  # a set whose numbers were put right kept its word


def test_one_change_or_another_order_of_one_lift_loses_none_and_puts_none_on_other_numbers(make_user):
    """The first trial of 2b, through edit_entry: what is held is that a word stands on a set of its own set's numbers."""
    pick, person = random.Random(20261225), make_user(weight_unit="kg").id
    for turn in range(120):
        kind = ("change", "remove", "add", "order")[turn % 4]
        rows = [(BENCH, *numbers(pick)) for _ in range(pick.randint(2, 7))]
        entry = ok(logged(person, *({**x, "details": {"technique": [f"word {n}"]}} for n, x in enumerate(plain(rows))),
                          new_session=True))["id"]
        had, at, now = marks(entry), pick.randrange(len(rows)), list(rows)
        if kind == "change":
            now[at] = (BENCH, now[at][1], now[at][2] + pick.choice([-1, 1]))
        elif kind == "remove":
            del now[at]
        elif kind == "add":
            now.insert(at, (BENCH, 41.0, 11))
        else:
            pick.shuffle(now)
        out = ok(edited(person, entry, {"sets": plain(now)}))
        got = marks(entry)
        assert len(got) == len(rows) - (kind == "remove") and out["summary"].count("was taken out.") == (kind == "remove")
        away = [word for word in got if got[word] != had[word]]
        assert not away or kind == "change" and len(away) == 1 and got[away[0]] == now[at], (turn, kind)


def test_a_set_taken_out_and_another_changed_at_once_are_settled_by_their_numbers(make_user):
    """The second trial of 2b: without set_number a few land on the neighbour, and with it none does."""
    pick, person, wrong = random.Random(20261226), make_user(weight_unit="kg").id, {False: 0, True: 0}
    for told in wrong:
        for _ in range(60):
            rows = [(BENCH, *numbers(pick)) for _ in range(pick.randint(3, 7))]
            entry = ok(logged(person, *({**x, "details": {"technique": [f"word {n}"]}} for n, x in enumerate(plain(rows))),
                              new_session=True))["id"]
            left = list(enumerate(rows))
            del left[pick.randrange(len(left))]
            at = pick.randrange(len(left))
            left[at] = left[at][0], (BENCH, left[at][1][1] + 2.5, left[at][1][2])
            sent = [{**one(kg, reps), **({"set_number": n + 1} if told else {})} for n, (_, kg, reps) in left]
            out = ok(edited(person, entry, {"sets": sent}))
            assert out["summary"].count("was taken out.") == 1
            for (n, _), x in zip(left, stands(entry)):
                same = rows[int(x[-1]["technique"][0].split()[1])] == rows[n]
                wrong[told] += not same
    assert wrong[True] == 0 and wrong[False] <= 60 * 0.15, wrong


def test_the_day_reads_back_what_was_said_as_kept(uid):
    ok(logged(uid, one(100, said={"reps_left": 2}), details={"effort": 7}))
    [session] = ok(log.get_log(uid))["days"][0]["sessions"]
    assert session["sets"][0]["details"] == {"reps_left": 2} and session["details"] == {"effort": 7}
