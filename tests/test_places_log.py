"""The card after a log by its places (docs/contracts/card-says.md): what each kind of log says there, that a figure is the answer's own,
what counts as just logged, the records that are odd, and what a person's own look and their limits do to it. Synthetic data through the
MCP endpoint, with no network. The clock is frozen and moved a minute a call."""
import json
import re
from datetime import timedelta

import pytest

from app import db, look
from app.models import User
from app.services import cards, looks, memory, places
from tests.test_cards import ago, call, chat, food, rest, run, tape, texts, weigh  # noqa: F401 - chat is a fixture
from tests.test_looks import GOALS, MEAL, pick, rows, show
from tests.test_places import only, part, sent, words
from tests.test_rebirth_memory import choose, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def limit(chat, *unsaid):
    ok(memory.save(chat.uid, {"text": f"Never bring up {' or '.join(unsaid)}", "kind": "limit", "about": ["food"], "lasts": "until changed",
                              "unsaid": [*unsaid]}, "web"))


def followed(one):
    return [row["id"] for row in one["picture"]["rows"]]


def edit(chat, entry, revision, kind="food", **details):
    return part(chat, "edit_entry", kind=kind, entry_id=entry, revision=revision, details=details)


def said_lines(card):
    return [(line["mark"], line["name"], line.get("words", "")) for line in card["lines"]]


# ================================================================ food

def test_each_meal_of_the_day_has_its_own_foods_and_figure_and_the_answer_says_the_same_day(chat):
    chat.settings(calorie_target_kcal=2000, protein_target_g=120)
    chat.send(**food(("Oats", 385, {"protein_g": 13.3}), ("Milk", 105, {"protein_g": 7.1}), meal="breakfast"))
    chat.send(**food(("Soup", 233, {"protein_g": 9.7}), meal="lunch"))
    kcal, protein = part(chat, **food(("Salmon", 312, {"protein_g": 30.4}), ("Potatoes", 280, {"protein_g": 6.6})))["picture"]["rows"]
    meals = lambda row: [(one["name"], one["figure"]["words"], [name for name, _, _ in one["rows"]]) for one in row["entries"]]  # noqa: E731
    assert meals(kcal) == [("Breakfast", "490 kcal", ["Oats", "Milk"]), ("Lunch", "233 kcal", ["Soup"]), ("This dinner", "592 kcal", ["Salmon", "Potatoes"])]
    assert [figure for _, figure, _ in meals(protein)] == ["20.4 g", "9.7 g", "37 g"]
    assert (kcal["day"]["words"], kcal["left"]["words"], protein["day"]["words"], protein["left"]["words"]) == ("1,315 kcal", "685 kcal", "67.1 g", "about 52.9 g")
    assert "Day total 1,315 kcal. 685 kcal left of the 2,000 kcal target. Protein 67.1 g, estimated, 52.9 g left of the 120 g target" in chat.said["summary"]


def test_only_past_a_limit_is_over_and_the_answer_says_how_far(chat):
    chat.settings(calorie_target_kcal=1500, protein_target_g=100, carbs_target_g=150, fat_target_g=60)
    feast = part(chat, **food(("Feast", 1800, {"protein_g": 130, "carbs_g": 170, "fat_g": 70})))
    assert {row["id"]: (row["side"], row["stands"]) for row in feast["picture"]["rows"]} == {
        "calories": ("under", "over"), "protein": ("reach", "reached"), "carbs": ("reach", "reached"), "fat": ("reach", "reached")}
    assert words(feast["next"]) == ["300 kcal over today"] and "300 kcal over the 1,500 kcal target" in chat.said["summary"]


def test_a_day_with_no_target_says_what_was_eaten_and_nothing_of_what_is_left(chat):
    rice = part(chat, **food(("Rice", 400, {})))
    row, = rice["picture"]["rows"]
    assert (rice["answer"]["words"], row["day"]["words"], rice["next"]) == ("400 kcal", "400 kcal", [])
    assert not {"target", "side", "stands", "left"} & set(row)


def test_grams_that_the_assistant_guessed_are_on_the_card_only_with_a_target(chat):
    guess = {"protein_g": 20, "carbs_g": 60, "fat_g": 9}
    assert followed(part(chat, **food(("Dal and rice", 520, guess), n=3))) == ["calories"]
    assert followed(part(chat, **food(("Shake", 180, {"protein_g": 24, "macros_estimated": False}), n=2))) == ["calories", "protein"]
    chat.settings(fat_target_g=70)
    assert set(followed(part(chat, **food(("Dal and rice", 520, guess))))) == {"calories", "fat"}


def test_a_meal_nobody_knows_the_protein_of_is_not_known_and_never_0(chat):
    chat.settings(protein_target_g=100)
    chat.send(**food(("Pie", 600, {}), meal="lunch"))
    eaten = part(chat, **food(("Eggs", 200, {"protein_g": 18}), ("Bread", 150, {})))
    protein = next(row for row in eaten["picture"]["rows"] if row["id"] == "protein")
    assert (protein["before"]["value"], protein["before"]["words"]) == (None, "not known")
    assert [(one["figure"]["words"], [figure for _, _, figure in one["rows"]]) for one in protein["entries"]] == [
        ("not known", ["not logged"]), ("18 g", ["18 g", "not logged"])]
    assert words(eaten["next"]) == ["About 82 g protein left today", "Protein is not known for 2 foods: Pie, Bread"]


# ================================================================ lifts

def test_a_new_best_is_the_answer_s_own_with_what_it_was_and_its_day(chat):
    for n, kg in ((28, 80), (21, 82.5), (14, 85), (7, 87.5)):
        chat.send(**chat.lifts("Back Squat", kg, n=n))
    lift = part(chat, **chat.lifts("Back Squat", 90))
    assert (lift["answer"]["words"], lift["picture"]["rows"][0]["text"]) == ("90 kg", "3 × 5 at 90 kg")
    assert lift["note"] == "New best: estimated max 105 kg. It was 102.1 kg on 10 Dec"
    assert "Back Squat estimated max 105 kg, up from 102.1 kg" in chat.said["summary"]


def test_sets_added_later_the_same_day_are_shown_alone_and_a_best_is_told_once(chat):
    chat.send(**chat.lifts("Bench Press", 60, n=7))
    assert part(chat, **chat.lifts("Bench Press", 70))["note"].startswith("New best: ")
    again = part(chat, **chat.lifts("Bench Press", 70, reps=3, sets=2))
    row, = again["picture"]["rows"]
    assert (again["answer"]["words"], row["text"], [block["words"] for block in row["blocks"]]) == ("70 kg", "2 × 3 at 70 kg", ["3", "3"])
    assert "note" not in again
    assert part(chat, **chat.lifts("Bench Press", 80, sets=1))["note"].startswith("New best: estimated max 93.3 kg")


def test_a_lift_of_a_past_day_that_was_beaten_since_is_no_best(chat):
    chat.send(**chat.lifts("Deadlift", 100, n=20))
    chat.send(**chat.lifts("Deadlift", 140))
    late = part(chat, **chat.lifts("Deadlift", 120, n=10))
    assert chat.said["new_bests"]  # it was one on that day
    assert late["name"] == "Deadlift, 7 Dec" and "best" not in json.dumps(late).lower()


def test_the_first_time_of_a_lift_says_so_and_has_its_sets(chat):
    lift = part(chat, **chat.lifts("Back Squat", 60))
    assert (lift["note"], lift["compared"]) == ("Your first one logged", [])
    row, = lift["picture"]["rows"]
    assert row["text"] == "3 × 5 at 60 kg" and [(block["words"], block["under"]) for block in row["blocks"]] == [("5", "")] * 3


def test_sets_that_differ_have_their_own_weight_under_each_and_the_figure_says_up_to(chat):
    parts = [{"movement": "Back Squat", "weight_kg": kg, "reps": reps} for kg, reps in ((60, 10), (80, 8), (100, 5))]
    lift = part(chat, kind="lifts", parts=parts)
    row, = lift["picture"]["rows"]
    assert (lift["answer"]["words"], lift["answer"]["value"], row["figure"], row["text"]) == ("up to 100 kg", 100, "up to 100 kg", "60 kg × 10, 80 × 8, 100 × 5")
    assert [(block["words"], block["weight"], block["under"]) for block in row["blocks"]] == [("10", 60, "60 kg"), ("8", 80, "80 kg"), ("5", 100, "100 kg")]


def test_lifts_of_weight_of_time_and_of_reps_each_say_their_own_figure(chat):
    parts = [*chat.lifts("Bench Press", 80)["parts"], {"movement": "Plank", "time_s": 60}, {"movement": "Pull-Up", "reps": 12}]
    workout = part(chat, kind="lifts", parts=parts)
    assert workout["name"] == "3 lifts" and [(row["name"], row["figure"], len(row["blocks"])) for row in workout["picture"]["rows"]] == [
        ("Bench Press", "80 kg", 3), ("Plank", "60 s", 1), ("Pull-Up", "12 reps", 1)]


def test_the_line_of_a_lift_begins_at_its_first_day_and_breaks_where_nothing_was_logged(chat):
    """The graph of a lift comes when they ask about the lift, and not after a log."""
    for n in (70, 67, 64, 61, 30, 27, 24, 21):
        logged = part(chat, **chat.lifts("Back Squat", 80, n=n))
    assert logged["picture"]["kind"] == "sets"
    line, = only(chat, "back squat")["picture"]["lines"]
    assert line["points"][0][0] == ago(70) and line["breaks"] == [{"after": 3, "words": "No figure from 18 Oct to 16 Nov"}]


@pytest.mark.parametrize("target, drawn, says", [
    ({"kind": "lift", "target_value": 100}, {"number": 100, "words": "100 kg"}, "Estimated max: 3.8 kg to go to 100 kg by 8 Mar"),
    ({"kind": "reps", "target_value": 12, "at_weight": 80}, None, "Most reps: 7 reps to go to 12 reps by 8 Mar")])
def test_a_goal_is_drawn_only_on_a_line_of_its_own_measure_and_says_what_it_measures(chat, target, drawn, says):
    for n in (28, 21, 14, 7):
        chat.send(**chat.lifts("Back Squat", 80, n=n))
    ok(call(chat.client, chat.token, "set_goal", exercise="Back Squat", weight_unit="kg", target_date="2027-03-08", **target))
    assert words(part(chat, **chat.lifts("Back Squat", 82.5))["next"])[0] == says
    line, = only(chat, "back squat")["picture"]["lines"]
    assert line.get("goal") == drawn


# ================================================================ cardio and body weight

def test_a_run_has_the_pace_of_the_last_12_and_of_no_earlier_one(chat):
    for n in range(14, 0, -1):
        chat.send(**run(5, 30 + n / 10, n=n))
    ran = part(chat, **run(5, 29))
    assert (ran["answer"]["words"], ran["note"]) == ("5 km in 29:00", "Pace 5:48 per km") and "5 km, pace 5:48 per km" in chat.said["summary"]
    line, = ran["picture"]["lines"]
    assert [point[0] for point in line["points"]] == [ago(n) for n in range(11, -1, -1)]
    assert (line["points"][0][2], line["points"][-1][2]) == ("6:13 per km", "5:48 per km")


def test_cardio_with_no_distance_has_its_time_and_never_a_pace(chat):
    chat.send(**run(5, 30, n=9))
    for n in (8, 7, 6, 5):
        chat.send(**run(None, 40, n=n))
    ran = part(chat, **run(None, 45))
    assert (ran["answer"], words(ran["compared"])) == ({"words": "45:00"}, ["40:00 on 12 Dec"])
    assert [point[2] for point in ran["picture"]["lines"][0]["points"]] == ["40:00"] * 4 + ["45:00"]  # the run with a distance is on no line of times
    assert "pace" not in json.dumps(ran).lower() and "per km" not in json.dumps(ran)


def test_a_wild_value_is_1_point_of_the_line_with_its_own_words(chat):
    for n in range(9, 1, -1):
        chat.send(**run(5, 30, n=n))
    chat.send(**run(5, 290, n=1))
    line, = part(chat, **run(5, 30))["picture"]["lines"]
    assert [point[2] for point in line["points"]] == ["6:00 per km"] * 8 + ["58:00 per km", "6:00 per km"]


def test_a_weigh_in_stands_on_the_line_of_the_weigh_ins_themselves(chat):
    for n in range(20, 0, -2):
        chat.send(**weigh(80 + n / 20, n=n))
    weight = part(chat, **weigh(79.9))
    line, = weight["picture"]["lines"]
    assert [(point[0], point[1]) for point in line["points"]] == [*((ago(n), 80 + n / 20) for n in range(20, 0, -2)), (ago(0), 79.9)]
    assert line["points"][-1][2] == weight["answer"]["words"] and "by" not in line and "average" not in json.dumps(weight)


def test_a_goal_reached_is_told_on_the_day_it_is_reached_and_not_before(chat):
    for n in (24, 18, 12, 6):
        chat.send(**weigh(80, n=n))
    ok(call(chat.client, chat.token, "set_goal", kind="bodyweight", target_value=79, weight_unit="kg", target_date=ago(-60)))
    assert words(part(chat, **weigh(79.9))["next"]) == ["0.9 kg to go by 15 Feb"]
    chat.clock[0] += timedelta(days=7)
    assert part(chat, **weigh(78, n=-7))["next"] == [{"kind": "stands", "words": "Goal reached: Body weight 79 kg"}]


def test_a_goal_with_no_day_and_no_start_says_only_how_far(chat, monkeypatch):
    for n in (6, 5, 4, 3):
        chat.send(**weigh(80, n=n))
    monkeypatch.setattr(cards.goals, "open_numbers", lambda *a, **k: [
        {"kind": "bodyweight", "exercise": None, "label": "Body weight 78 kg", "target_value": 78, "target_date": None, "status": None,
         "latest": 80, "unit": "kg"}])
    weight = part(chat, **weigh(79.9))
    assert weight["next"] == [{"kind": "goal", "words": "1.9 kg to go"}] and weight["picture"]["lines"][0]["goal"]["words"] == "78 kg"


def test_pounds_and_miles_are_in_every_word_of_a_lift_a_run_and_a_weigh_in(chat):
    chat.settings(weight_unit="lb", distance_unit="mi")
    chat.send(**chat.lifts("Bench Press", None, n=7, weight_lb=175))
    lift = part(chat, **chat.lifts("Bench Press", None, weight_lb=185))
    assert (lift["answer"]["value"], lift["answer"]["words"], lift["picture"]["rows"][0]["text"]) == (185, "185 lb", "3 × 5 at 185 lb")
    assert words(lift["compared"]) == ["175 lb on 10 Dec"] and lift["note"] == "New best: estimated max 215.8 lb. It was 204.2 lb on 10 Dec"
    assert "185 lb" in chat.said["summary"] and "215.8 lb" in chat.said["summary"]
    for n in (5, 4, 3, 2):
        chat.send(items=[run(4.828032, 28, n=n), weigh(181, n=n, unit="lb")])
    ran = part(chat, **run(4.828032, 27))
    assert (ran["answer"]["words"], words(ran["compared"])) == ("3 mi in 27:00", ["3 mi in 28:00 on 15 Dec"])
    assert [point[2] for point in ran["picture"]["lines"][0]["points"]] == ["9:20 per mi"] * 4 + ["9:00 per mi"]
    weight, = chat.send(**weigh(180, unit="lb"))["card"]["parts"]  # its places on the graph are in kg, and only its words are read
    assert weight["answer"]["words"] == "180 lb" and [point[2] for point in weight["picture"]["lines"][0]["points"]] == ["181 lb"] * 4 + ["180 lb"]
    assert not any(re.search(r"\d (kg|km)\b", text) for one in (lift, ran, weight) for text in texts(one))


# ================================================================ several things in 1 message

def test_every_figure_of_a_message_s_card_is_in_the_answer(chat):
    chat.settings(calorie_target_kcal=2000)
    for n in (28, 21, 14, 7):
        chat.send(items=[chat.lifts("Back Squat", 80, n=n), run(5, 30, n=n)])
    card = sent(chat, items=[chat.lifts("Back Squat", 90), food(("Salmon", 312, {})), run(5, 29), weigh(80)])
    lift, = card["parts"]
    assert [line["name"] for line in card["lines"]] == ["Dinner", "Outdoor Run", "Body weight"]
    figures = [lift["answer"]["words"], lift["note"].partition(" on ")[0], *(line.get("figure", {}).get("words") or line["words"] for line in card["lines"])]
    answer = json.dumps(chat.said, ensure_ascii=False)
    for number in re.findall(r"\d[\d,.:]*", " ".join(figures)):
        assert number.rstrip(".,") in answer, (number, figures)


def test_past_4_lines_under_a_picture_the_last_names_all_the_rest(chat):
    lifted = [chat.lifts("Deadlift", 140), chat.lifts("Back Squat", 90)]
    card = sent(chat, items=[*lifted, run(3, 17), tape("waist", 84), tape("steps", 8400), weigh(79.4),
                             {"kind": "climb", "details": {"scale": "V", "grade": "V5", "attempts": 3, "completed": False}}, tape("sleep_hours", 7.5)])
    assert card["parts"][0]["name"] == "2 lifts" and [row["name"] for row in card["parts"][0]["picture"]["rows"]] == ["Deadlift", "Back Squat"]
    assert [(line["mark"], line["name"]) for line in card["lines"]] == [("new", "Outdoor Run"), ("new", "Waist"), ("new", "Steps"), ("new", "And 3 more")]
    assert [line["figure"]["words"] for line in card["lines"][1:3]] == ["84 cm", "8,400"] and card["lines"][-1]["words"] == "Body weight 79.4 kg, Climb V5 (not completed), Sleep 7.5 h"


def test_with_no_picture_every_small_thing_has_room(chat):
    card = sent(chat, items=[tape("sleep_hours", 7.5), tape("waist", 84), tape("steps", 8400), rest(1), tape("hips", 95)])
    assert [card["parts"][0]["name"], *(line["name"] for line in card["lines"])] == ["Sleep", "Waist", "Steps", "Rest day", "Hips"]


def test_the_latest_day_leads_and_a_thing_of_another_day_is_a_line_that_says_which(chat):
    card = sent(chat, items=[food(("Dal", 300, {}), ("Rice", 250, {}), n=1), run(5, 30)])
    assert card["parts"][0]["name"] == "Outdoor Run" and said_lines(card) == [("new", "Dinner on 16 Dec", "Dal, Rice")]
    assert card["lines"][0]["figure"]["words"] == "550 kcal"
    card = sent(chat, items=[chat.lifts("Back Squat", 90 + n, n=n) for n in (5, 3, 1)] + [rest(2)])
    assert card["parts"][0]["name"] == "Back Squat, 16 Dec" and said_lines(card) == [
        ("new", "Back Squat on 12 Dec", "3 × 5 at 95 kg"), ("new", "Back Squat on 14 Dec", "3 × 5 at 93 kg"), ("new", "Rest day", "15 Dec")]


@pytest.mark.parametrize("days, name, says", [
    ((2, 1), "Rest days", "15 and 16 Dec"), ((1,), "Rest day", "16 Dec"), ((6, 5, 4, 3, 2, 1), "Rest days", "11 to 16 Dec"),
    ((6, 4, 1), "Rest days", "11, 13 and 16 Dec"), ((9, 8, 7, 1), "Rest days", "8 to 10 and 16 Dec"),
    ((18, 17, 1), "Rest days", "29 Nov, 30 Nov and 16 Dec")])
def test_rest_days_are_said_once_with_all_their_days_alone_and_under_a_workout(chat, days, name, says):
    alone = part(chat, items=[rest(n) for n in days])
    assert (alone["name"], alone["answer"]) == (name, {"words": says})
    under = sent(chat, items=[*(rest(n) for n in days), chat.lifts("Back Squat", 100)])
    assert under["parts"][0]["name"] == "Back Squat" and said_lines(under) == [("same", f"Already logged: {name}", says)]


# ================================================================ what is not new, and what did not go in

def test_what_was_there_already_says_so_with_its_figure_a_call_sent_again_too(chat):
    banana = food(("Banana", 105, {}))
    chat.send(**banana)
    again = part(chat, **banana)
    assert (again["name"], again["answer"]["words"], again["note"]) == ("Already logged: Dinner", "105 kcal", "Banana")
    squat = {**chat.lifts("Back Squat", 100), "key": "the-same-call-1"}
    assert part(chat, **squat)["name"] == "Back Squat"
    twice = part(chat, **squat)  # its kept answer says it was logged
    assert (twice["name"], twice["answer"]) == ("Already logged: Back Squat", {"words": "3 × 5 at 100 kg"})


@pytest.mark.parametrize("wrong, name, says, then", [
    ({"date": "2020-01-01"}, "Not logged", "1 Jan 2020 is more than 2 years ago", ["Send it again with a later day"]),
    ({"parts": [{"movement": "Bench Press", "reps": 8, "weight_kg": -900}]}, "One entry was not logged", "Nothing from it was saved", [])])
def test_a_refusal_is_in_plain_words_with_no_name_of_a_field(chat, wrong, name, says, then):
    held = part(chat, **{**chat.lifts("Back Squat", 100), **wrong})
    assert (held["name"], held["answer"], words(held["next"])) == (name, {"words": says}, then)
    assert "note" not in held and not re.search(r"parts|weight_kg|date|items|\[", " ".join(texts(held)))


def test_one_part_refused_says_that_nothing_of_the_message_was_logged(chat):
    held = part(chat, items=[run(5, 30), {**chat.lifts("Back Squat", 100), "date": ago(-1)}])
    assert (held["name"], held["answer"]) == ("Nothing logged", {"words": "18 Dec is still to come"})


def test_what_waits_for_a_yes_says_why_in_the_answer_s_words(chat):
    chat.send(**chat.lifts("Bench Press", 80, n=3))
    held = part(chat, **chat.lifts("Bench Press", 180, sets=1))
    assert held["answer"]["words"] == chat.said["held"][0]["why"].rstrip(".") and "80 kg" in held["answer"]["words"] and "180 kg" in held["answer"]["words"]
    for n in range(5, 0, -1):
        chat.send(**weigh(80, n=n))
    held = part(chat, **weigh(95))
    assert (held["name"], held["answer"]["words"], words(held["next"])) == ("Not logged yet: Body weight", "95 kg", ["Is it right?"])
    assert held["note"] == chat.said["message"].rstrip(".")


def test_what_waits_is_said_once_and_first_beside_what_was_saved(chat):
    chat.send(**chat.lifts("Bench Press", 80, n=3))
    card = sent(chat, items=[run(5, 30), tape("sleep_hours", 7.5), chat.lifts("Bench Press", 180, sets=1)])
    assert card["parts"][0]["name"] == "Outdoor Run"
    assert [(line["mark"], line["name"]) for line in card["lines"]] == [("none", "Not logged yet"), ("new", "Sleep")]


def test_a_spell_of_being_ill_is_named_with_its_day(chat):
    ill = part(chat, kind="event", details={"about": "ill", "word": "flu"})
    assert ill["name"] == "Ill: flu" and ill["answer"]["words"].startswith("From 17 Dec")


# ================================================================ a change

def test_a_correction_says_what_is_left_only_of_the_targets_it_moved(chat):
    chat.settings(calorie_target_kcal=2000, protein_target_g=100)
    chat.send(**food(("Banana", 105, {}), ("Peanuts", 136, {"protein_g": 6})))
    banana, peanuts = chat.said["ids"]
    says = lambda one: (one["name"], one["answer"]["words"], words(one["compared"]), words(one["next"]))  # noqa: E731
    assert says(edit(chat, banana, 1, kcal=120)) == ("Banana, corrected", "120 kcal", ["It was 105 kcal"], ["1,744 kcal left today"])
    assert says(edit(chat, peanuts, 1, kcal=2500)) == ("Peanuts, corrected", "2,500 kcal", ["It was 136 kcal"], ["620 kcal over today"])
    assert says(edit(chat, peanuts, 2, protein_g=10)) == (
        "Peanuts, corrected", "2,500 kcal", ["Protein 10 g, was 6 g"], ["About 90 g protein left today"])  # the banana's is not known
    assert says(edit(chat, peanuts, 3, portion="2 handfuls")) == ("Peanuts, corrected", "2,500 kcal", ["2 handfuls"], [])
    assert says(edit(chat, peanuts, 4, portion="2 handfuls")) == ("Nothing to change: Peanuts", "2,500 kcal", [], [])


def test_a_note_changed_ended_or_refused_says_which(chat):
    chat.send(kind="context", details={"text": "Left knee is sore.", "about": "knee", "lasts": "until changed"})
    note = chat.said["id"]
    says = lambda revision, **details: (lambda one: (one["name"], one["answer"]["words"]))(edit(chat, note, revision, "context", **details))  # noqa: E731
    assert says(1, text="Right knee is sore.") == ("Note changed", "Right knee is sore")
    assert says(2, text="Right knee is sore.") == ("Nothing to change: a note", "Right knee is sore")
    assert says(1, text="No.") == ("One entry was not logged", "Nothing from it was saved")
    assert says(2, state="resolved") == ("Note ended", "Right knee is sore")


# ================================================================ private, and safe

def test_calories_and_weight_never_to_be_brought_up_are_in_no_word_of_a_card(chat):
    chat.settings(calorie_target_kcal=2000)
    chat.send(**weigh(80, n=2))
    limit(chat, "calories", "weight")
    eaten, weighed, ran = (part(chat, **one) for one in (food(("Eggs", 200, {})), weigh(79), run(5, 30)))
    assert weighed == {"id": "weight", "name": "Body weight", "answer": {"words": "Logged"}, "compared": [], "next": []}
    assert ran["answer"]["words"] == "5 km in 30:00" and not any("kcal" in text or "200" in text for one in (eaten, ran) for text in texts(one))
    card = sent(chat, items=[run(5, 31), weigh(78), food(("Ham", 210, {}))])
    assert said_lines(card) == [("new", "Body weight", ""), ("new", "Dinner", "Ham")] and not any("figure" in line or "day" in line for line in card["lines"])


def test_a_note_s_words_are_on_the_card_only_while_notes_are_shared(chat):
    note = lambda text: part(chat, kind="context", details={"text": text, "about": "knee", "lasts": "passing"})  # noqa: E731
    shared = note("Left knee is sore.")
    assert (shared["name"], shared["answer"]) == ("Note kept", {"words": "Left knee is sore"})
    choose(chat.uid, True, False)
    private = note("Right knee is sore.")
    assert private["name"] == "Note kept" and "knee" not in json.dumps(private)


def test_a_long_name_is_cut_wherever_it_stands_and_markup_stays_the_text_it_is(chat):
    typed = "<img src=x onerror=alert(1)> & " + "x" * 90
    eaten = part(chat, **food((typed, 100, {}), ("Tea", 1, {})))
    name = eaten["picture"]["rows"][0]["entries"][0]["rows"][0][0]
    assert name == "<img src=x onerror=alert(1)> &…" and eaten["note"] == f"{name}, Tea"


# ================================================================ a person's own look

def test_with_no_choice_a_card_has_no_look(chat):
    chat.settings(**GOALS)
    card = sent(chat, **MEAL)
    assert set(card) == {"parts", "lines"} and card["parts"][0]["answer"]["words"] == "592 kcal" and followed(card["parts"][0]) == ["calories", "protein"]


def test_the_colours_and_the_day_s_drawing_go_with_the_same_figures(chat):
    chat.settings(**GOALS)
    chosen = next(word for word in look.ONE_OF["chart"] if word != look.STANDARD.chart)
    before = part(chat, **MEAL)
    pick(chat.uid, colour="#2ec27e", chart=chosen)
    card = sent(chat, **{**MEAL, "allow_repeat": True})
    assert card["look"] == {"names": look.names("#2ec27e"), "chart": chosen}
    assert followed(card["parts"][0]) == followed(before) and card["parts"][0]["answer"] == before["answer"]


def test_one_person_s_look_is_on_no_card_of_another(chat):
    with db.session_scope() as s:
        other = User(provider="workos", subject="user_01ANOTHER", time_zone="UTC", created_at=db.utcnow(), updated_at=db.utcnow(), last_seen_at=db.utcnow())
        s.add(other)
        s.flush()
        uid = other.id
    pick(uid, colour="#ff0000", hide=["protein"], cards="never")
    chat.settings(**GOALS)
    card = sent(chat, **MEAL)
    assert "look" not in card and followed(card["parts"][0]) == ["calories", "protein"]


def test_calories_left_out_are_on_no_meal_and_on_no_correction(chat):
    chat.settings(**GOALS)
    pick(chat.uid, hide=["calories"])
    meal = part(chat, **MEAL)
    assert (followed(meal), meal["answer"]["words"]) == (["protein"], "37 g") and "592 kcal" in chat.said["summary"]  # the words are the assistant's still
    salmon = chat.said["ids"][0]
    fixed = edit(chat, salmon, 1, kcal=400, protein_g=31)
    assert (fixed["name"], fixed["answer"]["words"], words(fixed["compared"])) == ("Salmon, corrected", "Protein 31 g", ["It was 30 g"])
    only_kcal = edit(chat, salmon, 2, kcal=410)
    assert only_kcal["name"] == "Salmon, corrected"
    assert not any(re.search("kcal|400|410", text) for one in (meal, fixed, only_kcal) for text in texts(one))


def test_what_is_left_out_is_a_figure_and_never_a_word(chat):
    pick(chat.uid, hide=["protein", "fat"])
    chat.send(**food(("Bar", 200, {"protein_g": 20})))
    assert edit(chat, chat.said["ids"][0], 1, description="Protein Bar")["name"] == "Protein Bar, corrected"
    grip = {"kind": "lifts", "parts": [{"movement": "deadlift", "reps": 5, "weight_kg": 100, "setup": "fat grip"}] * 3}
    blocks = part(chat, **grip)["picture"]["rows"][0]["blocks"]
    assert "fat grip" in blocks[0]["says"]
    pick(chat.uid, show=["protein", "fat"])
    chat.clock[0] += timedelta(days=1)
    assert part(chat, **grip)["picture"]["rows"][0]["blocks"] == blocks


def test_a_large_figure_says_how_much_of_it_is_guessed_or_not_known(chat):
    chat.settings(**GOALS)
    pick(chat.uid, lead="protein")
    stated = {"protein_g": 18, "macros_estimated": False}
    some = part(chat, **food(("Eggs", 200, stated), ("Curry", 400, {})))
    assert (some["answer"]["words"], some["answer"]["note"]) == ("18 g", "1 of 2 not known")
    guessed = part(chat, **food(("Eggs", 200, {**stated, "macros_estimated": True}), meal="breakfast"))
    assert (guessed["answer"]["words"], guessed["answer"]["note"]) == ("18 g", "Estimated")
    unknown = part(chat, **food(("Pie", 300, {}), meal="snack"))
    assert (unknown["answer"]["value"], unknown["answer"]["words"], followed(unknown)[0]) == (None, "not known", "protein")


def test_grams_that_were_stated_are_no_guess_beside_calories_that_are(chat):
    chat.settings(**GOALS)
    stated = {"protein_g": 18, "macros_estimated": False, "estimated": True, "portion": "a bowl"}
    pick(chat.uid, lead="protein")
    dal = part(chat, **food(("Dal", 200, stated)))
    assert "note" not in dal["answer"] and [row["this"].get("note") for row in dal["picture"]["rows"]] == [None, "Estimated"]
    pick(chat.uid, hide=["calories"])
    assert "stimated" not in " ".join(texts(part(chat, **food(("Dal", 200, stated), meal="lunch"))))
    assert part(chat, **food(("Dal", 200, {**stated, "macros_estimated": True}), meal="snack"))["answer"]["note"] == "Estimated"


def test_a_figure_that_is_not_there_can_not_lead(chat):
    pick(chat.uid, lead="fat")
    meal = part(chat, **MEAL)
    assert meal["answer"]["words"] == "592 kcal" and followed(meal)[0] == "calories"


def test_a_limit_wins_over_what_they_put_first(chat):
    chat.settings(**GOALS)
    pick(chat.uid, lead="protein")
    limit(chat, "protein")
    meal = part(chat, **MEAL)
    assert (followed(meal), meal["answer"]["words"]) == (["calories"], "592 kcal") and not any("protein" in text.lower() for text in texts(meal))


def test_no_other_figure_takes_the_place_of_calories_they_never_want_to_hear_of(chat):
    """Only who puts a figure first has it large. The example of a look is drawn by the same code, and has its bars."""
    chat.settings(**GOALS)
    limit(chat, "calories")
    example = show(chat, hide=["fat"])[1]["card"]["parts"][0]
    pick(chat.uid, hide=["fat"])
    for meal in (example, part(chat, **MEAL)):
        assert meal["answer"] == {"words": "Salmon, Potatoes"}


def test_a_short_card_has_words_and_no_graph_and_says_what_is_left_of_what_leads(chat):
    chat.settings(**GOALS)
    pick(chat.uid, size="short", lead="protein")
    meal = part(chat, **MEAL)
    assert "picture" not in meal and (meal["answer"]["words"], words(meal["next"])) == ("37 g", ["About 83 g protein left today"])
    for n in (28, 21, 14, 7):
        chat.send(items=[chat.lifts("squat", 100 - n, n=n), run(5, 30, n=n), weigh(80, n=n)])
    lift = part(chat, **chat.lifts("squat", 100))
    assert lift["picture"]["kind"] == "sets" and lift["answer"]["words"] == "100 kg" and lift["note"].startswith("New best: ")
    assert not any("picture" in part(chat, **one) for one in (run(5, 30), weigh(79)))


# ================================================================ the example of a look

def test_an_example_says_what_it_is_has_the_look_and_keeps_nothing(chat):
    chat.settings(**GOALS)
    chosen = next(word for word in look.ONE_OF["chart"] if word != look.STANDARD.chart)
    said, held = show(chat, colour="#2ec27e", chart=chosen)
    meal, lift = held["card"]["parts"]
    assert said["summary"].startswith("An example") and held["card"]["look"] == {"names": look.names("#2ec27e"), "chart": chosen}
    assert meal["name"].startswith("Example: ") and lift["name"].startswith("Example: ") and lift["note"].startswith("New best: ")
    assert rows(chat.uid) == {} and show(chat, show=["protein"])[1]["card"]["parts"]
    assert ok(looks.set_look(chat.uid, {"cards": "never", "keep": False}, "claude"))["dry_run"] and rows(chat.uid) == {}


def test_an_example_is_of_the_person_s_own_goals_units_and_limits(chat):
    chat.settings(protein_target_g=90, weight_unit="lb")
    limit(chat, "calories")
    meal, lift = show(chat, lead="protein")[1]["card"]["parts"]
    assert (followed(meal), meal["answer"]["words"], lift["answer"]["words"]) == (["protein"], "37 g", "175 lb")
    assert not any(re.search(r"kcal|\d kg\b", text) for one in (meal, lift) for text in texts(one))


@pytest.mark.parametrize("size", look.ONE_OF["size"])
def test_an_example_has_the_places_and_the_rows_of_a_real_meal(chat, size):
    chat.settings(**GOALS)
    example = show(chat, size=size, lead="protein")[1]["card"]["parts"][0]
    pick(chat.uid, size=size, lead="protein")
    real = part(chat, **MEAL)
    assert set(example) == set(real) and example["answer"] == real["answer"] and ("picture" in real) is (size == "full")
    if size == "full":
        assert followed(example) == followed(real) == ["protein", "calories"]


# ================================================================ what the old card did right, and the places did not yet

def test_protein_with_a_goal_stays_when_only_the_calories_are_never_to_be_brought_up(chat):  # noqa: F811
    chat.settings(calorie_target_kcal=2000, protein_target_g=100)
    limit(chat, "calories")
    eaten = part(chat, **food(("Eggs", 200, {"protein_g": 18})))
    assert "82 g left of the 100 g target" in chat.said["summary"]
    assert "picture" in eaten and followed(eaten) == ["protein"], eaten


def test_the_example_is_the_real_card_under_a_limit_too(chat):  # noqa: F811
    chat.settings(protein_target_g=90)
    limit(chat, "calories")
    example = show(chat, lead="protein")[1]["card"]["parts"][0]
    pick(chat.uid, lead="protein")
    real = part(chat, **MEAL)
    assert real["answer"] == example["answer"], real


def test_1_meal_sent_as_2_foods_is_1_line_with_its_sum_and_2_meals_are_2(chat):  # noqa: F811
    rice, dal, eggs = food(("Rice", 200, {})), food(("Dal", 180, {})), food(("Eggs", 150, {}), meal="breakfast")
    card = sent(chat, items=[chat.lifts("Back Squat", 90), rice, dal, eggs])
    assert [(line["name"], line["figure"]["words"], line["words"]) for line in card["lines"]] == [
        ("Dinner", "380 kcal", "Rice, Dal"), ("Breakfast", "150 kcal", "Eggs")]


def _climbed(grade, done):
    return {"kind": "climb", "details": {"scale": "V", "grade": grade, "attempts": 3, "completed": done}}


def _more(chat, *items):
    """The last line of a log of 2 lifts, a run, a waist, steps and these."""
    last = sent(chat, items=[chat.lifts("Deadlift", 140), chat.lifts("Back Squat", 90), run(3, 17), tape("waist", 84), tape("steps", 8400), *items])["lines"][-1]
    return last["name"], last["words"]


@pytest.mark.parametrize("meal, said", [({}, "Lunch 340 kcal"), ({"estimated": True, "portion": "a plate"}, "Lunch about 340 kcal")])
def test_what_a_log_has_no_room_for_has_its_figure_and_an_estimate_is_said_as_one(chat, meal, said):
    name, words_ = _more(chat, weigh(79.4), tape("sleep_hours", 7.5), food(("Soup", 340, meal), meal="lunch"))
    assert name == "And 3 more" and sorted(words_.split(", ")) == sorted(["Body weight 79.4 kg", "Sleep 7.5 h", said])


def test_a_climb_with_no_room_says_when_it_was_not_completed_and_only_then(chat):
    assert _more(chat, weigh(79.4), _climbed("V5", False), _climbed("V3", True))[1] == "Body weight 79.4 kg, Climb V5 (not completed), Climb V3"


def test_a_long_list_on_a_log_ends_with_how_many_more_and_never_goes_missing(chat):
    kinds = [("sleep_hours", 7.5), ("chest", 101), ("hips", 98), ("arm", 36), ("thigh", 58), ("resting_hr", 58), ("water_ml", 1500)]
    name, said = _more(chat, weigh(79.4), _climbed("V5", False), *(tape(*one) for one in kinds))
    assert name == "And 9 more" and said.startswith("Body weight 79.4 kg, Climb V5 (not completed), Sleep 7.5 h") and len(said) <= places.WORDS
    shown, _, rest_ = said.rpartition(", and ")
    assert len(shown.split(", ")) + int(rest_.removesuffix(" more")) == 9, said
