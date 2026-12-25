"""A day is judged as it will stand after a change, by what goes and what comes of it (measure.judged): an undo of an
import, an import's preview and its write, an edit and a restore. With it the rules beside it: the file's day is the
file's rows, an imported row is known by what its file said, an edit is of a live row, what was sent is held to each other,
no part of an import runs for an account that may not write, and what an undo can read is what is counted.

Each rule is held for every kind that goes the same way. Every store switched; made-up data; no network; the clock is
frozen."""

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from alembic import command
from sqlalchemy import select, update

from app import config, db, exercises, import_store, main, measure_store, rules, services, web, weight_store
from app.models import User
from app.services import consent, context_activity, import_file, import_parts, import_undo, memory
from tests.conftest import LIVE, TEST_DIR, alembic_config, claims, live_database, rpc, settings, sign
from tests.test_web import only_user, post, seam, sign_in, web_client  # noqa: F401 - fixtures among them

NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
ON, NEXT, LATER = "2026-12-01", "2026-12-02", "2026-12-10"
UNITS = {"weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}
ADDING = {"steps": 1, "water_ml": 10}  # each kind that adds up over a day, and what its numbers here are divided by
ONE_A_DAY = {"waist": (80, 84), "hips": (90, 94), "chest": (100, 104), "arm": (30, 34), "thigh": (50, 54),
             "sleep_hours": (7, 8), "resting_hr": (60, 64)}


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    now = [NOW]
    monkeypatch.setattr(db, "utcnow", lambda: now[0])
    import_parts._turns.clear()
    import_parts._settled_at = None
    yield now
    import_parts._turns.clear()
    import_parts._settled_at = None


@pytest.fixture
def uid(make_user):
    return make_user().id


@pytest.fixture(params=["at once", "in parts"])
def way(request, monkeypatch):
    """How the import page writes a file: in the yes's own request, or by the runner."""
    if request.param == "in parts":
        monkeypatch.setattr(import_parts, "SMALL_ENTRIES", 0)
    return request.param


def ok(out):
    assert "error" not in out and "errors" not in out, out
    return out


# ---------------------------------------------------------------- the import page, as its forms call it

def stage(uid, *rows) -> int:
    data, why = import_file.posted(json.dumps({"rows": list(rows), "units": UNITS}))
    assert why is None, why
    batch = ok(import_file.stage(uid, data))["batch"]
    import_parts.run_until_idle()
    return batch


def take_the_files(uid, batch) -> None:
    ok(import_file.choose(uid, batch, import_file.view(uid, batch)["version"], "all", None, None, "file"))
    import_parts.run_until_idle()


def say_yes(uid, batch) -> dict:
    out = import_file.confirm(uid, batch, import_file.view(uid, batch)["version"])
    import_parts.run_until_idle()
    return out


def bring_in(uid, *rows, file=False) -> int:
    batch = stage(uid, *rows)
    if file:
        take_the_files(uid, batch)
    ok(say_yes(uid, batch))
    return batch


def undo(uid, batch) -> dict:
    out = ok(import_undo.confirm(uid, batch, ok(import_undo.preview(uid, batch))["code"]))
    import_parts.run_until_idle()
    return out


def measured(kind, on, value, **more) -> dict:
    return {"kind": "measurement", "date": on, "measurement_kind": kind, "value": value, **more}


def live(uid, kind) -> list:
    with db.new_session() as s:
        return [e.value for e in measure_store.live(s, uid, kinds=(kind,))]


def day_of(uid, kind, on=ON):
    with db.new_session() as s:
        return {d.date.isoformat(): d.value for d in measure_store.days(s, uid, kinds=(kind,))}.get(on)


def every_live(uid) -> dict:
    """{kind: [(id, revision) of each live entry]} over the five kinds an import writes."""
    with db.new_session() as s:
        return {kind: [tuple(row) for row in s.execute(select(model.id, model.revision).where(
            model.user_id == uid, model.deleted_at.is_(None)).order_by(model.id))]
            for kind, model in import_store.destinations().items()}


# ---------------------------------------------------------------- an undo gives a day back whole

@pytest.mark.parametrize("kind", ADDING)
def test_an_undo_gives_a_valid_day_back_whole(uid, way, kind):
    """rebirth.md, P4a: "the batch's undo puts them back"."""
    part = ADDING[kind]

    def said(value, hour, mode="total"):
        return ok(services.log_measurement(uid, {"kind": kind, "value": value // part, "date": ON, "mode": mode,
                                                 "occurred_at": f"{ON}T{hour}:00:00+00:00"}, "web"))["id"]

    first = said(1_000, "08")
    said(20_000, "12", "increment")
    said(5_000, "10")
    ok(services.edit_entry(uid, "measurement", first, {"value": 190_000 // part, "revision": 1}, "web"))
    assert day_of(uid, kind) == 25_000 // part
    batch = bring_in(uid, measured(kind, ON, 30_000 // part), file=True)
    assert day_of(uid, kind) == 30_000 // part
    undo(uid, batch)
    assert (day_of(uid, kind), sorted(live(uid, kind))) == (
        25_000 // part, [5_000 // part, 20_000 // part, 190_000 // part])


TWO = {"bodyweight": [{"weight": 70}, {"weight": 71}], "food_entry": [{"entries": [
    {"description": "Rice", "kcal": 500, "meal": "lunch"}, {"description": "Dal", "kcal": 200, "meal": "lunch"}]}],
       "cardio_entry": [{"exercise": "Outdoor Run", "minutes": 30}, {"exercise": "Outdoor Run", "minutes": 20}],
       "lift_session": [{"sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5}]},
                        {"sets": [{"exercise": "Back Squat", "weight": 90, "reps": 5}]}],
       "measurement": [{"measurement_kind": "waist", "value": 80}, {"measurement_kind": "hips", "value": 90}]}
OTHER = {"bodyweight": {"weight": 72}, "food_entry": {"entries": [{"description": "Soup", "kcal": 300,
                                                                   "meal": "dinner"}]},
         "cardio_entry": {"exercise": "Outdoor Run", "minutes": 40},
         "lift_session": {"sets": [{"exercise": "Back Squat", "weight": 80, "reps": 5}]},
         "measurement": {"measurement_kind": "waist", "value": 82}}


@pytest.mark.parametrize("kind", TWO)
def test_an_undo_gives_a_day_of_any_other_kind_back_whole(uid, way, kind):
    """The kinds with no range over a day."""
    bring_in(uid, *({"kind": kind, "date": ON, **row} for row in TWO[kind]))
    before = [entry for entry, _ in every_live(uid)[kind]]
    assert len(before) == 2
    batch = bring_in(uid, {"kind": kind, "date": ON, **OTHER[kind]}, file=True)
    assert [entry for entry, _ in every_live(uid)[kind]] != before
    undo(uid, batch)
    assert [entry for entry, _ in every_live(uid)[kind]] == before


@pytest.mark.parametrize("kind", ADDING)
def test_a_day_an_undo_can_not_give_back_is_left_as_it_is_and_said(uid, way, kind):
    """150,000 was there, the file's 30,000 took its place, and 100,000 more was logged since: with the 150,000 back the
    day would be past its limit. Nothing of the day moves, and the preview says so before the yes."""
    part = ADDING[kind]
    first = ok(services.log_measurement(uid, {"kind": kind, "value": 150_000 // part, "date": ON}, "web"))["id"]
    batch = bring_in(uid, measured(kind, ON, 30_000 // part), measured(kind, NEXT, 7_000 // part), file=True)
    ok(services.log_measurement(uid, {"kind": kind, "value": 100_000 // part, "date": ON, "mode": "increment"}, "web"))
    assert day_of(uid, kind) == 130_000 // part
    shown = ok(import_undo.preview(uid, batch))
    assert len(shown["kept"]) == 2 and first in [m["id"] for m in shown["kept"]]
    assert {m["why"] for m in shown["kept"]} == {"out_of_range"}
    undo(uid, batch)
    assert day_of(uid, kind) == 130_000 // part and day_of(uid, kind, NEXT) is None
    with db.new_session() as s:
        left = s.scalar(select(import_store.Undo).where(import_store.Undo.batch_id == batch))
    assert (left.reverted, left.kept) == (1, 2)


@pytest.mark.parametrize("size", [1, 2, 2_000])
def test_a_day_is_undone_whole_wherever_a_part_of_the_undo_is_cut(uid, monkeypatch, size):
    """The import's 0 holds back the 210,000 logged at earlier hours since. Without the 0 the day would be past its limit,
    so the 3,000 beside it stays too, and the other day goes."""
    monkeypatch.setattr(import_parts, "SMALL_ENTRIES", 0)
    batch = bring_in(uid, measured("steps", ON, 0), measured("steps", NEXT, 4_000), measured("steps", ON, 3_000))
    for hour, value, mode in (("08", 150_000, "total"), ("09", 60_000, "increment")):
        ok(services.log_measurement(uid, {"kind": "steps", "value": value, "date": ON, "mode": mode,
                                          "occurred_at": f"{ON}T{hour}:00:00+00:00"}, "web"))
    assert (day_of(uid, "steps"), day_of(uid, "steps", NEXT)) == (3_000, 4_000)
    monkeypatch.setattr(import_parts, "UNDO_PART", size)
    undo(uid, batch)
    assert (day_of(uid, "steps"), day_of(uid, "steps", NEXT)) == (3_000, None)


# ---------------------------------------------------------------- the same row again is the entry it wrote

MOMENT = "2026-12-01T00:30:00Z"  # 1 December in UTC, 30 November in Los Angeles
ROWS = {"bodyweight": {"weight": 70}, "measurement": {"measurement_kind": "waist", "value": 80},
        "steps": {"kind": "measurement", "measurement_kind": "steps", "value": 9000},
        "lift_session": {"sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5}]},
        "food_entry": {"entries": [{"description": "Rice", "kcal": 500, "meal": "lunch"}]},
        "cardio_entry": {"exercise": "Outdoor Run", "minutes": 30, "distance": 5}}


def sent_again(uid, name, *, sourced=False, moved=True, west=True) -> tuple[dict, bool]:
    """The row imported in UTC, and sent again after the person moved to Los Angeles (west) and put the entry on
    another day (moved): (the second preview's outcomes, whether its yes left the record as it was)."""
    row = {"kind": name, "date": MOMENT, **ROWS[name]}
    if sourced:
        row["source"] = {"namespace": "scale", "id": "one"}

    def asked(**more):
        return services.import_entries(uid, {"rows": [row], **UNITS, **more}, "claude")

    ok(asked(dry_run=False, token=ok(asked())["token"]))
    with db.new_session() as s:
        entry = s.scalar(select(import_store.destinations()[row["kind"]].id))
    if west:
        ok(services.update_settings(uid, {"time_zone": "America/Los_Angeles"}, "web"))
    if moved:
        ok(services.edit_entry(uid, row["kind"], entry, {"date": NEXT, "revision": 1}, "web"))
    before = every_live(uid)
    again = ok(asked())
    asked(dry_run=False, token=again["token"])
    return again["row_outcomes"], every_live(uid) == before


@pytest.mark.parametrize("sourced", [False, True], ids=["no source id", "a source id"])
@pytest.mark.parametrize("name", ROWS)
def test_an_imported_row_moved_to_another_day_is_not_written_twice_after_a_change_of_time_zone(uid, name, sourced):
    """can-and-cant-switched.md, "Each answer holds after a change of time zone too": moved to another date, "Already
    there: not written again on its first date"."""
    _, as_it_was = sent_again(uid, name, sourced=sourced)
    assert as_it_was


@pytest.mark.parametrize("name", ROWS)
def test_the_same_record_of_a_source_is_already_there_when_its_entry_moved_and_the_time_zone_changed(uid, name):
    """rebirth.md, P1: "A source id imported before is already there with the same content"."""
    outcomes, _ = sent_again(uid, name, sourced=True)
    assert (outcomes["already_there"], outcomes["changed"]) == (1, 0)


@pytest.mark.parametrize("moved, west", [(True, False), (False, True)], ids=["moved alone", "the time zone alone"])
@pytest.mark.parametrize("name", ROWS)
def test_either_one_alone_leaves_the_row_already_there(uid, name, moved, west):
    outcomes, as_it_was = sent_again(uid, name, moved=moved, west=west)
    assert as_it_was and outcomes["already_there"] == 1


@pytest.mark.parametrize("sent, moment", [(MOMENT, "2026-12-01T00:30:00+00:00"),
                                          ("2026-12-01T06:00:00+05:30", "2026-12-01T00:30:00+00:00"), (ON, None)])
@pytest.mark.parametrize("name", ROWS)
def test_what_the_file_said_is_kept_beside_what_it_wrote(uid, way, name, sent, moment):
    """The moment and the zone as imported, whatever is changed of the entry since."""
    bring_in(uid, {"kind": name, "date": sent, **ROWS[name]})
    with db.new_session() as s:
        [item] = s.scalars(select(import_store.Item)).all()
    assert (item.moment and item.moment.isoformat(), item.zone) == (moment, "UTC")


@pytest.mark.parametrize("name", ROWS)
def test_an_item_from_before_is_matched_by_its_entry_as_it_stands(uid, name):
    """It holds no moment and no zone. The time zone alone changed: still already there."""
    row = {"kind": name, "date": MOMENT, **ROWS[name]}

    def asked(**more):
        return ok(services.import_entries(uid, {"rows": [row], **UNITS, **more}, "claude"))

    asked(dry_run=False, token=asked()["token"])
    with db.session_scope() as s:
        s.execute(update(import_store.Item).values(moment=None, zone=None))
    ok(services.update_settings(uid, {"time_zone": "America/Los_Angeles"}, "web"))
    assert asked()["row_outcomes"]["already_there"] == 1


# ---------------------------------------------------------------- a day the file takes is the file's rows

@pytest.mark.parametrize("edited", [190_000, 5_000], ids=["past the limit", "within it"])
@pytest.mark.parametrize("kind", ADDING)
def test_a_day_the_files_rows_take_is_the_sum_the_review_showed(uid, way, kind, edited):
    """inputs.md, D5: "A number outside the range is refused". And the review's own line of a held day, "Added
    together", is what the person says yes to."""
    part, most = ADDING[kind], rules.MEASUREMENTS[kind][2]
    bring_in(uid, measured(kind, ON, 1_000 // part))
    with db.new_session() as s:
        [entry] = measure_store.live(s, uid)
    ok(services.edit_entry(uid, "measurement", entry.id, {"value": edited // part, "revision": 1}, "web"))
    batch = stage(uid, measured(kind, ON, 1_000 // part), measured(kind, ON, 20_000 // part))
    take_the_files(uid, batch)
    shown = json.dumps(import_file.view(uid, batch, True), default=str)
    assert f"Added together: {21_000 // part:,}" in shown
    if "error" in say_yes(uid, batch):
        return  # refused is right too
    assert day_of(uid, kind) <= most
    assert day_of(uid, kind) == 21_000 // part
    undo(uid, batch)
    assert day_of(uid, kind) == edited // part


@pytest.mark.parametrize("kind", [k for k in TWO if k != "measurement"])
def test_the_files_day_holds_each_of_its_rows_once_and_an_undo_brings_all_back(uid, way, kind):
    """Two entries came from this file before: one is as it was, one the person changed since. Beside them is one of the
    person's own. With a new row in the file and the file's taken, the day is the file's rows and nothing else."""
    changed = {"bodyweight": {"kg": 70.5}, "food_entry": {"kcal": 510}, "cardio_entry": {"minutes": 31},
               "lift_session": {"notes": "by hand", "sets": [{"exercise": "Back Squat", "weight_kg": 101, "reps": 5}]}}
    rows = [{"kind": kind, "date": ON, **row} for row in TWO[kind]]
    bring_in(uid, *rows)
    first = every_live(uid)[kind][0][0]
    ok(services.edit_entry(uid, kind, first, {**changed[kind], "revision": 1}, "web"))
    before = [entry for entry, _ in every_live(uid)[kind]]
    more = {"kind": kind, "date": ON, **OTHER[kind]}
    batch = bring_in(uid, *rows, more, file=True)
    after = [entry for entry, _ in every_live(uid)[kind]]
    assert not set(before) & set(after) and len(after) == 3
    again = stage(uid, *rows, more)
    assert import_file.view(uid, again)["writes"] == 0  # the day is what the file says
    undo(uid, batch)
    assert [entry for entry, _ in every_live(uid)[kind]] == before


@pytest.mark.parametrize("kind", ONE_A_DAY)
def test_the_review_says_the_one_number_a_day_will_have(uid, way, kind):
    had, other = ONE_A_DAY[kind]
    ok(services.log_measurement(uid, {"kind": kind, "value": had - 1, "date": ON}, "web"))
    batch = stage(uid, measured(kind, ON, other), measured(kind, ON, had))
    [day] = import_file.view(uid, batch, True)["review"]["days"]
    assert day["file"][-1].startswith("The first is taken: ") and f"{other}" in day["file"][-1]
    take_the_files(uid, batch)
    ok(say_yes(uid, batch))
    assert live(uid, kind) == [other]


# ---------------------------------------------------------------- a day is the day an entry counts on

@pytest.fixture
def west_of_tomorrow(uid, clock):
    """logged(kind, value) -> its id, for a person whose day is the 17th, dated the 18th where they were."""
    def logged(kind, value):
        clock[0] = NOW + timedelta(hours=1)
        ok(services.update_settings(uid, {"time_zone": "Pacific/Auckland"}, "web"))
        entry = ok(services.log_measurement(uid, {"kind": kind, "value": value, "date": "2026-12-18"}, "web"))["id"]
        ok(services.update_settings(uid, {"time_zone": "America/New_York"}, "web"))
        return entry
    return logged


TODAY = "2026-12-17"


@pytest.mark.parametrize("kind", ONE_A_DAY)
def test_a_value_dated_ahead_holds_today_for_a_kind_with_one_a_day(uid, west_of_tomorrow, kind):
    had, other = ONE_A_DAY[kind]
    ahead = west_of_tomorrow(kind, had)
    second = ok(services.log_measurement(uid, {"kind": kind, "value": other, "date": LATER}, "web"))["id"]
    out = services.edit_entry(uid, "measurement", second, {"date": TODAY, "revision": 1}, "web")
    assert (out["error"], out["entry_id"]) == ("day_taken", ahead)
    ok(services.edit_entry(uid, "measurement", ahead, {"date": TODAY, "revision": 1}, "web"))  # it is its own day
    assert live(uid, kind) == [had, other]


@pytest.mark.parametrize("kind", [*ADDING, *ONE_A_DAY])
def test_the_files_today_takes_the_place_of_what_is_dated_ahead_and_counts_today(uid, way, west_of_tomorrow, kind):
    had, other = ONE_A_DAY.get(kind, (9_000, 4_000))
    ahead = west_of_tomorrow(kind, had)
    batch = stage(uid, measured(kind, TODAY, other))
    assert import_file.view(uid, batch)["clash_days"] == 1
    take_the_files(uid, batch)
    ok(say_yes(uid, batch))
    assert live(uid, kind) == [other]
    undo(uid, batch)
    with db.new_session() as s:
        assert [e.id for e in measure_store.live(s, uid)] == [ahead]


# ---------------------------------------------------------------- what an import would leave is judged at the write too

@pytest.mark.parametrize("kind", ADDING)
def test_a_day_that_could_not_hold_the_files_rows_is_never_written(uid, way, monkeypatch, kind):
    """No file gets this far by itself: its own days are added up first, and a held day gives way whole. With the check
    of the file's own days out of the way, the day as it will stand is still asked about, and the other day goes in."""
    part = ADDING[kind]
    monkeypatch.setattr(services.imports, "_past_a_day", lambda rows: [])
    batch = stage(uid, measured(kind, ON, 150_000 // part), measured(kind, NEXT, 9_000 // part),
                  measured(kind, ON, 100_000 // part))
    assert import_file.view(uid, batch)["counts"]["invalid"] == 2
    ok(say_yes(uid, batch))
    assert (day_of(uid, kind), day_of(uid, kind, NEXT)) == (None, 9_000 // part)


# ---------------------------------------------------------------- an edit never brings a deleted entry back

def saved_food(uid) -> int:
    return ok(services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 100},
                                 "web"))["id"]


def deleted(uid, kind, entry_id) -> bool:
    with db.new_session() as s:
        return s.get(services.entries._readable()[kind], entry_id).deleted_at is not None


def test_an_edit_of_a_saved_food_leaves_one_deleted_meanwhile_deleted(web_client, monkeypatch):
    """rebirth.md, "What a switched entry has": "Every edit, delete and restore moves it on. A caller that sends one is
    refused when it is stale; every page sends one"."""
    client = web_client()
    sign_in(client)
    uid = only_user().id
    food = saved_food(uid)
    drawn = services.get_entry(uid, "saved_food", food)
    real = web.live_foods

    async def deleted_after(user):
        found = await real(user)
        ok(services.delete_entry(uid, "saved_food", food, "web", revision=1))  # another tab, at the same revision
        return found

    monkeypatch.setattr(web, "live_foods", deleted_after)
    r = post(client, f"/foods/{food}/edit", serving_label="1 roti", kcal_per_serving="120",
             updated_at=drawn["updated_at"], revision="1")
    assert deleted(uid, "saved_food", food)
    assert r.status_code in (404, 409)


def edit_food(uid, food, revision, kcal=120):
    return services.save_food(uid, {"name": "Another name", "serving_label": "1 roti", "kcal_per_serving": kcal}, "web",
                              None, food, revision)


def test_a_saved_food_is_edited_by_its_id_at_its_revision_and_keeps_its_name(uid):
    food = saved_food(uid)
    assert edit_food(uid, food, 2)["error"] == edit_food(uid, food, 0)["error"] == "stale_revision"
    out = ok(edit_food(uid, food, 1))
    assert (out["id"], out["created"], out["food"]["name"], out["food"]["kcal_per_serving"]) == (food, False, "Roti", 120)
    assert edit_food(uid, food, 1, 130)["error"] == "stale_revision"
    ok(services.delete_entry(uid, "saved_food", food, "web", revision=2))
    assert edit_food(uid, food, 3)["error"] == edit_food(uid, 999, 1)["error"] == "not_found"
    assert deleted(uid, "saved_food", food)
    assert ok(services.save_food(uid, {"name": "roti", "serving_label": "1 roti", "kcal_per_serving": 100}, "web"))[
        "id"] == food and not deleted(uid, "saved_food", food)  # a save by name brings it back


ROUTINE = {"name": "Legs", "lifts": [{"exercise": "Back Squat", "sets": 3, "reps": 5}]}


def program(weeks) -> dict:
    return {"name": "Base", "start_on": "2026-12-14",
            "blocks": [{"weeks": weeks, "days": [{"weekday": "monday", "routine": "Legs"}]}]}


@pytest.mark.parametrize("kind", ["routine", "program"])
def test_a_save_by_name_at_a_revision_leaves_one_deleted_meanwhile_deleted(uid, kind):
    """The two others that are changed by a save and not by an id. rebirth.md, as above."""
    ok(services.save_routine(uid, ROUTINE, "claude"))
    save, again = services.save_routine, {**ROUTINE, "lifts": [{"exercise": "Back Squat", "sets": 4, "reps": 5}]}
    if kind == "program":
        ok(services.save_program(uid, program(4), "claude"))
        save, again = services.save_program, program(6)
    with db.new_session() as s:
        entry = s.scalar(select(services.entries._readable()[kind].id))
    ok(services.delete_entry(uid, kind, entry, "web", revision=1))
    assert save(uid, {**again, "revision": 1}, "claude")["error"] == "stale_revision"
    assert deleted(uid, kind, entry)


# ---------------------------------------------------------------- one value a day of a kind that has one

@pytest.mark.parametrize("matched", ["by source id", "by value", "by a changed source id"])
@pytest.mark.parametrize("kind", ONE_A_DAY)
def test_a_day_keeps_one_value_of_a_kind_that_has_one_a_day(uid, way, kind, matched):
    """can-and-cant-switched.md: "a kind kept once a day". The file holds the row Spotter has and another one of that
    day, and the person takes the file's."""
    had, other = ONE_A_DAY[kind]
    names = {"a": {}, "b": {}} if matched == "by value" else {
        x: {"source": {"namespace": "tape", "id": x}} for x in ("a", "b")}
    bring_in(uid, measured(kind, ON, had, **names["a"]))
    again = had + 1 if matched == "by a changed source id" else had
    batch = stage(uid, measured(kind, ON, again, **names["a"]), measured(kind, ON, other, **names["b"]))
    take_the_files(uid, batch)
    say_yes(uid, batch)
    assert len(live(uid, kind)) == 1, live(uid, kind)


# ---------------------------------------------------------------- a repeat after an edit of the note

RUN = {"exercise": "Outdoor Run", "minutes": 30, "distance_km": 5, "speed_kmh": 10, "date": ON}


def test_a_stated_speed_that_equals_the_worked_out_one_is_not_found_again_after_an_edit(uid):
    """As it should be. logic-audit.md has it among its known limits: "A stated speed that equals
    distance over minutes keys with the speed on log and without it after an edit", "so the cost is one duplicate
    missed". Green while that stands."""
    first = ok(services.log_cardio(uid, RUN, "claude"))
    assert services.log_cardio(uid, RUN, "claude")["duplicate"] is True
    ok(services.edit_entry(uid, "cardio_entry", first["id"], {"notes": "windy", "revision": 1}, "claude"))
    assert services.log_cardio(uid, RUN, "claude")["duplicate"] is False


REPEATED = {
    "bodyweight": lambda uid: services.log_bodyweight(uid, {"kg": 80, "date": ON}, "claude"),
    "waist": lambda uid: services.log_measurement(uid, {"kind": "waist", "value": 80, "date": ON}, "claude"),
    "steps added": lambda uid: services.log_measurement(uid, {"kind": "steps", "value": 900, "mode": "increment",
                                                              "date": ON}, "claude"),
    "food_entry": lambda uid: services.log_food(uid, {"date": ON, "entries": [
        {"description": "Rice", "kcal": 500, "meal": "lunch"}, {"description": "Dal", "kcal": 200, "meal": "lunch"}]},
        "claude"),
    "cardio with no speed": lambda uid: services.log_cardio(uid, {k: v for k, v in RUN.items() if k != "speed_kmh"},
                                                            "claude"),
    "cardio at another speed": lambda uid: services.log_cardio(uid, {**RUN, "speed_kmh": 10.5}, "claude"),
}


@pytest.mark.parametrize("name", REPEATED)
def test_an_edit_of_the_note_alone_leaves_a_repeat_a_repeat(uid, name):
    """can-and-cant-switched.md, "Duplicates": the same again within 10 minutes "comes back with duplicate true"."""
    first = ok(REPEATED[name](uid))
    kind = {"waist": "measurement", "steps added": "measurement"}.get(name, first["kind"])
    entry = first["ids"][0] if kind == "food_entry" else first["id"]
    ok(services.edit_entry(uid, kind, entry, {"notes": "by hand", "revision": 1}, "claude"))
    assert REPEATED[name](uid)["duplicate"] is True


# ---------------------------------------------------------------- a speed that is said is never written over

SPEEDS = {"distance": {"distance_km": 10, "speed_kmh": 10}, "minutes": {"minutes": 15, "speed_kmh": 10},
          "both": {"distance_km": 12, "minutes": 20, "speed_kmh": 10},
          "in miles": {"distance_mi": 6.21, "speed_kmh": 10}}


@pytest.mark.parametrize("name", SPEEDS)
def test_an_edit_whose_speed_does_not_fit_its_distance_and_minutes_is_refused(uid, name):
    """units.md, "Cardio", and the log's own check: a stated speed over 20% from distance over minutes is refused. The
    edit's published words: a null, not a number, "works it out from distance and minutes"."""
    run = ok(services.log_cardio(uid, RUN, "claude"))["id"]
    out = services.edit_entry(uid, "cardio_entry", run, {**SPEEDS[name], "revision": 1}, "claude")
    if "error" not in out:
        assert out["after"]["speed_kmh"] == 10, out["summary"]
    assert out.get("error") == "invalid_field"


def test_a_stored_speed_that_was_not_worked_out_is_held_to_already(uid):
    """The same steps with 10.5 stored and 10.5 said: refused, as the stored one is known to be the person's."""
    run = ok(services.log_cardio(uid, {**RUN, "speed_kmh": 10.5}, "claude"))["id"]
    out = services.edit_entry(uid, "cardio_entry", run, {"distance_km": 10, "speed_kmh": 10.5, "revision": 1}, "claude")
    assert out["error"] == "invalid_field"


# ---------------------------------------------------------------- nothing is written for an account that may not write

FIVE = [{"kind": "bodyweight", "date": ON, "weight": 80}, measured("waist", ON, 80),
        {"kind": "lift_session", "date": ON, "sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5}]},
        {"kind": "food_entry", "date": ON, "entries": [{"description": "Rice", "kcal": 500, "meal": "lunch"}]},
        {"kind": "cardio_entry", "date": ON, "exercise": "Outdoor Run", "minutes": 30, "distance": 5}]


def closed(uid, how) -> None:
    if how == "no consent":
        ok(consent.take_back(uid, "health"))
        return
    values = {"status": "suspended"} if how == "suspended" else {"delete_started_at": NOW}
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == uid).values(**values))


@pytest.mark.parametrize("how", ["suspended", "being deleted", "no consent"])
def test_an_undo_in_parts_changes_nothing_while_the_account_may_not_write(uid, monkeypatch, how):
    """security-part-2.md, D6, the note of 2026-12-25: "The stores the site uses ask on every write whether the account
    is active and has given its consents"."""
    monkeypatch.setattr(import_parts, "SMALL_ENTRIES", 0)
    ok(services.log_food(uid, {"date": ON, "entries": [{"description": "Soup", "kcal": 300, "meal": "dinner"}]},
                         "web"))
    batch = bring_in(uid, *FIVE, file=True)
    before = every_live(uid)
    assert [len(held) for held in before.values()] == [1] * 5
    out = ok(import_undo.confirm(uid, batch, ok(import_undo.preview(uid, batch))["code"]))
    assert out["state"] == "undoing"
    closed(uid, how)
    for _ in range(4):
        import_parts.run_once()
    assert every_live(uid) == before


def test_an_undo_goes_on_when_the_account_may_write_again(uid, monkeypatch, clock):
    monkeypatch.setattr(import_parts, "SMALL_ENTRIES", 0)
    batch = bring_in(uid, *FIVE)
    ok(import_undo.confirm(uid, batch, ok(import_undo.preview(uid, batch))["code"]))
    closed(uid, "suspended")
    assert import_parts.run_until_idle() == 1  # one look, and then it waits
    page = import_file.view(uid, batch)["progress"]
    assert page["state"] == "undoing" and any("does not allow it now" in line for line in page["lines"])
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == uid).values(status="active"))
    assert import_parts.run_until_idle() == 0
    clock[0] += import_parts.ACCOUNT_RECHECK
    import_parts.run_until_idle()
    assert every_live(uid) == {kind: [] for kind in every_live(uid)}
    with db.new_session() as s:
        assert s.get(import_store.Batch, batch).status == "undone"


# ---------------------------------------------------------------- no write reaches a database that does not fit

@pytest.fixture
def back_at_an_older_revision(web_client, make_user, monkeypatch):
    """The app started with its database not there, and then a database one revision too old in its place, with the
    writers and the rows it should have: (the client, the person, a weigh-in, a workout)."""
    path = TEST_DIR / "older.db"
    url = f"sqlite:///{path.as_posix()}"
    previous = config.get_settings()
    live_database(url)
    config.use_settings(settings(database_url=url))
    try:
        with db.session_scope() as s:
            exercises.sync(s)
        user = make_user()
        weigh_in = ok(services.log_bodyweight(user.id, {"kg": 80, "date": ON}, "web"))["id"]
        run = ok(services.log_cardio(user.id, RUN, "web"))["id"]
        db.dispose()
        command.downgrade(alembic_config(url), weight_store.REVISIONS[-2])
        away = path.rename(TEST_DIR / "away.db")
        client = web_client(database_url=url)  # starts, and says that the stores could not be checked
        away.rename(path)
        yield client, user.id, weigh_in, run
    finally:
        db.dispose()
        path.unlink(missing_ok=True)
        config.use_settings(previous)


@pytest.mark.parametrize("kind", ["bodyweight", "cardio_entry"])
def test_no_edit_reaches_a_database_the_start_would_refuse(back_at_an_older_revision, kind):
    """main._may_start: "No write can reach a store that does not fit once the database is back". rebirth.md: "A
    switched process starts only at" the last migration."""
    client, uid, weigh_in, run = back_at_an_older_revision
    assert client.get("/ready").text == "Not ready: migration"
    with pytest.raises(weight_store.WrongWriter):
        main._may_start(config.get_settings())
    try:
        services.edit_entry(uid, kind, weigh_in if kind == "bodyweight" else run,
                            {"notes": "after the outage", "revision": 1}, "web")
    except weight_store.WrongWriter:
        pass  # what the start says of the same database
    with db.get_engine().connect() as c:
        model = import_store.destinations()[kind]
        assert c.execute(select(model.notes, model.revision)).all() == [("", 1)]


# ---------------------------------------------------------------- the last edit can be undone

def climb(uid) -> int:
    return context_activity.record_climb(uid, on=date.fromisoformat(ON), scale="V scale", grade="V4", attempts=3,
                                         completed=True, key="climb-0001", approved=True)["id"]


def what_was_said(uid) -> int:
    from app.services import day_facts  # not in every version these steps are run on
    return ok(day_facts.log_day(uid, {"date": ON, "about": "training", "state": "rest"}, "web"))["id"]


def note(uid) -> int:
    with db.new_session() as s:
        revision = memory.choices(s, uid)["revision"]
    ok(memory.set_choices(uid, keep=True, share=True, revision=revision))
    said = {"text": "No overhead pressing.", "kind": "constraint", "subject": "body"}
    return ok(memory.save(uid, said, "web"))["id"]


def by_edit(kind, **changes):
    return lambda uid, entry: services.edit_entry(uid, kind, entry, {**changes, "revision": 1}, "web")


def a_routine(uid) -> int:
    return ok(services.save_routine(uid, ROUTINE, "web"))["id"]


def a_program(uid) -> int:
    a_routine(uid)
    return ok(services.save_program(uid, program(4), "web"))["id"]


# {name: (kind, how one is made, how it is edited once)}: every kind that can be edited, deleted, restored and undone
EDITED = {
    "bodyweight": ("bodyweight", lambda uid: ok(services.log_bodyweight(uid, {"kg": 80, "date": ON}, "web"))["id"],
                   by_edit("bodyweight", notes="after coffee")),
    "waist": ("measurement", lambda uid: ok(services.log_measurement(
        uid, {"kind": "waist", "value": 80, "date": ON}, "web"))["id"], by_edit("measurement", notes="after coffee")),
    "steps": ("measurement", lambda uid: ok(services.log_measurement(
        uid, {"kind": "steps", "value": 9000, "date": ON}, "web"))["id"], by_edit("measurement", value=9500)),
    "lift_session": ("lift_session", lambda uid: ok(services.log_lifts(uid, {"date": ON, "sets": [
        {"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]}, "web"))["id"],
                     by_edit("lift_session", notes="easy")),
    "food_entry": ("food_entry", lambda uid: ok(services.log_food(uid, {"date": ON, "entries": [
        {"description": "Rice", "kcal": 500, "meal": "lunch"}]}, "web"))["ids"][0], by_edit("food_entry", kcal=550)),
    "cardio_entry": ("cardio_entry", lambda uid: ok(services.log_cardio(uid, RUN, "web"))["id"],
                     by_edit("cardio_entry", notes="windy")),
    "climb": ("climb", climb, by_edit("climb", grade="V5")),
    "day": ("day", what_was_said, by_edit("day", state="missed")),
    "saved_food": ("saved_food", saved_food, lambda uid, entry: services.save_food(
        uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "web")),
    "routine": ("routine", a_routine, lambda uid, entry: services.save_routine(
        uid, {**ROUTINE, "lifts": [{"exercise": "Back Squat", "sets": 4, "reps": 5}]}, "web")),
    "program": ("program", a_program, lambda uid, entry: services.save_program(uid, program(6), "web")),
    "note": ("context", note, by_edit("context", text="No pressing at all.")),
}


@pytest.mark.parametrize("times", [4, 5])
@pytest.mark.parametrize("name", EDITED)
def test_the_last_edit_can_be_undone_however_often_the_entry_was_deleted_and_restored_since(uid, clock, name, times):
    """edit-history.md: decision 2 names the writes that keep a version, an edit and a save, and decision 8 how many are
    kept, "the newest 10 versions of an entry, each for 90 days". restore_entry's own words: "An edit can be undone for
    90 days"."""
    kind, made, edit = EDITED[name]
    entry = made(uid)
    clock[0] += timedelta(minutes=1)
    ok(edit(uid, entry))
    revision = 2
    for _ in range(times):
        clock[0] += timedelta(minutes=1)
        ok(services.delete_entry(uid, kind, entry, "web", revision=revision))
        ok(services.restore_entry(uid, kind, entry, "web", revision=revision + 1))
        revision += 2
    assert ok(services.restore_entry(uid, kind, entry, "web", True, revision=revision))["undone"] is True


@pytest.mark.parametrize("name, history", [("bodyweight", weight_store.history), ("steps", measure_store.history)])
def test_the_versions_kept_are_the_10_newest_an_undo_can_read_and_the_rest_go_at_90_days(uid, clock, name, history):
    kind, made, _ = EDITED[name]
    entry, revision = made(uid), 1

    def kept() -> list:
        with db.new_session() as s:
            return [row.action for row in s.execute(select(history).order_by(history.c.revision))]

    for n in range(12):
        clock[0] += timedelta(minutes=1)
        for turn in (lambda: services.edit_entry(uid, kind, entry, {"notes": f"note {n}", "revision": revision}, "web"),
                     lambda: services.delete_entry(uid, kind, entry, "web", revision=revision),
                     lambda: services.restore_entry(uid, kind, entry, "web", revision=revision)):
            ok(turn())
            revision += 1
    assert {why: kept().count(why) for why in ("edit", "delete", "restore")} == {"edit": 10, "delete": 12, "restore": 12}
    clock[0] += timedelta(days=91)
    ok(services.edit_entry(uid, kind, entry, {"notes": "later", "revision": revision}, "web"))
    assert kept() == ["edit"]


# ---------------------------------------------------------------- what a refusal through MCP says

@pytest.fixture
def send(http, make_user):
    person = make_user("user_01CLAIMS")
    token = sign(claims(sub=person.subject), seed=False)

    def sent(function, **arguments):
        r = rpc(http, "tools/call", {"name": function, "arguments": arguments}, token=token)
        assert r.status_code == 200, r.text[-400:]
        return r.json()["result"]["structuredContent"]
    sent.uid = person.id
    return sent


FOODS = [{"description": "Rice", "kcal": 500, "meal": "lunch"}, {"description": "Dal", "meal": "lunch"}]
SETS = [{"exercise": "Back Squat", "weight": 100, "reps": 5}, {"exercise": "Back Squat", "reps": 5}]
MISSING = {"food kcal": ({"kind": "food_entry", "date": ON, "entries": FOODS}, "Row 1, entry 2: kcal is missing."),
           "food meal": ({"kind": "food_entry", "date": ON,
                          "entries": [FOODS[0], {"description": "Dal", "kcal": 200}]},
                         "Row 1, entry 2: meal is missing."),
           "set weight": ({"kind": "lift_session", "date": ON, "sets": SETS}, "Row 1, set 2: weight is missing."),
           "set exercise": ({"kind": "lift_session", "date": ON, "sets": [SETS[0], {"weight": 100, "reps": 5}]},
                            "Row 1, set 2: exercise is missing.")}


@pytest.mark.parametrize("name", MISSING)
def test_an_import_with_a_required_field_left_out_is_refused_whole(send, name):
    """As it should be, by two approved texts. inputs.md, D11: "missing_field for a missing
    required argument", at "Row 3, set 2: weight". can-and-cant-switched.md: "A call that does not fit the function's
    shape ... is refused whole before Spotter reads it"."""
    row, said = MISSING[name]
    out = send("import_entries", rows=[row], **UNITS)
    assert (out["error"], out["message"]) == ("missing_field", said) and "token" not in out


def test_an_import_with_a_number_out_of_its_range_keeps_the_rows_other_foods(send):
    """The other half. inputs.md, D4: "a bad value of the right type stays a row problem in the
    preview"."""
    out = send("import_entries", rows=[{"kind": "food_entry", "date": ON, "entries": [
        FOODS[0], {**FOODS[1], "kcal": 9000}]}], **UNITS)
    assert out["token"] and out["counts"]["food_entry"]["written"] == 1 and len(out["failed"]) == 1


PRIVATE = "private check-in"


@pytest.mark.parametrize("kind", ["bodyweight", "measurement", "lift_session", "food_entry", "cardio_entry", "climb"])
def test_a_refused_type_is_shown_as_it_was_sent(send, kind):
    """As it should be. inputs.md, D11: "A text field given something else":
    "{at}{field} must be text, not {sent}.", where "{sent} is the value as JSON writes it"."""
    entry = EDITED[{"measurement": "waist"}.get(kind, kind)][1](send.uid)
    out = send("edit_entry", kind=kind, entry_id=entry, revision=1, notes=[PRIVATE])
    assert out["error"] == "invalid_field"
    assert out["message"] == f'notes must be text, not ["{PRIVATE}"].'


def test_a_refusal_never_repeats_the_text_of_a_private_note(send):
    """memory.py's own rule, for a note and not for an entry's notes: "Note text is data: it is only ever in a note's
    text field ... never in a description, a guide, an error or a summary"."""
    entry = note(send.uid)
    out = send("edit_entry", kind="context", entry_id=entry, revision=1, text=[PRIVATE])
    assert out["error"] == "invalid_field" and PRIVATE not in json.dumps(out)
