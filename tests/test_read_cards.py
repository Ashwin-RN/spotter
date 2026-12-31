"""The card of a read of days (app/services/read_cards.py): what comes for each kind of read, and the rules of its days, each by an
example that goes wrong without it. The 11 made-up reads of the contract are in tests/fixtures/card_says/days.json. Synthetic data
through the MCP endpoint, with no network. The clock is frozen and moved a minute a call."""
import json
from datetime import timedelta

import pytest
from sqlalchemy import delete, select

from app import cards as page, db, look, mcp_server
from app.models import User
from app.want_store import PersonWant
from app.services import cards, log, looks, question_card, read_cards, targets
from app.shape_store import TargetChange
from app.weight_store import Weight
from tests.card_shape import faults
from tests.test_card_hook import ask  # noqa: F401 - a fixture
from tests.test_cards import DAY, ago, call, chat, food, rest, run, tape, texts, weigh  # noqa: F401 - chat is a fixture
from tests.test_places import aim, examples, water, words
from tests.test_places_log import limit
from tests.test_rebirth_memory import choose, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

WEEK = "11 to 17 Dec"


def read(chat, card=True, **asked):
    """The card of one read, held to the shape."""
    answer = ok(log.get_log_page(chat.uid, climbs=True, **asked))
    held = read_cards.of(chat.uid, "get_log", answer, None, card)
    drawn = held.get("card", held)
    assert not faults(json.loads(json.dumps(drawn)), DAY), drawn
    return drawn


def nothing(card):
    return card == {"nothing": True}


def part(chat, **asked):
    [one] = read(chat, **asked)["parts"]
    return one


def line(card, name):
    return next((one for one in card["lines"] if one["name"] == name), None)


def eat(chat, n, kcal, grams=None, meal="dinner", what="Fish and rice", **more):
    chat.send(**food((what, kcal, {**({} if grams is None else {"protein_g": grams, "macros_estimated": False}), **more}), n=n, meal=meal))
    ok(chat.said)


def said_of(chat, n, state):
    chat.send(kind="day", date=ago(n), details={"about": "food", "state": state})
    ok(chat.said)


def before(chat, n=30, things=(), **settings):
    """Targets that were set n days ago, so that the days since have them."""
    chat.clock[0] -= timedelta(days=n)
    if settings:
        chat.settings(**settings)
    for thing, value in things:
        aim(chat, thing, value)
    chat.clock[0] += timedelta(days=n)


def since(chat, *changes):
    """The targets as they were: (thing, value, how many days ago it was set, None for always)."""
    with db.new_session() as s:
        s.execute(delete(TargetChange).where(TargetChange.user_id == chat.uid))
        for thing, value, n in changes:
            s.add(TargetChange(user_id=chat.uid, name=targets.OF[thing].column, value=value, from_date=None if n is None else DAY - timedelta(days=n),
                               created_at=db.utcnow()))
        s.commit()


def not_told(chat):
    with db.new_session() as s:
        s.add(PersonWant(user_id=chat.uid, name="missed", answer="when_asked", at=db.utcnow()))
        s.commit()


def graph(one):
    [held] = one["picture"]["lines"]
    return held


# ================================================================ what comes for each read

@pytest.mark.parametrize("name", [*examples("days")])
def test_every_example_has_the_shape(name):
    assert faults(examples("days")[name], DAY) == []


def test_today_is_what_is_left_a_bar_for_each_thing_and_a_line_for_each_meal_and_other_entry(chat):
    chat.settings(calorie_target_kcal=2300, protein_target_g=130)
    eat(chat, 0, 560, 20, "breakfast", "Oats")
    eat(chat, 0, 920, 72, "lunch", "Chicken")
    chat.send(**weigh(74.2))
    card = read(chat)
    [one] = card["parts"]
    assert (one["name"], one["answer"]["words"], one["compared"]) == ("Today", "820 kcal left", [])
    assert [(row["name"], row["day"]["words"], row["stands"]) for row in one["picture"]["rows"]] == [("Calories", "1,480 kcal", "left"), ("Protein", "92 g", "left")]
    assert [(held["name"], held["figure"]["words"]) for held in card["lines"]] == [("Body weight", "74.2 kg"), ("Breakfast", "560 kcal"), ("Lunch", "920 kcal")]


def test_a_past_day_is_what_it_came_to_and_how_that_stood_to_the_target_of_that_day(chat):
    before(chat, calorie_target_kcal=2300)
    eat(chat, 1, 2720)
    one = part(chat, date=ago(1))
    assert (one["name"], one["answer"]["words"], words(one["compared"])) == ("16 Dec", "2,720 kcal", ["420 kcal over the target that day"])


def test_today_said_to_be_all_is_over_and_nothing_is_left_of_it(chat):
    chat.settings(calorie_target_kcal=2300)
    eat(chat, 0, 1480)
    said_of(chat, 0, "all")
    one = read(chat)["parts"][0]
    assert (one["name"], one["answer"]["words"], words(one["compared"])) == ("Today", "1,480 kcal", ["820 kcal under the target today"])


def test_a_figure_with_a_target_ends_in_the_unit_that_is_sent_or_has_none(chat):
    """The page takes the unit off a sum that stands beside its target by the unit it is sent, and never by the words."""
    before(chat, calorie_target_kcal=2300, protein_target_g=130, things=[("steps", 8000), ("water", 2000), ("sleep", 8)])
    eat(chat, 0, 560, 20)
    chat.send(items=[tape("steps", 6200), tape("water_ml", 800), tape("sleep_hours", 6.5)])
    ok(chat.said)
    rows = {row["id"]: row for row in part(chat)["picture"]["rows"]}
    ends = {id_: [figure["words"].endswith(f" {figure['unit']}") for figure in (row["day"], row["target"])] for id_, row in rows.items()}
    assert ends == {"calories": [True, True], "protein": [True, True], "water": [True, True], "steps": [False, False]}
    assert (rows["steps"]["day"]["words"], rows["steps"]["target"]["words"], rows["steps"]["target"]["unit"]) == ("6,200", "8,000", "steps")


def test_today_with_nothing_in_it_is_all_that_its_targets_leave(chat):
    assert nothing(read(chat))
    chat.settings(calorie_target_kcal=2300, protein_target_g=130)
    aim(chat, "steps", 8000)
    one = part(chat)
    assert (one["answer"]["words"], words(one["compared"]), one["note"]) == ("2,300 kcal left", ["130 g protein left", "8,000 steps left"], "Nothing logged yet")
    assert "picture" not in one


def test_what_was_done_alone_on_a_day_is_the_card_as_after_a_log(chat):
    chat.settings(calorie_target_kcal=2300)
    chat.send(**run(3, 32, 3, name="Walk"))
    one = part(chat, date=ago(3))
    assert (one["name"], one["answer"]["words"]) == ("Outdoor Walk on 14 Dec", "3 km in 32:00")


def test_past_days_with_nothing_draw_nothing(chat):
    before(chat, calorie_target_kcal=2300)
    assert nothing(read(chat, date=ago(3))) and nothing(read(chat, date=ago(3), days=7))


def test_a_week_is_its_average_with_a_bar_a_day_and_the_same_weekdays_whatever_is_logged(chat):
    before(chat, calorie_target_kcal=2300)
    for n, kcal in ((5, 2200), (4, 2400), (3, 2100), (2, 2300), (1, 2000), (0, 900)):
        eat(chat, n, kcal)
    one = part(chat, days=7)
    held = graph(one)
    assert (one["name"], one["answer"]["words"], words(one["compared"])) == (f"Calories, {WEEK}", "2,200 kcal a day", ["Average of 5 full days", "Target met on 4 of 5 days"])
    assert held["names"] == ["Fri", "Sat", "Sun", "Mon", "Tue", "Wed", "Today"] and held["points"][0][1] is None
    assert held["going"] is True and held["points"][-1][2] == "900 kcal so far" and held["gaps"] == ["1 day has nothing logged"]


def test_a_longer_read_has_no_weekdays_and_no_empty_mark_at_an_end(chat):
    for n in range(2, 11):
        eat(chat, n, 2000)
    held = graph(part(chat, days=14))
    assert "names" not in held and (held["points"][0][0], held["points"][-1][0]) == (ago(10), ago(2)) and "going" not in held


@pytest.mark.parametrize("full", [1, 2, 3, 4])
def test_with_too_few_days_for_a_picture_each_is_a_row_and_from_4_the_average_is_there_too(chat, full):
    for n in range(1, full + 1):
        eat(chat, n, 2000)
    one = part(chat, days=7)
    assert "picture" not in one and [row["name"] for row in one["compared"] if "now" in row] == [f"{17 - n} Dec" for n in range(full, 0, -1)]
    assert one["answer"]["words"] == ("2,000 kcal a day" if full == 4 else f"{full} of 7 days logged")
    assert words(one["next"]) == ([] if full == 4 else [f"An average needs 4 full days, {full} so far"])


def test_days_with_no_food_are_about_the_first_other_thing_and_the_rest_are_lines(chat):
    for n in (5, 3):
        chat.send(**chat.lifts("Bench Press", 80, n=n))
    chat.send(**run(5, 30, 4))
    chat.send(**weigh(74.6, 5))
    chat.send(**weigh(74.2, 1))
    card = read(chat, days=7)
    [one] = card["parts"]
    assert (one["name"], one["answer"]["words"], one["note"]) == (f"Workouts, {WEEK}", "2", "12 and 14 Dec")
    assert [(held["name"], held["figure"]["words"]) for held in card["lines"]] == [("Cardio", "30 min"), ("Body weight", "74.2 kg")]
    assert card["lines"][1]["was"]["words"] == "74.6 kg"


def test_one_other_thing_alone_is_the_card_and_is_not_called_corrected(chat):
    chat.send(**weigh(74.6, 5))
    chat.send(**weigh(74.2, 1))
    one = part(chat, days=7)
    assert (one["name"], one["answer"]["words"], words(one["compared"])) == (f"Body weight, {WEEK}", "74.2 kg", ["It was 74.6 kg"])


def test_the_days_of_the_workouts_are_dates_and_today_is_one_of_them(chat):
    for back, said in ((0, "17 Dec"), (1, "16 and 17 Dec"), (3, "14, 16 and 17 Dec")):
        chat.send(**chat.lifts("Bench Press", 80) | {"date": ago(back)})
        assert part(chat, days=7)["note"] == said


@pytest.mark.parametrize("sent, told", [(tape("waist", 81), "Waist"), (tape("sleep_hours", 7.5), "Sleep"), (rest(0), None),
                                        ({"kind": "climb", "details": {"grade": "V4", "scale": "V", "completed": True}}, "Climbs")])
def test_whatever_a_person_keeps_has_a_line_beside_their_food(chat, sent, told):
    for n in range(1, 6):
        eat(chat, n, 2000)
    chat.send(**sent)
    ok(chat.said)
    card = read(chat, days=7)
    assert len(card["lines"]) == 1 and (told is None or card["lines"][0]["name"] == told), card["lines"]


def test_no_card_where_the_assistant_says_so_where_cards_are_off_and_for_an_error(chat):
    eat(chat, 0, 900)
    assert nothing(read(chat, card=False)) and not nothing(read(chat))
    assert read_cards.of(chat.uid, "get_log", {"error": "invalid_date"}, None) == {"nothing": True}
    ok(looks.set_look(chat.uid, {"keep": True, "cards": "never"}, "claude"))
    assert nothing(read(chat))


def test_a_card_that_cannot_be_worked_out_costs_nothing_but_the_card(chat, monkeypatch, logs):
    def broken(*args, **more):
        raise RuntimeError("Salmon 312")
    eat(chat, 0, 900, what="Salmon")
    answer = ok(log.get_log_page(chat.uid))
    monkeypatch.setattr(read_cards.places, "followed", broken)
    assert read_cards.of(chat.uid, "get_log", answer, None) is None
    assert "A card could not be worked out" in logs.text and "Salmon" not in logs.text


def test_the_read_carries_its_card_over_the_connection_and_none_when_asked_for_none(ask):
    send = ask(cards=True)
    send("tools/call", name="write_log", arguments={"items": [food(("Oats", 900, {}))]})
    drawn, none = (send("tools/call", name="read_log", arguments=asked)["_meta"][page.KEY] for asked in ({}, {"card": False}))
    assert drawn["card"]["parts"][0]["name"] == "Today" and none == {"nothing": True}
    tools = {tool["name"]: tool.get("_meta") or {} for tool in send("tools/list")["tools"]}
    assert tools["read_log"] == tools["write_log"]


# ================================================================ the rules of the days

def test_the_average_the_count_and_the_bars_are_of_the_same_days_with_a_target_or_without(chat):
    before(chat, 4, things=[("steps", 8000)])
    for n in range(1, 8):
        chat.send(**tape("steps", 9000 if n > 1 else 5000), date=ago(n))
    one = part(chat, date=ago(1), days=7)
    assert len(graph(one)["points"]) == 7 and words(one["compared"]) == ["Average of 7 full days", "Target met on 3 of 4 days"]
    assert graph(one)["targets"] == [None] * 3 + [[8000, "reach"]] * 4


def test_a_target_that_changed_and_one_that_was_taken_away_say_until_when(chat):
    chat.settings(calorie_target_kcal=2100)
    for n in range(0, 7):
        eat(chat, n, 2000)
    since(chat, ("food", 2500, None), ("food", 2100, 3))
    held = graph(part(chat, days=7))
    assert held["targets"] == [[2500, "under"]] * 3 + [[2100, "under"]] * 4 and held["goal"]["words"] == "at most 2,100 kcal a day, 2,500 kcal to 13 Dec"
    chat.settings(calorie_target_kcal=None)
    since(chat, ("food", 2500, None), ("food", None, 3))
    held = graph(part(chat, days=7))
    assert held["targets"] == [[2500, "under"]] * 3 + [None] * 4 and held["goal"]["words"] == "at most 2,500 kcal a day to 13 Dec"
    since(chat, ("food", 2500, None), ("food", None, 5), ("food", 2100, 2))
    chat.settings(calorie_target_kcal=2100)
    held = graph(part(chat, days=7))
    assert [one and one[0] for one in held["targets"]][:4] == [2500, None, None, None] and held["targets"][-1] == [2100, "under"]


def test_nothing_eaten_is_0_and_counts_and_is_not_nothing_logged(chat):
    for n in (1, 2, 3, 4, 5):
        eat(chat, n, 2000)
    said_of(chat, 6, "nothing")
    one = part(chat, days=7)
    assert one["answer"]["value"] == pytest.approx(1666.7) and words(one["compared"])[0] == "Average of 6 full days"
    assert graph(one)["points"][0][1] == 0 and "gaps" not in graph(one)


def test_an_entry_with_no_known_figure_is_not_an_empty_day_and_the_card_is_about_what_is_known(chat):
    ok(looks.set_look(chat.uid, {"keep": True, "lead": "protein"}, "claude"))
    for n in range(1, 7):
        eat(chat, n, 2000)
    assert part(chat, days=7)["id"] == "calories"
    chat.settings(protein_target_g=100)
    for n in range(2, 7):
        eat(chat, n, 200, 60, "breakfast", "Eggs")
    held = read(chat, days=7)["parts"][0]
    assert held["id"] == "protein" and "nothing logged" not in " ".join(graph(held)["gaps"][1:])
    assert any("may not be complete" in gap for gap in graph(held)["gaps"])


def test_half_a_day_of_food_tears_no_other_bar(chat):
    before(chat, calorie_target_kcal=2300, things=[("water", 2500)])
    eat(chat, 1, 900)
    said_of(chat, 1, "part")
    chat.send(**water(2600), date=ago(1))
    one = read(chat, date=ago(1))["parts"][0]
    assert {row["name"]: row.get("torn", False) for row in one["picture"]["rows"]} == {"Calories": True, "Water": False}
    assert (one["answer"]["words"], one["note"], one["compared"]) == ("900 kcal", "Only part logged", [])


def test_a_day_that_is_not_whole_is_not_held_against_its_target_in_a_row_or_a_bar(chat):
    before(chat, calorie_target_kcal=2300)
    eat(chat, 1, 2000)
    eat(chat, 2, 900)
    said_of(chat, 2, "part")
    eat(chat, 0, 500)
    rows = {row["name"]: row for row in part(chat, days=7)["compared"] if "now" in row}
    assert rows["16 Dec"]["stands"] == "reached" and not {"target", "stands"} & {*rows["15 Dec"], *rows["17 Dec"]}
    assert rows["15 Dec"]["now"]["note"] == "Only part logged" and rows["17 Dec"]["now"]["words"] == "500 kcal so far"


def test_what_is_dated_after_today_is_today_s(chat):
    chat.settings(calorie_target_kcal=2300)
    eat(chat, 0, 900)
    chat.send(**weigh(74.2))
    with db.session_scope() as s:
        row = s.scalar(select(Weight).where(Weight.user_id == chat.uid))
        row.date = DAY + timedelta(days=1)
    assert line(read(chat), "Body weight")["figure"]["words"] == "74.2 kg"


def test_an_average_says_its_full_days_and_its_estimate_on_a_line_too(chat):
    for n in range(1, 6):
        eat(chat, n, 2000, 100, estimated=n == 5, portion="a plate")
    card = read(chat, days=7)
    assert card["parts"][0]["answer"]["note"] == "400 kcal of it estimated"
    assert (line(card, "Protein")["figure"]["words"], line(card, "Protein")["words"]) == ("100 g a day", "Average of 5 full days")


def test_a_miss_is_told_only_to_who_wants_it_told_on_a_day_and_on_a_week(chat):
    before(chat, calorie_target_kcal=2300)
    for n in range(1, 6):
        eat(chat, n, 2720)
    not_told(chat)
    day, week = read(chat, date=ago(1))["parts"][0], part(chat, days=7)
    assert (day["compared"], day["picture"]["rows"][0]["stands"]) == ([], "over") and words(week["compared"]) == ["Average of 5 full days"]


@pytest.mark.parametrize("thing, value, day, said", [("steps", 8000, 9000, "9,000 steps a day"), ("water", 2500, 2600, "2,600 ml a day"), ("sleep", 8, 7.5, "7.5 h a day")])
def test_a_figure_is_said_by_its_own_unit(chat, thing, value, day, said):
    aim(chat, thing, value)
    kind = targets.OF[thing].measured
    for n in range(1, 6):
        chat.send(**tape(kind, day), date=ago(n))
    held = read(chat, days=7)
    [one] = held["parts"]
    assert said in {words_ for words_ in texts(held)} and one


def test_what_is_never_brought_up_is_in_no_count_and_no_name(chat):
    chat.settings(calorie_target_kcal=2300)
    eat(chat, 1, 2000, 100)
    chat.send(**weigh(74.2, 1))
    limit(chat, "weight")
    assert "weight" not in " ".join(texts(read(chat, date=ago(1)))).lower()
    limit(chat, "calories")
    assert "kcal" not in " ".join(texts(read(chat, date=ago(1)) | {"days": read(chat, days=7)}))


def test_a_day_whose_only_entry_is_never_brought_up_is_not_said_to_be_empty(chat):
    chat.settings(calorie_target_kcal=2300)
    chat.send(**weigh(74.2))
    limit(chat, "weight")
    one = part(chat)
    assert one["answer"]["words"] == "2,300 kcal left" and "note" not in one


@pytest.mark.parametrize("off, limit_, reach", [(0, "reached", "reached"), (-1, "reached", "left"), (1, "over", "reached")])
def test_on_the_line_1_under_and_1_over_for_both_sides(chat, off, limit_, reach):
    before(chat, calorie_target_kcal=2000, protein_target_g=100)
    eat(chat, 1, 2000 + off, 100 + off)
    rows = {row["id"]: row["stands"] for row in read(chat, date=ago(1))["parts"][0]["picture"]["rows"]}
    assert rows == {"calories": limit_, "protein": reach}


def test_a_day_has_the_same_sums_as_the_card_after_its_last_log(chat):
    chat.settings(calorie_target_kcal=2300, protein_target_g=130)
    eat(chat, 0, 560, 20, "breakfast")
    eat(chat, 0, 920, 72, "lunch")
    logged = {row["id"]: row["day"] for row in chat.card["card"]["parts"][0]["picture"]["rows"]}
    assert {row["id"]: row["day"] for row in read(chat)["parts"][0]["picture"]["rows"]} == logged


def test_midnight_between_the_read_and_the_card_leaves_the_day_that_was_read(chat):
    eat(chat, 0, 900)
    answer = ok(log.get_log_page(chat.uid))
    chat.clock[0] += timedelta(days=1)
    [one] = read_cards.of(chat.uid, "get_log", answer, None)["card"]["parts"]
    assert (one["name"], one["answer"]["words"]) == ("17 Dec", "900 kcal")


def test_a_short_look_has_the_words_and_no_picture(chat):
    ok(looks.set_look(chat.uid, {"keep": True, "size": "short"}, "claude"))
    for n in range(0, 6):
        eat(chat, n, 2000)
    assert "picture" not in read(chat)["parts"][0] and "picture" not in part(chat, days=7) and look.STANDARD.size == "full"


def test_a_meal_dated_after_today_is_in_today_s_sum_as_in_its_meals(chat):
    chat.settings(time_zone="America/Los_Angeles", calorie_target_kcal=2300)
    eat(chat, 0, 500, meal="lunch")
    chat.clock[0] = chat.clock[0].replace(hour=18)
    chat.settings(time_zone="Asia/Tokyo")
    eat(chat, -1, 700)
    chat.settings(time_zone="America/Los_Angeles")
    card = read(chat)
    [one] = card["parts"]
    assert (one["answer"]["words"], one["picture"]["rows"][0]["day"]["value"]) == ("1,100 kcal left", 1200)
    assert [held["figure"]["value"] for held in card["lines"]] == [500, 700]


def test_midnight_between_the_read_and_the_card_leaves_the_days_as_they_were_read(chat):
    before(chat, calorie_target_kcal=2300)
    for n in range(1, 7):
        eat(chat, n, 2000)
    eat(chat, 0, 500)
    chat.clock[0] = chat.clock[0].replace(hour=23, minute=59)
    began = db.utcnow()
    week, day = (ok(log.get_log_page(chat.uid, climbs=True, **asked)) for asked in ({"days": 7}, {}))
    chat.clock[0] += timedelta(minutes=2)
    [one], [today] = (read_cards.of(chat.uid, "get_log", answer, began)["card"]["parts"] for answer in (week, day))
    assert (one["answer"]["words"], words(one["compared"])) == ("2,000 kcal a day", ["Average of 6 full days", "Target met on 6 of 6 days"])
    assert graph(one)["going"] is True and graph(one)["names"][-1] == "Today" and (today["name"], today["answer"]["words"]) == ("Today", "1,800 kcal left")


def test_what_adds_up_is_all_of_its_day_with_no_target_too(chat):
    for ml in (500, 300):
        chat.send(**water(ml))
        ok(chat.said)
    assert part(chat)["answer"]["words"] == "800 ml"
    eat(chat, 0, 900)
    assert line(read(chat), "Water")["figure"]["words"] == "800 ml"


def test_2_readings_of_a_day_are_in_the_order_they_were_taken(chat):
    eat(chat, 1, 1800)
    for hour, kg in (("18", 74.6), ("07", 74.2)):
        entry = weigh(kg, 1)
        entry["details"].update(mode="reading", occurred_at=f"{ago(1)}T{hour}:00:00Z")
        chat.send(**entry)
        ok(chat.said)
    held = line(read(chat, days=7), "Body weight")
    assert (held["figure"]["words"], held["was"]["words"]) == ("74.6 kg", "74.2 kg")


def test_what_adds_up_is_never_read_off_as_where_it_was_and_where_it_is(chat):
    for n in (3, 2, 1):
        eat(chat, n, 1800, 90)
        for ml in (500, 300):
            chat.send(**water(ml), date=ago(n))
            ok(chat.said)
    card = read(chat, days=7)
    assert [(held["name"], held.get("figure"), held.get("was"), held["words"]) for held in card["lines"]] == [("Water", None, None, "3 of 7 days logged")]


def test_food_has_its_line_beside_something_else_of_the_same_days(chat):
    before(chat, things=[("water", 2000)])
    ok(looks.set_look(chat.uid, {"keep": True, "lead": "water"}, "claude"))
    for n in range(1, 6):
        chat.send(**water(1800), date=ago(n))
        eat(chat, n, 900)
        if n > 2:
            said_of(chat, n, "part")
    card = read(chat, days=7)
    assert card["parts"][0]["id"] == "water" and [(held["name"], held["words"]) for held in card["lines"]] == [("Calories", "5 of 7 days logged")]


def test_a_day_said_to_be_trained_is_a_workout_as_in_every_other_count(chat):
    chat.send(**chat.lifts("Bench Press", 80, n=3))
    for n in (3, 1):
        chat.send(kind="day", date=ago(n), details={"about": "training", "state": "trained"})
        ok(chat.said)
    one = part(chat, days=7)
    assert (one["answer"]["words"], one["note"]) == ("2", "14 and 16 Dec")


def test_an_average_is_said_by_the_step_of_its_quantity_and_rounded_once(chat):
    before(chat, things=[("sleep", 8)])
    for n in range(1, 12):
        eat(chat, n, 1801 if n < 6 else 1800)  # 1,800.45 a day
        if n < 5:
            chat.send(**tape("sleep_hours", 7.25), date=ago(n))
            ok(chat.said)
    card = read(chat, date=ago(1), days=14)
    assert card["parts"][0]["answer"]["words"] == "1,800 kcal a day"
    assert (line(card, "Sleep")["figure"]["words"], line(card, "Sleep")["figure"]["value"]) == ("7.25 h a day", 7.25)


@pytest.mark.parametrize("asked_", [{}, {"days": 7}])
def test_what_a_look_leaves_out_has_no_line_either(chat, asked_):
    before(chat, things=[("water", 2000)])
    ok(looks.set_look(chat.uid, {"keep": True, "hide": ["water"]}, "claude"))
    eat(chat, 0, 1800)
    chat.send(**water(500))
    ok(chat.said)
    card = read(chat, **asked_)
    assert card["parts"] and not [text for text in texts(card) if "water" in text.lower() or " ml" in text]


def test_a_day_said_to_be_all_with_no_food_names_no_figure_that_is_never_brought_up(chat):
    said_of(chat, 1, "all")
    assert "calories are not known" in " ".join(texts(read(chat, date=ago(1))))
    limit(chat, "calories")
    held = read(chat, date=ago(1))
    assert not nothing(held) and "calories" not in " ".join(texts(held)).lower()


def test_a_day_with_a_food_of_no_known_figure_is_torn_and_not_held_against_its_target(chat):
    before(chat, protein_target_g=130)
    ok(looks.set_look(chat.uid, {"keep": True, "lead": "protein"}, "claude"))
    eat(chat, 1, 500, 40, "lunch")
    eat(chat, 1, 700)
    one = part(chat, date=ago(1))
    rows = {row["id"]: row.get("torn", False) for row in one["picture"]["rows"]}
    assert rows == {"protein": True, "calories": False} and (one["answer"]["words"], one["answer"]["note"], one["compared"]) == ("40 g protein", "1 of 2 not known", [])


@pytest.mark.parametrize("n", [0, 1], ids=["today", "a past day"])
@pytest.mark.parametrize("lead, said", [("calories", "900 kcal"), ("protein", "41 g protein"), ("water", "1,700 ml water"), ("steps", "6,200 steps")])
def test_what_stands_large_on_a_day_names_its_thing_unless_its_unit_does(chat, lead, said, n):
    """Today that is over for food has its sum large, and one that goes on has what is left of it, which was named so before."""
    before(chat, calorie_target_kcal=2300, protein_target_g=130, things=[("water", 2000), ("steps", 8000)])
    ok(looks.set_look(chat.uid, {"keep": True, "lead": lead}, "claude"))
    eat(chat, n, 900, 41)
    for sent in (water(1700), tape("steps", 6200)):
        chat.send(**sent, date=ago(n))
        ok(chat.said)
    if not n:
        said_of(chat, 0, "all")
    one = part(chat, date=ago(n))
    open_ = {"water": "300 ml water left", "steps": "1,800 steps left"}
    assert one["answer"]["words"] == (said if n else open_.get(lead, said)) and one["picture"]["rows"][0]["id"] == lead
    assert len(one["picture"]["rows"]) == 4  # each has a target to stand against, so none only repeats the answer


@pytest.mark.parametrize("n", [0, 1], ids=["today", "a past day"])
def test_a_row_that_only_repeats_the_answer_is_not_there(chat, n):
    eat(chat, n, 650)
    one = part(chat, date=ago(n))
    assert one["answer"]["words"] == "650 kcal" and "picture" not in one
    eat(chat, n, 250, 41, "lunch")
    ok(looks.set_look(chat.uid, {"keep": True, "lead": "protein"}, "claude"))
    card = read(chat, date=ago(n))
    [one] = card["parts"]
    assert one["answer"]["words"] == "41 g protein" and [(row["name"], row["day"]["words"]) for row in one["picture"]["rows"]] == [("Calories", "900 kcal")]
    assert [held["name"] for held in card["lines"]] == ["Lunch", "Dinner"]


def test_today_with_part_of_its_food_logged_says_so(chat):
    chat.settings(calorie_target_kcal=2300)
    eat(chat, 0, 500)
    assert "note" not in part(chat)
    said_of(chat, 0, "part")
    one = part(chat)
    assert (one["name"], one["note"]) == ("Today", "Only part logged") and one["picture"]["rows"][0]["torn"] is True
    assert part(chat, days=7)["compared"][0]["now"]["note"] == "Only part logged"


@pytest.mark.parametrize("more, said", [(700, "About 1,100 kcal left"), (2000, "About 200 kcal over")], ids=["under its limit", "over it"])
def test_a_day_logged_in_part_is_said_the_same_after_a_log_and_on_a_read(chat, more, said):
    """What the person said of a day goes with the day, and not with the card. Water, of which nothing was said, is as it was."""
    before(chat, calorie_target_kcal=2300, protein_target_g=130, things=[("water", 2000)])
    eat(chat, 0, 500, 32, "breakfast")
    said_of(chat, 0, "part")
    chat.send(items=[food(("Rice and fish", more, {"protein_g": 20, "macros_estimated": False}), meal="lunch"), water(500)])
    ok(chat.said)
    logged, one = chat.card["card"]["parts"][0], part(chat)
    assert words(logged["next"])[0] == f"{said} today" and (one["answer"]["words"], one["note"]) == (said, "Only part logged")
    torn = lambda card: {row["id"]: row.get("torn", False) for row in card["picture"]["rows"]}  # noqa: E731
    assert torn(logged) == torn(one) == {"calories": True, "protein": True, "water": False}
    left = lambda card: {row["id"]: row["left"]["words"] for row in card["picture"]["rows"]}  # noqa: E731
    assert left(logged) == left(one) == {"calories": f"about {1800 - more if more < 1800 else 200:,} kcal", "protein": "about 78 g", "water": "1,500 ml"}


def test_a_number_that_was_reached_on_a_day_logged_in_part_is_reached(chat):
    before(chat, protein_target_g=30)
    ok(looks.set_look(chat.uid, {"keep": True, "lead": "protein"}, "claude"))
    eat(chat, 0, 500, 32)
    said_of(chat, 0, "part")
    one = part(chat)
    assert one["answer"]["words"] == "Protein target reached" and one["picture"]["rows"][0]["torn"] is True


@pytest.mark.parametrize("state, torn", [("part", [6]), ("all", None), (None, None)], ids=["in part", "all of it", "nothing said"])
def test_a_week_tears_a_today_logged_in_part_and_counts_it(chat, state, torn):
    before(chat, calorie_target_kcal=2300)
    for n in range(7):
        eat(chat, n, 2000 if n else 500)
    if state:
        said_of(chat, 0, state)
    for held in (graph(part(chat, days=7)), drawn_of(chat, "calories", "1w")):
        assert held["points"][-1][1] == 500 and held.get("torn") == torn and held.get("gaps") == (["1 day may not be complete"] if torn else None)
        assert held.get("going", False) is (state != "all")


def test_a_day_of_nothing_eaten_says_so_beside_the_bar_of_something_else(chat):
    before(chat, things=[("water", 2000)])
    chat.send(**water(500), date=ago(1))
    said_of(chat, 1, "nothing")
    card = read(chat, date=ago(1))
    assert [row["id"] for row in card["parts"][0]["picture"]["rows"]] == ["water"] and "nothing eaten" in " ".join(texts(card)).lower()


def test_today_with_nothing_in_it_leads_with_what_the_person_put_first(chat):
    chat.settings(calorie_target_kcal=2300, protein_target_g=130)
    ok(looks.set_look(chat.uid, {"keep": True, "lead": "protein"}, "claude"))
    one = part(chat)
    assert (one["answer"]["words"], words(one["compared"])) == ("130 g protein left", ["2,300 kcal left"])


# ================================================================ the same signs on a line of get_figures

def asked(chat, **more):
    """The line of calories that get_figures draws, with no question handed over."""
    card = question_card.of(chat.uid, call(chat.client, chat.token, "get_figures", show=["calories"], **more), None, ["calories"], None)["card"]
    assert not faults(json.loads(json.dumps(card)), DAY), card
    return graph(card["parts"][0])


def test_a_month_has_each_day_s_own_target_and_a_torn_mark_for_a_day_that_is_not_whole(chat):
    chat.settings(calorie_target_kcal=2300)
    for n in range(0, 28):
        eat(chat, n, 900 if n == 9 else 2000)
    said_of(chat, 9, "part")
    since(chat, ("food", 2500, None), ("food", 2300, 13))
    held = asked(chat, over="4w")
    at = [point[0] for point in held["points"]]
    assert held["torn"] == [at.index(ago(9))] and held["points"][at.index(ago(9))][1] == 900 and "names" not in held
    assert [aim for aim, _ in held["targets"]] == [2500] * at.index(ago(13)) + [2300] * (len(at) - at.index(ago(13)))
    assert held["goal"] == {"name": "Target", "number": 2300, "words": "at most 2,300 kcal a day, 2,500 kcal to 3 Dec"}


def test_a_month_with_no_target_has_none_of_its_signs_and_one_taken_away_says_until_when(chat):
    for n in range(0, 28):
        eat(chat, n, 2000)
    assert not {"targets", "goal"} & {*asked(chat, over="4w")}
    since(chat, ("food", 2300, None), ("food", None, 3))
    held = asked(chat, over="4w")
    assert held["goal"]["words"] == "at most 2,300 kcal a day to 13 Dec" and held["targets"][-1] is None


def test_a_line_by_the_week_has_no_sign_of_a_day(chat):
    chat.settings(calorie_target_kcal=2300)
    for n in range(0, 140, 2):
        eat(chat, n, 2000)
    held = asked(chat, over="all")
    assert held["each"] != "day" and not {"targets", "torn", "going", "names"} & {*held}


def drawn_of(chat, thing, over):
    """The line of a thing that get_figures draws."""
    card = question_card.of(chat.uid, ok(call(chat.client, chat.token, "get_figures", show=[thing], over=over)), None, [thing], None)["card"]
    assert not faults(json.loads(json.dumps(card)), DAY), card
    return graph(card["parts"][0])


def test_only_a_sum_that_can_still_grow_goes_on(chat):
    before(chat, calorie_target_kcal=2300, things=[("sleep", 8)])
    for n in range(8):
        eat(chat, n, 1800)
        chat.send(**tape("sleep_hours", 7.5), date=ago(n))
        ok(chat.said)
    assert drawn_of(chat, "calories", "4w")["going"] is True and "going" not in drawn_of(chat, "sleep", "4w")
    said_of(chat, 0, "all")
    held = drawn_of(chat, "calories", "4w")
    assert held["points"][-1][:2] == [ago(0), 1800] and "going" not in held


@pytest.mark.parametrize("apart, kcal", [(12, 900), (2, 0)], ids=["far from any other day", "with 0 kcal"])
def test_a_day_logged_in_part_is_drawn_wherever_it_stands_and_whatever_it_came_to(chat, apart, kcal):
    before(chat, calorie_target_kcal=2300)
    for n in (1, 2, 3, 3 + apart, 4 + apart, 5 + apart):
        eat(chat, n, 1800)
    middle = 3 + apart // 2
    eat(chat, middle, kcal)
    said_of(chat, middle, "part")
    held = drawn_of(chat, "calories", "4w")
    at = [point[0] for point in held["points"]].index(ago(middle))
    assert held["points"][at][1:3] == [kcal, f"{kcal} kcal"] and held["torn"] == [at]


def test_a_week_of_figures_keeps_its_7_places(chat):
    before(chat, calorie_target_kcal=2300)
    for n in range(1, 6):
        eat(chat, n, 2000)
    held = drawn_of(chat, "calories", "1w")
    assert held["names"] == ["Fri", "Sat", "Sun", "Mon", "Tue", "Wed", "Today"] and [point[1] for point in held["points"]] == [None, *[2000] * 5, None]
    assert held["going"] is True and held["gaps"] == ["1 day has nothing logged"]  # today is open until it is over, and is not counted


THINGS = {"calories": lambda chat, n: eat(chat, n, 2000), "steps": lambda chat, n: chat.send(**tape("steps", 7000), date=ago(n)),
          "water": lambda chat, n: chat.send(**water(1500), date=ago(n)), "sleep": lambda chat, n: chat.send(**tape("sleep_hours", 7.5), date=ago(n))}


@pytest.mark.parametrize("aimed", [True, False], ids=["with a target", "with none"])
@pytest.mark.parametrize("thing", THINGS)
def test_today_with_nothing_logged_is_open_and_not_counted_as_missed(chat, thing, aimed):
    if aimed:
        before(chat, calorie_target_kcal=2300, things=[("steps", 8000), ("water", 2000), ("sleep", 8)])
    for n in (6, 5, 4, 2, 1):
        THINGS[thing](chat, n)
        ok(chat.said)
    held_by_a_read = [graph(part(chat, days=7))] if thing == "calories" or aimed and thing != "sleep" else []  # else that card is words alone
    for held in (*held_by_a_read, drawn_of(chat, thing, "1w")):
        assert held["points"][-1][:2] == [ago(0), None] and held["going"] is True and held["gaps"] == ["1 day has nothing logged"]
        assert held["names"][-1] == "Today" and ("targets" in held) is aimed


@pytest.mark.parametrize("thing, open_", [("calories", False), ("water", True)])
def test_today_is_over_for_what_the_person_said_it_of_and_for_nothing_else(chat, thing, open_):
    """All of its food is logged, and none is: today is then a day with nothing logged like any other. Water goes on."""
    before(chat, calorie_target_kcal=2300, things=[("water", 2000)])
    for n in range(1, 7):
        THINGS[thing](chat, n)
    said_of(chat, 0, "all")
    for held in (graph(part(chat, days=7)), drawn_of(chat, thing, "1w")):
        assert held["points"][-1][1] is None and ("going" in held, "gaps" in held) == (open_, not open_)


def test_an_entry_of_today_with_no_known_figure_is_still_said(chat):
    before(chat, protein_target_g=130)
    ok(looks.set_look(chat.uid, {"keep": True, "lead": "protein"}, "claude"))
    for n in range(1, 7):
        eat(chat, n, 2000, 120)
    eat(chat, 0, 500)
    held = graph(part(chat, days=7))
    assert held["points"][-1][1] is None and held["going"] is True and held["gaps"] == ["1 day may not be complete"]


def test_the_large_figure_of_bars_says_its_day(chat):
    """The last day that is whole, or today while it goes on. Bars of weeks say which days, and a line has its last day at its end."""
    before(chat, calorie_target_kcal=2300)
    note = lambda thing, over: question_card.of(  # noqa: E731
        chat.uid, ok(call(chat.client, chat.token, "get_figures", show=[thing], over=over)), None, [thing], None)["card"]["parts"][0].get("note")
    for n in range(2, 9):
        eat(chat, n, 2000)
        chat.send(**weigh(80 + n / 10, n=n))
    eat(chat, 1, 900)
    said_of(chat, 1, "part")
    assert [note("calories", over) for over in ("1w", "4w")] == ["15 Dec"] * 2 and note("weight", "4w") is None
    eat(chat, 0, 500)
    assert note("calories", "1w") == "Today so far"


def test_a_line_goes_on_to_a_day_logged_in_part_at_its_end(chat):
    before(chat, calorie_target_kcal=2300)
    for n in range(2, 9):
        eat(chat, n, 2000)
    eat(chat, 1, 900)
    said_of(chat, 1, "part")
    for held in (drawn_of(chat, "calories", "4w"), graph(part(chat, days=14))):
        assert held["points"][-1][:2] == [ago(1), 900] and held["torn"] == [7] and held["gaps"] == ["1 day may not be complete"]


# ================================================================ midnight, on the card of every answer

@pytest.mark.parametrize("function, sent, says", [
    ("log", {"items": [food(("Rice", 500, {"protein_g": 20}))]}, "1,800 kcal left today"), ("log", {"items": [water(500), weigh(74.2)]}, "1,500 ml water left today"),
    ("log", {"items": [run(3, 20), rest(0)]}, "3 km in 20:00"), ("edit_entry", {"kind": "food", "details": {"kcal": 900}}, "1,400 kcal left today"),
    ("set_look", {"lead": "protein"}, "Example")])
def test_midnight_between_a_log_and_its_card_leaves_the_card_as_the_answer_was(chat, function, sent, says):
    before(chat, calorie_target_kcal=2300, things=[("water", 2000)])
    chat.clock[0] = chat.clock[0].replace(hour=23, minute=50)
    if function == "edit_entry":
        chat.send(**food(("Rice", 500, {})))
        sent = {**sent, "entry_id": chat.said["ids"][0], "revision": 1}
    began = db.utcnow()
    answer = ok(call(chat.client, chat.token, function, **sent))
    made = cards.example if function == "set_look" else cards.of
    drawn = made(chat.uid, function, answer, began)
    assert says in " ".join(texts(drawn["card"]))
    chat.clock[0] += timedelta(minutes=20)
    assert made(chat.uid, function, answer, began) == drawn


@pytest.mark.parametrize("show, over", [("calories", "1w"), ("calories", "4w"), ("water", "1w"), ("weight", "4w")])
def test_midnight_between_an_answer_of_figures_and_its_card_leaves_the_card_as_the_answer_was(chat, show, over):
    before(chat, calorie_target_kcal=2300, things=[("water", 2000)])
    for n in range(8):
        eat(chat, n, 500 if n == 0 else 2000)
        for sent in (water(500 if n == 0 else 2100), weigh(75 - n / 10)):
            chat.send(**sent | {"date": ago(n)})
            ok(chat.said)
    chat.clock[0] = chat.clock[0].replace(hour=23, minute=50)
    began = db.utcnow()
    answer = ok(call(chat.client, chat.token, "get_figures", show=[show], over=over))
    drawn = question_card.of(chat.uid, answer, None, [show], began=began)
    assert "17 Dec" in " ".join(texts(drawn["card"]))
    chat.clock[0] += timedelta(minutes=20)
    assert question_card.of(chat.uid, answer, None, [show], began=began) == drawn


def test_the_card_of_every_answer_has_the_day_its_call_began_on(ask, switched, monkeypatch):  # noqa: F811
    seen = {}

    def at_midnight(made):
        def twice(account, function, *more):
            there, switched[1][0] = switched[1][0], switched[1][0].replace(hour=23, minute=59)
            more = (more[0], switched[1][0])
            before_it = made(account, function, *more)
            switched[1][0] += timedelta(minutes=2)
            seen[function], switched[1][0] = (before_it, made(account, function, *more)), there
            return before_it
        return twice
    monkeypatch.setattr(mcp_server, "CARDS", {name: (at_midnight(made), *more) for name, (made, *more) in mcp_server.CARDS.items()})
    send = ask(cards=True)

    def sent(name, /, **what):
        answer = send("tools/call", name=name, arguments=what)
        assert not answer.get("isError") and "error" not in answer["structuredContent"], answer
        return answer["structuredContent"]
    sent("update_settings", calorie_target_kcal=2300)
    for n in (20, 13, 6, 0):
        eaten = sent("write_log", items=[food(("Rice", 500, {}), n=n), weigh(80 - n / 10) | {"date": ago(n)},
                                         {"kind": "lifts", "date": ago(n), "parts": [{"movement": "Back Squat", "weight_kg": 100 - n, "reps": 5}] * 3}])
    sent("edit_entry", kind="food", entry_id=eaten["results"][0]["ids"][0], revision=1, details={"kcal": 600})
    sent("set_goal", kind="bodyweight", target_value=75, target_date=ago(-30), weight_unit="kg")
    sent("save_routine", name="Legs", lifts=[{"exercise": "Back Squat", "sets": 3, "reps": 5}])
    sent("set_look", lead="protein")
    sent("read_log", days=1)
    sent("get_figures", show=["calories", "weight", "goals"], over="1w")
    assert seen.keys() == mcp_server.CARDS.keys() and all("card" in one for one, _ in seen.values())
    assert [name for name, (one, other) in seen.items() if one != other] == []


# ================================================================ how often the target was met, however few the days

def test_on_how_many_days_the_target_was_met_is_said_with_too_few_for_an_average_too(chat):
    before(chat, calorie_target_kcal=2200)
    for n, kcal in ((3, 2131), (2, 2244), (1, 2657), (0, 1200)):
        eat(chat, n, kcal)
    one = part(chat, days=4)
    assert (one["name"], one["answer"]["words"]) == ("Calories, 14 to 17 Dec", "4 days logged")
    assert one["compared"][0] == {"kind": "target", "words": "Target met on 1 of 3 days"}
    assert [(row["name"], row["now"]["words"]) for row in one["compared"][1:]] == [
        ("14 Dec", "2,131 kcal"), ("15 Dec", "2,244 kcal"), ("16 Dec", "2,657 kcal"), ("17 Dec", "1,200 kcal so far")]
    assert words(one["next"]) == ["An average needs 4 full days, 3 so far"]


def test_1_day_of_several_is_its_own_row_and_no_count(chat):
    before(chat, calorie_target_kcal=2200)
    eat(chat, 1, 2000)
    one = part(chat, days=7)
    assert one["answer"]["words"] == "1 of 7 days logged" and [row["name"] for row in one["compared"]] == ["16 Dec"]


def test_days_with_no_target_and_a_miss_that_is_not_to_be_told_have_no_count(chat):
    for n in (2, 1):
        eat(chat, n, 2720)
    assert "target" not in [row.get("kind") for row in part(chat, days=7)["compared"]]
    before(chat, calorie_target_kcal=2200)
    not_told(chat)
    assert "target" not in [row.get("kind") for row in part(chat, days=7)["compared"]]


# ================================================================ a day that lands on its target

@pytest.mark.parametrize("thing, side, value, eaten, off, says", [
    ("calories", "or less", 2300, (2300, 41), 1, "On the target that day"), ("fat", "or less", 70, (900, 41), 1, "Fat on the target that day"),
    ("calories", "or less", 2300, (2300, 41), 0, "On the target"), ("protein", "or more", 130, (900, 130), 1, "Protein target reached")],
    ids=["a past day", "a thing its unit does not name", "today", "a target to reach"])
def test_a_day_on_its_target_is_said_to_be_on_it_and_never_as_0(chat, thing, side, value, eaten, off, says):
    ok(looks.set_look(chat.uid, {"keep": True, "lead": thing}, "claude"))
    chat.clock[0] -= timedelta(days=30)
    with db.session_scope() as s:
        targets.put(s, s.get(User, chat.uid), look.figure_of(thing), value, "web", side)
    chat.clock[0] += timedelta(days=30)
    eat(chat, off, *eaten, fat_g=70)
    card = read(chat, date=ago(off))
    assert says in texts(card["parts"][0])
    assert not [said for said in texts(card) if said.startswith("0 ") and {"left", "under", "over"} & {*said.split()}]
