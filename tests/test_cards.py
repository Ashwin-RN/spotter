"""The logging card's figures (app/services/cards.py): what each kind of log gives it, that each is the figure of the answer's own
words, what counts as just logged, and the records that are odd. Synthetic data through the MCP endpoint; no network; the clock is
frozen and moved a minute a call."""
import json
import re
from datetime import timedelta

import pytest

from app import db, services
from app.services import cards, memory
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, choose, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


class Chat:
    """A person who logs, and the card of each answer."""

    def __init__(self, site):
        self.client, self.token, self.uid, self.clock = site

    def send(self, function="log", **sent):
        self.clock[0] += timedelta(minutes=1)
        at = db.utcnow()
        self.said = call(self.client, self.token, function, **sent)
        self.card = cards.of(self.uid, function, self.said, at)
        return self.card

    def tile(self, function="log", **sent):
        card = self.send(function, **sent)
        assert len(card["tiles"]) == 1 and not card["lines"], card
        return card["tiles"][0]

    def line(self, function="log", **sent):
        card = self.send(function, **sent)
        assert len(card["lines"]) == 1 and not card["tiles"], card
        return card["lines"][0]

    def lifts(self, name, kg=None, reps=5, sets=3, n=0, **more):
        part = {"movement": name, "reps": reps, **({} if kg is None else {"weight_kg": kg}), **more}
        return {"kind": "lifts", "date": ago(n), "parts": [part] * sets}

    def settings(self, **values):
        ok(services.update_settings(self.uid, values, "web"))


@pytest.fixture
def chat(site):
    return Chat(site)


def ago(n):
    return (DAY - timedelta(days=n)).isoformat()


def food(*rows, n=0, meal="dinner"):
    return {"kind": "food", "date": ago(n), "details": {"entries": [{"meal": meal, "description": what, "kcal": kcal, **more}
                                                                    for what, kcal, more in rows]}}


def run(km, minutes, n=0, name="Outdoor Run"):
    return {"kind": "cardio", "date": ago(n), "parts": [{"movement": name, "minutes": minutes, **({"distance_km": km} if km else {})}]}


def weigh(kg, n=0, unit="kg"):
    return {"kind": "bodyweight", "date": ago(n), "details": {unit: kg}}


def texts(value):
    held = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return [value] if isinstance(value, str) else [text for one in held for text in texts(one)]


# ================================================================ food: the dials

def test_the_meals_of_every_dial_add_up_to_the_day_and_to_what_the_answer_says(chat):
    chat.settings(calorie_target_kcal=2000, protein_target_g=120)
    chat.send(**food(("Oats", 385, {"protein_g": 13.3, "macros_estimated": False}), ("Milk", 105, {"protein_g": 7.1}), meal="breakfast"))
    chat.send(**food(("Soup", 233, {"protein_g": 9.7}), meal="lunch"))
    tile = chat.tile(**food(("Salmon", 312, {"protein_g": 30.4}), ("Potatoes", 280, {"protein_g": 6.6, "portion": "a big plate"})))
    assert (tile["name"], tile["figure"], tile["note"]) == ("Dinner", "592 kcal", "Salmon, Potatoes")
    kcal, protein = tile["dials"]
    assert [p[1:3] for p in kcal["parts"]] == [["Breakfast", "490"], ["Lunch", "233"], ["This dinner", "592"], ["Left today", "685"]]
    assert [p[2] for p in protein["parts"]] == ["20.4", "9.7", "37", "52.9"]
    for dial in tile["dials"]:
        assert round(sum(p[0] for p in dial["parts"][:-1]), 1) == dial["now"] and round(sum(p[0] for p in dial["parts"]), 1) == dial["of"]
    assert "Day total 1,315 kcal" in chat.said["summary"] and "685 kcal left of the 2,000 kcal target" in chat.said["summary"]
    assert "Protein 67.1 g, 52.9 g left of the 120 g goal" in chat.said["summary"]
    assert [len(p) for p in tile["foods"]] == [2, 1, 2]  # a list a meal, in the order of the parts
    assert tile["foods"][-1][1] == ["Potatoes", "a big plate", "280 kcal", "6.6 g"]


def test_a_day_past_its_goal_says_how_far_over(chat):
    chat.settings(calorie_target_kcal=1500)
    dial = chat.tile(**food(("Feast", 1800, {})))["dials"][0]
    assert (dial["left"], dial["says"], dial["parts"][-1]) == ("300", "kcal over", [0, "Over the goal", "300"])
    assert "300 kcal over the 1,500 kcal target" in chat.said["summary"]


def test_only_a_goal_to_stay_under_can_be_red(chat):
    chat.settings(calorie_target_kcal=1500, protein_target_g=100, carbs_target_g=150, fat_target_g=60)
    dials = chat.tile(**food(("Feast", 1800, {"protein_g": 130, "carbs_g": 170, "fat_g": 70})))["dials"]
    assert all(d["says"].endswith("over") for d in dials)
    assert {d["name"]: d["under"] for d in dials} == {"Calories": True, "Protein": False, "Carbs": False, "Fat": False}


def test_a_goal_reached_is_marked_as_a_best_is(chat):
    for n in (24, 18, 12, 6):
        chat.send(**weigh(80, n=n))
    call(chat.client, chat.token, "set_goal", kind="bodyweight", target_value=79, target_date=ago(-60))
    assert "passed" not in chat.tile(**weigh(79.9))["trail"]
    chat.clock[0] += timedelta(days=7)
    tile = chat.tile(**weigh(78, n=-7))
    assert tile["best"] == "Reached" and tile["trail"]["passed"]


def test_a_day_with_no_goal_at_all_has_what_was_eaten_and_nothing_left(chat):
    dial, = chat.tile(**food(("Rice", 400, {})))["dials"]
    assert (dial["left"], dial["says"], dial["parts"]) == ("400", "kcal", [[400, "This dinner", "400"]]) and "of" not in dial


def test_only_what_the_person_tracks_is_on_the_card(chat):
    names = lambda tile: [d["name"] for d in tile["dials"]]  # noqa: E731
    guess = {"protein_g": 20, "carbs_g": 60, "fat_g": 9}
    assert names(chat.tile(**food(("Dal and rice", 520, guess), n=3))) == ["Calories"]  # the assistant's guess is nobody's goal
    assert names(chat.tile(**food(("Shake", 180, {"protein_g": 24, "macros_estimated": False}), n=2))) == ["Calories", "Protein"]
    chat.settings(fat_target_g=70)
    assert names(chat.tile(**food(("Dal and rice", 520, guess)))) == ["Calories", "Fat"]


def test_a_food_whose_protein_nobody_knows_makes_what_is_left_a_most(chat):
    chat.settings(protein_target_g=100)
    chat.send(**food(("Pie", 600, {}), meal="lunch"))
    tile = chat.tile(**food(("Eggs", 200, {"protein_g": 18}), ("Bread", 150, {})))
    protein = tile["dials"][1]
    assert protein["parts"] == [[0, "Lunch", "", "not logged"], [18, "This dinner", "18"], [82, "Left today", "82"]]
    assert protein["says"] == "g left at most" and tile["foods"][1][1][-1] == "not logged"


def test_food_of_another_day_is_of_that_day(chat):
    chat.clock[0] -= timedelta(days=5)
    chat.settings(calorie_target_kcal=2000)  # a goal holds from the day it was set
    chat.clock[0] += timedelta(days=5)
    chat.send(**food(("Toast", 300, {})))
    tile = chat.tile(**food(("Curry", 700, {}), n=1))
    assert tile["name"] == "Dinner on 16 Dec" and tile["when"] == "that day"
    assert tile["dials"][0]["parts"][-1] == [1300, "Left that day", "1,300"] and len(tile["foods"]) == 1


# ================================================================ lifts

def test_a_new_best_is_the_answer_s_own_and_its_line_ends_on_it(chat):
    for n, kg in ((28, 80), (21, 82.5), (14, 85), (7, 87.5)):
        chat.send(**chat.lifts("Back Squat", kg, n=n))
    tile = chat.tile(**chat.lifts("Back Squat", 90))
    assert (tile["figure"], tile["sets"]["text"], tile["best"]) == ("90 kg", "3 × 5 at 90 kg", "New best: estimated max 105 kg")
    assert tile["rise"] == {"what": "Estimated max", "now": "105 kg", "was": "102.1 kg on 10 Dec"} and "note" not in tile
    assert "Back Squat estimated max 105 kg, up from 102.1 kg" in chat.said["summary"]
    trail = tile["trail"]
    assert (trail["says"], trail["reads"]) == ("Estimated max since 19 Nov", "93.3 to 105 kg")
    assert trail["points"][-1] == ["2026-12-17", 105.0, "17 Dec", "105 kg"] and trail["passed"]
    assert "goal" not in trail and trail["breaks"] == []


def test_a_later_set_the_same_day_is_shown_alone_and_is_no_new_best_again(chat):
    chat.send(**chat.lifts("Bench Press", 60, n=7))
    assert "best" in chat.tile(**chat.lifts("Bench Press", 70))
    again = chat.tile(**chat.lifts("Bench Press", 70, reps=3, sets=2))
    assert again["figure"] == "70 kg" and again["sets"]["text"] == "2 × 3 at 70 kg"
    assert again["sets"]["blocks"] == ["3", "3"] and "best" not in again
    more = chat.tile(**chat.lifts("Bench Press", 80, sets=1))
    assert more["best"] == "New best: estimated max 93.3 kg"


def test_a_lift_of_long_ago_that_was_beaten_since_is_no_best(chat):
    chat.send(**chat.lifts("Deadlift", 100, n=20))
    chat.send(**chat.lifts("Deadlift", 140))
    tile = chat.tile(**chat.lifts("Deadlift", 120, n=10))
    assert "new_bests" in chat.said and chat.said["new_bests"]  # it was one on that day
    assert tile["name"] == "Deadlift on 7 Dec" and "best" not in tile


def test_the_first_time_says_so_and_shows_its_sets(chat):
    tile = chat.tile(**chat.lifts("Back Squat", 60))
    assert tile["note"] == "Your first one logged" and "trail" not in tile
    assert tile["sets"] == {"blocks": ["5"] * 3, "under": [[""]] * 3, "text": "3 × 5 at 60 kg", "load": "60 kg",
                            "says": ["Estimated max", "70 kg"]}


def test_sets_that_differ_are_a_block_each_with_its_weight_under_it(chat):
    parts = [{"movement": "Back Squat", "weight_kg": kg, "reps": reps} for kg, reps in ((60, 10), (80, 8), (100, 5))]
    tile = chat.tile(kind="lifts", parts=parts)
    assert tile["figure"] == tile["sets"]["load"] == "up to 100 kg" and tile["sets"]["text"] == "60 kg × 10, 80 × 8, 100 × 5"
    assert tile["sets"]["blocks"] == ["10", "8", "5"] and tile["sets"]["under"] == [["60 kg"], ["80 kg"], ["100 kg"]]


def test_several_lifts_are_a_row_each_with_their_own_measure(chat):
    parts = [*chat.lifts("Bench Press", 80)["parts"], {"movement": "Plank", "time_s": 60}, {"movement": "Pull-Up", "reps": 12}]
    tile = chat.tile(kind="lifts", parts=parts)
    assert tile["name"] == "3 lifts" and [row["name"] for row in tile["rows"]] == ["Bench Press", "Plank", "Pull-Up"]
    assert [row["sets"]["says"] for row in tile["rows"]] == [
        ["Estimated max", "93.3 kg"], ["Longest hold", "60 s"], ["Most reps", "12 reps"]]


def test_a_break_in_the_record_is_marked_and_a_line_never_reaches_past_the_first_entry(chat):
    for n in (70, 67, 64, 61, 30, 27, 24):  # a month off between day 61 and day 30
        chat.send(**chat.lifts("Back Squat", 80, n=n))
    trail = chat.tile(**chat.lifts("Back Squat", 80, n=21))["trail"]
    assert trail["breaks"] == [3] and trail["says"] == "Estimated max since 8 Oct"


@pytest.mark.parametrize("kind", ["lift", "reps"])
def test_a_goal_is_drawn_only_on_a_line_of_its_own_measure(chat, kind):
    for n in (28, 21, 14, 7):
        chat.send(**chat.lifts("Back Squat", 80, n=n))
    target = {"target_value": 100, "weight_unit": "kg"} if kind == "lift" else {"target_value": 12, "at_weight": 80, "weight_unit": "kg"}
    ok(call(chat.client, chat.token, "set_goal", kind=kind, exercise="Back Squat", target_date="2027-03-08", **target))
    trail = chat.tile(**chat.lifts("Back Squat", 82.5))["trail"]
    assert (trail.get("goal"), trail.get("aim")) == ((100, "Goal 100 kg") if kind == "lift" else (None, None))


# ================================================================ cardio and body weight

def test_a_run_has_the_pace_of_the_last_12_and_no_earlier_one(chat):
    for n in range(14, 0, -1):
        chat.send(**run(5, 30 + n / 10, n=n))
    tile = chat.tile(**run(5, 29))
    trail = tile["trail"]
    assert tile["figure"] == "5 km in 29:00" and tile["note"] == "Pace 5:48 per km"
    assert "5 km, pace 5:48 per km" in chat.said["summary"]
    assert trail["says"] == "Pace over the last 12 sessions" and len(trail["points"]) == 12 and trail["reads"] == "6:13 to 5:48 per km"
    assert trail["points"][-1][1] > trail["points"][0][1]  # up is faster


def test_cardio_with_no_distance_has_its_time_and_never_a_pace(chat):
    chat.send(**run(5, 30, n=9))
    for n in (8, 7, 6, 5):
        chat.send(**run(None, 40, n=n))
    tile = chat.tile(**run(None, 45))
    assert tile["figure"] == "45:00" and tile["trail"]["reads"] == "40:00 to 45:00" and tile["trail"]["says"] == "Time over the last 5 sessions"


def test_a_weigh_in_is_on_the_line_of_the_weigh_ins_themselves_with_its_goal(chat):
    for n in range(20, 0, -2):
        chat.send(**weigh(80 + n / 20, n=n))
    ok(call(chat.client, chat.token, "set_goal", kind="bodyweight", target_value=78, weight_unit="kg", target_date="2027-03-04"))
    tile = chat.tile(**weigh(79.9))
    assert tile["figure"] == "79.9 kg" and tile["note"] == "1.9 kg to go by 4 Mar"
    assert tile["trail"]["aim"] == "Goal 78 kg" and tile["trail"]["says"] == "Weigh-ins since 27 Nov"
    assert [p[1] for p in tile["trail"]["points"]] == [*(80 + n / 20 for n in range(20, 0, -2)), 79.9]
    assert tile["trail"]["points"][-1][3] == tile["figure"] and "average" not in json.dumps(tile) and "mooth" not in json.dumps(tile)
    progress = call(chat.client, chat.token, "get_goals")["goals"][0]
    assert tile.get("best", "").lower() in ("", progress["status"])  # no more than the goal's own page says


def test_a_goal_with_no_date_and_no_start_has_no_status(chat, monkeypatch):
    """As such a goal will be given: the card reads what is there."""
    for n in (6, 5, 4, 3):
        chat.send(**weigh(80, n=n))
    monkeypatch.setattr(cards.goals, "open_numbers", lambda *a, **k: [
        {"kind": "bodyweight", "exercise": None, "label": "Body weight 78 kg", "target_value": 78, "target_date": None, "status": None,
         "latest": 80, "unit": "kg"}])
    tile = chat.tile(**weigh(79.9))
    assert tile["note"] == "1.9 kg to go" and "best" not in tile and tile["trail"]["aim"] == "Goal 78 kg"


def test_a_wild_value_is_one_point_of_the_line(chat):
    for n in range(9, 1, -1):
        chat.send(**run(5, 30, n=n))
    chat.send(**run(5, 290, n=1))
    trail = chat.tile(**run(5, 30))["trail"]
    assert trail["points"][-2][3] == "58:00 per km" and trail["reads"] == "6:00 to 6:00 per km"


def test_pounds_and_miles_are_the_answer_s_words(chat):
    chat.settings(weight_unit="lb", distance_unit="mi")
    chat.send(**chat.lifts("Bench Press", None, n=7, weight_lb=175))
    tile = chat.tile(**chat.lifts("Bench Press", None, weight_lb=185))
    assert (tile["figure"], tile["sets"]["text"], tile["best"]) == ("185 lb", "3 × 5 at 185 lb", "New best: estimated max 215.8 lb")
    assert tile["rise"] == {"what": "Estimated max", "now": "215.8 lb", "was": "204.2 lb on 10 Dec"}
    assert "185 lb" in chat.said["summary"] and "215.8 lb" in chat.said["summary"]
    for n in (5, 4, 3, 2):
        chat.send(items=[run(4.828032, 28, n=n), weigh(181, n=n, unit="lb")])
    tile = chat.tile(**run(4.828032, 27))
    assert (tile["figure"], tile["trail"]["reads"]) == ("3 mi in 27:00", "9:20 to 9:00 per mi")
    tile = chat.tile(**weigh(180, unit="lb"))
    assert tile["figure"] == "180 lb" and tile["trail"]["reads"] == "181 to 180 lb"
    assert not any(re.search(r"\d (kg|km)\b", text) for text in texts(chat.card))


# ================================================================ the figure of the card is the figure of the words

def test_every_figure_of_a_card_is_in_the_answer_or_is_one_a_read_gives(chat):
    chat.settings(calorie_target_kcal=2000)
    for n in (28, 21, 14, 7):
        chat.send(**chat.lifts("Back Squat", 80, n=n))
        chat.send(**run(5, 30, n=n))
    tiles = chat.send(items=[chat.lifts("Back Squat", 90), food(("Salmon", 312, {})), run(5, 29), weigh(80)])["tiles"]
    words = json.dumps(chat.said, ensure_ascii=False)
    assert [tile["kind"] for tile in tiles] == ["lift", "food", "run", "weight"]
    for tile in tiles:
        for part in re.findall(r"\d[\d,.:]*", tile["figure"] + tile.get("best", "")):
            assert part.rstrip(".,") in words, (part, tile)
    for dial in tiles[1]["dials"]:
        assert dial["left"] in words and dial["whole"] in words
    assert tiles[0]["best"].removeprefix("New best: estimated max ") == tiles[0]["trail"]["points"][-1][3]


# ================================================================ what is just logged, and what has no graph

def test_10_things_in_one_message_are_a_tile_a_kind_and_a_line_each_for_the_rest(chat):
    card = chat.send(items=[
        chat.lifts("Deadlift", 140), chat.lifts("Back Squat", 90), food(("Rice", 200, {})), food(("Dal", 180, {})), run(3, 17), weigh(79.4),
        {"kind": "measurement", "details": {"kind": "waist", "value": 84}}, {"kind": "measurement", "details": {"kind": "steps", "value": 8400}},
        {"kind": "climb", "details": {"scale": "V", "grade": "V5", "attempts": 3, "completed": False}},
        {"kind": "measurement", "details": {"kind": "sleep_hours", "value": 7.5}}])
    assert [tile["name"] for tile in card["tiles"]] == ["2 lifts", "Dinner", "Outdoor Run", "Body weight"]
    assert card["tiles"][1]["figure"] == "380 kcal" and [line["mark"] for line in card["lines"]] == ["new"] * 4
    assert [(line["name"], line["figure"]) for line in card["lines"]] == [
        ("Waist", "84 cm"), ("Steps", "8,400"), ("Climb", "V5"), ("Sleep", "7.5 h")]


def test_a_repeat_and_a_call_sent_again_are_there_already(chat):
    chat.send(**food(("Banana", 105, {})))
    assert chat.line(**food(("Banana", 105, {}))) == {
        "mark": "same", "name": "Already logged: Dinner", "words": "Banana", "figure": "105 kcal"}
    squat = {**chat.lifts("Back Squat", 100), "key": "the-same-call-1"}
    tile = chat.tile(**squat)
    assert (tile["figure"], tile["sets"]["text"]) == ("100 kg", "3 × 5 at 100 kg")
    assert chat.line(**squat)["name"] == "Already logged: Back Squat"  # its kept answer says it was logged


@pytest.mark.parametrize("sent, name, words", [
    ({"date": "2027-02-03"}, "Not logged", "3 Feb 2027 is still to come"),
    ({"date": "2020-01-01"}, "Not logged", "1 Jan 2020 is more than 2 years ago"),
    ({"parts": [{"movement": "Bench Press", "reps": 8, "weight_kg": -900}]}, "One try did not go in", "Nothing from that try was saved")])
def test_a_refusal_is_1_plain_line_and_no_field_name(chat, sent, name, words):
    assert chat.line(**{**chat.lifts("Back Squat", 100), **sent}) == {"mark": "none", "name": name, "words": words}


def test_what_waits_for_a_yes_is_not_logged_yet(chat):
    chat.send(**chat.lifts("Bench Press", 80, n=3))
    line = chat.line(**chat.lifts("Bench Press", 180, sets=1))
    assert line == {"mark": "none", "name": "Not logged yet", "words":
                    f"{chat.said['held'][0]['why']} Is it right?"}
    assert "80 kg" in line["words"] and "180 kg" in line["words"]
    for n in range(5, 0, -1):
        chat.send(**weigh(80, n=n))
    line = chat.line(**weigh(95))
    assert line["name"] == "Not logged yet: Body weight" and line["figure"] == "95 kg"
    assert line["words"] == f"{chat.said['message']} Is it right?"
    card = chat.send(items=[weigh(95), food(("Rice", 200, {}))])
    assert [t["kind"] for t in card["tiles"]] == ["food"] and card["lines"][0]["mark"] == "none"


def test_a_day_a_note_and_an_event_are_a_line(chat):
    rest = chat.line(kind="day", details={"about": "training", "state": "rest day"})
    assert rest == {"mark": "new", "name": "Rest day", "words": "17 Dec"}
    ill = chat.line(kind="event", details={"about": "ill", "word": "flu"})
    assert ill["name"] == "Ill: flu"


def test_a_correction_and_a_delete_say_what_they_did(chat):
    chat.send(**food(("Banana", 105, {})))
    entry = chat.said["ids"][0]
    line = chat.line("edit_entry", kind="food", entry_id=entry, revision=1, details={"kcal": 120})
    assert line == {"mark": "new", "name": "Changed: Banana", "words": "It was 105 kcal", "figure": "120 kcal", "was": "105 kcal"}
    line = chat.line("delete_entry", kind="food", entry_id=entry, revision=2)
    assert line["name"] == "Not deleted yet: Banana" and line["mark"] == "none"


def test_a_correction_of_today_s_food_says_what_is_left_of_the_goals_it_moved(chat):
    chat.settings(calorie_target_kcal=2000, protein_target_g=100)
    chat.send(**food(("Banana", 105, {}), ("Peanuts", 136, {"protein_g": 6})))
    banana, peanuts = chat.said["ids"]
    fix = lambda entry, revision, **details: chat.line("edit_entry", kind="food", entry_id=entry, revision=revision, details=details)
    said = lambda line: (line["words"], line["figure"], line["left"])  # noqa: E731
    assert said(fix(banana, 1, kcal=120)) == ("It was 105 kcal. 1,744 left today", "120 kcal", "Left today: 1,744 kcal")
    assert said(fix(peanuts, 1, kcal=2500)) == ("It was 136 kcal. 620 over today", "2,500 kcal", "Over today: 620 kcal")
    assert said(fix(peanuts, 2, protein_g=10)) == (
        "Protein 10 g. It was 6 g. 90 left at most today", "2,500 kcal", "Left at most today: 90 g protein")
    assert "left" not in fix(peanuts, 3, portion="2 handfuls")["words"]
    assert fix(peanuts, 4, portion="2 handfuls") == {
        "mark": "same", "name": "Nothing to change: Peanuts", "words": "17 Dec", "figure": "2,500 kcal"}


def test_corrections_in_one_call_are_each_a_line_that_says_it_changed(chat):
    chat.send(**food(("Banana", 105, {})))
    entry = chat.said["ids"][0]
    chat.send(kind="bodyweight", date=ago(0), details={"kg": 80})
    card = chat.send("edit_entry", items=[{"kind": "food", "entry_id": entry, "revision": 1, "details": {"kcal": 100}},
                                          {"kind": "bodyweight", "entry_id": chat.said["id"], "revision": 1, "details": {"kg": 79}}])
    assert [(line["mark"], line["name"], line["figure"]) for line in card["lines"]] == [
        ("new", "Changed: Banana", "100 kcal"), ("new", "Changed: Body weight", "79 kg")]


def test_a_note_changed_ended_or_refused_is_a_line(chat):
    chat.send(kind="context", details={"text": "Left knee is sore.", "about": "knee", "lasts": "until changed"})
    note = {"kind": "context", "entry_id": chat.said["id"]}
    fix = lambda revision, **details: chat.line("edit_entry", **note, revision=revision, details=details)
    assert fix(1, text="Right knee is sore.") == {"mark": "new", "name": "Note changed", "words": "Right knee is sore"}
    assert fix(2, text="Right knee is sore.") == {"mark": "same", "name": "Nothing to change: a note", "words": "Right knee is sore"}
    assert fix(1, text="No.") == {"mark": "none", "name": "One try did not go in", "words": "Nothing from that try was saved"}
    assert fix(2, state="resolved") == {"mark": "new", "name": "Note ended", "words": "Right knee is sore"}


# ================================================================ safe, private and never in the way

def test_what_the_person_never_wants_brought_up_is_not_on_the_card(chat):
    chat.settings(calorie_target_kcal=2000, protein_target_g=100)
    chat.send(**weigh(80, n=2))
    ok(memory.save(chat.uid, {"text": "Never bring up calories or my weight", "kind": "limit", "about": ["food"],
                              "lasts": "until changed", "unsaid": ["calories", "weight"]}, "web"))
    tile = chat.tile(**food(("Eggs", 200, {"protein_g": 18})))
    assert [d["name"] for d in tile["dials"]] == ["Protein"] and "figure" not in tile
    assert not any("kcal" in text for text in texts(chat.card))
    assert chat.line(**weigh(79)) == {"mark": "new", "name": "Body weight"}
    assert not any("kcal" in text for tile in chat.send(**run(5, 30))["tiles"] for text in texts(tile))


def test_a_note_s_words_are_on_the_card_only_while_notes_are_shared(chat):
    sent = {"kind": "context", "details": {"text": "Left knee is sore.", "about": "knee", "lasts": "passing"}}
    assert chat.line(**sent) == {"mark": "new", "name": "Note kept", "words": "Left knee is sore"}
    choose(chat.uid, True, False)
    sent["details"]["text"] = "Right knee is sore."
    assert chat.line(**sent) == {"mark": "new", "name": "Note kept"}


def test_long_names_are_cut_and_markup_stays_text(chat):
    tile = chat.tile(**food(("<img src=x onerror=alert(1)> " + "x" * 90, 100, {})))
    assert tile["foods"][0][0][0] == "<img src=x onerror=alert(1)> " + "x" * 90


def test_a_card_that_cannot_be_worked_out_costs_nothing_but_the_card(chat, monkeypatch, logs):
    def broken(*args, **more):
        raise RuntimeError("Salmon 312")
    chat.send(**food(("Salmon", 312, {})))
    monkeypatch.setattr(cards.food, "day_numbers", broken)
    assert cards.of(chat.uid, "log", chat.said, chat.clock[0]) is None
    assert "A card could not be worked out" in logs.text and "Salmon" not in logs.text


# ================================================================ one message, one card

def rest(n):
    return {"kind": "day", "date": ago(n), "details": {"about": "training", "state": "rest day"}}


def tape(kind, value):
    return {"kind": "measurement", "details": {"kind": kind, "value": value}}


def shape(card):
    return [tile["name"] for tile in card["tiles"]], [(line["mark"], line["name"], line.get("words", "")) for line in card["lines"]]


@pytest.mark.parametrize("days, name, words", [
    ((2, 1), "Rest days", "15 and 16 Dec"), ((1,), "Rest day", "16 Dec"), ((6, 5, 4, 3, 2, 1), "Rest days", "11 to 16 Dec"),
    ((6, 4, 1), "Rest days", "11, 13 and 16 Dec"), ((9, 8, 7, 1), "Rest days", "8 to 10 and 16 Dec"),
    ((18, 17, 1), "Rest days", "29 Nov, 30 Nov and 16 Dec")])
def test_rest_days_are_1_line_with_their_days_alone_and_under_a_workout(chat, days, name, words):
    assert shape(chat.send(items=[rest(n) for n in days])) == ([], [("new", name, words)])
    again = chat.send(items=[*(rest(n) for n in days), chat.lifts("Back Squat", 100)])
    assert shape(again) == (["Back Squat"], [("same", f"Already logged: {name}", words)])


def test_the_latest_day_with_something_to_draw_leads_and_another_day_is_a_line(chat):
    card = chat.send(items=[food(("Dal", 300, {}), ("Rice", 250, {}), n=1), run(5, 30)])
    assert shape(card) == (["Outdoor Run"], [("new", "Dinner on 16 Dec", "Dal, Rice")]) and card["lines"][0]["figure"] == "550 kcal"
    card = chat.send(items=[chat.lifts("Back Squat", 90 + n, n=n) for n in (5, 3, 1)] + [rest(2)])
    assert shape(card) == (["Back Squat on 16 Dec"], [
        ("new", "Back Squat on 12 Dec", "3 × 5 at 95 kg"), ("new", "Back Squat on 14 Dec", "3 × 5 at 93 kg"),
        ("new", "Rest day", "15 Dec")])


def test_what_waits_is_said_once_and_first_beside_what_was_saved(chat):
    chat.send(**chat.lifts("Bench Press", 80, n=3))
    card = chat.send(items=[run(5, 30), tape("sleep_hours", 7.5), chat.lifts("Bench Press", 180, sets=1)])
    assert [tile["name"] for tile in card["tiles"]] == ["Outdoor Run"]
    assert [(line["mark"], line["name"]) for line in card["lines"]] == [("none", "Not logged yet"), ("new", "Sleep")]


def test_a_part_that_is_refused_says_that_nothing_of_the_message_was_logged(chat):
    line = chat.line(items=[run(5, 30), {**chat.lifts("Back Squat", 100), "date": ago(-1)}])
    assert line == {"mark": "none", "name": "Nothing logged", "words": "18 Dec is still to come"}


def test_more_than_there_is_room_for_is_named_in_the_last_line(chat):
    small = [tape("sleep_hours", 7.5), tape("waist", 84), tape("steps", 8400), rest(1), tape("hips", 95)]
    assert len(chat.send(items=small)["lines"]) == 5  # alone they all have room
    card = chat.send(items=[run(5, 30), tape("chest", 100), tape("arm", 38), tape("thigh", 58), rest(2), tape("steps", 9100)])
    assert len(card["lines"]) == cards.BESIDE
    last = card["lines"][-1]
    assert last["name"] == "And 2 more" and len(last["words"].split(", ")) == 2
