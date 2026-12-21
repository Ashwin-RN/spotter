"""Stage 9 edges (job T-E): the owner's rule for this pass, that a legitimate import is never turned away and a person
is never made to start again, and three more fixes.

1. A file that would pass the cap on the person's own exercises is kept as a preview that waits: nothing is made, the
   page says in the person's words how many the file would add and the room left, names each one, and offers its ways
   on (use one they have, leave its rows out, or make room on Your exercises and come back to the same preview).
2. An undo that leaves an entry out says so on its result page, after the redirect, on a reload and in the list, in a
   sentence that stays true.
3. The export writes each float as its shortest decimal of 15 digits, with no binary noise, on the folded surface.
4. An erasure takes the file-shape locks last, after every row of the account is gone.

Synthetic data only; no network; the clock is the neighbours' NOW."""

import html
import json
import re
from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import event, func, select

from app import db, exercises, fitness_store, formatting, import_store, services
from app import weight_store as store
from app.models import Exercise, ExerciseAlias
from app.services import account, export, exercises_own, import_file, import_history, import_shapes
from tests.test_rebirth_import_batch import food, imported, weigh
from tests.test_rebirth_import_page import PAGE, UNITS, batch_of, group, post, shown, staged, yes
from tests.test_rebirth_memory import ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_rebirth_stage9_review_probes import take_the_files, undo, written
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

NEW = [f"Qxnew Move {k:02d}" for k in range(20)]


def seed_own(uid, n, prefix="Qxold Drill"):
    """n own lifts of the person's, made straight in the table, nothing logged with any."""
    with db.session_scope() as s:
        now = db.utcnow()
        for k in range(n):
            name = f"{prefix} {k:03d}"
            s.add(Exercise(key=exercises.key_of(name), name=name, kind="lift", category="not linked", retired=False,
                           user_id=uid, scope=uid, records="reps", revision=1, created_at=now, updated_at=now))


def own_count(uid) -> int:
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(Exercise).where(Exercise.user_id == uid))


def live_sets(uid) -> int:
    Session, Set = fitness_store.lifts()
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(Set).join(Session, Set.session_id == Session.id)
                        .where(Session.user_id == uid, Session.deleted_at.is_(None)))


def file_send(names, on="2026-12-14") -> str:
    """The rows field as the page posts a file whose names are each kept as the person's own exercise."""
    rows = [{"kind": "lift_session", "date": on, "sets": [{"exercise": n, "weight": 40, "reps": 5} for n in names]}]
    return json.dumps({"rows": rows, "units": UNITS, "source": None, "left_out": [], "mappings": [],
                       "own": [{"name": n, "kind": "lift", "records": "reps", "linked_to": None} for n in names]})


def waiting_batch(uid) -> int:
    data, why = import_file.posted(file_send(NEW))
    assert why is None, why
    out = import_file.stage(uid, data)
    assert "error" not in out, out
    return out["batch"]


# ---------------------------------------------------------------- 1. the own-exercise cap

def test_a_file_past_the_own_cap_waits_as_a_preview_that_names_each_name_and_writes_nothing(person):
    seed_own(person, 490)
    batch = waiting_batch(person)
    view = shown(person, batch)
    w = view["waiting"]
    assert (w["adds"], w["room"], w["held"], w["most"], w["fits"]) == (20, 10, 490, 500, False)
    assert w["message"] == ("This file would add 20 exercises of your own. You have room for 10 more: Spotter keeps "
                            "500 of your own exercises, hidden ones too, and you have 490.")
    assert [n["name"] for n in w["names"]] == NEW and {n["rows"] for n in w["names"]} == {"1 set"}
    assert "Back Squat" in w["lists"]["lift"] and "Qxold Drill 000" in w["lists"]["lift"]
    assert own_count(person) == 490  # nothing made while it waits
    refused = import_file.confirm(person, batch, view["version"])
    assert refused["error"] == "own_waiting" and live_sets(person) == 0
    assert import_file.waiting_imports(person) == [{"batch": batch, "adds": 20, "room": 10}]


def test_choices_on_the_waiting_preview_use_leave_and_keep_then_the_usual_preview_writes_them(person):
    seed_own(person, 490)
    batch = waiting_batch(person)
    picks = {**{k: ("use", "Back Squat") for k in range(5)}, **{k: ("leave", None) for k in range(5, 10)}}
    ok(import_file.resolve(person, batch, shown(person, batch)["version"], picks))
    view = shown(person, batch)
    assert "waiting" not in view and own_count(person) == 500
    with db.new_session() as s:
        named = dict(s.execute(select(ExerciseAlias.words, Exercise.name).join(
            Exercise, Exercise.id == ExerciseAlias.exercise_id).where(ExerciseAlias.user_id == person)).all())
    assert named == {n: "Back Squat" for n in NEW[:5]}
    left = group(view, "left_out")
    assert left["rows"] == 5 and left["examples"] == [f"{import_file.LEFT_REASON}: 5"]
    ok(yes(person, batch))
    assert live_sets(person) == 15  # 10 own, 5 as Back Squat; the 5 left out never written


def test_making_room_on_your_exercises_then_coming_back_to_the_same_preview_makes_every_name(person):
    seed_own(person, 490)
    batch = waiting_batch(person)
    for k in range(10):  # nothing logged with them: hiding deletes each, which frees its place
        assert ok(exercises_own.hide(person, f"Qxold Drill {k:03d}", "web"))["exercise"]["deleted"] is True
    w = shown(person, batch)["waiting"]
    assert (w["fits"], w["room"]) == (True, 20)
    assert w["message"] == ("This file would add 20 exercises of your own, and you have room for 20 more now. "
                            "Preview again to make them.")
    ok(import_file.resolve(person, batch, shown(person, batch)["version"], {}))
    view = shown(person, batch)
    assert view["batch"] == batch and "waiting" not in view and own_count(person) == 500
    ok(yes(person, batch))
    assert live_sets(person) == 20


def test_the_waiting_page_speaks_to_the_person_and_your_exercises_links_back_to_it(site):
    client, _, uid, _ = site
    seed_own(uid, 490)
    batch = batch_of(post(client, action="stage", rows=file_send(NEW)))
    page = client.get(f"{PAGE}?batch={batch}")
    assert page.status_code == 200, page.text[-600:]
    text = page.text
    assert "This file would add 20 exercises of your own. You have room for 10 more" in text
    assert all(name in text for name in NEW) and "Leave its rows out" in text and "Preview again" in text
    assert 'href="/settings/exercises"' in text and "The person" not in text and "the person" not in text
    own_page = client.get("/settings/exercises").text
    assert f'href="/settings/import?batch={batch}"' in own_page and "An import is waiting for room" in own_page
    version = shown(uid, batch)["version"]
    done = post(client, action="own", batch=str(batch), version=version, pick_0="leave",
                **{f"pick_{k}": "use" for k in range(1, 10)}, **{f"use_{k}": "Back Squat" for k in range(1, 10)},
                key=uuid4().hex)
    assert batch_of(done) == batch
    assert "waiting" not in shown(uid, batch) and own_count(uid) == 500


def test_a_name_to_use_that_is_not_on_the_persons_list_is_refused_and_the_preview_still_waits(person):
    seed_own(person, 490)
    batch = waiting_batch(person)
    out = import_file.resolve(person, batch, shown(person, batch)["version"], {0: ("use", "Qq Nothing Like It")})
    assert out["error"] == "invalid_choice" and out["batch"] == batch and "Qxnew Move 00" in out["message"]
    assert shown(person, batch)["waiting"]["adds"] == 20 and own_count(person) == 490


# ---------------------------------------------------------------- 2. the undo's sentence on the result page

SAID_FOR_GOOD = ("1 entry you had before this import was not brought back by its undo: you had deleted the import's "
                 "entry that took its place.")


def undone_with_one_left_out(uid) -> int:
    imported(uid, food("2026-12-14", 400))
    batch = staged(uid, food("2026-12-14", 900), food("2026-12-13", 500))
    take_the_files(uid, batch, "2026-12-14", "food_entry")
    ok(yes(uid, batch))
    Food = fitness_store.foods()[1]
    with db.new_session() as s:
        nine = s.scalar(select(Food.id).where(Food.user_id == uid, Food.kcal == 900,
                                              Food.id.in_(written(uid, batch, "food_entry"))))
    ok(services.delete_entry(uid, "food_entry", nine, "web"))
    done = ok(undo(uid, batch))
    assert done["reverted"] and done["said"], done  # the 500 goes; the 400 stays out, and the answer says so
    return batch


def test_an_undos_sentence_is_kept_with_its_batch_and_said_by_the_record_and_the_list(person):
    batch = undone_with_one_left_out(person)
    for _ in range(2):  # the result page after the redirect, then a reload: the same words
        record = import_history.record(person, batch)
        assert record["said"] == [SAID_FOR_GOOD] and record["undo"]["said"] == [SAID_FOR_GOOD]
    listed = next(b for b in import_history.listing(person) if b["id"] == batch)
    assert listed["said"] == [SAID_FOR_GOOD]


def test_an_undo_with_nothing_left_out_says_nothing_more_on_its_record(person):
    imported(person, food("2026-12-14", 400))
    batch = staged(person, food("2026-12-14", 900))
    take_the_files(person, batch, "2026-12-14", "food_entry")
    ok(yes(person, batch))
    ok(undo(person, batch))
    assert import_history.record(person, batch)["said"] == []


def test_the_undone_result_page_says_the_sentence_after_the_redirect_and_on_a_reload(site):
    client, _, uid, _ = site
    batch = undone_with_one_left_out(uid)
    for _ in range(2):
        page = client.get(f"{PAGE}?batch={batch}")
        assert page.status_code == 200 and SAID_FOR_GOOD in html.unescape(page.text), page.text[-900:]


# ---------------------------------------------------------------- 3. the export's numbers

NOISE = re.compile(r"(?<![\w.])-?(\d+\.\d+)(?:[eE][-+]?\d+)?(?![\w.])")


def noisy(text: str) -> list[str]:
    """Each decimal in text with more than 15 significant digits."""
    return [m.group(0) for m in NOISE.finditer(text) if len(m.group(1).replace(".", "").lstrip("0")) > 15]


def test_the_export_writes_a_pound_weigh_in_as_its_shortest_decimal_and_stores_it_as_it_was(person):
    batch = staged(person, weigh("2026-12-14", 176), units={**UNITS, "weight_unit": "lb"})
    ok(yes(person, batch))
    with db.new_session() as s:
        row = s.scalar(select(store.Weight).where(store.Weight.user_id == person))
    assert row.kg == 176 * formatting.LB == 79.83225712000001  # stored as it was converted: unchanged
    ok(services.edit_entry(person, "bodyweight", row.id, {"kg": 80.1, "revision": row.revision}, "web"))
    files = export.export_data(person)["files"]
    assert ",79.83225712," not in files["bodyweight.csv"] and ",80.1," in files["bodyweight.csv"]
    assert "79.83225712" in files["weight_revisions.csv"]  # the version before the edit, tidied in its JSON
    assert {name: noisy(text) for name, text in files.items() if isinstance(text, str) and noisy(text)} == {}


def test_every_float_the_export_writes_is_tidy_and_a_person_s_own_digits_are_kept(person):
    batch = staged(person, weigh("2026-12-13", 176), weigh("2026-12-14", 80.123456789012),
                   {"kind": "lift_session", "date": "2026-12-14",
                    "sets": [{"exercise": "Back Squat", "weight": 225.5, "reps": 5}]},
                   {"kind": "cardio_entry", "date": "2026-12-12", "exercise": "Outdoor Run", "minutes": 30,
                    "distance": 3.1},
                   units={**UNITS, "weight_unit": "lb", "distance_unit": "mi"})
    ok(yes(person, batch))
    files = export.export_data(person)["files"]
    assert {name: noisy(text) for name, text in files.items() if isinstance(text, str) and noisy(text)} == {}
    assert export._cell(80.123456789012, True) == "80.123456789012"  # 15 digits the person sent: as sent
    assert export._cell(176 * formatting.LB, True) == "79.83225712"
    assert export._cell(176 * formatting.LB, False) == "79.83225712000001"  # the legacy and unfolded export: as before
    assert export._tidy_text('{"kg":79.83225712000001,"note":"9.000000000000001"}') == \
        '{"kg":79.83225712,"note":"9.000000000000001"}'


# ---------------------------------------------------------------- 4. erasure and the file-shape locks

SHAPE = {"file_kind": "csv", "headers": ["When", "Lift", "Kilos"], "kind": "lift_session",
         "fields": ["date", "exercise", "weight"], "date_format": None}


def shape_seen(uid):
    with db.session_scope() as s:
        import_shapes.record(s, uid, [SHAPE], db.utcnow())


@contextmanager
def statements(monkeypatch):
    """Each statement run inside the block, and a mark where a file shape's lock is taken."""
    said: list[str] = []
    real = import_store.hold

    def hold(s, user_id, *names):
        if any(n.startswith("import_shape:") for n in names):
            said.append("HOLD import_shape")
        return real(s, user_id, *names)
    monkeypatch.setattr(import_store, "hold", hold)
    engine = db.get_engine()

    def seen(conn, cursor, statement, parameters, context, executemany):
        said.append(" ".join(statement.split()))
    event.listen(engine, "before_cursor_execute", seen)
    try:
        yield said
    finally:
        event.remove(engine, "before_cursor_execute", seen)


def after_hold(said: list[str]) -> list[str]:
    assert "HOLD import_shape" in said, "no shape lock taken"
    return said[said.index("HOLD import_shape") + 1:]


def shape_names(fingerprint) -> bool:
    with db.new_session() as s:
        return s.scalar(select(import_store.Shape.id).where(import_store.Shape.fingerprint == fingerprint)) is not None


def test_an_erasure_takes_the_shape_locks_after_every_row_of_the_account_is_gone(person, make_user, monkeypatch):
    others = [make_user(time_zone="UTC").id for _ in range(2)]
    for uid in (person, *others):
        shape_seen(uid)
    mark = import_shapes.fingerprint("csv", SHAPE["headers"])
    assert shape_names(mark)
    imported(person, food("2026-12-14", 400), weigh("2026-12-14", 80))
    with statements(monkeypatch) as said:
        ok(account.purge(person))
    late = after_hold(said)
    entries = ("food_log", "weight_reading", "activity_session", "import_batch", "import_item", "exercise")
    assert not [x for x in late if x.startswith("DELETE") and any(f"FROM {t} " in x + " " for t in entries)], late
    assert not shape_names(mark)  # 2 accounts left: its names gone, the rule kept


def test_a_delete_of_the_account_takes_the_shape_locks_last_and_keeps_the_rule(person, make_user, monkeypatch):
    others = [make_user(time_zone="UTC").id for _ in range(3)]
    for uid in (person, *others):
        shape_seen(uid)
    mark = import_shapes.fingerprint("csv", SHAPE["headers"])
    with statements(monkeypatch) as said:
        assert account.delete_account(person).get("deleted") is True
    late = after_hold(said)
    assert not [x for x in late if x.startswith('DELETE FROM "user"')], late  # the account went before the lock
    assert shape_names(mark)  # 3 accounts left: its names stay
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(import_store.ShapeSeen).where(
            import_store.ShapeSeen.user_id == person)) == 0
