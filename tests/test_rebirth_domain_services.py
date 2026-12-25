"""The services around the switched activity and food stores (Stages 4 and 5): cardio, food, saved foods and meals,
USDA entries, routines, the program's coverage and repeat food read and write the new tables when their domain is
active, and a second account sees nothing of the first."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app import calllog, config, context_api, db, fitness_store, metrics, services
from app.models import Base, Exercise, UsdaFood, User
from app.services import consent, context_activity, context_plan, usda
from tests.conftest import settings
from tests.test_rebirth_food import DAY, person, switched  # noqa: F401 - fixtures: every domain active
from tests.test_usda import Fake, banana

ON = date(2026, 12, 17)  # DAY, a Thursday; the clock is 12:00 UTC, 17:30 in Kolkata
MONTH = dict(start=date(2026, 12, 1), end=date(2026, 12, 31))


def count(table, uid=None):
    with db.session_scope() as s:
        query = select(func.count()).select_from(table)
        if uid is not None:
            query = query.where(table.c.user_id == uid)
        return s.scalar(query)


def old(name):
    return Base.metadata.tables[name]


def run(uid, minutes=30, km=None, activity="Outdoor Run", **more):
    data = {"exercise": activity, "minutes": minutes, "date": DAY, **more}
    if km is not None:
        data["distance_km"] = km
    return services.log_cardio(uid, data, "claude")


def roti(uid, kcal=120, **more):
    return services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": kcal, **more},
                              "claude")


def eat(uid, *entries, **data):
    return services.log_food(uid, {"entries": list(entries), "date": DAY, **data}, "claude")


# ---------------------------------------------------------------- cardio

def test_cardio_is_estimated_and_counted_on_the_new_store(person, make_user):
    other = make_user(time_zone="UTC").id
    assert "error" not in services.log_bodyweight(person, {"kg": 80}, "claude")
    out = run(person, 30, 5)
    assert "error" not in out, out
    with db.session_scope() as s:
        met = s.scalar(select(Exercise.met).where(Exercise.name == "Outdoor Run"))
    assert out["id"] > 800 and out["entry"]["revision"] == 1 and out["entry"]["zone"] == "Asia/Kolkata"
    assert out["estimate"]["kcal"] == int(metrics.cardio_kcal(met, 80.0, 30)) and out["estimate"]["weight_kg"] == 80
    assert out["week"]["minutes"] == 30
    assert run(person, 20)["week"]["minutes"] == 50
    assert count(fitness_store.cardio, person) == 2 and count(old("cardio_entry")) == 0
    theirs = run(other, 10)
    assert theirs["week"]["minutes"] == 10 and theirs["estimate"] is None  # no weigh-in of their own
    assert services.get_cardio(other)["activities"][0]["sessions_28d"] == 1


def test_cardio_bests_are_kept_by_activity(person, make_user):
    other = make_user(time_zone="UTC").id
    first = run(person, 30, 5)["id"]
    fast = run(person, 25, 5)["id"]
    run(person, 40, 3, activity="Outdoor Walk")
    runs = services.get_cardio(person, "Outdoor Run")
    assert [x["id"] for x in runs["sessions"]] == [fast, first]
    assert runs["bests"]["fastest_pace"]["pace"] == "5:00" and runs["bests"]["fastest_pace"]["entry_id"] == fast
    assert runs["week"]["minutes"] == 95
    names = [a["exercise"] for a in services.get_cardio(person)["activities"]]
    assert names == ["Outdoor Run", "Outdoor Walk"]
    assert services.get_cardio(other, "Outdoor Run")["sessions"] == []
    assert services.get_cardio(other)["activities"] == []


def test_a_known_time_is_kept_and_a_time_on_another_day_is_refused(person, make_user):
    other = make_user(time_zone="UTC").id
    out = run(person, 30, 5, occurred_at="2026-12-17T07:10:00+05:30")
    assert "error" not in out, out
    entry = out["entry"]
    assert entry["original_time"] == "2026-12-17T07:10:00+05:30"
    assert datetime.fromisoformat(entry["occurred_at"]) == datetime(2026, 12, 17, 1, 40, tzinfo=timezone.utc)
    for wrong in ("2026-12-16T07:10:00+05:30", "2026-12-17T07:10:00", "not a time", "2026-12-17T20:00:00+00:00"):
        refused = run(person, 20, occurred_at=wrong)
        assert refused["error"] == "invalid_date", (wrong, refused)
    assert count(fitness_store.cardio, person) == 1
    # The day is each person's own: 20:00 UTC on the 16th is the 17th in Kolkata, and still the 16th in UTC.
    assert run(other, 20, occurred_at="2026-12-16T20:00:00+00:00")["error"] == "invalid_date"
    theirs = run(other, 20, occurred_at="2026-12-17T08:00:00+00:00")
    assert "error" not in theirs and theirs["entry"]["zone"] == "UTC"
    assert count(fitness_store.cardio, other) == 1 and count(fitness_store.cardio, person) == 1
    assert services.edit_entry(other, "cardio_entry", entry["id"], {"minutes": 1}, "web")["error"] == "not_found"


@pytest.mark.old_side
def test_without_the_switch_a_known_time_is_not_a_cardio_field(make_user):
    uid = make_user(time_zone="UTC").id
    out = services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30,
                                    "occurred_at": "2026-12-17T07:10:00+00:00"}, "claude")
    assert out["error"] == "invalid_field" and "occurred_at" not in out["fix"]
    plain = services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30}, "claude")
    assert "revision" not in plain["entry"] and "zone" not in plain["entry"]


def test_withdrawn_sharing_refuses_cardio_food_and_saved_foods(person):
    consent.take_back(person, "assistant")
    for out in (run(person, 30), eat(person, {"description": "Dal", "kcal": 180}), roti(person)):
        assert out["error"] == "consent_required", out
    assert count(fitness_store.cardio, person) == count(fitness_store.eaten, person) == 0
    assert count(fitness_store.saved, person) == 0


# ---------------------------------------------------------------- food

def test_a_usda_entry_is_stored_on_the_new_store_and_holds_its_cached_food(person, make_user, switched, monkeypatch):
    options, _ = switched
    other = make_user(time_zone="UTC").id
    config.use_settings(settings(**options, usda_api_key="test-key"))
    fake = Fake(banana(shape="detail"))
    monkeypatch.setattr(usda, "urlopen", fake)
    out = eat(person, {"usda_fdc_id": 173944, "grams": 120, "meal": "snack"})
    assert "error" not in out, out
    (entry,) = out["entries"]
    assert (entry["source"], entry["kcal"], entry["grams"], entry["description"]) == ("usda", 107, 120.0,
                                                                                     "Bananas, raw")
    assert entry["protein_g"] is None and entry["macros_estimated"] is None  # no figure: unknown, never 0
    assert entry["revision"] == 1 and entry["id"] > 300 and len(fake.requests) == 1
    assert count(fitness_store.eaten, person) == 1 and count(old("food_entry")) == 0
    assert count(fitness_store.eaten, other) == 0
    assert services.edit_entry(other, "food_entry", entry["id"], {"kcal": 1}, "web")["error"] == "not_found"
    assert services.delete_entry(person, "food_entry", entry["id"], "web")["deleted"]
    later = datetime(2026, 12, 17, 12, tzinfo=timezone.utc) + timedelta(days=usda.CACHE_DAYS + 1)
    with db.session_scope() as s:
        s.add(UsdaFood(fdc_id=1, description="Nobody's", data_type="SR Legacy", kcal_per_100g=10,
                       fetched_at=datetime(2026, 12, 17, 12, tzinfo=timezone.utc)))
    assert all(calllog._delete_food_caches(later))
    with db.session_scope() as s:
        assert set(s.scalars(select(UsdaFood.fdc_id))) == {173944}  # a hidden entry still names it
    assert services.find_food(other, "banana")["recent"] == []


def test_without_sharing_a_usda_food_is_never_looked_up(person, switched, monkeypatch):
    options, _ = switched
    config.use_settings(settings(**options, usda_api_key="test-key"))
    fake = Fake(banana(shape="detail"))
    monkeypatch.setattr(usda, "urlopen", fake)
    consent.take_back(person, "assistant")
    assert eat(person, {"usda_fdc_id": 173944, "grams": 120})["error"] == "consent_required"
    meal = services.save_food(person, {"name": "Snack", "items": [{"usda_fdc_id": 173944, "grams": 120},
                                                                   {"description": "Tea", "kcal": 40}]}, "claude")
    assert meal["error"] == "consent_required"
    assert fake.requests == [] and count(fitness_store.eaten, person) == count(fitness_store.saved, person) == 0


def test_a_changed_saved_food_turns_its_revision_and_keeps_the_version(person, make_user):
    other = make_user(time_zone="UTC").id
    first = roti(person)
    food_id = first["food"]["id"]
    assert first["created"] and first["food"]["revision"] == 1 and food_id > 400
    assert roti(person)["food"]["revision"] == 1  # a save that changes nothing writes nothing
    changed = roti(person, kcal=130, protein_g_per_serving=3)
    assert changed["food"]["revision"] == 2 and changed["food"]["protein_g_per_serving"] == 3
    with db.session_scope() as s:
        kept = s.execute(select(fitness_store.Revision.kind, fitness_store.Revision.entry_id)
                         .where(fitness_store.Revision.user_id == person)).all()
    assert [tuple(k) for k in kept] == [("saved_food", food_id)]
    assert count(old("saved_food")) == 0 and count(old("entry_version")) == 0
    assert services.delete_entry(person, "saved_food", food_id, "web")["deleted"]
    gone = services.list_saved_foods(person)["foods"][0]
    back = roti(person, kcal=130, protein_g_per_serving=3)  # brought back unchanged: still a change of state
    assert back["food"]["id"] == food_id and back["food"]["revision"] > gone["revision"]
    listed = services.list_saved_foods(person)["foods"]
    assert [(f["id"], f["deleted_at"]) for f in listed] == [(food_id, None)]
    assert services.list_saved_foods(other)["foods"] == [] and services.find_food(other, "roti")["saved"] == []


def test_a_meal_adds_up_its_items_and_never_holds_a_meal(person, make_user):
    other = make_user(time_zone="UTC").id
    food_id = roti(person, protein_g_per_serving=3)["food"]["id"]
    items = [{"saved_food_id": food_id, "servings": 2}, {"description": "Dal", "kcal": 180, "protein_g": 9}]
    meal = services.save_food(person, {"name": "Thali", "items": items}, "claude")
    assert "error" not in meal, meal
    shown = meal["food"]
    assert shown["kcal_per_serving"] == 420 and shown["protein_g_per_serving"] == 15
    assert shown["carbs_g_per_serving"] is None and shown["revision"] == 1  # an item without carbs: unknown
    assert [i["kcal"] for i in shown["items"]] == [240, 180]
    nested = services.save_food(person, {"name": "Feast", "items": [{"saved_food_id": shown["id"]},
                                                                     {"description": "Curd", "kcal": 60}]}, "claude")
    assert "error" in nested or "errors" in nested
    logged = eat(person, {"saved_food_id": shown["id"], "servings": 1, "meal": "lunch"})
    assert "error" not in logged and logged["day"]["total_kcal"] == 420
    theirs = services.save_food(other, {"name": "Thali", "items": items}, "claude")
    assert "error" in theirs or "errors" in theirs  # another person's saved food is no item of theirs
    assert count(fitness_store.saved, other) == 0


def test_food_found_again_comes_from_the_new_store(person, make_user):
    other = make_user(time_zone="UTC").id
    food_id = roti(person)["food"]["id"]
    eat(person, {"saved_food_id": food_id, "servings": 2, "meal": "dinner"},
        {"description": "Dal", "kcal": 180, "meal": "dinner"})
    found = services.find_food(person, "roti")
    assert found["saved"][0]["times_logged"] == 1 and found["saved"][0]["revision"] == 1
    assert [r["description"] for r in services.find_food(person, "dal")["recent"]] == ["Dal"]
    assert services.find_food(other, "dal")["recent"] == []
    again = eat(person, {"saved_food_id": food_id, "servings": 2, "meal": "dinner"},
                {"description": "Dal", "kcal": 180, "meal": "dinner"})
    assert again["duplicate"] and count(fitness_store.eaten, person) == 2


def test_repeat_food_reads_the_new_store(person, make_user):
    other = make_user(time_zone="UTC").id
    food_id = roti(person)["food"]["id"]
    eat(person, {"saved_food_id": food_id, "servings": 2, "meal": "dinner"})
    roti(person, kcal=150)  # what was eaten keeps the numbers it was logged with
    query = dict(name="Roti", **MONTH, for_assistant=False)
    assert context_activity.repeat_food_history(person, **query)["status"] == "confirm_match"
    assert context_activity.repeat_food_history(other, **query)["status"] == "no_match"
    answer = context_activity.repeat_food_history(person, **query, confirmed_food_id=food_id, amount=Decimal(1),
                                                  unit="servings")
    assert answer["kcal"] == "120.00" and (answer["source"], answer["estimated"]) == ("saved_food", False)
    asked = dict(job="repeat_food", food="Roti", start="2026-12-01", end="2026-12-31")
    assert context_api.review(person, **asked)["evidence"]["status"] == "confirm_match"
    assert context_api.review(other, **asked)["evidence"]["status"] == "no_match"


# ---------------------------------------------------------------- routines and the program

def test_a_routine_s_last_time_and_the_program_s_coverage_read_the_new_store(person, make_user):
    other = make_user(time_zone="UTC").id
    routine = {"name": "Pull day", "lifts": [{"exercise": "Deadlift", "sets": 3, "reps": 5, "weight_kg": 90},
                                             {"exercise": "Outdoor Run", "minutes": 20}]}
    program = {"name": "Block", "start_on": DAY,
               "blocks": [{"weeks": 4, "days": [{"weekday": "thursday", "routine": "Pull day"}]}]}
    for uid in (person, other):
        assert "error" not in services.save_routine(uid, routine, "claude")
        assert "error" not in services.save_program(uid, program, "claude")
    assert "error" not in services.log_lifts(person, {"date": DAY, "sets": [
        {"exercise": "Deadlift", "weight_kg": 100, "reps": 5}, {"exercise": "Deadlift", "weight_kg": 110, "reps": 3}]},
        "claude")
    run(person, 30, 5)

    def items(uid):
        return {x["exercise"]: x for x in services.get_routines(uid)["routines"][0]["lifts"]}

    mine = items(person)
    assert mine["Deadlift"]["weight_kg"] == 110 and mine["Deadlift"]["weight_from"] == "last_session"
    assert [s["weight_kg"] for s in mine["Deadlift"]["last"]["sets"]] == [100, 110]
    assert mine["Outdoor Run"]["last"]["minutes"] == 30 and mine["Outdoor Run"]["last"]["distance_km"] == 5
    theirs = items(other)
    assert theirs["Deadlift"]["last"] is None and theirs["Outdoor Run"]["last"] is None
    with db.new_session() as s:
        plan = context_plan.compare_plan(s, s.get(User, person), "Deadlift", ON)
        assert (plan["planned"], plan["days_with_lift"]) == (1, 1)
        plan = context_plan.compare_plan(s, s.get(User, other), "Deadlift", ON)
        assert (plan["planned"], plan["days_with_lift"]) == (1, 0)
