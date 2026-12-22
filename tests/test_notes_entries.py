"""Notes on every entry, T2 to T5: a weigh-in, a measurement, a food entry and a climb each keep a note, through the
services, on the surface with every store switched; a surface with a store not switched answers as before. Synthetic
data only; SQLite files of the test's own; no network (a USDA food is a stand-in)."""

import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import config, db, fitness_store, import_store, links, log_shape, measure_store, rules, services, weight_store
from app.services import common, context_activity, entries, export, food as food_service, import_parts, imports, usda
from app.services import log as log_service
from tests.conftest import settings
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_import_batch import food as food_row, imported, items, lifts, run, waist, weigh
from tests.test_rebirth_import_page import staged, yes
from tests.test_rebirth_memory import DAY, WRITERS, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

NOTE, OTHER = "slept badly", "felt strong"
TODAY, YESTERDAY = DAY.isoformat(), (DAY - timedelta(days=1)).isoformat()
RICE = {"description": "Rice", "kcal": 500, "meal": "lunch"}
OATS = {"description": "Oats", "kcal": 300, "meal": "breakfast"}
MILK = {"description": "Milk", "kcal": 120, "meal": "breakfast"}
LEFT_OUT = " The note sent with it was not added: add it with edit_entry."


# ---------------------------------------------------------------- the four kinds, each written, read and changed alike

def log_weight(uid, by="claude", **more):
    return services.log_bodyweight(uid, {"kg": 80, **more}, by)


def log_waist(uid, by="claude", **more):
    return services.log_measurement(uid, {"kind": "waist", "value": 80, **more}, by)


def log_water(uid, value, **more):
    return services.log_measurement(uid, {"kind": "water_ml", "value": value, "mode": "increment", **more}, "claude")


def eat(uid, *foods, by="claude", **more):
    return services.log_food(uid, {"entries": list(foods), **more}, by)


def climb(uid, key="climb-key-one"):
    return ok(context_activity.record_climb(uid, on=DAY, scale="V", grade="V4", attempts=3, completed=True, key=key,
                                            approved=True))["id"]


def edit(uid, kind, entry_id, by="claude", **changes):
    return services.edit_entry(uid, kind, entry_id, changes, by)


def _written(uid, kind, note=None) -> int:
    """A new entry of the kind with this note, by its id. A climb is made by its page's form, which takes no note, so
    its note is added by an edit."""
    sent = {} if note is None else {"notes": note}
    if kind == "bodyweight":
        return ok(log_weight(uid, **sent))["id"]
    if kind == "measurement":
        return ok(log_waist(uid, **sent))["id"]
    if kind == "food_entry":
        return ok(eat(uid, {**RICE, **sent}))["ids"][0]
    made = climb(uid)
    if note is not None:
        ok(edit(uid, kind, made, notes=note))
    return made


def read(uid, kind, entry_id) -> dict | None:
    """The entry as get_log gives it, or None when no day of the last two shows it."""
    for day in ok(services.get_log(uid, days=2) if kind != "climb" else log_service.get_log(uid, days=2, climbs=True))[
            "days"]:
        rows = {"bodyweight": day.get("readings", []), "measurement": day["measurements"],
                "food_entry": [e for meal in day["food"]["meals"].values() for e in meal],
                "climb": day.get("climbs", [])}[kind]
        for row in rows:
            if row["id"] == entry_id:
                return row


ENTRY_MODELS = {"bodyweight": weight_store.Weight, "measurement": measure_store.Event,
                "food_entry": fitness_store.FoodLog, "climb": fitness_store.ActivityClimb}


def stored(kind, entry_id):
    with db.new_session() as s:
        return s.get(ENTRY_MODELS[kind], entry_id)


def snapshots(kind, entry_id) -> list[dict]:
    """The entry's kept versions, oldest first."""
    with db.new_session() as s:
        if kind in ("bodyweight", "measurement"):
            h = (weight_store if kind == "bodyweight" else measure_store).history.c
            return [json.loads(x) for x in s.scalars(select(h.snapshot).where(h.entry_id == entry_id)
                                                     .order_by(h.revision))]
        kept = fitness_store.Revision
        return [json.loads(x) for x in s.scalars(select(kept.before).where(kept.kind == kind, kept.entry_id == entry_id)
                                                 .order_by(kept.id))]


def _mixed_person(mixed) -> int:
    """The account of the mixed fixture, its time zone set: a switched store takes no entry before."""
    ok(services.update_settings(mixed[2], {"time_zone": "UTC"}, "web"))
    return mixed[2]


KINDS = tuple(ENTRY_MODELS)
CHANGE = {"bodyweight": {"kg": 80.4}, "measurement": {"value": 81}, "food_entry": {"portion": "a bowl"},
          "climb": {"attempts": 4}}


@pytest.mark.parametrize("kind", KINDS)
def test_a_note_is_written_read_edited_cleared_undone_deleted_and_restored(person, kind):
    entry_id = _written(person, kind, f"  {NOTE}\n")
    assert read(person, kind, entry_id)["notes"] == NOTE == stored(kind, entry_id).notes
    # Another field changed, the note left out: it stays
    out = ok(edit(person, kind, entry_id, **CHANGE[kind]))
    assert "notes" not in out["changed"] and out["before"]["notes"] == out["after"]["notes"] == NOTE
    # The note alone
    out = ok(edit(person, kind, entry_id, notes=OTHER))
    assert out["changed"] == ["notes"] and out["before"]["notes"] == NOTE and out["after"]["notes"] == OTHER
    assert "notes changed" in out["summary"] and OTHER not in out["summary"]
    assert ok(edit(person, kind, entry_id, notes=OTHER))["changed"] == []
    # Cleared by null, put back by the undo, cleared by a blank, and put back again
    for nothing in (None, " \n "):
        out = ok(edit(person, kind, entry_id, notes=nothing))
        assert out["changed"] == ["notes"] and "notes" not in out["after"]
        assert stored(kind, entry_id).notes == "" and "notes" not in read(person, kind, entry_id)
        assert ok(edit(person, kind, entry_id, notes=nothing))["changed"] == []
        back = ok(services.restore_entry(person, kind, entry_id, "claude", undo_edit=True))
        assert back["undone"] and back["entry"]["notes"] == OTHER and "notes" not in back["before"]
        assert read(person, kind, entry_id)["notes"] == OTHER
    # Deleted and restored: the row stays, and its note with it
    ok(services.delete_entry(person, kind, entry_id))
    assert read(person, kind, entry_id) is None and stored(kind, entry_id).notes == OTHER
    assert ok(services.restore_entry(person, kind, entry_id, "claude"))["entry"]["notes"] == OTHER
    assert read(person, kind, entry_id)["notes"] == OTHER


@pytest.mark.parametrize("kind", KINDS)
def test_undoing_an_added_note_leaves_none_and_a_version_with_no_notes_puts_back_none(person, kind):
    """What a version from before 0035 holds is what one of an entry with no note holds: no notes key."""
    entry_id = _written(person, kind)
    ok(edit(person, kind, entry_id, notes=NOTE))
    kept = snapshots(kind, entry_id)
    assert len(kept) == 1 and "notes" not in kept[0]
    back = ok(services.restore_entry(person, kind, entry_id, "claude", undo_edit=True))
    assert back["undone"] and back["before"]["notes"] == NOTE and "notes" not in back["entry"]
    assert stored(kind, entry_id).notes == "" and snapshots(kind, entry_id)[-1]["notes"] == NOTE


@pytest.mark.parametrize("kind", KINDS)
def test_a_note_over_the_limit_or_no_text_changes_nothing(person, kind):
    entry_id = _written(person, kind, NOTE)
    for bad in ("x" * (rules.TEXT_MAX + 1), 5, "a\x00b"):
        out = edit(person, kind, entry_id, notes=bad)
        assert out["error"] == "invalid_field" and out["message"].startswith("notes ")
    assert stored(kind, entry_id).notes == NOTE and stored(kind, entry_id).revision == (2 if kind == "climb" else 1)


def test_a_refused_edit_names_notes_among_what_can_change(person):
    for kind in KINDS:
        out = edit(person, kind, _written(person, kind), colour="red")
        assert out["error"] == "invalid_field" and "notes" in out["message"] + out["fix"], kind
    wrong = eat(person, {**RICE, "note": "x"})
    assert "notes" in wrong["fix"]


# ---------------------------------------------------------------- T3: an entry with no note answers as before

ROW = {"id", "date", "revision", "zone", "occurred_at", "original_time", "logged_by", "created_at", "updated_at",
       "deleted_at"}
FOOD_KEYS = {"id", "date", "meal", "description", "kcal", "source", "estimated", "saved_food_id", "servings",
             "usda_fdc_id", "grams", "protein_g", "carbs_g", "fat_g", "macros_estimated", "portion", "revision"}
WEIGHT_KEYS = ROW | {"kg", "original_unit", "original_value"}
EVENT_KEYS = ROW | {"kind", "mode", "value", "unit", "original_value", "original_unit"}
DAY_KEYS = {"id", "date", "kind", "value", "unit", "logged_by", "revision", "created_at", "updated_at", "deleted_at"}
CLIMB_KEYS = ROW | {"scale", "grade", "attempts", "completed"}
OLD_KEYS = {"id", "date", "logged_by", "created_at", "updated_at", "deleted_at"}


def test_folded_an_entry_with_no_note_answers_and_is_kept_with_the_same_keys(person):
    weighed, waisted, water = ok(log_weight(person)), ok(log_waist(person)), ok(log_water(person, 500))
    eaten, climbed = ok(eat(person, RICE)), climb(person)
    assert set(weighed["weigh_in"]) == WEIGHT_KEYS and set(waisted["measurement"]) == EVENT_KEYS
    assert set(water["measurement"]) == EVENT_KEYS and set(eaten["entries"][0]) == FOOD_KEYS
    day = services.get_log(person)["days"][0]
    assert set(day) == {"date", "sessions", "readings", "mean_kg", "weigh_in", "measurements", "food", "cardio",
                        "summary"}
    assert set(day["weigh_in"]) == set(day["readings"][0]) == WEIGHT_KEYS
    assert [set(m) for m in day["measurements"]] == [DAY_KEYS, DAY_KEYS | {"events"}]
    assert set(day["measurements"][1]["events"][0]) == EVENT_KEYS
    assert set(day["food"]["meals"]["lunch"][0]) == FOOD_KEYS | {"saved_food_name", "serving_label"}
    for kind, entry_id, keys in (("bodyweight", weighed["id"], WEIGHT_KEYS), ("measurement", waisted["id"], EVENT_KEYS),
                                 ("food_entry", eaten["ids"][0], FOOD_KEYS | {"deleted_at"}),
                                 ("climb", climbed, CLIMB_KEYS)):
        out = ok(edit(person, kind, entry_id, **CHANGE[kind]))
        assert set(out["before"]) == set(out["after"]) == keys, kind
        assert "notes" not in snapshots(kind, entry_id)[0], kind
        deleted = ok(services.delete_entry(person, kind, entry_id))
        assert set(deleted["entry"]) == keys, kind


@pytest.mark.parametrize("mixed", sorted(MIXED), indirect=True)
def test_mixed_an_entry_answers_with_the_same_keys_and_its_edit_takes_no_note(mixed):
    uid = _mixed_person(mixed)
    assert not import_store.folded()
    measured, fed = measure_store.active(), fitness_store.active("food")
    weighed, waisted = ok(log_weight(uid, notes=NOTE)), ok(log_waist(uid, notes=NOTE))  # read by nothing, as before
    eaten = ok(eat(uid, RICE, notes=NOTE))
    want = {"bodyweight": WEIGHT_KEYS, "measurement": EVENT_KEYS if measured else OLD_KEYS | {"kind", "value", "unit"},
            "food_entry": FOOD_KEYS if fed else FOOD_KEYS - {"revision"}}
    assert set(weighed["weigh_in"]) == want["bodyweight"] and set(waisted["measurement"]) == want["measurement"]
    assert set(eaten["entries"][0]) == want["food_entry"]
    said = {"bodyweight": ("A weight edit needs a date or weight.", "Use kg or lb."),
            "measurement": ("A measurement edit needs a date or a value.", "A measurement can change: date, value.")
            if measured else ("'notes' cannot be edited on a measurement.", "A measurement can change: date, value."),
            "food_entry": ("'notes' cannot be edited on a food entry.",
                           "A food entry can change: date, meal, description, kcal, protein_g, carbs_g, fat_g, "
                           "portion.")}
    for kind, entry_id in (("bodyweight", weighed["id"]), ("measurement", waisted["id"]),
                           ("food_entry", eaten["ids"][0])):
        out = edit(uid, kind, entry_id, notes=NOTE)
        assert (out["message"], out["fix"]) == said[kind]
        out = ok(edit(uid, kind, entry_id, **CHANGE[kind]))
        assert "notes" not in out["after"], kind
    refused = eat(uid, {**RICE, "notes": NOTE})
    assert refused["message"] == "Entry 1: 'notes' is not a field of a food entry."
    assert refused["fix"] == ("Use: description, meal, kcal, estimated, portion, protein_g, carbs_g, fat_g, "
                              "macros_estimated, saved_food_id, servings, usda_fdc_id, grams. source is decided by the "
                              "server.")
    day = services.get_log(uid)["days"][0]
    assert "climbs" not in day and NOTE not in json.dumps(day)
    if fitness_store.active("activity"):
        climbed = climb(uid)
        out = edit(uid, "climb", climbed, notes=NOTE)
        assert (out["message"], out["fix"]) == ("A climb can change: date, scale, grade, attempts, completed.",
                                                "Send one or more of those fields.")
        assert set(ok(edit(uid, "climb", climbed, attempts=5))["after"]) == CLIMB_KEYS


@pytest.mark.parametrize("mixed", ["notes, no food", "five, no notes"], indirect=True)
def test_mixed_the_measurement_events_file_has_no_notes_column(mixed):
    uid = _mixed_person(mixed)
    ok(log_waist(uid))
    header = export.export_data(uid)["files"]["measurement_events.csv"].splitlines()[0]
    assert header.endswith("deleted_at") and "notes" not in header


# ---------------------------------------------------------------- T4: holds, totals and a replaced measurement

def _usual(uid):
    for n in range(1, 4):
        ok(log_weight(uid, date=(DAY - timedelta(days=n)).isoformat()))


def test_a_held_weigh_in_keeps_its_note_on_the_yes(person):
    _usual(person)
    held = log_weight(person, kg=95, notes=f" {NOTE} ")
    assert held["error"] == "ask_first" and held["change"]["notes"] == NOTE
    out = ok(services.log_bodyweight(person, {"action": "confirm", "proposal": held["proposal"]}, "claude"))
    assert out["weigh_in"]["kg"] == 95 and out["weigh_in"]["notes"] == NOTE
    assert read(person, "bodyweight", out["id"])["notes"] == NOTE
    plain = log_weight(person, kg=60)
    assert plain["error"] == "ask_first" and "notes" not in plain["change"]


def test_a_weigh_in_whose_note_is_too_long_is_refused_and_never_held(person):
    _usual(person)
    out = log_weight(person, kg=95, notes="x" * 2001)
    assert out["error"] == "invalid_field" and out["message"] == "notes is 2001 characters; the most is 2000."


def test_a_held_edit_of_weight_and_notes_keeps_both_and_a_notes_only_edit_starts_no_hold(person):
    _usual(person)
    odd = ok(services.log_bodyweight(person, {"action": "confirm", "proposal": log_weight(person, kg=95)["proposal"]},
                                     "claude"))["id"]
    out = ok(edit(person, "bodyweight", odd, notes=NOTE))  # the weight on it is unusual, and it does not change
    assert out["changed"] == ["notes"] and out["after"]["kg"] == 95
    held = edit(person, "bodyweight", odd, kg=110, notes=OTHER)
    assert held["error"] == "ask_first" and held["change"]["changes"]["notes"] == OTHER
    assert stored("bodyweight", odd).notes == NOTE
    out = ok(services.log_bodyweight(person, {"action": "confirm", "proposal": held["proposal"]}, "claude"))
    assert out["changed"] == ["kg", "notes"] and out["after"]["kg"] == 110 and out["after"]["notes"] == OTHER


def test_a_notes_only_edit_keeps_what_was_sent_the_time_and_the_day(person):
    at = f"{TODAY}T07:30:00+00:00"
    one = ok(services.log_bodyweight(person, {"lb": 176, "mode": "reading", "occurred_at": at}, "claude"))
    two = ok(log_water(person, 500, occurred_at=at))
    before = services.get_log(person)["days"][0]
    for kind, entry_id in (("bodyweight", one["id"]), ("measurement", two["id"])):
        out = ok(edit(person, kind, entry_id, notes=NOTE, revision=1))
        same = ("original_value", "original_unit", "original_time", "occurred_at", "zone", "date")
        assert {k: out["after"][k] for k in same} == {k: out["before"][k] for k in same}
        assert out["after"]["original_time"] == at and out["after"]["revision"] == 2
        assert edit(person, kind, entry_id, notes=OTHER, revision=1)["error"] == "stale_revision"
    after = services.get_log(person)["days"][0]
    assert after["mean_kg"] == before["mean_kg"] and after["measurements"][0]["value"] == 500


def test_a_days_total_does_not_move_with_a_note_and_each_event_carries_its_own(person):
    first = ok(log_water(person, 19_000))
    second = ok(log_water(person, 1_000, notes=NOTE))
    out = ok(edit(person, "measurement", first["id"], notes=OTHER))
    assert out["day"] == second["day"] == {"date": TODAY, "value": 20_000, "events": 2}
    day = services.get_log(person)["days"][0]["measurements"][0]
    assert day["value"] == 20_000 and "notes" not in day
    assert [e.get("notes") for e in day["events"]] == [OTHER, NOTE]


def test_a_day_joins_its_events_notes_in_order_a_line_each(person):
    ok(log_water(person, 100, notes="last, no time"))
    ok(log_water(person, 200, occurred_at=f"{TODAY}T09:00:00+00:00", notes="second"))
    ok(log_water(person, 300, occurred_at=f"{TODAY}T08:00:00+00:00", notes="first"))
    ok(log_water(person, 400))
    gone = ok(log_water(person, 500, notes="deleted"))
    ok(services.delete_entry(person, "measurement", gone["id"]))
    ok(log_waist(person))
    with db.new_session() as s:
        found = {d.kind: d.notes for d in measure_store.days(s, person)}
    assert found == {"water_ml": "first\nsecond\nlast, no time", "waist": ""}


def test_a_replaced_measurement_keeps_its_note_and_comes_back_with_it(person):
    first = ok(log_waist(person, notes=NOTE))
    second = ok(log_waist(person, value=82, notes=OTHER))
    assert second["replaced"]["id"] == first["id"] and second["replaced"]["notes"] == NOTE
    assert second["measurement"]["notes"] == OTHER
    third = ok(log_waist(person, value=83))
    assert third["replaced"]["notes"] == OTHER and "notes" not in third["measurement"]
    shown = services.get_log(person)["days"][0]["measurements"]
    assert len(shown) == 1 and "notes" not in shown[0]
    back = ok(services.restore_entry(person, "measurement", first["id"], "claude"))
    assert back["entry"]["notes"] == NOTE and services.get_log(person)["days"][0]["measurements"][0]["notes"] == NOTE


def test_a_replaced_weigh_in_keeps_its_note(person):
    first = ok(log_weight(person, notes=NOTE))
    second = ok(log_weight(person, kg=80.5))
    assert second["replaced"]["id"] == first["id"] and second["replaced"]["notes"] == NOTE
    assert "notes" not in second["weigh_in"]


# ---------------------------------------------------------------- get_log's climbs

def test_get_log_shows_climbs_only_when_asked_and_only_on_a_day_that_has_any(person):
    made = climb(person)
    ok(edit(person, "climb", made, notes=NOTE))
    ok(log_weight(person, date=YESTERDAY))
    plain, asked = services.get_log(person, days=2), log_service.get_log(person, days=2, climbs=True)
    assert all("climbs" not in day for day in plain["days"]) and "climb" not in plain["summary"]
    assert [len(day.get("climbs", ())) for day in asked["days"]] == [1, 0] and "climbs" not in asked["days"][1]
    row = asked["days"][0]["climbs"][0]
    assert set(row) == CLIMB_KEYS | {"notes"} and row["notes"] == NOTE
    assert asked["totals"] == plain["totals"] and "1 climb" in asked["summary"]
    assert asked["days"][0]["summary"] and asked["days"][1] == plain["days"][1]
    ok(services.delete_entry(person, "climb", made))
    assert log_service.get_log(person, days=2, climbs=True) == services.get_log(person, days=2)


def test_a_climb_after_the_day_asked_is_among_the_later_days_and_the_page_passes_it_on(person):
    with db.session_scope() as s:
        s.add(fitness_store.ActivityClimb(user_id=person, date=DAY + timedelta(days=1), scale="V", grade="V5",
                                          attempts=1, completed=False, logged_by="web", dedupe_key="k"))
    out = log_service.get_log(person, climbs=True)
    assert [(d["date"], len(d.get("climbs", ()))) for d in out["days"]] == [
        ((DAY + timedelta(days=1)).isoformat(), 1), (TODAY, 0)]
    paged = log_service.get_log_page(person, climbs=True)
    assert paged["days"] == out["days"] and "climbs" not in log_service.get_log_page(person)["days"][0]
    older = log_service.get_log_page(person, before=paged["before"], climbs=True)
    assert older["to"] == YESTERDAY and "climbs" not in older["days"][0]


# ---------------------------------------------------------------- T5: sizes

FAMILY = "\U0001f468‍\U0001f469‍\U0001f467"  # one picture, 5 code points
TEXTS = {"empty": ("", ""), "spaces only": ("  \t\n ", ""), "2,000": ("x" * 2000, "x" * 2000),
         "2,000 and spaces round it": (" " + "x" * 2000 + "\n", "x" * 2000), "2,001": ("x" * 2001, None),
         "newlines": ("one\n\ntwo\n", "one\n\ntwo"), "a family": (FAMILY * 400, FAMILY * 400),
         "a family past the limit": (FAMILY * 401, None), "right to left": ("כואב בכתף", "כואב בכתף")}


@pytest.mark.parametrize("sent, kept", TEXTS.values(), ids=TEXTS)
def test_the_sizes_of_a_note_on_each_kind(person, sent, kept):
    foods = {"entries": [{**RICE, "notes": sent}]}
    for write in (lambda: log_weight(person, notes=sent), lambda: log_waist(person, notes=sent),
                  lambda: services.log_food(person, foods, "claude")):
        out = write()
        if kept is None:
            assert out["error"] == "invalid_field" and f"notes is {len(sent)} characters; the most is 2000." in out[
                "message"]
            continue
        row = ok(out).get("weigh_in") or out.get("measurement") or out["entries"][0]
        assert row.get("notes", "") == kept and ("notes" in row) == bool(kept)
    made = climb(person)
    out = edit(person, "climb", made, notes=sent)
    assert out["error"] == "invalid_field" if kept is None else ok(out)["after"].get("notes", "") == kept


# ---------------------------------------------------------------- food: one note for the log, one for an item

def _food_notes(out) -> list:
    return [e.get("notes") for e in ok(out)["entries"]]


def test_a_food_logs_note_goes_on_its_first_entry_and_joins_the_one_there(person):
    assert _food_notes(eat(person, OATS, MILK, notes=NOTE)) == [NOTE, None]
    assert _food_notes(eat(person, OATS, {**RICE, "notes": OTHER})) == [None, OTHER]
    assert _food_notes(eat(person, {**RICE, "notes": OTHER}, MILK, notes=NOTE)) == [f"{NOTE}\n{OTHER}", None]
    assert _food_notes(eat(person, {**MILK, "notes": "y" * 1000}, notes="x" * 999)) == ["x" * 999 + "\n" + "y" * 1000]


@pytest.mark.parametrize("top, own, said", [
    ("x" * 1000, "y" * 1000, "2,001 characters"), ("x" * 2001, "y", "notes is 2001 characters; the most is 2000."),
    ("x", "y" * 2001, "Entry 1: notes is 2001 characters; the most is 2000.")])
def test_a_food_note_past_the_limit_is_refused_and_usda_is_asked_nothing(person, monkeypatch, top, own, said):
    config.use_settings(settings(**{"database_url": config.get_settings().database_url, "rebuild_enabled": True,
                                    "usda_api_key": "test-key", **WRITERS}))
    asked = []
    monkeypatch.setattr(usda, "food", lambda fdc: asked.append(fdc) or (None, usda.unavailable()))
    foods = ({**RICE, "notes": own}, {"usda_fdc_id": 173944, "grams": 120, "meal": "snack"})
    out = eat(person, *foods, notes=top)
    assert out["error"] == "invalid_field" and said in out["message"] and asked == []
    assert eat(person, RICE, foods[1])["error"] == "usda_unavailable" and asked == [173944]  # the stand-in is what runs
    with db.new_session() as s:
        assert s.scalars(select(fitness_store.FoodLog)).all() == []


def test_a_saved_meals_item_takes_no_note(person):
    out = services.save_food(person, {"name": "Breakfast", "items": [{**OATS, "notes": NOTE}]}, "claude")
    assert "error" in out


@pytest.mark.parametrize("changes", [{"notes": NOTE}, {"portion": "a bowl"}, {"protein_g": 12}],
                         ids=["notes", "portion", "macros"])
def test_a_set_is_still_a_duplicate_after_an_edit_that_leaves_what_the_food_is(person, changes):
    first = ok(eat(person, OATS, MILK, RICE))
    ok(edit(person, "food_entry", first["ids"][1], **changes))
    again = ok(eat(person, RICE, OATS, MILK))
    assert again["duplicate"] and again["ids"] == first["ids"]
    # A change of what the food is takes the entry out of its set, as before
    ok(edit(person, "food_entry", first["ids"][1], kcal=130))
    assert not ok(eat(person, OATS, MILK, RICE))["duplicate"]


@pytest.mark.parametrize("mixed", ["five, no notes"], indirect=True)
def test_mixed_an_edited_food_still_leaves_its_set(mixed):
    uid = _mixed_person(mixed)
    first = ok(eat(uid, OATS, MILK))
    ok(edit(uid, "food_entry", first["ids"][0], portion="a bowl"))
    assert not ok(eat(uid, OATS, MILK))["duplicate"]


# ---------------------------------------------------------------- the same entry sent again with another note

def log_run(uid, **more):
    return services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30, **more}, "claude")


REPEATS = {"bodyweight": log_weight, "measurement": log_waist, "cardio_entry": log_run,
           "food_entry": lambda uid, **more: eat(uid, {**RICE, **more})}


@pytest.mark.parametrize("kind", REPEATS)
def test_a_repeat_says_when_the_note_it_came_with_was_left_out(person, kind):
    log = REPEATS[kind]
    first = ok(log(person))
    assert LEFT_OUT not in first["summary"]
    again = ok(log(person, notes=NOTE))
    assert again["duplicate"] and again["summary"].endswith(LEFT_OUT) and NOTE not in json.dumps(again)
    for quiet in ({}, {"notes": None}, {"notes": "  "}):
        out = ok(log(person, **quiet))
        assert out["duplicate"] and LEFT_OUT not in out["summary"], quiet
    ok(edit(person, kind, first.get("id") or first["ids"][0], notes=NOTE))
    out = ok(log(person, notes=f"{NOTE} "))
    assert out["duplicate"] and LEFT_OUT not in out["summary"]
    assert ok(log(person, notes=OTHER))["summary"].endswith(LEFT_OUT)
    apart = ok(log(person, notes=OTHER, allow_repeat=True) if kind != "food_entry" else
               eat(person, {**RICE, "notes": OTHER}, allow_repeat=True))
    assert not apart["duplicate"] and LEFT_OUT not in apart["summary"]


def test_a_food_set_in_another_order_with_the_same_notes_says_nothing(person):
    noted = ({**OATS, "notes": NOTE}, MILK, {**RICE, "notes": OTHER})
    ok(eat(person, *noted))
    again = ok(eat(person, noted[2], noted[0], noted[1]))
    assert again["duplicate"] and LEFT_OUT not in again["summary"]
    swapped = ok(eat(person, {**OATS, "notes": OTHER}, MILK, {**RICE, "notes": NOTE}))
    assert swapped["duplicate"] and swapped["summary"].endswith(LEFT_OUT)


def test_two_same_foods_with_one_note_between_them_are_counted(person):
    ok(eat(person, {**RICE, "notes": NOTE}, RICE))
    assert LEFT_OUT not in ok(eat(person, RICE, {**RICE, "notes": NOTE}))["summary"]
    assert ok(eat(person, {**RICE, "notes": NOTE}, {**RICE, "notes": NOTE}))["summary"].endswith(LEFT_OUT)


def test_note_left_out_counts_each_note_with_what_its_row_is(person):
    assert common.note_left_out([("a", "")], []) == "" == common.note_left_out([("a", NOTE)], [("a", NOTE)])
    assert common.note_left_out([("a", NOTE)], [("b", NOTE)]) == LEFT_OUT


@pytest.mark.parametrize("mixed", sorted(MIXED), indirect=True)
def test_mixed_a_repeat_says_no_word_of_a_note(mixed):
    uid = _mixed_person(mixed)
    for log in (log_weight, log_waist, log_run, lambda uid, **more: eat(uid, RICE, **more)):
        ok(log(uid))
        out = ok(log(uid, notes=NOTE))
        assert out["duplicate"] and "note" not in out["summary"]
    assert common.note_left_out([("a", NOTE)], []) == ""


# ---------------------------------------------------------------- an import, with this package alone

ROWS = (weigh(YESTERDAY, 80), waist(YESTERDAY, 84), food_row(YESTERDAY), run(YESTERDAY), lifts(YESTERDAY))
UNITS = {"weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}


def _notes_stored(uid) -> dict:
    with db.new_session() as s:
        return {kind: s.scalars(select(model.notes).where(model.user_id == uid)).all()
                for kind, model in ENTRY_MODELS.items()}


@pytest.mark.parametrize("chunk", [imports.CHUNK, 0], ids=["many a statement", "one at a time"])
def test_folded_an_import_of_each_kind_works_and_writes_no_note(person, monkeypatch, chunk):
    monkeypatch.setattr(imports, "CHUNK", chunk)
    out = imported(person, *ROWS)
    assert out["batch"]["counts"]["ready"] == 5
    assert _notes_stored(person) == {"bodyweight": [""], "measurement": [""], "food_entry": [""], "climb": []}


def test_folded_an_import_in_parts_works_and_writes_no_note(person, monkeypatch):
    monkeypatch.setattr(import_parts, "SMALL_ROWS", 0)
    batch = staged(person, *ROWS)
    import_parts.run_until_idle(limit=100)  # the runner checks the file, then writes it after the yes
    yes(person, batch)
    import_parts.run_until_idle(limit=100)
    with db.new_session() as s:
        run_row = s.scalar(select(import_store.Run).where(import_store.Run.user_id == person))
        assert (run_row.batch_id, run_row.state, run_row.entries_written) == (batch, "done", 5)
    assert _notes_stored(person) == {"bodyweight": [""], "measurement": [""], "food_entry": [""], "climb": []}


@pytest.mark.parametrize("mixed", sorted(MIXED), indirect=True)
def test_mixed_an_import_of_each_kind_works_and_writes_no_note(mixed):
    uid = _mixed_person(mixed)
    out = ok(services.import_entries(uid, {"rows": list(ROWS), "dry_run": False, **UNITS}, "claude"))
    assert not out.get("dry_run")
    found = _notes_stored(uid)
    assert found["bodyweight"] == [""] and found["measurement"] == ([""] if measure_store.active() else [])
    assert found["food_entry"] == ([""] if fitness_store.active("food") else [])


# What imports._content gave these rows before 0035: the content a source's row is compared by.
CONTENT_BEFORE = {"bodyweight": "ce0afa0f95d0e3fa81459ce75837bf22cd05a302b99a7b4a9743a7bd5794fb87",
                  "measurement": "92de95ef8fa030f2853097293bdb9cdf2adf46f6865611096010d7826f6fc0d8",
                  "food_entry": "faf60c83b93dfa802f3112b44c19424b530b7add1bab4c0ff1cdd72d5af3d96b"}


def test_a_row_read_in_before_is_still_already_there(person):
    rows = [{**row, "source": {"id": n}} for n, row in enumerate(ROWS[:3], start=1)]
    imported(person, *rows, source="hevy")
    with db.new_session() as s:
        item = import_store.Item
        found = dict(s.execute(select(item.kind, item.content).where(item.user_id == person)).all())
    assert found == CONTENT_BEFORE
    again = ok(services.import_entries(person, {"rows": rows, "source": "hevy", **UNITS}, "claude"))
    assert again["batch"]["counts"]["duplicate"] == 3 and again["batch"]["counts"]["changed"] == 0


def test_the_three_builders_carry_a_note_when_a_frozen_row_has_one():
    """The rows of an import take notes with a later change: its frozen values are read here in their final form."""
    held = {"kg": 80, "dedupe_key": "k", "source": {"kg": 80}, "at": None}
    event = {"kind": "waist", "value": 80, "unit": "cm", "original_value": "80", "original_unit": "cm",
             "dedupe_key": "k"}
    eaten = {"meal": "lunch", "description": "Rice", "kcal": 1, "source": "you_said", "estimated": False}
    for more, want in (({}, ""), ({"notes": NOTE}, NOTE)):
        assert imports._weigh_in_row(1, "UTC", DAY, {**held, **more}, 1)["notes"] == want
        assert imports._event_row(1, "UTC", DAY, {**event, **more}, 1)["notes"] == want
        assert imports._food_row(1, "UTC", DAY, "k", {**eaten, **more}, 1)["notes"] == want


# ---------------------------------------------------------------- one question, asked in two places

TABLE = {"lifts": "lift_session", "cardio": "cardio_entry", "bodyweight": "bodyweight", "measurement": "measurement",
         "food": "food_entry"}
CALLS = {"lifts": {"parts": [{"movement": "Back Squat", "weight_kg": 100, "reps": 5}]},
         "cardio": {"parts": [{"movement": "Outdoor Run", "minutes": 30}]}, "bodyweight": {"details": {"kg": 80}},
         "measurement": {"details": {"kind": "waist", "value": 80}}, "food": {"details": {"entries": [RICE]}}}


def test_takes_notes_and_route_agree_on_every_kind_folded(person):
    assert set(TABLE) == set(log_shape.KINDS) and all(common.takes_notes(kind) for kind in (*TABLE.values(), "climb"))
    assert not any(common.takes_notes(kind) for kind in ("saved_food", "goal", "routine", "program", "context", None))
    for kind, call in CALLS.items():
        routed = log_shape.route({"kind": kind, **call, "notes": NOTE}, every_kind_notes=True)
        assert routed.refusal is None and routed.arguments["notes"] == NOTE, kind
        details = {**call.get("details", {}), "notes": NOTE}
        inside = log_shape.route({"kind": kind, **call, "details": details}, every_kind_notes=True).refusal
        assert inside["message"] == "details.notes: notes goes at the top of log, beside kind."
        assert inside["fix"] == "Send notes at the top of log, not in details."


@pytest.mark.parametrize("mixed", sorted(MIXED), indirect=True)
def test_takes_notes_and_route_agree_on_every_kind_mixed(mixed):
    for kind, call in CALLS.items():
        takes = common.takes_notes(TABLE[kind])
        assert takes == (kind in log_shape.NOTES_KINDS)
        routed = log_shape.route({"kind": kind, **call, "notes": NOTE})
        assert (routed.refusal is None) == takes
        inside = log_shape.route({"kind": kind, **call, "details": {**call.get("details", {}), "notes": NOTE}}).refusal
        if takes:
            assert routed.arguments["notes"] == NOTE and "goes at the top of log" in inside["message"]
            continue
        assert (routed.refusal["message"], routed.refusal["fix"]) == (
            f"{kind} takes no notes.", "Leave notes out: only lifts and cardio take notes.")
        assert inside["message"] == f"'details.notes' is not a field {kind} takes in details."
        assert "notes" not in log_shape.route({"kind": kind, **call, "notes": None}).arguments
    assert not common.takes_notes("climb")


def test_the_page_of_notes_has_a_link_and_is_no_named_page():
    assert links.NOTES_PATH == "/settings/context" and "notes" not in links.NAMES
    assert links.notes_page() == config.get_settings().site_origin + "/settings/context"


def test_the_checked_food_entry_has_a_notes_key_only_with_text(person):
    with db.new_session() as s:
        for sent, want in ({}, None), ({"notes": None}, None), ({"notes": " "}, None), ({"notes": f" {NOTE}"}, NOTE):
            out, errors = food_service._check_entry(s, person, {**RICE, **sent}, "Entry 1", "lunch", {})
            assert errors == [] and out.get("notes") == want and ("notes" in out) == (want is not None)


def test_every_kind_an_edit_lists_agrees_with_takes_notes(person):
    for kind, fields in entries.EDITABLE.items():
        assert ("notes" in entries.editable(kind)) == common.takes_notes(kind)
        assert [f for f in entries.editable(kind) if f in fields] == list(fields)
    assert "notes" not in context_activity.CLIMB_FIELDS and "notes" not in food_service.ENTRY_FIELDS
