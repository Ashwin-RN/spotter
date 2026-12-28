"""What a log means (services/meaning.py), the first workout of a week, and a corrected amount of food. Synthetic data only; no
network. The clock is Thursday 19 November 2026, noon UTC, unless a test sets its own."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app import calllog, db, services
from app.models import UsdaFood, User
from app.services import asks, meaning, memory, target_offer, trends, usda
from tests.conftest import settings as make_settings

TODAY = date(2026, 11, 19)
MONDAY = date(2026, 11, 16)


def at(monkeypatch, on: date) -> None:
    monkeypatch.setattr(db, "utcnow", lambda: datetime(on.year, on.month, on.day, 12, tzinfo=timezone.utc))


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    at(monkeypatch, TODAY)


@pytest.fixture
def uid(make_user):
    return make_user(time_zone="UTC").id


CALLS = iter(range(1, 10_000))


def said(uid, work) -> list[str]:
    """What is worth saying of one call's log, under a request id of its own as every call has."""
    held = calllog.REQUEST_ID.set(f"call-{next(CALLS)}")
    try:
        out = work()
        assert "error" not in out and "errors" not in out, out
        return meaning.beside(uid, out).get("worth_saying", [])
    finally:
        calllog.REQUEST_ID.reset(held)


def ago(n: int) -> str:
    return (TODAY - timedelta(days=n)).isoformat()


def lift(uid, kg, reps=5, n=0, name="Bench Press", count=1, **more):
    return lambda: services.log_lifts(uid, {"date": ago(n), "sets": [
        {"exercise": name, "weight_kg": kg, "reps": reps}] * count, **more}, "claude")


def eat(uid, kcal=500, n=0, **more):
    return lambda: services.log_food(uid, {"date": ago(n), "entries": [
        {"description": "rice", "kcal": kcal, "estimated": False, **more}]}, "claude")


def weigh(uid, kg, n=0):
    return lambda: services.log_bodyweight(uid, {"kg": kg, "date": ago(n)}, "claude")


def run(uid, km=None, minutes=30, n=0):
    return lambda: services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": minutes, "date": ago(n),
                                             **({"distance_km": km} if km else {})}, "claude")


@pytest.fixture(autouse=True)
def loud(monkeypatch):
    """A read that fails leaves its sentence out: here it fails the test."""
    def fail(message, *args):
        raise AssertionError(message % args)
    monkeypatch.setattr(meaning.log_, "error", fail)


# ---------------------------------------------------------------- a workout

def test_a_first_time_says_nothing_and_a_best_names_the_day_it_beat(uid):
    assert said(uid, lift(uid, 60, n=10)) == []
    assert said(uid, lift(uid, 66)) == ["New best: Bench Press estimated max 77 kg, up from 70 kg on Mon 9 Nov."]


def test_near_the_best_level_with_it_and_better_than_last_time(uid):
    for kg, n in ((90, 20), (60, 5)):
        said(uid, lift(uid, kg, n=n))
    assert said(uid, lift(uid, 87, n=3)) == ["Bench Press, by estimated max, is 3.5 kg short of your best, 105 kg on Fri 30 Oct."]
    assert said(uid, lift(uid, 90, n=2)) == ["Bench Press, by estimated max, is level with your best, 105 kg on Fri 30 Oct."]
    assert said(uid, lift(uid, 60, n=1)) == []
    assert said(uid, lift(uid, 72)) == ["Bench Press, by estimated max, is 14 kg better than last time, 70 kg on Wed 18 Nov."]


def test_sets_added_one_by_one_say_a_thing_once(uid):
    said(uid, lift(uid, 80, n=5))
    assert len(said(uid, lift(uid, 78))) == 1
    assert said(uid, lift(uid, 78)) == []
    assert said(uid, lift(uid, 70)) == []
    assert said(uid, lift(uid, 100, name="Back Squat")) == []  # its first time, beside a bench that was said before
    assert said(uid, lift(uid, 82))[0].startswith("New best: Bench Press estimated max 95.7 kg, up from 93.3 kg")


def test_reps_with_no_weight_have_a_best_too(uid):
    said(uid, lift(uid, 0, 10, n=4, name="Pull-Up"))
    assert said(uid, lift(uid, 0, 9, name="Pull-Up")) == [
        "Pull-Up is 1 rep short of your best, 10 reps in one set on Sun 15 Nov."]
    assert said(uid, lift(uid, 0, 12, name="Pull-Up")) == [
        "New best: Pull-Up 12 reps in one set, up from 10 reps on Sun 15 Nov."]


def test_a_workout_logged_late_is_no_best_when_a_later_one_beat_it(uid):
    said(uid, lift(uid, 60, n=20))
    said(uid, lift(uid, 90, n=2))
    assert not any("New best" in text for text in said(uid, lift(uid, 70, n=9)))


# ---------------------------------------------------------------- food

def target(uid, **more):
    assert "error" not in services.update_settings(uid, more, "web")


def test_food_says_what_is_left_of_today_and_nothing_with_no_target_or_of_yesterday(uid):
    assert said(uid, eat(uid)) == []
    target(uid, calorie_target_kcal=2000, protein_target_g=150)
    assert said(uid, eat(uid, 300, n=1)) == []
    assert said(uid, eat(uid, 700, protein_g=60)) == ["800 kcal and at most 90 g of protein left today."]
    assert said(uid, eat(uid, 900, protein_g=95)) == ["100 kcal over your 2,000 kcal, and your 150 g of protein is done today."]


def test_a_figure_never_to_be_brought_up_is_in_no_sentence(uid, monkeypatch):
    target(uid, calorie_target_kcal=2000, protein_target_g=150)
    monkeypatch.setattr(meaning.memory, "unsaid", lambda *_: frozenset({"calories", "food"}))
    assert not any("kcal" in text for text in said(uid, eat(uid, 700, protein_g=60)))


# ---------------------------------------------------------------- the rest

def test_a_weigh_in_says_what_is_left_to_the_goal_else_its_pace(uid):
    for kg, days_ago in ((82, 21), (81.5, 14), (81, 7)):
        assert said(uid, weigh(uid, kg, days_ago)) == []
    # half a kilo less each week: the straight line through the 4 days
    assert said(uid, weigh(uid, 80.5)) == [
        "Your weight is moving -0.5 kg a week, by the weigh-ins on 4 days since Thu 29 Oct."]
    assert "error" not in services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "target_date": "2027-03-31"}, "web")
    assert said(uid, weigh(uid, 79.8)) == [
        "4.8 kg to go to your goal, Body weight 75 kg by Wed 31 Mar 2027."]


def test_cardio_says_the_longest_and_the_fastest_against_a_run_that_is_there(uid):
    assert said(uid, run(uid, 5, 30, n=9)) == []
    assert said(uid, run(uid, 5, 28, n=6)) == [
        "Your fastest Outdoor Run of 5 km or more so far, 5:36 per km. The fastest before was 6:00 per km, on Tue 10 Nov."]
    assert said(uid, run(uid, 8, 50, n=4)) == ["Your longest Outdoor Run so far, 8 km, up from 5 km on Fri 13 Nov."]
    assert said(uid, run(uid, 3, 25)) == []


def test_a_tape_measure_against_the_one_before_and_sleep_against_its_usual_range(uid):
    def measure(kind, value, n=0):
        return lambda: services.log_measurement(uid, {"kind": kind, "value": value, "date": ago(n)}, "claude")
    assert said(uid, measure("waist", 90, 14)) == []
    assert said(uid, measure("waist", 88.5)) == ["Waist is down 1.5 cm since Thu 5 Nov, when it was 90 cm."]
    for n in range(25, 0, -1):
        assert said(uid, measure("sleep_hours", 7 + n % 5 / 4, n)) == [] or n < 6
    assert said(uid, measure("sleep_hours", 5.5)) == ["Sleep is below your usual 7 h to 8 h, by the last 25 days you logged."]


def test_two_sentences_at_most_and_one_of_each_kind_first(uid):
    found = [meaning.Point("lift_session", "a", "A.", 1), meaning.Point("lift_session", "b", "B.", 1),
             meaning.Point("food_entry", "c", "C.", 5)]
    assert meaning.said(found) == ["A.", "C."] and meaning.said(found[:2]) == ["A.", "B."] and meaning.said([]) == []


def test_what_was_there_already_what_waits_and_a_read_that_fails_say_nothing(uid, monkeypatch):
    target(uid, calorie_target_kcal=2000)
    out = eat(uid)()
    assert meaning.beside(uid, {**out, "duplicate": True}) == {} == meaning.beside(uid, {"error": "x"})
    assert meaning.beside(uid, {"results": [{"item": 0, "kind": "food_entry", "waiting": True}]}) == {}
    seen = []
    monkeypatch.setattr(meaning.log_, "error", lambda *a: seen.append(a))
    monkeypatch.setitem(meaning.READERS, "food_entry", (meaning.food.FoodEntry, lambda now: 1 / 0))
    assert meaning.beside(uid, out) == {} and len(seen) == 1


# ---------------------------------------------------------------- the first workout of a week

def test_the_first_workout_ever_is_compared_with_nothing(uid, monkeypatch):
    at(monkeypatch, MONDAY)
    assert "irst workout" not in lift(uid, 60, n=3)()["summary"]


def test_a_monday_is_told_from_the_week_before_and_not_from_itself(uid, monkeypatch):
    lift(uid, 60, n=8)()
    at(monkeypatch, MONDAY)
    out = services.log_lifts(uid, {"sets": [{"exercise": "Bench Press", "weight_kg": 60, "reps": 5}]}, "claude")
    assert out["summary"].endswith(" First workout this week: 2 weeks in a row with a workout.")


@pytest.mark.parametrize("days, words", [
    ((), ""), ((30,), " First workout this week."), ((8, 15), " First workout this week: 3 weeks in a row with a workout."),
    ((8, 22), " First workout this week: a workout in 3 of the last 4 weeks.")])
def test_weeks_in_a_row_are_in_a_row(uid, days, words):
    for n in days:
        lift(uid, 60, n=n)()
    lift(uid, 60)()
    with db.new_session() as s:
        assert trends.first_workout_line(s, uid, TODAY, TODAY) == words


# ---------------------------------------------------------------- a corrected amount of food

NUMBERS = ("kcal", "protein_g", "carbs_g", "fat_g", "grams", "servings", "portion", "source", "macros_estimated")


def stored(out) -> dict:
    return {name: out["after"][name] for name in NUMBERS}


def change(uid, entry, by="claude", **changes):
    return services.edit_entry(uid, "food_entry", entry, changes, by)


@pytest.fixture
def usda_rice(uid, monkeypatch):
    monkeypatch.setattr(usda, "get_settings", lambda: make_settings(usda_api_key="test-key"))
    with db.session_scope() as s:
        s.add(UsdaFood(fdc_id=7, description="Rice, cooked", data_type="Foundation", kcal_per_100g=130, protein_g_per_100g=2.7,
                       carbs_g_per_100g=28.2, fat_g_per_100g=0.3, macros_read=True, fetched_at=db.utcnow()))
    out = services.log_food(uid, {"entries": [{"usda_fdc_id": 7, "grams": 80, "portion": "80 g"}]}, "claude")
    assert "error" not in out, out
    return out["entries"][0]["id"]


@pytest.fixture
def roti(uid):
    food = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120, "grams_per_serving": 40,
                                    "protein_g_per_serving": 3.5}, "claude")
    assert "error" not in food, food
    out = services.log_food(uid, {"entries": [{"saved_food_id": food["id"], "servings": 2}]}, "claude")
    return out["entries"][0]["id"]


def test_a_food_from_the_database_is_worked_out_for_its_new_grams_and_an_undo_brings_back_both(uid, usda_rice):
    out = change(uid, usda_rice, grams=100)
    assert stored(out) == {"kcal": 130, "protein_g": 2.7, "carbs_g": 28.2, "fat_g": 0.3, "grams": 100, "servings": None,
                           "portion": None, "source": "usda", "macros_estimated": False}, out
    assert "It was 80 g and 104 kcal. 100 g makes it 130 kcal" in out["summary"] and "note" not in out
    assert "Day total 130 kcal." in out["summary"]
    back = services.restore_entry(uid, "food_entry", usda_rice, "claude", undo_edit=True)["entry"]
    assert (back["kcal"], back["grams"], back["protein_g"], back["portion"]) == (104, 80, 2.2, "80 g")


def test_a_saved_food_takes_servings_or_the_grams_of_them(uid, roti):
    assert (stored(change(uid, roti, servings=3))["kcal"], stored(change(uid, roti, grams=60))["servings"]) == (360, 1.5)
    out = change(uid, roti, servings=1.5)
    assert out["changed"] == [] and "nothing changed" in out["summary"]


def test_a_saved_food_changed_since_goes_by_the_entry_s_own_numbers(uid, roti):
    services.save_food(uid, {"name": "Roti", "serving_label": "1 big roti", "kcal_per_serving": 200}, "claude")
    assert stored(change(uid, roti, servings=3)) | {"kcal": 360, "protein_g": 10.5} == stored(
        services.edit_entry(uid, "food_entry", roti, {"servings": 3}, "claude"))


def test_a_macro_the_person_stated_stays_and_is_asked_about(uid, usda_rice):
    change(uid, usda_rice, protein_g=9)
    out = change(uid, usda_rice, grams=160)
    assert stored(out)["protein_g"] == 9 and stored(out)["kcal"] == 208 and "protein stayed as the person stated" in out["note"]


def test_the_amount_and_a_number_or_no_food_to_work_from_are_refused(uid, usda_rice):
    assert change(uid, usda_rice, grams=100, kcal=90)["error"] == "invalid_field"
    assert "servings" in change(uid, usda_rice, servings=2)["message"]
    assert "Send grams" in change(uid, usda_rice, portion="100 g")["fix"]
    own = eat(uid, 500)()["entries"][0]["id"]
    assert "no saved or USDA food" in change(uid, own, grams=100)["message"]


def test_an_estimate_for_a_new_portion_comes_as_a_new_estimate(uid):
    entry = eat(uid, 400, estimated=True, portion="80 g", protein_g=20)()["entries"][0]["id"]
    refused = change(uid, entry, portion="100 g")
    assert refused["error"] == "invalid_field" and "kcal and protein" in refused["message"]
    assert "protein" in change(uid, entry, portion="100 g", kcal=500, estimated=True)["message"]
    out = change(uid, entry, portion="100 g", kcal=500, protein_g=25, estimated=True)
    assert stored(out) | {"kcal": 500, "protein_g": 25, "portion": "100 g", "source": "claude_estimate",
                          "macros_estimated": True} == stored(out)
    assert "error" not in change(uid, entry, by="web", portion="120 g")  # the page's own form shows each number


def test_a_stated_number_stays_when_the_portion_changes(uid):
    entry = eat(uid, 400, portion="80 g")()["entries"][0]["id"]
    out = change(uid, entry, portion="100 g")
    assert stored(out)["kcal"] == 400 and out["note"].startswith("kcal stayed as the person stated: ask them once")


# ---------------------------------------------------------------- the daily target offered

def offered(uid) -> dict | None:
    with db.session_scope() as s:
        return asks.offer(s, s.get(User, uid))


def aim(uid, value=75, by="2027-03-31"):
    assert "error" not in services.set_goal(uid, {"kind": "bodyweight", "target_value": value, "target_date": by}, "web")


def fed(uid, kcal=2300):
    for n in range(1, 21):
        assert "error" not in eat(uid, kcal, n)()
        weigh(uid, 82, n)()
    weigh(uid, 82, 21)(), weigh(uid, 82)()


def at_goal(uid) -> str | None:
    with db.session_scope() as s:
        return target_offer.at_goal(s, s.get(User, uid), TODAY)


def test_a_target_is_worked_out_from_the_person_s_own_days_and_set_by_nobody(uid):
    fed(uid)
    aim(uid)
    ask = offered(uid)
    assert ask["question"] == (
        "About 2,300 kcal a day keeps your weight steady, by your own last 21 days, and 410 kcal less loses the 0.37 kg a week "
        "your goal needs. 120 g of protein is 1.6 g for each kilo of your goal weight, inside the 1.4 to 2.0 advised for people "
        "who train. Do you want 1,890 kcal and 120 g of protein as your daily target?")
    assert "calorie_target_kcal 1890 and protein_target_g 120" in ask["how"] and ask["answers"] == []
    with db.new_session() as s:
        assert s.get(User, uid).calorie_target_kcal is None


def test_with_too_little_logged_it_says_what_is_needed_and_offers_protein(uid):
    weigh(uid, 82)()
    aim(uid)
    said_ = at_goal(uid)
    assert "Needs food logged on 14 more of the last 21 days." in said_ and "Do you want 120 g of protein" in said_
    assert offered(uid) is None  # asked with the goal, so not again


def test_a_date_too_soon_goes_by_a_gentle_pace_and_a_low_figure_is_not_offered(uid, make_user):
    fed(uid)
    aim(uid, by="2026-12-20")
    assert "over 1% of your weight a week, which is too fast" in at_goal(uid)
    low = make_user(time_zone="UTC").id
    fed(low, 1800)
    aim(low)
    assert "none that low" in at_goal(low) and "calorie_target_kcal" not in at_goal(low)


def test_no_goal_a_target_or_a_no_to_questions_offers_nothing(uid, make_user):
    fed(uid)
    assert offered(uid) is None
    aim(uid)
    target(uid, suggest_questions=False)
    assert at_goal(uid) is None
    target(uid, suggest_questions=True, calorie_target_kcal=2000)
    assert at_goal(uid) is None and offered(uid) is None


@pytest.mark.parametrize("about, stops", [(["targets", "food"], True), (["protein"], True), (["dairy"], False)])
def test_a_limit_they_keep_about_targets_stops_the_offer(uid, about, stops):
    fed(uid)
    aim(uid)
    kept = memory.save(uid, {"text": "none of that for now", "kind": "limit", "about": about}, "claude")
    assert "error" not in kept, kept
    assert (offered(uid) is None) == stops


def test_it_is_asked_twice_two_weeks_apart_and_then_no_more(uid, monkeypatch):
    fed(uid)
    aim(uid)
    seen = []
    for n in range(0, 45):
        at(monkeypatch, TODAY + timedelta(days=n))
        if n:
            eat(uid, 2300, 1 - n)()
        weigh(uid, 82, -n)()
        seen += [n] if (ask := offered(uid)) and "daily target" in ask["question"] else []
    assert seen == [0, 14]
