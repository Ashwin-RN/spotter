"""Six rules an outside review of the figures asked for (the figures rebuild). A read kept for a call is one person's, of one
day, and nobody can change it. A stretch that today is in is not over, and is said for what it is. The record begins at the
first day anything is known of, and a day of nothing eaten is a day of 0 in every reader. A name with a time of its own keeps
it beside a comparison of two times. A day left out is said with its own reason. The holes of climbs go by all climbs.
Made-up records in the switched stores. No network, no clock but the test's: today is Thursday 17 December 2026."""
from datetime import timedelta

import pytest

from app import db, pieces, services
from app.models import User
from app.services import compare, data, day_facts, fields, happened, looks, page_reads, taken
from tests.test_day_people import say
from tests.test_figures_compared import says
from tests.test_figures_targets import sets  # noqa: F401 - a fixture
from tests.test_figures_weeks import reads
from tests.test_pages_text import parse
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_pieces_page import opened
from tests.test_rebirth_memory import DAY, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

AREAS = [name for name in fields.AREAS if name != "saved_foods"]


def logs_all(diary, size=1, back=range(1, 6)):
    """An entry of each kind on each of these days, as large as size."""
    for n in back:
        diary.lift(ago(n), ("Back Squat", 100 * size, 5))
        diary.cardio(ago(n), "Outdoor Run", 20 * size)
        diary.climb(ago(n), "V4", attempts=size)
        diary.weigh(ago(n), 70 + size)
        diary.measure(ago(n), "waist", 80 + size)
        diary.eat(ago(n), 1000 * size)
    diary.save()
    say(diary.uid, "rest" if size == 1 else "missed", *back)
    for shape, said in (("event", {"about": "ill"}), ("number", {"about": "energy", "value": size})):
        assert "error" not in happened.log(diary.uid, shape, {**said, "date": ago(min(back)).isoformat()}, "claude")
    holds = [{"name": "Zorbium", "amount": 100, "unit": "mg", "from": "label"}]
    assert "error" not in taken.log(diary.uid, {"name": "Zorb pill", "count": size, "holds": holds, "date": ago(min(back)).isoformat()},
                                    "claude")
    assert "error" not in looks.set_look(diary.uid, {"own": {"style": {"answer": {"size": 40 + size}}}, "keep": True}, "claude")


# ================================================================ a read kept for a call

@pytest.fixture
def two(diary, make_user):
    """Two people who logged the same kinds on the same days, not the same figures."""
    other = Diary(make_user("other@example.com", time_zone="UTC").id)
    logs_all(diary), logs_all(other, 2)
    return diary.uid, other.uid


def held(s, uid, area, first=ago(5), last=DAY):
    return [dict(row) for row in fields.AREAS[area].load(s, s.get(User, uid), first, last)]


@pytest.mark.parametrize("area", AREAS)
def test_a_kept_read_is_of_one_person(two, area):
    alone = []
    for uid in two:
        with db.new_session() as s:
            alone.append(held(s, uid, area))
    with db.new_session() as s:
        assert [held(s, uid, area) for uid in two] == alone and alone[0] != alone[1]


@pytest.mark.parametrize("thing", ["food", "sets", "activity:run", "weight", "waist", "workouts"])
def test_a_figure_a_day_is_of_one_person_whoever_was_read_first(two, thing):
    def figures(s, uid):
        return dict(compare.daily(s, s.get(User, uid), thing, ago(5), DAY, today=DAY))
    alone = []
    for uid in two:
        with db.new_session() as s:
            alone.append(figures(s, uid))
    with db.new_session() as s:
        assert [figures(s, uid) for uid in two] == alone and all(alone)


def test_a_kept_read_is_of_the_day_it_was_asked_on(diary, switched):
    """An entry of tomorrow is one of today's until tomorrow comes (metrics.on_or_before)."""
    diary.eat(ago(1), 1000), diary.eat(ago(-1), 500)
    diary.save()
    with db.new_session() as s:
        assert [row["kcal"] for row in held(s, diary.uid, "food")] == [1000, 500]
        switched[1][0] += timedelta(days=2)
        assert [row["kcal"] for row in held(s, diary.uid, "food")] == [1000]


@pytest.mark.parametrize("area", AREAS)
def test_nobody_can_change_what_is_kept(two, area):
    with db.new_session() as s:
        first = held(s, two[0], area)
        rows = fields.AREAS[area].load(s, s.get(User, two[0]), ago(5), DAY)
        for spoil in (lambda: rows[0].update(date=None), lambda: rows[0].clear(), lambda: rows.clear()):
            try:
                spoil()
            except (AttributeError, TypeError):
                pass
        assert held(s, two[0], area) == first != []


@pytest.mark.parametrize("thing", ["food", "steps", "workouts", "lift:back-squat"])
def test_nobody_can_change_the_figures_that_are_kept(two, thing):
    with db.new_session() as s:
        user = s.get(User, two[0])
        first = dict(compare.daily(s, user, thing, ago(5), DAY, today=DAY))
        for got in (compare.daily(s, user, thing, ago(5), DAY, today=DAY),
                    *compare.amounts(s, user, thing, ago(5), DAY, today=DAY)):
            try:
                got.clear()
            except (AttributeError, TypeError):
                pass
        assert compare.daily(s, user, thing, ago(5), DAY, today=DAY) == first


# ================================================================ a stretch that today is in

def trains(diary, *weeks):
    """So many workouts in each of these weeks, the newest first, each week the 7 days ending on DAY or a week before."""
    for at, times in enumerate(weeks):
        for n in range(times):
            diary.lift(ago(7 * at + 6 - 2 * n), ("Bench Press", 60, 5))
    return diary.save()


def of_target(uid, thing, over, on=None):
    [told] = says(uid, thing, over=over, on=on)
    return [x for x in told if " target met " in x or "is not over yet" in x or "in no count" in x]


@pytest.mark.parametrize("this_week, so_far", [
    (4, "4 workouts so far, and the target is met."), (3, "3 workouts so far, and the target is met."),
    (2, "2 workouts so far, 1 short of the target."), (1, "1 workout so far, 2 short of the target.")])
def test_the_week_that_ends_today_is_in_no_count_and_is_said_for_what_it_is(diary, sets, this_week, so_far):
    sets(diary.uid, 80, workouts=3)
    trains(diary, this_week, 3, 3, 2)
    now = f"11 to 17 Dec is not over yet: {so_far}"
    assert of_target(diary.uid, "workouts", "4w") == [
        "Workout target met in 2 of 3 weeks: 3 workouts or more a week from 28 Sep.", now]
    assert of_target(diary.uid, "workouts", "1w") == [now]  # the only stretch there is, and still said


@pytest.mark.parametrize("word", ["trained", None])
def test_a_workout_said_or_logged_today_does_not_make_today_over(diary, sets, word):
    sets(diary.uid, 80, workouts=3)
    trains(diary, 2, 3)
    say(diary.uid, word, 0) if word else diary.lift(DAY, ("Bench Press", 60, 5)) and diary.save()
    assert of_target(diary.uid, "workouts", "2w") == [
        "Workout target met in 1 of 1 week: 3 workouts or more a week from 28 Sep.",
        "11 to 17 Dec is not over yet: 3 workouts so far, and the target is met."]


@pytest.mark.parametrize("word", ["rest", "missed"])
def test_a_day_said_to_have_no_training_is_over(diary, sets, word):
    sets(diary.uid, 80, workouts=3)
    trains(diary, 2, 3)
    say(diary.uid, word, 0)
    assert of_target(diary.uid, "workouts", "2w") == [
        "Workout target met in 1 of 2 weeks: 3 workouts or more a week from 28 Sep."]


def test_minutes_are_short_by_minutes(diary, sets):
    sets(diary.uid, 80, cardio=90)
    diary.cardio(ago(2), "Outdoor Run", 40), diary.cardio(ago(9), "Outdoor Run", 95)
    diary.save()
    assert of_target(diary.uid, "cardio", "2w")[1:] == [
        "11 to 17 Dec is not over yet: 40 min so far, 50 min short of the target."]


def test_only_a_stretch_that_is_shorter_is_said_to_be(diary, sets):
    sets(diary.uid, 80, workouts=2)
    trains(diary, 3, 3, 3)
    held = of_target(diary.uid, "workouts", None, on=(ago(16), DAY))  # 7 days, 7 days and 3
    assert held == ["Workout target met in 2 of 2 weeks: 2 workouts or more a week from 28 Sep.",
                    "15 to 17 Dec is in no count, as it is not 7 whole days: 1 workout."]
    assert not any("whole days" in x for over in ("1w", "2w", "4w", "12w") for x in of_target(diary.uid, "workouts", over))


@pytest.mark.parametrize("thing, target, today, words", [
    ("food", 2000, 1500, "1,500 kcal so far, with 500 kcal of the target left."),
    ("food", 2000, 2000, "2,000 kcal so far, with 0 kcal of the target left."),
    ("food", 2000, 2100, "2,100 kcal so far, over the target already."),
    ("protein", 100, 60, "60 g so far, 40 g short of the target."),
    ("protein", 100, 100, "100 g so far, and the target is met.")])
def test_a_day_goes_by_the_same_rule_as_a_week(diary, sets, thing, target, today, words):
    sets(diary.uid, 80, **{thing: target})
    for n in range(4):
        amount = today if n == 0 else target
        diary.eat(ago(n), amount if thing == "food" else 500, protein=amount if thing == "protein" else None)
    diary.save()
    unit = "2,000 kcal or less" if thing == "food" else "100 g or more"
    called = "Calorie" if thing == "food" else "Protein"
    now = f"17 Dec is not over yet: {words}"
    assert of_target(diary.uid, thing, "1w")[-2:] == [f"{called} target met on 3 of 3 days: {unit} from 28 Sep.", now]
    say(diary.uid, "all", 0, about="food")  # and then it is over, and counts
    met = 3 + ("over" not in words and "short" not in words)
    assert of_target(diary.uid, thing, "1w") == [f"{called} target met on {met} of 4 days: {unit} from 28 Sep."]


def test_with_no_target_today_nothing_is_said_of_one(diary, sets):
    trains(diary, 3, 3)
    assert of_target(diary.uid, "workouts", "1w") == []
    sets(diary.uid, 80, workouts=3)
    sets(diary.uid, 2, workouts=None)
    assert not any("not over yet" in x for x in of_target(diary.uid, "workouts", "2w"))


def test_a_page_says_it_under_the_line_too(site, sets):
    client, _, uid, _ = site
    sets(uid, 80, workouts=3)
    trains(Diary(uid), 2, 3, 3, 2)
    page = " ".join(parse(opened(client, "/view?show=workouts&over=1w")).text().replace("\u00a0", " ").split())
    assert page.count("11 to 17 Dec is not over yet: 2 workouts so far, 1 short of the target.") == 1


# ================================================================ where the record begins

def asked(uid, **query):
    return data.get_data(uid, {"area": "food", "from_date": ago(5).isoformat(), "to_date": DAY.isoformat(), **query}, today=DAY)


WEEKLY = {"group_by": ["week"], "totals": {"kcal": ["sum", "per_day"]}}


def test_a_record_that_holds_only_a_day_of_nothing_eaten(diary):
    say(diary.uid, "nothing", 5, about="food")
    assert says(diary.uid, "food", over="all") == [["Food: 0 kcal on 12 Dec, the one day logged in all there is."]]
    areas = {a["area"]: a for a in data.what_is_logged(diary.uid)["areas"]}
    assert [areas["days"][key] for key in ("entries", "first", "last")] == [1, ago(5).isoformat(), ago(5).isoformat()]
    weekly = asked(diary.uid, **WEEKLY)
    assert weekly["rows"] == [["2026-12-14", 4, 0, None, None], ["2026-12-07", 2, 1, 0, 0]] and weekly["days_logged"] == 1
    assert weekly["totals"]["values"] == [0, 0] and weekly["note"].startswith("Nothing was eaten on 1 day from 12 to 17 Dec: ")
    assert not weekly["summary"].startswith("No ")


@pytest.mark.parametrize("totals", [{"kcal": ["sum"]}, {"kcal": ["per_day"]}, {"entries": ["count"]}, {"kcal": ["max"]}])
def test_a_day_of_nothing_eaten_is_a_logged_day_whatever_is_asked_of_it(diary, totals):
    say(diary.uid, "nothing", 5, 4, about="food")
    out = asked(diary.uid, group_by=["month"], totals=totals)
    assert out["days_logged"] == 2 and [row[:3] for row in out["rows"]] == [["2026-12", 6, 2]]


@pytest.mark.parametrize("query", [{}, {"group_by": ["meal"], "totals": {"kcal": ["sum"]}}, {"filters": {"meal": "lunch"}}])
def test_with_no_entry_to_list_the_note_says_nothing_was_eaten(diary, query):
    say(diary.uid, "nothing", 5, 4, about="food")
    out = asked(diary.uid, **query)
    assert out["rows"] == [] and out["days_logged"] == 2
    assert out["note"] == "Nothing was eaten on 2 days from 12 to 17 Dec: such a day is 0, with no entry of its own."
    before = asked(diary.uid, **{"from_date": ago(20).isoformat(), "to_date": ago(9).isoformat(), **query})
    assert before["note"] == "Nothing in food from 27 Nov to 8 Dec. The last one is on Sun 13 Dec."


def test_the_first_day_can_be_one_that_was_only_said_something_of(diary):
    say(diary.uid, "nothing", 30, about="food")
    say(diary.uid, "trained", 40)
    for n in range(1, 5):
        diary.eat(ago(n), 2000), diary.lift(ago(n), ("Bench Press", 60, 5))
    diary.save()
    [food], [workouts] = says(diary.uid, "food", over="all"), says(diary.uid, "workouts", over="all")
    assert food[0].startswith("Food: 1,600 kcal a day on average, over 5 logged days, ")
    assert "5 workouts" in workouts[0] and "7 Nov to 17 Dec" in workouts[0]
    [said] = says(diary.uid, "days said", over="all")
    assert said[0].startswith("Training, 7 Nov to 17 Dec: ")
    assert said[1].startswith("Food, 7 Nov to 17 Dec: nothing eaten on 1 day.")


@pytest.mark.parametrize("log", [
    lambda d: d.weigh(ago(50), 80), lambda d: d.measure(ago(50), "waist", 80), lambda d: d.eat(ago(50), 500),
    lambda d: d.lift(ago(50), ("Bench Press", 60, 5)), lambda d: d.cardio(ago(50), "Outdoor Run", 20),
    lambda d: d.climb(ago(50), "V3"), lambda d: say(d.uid, "nothing", 50, about="food"), lambda d: say(d.uid, "rest", 50)],
    ids=["weight", "waist", "food", "lift", "run", "climb", "nothing eaten", "rest"])
def test_the_record_begins_at_the_first_day_anything_is_known_of(diary, log):
    log(diary)
    diary.eat(ago(3), 2000)
    diary.save()
    with db.new_session() as s:
        user = s.get(User, diary.uid)
        assert fields.first_day(s, user, today=DAY) == ago(50)
        assert min(row["date"] for row in fields.AREAS["days"].load(s, user, None, None)) == ago(50)
    wanted, _ = page_reads.asked(diary.uid, ["food"], "all", None)
    assert page_reads.answer(diary.uid, wanted)["from"] == ago(50).isoformat()


def test_a_record_of_nothing_at_all_has_no_first_day(diary):
    with db.new_session() as s:
        assert fields.first_day(s, s.get(User, diary.uid), today=DAY) is None
    diary.eat(ago(-1), 500)  # dated tomorrow, by a person who has moved west since
    diary.save()
    with db.new_session() as s:
        assert fields.first_day(s, s.get(User, diary.uid), today=DAY) == DAY


# ================================================================ a name with a time of its own

MONTHS, LAST = "this month vs last month", "on:2026-11-01.2026-11-30"


@pytest.mark.parametrize("show, names", [
    ("weight in 8 weeks", ["weight~to-2027-02-11"]), ("food 15 Dec", ["food:2026-12-15"]),
    ("food 2026-12-15", ["food:2026-12-15"]), ("food yesterday", ["food:2026-12-16"]), ("yesterday", ["day:2026-12-16"]),
    ("sleep vs the time before", ["sleep~before"]), ("sleep vs October", ["sleep~on:2026-10-01.2026-10-31"]),
    ("squat since the break", ["lift:back-squat~break"]), ("squat to 150 kg", ["lift:back-squat~at:150"]),
    ("squat by sleep", ["lift:back-squat~sleep"]),
    ("squat the day after running", ["lift:back-squat~activity:run:day-after"]), ("water", [f"water~{LAST}"]),
    ("water and sleep", [f"water~{LAST}", f"sleep~{LAST}"])])
def test_a_name_with_a_time_of_its_own_keeps_it(diary, show, names):
    diary.lift(ago(3), ("Back Squat", 100, 5)), diary.cardio(ago(3), "Outdoor Run", 20)
    diary.save()
    wanted, missed = page_reads.asked(diary.uid, ["steps", show], MONTHS, None)
    assert missed == [] and [pieces.link_name(w) for w in wanted.wants] == [f"steps~{LAST}", *names]


@pytest.mark.parametrize("show", ["trends", "goals", "days said", "every lift", "water and trends"])
def test_a_plain_name_with_nothing_to_set_against_the_other_time_is_said_and_not_read_without_it(diary, show):
    wanted, [miss] = page_reads.asked(diary.uid, ["steps", show], MONTHS, None)
    assert [pieces.link_name(w) for w in wanted.wants] == [f"steps~{LAST}"]
    assert miss["name"] == f"{show} against 2026-11-01 to 2026-11-30"


def test_the_bests_are_read_for_the_first_time_and_say_the_other_was_not(diary):
    wanted, missed = page_reads.asked(diary.uid, ["steps", "bests"], MONTHS, None)
    assert missed == [] and [pieces.link_name(w) for w in wanted.wants] == [f"steps~{LAST}", "progress~best-list"]
    assert page_reads.answer(diary.uid, wanted)["note"] == (
        "Not read: progress~best-list against 2026-11-01 to 2026-11-30. The answer is without that time: ask for it in a call of "
        "its own.")


def test_the_period_a_name_brings_takes_the_place_of_both_times(diary):
    wanted, [miss] = page_reads.asked(diary.uid, ["food", "sleep last week"], MONTHS, None)
    assert [pieces.link_name(w) for w in wanted.wants] == ["food", "sleep"] and wanted.on == (ago(10), ago(4))
    assert miss["why"] == "show names a time of its own, and that one is used."


# ================================================================ a day left out has its own reason

def sides(uid, measure, by, first=ago(27), last=DAY):
    with db.new_session() as s:
        out = compare.sides(s, s.get(User, uid), measure, by, first, last, today=DAY)
    return out.get("left_out", 0), out.get("today", False)


@pytest.mark.parametrize("pair", ["food by steps", "steps by food", "food by water", "protein by steps"])
def test_a_clash_today_is_a_clash_and_not_a_day_that_is_not_over(diary, pair):
    for n in range(28):
        diary.eat(ago(n), 2000 + n % 2, protein=100 + n % 2)
        diary.measure(ago(n), "steps", 8000 + n), diary.measure(ago(n), "water_ml", 2000 + n)
    diary.save()
    assert sides(diary.uid, *pair.split(" by ")) == (0, True)
    said = day_facts.log_day(diary.uid, {"about": "food", "state": "nothing", "date": DAY.isoformat()}, "claude")
    assert sides(diary.uid, *pair.split(" by ")) == (1, False)
    [told] = says(diary.uid, pair, over="4w")
    assert any("1 day of food that may not be whole." in x for x in told) and not any("not over yet" in x for x in told)
    services.edit_entry(diary.uid, "day", said["id"], {"state": "all", "revision": 1}, "claude")  # its food is whole then, and its steps and water are not
    assert sides(diary.uid, *pair.split(" by ")) == (0, True)


@pytest.mark.parametrize("by, lag, left", [("steps", "", 2), ("steps", ":day-after", 2), ("protein", "", 2),
                                           ("protein", ":day-after", 4), ("protein", ":two-days-after", 3)])
def test_a_lagged_pair_counts_the_days_of_the_pair(diary, by, lag, left):
    """Food of 2 days that may not be whole, 2 days apart: each spoils its own day, and the day that looks back at it."""
    for n in range(1, 28):
        diary.eat(ago(n), 2000 + n % 2, protein=100 + n % 2), diary.measure(ago(n), "steps", 8000 + n)
    diary.save()
    say(diary.uid, "part", 10, 12, about="food")
    assert sides(diary.uid, "food", by + lag, last=ago(1)) == (left, False)


# ================================================================ the holes of climbs

def test_the_holes_of_climbs_go_by_all_climbs(diary):
    """V4 each week, V6 in the first and the last: 3 weeks with a workout of no details hide no climb of the V4."""
    for week in range(12):
        diary.climb(ago(83 - 7 * week), "V4")
    diary.climb(ago(83), "V6"), diary.climb(ago(5), "V6")
    diary.save()
    say(diary.uid, "trained", *(80 - 7 * week for week in range(2, 5)))
    [told] = says(diary.uid, "climbs", over="12w")
    assert not [x for x in told if "no figure" in x]
    lines = dict(reads(diary.uid, "climbs", over="12w")["climbs"].series)
    assert [mark[1] for mark in lines["V4"]] == [1] * 12
    assert [mark[1] for mark in lines["V6"]] == [1, 0, *[None] * 3, *[0] * 6, 1]  # it may have been one of those


def test_a_time_with_no_climb_of_any_grade_is_still_a_hole(diary):
    for week in (0, 1, 2, 3, 8, 9, 10, 11):
        diary.climb(ago(83 - 7 * week), "V4" if week % 2 else "V5")
    diary.save()
    say(diary.uid, "trained", *(80 - 7 * week for week in range(4, 8)))
    [told] = says(diary.uid, "climbs", over="12w")
    assert [x for x in told if "no figure" in x] == ["Climbs: no figure for 28 days, 23 Oct to 19 Nov."]
