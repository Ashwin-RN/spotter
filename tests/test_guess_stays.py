"""A number the assistant worked out stays marked as an estimate wherever it goes: into a saved food, into a meal, into each
entry logged from them, the day's total, the export and back, through a correction and an undo. Migration 0041's two marks."""
import csv
import io

import pytest

from app import db, fitness_store, services
from app.services import common
from tests.test_rebirth_import_faithful import eaten, foods
from tests.test_rebirth_import_page import group, shown, staged, yes
from tests.test_rebirth_memory import person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

GUESS = {"description": "Chicken curry", "kcal": 400, "protein_g": 30, "estimated": True, "portion": "a big bowl"}
OWN = {"description": "Rice", "kcal": 200, "protein_g": 4}


@pytest.fixture
def uid(make_user):
    return make_user(time_zone="UTC").id


def ok(out: dict) -> dict:
    assert "error" not in out, out
    return out


def save(uid, by="claude", **fields) -> dict:
    return ok(services.save_food(uid, {"name": "Usual lunch", **fields}, by))["food"]


def plain(uid, by="claude", kcal=400, **fields) -> dict:
    return save(uid, by, serving_label="1 bowl", kcal_per_serving=kcal, **fields)


def eat(uid, food, **fields) -> dict:
    return ok(services.log_food(uid, {"entries": [{"saved_food_id": food["id"], **fields}], "allow_repeat": True}, "claude"))


def marks(row: dict) -> tuple:
    return bool(row.get("estimated")), bool(row.get("macros_estimated"))


def day(uid) -> dict:
    return services.get_log(uid)["days"][0]


# ---------------------------------------------------------------- into a saved food and a meal

def test_a_meal_with_a_guess_in_it_is_one_and_so_is_each_entry_logged_from_it(uid):
    meal = save(uid, items=[GUESS, OWN])
    assert marks(meal) == (True, True) and [marks(one) for one in meal["items"]] == [(True, True), (False, False)]
    assert meal["items"][0]["portion"] == "a big bowl"
    out = eat(uid, meal, servings=2)
    [entry] = out["entries"]
    assert (entry["kcal"], entry["source"], *marks(entry)) == (1200, "saved_food", True, True)
    assert "Usual lunch, 1,200 kcal, saved food, estimate. Day total 1,200 kcal, 1,200 kcal of it estimated." in out["summary"]
    assert out["note"].startswith("1 entry is the assistant's estimate")
    assert day(uid)["food"]["estimated_kcal"] == 1200


def test_a_meal_of_the_persons_own_numbers_is_no_guess(uid):
    meal = save(uid, items=[OWN, {**OWN, "description": "Dal"}])
    assert marks(meal) == (False, False) and "estimated" not in meal and "estimated" not in meal["items"][0]
    out = eat(uid, meal)
    assert marks(out["entries"][0]) == (False, False) and "estimate" not in out["summary"]


def test_a_guess_goes_on_through_a_saved_food_inside_a_meal(uid):
    curry = plain(uid, name="Curry", estimated=True)
    meal = save(uid, items=[{"saved_food_id": curry["id"]}, OWN])
    assert marks(meal) == (True, False) and marks(eat(uid, meal)["entries"][0]) == (True, False)


@pytest.mark.parametrize("sent, kept", [
    ({}, (False, False)),
    ({"estimated": True}, (True, False)),
    ({"protein_g_per_serving": 30}, (False, False)),
    ({"protein_g_per_serving": 30, "estimated": True}, (True, True)),  # one that guessed the kcal guessed these too
    ({"protein_g_per_serving": 30, "macros_estimated": True}, (False, True)),  # a label's kcal with a guessed protein
    ({"protein_g_per_serving": 30, "estimated": True, "macros_estimated": False}, (True, False)),
    ({"macros_estimated": True}, (False, False)),  # no macros, so none is a guess
])
def test_a_saved_food_keeps_whose_its_numbers_are(uid, sent, kept):
    food = plain(uid, **sent)
    assert marks(food) == kept and marks(eat(uid, food)["entries"][0]) == kept
    assert marks(services.find_food(uid, "usual")["saved"][0]) == kept


def test_a_guess_of_a_meals_food_needs_its_portion_as_a_logged_one_does(uid):
    refused = services.save_food(uid, {"name": "Lunch", "items": [{k: v for k, v in GUESS.items() if k != "portion"}, OWN]}, "claude")
    assert refused["error"] == "missing_field" and "Item 1: portion is missing for an estimate." in refused["message"]


def test_get_data_tells_the_guessed_foods_from_the_others(uid):
    plain(uid, estimated=True), plain(uid, name="Roti")
    out = ok(services.get_data(uid, {"area": "saved_foods", "fields": ["name", "macros_estimated"], "filters": {"estimated": True}}))
    assert (out["columns"], out["rows"]) == (["name", "macros_estimated"], [["Usual lunch", False]])


# ---------------------------------------------------------------- when a guess stops being one

def test_the_same_number_saved_again_with_nothing_said_of_it_stays_a_guess(uid):
    plain(uid, estimated=True, protein_g_per_serving=30)
    assert marks(plain(uid, grams_per_serving=350)) == (True, True)
    assert marks(plain(uid, protein_g_per_serving=30)) == (True, True)
    assert marks(plain(uid, estimated=False)) == (False, True)
    assert marks(plain(uid, macros_estimated=False, protein_g_per_serving=30)) == (False, False)


def test_a_new_number_is_the_persons_unless_the_call_says_it_was_worked_out(uid):
    plain(uid, estimated=True, protein_g_per_serving=30)
    assert marks(plain(uid, kcal=420, estimated=True)) == (True, True)
    assert marks(plain(uid, by="web", kcal=450)) == (False, True)


def test_a_guess_confirmed_on_its_entry_is_the_persons_and_still_of_its_food(uid):
    meal = save(uid, items=[GUESS, OWN])
    [entry] = eat(uid, meal)["entries"]
    out = ok(services.edit_entry(uid, "food_entry", entry["id"], {"kcal": 600, "protein_g": 34}, "web"))["after"]
    assert (out["source"], out["saved_food_id"], out["servings"], *marks(out)) == ("saved_food", meal["id"], 1, False, False)
    assert day(uid)["food"]["estimated_kcal"] == 0


def test_a_number_confirmed_by_mistake_is_said_to_be_a_guess_again_and_is_still_of_its_food(uid):
    [entry] = eat(uid, plain(uid, estimated=True))["entries"]
    ok(services.edit_entry(uid, "food_entry", entry["id"], {"kcal": 400}, "web"))
    said = ok(services.edit_entry(uid, "food_entry", entry["id"], {"kcal": 400, "estimated": True}, "claude"))
    out = said["after"]
    assert (out["source"], out["kcal"], out["estimated"]) == ("saved_food", 400, True)
    assert "an estimate again" in said["summary"] and "confirmed" not in said["summary"], said["summary"]


def test_a_new_amount_never_takes_the_number_of_a_food_without_its_mark(uid):
    [stated] = eat(uid, plain(uid))["entries"]
    plain(uid, kcal=400.4, estimated=True)  # the food's number is a guess now, and prints as the entry's own
    out = ok(services.edit_entry(uid, "food_entry", stated["id"], {"servings": 3}, "claude"))["after"]
    assert out["kcal"] == 1200 and marks(out) == (False, False)


def test_a_new_amount_of_a_guess_the_person_confirmed_is_of_their_number(uid):
    [entry] = eat(uid, plain(uid, estimated=True))["entries"]
    ok(services.edit_entry(uid, "food_entry", entry["id"], {"kcal": 400}, "web"))
    out = ok(services.edit_entry(uid, "food_entry", entry["id"], {"servings": 2}, "claude"))["after"]
    assert out["kcal"] == 800 and marks(out) == (False, False)


def test_a_guess_that_came_in_a_file_keeps_its_servings_when_it_is_confirmed(person):  # noqa: F811
    batch = staged(person, eaten("2026-12-10", {"description": "Curry", "kcal": "400", "meal": "lunch", "source": "saved_food",
                                                "servings": "2", "estimated": "true"}), source="spotter")
    ok(yes(person, batch))
    with db.new_session() as s:
        entry = s.query(fitness_store.FoodLog.id).filter_by(user_id=person).scalar()
    out = ok(services.edit_entry(person, "food_entry", entry, {"kcal": 400}, "web"))["after"]
    assert (out["source"], out["servings"], out["estimated"]) == ("saved_food", 2, False)


def test_a_meals_foods_sent_back_as_they_were_given_are_the_same_meal(uid):
    curry = {**GUESS, "macros_estimated": False}  # the calories are a guess, the protein is off the pack
    first = save(uid, items=[curry, OWN])
    assert marks(first) == (True, False)
    fields = ("description", "kcal", "protein_g", "estimated", "macros_estimated", "portion")
    again = save(uid, name="The same lunch", items=[{k: one[k] for k in fields if one.get(k) is not None} for one in first["items"]])
    assert marks(again) == (True, False)


def test_a_mark_sent_for_a_whole_meal_is_refused_and_not_dropped(uid):
    out = services.save_food(uid, {"name": "Lunch", "items": [OWN, OWN], "estimated": True}, "claude")
    assert out["message"] == "estimated was sent with items." and out["fix"] == "Send estimated on each item that is an estimate."
    assert marks(ok(services.save_food(uid, {"name": "Lunch", "items": [OWN, OWN], "estimated": False}, "claude"))["food"]) == (False, False)


def test_guessed_grams_are_said_to_be_so(uid):
    said = ok(services.save_food(uid, {"name": "Dal", "serving_label": "1 bowl", "kcal_per_serving": 180, "protein_g_per_serving": 9,
                                       "estimated": True}, "claude"))["summary"]
    assert said.endswith("Protein 9 g a serving, an estimate."), said


def test_a_label_with_the_very_number_that_was_guessed_makes_it_the_persons(uid):
    plain(uid, estimated=True)
    assert marks(plain(uid, estimated=False)) == (False, False)


def test_the_page_that_edits_a_guessed_food_says_that_it_is_one(site):  # noqa: F811
    client, _, uid, _ = site
    guessed, stated = plain(uid, estimated=True), plain(uid, name="Roti")
    said = [">estimate</span>. If you change the kcal" in client.get(f"/foods/{f['id']}/edit").text for f in (guessed, stated)]
    assert said == [True, False]


def test_a_new_amount_of_a_guess_is_a_guess(uid):
    [entry] = eat(uid, save(uid, items=[GUESS, OWN]))["entries"]
    out = ok(services.edit_entry(uid, "food_entry", entry["id"], {"servings": 2}, "claude"))["after"]
    assert out["kcal"] == 1200 and marks(out) == (True, True)


# ---------------------------------------------------------------- an undo, the export and back

def test_an_undo_brings_the_mark_back_and_a_version_of_before_it_had_none(uid):
    food = plain(uid, estimated=True)
    plain(uid, kcal=450)
    assert marks(ok(services.restore_entry(uid, "saved_food", food["id"], "claude", undo_edit=True))["entry"]) == (True, False)
    with db.session_scope() as s:
        row = s.get(fitness_store.FoodSaved, food["id"])
        before = {k: v for k, v in common.version_of(row).items() if k not in ("estimated", "macros_estimated")}
        common.put_back(s, row, before)
        assert (row.estimated, row.macros_estimated) == (False, False)


def test_the_export_has_the_marks(uid):
    eat(uid, save(uid, items=[GUESS, OWN]))
    files = services.export_data(uid)["files"]
    [saved], [entry] = (list(csv.DictReader(io.StringIO(files[name].lstrip("\ufeff")))) for name in ("saved_foods.csv", "food_entries.csv"))
    assert (saved["estimated"], saved["macros_estimated"]) == ("true", "true")
    assert (entry["source"], entry["estimated"], entry["macros_estimated"]) == ("saved_food", "true", "true")


def test_an_import_of_the_export_keeps_the_marks(person):  # noqa: F811
    entry = {"kcal": "400", "meal": "lunch", "source": "saved_food", "servings": "1", "protein_g": "30"}
    batch = staged(person, eaten("2026-12-10", {**entry, "description": "Curry", "estimated": "true", "macros_estimated": "true"},
                                 {**entry, "description": "Dal", "estimated": "false", "macros_estimated": "false"},
                                 {**entry, "description": "Rice", "source": "you_said", "servings": "", "estimated": "true"}),
                   source="spotter")
    assert group(shown(person, batch), "invalid")["rows"] == 0
    ok(yes(person, batch))
    got = foods(person)
    assert [marks(got[name]) for name in ("Curry", "Dal")] == [(True, True), (False, False)]
    assert got["Rice"]["estimated"] is False  # a number the person said is theirs, whatever a file's other column has
