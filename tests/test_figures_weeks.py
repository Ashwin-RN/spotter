"""A figure a week, and a line over time, once a week nobody spoke for is not a week of nothing (the figures rebuild, piece
1e). Made-up records in the switched stores. No network, no clock but the test's."""
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta

import pytest

from app import charts, db, pieces
from app.models import User
from app.services import days, page_reads, trends
from tests import signed_in
from tests.test_figures_compared import said, says  # noqa: F401 - a fixture
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_pieces_page import main_of, opened
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures
from tests.test_pieces_review import figures  # noqa: F401 - a fixture
from tests.test_rebirth_memory import DAY, person, site  # noqa: F401 - fixtures

FIRST = ago(83)


def reads(uid, *show, over=None, on=None):
    wanted, _ = page_reads.asked(uid, list(show), over, on)
    return {pieces.read_name(r): r for d in page_reads.read(uid, wanted, page=True)[2] for r in d.data}


def run_each_week(diary, weeks, minutes=60, times=3):
    """times runs in each of these weeks of the 12, counted from the first."""
    for week in weeks:
        for n in range(times):
            diary.cardio(FIRST + timedelta(days=7 * week + 2 * n), "Outdoor Run", minutes)


def test_two_empty_weeks_of_twelve_are_in_no_average(diary):
    run_each_week(diary, [w for w in range(12) if w not in (4, 7)])
    diary.save()
    [one] = says(diary.uid, "cardio")
    assert "1,800 min, 180 min a week over 10 of 12 weeks, with nothing logged or said of training in the other 2" in one[0]
    points = reads(diary.uid, "cardio")["cardio"].series[0][1]
    assert [p[1] for p in points] == [180] * 4 + [None] + [180] * 2 + [None] + [180] * 4


def test_a_week_with_other_training_and_one_said_whole_are_a_true_0(diary, said):
    run_each_week(diary, [w for w in range(12) if w not in (4, 7, 9)])
    diary.lift(FIRST + timedelta(days=30), ("Bench Press", 60, 5))
    diary.save()
    week = [FIRST + timedelta(days=49 + n) for n in range(7)]
    partly = [FIRST + timedelta(days=63 + n) for n in range(6)]  # 6 days of 7: the seventh is not known
    said(training={day: "rest" for day in [*week, *partly]})
    assert [p[1] for p in reads(diary.uid, "cardio")["cardio"].series[0][1]] == [180] * 4 + [0, 180, 180, 0, 180, None, 180, 180]
    assert "147.3 min a week over 11 of 12 weeks" in says(diary.uid, "cardio")[0][0]


def test_a_week_with_a_climb_is_spoken_for(diary):
    run_each_week(diary, range(11))
    diary.climb(DAY, "V4")
    diary.save()
    assert "165 min a week, " in says(diary.uid, "cardio")[0][0]


def test_someone_who_trains_every_second_week_is_told_of_the_weeks_between(diary):
    run_each_week(diary, range(0, 12, 2))
    diary.save()
    assert "180 min a week over 6 of 12 weeks, with nothing logged or said of training in the other 6" in says(diary.uid, "cardio")[0][0]


def test_weeks_nobody_spoke_for_at_either_end_have_a_mark_too(diary):
    run_each_week(diary, range(3, 9))
    diary.save()
    read = reads(diary.uid, "cardio")["cardio"]
    marks = read.series[0][1]
    assert len(marks) == 12 and [m for m in marks if m[1] is None] == [
        (FIRST + timedelta(days=7 * w), None, pieces.NOT_KNOWN) for w in (0, 1, 2, 9, 10, 11)]
    root = strips(read)
    assert len(by_class(root, "strip-none")) == len(by_class(root, "strip-hole")) == 6
    assert "Not known" in " ".join(root.itertext())


# ================================================================ one count for every page

def test_get_trends_and_an_answer_go_by_one_count(diary, said):
    for n in (1, 3, 9, 11, 13):
        diary.lift(ago(n), ("Bench Press", 60, 5))
        diary.cardio(ago(n), "Outdoor Run", 30)
    diary.save()
    out = trends.get_trends(diary.uid, today=DAY)
    assert (out["sessions"]["per_week_4w"], out["cardio"]["minutes_per_week_4w"]) == (2.5, 75.0)
    assert "leave out 2 weeks of the last 4" in out["summary"] and "divided by 4" not in out["how"]
    [one] = says(diary.uid, "cardio", over="4w")
    assert "75 min a week over 2 of 4 weeks" in one[0]
    assert "2.5 workouts a week over 2 of 4 weeks" in says(diary.uid, "workouts", over="4w")[0][0]
    said(training={ago(n): "rest" for n in range(14, 28)})
    out = trends.get_trends(diary.uid, today=DAY)
    assert (out["sessions"]["per_week_4w"], out["cardio"]["minutes_per_week_4w"]) == (1.2, 37.5) and "leave out" not in out["summary"]
    said(training={ago(0): "trained", ago(20): "trained"})  # a workout with no details
    out = trends.get_trends(diary.uid, today=DAY)
    assert out["sessions"]["this_week"] == 3 and out["sessions"]["per_week_4w"] == round(7 / 3, 1)
    assert "7 workouts, 2.3 workouts a week over 3 of 4 weeks" in says(diary.uid, "workouts", over="4w")[0][0]


def test_every_page_goes_by_the_same_count(figures):
    d = Diary(figures.uid)
    for n in (1, 3, 9, 11, 13):
        d.lift(ago(n), ("Bench Press", 60, 5))
        d.cardio(ago(n), "Outdoor Run", 30)
    d.save()
    assert figures.call("get_trends")["sessions"]["per_week_4w"] == 2.5
    assert "75 min a week over 2 of 4 weeks" in " ".join(figures("cardio", over="4w")["results"][0]["says"])
    assert "75 min a week over 2 of 4 weeks" in figures.page("show=cardio&over=4w")
    page = opened(figures.client, "/progress")
    training, runs = signed_in.panel(page, "Last 28 days"), signed_in.panel(page, "Cardio in 28 days")
    assert signed_in.rows(training) == {"Lift sessions a week": "2.5", "Cardio in 7 days": "60 min"}
    assert signed_in.text(runs.find_all("span", "note")[0]) == "75 min a week"
    assert signed_in.rows(runs) == {"Outdoor Run": "150 min"}


def test_a_page_says_which_weeks_its_weekly_averages_leave_out(figures):
    """1 workout in 4 weeks is 1 a week only beside the sentence that says 3 weeks are left out, the one get_trends says;
    with all 4 weeks spoken for there is no such sentence, and with none there is no average at all. Progress alone draws
    the average (signed-in-look.md)."""
    d, read = Diary(figures.uid), lambda path: " ".join(main_of(opened(figures.client, path)).text().split())
    today = f"/day/{DAY.isoformat()}"
    none = {path: read(path) for path in ("/progress", today)}
    for path, text in none.items():
        assert "Lift sessions a week" not in text, path  # training never logged is not drawn
        assert "0 a week" not in text and "a week over" not in text, path
    d.lift(ago(2), ("Bench Press", 60, 5))
    d.save()
    left_out = "The weekly averages of training leave out 3 weeks of the last 4, with nothing logged or said for the whole of it."
    assert left_out in figures.call("get_trends")["summary"]
    assert "Lift sessions a week 1 " in read("/progress") and left_out in read("/progress")
    assert "a week" not in read(today)
    for n in (9, 16, 23):
        d.lift(ago(n), ("Bench Press", 60, 5))
    d.save()
    assert "leave out" not in read("/progress") and "Lift sessions a week 1 " in read("/progress")


def test_a_page_says_how_many_workouts_of_the_weekly_average_have_no_details(figures):
    def read():
        training = signed_in.panel(opened(figures.client, "/progress"), "Last 28 days")
        name = next(iter(signed_in.rows(training)))
        [says] = [signed_in.text(p) for p in signed_in.row(training, name).find_all("p", "note")]
        return name, signed_in.rows(training)[name], says, signed_in.text(training.find_all("span", "note")[0])
    d = Diary(figures.uid)
    for n in (1, 8, 15, 22):
        d.lift(ago(n), ("Bench Press", 60, 5))
    d.save()
    assert read() == ("Lift sessions a week", "1", "This is the average of the last 4 weeks.", "4 lift sessions")
    for n in (10, 17):  # none in the last 7 days
        assert "error" not in figures.call("log", kind="day", date=ago(n).isoformat(), about="training", state="trained")
    assert figures.call("get_trends")["sessions"]["no_details_4w"] == 2
    name, average, says, counted = read()
    assert (name, average, counted) == ("Workouts a week", "1.5", "6 workouts")
    training = signed_in.panel(opened(figures.client, "/progress"), "Last 28 days")
    assert signed_in.facts(signed_in.row(training, name))["No details in 4 weeks"] == "2"
    assert says.startswith("This is the average of the last 4 weeks. ")


def test_with_nothing_logged_there_is_no_weekly_figure(diary):
    diary.lift(ago(50), ("Bench Press", 60, 5))
    diary.save()
    out = trends.get_trends(diary.uid, today=DAY)
    assert out["sessions"]["per_week_4w"] == 0.0 and "No weekly average for training" in out["summary"]


@pytest.mark.parametrize("trained, told, first, last, blocks", [
    ([], [], 0, 6, (1, 0, 0)), ([3], [], 0, 6, (1, 1, 7)), ([3], [], 0, 9, (2, 1, 7)), ([8], [], 0, 9, (2, 1, 3)),
    ([], range(7), 0, 13, (2, 1, 7)), ([], range(6), 0, 6, (1, 0, 0)), ([3], [], 0, 0, (1, 0, 0)), ([0], [], 0, 3649, (522, 1, 7))])
def test_the_weeks_that_somebody_spoke_for(trained, told, first, last, blocks):
    at = [date(2020, 1, 1) + timedelta(days=n) for n in range(3650)]
    assert trends.week_blocks({at[n] for n in trained}, {at[n] for n in told}, at[first], at[last]) == blocks


# ================================================================ a line that breaks off, and how high it is drawn

def strips(*held, first=FIRST, last=DAY):
    return ET.fromstring(str(charts.strips_svg(held, first, last)).replace("\u00a0", " "))


def by_class(root, name):
    return [el for el in root.iter() if name in (el.get("class") or "").split()]


@pytest.mark.parametrize("show, log", [("waist", lambda d, n: d.measure(ago(n), "waist", 80 + n % 3)),
                                       ("weight", lambda d, n: d.weigh(ago(n), 80 + n % 3)),
                                       ("sleep", lambda d, n: d.measure(ago(n), "sleep_hours", 7 + n % 3 / 2)),
                                       ("bench", lambda d, n: d.lift(ago(n), ("Bench Press", 80 + n % 3, 5)))])
def test_a_line_stops_where_the_record_breaks_off_and_starts_again(diary, show, log):
    for n in (0, 2, 4, 6, 8, 60, 62, 64, 66):
        log(diary, n)
    diary.save()
    [read] = [r for r in reads(diary.uid, show).values() if r.series]
    [[_, marks]] = read.series  # one line, with a mark of no figure where the record breaks off
    [stop, *_] = gaps = [n for n, m in enumerate(marks) if m[1] is None]
    assert {marks[n][2] for n in gaps} == {pieces.NO_FIGURE} and ago(60) < marks[stop][0] < ago(8)
    assert stop == 4 and len(marks) - len(gaps) >= 9 and marks[-1][0] == DAY
    root = strips(read)
    assert len(by_class(root, "strip-run")) == 2 and len(by_class(root, "strip-line")) == 1
    points = [x for x in says(diary.uid, show)[0] if ", from the day given: " in x]
    assert len(points) == 1 and points[0].index("12 Oct") < points[0].index("9 Dec")


def test_a_gap_that_is_usual_for_the_thing_is_no_break(diary):
    for n in range(0, 84, 28):  # a waist measured every 4 weeks
        diary.measure(ago(n), "waist", 80)
    diary.save()
    assert len(reads(diary.uid, "waist")["waist"].series) == 1


def heights(root):
    return [float(y) for el in by_class(root, "strip-run") for _, y in re.findall(r"[ML]([\d.]+) ([\d.]+)", el.get("d"))]


def test_a_wobble_of_100_g_is_under_a_tenth_of_the_height(diary):
    for n in range(0, 60, 10):
        diary.weigh(ago(n), 80 if n % 20 else 80.1)
    diary.save()
    ys = heights(strips(reads(diary.uid, "weight")["weight"]))
    assert 0 < max(ys) - min(ys) < .1 * (charts.STRIP_BOTTOM - charts.STRIP_TOP)


def test_a_change_that_matters_still_fills_the_height(diary):
    for n in range(0, 60, 10):
        diary.weigh(ago(n), 80 + n / 10)
    diary.save()
    ys = heights(strips(reads(diary.uid, "weight")["weight"]))
    assert max(ys) - min(ys) == charts.STRIP_BOTTOM - charts.STRIP_TOP


def test_half_a_kilo_in_200000_is_drawn_level():
    pts = tuple((FIRST + timedelta(days=9 * n), v, f"{v:,} kg") for n, v in enumerate((199_999.5, 200_000, 199_999.75)))
    read = pieces.Read(pieces.piece("weight"), None, (), (("", pts),), None, None, "ready", "Weight")
    assert max(heights(strips(read))) - min(heights(strips(read))) < .1


def test_a_lift_that_goes_by_its_reps_has_no_least_change(diary):
    for n in (0, 5, 10):
        diary.lift(ago(n), ("Push-Up", 0, 20 + n))
    diary.save()
    [read] = [r for r in reads(diary.uid, "push up").values() if r.series]
    assert read.figure == "most_reps" and max(heights(strips(read))) - min(heights(strips(read))) == charts.STRIP_BOTTOM - charts.STRIP_TOP
