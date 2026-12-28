"""A hole in a line is said (the figures rebuild, contract figures-phase-1, 1o): where a line over time has a stretch with no
figure between two that have one, the words name it with its days. One rule for whatever has a line. Made-up records in the
switched stores. No network, no clock but the test's."""
import re
from datetime import date, datetime, timedelta, timezone

import pytest

from app import day_rules, db, fitness_store, pieces
from app.services import goals, page_reads
from tests.test_figures_compared import said, says  # noqa: F401 - a fixture
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_pieces_page import main_of, opened
from tests.test_rebirth_memory import DAY, ok, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

START = date(2026, 3, 2)
NOTHING = re.compile(r": no figure for ")


def at(*days):
    return [START + timedelta(days=n) for n in days]


def span(first, last):
    return START + timedelta(days=first), START + timedelta(days=last)


def holes(uid, *show, over="12w", on=None) -> list[str]:
    """The sentences of an answer that say where a line has none."""
    return [x for told in says(uid, *show, over=over, on=on) for x in told if NOTHING.search(x)]


# ================================================================ the rule

@pytest.mark.parametrize("days, found", [
    ([], []), ([0], []), ([0, 90], []),  # two figures have no usual gap
    (range(0, 30, 3), []), ([0, 3, 6, 13, 16], []),  # 6 days are under a week
    ([0, 3, 6, 14, 17], [(7, 13)]), ([0, 7, 14, 28, 35], [(15, 27)]),  # one week missed of a thing done each week
    ([0, 7, 14, 27, 34], []),  # a day less than twice the usual gap
    ([0, 30, 60, 100, 130], []), ([0, 30, 60, 120, 150], [(61, 119)]),  # a tape measured each month
    ([0, 1, 2, 30, 31, 32, 90, 91], [(3, 29), (33, 89)])])
def test_a_hole_is_a_week_or_more_and_twice_the_usual_gap(days, found):
    days = list(days)
    assert day_rules.holes(at(*days)) == day_rules.holes(at(*reversed(days), *days)) == [span(*hole) for hole in found]


def test_a_hole_is_as_long_as_a_mark_of_the_line():
    days = at(0, 2, 4, 6, 27, 29, 31, 63, 65)
    assert day_rules.holes(days, 7) == [span(7, 26), span(32, 62)]
    assert day_rules.holes(days, 20) == [span(7, 26), span(32, 62)]
    assert day_rules.holes(days, 28) == [span(32, 62)] and day_rules.holes(days, 32) == []
    assert day_rules.holes(at(*range(0, 70, 10)), 7) == []  # every 10 days: a week with none is usual
    assert day_rules.holes(at(*range(70)), 7) == day_rules.holes([], 7) == []


# ================================================================ whatever has a line

LOGS = {"back squat": lambda d, n: d.lift(ago(n), ("Back Squat", 80 + n % 3, 5)),
        "weight": lambda d, n: d.weigh(ago(n), 80 + n % 3),
        "waist": lambda d, n: d.measure(ago(n), "waist", 80 + n % 3),
        "resting heart rate": lambda d, n: d.measure(ago(n), "resting_hr", 55 + n % 3),
        "sleep": lambda d, n: d.measure(ago(n), "sleep_hours", 7 + n % 3 / 2),
        "steps": lambda d, n: d.measure(ago(n), "steps", 7000 + n),
        "food": lambda d, n: d.eat(ago(n), 2000 + n, protein=100 + n),
        "protein": lambda d, n: d.eat(ago(n), 2000 + n, protein=100 + n)}


@pytest.mark.parametrize("show", LOGS)
def test_a_break_in_any_line_is_said_with_its_days(diary, show):
    for n in (1, 3, 5, 7, 9, 30, 32, 34, 36, 60):
        LOGS[show](diary, n)
    diary.save()
    [told] = holes(diary.uid, show)
    name = {"back squat": "Back Squat"}.get(show, show.capitalize())
    assert told == f"{name}: no figure for 23 days, 19 Oct to 10 Nov, and for 20 days, 18 Nov to 7 Dec."


@pytest.mark.parametrize("show", LOGS)
def test_a_line_without_one_says_nothing_of_it(diary, show):
    for n in range(1, 60, 2):
        LOGS[show](diary, n)
    diary.save()
    assert not holes(diary.uid, show)


@pytest.mark.parametrize("days", [[], [3], [3, 50]])
def test_no_line_or_two_figures_alone_have_no_hole(diary, days):
    for n in days:
        LOGS["back squat"](diary, n)
    diary.save()
    assert not holes(diary.uid, "back squat")


@pytest.mark.parametrize("over", ["1y", "this year", "since 3 February"])
def test_a_year_drawn_by_the_week_says_the_gap_its_picture_has(diary, over):
    """The gap is the same 23 days however the period cuts the weeks, and the picture has an empty week inside it."""
    for n in range(0, 300, 3):
        if not 60 <= n <= 80:
            LOGS["back squat"](diary, n)
    diary.save()
    assert holes(diary.uid, "back squat", over=over) == ["Back Squat: no figure for 23 days, 28 Sep to 20 Oct."]
    wanted, _ = page_reads.asked(diary.uid, ["back squat"], over, None)
    [read] = [r for d in page_reads.read(diary.uid, wanted, page=True)[2] for r in d.data if r.series]
    marks = sorted(p[0] for _, points in read.series for p in points)
    assert [a for a, b in zip(marks, marks[1:]) if (b - a).days > 7 and ago(83) < b and a < ago(57)]


def test_sets_that_give_no_figure_leave_the_hole(diary):
    for n in (1, 3, 5, 7, 40, 42, 44):
        LOGS["back squat"](diary, n)
    diary.lift(ago(20), ("Back Squat", 40, 30))  # 30 reps give no estimated max
    diary.save()
    assert [x for x in holes(diary.uid, "back squat") if x.startswith("Back Squat")] == [
        "Back Squat: no figure for 32 days, 8 Nov to 9 Dec."]


def test_ten_years_of_starts_and_stops_are_one_short_sentence(diary):
    for spell in range(18):  # 100 days on and 100 off, for 10 years
        for n in range(0, 100, 2):
            LOGS["back squat"](diary, 200 * spell + n)
    diary.save()
    [told] = holes(diary.uid, "back squat", over="all")
    assert re.fullmatch(r"Back Squat: no figure for 101 days, [^,]+, and for 101 days, [^,]+, and in 15 other stretches\.", told), told
    assert len(told) < 160


def test_the_two_longest_are_named_and_the_others_counted(diary):
    days, n = [], 1
    for gap in (10, 30, 12, 20, 9):
        days += [n, n + 1, n + 2]
        n += 2 + gap
    for n in (*days, n):
        LOGS["weight"](diary, n)
    diary.save()
    assert holes(diary.uid, "weight", over="all") == [
        "Weight: no figure for 29 days, 3 Nov to 1 Dec, and for 19 days, 28 Sep to 16 Oct, and in 3 other stretches."]


def test_one_other_is_one_stretch(diary):
    for first in (1, 20, 45, 75):  # days 6 to 19, 25 to 44 and 50 to 74 have none
        for n in (first, first + 2, first + 4):
            LOGS["weight"](diary, n)
    diary.save()
    assert holes(diary.uid, "weight") == ["Weight: no figure for 25 days, 4 to 28 Oct, and for 20 days, 3 to 22 Nov, and in 1 other stretch."]


def test_a_weights_line_of_a_point_a_week_has_the_days_nobody_weighed_and_no_other(diary):
    """Its points stand on Mondays: 12 Oct, then 16 Nov. The days weighed are to Sun 18 Oct and from Fri 20 Nov."""
    for n in (*range(1, 28, 2), *range(60, 120, 2)):
        LOGS["weight"](diary, n)
    diary.save()
    for over in ("1y", "all"):
        assert holes(diary.uid, "weight", over=over) == ["Weight: no figure for 32 days, 19 Oct to 19 Nov."], over


def test_a_break_of_five_months(diary):
    for n in (*range(0, 60, 2), *range(211, 700, 3)):
        LOGS["back squat"](diary, n)
    diary.save()
    for over in ("1y", "all"):
        assert holes(diary.uid, "back squat", over=over) == [
            "Back Squat: no figure for 152 days, 21 May to 19 Oct."]


def test_a_silence_up_to_today_is_no_hole(diary):
    for n in range(30, 80, 2):
        LOGS["back squat"](diary, n)
    diary.save()
    assert not holes(diary.uid, "back squat")


def test_a_goals_own_line_has_its_hole(diary):
    for n in (0, 2, 4, 6, 40, 42, 44):
        diary.cardio(ago(n), "Outdoor Run", 25 + n / 10, 5)
    diary.save()
    goal = ok(goals.set_goal(diary.uid, {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5, "target_value": 24,
                                         "target_date": (DAY + timedelta(days=60)).isoformat()}, "claude"))["goal"]["id"]
    with db.session_scope() as s:
        s.get(fitness_store.PlanGoal, goal).start_date = ago(60)
    assert holes(diary.uid, "goal running") == ["Outdoor Run: no figure for 33 days, 8 Nov to 10 Dec."]


# ================================================================ a thing that is done, by the week

DONE = {"workouts": lambda d, n: d.lift(ago(n), ("Bench Press", 60, 5)), "cardio": lambda d, n: d.cardio(ago(n), "Outdoor Run", 30),
        "running": lambda d, n: d.cardio(ago(n), "Outdoor Run", 30), "climbs": lambda d, n: d.climb(ago(n), "V4")}


@pytest.mark.parametrize("show", DONE)
def test_the_weeks_nobody_spoke_for_are_a_hole_and_a_week_of_rest_is_none(diary, said, show):
    for week in (0, 1, 2, 5, 6, 7, 8, 9, 10, 11):
        for n in range(3):
            DONE[show](diary, 7 * week + 2 * n)
    diary.save()
    [told] = holes(diary.uid, show)
    assert told.endswith(": no figure for 14 days, 13 to 26 Nov.")
    said(training={ago(n): "rest" for n in range(21, 28)})
    [told] = holes(diary.uid, show)
    assert told.endswith(": no figure for 7 days, 13 to 19 Nov.")


# ================================================================ said once, and on the page under its line

def test_a_comparison_has_the_holes_of_both_its_lines(diary):
    for n in (*range(1, 20, 2), *range(50, 80, 2)):
        LOGS["back squat"](diary, n)
        LOGS["sleep"](diary, n)
    diary.save()
    assert holes(diary.uid, "back squat by sleep") == [
        f"{name}: no figure for 30 days, 29 Oct to 27 Nov." for name in ("Back Squat", "Sleep")]


def test_the_page_has_the_sentence_once_under_the_line(site):
    client, _, uid, _ = site
    diary = Diary(uid)
    for n in (1, 3, 5, 7, 9, 30, 32, 34, 36, 60):
        for log in LOGS.values():
            log(diary, n)
    diary.save()
    squat = "lift:back-squat"
    for query, things in ((f"show={squat}", 1), ("show=weight", 1), ("show=body", 2), ("show=progress", 1), ("show=trends&over=12w", 3),
                          (f"show={squat}~sleep", 2), (f"show=weight,{squat},sleep", 3), (f"show={squat},progress", 1)):
        main = main_of(opened(client, f"/view?{query}"))
        found = re.findall(r"[A-Z][a-zA-Z ]+: no figure for 23 days, 19 Oct to 10 Nov, and for 20 days, 18 Nov to 7 Dec\.",
                           " ".join(main.text().split()))
        assert len(found) == len(set(found)) == things, (query, found)
        for note in [n for n in main.all("p") if NOTHING.search(n.text())]:
            assert "strip-says" in note.attrs["class"]


def test_an_answer_holds_every_hole_its_page_prints(site):
    client, _, uid, _ = site
    diary = Diary(uid)
    for n in (1, 3, 5, 7, 9, 30, 32, 34, 36, 60):
        for log in LOGS.values():
            log(diary, n)
    diary.save()
    for show in ("body", "progress", "back squat", "back squat by sleep", "legs"):
        wanted, _ = page_reads.asked(uid, [show], "12w", None)
        answer = " ".join(x for r in page_reads.answer(uid, wanted)["results"] for x in r["says"])
        page = main_of(opened(client, f"/view?{pieces.query(wanted)}"))
        notes = [" ".join(n.text().split()) for n in page.all("p") if NOTHING.search(n.text())]
        assert notes and all(sentence in answer for note in notes for sentence in re.split(r"(?<=\.) (?=[A-Z])", note)), show


# ================================================================ the question that showed it

def test_the_made_up_person_of_the_evals_has_two_weeks_without_a_squat(diary, switched):
    from evals import figures
    today = date(2026, 12, 25)
    figures.build(diary.uid, today)
    switched[1][0] = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)
    empty = figures.known(today)["empty"]
    for over in ("1y", "this year"):
        [told] = holes(diary.uid, "back squat", over=over)
        assert told == "Back Squat: no figure for 17 days, 28 Sep to 14 Oct." and empty == (date(2026, 9, 28), date(2026, 10, 11))
        assert figures.says_gap(told, empty, today)
