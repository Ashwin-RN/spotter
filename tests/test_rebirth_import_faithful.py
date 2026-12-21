"""Stage 9, fix job F: an import keeps what it reads. A food entry keeps its macros, its portion and, from a Spotter
export, who supplied its number and its saved or USDA amount, each as the file gives it, nothing worked out; another
app's file never claims more than "you_said" from an import. A chat import on the folded surface takes what the page
takes: a set of reps, a time or a distance, and an own lift made in it records what its sets show. Off the folded
surface nothing of it is taken. Synthetic data only; no network."""

import pytest
from sqlalchemy import select

from app import db, fitness_store
from app.models import Exercise, User
from tests.test_rebirth_activity_surfaces import call, listed, rpc
from tests.test_rebirth_agent_surface import mixed  # noqa: F401 - a fixture
from tests.test_rebirth_import_page import group, shown, staged, yes
from tests.test_rebirth_memory import ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

FOOD_COLUMNS = ("description", "meal", "kcal", "source", "estimated", "saved_food_id", "servings", "usda_fdc_id",
                "grams", "protein_g", "carbs_g", "fat_g", "macros_estimated", "portion", "logged_by")


def foods(uid) -> dict[str, dict]:
    """Each live food entry of the account by its description, every column a food holds."""
    FoodEntry = fitness_store.foods()[1]
    with db.new_session() as s:
        return {e.description: {c: getattr(e, c) for c in FOOD_COLUMNS}
                for e in s.scalars(select(FoodEntry).where(FoodEntry.user_id == uid, FoodEntry.deleted_at.is_(None)))}


def written(client, auth, arguments: dict) -> dict:
    """import_entries called with arguments that hold a token of its own (call's own argument is the bearer)."""
    r = rpc(client, "tools/call", {"name": "import_entries", "arguments": arguments}, token=auth)
    assert r.status_code == 200, r.text[-400:]
    return r.json()["result"]["structuredContent"]


def eaten(on, *entries) -> dict:
    return {"kind": "food_entry", "date": on, "entries": list(entries)}


# ---------------------------------------------------------------- part 1: a food keeps what log keeps

def test_another_apps_food_keeps_its_macros_and_portion_as_the_file_gives_them_and_a_blank_stays_unknown(person):
    batch = staged(person, eaten("2026-12-12",
                                 {"description": "Oatmeal with banana", "kcal": "320", "meal": "breakfast",
                                  "protein_g": "12", "carbs_g": "58", "fat_g": "6", "portion": "1 serving"},
                                 {"description": "Black coffee", "kcal": "5", "meal": "breakfast", "protein_g": "0"}),
                   source="loseit")
    assert group(shown(person, batch), "invalid")["rows"] == 0
    ok(yes(person, batch))
    got = foods(person)
    oats, coffee = got["Oatmeal with banana"], got["Black coffee"]
    assert (oats["protein_g"], oats["carbs_g"], oats["fat_g"], oats["portion"]) == (12.0, 58.0, 6.0, "1 serving")
    assert oats["macros_estimated"] is False  # the file's numbers, never marked as an estimate
    assert (coffee["protein_g"], coffee["carbs_g"], coffee["fat_g"]) == (0.0, None, None)  # 0 as given, blank unknown
    assert coffee["portion"] is None and coffee["macros_estimated"] is False
    for entry in got.values():  # who supplied it: the only truthful value the model has, with logged_by import
        assert (entry["source"], entry["estimated"], entry["logged_by"]) == ("you_said", False, "import")


def test_a_meal_total_keeps_its_macros_in_the_shape_its_calories_take(person):
    """A MyFitnessPal or Cronometer meal total: one entry described as that total, its macros beside its calories."""
    batch = staged(person, eaten("2026-12-14", {"description": "MyFitnessPal lunch total", "kcal": "640.0",
                                                "meal": "lunch", "protein_g": "38", "carbs_g": "70",
                                                "fat_g": "20"}), source="myfitnesspal")
    ok(yes(person, batch))
    total = foods(person)["MyFitnessPal lunch total"]
    assert (total["kcal"], total["protein_g"], total["carbs_g"], total["fat_g"]) == (640, 38.0, 70.0, 20.0)


def test_a_spotter_export_brings_each_food_back_with_who_supplied_its_number(person):
    batch = staged(person, eaten(
        "2026-12-10",
        {"description": "Samosa", "kcal": "260", "meal": "snack", "source": "claude_estimate", "portion": "2 small"},
        {"description": "Roti", "kcal": "240", "meal": "dinner", "source": "saved_food", "servings": "2",
         "protein_g": "6", "macros_estimated": "false"},
        {"description": "Rice, cooked", "kcal": "195", "meal": "lunch", "source": "usda", "grams": "150",
         "usda_fdc_id": "169756", "protein_g": "4", "carbs_g": "42.4", "fat_g": "0.4", "macros_estimated": "false"},
        {"description": "Dal", "kcal": "300", "meal": "lunch", "source": "you_said", "protein_g": "15",
         "macros_estimated": "true"}), source="spotter")
    assert group(shown(person, batch), "invalid")["rows"] == 0
    ok(yes(person, batch))
    got = foods(person)
    assert (got["Samosa"]["source"], got["Samosa"]["estimated"], got["Samosa"]["portion"]) == (
        "claude_estimate", True, "2 small")
    assert (got["Roti"]["source"], got["Roti"]["servings"], got["Roti"]["saved_food_id"]) == ("saved_food", 2.0, None)
    assert got["Roti"]["macros_estimated"] is False
    rice = got["Rice, cooked"]
    assert (rice["source"], rice["grams"], rice["usda_fdc_id"], rice["carbs_g"]) == ("usda", 150.0, 169756, 42.4)
    assert (got["Dal"]["source"], got["Dal"]["macros_estimated"]) == ("you_said", True)


@pytest.mark.parametrize("entry, why", [
    ({"source": "claude_estimate"}, "'source' is not a field"),  # another app's file: no provenance of its own
    ({"servings": "2"}, "'servings' is not a field"),
])
def test_another_apps_file_cannot_say_who_supplied_a_number(person, entry, why):
    batch = staged(person, eaten("2026-12-12", {"description": "Toast", "kcal": "150", "meal": "breakfast", **entry}),
                   source="loseit")
    view = shown(person, batch)
    assert group(view, "invalid")["rows"] == 1 and why in str(view)


@pytest.mark.parametrize("entry, why", [
    ({"source": "said"}, "is not one Spotter writes"),
    ({"source": "you_said", "servings": "2"}, "servings goes only with source saved_food"),
    ({"source": "saved_food", "grams": "100"}, "grams goes only with source usda"),
    ({"source": "you_said", "protein_g": "5", "macros_estimated": "maybe"}, "is not true or false"),
])
def test_a_spotter_row_that_says_what_spotter_never_writes_is_refused(person, entry, why):
    batch = staged(person, eaten("2026-12-12", {"description": "Toast", "kcal": "150", "meal": "breakfast", **entry}),
                   source="spotter")
    view = shown(person, batch)
    assert group(view, "invalid")["rows"] == 1 and why in str(view), view


def test_a_chat_import_keeps_a_foods_macros_and_portion(site):
    client, token, uid, _ = site
    rows = [eaten("2026-12-12", {"description": "Paneer roll", "kcal": 410, "meal": "dinner", "protein_g": 18,
                                 "carbs_g": 45, "fat_g": 16, "portion": "1 roll"})]
    preview = call(client, token, "import_entries", rows=rows)
    assert "error" not in preview and preview["failed"] == [], preview
    done = written(client, token, {"rows": rows, "dry_run": False, "token": preview["token"]})
    assert "error" not in done, done
    roll = foods(uid)["Paneer roll"]
    assert (roll["protein_g"], roll["carbs_g"], roll["fat_g"], roll["portion"], roll["macros_estimated"]) == (
        18.0, 45.0, 16.0, "1 roll", False)


@pytest.mark.parametrize("mixed", ["five, no notes"], indirect=True)
def test_off_the_folded_surface_an_import_takes_a_foods_three_fields_as_before(mixed):
    client, token, uid = mixed
    tool = listed(client, token)["import_entries"]
    food_schema = tool["inputSchema"]["$defs"]["ImportFoodIn"]["properties"]
    assert set(food_schema) == {"description", "kcal", "meal"}
    with db.session_scope() as s:
        s.get(User, uid).time_zone = "UTC"
    out = call(client, token, "import_entries", rows=[eaten("2026-12-12", {"description": "Toast", "kcal": 150,
                                                                          "meal": "breakfast", "protein_g": 5})])
    assert "'protein_g' is not a field of an imported food entry" in out.get("failed", [{}])[0].get("message", ""), out


# ---------------------------------------------------------------- part 3: a chat import takes what the page takes

def sets_of(uid) -> list[tuple]:
    Session, Set = fitness_store.lifts()
    with db.new_session() as s:
        return [(name, w, r, t, d) for name, w, r, t, d in s.execute(
            select(Exercise.name, Set.weight_kg, Set.reps, Set.time_s, Set.distance_m)
            .join(Session, Set.session_id == Session.id).join(Exercise, Exercise.id == Set.exercise_id)
            .where(Session.user_id == uid, Session.deleted_at.is_(None)).order_by(Set.id))]


def owned(uid) -> list[tuple]:
    with db.new_session() as s:
        return [(e.name, e.records) for e in s.scalars(select(Exercise).where(Exercise.user_id == uid)
                                                        .order_by(Exercise.id))]


def session(*sets) -> dict:
    return {"kind": "lift_session", "date": "2026-12-12", "sets": list(sets)}


def test_a_chat_import_takes_a_holds_time_and_a_carrys_distance_as_the_page_does(site):
    client, token, uid, _ = site
    rows = [session({"exercise": "Plank", "weight": 0, "time_s": 60},
                    {"exercise": "Farmer's Carry", "weight": 24, "distance": 0.04, "time_s": 30},
                    {"exercise": "Back Squat", "weight": 100, "reps": 5})]
    preview = call(client, token, "import_entries", rows=rows, weight_unit="kg", distance_unit="km")
    assert "error" not in preview and preview["failed"] == [], preview
    done = written(client, token, {"rows": rows, "weight_unit": "kg", "distance_unit": "km", "dry_run": False,
                                   "token": preview["token"]})
    assert "error" not in done, done
    assert sets_of(uid) == [("Plank", 0.0, None, 60, None), ("Farmer's Carry", 24.0, None, 30, 40.0),
                            ("Back Squat", 100.0, 5, None, None)]


def test_a_sets_distance_in_a_chat_needs_its_unit_and_a_lift_of_reps_still_refuses_a_time(site):
    client, token, uid, _ = site
    out = call(client, token, "import_entries", rows=[session(
        {"exercise": "Farmer's Carry", "weight": 24, "distance": 40, "time_s": 30})], weight_unit="kg")
    assert out["error"] == "missing_unit" and "distance_unit" in out["message"]
    reps = call(client, token, "import_entries", rows=[session(
        {"exercise": "Bench Press", "weight": 60, "reps": 5, "time_s": 40})], weight_unit="kg")
    assert reps["failed"] and "Bench Press" in reps["failed"][0]["message"]
    plank = call(client, token, "import_entries", rows=[session({"exercise": "Plank", "weight": 0, "reps": 1})],
                 weight_unit="kg")
    assert plank["failed"] and "an import takes sets of reps" not in plank["failed"][0]["message"]
    assert sets_of(uid) == []


@pytest.mark.parametrize("sets, records", [
    ([{"weight": 0, "time_s": 45}], "time"),
    ([{"weight": 40, "distance": 0.02, "time_s": 20}], "distance and time"),
    ([{"weight": 40, "reps": 8}, {"weight": 40, "time_s": 20}], "reps"),
])
def test_an_own_lift_made_in_a_chat_import_records_what_its_sets_show(site, sets, records):
    client, token, uid, _ = site
    rows = [session(*({"exercise": "Zorbo Wall Hold", **x} for x in sets))]
    out = call(client, token, "import_entries", rows=rows, weight_unit="kg", distance_unit="km",
               own=["Zorbo Wall Hold"])
    assert owned(uid) == [("Zorbo Wall Hold", records)], out


def test_the_folded_import_publishes_a_sets_time_and_distance_and_a_foods_macros(site):
    client, token, _, _ = site
    tool = listed(client, token)["import_entries"]
    defs = tool["inputSchema"]["$defs"]
    sets = next(v for k, v in defs.items() if k.endswith("SetIn"))["properties"]
    food = next(v for k, v in defs.items() if k.endswith("FoodIn"))["properties"]
    assert {"reps", "time_s", "distance"} <= set(sets) and {"protein_g", "carbs_g", "fat_g", "portion"} <= set(food)
    assert "A set takes reps, a time or a distance, as its lift records." in tool["description"]
    assert "an import takes sets of reps" not in tool["description"]
