"""What was lifted and how it has gone, on both cards: the answer large, then the sets, then the graph, with the least words
(docs/card.md). Synthetic data through the MCP endpoint; no network; the clock is frozen."""
from datetime import date

import pytest

from app import formatting
from app.services import question_card
from tests.test_card_drop_sets import done, send
from tests.test_card_words import edit, on
from tests.test_cards import ago, chat, food, run, weigh  # noqa: F401 - fixtures
from tests.test_question_card import ask, line
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BENCH = "Bench Press"


def sets(tile):
    return tile["figure"], tile["sets"]["under"]


# ================================================================ a lift logged

@pytest.mark.parametrize("parts, figure, under", [
    ([done(72.5, 5), done(72.5, 5), done(72.5, 4), done(60, 8, True)], "72.5 kg", [[""], [""], ["", "60 kg"]]),
    ([done(60, 10), done(70, 8), done(75, 5)], "up to 75 kg", [["60 kg"], ["70 kg"], ["75 kg"]]),
    ([done(75, 5), done(75, 5)], "75 kg", [[""], [""]]),
    ([{"movement": "Pull-Up", "reps": n} for n in (10, 8, 6)], "up to 10 reps", [[""], [""], [""]]),
    ([{"movement": "Plank", "time_s": 60}] * 2, "60 s", [[""], [""]]),
], ids=["a drop", "3 weights", "1 weight", "reps", "time"])
def test_a_lift_says_what_was_lifted_and_each_weight_that_differs_stands_under_its_block(chat, parts, figure, under):
    assert sets(chat.tile(**send(*parts))) == (figure, under)


def test_a_new_best_is_one_row_with_what_it_was_and_its_day(chat):
    chat.send(**chat.lifts(BENCH, 70, n=6))
    tile = chat.tile(**chat.lifts(BENCH, 72.5))
    assert tile["rise"] == {"what": "Estimated max", "now": "84.6 kg", "was": f"81.7 kg on {on(6)}"}
    assert not chat.tile(**chat.lifts(BENCH, 60)).get("rise")


def test_a_corrected_food_has_its_figure_what_it_was_and_what_is_left_apart(chat):
    chat.settings(protein_target_g=120)
    chat.send(**food(("Curry", 560, {"protein_g": 30, "carbs_g": 64, "fat_g": 18, "portion": "200 g rice"})))
    one = edit(chat, chat.said["ids"][0], kcal=495, protein_g=29, carbs_g=50, fat_g=17, portion="150 g rice", estimated=True)
    assert (one["figure"], one["was"], one["estimated"], one["left"]) == ("495 kcal", "560 kcal", True, "Left today: 91 g protein")
    assert [tuple(pair) for pair in one["pairs"]] == [("150 g rice", "200 g rice")]


# ================================================================ how it has gone

def test_a_lift_asked_for_has_its_answer_and_its_last_3_sessions_the_latest_first(chat):
    for n, kg in ((20, 60), (16, 62.5), (13, 65), (6, 70)):
        chat.send(**chat.lifts(BENCH, kg, n=n))
    chat.send(**send(done(72.5, 5), done(72.5, 4), done(60, 8, True)))
    one = line(ask(chat, "bench press"))
    assert one["points"][-1][2] == "84.6 kg" and one["note"] == f"Up 14.6 kg since {on(20)}" and one["best"] is True
    assert [(x["when"], x["figure"]) for x in one["sets"]] == [(on(0), "72.5 kg"), (on(6), "70 kg"), (on(13), "65 kg")]
    assert one["sets"][0]["blocks"][1]["parts"] == [["4", 72.5], ["8", 60]] and one["sets"][0]["under"][1] == ["", "60 kg"]


def test_the_sets_of_a_lift_stand_once_whichever_way_it_is_asked(chat):
    for n in (24, 18, 12, 6, 0):
        chat.send(**chat.lifts(BENCH, 70 - n, n=n))
    both, alone = ask(chat, "bench press", "bench press set by set"), ask(chat, "bench press set by set")
    assert len(line(both)["points"]) == 5 and len(line(both)["sets"]) == 3
    assert line(alone)["points"] == [] and line(alone)["sets"] == line(both)["sets"]


def test_a_figure_that_is_not_the_one_it_moved_to_says_which_it_was(chat):
    for n, kg in ((20, 60), (16, 60), (12, 60), (6, 72.5), (0, 70)):
        chat.send(**chat.lifts(BENCH, kg, n=n))
    one = line(ask(chat, "bench press"))
    assert one["points"][-1][2] == "81.7 kg" and one["note"] == f"Up 11.7 kg since {on(20)}. Best: 84.6 kg on {on(6)}" and not one["best"]


def test_a_lift_done_once_has_its_figure_and_its_sets_and_no_graph(chat):
    chat.send(**chat.lifts(BENCH, 70, n=2))
    one = line(ask(chat, "bench press"))
    assert one["latest"][0] == "81.7 kg" and (one["note"], one["points"], len(one["sets"])) == ("", [], 1)


def test_several_lifts_say_how_each_went_and_none_has_its_sets(chat):
    for n, kg in ((6, 70), (0, 72.5)):
        chat.send(**chat.lifts(BENCH, kg, n=n))
        chat.send(**chat.lifts("Back Squat", kg + 20, n=n))
    lines = [one for part in ask(chat, "progress")["parts"] for one in part.get("lines", ())]
    assert [(one["note"], one["best"], one["sets"]) for one in lines] == [(f"Up 2.9 kg since {on(6)}", True, [])] * 2


def test_no_sentence_on_the_card_is_long_or_of_how_a_figure_is_made(chat):
    for n in (9, 5, 0):
        chat.send(**chat.lifts(BENCH, 70 - n, n=n))
        chat.send(**food(("Rice", 500, {}), n=n))
        chat.send(**weigh(80 + n / 10, n=n))
    chat.send(**chat.lifts("Back Squat", 90, n=1))
    for asked in (["trends"], ["progress"], ["muscles", "food", "weight"], ["bench press", "back squat"]):
        parts = ask(chat, *asked)["parts"]
        texts = [x for part in parts for x in (*part["says"], *(y for one in part.get("lines", ()) for y in one["says"]))]
        assert all(len(x) <= question_card.ROW for x in texts), texts
        assert not any(word in x for x in texts for word in ("None for", "two figures", "nothing logged")), texts


def test_goals_alone_are_a_line_each_with_where_they_stand(chat):
    chat.send(**weigh(80, n=5))
    chat.send(**weigh(79))
    for goal in ({"kind": "bodyweight", "target_value": 75, "weight_unit": "kg"}, {"kind": "lift", "exercise": BENCH, "target_value": 100, "weight_unit": "kg"}):
        chat.send("set_goal", **goal)
        assert "error" not in chat.said, chat.said
    parts = ask(chat, "goals")["parts"]
    assert len(parts) == 2 and all(part["says"] for part in parts)
    assert ["Body weight 75 kg", "Now 79 kg. 4 kg to go"] in [part["says"] for part in parts]


def test_a_goal_stands_under_its_own_name_where_what_it_is_about_is_drawn_already(chat):
    for n in (9, 6, 3):
        chat.send(items=[chat.lifts(BENCH, 80, n=n), weigh(80 + n / 10, n=n)])
    chat.send("set_goal", kind="bodyweight", target_value=75, weight_unit="kg")
    parts = ask(chat, "bench press", "weight")["parts"]
    assert [one["name"] for part in parts for one in part.get("lines", ())] == [BENCH, "Weight"]
    assert parts[-1]["says"] == ["Body weight 75 kg", "Now 80.3 kg. 5.3 kg to go"]


def test_the_words_are_the_change_the_graph_shows_and_the_answer_names_its_own(chat):
    """The answer sets the best of 4 weeks beside the best of the 4 before the graph begins, so it has another figure."""
    for n, kg in ((90, 60), (80, 50), (60, 60), (50, 65), (40, 70), (2, 80)):
        chat.send(**chat.lifts(BENCH, kg, n=n, reps=1))
    one = line(ask(chat, "bench press"))
    assert one["points"][0][2:] == ["50 kg", on(80)] and one["note"] == f"Up 30 kg since {on(80)}"
    assert chat.said["results"][0]["says"][0].startswith(f"{BENCH}: up 30 kg since {on(80)}. {BENCH}: its best is up 20 kg since {on(90)}. ")


def test_bars_are_set_beside_each_other_by_the_week_and_never_a_day_beside_a_day(chat):
    for n in range(80):
        chat.send(**food(("Rice", 1000 + 10 * n, {}), n=n))
    weeks = line(ask(chat, "food"))
    # The answer's own change, of weeks against weeks: 28 days of 1,655 kcal on average, and the last 27 whole days of 1,140.
    began, ended = (date.fromisoformat(ago(n)) for n in (79, 52))
    assert weeks["note"] == f"Down 515 kcal a day since the average of {formatting.days(began, ended, began)}"
    days = question_card.of(chat.uid, call(chat.client, chat.token, "get_figures", show=["food"], over="4w"))["parts"][0]["lines"][0]
    assert days["points"][-1][1] and days["note"] == ""


def test_the_answer_begins_with_the_change_on_the_card(chat):
    """One screen, one change: the same figure since the same day in the words of the chat and under the graph's name."""
    for n in range(0, 64, 7):
        chat.send(items=[chat.lifts(BENCH, 90 - n / 4, n=n), weigh(80 + n / 10, n=n), run(5, 30 + n, n=n)])
    for n in range(0, 80, 10):
        chat.send(items=[food(("Rice", 2000 + 10 * day, {}), n=day) for day in range(n, n + 10)])
    for asked, over in (("bench press", "12w"), ("bench press", "4w"), ("weight", "12w"), ("weight", "1y"), ("food", "1y"), ("run", "12w"), ("run", "1y")):
        out = call(chat.client, chat.token, "get_figures", show=[asked], over=over)
        note = question_card.of(chat.uid, out)["parts"][0]["lines"][0]["note"].partition(". ")[0]
        change, _, since = note.partition(" since ")
        assert since, (asked, over)
        for said in (out["summary"], out["results"][0]["says"][0]):
            head = said.partition(". ")[0] if note[:1].lower() + note[1:] in said else said.partition(" from ")[0]
            assert f"{change[:1].lower()}{change[1:]} since " in head and since in head, (asked, over, note, said)


def test_a_bar_of_nothing_before_the_first_run_is_no_start(chat):
    for n in range(0, 40, 2):
        chat.send(**run(5, 60 - n / 2, n=n))
    note = line(ask(chat, "run", over="1y"))["note"]
    assert note.startswith("Up ") and float(note.split()[1]) < 200


def test_a_lift_s_other_lines_have_a_card_and_no_change_of_the_lift_s_own(chat):
    for n in (20, 16, 12, 9, 6, 3):
        chat.send(**chat.lifts(BENCH, 80, n=n, reps_left=1))
    card = ask(chat, "lift:bench-press~reps-left")
    lines = [one for part in card["parts"] for one in part.get("lines", ())]
    assert any(len(one["points"]) > 1 for one in lines) and not any(" since " in one["note"] for one in lines)
    assert " since " not in chat.said["summary"]


def test_a_little_to_go_is_said_as_the_goals_page_says_it_and_never_as_0(chat):
    """A real goal with no date, and a weigh-in after it."""
    chat.send(**weigh(76, n=3))
    chat.send("set_goal", kind="bodyweight", target_value=75, weight_unit="kg")
    tile = chat.tile(**weigh(75.04))
    assert tile["note"] == "0.04 kg to go" and tile["figure"] == "75.04 kg"
    assert ask(chat, "goals")["parts"][0]["says"] == ["Body weight 75 kg", "Now 75.04 kg. 0.04 kg to go"]


def test_goals_have_no_row_of_periods_as_a_period_changes_nothing_in_them(chat):
    chat.send(**weigh(80))
    chat.send("set_goal", kind="bodyweight", target_value=75, weight_unit="kg")
    assert ask(chat, "goals")["ask"]["over"] is None and ask(chat, "weight")["ask"]["over"] == "12w"
