"""Days ahead and limits (the figures rebuild, the last part of piece 1p): what a line that does not move says, which side of a
lift's line its best stands on, a claim that needs its own step to matter, one stored figure for what is asked and what is
logged, what a time is counted from, a goal of an earlier year, and the runs and the height of every line over time. Made-up
records in the switched stores. No network, no clock but the test's."""
import html
import json
import random
import re
from datetime import date, datetime, timedelta, timezone

import pytest

from app import chance, charts, day_rules, db, drawn, finish, formatting, pieces, times
from app.services import data, exercises_own, goals, page_reads
from tests.test_figures_past import clock, says  # noqa: F401 - clock is a fixture
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_pieces_list import OWNER, TODAY  # Tuesday 22 December 2026
from tests.test_rebirth_memory import DAY, ok, person  # noqa: F401 - fixtures

D0 = date(2026, 1, 5)


def on(n: int) -> date:
    return D0 + timedelta(days=n)


# ================================================================ a line that does not move

def lifts_of(per_day: float, days: int = 120, good: float = 6.0, start: float = 100.0) -> list[tuple[date, float]]:
    """A session each third day on a straight line, one in 4 of them a good day."""
    return [(on(d), start + per_day * d + (good if i % 4 == 0 else -good / 3)) for i, d in enumerate(range(0, days, 3))]


@pytest.mark.parametrize("per_day", [0.0, -0.03])
@pytest.mark.parametrize("past", [0.5, 3.0, 5.5, 20.0])
def test_a_line_that_is_flat_or_goes_away_has_no_day_and_is_behind(per_day, past):
    """However near the readings have come: under the best of them, at the line, or far past both."""
    points, today = lifts_of(per_day), on(119)
    target = 100 + 119 * per_day + past
    found = finish.ahead(points, today, target, False, best=1, since=D0)
    assert found.why == "away" and (found.first, found.middle, found.last) == (None,) * 3
    assert finish.status(found, today, today + timedelta(days=200), D0, True) == "behind"
    assert "any day now" not in finish.said(found, today) and "no day can be given" in finish.said(found, today)


def test_a_line_that_moves_towards_a_target_it_has_touched_may_be_there_any_day():
    found = finish.ahead(lifts_of(0.05), on(119), 109.0, False, best=1, since=D0)
    assert found.why is None and found.first == on(119)


# ================================================================ the side a best stands on

def best_of_28(points, today, highest: bool) -> float:
    near = [v for d, v in points if (today - d).days < 28]
    return max(near) if highest else min(near)


@pytest.mark.parametrize("kind, highest", [("lift", True), ("cardio_best", False)])
@pytest.mark.parametrize("per_day", [0.06, -0.06])
def test_a_best_stands_on_its_own_side_whichever_way_the_line_goes(kind, highest, per_day):
    """found.now is where the best stands: above the line for a lift that rises or falls, under it for a time."""
    points, today = lifts_of(per_day, good=6.0 if highest else -6.0), on(119)
    lower = per_day < 0
    found = finish.ahead(points, today, 90.0 if lower else 110.0, lower, best=finish.BEST[kind], since=D0)
    line = finish.pace(points, today, D0).now
    assert (found.now > line + 2) == highest and (found.now < line - 2) == (not highest)
    assert abs(found.now - best_of_28(points, today, highest)) < 2.5


def test_a_falling_lift_gets_to_a_figure_after_its_line_does():
    """Its best is the last of it to come down to a figure, so the first day is never before the line's own."""
    points, today = lifts_of(-0.06), on(119)
    best, line = (finish.ahead(points, today, 88.0, True, best=b, since=D0) for b in (finish.BEST["lift"], 0))
    assert best.middle > line.middle and best.first >= line.first


# ================================================================ a claim and the two averages

def test_a_claim_is_never_against_the_averages_nor_on_a_step_under_the_least():
    """2,000 made-up records that drift, with the days on each side bunched: the averages say one thing and the step that is
    left once the drift is out another."""
    rolls, claims = random.Random(20261225), 0
    for _ in range(2000):
        days, drift = rolls.choice((60, 120, 240)), rolls.uniform(-6, 6)
        lean, step, side, points = rolls.uniform(-.5, .5), rolls.choice((0, .2, .6)), False, []
        for n in range(days):
            if rolls.random() < .5:
                side = rolls.random() < .5 + lean * (n / days - .5) * 2
            points.append((on(n), side, 80 + drift * n / days + step * side + rolls.gauss(0, .15)))
        small = .4
        claim = chance.claim(points, small)
        if claim:
            claims += 1
            first, second = ([v for _, on_, v in points if on_ is s] for s in (True, False))
            apart = sum(first) / len(first) - sum(second) / len(second)
            assert claim * apart > small
            assert chance.clear(points, small) == claim
    assert claims > 100


def test_a_step_past_luck_and_under_the_least_is_no_claim():
    points = [(on(n), n % 2 == 0, 80 + .3 * (n % 2 == 0) + n * .001) for n in range(60)]
    assert chance.clear(points) == 1 and chance.clear(points, .4) == 0 and chance.claim(points, .4) == 0
    assert chance.claim(points, .2) == 1


# ================================================================ one stored figure

@pytest.fixture
def pounds(diary):
    """A person who keeps weights in pounds and distances in miles."""
    from app.models import User
    with db.session_scope() as s:
        user = s.get(User, diary.uid)
        user.weight_unit, user.distance_unit = "lb", "mi"
    return diary


@pytest.mark.parametrize("miles", [1, 3.1, 5, 6.2, 10, 13.1, 26.2, 31.07])
def test_a_run_of_so_many_miles_is_one_of_so_many_miles(pounds, miles):
    from app.services import cardio
    ok(cardio.log_cardio(pounds.uid, {"exercise": "Outdoor Run", "distance_mi": miles, "minutes": 8.0 * miles,
                                      "date": ago(1).isoformat()}, "claude"))
    [said] = [r["says"] for r in answer(pounds.uid, f"running {miles} miles in {round(8.5 * miles)} minutes")][:1]
    assert "there already" in said[0], said


@pytest.mark.parametrize("lb", [135, 165, 185, 225, 315, 402.5])
def test_a_lift_of_so_many_pounds_is_one_of_so_many_pounds(pounds, lb):
    from app.services import lifts
    ok(lifts.log_lifts(pounds.uid, {"date": ago(1).isoformat(), "sets": [
        {"exercise": "Bench Press", "weight_lb": lb, "reps": 1}]}, "claude"))
    assert "there already" in answer(pounds.uid, f"bench to {lb} lb")[0]["says"][0]


@pytest.mark.parametrize("lb", [150.3, 165, 180, 203.4])
def test_a_weight_of_so_many_pounds_is_reached_by_a_goal_and_by_the_question(pounds, lb):
    """The switched store keeps a weigh-in's exact kg, and a target at 2 dp: both are read at the step a target is kept at."""
    for n in range(40, 6, -2):
        pounds.weigh(ago(n), (lb + n / 4) * formatting.LB)
    pounds.save()
    set_ = ok(goals.set_goal(pounds.uid, {"kind": "bodyweight", "target_value": lb, "weight_unit": "lb",
                                          "target_date": (DAY + timedelta(days=90)).isoformat()}, "claude"))
    for n in range(6, -1, -1):
        pounds.weigh(ago(n), lb * formatting.LB)
    pounds.save()
    [held] = goals.get_goals(pounds.uid, today=DAY)["goals"]
    assert set_ and held["status"] == "reached" and held["needed_per_week"] == 0
    assert "there already" in answer(pounds.uid, f"weight to {lb} lb")[0]["says"][0]


@pytest.mark.parametrize("lb", [150.3, 165, 180, 203.4])
def test_a_day_at_a_limit_said_in_pounds_is_at_it(pounds, lb):
    """12 days at the limit and 12 a little under it: a day at 180 lb is not under 180 lb, and is one of 180 lb or more."""
    for n in range(24):
        pounds.weigh(ago(n), (lb - 3 * (n % 2)) * formatting.LB)
        pounds.lift(ago(n), ("Bench Press", 60, 5))
    pounds.save()
    for asked, near, far in (("under {} lb", "with weight under {} lb", "with it at {} lb or more"),
                             ("of {} lb or more", "with weight at {} lb or more", "with it under {} lb")):
        said = answer(pounds.uid, f"bench by weight {asked.format(lb)}")[0]["says"][0]
        assert f"on 12 days {near.format(lb)}" in said and f"on 12 days {far.format(lb)}" in said, said


@pytest.mark.parametrize("miles", [3.1, 6.2, 10, 13.1])
def test_a_goal_named_again_in_its_own_miles_is_the_same_goal(pounds, miles):
    from app.services import cardio
    ok(cardio.log_cardio(pounds.uid, {"exercise": "Outdoor Run", "distance_mi": miles, "minutes": 100, "date": ago(1).isoformat()}, "claude"))
    sent = {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_mi": miles, "target_value": 90,
            "target_date": (DAY + timedelta(days=90)).isoformat()}
    made = ok(goals.set_goal(pounds.uid, sent, "claude"))
    ok(goals.set_goal(pounds.uid, {"goal_id": made["id"], "distance_mi": miles, "target_value": 88}, "claude"))


def answer(uid, *show, over=None, on=None):
    ask, missed = page_reads.asked(uid, list(show), over, on)
    assert not missed, missed
    return page_reads.answer(uid, ask)["results"]


# ================================================================ what a time is counted from

def days_of(text, today=TODAY):
    span = times.read(text, today)
    return span and (span.first.isoformat(), span.last.isoformat())


@pytest.mark.parametrize("text", ["3 m", "over 30 m", "30m", "last 3 m", "the last 6 m"])
def test_m_is_never_months(text):
    assert times.read(text, TODAY) is None and times.ahead(f"weight in {text}", TODAY)[1] is None


def test_a_carry_over_so_many_metres_is_no_period():
    names, over, on, missed = times.named("farmer's carry over 30 m", None, None, lambda w: False, today=TODAY)
    assert (over, on) == (None, None)


@pytest.mark.parametrize("text, days", [
    ("2 weeks ago to last week", ("2026-12-07", "2026-12-20")), ("2 months ago to last month", ("2026-10-01", "2026-11-30")),
    ("3 months ago to last month", ("2026-09-01", "2026-11-30")), ("last year to this year", ("2025-01-01", "2026-12-22")),
    ("last month to last week", ("2026-11-01", "2026-12-20")), ("last week to this week", ("2026-12-14", "2026-12-22")),
    ("last month to this month", ("2026-11-01", "2026-12-22")), ("3 weeks ago to yesterday", ("2026-11-30", "2026-12-21")),
    ("yesterday to today", ("2026-12-21", "2026-12-22")), ("month before last to last month", ("2026-10-01", "2026-11-30")),
    # a name with no year is the one before the other end, as it was
    ("december to january", ("2025-12-01", "2026-01-31")), ("monday to friday", ("2026-12-14", "2026-12-18")),
    ("q4 to q1", ("2025-10-01", "2026-03-31")), ("1 december to 15 january", ("2025-12-01", "2026-01-15"))])
def test_an_end_said_from_now_is_counted_from_now(text, days):
    assert days_of(text) == days


@pytest.mark.parametrize("today, text, days", [
    (date(2027, 1, 3), "29 december", ("2026-12-29",) * 2), (date(2027, 3, 5), "since 29 february", ("2024-02-29", "2027-03-05")),
    (date(2028, 2, 29), "29 february", ("2028-02-29",) * 2), (date(2028, 2, 28), "29 february", ("2024-02-29",) * 2),
    (date(2026, 12, 25), "25 december", ("2026-12-25",) * 2),
    (date(2026, 12, 24), "25 december", ("2025-12-25",) * 2)])
def test_a_day_with_no_year_is_the_latest_there_has_been(today, text, days):
    assert days_of(text, today) == days


@pytest.mark.parametrize("today, text, day", [
    (date(2026, 12, 25), "by 1 march", "2027-03-01"), (date(2026, 12, 25), "by 25 december", "2027-12-25"),
    (date(2026, 12, 25), "by 26 december", "2026-12-26"), (date(2026, 12, 25), "by 29 february", "2028-02-29"),
    (date(2026, 12, 31), "by the end of december", "2027-12-31"), (date(2026, 12, 30), "by the end of december", "2026-12-31"),
    (date(2026, 2, 28), "by the end of february", "2027-02-28"), (date(2027, 2, 28), "by the end of february", "2028-02-29"),
    (date(2026, 12, 25), "by the end of march 2028", "2028-03-31"), (date(2026, 12, 25), "on 1 march 2027", "2027-03-01")])
def test_a_day_to_come_with_no_year_is_the_next_there_is(today, text, day):
    assert times.ahead(f"weight {text}", today) == ("weight", date.fromisoformat(day))


def test_every_day_of_5_years_reads_the_nearest_day_on_the_side_asked_for():
    for n in range(0, 5 * 365, 3):
        today = date(2026, 1, 1) + timedelta(days=n)
        for said in ("29 february", "1 march", "31 december", "15 june"):
            back = times.read(said, today)
            _, ahead = times.ahead(f"weight by {said}", today)
            assert back.last <= today < ahead, (today, said)
            assert (ahead - back.last).days <= (1461 if said == "29 february" else 366), (today, said)


@pytest.mark.parametrize("over, on, link", [
    ("2026-06-15", None, "on=2026-06-15,2026-12-22"), ("15 June", None, "on=2026-06-15,2026-12-22"),  # over's first day
    ("this month", None, "on=2026-12-01,2026-12-22"), (None, (date(2026, 6, 15),) * 2, "on=2026-06-15"),
    ("yesterday", None, "on=2026-12-21"), ("last week", None, "on=2026-12-14,2026-12-20"), ("June", None, "on=2026-06-01,2026-06-30"),
    ("4w", None, "on=2026-11-25,2026-12-22"), (None, None, "")])
def test_a_day_asked_for_with_a_time_is_never_another_day_unsaid(over, on, link):
    names, over, on, unread = times.named(["day"], over, on, lambda w: False, today=TODAY)
    ask, missed = pieces.named(names, over, on, OWNER, today=TODAY)
    assert not unread and not missed and pieces.query(ask) == link
    assert not link or pieces.read_link(link, TODAY) == ask


# ================================================================ a goal of an earlier year

THEN = date(2025, 6, 30)


@pytest.fixture
def last_year(diary, clock):
    """A lift of their own and body weight up to June 2025, a goal of each, the lift renamed the year after."""
    clock(date(2025, 2, 1))
    mine = diary.mine("Garage Row")
    for n in range(50):
        day = date(2025, 2, 2) + timedelta(days=3 * n)
        if day <= THEN:
            diary.lift(day, ("Garage Row", round(50 + n * .5 + (n * 7 % 5) / 5, 2), 5))
            diary.weigh(day, round(80 - n * .05 + (n * 7 % 5) / 20, 2))
    diary.save()
    for sent in ({"kind": "lift", "exercise": "Garage Row", "target_value": 95}, {"kind": "bodyweight", "target_value": 76}):
        ok(goals.set_goal(diary.uid, {**sent, "target_date": "2025-10-01"}, "web"))
    clock(THEN)
    diary.then = [g["projected_note"] for g in goals.get_goals(diary.uid)["goals"]]
    clock(date(2026, 3, 1))
    ok(exercises_own.rename(diary.uid, mine, "Seated Garage Row"))
    clock(DAY)
    return diary


def test_a_goal_of_an_earlier_year_says_its_year_and_the_name_it_had(last_year):
    text = " ".join(answer(last_year.uid, "goals", on=(date(2025, 1, 1), THEN))[0]["says"])
    dated = re.findall(r"[0-9]{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b(?! 2025)", text)
    assert not dated, text                                        # every day has its year
    assert "Garage Row" in text and "Seated" not in text


def test_what_is_said_of_an_earlier_day_says_the_day_it_is_said_of(last_year):
    text = " ".join(answer(last_year.uid, "goals", on=(date(2025, 1, 1), THEN))[0]["says"])
    for now in last_year.then:
        assert now not in text
    assert "As of Mon 30 Jun 2025" in text


def test_the_whole_answer_of_an_earlier_time_has_the_names_of_then(last_year):
    for show in ("goals", "progress", "seated garage row", "trends", "body"):
        text = json.dumps(answer(last_year.uid, show, on=(date(2025, 1, 1), THEN)), default=str)
        assert "Seated" not in text and (show in ("trends",) or "Garage Row" in text), show
    day = json.dumps(answer(last_year.uid, "day", on=(date(2025, 2, 5),) * 2), default=str)
    assert "Garage Row" in day and "Seated" not in day
    assert "Seated Garage Row" in json.dumps(answer(last_year.uid, "seated garage row"), default=str)


# ================================================================ get_data over days gone by

def test_get_data_over_days_gone_by_has_the_goals_of_then(diary, clock):
    diary.weigh(date(2026, 6, 15), 80), diary.lift(date(2026, 6, 15), ("Bench Press", 60, 5)), diary.save()
    clock(date(2026, 5, 2))
    diary.weigh(date(2026, 5, 1), 82), diary.save()
    made = ok(goals.set_goal(diary.uid, {"kind": "bodyweight", "target_value": 78, "target_date": "2026-12-31"}, "web"))["id"]
    clock(date(2026, 7, 2))
    ok(goals.set_goal(diary.uid, {"goal_id": made, "status": "dropped"}, "web"))
    clock(date(2026, 8, 1))
    ok(goals.set_goal(diary.uid, {"kind": "bodyweight", "target_value": 75, "target_date": "2026-12-31"}, "web"))
    clock(DAY)
    for area in ("weigh_ins", "days"):
        june, december = (ok(data.get_data(diary.uid, {"area": area, "from_date": a, "to_date": b})) for a, b in (
            ("2026-06-01", "2026-06-30"), ("2026-12-01", DAY.isoformat())))
        assert [g["goal_id"] for g in june["goals"]] == [made] and "78 kg" in june["goals"][0]["label"], area
        assert [g["goal_id"] for g in december["goals"]] != [made] and "75 kg" in december["goals"][0]["label"], area
        assert "today" not in (june["goals"][0]["plan_line"] or ""), area
    april = ok(data.get_data(diary.uid, {"area": "weigh_ins", "from_date": "2026-04-01", "to_date": "2026-04-30"}))
    assert not april.get("goals")


# ================================================================ a line's runs, and its height

def polylines(svg, name="series"):
    return re.findall(rf'<polyline class="{name}[^"]*" pathLength="1" points="([^"]+)"', str(svg))


def shown_axis(svg):
    return [float(re.sub(r"[^0-9.]", "", v)) for v in re.findall(r'class="axis end"[^>]*>([^<]+)<', html.unescape(str(svg)))]


def weights(*days_and_kg):
    return [{"date": ago(n).isoformat(), "kg": kg, "smoothed": kg} for n, kg in days_and_kg]


BROKEN = [(27, 80.0), (26, 80.1), (25, 80.0), (2, 80.1), (1, 80.0), (0, 80.1)]
STEADY = [(n, 80.0 + (n % 2) / 10) for n in range(27, -1, -1)]


@pytest.mark.parametrize("units", [None, "lb"])
def test_the_weight_charts_break_at_a_silence_and_stand_on_4_small_changes(units):
    units = units and formatting.Units(weight="lb", distance="mi")
    least = 4 * 80 * .005 * (1 if units is None else 1 / formatting.LB)
    for held, runs in ((BROKEN, 2), (STEADY, 1)):
        off = day_rules.breaks(ago(n) for n, _ in held)
        drawn = [charts.weight_sheet_svg(weights(*held), DAY, units=units, breaks=off),
                 charts.weight_small_svg(weights(*held), DAY, units=units, breaks=off),
                 charts.bodyweight_svg({"points": weights(*held), "latest": {"date": DAY.isoformat(), "kg": 80.0}, "goal": None,
                                        "breaks": off}, today=DAY, units=units)]
        for svg in drawn:
            assert len(polylines(svg)) == runs
            ends = shown_axis(svg)
            assert not ends or max(ends) - min(ends) >= least - .2
        # a wobble of 0.1 kg is under a tenth of the height
        for svg in drawn:
            ys = [float(p.split(",")[1]) for line in polylines(svg) for p in line.split()]
            assert max(ys) - min(ys) <= .1 * max(float(n) for n in re.search(r'viewBox="0 0 [0-9.]+ ([0-9.]+)"', str(svg)).groups())


@pytest.mark.parametrize("held, runs", [
    ([(0, 80.0)], 0), ([(1, 80.0), (0, 80.1)], 1), ([(150, 80.0), (149, 80.0), (148, 80.1), (2, 80.1), (1, 80.0), (0, 80.1)], 2),
    ([(3650 - n, 80.0) for n in range(0, 3651, 5)], 1), ([(n, 80.0) for n in (3650, 3640, 3630, 2000, 1000, 990, 980, 0)], 2)])
def test_every_line_over_time_is_cut_by_one_rule(held, runs):
    """1 entry, 2, a break of 5 months, 10 years, and 10 years with days that stand alone, which keep a mark of their own."""
    points = [{"date": ago(n).isoformat(), "value": v} for n, v in held]
    paces = [{"date": p["date"], "pace_min_per_km": 5 + n % 2 / 60} for n, p in enumerate(points)][::-1]
    sheets, off = weights(*held), day_rules.breaks(ago(n) for n, _ in held)
    svg = charts.pace_svg(paces, "run", DAY, breaks=off)
    assert len(polylines(svg)) == runs
    alone = len([1 for line in polylines(svg) for _ in line.split()])
    assert not svg or svg.count("<circle") >= len(held) - alone
    ends = {"first": sheets[0], "latest": sheets[-1], "by": "day", "weigh_ins": len(sheets), "goal": None}
    for svg in (str(drawn.weight({"points": sheets, "breaks": off, **ends}, "w", today=DAY)),
                str(drawn.water([(p["date"], p["value"]) for p in points], "g", "Bench Press", "", str, today=DAY, breaks=off, dots=["a"] * len(points)))):
        assert len([d for d in re.findall(r'<path class="ln" d="([^"]+)"', svg) if "L" in d]) == runs
        assert svg.count('class="weighed"') == len(held)


def test_a_goals_chart_breaks_at_a_silence(diary, clock):
    clock(ago(121))
    for n in [*range(120, 100, -2), *range(30, -1, -2)]:
        diary.weigh(ago(n), round(82 - (120 - n) * .02, 2))
    diary.weigh(ago(121), 82)
    diary.save()
    ok(goals.set_goal(diary.uid, {"kind": "bodyweight", "target_value": 78, "target_date": "2027-03-31"}, "web"))
    clock(DAY)
    [goal] = goals.goal_charts(diary.uid)["goals"]
    assert len(polylines(charts.goal_svg(goal, DAY))) == 2


@pytest.mark.parametrize("target_date", ["2027-03-31", "2027-12-31"])
@pytest.mark.parametrize("good", [0.2, 1.5])
def test_the_goal_chart_draws_a_day_only_where_the_words_give_one(diary, clock, target_date, good):
    """The sentence and the picture read one thing: an end on the line where a last day is given, none where it is not."""
    clock(ago(60))
    for n in range(100, -1, -2):
        diary.weigh(ago(n), round(82 - (100 - n) * .02 + (good if n % 6 == 0 else 0), 2))
        diary.lift(ago(n), ("Bench Press", round(60 + (100 - n) * .08 + (3 * good if n % 8 == 0 else 0), 2), 1))
    diary.save()
    ok(goals.set_goal(diary.uid, {"kind": "bodyweight", "target_value": 77, "target_date": target_date}, "web"))
    ok(goals.set_goal(diary.uid, {"kind": "lift", "exercise": "Bench Press", "target_value": 80, "target_date": target_date}, "web"))
    clock(DAY)
    for goal in goals.goal_charts(diary.uid)["goals"]:
        given = bool(goal["projected_range"] and goal["projected_range"]["to"])
        assert (goal["projected_date"] is not None) == given
        assert given or "proj-end" not in str(charts.goal_svg(goal, DAY)), goal["projected_note"]
