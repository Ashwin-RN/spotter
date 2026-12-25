"""An import keeps what can be kept, on the page and in a chat: a refused set leaves the session's other sets in; a row
given as an exact moment is the same entry after the person's time zone changed; a cardio row's speed has a unit of its
own; and stored import data that cannot be read is logged by the error's type alone. Made-up data; no network; the clock
is frozen at the neighbours' NOW."""

import json
import logging
import re

import pytest
from sqlalchemy import select, update

from app import db, fitness_store, import_store, measure_store, services, weight_store
from app.services import exercises_own, import_file, import_parts, import_undo, imports
from tests.test_import_parts_page import PAGE, batch_of, post, sent, text_of
from tests.test_rebirth_import_batch import asked, imported, preview, undo, write
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

ON = "2026-12-01"


def lift(*sets, on=ON, **extra):
    return {"kind": "lift_session", "date": on, "sets": [dict(zip(("exercise", "weight", "reps"), x)) for x in sets],
            **extra}


GOOD = [("Back Squat", 100, 5), ("Back Squat", 100, 5), ("Bench Press", 60, 8)]
BAD = ("Bench Press", 60, 5000)  # no set has 5,000 reps


def sessions(uid) -> list:
    """[[(set number, kg, reps), ...], ...] of the live sessions, by date, each session's sets sorted."""
    with db.new_session() as s:
        return [sorted((y.set_number, y.weight_kg, y.reps) for y in x.sets) for x in s.scalars(
            select(fitness_store.ActivitySession).where(
                fitness_store.ActivitySession.user_id == uid, fitness_store.ActivitySession.deleted_at.is_(None))
            .order_by(fitness_store.ActivitySession.date, fitness_store.ActivitySession.id))]


@pytest.fixture(params=["at once", "in parts"])
def way(request, monkeypatch):
    if request.param == "in parts":
        monkeypatch.setattr(import_parts, "SMALL_ENTRIES", 0)
    return request.param


def stage(client, *rows, **extra) -> int:
    body = {**json.loads(sent(*rows)), **extra}
    batch = batch_of(post(client, action="stage", rows=json.dumps(body)))
    import_parts.run_until_idle()
    return batch


def yes(client, uid, batch) -> None:
    r = post(client, action="confirm", batch=str(batch), version=import_file.view(uid, batch)["version"])
    assert r.status_code == 303, r.text[-500:]
    import_parts.run_until_idle()


def counted(view) -> dict:
    return {g["key"]: g["rows"] for g in view["groups"] if g["rows"]}


# ---------------------------------------------------------------- a refused set

def test_a_refused_set_leaves_the_sessions_other_sets_in_and_the_page_names_its_line(site, way):
    client, _, uid, _ = site
    row = lift(*GOOD[:2], BAD, GOOD[2])
    lines = {"row_lines": [[[2, 5]]], "line_sets": [[1, [1, 1, 1, 1]]]}
    batch = stage(client, row, **lines)
    view = import_file.view(uid, batch)
    # one sent row of 4 lines decided in parts: each line counts once, by what became of its set
    assert counted(view) == {"ready": 3, "invalid": 1} and "not_exact" not in view and view["writes"] == 1
    [said] = [x for g in view["groups"] if g["key"] == "invalid" for x in g["examples"]]
    assert said.startswith("Line 4: reps 5000") and said.endswith("Only this set is left out of the session."), said
    yes(client, uid, batch)
    assert sessions(uid) == [[(1, 60, 8), (1, 100, 5), (2, 100, 5)]]
    again = import_file.view(uid, stage(client, row, **lines))
    assert counted(again) == {"duplicate": 3, "invalid": 1} and again["writes"] == 0


def test_a_refused_set_in_a_chat_leaves_the_others_in_and_the_answer_names_it(person):
    row = lift(GOOD[0], BAD, ("Bench Press", "ten", 5), GOOD[2])
    shown = ok(preview(person, row))
    assert shown["counts"]["lift_session"] == {"written": 1, "already_there": 0, "day_taken": 0, "failed": 1}
    [failed] = shown["failed"]
    assert "Set 2: reps 5000" in failed["message"] and "Set 3: weight 'ten'" in failed["message"]
    assert failed["message"].endswith("Only these 2 sets are left out of the session.")
    assert set(failed) == {"row", "kind", "date", "error", "message", "fix"}
    ok(write(person, shown["token"], row))
    assert sessions(person) == [[(1, 60, 8), (1, 100, 5)]]


TO_ADD = "To add what was refused, correct it and log it for its date."


def food(*entries, on=ON) -> dict:
    return {"kind": "food_entry", "date": on, "entries": [
        {"description": name, "kcal": kcal, "meal": "lunch"} for name, kcal in entries]}


def test_a_row_kept_in_part_counts_once_and_what_was_refused_of_it_is_said_beside(person):
    """One rule for a session's sets and a day's foods."""
    rows = [lift(GOOD[0], BAD, BAD), food(("Rice", 300), ("Dal", "lots")), lift(GOOD[0], on="2026-12-02"),
            lift(BAD, on="2026-12-03"), food(("Dal", "lots"), on="2026-12-04")]
    shown = ok(preview(person, *rows))
    assert ("Would write 2 lift sessions and 1 food entry. 2 rows were refused. 2 sets and 1 food in 2 rows were refused, "
            "not the whole rows: the others would go in. To bring in what was refused too, correct it and preview again. "
            "The heaviest") in shown["summary"], shown["summary"]
    done = ok(write(person, shown["token"], *rows))
    assert done["summary"] == (
        "Imported 3 of 5 rows from 1 to 4 Dec: 2 lift sessions and 1 food entry. 2 were refused. 2 sets and 1 food in 2 "
        f"rows were refused, not the whole rows: the others went in. {TO_ADD} Nothing was replaced.")
    again = imported(person, rows[1])
    assert again["summary"] == ("Nothing new: the row on Tue 1 Dec is already there. 1 food in 1 row was refused, not the "
                                f"whole row: the others are already there. {TO_ADD}")


def test_a_row_kept_in_part_on_a_day_already_held_never_says_its_others_went_in(person):
    imported(person, lift(GOOD[2]), food(("Soup", 200)))
    done = imported(person, lift(GOOD[0], BAD), food(("Rice", 300), ("Dal", "lots")))
    assert done["row_outcomes"]["day_taken"] == 2
    assert (f"1 set and 1 food in 2 rows were refused, not the whole rows: the others were left out too. {TO_ADD}"
            in done["summary"]), done["summary"]


def test_what_was_refused_of_a_row_is_added_by_hand_and_the_corrected_file_then_doubles_nothing(person):
    """The way the answer names."""
    imported(person, lift(GOOD[0], BAD), food(("Rice", 300), ("Dal", "lots"), ("Curd", 90)))
    ok(services.log_lifts(person, {"date": ON, "sets": [{"exercise": "Bench Press", "weight_kg": 60, "reps": 5}]}, "claude"))
    ok(services.log_food(person, {"date": ON, "entries": [{"description": "Dal", "kcal": 200, "meal": "lunch"}]}, "claude"))
    [day] = services.get_log(person, ON, 1)["days"]
    assert len(day["sessions"]) == 1 and len(sessions(person)[0]) == 2 and day["food"]["total_kcal"] == 590
    again = imported(person, lift(GOOD[0], ("Bench Press", 60, 5)), food(("Rice", 300), ("Dal", 200), ("Curd", 90)))
    assert again["row_outcomes"] == {"written": 0, "already_there": 2, "day_taken": 0, "failed": 0, "changed": 0}, again
    [day] = services.get_log(person, ON, 1)["days"]
    assert len(day["sessions"]) == 1 and day["food"]["total_kcal"] == 590


def test_a_repeated_set_is_refused_with_its_repeats(site):
    client, _, uid, _ = site
    row = lift(GOOD[0], BAD, GOOD[2])
    row["sets"][1]["times"] = 3
    view = import_file.view(uid, stage(client, row, row_lines=[[[2, 6]]], line_sets=[[1, [1, 1, 1, 1, 1]]]))
    [said] = [x for g in view["groups"] if g["key"] == "invalid" for x in g["examples"]]
    assert said.endswith("Only these 3 sets are left out of the session."), said


@pytest.mark.parametrize("row, why", [
    (lift(BAD, BAD), "reps 5000"),
    (lift(GOOD[0], BAD, notes="x" * 2001), "notes"),
    (lift(GOOD[0], ("Moon Press", 60, 5)), "Moon Press"),
], ids=["no good set", "its note", "a name Spotter does not know"])
def test_what_is_not_one_sets_still_refuses_the_session_whole(person, row, why):
    shown = ok(preview(person, row))
    assert shown["counts"]["lift_session"]["written"] == 0 and why in shown["failed"][0]["message"]


# ---------------------------------------------------------------- an exact moment, after a time zone change

LATE = "2026-12-10T23:30:00Z"  # 11 Dec in Kolkata, 10 Dec in London and Los Angeles
MOMENTS = {
    "bodyweight": {"kind": "bodyweight", "date": LATE, "weight": 80},
    "steps": {"kind": "measurement", "date": LATE, "measurement_kind": "steps", "value": 4000},
    "sleep": {"kind": "measurement", "date": LATE, "measurement_kind": "sleep_hours", "value": 7},
    "lift_session": lift(*GOOD, on=LATE),
    "food_entry": {"kind": "food_entry", "date": LATE, "entries": [
        {"description": "Rice", "kcal": 300, "meal": "dinner"}, {"description": "Dal", "kcal": 200, "meal": "dinner"}]},
    "cardio_entry": {"kind": "cardio_entry", "date": LATE, "exercise": "Outdoor Run", "minutes": 30, "distance": 5},
}


def zone(uid, name):
    assert "error" not in services.update_settings(uid, {"time_zone": name}, "web")


@pytest.mark.parametrize("source", [None, "a1"], ids=["no id", "an id"])
@pytest.mark.parametrize("kind", MOMENTS)
def test_the_same_moment_is_the_same_entry_after_a_time_zone_change(person, kind, source):
    row = {**MOMENTS[kind], **({"source": {"namespace": "app", "id": source}} if source else {})}
    zone(person, "Asia/Kolkata")
    assert imported(person, row)["from"] == "2026-12-11"
    for name in ("America/Los_Angeles", "Asia/Kolkata", "Pacific/Auckland"):
        zone(person, name)
        again = ok(preview(person, row))
        assert again["row_outcomes"] == {"written": 0, "already_there": 1, "day_taken": 0, "failed": 0, "changed": 0}, name


def test_a_deleted_moment_stays_deleted_and_one_an_undo_took_back_is_written_on_its_day_now(person):
    zone(person, "Asia/Kolkata")
    row = MOMENTS["cardio_entry"]
    batch = imported(person, row)["batch"]["id"]
    zone(person, "UTC")
    ok(undo(person, batch))
    again = imported(person, row)
    assert again["row_outcomes"]["written"] == 1 and again["from"] == "2026-12-10"
    with db.session_scope() as s:
        s.execute(update(fitness_store.ActivityCardio).where(fitness_store.ActivityCardio.user_id == person).values(
            deleted_at=NOW))
    zone(person, "Asia/Kolkata")
    assert ok(preview(person, row))["row_outcomes"]["already_there"] == 1


def test_two_moments_with_the_same_number_each_keep_their_own_entry(person):
    early = {**MOMENTS["bodyweight"], "date": "2026-12-11T10:00:00Z"}
    zone(person, "Asia/Kolkata")
    imported(person, MOMENTS["bodyweight"], early)
    zone(person, "UTC")
    new = {**early, "date": "2026-12-12T10:00:00Z"}
    again = ok(preview(person, MOMENTS["bodyweight"], early, new))
    assert again["row_outcomes"]["already_there"] == 2 and again["row_outcomes"]["written"] == 1


def test_a_date_alone_and_a_moment_with_its_own_offset_keep_their_date(person):
    zone(person, "Asia/Kolkata")
    rows = [{"kind": "bodyweight", "date": "2026-12-08", "weight": 80},
            {"kind": "bodyweight", "date": "2026-12-09T23:30:00+05:30", "weight": 81}]
    imported(person, *rows)
    zone(person, "America/Los_Angeles")
    again = ok(preview(person, *rows))
    assert again["row_outcomes"]["already_there"] == 2 and (again["from"], again["to"]) == ("2026-12-08", "2026-12-09")


# ---------------------------------------------------------------- a speed's own unit

def cardio(units=None, **numbers):
    return {"kind": "cardio_entry", "date": ON, "exercise": "Outdoor Run", "minutes": 30, **numbers,
            **({"units": units} if units else {})}


def test_a_speed_names_its_own_unit_beside_a_distance_in_another(site, way):
    client, _, uid, _ = site
    batch = stage(client, cardio({"speed_unit": "mi"}, distance=5, speed=6.214),
                  cardio({"speed_unit": "mi"}, speed=6.214) | {"date": "2026-12-02"}, units={"distance_unit": "km"})
    assert "distances in km and mi" in import_file.view(uid, batch)["units"]
    yes(client, uid, batch)
    with db.new_session() as s:
        kept = s.execute(select(fitness_store.ActivityCardio.distance_km, fitness_store.ActivityCardio.speed_kmh).where(
            fitness_store.ActivityCardio.user_id == uid).order_by(fitness_store.ActivityCardio.date)).all()
    assert [(km, round(speed, 1)) for km, speed in kept] == [(5, 10), (None, 10)]


def test_a_speed_that_does_not_fit_is_quoted_in_the_units_it_was_sent_in(site):
    client, _, uid, _ = site
    view = import_file.view(uid, stage(client, cardio({"speed_unit": "mi"}, distance=5, speed=12),
                                       units={"distance_unit": "km"}))
    [said] = [x for g in view["groups"] if g["key"] == "invalid" for x in g["examples"]]
    assert "speed 12 mi an hour does not match 5 km in 30 minutes, which is 6.2 mi an hour." in said, said


@pytest.mark.parametrize("row, why", [
    (cardio({"speed_unit": "knots"}, distance=5, speed=6), "speed_unit 'knots' is not a unit"),
    ({**lift(GOOD[0]), "units": {"speed_unit": "mi"}}, "units must name weight_unit, distance_unit or length_unit."),
], ids=["not a unit", "not a cardio row"])
def test_a_speed_unit_is_a_cardio_rows_and_km_or_mi(site, row, why):
    client, _, uid, _ = site
    view = import_file.view(uid, stage(client, row))
    assert counted(view) == {"invalid": 1}
    assert why in [x for g in view["groups"] if g["key"] == "invalid" for x in g["examples"]][0]


# ---------------------------------------------------------------- how the page read the file

def test_the_preview_shows_how_the_page_read_the_file_and_no_other_shape_is_taken(site, way):
    client, _, uid, _ = site
    line = "The sets of one day are one workout <b>."
    batch = stage(client, lift(*GOOD), read_as=[line])
    assert import_file.view(uid, batch)["read_as"] == [line]
    assert "The sets of one day are one workout &lt;b&gt;." in client.get(f"{PAGE}?batch={batch}").text
    assert "read_as" not in import_file.view(uid, stage(client, lift(*GOOD, on="2026-12-02")))
    for bad in ("text", [1], [""], ["x" * 401], ["a"] * 11, ["a\nb"], {"a": 1}):
        body, why = import_file.posted(json.dumps({**json.loads(sent(lift(*GOOD))), "read_as": bad}))
        assert body is None and why, bad


# ---------------------------------------------------------------- stored data that cannot be read

PRIVATE = '{"own": private words'


def logged(caplog, name) -> list:
    return [r.getMessage() for r in caplog.records if r.name == name and r.levelno == logging.WARNING]


def test_stored_import_data_that_cannot_be_read_is_logged_by_type_alone(site, caplog, monkeypatch):
    client, _, uid, _ = site
    caplog.set_level(logging.WARNING)
    batch = stage(client, lift(*GOOD))
    with db.session_scope() as s:
        row = s.get(import_store.Batch, batch)
        s.execute(import_store.Stage.__table__.delete().where(import_store.Stage.batch_id == batch))
        s.execute(update(weight_store.pending).where(weight_store.pending.c.user_id == uid).values(payload=PRIVATE))
        s.flush()
        assert import_file._batch_rows(s, uid, row) == []
        row.status, row.made = "undone", PRIVATE
        assert import_undo.said_counts(row) == {}
        s.rollback()
    routine = type("Routine", (), {"lifts": PRIVATE})()
    assert exercises_own._names_in(routine) == set()
    told = {name: logged(caplog, f"app.services.{name}") for name in ("import_file", "import_undo", "exercises_own")}
    assert all(len(x) == 1 and x[0].endswith("JSONDecodeError") for x in told.values()), told
    assert "private words" not in caplog.text


def test_a_previews_stored_names_that_cannot_be_read_are_logged_and_the_write_is_refused(person, caplog):
    row = lift(("Moon Press", 60, 5))
    shown = ok(services.import_entries(person, asked(row, own=["Moon Press"]), "claude"))
    with db.session_scope() as s:
        s.execute(update(weight_store.pending).where(weight_store.pending.c.user_id == person).values(payload=PRIVATE))
    out = services.import_entries(person, asked(row, dry=False, token=shown["token"],
                                                own=["Moon Press"]), "claude")
    assert "error" in out and logged(caplog, "app.services.imports") == [
        "An import preview's stored names could not be read: JSONDecodeError"]
    assert "private words" not in caplog.text


def test_a_file_of_moments_sent_again_from_the_page_after_a_time_zone_change_writes_nothing(site, way):
    client, _, uid, _ = site
    zone(uid, "Asia/Kolkata")
    rows = list(MOMENTS.values())
    yes(client, uid, stage(client, *rows))
    zone(uid, "America/Los_Angeles")
    again = import_file.view(uid, stage(client, *rows))
    assert counted(again) == {"duplicate": len(rows)} and again["writes"] == 0
