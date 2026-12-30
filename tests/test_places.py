"""A card by its places (app/services/places.py), against its contract, docs/contracts/card-says.md: the shape that every card has, the
rows a person follows, and what each kind of log puts where. Everything is logged through the MCP functions, no network."""
import copy
import json
from datetime import date
from pathlib import Path

import pytest

from app import db, formatting, whole
from app.look import Look
from app.models import User
from app.services import cards, places, targets
from tests.card_shape import SPOILED, faults
from tests.test_cards import Chat, ago, call, chat, food, run, texts, weigh  # noqa: F401
from tests.test_looks import pick
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

EXAMPLES = Path(__file__).parent / "fixtures" / "card_says"
TODAY = date.fromisoformat(ago(0))


def examples(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def sent(chat, function="log", **what):
    """The card of one message, held to the shape."""
    card = chat.send(function, **what)["card"]
    assert not faults(json.loads(json.dumps(card)), TODAY)
    return card


def part(chat, function="log", **what):
    card = sent(chat, function, **what)
    assert len(card["parts"]) == 1 and not card["lines"], card
    return card["parts"][0]


def words(rows):
    return [row["words"] for row in rows]


def water(ml, mode="increment"):
    return {"kind": "measurement", "details": {"kind": "water_ml", "value": ml, "mode": mode}}


def aim(chat, thing, value):
    with db.session_scope() as s:
        targets.put(s, s.get(User, chat.uid), thing, value, "web")


# ================================================================ the shape

@pytest.mark.parametrize("name", ["cards", "things", "edges", "looks"])
def test_every_example_has_the_shape(name):
    assert {of: found for of, card in examples(name).items() if (found := faults(card))} == {}


@pytest.mark.parametrize("n", range(len(SPOILED)))
def test_a_card_spoiled_on_purpose_is_caught(n):
    name, spoil = SPOILED[n]
    spoil(card := copy.deepcopy(examples("cards")[name]))
    assert faults(card)


def test_a_name_is_cut_at_a_word_and_a_sentence_never():
    assert places.cut("Salmon") == "Salmon"
    long = places.cut("Slow cooked lamb shoulder with roast potatoes, carrots, peas and mint")
    assert long == "Slow cooked lamb shoulder with roast potatoes, carrots, peas…" and len(long) <= places.NAME
    assert len(places.cut("x" * 200)) == places.NAME
    assert places.short("One is here. " + "Two " * 40) == "One is here."
    assert places.short("Two " * 40) == ""


def test_names_are_as_many_as_fit_and_the_rest_are_counted():
    assert places.listed(["Rice", "Dal"]) == "Rice, Dal"
    said = places.listed([f"Food number {n}" for n in range(20)])
    assert said.startswith("Food number 0, ") and said.endswith(" more") and len(said) <= places.WORDS


def test_a_picture_has_5_rows_or_4_and_the_rest():
    rows = [{"id": n} for n in range(7)]
    assert places.bars(rows[:5]) == {"kind": "bars", "rows": rows[:5]}
    assert places.bars(rows[:6]) == {"kind": "bars", "rows": rows[:4], "more": {"count": 2, "rows": rows[4:6]}}
    assert places.bars([]) is None
    compared = places.part("a", "A", {"words": "a"}, rows)["compared"]
    assert compared == [*rows[:4], {"kind": "more", "count": 3, "rows": rows[4:]}]


def test_a_line_has_5_points_and_a_small_wobble_stays_small():
    points = [[ago(n), 80 + n / 10, "", ""] for n in range(5, 0, -1)]
    assert places.line(points[1:], None) is None and places.line([[ago(9), None, "", ""], *points[1:]], None) is None
    plain, held = places.line(points, None), places.line(points, 0.4)
    assert (plain["low"], plain["high"]) == (80.1, 80.5)
    assert held["high"] - held["low"] == pytest.approx(1.6)


# ================================================================ the rows a person follows

def test_a_meal_has_what_was_before_it_what_it_adds_and_the_day(chat):  # noqa: F811
    chat.settings(calorie_target_kcal=2000, protein_target_g=120)
    chat.send(**food(("Oats", 385, {"protein_g": 13.3, "macros_estimated": False}), ("Milk", 105, {}), meal="breakfast"))
    dinner = part(chat, **food(("Salmon", 312, {"protein_g": 30.4}), ("Potatoes", 280, {"protein_g": 6.6, "portion": "a big plate"})))
    assert (dinner["id"], dinner["name"], dinner["answer"]["words"], dinner["note"]) == ("food", "Dinner", "592 kcal", "Salmon, Potatoes")
    assert words(dinner["compared"]) == ["490 kcal before it"]
    assert words(dinner["next"]) == ["918 kcal left today", "Protein is not known for 1 food: Milk"]
    kcal, protein = dinner["picture"]["rows"]
    assert [kcal[key]["value"] for key in ("before", "this", "day", "target", "left")] == [490, 592, 1082, 2000, 918]
    assert (kcal["side"], kcal["stands"], protein["side"], protein["stands"]) == ("under", "left", "reach", "left")
    assert protein["before"]["note"] == "1 of 2 not known" and protein["this"]["note"] == "Estimated"
    assert protein["day"]["note"] == "37 g of it estimated, 1 of 4 not known" and protein["left"]["words"] == "about 69.7 g"
    assert [(one["name"], one["new"]) for one in kcal["entries"]] == [("Breakfast", False), ("This dinner", True)]
    assert kcal["entries"][1]["rows"] == [["Salmon", "amount not logged", "312 kcal"], ["Potatoes", "a big plate", "280 kcal"]]


def test_the_sums_of_a_card_are_the_answer_s_own(chat):  # noqa: F811
    chat.settings(calorie_target_kcal=2000, protein_target_g=120)
    chat.send(**food(("Rice", 300, {"protein_g": 6.1}), meal="lunch"))
    kcal, protein = part(chat, **food(("Eggs", 200, {"protein_g": 18.2})))["picture"]["rows"]
    assert f"Day total {kcal['day']['words']}" in chat.said["summary"] and f"{kcal['left']['words']} left of the" in chat.said["summary"]
    assert f"Protein {protein['day']['words']}, {protein['left']['words'].removeprefix('about ')} left" in chat.said["summary"]


def test_what_has_a_target_comes_first_and_the_rest_keeps_its_order(chat):  # noqa: F811
    shake = food(("Shake", 180, {"protein_g": 24, "carbs_g": 8, "fat_g": 2, "macros_estimated": False}))
    names = lambda: [row["id"] for row in part(chat, **shake)["picture"]["rows"]]  # noqa: E731
    assert names() == ["calories", "protein", "carbs", "fat"]
    chat.settings(fat_target_g=70)
    shake["details"]["entries"][0]["kcal"] = 181
    assert names() == ["fat", "calories", "protein", "carbs"]
    pick(chat.uid, lead="carbs")
    shake["details"]["entries"][0]["kcal"] = 182
    assert names() == ["carbs", "fat", "calories", "protein"]


def test_the_calories_stay_the_answer_of_who_put_nothing_first(chat):  # noqa: F811
    chat.settings(protein_target_g=100)
    first = part(chat, **food(("Eggs", 200, {"protein_g": 18})))
    assert first["picture"]["rows"][0]["id"] == "protein" and first["answer"]["words"] == "200 kcal"
    pick(chat.uid, lead="protein")
    second = part(chat, **food(("Tofu", 150, {"protein_g": 15})))
    assert (second["answer"]["words"], second["note"]) == ("15 g", "Protein in Tofu")


def test_what_a_person_leaves_out_is_on_no_row_and_the_short_card_has_no_bars(chat):  # noqa: F811
    chat.settings(calorie_target_kcal=2000, protein_target_g=100)
    pick(chat.uid, hide=["calories"])
    held = part(chat, **food(("Eggs", 200, {"protein_g": 18})))
    assert [row["id"] for row in held["picture"]["rows"]] == ["protein"] and "kcal" not in " ".join(texts(held))
    pick(chat.uid, show=["calories"], size="short")
    short = part(chat, **food(("Toast", 150, {"protein_g": 5})))
    assert "picture" not in short and words(short["next"]) == ["1,650 kcal left today"]


def test_a_day_past_its_limit_says_how_far_and_a_number_to_reach_says_reached(chat):  # noqa: F811
    chat.settings(calorie_target_kcal=1500, protein_target_g=100)
    feast = part(chat, **food(("Feast", 1800, {"protein_g": 130})))
    kcal, protein = feast["picture"]["rows"]
    assert (kcal["stands"], kcal["left"]["words"]) == ("over", "300 kcal") and words(feast["next"]) == ["300 kcal over today"]
    assert (protein["stands"], protein["left"]["value"], protein["left"]["words"]) == ("reached", 0, "0 g")


def test_a_meal_of_a_past_day_is_of_that_day_and_says_how_it_closed(chat):  # noqa: F811
    with db.session_scope() as s:
        user = s.get(User, chat.uid)
        user.calorie_target_kcal = 2000  # one that always held
    chat.send(**food(("Soup", 500, {}), n=2, meal="lunch"))
    chat.send(**food(("Bread", 100, {})))
    old = part(chat, **food(("Pie", 900, {}), n=2))
    row, = old["picture"]["rows"]
    assert old["name"] == "Dinner, 15 Dec" and row["day"]["value"] == 1400
    assert row["stands"] == "reached" and "left" not in row and words(old["next"]) == ["600 kcal under the target that day"]
    late = part(chat, **food(("Cake", 700, {}), n=2))
    assert late["picture"]["rows"][0]["stands"] == "over" and words(late["next"]) == ["100 kcal over the target that day"]


def test_2_meals_in_1_message_are_1_part_and_their_sum(chat):  # noqa: F811
    both = part(chat, items=[food(("Rice", 200, {})), food(("Soup", 180, {}), meal="lunch")])
    assert (both["name"], both["answer"]["words"]) == ("2 meals", "380 kcal")
    assert [one["new"] for one in both["picture"]["rows"][0]["entries"]] == [True, True]


def test_a_thing_that_adds_up_is_read_from_how_it_adds_up(chat):  # noqa: F811
    chat.send(**water(500))
    second = part(chat, **water(250))
    assert (second["id"], second["answer"]["words"], words(second["compared"])) == ("water", "250 ml", ["500 ml before it"])
    assert "picture" not in second
    aim(chat, "water", 2000)
    row, = (third := part(chat, **water(300)))["picture"]["rows"]
    assert [row[key]["value"] for key in ("before", "this", "day", "left")] == [750, 300, 1050, 950]
    assert words(third["next"]) == ["950 ml water left today"]
    row, = part(chat, **water(1800, "total"))["picture"]["rows"]  # a total takes the place of what was there
    assert "before" not in row and row["day"]["value"] == 1800


def test_the_rows_are_of_all_that_a_message_holds(chat):  # noqa: F811
    aim(chat, "water", 2000)
    card = sent(chat, items=[food(("Soup", 200, {})), water(500)])
    assert [row["id"] for row in card["parts"][0]["picture"]["rows"]] == ["water", "calories"]
    assert [(line["name"], line["figure"]["words"]) for line in card["lines"]] == [("Water", "500 ml")]


def test_one_function_gives_the_rows_for_a_person_a_day_and_what_was_logged(chat):  # noqa: F811
    chat.send(**food(("Rice", 200, {})))
    with db.new_session() as s:
        assert places.followed(s, s.get(User, chat.uid), TODAY, [], Look(), frozenset()) == []


# ================================================================ lifts

def test_a_workout_of_1_lift_has_its_sets_and_no_graph(chat):  # noqa: F811
    for n in range(35, 0, -7):
        chat.send(**chat.lifts("Back Squat", 80, n=n))
    lift = part(chat, **chat.lifts("Back Squat", 90))
    assert (lift["id"], lift["name"], lift["answer"]["words"], lift["answer"]["value"]) == ("lift:back-squat", "Back Squat", "90 kg", 90)
    assert words(lift["compared"]) == ["80 kg on 10 Dec"] and lift["note"].startswith("New best: estimated max 105 kg. It was 93.3 kg on ")
    row, = lift["picture"]["rows"]
    assert lift["picture"]["kind"] == "sets" and row["blocks"] == [{"words": "5", "weight": 90.0, "under": "", "todo": False}] * 3


def test_several_lifts_are_a_row_each_with_the_last_time_of_an_earlier_day(chat):  # noqa: F811
    chat.send(**chat.lifts("Bench Press", 60, n=7))
    chat.send(**chat.lifts("Bench Press", 75, sets=1))  # the same day is no last time
    card = part(chat, items=[chat.lifts("Bench Press", 80), chat.lifts("Pull-up", reps=9)])
    assert (card["id"], card["name"], card["answer"]) == ("workout", "2 lifts", {"words": "1 new best"})
    row, = card["compared"]  # the other has no last time
    assert (row["now"]["words"], row["was"]["words"], row["when"], row["best"]) == ("80 kg", "60 kg", "10 Dec", True)
    assert [row["figure"] for row in card["picture"]["rows"]] == ["80 kg", "9 reps"]


def test_a_workout_with_no_best_says_how_many_sets(chat):  # noqa: F811
    chat.send(items=[chat.lifts("Bench Press", 80, n=7), chat.lifts("Back Squat", 100, n=7)])
    assert part(chat, items=[chat.lifts("Bench Press", 70), chat.lifts("Back Squat", 90, sets=2)])["answer"] == {"words": "5 sets"}


def test_a_drop_set_is_1_block_with_its_steps_and_a_weight_under_each(chat):  # noqa: F811
    done = lambda kg, reps, **more: {"movement": "Bench Press", "weight_kg": kg, "reps": reps, **more}  # noqa: E731
    parts = [done(80, 8), done(80, 8), {**done(60, 6), "details": {"same_set": True}}]
    row, = part(chat, kind="lifts", parts=parts)["picture"]["rows"]
    first, second = row["blocks"]
    assert "steps" not in first and second["steps"] == [["8", 80], ["6", 60]] and second["under"] == "80 kg, 60 kg"


def test_more_than_12_sets_end_in_1_block_for_the_rest(chat):  # noqa: F811
    row, = part(chat, **chat.lifts("Bench Press", 60, sets=15))["picture"]["rows"]
    assert len(row["blocks"]) == 12 and row["blocks"][-1]["words"] == "+4"


def test_a_goal_on_a_lift_says_what_it_measures_and_to_where(chat):  # noqa: F811
    call(chat.client, chat.token, "set_goal", kind="lift", exercise="Bench Press", target_value=100, target_date=ago(-90))
    lift = part(chat, **chat.lifts("Bench Press", 80))
    assert words(lift["next"])[0] == "Estimated max: 6.7 kg to go to 100 kg by 17 Mar"
    two = part(chat, items=[chat.lifts("Bench Press", 82), chat.lifts("Back Squat", 90)])
    assert words(two["next"])[0].startswith("Bench Press, estimated max: ")


# ================================================================ a reading, and a run

def test_a_weigh_in_has_the_last_day_its_goal_and_its_line(chat):  # noqa: F811
    for n in (24, 18, 12, 6):
        chat.send(**weigh(80 + n / 10, n=n))
    call(chat.client, chat.token, "set_goal", kind="bodyweight", target_value=77, target_date=ago(-60))
    weight = part(chat, **weigh(79.9))
    assert (weight["id"], weight["answer"]["words"], words(weight["compared"])) == ("weight", "79.9 kg", ["80.6 kg on 11 Dec"])
    assert words(weight["next"])[0] == "2.9 kg to go by 15 Feb"
    line, = weight["picture"]["lines"]
    assert len(line["points"]) == 5 and line["points"][-1] == [ago(0), 79.9, "79.9 kg", "17 Dec"] and line["goal"] == {"number": 77.0, "words": "77 kg"}


def test_the_third_weigh_in_ever_has_words_and_no_line(chat):  # noqa: F811
    for n in (4, 2):
        chat.send(**weigh(80, n=n))
    weight = part(chat, **weigh(79.9))
    assert "picture" not in weight and words(weight["compared"]) == ["80 kg on 15 Dec"]


def test_a_break_in_the_record_is_said_in_words(chat):  # noqa: F811
    for n in (27, 26, 25, 24, 1):
        chat.send(**weigh(80, n=n))
    line, = part(chat, **weigh(79.9))["picture"]["lines"]
    assert line["breaks"] == [{"after": 3, "words": "No figure from 24 Nov to 15 Dec"}]


def test_a_run_has_the_last_one_and_its_pace(chat):  # noqa: F811
    for n in (24, 18, 12, 6):
        chat.send(**run(5, 30, n=n))
    ran = part(chat, **run(5, 28))
    assert (ran["id"], ran["answer"], words(ran["compared"])) == ("activity:outdoor-run", {"words": "5 km in 28:00"}, ["5 km in 30:00 on 11 Dec"])
    line, = ran["picture"]["lines"]
    assert line["points"][-1][2] == "5:36 per km" and line["points"][-1][1] > line["points"][0][1]  # up is faster


def test_a_waist_has_the_one_before_it(chat):  # noqa: F811
    waist = lambda cm, n: {"kind": "measurement", "date": ago(n), "details": {"kind": "waist", "value": cm}}  # noqa: E731
    assert part(chat, **waist(85, 40))["note"] == "Your first one logged"
    for n in (30, 20, 10):
        chat.send(**waist(84.5, n))
    held = part(chat, **waist(84, 0))
    assert (held["id"], held["answer"]["words"], words(held["compared"])) == ("waist", "84 cm", ["84.5 cm on 7 Dec"])
    assert held["picture"]["kind"] == "line"


def test_pounds_and_miles_are_the_person_s(chat):  # noqa: F811
    chat.settings(weight_unit="lb", distance_unit="mi")
    chat.send(**weigh(181, n=2, unit="lb"))
    weight = part(chat, **weigh(180, unit="lb"))
    assert (weight["answer"]["value"], weight["answer"]["unit"], words(weight["compared"])) == (180, "lb", ["181 lb on 15 Dec"])


# ================================================================ several things, a change, and a try

def test_the_first_thing_named_with_something_to_draw_is_the_part_and_the_rest_are_lines(chat):  # noqa: F811
    lifted, eaten = chat.lifts("Back Squat", 90), food(("Salmon", 312, {}))
    card = sent(chat, items=[weigh(80), lifted, eaten, run(5, 29)])
    assert card["parts"][0]["name"] == "Back Squat"  # 1 weigh-in has no line
    assert [line["name"] for line in card["lines"]] == ["Body weight", "Dinner", "Outdoor Run"]
    assert card["lines"][1]["figure"]["words"] == "312 kcal" and card["lines"][2]["words"].startswith("5 km in 29:00")
    chat.send(**food(("Rice", 200, {})))
    assert sent(chat, items=[{**eaten, "allow_repeat": True}, chat.lifts("Bench Press", 60)])["parts"][0]["name"] == "Dinner"


def test_a_line_of_food_has_the_whole_day_when_it_is_more(chat):  # noqa: F811
    chat.send(**food(("Rice", 200, {}), meal="lunch"))
    card = sent(chat, items=[chat.lifts("Back Squat", 90), food(("Salmon", 312, {}))])
    assert card["lines"][0]["day"]["words"] == "512 kcal"


def test_a_correction_by_itself_is_a_part_with_what_it_was(chat):  # noqa: F811
    chat.settings(calorie_target_kcal=2000)
    chat.send(**food(("Banana", 105, {})))
    fixed = part(chat, "edit_entry", kind="food", entry_id=chat.said["ids"][0], revision=1, details={"kcal": 120})
    assert (fixed["name"], fixed["answer"]["words"]) == ("Banana, corrected", "120 kcal")
    assert words(fixed["compared"]) == ["It was 105 kcal"] and words(fixed["next"]) == ["1,880 kcal left today"]


def test_2_corrections_are_a_line_each_with_what_they_were(chat):  # noqa: F811
    chat.send(**food(("Banana", 105, {})))
    entry = chat.said["ids"][0]
    chat.send(**weigh(80))
    card = sent(chat, "edit_entry", items=[{"kind": "food", "entry_id": entry, "revision": 1, "details": {"kcal": 100}},
                                           {"kind": "bodyweight", "entry_id": chat.said["id"], "revision": 1, "details": {"kg": 79}}])
    assert not card["parts"] and [(line["name"], line["was"]["words"], line["figure"]["words"]) for line in card["lines"]] == [
        ("Banana", "105 kcal", "100 kcal"), ("Body weight", "80 kg", "79 kg")]


def test_a_try_that_did_not_go_in_says_what_to_do(chat):  # noqa: F811
    late = part(chat, **{**chat.lifts("Back Squat", 100), "date": "2027-02-03"})
    assert (late["id"], late["name"], late["answer"]) == ("refused", "Not logged", {"words": "3 Feb 2027 is still to come"})
    assert words(late["next"]) == ["Send it again with a day up to today"]


def test_what_waits_for_a_yes_asks_for_it(chat):  # noqa: F811
    chat.send(**chat.lifts("Bench Press", 80, n=3))
    held = part(chat, **chat.lifts("Bench Press", 180, sets=1))
    assert held["name"] == "Not logged yet" and held["next"] == [{"kind": "ask", "words": "Is it right?"}]


def test_what_was_there_already_and_a_day_and_a_climb_are_a_part_by_themselves(chat):  # noqa: F811
    banana = food(("Banana", 105, {}))
    chat.send(**banana)
    assert part(chat, **banana)["name"] == "Already logged: Dinner"
    rest = part(chat, kind="day", details={"about": "training", "state": "rest day"}, date=ago(3))
    assert (rest["name"], rest["answer"]) == ("Rest day", {"words": "14 Dec"})
    climb = part(chat, kind="climb", details={"scale": "V", "grade": "V5", "attempts": 3, "completed": False})
    assert (climb["id"], climb["answer"], climb["note"]) == ("climbs", {"words": "V5"}, "3 attempts, not completed")


def test_a_long_note_of_the_person_s_is_cut_and_a_long_name_too(chat):  # noqa: F811
    note = part(chat, kind="context", details={"text": "My knee " + "hurts a lot " * 20, "about": "knee", "lasts": "until changed"})
    assert note["answer"]["words"].endswith("…")
    assert part(chat, **food(("Slow cooked lamb " * 6, 700, {})))["note"] == "Slow cooked lamb Slow cooked lamb Slow cooked lamb Slow cooked…"


def test_a_look_goes_with_the_card_and_a_delete_has_none(chat):  # noqa: F811
    pick(chat.uid, colour="#2ec27e")
    assert sent(chat, **food(("Rice", 200, {})))["look"]["names"]
    assert chat.send("delete_entry", kind="food", entry_id=chat.said["ids"][0], revision=1)["card"] == {"nothing": True}


def test_the_example_of_a_look_is_2_parts(chat):  # noqa: F811
    card = cards.example(chat.uid, "set_look", call(chat.client, chat.token, "set_look", lead="protein"), db.utcnow())["card"]
    assert [one["name"] for one in card["parts"]] == ["Example: Dinner", "Example: Bench Press"]
    assert not faults(json.loads(json.dumps(card)), TODAY)


def test_a_figure_that_is_not_whole_is_made_in_1_place():
    held = whole.figure(whole.Sum(55, 55, 1, 4), "g", lambda v: formatting.show(v, "grams"))
    assert held["note"] == "Estimated, 1 of 4 not known"
