"""What is ahead of a thing with no goal (the figures rebuild, piece 1l): the days on which it may get to a figure, and the
figure it may get to by a day, by app.finish. Made-up records. And a goal's own answer, which says when it may be reached."""
from datetime import timedelta

import pytest

from app import finish, pieces, times
from app.services import goals, page_reads
from tests.test_figures_asked import one
from tests.test_figures_compared import said  # noqa: F401 - fixture
from tests.test_figures_past import clock, ok  # noqa: F401 - fixture
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_pieces_list import OWNER, TODAY
from tests.test_rebirth_memory import DAY, person  # noqa: F401 - fixtures


def read(text, today=TODAY):
    show, over, on, _ = times.named([text], None, None, lambda w: False, today=today)
    return pieces.named(show, over, on, OWNER, today=today)


@pytest.mark.parametrize("text, name", [
    ("bench to 120 kg", "lift:bench-press~at:120"), ("when will I bench 120 kg?", "lift:bench-press~at:120"),
    ("how long until I bench 100 kg", "lift:bench-press~at:100"), ("when will I weigh 75 kg", "weight~at:75"),
    ("weight to 165 lb", "weight~at:74.84"), ("waist to 80 cm", "waist~at:80"),
    ("running 5 km in 25 minutes", "activity:run~at:25-over-5"), ("run 5k in 24:30", "activity:run~at:24.5-over-5"),
    ("weight in 8 weeks", "weight~to-2027-02-16"), ("weight on 2027-03-01", "weight~to-2027-03-01"),
    ("weight by 1 March", "weight~to-2027-03-01"), ("bench by the end of March", "lift:bench-press~to-2027-03-31"),
    ("what will I weigh in 3 months", "weight~to-2027-03-22"), ("waist by 2027-02-01", "waist~to-2027-02-01")])
def test_what_is_ahead_is_one_name_and_its_link_opens(text, name):
    ask, missed = read(text)
    assert not missed and pieces.query(ask) == f"show={name}"
    assert pieces.read_link(f"show={name}", TODAY) == ask
    assert pieces.read_link(f"show={name}", TODAY + timedelta(days=900)) == ask  # a link lives for good


@pytest.mark.parametrize("text, name", [
    ("weight in the last 8 weeks", "show=weight&over=8w"), ("weight on 1 March", "show=weight:2026-03-01"),
    ("weight in June", "show=weight&on=2026-06-01,2026-06-30"), ("weight by Monday", "show=weight~monday")])
def test_a_time_that_has_been_is_still_that_time(text, name):
    assert pieces.query(read(text)[0]) == name


@pytest.mark.parametrize("text", ["food to 2000 kcal", "sleep to 8 hours", "bench to 120 minutes", "food in 8 weeks",
                                  "running in 8 weeks"])
def test_a_thing_with_nothing_ahead_says_what_has(text):
    ask, missed = read(text)
    assert not ask.wants and missed[0]["why"].startswith("What is ahead is given for one lift, body weight, a tape")


def test_a_figure_with_no_unit_is_in_the_persons_own():
    for text, pounds, name in (("bench to 225", True, "lift:bench-press~at:102.06"), ("bench to 225 kg", True, "lift:bench-press~at:225"),
                               ("bench to 225", False, "lift:bench-press~at:225"), ("waist to 80", True, "waist~at:80")):
        ask, missed = pieces.named([text], None, None, OWNER, today=TODAY, pounds=pounds)
        assert not missed and pieces.query(ask) == f"show={name}", text


def test_a_figure_and_a_day_are_two_questions():
    assert read("bench to 120 kg by 1 March")[1][0]["why"] == (
        "Ask for one of the two: bench to 120 kg, or the same thing by 2027-03-01 with no figure.")


@pytest.fixture
def moving(diary):
    """26 weeks and more, all a little rough: bench up, weight and waist down, 5 km faster."""
    for n in range(0, 200, 4):
        rough = (n * 7 % 11 - 5) / 10
        diary.lift(ago(n), ("Bench Press", round(100 - n * .1 + rough, 2), 1))
        diary.weigh(ago(n), round(80 + n * .02 + rough / 4, 2))
        diary.measure(ago(n), "waist", round(84 + n * .02 + rough / 4, 2))
        diary.cardio(ago(n), "Outdoor Run", round(28 + n * .02 + rough / 4, 2), 5)
    diary.save()
    return diary.uid


@pytest.mark.parametrize("sent, begins, goal", [
    ("bench to 110 kg", "Bench Press to 110 kg. ", {"kind": "lift", "exercise": "Bench Press", "target_value": 110}),
    ("weight to 78 kg", "Weight to 78 kg. ", {"kind": "bodyweight", "target_value": 78}),
    ("waist to 82 cm", "Waist to 82 cm. ", {"kind": "measurement", "measurement_kind": "waist", "target_value": 82}),
    ("running 5 km in 26 minutes", "Run", {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5,
                                                "target_value": 26})])
def test_the_day_is_the_one_a_goal_as_old_as_its_history_says(moving, clock, sent, begins, goal):
    [text] = one(moving, sent)
    assert text.startswith(begins) and "At the pace of the last 26 weeks it is most likely reached between" in text
    clock(ago(182))
    ok(goals.set_goal(moving, {**goal, "target_date": "2027-12-01"}, "web"))
    clock(DAY)
    [held] = goals.get_goals(moving, today=DAY)["goals"]
    assert text.endswith(held["projected_note"])


@pytest.mark.parametrize("what, unit, target", [("bench", "kg", 110), ("weight", "kg", 78), ("waist", "cm", 82)])
def test_the_figure_by_a_day_and_the_day_of_a_figure_are_one_answer(moving, what, unit, target):
    """The first day of a figure is the day by which that figure is the furthest it gets to."""
    import re
    first, last = re.search(r"between (.+?) and (.+?)\.", one(moving, f"{what} to {target} {unit}")[0]).groups()
    for said_day, edge in ((first, "most"), (last, "least")):
        day = next(DAY + timedelta(days=n) for n in range(1, 400) if page_reads.formatting.day(DAY + timedelta(days=n), DAY) == said_day)
        [text] = one(moving, f"{what} by {day.isoformat()}")
        low, high = map(float, re.search(rf"between ([0-9.]+) {unit} and ([0-9.]+) {unit}\.", text).groups())
        got = {("bench", "most"): high, ("bench", "least"): low}.get((what, edge), low if edge == "most" else high)
        assert abs(got - target) <= .15, (text, edge)


def test_what_is_not_moving_towards_it_and_what_is_there(moving):
    assert "it is not reached: it is not moving towards the target" in one(moving, "weight to 90 kg")[0]
    assert one(moving, "bench to 90 kg") == ["Bench Press to 90 kg: there already, in the last 28 days."]


def test_too_little_and_too_far_give_no_day_and_no_figure(diary):
    diary.weigh(ago(0), 80)
    diary.save()
    assert "Too early to give a day" in one(diary.uid, "weight to 75 kg")[0]
    assert "Too early to give a figure" in one(diary.uid, "weight in 8 weeks")[0]
    for n in range(1, 60, 3):
        diary.weigh(ago(n), round(80 + n * .03, 2))
    diary.save()
    assert "Too far off to give a figure" in one(diary.uid, "weight in 60 weeks")[0]
    assert "between" in one(diary.uid, "weight in 4 weeks")[0]


def test_a_record_gone_silent_gives_neither(diary):
    for n in range(60, 200, 4):
        diary.lift(ago(n), ("Bench Press", 100 - n * .1, 1))
    diary.save()
    for sent in ("bench to 110 kg", "bench to 80 kg", "bench in 8 weeks"):
        assert "Nothing logged since" in one(diary.uid, sent)[0] and "can be given" in one(diary.uid, sent)[0]


def test_a_time_needs_a_session_of_that_distance(moving):
    assert "No session of 10 km or more is logged" in one(moving, "running 10 km in 50 minutes")[0]


def test_a_day_that_has_come_says_so(moving):
    with page_reads.db.new_session():
        ask = pieces.read_link(f"show=weight~to-{DAY.isoformat()}", DAY)
        assert "no longer ahead" in str(page_reads.answer(moving, ask))


def test_view_opens_each_of_them_with_the_line_it_is_worked_out_from(moving):
    for name in ("lift:bench-press~at:110", "weight~to-2027-02-01", "waist~at:82", "activity:run~at:26-over-5"):
        ask = pieces.read_link(f"show={name}", DAY)
        title, lead, drawings = page_reads.read(moving, ask, page=True)
        assert "At the pace of the last 26 weeks" in lead, (title, lead)
        assert [d.picture for d in drawings] == ["strips"], name


def test_under_12_weeks_a_lift_by_a_day_has_one_end_alone(diary):
    for n in range(0, 60, 3):
        diary.lift(ago(n), ("Bench Press", round(100 - n * .1 + n % 2, 2), 1))
        diary.cardio(ago(n), "Outdoor Run", 30, 5)
    diary.save()
    [text] = one(diary.uid, "bench in 4 weeks")
    assert "it most likely gets no higher than" in text and text.endswith("The other end is not clear yet.")


# ================================================================ a goal's own answer

GOALS = {"bench": {"kind": "lift", "exercise": "Bench Press", "target_value": 110},
         "weight": {"kind": "bodyweight", "target_value": 78}}


@pytest.mark.parametrize("what", GOALS)
def test_a_goal_says_what_is_left_then_when_then_the_plan(moving, clock, what):
    clock(ago(120))
    goal = ok(goals.set_goal(moving, {**GOALS[what], "target_date": "2027-12-01"}, "web"))["id"]
    clock(DAY)
    [held] = goals.get_goals(moving, today=DAY)["goals"]
    told = one(moving, f"goal:{goal}")
    at = told.index(held["projected_note"])
    assert "left, from" in told[at - 1] and told[at + 1] == held["plan_line"]


def test_looking_back_a_goal_says_what_it_said_that_day(diary, clock):
    def weigh(first, last, pace):
        for n in range(first, last, -3):
            diary.weigh(ago(n), round(80 + n * pace + n % 2 / 5, 2))
        diary.save()
    clock(ago(120))
    weigh(200, 120, .02)
    goal = ok(goals.set_goal(diary.uid, {**GOALS["weight"], "target_date": "2027-12-01"}, "web"))["id"]
    weigh(120, 30, .02)
    clock(ago(30))
    [held] = goals.get_goals(diary.uid, today=ago(30))["goals"]
    clock(DAY)
    weigh(27, 0, .1)
    [today] = goals.get_goals(diary.uid, today=DAY)["goals"]
    back = then(diary.uid, f"goal:{goal}", (ago(60), ago(30)))
    was, now = (f"As of Tue 17 Nov: {g['projected_note'][0].lower()}{g['projected_note'][1:]}" for g in (held, today))
    assert was in back and now not in back
    assert back[back.index(was) - 1].endswith(" on 17 Nov.")


def test_a_goal_reached_names_the_session_that_reached_it_then_and_now(diary, clock):
    """Looking back it is that period's own: a later and better session is not June's."""
    def lift(*sessions):
        for n, kg in sessions:
            diary.lift(ago(n), ("Bench Press", kg, 1))
        diary.save()
    lift((90, 80), (80, 90))
    clock(ago(70))
    goal = ok(goals.set_goal(diary.uid, {**GOALS["bench"], "target_value": 100, "target_date": "2027-12-01"}, "web"))["id"]
    lift((50, 101), (10, 120))
    clock(DAY)
    now, back = one(diary.uid, f"goal:{goal}"), then(diary.uid, f"goal:{goal}", (ago(60), ago(40)))
    for told, n in ((now, 10), (back, 50)):
        named = [x for x in told if x.startswith("Reached on ")]
        assert len(named) == 1 and page_reads.formatting.day(ago(n), DAY) in named[0] and "in one session" in named[0], told


def then(uid, show, on):
    ask, missed = page_reads.asked(uid, [show], None, on)
    assert not missed, missed
    return [x for r in page_reads.answer(uid, ask)["results"] for x in r["says"]]
