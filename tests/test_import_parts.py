"""P6, package A (the engine): an import written in parts. A file the person mapped and said yes to is accepted whole;
the runner writes its plan a part at a time after the request that accepted it (app/services/import_parts.py). The
runner is advanced only by run_once or run_until_idle here; no thread runs unless a test starts one and closes it.
Synthetic data only; SQLite files of the test's own; no network; the clock is frozen at the neighbours' NOW."""


def small_yes_answers(uid: int) -> list:
    """Small chat imports, each previewed, said yes to and sent again, as the person's assistant sends them: every
    answer in order, its token and its end replaced by a mark. The golden (tests/fixtures/import_parts_small_golden.json)
    holds these answers as the tree before P6 gave them. Self-contained: the recorder reads this function's text."""
    import json as _json

    from app import services as _services

    units = {"weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}
    answers = []

    def norm(out):
        text = _json.dumps(out, sort_keys=True, default=str)
        out = _json.loads(text)
        if isinstance(out, dict):
            for key in ("token", "expires_at", "proposal"):
                if out.get(key) is not None:
                    out[key] = f"<{key}>"
        return out

    def send(rows, **extra):
        shown = _services.import_entries(uid, {"rows": rows, "dry_run": True, **units, **extra}, "claude")
        answers.append(norm(shown))
        if "token" not in shown:
            return
        sent = {"rows": rows, "dry_run": False, "token": shown["token"], **units, **extra}
        answers.append(norm(_services.import_entries(uid, sent, "claude")))
        answers.append(norm(_services.import_entries(uid, sent, "claude")))  # the same token again

    weigh = [{"kind": "bodyweight", "date": "2026-12-01", "weight": 80.4},
             {"kind": "bodyweight", "date": "2026-12-02", "weight": "80.2"}]
    waist = [{"kind": "measurement", "date": "2026-12-01", "measurement_kind": "waist", "value": 84.5}]
    lifted = [{"kind": "lift_session", "date": "2026-12-03", "notes": "Easy",
               "sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5, "times": 3},
                        {"exercise": "Bench Press", "weight": 70, "reps": 8}]}]
    ate = [{"kind": "food_entry", "date": "2026-12-03",
            "entries": [{"description": "Rice", "kcal": 500, "meal": "lunch"},
                        {"description": "Dal", "kcal": 220, "meal": "lunch", "protein_g": 12}]},
           {"kind": "food_entry", "date": "2026-12-04",
            "entries": [{"description": "Toast", "kcal": 180, "meal": "breakfast"},
                        {"description": "Bad", "kcal": "lots", "meal": "breakfast"},
                        {"description": "Egg", "kcal": 80, "meal": "breakfast"}]}]
    ran = [{"kind": "cardio_entry", "date": "2026-12-05", "exercise": "Outdoor Run", "minutes": 30, "distance": 5}]
    send(weigh + waist + lifted + ate + ran)
    send(weigh + waist + lifted + ate + ran)  # all of it already there
    sourced = [{"kind": "cardio_entry", "date": "2026-12-06", "exercise": "Outdoor Run", "minutes": 40,
                "distance": 7, "source": {"id": "run-1"}},
               {"kind": "lift_session", "date": "2026-12-06", "source": {"id": "lift-1"},
                "sets": [{"exercise": "Deadlift", "weight": 140, "reps": 3}]}]
    send(sourced, source="hevy")
    changed = [dict(sourced[0], minutes=45)]
    send(changed, source="hevy")  # the same source id with other content: changed, never written
    held = [{"kind": "food_entry", "date": "2026-12-03",
             "entries": [{"description": "Soup", "kcal": 300, "meal": "dinner"}]},
            {"kind": "bodyweight", "date": "2026-12-01", "weight": 81}]
    send(held)  # days Spotter already holds
    no_token = {"rows": [{"kind": "bodyweight", "date": "2026-12-07", "weight": 79.9}], "dry_run": False, **units}
    answers.append(norm(_services.import_entries(uid, no_token, "claude")))
    send([{"kind": "bodyweight", "date": "2026-12-08", "weight": 79.5},
          {"kind": "nonsense", "date": "2026-12-08"}])
    return answers


# ---------------------------------------------------------------- helpers

import json
import random
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError

from app import db, fitness_store, import_store, services
from app import weight_store as store
from app.models import Exercise
from app.services import common, consent, exercises_own, import_parts, imports, weight
from tests.test_rebirth_import_batch import asked, count, lifts, live, mcp, preview, run, waist, weigh, write
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

GOLDEN = Path(__file__).parent / "fixtures" / "import_parts_small_golden.json"
UNITS = {"weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}


def planned(uid, *rows, source=None, by="web") -> int:
    """A send stored for the runner's check, as the page stores one past the small path (6.1): the batch with its
    page details, its rows in import_rows and its run checking. The batch's id."""
    rows = list(rows)
    units, _ = imports._units(UNITS)
    with db.session_scope() as s:
        common.lock_user(s, uid)
        now = db.utcnow()
        batch = import_store.Batch(user_id=uid, namespace=source, source_digest=imports._digest(rows, units, source),
                                   status="staged", created_at=now, expires_at=now + timedelta(hours=24),
                                   **dict.fromkeys(import_store.COUNTS, 0))
        s.add(batch)
        s.flush()
        batch.page = json.dumps({"units": units, "source": source, "left_out": []}, separators=(",", ":"),
                                sort_keys=True)
        import_parts.put_rows(s, uid, batch.id, rows)
        s.add(import_store.Run(user_id=uid, batch_id=batch.id, state="checking", by=by, rows_total=len(rows),
                               created_at=now, updated_at=now))
        return batch.id


def choose(uid, batch, kind, day, choice="file", measure=None):
    """The page's choice for a held day: "file" takes the file's entries in place of the person's."""
    with db.session_scope() as s:
        s.add(import_store.Choice(user_id=uid, batch_id=batch, kind=kind, measure=measure,
                                  from_date=date.fromisoformat(day), to_date=date.fromisoformat(day), choice=choice,
                                  created_at=db.utcnow()))


def the_run(uid, batch) -> dict:
    with db.new_session() as s:
        row = s.scalar(select(import_store.Run).where(import_store.Run.user_id == uid,
                                                      import_store.Run.batch_id == batch))
        return None if row is None else {c.name: getattr(row, c.name) for c in import_store.runs.c}


def the_parts(uid, batch) -> list[tuple]:
    with db.new_session() as s:
        return [(p.number, p.state, p.reason, p.entries) for p in s.scalars(
            select(import_store.Part).where(import_store.Part.user_id == uid, import_store.Part.batch_id == batch)
            .order_by(import_store.Part.number))]


def accept(uid, batch, version=None, by="web"):
    """The yes, as the page's confirm calls it, under the account and the batch: the receipt."""
    with db.session_scope() as s:
        user = common.lock_user(s, uid)
        row = import_parts._batch_row(s, uid, batch, lock=True)
        run_row = import_parts._run_row(s, uid, batch, lock=True)
        return import_parts.accept(s, user, row, run_row.plan_version if version is None else version, by)


def stop(uid, batch):
    from app.services import import_undo
    with db.session_scope() as s:
        user = common.lock_user(s, uid)
        row = import_parts._batch_row(s, uid, batch, lock=True)
        return import_parts.stop(s, user, row, import_undo._code(row), "web")


def checked(uid, *rows, **extra) -> int:
    batch = planned(uid, *rows, **extra)
    import_parts.run_until_idle()
    assert the_run(uid, batch)["state"] == "ready", the_run(uid, batch)
    return batch


def written(uid, *rows, **extra) -> int:
    batch = checked(uid, *rows, **extra)
    assert accept(uid, batch).accepted
    import_parts.run_until_idle()
    return batch


def item_rows(uid, batch=None) -> list:
    with db.new_session() as s:
        query = select(import_store.Item).where(import_store.Item.user_id == uid)
        if batch is not None:
            query = query.where(import_store.Item.batch_id == batch)
        return [{c.name: getattr(i, c.name) for c in import_store.items.c}
                for i in s.scalars(query.order_by(import_store.Item.id))]


def status(uid, batch) -> str:
    with db.new_session() as s:
        return import_parts._batch_row(s, uid, batch).status


def foods(uid, on=None) -> list:
    with db.new_session() as s:
        model = import_store.destinations()["food_entry"]
        query = select(model).where(model.user_id == uid, model.deleted_at.is_(None))
        if on is not None:
            query = query.where(model.date == date.fromisoformat(on))
        return [(r.description, r.kcal) for r in s.scalars(query.order_by(model.id))]


def hand_food(uid, on, description="Soup", kcal=300):
    return ok(services.log_food(uid, {"date": on, "entries": [{"description": description, "kcal": kcal,
                                                                "meal": "dinner"}]}, "web"))


def meal(on, *pairs):
    return {"kind": "food_entry", "date": on,
            "entries": [{"description": d, "kcal": k, "meal": "lunch"} for d, k in pairs]}


@pytest.fixture
def clock(switched):
    return switched[1]


@pytest.fixture(autouse=True)
def fresh_runner_memory():
    """The runner's process memory (fair turns, the settle step's last run) starts empty for each test."""
    import_parts._turns.clear()
    import_parts._settled_at = None
    yield
    import_parts._turns.clear()
    import_parts._settled_at = None


# ---------------------------------------------------------------- today's path stays as it was

def test_small_yes_answers_equal_golden(person):
    assert small_yes_answers(person) == json.loads(GOLDEN.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- the plan and the yes

def test_plan_built_at_preview_accepted_by_version(person):
    batch = checked(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80.2), weigh("2026-12-12", 80.1))
    shown = the_run(person, batch)
    assert shown["plan_version"] == 1 and shown["accepted_version"] is None and shown["entries_total"] == 3
    assert the_parts(person, batch) == [(1, "todo", None, 3)]
    with db.new_session() as s:
        pend = [json.loads(p.payload) for p in s.execute(select(store.pending).where(store.pending.c.user_id == person))]
        row = import_parts._batch_row(s, person, batch)
        assert row.proposal is not None and row.ready == 3
    assert pend == [{"operation": "import", "batch": batch, "digest": row.source_digest, "plan": 1}]
    assert json.loads(shown["preview"])["version"] == row.proposal
    receipt = accept(person, batch, 1)
    assert receipt.accepted and receipt.state == "writing" and receipt.entries == 3 and receipt.written == 0
    assert count(store.Weight, person) == 0  # nothing written in the request
    import_parts.run_until_idle()
    assert count(store.Weight, person) == 3 and status(person, batch) == "published"
    done = the_run(person, batch)
    assert done["state"] == "done" and done["entries_written"] == 3 and done["parts_done"] == 1
    assert done["done_at"] == NOW and done["claimed_by"] is None


def test_accept_after_midnight_a_new_weigh_in_or_an_edit_needs_no_second_yes(person, clock):
    hand_food(person, "2026-12-01")
    batch = checked(person, meal("2026-12-10", ("Rice", 500)), weigh("2026-12-11", 80))
    clock[0] = NOW + timedelta(hours=13)  # past midnight: another day for the person
    assert "error" not in services.log_bodyweight(person, {"kg": 80.5, "date": "2026-12-05"}, "web")
    with db.new_session() as s:
        first = s.scalar(select(import_store.destinations()["food_entry"].id).where(
            import_store.destinations()["food_entry"].user_id == person))
    ok(services.edit_entry(person, "food_entry", first, {"kcal": 320, "revision": 1}, "web"))
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    assert the_run(person, batch)["state"] == "done" and foods(person, "2026-12-10") == [("Rice", 500)]


def test_an_old_version_is_refused_and_writes_nothing(person):
    batch = checked(person, weigh("2026-12-10", 80))
    for version in (0, 2):
        receipt = accept(person, batch, version)
        assert not receipt.accepted and receipt.error == "preview_changed"
    assert the_run(person, batch)["state"] == "ready" and status(person, batch) == "staged"
    import_parts.run_until_idle()
    assert count(store.Weight, person) == 0


def test_accepted_batch_never_staged_again(person):
    batch = checked(person, weigh("2026-12-10", 80))
    assert accept(person, batch).accepted
    again = accept(person, batch)
    assert not again.accepted and again.error == "already_done"
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(import_store.Rows).where(
            import_store.Rows.user_id == person)) == 0  # its rows go at the yes
    import_parts.run_until_idle()
    assert status(person, batch) == "published" and the_run(person, batch)["plan_version"] == 1


def test_large_yes_answers_at_once_and_writes_nothing(person, monkeypatch):
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 2)
    rows = (weigh("2026-12-10", 80), weigh("2026-12-11", 80.2), weigh("2026-12-12", 80.1))
    shown = ok(preview(person, *rows))
    assert shown["within_import_limit"] is False and "writes what fits now" in shown["note"]
    out = ok(write(person, shown["token"], *rows))
    assert out["accepted"] is True and out["dry_run"] is False and out["token"] is None
    assert out["batch"]["status"] == "published" and "3 entries" in out["summary"]
    assert count(store.Weight, person) == 0 and item_rows(person) == []
    again = write(person, shown["token"], *rows)  # the same token while it is written
    assert again["error"] == "already_done" and "0 of 3" in again["message"]
    import_parts.run_until_idle()
    assert count(store.Weight, person) == 2  # what fits now; the rest waits for the window
    assert the_run(person, out["batch"]["id"])["state"] == "waiting"


def test_parts_finish_with_one_item_per_entry(person, monkeypatch):
    monkeypatch.setattr(import_parts, "PART_ENTRIES", 3)
    rows = [meal(f"2026-12-{d:02d}", ("Rice", 500), ("Dal", 220)) for d in range(1, 8)]
    batch = written(person, *rows, weigh("2026-12-09", 80))
    assert [p[1] for p in the_parts(person, batch)] == ["done"] * len(the_parts(person, batch))
    assert len(the_parts(person, batch)) > 1
    found = item_rows(person, batch)
    assert len(found) == 15 == len({(i["position"], i["ordinal"]) for i in found})
    assert len({i["entry_id"] for i in found if i["kind"] == "food_entry"}) == 14
    assert the_run(person, batch)["entries_written"] == 15


def test_keys_keep_file_ordinals_past_a_refused_food(person):
    row = {"kind": "food_entry", "date": "2026-12-04",
           "entries": [{"description": "Toast", "kcal": 180, "meal": "breakfast"},
                       {"description": "Bad", "kcal": "lots", "meal": "breakfast"},
                       {"description": "Egg", "kcal": 80, "meal": "breakfast"}]}
    batch = written(person, weigh("2026-12-03", 80), row)
    assert [(i["position"], i["ordinal"], i["part"]) for i in item_rows(person, batch)] == [(1, 0, 0), (2, 1, 0),
                                                                                           (2, 3, 1)]


def test_crash_after_insert_rolls_back_and_resumes(person, monkeypatch, clock):
    batch = checked(person, weigh("2026-12-10", 80), meal("2026-12-11", ("Rice", 500)))
    assert accept(person, batch).accepted
    real = imports._insert
    calls = []

    def crash(s, table, rows, serial=False):
        real(s, table, rows, serial)
        if table is import_store.items:
            calls.append(1)
            raise RuntimeError("after the items")
    monkeypatch.setattr(imports, "_insert", crash)
    import_parts.run_once()
    monkeypatch.setattr(imports, "_insert", real)
    assert calls == [1] and count(store.Weight, person) == 0 and item_rows(person) == []
    failed = the_run(person, batch)
    assert failed["attempts"] == 1 and failed["last_error"] == "RuntimeError"
    assert failed["next_attempt_at"] == NOW + timedelta(minutes=1) and failed["state"] == "writing"
    assert not import_parts.run_once()  # not due yet
    clock[0] = NOW + timedelta(minutes=1)
    import_parts.run_until_idle()
    assert count(store.Weight, person) == 1 and len(item_rows(person)) == 2
    assert the_run(person, batch)["state"] == "done" and the_run(person, batch)["attempts"] == 0


def test_part_done_is_never_written_twice(person):
    batch = written(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80.2))
    with db.session_scope() as s:  # a runner that never saw the end: the run looks unfinished again
        s.execute(update(import_store.runs).where(import_store.runs.c.batch_id == batch).values(state="writing",
                                                                                              done_at=None))
    import_parts.run_until_idle()
    assert count(store.Weight, person) == 2 and len(item_rows(person)) == 2
    assert the_run(person, batch)["state"] == "done"


def test_unique_violation_reads_the_part_before_done(person, monkeypatch):
    batch = checked(person, weigh("2026-12-10", 80))
    assert accept(person, batch).accepted

    def clash(*_args):
        raise IntegrityError("INSERT INTO import_item", {}, Exception("unique"))
    monkeypatch.setattr(import_parts, "_write_payload", clash)
    import_parts.run_once()  # the part is still todo: a failure like any other
    assert the_run(person, batch)["attempts"] == 1
    generation = the_run(person, batch)["generation"]
    with db.session_scope() as s:  # another writer finished the part
        s.execute(update(import_store.parts).where(import_store.parts.c.batch_id == batch).values(state="done"))
        s.execute(update(import_store.runs).where(import_store.runs.c.batch_id == batch).values(
            claimed_by="other", claim_until=NOW + timedelta(minutes=2)))
        part = s.scalar(select(import_store.Part.id).where(import_store.Part.batch_id == batch))
    assert import_parts._after_unique(person, batch, generation, part) is True
    after = the_run(person, batch)
    assert after["attempts"] == 1 and after["claimed_by"] is None and after["claim_until"] is None


def test_day_keys_and_groups_never_split(person, monkeypatch):
    monkeypatch.setattr(import_parts, "PART_ENTRIES", 2)
    rows = [meal("2026-12-05", ("Rice", 500), ("Dal", 220), ("Roti", 120)), meal("2026-12-05", ("Tea", 40)),
            run("2026-12-05"), run("2026-12-05", 45), weigh("2026-12-05", 80), waist("2026-12-05", 82),
            {"kind": "measurement", "date": "2026-12-05", "measurement_kind": "hips", "value": 98}]
    batch = checked(person, *rows)
    with db.new_session() as s:
        payloads = [json.loads(p) for p in s.scalars(select(import_store.Part.payload).where(
            import_store.Part.batch_id == batch).order_by(import_store.Part.number))]
    keys = [(d["kind"], d["date"], d["part"]) for p in payloads for d in p["days"]]
    assert len(keys) == len(set(keys)) == 5  # food, cardio, weigh-in, waist, hips: each in one part only
    food_part = next(p for p in payloads if any(d["kind"] == "food_entry" for d in p["days"]))
    assert sum(len(u["values"]["entries"]) for u in food_part["units"] if u["kind"] == "food_entry") == 4


def test_cardio_estimate_frozen_without_replaced_weigh_ins(person):
    assert "error" not in services.log_bodyweight(person, {"kg": 70, "date": "2026-12-09"}, "web")
    batch = planned(person, weigh("2026-12-09", 71), run("2026-12-12"))
    choose(person, batch, "bodyweight", "2026-12-09")  # the file's weigh-in in place of the person's
    import_parts.run_until_idle()
    assert "error" not in services.log_bodyweight(person, {"kg": 72, "date": "2026-12-16"}, "web")  # after the plan
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    with db.new_session() as s:
        model = import_store.destinations()["cardio_entry"]
        ran = s.scalar(select(model).where(model.user_id == person))
    assert ran.estimate_weight_kg == 71 and ran.estimated_kcal is not None


def test_zone_frozen_at_plan(person):
    batch = checked(person, lifts("2026-12-10"), meal("2026-12-10", ("Rice", 500)))
    ok(services.update_settings(person, {"time_zone": "Asia/Kolkata"}, "web"))
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    with db.new_session() as s:
        for kind in ("lift_session", "food_entry"):
            model = import_store.destinations()[kind]
            assert s.scalar(select(model.zone).where(model.user_id == person)) == "UTC"
    assert the_run(person, batch)["zone"] == "UTC"


def test_window_waits_one_second_past_expiry_never_refuses(person, monkeypatch, clock):
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 2)
    batch = checked(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80.2), weigh("2026-12-12", 80.1))
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    waiting = the_run(person, batch)
    assert waiting["state"] == "waiting" and count(store.Weight, person) == 2
    assert waiting["next_attempt_at"] == NOW + timedelta(hours=24, seconds=1)
    clock[0] = NOW + timedelta(hours=24)  # the counted rows leave at 24 hours: not yet
    assert not import_parts.run_once()
    clock[0] = NOW + timedelta(hours=24, seconds=1)
    import_parts.run_until_idle()
    assert count(store.Weight, person) == 3 and the_run(person, batch)["state"] == "done"


def test_erased_times_still_count_in_the_runner(person, monkeypatch):
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 3)
    batch = checked(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80.2))
    assert accept(person, batch).accepted
    admission = common.Admission(10, 1.0)
    admission.carry("import", person, [NOW - timedelta(hours=1)] * 2, NOW - timedelta(hours=24))
    token = common.ADMISSION.set(admission)
    try:
        import_parts.run_until_idle()
    finally:
        common.ADMISSION.reset(token)
    waiting = the_run(person, batch)
    assert waiting["state"] == "waiting" and count(store.Weight, person) == 0
    assert waiting["next_attempt_at"] == NOW + timedelta(hours=23, seconds=1)


# ---------------------------------------------------------------- drift between the plan and the write (6.4 steps 7 to 8b)

def entry_id(uid, kind, on=None):
    with db.new_session() as s:
        model = import_store.destinations()[kind]
        query = select(model.id).where(model.user_id == uid)
        if on is not None:
            query = query.where(model.date == date.fromisoformat(on))
        return s.scalar(query.order_by(model.id))


def test_hand_edit_of_a_replaced_entry_sends_its_group_to_review(person):
    hand_food(person, "2026-12-05", "Soup", 300)
    batch = planned(person, meal("2026-12-05", ("Rice", 500)), meal("2026-12-06", ("Dal", 220)))
    choose(person, batch, "food_entry", "2026-12-05")
    import_parts.run_until_idle()
    soup = entry_id(person, "food_entry", "2026-12-05")
    ok(services.edit_entry(person, "food_entry", soup, {"kcal": 310, "revision": 1}, "web"))
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    assert foods(person, "2026-12-05") == [("Soup", 310)]  # nothing of that day deleted or written
    assert foods(person, "2026-12-06") == [("Dal", 220)]
    assert [p[1:] for p in the_parts(person, batch)] == [("done", None, 1), ("review", "changed", 1)]
    assert the_run(person, batch)["review_parts"] == 1 and the_run(person, batch)["state"] == "done"


def test_hand_logged_entry_on_a_planned_empty_day_goes_to_review(person):
    batch = checked(person, meal("2026-12-05", ("Rice", 500)), meal("2026-12-06", ("Dal", 220)))
    hand_food(person, "2026-12-05", "Soup", 300)
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    assert foods(person, "2026-12-05") == [("Soup", 300)]
    assert [p[1:3] for p in the_parts(person, batch)] == [("done", None), ("review", "changed")]


def squat(on, kg=90, exercise="Back Squat", reps=5):
    return {"kind": "lift_session", "date": on, "sets": [{"exercise": exercise, "weight": kg, "reps": reps}]}


def hand_lift(uid, on, kg=90):
    return ok(services.log_lifts(uid, {"date": on, "sets": [{"exercise": "Back Squat", "weight_kg": kg,
                                                             "reps": 5}]}, "web"))


def sessions(uid) -> int:
    return live(import_store.destinations()["lift_session"], uid)


def test_matched_entry_is_no_drift(person):
    hand_lift(person, "2026-12-05")
    batch = planned(person, squat("2026-12-05"), squat("2026-12-05", 140, "Deadlift", 3))
    choose(person, batch, "lift_session", "2026-12-05", "both")  # the file's beside the person's: the squat matches
    import_parts.run_until_idle()
    with db.new_session() as s:
        payload = json.loads(s.scalar(select(import_store.Part.payload).where(import_store.Part.batch_id == batch)))
    assert len(payload["days"][0]["seen"]) == 1 and len(payload["units"]) == 1  # the matched entry is seen only
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    assert sessions(person) == 2 and [p[1:3] for p in the_parts(person, batch)] == [("done", None)]
    assert [(i["position"], i["grp"]) for i in item_rows(person, batch)] == [(2, 1)]


def test_revision_without_updated_at_is_drift(person):
    hand_lift(person, "2026-12-05")
    batch = planned(person, squat("2026-12-05", 140, "Deadlift", 3), weigh("2026-12-06", 80))
    choose(person, batch, "lift_session", "2026-12-05", "both")
    import_parts.run_until_idle()
    with db.session_scope() as s:  # a revision moved with no change to updated_at, as entries.remove moves one
        model = import_store.destinations()["lift_session"]
        row = s.scalar(select(model).where(model.user_id == person))
        before = row.updated_at
        fitness_store.turn(row)
        s.flush()
        assert row.updated_at == before and row.revision == 2
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    assert [p[1:3] for p in the_parts(person, batch)] == [("done", None), ("review", "changed")]
    assert sessions(person) == 1 and count(store.Weight, person) == 1


def two_ready(uid, first_rows, second_rows, **extra):
    """Two batches checked before either is accepted (ready is not unfinished: neither waits for the other)."""
    first = checked(uid, *first_rows, **extra)
    second = checked(uid, *second_rows, **extra)
    return first, second


def test_an_edit_of_an_entry_another_import_wrote_is_changed_not_earlier_import(person):
    shown = ok(preview(person, meal("2026-12-05", ("Rice", 500))))
    ok(write(person, shown["token"], meal("2026-12-05", ("Rice", 500))))
    batch = planned(person, meal("2026-12-05", ("Dal", 220)))
    choose(person, batch, "food_entry", "2026-12-05")  # the file's in place of the earlier import's Rice
    import_parts.run_until_idle()
    ok(services.edit_entry(person, "food_entry", entry_id(person, "food_entry"), {"kcal": 480, "revision": 1}, "web"))
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    assert [p[1:3] for p in the_parts(person, batch)] == [("done", None), ("review", "changed")]
    assert foods(person) == [("Rice", 480)]


def test_earlier_import_reason(person):
    first, second = two_ready(person, [meal("2026-12-05", ("Rice", 500))], [meal("2026-12-05", ("Dal", 220))])
    assert accept(person, first).accepted and accept(person, second).state == "queued"
    import_parts.run_until_idle()
    # the part keeps what it wrote (nothing here); the day moved to a review part of its own
    assert [p[1:] for p in the_parts(person, second)] == [("done", None, 0), ("review", "earlier_import", 1)]
    assert foods(person, "2026-12-05") == [("Rice", 500)]


def test_review_settles_keep_yours_after_30_days(person, clock):
    first, second = two_ready(person, [meal("2026-12-05", ("Rice", 500)), meal("2026-12-07", ("Egg", 80))],
                              [meal("2026-12-05", ("Dal", 220)), meal("2026-12-07", ("Tea", 40))])
    accept(person, first)
    accept(person, second)
    import_parts.run_until_idle()
    review = [p for p in the_parts(person, second) if p[1] == "review"]
    assert len(review) == 2 and the_run(person, second)["review_parts"] == 2
    with db.session_scope() as s:
        user = common.lock_user(s, person)
        receipt = import_parts.keep_yours(s, user, import_parts._batch_row(s, person, second, lock=True),
                                          review[0][0])
        assert receipt.error is None
    assert the_run(person, second)["review_parts"] == 1
    clock[0] = NOW + timedelta(days=30) - timedelta(seconds=1)
    import_parts.run_until_idle()
    assert [p[1] for p in the_parts(person, second)].count("review") == 1
    clock[0] = NOW + timedelta(days=30)
    import_parts._settled_at = None  # the settle step runs at most once a minute: the rule, not the pace, here
    import_parts.run_until_idle()
    assert [p[1:3] for p in the_parts(person, second)] == [("done", None), ("kept", "earlier_import"),
                                                           ("kept", "earlier_import")]
    assert the_run(person, second)["review_parts"] == 0
    with db.new_session() as s:
        assert import_parts.reserved(s, person) == set()


def own_lift(uid, name="Tyre Flip Drill") -> int:
    return ok(exercises_own.create(uid, name, by="web"))["exercise"]["id"]


def test_reserved_exercise_cannot_be_deleted_or_merged(person):
    mine = own_lift(person)
    batch = checked(person, {"kind": "lift_session", "date": "2026-12-10",
                             "sets": [{"exercise": "Tyre Flip Drill", "weight": 40, "reps": 10}]})
    with db.new_session() as s:
        assert import_parts.reserved(s, person) == {mine}
    merged = exercises_own.merge_into(person, mine, "Back Squat", by="web")
    assert merged["error"] == "in_use" and "still being written" in merged["message"]
    hidden = ok(exercises_own.hide(person, mine, by="web"))
    assert "deleted" not in hidden["exercise"] and "hidden" in hidden["summary"]
    with db.new_session() as s:
        assert s.get(Exercise, mine).retired is True  # hidden, never deleted
    assert accept(person, batch).error == "changed"  # what the plan rests on changed: checked again


def test_second_import_checks_after_the_first_is_done(person):
    first = checked(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80.2))
    assert accept(person, first).accepted
    second = planned(person, weigh("2026-12-12", 80.1))
    with db.new_session() as s:
        assert [(d.batch_id, d.state) for d in import_parts._due(s, NOW)] == [(first, "writing")]
    import_parts.run_until_idle()
    assert the_run(person, first)["state"] == "done" and the_run(person, second)["state"] == "ready"


def test_chat_yes_behind_a_run_is_queued(person, monkeypatch, clock):
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 1)
    first = checked(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80.2))
    assert accept(person, first).accepted
    import_parts.run_until_idle()
    assert the_run(person, first)["state"] == "waiting"
    rows = (meal("2026-12-12", ("Rice", 500)),)
    shown = ok(preview(person, *rows))
    out = ok(write(person, shown["token"], *rows))
    second = out["batch"]["id"]
    assert out["accepted"] is True and the_run(person, second)["state"] == "queued"
    clock[0] = NOW + timedelta(hours=24, seconds=1)
    import_parts.run_until_idle()
    assert the_run(person, first)["state"] == "done" and the_run(person, second)["state"] == "waiting"
    clock[0] = NOW + timedelta(hours=48, seconds=2)
    import_parts.run_until_idle()
    assert the_run(person, second)["state"] == "done" and foods(person) == [("Rice", 500)]


# ---------------------------------------------------------------- erasure, consent, generations, turns, failures

def test_erasure_between_parts_leaves_nothing_and_the_run_ends(person, monkeypatch):
    from app.services import account
    monkeypatch.setattr(import_parts, "PART_ENTRIES", 1)
    batch = checked(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80.2))
    assert accept(person, batch).accepted
    import_parts.run_once()
    assert count(store.Weight, person) == 1
    ok(account.purge(person))
    import_parts.run_until_idle()
    assert count(store.Weight, person) == 0 and the_run(person, batch) is None
    with db.new_session() as s:
        for table in (import_store.parts, import_store.row_chunks, import_store.run_exercises, import_store.items):
            assert s.scalar(select(func.count()).select_from(table).where(table.c.user_id == person)) == 0


def test_consent_off_pauses_and_resumes(person, clock):
    batch = checked(person, weigh("2026-12-10", 80))
    assert accept(person, batch).accepted
    ok(consent.take_back(person, "health"))
    import_parts.run_until_idle()
    paused = the_run(person, batch)
    assert paused["state"] == "paused" and paused["reason"] == "account"
    assert paused["next_attempt_at"] == NOW + timedelta(minutes=15) and count(store.Weight, person) == 0
    ok(consent.agree(person, ["health"]))
    clock[0] = NOW + timedelta(minutes=15)
    import_parts.run_until_idle()
    done = the_run(person, batch)
    assert done["state"] == "done" and done["reason"] is None and count(store.Weight, person) == 1


def test_stale_generation_changes_nothing(person):
    batch = checked(person, weigh("2026-12-10", 80))
    assert accept(person, batch).accepted
    before = the_run(person, batch)
    import_parts._write(person, batch, before["generation"] - 1, NOW)
    import_parts._undo(person, batch, before["generation"] - 1, NOW)
    import_parts._check(person, batch, before["generation"] - 1, NOW)
    assert the_run(person, batch) == before and count(store.Weight, person) == 0


def test_fair_turns_alternate_accounts(switched, make_user, monkeypatch):
    monkeypatch.setattr(import_parts, "PART_ENTRIES", 1)
    first, second = make_user(time_zone="UTC").id, make_user(time_zone="UTC").id
    a = checked(first, *[weigh(f"2026-12-1{d}", 80) for d in range(3)])
    b = checked(second, *[weigh(f"2026-12-1{d}", 80) for d in range(3)])
    accept(first, a)
    accept(second, b)
    turns = []
    real = import_parts._write
    monkeypatch.setattr(import_parts, "_write", lambda uid, *rest: (turns.append(uid), real(uid, *rest)))
    import_parts.run_until_idle()
    assert turns[:6] == [first, second] * 3 or turns[:6] == [second, first] * 3


def test_backoff_and_stuck_record_type_only(person, monkeypatch, clock):
    batch = checked(person, weigh("2026-12-10", 80))
    assert accept(person, batch).accepted

    def broken(*_args):
        raise ValueError("the person's private text")
    monkeypatch.setattr(imports, "write_units", broken)
    at = NOW
    for attempt, minutes in enumerate((1, 5, 15, 60), start=1):
        clock[0] = at
        import_parts.run_once()
        failed = the_run(person, batch)
        assert failed["attempts"] == attempt and failed["state"] == "writing"
        assert failed["last_error"] == "ValueError" and failed["next_attempt_at"] == at + timedelta(minutes=minutes)
        at = failed["next_attempt_at"]
    clock[0] = at
    import_parts.run_once()
    stuck = the_run(person, batch)
    assert stuck["state"] == "paused" and stuck["reason"] == "stuck" and stuck["attempts"] == 5
    assert "private" not in json.dumps(stuck, default=str)
    with db.new_session() as s:
        assert s.scalar(select(import_store.Part.attempts).where(import_store.Part.batch_id == batch)) == 5
    clock[0] = at + timedelta(days=1)
    assert not import_parts.run_once()  # a stuck run is never taken again by the loop


class ScanHeld:
    """The held entries as the tree before P6 held them: one list, scanned in order (imports._Held before its index)."""

    def __init__(self):
        self.entries = []

    def add(self, on, part, match, entry_id, live, key=None, source=None):
        held = {"date": on, "part": part, "match": match, "id": entry_id, "used": False, "key": key, "live": live,
                "source": source}
        self.entries.append(held)
        return held

    def find_key(self, key, consume, origin=None):
        for held in self.entries:
            if held["key"] == key and not (consume and held["used"]) and not imports._other(held, origin):
                if consume:
                    held["used"] = True
                return held
        return None

    def take_id(self, entry_id):
        for held in self.entries:
            if held["id"] == entry_id:
                held["used"] = True

    def drop(self, entry_id):
        self.entries = [h for h in self.entries if h["id"] != entry_id or h.get("live")]

    def find(self, on, part, match, consume, origin=None):
        for held in self.entries:
            if held["date"] == on and held["part"] == part and held["match"] == match and not (
                    consume and held["used"]) and not imports._other(held, origin):
                if consume:
                    held["used"] = True
                return held
        return None

    def on_day(self, on, part):
        return [h for h in self.entries if h["date"] == on and h["part"] == part]


def test_held_index_decides_as_the_list_scan():
    rng = random.Random(20261221)
    for _ in range(200):
        index, scan = imports._Held("food_entry"), ScanHeld()
        days = [date(2026, 12, d) for d in range(1, 4)]
        ids = list(range(1, 15))
        for k in range(rng.randint(0, 25)):
            args = (rng.choice(days), rng.choice([None, 1]), rng.choice(["a", "b", "c"]),
                    rng.choice(ids + [None]), rng.random() < 0.6)
            key = rng.choice([None, "k1", "k2", "k3"])
            source = rng.choice([None, ("hevy", "1"), ("hevy", "2")])
            index.add(*args, key=key)["source"] = source
            scan.add(*args, key=key, source=source)

        def same(x, y):
            assert (x is None) == (y is None)
            if x is not None:
                assert index.entries.index(x) == scan.entries.index(y)
        for _ in range(30):
            op = rng.choice(["find", "find_key", "take_id", "drop", "on_day"])
            origin = rng.choice([None, ("hevy", "1"), ("hevy", "2")])
            consume = rng.random() < 0.5
            if op == "find":
                args = (rng.choice(days), rng.choice([None, 1]), rng.choice(["a", "b", "c"]), consume, origin)
                same(index.find(*args), scan.find(*args))
            elif op == "find_key":
                args = (rng.choice([None, "k1", "k2", "k3"]), consume, origin)
                same(index.find_key(*args), scan.find_key(*args))
            elif op == "take_id":
                entry = rng.choice(ids)
                index.take_id(entry)
                scan.take_id(entry)
            elif op == "drop":
                entry = rng.choice(ids)
                index.drop(entry)
                scan.drop(entry)
            else:
                on, part = rng.choice(days), rng.choice([None, 1])
                assert [index.entries.index(h) for h in index.on_day(on, part)] == [
                    scan.entries.index(h) for h in scan.on_day(on, part)]
            assert [(h["id"], h["used"], h["match"]) for h in index.entries] == [
                (h["id"], h["used"], h["match"]) for h in scan.entries]


def largest_in_list(statements) -> int:
    most = 0
    for text in statements:
        for found in re.finditer(r"\bIN \(([^()]*)\)", text):
            most = max(most, found.group(1).count("?") + found.group(1).count("%("))
    return most


def test_no_in_list_over_500(person, monkeypatch):
    monkeypatch.setattr(import_parts, "SMALL_ROWS", 0)
    first = NOW.date() - timedelta(days=700)  # 700 days: every date within the import's reach, IN lists past 500
    rows = [weigh((first + timedelta(days=d)).isoformat(), 80) for d in range(700)]
    rows += [meal((first + timedelta(days=d)).isoformat(), ("Rice", 500)) for d in range(700)]
    statements = []

    def seen(_conn, _cursor, statement, *_rest):
        statements.append(statement)
    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", seen)
    try:
        batch = written(person, *rows)
        written(person, *rows)  # all of it already there: every held look-up runs over 1,200 dates and keys
    finally:
        event.remove(engine, "before_cursor_execute", seen)
    assert the_run(person, batch)["entries_written"] == 1_400
    assert 0 < largest_in_list(statements) <= imports.IN_LIST == 500


# ---------------------------------------------------------------- the thread, the signal and the slot

def test_runner_thread_closes_and_joins_with_a_part_in_hand(person, monkeypatch):
    batch = checked(person, weigh("2026-12-10", 80))
    assert accept(person, batch).accepted
    started, real = threading.Event(), imports.write_units

    def slow(*args):
        started.set()
        time.sleep(0.5)
        return real(*args)
    monkeypatch.setattr(imports, "write_units", slow)
    runner = import_parts.start(common.Admission(10, 1.0))
    try:
        assert started.wait(10)
    finally:
        runner.close()
    assert not runner.thread.is_alive() and import_parts._current is None
    assert count(store.Weight, person) == 1 and the_run(person, batch)["state"] == "done"  # whole, not half


def test_wake_only_after_commit(switched):
    runner = import_parts.Runner(None)
    import_parts._current = runner
    try:
        with db.session_scope() as s:
            import_parts.wake(s)
            import_parts.wake(s)  # registered once
            s.execute(select(1))
            assert not runner.event.is_set()
        assert runner.event.is_set()
        runner.event.clear()
        with pytest.raises(RuntimeError):
            with db.session_scope() as s:
                import_parts.wake(s)
                raise RuntimeError("rolled back")
        assert not runner.event.is_set()
        import_parts.wake()
        assert runner.event.is_set()
    finally:
        import_parts._current = None


def test_runner_slot_leaves_two_call_slots():
    admission = common.Admission(4, 1.0)
    assert admission.runner_slot() and not admission.runner_slot()  # one slot, and nothing else runs
    admission.free_runner()
    admission.free_runner()  # given back once
    assert admission._all == 0
    assert admission._try(("web", 1)) and admission.runner_slot()  # 4 - (1 + 1) = 2 stay free
    admission.free_runner()
    assert admission._try(("web", 2)) and not admission.runner_slot()  # only 1 would stay free
    admission.free(("web", 2))
    admission.free(("web", 1))
    assert admission._all == 0


# ---------------------------------------------------------------- after the outside read

def test_a_source_written_by_an_earlier_import_on_another_day_goes_to_review(person):
    ran = {"kind": "cardio_entry", "exercise": "Outdoor Run", "minutes": 30, "distance": 5, "source": {"id": "r1"}}
    first, second = two_ready(person, [dict(ran, date="2026-12-05")], [dict(ran, date="2026-12-06")],
                              source="strava")
    accept(person, first)
    accept(person, second)
    import_parts.run_until_idle()
    assert [p[1:3] for p in the_parts(person, second)] == [("done", None), ("review", "earlier_import")]
    assert live(fitness_store.ActivityCardio, person) == 1


def test_a_duplicate_key_written_since_the_plan_goes_to_review(person):
    batch = checked(person, meal("2026-12-05", ("Rice", 500)), meal("2026-12-06", ("Dal", 220)))
    shown = ok(preview(person, meal("2026-12-05", ("Rice", 500))))
    out = ok(write(person, shown["token"], meal("2026-12-05", ("Rice", 500))))
    _remove(person, "food_entry")  # the person deletes it: no live entry on the day, its key still held
    assert out["batch"]["status"] == "published" and foods(person, "2026-12-05") == []
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    assert [p[1:3] for p in the_parts(person, batch)] == [("done", None), ("review", "earlier_import")]
    assert foods(person) == [("Dal", 220)]


def _remove(uid, kind):
    from app.services import entries
    with db.session_scope() as s:
        model = import_store.destinations()[kind]
        entries.remove(s, s.scalar(select(model).where(model.user_id == uid, model.deleted_at.is_(None))), "web")
    return {}


def test_seen_holds_another_sources_activity_beside_a_plain_insert(person):
    ran = {"kind": "cardio_entry", "date": "2026-12-05", "exercise": "Outdoor Run", "minutes": 30, "distance": 5}
    shown = ok(preview(person, dict(ran, source={"id": "a"}), source="strava"))
    ok(write(person, shown["token"], dict(ran, source={"id": "a"}), source="strava"))
    there = entry_id(person, "cardio_entry")
    batch = checked(person, dict(ran, minutes=31, source={"id": "b"}), source="strava")
    with db.new_session() as s:
        payload = json.loads(s.scalar(select(import_store.Part.payload).where(import_store.Part.batch_id == batch)))
    assert payload["days"][0]["seen"] == [[there, 1]] and payload["groups"] == []
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    assert live(fitness_store.ActivityCardio, person) == 2 and the_run(person, batch)["review_parts"] == 0


def test_a_missing_exercise_sends_its_whole_day_and_group_to_review_and_deletes_nothing(person):
    mine = own_lift(person)
    hand_lift(person, "2026-12-05")
    sled = {"kind": "lift_session", "date": "2026-12-05", "sets": [{"exercise": "Tyre Flip Drill", "weight": 40,
                                                                     "reps": 10}]}
    batch = planned(person, sled, meal("2026-12-06", ("Dal", 220)))
    choose(person, batch, "lift_session", "2026-12-05")
    import_parts.run_until_idle()
    assert accept(person, batch).accepted
    with db.session_scope() as s:  # gone between the yes and the write: retired, as a merge leaves it
        s.execute(update(Exercise).where(Exercise.id == mine).values(retired=True))
    import_parts.run_until_idle()
    assert [p[1:3] for p in the_parts(person, batch)] == [("done", None), ("review", "exercise_gone")]
    assert live(fitness_store.ActivitySession, person) == 1  # the person's own session stands
    assert foods(person) == [("Dal", 220)]


def test_a_stuck_run_gets_one_try_at_start_with_reason_cleared(person, monkeypatch):
    batch = checked(person, weigh("2026-12-10", 80))
    assert accept(person, batch).accepted
    with db.session_scope() as s:
        s.execute(update(import_store.runs).where(import_store.runs.c.batch_id == batch).values(
            state="paused", reason="stuck", attempts=5, next_attempt_at=NOW + timedelta(hours=1)))
    assert import_parts.restart_stuck() == 1
    again = the_run(person, batch)
    assert (again["state"], again["reason"], again["attempts"], again["next_attempt_at"]) == ("writing", None, 4,
                                                                                               None)
    monkeypatch.setattr(imports, "write_units", lambda *a: (_ for _ in ()).throw(KeyError("x")))
    import_parts.run_once()
    assert (the_run(person, batch)["state"], the_run(person, batch)["reason"]) == ("paused", "stuck")


def test_check_failures_back_off_until_the_batch_ends_and_never_pause(person, monkeypatch, clock):
    batch = planned(person, weigh("2026-12-10", 80))

    def broken(*_args, **_kw):
        raise ValueError("no")
    monkeypatch.setattr(import_parts, "prepare", broken)
    at = NOW
    for attempt in range(1, 8):
        clock[0] = at
        import_parts.run_once()
        failed = the_run(person, batch)
        assert failed["state"] == "checking" and failed["reason"] is None and failed["attempts"] == attempt
        assert failed["last_error"] == "ValueError"
        at = failed["next_attempt_at"]
    assert at - clock[0] == timedelta(minutes=60)


def test_a_due_run_behind_fifty_blocked_ones_is_still_turned(switched, make_user):
    blocked, other = make_user(time_zone="UTC").id, make_user(time_zone="UTC").id
    with db.session_scope() as s:
        for k in range(51):
            batch = import_store.Batch(user_id=blocked, source_digest=str(k), status="published", created_at=NOW,
                                       published_at=NOW, expires_at=NOW, **dict.fromkeys(import_store.COUNTS, 0))
            s.add(batch)
            s.flush()
            s.add(import_store.Run(user_id=blocked, batch_id=batch.id, by="web", created_at=NOW, updated_at=NOW,
                                   accepted_at=NOW - timedelta(hours=2) + timedelta(seconds=k),
                                   state="writing" if k == 0 else "queued",
                                   claim_until=NOW + timedelta(minutes=2) if k == 0 else None))
        batch = import_store.Batch(user_id=other, source_digest="x", status="published", created_at=NOW,
                                   published_at=NOW, expires_at=NOW, **dict.fromkeys(import_store.COUNTS, 0))
        s.add(batch)
        s.flush()
        s.add(import_store.Run(user_id=other, batch_id=batch.id, by="web", created_at=NOW, updated_at=NOW,
                               accepted_at=NOW - timedelta(hours=1), state="writing"))
    with db.new_session() as s:
        assert [(d.user_id, d.state) for d in import_parts._due(s, NOW)] == [(other, "writing")]


def test_a_claim_changes_nothing_when_state_or_due_changed(person):
    batch = checked(person, weigh("2026-12-10", 80))
    assert accept(person, batch).accepted
    with db.new_session() as s:
        pick = import_parts._due(s, NOW)[0]
    for change in ({"state": "waiting"}, {"next_attempt_at": NOW + timedelta(minutes=1)},
                   {"claim_until": NOW + timedelta(minutes=1)}):
        with db.session_scope() as s:
            s.execute(update(import_store.runs).where(import_store.runs.c.batch_id == batch).values(**change))
        before = the_run(person, batch)
        assert import_parts._claim(pick, NOW) is None and the_run(person, batch) == before
        with db.session_scope() as s:
            s.execute(update(import_store.runs).where(import_store.runs.c.batch_id == batch).values(
                state="writing", next_attempt_at=None, claim_until=None))
    assert import_parts._claim(pick, NOW) == pick.generation + 1


def test_a_failed_select_is_caught_and_the_loop_goes_on(switched, monkeypatch):
    calls = []

    def flaky(now=None):
        calls.append(1)
        if len(calls) == 1:
            raise OperationalError("SELECT", {}, Exception("lost connection"))
        return False
    monkeypatch.setattr(import_parts, "run_once", flaky)
    monkeypatch.setattr(import_parts, "POLL_SECONDS", 0.05)
    runner = import_parts.start(None)
    try:
        deadline = time.monotonic() + 10
        while len(calls) < 3 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert len(calls) >= 3 and runner.thread.is_alive()
    finally:
        runner.close()
    assert not runner.thread.is_alive()


def test_a_stage_takes_the_account_lock_before_its_hold_on_every_path(person, monkeypatch):
    order = []
    real = exercises_own.lock_user
    monkeypatch.setattr(exercises_own, "lock_user", lambda s, uid: (order.append("lock"), real(s, uid))[1])
    exercises_own.all_or_none(person, lambda: {}, first=lambda s: order.append("hold"))
    assert order == ["lock", "hold"]


def test_a_merge_during_planning_is_caught_at_bind(person, monkeypatch):
    mine = own_lift(person)
    real, merged = import_parts.prepare, []

    def then_merge(*args, **kw):
        plan = real(*args, **kw)
        if not merged:  # the person merges the exercise while the runner plans, before it binds
            merged.append(ok(exercises_own.merge_into(person, mine, "Back Squat", by="web")))
        return plan
    monkeypatch.setattr(import_parts, "prepare", then_merge)
    batch = planned(person, {"kind": "lift_session", "date": "2026-12-10",
                             "sets": [{"exercise": "Tyre Flip Drill", "weight": 40, "reps": 10}]}, weigh("2026-12-11", 80))
    import_parts.run_until_idle()
    assert merged and the_run(person, batch)["state"] == "ready" and the_run(person, batch)["plan_version"] == 1
    with db.new_session() as s:
        assert mine not in import_parts.reserved(s, person)
        payload = json.loads(s.scalar(select(import_store.Part.payload).where(import_store.Part.batch_id == batch)))
    named = {x[0] for u in payload["units"] if u["kind"] == "lift_session" for x in u["values"]["sets"]}
    assert mine not in named


def test_a_retired_exercise_at_write_sends_its_day_to_review(person):
    mine = own_lift(person)
    sled = {"kind": "lift_session", "date": "2026-12-05", "sets": [{"exercise": "Tyre Flip Drill", "weight": 40,
                                                                     "reps": 10}]}
    batch = checked(person, sled, weigh("2026-12-06", 80))
    assert accept(person, batch).accepted
    with db.session_scope() as s:
        s.execute(update(Exercise).where(Exercise.id == mine).values(retired=True))
    import_parts.run_until_idle()
    assert [p[1:3] for p in the_parts(person, batch)] == [("done", None), ("review", "exercise_gone")]
    assert count(store.Weight, person) == 1


def test_accept_refuses_a_changed_exercise(person):
    mine = own_lift(person)
    batch = checked(person, {"kind": "lift_session", "date": "2026-12-05",
                             "sets": [{"exercise": "Tyre Flip Drill", "weight": 40, "reps": 10}]})
    ok(exercises_own.rename(person, mine, "Sled Drive", by="web"))
    receipt = accept(person, batch)
    assert not receipt.accepted and receipt.error == "changed" and the_run(person, batch)["state"] == "checking"
    assert status(person, batch) == "staged"


def test_groups_are_numbered_once_per_batch_and_replace_counts_in_the_part(person, monkeypatch):
    monkeypatch.setattr(import_parts, "PART_ENTRIES", 2)
    for d in ("05", "06", "07"):
        hand_food(person, f"2026-12-{d}", "Soup", 300)
    rows = [meal(f"2026-12-{d}", ("Rice", 500)) for d in ("05", "06", "07", "08")]
    batch = planned(person, *rows)
    for d in ("05", "06", "07"):
        choose(person, batch, "food_entry", f"2026-12-{d}")
    with db.session_scope() as s:
        user = s.get(import_parts.User, person)
        row = import_parts._batch_row(s, person, batch)
        from app.services import import_file
        plan = import_parts.prepare(s, user, row, import_parts.stage_rows(s, person, batch), import_file._meta(s, row),
                                    import_file._choices(s, person, batch))
    assert [(p.entries, p.cost) for p in plan.parts] == [(1, 2), (1, 2), (1, 2), (1, 1)]
    groups = [g["g"] for p in plan.parts for g in p.payload["groups"]]
    # a group is a day key a choice writes: three here, numbered across the plan; the fourth day is no group
    assert groups == [1, 2, 3] and [len(g["replace"]) for p in plan.parts for g in p.payload["groups"]] == [1, 1, 1]
    import_parts.run_until_idle()
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    assert [i["grp"] for i in item_rows(person, batch) if i["outcome"] == "written"] == [1, 2, 3, None]
    assert foods(person) == [("Rice", 500)] * 4


def test_a_day_over_day_sets_is_refused_whole(person, monkeypatch):
    monkeypatch.setattr(import_parts, "DAY_SETS", 3)
    heavy = {"kind": "lift_session", "date": "2026-12-05",
             "sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5, "times": 4}]}
    batch = planned(person, heavy, weigh("2026-12-06", 80))
    import_parts.run_until_idle()
    assert status(person, batch) == "expired" and the_run(person, batch) is None
    with db.new_session() as s:
        page = json.loads(import_parts._batch_row(s, person, batch).page)
    assert page["refused"] == ("5 Dec 2026 holds 4 sets. Spotter takes up to 3 for one day: no real day holds more. "
                               "Nothing was saved.")
    assert count(store.Weight, person) == 0


def test_deferred_chat_answer_passes_the_schema_before_commit(site, monkeypatch):
    client, auth, uid, _ = site
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 1)
    rows = (weigh("2026-12-10", 80), weigh("2026-12-11", 80.2))
    shown = mcp(client, auth, asked(*rows))
    out = mcp(client, auth, asked(*rows, dry=False, token=shown["token"]))  # checked against the published schema
    assert out["accepted"] is True and out["batch"]["status"] == "published"
    assert the_run(uid, out["batch"]["id"])["state"] == "writing"  # committed: the schema held before the commit


def test_held_chunks_keep_the_date_query_first_order(person, monkeypatch):
    rows = [meal(f"2026-12-{d:02d}", ("Rice", 500)) for d in range(1, 9)]
    shown = ok(preview(person, *rows[:4]))
    ok(write(person, shown["token"], *rows[:4]))
    decided = []
    for size in (500, 2):
        monkeypatch.setattr(imports, "IN_LIST", size)
        with db.new_session() as s:
            user = s.get(import_parts.User, person)
            decision = imports.decide(s, user, rows, imports._units(UNITS)[0], {"namespace": None})
            decided.append([(r["n"], r["outcome"], r.get("held", {}).get("id")) for r in decision.bound["decided"]])
    assert decided[0] == decided[1]


def test_a_part_larger_than_a_patched_limit_waits_for_an_empty_window(person, monkeypatch, clock):
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 2)
    clock[0] = NOW - timedelta(hours=1)
    shown = ok(preview(person, weigh("2026-12-01", 80)))
    ok(write(person, shown["token"], weigh("2026-12-01", 80)))
    clock[0] = NOW
    batch = checked(person, meal("2026-12-05", ("Rice", 500), ("Dal", 220), ("Tea", 40)))
    assert accept(person, batch).accepted
    import_parts.run_until_idle()
    assert the_run(person, batch)["next_attempt_at"] == NOW + timedelta(hours=23, seconds=1)
    clock[0] = NOW + timedelta(hours=23, seconds=1)
    import_parts.run_until_idle()
    assert the_run(person, batch)["state"] == "done" and len(foods(person)) == 3
