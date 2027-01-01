"""Stage 9 fix job P on SQLite: the calls that PostgreSQL showed racing (two stages of one file, two saves of one
mapping, two accounts taking a shape over the threshold, two erasures of a shared shape), each with the racing order
forced through a seam or a second session, and the order of the locks each path takes; the true concurrency is the
PostgreSQL rig's. Then a Spotter export's cardio estimate kept on the way back in, and migration 0032's downgrade
with readable names alone. Synthetic data only; no network."""

import json
import threading

import pytest
from sqlalchemy import select

from app import db, import_store, services
from app.services import account, exercises_own, import_file, import_shapes, imports
from tests.test_rebirth_import_batch import weigh
from tests.test_rebirth_import_p5 import HEADERS, SHAPE, readable, seen_rows, with_shapes
from tests.test_rebirth_import_page import UNITS, sent, shown, yes
from tests.test_rebirth_memory import ok, person, switched  # noqa: F401 - fixtures

MAPPING = {"headers": HEADERS, "shape": "mapped", "kind": "body", "fields": ["date", "weight", "skip"],
           "date_format": "iso", "zone": "local"}


def data_of(text: str) -> dict:
    data, why = import_file.posted(text)
    assert why is None, why
    return data


def a_send(*rows, shapes=None, mappings=None) -> dict:
    return data_of(json.dumps({"rows": list(rows), "units": UNITS, "source": None, "left_out": [],
                               "mappings": mappings or [], "shapes": shapes or []}, separators=(",", ":")))


def staged_batches(uid) -> list[int]:
    with db.new_session() as s:
        return list(s.scalars(select(import_store.Batch.id).where(import_store.Batch.user_id == uid,
                                                                  import_store.Batch.status == "staged")))


def mappings_of(uid) -> list[tuple]:
    with db.new_session() as s:
        return [(m.fingerprint, json.loads(m.mapping)["fields"]) for m in s.scalars(
            select(import_store.Mapping).where(import_store.Mapping.user_id == uid))]


# ---------------------------------------------------------------- two stages of one file at once

@pytest.mark.parametrize("extra", ["rows only", "rows, a mapping and an unknown shape"])
def test_a_second_stage_that_starts_between_the_firsts_look_and_its_insert_answers_the_first_batch(
        person, monkeypatch, extra):
    """The interleaving PostgreSQL showed: a second stage of the same rows starts after the first looked for a
    batch and before it made one. The second waits for the first (import_file._one_stage), then finds its batch: one
    batch, both answers the same, and no error."""
    more = {} if extra == "rows only" else {"mappings": [MAPPING], "shapes": [SHAPE]}
    rows = [weigh("2026-12-10", 80), weigh("2026-12-11", 80.2)]
    answers, second = {}, []
    real = import_file._save_mappings

    def between(s, *args):  # the first stage's look is done, its batch not yet made: the second starts now
        if not second:
            t = threading.Thread(target=lambda: answers.update(
                second=import_file.stage(person, a_send(*rows, **more))), daemon=True)
            second.append(t)
            t.start()
            t.join(1.0)  # it cannot get past the first's hold while the first is open
            assert "second" not in answers, "the second stage ran on while the first was between its look and insert"
        return real(s, *args)
    monkeypatch.setattr(import_file, "_save_mappings", between)
    answers["first"] = import_file.stage(person, a_send(*rows, **more))
    second[0].join(30)
    assert not second[0].is_alive()
    assert ok(answers["first"]) == ok(answers["second"]) and staged_batches(person) == [answers["first"]["batch"]]
    if more:
        assert len(mappings_of(person)) == 1 and [r[0] for r in seen_rows()] == [person]


def test_a_stage_takes_the_account_lock_then_its_turn_before_it_reads(person, monkeypatch):
    """The account lock is the stage's first statement on both paths, then its hold, as on the page (weight.atomic), so
    a stage and a write of the same account never wait on each other in a circle."""
    order = []
    real_hold, real_lock = import_store.hold, exercises_own.lock_user
    monkeypatch.setattr(import_store, "hold", lambda s, uid, *names: (order.append(("hold", names)),
                                                                     real_hold(s, uid, *names))[1])
    monkeypatch.setattr(exercises_own, "lock_user", lambda s, uid: (order.append(("lock", uid)), real_lock(s, uid))[1])
    ok(import_file.stage(person, a_send(weigh("2026-12-10", 80))))
    assert order[:2] == [("lock", person), ("hold", (f"import_stage:{person}",))], order
    order.clear()
    lifted = {"kind": "lift_session", "date": "2026-12-10", "sets": [{"exercise": "Zorbo Pull", "weight": 40,
                                                                      "reps": 5}]}
    data = data_of(json.dumps({"rows": [lifted], "units": UNITS, "source": None, "left_out": [], "mappings": [],
                               "own": [{"name": "Zorbo Pull", "kind": "lift", "records": "reps", "linked_to": None}]}))
    ok(import_file.stage(person, data))
    assert order[:2] == [("lock", person), ("hold", (f"import_stage:{person}",))], order


# ---------------------------------------------------------------- a mapping saved by two sends at once

def test_a_mapping_another_send_saved_after_this_one_looked_is_updated_and_never_raises(person):
    """The second session reads, the first commits the same mapping, the second saves it: one row, the second's
    choices, no IntegrityError (the old read-then-insert raised uq_import_mapping_user_id_fingerprint here)."""
    mark = import_file.fingerprint(HEADERS)
    later = {**MAPPING, "fields": ["date", "weight", "notes"]}
    with db.new_session() as s:
        assert s.scalar(select(import_store.Mapping).where(import_store.Mapping.fingerprint == mark)) is None
        with db.session_scope() as other:
            import_file._save_mappings(other, person, [MAPPING], db.utcnow())
        import_file._save_mappings(s, person, [later], db.utcnow())
        s.commit()
    assert mappings_of(person) == [(mark, ["date", "weight", "notes"])]


# ---------------------------------------------------------------- the shape threshold

def two_more(make_user) -> list[int]:
    return [make_user(time_zone="UTC").id for _ in range(2)]


def test_a_shape_count_reads_what_another_account_committed_while_it_waited_its_turn(person, make_user,
                                                                                     monkeypatch):
    """1 account holds the shape; X and Y bring it at once. Y's record commits while X waits for its hold: X's count,
    after the hold, reads Y's row, so 3 accounts hold the shape and its names are readable, and neither raises."""
    x, y = two_more(make_user)
    shape = import_file._shape(SHAPE)
    with db.session_scope() as s:
        import_shapes.record(s, person, [shape], db.utcnow())
    real, turns = import_shapes._hold, []

    def turn(s, uid, marks):
        if uid == x and not turns:
            turns.append(uid)
            with db.session_scope() as other:  # Y's whole record, committed before X's hold returns
                import_shapes.record(other, y, [shape], db.utcnow())
        return real(s, uid, marks)
    monkeypatch.setattr(import_shapes, "_hold", turn)
    with db.session_scope() as s:
        import_shapes.record(s, x, [shape], db.utcnow())
    assert turns == [x] and len({r[0] for r in seen_rows()}) == 3 and len(readable()) == 1


def test_two_records_that_both_reach_the_threshold_keep_one_readable_row(person, make_user):
    """X and Y each count 3 accounts and write the readable row; the second updates the first's (the last confirmed
    mapping wins) and never raises on uq_import_shape_fingerprint."""
    x, y = two_more(make_user)
    shape = import_file._shape(SHAPE)
    for uid in (person, x, y):
        with db.session_scope() as s:
            import_shapes.record(s, uid, [shape], db.utcnow())
    with db.session_scope() as s:
        import_shapes.record(s, x, [{**shape, "fields": ["date", "weight", "notes"]}], db.utcnow())
    [row] = readable()
    assert json.loads(row.mapping)["fields"][-1] == ["mood note", "notes"]


def test_a_record_and_a_forget_hold_every_fingerprint_sorted_before_they_count_or_write(person, monkeypatch):
    events = []
    real_hold, real_count, real_upsert = import_store.hold, import_shapes._accounts, import_store.upsert
    monkeypatch.setattr(import_store, "hold", lambda s, uid, *names: (events.append(("hold", names)),
                                                                     real_hold(s, uid, *names))[1])
    monkeypatch.setattr(import_shapes, "_accounts", lambda s, mark: (events.append(("count", mark)),
                                                                     real_count(s, mark))[1])
    monkeypatch.setattr(import_store, "upsert", lambda s, table, *a: (events.append(("write", table.name)),
                                                                      real_upsert(s, table, *a))[1])
    shapes = [import_file._shape({**SHAPE, "headers": [f"Day {n}", "Kg", "Note"]}) for n in (3, 1, 2)]
    marks = sorted(import_shapes.fingerprint("csv", x["headers"]) for x in shapes)
    with db.session_scope() as s:
        import_shapes.record(s, person, shapes, db.utcnow())
    assert events[0] == ("hold", tuple(f"import_shape:{m}" for m in marks)) and events.count(events[0]) == 1
    events.clear()
    with db.session_scope() as s:
        marks = account._shape_marks(s, person)
        account._forget_shapes(s, person, marks)
    assert len(marks) == 3
    assert events[0] == ("hold", tuple(f"import_shape:{m}" for m in marks)) and len(events) == 4


# ---------------------------------------------------------------- two erasures of a shared shape at once

def test_an_erasure_counts_after_the_other_erasure_committed_and_drops_the_names_under_3(person, make_user,
                                                                                         monkeypatch):
    """4 accounts hold a readable shape; C and D are erased at once. D's erasure commits while C waits for its hold:
    C's count, after the hold, reads 2 accounts left, so the readable names go."""
    others = [make_user(time_zone="UTC").id for _ in range(3)]
    shape = import_file._shape(SHAPE)
    for uid in (person, *others):
        with db.session_scope() as s:
            import_shapes.record(s, uid, [shape], db.utcnow())
    assert len(readable()) == 1
    c, d = others[1], others[2]
    real, turns = import_shapes._hold, []

    def turn(s, uid, marks):
        if uid == c and not turns:
            turns.append(uid)
            ok(account.delete_account(d))  # D's whole erasure, committed before C's hold returns
        return real(s, uid, marks)
    monkeypatch.setattr(import_shapes, "_hold", turn)
    with db.session_scope() as s:
        account._forget_shapes(s, c, account._shape_marks(s, c))
    assert turns == [c] and sorted({r[0] for r in seen_rows()}) == sorted([person, others[0]])
    assert readable() == [] and [x for x in import_shapes.listing()] == []


# ---------------------------------------------------------------- a Spotter export's cardio estimate

def treadmill(**extra) -> dict:
    return {"kind": "cardio_entry", "date": "2026-12-11", "exercise": "Treadmill Walk", "minutes": 32.5,
            "distance": 5.2, **extra}


def cardio_written(uid) -> list[tuple]:
    from app import fitness_store
    model = fitness_store.ActivityCardio
    with db.new_session() as s:
        return [(r.estimated_kcal, r.estimate_weight_kg) for r in s.scalars(select(model).where(model.user_id == uid))]


def published_from(uid, source, *rows) -> dict:
    batch = ok(import_file.stage(uid, data_of(sent(*rows, source=source))))["batch"]
    return yes(uid, batch)


def test_a_spotter_exports_cardio_keeps_its_estimate_and_its_weight_with_both_and_only_then(person, make_user):
    ok(services.log_bodyweight(person, {"kg": 75, "date": "2026-12-12", "mode": "reading"}, "web"))
    ok(published_from(person, "spotter", treadmill(estimated_kcal="176", estimate_weight_kg="81.3")))
    assert cardio_written(person) == [(176, 81.3)]
    for source, extra in (("spotter", {"estimated_kcal": "176"}), ("spotter", {}), ("hevy", {})):
        other = make_user(time_zone="UTC").id
        ok(services.log_bodyweight(other, {"kg": 75, "date": "2026-12-12", "mode": "reading"}, "web"))
        ok(published_from(other, source, treadmill(**extra)))
        [(kcal, kg)] = cardio_written(other)
        assert kg == 75 and kcal != 176, (source, extra, kcal, kg)  # estimated from body weight now


def test_another_apps_file_cannot_send_an_estimate_and_a_spotter_one_out_of_range_is_refused(person):
    for source, extra in (("hevy", {"estimated_kcal": "176", "estimate_weight_kg": "81.3"}),
                          ("spotter", {"estimated_kcal": "176", "estimate_weight_kg": "900"}),
                          ("spotter", {"estimated_kcal": "lots", "estimate_weight_kg": "81.3"})):
        batch = ok(import_file.stage(person, data_of(sent(treadmill(**extra), source=source))))["batch"]
        counts = {g["key"]: g for g in shown(person, batch)["groups"]}
        assert counts["invalid"]["rows"] == 1 and shown(person, batch)["writes"] == 0, (source, extra, counts)
    assert cardio_written(person) == []


def test_the_chat_import_takes_no_estimate_field():
    assert "estimated_kcal" not in imports.ROW_FIELDS["cardio_entry"]


# ---------------------------------------------------------------- a Spotter export's hidden own exercise

HIDDEN = "Zorbo Hidden Press"


def pressed(on, kg=50) -> dict:
    return {"kind": "lift_session", "date": on, "sets": [{"exercise": HIDDEN, "weight": kg, "reps": 8}]}


def hidden_send(*rows, source="spotter", hidden=True) -> str:
    """The rows field as the page sends a Spotter export whose own_exercises.csv holds HIDDEN, hidden there."""
    mark = {"hidden": hidden} if hidden is not None else {}
    return json.dumps({"rows": list(rows), "units": UNITS, "source": source, "left_out": [], "mappings": [],
                       "own": [{"name": HIDDEN, "kind": "lift", "records": "reps", "linked_to": None, **mark}]})


def own_state(uid) -> dict:
    return {e["name"]: e["hidden"] for e in exercises_own.listing(uid)["exercises"]}


def sets_of(uid) -> list[tuple]:
    from app import fitness_store
    from app.models import Exercise
    Session, Set = fitness_store.ActivitySession, fitness_store.ActivitySet
    with db.new_session() as s:
        return [tuple(r) for r in s.execute(
            select(Session.date, Exercise.name, Set.weight_kg, Set.reps).join(Session, Set.session_id == Session.id)
            .join(Exercise, Exercise.id == Set.exercise_id)
            .where(Session.user_id == uid, Session.deleted_at.is_(None)).order_by(Session.date, Set.id))]


def test_a_spotter_exports_hidden_own_exercise_comes_back_hidden_with_its_entries_under_it(person):
    """Made shown while the batch is staged, so its rows match it; hidden once the yes publishes them. The preview
    says so. An undo of the batch leaves it as the import left it: its undone entries still name it."""
    from datetime import date
    batch = ok(import_file.stage(person, data_of(hidden_send(pressed("2026-12-10"), pressed("2026-12-12", 55)))))["batch"]
    assert own_state(person) == {HIDDEN: False}
    view = shown(person, batch)
    assert {g["key"]: g["rows"] for g in view["groups"]}["ready"] == 2 and view["writes"] == 2, view["groups"]
    assert any("comes back hidden, as it was" in line for line in view["own"]), view["own"]
    ok(yes(person, batch))
    assert own_state(person) == {HIDDEN: True}
    assert sets_of(person) == [(date(2026, 12, 10), HIDDEN, 50, 8), (date(2026, 12, 12), HIDDEN, 55, 8)]
    from tests.test_rebirth_import_batch import undo
    ok(undo(person, batch))
    assert own_state(person) == {HIDDEN: True} and sets_of(person) == []


def test_a_hidden_own_exercise_the_account_already_has_is_shown_for_the_preview_and_hidden_again(person):
    made = ok(exercises_own.create(person, HIDDEN, "reps", None, "web"))["exercise"]
    ok(services.log_lifts(person, {"date": "2026-12-08", "sets": [
        {"exercise": HIDDEN, "exact": True, "weight_kg": 45, "reps": 8}]}, "web"))
    ok(exercises_own.hide(person, made["id"], "web"))
    for end in ("yes", "cancel"):
        batch = ok(import_file.stage(person, data_of(hidden_send(pressed("2026-12-10" if end == "yes" else
                                                                         "2026-12-12")))))["batch"]
        assert own_state(person) == {HIDDEN: False}, end
        ok(yes(person, batch) if end == "yes" else import_file.cancel(person, batch))
        assert own_state(person) == {HIDDEN: True}, end
    assert [r[1:] for r in sets_of(person)] == [(HIDDEN, 45, 8), (HIDDEN, 50, 8)]


def test_a_cancelled_or_ended_preview_takes_away_the_hidden_own_exercise_it_made(person, switched, monkeypatch):
    batch = ok(import_file.stage(person, data_of(hidden_send(pressed("2026-12-10")))))["batch"]
    assert own_state(person) == {HIDDEN: False}
    ok(import_file.cancel(person, batch))
    assert own_state(person) == {} and sets_of(person) == []
    from datetime import timedelta

    from app import calllog
    from tests.test_rebirth_memory import NOW
    _, clock = switched
    ok(import_file.stage(person, data_of(hidden_send(pressed("2026-12-11")))))
    assert own_state(person) == {HIDDEN: False}
    clock[0] = NOW + timedelta(hours=24, minutes=1)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    calllog.sweep()
    assert own_state(person) == {}


def test_only_a_spotter_export_may_send_a_hidden_mark(person):
    """Another app's file, a send with no source and a pasted file never carry the mark: the server refuses it.
    The chat's import takes names only. A Spotter export's send takes it."""
    for source in ("hevy", None):
        for hidden in (True, False):
            data, why = import_file.posted(hidden_send(pressed("2026-12-10"), source=source, hidden=hidden))
            assert data is None and why, (source, hidden)
    data, why = import_file.posted(hidden_send(pressed("2026-12-10"), hidden="yes"))
    assert data is None and why
    data, why = import_file.posted(hidden_send(pressed("2026-12-10")))
    assert why is None and data["own"][0]["hidden"] is True
    data, why = import_file.pasted("kind,date,exercise,weight,reps,hidden\nlift_session,2026-12-10,"
                                   f"{HIDDEN},50,8,true\n", {"weight_unit": "kg"})
    assert data is None or data["own"] == []
    out = services.import_entries(person, {"rows": [pressed("2026-12-10")], "dry_run": True, "weight_unit": "kg",
                                           "own": [{"name": HIDDEN, "hidden": True}]}, "claude")
    assert "error" in out, out
    assert own_state(person) == {}


# ---------------------------------------------------------------- 0032's downgrade

def test_migration_0032_downgrade_drops_readable_names_alone_and_refuses_an_accounts_row(tmp_path):
    from alembic import command
    from sqlalchemy import create_engine, inspect, text

    from tests.conftest import alembic_config
    url = "sqlite:///" + (tmp_path / "m.db").as_posix()
    cfg = alembic_config(url)
    command.upgrade(cfg, "0032")
    engine = create_engine(url)
    try:
        with engine.begin() as c:
            c.execute(text("INSERT INTO import_shape (fingerprint, file_kind, columns, mapping, created_at, updated_at) "
                           "VALUES (:f, 'csv', '[]', '{}', '2026-12-20', '2026-12-20')"), {"f": "a" * 64})
        command.downgrade(cfg, "0031")  # readable names alone: no account's row, dropped with the table
        with engine.connect() as c:
            assert "import_shape" not in inspect(c).get_table_names()
        command.upgrade(cfg, "0032")
        with engine.begin() as c:  # an account's row (this engine checks no foreign key)
            c.execute(text("INSERT INTO import_shape_seen (user_id, fingerprint, times, first_seen, last_seen) "
                           "VALUES (1, :f, 1, '2026-12-20', '2026-12-20')"), {"f": "a" * 64})
        with pytest.raises(RuntimeError, match="file shape or an undo"):
            command.downgrade(cfg, "0031")
    finally:
        engine.dispose()
