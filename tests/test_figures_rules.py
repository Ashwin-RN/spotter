"""The code behind the figures is rules (the figures rebuild, piece 1q): what a thing is stands in its own row of pieces.PIECES, a
lag in its own row of pieces.LAGS, a time is handed on as days, a thing is asked for as itself, and a line breaks where its whole
record does on every page. Made-up records in the switched stores. No network, no clock but the test's."""
import re
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app import chance, charts, day_rules, db, pieces, services, times
from app.services import compare, goals, page_reads, progress
from tests import signed_in
from tests.test_charts import goal_like
from tests.test_figures_limits import polylines
from tests.test_figures_past import clock  # noqa: F401 - fixture
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_pieces_list import OWNER, TODAY  # Tuesday 22 December 2026
from tests.test_rebirth_memory import DAY, ok, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


# ================================================================ 1 row a thing

@pytest.fixture
def grip(monkeypatch):
    """A thing Spotter does not keep, as 1 more row: of the night, in a unit of its own, its name more than one."""
    row = pieces.Piece("squeezes", "person", "time", "none | get_data none squeezes", "amount", ("measurement",), "None logged yet.",
                       unit="N", by_unit=True, least=25, ahead="kg", night=True, plural=True)
    monkeypatch.setattr(pieces, "PIECES", (*pieces.PIECES, row))
    return row


def test_a_thing_is_1_more_row_and_nothing_else_knows_its_name(grip):
    assert pieces.unit_of("squeezes") == "N" and pieces.ahead_to("squeezes", "to-2027-03-01") == (None, None, date(2027, 3, 1))
    assert chance.small("squeezes", 400) == 25 and chance.small("squeezes", 400, "of another figure") is None
    assert not pieces.grows(grip) and pieces.grows(pieces.piece("steps"))  # the night before is over when it is logged
    m = SimpleNamespace(shown=lambda name, value, *a: f"{value} N", inside=lambda name: "squeezes", said=lambda name: "Squeezes")
    assert page_reads._limit_words(m, ("squeezes", "under", "300")) == ("after under 300 N of squeezes", "after 300 N or more", "night")
    assert page_reads._side_words(m, "squeezes", 300) == ("after 300 N of squeezes or more", "after less", "night")
    pair = SimpleNamespace(known=True, two=(1, 2), small=25, claim=1)
    want = pieces.Want("squeezes", None, "workouts", None, False)
    assert page_reads._claim_words(m, want, pair, "T", "Squeezes", "days with a workout").startswith("Squeezes tend to be higher")


def test_a_row_that_says_nothing_more_has_none_of_it():
    bare = pieces.Piece("x", "person", "time", "none | none", None, (), "None.")
    assert (bare.unit, bare.by_unit, bare.least, bare.part, bare.least_of, bare.ahead, bare.night, bare.plural) == (
        None, False, None, None, None, None, False, False)


def test_a_unit_that_says_its_thing_says_1_thing():
    """80 kg is body weight and never volume: 2 rows that both claimed a unit would leave it unread."""
    alone = [p.unit for p in pieces.PIECES if p.by_unit]
    assert None not in alone and len(alone) == len(set(alone))
    for p in pieces.PIECES:
        assert not (p.least and p.part) and (p.unit is None or p.daily), p.name


@pytest.mark.parametrize("limit, name", [
    ("80 kg", "weight:over-80"), ("30 minutes", "cardio:over-30"), ("2000 kcal", "calories:over-2000"), ("6 hours", "sleep:over-6"),
    ("60 bpm", "resting-heart-rate:over-60"), ("12 sets", "sets:over-12"), ("150 g", None), ("90 cm", None)])
def test_a_limit_with_a_unit_alone_is_of_the_1_thing_it_says(limit, name):
    ask, missed = pieces.named([f"bench on days over {limit}"], None, None, OWNER, today=TODAY)
    assert [w.by for w in ask.wants] == ([name] if name else []) and bool(missed) == (name is None)


def test_the_least_change_of_a_lift_is_of_1_of_its_figures():
    assert chance.small("lift:bench-press", 100, "estimated_max") == chance.small("lift:bench-press", 100) == 4
    assert chance.small("lift:bench-press", 100, "most_reps") is None
    assert float(chance.small("weight", 80)) == .4


# ================================================================ 1 row a lag

@pytest.mark.parametrize("word", pieces.LAGS)
def test_a_lag_is_read_as_people_say_it_and_said_as_its_row_says(word):
    lag = pieces.LAGS[word]
    name = f"lift:bench-press~activity:run:{word}"
    for said in lag.asked:
        ask, missed = pieces.named([f"bench the {said} after a run"], None, None, OWNER, today=TODAY)
        assert not missed and [pieces.link_name(w) for w in ask.wants] == [name]
    assert pieces.after(f"activity:run:{word}") == ("activity:run", lag)
    for said in lag.later:  # said another way, it is offered and never read
        near = pieces.named([f"bench and run, compare the {said}"], None, None, OWNER, today=TODAY)[1][0]["nearest"]
        assert near and all(lag.words in text for text in near), (said, near)


@pytest.mark.parametrize("word, title, limited, group", [
    ("day-after", "Food the day after workouts", "Food the day after sleep under 6 hours", "3 days after a day with a workout"),
    ("two-days-after", "Food two days after workouts", "Food two days after sleep under 6 hours",
     "3 days two days after a day with a workout"),
    ("next-session", "Food at the next session after workouts", "Food at the next session after sleep under 6 hours",
     "3 days with a workout since the last session")])
def test_a_figure_says_its_lag(word, title, limited, group):
    m = SimpleNamespace(said=str.capitalize, inside=lambda name: name, shown=lambda name, value, *a: f"{value} hours")
    assert page_reads._compared(m, "food", f"workouts:{word}") == title
    assert page_reads._compared(m, "food", f"sleep:under-6:{word}") == limited
    assert " ".join(("3", *page_reads._days_words(m, "workouts", pieces.LAGS[word])["with"])) == group


def test_the_same_day_is_a_lag_too():
    assert pieces.after("sleep") == ("sleep", pieces.SAME_DAY) and pieces.SAME_DAY.days == 0
    assert pieces.after("day-after") == ("day-after", pieces.SAME_DAY)  # a lag of nothing is no lag


# ================================================================ a time is handed on as days

A, B = date(2026, 11, 1), date(2026, 11, 30)


@pytest.mark.parametrize("text, held", [
    ("food vs last month", pieces.Timed("food against 2026-11-01 to 2026-11-30", "food", against=(A, B))),
    ("food against the time before", pieces.Timed("food against the time before", "food", against=pieces.BEFORE)),
    ("weight by 1 March", pieces.Timed("weight ahead to 2027-03-01", "weight", to=date(2027, 3, 1))),
    ("bench on 1 December", pieces.Timed("bench 2026-12-01", "bench", on=date(2026, 12, 1))),
    ("lift:own:41 against 2026-11-01 to 2026-11-30", pieces.Timed(
        "lift:own:41 against 2026-11-01 to 2026-11-30", "lift:own:41", against=(A, B))),
    ("lift:own:41 ahead to 2027-03-01", pieces.Timed("lift:own:41 ahead to 2027-03-01", "lift:own:41", to=date(2027, 3, 1)))])
def test_a_time_leaves_times_as_days(text, held):
    assert times.named([text], None, None, lambda w: False, today=TODAY)[0] == [held]


@pytest.mark.parametrize("time, name", [
    ({"against": (A, B)}, "lift:bench-press~on:2026-11-01.2026-11-30"), ({"against": pieces.BEFORE}, "lift:bench-press~before"),
    ({"to": date(2027, 3, 1)}, "lift:bench-press~to-2027-03-01"), ({"on": date(2026, 12, 1)}, "lift:bench-press:2026-12-01")])
def test_the_days_are_read_and_never_the_words(time, name):
    ask, missed = pieces.named([pieces.Timed("these words name another time: 2020-01-01", "bench", **time)], None, None, OWNER, today=TODAY)
    assert not missed and [pieces.link_name(w) for w in ask.wants] == [name]


def read(*show, over=None):
    names, over, on, unread = times.named(list(show), over, None, lambda w: False, today=TODAY)
    ask, missed = pieces.named(names, over, on, OWNER, today=TODAY)
    return [pieces.link_name(w) for w in ask.wants], [*unread, *missed]


@pytest.mark.parametrize("text, names", [
    ("food and sleep vs last month", ["food~on:2026-11-01.2026-11-30", "sleep~on:2026-11-01.2026-11-30"]),  # all of them have it
    ("goals and food vs last month", ["goals", "food~on:2026-11-01.2026-11-30"]),  # or the last alone, where not all can
    ("bench and weight in 8 weeks", ["lift:bench-press", "weight~to-2027-02-16"]),
    ("food and sleep on 1 December", ["food:2026-12-01", "sleep:2026-12-01"]),
    ("food on 2026-12-10 vs 2026-12-03", ["food~on:2026-12-03.2026-12-03"]), ("food today vs yesterday", ["food~on:2026-12-21.2026-12-21"])])
def test_a_time_is_of_all_a_text_names_or_of_the_last(text, names):
    assert read(text) == (names, [])


def test_a_by_that_comes_as_a_name_of_its_own_joins_a_timed_one_too():
    """It is the rest of the name before it, whichever of the 2 has a time: never a figure without what it was asked by."""
    for show in (["food vs last month", "by workouts"], ["food", "by workouts vs last month"]):
        names, [miss] = read(*show)
        assert names == [] and miss["name"].startswith("food") and miss["nearest"][0] == "food by workouts"


def test_a_miss_gives_a_time_back_in_words():
    assert read("nonsense vs last month")[1][0]["name"] == "nonsense against 2026-11-01 to 2026-11-30"
    [miss] = read("bench to 120 kg by 1 March")[1]
    assert miss["why"] == "Ask for one of the two: bench to 120 kg, or the same thing by 2027-03-01 with no figure."
    assert read("bench on 1 December", over="this month vs last month") == (["lift:bench-press:2026-12-01"], [])  # it keeps its own


# ================================================================ a thing is asked for as itself

def test_a_thing_stands_where_a_goal_of_it_would(diary, clock):
    clock(ago(60))
    for n in range(100, -1, -4):
        diary.weigh(ago(n), round(84 - (100 - n) * .03, 2))
        diary.measure(ago(n), "waist", 92 - (100 - n) * .02)
        diary.lift(ago(n), ("Bench Press", 60 + (100 - n) * .1, 5))
        diary.cardio(ago(n), "Outdoor Run", 30 - (100 - n) * .02, 5)
    diary.save()
    for sent in ({"kind": "bodyweight", "target_value": 78}, {"kind": "measurement", "measurement_kind": "waist", "target_value": 85},
                 {"kind": "lift", "exercise": "Bench Press", "target_value": 90},
                 {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5, "target_value": 25}):
        ok(goals.set_goal(diary.uid, {**sent, "target_date": "2027-03-31"}, "web"))
    clock(DAY)
    held = {g["kind"]: g for g in goals.goal_charts(diary.uid)["goals"]}
    asked = {"weight": {}, "waist": {}, "lift:bench-press": {"names": {"Bench Press"}}, "activity:run": {
        "names": compare.names("run"), "km": 5}}
    with db.new_session() as s:
        for name, more in asked.items():
            stood = goals.standing(s, diary.uid, DAY, name, **more)
            goal = held[goals.KIND_OF[name.partition(":")[0]]]
            assert stood.now == goal["latest"] and len(stood.points) == 26, name
            assert stood.best == {"lift": 1, "cardio_best": -1}.get(goal["kind"], 0)
        assert goals.standing(s, diary.uid, DAY, "hips") == goals.Standing([], None, 0)
    assert set(goals.KIND_OF.values()) == set(goals.KINDS_NOW) - {"reps", "distance", "climb", "times_weight"}
    assert {name for name in goals.KIND_OF if pieces.piece(name).ahead is None} == {"resting-heart-rate"}


def test_the_goal_chart_draws_its_line_from_the_range_alone():
    drawn = 'class="projection"'
    assert drawn in str(charts.goal_svg(goal_like(), DAY - timedelta(days=30)))
    assert drawn not in str(charts.goal_svg(goal_like(projected_range=None), DAY - timedelta(days=30)))


# ================================================================ a line breaks where its record does

def test_the_breaks_of_a_record_and_a_line_cut_at_them():
    days = [date(2026, 1, 1) + timedelta(days=n) for n in (0, 1, 2, 60, 61, 120)]
    ends = day_rules.breaks(days)
    assert ends == [days[2], days[4]] and day_rules.breaks([]) == day_rules.breaks(days[:1]) == []
    points = [(day, n) for n, day in enumerate(days)]
    assert day_rules.parted(points, ends) == [points[:3], points[3:5], points[5:]]
    assert day_rules.parted(points[2:4], ends) == [points[2:3], points[3:4]]  # whichever of its days a line shows
    assert day_rules.parted(points, []) == [points] and day_rules.parted([], ends) == []


# Days back from today: a long record, then 1 or 2 days in the last 4 weeks, a silence that is a break, and today.
SILENT = {"2 and 26 days": (*range(27, 90), 26, 0), "1 and 27 days": (*range(27, 90), 0), "2 and 22 days": (*range(23, 90), 22, 0)}


def lines(html: str, name: str) -> list[str]:
    [svg] = re.findall(rf'<svg[^>]*id="{name}".*?</svg>', html, re.S)[:1]
    return polylines(svg)


def joined_dots(page: str) -> list[list[float]]:
    """How far along each run of the weight line's dots stands, a run being the dots one line joins. A dot alone is a run."""
    [svg] = [s for s in signed_in.main(page).find_all("svg") if s.find_all("circle", "weighed")]
    return [[float(x) for x in re.findall(r"[ML](\d+(?:\.\d+)?) ", path.attrs["d"])] for path in svg.find_all("path", "ln")]


@pytest.mark.parametrize("held", SILENT)
def test_every_page_breaks_a_line_at_the_same_day(site, held):
    client, _, uid, _ = site
    diary = Diary(uid)
    for n in SILENT[held]:
        diary.weigh(ago(n), 80 + n % 3 * .2)
        diary.lift(ago(n), ("Back Squat", 100 + n % 3 * 2.5, 5))
    diary.save()
    last = ago(min(n for n in SILENT[held] if n))  # before the silence
    assert services.get_days(uid)["weight_breaks"] == [last.isoformat()]
    assert progress.bodyweight_view(uid)["bodyweight"]["breaks"] == [last.isoformat()]
    assert services.get_progress(uid, "Back Squat", for_page=True)["lift"]["breaks"] == [last.isoformat()]
    before = sum(1 for n in SILENT[held] if 0 < n < 28)
    joined = before > 1  # the days before it are a line of their own, or 1 dot
    for path, days in ((f"/day/{DAY}", before), ("/progress", before), ("/progress?weight=3m", len(SILENT[held]) - 1)):
        page = client.get(path).text
        line, runs = signed_in.weight_line(page), joined_dots(page)
        assert len(line["dots"]) == days + 1 and line["lined"]  # a line from the 2nd day on
        assert [len(run) for run in runs] == [days, 1], path
    for frame in ("1m", "3m"):
        page = signed_in.main(client.get(f"/progress/back-squat?range={frame}").text)
        assert len([path for path in page.find_all("path", "ln") if "L" in path.attrs["d"]]) == (joined or frame == "3m"), frame
    for name in ("weight", "lift:back-squat"):
        assert client.get(f"/view?show={name}&over=4w").text.count('class="strip-run"') == joined, name


def test_a_goals_line_breaks_by_its_whole_record_and_not_from_its_start(diary, clock):
    clock(ago(27))
    for n in (*range(26, 90), 0):
        diary.weigh(ago(n), 80 + n % 3 * .2)
    diary.save()
    ok(goals.set_goal(diary.uid, {"kind": "bodyweight", "target_value": 78, "target_date": "2027-03-31"}, "web"))
    clock(DAY)
    [goal] = goals.goal_charts(diary.uid)["goals"]
    assert [p["date"] for p in goal["path"]["actual"]] == [ago(n).isoformat() for n in (27, 26, 0)]  # the 3 it draws join up
    assert goal["path"]["breaks"] == [ago(26).isoformat()]
    [first] = polylines(charts.goal_svg(goal, DAY))
    assert len(first.split()) == 2
    assert "breaks" not in str(goals.get_goals(diary.uid))
