"""Three calculations a person asks for (the figures rebuild, piece 1l): a thing by a limit they name, one time against
another, and since a break against before it. Each keeps the rules of the other comparisons: counts, 5 a side before an
average, 10 and 4 spells before a claim, small changes, what nobody spoke for named, part-logged food left out. Made-up
records in the switched stores. No network, no clock but the test's: today is Thursday 17 December 2026."""
import re
from datetime import date, timedelta

import pytest

from app import db, pieces, view_web
from app.models import User
from app.services import page_reads
from tests.test_figures_compared import groups, said, says  # noqa: F401 - said is a fixture
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_pieces_list import OWNER, TODAY, missed, names
from tests.test_rebirth_memory import DAY, person  # noqa: F401 - fixtures

NOVEMBER, DECEMBER = [ago(n) for n in range(17, 47)], [ago(n) for n in range(17)]


def answered(uid, show, over=None, on=None):
    ask, _ = page_reads.asked(uid, [show], over, on)
    return page_reads.answer(uid, ask)


def one(uid, show, over=None):
    [held] = says(uid, show, over=over)
    return [x for x in held if "from the day given" not in x]


# ================================================================ how it is asked, and its link

@pytest.mark.parametrize("text, name", [
    ("bench after nights under 6 hours", "lift:bench-press~sleep:under-6"),  # the two of the contract
    ("squat on days over 150 g protein", "lift:back-squat~protein:over-150"),
    ("bench by sleep under 6 hours", "lift:bench-press~sleep:under-6"), ("bench when sleep is under 6", "lift:bench-press~sleep:under-6"),
    ("bench by sleep under 390 minutes", "lift:bench-press~sleep:under-6.5"), ("bench when I slept less than six hours", "lift:bench-press~sleep:under-6"),
    ("food on days with 6 hours or more of sleep", "food~sleep:from-6"), ("bench on days with at most 2,000 calories", "lift:bench-press~calories:upto-2000"),
    ("food by steps over 10k", "food~steps:over-10000"), ("bench on days over 2 litres of water", "lift:bench-press~water:over-2000"),
    ("bench by weight under 180 lb", "lift:bench-press~weight:under-81.65"), ("food by protein over 150 g", "food~protein:over-150"),
    ("lift:bench-press~sleep:under-6:day-after", "lift:bench-press~sleep:under-6:day-after"),
    ("bench since the break", "lift:bench-press~break"), ("squat before and after my two weeks off", "lift:back-squat~break"),
    ("bench now vs before the break", "lift:bench-press~break"),
    (pieces.Timed("bench against the time before", "bench", against=pieces.BEFORE), "lift:bench-press~before"),
    (pieces.Timed("food against 2026-11-01 to 2026-11-30", "food", against=(date(2026, 11, 1), date(2026, 11, 30))),
     "food~on:2026-11-01.2026-11-30")])
def test_what_is_asked_is_one_name_and_opens_as_it_was(text, name):
    assert names(text) == [name]
    got = pieces.read_link(f"show={name}", TODAY)
    assert [pieces.link_name(w) for w in got.wants] == [name] and not got.dropped
    assert pieces.query(got) == f"show={name}"


@pytest.mark.parametrize("text", [
    "bench on days over 2 of water", "bench by sleep under 6 kg", "bench by protein over 150 hours", "bench by squat over 100 kg",
    "bench on days between 5 and 6 hours of sleep", "goal bench by sleep under 6 hours", "sleep under 6 hours", "bench by weight under"])
def test_a_limit_that_could_be_read_two_ways_is_not_read(text):
    assert missed(text)[0]["name"] == text


@pytest.mark.parametrize("name", [
    "food~sleep:under", "food~sleep:under-", "food~sleep:under-06", "food~sleep:under-6.50", "food~sleep:under--6", "food~sleep:least-6",
    "food~climbs:over-3", "food~bests:over-1", "food~lift:bench-press:over-100", "food~on:2026-11-30.2026-11-01", "food~on:2026-11-01",
    "food~on:2026-12-01.2026-12-23", "food~before:2", "goal~break", "goal:7~before", "notes~break", "food~break:day-after", "food~sleep:under-12345678"])
def test_no_other_form_of_a_link_opens(name):
    assert pieces.read_link(f"show={name}", TODAY) is None


def test_a_weight_with_no_unit_is_in_the_persons_own():
    held = lambda **more: pieces.link_name(pieces.named(["bench by weight under 180"], None, None, OWNER, today=TODAY, **more)[0].wants[0])  # noqa: E731
    assert held() == "lift:bench-press~weight:under-180" and held(pounds=True) == "lift:bench-press~weight:under-81.65"


# ================================================================ a limit

def slept(diary, n=60, low=5, high=8, less=300):
    """Food every day, less of it after a short night, and a short night every second day."""
    for d in range(n):
        diary.measure(ago(d), "sleep_hours", low if d % 2 else high)
        diary.eat(ago(d), 2300 - (less if d % 2 else 0) + d % 5)
    diary.save()


def test_a_limit_parts_the_days_at_the_number_the_person_named(diary):
    slept(diary)
    held = one(diary.uid, "food by sleep under 6 hours")
    assert held[0] == "Food: 2,002 kcal on 30 days after under 6 hours of sleep, 2,302 kcal on 29 days after 6 hours or more, 25 Sep to 17 Dec."
    assert held[1] == "Food tends to be lower on days after under 6 hours of sleep. The record does not say why."
    assert [(g["key"], g["days"]) for g in groups(diary.uid, "food by sleep under 6 hours").groups] == [("inside", 30), ("outside", 29)]


@pytest.mark.parametrize("way, inside", [("under", 1), ("less than", 1), ("at most", 4), ("over", 4), ("at least", 7), ("8 or more", None)])
def test_a_day_on_the_number_itself_is_on_the_side_its_word_says(diary, way, inside):
    for n, hours in enumerate((5, 5.5, 6, 6, 6, 7, 7, 8, 8)):
        diary.measure(ago(n), "sleep_hours", hours)
        diary.eat(ago(n), 2000)
    diary.save()
    show = f"food by sleep {way} 6 hours" if inside else "food by sleep 8 or more hours"
    counted = {g["key"]: g["days"] for g in groups(diary.uid, show).groups}
    assert counted["inside"] == (inside or 2) and sum(counted.values()) == 8  # today's food is not over yet


def test_a_figure_is_set_against_the_limit_as_it_is_shown(diary):
    diary.measure(ago(1), "sleep_hours", 5.9999)  # shown as 6 hours
    diary.measure(ago(2), "sleep_hours", 5.98)
    for n in (1, 2):
        diary.eat(ago(n), 2000)
    diary.save()
    assert {g["key"]: g["days"] for g in groups(diary.uid, "food by sleep under 6 hours").groups} == {"inside": 1, "outside": 1}


def test_a_limit_with_few_days_gives_no_average_and_with_ten_in_two_spells_no_claim(diary):
    for n in range(20):
        diary.measure(ago(n), "sleep_hours", 5 if n < 4 else 8)
        diary.eat(ago(n), 2000 + 300 * (n < 4))
    diary.save()
    held = one(diary.uid, "food by sleep under 6 hours")
    assert held == ["Food, too few days to average, which takes 5 a side: 3 days after under 6 hours of sleep, 16 days after 6 hours or "
                    "more, 25 Sep to 17 Dec.", "Food by sleep under 6 hours leaves out today, which is not over yet."]
    for n in range(20, 40):
        diary.measure(ago(n), "sleep_hours", 5)
        diary.eat(ago(n), 2300)
    diary.save()
    held = one(diary.uid, "food by sleep under 6 hours")
    assert "23 days after under 6 hours" in held[0] and "too few days to tell. That takes 10 on each side, in 4 separate spells." in held[1]


def test_all_days_on_one_side_says_so_and_days_with_no_figure_are_named(diary):
    for n in range(12):
        diary.eat(ago(n), 2000)
        if n > 2:
            diary.measure(ago(n), "sleep_hours", 8)
    diary.save()
    held = one(diary.uid, "food by sleep under 6 hours")
    assert "Every night with sleep logged is on that side, so there is no other to compare." in held
    assert "2 days with food have no sleep logged." in held


def test_part_logged_food_is_on_neither_side_of_a_limit(diary, said):
    for n in range(24):
        diary.eat(ago(n), 2600 if n % 2 else 2000)
        diary.measure(ago(n), "sleep_hours", 7)
    diary.save()
    said(food={ago(1): "part", ago(2): "part"})
    held = one(diary.uid, "sleep by calories over 2500")
    assert "on 11 days with over 2,500 kcal" in held[0] and "on 10 days with 2,500 kcal or less" in held[0]
    assert any("leaves out 2 days of food that may not be whole" in x for x in held)


# ================================================================ one time against another

def test_this_month_against_last_has_the_days_of_both(diary):
    for day in NOVEMBER[:20]:
        diary.eat(day, 2500)
    for day in DECEMBER:
        diary.eat(day, 2000)
    diary.save()
    out = answered(diary.uid, "food this month vs last month")
    assert (out["from"], out["to"]) == ("2026-12-01", "2026-12-17") and out["links"]["view"].endswith("/view?show=food~on:2026-11-01.2026-11-30&over=2026-12-01")
    assert out["results"][0]["says"] == [
        "Food against 1 to 30 Nov: 500 kcal lower than from 1 to 30 Nov.",
        "No claim is made of it: each time is 1 spell of days, and a claim takes 4 on each side.",
        "Food: 2,000 kcal on 16 of 17 days from 1 to 17 Dec, 2,500 kcal on 20 of 30 days from 1 to 30 Nov.",
        "Food against 1 to 30 Nov leaves out today, which is not over yet: 2,000 kcal so far."]


def test_a_change_under_the_least_that_matters_counts_as_none(diary):
    for n in range(47):
        diary.eat(ago(n), 2000 if n < 17 else 2100)  # 100 kcal is the least for food, and more than it is asked for
    diary.save()
    held = one(diary.uid, "food this month vs last month")
    assert [*held[:2], *held[3:]] == [
        "Food against 1 to 30 Nov: 100 kcal lower than from 1 to 30 Nov.", "A change this small counts as none for food.",
        "Food against 1 to 30 Nov leaves out today, which is not over yet: 2,000 kcal so far."]


def test_a_side_of_a_time_with_fewer_than_five_days_gives_no_average(diary):
    for n in range(47):
        if n < 4 or n > 16:
            diary.eat(ago(n), 2000)
    diary.save()
    assert one(diary.uid, "food this month vs last month") == [
        "Food, too few days to average, which takes 5 a side: 3 of 17 days from 1 to 17 Dec, 30 days from 1 to 30 Nov.",
        "Food against 1 to 30 Nov leaves out today, which is not over yet: 2,000 kcal so far."]


def test_a_day_against_a_day_is_the_two_figures(diary):
    diary.eat(ago(0), 1800)
    diary.eat(ago(1), 2100)
    diary.save()
    assert one(diary.uid, "food today vs yesterday") == [
        "Food against 16 Dec: 300 kcal lower than on 16 Dec.", "Today is not over yet.",
        "Food: 1,800 kcal so far on 17 Dec, 2,100 kcal on 16 Dec."]


def test_what_is_done_is_a_week_over_the_weeks_somebody_spoke_for(diary, said):
    for n in (0, 2, 4, 7, 9, 11):  # 3 a week in the last two
        diary.lift(ago(n), ("Bench Press", 60, 5))
    diary.lift(ago(15), ("Bench Press", 60, 5))  # the week before that has 1, and the one before it nobody spoke for
    diary.save()
    held = one(diary.uid, "workouts vs the time before", over="2w")
    assert held[2] == ("Workouts: 3 workouts a week from 4 to 17 Dec, 6 workouts in all; 1 workout a week from 20 Nov to 3 Dec, 1 workout in all, "
                       "with nothing logged or said of training in 1 of 2 weeks.")
    assert held[0] == "Workouts against the time before: 2 workouts a week more than from 20 Nov to 3 Dec."
    assert all(g["days"] is None for g in groups(diary.uid, "workouts vs the time before", over="2w").groups)


def test_a_week_against_a_week_is_the_totals_with_their_days(diary):
    for n in (0, 2, 5, 7, 9, 10):
        diary.lift(ago(n), ("Bench Press", 60, 5))
    diary.save()
    assert one(diary.uid, "workouts this week vs last week")[:2] == [
        "Workouts against 7 to 13 Dec: 2 workouts fewer than from 7 to 13 Dec.",
        "No claim is made of it: each time is 1 spell of days, and a claim takes 4 on each side."]


def test_a_time_nobody_spoke_for_is_not_a_time_of_nothing(diary):
    diary.lift(ago(0), ("Bench Press", 60, 5))
    diary.save()
    held = one(diary.uid, "workouts this week vs last week")
    assert "nothing logged or said of training in 7 days from 7 to 13 Dec" in held[0] and not any("than from" in x for x in held)


def test_a_time_that_is_known_to_hold_nothing_is_nought(diary, said):
    diary.lift(ago(0), ("Bench Press", 60, 5))
    diary.save()
    said(training={date(2026, 12, 7) + timedelta(days=n): "rest" for n in range(7)})
    held = one(diary.uid, "workouts this week vs last week")
    assert "0 workouts in 7 days from 7 to 13 Dec" in held[2] and held[0] == (
        "Workouts against 7 to 13 Dec: 1 workout more than from 7 to 13 Dec.")


def test_part_logged_food_is_in_neither_time(diary, said):
    for n in range(47):
        diary.eat(ago(n), 2000 if n not in (2, 20) else 100)
    diary.save()
    said(food={ago(2): "part", ago(20): "part"})
    held = one(diary.uid, "food this month vs last month")
    assert held[2] == "Food: 2,000 kcal on 15 of 17 days from 1 to 17 Dec, 2,000 kcal on 29 of 30 days from 1 to 30 Nov."
    assert held[0] == "Food against 1 to 30 Nov: the same as from 1 to 30 Nov." and "leaves out 2 days of food" in held[-2]
    assert held[-1] == "Food against 1 to 30 Nov leaves out today, which is not over yet: 2,000 kcal so far."


def test_two_times_that_share_days_and_a_time_before_everything_are_not_compared(diary):
    diary.eat(ago(0), 2000)
    diary.save()
    assert one(diary.uid, "food against 2026-12-01 to 2026-12-10", over="4w") == [
        "Food against 1 to 10 Dec: the two times share days, so they are not compared."]
    assert one(diary.uid, "food against the time before", over="all") == [
        "Food against the time before: there is no time before all there is."]


def test_the_time_before_moves_on_with_the_calendar(diary):
    slept(diary)
    ask, _ = page_reads.asked(diary.uid, ["food vs the time before"], "4w")
    assert pieces.query(ask) == "show=food~before&over=4w"
    assert "from 20 Nov to 17 Dec" in one(diary.uid, "food vs the time before", over="4w")[2]
    assert "from 23 Oct to 19 Nov" in one(diary.uid, "food vs the time before", over="4w")[0]


def test_pounds_agree_with_each_other(diary):
    for n in range(47):
        diary.weigh(ago(n), 80 if n < 17 else 82.3)
    diary.save()
    with db.new_session() as s:
        s.get(User, diary.uid).weight_unit = "lb"
        s.commit()
    held = one(diary.uid, "weight this month vs last month")
    now, then, gap = (float(re.search(rf"{at}([\d.]+) lb", " ".join(held))[1]) for at in ("Weight: ", "Dec, ", "Nov: "))
    assert (now, then) == (176.4, 181.4) and gap == round(then - now, 1)


# ================================================================ since a break

def broke(diary, name="Bench Press"):
    """Every third day but for 40 days off, 5 kg less after it than before: 8 sessions since, 30 before."""
    for n in range(0, 24, 3):
        diary.lift(ago(n), (name, 60, 5))
    for n in range(61, 151, 3):
        diary.lift(ago(n), (name, 80 if n < 82 else 70, 5))
    diary.save()


def test_since_a_break_stands_against_as_long_before_it_and_against_all_before_it(diary):
    broke(diary)
    held = one(diary.uid, "bench since the break")
    assert held[2] == "The break was 39 days, 18 Oct to 25 Nov, with no Bench Press logged."
    assert held[3] == ("Bench Press, estimated max: 70 kg on 8 days from 26 Nov to 17 Dec, 91.9 kg on 8 days from 26 Sep to 17 Oct, "
                       "84.4 kg on 30 days from 22 Jul to 17 Oct.")
    assert held[0] == ("Bench Press before and after a break: 21.9 kg lower than from 26 Sep to 17 Oct, and 14.4 kg lower than from 22 "
                       "Jul to 17 Oct.")
    assert held[1].startswith("No claim is made of it")
    drawn = groups(diary.uid, "bench since the break")
    assert [g["key"] for g in drawn.groups] == ["since", "as-long", "before"]
    assert [g["days"] for g in drawn.groups] == [8, 8, 30]


def test_a_record_with_no_break_says_its_longest_gap_and_how_to_ask_about_it(diary):
    for n in [*range(0, 30, 3), *range(41, 80, 3)]:
        diary.lift(ago(n), ("Bench Press", 60, 5))
    diary.save()
    out = answered(diary.uid, "bench since my two weeks off")
    assert out["results"][0]["says"][0] == ("Bench Press: no break. That takes 21 days or more with none logged, and its longest was 13 days, "
                                            "7 to 19 Nov.")
    [text, first] = re.search(r"send (.+), with from_date (\S+)\.$", out["note"]).groups()
    told = answered(diary.uid, text, on=(date.fromisoformat(first), DAY))
    assert "Bench Press, estimated max: 70 kg on 10 days from 20 Nov to 17 Dec, 70 kg on" in told["results"][0]["says"][2]


def test_a_break_that_is_not_over_has_nothing_after_it(diary):
    for n in range(40, 100, 3):
        diary.lift(ago(n), ("Bench Press", 60, 5))
    diary.save()
    assert one(diary.uid, "bench since the break")[0] == (
        "Bench Press: none logged since 7 Nov, 40 days, so the break is not over and there is nothing after it to compare.")


# ================================================================ on the page

@pytest.mark.parametrize("show", ["food by sleep under 6 hours", "food this month vs last month", "food vs the time before",
                                  "bench since the break", "workouts this month vs last month", "bench against 2026-08-01 to 2026-08-31"])
def test_each_is_drawn_by_the_link_an_answer_gives(diary, show):
    slept(diary)
    broke(diary)
    link = answered(diary.uid, show)["links"]["view"].partition("?")[2]
    ask = pieces.read_link(link, DAY)
    assert ask is not None and not ask.dropped
    page = view_web.view(diary.uid, ask)
    title, lead, drawings = page_reads.read(diary.uid, ask, page=True)
    assert "bars" in [d.picture for d in drawings] and page
    said_ = answered(diary.uid, show)["results"][0]["says"]
    assert lead.startswith(said_[0])
    assert title == groups(diary.uid, show).said


def test_a_thing_never_logged_says_only_that(diary):
    slept(diary)
    for show in ("steps vs the time before", "steps since the break", "steps by sleep under 6 hours"):
        assert one(diary.uid, show) == ["No steps logged yet."]
