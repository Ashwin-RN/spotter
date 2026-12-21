"""P6, package A (the engine): stop and undo of an import written in parts. A stop takes the run to undoing in one
update; the runner then undoes it a part at a time (groups whole, then the ungrouped entries), by the same member
rules as the inline undo (app/services/import_undo.py), and ends it. The runner is advanced only by run_once or
run_until_idle. Synthetic data only; SQLite files of the test's own; no network; the clock is frozen at the
neighbours' NOW."""

import json
from datetime import date, timedelta

from sqlalchemy import select, update

from app import db, fitness_store, import_store
from app import weight_store as store
from app.models import Exercise
from app.services import common, exercises_own, import_parts, import_undo
from tests.test_import_parts import (  # noqa: F401 - fixtures among them
    accept, checked, choose, clock, foods, fresh_runner_memory, hand_food, hand_lift, item_rows, meal, own_lift,
    planned, sessions, squat, status, stop, the_parts, the_run, written)
from tests.test_rebirth_import_batch import count, live, waist, weigh
from tests.test_rebirth_memory import NOW, ok, person, switched  # noqa: F401 - fixtures


def undone_counts(uid, batch):
    with db.new_session() as s:
        row = s.scalar(select(import_store.Undo).where(import_store.Undo.user_id == uid,
                                                       import_store.Undo.batch_id == batch))
        return None if row is None else (row.reverted, row.kept, row.expired, row.gone)


def undo_marks(uid, batch):
    return [(i["kind"], i["outcome"], i["undo"], i["undo_why"]) for i in item_rows(uid, batch)]


def measures(uid, kind=None):
    with db.new_session() as s:
        model = import_store.destinations()["measurement"]
        query = select(model).where(model.user_id == uid, model.deleted_at.is_(None))
        if kind:
            query = query.where(model.kind == kind)
        return [(r.kind, float(r.value)) for r in s.scalars(query.order_by(model.id))]


# ---------------------------------------------------------------- stop

def test_stop_queued_waiting_paused_writing(person, monkeypatch):
    from app.services import consent, imports
    monkeypatch.setattr(import_parts, "PART_ENTRIES", 1)
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 2)
    waiting = checked(person, weigh("2026-12-01", 80), weigh("2026-12-02", 80), weigh("2026-12-03", 80))
    queued = checked(person, weigh("2026-12-05", 80))
    assert accept(person, waiting).accepted and accept(person, queued).state == "queued"
    import_parts.run_until_idle()
    assert the_run(person, waiting)["state"] == "waiting"
    for batch, state, after in ((queued, "queued", "stopped"), (waiting, "waiting", "undoing")):
        assert the_run(person, batch)["state"] == state
        receipt = stop(person, batch)  # nothing written ends at once; something written is undone in parts
        assert receipt.accepted and receipt.state == after
    import_parts.run_until_idle()
    assert the_run(person, waiting)["state"] == the_run(person, queued)["state"] == "stopped"
    assert status(person, waiting) == "undone" and status(person, queued) == "cancelled"
    assert live(store.Weight, person) == 0
    with db.new_session() as s:
        assert import_parts.unfinished(s, person) is False
    paused = checked(person, weigh("2026-12-06", 80))
    assert accept(person, paused).accepted
    ok(consent.take_back(person, "health"))
    import_parts.run_until_idle()
    assert the_run(person, paused)["state"] == "paused"
    assert stop(person, paused).state == "stopped"  # paused before its first part: nothing to undo
    writing = checked(person, weigh("2026-12-07", 80))
    assert accept(person, writing).state == "writing"
    assert stop(person, writing).state == "stopped" and status(person, writing) == "cancelled"
    assert stop(person, writing).error == "nothing_to_undo"


def test_stop_with_nothing_written_cancels_and_takes_back_what_the_preview_made(person):
    mine = own_lift(person)
    batch = checked(person, squat("2026-12-05", 40, "Tyre Flip Drill", 10))
    with db.session_scope() as s:  # the preview made the exercise: a cancel takes it back
        revision = s.get(Exercise, mine).revision
        import_parts._batch_row(s, person, batch).made = json.dumps({"exercises": [[mine, revision]]})
    assert accept(person, batch).accepted
    receipt = stop(person, batch)
    assert receipt.accepted and receipt.state == "stopped"
    assert status(person, batch) == "cancelled" and the_parts(person, batch) == [(1, "skipped", None, 1)]
    with db.new_session() as s:
        assert s.get(Exercise, mine) is None and import_parts.reserved(s, person) == set()
    assert stop(person, batch).error == "nothing_to_undo"
    assert not import_parts.run_once()


def test_stop_clears_the_wait_and_the_lease_and_the_undo_is_due_at_once(person, monkeypatch):
    from app.services import imports
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 1)
    batch = checked(person, weigh("2026-12-01", 80), weigh("2026-12-02", 80))
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    with db.session_scope() as s:
        s.execute(update(import_store.runs).where(import_store.runs.c.batch_id == batch).values(
            claimed_by="gone", claim_until=NOW + timedelta(minutes=2), attempts=3))
    before = the_run(person, batch)
    assert before["state"] == "waiting" and before["next_attempt_at"] > NOW
    stop(person, batch)
    after = the_run(person, batch)
    assert after["state"] == "undoing" and after["generation"] == before["generation"] + 1
    assert (after["next_attempt_at"], after["claimed_by"], after["claim_until"], after["attempts"]) == (None, None,
                                                                                                        None, 0)
    assert (after["undo_group"], after["undo_cursor"], after["stopped_at"]) == (0, 0, NOW)
    assert import_parts.run_once()  # due now
    import_parts.run_until_idle()
    assert the_run(person, batch)["state"] == "stopped" and live(store.Weight, person) == 0


def test_stop_skips_review_parts_with_no_reason(person):
    first = checked(person, meal("2026-12-05", ("Rice", 500)))
    second = checked(person, meal("2026-12-05", ("Dal", 220)), meal("2026-12-06", ("Egg", 80)))
    accept(person, first)
    accept(person, second)
    import_parts.run_until_idle()
    assert ("review", "earlier_import") in [p[1:3] for p in the_parts(person, second)]
    stop(person, second)
    assert [p[1:3] for p in the_parts(person, second)] == [("done", None), ("skipped", None)]
    assert the_run(person, second)["review_parts"] == 0
    import_parts.run_until_idle()
    assert foods(person) == [("Rice", 500)] and status(person, second) == "undone"


def test_undo_failures_back_off_and_never_pause_or_write(person, monkeypatch, clock):
    batch = written(person, weigh("2026-12-01", 80))
    stop(person, batch)

    def broken(*_args, **_kw):
        raise ValueError("no")
    monkeypatch.setattr(import_undo, "undo_members", broken)
    at = NOW
    for attempt in range(1, 8):
        clock[0] = at
        import_parts.run_once()
        failed = the_run(person, batch)
        assert failed["state"] == "undoing" and failed["reason"] is None and failed["attempts"] == attempt
        at = failed["next_attempt_at"]
    assert count(store.Weight, person) == 1 and len(item_rows(person)) == 1  # nothing written, nothing undone
    monkeypatch.undo()
    clock[0] = at
    import_parts.run_until_idle()
    assert the_run(person, batch)["state"] == "stopped" and live(store.Weight, person) == 0


# ---------------------------------------------------------------- undo parts

def test_second_undo_part_restores_originals(person, monkeypatch):
    for d in ("05", "06"):
        hand_food(person, f"2026-12-{d}", "Soup", 300)
    batch = planned(person, meal("2026-12-05", ("Rice", 500)), meal("2026-12-06", ("Dal", 220)))
    for d in ("05", "06"):
        choose(person, batch, "food_entry", f"2026-12-{d}")
    import_parts.run_until_idle()
    accept(person, batch)
    import_parts.run_until_idle()
    assert foods(person) == [("Rice", 500), ("Dal", 220)]
    monkeypatch.setattr(import_parts, "UNDO_PART", 2)  # one group (2 items) a part
    stop(person, batch)
    import_parts.run_once()
    assert foods(person) == [("Soup", 300), ("Dal", 220)] and the_run(person, batch)["undo_group"] == 1
    import_parts.run_once()
    assert foods(person) == [("Soup", 300), ("Soup", 300)]
    import_parts.run_until_idle()
    assert the_run(person, batch)["state"] == "stopped" and status(person, batch) == "undone"
    assert undone_counts(person, batch) == (4, 0, 0, 0)


def test_undo_takes_a_group_back_in_one_part(person, monkeypatch):
    hand_food(person, "2026-12-05", "Soup", 300)
    batch = planned(person, meal("2026-12-05", ("Rice", 500), ("Dal", 220), ("Tea", 40)),
                    meal("2026-12-06", ("Egg", 80)))
    choose(person, batch, "food_entry", "2026-12-05")
    import_parts.run_until_idle()
    accept(person, batch)
    import_parts.run_until_idle()
    monkeypatch.setattr(import_parts, "UNDO_PART", 1)
    stop(person, batch)
    import_parts.run_once()  # the group's 3 written and 1 replaced, whole, past UNDO_PART
    assert foods(person, "2026-12-05") == [("Soup", 300)] and foods(person, "2026-12-06") == [("Egg", 80)]
    import_parts.run_until_idle()
    assert foods(person) == [("Soup", 300)]
    assert [m[2] for m in undo_marks(person, batch)] == ["reverted"] * 5


def test_undo_keeps_measurement_kinds_apart(person):
    from app import services
    ok(services.log_measurement(person, {"date": "2026-12-05", "kind": "waist", "value": 90, "unit": "cm"}, "web"))
    batch = planned(person, waist("2026-12-05", 85),
                    {"kind": "measurement", "date": "2026-12-05", "measurement_kind": "hips", "value": 99})
    choose(person, batch, "measurement", "2026-12-05", measure="waist")
    import_parts.run_until_idle()
    accept(person, batch)
    import_parts.run_until_idle()
    assert sorted(measures(person)) == [("hips", 99.0), ("waist", 85.0)]
    with db.new_session() as s:
        model = import_store.destinations()["measurement"]
        hips = s.scalar(select(model.id).where(model.user_id == person, model.kind == "hips",
                                               model.deleted_at.is_(None)))
    ok(services.edit_entry(person, "measurement", hips, {"value": 98, "revision": 1}, "web"))
    stop(person, batch)
    import_parts.run_until_idle()
    # the person's hips edit is kept; it stands in for no waist: the person's own waist comes back
    assert sorted(measures(person)) == [("hips", 98.0), ("waist", 90.0)]
    assert sorted(m[3] for m in undo_marks(person, batch) if m[2] == "kept") == ["changed"]


def test_replaced_later_by_publication_order(person):
    def batch_at(published, entry):
        with db.session_scope() as s:
            row = import_store.Batch(user_id=person, source_digest=str(entry), status="published", created_at=NOW,
                                     published_at=published, expires_at=NOW, **dict.fromkeys(import_store.COUNTS, 0))
            s.add(row)
            s.flush()
            s.add(import_store.Item(user_id=person, batch_id=row.id, namespace=None, source_id=None, part=0,
                                    occurrence=1, content="x", outcome="updated", kind="food_entry", entry_id=entry,
                                    revision=2, prior_revision=1))
            return row.id
    earlier_id = batch_at(NOW, 7)  # the lower id, published later
    later_id = batch_at(NOW - timedelta(hours=1), 8)  # the higher id, published first
    with db.new_session() as s:
        first = import_parts._batch_row(s, person, later_id)
        second = import_parts._batch_row(s, person, earlier_id)
        assert import_undo._replaced_later(s, first) == {("food_entry", 7)}
        assert import_undo._replaced_later(s, second) == set()


def test_old_for_undo_counts_from_done_frozen_at_the_stop(person, clock):
    batch = written(person, weigh("2026-12-01", 80))
    clock[0] = NOW + timedelta(days=common.VERSION_DAYS)
    stop(person, batch)
    clock[0] = NOW + timedelta(days=common.VERSION_DAYS + 5)  # the stop froze it: later time changes nothing
    import_parts.run_until_idle()
    assert undo_marks(person, batch) == [("bodyweight", "written", "expired", None)]
    assert status(person, batch) == "published" and count(store.Weight, person) == 1
    clock[0] = NOW
    young = written(person, weigh("2026-12-02", 80))
    clock[0] = NOW + timedelta(days=common.VERSION_DAYS) - timedelta(seconds=1)
    stop(person, young)
    import_parts.run_until_idle()
    assert undo_marks(person, young) == [("bodyweight", "written", "reverted", None)]
    assert status(person, young) == "undone"


def test_a_run_stopped_before_it_was_done_is_never_old(person, monkeypatch, clock):
    from app.services import imports
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 1)
    batch = checked(person, weigh("2026-12-01", 80), weigh("2026-12-02", 80))
    accept(person, batch)
    import_parts.run_until_idle()
    clock[0] = NOW + timedelta(days=common.VERSION_DAYS + 1)
    stop(person, batch)
    import_parts.run_until_idle()
    assert [m[2] for m in undo_marks(person, batch)] == ["reverted"] and live(store.Weight, person) == 0
