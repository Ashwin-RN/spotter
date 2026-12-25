"""P6 fix round, package B (the page server): an import's hidden marks wait for every import that still names the
exercise (F2), an undo takes back the own exercises its import made and its view says which (G5), a send's rows end
24 hours after it whatever is previewed again (F9), the page's counts come from what was written (F11), the file's
lines named for rows left out and refused (G2, G3), and two words (G6). Synthetic data only; no network; in-process
clients only; the clock is the neighbours' frozen NOW, moved only through the fixtures' clock."""

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import db, fitness_store, import_store
from app.models import Exercise
from app.services import exercises_own, import_file, import_history, import_parts
from tests.test_import_parts_page import Engine, batch_of, post, run_of, set_run, text_of
from tests.test_rebirth_import_batch import food, imported, weigh
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, session_of, sign_in, web_client  # noqa: F401 - fixtures

PAGE = "/settings/import"
UNITS = {"weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}
HIDDEN = "Zorbo Hidden Press"

@pytest.fixture
def engine(monkeypatch):
    return Engine(monkeypatch)

def send(rows, **fields) -> str:
    """The rows field as the page's script posts it, with any of the send's other fields."""
    return json.dumps({"rows": list(rows), "units": UNITS, "source": None, "left_out": [], "mappings": [], **fields},
                      separators=(",", ":"))

def data_of(text: str) -> dict:
    data, why = import_file.posted(text)
    assert why is None, why
    return data

def staged(uid, rows, **fields) -> int:
    return ok(import_file.stage(uid, data_of(send(rows, **fields))))["batch"]

def yes(uid, batch) -> dict:
    return ok(import_file.confirm(uid, batch, import_file.view(uid, batch)["version"]))

def pressed(on, kg=50, name=HIDDEN) -> dict:
    return {"kind": "lift_session", "date": on, "sets": [{"exercise": name, "weight": kg, "reps": 8}]}

def own(name, **extra) -> dict:
    return {"name": name, "kind": "lift", "records": "reps", "linked_to": None, **extra}

def own_state(uid) -> dict:
    """{name: hidden} of the person's own exercises."""
    return {e["name"]: e["hidden"] for e in exercises_own.listing(uid)["exercises"]}

def sets_of(uid) -> list[tuple]:
    """(date, exercise, kg) of each live set of the person's."""
    Session, Set = fitness_store.ActivitySession, fitness_store.ActivitySet
    with db.new_session() as s:
        return [tuple(r) for r in s.execute(
            select(Session.date, Exercise.name, Set.weight_kg).join(Session, Set.session_id == Session.id)
            .join(Exercise, Exercise.id == Set.exercise_id)
            .where(Session.user_id == uid, Session.deleted_at.is_(None)).order_by(Session.date, Set.id))]

def undo_all(uid, batch):
    """The undo the page offers, said yes to: its view's code sent back."""
    return import_history.undo(uid, batch, import_history.undo_view(uid, batch)["code"])

def batch_row(uid, batch):
    with db.new_session() as s:
        return s.scalar(select(import_store.Batch).where(import_store.Batch.user_id == uid,
                                                         import_store.Batch.id == batch))

def token_end(uid, batch):
    with db.new_session() as s:
        row = import_file._pending(s, uid, batch_row(uid, batch))
        return row.expires_at if row is not None else None

def staged_rows_end(uid, batch) -> set:
    with db.new_session() as s:
        return set(s.scalars(select(import_store.Stage.expires_at).where(
            import_store.Stage.user_id == uid, import_store.Stage.batch_id == batch)))

@pytest.fixture
def parts(monkeypatch):
    """Sends of more than 2 rows take the plan path, and a part holds at most 2 entries: small runs of a few parts."""
    monkeypatch.setattr(import_parts, "SMALL_ROWS", 2)
    monkeypatch.setattr(import_parts, "PART_ENTRIES", 2)

# ---------------------------------------------------------------- F2: a hidden mark waits for every import naming it

def test_a_hide_at_done_waits_for_a_queued_import_that_names_the_exercise(person, engine, parts):
    """A Spotter export's hidden own exercise is made shown for its rows and hidden once they are written. A second
    import, checked while the first was ready and accepted behind it, names the same exercise: the first's end leaves
    it shown for the second, whose days are written, and the second's end hides it."""
    first = staged(person, [pressed("2026-12-10"), pressed("2026-12-11"), pressed("2026-12-12")], source="spotter",
                   own=[own(HIDDEN, hidden=True)])
    second = staged(person, [pressed("2026-12-13", 60), pressed("2026-12-14", 60), pressed("2026-12-15", 60)])
    assert engine.check() == 2 and run_of(person, first).state == run_of(person, second).state == "ready"
    yes(person, first)
    yes(person, second)
    assert run_of(person, second).state == "queued"
    import_parts.run_until_idle()
    assert run_of(person, first).state == run_of(person, second).state == "done"
    assert run_of(person, second).review_parts == 0
    assert [(on.isoformat(), kg) for on, _, kg in sets_of(person)] == [
        ("2026-12-10", 50), ("2026-12-11", 50), ("2026-12-12", 50), ("2026-12-13", 60), ("2026-12-14", 60),
        ("2026-12-15", 60)]
    assert own_state(person) == {HIDDEN: True}

def test_a_run_stopped_after_a_partial_write_keeps_the_files_hidden_marks(person, engine, parts):
    """Stopped after its first part, the run's undo takes back what it wrote; the exercise the file held hidden comes
    back hidden, as a run written to its end leaves it (the undo's end keeps the marks, import_file.after_undo)."""
    batch = staged(person, [pressed("2026-12-10"), pressed("2026-12-11"), pressed("2026-12-12"),
                            pressed("2026-12-13"), pressed("2026-12-14")], source="spotter",
                   own=[own(HIDDEN, hidden=True)])
    assert engine.check() == 1
    yes(person, batch)
    assert import_parts.run_once() and 0 < run_of(person, batch).entries_written < 5
    assert own_state(person) == {HIDDEN: False}
    ok(undo_all(person, batch))
    import_parts.run_until_idle()
    assert run_of(person, batch).state == "stopped" and sets_of(person) == []
    assert own_state(person) == {HIDDEN: True}

def test_a_cancelled_preview_hands_its_mark_to_an_accepted_import_that_names_the_exercise(person, engine, parts):
    """A shown own exercise a staged preview would hide at its end, named by an import already accepted: the cancel
    leaves it shown for that import, and that import's end hides it."""
    first = staged(person, [pressed("2026-12-10"), pressed("2026-12-11"), pressed("2026-12-12")], source="spotter",
                   own=[own(HIDDEN, hidden=True)])
    second = staged(person, [pressed("2026-12-13", 60), pressed("2026-12-14", 60), pressed("2026-12-15", 60)])
    assert engine.check() == 2
    yes(person, second)
    ok(import_file.cancel(person, first))
    assert own_state(person) == {HIDDEN: False}
    import_parts.run_until_idle()
    assert run_of(person, second).state == "done" and len(sets_of(person)) == 3
    assert own_state(person) == {HIDDEN: True}

# ---------------------------------------------------------------- G5: an undo takes back the own exercises made

def test_an_undo_takes_back_the_own_exercise_nothing_uses_and_its_view_says_which_goes_and_stays(site):
    """An import made two own exercises: one its rows used, one no row named. Its undo view names both, the one that
    goes and the one that stays, and the undo deletes the unused one alone, as a cancel would."""
    client, _, uid, _ = site
    rows = [pressed("2026-12-10", name="Zorbo Row"), pressed("2026-12-11", name="Zorbo Row")]
    batch = staged(uid, rows, own=[own("Zorbo Row"), own("Zorbo Fly")])
    yes(uid, batch)
    assert own_state(uid) == {"Zorbo Row": False, "Zorbo Fly": False}
    view = import_history.undo_view(uid, batch)
    assert view["own"]["line"] == "This import made 2 exercises of your own. Once it is undone, 1 goes and 1 is hidden."
    assert view["own"]["lines"] == [
        "Zorbo Fly goes: nothing of yours names it.",
        "Zorbo Row is hidden, not deleted: only this import's entries name it, and the undo deletes them. "
        "Restoring one of them, or importing the file again, shows it again."]
    page = text_of(client.get(f"{PAGE}?batch={batch}&undo=1").text)
    assert "Your own exercises" in page and "Zorbo Fly goes: nothing of yours names it." in page
    r = post(client, action="undo", batch=str(batch), code=view["code"])
    assert r.status_code == 303
    assert own_state(uid) == {"Zorbo Row": True} and sets_of(uid) == []

def test_an_undo_leaves_an_exercise_the_person_changed_since(person):
    batch = staged(person, [pressed("2026-12-10", name="Zorbo Row")], own=[own("Zorbo Row"), own("Zorbo Fly")])
    yes(person, batch)
    fly = next(e for e in exercises_own.listing(person)["exercises"] if e["name"] == "Zorbo Fly")
    ok(exercises_own.rename(person, fly["id"], "Zorbo Flye", "web"))
    view = import_history.undo_view(person, batch)
    assert "Zorbo Flye stays: it changed since this import made it." in view["own"]["lines"]
    ok(undo_all(person, batch))
    assert set(own_state(person)) == {"Zorbo Row", "Zorbo Flye"}

def test_an_undo_says_a_hidden_exercise_from_the_file_stays_hidden(person):
    """A Spotter export's hidden own exercise, hidden again by the yes: its undo view says it stays hidden, and the
    undo leaves it so, its undone entries still under it."""
    batch = staged(person, [pressed("2026-12-10")], source="spotter", own=[own(HIDDEN, hidden=True)])
    yes(person, batch)
    view = import_history.undo_view(person, batch)
    assert view["own"] == {"line": "This import made 1 exercise of your own. Once it is undone, 1 stays.",
                           "lines": [f"{HIDDEN} stays hidden."]}
    ok(undo_all(person, batch))
    assert own_state(person) == {HIDDEN: True}


def test_the_undo_in_parts_takes_back_the_unused_own_exercise_at_its_end(person, engine, parts):
    batch = staged(person, [pressed("2026-12-10", name="Zorbo Row"), pressed("2026-12-11", name="Zorbo Row"),
                            pressed("2026-12-12", name="Zorbo Row")], own=[own("Zorbo Row"), own("Zorbo Fly")])
    assert engine.check() == 1
    yes(person, batch)
    import_parts.run_until_idle()
    assert run_of(person, batch).state == "done"
    view = import_history.undo_view(person, batch)
    assert view["own"]["lines"][0] == "Zorbo Fly goes: nothing of yours names it."
    ok(undo_all(person, batch))
    import_parts.run_until_idle()
    assert run_of(person, batch).state == "stopped" and own_state(person) == {"Zorbo Row": True}

def test_a_stop_before_anything_is_written_says_both_exercises_go(person, engine, parts):
    """A queued run's own reservation is its own: never counted as a use of what it made (the view reads as the
    stop then does: nothing written, everything its preview made taken back)."""
    other = staged(person, [weigh("2016-01-03", 80), weigh("2016-01-04", 80), weigh("2016-01-05", 80)])
    batch = staged(person, [pressed("2026-12-10", name="Zorbo Row"), pressed("2026-12-11", name="Zorbo Row"),
                            pressed("2026-12-12", name="Zorbo Row")], own=[own("Zorbo Row"), own("Zorbo Fly")])
    assert engine.check() == 2
    yes(person, other)
    yes(person, batch)
    assert run_of(person, batch).state == "queued"
    view = import_history.undo_view(person, batch)
    assert view["own"]["line"] == "This import made 2 exercises of your own. Once it is undone, 2 go."
    ok(undo_all(person, batch))
    assert own_state(person) == {}

def test_after_undo_is_the_seam_for_any_caller(person):
    """The seam itself, called as the runner calls it at the end of an undo: the unused own exercise goes."""
    batch = staged(person, [pressed("2026-12-10", name="Zorbo Row")], own=[own("Zorbo Row"), own("Zorbo Fly")])
    yes(person, batch)
    with db.session_scope() as s:
        row = s.scalar(select(import_store.Batch).where(import_store.Batch.id == batch))
        import_file.after_undo(s, person, row)
    assert own_state(person) == {"Zorbo Row": False}

# ---------------------------------------------------------------- F9: the rows end 24 hours after the send

def test_preview_again_near_the_end_never_keeps_the_rows_past_24_hours(site):
    client, _, uid, clock = site
    batch = staged(uid, [weigh("2026-12-10", 80)])
    end = NOW + timedelta(hours=24)
    clock[0] = NOW + timedelta(hours=23, minutes=50)
    ok(import_file.again(uid, batch))
    assert batch_row(uid, batch).expires_at == end and token_end(uid, batch) == end
    assert staged_rows_end(uid, batch) == {end}
    assert import_file.view(uid, batch)["expires_at"] == end
    clock[0] = end + timedelta(minutes=1)
    assert import_file.view(uid, batch)["status"] == "expired"

def test_a_waiting_for_room_preview_made_late_is_bounded_by_the_rows_end(person, switched, monkeypatch):
    _, clock = switched
    monkeypatch.setattr(exercises_own, "CAP", 1)
    rows = [pressed("2026-12-10", name="Zorbo Row"), pressed("2026-12-11", name="Zorbo Fly")]
    batch = staged(person, rows, own=[own("Zorbo Row"), own("Zorbo Fly")])
    end = NOW + timedelta(hours=24)
    assert token_end(person, batch) == end
    clock[0] = NOW + timedelta(hours=11)  # the same day, so the preview stands as it was drawn
    ok(import_file.resolve(person, batch, import_file.view(person, batch)["version"], {}))
    assert import_file.view(person, batch)["waiting"]
    assert token_end(person, batch) == end and batch_row(person, batch).expires_at == end
    assert staged_rows_end(person, batch) == {end}

# ---------------------------------------------------------------- F11: the page's counts from what was written

def _one_day_to_review(client, uid, engine) -> int:
    """5 weigh-ins on the plan path, ready; a weigh-in written on the first of their days by another import, then the
    yes, and the runner's first part: that day goes to review. The batch."""
    batch = batch_of(post(client, action="stage", rows=send([weigh(f"2016-01-0{k}", 80) for k in range(3, 8)])))
    assert engine.check() == 1
    imported(uid, weigh("2016-01-03", 90))
    assert batch_of(post(client, action="confirm", batch=str(batch),
                         version=import_file.view(uid, batch)["version"])) == batch
    assert import_parts.run_once()
    run = run_of(uid, batch)
    assert run.review_parts == 1 and run.entries_written == 1, (run.review_parts, run.entries_written)
    return batch

def test_waiting_line_leaves_out_days_in_review(site, engine, parts):
    client, _, uid, _ = site
    batch = _one_day_to_review(client, uid, engine)
    at = datetime(2026, 12, 18, 9, tzinfo=timezone.utc)
    set_run(uid, batch, state="waiting", next_attempt_at=at)
    said = text_of(client.get(f"{PAGE}?batch={batch}").text)
    assert ("1 of 5 written. The other 3 are written by themselves from about 18 Dec, 9:00 am: Spotter imports up "
            "to 50,000 entries in any 24 hours.") in said, said

def test_a_done_run_with_a_kept_day_says_the_rows_it_wrote_and_where_the_other_went(site, engine, parts):
    client, _, uid, _ = site
    batch = _one_day_to_review(client, uid, engine)
    import_parts.run_until_idle()
    with db.new_session() as s:
        number = s.scalar(select(import_store.Part.number).where(import_store.Part.user_id == uid,
                                                                 import_store.Part.batch_id == batch,
                                                                 import_store.Part.state == "review"))
    assert batch_of(post(client, action="keep", batch=str(batch), part=str(number))) == batch
    said = text_of(client.get(f"{PAGE}?batch={batch}").text)
    assert ("Imported 4 rows were written. 0 already there, 0 held on days Spotter already had, 0 changed, 0 "
            "refused, 0 left out. 1 row was not written: Spotter kept your entries on its day.") in said, said

# ---------------------------------------------------------------- G2 and G3: the file's lines

REASON = "A row has fewer cells than the header"

def test_a_send_with_neither_new_field_posts_as_before():
    data = data_of(send([weigh("2026-12-10", 80)]))
    assert "left_lines" not in data and "row_lines" not in data

def test_posted_keeps_both_fields_in_their_shape():
    text = send([weigh("2026-12-10", 80), weigh("2026-12-11", 80)], left_out=[{"reason": REASON, "rows": 9}],
                left_lines=[{"reason": REASON, "lines": [14, 15, 22], "dates": ["2026-12-01", "2026-12-02"]}],
                row_lines=[[[3, 3]], [[4, 5], [9, 9]]])
    data = data_of(text)
    assert data["left_lines"] == [{"reason": REASON, "lines": [14, 15, 22], "dates": ["2026-12-01", "2026-12-02"]}]
    assert data["row_lines"] == [[[3, 3]], [[4, 5], [9, 9]]]

BAD = {
    "left_lines not a list": {"left_lines": {}},
    "a reason not left out": {"left_lines": [{"reason": "Another", "lines": [1], "dates": []}]},
    "a reason twice": {"left_lines": [{"reason": REASON, "lines": [1], "dates": []}] * 2},
    "a key more": {"left_lines": [{"reason": REASON, "lines": [1], "dates": [], "rows": 1}]},
    "a line as text": {"left_lines": [{"reason": REASON, "lines": ["14"], "dates": []}]},
    "a line of 0": {"left_lines": [{"reason": REASON, "lines": [0], "dates": []}]},
    "a line as true": {"left_lines": [{"reason": REASON, "lines": [True], "dates": []}]},
    "11 lines": {"left_lines": [{"reason": REASON, "lines": list(range(1, 12)), "dates": []}]},
    "a day not a day": {"left_lines": [{"reason": REASON, "lines": [1], "dates": ["2026-02-30"]}]},
    "11 days": {"left_lines": [{"reason": REASON, "lines": [1], "dates": ["2026-12-01"] * 11}]},
    "row_lines shorter than rows": {"row_lines": [[[1, 1]]]},
    "row_lines not a list": {"row_lines": "1-2"},
    "a run backwards": {"row_lines": [[[5, 4]], [[6, 6]]]},
    "a run of 3": {"row_lines": [[[1, 2, 3]], [[6, 6]]]},
    "a run from 0": {"row_lines": [[[0, 1]], [[6, 6]]]},
    "51 runs": {"row_lines": [[[k, k] for k in range(1, 103, 2)], [[200, 200]]]},
}

@pytest.mark.parametrize("name", list(BAD))
def test_posted_refuses_either_field_in_another_shape(name):
    text = send([weigh("2026-12-10", 80), weigh("2026-12-11", 80)], left_out=[{"reason": REASON, "rows": 9}],
                **BAD[name])
    data, why = import_file.posted(text)
    assert data is None and why == "The rows could not be read. Pick the file again.", name

def test_the_preview_names_the_lines_and_days_of_rows_left_out(person):
    batch = staged(person, [weigh("2026-12-10", 80)], left_out=[{"reason": REASON, "rows": 9},
                                                              {"reason": "An empty row", "rows": 2}],
                   left_lines=[{"reason": REASON, "lines": [14, 15, 22], "dates": ["2026-12-01", "2026-12-02"]}])
    left = next(g for g in import_file.view(person, batch)["groups"] if g["key"] == "left_out")
    assert left["rows"] == 11
    assert left["examples"] == [f"{REASON}: 9", "Lines 14, 15 and 22, and 6 more. Their days: Tue 1 Dec and Wed 2 Dec.",
                                "An empty row: 2"]

def _refused_session(**fields) -> list:
    return [{"kind": "lift_session", "date": "2026-12-10", "sets": [
        {"exercise": "Back Squat", "weight": 100, "reps": 5}, {"exercise": "Back Squat", "weight": 100, "reps": -5},
        {"exercise": "Back Squat", "weight": 100, "reps": 5}]}, weigh("2026-12-11", 80)]

def test_a_refusal_names_its_file_line_and_is_counted_in_file_rows(person):
    batch = staged(person, _refused_session(), row_lines=[[[10, 12]], [[13, 13]]])
    invalid = next(g for g in import_file.view(person, batch)["groups"] if g["key"] == "invalid")
    assert invalid["rows"] == 1
    assert len(invalid["examples"]) == 1 and invalid["examples"][0].startswith("Line 11: "), invalid["examples"]

def test_a_refusal_with_lines_that_do_not_match_its_sets_names_the_rows_lines(person):
    batch = staged(person, _refused_session(), row_lines=[[[10, 11], [14, 14]], [[13, 13]]])
    invalid = next(g for g in import_file.view(person, batch)["groups"] if g["key"] == "invalid")
    assert invalid["rows"] == 1 and invalid["examples"][0].startswith("Line 11: "), invalid["examples"]
    batch = staged(person, _refused_session(), row_lines=[[[10, 11]], [[13, 13]]])
    invalid = next(g for g in import_file.view(person, batch)["groups"] if g["key"] == "invalid")
    assert invalid["rows"] == 2 and invalid["examples"][0].startswith("Lines 10 and 11, set 2: "), invalid["examples"]

def test_a_refusal_with_no_lines_sent_says_its_row_as_today(person):
    batch = staged(person, _refused_session())
    invalid = next(g for g in import_file.view(person, batch)["groups"] if g["key"] == "invalid")
    assert invalid["rows"] == 1 and invalid["examples"][0].startswith("Row 1, set 2: "), invalid["examples"]

def test_the_lines_survive_a_waiting_preview_that_leaves_a_name_out(person, monkeypatch):
    """Leaving a name's rows out of a waiting preview takes those rows out: each row left keeps its own lines."""
    monkeypatch.setattr(exercises_own, "CAP", 1)
    rows = [pressed("2026-12-10", name="Zorbo Row"), pressed("2026-12-11", name="Zorbo Fly"),
            _refused_session()[0]]
    batch = staged(person, rows, own=[own("Zorbo Row"), own("Zorbo Fly")],
                   row_lines=[[[2, 2]], [[3, 3]], [[4, 6]]])
    view = import_file.view(person, batch)
    at = next(n["at"] for n in view["waiting"]["names"] if n["name"] == "Zorbo Row")
    ok(import_file.resolve(person, batch, view["version"], {str(at): ("leave", None)}))
    invalid = next(g for g in import_file.view(person, batch)["groups"] if g["key"] == "invalid")
    assert invalid["rows"] == 1 and invalid["examples"][0].startswith("Line 5: "), invalid["examples"]

# ---------------------------------------------------------------- G6: two words

def test_a_lift_with_no_sets_in_the_last_year_says_no_sets(site):
    client, _, uid, _ = site
    batch = staged(uid, [{"kind": "lift_session", "date": "2026-12-10", "sets": [
        {"exercise": "Back Squat", "weight": 100, "reps": 5}]}])
    page = client.get(f"{PAGE}?batch={batch}").text
    assert '<td class="num">100 kg</td><td class="num">No sets</td>' in page and ">None<" not in page

@pytest.mark.parametrize("with_food", [False, True])
def test_the_undo_names_food_only_for_an_import_with_food(site, with_food):
    client, _, uid, _ = site
    rows = [weigh("2026-12-10", 80)] + ([food("2026-12-10")] if with_food else [])
    batch = staged(uid, rows)
    yes(uid, batch)
    said = text_of(client.get(f"{PAGE}?batch={batch}&undo=1").text)
    assert "Entries the import wrote" in said
    assert ("each food its own entry" in said) == with_food
