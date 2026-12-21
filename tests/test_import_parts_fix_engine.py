"""P6 fix round, package A (the engine): tests for the review's findings F1, F3, F4, F6b, F7, F8, F10, F11, F12, the
engine's side of F2 and G5, the check's memory, and the weak tests the review named (new tests beside them; the old
ones are not edited). Synthetic data only; SQLite files of the test's own; no network; the clock is frozen at the
neighbours' NOW. The runner is advanced only by run_once or run_until_idle."""
import bisect
import builtins
import gc
import json
import random
import re
import tracemalloc
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event, func, select, update

from app import db, import_store, rules, services
from app import weight_store as store
from app.models import Exercise, User
from app.services import exercises_own, import_file, import_parts, imports, weight
from tests.test_import_parts import (accept, checked, entry_id, foods, meal, own_lift, planned, stop, the_parts,
                                     the_run, written)
from tests.test_rebirth_import_batch import count, live, preview, weigh, write
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures


@pytest.fixture(autouse=True)
def fresh_runner_memory():
    import_parts._turns.clear()
    import_parts._settled_at = None
    yield
    import_parts._turns.clear()
    import_parts._settled_at = None


@pytest.fixture
def clock(switched):
    return switched[1]


def sourced_waist(on, cm, source):
    return {"kind": "measurement", "date": on, "measurement_kind": "waist", "value": cm, "source": source}


def tyre(on, kg=40):
    return {"kind": "lift_session", "date": on, "sets": [{"exercise": "Tyre Flip Drill", "weight": kg, "reps": 10}]}


# ---------------------------------------------------------------- F1: one source identity, whatever the kind

def test_a_source_id_another_kind_wrote_since_the_plan_sends_its_day_to_review(person):
    first = checked(person, weigh("2026-12-10", 80, {"id": "x1"}), source="hevy")
    second = checked(person, sourced_waist("2026-12-11", 84, {"id": "x1"}), source="hevy")
    assert accept(person, first).accepted and accept(person, second).state == "queued"
    import_parts.run_until_idle()
    assert count(store.Weight, person) == 1
    assert [p[1:] for p in the_parts(person, second)] == [("done", None, 0), ("review", "earlier_import", 1)]


def test_a_preview_names_a_source_another_kind_wrote_as_changed_and_writes_nothing(person):
    rows = (weigh("2026-12-10", 80, {"id": "x1"}),)
    shown = ok(preview(person, *rows, source="hevy"))
    ok(write(person, shown["token"], *rows, source="hevy"))
    weighed = entry_id(person, "bodyweight")
    again = (sourced_waist("2026-12-11", 84, {"id": "x1"}),)
    out = ok(preview(person, *again, source="hevy"))
    assert [(c["kind"], c["entry_id"]) for c in out["changed"]] == [("measurement", weighed)]
    assert "token" not in out or not ok(write(person, out["token"], *again, source="hevy")).get("counts", {}).get(
        "written")
    with db.new_session() as s:
        model = import_store.destinations()["measurement"]
        assert s.scalar(select(func.count()).select_from(model).where(model.user_id == person)) == 0


# ---------------------------------------------------------------- F3: the unusual-weight check and drop, linear

def old_review(span, to_write):
    """The list scan the rolling sums replaced (the tree before the fix round), over a given span: unusual only."""
    earlier, unusual, held = [], [], {}
    dates = [row[0] for row in span]
    for r in to_write:
        on, kg = r["date"], r["kg"]
        if on not in held:
            held[on] = span[bisect.bisect_left(dates, on - timedelta(days=6)):bisect.bisect_right(dates, on)]
        week = [x for x in earlier if x[0] >= on - timedelta(days=6)]
        near = [(d, value) for d, value, *_ in held[on]] + week
        if weight.unusual(near, kg):
            means = [mean for _, mean in weight.daily(near)]
            unusual.append({"row": r["n"], "date": on.isoformat(), "kg": rules.keep(kg, 2),
                            "average_kg": rules.keep(sum(means) / len(means), 2)})
        earlier.append((on, kg))
    return unusual


def review_of(monkeypatch, span, to_write):
    monkeypatch.setattr(weight, "readings", lambda s, uid, start, end: [x for x in span if start <= x[0] <= end])
    out, _ = imports._review(None, type("U", (), {"id": 1})(), to_write, date(2026, 12, 17))
    return (out or {}).get("unusual") or []


def test_the_rolling_sums_answer_as_the_list_scan_to_the_last_digit(monkeypatch):
    rng = random.Random(20261221)
    start = date(2026, 11, 1)
    for trial in range(60):
        span = sorted(((start + timedelta(days=rng.randint(0, 30)), rng.choice([70.1, 80.25, 81, 79.9, 95.5, 60.3]),
                        k, 1) for k in range(rng.randint(0, 40))), key=lambda x: (x[0], x[2]))
        rows = [{"kind": "bodyweight", "date": start + timedelta(days=rng.randint(0, 30)), "n": n,
                 "kg": rng.choice([70.1, 80.25, 81, 79.9, 95.5, 60.3, 82.33])} for n in range(rng.randint(1, 60))]
        if trial % 2 == 0:  # the call's order, as _decide gives it: by date
            rows.sort(key=lambda r: r["date"])
        assert review_of(monkeypatch, span, rows) == old_review(span, rows), trial


def test_the_unusual_check_costs_each_weigh_in_its_window_dates_not_the_rows(monkeypatch):
    # 5,000 weigh-ins on one day and 2,000 on days in turn, with 7 held readings a day: each row's groups are its 7
    # days' dates (held and the call's), at most 14, however many rows share them. The list scan read every earlier row
    # of the call in the window: 5,000 rows on a day made 12,497,500 readings looked at.
    span = [(date(2026, 1, 1) + timedelta(days=d), 80, d * 7 + k, 1) for d in range(330) for k in range(7)]
    rows = [{"kind": "bodyweight", "date": date(2026, 1, 1), "n": n, "kg": 80} for n in range(5_000)]
    rows += [{"kind": "bodyweight", "date": date(2026, 1, 2) + timedelta(days=d % 300), "n": 5_000 + d, "kg": 81}
             for d in range(2_000)]
    rows.sort(key=lambda r: r["date"])
    read, real = [], imports._unusual

    def counted(groups, kg):
        read.append(len(groups))
        return real(groups, kg)
    monkeypatch.setattr(imports, "_unusual", counted)
    reads = []
    monkeypatch.setattr(weight, "readings", lambda s, uid, a, b: (reads.append(1), [x for x in span
                                                                                     if a <= x[0] <= b])[1])
    imports._review(None, type("U", (), {"id": 1})(), rows, date(2026, 12, 17))
    assert reads == [1] and len(read) == 7_000 and max(read) <= 14 and sum(read) <= 14 * 7_000


def test_drop_many_holds_what_drop_one_at_a_time_held_and_reads_each_entry_once(monkeypatch):
    rng = random.Random(7)
    for _ in range(40):
        one, many = imports._Held("food_entry"), imports._Held("food_entry")
        for k in range(rng.randint(0, 60)):
            args = (date(2026, 12, rng.randint(1, 4)), rng.choice([None, 1]), rng.choice("abc"),
                    rng.randint(1, 20), rng.random() < 0.4)
            key = rng.choice([None, "k1", "k2"])
            one.add(*args, key=key)
            many.add(*args, key=key)
        gone = rng.sample(range(1, 25), rng.randint(0, 15))
        for entry in sorted(gone):
            one.drop(entry)
        many.drop_many(gone)
        shape = [(h["date"], h["part"], h["match"], h["id"], h["key"]) for h in many.entries]
        assert shape == [(h["date"], h["part"], h["match"], h["id"], h["key"]) for h in one.entries]
        for on in range(1, 5):
            for part in (None, 1):
                for match in "abc":
                    x = many.find(date(2026, 12, on), part, match, False)
                    y = one.find(date(2026, 12, on), part, match, False)
                    assert (x is None) == (y is None) and (x is None or many.entries.index(x) == one.entries.index(y))
    # The work: 4,000 deleted entries, all dropped at once, each looked at a bounded number of times (the entries'
    # pass and the index lists they sit in), never once a dropped id
    held = imports._Held("food_entry")
    for k in range(4_000):
        held.add(date(2026, 12, 1 + k % 28), None, f"m{k}", k + 1, False, key=f"k{k}")
    looked, real_id = [], builtins.id
    monkeypatch.setattr(imports, "id", lambda x: (looked.append(1), real_id(x))[1], raising=False)
    held.drop_many(range(1, 4_001))
    monkeypatch.delattr(imports, "id")
    assert held.entries == [] and len(looked) <= 6 * 4_000


# ---------------------------------------------------------------- F4: one rule for "due"; a failed restart again

def set_run(batch, **values):
    with db.session_scope() as s:
        s.execute(update(import_store.runs).where(import_store.runs.c.batch_id == batch).values(**values))


def test_a_run_the_runner_never_takes_never_wakes_it(person):
    batch = checked(person, weigh("2026-12-10", 80))
    assert accept(person, batch).accepted
    set_run(batch, state="paused", reason="stuck", next_attempt_at=NOW - timedelta(minutes=5))
    assert import_parts._until_next() == import_parts.POLL_SECONDS  # was 0.2 a turn, for good
    set_run(batch, state="writing", reason=None, next_attempt_at=NOW + timedelta(seconds=12))
    assert import_parts._until_next() == 12
    set_run(batch, next_attempt_at=None, claim_until=NOW + timedelta(seconds=9))  # a claim ends: due then
    assert import_parts._until_next() == 9


def test_a_queued_run_behind_another_never_wakes_the_runner(person):
    first = checked(person, weigh("2026-12-10", 80))
    second = checked(person, weigh("2026-12-11", 80))
    assert accept(person, first).accepted and accept(person, second).state == "queued"
    set_run(first, claim_until=NOW + timedelta(seconds=20), claimed_by="other")
    set_run(second, next_attempt_at=NOW - timedelta(minutes=1))
    with db.new_session() as s:
        assert import_parts._due(s, NOW) == []
    assert import_parts._until_next() == 20  # the first's claim, never the queued one's past time (was 0.2)


def test_a_failed_restart_is_tried_again_each_turn_until_it_runs(switched, monkeypatch):
    tries = []

    def restart():
        tries.append(1)
        if len(tries) < 3:
            raise RuntimeError("the database is not there yet")
        return 0
    monkeypatch.setattr(import_parts, "restart_stuck", restart)
    monkeypatch.setattr(import_parts, "run_once", lambda now=None: False)
    monkeypatch.setattr(import_parts, "_until_next", lambda: 5)
    runner = import_parts.Runner(None)
    assert [runner._turn() for _ in range(5)] == [5] * 5
    assert len(tries) == 3 and runner.restarted


# ---------------------------------------------------------------- F6b: a kind that is no text

@pytest.mark.parametrize("kind", [["bodyweight"], {"kind": "bodyweight"}])
def test_a_kind_sent_as_a_list_or_object_is_refused_in_words_on_both_paths(person, kind):
    bad = {"kind": kind, "date": "2026-12-10", "weight": 80}
    out = services.import_entries(person, {"rows": [bad, weigh("2026-12-11", 80)], "dry_run": True,
                                           "weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}, "claude")
    assert "error" not in out and out["failed"] and out["failed"][0]["row"] == 1
    with db.new_session() as s:
        assert import_parts.day_over([bad], s.get(User, person)) is None
    batch = planned(person, bad, weigh("2026-12-11", 80))
    import_parts.run_until_idle()
    run = the_run(person, batch)
    assert run["state"] == "ready" and run["attempts"] == 0 and run["last_error"] is None


# ---------------------------------------------------------------- F7: the yes checks the plan's own exercise list

def test_the_yes_refuses_a_shared_exercise_retired_since_the_plan(person):
    batch = checked(person, {"kind": "lift_session", "date": "2026-12-10",
                             "sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5}]})
    with db.new_session() as s:
        squat = s.scalar(select(Exercise.id).where(Exercise.user_id.is_(None), Exercise.name == "Back Squat"))
        assert s.scalar(select(func.count()).select_from(import_store.RunExercise)) == 0  # shared: none stored
    with db.session_scope() as s:
        s.execute(update(Exercise).where(Exercise.id == squat).values(retired=True))
    assert accept(person, batch).error == "changed" and the_run(person, batch)["state"] == "checking"


def test_the_yes_reads_no_import_times(person, monkeypatch):
    batch = checked(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80.2))

    def never(*_a, **_k):
        raise AssertionError("the yes read the window's times")
    for home, name in ((import_parts, "_window_times"), (import_parts, "_wait_at"), (imports, "_imported_since"),
                       (imports, "imported_queries")):
        monkeypatch.setattr(home, name, never)
    with db.new_session() as s:
        window = import_parts._saved_window(s.scalar(select(import_store.Run).where(
            import_store.Run.batch_id == batch)))
    receipt = accept(person, batch)
    assert receipt.accepted and (receipt.waiting, receipt.next_at) == (window.later,
                                                                       NOW if window.now else window.next_at)


# ---------------------------------------------------------------- F8: a check binds nothing beside an accepted run

def test_a_check_that_planned_while_another_import_was_accepted_binds_after_it(person, monkeypatch):
    first = checked(person, meal("2026-12-05", ("Rice", 500)))
    real, said = import_parts.prepare, []

    def then_yes(*args, **kw):
        plan = real(*args, **kw)
        if not said:  # the person says yes to the first while the runner plans the second
            said.append(accept(person, first))
        return plan
    monkeypatch.setattr(import_parts, "prepare", then_yes)
    second = planned(person, meal("2026-12-05", ("Dal", 220)))
    import_parts.run_once()
    assert said[0].accepted and the_run(person, second)["state"] == "checking" and the_parts(person, second) == []
    import_parts.run_until_idle()
    assert the_run(person, first)["state"] == "done" and the_run(person, second)["state"] == "ready"
    assert foods(person) == [("Rice", 500)]


# ---------------------------------------------------------------- F10: whole (namespace, id) pairs a query

def in_values(statement: str) -> int:
    return sum(found.group(1).count("?") + found.group(1).count("%(")
               for found in re.finditer(r"\bIN \(([^()]*)\)", statement))


def test_many_namespaces_keep_every_query_at_500_ids_and_ask_each_pair_once(person):
    sources = {(f"ns{k % 300}", f"id{k}") for k in range(900)} | {("big", f"b{k}") for k in range(700)}
    chunks = imports._source_chunks(sources)
    asked = [(ns, x) for chunk in chunks for ns, ids in chunk for x in ids]
    assert sorted(asked) == sorted(sources) and all(sum(len(ids) for _, ids in c) <= 500 for c in chunks)
    assert len(chunks) == -(-len(sources) // 500)
    statements = []

    def seen(_conn, _cursor, statement, *_rest):
        statements.append(statement)
    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", seen)
    try:
        with db.new_session() as s:
            list(imports._items_by_source(s, person, sources))
    finally:
        event.remove(engine, "before_cursor_execute", seen)
    sized = [in_values(x) for x in statements if "import_item" in x]
    assert sized and max(sized) <= imports.IN_LIST


# ---------------------------------------------------------------- F11: undo_done counts what was taken back

def test_undo_done_counts_only_the_entries_taken_back(person):
    batch = written(person, meal("2026-12-05", ("Rice", 500)), meal("2026-12-06", ("Dal", 220)))
    ok(services.edit_entry(person, "food_entry", entry_id(person, "food_entry", "2026-12-05"),
                           {"kcal": 480, "revision": 1}, "web"))
    assert stop(person, batch).accepted
    import_parts.run_until_idle()
    with db.new_session() as s:
        done = import_parts.progress(s, person, batch)
    assert (done.state, done.undo_total, done.undo_done) == ("stopped", 2, 1)
    assert foods(person) == [("Rice", 480)]


# ---------------------------------------------------------------- F12: import_unwritten.csv, the ruling's shape

def test_unwritten_lists_each_food_of_accepted_runs_only_in_public_columns(person, monkeypatch):
    monkeypatch.setattr(import_parts, "PART_ENTRIES", 2)
    previewed = checked(person, meal("2026-12-01", ("Toast", 180)))  # never said yes to: not still to write
    batch = checked(person, meal("2026-12-05", ("Rice", 500), ("Dal", 220)), weigh("2026-12-06", 80.5),
                    {"kind": "lift_session", "date": "2026-12-07", "notes": "Easy",
                     "sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5}]})
    assert accept(person, batch).accepted
    with db.new_session() as s:
        rows = list(import_parts.unwritten(s, person))
    assert all(r[0] == batch for r in rows) and previewed != batch
    assert [r[1:] for r in rows] == [  # by part, then file order
        [1, "todo", "bodyweight", "2026-12-06", '{"kg":80.5}'],
        [1, "todo", "lift_session", "2026-12-07", '{"notes":"Easy","sets":[{"exercise":"Back Squat","reps":5,'
                                                  '"set_number":1,"weight_kg":100.0}]}'],
        [2, "todo", "food_entry", "2026-12-05", '{"description":"Rice","estimated":false,"kcal":500,"meal":"lunch",'
                                                '"source":"you_said"}'],
        [2, "todo", "food_entry", "2026-12-05", '{"description":"Dal","estimated":false,"kcal":220,"meal":"lunch",'
                                                '"source":"you_said"}']]
    text = " ".join(r[5] for r in rows)
    for internal in ('"o"', "dedupe_key", "exercise_id", "basis"):
        assert internal not in text


# ---------------------------------------------------------------- F2 and G5: after_undo once, at the end

def test_an_undo_in_parts_calls_after_undo_once_at_its_end(person, monkeypatch):
    monkeypatch.setattr(import_parts, "PART_ENTRIES", 1)
    batch = written(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80.2))
    calls = []
    monkeypatch.setattr(import_file, "after_undo", lambda s, uid, row: calls.append(
        (uid, row.id, row.status, the_left(s, uid))))
    assert stop(person, batch).accepted
    import_parts.run_until_idle()
    assert calls == [(person, batch, "undone", 0)] and the_run(person, batch)["state"] == "stopped"


def the_left(s, uid) -> int:
    return s.scalar(select(func.count()).select_from(store.Weight).where(store.Weight.user_id == uid,
                                                                         store.Weight.deleted_at.is_(None)))


def test_a_stop_after_a_partial_write_settles_through_after_undo(person, monkeypatch):
    monkeypatch.setattr(import_parts, "PART_ENTRIES", 1)
    batch = checked(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80.2), weigh("2026-12-12", 80.1))
    assert accept(person, batch).accepted
    import_parts.run_once()  # one part of three written
    assert count(store.Weight, person) == 1
    calls = []
    monkeypatch.setattr(import_file, "after_undo", lambda s, uid, row: calls.append((uid, row.id)))
    assert stop(person, batch).accepted
    import_parts.run_until_idle()
    assert calls == [(person, batch)]
    assert [p[1] for p in the_parts(person, batch)] == ["done", "skipped", "skipped"]


# ---------------------------------------------------------------- beside the weak tests (not edited)

def test_a_review_part_holds_its_own_exercise_until_it_settles(person, clock):
    """Beside test_review_settles_keep_yours_after_30_days: there no own exercise was reserved, so the empty set at
    the end proved nothing. Here the review part names one: held while it waits, let go when it settles."""
    mine = own_lift(person)
    first = checked(person, tyre("2026-12-05", 40))
    second = checked(person, tyre("2026-12-05", 45), weigh("2026-12-06", 80))
    assert accept(person, first).accepted and accept(person, second).state == "queued"
    import_parts.run_until_idle()
    assert [p[1:3] for p in the_parts(person, second)] == [("done", None), ("review", "earlier_import")]
    with db.new_session() as s:
        assert import_parts.reserved(s, person) == {mine}
    clock[0] = NOW + timedelta(days=30)
    import_parts._settled_at = None
    import_parts.run_until_idle()
    assert [p[1] for p in the_parts(person, second)] == ["done", "kept"]
    with db.new_session() as s:
        assert import_parts.reserved(s, person) == set()


def test_a_stale_generation_changes_nothing_in_the_state_each_turn_serves(person):
    """Beside test_stale_generation_changes_nothing: there the run was writing, so the stale undo and check returned
    on the state alone. Here each turn meets the state it would act on: checking for the check, undoing for the
    undo, writing for the write."""
    checking = planned(person, weigh("2026-12-09", 79))
    before = the_run(person, checking)
    import_parts._check(person, checking, before["generation"] - 1, NOW)
    assert the_run(person, checking) == before and the_parts(person, checking) == []
    batch = written(person, weigh("2026-12-10", 80))
    assert stop(person, batch).accepted
    before = the_run(person, batch)
    assert before["state"] == "undoing"
    import_parts._undo(person, batch, before["generation"] - 1, NOW)
    import_parts._write(person, batch, before["generation"] - 1, NOW)
    assert the_run(person, batch) == before and live(store.Weight, person) == 1
    import_parts.run_until_idle()  # the current generation takes it back
    assert live(store.Weight, person) == 0


def test_a_stage_and_a_resolve_lock_the_account_before_their_hold(person, monkeypatch):
    """Beside test_a_stage_takes_the_account_lock_before_its_hold_on_every_path, which called all_or_none itself:
    here through import_file.stage and import_file.resolve, as the page calls them."""
    order = []
    real_lock, real_hold, real_batch = exercises_own.lock_user, import_file._one_stage, import_file._batch
    monkeypatch.setattr(exercises_own, "lock_user", lambda s, uid: (order.append("lock"), real_lock(s, uid))[1])
    monkeypatch.setattr(import_file, "_one_stage", lambda s, uid: (order.append("hold"), real_hold(s, uid))[1])

    def batch(s, uid, batch_id, lock=False, **kw):
        if lock:
            order.append("batch")
        return real_batch(s, uid, batch_id, lock=lock, **kw)
    monkeypatch.setattr(import_file, "_batch", batch)
    monkeypatch.setattr(exercises_own, "CAP", 1)
    rows = [tyre("2026-12-10"), dict(tyre("2026-12-11"), sets=[{"exercise": "Zorbo Fly", "weight": 20, "reps": 8}])]
    data, why = import_file.posted(json.dumps({"rows": rows, "units": {"weight_unit": "kg", "length_unit": "cm",
                                                                       "distance_unit": "km"},
                                               "source": None, "left_out": [], "mappings": [],
                                               "own": [{"name": n, "kind": "lift", "records": "reps",
                                                        "linked_to": None} for n in ("Tyre Flip Drill", "Zorbo Fly")]}))
    assert why is None, why
    staged = ok(import_file.stage(person, data))["batch"]
    assert order[:2] == ["lock", "hold"] and "batch" not in order[:2]
    order.clear()
    version = import_file.view(person, staged)["version"]
    ok(import_file.resolve(person, staged, version, {"1": ("leave", None)}))
    assert order[:2] == ["lock", "hold"] and order.index("batch") > 1


# ---------------------------------------------------------------- memory of the check and of a part

LIFTS = ("Back Squat", "Bench Press", "Deadlift", "Overhead Press", "Barbell Row")
ENTRIES = 50_000


def dense(rng, entries, last=date(2026, 12, 16)):
    """The rig's dense file (step 12's generator, read not run): every day a weigh-in and six food entries, a lift
    session of seven set rows every second day, cardio every third, a waist on Sundays, back from `last`."""
    rows, have, d, k = [], 0, last, 0
    while have < entries:
        iso = d.isoformat()
        day_rows = [{"kind": "bodyweight", "date": iso, "weight": f"{rng.uniform(70, 90):.1f}"},
                    {"kind": "food_entry", "date": iso, "entries": [
                        {"description": f"Meal {m}", "kcal": str(rng.randint(80, 900)), "meal": meal}
                        for m, meal in enumerate(("breakfast", "snack", "lunch", "snack", "dinner", "snack"))]}]
        if k % 2 == 0:
            names = rng.sample(LIFTS, 3)
            day_rows.append({"kind": "lift_session", "date": iso, "sets": [
                {"exercise": names[j % 3], "weight": f"{rng.randint(8, 60) * 2.5:g}", "reps": str(rng.choice([5, 8])),
                 **({"times": 2} if j % 2 == 0 else {})} for j in range(7)]})
        if k % 3 == 0:
            day_rows.append({"kind": "cardio_entry", "date": iso, "exercise": "Outdoor Run",
                             "minutes": str(rng.randint(20, 60)), "distance": f"{rng.uniform(3, 10):.2f}"})
        if d.weekday() == 6:
            day_rows.append({"kind": "measurement", "date": iso, "measurement_kind": "waist",
                             "value": f"{rng.uniform(75, 95):.1f}"})
        for r in day_rows:
            rows.append(r)
            have += len(r["entries"]) if r["kind"] == "food_entry" else 1
        d -= timedelta(days=1)
        k += 1
    return rows


def peak_of(fn) -> tuple[int, object]:
    """(the peak bytes tracemalloc saw above the start while fn ran, fn's answer)."""
    gc.collect()
    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        start, _ = tracemalloc.get_traced_memory()
        out = fn()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return peak - start, out


# The check holds the whole decided file at once (a decision reads every row's day, key and source together), so its
# peak grows with the file: measured 1,944 bytes an entry on this file (97.2 MB at 50,000; it was 3,484, 174.2 MB,
# before the fix round, with the rows held three times over: stored, decoded and round-tripped as units). 2,500 bytes
# an entry leaves the measure 28% of room and fails the old way of holding them.
CHECK_BYTES_AN_ENTRY = 2_500
# A part holds its own entries alone: measured 5.33 MB for a 1,000-entry part (it was 9.35 MB, a multi-row INSERT
# compiled with a bound value a cell). 7,000 bytes an entry of the part.
PART_BYTES_AN_ENTRY = 7_000


def test_the_check_and_a_part_stay_within_their_memory_a_entry(person):
    rows = dense(random.Random(100_000), ENTRIES)
    batch = planned(person, *rows)
    del rows
    peak, _ = peak_of(import_parts.run_once)
    assert the_run(person, batch)["state"] == "ready"
    entries = the_run(person, batch)["entries_total"]
    assert entries >= ENTRIES and peak <= CHECK_BYTES_AN_ENTRY * entries, peak
    assert accept(person, batch).accepted
    for _ in range(2):
        peak, _ = peak_of(import_parts.run_once)
        assert peak <= PART_BYTES_AN_ENTRY * import_parts.PART_ENTRIES, peak
    assert [p[1] for p in the_parts(person, batch)][:2] == ["done", "done"]


def test_checks_in_one_process_keep_nothing_after_the_first(person):
    """The rig saw memory rise over 5 checks in one process. What Python keeps after a check (traced, collected):
    the first fills the process's caches (compiled statements, names; 3.4 MB measured at 10,000 entries); each one
    after it kept 0.01 MB or less, measured. 0.5 MB in all over the four after the first."""
    kept = []
    tracemalloc.start()
    try:
        for k in range(5):
            rows = dense(random.Random(k), 5_000)
            batch = planned(person, *rows)
            del rows
            import_parts.run_once()
            assert the_run(person, batch)["state"] == "ready"
            gc.collect()
            kept.append(tracemalloc.get_traced_memory()[0])
    finally:
        tracemalloc.stop()
    assert kept[-1] - kept[0] <= 500_000, kept
