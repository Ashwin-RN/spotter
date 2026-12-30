"""What to eat for the goal a person has, read from a record and said to an assistant (contract card-says, "Calories"). The made-up
people of tests/test_worked.py, with their food, weigh-ins, cardio and goal in the stores the site uses. No network, no clock but
the test's: today is Thursday 17 December 2026."""
from datetime import timedelta

import pytest

from app import db, formatting, pieces, services, users, worked
from app.models import User
from app.services import memory, page_reads, reads_worked, subjects
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person  # noqa: F401 - fixtures
from tests.test_worked import WOBBLE


def live(diary, kg=80.0, food=2500, week=None, goal=77.0, by=None, run=0, walk=0, change=0.0, days=range(1, 28)):
    """27 days up to yesterday. week: what was eaten on the last 7. by: how many days from now the goal is for. run, walk: minutes
    on each Monday."""
    for n in range(28):
        diary.weigh(ago(n), round(kg - change * n / 21 + WOBBLE[n % 7], 1))
    for n in days:
        diary.eat(ago(n), food if week is None or n > 6 else week)
    for n in range(3, 28, 7):  # Mondays
        diary.lift(ago(n), ("Back Squat", 80, 5))
        for activity, minutes in (("Outdoor Run", run), ("Outdoor Walk", walk)):
            if minutes:
                diary.cardio(ago(n), activity, minutes)
    diary.save()
    if goal:
        ok(services.set_goal(diary.uid, {"kind": "bodyweight", "target_value": goal, **(
            {"target_date": (DAY + timedelta(days=by)).isoformat()} if by else {})}, "web"))
    return diary.uid


def read(uid, unsaid=(), on=None, over=None):
    with db.new_session() as s:
        user = s.get(User, uid)
        m = page_reads._Moment(s, user, pieces.Ask((pieces._want("food"),), (), on, over, (), False, None, False), users.today_for(user))
        m.unsaid = frozenset(unsaid)
        held = reads_worked.to_eat(m)
        return held, held and reads_worked.to_eat_says(m, held)


def test_a_runner_with_a_goal_has_the_figure_what_it_rests_on_and_3_ways(diary):
    held, says = read(live(diary, by=70, run=40))
    assert (held.found.case, held.found.kcal, held.movement) == (worked.WAYS, 2150, "Outdoor Run")
    assert says[:4] == [
        "About 2,150 kcal a day: 350 kcal less than you eat now.",
        "About 2,170 kcal a day loses the 0.3 kg a week your goal needs.",
        "You eat about 2,500 kcal a day, by the last 7 days. You burn about 2,500 kcal a day, by your own food and weight of the last 21 days.",
        "1 workout and 40 minutes of cardio a week are in what you burn, so nothing is added for them. The last 7 days had 1 workout "
        "and 40 minutes of cardio."]
    assert says[4] == ("Ways to the goal. 2,150 kcal a day: around 21 Feb 2027. Outdoor Run 110 minutes more a week: 22 Apr to 27 Aug 2027. "
                       "2,300 kcal a day and Outdoor Run 100 minutes more a week: 18 Feb to 8 Mar 2027.")


def test_who_logs_no_cardio_walks(diary):
    assert read(live(diary, by=70))[0].movement == "Outdoor Walk"


def test_the_movement_is_the_one_they_do_the_most_minutes_of_and_one_with_no_met_is_a_walk(diary):
    uid = live(diary, by=70, run=20, walk=50)
    assert read(uid)[0].movement == "Outdoor Walk"
    diary.mine("Kitchen dance", kind="cardio")
    diary.cardio(ago(2), "Kitchen dance", 500)
    diary.save()
    assert read(uid)[0].movement == "Outdoor Walk"


def test_it_is_of_today_whatever_days_are_asked_about(diary):
    uid = live(diary, by=70, run=40)
    now = read(uid)
    assert read(uid, on=(ago(20), ago(12))) == read(uid, on=(ago(1), ago(1))) == read(uid, over="1w") == now


@pytest.mark.parametrize("person_, case, first", [
    (dict(goal=None), worked.HOLDS, "About 2,500 kcal a day holds your weight."),
    (dict(goal=85.0), worked.HOLDS, "About 2,500 kcal a day holds your weight."),
    (dict(kg=78.6, food=2200, change=-0.87, by=56), worked.NO_CHANGE, "Nothing to change: stay at about 2,200 kcal a day."),
    (dict(kg=55.0, food=1100, goal=52.0, by=70), worked.UNDER_LOWEST,
     "You log about 1,100 kcal a day, and Spotter gives no figure under 1,200 kcal a day. Is all of your food logged?"),
    (dict(kg=55.0, food=1200, goal=52.0, by=70, change=0.3, walk=300), worked.AT_LIMITS, "Stay at about 1,200 kcal a day for now."),
    (dict(by=70, days=[*range(4, 28)]), worked.TOO_LITTLE, "About 2,170 kcal a day loses the 0.3 kg a week your goal needs."),
    (dict(by=70, days=range(1, 6)), worked.NOT_KNOWN, "How much to eat is not known yet."),
])
def test_each_case_has_an_answer_of_its_own_and_what_to_do(diary, person_, case, first):
    held, says = read(live(diary, **person_))
    assert (held.found.case, says[0]) == (case, first)
    assert len(says) > 1 and all(text.endswith((".", "?")) for text in says)
    assert ("Ways to the goal" in " ".join(says)) is bool(held.found.ways) is False


@pytest.mark.parametrize("person_", [dict(food=1400, walk=60), dict(food=1200, change=0.3, walk=300), dict(food=1400, days=range(4, 28))])
def test_a_pace_that_needs_less_than_1200_is_said_with_no_figure(diary, person_):
    held, says = read(live(diary, kg=55.0, goal=52.0, by=70, **person_))
    assert held.found.need < worked.LOWEST
    assert "The pace of your goal needs less than 1,200 kcal a day, and Spotter gives no figure that low." in says
    assert formatting.show(held.found.need, "kcal", unit=False) not in " ".join(says)


def test_at_both_limits_it_names_the_day_or_a_doctor(diary):
    _, says = read(live(diary, kg=55.0, food=1200, goal=52.0, by=70, change=-0.55, walk=300))
    assert "As you eat now you get there around 12 Apr 2027." in says and "doctor to say" not in says[3]
    assert "Spotter has no way to that which it can count on, inside 1,200 kcal a day and 300 minutes of cardio a week." in says


def test_where_they_never_get_there_no_later_day_is_offered(diary):
    says = " ".join(read(live(diary, kg=55.0, food=1200, goal=52.0, by=70, change=0.3, walk=300))[1])
    assert "As you eat now you do not get there. What is safe for you is for a doctor to say." in says and "later day" not in says


def test_with_no_goal_a_figure_under_1200_is_not_said_as_one_to_eat(diary):
    held, says = read(live(diary, kg=55.0, food=1100, goal=None))
    assert (held.found.kcal, says[0]) == (1200, "Less than 1,200 kcal a day holds your weight, and Spotter gives no figure that low. "
                                                "Is all of your food logged?")


def test_the_swings_are_named_only_when_the_gap_is_inside_them(diary):
    inside = " ".join(read(live(diary, kg=78.6, food=2200, change=-0.87, by=56))[1])
    assert "inside the normal swings of your scale, about 110 kcal a day" in inside


def test_a_gap_under_a_step_is_said_as_one(diary, monkeypatch):
    monkeypatch.setattr(worked, "swings", lambda *_: 5.0)
    held, says = read(live(diary, food=2500, week=2460, by=1800))  # a slow goal, and a week a little under what it needs
    assert held.found.case == worked.NO_CHANGE and "What is between them is under 50 kcal a day, too little to act on." in says


@pytest.mark.parametrize("days, more", [(range(4, 28), "2 more days"), (range(3, 28), "1 more day")])
def test_too_little_logged_says_how_much_is_missing(diary, days, more):
    says = read(live(diary, by=70, days=days))[1]
    assert f"The way there is not worked out yet: it takes {more} of food in the last 7." in says


def test_a_goal_too_soon_goes_by_a_gentle_pace_and_says_so(diary):
    _, says = read(live(diary, by=14))
    assert "About 1,880 kcal a day loses 0.56 kg a week, 0.7% of your weight." in says
    assert "Your goal's date needs over 1% of your weight a week, which is too fast." in says


def test_under_1500_the_doctor_is_named_and_a_goal_s_figure_says_who_it_is_not_for(diary):
    _, says = read(live(diary, kg=55.0, food=1400, goal=52.0, by=70, walk=60))
    assert worked.DOCTOR in says and "under 18, pregnant" in says[-1] and f"Look again after {worked.LOOK_AGAIN} weeks." in says[-1]


def test_what_is_not_to_be_brought_up_is_in_none_of_it(diary):
    uid = live(diary, by=70, run=40)
    assert read(uid, {"food"})[0] is None and read(uid, {"weight"})[0] is None
    text = " ".join(read(uid, {"cardio"})[1])
    assert "Outdoor Run" not in text and "cardio" not in text and "2,150 kcal a day: around" in text


def test_with_no_food_ever_logged_there_is_none(diary):
    assert read(live(diary, by=70, days=()))[0] is None


@pytest.mark.parametrize("question, about_food", [
    ("What should I eat?", True), ("Am I in a deficit?", True), ("What is my maintenance?", True), ("Am I in a calorie surplus?", True),
    ("How is my protein?", False), ("How is my bench?", False)])
def test_a_deficit_is_a_question_about_food(question, about_food):
    assert ("figure:food" in subjects.asked_about(question)) is about_food
