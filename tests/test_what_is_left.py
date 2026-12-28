"""No answer says that somebody is behind (contract one-way-in): ahead and on the line are said, and anything else is what is left and by
when. The status keeps its value, for the assistant alone. Synthetic data only; no network. The day is Thursday 17 December 2026."""
import json

import pytest

from app import db, services
from app.fitness_store import PlanGoal
from app.services import goals, log, page_reads, review
from tests.test_goals_as_said import BY, DAY, ago, diary, person, say, switched  # noqa: F401 - fixtures
from tests.test_pieces_reads import ask, said


def goal_of(uid):
    [one] = services.get_goals(uid)["goals"]
    return one


def moved(uid, start, target):
    """Its days, as set for real days ago: a test cannot save a goal on a day that is over."""
    with db.session_scope() as s:
        goal = s.query(PlanGoal).filter_by(user_id=uid).one()
        goal.start_date, goal.target_date = start, target


@pytest.fixture
def slow(person, diary):
    """From 84 kg to 80 kg in 80 days, set 40 days ago, so 82 kg on the line today. A weigh-in every 4 days, 0.1 kg less each
    time: 83 kg today, 0.175 kg a week, and so 82 kg by the day."""
    diary.weigh(ago(40), 84)
    diary.save()
    say(person, kind="bodyweight", target_value=80, target_date=BY)
    for n in range(1, 11):
        diary.weigh(ago(40 - 4 * n), round(84 - n / 10, 1))
    diary.save()
    moved(person, ago(40), ago(-40))
    return person


def test_a_goal_off_its_line_says_what_is_left_and_by_when(slow):
    held = goal_of(slow)
    assert (held["status"], held["vs_plan"]) == ("behind", "behind")  # the values stay, for a client that reads them
    assert held["plan_line"] == ("83 kg now, from 84 kg: 3 kg to go by Tue 26 Jan 2027. "
                                 "At the pace so far it would be 82 kg on that day.")
    assert goals.headline(held, DAY) == "Body weight 80 kg by Tue 26 Jan 2027."


def test_after_its_date_it_says_what_is_left_and_when_the_date_was(slow):
    moved(slow, ago(40), ago(2))
    assert goal_of(slow)["plan_line"] == "83 kg now, from 84 kg: 3 kg to go. The date was Tue 15 Dec."


def test_one_ahead_of_its_line_is_told_so(person, diary):
    diary.weigh(ago(40), 84)
    diary.save()
    say(person, kind="bodyweight", target_value=80, target_date=BY)
    diary.weigh(ago(1), 81)
    diary.save()
    moved(person, ago(40), ago(-40))
    assert goal_of(person)["plan_line"] == "81 kg now against 82 kg on the plan line today: 1 kg ahead."


def test_no_answer_says_the_word(slow):
    texts = [services.get_goals(slow)["summary"], review.get_trends(slow)["summary"], log.get_log_page(slow)["standing"]["trend"],
             *(json.dumps(page_reads.answer(slow, ask(slow, show))["results"]) for show in ("goals", "trends", "weight", "day"))]
    assert all("behind" not in text.lower() for text in texts), texts
    assert "3 kg to go by Tue 26 Jan" in said(page_reads.answer(slow, ask(slow, "goals")))


def test_an_assistant_is_told_how_to_say_it_beside_such_a_goal_and_nowhere_else(slow, make_user):
    """It can work the word out from the figures: with nothing beside them it said "behind plan on both goals" (a chat, 2026-12-28)."""
    assert log.get_log_page(slow)["standing"]["note"] == goals.HOW_SAID
    for show in ("goals", "weight", "trends"):
        assert goals.HOW_SAID in page_reads.answer(slow, ask(slow, show))["note"], show
    held = goal_of(slow)
    sent = {"goal_id": held["goal_id"], "target_value": 79.5, "revision": services.get_goals(slow)["goals"][0]["revision"]}
    assert services.set_goal(slow, sent, "claude")["note"] == goals.HOW_SAID and "note" not in services.set_goal(slow, {
        **sent, "target_value": 80, "revision": services.get_goals(slow)["goals"][0]["revision"]}, "web")
    assert goals.HOW_SAID not in page_reads.answer(slow, ask(slow, "sleep")).get("note", "")
    services.update_settings(slow, {"missed": "when_asked"}, "claude")  # its name is there, and nothing of where it stands
    quiet = page_reads.answer(slow, ask(slow, "trends"))
    assert "Goal: Body weight 80 kg by" in str(quiet) and goals.HOW_SAID not in quiet.get("note", "")
    fresh = make_user().id
    say(fresh, kind="bodyweight", target_value=80, target_date=BY)
    assert "note" not in log.get_log_page(fresh)["standing"]


def test_a_pace_that_ends_short_of_now_is_said_as_no_nearer(person, diary):
    """A lift's now is its best session, and its pace is of every one: 100 kg once and lighter since leads nowhere near 130 kg."""
    for n, kg in ((36, 80), (30, 80), (24, 80), (18, 80), (12, 100), (6, 80), (2, 80)):
        diary.lift(ago(n), ("Bench Press", kg, 1))
    diary.save()
    say(person, kind="lift", exercise="Bench Press", target_value=130, target_date=BY)
    moved(person, ago(40), ago(-40))
    line = goal_of(person)["plan_line"]
    assert "At the pace so far it comes no nearer by that day." in line and "it would be" not in line, line
