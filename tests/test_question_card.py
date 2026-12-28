"""The figures of a question's card (app/services/question_card.py): that they are the answer's own, that a line stops where the
record breaks off, and that a small wobble stays small. Synthetic data through the MCP endpoint; no network; the clock is frozen."""
import json

import pytest

from app.services import memory, page_reads, question_card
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
    assert card["title"] == BENCH and card["view"] == chat.said["links"]["view"] and card["from"] == chat.said["from"]
    assert len(one["points"]) == 7 and all(words in said for _, _, words in one["points"])
    assert card["lead"].startswith(chat.said["summary"]) and one["breaks"] == []
    assert one["low"] <= min(p[1] for p in one["points"]) and one["high"] >= max(p[1] for p in one["points"])


def test_a_line_stops_at_a_long_break_and_says_how_long_it_was(chat):
    for n in (80, 77, 73, 70, 20, 17, 13):
        chat.send(**chat.lifts(BENCH, 80, n=n))
    one = line(ask(chat, "bench press"))
    assert one["breaks"] == [{"after": 3, "says": "No figure for 49 days, 9 Oct to 26 Nov"}]
    assert one["points"][3][0] == ago(70) and one["points"][4][1] is None and one["points"][5][0] == ago(20)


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
    assert one["adds"] and one["low"] == 0 and one["unit"] == "kcal" and one["points"][-1][2] == "1,810 kcal"


def test_muscles_are_rows_for_the_body(chat):
    chat.send(**chat.lifts(BENCH, 80, n=1))
    [part] = ask(chat, "muscles", over="4w")["parts"]
    assert part["kind"] == "body" and {"name": "Chest", "number": 3.0, "words": "3 sets", "muscle": "chest"}.items() <= part["rows"][0].items()


def test_two_things_are_two_parts_and_one_never_logged_is_said_in_words(chat):
    for n in (9, 6, 3):
        chat.send(**chat.lifts(BENCH, 80 + n, n=n))
    assert [(part["kind"], part["name"]) for part in ask(chat, "bench press", "sleep")["parts"]] == [("line", BENCH), ("words", "Sleep")]


@pytest.mark.parametrize("show", ["squat", "weight", "goals"])
def test_with_nothing_to_draw_there_is_no_card(chat, show):
    assert ask(chat, show) is None and chat.said["summary"]


def test_a_refused_ask_and_one_with_no_link_have_no_card(chat):
    assert ask(chat, "qwertyuiop") is None
    assert question_card.of(chat.uid, {"error": "invalid_field", "message": "No."}) is None


def test_a_figure_never_to_be_brought_up_is_drawn_only_where_the_answer_gives_it(chat):
    for n in (9, 6, 3):
        chat.send(items=[weigh(80 + n / 10, n=n), run(5, 30, n=n)])
    names = lambda *show: [one["label"] for part in ask(chat, *show)["parts"] for one in part.get("lines", ())]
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
