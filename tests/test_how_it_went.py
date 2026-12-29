"""How a thing has gone over a period: its sentence says up or down first, by how much and since when, then the figures it went
between (page_reads._went and _lift_went). One rule for each kind, on the answer and on its card. Synthetic data through the MCP
endpoint; no network; the clock is frozen."""
import pytest

from app import formatting
from app.services import question_card
from tests.test_cards import DAY, ago, chat, food, run  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BENCH = "Bench Press"


def asked(chat, show, over="12w"):
    """(the first sentence of the answer, the same on the card, what the card says after it)."""
    said = call(chat.client, chat.token, "get_figures", show=[show], over=over)
    [part] = question_card.of(chat.uid, said)["parts"]
    return said["results"][0]["says"][0], part["lines"][0]["note"], part["lines"][0]["says"]


def days(first, last):
    from datetime import date
    return formatting.days(date.fromisoformat(ago(first)), date.fromisoformat(ago(last)), date.fromisoformat(ago(0)))


def test_a_lift_says_since_when_and_what_its_two_figures_are_the_best_of(chat):
    """80 is the best of the 4 weeks before the graph begins, so the graph's own first is another figure: 70. The change along the
    graph goes first, and is the card's."""
    for n, kg in ((90, 80), (80, 70), (40, 85), (2, 90)):
        chat.send(**chat.lifts(BENCH, kg, n=n, reps=1))
    said, note, rest = asked(chat, "bench press")
    assert said == (f"{BENCH}: up 20 kg since {days(80, 80)}. {BENCH}: its best is up 10 kg since {days(90, 90)}. {BENCH}: estimated "
                    "max from 80 kg to 90 kg, 3 sessions in these 12 weeks.")
    assert note == f"Up 20 kg since {days(80, 80)}" and rest == []


def test_a_lift_begun_inside_the_period_is_set_beside_its_own_first_days(chat):
    for n, kg in ((30, 60), (20, 65), (10, 70), (2, 75)):
        chat.send(**chat.lifts(BENCH, kg, n=n, reps=1))
    said, *_ = asked(chat, "bench press")
    assert said == (f"{BENCH}: up 15 kg since {days(30, 30)}. {BENCH}: its best is up 10 kg since {days(20, 20)}. {BENCH}: estimated "
                    "max from 65 kg to 75 kg, 4 sessions so far.")


def test_less_help_is_said_as_help_and_not_as_a_loss(chat):
    for n, help_ in ((90, 25), (40, 25), (2, 20)):
        chat.send(**chat.lifts("Assisted Pull-Up", -help_, n=n))
    said, *_ = asked(chat, "assisted pull-up")
    assert said.startswith(f"Assisted Pull-Up: down 5 kg of help since {days(40, 40)}. Assisted Pull-Up: its best is down 5 kg of help "
                           f"since {days(90, 90)}. ")


@pytest.mark.parametrize("on", [(1,), (30,), (30, 24)])
def test_a_lift_with_only_one_end_has_no_change(chat, on):
    for n in on:
        chat.send(**chat.lifts(BENCH, 60, n=n, reps=1))
    said = call(chat.client, chat.token, "get_figures", show=["bench press"], over="12w")["results"][0]["says"][0]
    assert "since" not in said and "60 kg" in said


def test_food_goes_by_the_average_of_a_day(chat):
    for n in (*range(84, 91), 50, *range(1, 8)):
        chat.send(**food(("Rice", 2400 if n >= 84 else 1900, {}), n=n))
    said, note, _ = asked(chat, "calories")
    assert said.startswith(f"Food: down 500 kcal a day since the average of {days(111, 84)}, from 2,400 kcal to 1,900 kcal. Food: 1,900 "
                           "kcal a day on average, over 8 logged days, ")
    assert note == ""  # its bars are a day each, and one day of food against another says nothing of how it goes


def test_what_is_done_goes_by_its_figure_a_week(chat):
    for n in range(111, 0, -3):
        chat.send(**run(5, 20 if n >= 84 else 40, n=n))
    said, note, _ = asked(chat, "run")
    # Of the 12 weeks on the graph the first and the last have 2 runs each. The 4 weeks before them had 10 of 20 minutes.
    assert said.startswith(f"Running: no change since {days(83, 83)}. Running: up 40 min a week since the weeks of {days(111, 84)}, "
                           "from 50 min to 90 min. ") and note == f"No change since {days(83, 83)}"


def test_the_same_at_both_ends_is_no_change_and_names_no_two_figures(chat):
    for n in (*range(84, 91), *range(1, 8)):
        chat.send(**food(("Rice", 2000, {}), n=n))
    assert asked(chat, "calories")[0].startswith(f"Food: no change since the average of {days(111, 84)}. Food: 2,000 kcal a day on average, ")


def test_with_fewer_days_than_a_comparison_takes_nothing_is_said_of_how_food_went(chat):
    """7 days on each side (around.LEAST): one odd day is no average."""
    for n in (90, *range(1, 8)):
        chat.send(**food(("Rice", 400 if n == 90 else 1900, {}), n=n))
    assert asked(chat, "calories")[0].startswith("Food: 1,900 kcal a day on average, over 7 logged days, ")


def test_the_change_an_answer_begins_with_is_not_said_again_and_another_period_s_is(chat):
    for n, kg in ((370, 60), (90, 80), (30, 82.5), (20, 85), (10, 87.5), (2, 90)):
        chat.send(**chat.lifts(BENCH, kg, n=n, reps=1))

    def whole(over):
        return " ".join(call(chat.client, chat.token, "get_figures", show=["bench press"], over=over)["results"][0]["says"])
    twelve, year, four = whole("12w"), whole("1y"), whole("4w")
    assert "up 10 kg since" in twelve and "Over 12 weeks" not in twelve and "Over a year: +30 kg (+50%)." in twelve
    assert "up 30 kg since" in year and "Over a year" not in year and "Over 12 weeks: +10 kg (+13%)." in year
    assert "Over 12 weeks: +10 kg" in four and "Over a year: +30 kg" in four
