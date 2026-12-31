"""app/charts.py, and the chart data app.services.progress builds for it."""

import json
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import charts, db, drawn, services, users
from tests.live import Goal
from app.services import body, lifts
from app.services.goals import goal_numbers, load_numbers
from app.services.progress import bodyweight_chart, lift_chart
from evals.four_weeks import four_weeks

from . import text_rules as tr

SVG = "{http://www.w3.org/2000/svg}"


# ---------------------------------------------------------------- the data, from the services

def day(user, offset):
    return (users.today_for(user) + timedelta(days=offset)).isoformat()


def numbers_for(user):
    today = users.today_for(user)
    with db.new_session() as s:
        history = lifts.history(s, user.id, today)
        weighed = body.weigh_ins(s, user.id, today)
        goals = list(s.scalars(select(Goal).where(Goal.user_id == user.id, Goal.status == "open")
                               .options(selectinload(Goal.exercise))))
        loaded = load_numbers(s, user.id, today, goals, lift_history=history)
        return history, weighed, goals, goal_numbers(goals, loaded, today), today


def test_the_lift_chart_follows_the_goal_lift_and_draws(make_user):
    user = make_user()
    for days_ago, kg in ((20, 60), (15, 62.5), (10, 65), (5, 67.5)):
        services.log_lifts(user.id, {"date": day(user, -days_ago), "sets": [
            {"exercise": "Back Squat", "weight_kg": kg, "reps": 5}]}, "claude")
    for days_ago in (12, 9, 6, 3, 2):
        services.log_lifts(user.id, {"date": day(user, -days_ago), "sets": [
            {"exercise": "Bench Press", "weight_kg": 40, "reps": 8}]}, "claude")
    history, _, _, numbers, _ = numbers_for(user)
    assert lift_chart(history, numbers)["lift"] == "Bench Press"  # the most points, with no goal
    services.set_goal(user.id, {"kind": "lift", "exercise": "Back Squat", "target_value": 100,
                                "target_date": day(user, 56)}, "claude")
    history, _, _, numbers, _ = numbers_for(user)
    chart = lift_chart(history, numbers)
    assert chart["lift"] == "Back Squat" and "choices" not in chart
    assert chart["goal"]["target_kg"] == 100 and chart["goal"]["projected"] is not None
    assert lift_chart(history, numbers, "Bench Press")["goal"] is None
    assert lift_chart({"points": {}}, []) is None


@pytest.mark.parametrize("what, level, target, due, drawn", [
    ("on the way", lambda w: 80 + 1.8 * w, 125, 84, True), ("stalled", lambda w: 80 + 4.5 * min(w, 8), 140, 84, False),
    ("sliding", lambda w: 120 - 1.2 * w, 140, 84, False), ("reached", lambda w: 100 + 3 * w, 140, 84, False)])
def test_the_lift_page_draws_a_line_ahead_only_where_the_goals_card_does(make_user, what, level, target, due, drawn):
    """And to where the days say the lift stands by then: a stalled lift is not drawn on up its straight line."""
    user = make_user()
    for week in range(17):
        for d in (0, 3):
            services.log_lifts(user.id, {"date": day(user, d - 3 - 7 * (16 - week)), "sets": [
                {"exercise": "Back Squat", "weight_kg": round(level(week) / 2.5) * 2.5, "reps": 1}]}, "claude")
    assert "error" not in services.set_goal(user.id, {"kind": "lift", "exercise": "Back Squat", "target_value": 200,
                                                      "target_date": day(user, due)}, "claude")
    with db.new_session() as s:  # set 16 weeks ago, whatever it is now
        goal = s.scalar(select(Goal).where(Goal.user_id == user.id))
        goal.target_value, goal.start_date, goal.start_value = target, date.fromisoformat(day(user, -112)), level(0)
        s.commit()
    history, _, _, [found], today = numbers_for(user)
    [card] = services.goal_charts(user.id)["goals"]
    on_page = lift_chart(history, [found])["goal"]["projected_range"]
    assert (card["projected_range"] is not None, on_page is not None) == (drawn, drawn), found["projected_note"]
    if what == "stalled":
        assert found["status"] == "behind" and abs(found["projection"]["projected"] - 116) < 5


def test_the_bodyweight_chart_for_a_weight_loss_goal(make_user):
    user = make_user()
    for days_ago, kg in ((40, 88), (30, 87.2), (20, 86.5), (10, 86), (3, 85.5), (0, 85.5)):
        services.log_bodyweight(user.id, {"kg": kg, "date": day(user, -days_ago)}, "claude")
    services.set_goal(user.id, {"kind": "bodyweight", "target_value": 82, "target_date": day(user, 60)}, "claude")
    _, weighed, goals, _, today = numbers_for(user)
    chart = bodyweight_chart(weighed, goals, today)
    assert len(chart["points"]) == 6 and "average" not in chart
    assert chart["goal"]["target_kg"] == 82 and chart["latest"]["kg"] == 85.5


def test_the_real_chart_data_is_the_weigh_ins_as_they_were_logged(make_user):
    """A point a day, each the weigh-in itself, with nothing smoothed beside it, and the drawing reads each of them."""
    user = make_user()
    logged = ((20, 88), (15, 87.2), (10, 86.5), (5, 86), (0, 85.55))
    for days_ago, kg in logged:
        services.log_bodyweight(user.id, {"kg": kg, "date": day(user, -days_ago)}, "claude")
    _, weighed, goals, _, today = numbers_for(user)
    chart = bodyweight_chart(weighed, goals, today)
    assert chart["points"] == [{"date": day(user, -days_ago), "kg": kg} for days_ago, kg in logged]
    assert (chart["by"], chart["first"], chart["latest"]) == ("day", chart["points"][0], chart["points"][-1])
    assert [figure for _, _, _, figure in weight_reads(drawn.weight(chart, "w", today=today))] == [
        "88\u00a0kg", "87.2\u00a0kg", "86.5\u00a0kg", "86\u00a0kg", "85.55\u00a0kg"]


def weight_reads(drawing) -> list[list]:
    """What a finger reads along a drawing of body weight: [[across, down, the day, the figure, ...]]."""
    return json.loads(ET.fromstring(str(drawing)).get("data-points"))


def test_no_bodyweight_chart_under_two_weigh_ins(make_user):
    user = make_user()
    services.log_bodyweight(user.id, {"kg": 80}, "claude")
    _, weighed, goals, _, today = numbers_for(user)
    assert bodyweight_chart(weighed, goals, today) is None


def test_the_bodyweight_chart_takes_its_window(make_user):
    """Stage 6, section D: bodyweight_chart's since draws only the weigh-ins from that date on, while the
    smoothed value stays the line over every weigh-in."""
    user = make_user()
    for days_ago, kg in ((40, 88), (30, 87.2), (20, 86.5), (10, 86), (3, 85.5), (0, 85.5)):
        services.log_bodyweight(user.id, {"kg": kg, "date": day(user, -days_ago)}, "claude")
    _, weighed, goals, _, today = numbers_for(user)
    every = bodyweight_chart(weighed, goals, today)
    window = bodyweight_chart(weighed, goals, today, since=today - timedelta(days=27))
    assert window["points"] == every["points"][-4:]  # the same smoothed values: ewma over every weigh-in
    assert bodyweight_chart(weighed, goals, today, since=today - timedelta(days=1)) is None  # one in the window


# ---------------------------------------------------------------- stage 6: the chart look, every chart
# Hand-made data in the shapes the reads return: get_trends bodyweight.series, trends.get_days days (E2),
# goals.goal_charts goals (E1) and cardio.get_cardio sessions (E3).

# A character's width in ems, by kind: IBM Plex Sans 400 as measured 2026-12-02, the widest of each kind.
EMS = {"digit": 0.6, "narrow": 0.4, "upper": 0.71, "lower": 0.58}
# M, W, m and w are far wider than the rest: Plex Sans 400's own widths as measured 2026-12-02, so a label
# holding them is caught if it leaves the canvas.
WIDE_EMS = {"M": 0.82, "W": 0.9, "m": 0.88, "w": 0.77}


def test_the_width_estimate_is_on_the_wide_side_for_m_and_w():
    """charts.text_width counts M, W, m and w at least as wide as the real glyphs, so a date such as
    "Wed 27 May" or a "65 bpm" tick is given the room it takes."""
    for ch, real in WIDE_EMS.items():
        assert charts.text_width(ch, 1) >= real, ch


# ---------------------------------------------------------------- every chart from the real reads
# The four-week account (evals/four_weeks.py) on its fixed day, an empty account, and an account with one entry of
# each kind. Each desc holds exactly show of the read's own figures (T7); parsed holds every label.

NOW = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)  # a Tuesday: tests/test_four_weeks.py's fixed day
FIXED = date(2026, 11, 10)


@pytest.fixture
def fixed_clock(monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: NOW)


@pytest.fixture
def seeded(make_user, fixed_clock):
    user = make_user()
    assert "error" not in four_weeks(user.id)
    assert users.today_for(user) == FIXED
    return user


@pytest.fixture
def one_of_each(make_user, fixed_clock):
    """One entry of each kind, today: a weigh-in, a food entry, a lift session, a cardio session with a
    distance, a measurement, and a body weight goal."""
    user = make_user()
    for result in (services.log_bodyweight(user.id, {"kg": 80.4}, "claude"),
                   services.log_food(user.id, {"entries": [{"description": "Dal", "kcal": 450}]}, "claude"),
                   services.log_lifts(user.id, {"sets": [{"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]},
                                      "claude"),
                   services.log_cardio(user.id, {"exercise": "Outdoor Run", "minutes": 30, "distance_km": 5},
                                       "claude"),
                   services.log_measurement(user.id, {"kind": "waist", "value": 86.5}, "claude"),
                   services.set_goal(user.id, {"kind": "bodyweight", "target_value": 77,
                                               "target_date": "2027-01-05"}, "claude")):
        assert "error" not in result, result
    return user


def test_the_weight_of_get_trends_is_the_weigh_ins_as_they_were_logged(seeded):
    """The seed's 28 weigh-ins, one a day: the series is each of them, now is the last one, and nothing is smoothed."""
    weight = services.get_trends(seeded.id)["bodyweight"]
    _, weighed, _, _, _ = numbers_for(seeded)
    assert weight["series"] == [{"date": one.date.isoformat(), "kg": one.kg} for one in weighed]
    assert len(weighed) == weight["weigh_ins_28d"] == 28
    assert [weight["series"][n]["kg"] for n in (0, -1)] == [79.9, 78.6]
    assert (weight["now"], weight["now_on"]) == (78.6, "2026-11-10") and "smoothed" not in weight


def test_the_body_weight_chart_as_progress_calls_it(seeded):
    from app import web

    # A weigh-in older than the seed's four weeks: the page draws the 28 days only.
    assert "error" not in services.log_bodyweight(seeded.id, {"kg": 81.5, "date": "2026-10-01"}, "claude")
    chart = web._trend(seeded.id)["bodyweight"]
    trends = services.get_trends(seeded.id)
    assert chart["points"] == trends["bodyweight"]["series"]  # since 28 days back: the same points
    assert chart["points"][0]["date"] == "2026-10-14"
    drawing = drawn.weight(chart, "body-weight-line", today=FIXED, height=124)
    trail = ET.fromstring(str(drawing))
    [root] = trail.findall(f"{SVG}svg") or trail.findall("svg")
    title, desc = list(root)[:2]
    assert root.get("role") == "img" and title.text == "Body weight"
    # From the first weigh-in of the 28 days to the latest one, each as it was logged.
    assert desc.text == ("From 79.9 kg on 14 Oct to 78.6 kg on 10 Nov. Goal 77 kg. "
                         "28 weigh-ins from 14 Oct to 10 Nov. Latest 78.6 kg on 10 Nov.")
    assert not tr.check(desc.text, "page"), tr.check(desc.text, "page")
    assert len([c for c in root.iter() if c.tag.endswith("circle") and c.get("class") == "weighed"]) == 28
    reads = weight_reads(drawing)
    assert len(reads) == 28 and [read[2:] for read in (reads[0], reads[-1])] == [
        ["14 Oct", "79.9\u00a0kg"], ["10 Nov", "78.6\u00a0kg"]]


def test_of_two_open_body_weight_goals_the_progress_chart_draws_the_one_set_first(make_user, fixed_clock):
    """Both goals are kept open (set_goal warns of the first); Progress' chart reads the open goals by id, so it
    draws the lower id's target, whichever the database gives first. web._trend is progress.bodyweight_view."""
    from app import web
    from app.services import progress

    user = make_user()
    for days_ago, kg in ((3, 86), (0, 85)):
        assert "error" not in services.log_bodyweight(user.id, {"kg": kg, "date": day(user, -days_ago)}, "claude")
    first = services.set_goal(user.id, {"kind": "bodyweight", "target_value": 80, "target_date": day(user, 60)},
                              "claude")
    second = services.set_goal(user.id, {"kind": "bodyweight", "target_value": 75, "target_date": day(user, 90)},
                               "claude")
    assert first["id"] < second["id"] and any(f"(id {first['id']})" in w for w in second["warnings"])
    assert [g["goal_id"] for g in services.get_goals(user.id)["goals"]] == [first["id"], second["id"]]
    chart = web._trend(user.id)["bodyweight"]
    assert chart["goal"] == {"target_kg": 80, "target_date": day(user, 60)}
    assert progress.bodyweight_view(user.id) == {"bodyweight": chart}
    assert progress.bodyweight_view(987654) == {"bodyweight": None}


def test_the_lift_charts_from_get_progress(seeded):
    from app import web

    read = services.get_progress(seeded.id, "Back Squat")
    lift = read["lift"]
    chart = lift_chart(web._lift_points(lift), lift["goals"], lift["exercise"])
    today = date.fromisoformat(read["today"])
    points = lift["estimated_max_over_time"]
    assert [(p["date"], p["value"]) for p in chart["points"]] == [(p["date"], p["estimated_max_kg"]) for p in points]
    assert chart["latest"] == chart["points"][-1] and chart["goal"]["target_kg"] == lift["goals"][0]["target_value"]
    pull = services.get_progress(seeded.id, "Pull-Up")["lift"]
    assert lift_chart(web._lift_points(pull), pull["goals"], pull["exercise"]) is None  # no added weight: no chart
    with db.new_session() as s:
        assert lifts.history(s, seeded.id, today)["reps_only"]["Pull-Up"]["reps"] == 6


def test_every_chart_is_empty_on_an_empty_account(make_user, fixed_clock):
    from app import web

    user = make_user()
    today = date.fromisoformat(services.get_days(user.id)["today"])
    assert not (services.get_trends(user.id).get("bodyweight") or {}).get("series")
    assert web._trend(user.id)["bodyweight"] is None
    assert services.goal_charts(user.id)["goals"] == []
    run = services.get_cardio(user.id, "Outdoor Run")
    assert run["sessions"] == []
    squat = services.get_progress(user.id, "Back Squat")["lift"]
    assert lift_chart(web._lift_points(squat), squat["goals"], squat["exercise"]) is None


def test_one_entry_of_each_kind_draws_what_one_point_can(one_of_each):
    from app import web

    user = one_of_each
    trends, days = services.get_trends(user.id), services.get_days(user.id)
    today = date.fromisoformat(days["today"])
    assert len(trends["bodyweight"]["series"]) == 1  # one weigh-in: the page says the chart starts from the second
    assert web._trend(user.id)["bodyweight"] is None
    assert [d["kcal"] for d in days["days"][-2:]] == [None, 450]
    run = services.get_cardio(user.id, "Outdoor Run")
    assert len(run["sessions"]) == 1
    squat = services.get_progress(user.id, "Back Squat")["lift"]
    assert [p["date"] for p in lift_chart(web._lift_points(squat), squat["goals"], squat["exercise"])["points"]] == ["2026-11-10"]
    [goal] = services.goal_charts(user.id)["goals"]
    assert goal["plan_line"] and len(goal["path"]["actual"]) == 1


def test_a_goal_with_nothing_logged_says_so_from_the_real_read(make_user, fixed_clock):
    """A goal set from a given start with nothing logged: plan_line is null, so the desc says nothing is
    logged and gives no now figure."""
    user = make_user()
    assert "error" not in services.set_goal(user.id, {"kind": "measurement", "measurement_kind": "waist",
                                                      "target_value": 84, "target_date": "2027-02-02",
                                                      "start_value": 90}, "claude")
    [goal] = services.goal_charts(user.id)["goals"]
    assert goal["plan_line"] is None and goal["latest"] is None
