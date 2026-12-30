"""The figures of a question's card (app/services/question_card.py): that they are the answer's own, that a line stops where the
record breaks off, and that a small wobble stays small. Synthetic data through the MCP endpoint; no network; the clock is frozen."""
import json
from datetime import date

import pytest

from app import formatting
from app.services import memory, page_reads, question_card, subjects
from tests.test_cards import ago, chat, food, run, weigh  # noqa: F401 - fixtures
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BENCH = "Bench Press"


def ask(chat, *show, over="12w"):
    chat.said = call(chat.client, chat.token, "get_figures", show=list(show), over=over)
    return question_card.of(chat.uid, chat.said)


def line(card):
    assert [part["kind"] for part in card["parts"]] == ["line"], card
    [one] = card["parts"][0]["lines"]
    return one


def test_a_line_has_the_answer_s_figures_and_its_link(chat):
    for n in range(28, 0, -4):
        chat.send(**chat.lifts(BENCH, 90 - n, n=n))
    card = ask(chat, "bench press")
    one, said = line(card), " ".join(s for row in chat.said["results"] for s in row["says"])
    assert card["title"] == BENCH and card["view"] == chat.said["links"]["view"]
    assert len(one["points"]) == 7 and all(words in said for _, _, words, _ in one["points"])
    assert one["of"] == "estimated max" and one["note"]
    assert all(f"{BENCH}: {text[0].lower()}{text[1:]}" in said for text in subjects.sentences(one["note"]))
    change = f"{BENCH}: {one['note'][0].lower()}{one['note'][1:]}. "  # under the line it is of, and so not in the lead too
    assert one["note"] == "Up 28 kg since 19 Nov" and chat.said["summary"].startswith(change)
    assert card["lead"].startswith(chat.said["summary"].removeprefix(change)) and one["breaks"] == []
    assert one["low"] <= min(p[1] for p in one["points"]) and one["high"] >= max(p[1] for p in one["points"])


def test_a_line_stops_at_a_long_break_and_says_how_long_it_was(chat):
    for n in (80, 77, 73, 70, 20, 17, 13):
        chat.send(**chat.lifts(BENCH, 80, n=n))
    one = line(ask(chat, "bench press"))
    assert one["breaks"] == [{"after": 3, "says": "No figure from 9 Oct to 26 Nov"}]
    assert one["points"][3][0] == ago(70) and one["points"][4][1] is None and one["points"][5][0] == ago(20)
    assert not any("no figure for" in text for text in one["says"])  # said where the line stops, and once


def test_the_card_says_which_days_a_lift_s_two_figures_are_of(chat):
    """The card's change is from the first figure on its graph. The earlier best is of the days before the graph begins, and the
    answer names its day."""
    for n, kg in ((90, 80), (80, 70), (60, 75), (50, 80), (40, 85), (2, 90)):
        chat.send(**chat.lifts(BENCH, kg, n=n, reps=1))
    one = line(ask(chat, "bench press"))
    assert one["note"] == "Up 20 kg since 28 Sep" and min(p[1] for p in one["points"] if p[1]) == 70 and one["says"] == []
    assert (f"{BENCH}: its best is up 10 kg since 18 Sep. {BENCH}: estimated max from 80 kg to 90 kg, "
            in chat.said["results"][0]["says"][0])


def test_a_rest_of_2_weeks_in_a_weekly_habit_is_no_break(chat):
    for n in (56, 49, 42, 28, 21, 14, 7):
        chat.send(**chat.lifts(BENCH, 80, n=n))
    assert line(ask(chat, "bench press"))["breaks"] == []


def test_a_small_wobble_does_not_fill_the_graph(chat):
    for n in range(28, 0, -4):
        chat.send(**chat.lifts(BENCH, 80.5 if n % 8 else 80, n=n))
    one = line(ask(chat, "bench press"))
    figures = [p[1] for p in one["points"]]
    assert max(figures) > min(figures) and one["high"] - one["low"] > 10 * (max(figures) - min(figures))


def test_what_adds_up_over_a_day_stands_on_0(chat):
    for n in range(10, 0, -1):
        chat.send(**food(("Rice", 1800 + 10 * n, {}), n=n))
    one = line(ask(chat, "calories", over="4w"))
    assert one["adds"] and one["low"] == 0 and one["points"][-1][2] == "1,810 kcal"


def test_muscles_are_shades_for_the_body_the_most_trained_first(chat):
    chat.send(**chat.lifts(BENCH, 80, n=1))
    [part] = ask(chat, "muscles", over="4w")["parts"]
    assert part["kind"] == "body" and part["shades"][0] == [0, "none"]
    assert next(iter(part["muscles"].items())) == ("chest", ["Chest: 3 sets", 3]) and part["muscles"]["calves"][1] == 0


def test_the_card_can_ask_again_by_the_names_it_was_given(chat):
    for n in (90, 60, 30, 9, 6, 3):
        chat.send(items=[chat.lifts(BENCH, 80 + n % 7, n=n), weigh(80 + n / 100, n=n)])
    card = ask(chat, "bench", "weight")
    assert card["ask"] == {"show": ["lift:bench-press", "weight"], "over": "12w"}
    again = ask(chat, *card["ask"]["show"], over="1y")
    assert again["ask"] == {**card["ask"], "over": "1y"} and again["title"] == card["title"]
    assert [one["show"] for one in card["parts"][0]["lines"]] == card["ask"]["show"]


def test_certain_days_are_not_asked_for_again(chat):
    for n in (9, 6, 3):
        chat.send(**food(("Rice", 1800 + n, {}), n=n))
    chat.said = call(chat.client, chat.token, "get_figures", show=["calories"], from_date=ago(10), to_date=ago(2))
    assert question_card.of(chat.uid, chat.said)["ask"]["show"] == []


def test_a_mark_of_several_days_says_which(chat):
    for n in range(80, 0, -1):
        chat.send(**food(("Rice", 1800, {}), n=n))
    days, weeks = line(ask(chat, "calories", over="4w")), line(ask(chat, "calories"))
    assert days["of"] == "" and " to " not in days["points"][-1][3]
    assert weeks["of"] == "a day on average" and " to " in weeks["points"][-1][3] and len(weeks["points"]) < 14


def test_a_goal_s_words_go_with_what_it_is_about(chat):
    for n in (9, 6, 3):
        chat.send(items=[chat.lifts(BENCH, 80, n=n), weigh(80 + n / 10, n=n)])
    call(chat.client, chat.token, "set_goal", kind="bodyweight", target_value=75, target_date=ago(-90))
    parts = ask(chat, "bench press", "weight")["parts"]
    assert [part["show"] for part in parts if any("75 kg" in text for text in part["says"])] == ["weight"]


def test_two_things_are_two_parts_and_one_never_logged_is_said_in_words(chat):
    for n in (9, 6, 3):
        chat.send(**chat.lifts(BENCH, 80 + n, n=n))
    assert [(part["kind"], part["name"]) for part in ask(chat, "bench press", "sleep")["parts"]] == [("line", BENCH), ("words", "Sleep")]


@pytest.mark.parametrize("show", ["squat", "weight", "goals"])
def test_with_nothing_to_draw_there_is_no_card(chat, show):
    assert ask(chat, show) == {"nothing": True} and chat.said["summary"]


def test_a_refused_ask_and_one_with_no_link_have_no_card(chat):
    assert ask(chat, "qwertyuiop") == {"nothing": True}
    assert question_card.of(chat.uid, {"error": "invalid_field", "message": "No."}) == {"nothing": True}


def test_a_figure_never_to_be_brought_up_is_drawn_only_where_the_answer_gives_it(chat):
    for n in (9, 6, 3):
        chat.send(items=[weigh(80 + n / 10, n=n), run(5, 30, n=n)])
    names = lambda *show: [one["name"] for part in ask(chat, *show)["parts"] for one in part.get("lines", ())]
    assert names("weight", "run") == ["Weight", "Running"] and "Weight" in names("trends")
    ok(memory.save(chat.uid, {"text": "Never bring up my weight", "kind": "limit", "about": ["body"], "lasts": "until changed",
                              "unsaid": ["weight"]}, "web"))
    for show in (("weight", "run"), ("trends",)):
        drawn = names(*show)
        assert ("Weight" in drawn) == ("eight" in json.dumps([chat.said["results"], chat.said["summary"]])), show
        assert drawn, show  # the rest still is


def test_a_card_that_fails_is_no_card(chat, monkeypatch):
    chat.send(**chat.lifts(BENCH, 80, n=3))
    chat.send(**chat.lifts(BENCH, 82, n=1))
    assert ask(chat, "bench press")

    def broken(*_):
        raise RuntimeError("no")
    monkeypatch.setattr(page_reads, "shown", broken)
    assert ask(chat, "bench press") is None


def test_a_name_somebody_typed_goes_as_it_is(chat):
    odd = '<b>"Odd" & long</b>'
    chat.send(kind="food", date=ago(1), details={"entries": [{"meal": "dinner", "description": odd, "kcal": 300}]})
    card = ask(chat, "food " + ago(1))
    assert card is None or "&lt;" not in json.dumps(card)


@pytest.mark.parametrize("over", ["1w", "4w", "12w"])
def test_a_weight_s_line_is_the_weigh_ins_themselves(chat, over):
    weighed = {n: 80 + (n * 7 % 5) / 2 for n in range(83, 0, -1)}
    for n, kg in weighed.items():
        chat.send(**weigh(kg, n=n))
    one, days = line(ask(chat, "weight", over=over)), {"1w": 7, "4w": 28, "12w": 84}[over]
    assert [(p[0], p[1]) for p in one["points"]] == [(ago(n), kg) for n, kg in weighed.items() if n < days]
    assert one["by"] is None and one["latest"] is None and "average" not in json.dumps(one)


@pytest.mark.parametrize("over", ["1y", "all"])
def test_a_long_weight_s_line_is_each_week_s_average_and_the_latest_weigh_in_stands_by_itself(chat, over):
    weighed = {n: 80 + n / 100 + n % 2 for n in range(120, -1, -2)}
    for n, kg in weighed.items():
        chat.send(**weigh(kg, n=n))
    one = line(ask(chat, "weight", over=over))
    assert one["by"] == "Average of each week" and one["latest"][0] == "80 kg"
    known = [p for p in one["points"] if p[1] is not None]
    assert 17 <= len(known) <= 19 and " to " in known[0][3]
    for first, number, _, _ in known[1:-1]:
        inside = [kg for n, kg in weighed.items() if 0 <= (date.fromisoformat(ago(n)) - date.fromisoformat(first)).days < 7]
        assert number == pytest.approx(sum(inside) / len(inside), abs=.051)


def test_two_weigh_ins_of_one_day_are_not_made_into_one(chat):
    for n in (6, 5, 4, 3):
        chat.send(**weigh(81, n=n))
    for kg in (80, 79):
        chat.send(**weigh(kg, n=1))
    assert [p[1] for p in line(ask(chat, "weight", over="4w"))["points"]] == [81, 81, 81, 81, 79]


@pytest.mark.parametrize("days, by", [(92, None), (93, "Average of each week")])
def test_a_weight_s_line_goes_by_the_week_only_over_3_months(chat, days, by):
    for n in range(100, -1, -4):
        chat.send(**weigh(80 + n / 50, n=n))
    one = line(ask(chat, "weight", over=ago(days - 1)))
    assert one["by"] == by and (one["latest"] is None) == (by is None)


@pytest.mark.parametrize("show", ["bench", "weight", "calories"])
@pytest.mark.parametrize("over", ["12w", "1y", "all"])
def test_a_break_is_named_by_the_days_logged_whatever_a_mark_stands_for(chat, show, over):
    """Over a year a mark is a week. The week the record goes on in begins before its first entry."""
    first, last = (60, 26) if over == "12w" else (131, 81)
    for n in [*range(first + 41, first, -4), *range(last - 1, 0, -4)]:
        chat.send(items=[chat.lifts(BENCH, 80, n=n), weigh(80 + n / 100, n=n), food(("Rice", 1800, {}), n=n)])
    begins = min(n for n in range(first + 41, first, -4)) - 1
    one, told = line(ask(chat, show, over=over)), " ".join(chat.said["results"][0]["says"])
    stretch = formatting.days(date.fromisoformat(ago(begins)), date.fromisoformat(ago(last)), date.fromisoformat(ago(0)))
    assert [stop["says"] for stop in one["breaks"]] == [f"No figure from {stretch}"]
    assert f"no figure for {begins - last + 1} days, {stretch}" in told  # how many days that is, the chat has
    assert not any("no figure for" in text for text in one["says"])
