"""A question's card by its places (docs/contracts/card-says.md): what a person never wants brought up is in no place of a card, a line
stops where the record does, and the change it says is the answer's own. Each rule was first held on the fields the card had before its
places. The data is made up and goes through the MCP endpoint, with no network and a frozen clock."""
import dataclasses
import json
from datetime import date, timedelta

import pytest

from app import cards as page
from app import config, formatting
from app.cards import KEY
from app.services import by_name, cards, question_card, read_cards, subjects
from tests.card_shape import faults
from tests.conftest import rpc
from tests.test_by_name import OF, ask, changed, goal, held, never, notes_of, passes, site, told  # noqa: F401 - fixtures
from tests.test_cards import ago, call, chat, food, run, tape, texts, weigh  # noqa: F401 - fixtures
from tests.test_read_cards import before, eat, part as read_part
from tests.test_rebirth_memory import switched  # noqa: F401 - fixture
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

TODAY = date.fromisoformat(ago(0))
BENCH = "Bench Press"


def placed(sent, today=TODAY):
    """The card by its places, of what goes beside an answer, held to the shape."""
    card = sent.get("card", sent)
    assert not faults(json.loads(json.dumps(card)), today)
    return card


def asked(chat, *show, **more):  # noqa: F811
    """(the answer, its card by its places), as a chat app gets them."""
    out, sent = ask(chat, *show, **more)
    return out, placed(sent)


def names(card):
    """What a card is of: its parts, and what stands in a row of one or in a line."""
    return [] if card == cards.NOTHING else [*(part["name"] for part in card["parts"]), *(row["name"] for part in card["parts"] for row in part["compared"] if "name" in row),
                                             *(line["name"] for line in card["lines"])]


def seen(card):
    """All that a person can read or hear on a card, and the names a button of it sends: every place but the address of their own page,
    which no limit rules."""
    return json.dumps({key: value for key, value in card.items() if key != "view"}, ensure_ascii=False)


# ================================================================ a figure they never want brought up: an ask by name, and a tap

@pytest.mark.parametrize("figure", OF)
def test_asked_for_by_name_it_is_on_the_card_and_a_tap_on_that_card_keeps_it(held, figure):  # noqa: F811
    name, question, words = OF[figure]
    never(held, figure)
    _, card = asked(held, name, question=question)
    assert [part["id"] for part in card["parts"]] == [name]
    for over in ("12w", "1y"):  # and again on the card that comes
        out, card = asked(held, card["ask"]["show"][0], over=over)
        [part] = card["parts"]
        assert part["id"] == name and part["answer"]["words"] in told(out) and words.strip() in part["answer"]["words"]
        assert over == "1y" or part["picture"]["kind"] == "line"  # by the week 3 weeks of weigh-ins are too few points


@pytest.mark.parametrize("figure", OF)
def test_a_tap_on_any_other_card_never_brings_it_back(held, figure):  # noqa: F811
    name, _, words = OF[figure]
    alone, beside = asked(held, name)[1], asked(held, name, "run")[1]
    assert words in seen(alone) and len(beside["parts"]) == 2
    never(held, figure)
    assert asked(held, *alone["ask"]["show"], over="1y")[1] == cards.NOTHING
    _, card = asked(held, *beside["ask"]["show"], over="1y")
    assert names(card) == ["Running"] and words not in seen(card)


@pytest.mark.parametrize("figure, name, other", [("sleep", "run by sleep", "Running"), ("weight", "food by weight", "Food"), ("calories", "weight by food", "Weight")])
def test_a_comparison_with_it_is_held_back_whole(held, figure, name, other):  # noqa: F811
    title = asked(held, name)[1]["title"]
    never(held, figure)
    assert asked(held, name)[1] == cards.NOTHING
    _, card = asked(held, name, other)
    assert " by " in title and names(card) == [other] and title not in seen(card)


@pytest.mark.parametrize("figure, sent, words", [
    ("weight", "food by weight under 80", ("80 kg", "under-80")),
    ("sleep", {"area": "measurements", "fields": ["value"], "filters": {"kind": "sleep_hours"}}, ("6.1", "6.3")),
    ("calories", {"area": "food", "fields": ["date", "kcal"]}, ("kcal", "501"))])
def test_a_side_with_a_number_and_a_question_of_its_own_are_held_back_too(held, figure, sent, words):  # noqa: F811
    never(held, figure)
    _, card = asked(held, sent, "run")
    assert names(card) == ["Running"] and not any(word in seen(card) for word in words)


def test_a_food_s_row_leaves_out_what_is_held_back_and_no_more(held):  # noqa: F811
    show = f"food {ago(1)}"
    assert "protein 10 g" in seen(asked(held, show, "run")[1])
    never(held, "calories", text="Never bring up protein", unsaid=["protein"])
    _, card = asked(held, show, "run")
    assert "rotein" not in seen(card) and "Rice, 501 kcal" in seen(card)


def test_words_that_keep_it_out_win_over_a_pass(held):  # noqa: F811
    never(held, "weight")
    show = asked(held, "weight", question="Show me my weight")[1]["ask"]["show"]
    _, card = asked(held, *show, "run", question="How am I doing without my weight?")
    assert names(card) == ["Running"] and "80." not in seen(card) and not passes(card)


def test_the_weight_on_the_bar_of_a_lift_of_their_own_is_no_body_weight(held):  # noqa: F811
    held.send(kind="lifts", details={"own": {"name": "Zorp Press", "is": "Leg Press"}}, parts=[{"movement": "Zorp Press", "weight_kg": 100, "reps": 8}])
    never(held, "weight")
    _, card = asked(held, "weight", "run", question="What weight did I use for Zorp Press?")
    assert names(card) == ["Running"] and "80." not in seen(card)


def test_a_pass_in_a_list_sent_as_text_is_read(held):  # noqa: F811
    never(held, "weight")
    show = asked(held, "weight", question="Show me my weight")[1]["ask"]["show"]
    sent = {"name": "get_figures", "arguments": {"show": json.dumps(show), "over": "4w"}}
    out = rpc(held.client, "tools/call", sent, token=held.token).json()["result"]
    assert [part["answer"]["words"] for part in placed(out["_meta"][KEY])["parts"]] == ["80.1 kg"]


@pytest.mark.parametrize("question, given", [
    ("Show my weight without calories", True), ("Why is my weight not going down?", True), ("How am I doing without my weight?", False),
    ("Leave my weight out. How am I doing?", False), ("Keep my weight private. How is my running?", False),
    ("Not my weight, how is my running?", False), ("How is my running, without calories, weight or sleep?", False)])
def test_what_keeps_a_figure_out_is_said_before_it(held, question, given):  # noqa: F811
    never(held, "weight")
    _, card = asked(held, "weight", "run", question=question)
    assert names(card) == (["Weight", "Running"] if given else ["Running"]) and ("80." in seen(card)) == given


def test_what_an_assistant_adds_to_a_question_is_in_no_place_of_the_card(held):  # noqa: F811
    never(held, "weight")
    for question in ("How am I doing?", "How is my running, without my weight?"):
        _, card = asked(held, "weight", "run", question=question)
        assert names(card) == ["Running"] and card["ask"]["show"] == ["activity:run"]
        assert "eight" not in seen(card) and "80." not in seen(card)
    _, card = asked(held, "weight", "run", "sleep", question="How am I doing?")  # several things have a title of their own
    assert names(card) == ["Running", "Sleep"] and card["title"] and "eight" not in seen(card)


def test_a_goal_about_it_is_in_no_place_either(held):  # noqa: F811
    goal(held, kind="bodyweight", target_value=75, target_date="2027-06-30")
    assert "75 kg" in seen(asked(held, "goals", question="How am I doing?")[1])
    never(held, "weight")
    for show in (["goals", "run"], ["goals", "run", "sleep"], ["trends"], ["trends", "goals"]):
        _, card = asked(held, *show, question="How am I doing?")
        assert names(card) and "eight" not in seen(card) and "75" not in seen(card), show
    assert asked(held, "goals", question="How am I doing?")[1] == cards.NOTHING


# ---------------------------------------------------------------- the pass

def test_a_card_has_a_pass_only_for_what_a_limit_holds_back_and_the_person_asked_for(held):  # noqa: F811
    assert not passes(asked(held, "weight", question="Show me my weight")[1])  # no limit
    never(held, "weight")
    assert not passes(asked(held, "run", question="How is my running?")[1])
    assert len(passes(asked(held, "weight", question="Show me my weight")[1])) == 1


def test_a_thing_added_to_that_card_leaves_the_pass_as_it_was(held):  # noqa: F811
    never(held, "weight")
    never(held, "calories")
    show = asked(held, "weight", question="Show me my weight")[1]["ask"]["show"]
    _, more = asked(held, *show, "run", over="1y")
    assert names(more) == ["Weight", "Running"] and more["ask"]["show"] == [*show, "activity:run"]
    _, more = asked(held, *show, "food", "run", over="1y")  # a pass is for its own figure alone
    assert names(more) == ["Weight", "Running"] and "kcal" not in seen(more)


def test_a_pass_ends_with_the_limit_it_was_given_under(held):  # noqa: F811
    first = never(held, "weight")
    show = asked(held, "weight", question="Show me my weight")[1]["ask"]["show"]
    never(held, "calories")
    assert names(asked(held, *show, over="1y")[1]) == ["Weight"]  # another limit is not this one's
    changed(held, first, text="Never, ever bring up my weight")
    assert asked(held, *show, over="1y")[1] == cards.NOTHING


def test_a_limit_said_again_ends_it_too(held):  # noqa: F811
    never(held, "weight")
    show = asked(held, "weight", question="Show me my weight")[1]["ask"]["show"]
    never(held, "weight", text="I said no weight")
    assert asked(held, *show, over="1y")[1] == cards.NOTHING


def test_a_pass_of_one_figure_is_none_of_another_that_the_same_limit_holds_back(held):  # noqa: F811
    never(held, "weight", unsaid=["weight", "calories"])
    [show] = asked(held, "weight", question="Show me my weight")[1]["ask"]["show"]
    turned = show.replace("asked~weight", "asked~food")
    assert by_name.given(held.uid, notes_of(held), show=show) == {"weight"} and turned != show
    _, card = asked(held, turned, "food", "run", over="1y")
    assert names(card) == ["Running"] and "kcal" not in seen(card) and "80." not in seen(card)


def test_with_no_key_the_ask_itself_still_has_its_card_and_no_pass(held, monkeypatch):  # noqa: F811
    never(held, "weight")
    none = dataclasses.replace(config.get_settings(), session_secret=None, workos_api_key=None)
    monkeypatch.setattr(by_name, "get_settings", lambda: none)
    _, card = asked(held, "weight", question="Show me my weight")
    assert names(card) == ["Weight"] and card["ask"]["show"] == ["weight"]


# ---------------------------------------------------------------- every place a word can stand in

NEVER = {"weight": ("weight", ("80.", "81.", "82 kg", "75 kg")), "calories": ("food", ("kcal",)), "sleep": ("sleep", (" hours",)), "protein": ("protein", ("10 g",))}


@pytest.mark.parametrize("figure", NEVER)
def test_what_they_never_want_brought_up_is_in_no_place_of_any_question_s_card(held, figure):  # noqa: F811
    """By its name and by its figures, whatever is asked, on every part, row, line and label, and in the title and the names a button sends."""
    key, figures = NEVER[figure]
    for n in (16, 9, 3, 1):
        held.send(items=[held.lifts(BENCH, 60 - n, n=n), held.lifts("Back Squat", 100 - n, n=n)])
    held.settings(calorie_target_kcal=1900, protein_target_g=120)
    goal(held, kind="bodyweight", target_value=75, target_date="2027-06-30")
    goal(held, kind="lift", exercise=BENCH, target_value=90, target_date="2027-06-30")
    before = asked(held, "food", "goals")[1]["ask"]["show"]  # a card made before the limit, and what a button of it still sends
    never(held, "calories" if figure == "protein" else figure, unsaid=[figure])
    for show in (["trends"], ["trends", "goals"], ["goals"], ["food", "goals"], ["goals", "run"], [BENCH, "food", "weight", "sleep"], ["protein", "run"], ["workouts", "cardio"],
                 ["muscles", BENCH], [f"day {ago(1)}"], [f"food {ago(1)}", "run"], ["run by weight", "run by sleep", "run by food", "run"], ["closed goals", "run"], before):
        _, card = asked(held, *show, question="How am I doing?")
        if card == cards.NOTHING:
            continue
        said = texts({name: value for name, value in card.items() if name not in ("view", "ask")})
        assert not [text for text in said if subjects.quiet(text.replace("-", " "), {key}) or any(one in text for one in figures)], show
        assert not [name for name in card["ask"]["show"] if key in name], show


def test_what_changed_when_a_lift_stopped_leaves_out_what_is_not_to_be_brought_up(chat):  # noqa: F811
    for n in range(150, 0, -5):
        for on in (n, n - 1):
            chat.send(**food(("Rice", 2400 if n > 40 else 1700, {}), n=on))
        chat.send(items=[chat.lifts("Back Squat", 150 - n / 2 if n > 40 else 130, n=n), weigh(80, n=n)])
    assert "kcal" in seen(asked(chat, "squat stuck", over="1y")[1])
    never(chat, "calories")
    _, card = asked(chat, "squat stuck", over="1y")
    [part] = card["parts"]
    assert part["answer"]["words"].startswith("Level at") and "kcal" not in seen(card) and "Food" not in seen(card)


@pytest.mark.parametrize("figure, entry, corrected, told_", [
    ("weight", weigh(79.3), {"kg": 78.9}, ("79.3", "78.9")),
    ("sleep", {"kind": "measurement", "details": {"kind": "sleep_hours", "value": 7.7}}, {"value": 7.1}, ("7.7", "7.1", "hours")),
    ("calories", food(("Soup", 222, {})), {"kcal": 233}, ("222", "233", "kcal"))])
def test_a_log_of_it_says_that_it_went_in_and_no_figure_in_any_place(held, figure, entry, corrected, told_):  # noqa: F811
    never(held, figure)
    lift = held.lifts("Overhead Press", 40)
    for function, sent in (("log", entry), ("log", entry), ("edit_entry", None), ("log", {"items": [lift, {**entry, "date": ago(60), "allow_repeat": True}]})):
        if sent is None:
            sent = {"kind": entry["kind"], "entry_id": new, "revision": 1, "details": corrected}
        card = placed(held.send(function, **sent))
        assert "error" not in held.said and names(card) and not any(one in seen(card) for one in told_), sent
        new = held.said.get("id") or (held.said.get("ids") or [None])[0]
    assert names(card)[0] == "Overhead Press" and len(card["lines"]) == 1  # what they did want is as it was


# ================================================================ a line, and what stands beside it

def of_one(chat, *show, over="12w", **more):  # noqa: F811
    """(the answer, the one part of its card)."""
    out, card = asked(chat, *show, over=over, **more)
    [part] = card["parts"]
    return out, part


def the_line(part):
    [one] = part["picture"]["lines"]
    return one


def of_kind(part, kind):
    return [row["words"] for row in part["compared"] if row["kind"] == kind]


def days(first, last):
    return formatting.days(date.fromisoformat(ago(first)), date.fromisoformat(ago(last)), TODAY)


def test_a_line_has_the_answer_s_figures_and_the_card_its_link(chat):  # noqa: F811
    for n in range(28, 0, -4):
        chat.send(**chat.lifts(BENCH, 90 - n, n=n))
    out, card = asked(chat, "bench press", over="12w")
    [part], said = card["parts"], " ".join(text for row in out["results"] for text in row["says"])
    line = the_line(part)
    assert (part["name"], card["view"], part["note"]) == (BENCH, out["links"]["view"], "Estimated max, a new best")
    assert len(line["points"]) == 7 and all(words in said for _, _, words, _ in line["points"]) and line["breaks"] == []
    assert part["answer"]["words"] == line["points"][-1][2] and of_kind(part, "since") == ["Up 28 kg since 19 Nov"]
    assert out["summary"].startswith(f"{BENCH}: up 28 kg since 19 Nov. ")  # the answer and the card say 1 change
    assert line["low"] <= min(p[1] for p in line["points"]) and line["high"] >= max(p[1] for p in line["points"])


def test_a_line_stops_at_a_long_break_and_says_which_days_once(chat):  # noqa: F811
    for n in (80, 77, 73, 70, 20, 17, 13):
        chat.send(**chat.lifts(BENCH, 80, n=n))
    _, part = of_one(chat, "bench press")
    line = the_line(part)
    assert line["breaks"] == [{"after": 3, "words": "No figure from 9 Oct to 26 Nov"}]
    assert line["points"][3][0] == ago(70) and line["points"][4][1] is None and line["points"][5][0] == ago(20)
    assert sum(text.startswith("No figure ") for text in texts({**part, "picture": line["breaks"]})) == 1


def test_a_rest_of_2_weeks_in_a_weekly_habit_is_no_break(chat):  # noqa: F811
    for n in (56, 49, 42, 28, 21, 14, 7):
        chat.send(**chat.lifts(BENCH, 80, n=n))
    line = the_line(of_one(chat, "bench press")[1])
    assert line["breaks"] == [] and all(point[1] is not None for point in line["points"])


@pytest.mark.parametrize("show", ["bench", "weight", "calories"])
@pytest.mark.parametrize("over", ["12w", "1y", "all"])
def test_a_break_is_named_by_the_days_logged_whatever_a_mark_stands_for(chat, show, over):  # noqa: F811
    """Over a year a mark of a weight is a week. The week the record goes on in begins on a Monday, 2 days before its first entry."""
    first, last = (60, 26) if over == "12w" else (131, 79)
    before = [*range(first + 41, first, -4)]
    for n in [*before, *range(last - 1, 0, -4)]:
        chat.send(items=[chat.lifts(BENCH, 80, n=n), weigh(80 + n / 100, n=n), food(("Rice", 1800, {}), n=n)])
    line = the_line(of_one(chat, show, over=over)[1])
    [stop] = line["breaks"]
    assert stop["words"] == f"No figure from {days(min(before) - 1, last)}"
    assert line["points"][stop["after"]][1] is not None and line["points"][stop["after"] + 1][1] is None  # it stands at the last figure before it


def test_the_change_is_from_the_first_figure_on_the_line_and_not_from_an_earlier_best(chat):  # noqa: F811
    """80 is the best of the weeks before the graph begins, which the answer names with its day. The graph's own first is 70."""
    for n, kg in ((90, 80), (80, 70), (60, 75), (50, 80), (40, 85), (2, 90)):
        chat.send(**chat.lifts(BENCH, kg, n=n, reps=1))
    out, part = of_one(chat, "bench press")
    held = [point for point in the_line(part)["points"] if point[1] is not None]
    assert of_kind(part, "since") == ["Up 20 kg since 28 Sep"] and (held[0][1], held[0][3]) == (70, "28 Sep")
    assert f"{BENCH}: its best is up 10 kg since 18 Sep." in out["results"][0]["says"][0] and "18 Sep" not in seen(part)


def test_a_small_wobble_does_not_fill_the_graph_of_a_lift(chat):  # noqa: F811
    for n in range(28, 0, -4):
        chat.send(**chat.lifts(BENCH, 80.5 if n % 8 else 80, n=n))
    line = the_line(of_one(chat, "bench press")[1])
    figures = [point[1] for point in line["points"]]
    assert max(figures) > min(figures) and line["high"] - line["low"] > 10 * (max(figures) - min(figures))


def test_what_adds_up_over_a_day_stands_on_0(chat):  # noqa: F811
    for n in range(10, 0, -1):
        chat.send(**food(("Rice", 1800 + 10 * n, {}), n=n))
    line = the_line(of_one(chat, "calories", over="4w")[1])
    assert line["adds"] is True and line["low"] == 0 and line["points"][-1][2] == "1,810 kcal"


def test_muscles_are_shades_for_the_body_the_most_trained_first(chat):  # noqa: F811
    chat.send(**chat.lifts(BENCH, 80, n=1))
    body = of_one(chat, "muscles", over="4w")[1]["picture"]
    assert body["kind"] == "body" and body["shades"][0] == [0, "none"]
    assert next(iter(body["muscles"].items())) == ("chest", ["Chest: 3 sets", 3]) and body["muscles"]["calves"][1] == 0


def test_a_card_can_ask_again_by_the_names_it_was_given(chat):  # noqa: F811
    for n in (90, 60, 30, 9, 6, 3):
        chat.send(items=[chat.lifts(BENCH, 80 + n % 7, n=n), weigh(80 + n / 100, n=n)])
    _, card = asked(chat, "bench", "weight", over="12w")
    assert card["ask"] == {"show": ["lift:bench-press", "weight"], "over": "12w"}
    _, again = asked(chat, *card["ask"]["show"], over="1y")
    assert again["ask"] == {**card["ask"], "over": "1y"} and again["title"] == card["title"]
    assert [part["id"] for part in card["parts"]] == [part["id"] for part in again["parts"]] == card["ask"]["show"]


def test_certain_days_are_not_asked_for_again_and_have_no_periods(chat):  # noqa: F811
    for n in range(9, 2, -1):
        chat.send(**food(("Rice", 1800 + n, {}), n=n))
    said = call(chat.client, chat.token, "get_figures", show=["calories"], from_date=ago(10), to_date=ago(2))
    card = placed(question_card.of(chat.uid, said))
    [part] = card["parts"]
    assert card["ask"]["show"] == [] and part["picture"]["kind"] == "line" and "periods" not in part["picture"]


def test_a_mark_of_a_week_of_food_is_a_day_on_average_and_says_which_days(chat):  # noqa: F811
    for n in range(80, 0, -1):
        chat.send(**food(("Rice", 1800, {}), n=n))
    by_day, by_week = (of_one(chat, "calories", over=over)[1] for over in ("4w", "12w"))
    assert by_day["note"] == "16 Dec" and the_line(by_day)["each"] == "day" and " to " not in the_line(by_day)["points"][-1][3]
    assert by_week["note"] == "A day on average, 11 to 17 Dec" and by_week["answer"]["words"] == "1,800 kcal"
    assert the_line(by_week)["each"] == "week" and the_line(by_week)["points"][-1][3] == "11 to 17 Dec" and len(the_line(by_week)["points"]) < 14


def test_2_things_are_2_parts_and_1_never_logged_is_said_in_words(chat):  # noqa: F811
    for n in (9, 6, 3):
        chat.send(**chat.lifts(BENCH, 80 + n, n=n))
    lift, sleep = asked(chat, "bench press", "sleep")[1]["parts"]
    assert lift["name"] == BENCH and (sleep["name"], sleep["answer"]) == ("Sleep", {"words": "No sleep logged yet"}) and "picture" not in sleep


# ---------------------------------------------------------------- a weight's line

@pytest.mark.parametrize("over", ["1w", "4w", "12w"])
def test_a_weight_s_line_is_the_weigh_ins_themselves(chat, over):  # noqa: F811
    weighed = {n: 80 + (n * 7 % 5) / 2 for n in range(83, 0, -1)}
    for n, kg in weighed.items():
        chat.send(**weigh(kg, n=n))
    part, span = of_one(chat, "weight", over=over)[1], {"1w": 7, "4w": 28, "12w": 84}[over]
    assert [(point[0], point[1]) for point in the_line(part)["points"]] == [(ago(n), kg) for n, kg in weighed.items() if n < span]
    assert "by" not in the_line(part) and "average" not in json.dumps(part)


@pytest.mark.parametrize("over", ["1y", "all"])
def test_a_long_weight_s_line_is_each_week_s_average_and_the_answer_is_the_latest_weigh_in(chat, over):  # noqa: F811
    weighed = {n: 80 + n / 10 for n in range(120, -1, -2)}
    for n, kg in weighed.items():
        chat.send(**weigh(kg, n=n))
    part = of_one(chat, "weight", over=over)[1]
    line = the_line(part)
    known = [point for point in line["points"] if point[1] is not None]
    assert (line["by"], line["each"], part["answer"]["words"]) == ("Average of each week", "week", "80 kg") and known[-1][1] != 80
    assert 17 <= len(known) <= 19 and " to " in known[0][3]
    for first, number, _, _ in known[1:-1]:
        inside = [kg for n, kg in weighed.items() if 0 <= (date.fromisoformat(ago(n)) - date.fromisoformat(first)).days < 7]
        assert number == pytest.approx(sum(inside) / len(inside), abs=.051)


def test_2_weigh_ins_of_1_day_are_not_made_into_1(chat):  # noqa: F811
    for n in (6, 5, 4, 3):
        chat.send(**weigh(81, n=n))
    for kg in (80, 79):
        chat.send(**weigh(kg, n=1))
    part = of_one(chat, "weight", over="4w")[1]
    assert [point[1] for point in the_line(part)["points"]] == [81, 81, 81, 81, 79] and part["answer"]["words"] == "79 kg"


@pytest.mark.parametrize("span, by", [(92, None), (93, "Average of each week")])
def test_a_weight_s_line_goes_by_the_week_only_over_3_months(chat, span, by):  # noqa: F811
    for n in range(100, -1, -4):
        chat.send(**weigh(80 + n / 50, n=n))
    line = the_line(of_one(chat, "weight", over=ago(span - 1))[1])
    assert line.get("by") == by and line["each"] == ("week" if by else "day")


# ================================================================ how it went

def test_a_lift_begun_inside_the_period_is_set_beside_its_own_first_days(chat):  # noqa: F811
    for n, kg in ((30, 60), (20, 65), (10, 70), (2, 75)):
        chat.send(**chat.lifts(BENCH, kg, n=n, reps=1))
    part = of_one(chat, "bench press")[1]
    assert part["answer"]["words"] == "75 kg" and of_kind(part, "since") == [f"Up 15 kg since {days(30, 30)}"]


def test_less_help_is_said_as_help_and_not_as_a_loss(chat):  # noqa: F811
    for n, help_ in ((90, 25), (40, 25), (2, 20)):
        chat.send(**chat.lifts("Assisted Pull-Up", -help_, n=n))
    part = of_one(chat, "assisted pull-up")[1]
    assert of_kind(part, "since") == [f"Down 5 kg of help since {days(40, 40)}"] and part["note"].startswith("Least help, a new best")
    assert of_kind(part, "session")[0].endswith("3 × 5 with 20 kg help")


def test_a_day_of_food_is_held_against_the_average_of_the_days_before_and_against_no_1_day(chat):  # noqa: F811
    """1 bar against another says nothing of how it goes: the answer has the change of the averages, and the card what a day is like."""
    for n in (*range(84, 91), 50, *range(1, 8)):
        chat.send(**food(("Rice", 2400 if n >= 84 else 1900 + n, {}), n=n))
    out, part = of_one(chat, "calories")
    assert " a day since the average of " in out["results"][0]["says"][0]
    assert part["compared"] == [{"kind": "before", "words": "1,911 kcal a day on average, the 7 logged days before"}]


def test_what_is_done_goes_by_its_figure_a_week(chat):  # noqa: F811
    for n in range(111, 0, -3):
        chat.send(**run(5, 20 if n >= 84 else 40, n=n))
    out, part = of_one(chat, "run")
    assert of_kind(part, "since") == [f"Up 40 min a week since the weeks of {days(111, 84)}"]
    assert out["results"][0]["says"][0].startswith(f"Running: up 40 min a week since the weeks of {days(111, 84)}, ")  # the same 1 change


def test_the_same_at_both_ends_is_no_change_and_names_no_2_figures(chat):  # noqa: F811
    for n in range(80, 0, -1):
        chat.send(**food(("Rice", 1800, {}), n=n))
    for n in (30, 20, 10, 5, 2):
        chat.send(items=[weigh(80, n=n), chat.lifts(BENCH, 60, n=n)])
    for show, since in (("calories", f"the average of {days(80, 53)}"), ("weight", days(30, 30)), ("bench press", days(30, 30))):
        assert of_kind(of_one(chat, show)[1], "since") == [f"No change since {since}"], show


def test_with_fewer_days_than_a_comparison_takes_nothing_is_said_of_how_food_went(chat):  # noqa: F811
    """7 days on each side (around.LEAST): 1 odd day is no average. The bars are weeks here, for bars of a day have no such change."""
    for n in (90, *range(1, 71)):
        chat.send(**food(("Rice", 400 if n == 90 else 1900, {}), n=n))
    part = of_one(chat, "calories")[1]
    assert the_line(part)["each"] == "week" and of_kind(part, "since") == [] and "400 kcal" not in seen(part)


# ================================================================ a thing carries its own goal

@pytest.fixture
def goals(held):  # noqa: F811
    """The record with a goal on the weight, one on the squat and one on the run, and the ids of them."""
    for n in (20, 12, 6, 3, 1):
        held.send(**held.lifts("Back Squat", 100 - n, n=n))
    wanted = ({"kind": "bodyweight", "target_value": 75}, {"kind": "lift", "exercise": "Back Squat", "target_value": 120},
              {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5, "target_value": 27})
    return held, [goal(held, target_date="2027-06-30", **one)["id"] for one in wanted]


def test_goals_beside_a_named_thing_are_only_its_own(goals):
    chat, _ = goals  # noqa: F811
    _, card = asked(chat, "weight", "goals")
    [part] = card["parts"]
    assert (part["id"], part["next"][0]["words"], the_line(part)["goal"]["words"]) == ("weight", "5.1 kg to go by 30 Jun", "75 kg")
    assert "Back Squat" not in seen(card) and "Outdoor Run" not in seen(card) and card["ask"]["show"] == ["weight"]  # it asks again for what stands on it
    assert asked(chat, "goals", "weight")[1]["parts"] == card["parts"]  # whichever is named first


def test_a_thing_brings_the_goals_of_what_it_leans_on(goals):
    chat, _ = goals  # noqa: F811
    _, card = asked(chat, "food", "goals")
    food_, weight = card["parts"]
    assert (food_["id"], food_["next"], weight["id"], weight["next"][0]["words"]) == ("food", [], "weight", "5.1 kg to go by 30 Jun")
    assert "Back Squat" not in seen(card)
    _, card = asked(chat, "sleep", "goals")
    assert names(card) == ["Sleep"] and "75 kg" not in seen(card) and "Back Squat" not in seen(card)


@pytest.mark.parametrize("show", [["goals"], ["trends", "goals"]], ids=["alone", "beside the whole picture"])
def test_goals_alone_and_beside_the_whole_picture_are_all_of_them(goals, show):
    [part] = asked(goals[0], *show)[1]["parts"]
    assert [(row["id"], row.get("stands")) for row in part["compared"][:3]] == [("weight", "on track"), ("lift:back-squat", "on track"), ("activity:outdoor-run", None)]


def test_a_closed_goal_of_the_thing_comes_when_closed_ones_are_asked_for(goals):
    chat, ids = goals  # noqa: F811
    for one in ids[:2]:
        assert "error" not in call(chat.client, chat.token, "set_goal", goal_id=one, status="dropped")
    assert "dropped" not in seen(asked(chat, "weight", "goals")[1]) and "75 kg" not in seen(asked(chat, "weight", "goals")[1])
    _, card = asked(chat, "weight", "closed goals")
    assert card["parts"][0]["next"] == [] and card["parts"][1]["answer"]["words"].startswith("Body weight 75 kg: dropped on ")
    assert "Back Squat" not in seen(card)


# ================================================================ a card goes beside an answer, and never in it

@pytest.mark.parametrize("sent", [{"kind": "food", "details": {"kcal": 500}}, {"kind": "bodyweight", "details": {"kg": -4}}])
def test_a_try_that_did_not_go_in_speaks_of_itself_alone(chat, sent):  # noqa: F811
    """It may be the last word on it, so it promises no card of what went in. The page says the same where it has no figures."""
    [part] = placed(chat.send(**sent))["parts"]
    assert chat.said["error"] and part == {"id": "refused", "name": "One try did not go in", "answer": {"words": "Nothing from that try was saved"}, "compared": [], "next": []}
    assert part["name"] in page.PAGE and part["answer"]["words"] in page.PAGE


def beside(chat, function, **sent):  # noqa: F811
    """(what an assistant reads, the card beside it), of one call, a minute after the last."""
    chat.clock[0] += timedelta(minutes=1)
    answer = rpc(chat.client, "tools/call", {"name": function, "arguments": sent}, token=chat.token).json()["result"]
    card = placed(answer["_meta"][KEY])
    for read in (answer["structuredContent"], json.loads(answer["content"][0]["text"])):
        assert not {KEY, "card", "parts", "picture", "compared"} & set(read)
    return answer["structuredContent"], card


def test_the_figures_go_beside_the_answer_and_make_it_no_longer(chat):  # noqa: F811
    sent = {"kind": "lifts", "parts": [{"movement": "squat", "weight_kg": 100, "reps": 5}] * 3, "key": "the-same-call-1"}
    said, card = beside(chat, "write_log", **sent)
    [part] = card["parts"]
    [row] = part["picture"]["rows"]
    assert (part["answer"]["words"], row["text"]) == ("100 kg", "3 × 5 at 100 kg") and row["text"] in said["summary"]
    _, again = beside(chat, "write_log", **sent)
    assert names(again) == ["Already logged: Back Squat"]
    _, refused = beside(chat, "write_log", kind="lifts", parts=[{"movement": "squat", "reps": -1}])
    assert names(refused) == ["One try did not go in"]
    read = rpc(chat.client, "tools/call", {"name": "whoami", "arguments": {}}, token=chat.token).json()["result"]
    assert KEY not in (read.get("_meta") or {})
    said, card = beside(chat, "get_figures", show=["lift:back-squat"])
    [part] = card["parts"]
    assert part["answer"]["words"] == "116.7 kg" and "picture" not in part and card["view"] == said["links"]["view"]  # 1 session is no line yet
    [session] = [one for one in part["compared"] if one["kind"] == "session"]
    assert (session["figure"], [block["words"] for block in session["blocks"]]) == ("100 kg", ["5", "5", "5"])


# ================================================================ a goal that is itself of what is never to be brought up

def test_a_goal_in_times_of_their_body_weight_is_in_no_place_of_either_card(held):  # noqa: F811
    goal(held, kind="times_weight", exercise="Back Squat", target_value=2)
    said = lambda: (seen(asked(held, "back squat", question="How is my squat?")[1]), seen(held.send(**held.lifts("Back Squat", 100))["card"]))  # noqa: E731
    assert all("body weight" in one for one in said())
    never(held, "weight")
    assert not any("body weight" in one or " to go" in one for one in said())


def test_a_weight_to_stay_at_is_not_even_counted(held):  # noqa: F811
    goal(held, kind="bodyweight", aim="between", low=78, high=83)
    assert "1" in seen(asked(held, "trends", question="How am I doing?")[1])
    never(held, "weight")
    _, card = asked(held, "trends", question="How am I doing?")
    assert "on track" not in seen(card) and "goal" not in seen(card).lower()


def test_how_much_to_eat_says_nothing_of_a_record_that_a_limit_holds_back(held):  # noqa: F811
    never(held, "weight")
    out, card = asked(held, "how much to eat", question="What should I eat?")
    assert card.get("nothing") and out["results"] == []


# ================================================================ a few days, which lead the card, and how often the target was met

def days_of(chat, over, **read):  # noqa: F811
    """(the part of an answer about food, the part of the same days read off the log)."""
    [asked_for] = asked(chat, "food", over=over)[1]["parts"]
    return asked_for, read_part(chat, **read)


@pytest.mark.parametrize("eaten", [{1: 2657, 0: 1200}, {3: 2131, 2: 2244, 1: 2657, 0: 1200}, {4: 2131, 3: 2244, 2: 2657, 1: 1950}, {6: 2131, 3: 2657}],
                         ids=["2 days", "3 full days and today", "4 full days", "2 days apart"])
def test_too_few_days_for_a_line_are_the_same_card_by_either_function(chat, eaten):  # noqa: F811
    before(chat, calorie_target_kcal=2200)
    for n, kcal in eaten.items():
        eat(chat, n, kcal)
    asked_for, read_off = days_of(chat, "1w", days=7)
    assert asked_for == read_off and "picture" not in asked_for


def test_with_a_line_the_latest_day_leads_and_1_line_says_how_often_the_target_was_met(chat):  # noqa: F811
    before(chat, calorie_target_kcal=2200)
    for n, kcal in ((5, 2131), (4, 2244), (3, 2657), (2, 2300), (1, 2250), (0, 1200)):
        eat(chat, n, kcal)
    asked_for, read_off = days_of(chat, "1w", days=7)
    assert (asked_for["answer"]["words"], asked_for["note"]) == ("1,200 kcal", "Today so far")
    said = {"kind": "target", "words": "Target met on 1 of 5 days"}
    assert asked_for["compared"] == [{"kind": "before", "words": "2,316 kcal a day on average, the 5 logged days before"}, said] and said in read_off["compared"]


def test_with_no_time_named_the_days_are_those_from_the_first_that_is_logged(chat):  # noqa: F811
    eat(chat, 1, 1850)
    eat(chat, 0, 700)
    [one] = asked(chat, "food", over=None)[1]["parts"]
    assert (one["name"], one["answer"]["words"], texts(one["next"])[1:]) == ("Calories, 16 to 17 Dec", "2 days logged", ["An average needs 4 full days, 1 so far"])


def test_1_day_a_lift_and_body_weight_are_as_they_were(chat):  # noqa: F811
    before(chat, calorie_target_kcal=2200)
    eat(chat, 1, 2000)
    for n in (5, 3):
        chat.send(**chat.lifts(BENCH, 80, n=n))
        chat.send(**weigh(74.2, n))
    assert asked(chat, "food", over="1w")[1] == cards.NOTHING  # 1 sentence is the whole answer, and the chat has said it
    bench, weight = (asked(chat, name, over="1w")[1]["parts"][0] for name in ("bench press", "weight"))
    assert "logged" not in f"{bench['answer']['words']} {weight['answer']['words']}" and weight["answer"]["words"] == "74.2 kg"


def test_the_days_are_worked_out_once_for_all_the_things_of_a_card(chat, monkeypatch):  # noqa: F811
    for n in (2, 1):
        eat(chat, n, 2000, 100)
        chat.send(**tape("steps", 9000), date=ago(n))
    worked_out, whole_ = [], read_cards._Days._things
    monkeypatch.setattr(read_cards._Days, "_things", lambda self: worked_out.append(1) or whole_(self))
    parts = asked(chat, "food", "protein", "steps", over="1w")[1]["parts"]
    assert [part["answer"]["words"] for part in parts] == ["2 of 7 days logged"] * 3 and worked_out == [1]


def test_a_thing_asked_for_by_name_keeps_its_days_though_it_is_never_brought_up(chat):  # noqa: F811
    for n in (2, 1):
        eat(chat, n, 2000, 100)
    never(chat, "calories")
    [one] = asked(chat, "food", question="How are my calories?", over="1w")[1]["parts"]
    assert one["answer"]["words"] == "2 of 7 days logged"
