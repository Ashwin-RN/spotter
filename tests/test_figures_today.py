"""Today is not over (the figures rebuild, contract figures-phase-1, 1m): food with everything in it, water and steps add up
through a day, so an average, a comparison, a week's mark in a line and the calories that keep weight steady are without
today until it is over, and each answer says so. Today itself is always given, so far. Made-up records in the switched
stores. No network, no clock but the test's."""
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app import day_rules, db, import_store, measure_store, services
from app.models import User
from app.services import compare, data, day_facts, page_reads, progress, trends
from tests.test_day_page import words
from tests.test_figures_compared import groups, says, sides
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

# What a day comes to, for a person whose every day is the same, and what of it is there by each hour.
WHOLE = {"food": 2000, "protein": 150, "water": 2500, "steps": 8000}
HOURS = {"nothing yet": None, "breakfast": Decimal("0.2"), "noon": Decimal("0.5"), "night": Decimal(1)}


def day_of(diary, on, part=Decimal(1), whole=WHOLE):
    diary.eat(on, int(whole["food"] * part), protein=float(whole["protein"] * part))
    diary.measure(on, "water_ml", float(whole["water"] * part))
    diary.measure(on, "steps", float(whole["steps"] * part))


def same_days(diary, part, days=90):
    """The same food, water and steps every day, a weight that does not move, bench every second day, and today by part."""
    for n in range(1, days + 1):
        day_of(diary, ago(n))
        diary.weigh(ago(n), 80)
        if n % 2:
            diary.lift(ago(n), ("Bench Press", 60 + (n < 40), 5))
    if part is not None:
        day_of(diary, DAY, part)
    return diary.save()


def say(uid, state, on=DAY):
    return ok(day_facts.log_day(uid, {"about": "food", "state": state, "date": on.isoformat()}, "claude"))


def by_day(uid, thing, first=ago(27)):
    with db.new_session() as s:
        return compare.amounts(s, s.get(User, uid), thing, first, DAY, today=DAY)


# ================================================================ the rule

@pytest.mark.parametrize("told, open_", [({}, True), ({DAY: "part"}, True), ({DAY: "nothing"}, False), ({DAY: "all"}, False),
                                         ({ago(1): "all"}, True)])
def test_today_can_still_grow_until_they_say_it_is_all(told, open_):
    assert day_rules.not_over(DAY, told) == ({DAY} if open_ else set())
    assert day_rules.not_over(None, told) == set()  # a reader that takes every day as over


def test_today_is_no_day_to_average_while_it_can_grow():
    logged = {ago(n) for n in range(5)}
    assert day_rules.food_days(logged, {}, DAY) == logged - {DAY}
    assert day_rules.food_days(logged, {}) == logged
    assert day_rules.food_days(logged, {DAY: "all"}, DAY) == logged
    assert day_rules.food_days(logged, {DAY: "part"}, DAY) == logged - {DAY}
    assert day_rules.food_days(logged - {DAY}, {DAY: "nothing"}, DAY) == logged  # nothing eaten is a day of 0
    assert day_rules.food_days(logged, {DAY: "nothing"}, DAY) == logged - {DAY}  # and then something was


def test_what_adds_up_through_a_day_is_food_water_and_steps_and_no_other_thing():
    assert compare.GROWS == {"food", "protein", "carbs", "fat", "water", "steps"}


# ================================================================ the proof of 1m: the same number at any hour

@pytest.mark.parametrize("hour", HOURS)
@pytest.mark.parametrize("over", ["1w", "4w", "12w"])
def test_the_same_day_every_day_has_the_same_average_at_any_hour(diary, hour, over):
    same_days(diary, HOURS[hour])
    for thing, average in (("food", "2,000 kcal"), ("protein", "150 g"), ("water", "2,500 ml"), ("steps", "8,000 steps")):
        lines = " ".join(says(diary.uid, thing, over=over)[0])
        assert re.search(r": ([\d,]+ \w+) a day on average", lines)[1] == average
        counted = int(re.search(r"over (\d+) logged days", lines)[1])
        assert counted == int(over[:-1]) * 7 - 1  # today is in the window, and no day the figure rests on
        leaves = "leave" if thing == "steps" else "leaves"
        assert (f"{thing.capitalize()} {leaves} out today, which is not over yet: " in lines) is (hour != "nothing yet")
        assert "may not be whole" not in lines


@pytest.mark.parametrize("hour", HOURS)
def test_calories_a_day_and_maintenance_are_the_same_at_any_hour(diary, hour):
    out = trends.get_trends(same_days(diary, HOURS[hour]).uid)
    calories, steady = out["calories"], out["maintenance"]
    assert (calories["avg_7d"], calories["days_logged_7d"], calories["avg_28d"], calories["days_logged_28d"]) == (2000, 6, 2000, 27)
    assert (steady["kcal"], steady["intake_avg_kcal"], steady["days_logged"], steady["window_days"]) == (2000, 2000, 20, 21)
    logged = hour != "nothing yet"
    assert ("over 27 of the last 28, without today, which is not over yet." in out["summary"]) is logged
    assert ("from 20 logged days of the last 21. Left out: today, not over yet." in out["summary"]) is logged
    assert steady.get("left_out") == ([{"why": "not over yet", "days": [DAY.isoformat()]}] if logged else None)
    assert out["how"].endswith(trends.TODAY_HOW) is logged


@pytest.mark.parametrize("hour", HOURS)
def test_the_12_weeks_beside_a_lift_are_the_same_at_any_hour(diary, hour):
    out = progress.get_progress(same_days(diary, HOURS[hour]).uid, "Bench Press")
    weeks = out["lift"]["same_weeks"]
    assert (weeks["kcal_average"], weeks["kcal_days_logged"]) == (2000, 83)
    logged = hour != "nothing yet"
    assert ("2,000 kcal a day on 83 days logged, without today, which is not over yet." in out["summary"]) is logged
    assert out["how"].endswith(trends.TODAY_HOW) is logged


def asked(uid, area, totals, **more):
    out = ok(data.get_data(uid, {"area": area, "totals": totals, **more}))
    return out, dict(zip(out["totals"]["columns"], out["totals"]["values"]))


@pytest.mark.parametrize("hour", HOURS)
def test_get_data_gives_the_same_day_at_any_hour(diary, hour):
    uid, logged = same_days(diary, HOURS[hour]).uid, hour != "nothing yet"
    out, food = asked(uid, "food", {"kcal": ["per_day", "sum"], "protein_g": ["per_day"], "entries": ["per_day"]})
    assert (food["kcal_per_day"], food["protein_g_per_day"], food["entries_per_day"]) == (2000, 150, 1)
    assert food["kcal_sum"] == 27 * 2000 + int(2000 * (HOURS[hour] or 0))  # a sum is of all that is logged
    assert out["days_logged"] == 27  # of the days the averages rest on
    assert out.get("note") == ("Today is not over yet: kcal_per_day, protein_g_per_day, entries_per_day and days_logged leave "
                               "it out." if logged else None)
    for kind, whole in (("water_ml", 2500), ("steps", 8000)):
        out, held = asked(uid, "measurements", {"value": ["per_day", "avg", "min", "max"]}, filters={"kind": kind})
        assert set(held.values()) == {whole}
        assert ("value_per_day, value_avg, value_min and days_logged leave it out." in out.get("note", "")) is logged
    out, days = asked(uid, "days", {"kcal": ["avg", "min"], "food_entries": ["sum"]})
    assert (days["kcal_avg"], days["kcal_min"]) == (2000, 2000) and days["food_entries_sum"] == 27 + logged


# ================================================================ each reader

@pytest.mark.parametrize("hour", ["breakfast", "noon"])
def test_a_comparison_has_today_on_no_side_and_says_so(diary, hour):
    same_days(diary, HOURS[hour])
    diary.lift(DAY, ("Bench Press", 60, 5))
    uid = diary.save().uid
    for show in ("food by workouts", "protein by bench", "steps by workouts", "water by weekend", "food by thursday"):
        held = says(uid, show)[0]
        measure = show.partition(" ")[0]
        average = {"food": "2,000 kcal", "protein": "150 g", "steps": "8,000 steps", "water": "2,500 ml"}[measure]
        assert held[0].startswith(f"{measure.capitalize()}: {average} on ") and f", {average} on " in held[0], held
        leaves = "leave" if measure == "steps" else "leaves"
        assert sum(f"{leaves} out today, which is not over yet." in line for line in held) == 1
        assert not any("may not be whole" in line for line in held)
    assert all(g["average"] == 2000 for g in sides(uid, "food", "weekday")["groups"])


def test_a_thing_compared_by_food_water_or_steps_has_no_day_of_today(diary):
    """Today would stand among the days of little food, few steps and little water."""
    for n in range(1, 41):
        kcal = 2400 if n % 2 else 1800
        day_of(diary, ago(n), whole={"food": kcal, "protein": 100, "water": 2 * kcal, "steps": 4 * kcal})
        diary.lift(ago(n), ("Bench Press", 60 + (n % 2) * 10, 5))
    day_of(diary, DAY, HOURS["breakfast"])
    diary.lift(DAY, ("Bench Press", 200, 5))
    uid = diary.save().uid
    for by in ("food", "steps", "water"):
        out = sides(uid, "lift:bench-press", by)
        assert out["today"] is True and "left_out" not in out and out["unmatched"] == 0
        assert {g["key"]: g["days_with"] for g in out["groups"]} == {"upper": 20, "lower": 20}
        assert DAY not in {day for g in out["groups"] for day, _ in g["points"]}
        assert f"Bench Press by {by} leaves out today, which is not over yet." in says(uid, f"bench by {by}")[0]
    out = sides(uid, "lift:bench-press", "steps:upto-8000")  # a limit the person named: today keeps to it by its hour alone
    assert {g["key"]: g["days_with"] for g in out["groups"]} == {"inside": 20, "outside": 20} and out["today"] is True
    out = sides(uid, "food", "sleep")
    assert out["groups"] == [] and out["unmatched"] == 40


def test_the_day_after_is_judged_by_a_day_that_is_over(diary):
    for n in range(41):
        diary.eat(ago(n), (2400 if n % 2 else 1800) if n else 300)
        diary.weigh(ago(n), 80 + (n % 2) / 2)
    out = sides(diary.save().uid, "weight", "food:day-after")
    assert "today" not in out and DAY in {day for g in out["groups"] for day, _ in g["points"]}


def test_a_stretch_against_another_leaves_today_out_of_its_average(diary):
    uid = same_days(diary, HOURS["breakfast"]).uid
    held = says(uid, "food against before", over="1w")[0]
    assert held[0].startswith("Food: 2,000 kcal on 6 of 7 days from 11 to 17 Dec, 2,000 kcal on 7 days from 4 to 10 Dec.")
    assert held[1] == "That is the same as from 4 to 10 Dec."
    assert held[-1] == "Food against the time before leaves out today, which is not over yet: 400 kcal so far."
    steps = says(uid, "steps against before", over="1w")[0]
    assert "8,000 steps on 6 of 7 days" in steps[0] and steps[-1].endswith("which is not over yet: 1,600 steps so far.")


def test_today_against_yesterday_is_todays_own_figure_so_far(diary):
    uid = same_days(diary, HOURS["breakfast"]).uid
    yesterday = ago(1).isoformat()
    for thing, so_far, whole in (("food", "400 kcal", "2,000 kcal"), ("water", "500 ml", "2,500 ml"),
                                 ("steps", "1,600 steps", "8,000 steps")):
        held = says(uid, f"{thing} against {yesterday}", on=(DAY, DAY))[0]
        assert held[0] == f"{thing.capitalize()}: {so_far} so far on 17 Dec, {whole} on 16 Dec."
        assert "Today is not over yet." in held and not any("leaves out" in line for line in held)
    say(uid, "all")
    held = says(uid, f"food against {yesterday}", on=(DAY, DAY))[0]
    assert held[0] == "Food: 400 kcal on 17 Dec, 2,000 kcal on 16 Dec." and "Today is not over yet." not in held


def test_today_asked_for_alone_is_so_far(diary):
    uid = same_days(diary, HOURS["breakfast"]).uid
    ok(services.update_settings(uid, {"calorie_target_kcal": 2200, "protein_target_g": 140}, "web"))
    assert says(uid, "food today")[0][0] == "Food: 400 kcal so far, target 2,200 kcal."
    assert says(uid, "protein today")[0][0] == "Protein: 30 g so far, 110 g left."
    assert says(uid, "water today")[0] == ["Water: 500 ml so far."] and says(uid, "steps today")[0] == ["Steps: 1,600 steps so far."]
    assert says(uid, "day")[0][0] == "400 kcal so far, 1,800 kcal left."
    yesterday = ago(1).isoformat()
    assert says(uid, "food", on=(ago(1), ago(1)))[0][0] == "Food: 2,000 kcal."  # that day had no target
    assert says(uid, "water", on=(ago(1), ago(1)))[0] == ["Water: 2,500 ml."]
    say(uid, "all")
    assert says(uid, "food today")[0][0] == "Food: 400 kcal, target 2,200 kcal."
    assert says(uid, "water today")[0] == ["Water: 500 ml so far."]  # nothing said of food is said of water


def test_a_weeks_mark_in_a_line_is_without_today_and_a_days_own_mark_is_so_far(diary):
    uid = same_days(diary, HOURS["breakfast"]).uid
    wanted, _ = page_reads.asked(uid, ["food"], "12w", None)
    line = [r for d in page_reads.read(uid, wanted, page=True)[2] for r in d.data if r.series][0].series[0][1]
    assert len(line) < 80 and {value for _, value, _ in line} == {2000}
    wanted, _ = page_reads.asked(uid, ["food"], "1w", None)
    line = [r for d in page_reads.read(uid, wanted, page=True)[2] for r in d.data if r.series][0].series[0][1]
    assert [value for _, value, _ in line] == [2000] * 6 + [400] and line[-1][2] == "400 kcal so far"


def test_several_days_at_once_say_todays_food_apart(diary):
    uid = same_days(diary, HOURS["breakfast"]).uid
    lead = says(uid, "day", on=(ago(6), DAY))[0][0]
    assert "2,000 kcal a day on 6 days with food, without today, which is not over yet." in lead


def test_a_question_of_get_figures_says_what_get_data_says(diary):
    uid = same_days(diary, HOURS["breakfast"]).uid
    week = {"area": "food", "group_by": ["week"], "totals": {"kcal": ["per_day"]}}
    wanted, _ = page_reads.asked(uid, [week], None, None)
    held = page_reads.answer(uid, wanted)["results"][0]["says"]
    assert "Today is not over yet: kcal_per_day and days_logged leave it out." in held
    out = ok(data.get_data(uid, week))
    assert out["rows"][:2] == [["2026-12-14", 4, 3, 2000], ["2026-12-07", 7, 7, 2000]]  # this week's is of its 3 days over
    summed = ok(data.get_data(uid, {**week, "totals": {"kcal": ["sum"]}}))
    assert summed["rows"][0] == ["2026-12-14", 4, 4, 6400] and "note" not in summed
    days = ok(data.get_data(uid, {**week, "group_by": ["day"]}))
    assert days["rows"][0] == [DAY.isoformat(), 400] and days["note"] == (
        "Today is not over yet: its own row is so far, and kcal_per_day in totals and days_logged leave it out.")


def test_get_log_gives_today_as_it_is(diary):
    uid = same_days(diary, HOURS["breakfast"]).uid
    assert services.get_log(uid)["days"][0]["food"]["total_kcal"] == 400


# ================================================================ when today is all there is

def test_with_no_other_day_there_is_no_average_and_today_is_so_far(diary):
    day_of(diary, DAY, HOURS["breakfast"])
    diary.lift(DAY, ("Bench Press", 60, 5))
    uid = diary.save().uid
    for thing, so_far in (("food", "400 kcal"), ("protein", "30 g"), ("water", "500 ml"), ("steps", "1,600 steps")):
        held = says(uid, thing)[0]
        assert held[0].startswith(f"{thing.capitalize()}: {so_far} today so far, the one day logged in these ")
        assert held[1] == "There is no average until the day is over." and "on average" not in " ".join(held)
    held = says(uid, "food by workouts")[0]
    assert held == ["Food by workouts leaves out today, which is not over yet.", "There is no other day to compare yet."]
    out = trends.get_trends(uid)
    assert out["calories"] is None and out["maintenance"] is None
    assert ("Food: 400 kcal today so far, the one day logged in the last 28. There is no average until the day is over."
            in out["summary"])
    assert out["maintenance_note"] == "Needs food logged on 14 more of the last 21 days. Today counts once it is over."
    data_, food = asked(uid, "food", {"kcal": ["per_day", "sum"]})
    assert food == {"kcal_per_day": None, "kcal_sum": 400} and data_["note"].endswith(
        "There is no other day to average: ask for sum to have today so far.")


def test_with_only_today_in_the_week_against_another_nothing_is_said_to_be_missing(diary):
    for n in range(8, 20):
        diary.eat(ago(n), 2000)
    diary.eat(DAY, 400)
    held = " ".join(says(diary.save().uid, "food against before", over="1w")[0])
    assert "none logged" not in held and "leaves out today, which is not over yet: 400 kcal so far." in held


# ================================================================ what can happen to a day

def test_all_said_counts_today_at_once_and_what_is_eaten_after_it_too(diary):
    same_days(diary, HOURS["noon"], days=9)
    uid = diary.uid
    say(uid, "all")
    figures, left = by_day(uid, "food")
    assert figures[DAY] == 1000 and left == {}
    assert by_day(uid, "protein")[0][DAY] == 75 and DAY in by_day(uid, "water")[1]  # it is said of food alone
    out = trends.get_trends(uid)
    assert out["calories"]["days_logged_7d"] == 7 and out["calories"]["avg_7d"] == round((6 * 2000 + 1000) / 7)
    diary.eat(DAY, 600, "Rice", "dinner")
    diary.save()
    assert by_day(uid, "food")[0][DAY] == 1600
    assert not any("not over" in line for line in says(uid, "food")[0])


def test_part_said_of_today_is_today_not_over_and_no_day_that_may_not_be_whole(diary):
    uid = same_days(diary, HOURS["noon"], days=9).uid
    say(uid, "part")
    say(uid, "part", ago(3))
    held = says(uid, "food")[0]
    assert held[1:3] == ["Food leaves out 1 day of food that may not be whole.",
                         "Food leaves out today, which is not over yet: 1,000 kcal so far."]
    out = sides(uid, "food", "weekend")
    assert out["left_out"] == 1 and out["today"] is True
    steady = trends.get_trends(uid)["maintenance_note"]
    assert "only part logged; today, not over yet." in steady


def test_nothing_said_of_today_is_a_day_of_0_until_something_is_eaten(diary):
    uid = same_days(diary, None, days=9).uid
    say(uid, "nothing")
    assert by_day(uid, "food")[0][DAY] == 0 and by_day(uid, "food")[1] == {}
    diary.eat(DAY, 300)
    diary.save()
    figures, left = by_day(uid, "food")
    assert DAY not in figures and left == {DAY: 300}


def test_a_week_with_four_days_said_to_be_whole_leaves_today_out_as_today(diary):
    """Thursday is today: Monday to Wednesday are said to be whole, and the Sunday before is of another week."""
    uid = same_days(diary, HOURS["noon"], days=9).uid
    for n in (1, 2, 3):
        say(uid, "all", ago(n))
    held = says(uid, "food")[0]
    assert not any("may not be whole" in line for line in held) and any("leaves out today" in line for line in held)
    say(uid, "all")
    assert by_day(uid, "food")[0][DAY] == 1000


def test_food_dated_after_today_is_todays(diary):
    same_days(diary, None, days=9)
    diary.eat(DAY + timedelta(days=1), 700)
    diary.measure(DAY + timedelta(days=1), "water_ml", 300)
    uid = diary.save().uid
    assert by_day(uid, "food")[1] == {DAY: 700} and by_day(uid, "water")[1] == {DAY: 300}
    out = trends.get_trends(uid)
    assert out["calories"]["avg_28d"] == 2000 and out["calories"]["days_logged_28d"] == 9
    say(uid, "all", DAY)
    assert by_day(uid, "food")[0][DAY] == 700


def test_a_day_is_over_by_the_persons_own_midnight(diary, switched):  # noqa: F811
    _, clock = switched
    uid = same_days(diary, HOURS["noon"], days=9).uid
    ok(services.update_settings(uid, {"time_zone": "Asia/Kolkata"}, "web"))
    clock[0] = datetime(2026, 12, 17, 18, 29, tzinfo=timezone.utc)  # 23:59 there
    assert "over 9 logged days" in says(uid, "food")[0][0] and any("leaves out today" in x for x in says(uid, "food")[0])
    clock[0] = datetime(2026, 12, 17, 18, 31, tzinfo=timezone.utc)  # 00:01 of 18 Dec there, and 17 Dec in London
    held = says(uid, "food")[0]
    assert "over 10 logged days" in held[0] and not any("not over" in x for x in held)
    calories = trends.get_trends(uid)["calories"]  # of 12 to 18 Dec: 5 whole days, and the 17th as it ended
    assert (calories["days_logged_7d"], calories["avg_7d"]) == (6, round((5 * 2000 + 1000) / 6))


def test_water_by_the_glass_and_steps_added_up_are_so_far_as_a_total_is(diary):
    uid = same_days(diary, None, days=9).uid
    for ml in (250, 500):
        ok(services.log_measurement(uid, {"kind": "water_ml", "value": ml, "mode": "increment"}, "claude"))
    ok(services.log_measurement(uid, {"kind": "steps", "value": 3000, "mode": "total"}, "claude"))
    assert by_day(uid, "water")[1] == {DAY: 750} and by_day(uid, "steps")[1] == {DAY: 3000}
    held = says(uid, "water today")[0]
    assert held[0] == "Water: 750 ml so far." and len(held) == 3
    assert "Water leaves out today, which is not over yet: 750 ml so far." in says(uid, "water")[0]


def test_a_weigh_in_a_night_and_a_workout_of_today_count_at_once(diary):
    for n in range(20):
        diary.weigh(ago(n), 80)
        diary.measure(ago(n), "sleep_hours", 8 if n else 4)
        diary.cardio(ago(n), "Outdoor Run", 30)
        diary.lift(ago(n), ("Bench Press", 60, 5))
    uid = diary.save().uid
    for thing in ("sleep", "weight", "cardio", "workouts"):
        figures, left = by_day(uid, thing)
        assert DAY in figures and left == {}
        assert "not over" not in " ".join(says(uid, thing)[0])
    assert "7 hours 48 minutes a night on average, over 20 logged days" in says(uid, "sleep")[0][0]


def test_an_import_of_past_days_counts_and_todays_own_rows_wait(diary):
    """An import writes the same rows: what it brings of days that are over is counted, of today it is not."""
    for n in range(10):
        row = diary.eat(ago(n), 2000 if n else 400)
        row.logged_by = "import"
    uid = diary.save().uid
    figures, left = by_day(uid, "food")
    assert set(figures) == {ago(n) for n in range(1, 10)} and left == {DAY: 400}


# ================================================================ the pages

def test_the_pages_say_that_today_is_left_out(site):
    client, _, uid, _ = site
    same_days(Diary(uid), HOURS["breakfast"])
    today = words(client.get(f"/day/{DAY}"))
    assert "Eaten today so far 400" in today and "2,000 kcal eaten a day last 7 days" in today
    assert "Average, 7 days" in today and "The food of the last 28 days is without today, which is not over yet." in today
    page = words(client.get("/progress"))
    assert "Last 7 days, 6 logged" in page and "Last 28 days, 27 logged" in page and "20 logged days, 27 Nov to 17 Dec" in page
    assert "The food of the last 28 days is without today, which is not over yet." in page
    lift = words(client.get("/progress/bench-press"))
    assert "Eaten: 2,000 kcal a day on 83 days logged, without today, which is not over yet" in lift
    say(uid, "all")
    for path in (f"/day/{DAY}", "/progress", "/progress/bench-press"):
        page = words(client.get(path))
        assert "without today" not in page and "so far" not in page and "not over yet" not in page


def test_the_pages_with_food_today_alone_have_no_average(site):
    client, _, uid, _ = site
    diary = Diary(uid)
    diary.eat(DAY, 400)
    diary.save()
    today = words(client.get(f"/day/{DAY}"))
    assert "Only today has food so far" in today and "No food in the last" not in today and "No food logged in" not in today
    page = words(client.get("/progress"))
    assert "Only today has food so far." in page and "No food logged in the last 28 days." not in page


def test_hi_says_when_todays_food_counts(site):
    assert "Today's food counts once the day is over" in words(site[0].get("/hi"))


# ================================================================ before the switch

@pytest.mark.old_side
def test_before_every_store_has_switched_today_counts_as_any_day(make_user):
    assert not import_store.folded() and not measure_store.active()
    uid = make_user(time_zone="UTC").id
    from app import users
    with db.new_session() as s:
        now = users.today_for(s.get(User, uid))
    for n, kcal in ((1, 2000), (0, 400)):
        ok(services.log_food(uid, {"entries": [{"description": "Dal", "kcal": kcal, "meal": "lunch"}],
                                   "date": (now - timedelta(days=n)).isoformat()}, "claude"))
    out = trends.get_trends(uid)
    assert (out["calories"]["avg_7d"], out["calories"]["days_logged_7d"]) == (1200, 2)
    assert "not over" not in out["summary"] + out["how"]
    held, food = asked(uid, "food", {"kcal": ["per_day"]})
    assert food == {"kcal_per_day": 1200} and "note" not in held
    assert "food_not_over" not in trends.get_days(uid)
