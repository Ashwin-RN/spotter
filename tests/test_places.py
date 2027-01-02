"""A card by its places (app/services/places.py), against its contract, docs/contracts/card-says.md: the shape that every card has, the
rows a person follows, and what each kind of log puts where. Everything is logged through the MCP functions, no network."""
import copy
import json
from datetime import date, timedelta
from functools import partial
from pathlib import Path

import pytest

from app import db, formatting, whole, worked
from app.look import Look
from app.models import User
from app.services import bears_on, cards, day_facts, memory, page_reads, places, plan_cards, question_card, targets
from tests.card_shape import SPOILED, faults
from tests.test_by_name import never
from tests.test_card_drop_sets import done, send as log_sets
from tests.test_cards import ago, call, chat, food, run, texts, weigh  # noqa: F401 - fixtures
from tests.test_looks import pick
from tests.test_pieces_areas import diary  # noqa: F401 - fixture
from tests.test_rebirth_memory import DAY, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_to_eat import live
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
    assert f"Protein {protein['day']['words']}, estimated, {protein['left']['words'].removeprefix('about ')} left" in chat.said["summary"]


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
    assert chat.send("delete_entry", kind="food", entry_id=chat.said["ids"][0], revision=1) == {"nothing": True}


def test_the_example_of_a_look_is_2_parts(chat):  # noqa: F811
    card = cards.example(chat.uid, "set_look", call(chat.client, chat.token, "set_look", lead="protein"), db.utcnow())["card"]
    assert [one["name"] for one in card["parts"]] == ["Example: Dinner", "Example: Bench Press"]
    assert not faults(json.loads(json.dumps(card)), TODAY)


def test_a_figure_that_is_not_whole_is_made_in_1_place():
    held = whole.figure(whole.Sum(55, 55, 1, 4), "g", lambda v: formatting.show(v, "grams"))
    assert held["note"] == "Estimated, 1 of 4 not known"


# ================================================================ a question

def asked(chat, *show, **more):
    """The card of an answer, held to the shape."""
    chat.said = call(chat.client, chat.token, "get_figures", show=list(show), **more)
    card = question_card.of(chat.uid, chat.said)["card"]
    assert not faults(json.loads(json.dumps(card)), TODAY)
    return card


def only(chat, *show, **more):
    [one] = asked(chat, *show, **more)["parts"]
    return one


def goal(chat, **what):
    return call(chat.client, chat.token, "set_goal", target_date=ago(-60), **what)


def test_a_thing_has_its_latest_figure_how_far_it_moved_its_line_and_its_goal(chat):  # noqa: F811
    for n in (24, 18, 12, 6, 0):
        chat.send(**weigh(80 + n / 10, n=n))
    goal(chat, kind="bodyweight", target_value=77)
    weight = only(chat, "weight")
    assert (weight["id"], weight["answer"]["value"], weight["answer"]["words"]) == ("weight", 80, "80 kg")
    assert weight["compared"] == [{"kind": "since", "words": "Down 2.4 kg since 23 Nov"}]
    assert words(weight["next"])[0] == "3 kg to go by 15 Feb"
    line, = weight["picture"]["lines"]
    assert line["goal"] == {"number": 77, "words": "77 kg"} and line["low"] <= 77 and len(line["points"]) == 5


def test_a_lift_says_what_its_figure_is_and_keeps_its_last_sessions(chat):  # noqa: F811
    for n in (28, 21, 14, 7, 0):
        chat.send(**chat.lifts("Bench Press", 90 - n / 7, n=n))
    lift = only(chat, "bench press")
    assert (lift["id"], lift["answer"]["words"], lift["note"]) == ("lift:bench-press", "105 kg", "Estimated max, a new best")
    assert [one["words"] for one in lift["compared"] if one["kind"] == "session"] == [
        "17 Dec: 3 × 5 at 90 kg", "10 Dec: 3 × 5 at 89 kg", "3 Dec: 3 × 5 at 88 kg"]


def test_a_lift_s_last_sessions_have_their_blocks_and_a_drop_set_is_1_of_them(chat):  # noqa: F811
    for n in (21, 14, 7):
        chat.send(**chat.lifts("Bench Press", 80, n=n))
    chat.send(**log_sets(done(72.5, 5), done(72.5, 4), done(60, 8, True)))
    held = [one for one in only(chat, "bench press")["compared"] if one["kind"] == "session"]
    assert [(one["when"], one["figure"], len(one["blocks"])) for one in held] == [("17 Dec", "72.5 kg", 2), ("10 Dec", "80 kg", 3), ("3 Dec", "80 kg", 3)]
    assert held[0]["blocks"][1]["steps"] == [["4", 72.5], ["8", 60]] and held[1]["words"] == "10 Dec: 3 × 5 at 80 kg"
    chat.send(**chat.lifts("Back Squat", 100))
    assert not any(row["kind"] == "session" for one in asked(chat, "bench press", "squat")["parts"] for row in one["compared"])


def test_what_is_left_of_a_goal_is_the_same_on_both_cards_and_in_the_chat(chat):  # noqa: F811
    for n in (24, 18, 12, 6):
        chat.send(**weigh(80.05 + n / 10, n=n))
    goal(chat, kind="bodyweight", target_value=77)
    assert words(part(chat, **weigh(80.05))["next"])[0] == "3.1 kg to go by 15 Feb"
    assert words(only(chat, "weight")["next"])[0] == "3.1 kg to go by 15 Feb"
    assert "3.1 kg left, from 80.05 kg now." in chat.said["results"][0]["says"]


def test_1_more_of_a_thing_is_said_as_1(chat):  # noqa: F811
    for n in (38, 33, 26, 19, 12, 10, 4, 3):
        chat.send(**chat.lifts("Bench Press", 80, n=n))
    assert words(only(chat, "workouts", over="4w")["compared"]) == ["Up 1 workout since 20 Nov"]
    assert chat.said["summary"].startswith("Workouts: up 1 workout since 20 Nov. ")


def test_several_things_are_a_part_each_with_their_own_goal_and_1_title(chat):  # noqa: F811
    for n in (24, 18, 12, 6, 0):
        chat.send(items=[weigh(80 + n / 10, n=n), chat.lifts("Bench Press", 80, n=n)])
    goal(chat, kind="lift", exercise="Bench Press", target_value=110)
    card = asked(chat, "weight", "bench press")
    assert [one["id"] for one in card["parts"]] == ["weight", "lift:bench-press"] and card["title"]
    assert card["parts"][0]["next"] == [] and words(card["parts"][1]["next"])[0].startswith("16.7 kg to go")


def test_what_a_day_holds_says_how_much_of_it_is_a_guess_and_the_days_before_it(chat):  # noqa: F811
    for n in range(6, 0, -1):
        chat.send(**food(("Rice", 500, {"protein_g": 100}), ("Oil", 90, {}), n=n))
    protein = only(chat, "protein")
    assert protein["answer"]["words"] == "100 g" and protein["answer"]["note"] == "Estimated, 1 of 2 not known"
    assert words(protein["compared"]) == ["100 g a day on average, the 5 logged days before"]
    assert protein["picture"]["lines"][0]["adds"] and protein["picture"]["lines"][0]["low"] == 0


def test_a_mark_of_several_days_says_which(chat):  # noqa: F811
    for n in (40, 33, 26, 19, 12, 5):
        chat.send(**run(5, 30, n=n))
    ran = only(chat, "outdoor run", over="12w")
    assert (ran["answer"]["words"], ran["note"]) == ("30 min", "11 to 17 Dec")


def test_under_5_points_a_thing_has_words_and_its_day(chat):  # noqa: F811
    for n in (9, 6, 3):
        chat.send(**weigh(80 + n / 10, n=n))
    weight = only(chat, "weight")
    assert "picture" not in weight and weight["note"] == "14 Dec" and words(weight["compared"]) == ["Down 0.6 kg since 8 Dec"]


# ================================================================ the periods

def test_a_period_has_a_button_when_it_has_a_line_and_days_that_no_shorter_one_has(chat):  # noqa: F811
    for n in (60, 50, 40, 25, 20, 15, 10, 5, 0):
        chat.send(**weigh(80 + n / 10, n=n))
    held = only(chat, "weight", over="12w")["picture"]["periods"]
    assert held == {"list": [["4w", "4 weeks"], ["12w", "12 weeks"]], "chosen": "12w"}  # 1 week has 2, and a year no more than 12 weeks
    assert only(chat, "weight", over="4w")["picture"]["periods"]["chosen"] == "4w"
    assert only(chat, "weight", over="1y")["picture"]["periods"]["chosen"] == "12w"  # the same days
    assert only(chat, "weight", over="6w")["picture"]["periods"]["chosen"] is None


@pytest.mark.parametrize("thing, over", [("weight", "12w"), ("weight", "1y"), ("food", "12w"), ("food", "1y"), ("outdoor run", "12w"), ("outdoor run", "1y")])
def test_every_button_of_a_card_gives_a_line_when_it_is_asked_for(chat, thing, over):  # noqa: F811
    """A mark can be a day under 1 button and a week under another, so a card alone cannot tell."""
    made = {"weight": lambda n: weigh(80 + n / 100, n=n), "food": lambda n: food(("Rice", 2000 + n, {}), n=n), "outdoor run": lambda n: run(5, 30 + n % 3, n=n)}
    for last in (240, 160, 80, 0):  # 20 days a message
        chat.send(items=[made[thing](n) for n in range(last + 76, last - 1, -4)])
        ok(chat.said)
    buttons = only(chat, thing, over=over)["picture"]["periods"]["list"]
    assert len(buttons) > 1
    for period, _ in buttons:
        [line] = only(chat, thing, over=period)["picture"]["lines"]
        assert sum(point[1] is not None for point in line["points"]) >= places.POINTS, period


def test_with_1_period_to_choose_there_are_no_buttons(chat):  # noqa: F811
    for n in (24, 18, 12, 6, 0):
        chat.send(**weigh(80, n=n))
    assert "periods" not in only(chat, "weight")["picture"]


def test_an_answer_with_no_time_named_goes_back_until_it_has_a_line(chat):  # noqa: F811
    waist = lambda n: {"kind": "measurement", "date": ago(n), "details": {"kind": "waist", "value": 90 - n / 100}}  # noqa: E731
    for n in (300, 250, 200, 15, 5):
        chat.send(**waist(n))
    assert only(chat, "waist")["picture"]["kind"] == "line"
    assert chat.said["from"] == ago(363) and "over=1y" in chat.said["links"]["view"]  # the words and the card are of the same days
    assert "picture" not in only(chat, "waist", over="12w") and chat.said["from"] == ago(83)  # a time that was said stays
    chat.send(**weigh(80))
    assert call(chat.client, chat.token, "get_figures", show=["weight"])["from"] == ago(83)  # no time has enough


# ================================================================ how they are doing, and why it stopped

def test_how_i_am_doing_is_1_part_with_a_row_each_and_the_nearest_goal(chat):  # noqa: F811
    for n in range(28, -1, -4):
        chat.send(items=[weigh(80 + n / 20, n=n), run(5, 30, n=n), chat.lifts("Bench Press", 90 - n / 2, n=n)])
    goal(chat, kind="bodyweight", target_value=77)
    goal(chat, kind="lift", exercise="Bench Press", target_value=120)
    doing = only(chat, "how am i doing")
    assert (doing["name"], doing["answer"]) == ("How you are doing", {"words": "2 of 2 on track"}) and "picture" not in doing
    first = doing["compared"][0]
    assert (first["id"], first["now"]["words"], first["was"]["words"], first["stands"]) == ("weight", "80 kg", "81.2 kg", "on track")
    assert "Cardio a week" in [row["name"] for row in doing["compared"]]
    assert doing["next"] == [{"kind": "nearest", "words": "Nearest: Weight, 3 kg to go"}]
    assert [row["id"] for row in only(chat, "goals")["compared"]] == ["weight", "lift:bench-press"]


def test_goals_of_a_time_and_of_reps_have_their_rows_too(chat):  # noqa: F811
    for n in range(28, -1, -4):
        chat.send(items=[run(5, 30, n=n), chat.lifts("Pull-Up", None, n=n)])
    goal(chat, kind="cardio_best", exercise="run", distance_km=5, target_value=25)
    goal(chat, kind="reps", exercise="Pull-Up", target_value=12)
    now = {row["name"]: row["now"] for row in only(chat, "goals")["compared"]}
    assert [(one["value"], one["unit"], one["words"]) for one in now.values()] == [(30, "min", "30:00"), (5, "reps", "5 reps")], now


def test_no_row_says_that_somebody_is_behind(chat):  # noqa: F811
    for n in range(28, -1, -4):
        chat.send(items=[weigh(80 - n / 10, n=n), chat.lifts("Bench Press", 80, n=n)])  # away from the goal
    goal(chat, kind="bodyweight", target_value=77)
    goal(chat, kind="lift", exercise="Bench Press", target_value=120)
    assert all(row.get("stands", "on track") in ("on track", "reached") for row in only(chat, "goals")["compared"])
    assert "behind" not in " ".join(texts(asked(chat, "how am i doing")))


def test_a_lift_that_stopped_says_since_when_and_what_else_changed(chat):  # noqa: F811
    for n in range(150, 40, -5):
        chat.send(items=[chat.lifts("Back Squat", 150 - n / 2, n=n), food(("Rice", 2400, {}), n=n), food(("Rice", 2400, {}), n=n - 1)])
    for n in range(40, 0, -4):
        chat.send(items=[chat.lifts("Back Squat", 130, n=n), food(("Rice", 1700, {}), n=n), food(("Rice", 1700, {}), n=n - 1)])
    still = only(chat, "squat stuck")
    assert still["id"] == "lift:back-squat" and still["answer"]["words"].startswith("Level at 151.7 kg since ")
    assert any(text.startswith("Food: 2,400 kcal") for text in words(still["compared"])) and {one["kind"] for one in still["compared"]} == {"changed"}
    assert [one["kind"] for one in still["next"]] == ["sure", "ask"] and words(still["next"])[0] == "The record does not say why"
    assert still["picture"]["lines"][0]["points"][0][0] < ago(41)  # the turn is seen


def test_what_somebody_never_wants_said_is_in_no_place(chat):  # noqa: F811
    for n in (24, 18, 12, 6, 0):
        chat.send(items=[weigh(80, n=n), food(("Rice", 900, {}), n=n), chat.lifts("Bench Press", 80, n=n)])
    never(chat, "weight")
    said = " ".join(texts(asked(chat, "how am i doing")["parts"]))
    assert "eight" not in said and "Bench Press" in said


def test_the_body_and_a_list_are_as_they_were(chat):  # noqa: F811
    chat.send(**chat.lifts("Bench Press", 80))
    body = only(chat, "muscles")
    assert body["picture"]["kind"] == "body" and body["picture"]["muscles"]["chest"][1] == 3 and "chest" in body["answer"]["words"]


# ================================================================ how much to eat

def eating(uid, question="How much should I eat?", show=None, over=None, then=None, on=None):
    """The card of a question, as get_figures answers it, held to the shape."""
    beside = bears_on.asked(uid, question, None, show, then)
    ask, missed = page_reads.asked(uid, show or list(beside.show), over, on)
    card = question_card.of(uid, page_reads.answer(uid, ask, missed, partial(bears_on.begin, beside)), question, show, then)["card"]
    assert not faults(json.loads(json.dumps(card)), TODAY)
    return card


def test_how_much_to_eat_is_1_figure_what_it_rests_on_and_every_way(diary):  # noqa: F811
    [part] = eating(live(diary, by=70, run=40))["parts"]
    assert (part["id"], part["answer"]["value"], part["answer"]["words"]) == ("calories", 2150, "2,150 kcal")
    assert words(part["compared"]) == ["You eat 2,500", "You burn 2,500", "1 workout and 40 minutes of cardio a week are in it"]
    assert [(one["way"], one["kcal"], one["minutes"], one["day"], one.get("late")) for one in part["next"]] == [
        ("food", 2150, 0, "2027-02-21", None), ("movement", 2500, 110, "2027-04-22", "2027-08-27"),
        ("both", 2300, 100, "2027-02-18", "2027-03-08")]
    assert "picture" not in part and "note" not in part


@pytest.mark.parametrize("person_, answer, kind, says, note", [
    (dict(goal=None), "2,500 kcal", "goal", "This holds your weight. Set a goal to change it", None),
    (dict(goal=85.0), "2,500 kcal", "goal", "This holds your weight. To gain, pick a later date", None),
    (dict(kg=78.6, food=2200, change=-0.87, by=56), "2,200 kcal", "keep", "Stay at this. Look again in 3 weeks", None),
    (dict(kg=55.0, food=1100, goal=52.0, by=70), "1,200 kcal", "ask", "Is all of your food logged?", worked.DOCTOR),
    (dict(kg=55.0, food=1100, goal=None), "1,200 kcal", "ask", "By your log, you need less than this. Is all of your food logged?", worked.DOCTOR),
    (dict(kg=55.0, food=1200, goal=52.0, by=70, change=0.3, walk=300), "1,200 kcal", "ask", "Ask a doctor what is safe for you", worked.DOCTOR),
    (dict(kg=55.0, food=1200, goal=52.0, by=70, change=-0.55, walk=300), "1,200 kcal", "way", "As you eat now: around 12 Apr 2027", worked.DOCTOR),
    (dict(by=70, days=range(4, 28)), "2,170 kcal", "log", "To work it out, Spotter needs 2 more days of food in the last 7", "What your goal needs."),
    (dict(by=70, days=range(1, 6)), "Not known yet", "log", "Needs food logged on 9 more of the last 21 days", None),
])
def test_each_case_of_calories_ends_on_what_to_do(diary, person_, answer, kind, says, note):  # noqa: F811
    [part] = eating(live(diary, **person_))["parts"]
    assert (part["answer"]["words"], part["next"][0]["kind"], part["next"][0]["words"]) == (answer, kind, says)
    assert part.get("note") == (note and note.removesuffix("."))


def test_no_card_gives_a_figure_to_eat_under_1200(diary):  # noqa: F811
    [part] = eating(live(diary, kg=55.0, food=1400, goal=52.0, by=70, days=range(4, 28)))["parts"]
    assert part["answer"]["words"] == "1,200 kcal" and part["note"].startswith("Your goal needs less than this. Under 1,500")


def test_how_far_back_to_look_leaves_the_calorie_card_and_certain_days_are_the_question(diary):  # noqa: F811
    uid = live(diary, by=70, run=40)
    for sent in (dict(show=["how much to eat"], over="4w"), dict(show=["how much to eat"]), dict(show=["how much to eat"], over="12w")):
        assert [part["id"] for part in eating(uid, "What should my daily calories be?", **sent)["parts"]] == ["calories"], sent
    for sent in (dict(over="last week"), dict(on=(DAY - timedelta(days=1),) * 2), dict(show=["food", "weight"], then="November")):
        assert "calories" not in [part["id"] for part in eating(uid, "How many calories did I eat?", **sent)["parts"]], sent


def test_what_is_not_to_be_brought_up_is_no_way_and_no_calorie_card(diary):  # noqa: F811
    uid = live(diary, by=70, run=40)
    ok(memory.save(uid, {"text": "Never bring up cardio", "kind": "limit", "about": ["body"], "lasts": "until changed", "unsaid": ["cardio"]}, "web"))
    [part] = eating(uid)["parts"]
    assert [one["way"] for one in part["next"]] == ["food"] and "cardio" not in " ".join(texts(part))


@pytest.mark.parametrize("said", ["I have no energy today.", "Feeling good about the cut so far.", "How is my weight?"])
def test_how_much_to_eat_is_no_answer_to_what_is_not_about_food(diary, said):  # noqa: F811
    uid = live(diary, by=70)
    assert "calories" not in [part["id"] for part in eating(uid, said, show=["weight", "food"])["parts"]]
    assert [part["id"] for part in eating(uid, "What should my daily calories be?", show=["how much to eat"])["parts"]] == ["calories"]
    assert [part["id"] for part in eating(uid, None, show=["how much to eat"])["parts"]] == ["calories"]


# ================================================================ the marks of what adds up

def bars(chat, show, **more):
    """The one line of a card of what adds up: its marks as (day of the month, figure), its words for the empty ones, its breaks, and each."""
    [one] = asked(chat, show, **more)["parts"][0]["picture"]["lines"]
    assert one["adds"] is True
    return [(int(p[0][8:]), p[1]) for p in one["points"]], one.get("gaps", []), [b["words"] for b in one["breaks"]], one["each"]


def drank(n, ml=2000):
    return {"kind": "measurement", "measurement_kind": "water", "value": ml, "date": ago(n)}


@pytest.mark.parametrize("show, entry", [("food", lambda n: food(("Rice", 2000, {}), n=n)), ("water", drank)])
def test_a_day_with_nothing_logged_has_its_empty_mark_and_is_counted(chat, show, entry):  # noqa: F811
    for n in (10, 9, 7, 6, 3, 2, 1):
        chat.send(items=[entry(n)])
    assert bars(chat, show, over="4w") == ([(7, 2000), (8, 2000), (9, None), (10, 2000), (11, 2000), (12, None), (13, None), (14, 2000), (15, 2000), (16, 2000)],
                                           ["3 days have nothing logged"], [], "day")


def test_today_has_its_mark_only_once_something_is_logged(chat):  # noqa: F811
    for n in (6, 5, 4, 3, 1):
        chat.send(items=[drank(n)])
    assert bars(chat, "water", over="4w")[0][-1] == (16, 2000) and bars(chat, "water", over="4w")[1] == ["1 day has nothing logged"]
    chat.send(items=[drank(0, 400)])
    assert bars(chat, "water", over="4w")[0][-1] == (17, 400) and bars(chat, "water", over="4w")[1] == ["1 day has nothing logged"]


def test_a_day_logged_in_part_is_not_said_to_have_nothing(chat):  # noqa: F811
    for n in (8, 7, 6, 5, 3, 1):
        chat.send(items=[food(("Rice", 2000, {}), n=n)])
    ok(day_facts.log_day(chat.uid, {"date": ago(5), "about": "food", "state": "part"}, "claude"))
    assert bars(chat, "food", over="4w")[1] == ["2 days have nothing logged", "1 day may not be complete"]


def test_a_break_is_said_once_and_not_counted(chat):  # noqa: F811
    for n in (60, 59, 58, 57, 55, 3, 2, 1):
        chat.send(items=[drank(n)])
    marks, gaps, breaks, _ = bars(chat, "water", over="12w")
    assert len(marks) == 60 and gaps == ["1 day has nothing logged"] and len(breaks) == 1


def test_by_the_week_a_week_nobody_can_speak_for_is_a_gap_and_the_first_mark_has_a_figure(chat):  # noqa: F811
    for n in (55, 48, 34, 20, 13, 6):
        chat.send(items=[run(5, 30, n=n)])
    marks, gaps, _, each = bars(chat, "run", over="12w")
    assert each == "week" and marks[0][1] == 30 and marks[-1][1] == 30
    assert gaps == [f"{(n := sum(number is None for _, number in marks))} week{'s have' if n > 1 else ' has'} nothing logged"]


def test_what_is_done_on_some_days_has_no_gap_for_a_day_without_it(chat):  # noqa: F811
    for n in (9, 7, 5, 3, 1):
        chat.send(items=[run(5, 30, n=n)])
    part = asked(chat, "run", over="1w")["parts"][0]
    assert "gaps" not in json.dumps(part)


def test_a_weight_s_line_says_what_1_mark_is_of(chat):  # noqa: F811
    for n in range(1, 200, 6):
        chat.send(items=[weigh(80, n=n)])
    assert [asked(chat, "weight", over=over)["parts"][0]["picture"]["lines"][0]["each"] for over in ("4w", "1y")] == ["day", "week"]


# ================================================================ nothing to draw

@pytest.mark.parametrize("show", ["squat", "weight", "goals", "no such thing"])
def test_an_answer_with_nothing_to_draw_says_so(chat, show):  # noqa: F811
    said = call(chat.client, chat.token, "get_figures", show=[show])
    assert question_card.of(chat.uid, said, show=[show]) == cards.NOTHING


def test_a_question_that_is_only_talk_says_so(chat):  # noqa: F811
    chat.send(**weigh(80))
    said = call(chat.client, chat.token, "get_figures", question="Hello there")
    assert question_card.of(chat.uid, said, question="Hello there") == cards.NOTHING


# ================================================================ a goal set, a routine saved

def planned(chat, function="set_goal", **what):
    """The part of the card beside a goal or a routine, held to the shape. None where there is nothing to show."""
    chat.said = call(chat.client, chat.token, function, **what)
    card = plan_cards.of(chat.uid, function, chat.said, None)
    if "card" not in card:
        return None
    assert not faults(json.loads(json.dumps(card["card"])), TODAY)
    [one] = card["card"]["parts"]
    return one


def test_a_goal_set_has_its_day_where_they_are_a_path_and_the_pace(chat):  # noqa: F811
    chat.send(**weigh(80))
    set_ = planned(chat, kind="bodyweight", target_value=77, target_date=ago(-60))
    assert set_ == {"id": "weight", "name": "Goal", "answer": {"words": "Body weight 77 kg by 15 Feb"}, "compared": [{"kind": "now", "words": "80 kg now"}],
                    "next": [{"kind": "pace", "words": "0.35 kg a week"}], "picture": {"kind": "path", "start": 80, "now": 80, "goal": 77}}


@pytest.mark.parametrize("what, answer, now, next_, path", [
    (dict(kind="lift", exercise="Bench Press", target_value=120), "Bench Press 120 kg", "93.3 kg now", "26.7 kg to go", True),
    (dict(kind="cardio_best", exercise="run", distance_km=5, target_value=25, target_date=ago(-60)), "Outdoor Run 5 km in 25:00 by 15 Feb", "30:00 now", "35 seconds a week", True),
    (dict(kind="lift", exercise="Bench Press", target_value=60), "Bench Press 60 kg", "93.3 kg now", "Goal reached: Bench Press 60 kg", True),
    (dict(kind="measurement", measurement_kind="waist", target_value=80), "Waist 80 cm", None, "Nothing logged yet. The first entry is where it starts", False),
    (dict(kind="climb", scale="V", grade="V5"), "Climb V5", None, "Nothing logged yet. The first entry is where it starts", False),
    (dict(kind="bodyweight", aim="between", low=78, high=82), "Body weight must stay between 78 kg and 82 kg", "80 kg now", None, False),
    (dict(amount_of="protein", target_value=130), "130 g of protein a day or more", None, None, False)])
def test_every_kind_of_goal_says_itself_and_what_is_next(chat, what, answer, now, next_, path):  # noqa: F811
    chat.send(items=[weigh(80), run(5, 30), chat.lifts("Bench Press", 80)])
    held = planned(chat, **what)
    assert (held["answer"]["words"], words(held["compared"]), words(held["next"])) == (answer, [now] if now else [], [next_] if next_ else [])
    assert ("picture" in held) is path


def test_a_goal_closed_refused_or_in_words_alone_has_nothing(chat):  # noqa: F811
    planned(chat, kind="lift", exercise="Bench Press", target_value=100)
    assert planned(chat, goal_id=chat.said["id"], revision=chat.said["revision"], status="dropped") is None
    assert planned(chat, text="Feel strong") is None and planned(chat, kind="lift") is None and "error" in chat.said
    planned(chat, amount_of="protein", target_value=130)
    assert words(planned(chat, amount_of="protein", target_value=140)["compared"]) == ["130 g before"]
    assert planned(chat, amount_of="protein", status="dropped") is None


PUSH = [{"exercise": "Overhead Press", "sets": 3, "reps": 8, "weight_kg": 52.5}, {"exercise": "Dip", "sets": 3, "reps": 10},
        {"exercise": "Plank", "sets": 2, "time_s": 60}, {"exercise": "Outdoor Run", "minutes": 20}]


def test_a_routine_has_its_sets_still_to_do_and_the_last_time_beside(chat):  # noqa: F811
    chat.send(items=[chat.lifts("Overhead Press", 50, n=3), run(5, 30, n=3)])
    saved = planned(chat, "save_routine", name="Push day", lifts=PUSH)
    assert (saved["id"], saved["name"], saved["answer"], saved["next"]) == (f"routine:{chat.said['id']}", "Routine saved", {"words": "Push day"}, [])
    rows = saved["picture"]["rows"]
    assert [(row["name"], row["figure"], row["text"], len(row["blocks"])) for row in rows] == [
        ("Overhead Press", "52.5 kg", "3 × 8 at 52.5 kg", 3), ("Dip", "10 reps", "3 × 10", 3), ("Plank", "60 s", "2 × 60 s", 2), ("Outdoor Run", "20 min", "20 min", 1)]
    assert all(block["todo"] is True for row in rows for block in row["blocks"])
    assert [(row["id"], row["was"]["words"], row.get("sets"), row["when"]) for row in saved["compared"]] == [
        ("lift:overhead-press", "50 kg", "3 × 5 at 50 kg", "14 Dec"), ("activity:outdoor-run", "30 min", None, "14 Dec")]


def test_a_routine_of_many_lifts_shows_4_and_says_how_many_more(chat):  # noqa: F811
    names = ["Bench Press", "Dip", "Back Squat", "Pull-Up", "Overhead Press", "Deadlift", "Leg Press"]
    held = planned(chat, "save_routine", name="All of it", lifts=[{"exercise": name, "sets": 3, "reps": 5} for name in names])["picture"]
    assert len(held["rows"]) == 4 and held["more"]["count"] == 3


def test_a_person_who_wants_no_card_has_none_of_these(chat):  # noqa: F811
    pick(chat.uid, cards="never")
    assert planned(chat, kind="lift", exercise="Bench Press", target_value=100) is None


def test_a_goal_on_what_is_not_to_be_brought_up_has_no_card(chat):  # noqa: F811
    never(chat, "weight")
    assert planned(chat, kind="bodyweight", target_value=77) is None


def test_what_stands_under_and_more_has_its_figure_for_a_list_only_where_it_is_not_whole():
    of = lambda n, *held: {"id": str(n), "name": str(n), "day": whole.figure(whole.Sum(n, *held), "mg", lambda v: f"{v:g} mg")}
    rows = [of(1, 1, 0, 1), of(2, 0, 0, 1), of(3, 0, 0, 1), of(4, 0, 0, 1), of(5, 0, 0, 1), of(6, 6, 0, 1), of(7, 3, 1, 2)]
    drawn = places.bars(rows)
    assert drawn["rows"] == rows[:4] and drawn["more"]["rows"][0] == rows[4]
    assert [row["listed"] for row in drawn["more"]["rows"][1:]] == [{"words": "about 6 mg"}, {"words": "7 mg", "note": "3 mg of it estimated, 1 of 2 not known"}]


@pytest.mark.parametrize("answer", ["maintenance calories", "calories to lose 0.5 kg a week", "how much to eat"])
def test_an_answer_named_before_its_thing_leaves_the_thing_its_own_name(diary, answer):  # noqa: F811
    diary.eat(DAY, 900)  # today so far: a day that is left out gives "maintenance calories" a line of its own to draw
    uid = live(diary, by=70, run=40)
    [food] = [part for part in eating(uid, None, show=[answer, "food"], over="4w")["parts"] if part["id"] == "food"]
    assert (food["name"], food["answer"]["words"]) == ("Food", "900 kcal")


def test_how_the_calories_went_is_the_graph_whatever_the_period(diary):  # noqa: F811
    uid = live(diary, by=70, run=40)
    for over in ("4w", "1w", "this month", None):
        [part] = eating(uid, "How have my calories been this month?", show=["calories"], over=over)["parts"]
        assert (part["id"], part["picture"]["kind"]) == ("food", "line"), over
