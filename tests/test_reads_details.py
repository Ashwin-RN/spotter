"""The answers that rest on what a person said of a set or a workout (contract figures-phase-2, 2h and 2i): each from a record
worked out by hand, one just short of its least and one with nothing said, then 12 made-up people. The details are put in the
rows by hand. The stores are those the site uses. No network, no clock but the test's: today is Thursday 17 December 2026."""
import json
import random
import re
import time as clock
from datetime import datetime, timezone

import pytest

from app import charts, db, details, pieces, services, times
from app.fitness_store import PlanRoutine
from app.services import page_reads
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, person  # noqa: F401 - fixtures
from tests.test_reads_worked import units

BENCH, SQUAT, SPLIT = "lift:bench-press", "lift:back-squat", "Bulgarian Split Squat"
LEFT, RIGHT = {"side": "left"}, {"side": "right"}
EVERY = (f"{BENCH}~inside", f"{BENCH}~left-right", f"{BENCH}~reps-left", f"{BENCH}~rest", f"{BENCH}~rest:over-120", f"{BENCH}~start",
         f"{BENCH}~start:over-18", "workouts~start", "workouts~length", "workouts~length:45", "sets~near-failure",
         "sets~near-failure:chest", f"{BENCH}~next", f"{BENCH}~next:5")


def workout(diary, day, *sets, lift="Bench Press", start=None, zone=None, sent=None, **said):
    """A workout of one lift. A set: (weight_kg, reps), and a dict of what was said of it. start: the moment, in UTC, on that day
    or whole. sent: the time as it came. said: of the workout."""
    row = diary.lift(day, *((lift, *x[:2]) for x in sets))
    for stored, x in zip(row.sets, sets):
        if len(x) > 2:
            stored.details = details.dump(x[2])
    if said:
        row.details = details.dump(said)
    if start is not None:
        row.occurred_at = start if isinstance(start, datetime) else datetime(day.year, day.month, day.day, *start, tzinfo=timezone.utc)
    row.zone, row.original_time = zone or "UTC", sent
    return row


def routine(diary, name, *reps, lift="Bench Press"):
    with db.session_scope() as s:
        s.add(PlanRoutine(user_id=diary.uid, name=name, name_key=name.casefold(), saved_on=DAY, lifts=json.dumps(
            [{"exercise": lift, "sets": 3, "reps": n, "weight_kg": None} for n in reps])))


def answer(uid, link, *, over=None, on=None) -> dict:
    ask = pieces.Ask((pieces._want(link),), (), on, over, (), False, None, False)
    out = page_reads.answer(uid, ask)
    assert out["results"][0]["show"] == link
    return out


def says(uid, link, **when) -> list[str]:
    """The sentences, without the points of a line."""
    return [x for x in answer(uid, link, **when)["results"][0]["says"] if "from the day given" not in x]


def drawn(uid, link, **when) -> pieces.Read:
    ask = pieces.Ask((pieces._want(link),), (), when.get("on"), when.get("over"), (), False, None, False)
    _, lead, drawings = page_reads.read(uid, ask, page=True)
    assert lead
    return drawings[0].data[0]


# ================================================================ how each is asked for

SAID = {
    # The questions of the contract, in its own words and those of library/questions.md.
    "How much do I lose from set to set on bench?": f"{BENCH}~inside", "Is my left weaker than my right on bench?": f"{BENCH}~left-right",
    "Am I stronger, or only trying harder on bench?": f"{BENCH}~reps-left", "bench stronger, or closer to failure?": f"{BENCH}~reps-left",
    "bench by start over 18": f"{BENCH}~start:over-18", "Do I lift better in the morning on bench?": f"{BENCH}~start:under-12",
    "At what time of day do I train?": "workouts~start", "How long does a workout take me?": "workouts~length",
    "What should I do with 35 minutes?": "workouts~length:35", "next weight for bench for 8 reps": f"{BENCH}~next:8",
    # And in others.
    "bench set by set": f"{BENCH}~inside", "bench in my last workout": f"{BENCH}~inside", "inside my last bench workout": f"{BENCH}~inside",
    "bench left against right": f"{BENCH}~left-right", "bench right vs left": f"{BENCH}~left-right", "bench by side": f"{BENCH}~left-right",
    "is my weaker side catching up on bench": f"{BENCH}~left-right", "bench by reps left": f"{BENCH}~reps-left",
    "is my bench going up, or am I closer to failure": f"{BENCH}~reps-left",
    "bench by rest": f"{BENCH}~rest", "bench reps by rest under 90 seconds": f"{BENCH}~rest:under-90",
    "bench after 2 minutes or more of rest": f"{BENCH}~rest:from-120", "bench by rest over 2.5 min": f"{BENCH}~rest:over-150",
    "bench when I start before 7 am": f"{BENCH}~start:under-7", "bench by start time after 6:30 pm": f"{BENCH}~start:over-18:30",
    "bench started before 12 am": f"{BENCH}~start:under-0", "bench in the mornings": f"{BENCH}~start:under-12",
    "is my bench better in the morning": f"{BENCH}~start:under-12",
    "workouts by hour": "workouts~start", "when do I usually train": "workouts~start", "workout length": "workouts~length",
    "how long do my workouts take": "workouts~length", "how many sets fit in 45 minutes": "workouts~length:45",
    "what can I do in half an hour": "workouts~length:30", "what fits in 1.5 hours": "workouts~length:90",
    "hard sets": "sets~near-failure", "hard sets by muscle": "sets~near-failure",
    "how many hard sets do I do a week": "sets~near-failure", "sets by reps left": "sets~near-failure",
    "hard sets for chest": "sets~near-failure:chest", "quads hard sets a week": "sets~near-failure:thighs",
    "sets close to failure for legs": "sets~near-failure:legs",
    "bench next weight": f"{BENCH}~next", "what should I lift next on bench": f"{BENCH}~next", "next bench weight for 3x8": f"{BENCH}~next:8",
    "should I add weight on bench": f"{BENCH}~next"}


def asked(text):
    ask, missed = times.asked([text], None, None, lambda on: lambda word: {"bench": [BENCH]}.get(word, []), today=DAY)
    return [pieces.link_name(w) for w in ask.wants], list(ask.less), missed


@pytest.mark.parametrize("text, link", [(text, link) for text, link in SAID.items()])
def test_a_question_in_plain_words_is_its_answer_and_the_link_opens_it(text, link):
    assert asked(text) == ([link], [], [])
    ask = pieces.read_link(f"show={link}", DAY)
    assert [pieces.link_name(w) for w in ask.wants] == [link] and pieces.query(ask) == f"show={link}"


@pytest.mark.parametrize("text, near", [
    ("bench after a rest day", "bench by rest"), ("bench by rest over 90", "bench by rest over 90 seconds"),
    ("bench by start over 25", "bench by start over 23"), ("bench by start before 13 pm", "bench by start before 1 pm"),
    ("hard sets for sleep", "hard sets for back"), ("next weight for bench for 200 reps", "next weight for bench for 100 reps"),
    ("next weight", "bench next weight"), ("my weaker side", "is my weaker side catching up on bench")])
def test_what_is_none_of_these_is_not_read_as_the_one_it_is_near(text, near):
    names, _, [miss] = asked(text)
    assert names == [] and (miss.get("why") or miss["nearest"])
    assert len(asked(near)[0]) == 1 and asked(near)[2] == []


@pytest.mark.parametrize("link, right", [
    ("sets~inside", f"{BENCH}~inside"), (f"{BENCH}~rest:over-3m", f"{BENCH}~rest:over-180"), (f"{BENCH}~rest:90", f"{BENCH}~rest:from-90"),
    (f"{BENCH}~start:over-24", f"{BENCH}~start:over-23"), (f"{BENCH}~start:over-18:00", f"{BENCH}~start:over-18"),
    (f"{BENCH}~start:over-07", f"{BENCH}~start:over-7"), ("workouts~length:0", "workouts~length:1"), ("workouts~rest", f"{BENCH}~rest"),
    ("sets~near-failure:knee", "sets~near-failure:legs"), (f"{BENCH}~next:0", f"{BENCH}~next:1"), (f"{BENCH}~next:101", f"{BENCH}~next:100"),
    (f"{BENCH}~length", "workouts~length")])
def test_a_link_has_one_way_to_say_each(link, right):
    assert pieces._want(link) is None and pieces.link_name(pieces._want(right)) == right


def test_the_words_that_were_not_kept_are_asked_for_once_that_list_has_lost_them(monkeypatch):
    """The other builder takes the rest between sets and the time of day out of what Spotter does not keep."""
    assert asked("bench by rest between sets")[1] == ["rest-between-sets"]
    monkeypatch.setattr(pieces, "NOT_KEPT", {k: v for k, v in pieces.NOT_KEPT.items() if k not in ("rest-between-sets", "time-of-day")})
    monkeypatch.setattr(pieces, "NOT_KEPT_ALSO", {k: v for k, v in pieces.NOT_KEPT_ALSO.items() if v in pieces.NOT_KEPT})
    pieces._not_kept.cache_clear()
    try:
        for text, link in {"bench by rest between sets": f"{BENCH}~rest", "bench by time of day": f"{BENCH}~start",
                           "workouts by time of day": "workouts~start"}.items():
            assert asked(text) == ([link], [], [])
    finally:
        pieces._not_kept.cache_clear()


# ================================================================ one workout, set by set

def test_a_workout_is_said_set_by_set_with_what_was_said_of_each(diary):
    workout(diary, ago(9), (90, 5), (90, 5), (90, 5))
    workout(diary, ago(2), (60, 5, {"warm_up": True}), (100, 5, {"reps_left": 2}), (100, 5, {"rest_s": 180}),
            (95, 4, {"reps_left": 0, "rest_s": 100}), (95, 3))
    uid = diary.save().uid
    assert says(uid, f"{BENCH}~inside") == [
        "Bench Press, set by set, 15 Dec: 5 sets.", "Warm-up: set 1.",
        "100 kg in the first set that is no warm-up, 95 kg in the last.", "5 reps in the first set that is no warm-up, 3 reps in the last.",
        "Reps left said for 2 of 5 sets.", "Rest said for 2 of 5 sets.",
        "set 1: 5 reps at 60 kg, warm-up; set 2: 5 reps at 100 kg, 2 reps left; set 3: 5 reps at 100 kg, 3 min rest; set 4: 4 reps at "
        "95 kg, 0 reps left, 100 s rest; set 5: 3 reps at 95 kg."]
    read = drawn(uid, f"{BENCH}~inside")
    assert [g["value"] for g in read.groups] == [60, 100, 100, 95, 95] and read.small == 2.5
    assert [g["under"] for g in read.groups] == [
        ("5 reps", "", ""), ("5 reps", "2 left", ""), ("5 reps", "", "3 min rest"), ("4 reps", "0 left", "100 s rest"), ("3 reps", "", "")]
    assert says(uid, f"{BENCH}~inside", on=(ago(10), ago(8)))[0] == "Bench Press, set by set, 8 Dec: 3 sets."
    assert says(uid, f"{BENCH}~inside", on=(ago(7), ago(5))) == [
        "Bench Press, set by set: none from 10 to 12 Dec. The last was on 8 Dec."]


def test_2_sets_are_a_list_and_a_drawing_takes_3(diary):
    workout(diary, ago(2), (100, 5, {"reps_left": 1}), (100, 4))
    uid = diary.save().uid
    assert says(uid, f"{BENCH}~inside") == ["Bench Press, set by set, 15 Dec: 2 sets, 5 reps at 100 kg, 1 rep left; 4 reps at 100 kg.",
                                            "It takes 3 sets to show how a workout went."]
    assert drawn_groups(uid, f"{BENCH}~inside") is None


def drawn_groups(uid, link):
    _, _, drawings = page_reads.read(uid, pieces.read_link(f"show={link}", DAY), page=True)
    return next((r.groups for d in drawings for r in d.data if r.groups), None)


def test_with_nothing_said_each_count_says_so_and_what_is_the_same_is_said_once(diary):
    workout(diary, ago(2), (100, 8), (100, 7), (100, 5))
    assert says(diary.save().uid, f"{BENCH}~inside")[1:-1] == [
        "8 reps in the first set, 5 reps in the last.", "Every set had 100 kg.", "Reps left said for none of 3 sets.",
        "Rest said for none of 3 sets."]


def test_the_later_of_two_workouts_of_a_day_is_the_one_and_that_is_said(diary):
    for reps in (5, 8):
        workout(diary, DAY, (100, reps), (100, reps), (100, reps))
    found = says(diary.save().uid, f"{BENCH}~inside")
    assert found[1] == "That day has 2 workouts with it, and this is the last." and "set 1: 8 reps" in found[-1]


# ================================================================ left against right

def sides(diary, left, right, days=(8, 5, 2)):
    for n, a, b in zip(days, left, right):
        workout(diary, ago(n), (a, 1, LEFT), (b, 1, RIGHT))


def test_left_against_right_is_the_middle_of_the_last_3_of_each(diary):
    sides(diary, [30, 32, 31], [28, 27, 29])
    assert says(diary.save().uid, f"{BENCH}~left-right") == [
        "Bench Press, estimated max: left 31 kg, right 28 kg, each the middle of its last 3 workouts, in the 12 weeks up to 17 Dec.",
        "The right is 3 kg under the left: about the same.",
        "Too few workouts to tell. That takes 10 on each side, in 4 separate spells.", "A side said for 3 of 3 sets."]


def test_a_side_far_under_is_said_by_how_much_and_each_against_its_own_start(diary):
    sides(diary, [30] * 12, [20] * 6 + [24] * 6, days=range(36, 0, -3))
    assert says(diary.save().uid, f"{BENCH}~left-right")[1:5] == [
        "The right is 6 kg under the left, 20% less.", "The left tends to be stronger. The record does not say why.",
        "Left was 30 kg in its first 3 workouts, and is about the same now.",
        "Right was 20 kg in its first 3 workouts, and is up 4 kg."]


def test_2_workouts_of_a_side_are_counted_and_give_no_figure(diary):
    sides(diary, [30, 32], [28, 27])
    workout(diary, ago(1), (30, 1, LEFT), (60, 5))
    assert says(diary.save().uid, f"{BENCH}~left-right") == [
        "Bench Press, left against right: 3 workouts with the left said and 2 with the right, in the 12 weeks up to 17 Dec. It takes 3 "
        "of each.", "A side said for 2.5 of 3.5 sets."]


# ================================================================ stronger, or closer to failure

def test_the_two_figures_tell_stronger_from_closer_to_failure(diary):
    """100 kg x 5 with 3 left is 116.7, and 126.7 as if 8 were done. 105 x 5 with none left is 122.5 both ways. 4% matters."""
    for n in (24, 21, 18):
        workout(diary, ago(n), (100, 5, {"reps_left": 3}))
    for n in (9, 6, 3):
        workout(diary, ago(n), (105, 5, {"reps_left": 0}))
    workout(diary, ago(13), (102, 5))
    uid = diary.save().uid
    assert says(uid, f"{BENCH}~reps-left") == [
        "Bench Press, stronger or closer to failure: the estimated max was 116.7 kg, then 122.5 kg, up 5.8 kg. With the reps left counted in it "
        "was 126.7 kg, then 122.5 kg, about the same.",
        "Each is the middle of 3 workouts: 23 to 29 Nov, and 8 to 14 Dec.", "3 reps left or fewer said for 6 of 7 workouts.",
        "Reps left count as reps done, by the one rule of an estimated max, in sets with 3 left or fewer and 10 reps or fewer in all."]
    assert [label for label, _ in drawn(uid, f"{BENCH}~reps-left").series] == ["", "with the reps left counted in"]


@pytest.mark.parametrize("said, count", [(5, "5 of 6"), (0, "none of 6")])
def test_5_workouts_with_it_said_are_one_short_of_two_ends(diary, said, count):
    for n in range(6):
        workout(diary, ago(3 * n + 1), (100, 5, {"reps_left": 1} if n < said else {}))
    found = says(diary.save().uid, f"{BENCH}~reps-left")
    assert "too few workouts to tell" in found[0] and found[1] == f"3 reps left or fewer said for {count} workouts."


# ================================================================ reps by rest

def rested(diary, long, short, days=(9, 6)):
    """In each workout so many sets of 8 after 3 minutes, then so many of 6 after 1."""
    for n in days:
        workout(diary, ago(n), *[(100, 8, {"rest_s": 180})] * long, *[(100, 6, {"rest_s": 60})] * short, (100, 7))


def test_reps_by_rest_are_two_averages_and_a_claim_from_10_a_side_in_4_spells(diary):
    rested(diary, 3, 3)
    uid = diary.save().uid
    assert says(uid, f"{BENCH}~rest:over-120") == [
        "Bench Press at 100 kg, reps by the rest before a set: 8 reps on 6 sets after over 2 min rest, and 6 reps on 6 sets after 2 min "
        "rest or less, 25 Sep to 17 Dec.", "Too few sets to tell. That takes 10 on each side, in 4 separate spells.",
        "Rest said for 12 of 14 sets at 100 kg."]
    rested(diary, 3, 3, days=(30, 27, 24, 21))
    diary.save()
    assert says(uid, f"{BENCH}~rest")[1:3] == [
        "Reps tend to be higher after 3 min rest or more. The record does not say why.", "The two sides are cut at your middle rest."]


def test_4_sets_on_a_side_are_counted_with_no_average(diary):
    rested(diary, 3, 2)
    assert says(diary.save().uid, f"{BENCH}~rest:over-120")[0].endswith(
        "6 sets after over 2 min rest, and 4 sets after 2 min rest or less: too few sets to average, which takes 5 a side, 25 Sep to 17 Dec.")


def test_no_rest_said_is_said_and_one_rest_has_no_two_sides(diary):
    workout(diary, ago(9), (100, 5), (100, 5), (60, 5, {"warm_up": True}))
    uid = diary.save().uid
    assert says(uid, f"{BENCH}~rest") == ["Bench Press, reps by rest: rest said for none of 2 sets, 25 Sep to 17 Dec."]
    workout(diary, ago(6), *[(100, 5, {"rest_s": 120})] * 6)
    diary.save()
    assert "every set had 2 min rest, so there are no two sides" in says(uid, f"{BENCH}~rest")[0]


# ================================================================ the time of day

def test_a_lift_by_the_time_the_workout_began(diary):
    for n in range(5):
        workout(diary, ago(4 * n + 1), (100, 1), start=(18, 30))
        workout(diary, ago(4 * n + 3), (95, 1), start=(7, 0))
    workout(diary, ago(30), (90, 1))
    uid = diary.save().uid
    assert says(uid, f"{BENCH}~start:over-18") == [
        "Bench Press, estimated max: 100 kg on 5 workouts begun after 18:00, and 95 kg on 5 workouts begun at 18:00 or earlier, 25 Sep to "
        "17 Dec.", "Too few workouts to tell. That takes 10 on each side, in 4 separate spells.", "A start said for 10 of 11 workouts."]
    assert "begun after 18:30: too few" not in " ".join(says(uid, f"{BENCH}~start:over-18:30"))
    assert says(uid, f"{BENCH}~start:over-18:30")[0].startswith(
        "Bench Press, estimated max: 0 workouts begun after 18:30, and 10 workouts begun at 18:30 or earlier: too few workouts to average")
    assert "begun at 18:30 or later" in says(uid, f"{BENCH}~start")[0]
    assert says(uid, "workouts~start") == [
        "Workouts, by the hour they began, 25 Sep to 17 Dec: 7:00 to 7:59, 5 workouts; 18:00 to 18:59, 5 workouts.",
        "A start said for 10 of 11 workouts."]


def test_from_10_a_side_the_time_of_day_is_claimed(diary):
    r = random.Random(1)
    for n in range(24):
        workout(diary, ago(3 * n + 1), (105 + r.random() if n % 2 else 90 + r.random(), 1), start=(19, 0) if n % 2 else (7, 0))
    assert says(diary.save().uid, f"{BENCH}~start:over-12")[1] == (
        "Bench Press, estimated max tends to be higher in workouts begun after 12:00. The record does not say why.")


def test_the_hours_take_5_workouts_and_no_start_is_said(diary):
    for n in range(4):
        workout(diary, ago(n + 1), (100, 1), start=(18, 0))
    uid = diary.save().uid
    assert says(uid, "workouts~start") == ["Workouts, by the hour they began: a start said for 4 of 4 workouts, 25 Sep to 17 Dec.",
                                           "It takes 5 to say anything of the hours."]
    assert says(uid, f"{BENCH}~start") == [
        "Bench Press by when the workout began: every one began at 18:00, so there are no two sides, 25 Sep to 17 Dec.",
        "A start said for 4 of 4 workouts."]
    workout(diary, ago(200), (100, 1))
    diary.save()
    assert says(uid, f"{BENCH}~start", on=(ago(210), ago(190))) == [
        "Bench Press by when the workout began: a start said for none of 1 workout, 21 May to 10 Jun."]


NEW_YORK = {"start": datetime(2026, 12, 11, 23, 30, tzinfo=timezone.utc), "zone": "America/New_York"}


@pytest.mark.parametrize("how, hour", [
    (NEW_YORK, 18), ({**NEW_YORK, "zone": "Asia/Tokyo", "sent": "2026-12-11T18:30:00-05:00"}, 18),
    ({**NEW_YORK, "zone": "Asia/Tokyo", "sent": "2026-12-11T23:30:00+00:00"}, 8)], ids=["zone", "as sent", "a moment with no place"])
def test_the_clock_is_the_one_where_they_trained(diary, how, hour):
    for n in range(5):
        workout(diary, ago(6), (100, 1), **how)
    assert f"{hour}:00 to {hour}:59, 5 workouts" in says(diary.save().uid, "workouts~start")[0]


# ================================================================ how long, and what fits

def test_the_length_of_workouts_and_what_fits_at_that_pace(diary):
    for n, minutes in enumerate((30, 30, 30, 40, 20)):
        workout(diary, ago(9 - n), *[(100, 5)] * 9, (100, 5, LEFT), (100, 5, RIGHT), (60, 5, {"warm_up": True}), minutes=minutes)
    workout(diary, ago(1), (100, 5))
    uid = diary.save().uid
    first = "Workouts, how long they take: 30 min in the middle of 5 workouts, from 20 min to 40 min, 25 Sep to 17 Dec. The latest was 20 min on 12 Dec."
    assert says(uid, "workouts~length") == [first, "Your pace is about 3 min a set, the middle of the last 5 workouts.",
                                            "A length said for 5 of 6 workouts."]
    assert says(uid, "workouts~length:45") == [
        "45 min is about 15 sets at your pace: about 3 min a set, the middle of the last 5 workouts.", first,
        "A length said for 5 of 6 workouts."]
    assert [mark[1] for mark in drawn(uid, "workouts~length").series[0][1]] == [30, 30, 30, 40, 20]


def test_4_lengths_give_no_pace_1_is_said_and_none_is_none(diary):
    workout(diary, ago(20), (100, 5))
    uid = diary.save().uid
    assert says(uid, "workouts~length:45") == ["Workouts, how long they take: a length said for none of 1 workout, 25 Sep to 17 Dec."]
    workout(diary, ago(9), (100, 5), minutes=30)
    diary.save()
    assert says(uid, "workouts~length")[0] == "Workouts, how long they take: 30 min on 8 Dec, the one with a length said, 25 Sep to 17 Dec."
    for n in (6, 5, 4):
        workout(diary, ago(n), (100, 5), minutes=30)
    diary.save()
    assert says(uid, "workouts~length:45")[0] == (
        "There is no pace for a set yet: 4 workouts with a length and sets that count, and it takes 5.")


# ================================================================ sets by reps left

def test_sets_near_failure_a_week_by_muscle_beside_the_others(diary):
    """2 weeks: 4 sets with 3 or fewer left, 2 with more, 2 of which nobody spoke. A muscle at half counts half."""
    workout(diary, ago(9), (100, 5, {"reps_left": 3}), (100, 5, {"reps_left": 0}), (100, 5, {"reps_left": 3.5}), (100, 5))
    workout(diary, ago(2), (100, 5, {"reps_left": 1}), (100, 5, {"reps_left": 2}), (100, 5, {"reps_left": 5}), (100, 5),
            (40, 5, {"warm_up": True, "reps_left": 1}))
    workout(diary, ago(1), (100, 5), lift="Back Squat")
    uid, fortnight = diary.save().uid, (ago(13), DAY)
    found = says(uid, "sets~near-failure", on=fortnight)
    assert found[0] == "Sets by reps left, a week, 4 to 17 Dec."
    assert found[1].startswith("With 3 or fewer: chest 2, 1 with more left, 1 with nothing said; ")
    assert "triceps 1, 0.5 with more left, 0.5 with nothing said" in found[1] and "quadriceps 0.5 with nothing said" in found[1]
    assert found[3:] == ["Reps left said for 6 of 9 sets.", "1 warm-up left out."]
    bars = {g["key"]: (g["value"], g["words"]) for g in drawn(uid, "sets~near-failure", on=fortnight).groups}
    assert bars["chest"] == (2, "2 a week") and bars["quadriceps"] == (None, "nobody said")  # never 0
    assert says(uid, "sets~near-failure:chest", on=fortnight)[1] == "With 3 or fewer: chest 2, 1 with more left, 1 with nothing said."
    assert says(uid, "sets~near-failure:neck", on=fortnight) == ["Sets by reps left, neck: no sets for it from 4 to 17 Dec."]


def test_with_no_reps_left_said_there_are_counts_and_one_set_is_enough(diary):
    diary.mine("My Odd Lift")
    workout(diary, ago(2), (100, 5), (100, 5))
    uid = diary.save().uid
    assert says(uid, "sets~near-failure") == ["Sets by reps left: reps left said for none of 2 sets, 25 Sep to 17 Dec."]
    workout(diary, ago(1), (100, 5, {"reps_left": 1}), lift="My Odd Lift")
    diary.save()
    found = says(uid, "sets~near-failure", on=(ago(6), DAY))
    assert "chest 2 with nothing said" in found[1] and found[2] == "In none of these: 1 set of lifts with no muscle listed."


def test_a_week_nobody_spoke_for_is_in_no_figure_a_week(diary):
    workout(diary, ago(20), *[(100, 5, {"reps_left": 1})] * 3)
    workout(diary, ago(2), *[(100, 5, {"reps_left": 1})] * 3)
    found = says(diary.save().uid, "sets~near-failure:chest", on=(ago(20), DAY))
    assert found[:2] == ["Sets by reps left, chest, a week, 27 Nov to 17 Dec, over the 2 of 3 weeks that somebody spoke for.",
                         "With 3 or fewer: chest 3."]


# ================================================================ the next weight

def twice(diary, *sets, days=(5, 2), lift="Bench Press"):
    for n in days:
        workout(diary, ago(n), *sets, lift=lift)


def test_the_next_weight_by_the_rule_of_2009(diary):
    twice(diary, (60, 10), (60, 10), (60, 10, {"reps_left": 1}))
    uid = diary.save().uid
    assert says(uid, f"{BENCH}~next:10") == [
        "Bench Press, next weight: the usual rule, of 2009, says 62.5 kg next: you did 3 \u00d7 10 at 60 kg twice, on 12 Dec and 15 Dec, and each "
        "last set had 1 rep more than 10, or 1 or more left.", "The 10 reps aimed for are what you said."]
    assert says(uid, f"{BENCH}~next:12")[0].startswith(
        "Bench Press, next weight: the usual rule, of 2009, says 60 kg again: set 1 was 10 of 12 on 12 Dec; ")


def test_the_reps_aimed_for_are_a_routines_and_two_that_differ_are_asked_about(diary):
    twice(diary, (10, 8), (10, 9), lift="Dumbbell Bench Press")
    uid, link = diary.save().uid, "lift:dumbbell-bench-press~next"
    out = answer(uid, link)
    assert out["results"][0]["says"] == ["Dumbbell Bench Press, next weight: none is given. How many reps are you aiming for?"]
    assert out["note"] == "On their answer, send next weight for Dumbbell Bench Press for 8 reps, with their number."
    assert asked_of(uid, "next weight for Dumbbell Bench Press for 8 reps") == [f"{link}:8"]
    routine(diary, "Push", 8, lift="Dumbbell Bench Press")
    routine(diary, "Legs", 5, lift="Back Squat")
    assert says(uid, link) == [
        "Dumbbell Bench Press, next weight: the usual rule, of 2009, says 12.5 kg in each hand next: you did 10 kg each \u00d7 8, 10 kg each \u00d7 9 "
        "twice, on 12 Dec and 15 Dec, and each last set had 1 rep more than 8, or 1 or more left.",
        "The step of 2.5 kg is a large one, over 10%.", "The 8 reps aimed for are from your routine Push."]
    routine(diary, "Upper", 12, lift="Dumbbell Bench Press")
    assert says(uid, link)[0].endswith("How many reps are you aiming for? Your routines have 8 reps in Push and 12 reps in Upper.")


def asked_of(uid, text):
    ask, missed = page_reads.asked(uid, [text])
    assert not missed
    return [pieces.link_name(w) for w in ask.wants]


def test_the_same_again_says_what_was_missing(diary):
    workout(diary, ago(5), (60, 10), (60, 10), (60, 10))
    workout(diary, ago(2), (60, 10), (60, 10), (60, 8))
    uid = diary.save().uid
    assert says(uid, f"{BENCH}~next:10")[0] == (
        "Bench Press, next weight: the usual rule, of 2009, says 60 kg again: set 3 was 10 of 10 on 12 Dec, with nothing said of the reps left; "
        "set 3 was 8 of 10 on 15 Dec.")
    workout(diary, ago(1), (62.5, 10, {"reps_left": 0}))
    diary.save()
    assert says(uid, f"{BENCH}~next:10")[0].endswith(
        "says 62.5 kg again: the workout on 15 Dec was at another weight; set 1 was 10 of 10 on 16 Dec, with 0 reps left.")


@pytest.mark.parametrize("days, sets, why", [
    ((2,), (60, 11), "It takes 2 workouts of it, warm-ups left out."),
    ((166, 163, 160, 157, 2), (60, 11), "The last workout of it was on 15 Dec, and the record of it broke off. It takes 2 workouts since the break."),
    ((40, 37), (60, 11), "The last workout of it was on 10 Nov, and the record of it broke off."),
    ((5, 2), (0, 11), "The last workout of it was on 15 Dec, with no weight lifted for reps.")])
def test_what_stops_a_next_weight_is_said(diary, days, sets, why):
    twice(diary, sets, days=days)
    [found] = says(diary.save().uid, f"{BENCH}~next:10")
    assert found.startswith("Bench Press, next weight: none is given. ") and why in found


def test_a_set_that_waits_for_a_yes_stops_it_for_its_own_lift_alone(diary):
    twice(diary, (60, 10), (60, 11))
    twice(diary, (100, 10), (100, 11), lift="Back Squat")
    uid = diary.save().uid
    out = services.log_lifts(uid, {"sets": [{"exercise": "Bench Press", "weight_kg": 160, "reps": 10}]}, "claude")
    assert out["error"] == "ask_first", out
    assert says(uid, f"{BENCH}~next:10") == ["Bench Press, next weight: none is given. A set of this lift waits for your yes or no."]
    assert "says 102.5 kg next" in says(uid, f"{SQUAT}~next:10")[0]


def test_a_period_that_ended_is_read_as_it_stood_then(diary):
    twice(diary, (60, 10), (60, 11), days=(45, 42))
    twice(diary, (62.5, 10), (62.5, 11), days=(5, 2))
    uid = diary.save().uid
    assert says(uid, f"{BENCH}~next:10", on=(ago(50), ago(40)))[0].startswith(
        "Bench Press, next weight, as it stood on 7 Nov: the usual rule, of 2009, says 62.5 kg next")
    assert says(uid, f"{BENCH}~next:10", on=(ago(90), ago(60))) == ["Bench Press, next weight: none by 18 Oct."]


# ================================================================ in every answer

def test_in_lb_every_weight_and_step_is(diary):
    units(diary)
    lb = 0.45359237
    twice(diary, (round(225 * lb, 2), 5), (round(225 * lb, 2), 5), (round(225 * lb, 2), 6))
    uid = diary.save().uid
    assert "says 230 lb next: you did 225 lb \u00d7 5, 225 lb \u00d7 5, 225 lb \u00d7 6 twice" in says(uid, f"{BENCH}~next:5")[0]
    read = drawn(uid, f"{BENCH}~inside")
    assert read.small == pytest.approx(1) and says(uid, f"{BENCH}~inside")[2] == "Every set had 225 lb."
    for link in EVERY:
        assert " kg" not in " ".join(says(uid, link)), link


KINDS = {  # a lift of each kind, two of its sets, and what the answers go by
    "Plank": ((0, None, 60, None), (0, None, 45, None), "longest hold", "60 s in the first set, 45 s in the last."),
    "Farmer's Carry": ((32, None, 40, 40), (32, None, 45, 40), "heaviest load", "40 s in the first set, 45 s in the last."),
    "Band Pull-Apart": ((0, 15, None, None), (0, 12, None, None), "most reps", "15 reps in the first set, 12 reps in the last."),
    "Pull-Up": ((0, 9, None, None), (0, 7, None, None), "most reps", "9 reps in the first set, 7 reps in the last."),
    "Assisted Pull-Up": ((-20, 8, None, None), (-25, 8, None, None), "least help", "20 kg help in the first set, 25 kg help in the last.")}


@pytest.mark.parametrize("lift", KINDS)
def test_a_lift_of_any_kind_is_answered_by_what_it_goes_by(diary, lift):
    one_, other, measure, course = KINDS[lift]
    for n in range(12):
        row = diary.lift(ago(2 * n + 1), *((lift, *one_), (lift, *other)) * 2)
        for x, said in zip(row.sets, (LEFT, RIGHT, {"rest_s": 60}, {"rest_s": 180, "reps_left": 1})):
            x.details = details.dump(said)
        row.zone, row.occurred_at = "UTC", datetime(2026, 12, 1, 18 if n % 2 else 7, tzinfo=timezone.utc)
    uid, key = diary.save().uid, pieces.exercise(lift)
    found = {side: " ".join(says(uid, f"{key}~{side}")) for side in ("inside", "left-right", "reps-left", "rest", "start", "next:8")}
    assert pieces.FAILED not in " ".join(found.values()) and course in found["inside"]
    assert f"{lift}, {measure}" in found["start"] and "on 6 workouts begun" in found["start"]
    assert "goes by its help" in found["left-right"] if measure == "least help" else "each the middle of its last 3" in found["left-right"]
    assert "no estimated max" in found["reps-left"] and "with no weight lifted for reps" in found["next:8"]


def test_another_persons_sets_and_a_deleted_workout_are_in_none(diary, make_user):
    workout(diary, ago(3), *[(100, 5)] * 3)
    workout(diary, ago(1), *[(200, 5)] * 3).deleted_at = datetime(2026, 12, 16, tzinfo=timezone.utc)
    uid, other = diary.save().uid, make_user(time_zone="UTC").id
    assert says(uid, f"{BENCH}~inside")[0].endswith("14 Dec: 3 sets.")
    for link in EVERY:
        assert says(other, link)[0].endswith("logged yet."), link


BANNED = re.compile(r"\b(?:because|caused?|should|due to|thanks to|effect|helped|hurt|worked|better|worse)\b|\bNone\b|Fraction|\bnan\b")

HALF = ({"reps_left": 2, "rest_s": 180}, {"reps_left": 1, "rest_s": 60}, {"rest_s": 120}, {"warm_up": True}, LEFT, RIGHT)


def life(diary, days=84, *, skip=lambda n: False, half=True, start=0, zone="UTC", **more):
    """4 workouts in 7 days, half of them and half of each one's sets with details."""
    r = random.Random(7)
    for n in range(days - 1, start - 1, -1):
        if r.random() >= 4 / 7 or skip(n):
            continue
        told = half and r.random() < .5
        sets = [(round(80 + 10 * (days - n) / days + r.gauss(0, 2), 1), max(1, round(r.gauss(6, 1.5))),
                 r.choice(HALF) if told else {}) for _ in range(5)]
        workout(diary, ago(n), *sets, start=(r.choice((7, 18)), 15) if told else None, zone=zone, **({"minutes": r.randint(30, 70)} if told else {}))
    return diary.save().uid


PEOPLE = {
    "logs everything": lambda d: life(d), "forgets a third of workouts": lambda d: life(d, skip=lambda n: n % 3 == 0),
    "never says what kind of day it was": lambda d: life(d), "half-logs weekends": lambda d: life(d, skip=lambda n: ago(n).weekday() == 6),
    "stops for 2 weeks": lambda d: life(d, skip=lambda n: 1 < n < 16), "stops for 5 months and returns": lambda d: life(
        d, 330, skip=lambda n: 1 < n < 180), "has 1 entry": lambda d: one(d),
    "has 10 years": lambda d: life(d, 3650), "uses lb": lambda d: units(d) or life(d), "crosses time zones": lambda d: life(d, zone="Asia/Tokyo"),
    "imported everything": lambda d: life(d, 700, half=False), "logs nothing": lambda d: d.uid}


def one(diary):
    workout(diary, DAY, (60, 5))
    return diary.save().uid


SPAN = "25 Sep to 17 Dec"
NO_REST, NO_START, NO_LENGTH, NO_LEFT = (f"{what} said for none of 1 {of}, {SPAN}." for what, of in (
    ("rest", "set"), ("a start", "workout"), ("a length", "workout"), ("reps left", "set")))
ONE_ENTRY = {
    "bench~inside": "Bench Press, set by set, 17 Dec: 1 set, 5 reps at 60 kg. It takes 3 sets to show how a workout went.",
    "bench~left-right": "Bench Press, left against right: 0 workouts with the left said and 0 with the right, in the 12 weeks up to 17 Dec. "
                        "It takes 3 of each. A side said for none of 1 set.",
    "bench~reps-left": f"Bench Press, stronger or closer to failure: too few workouts to tell, {SPAN}. It takes 3 with the reps left at each "
                       "end. 3 reps left or fewer said for none of 1 workout. Reps left count as reps done, by the one rule of an estimated "
                       "max, in sets with 3 left or fewer and 10 reps or fewer in all.",
    **dict.fromkeys(("bench~rest", "bench~rest:over-120"), f"Bench Press, reps by rest: {NO_REST}"),
    **dict.fromkeys(("bench~start", "bench~start:over-18"), f"Bench Press by when the workout began: {NO_START}"),
    "workouts~start": f"Workouts, by the hour they began: {NO_START} It takes 5 to say anything of the hours.",
    **dict.fromkeys(("workouts~length", "workouts~length:45"), f"Workouts, how long they take: {NO_LENGTH}"),
    "sets~near-failure": f"Sets by reps left: {NO_LEFT}", "sets~near-failure:chest": f"Sets by reps left, chest: {NO_LEFT}",
    **dict.fromkeys(("bench~next", "bench~next:5"), "Bench Press, next weight: none is given. It takes 2 workouts of it, warm-ups left out.")}


def timed(uid, link, over):
    """An answer and the seconds it takes: the least of 3, since what else the machine does only ever adds."""
    took = []
    for _ in range(3):
        began = clock.process_time()
        out = answer(uid, link, over=over)
        took.append(clock.process_time() - began)
    return out, min(took)


@pytest.mark.parametrize("who", PEOPLE)
def test_12_people_get_every_answer_with_its_counts(diary, who):
    uid = PEOPLE[who](diary)
    found = {}
    for link in EVERY:
        out, took = timed(uid, link, "all" if who == "has 10 years" else None)
        text = found[link] = " ".join(out["results"][0]["says"])
        assert text and pieces.FAILED not in text and not BANNED.search(text), (link, text)
        assert took < 1, (link, took)
        ask = pieces.read_link(out["links"]["view"].partition("?")[2], DAY)
        for drawing in page_reads.read(uid, ask, page=True)[2]:
            for read in drawing.data:
                assert not read.groups or charts.bars_svg(read.groups, read.said, read.small)
    if who == "logs nothing":
        assert all(text.endswith("logged yet.") for text in found.values())
    elif who == "has 1 entry":
        assert {link.replace(BENCH, "bench"): text for link, text in found.items()} == ONE_ENTRY
    elif who == "imported everything":
        assert all("said for none of" in found[link] for link in EVERY if "~next" not in link), found
    else:
        for link, text in found.items():  # the latest workout can be one of which nothing was said
            counted = r"said for (?:none|\d[\d,.]*) of \d" if link.endswith("~inside") else r"said for \d[\d,.]* of \d"
            assert "~next" in link or re.search(counted, text), (link, text)
    if who == "stops for 5 months and returns":
        assert "broke off" in found[f"{BENCH}~next:5"]
    elif who == "stops for 2 weeks":
        assert "of 2009" in found[f"{BENCH}~next:5"]
    elif who == "crosses time zones":
        assert "16:00 to 16:59" in found["workouts~start"]  # 7:15 in UTC


def test_the_reads_of_10_years_are_as_many_as_those_of_a_month(diary):
    from sqlalchemy import event
    counts = []
    life(diary, 30)
    for more in (None, 3650):
        if more:
            life(diary, more, start=30)
        for link in EVERY:
            seen = []
            with db.new_session() as s:
                engine = s.get_bind()
            listen = lambda *a: seen.append(a[2])  # noqa: E731
            event.listen(engine, "before_cursor_execute", listen)
            try:
                answer(diary.uid, link)
            finally:
                event.remove(engine, "before_cursor_execute", listen)
            counts.append(len(seen))
    assert counts[:len(EVERY)] == counts[len(EVERY):]


