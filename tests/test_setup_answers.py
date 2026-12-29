"""Clearer answers (contract first-time-set-up, piece 9): the likely day of a day ahead, a difference that is there and small, what
a number of workouts counts, what is logged said in full, and a day of food only part logged marked where its total stands.
Each rule on records of more than one shape, all made up, in the switched stores. No network, no clock but the test's."""
import random
from datetime import datetime, timedelta, timezone
from fractions import Fraction

import pytest

from app import chance, db, finish, formatting, mcp_schemas, pieces, shape_store, shapes
from app.services import data, fields, goals
from tests.test_chance import KINDS, record
from tests.test_figures_compared import says
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_reads_around import quiet_record
from tests.test_reads_around import says as told_around
from tests.test_reads_details import LEFT, RIGHT, workout
from tests.test_reads_details import says as detail
from tests.test_rebirth_memory import DAY, NOW, ok, person  # noqa: F401 - fixtures
from tests.test_spells import happened

NOT_WHY = "The record does not say why."


def mark(uid, about, state, *back):
    """What the person said of some days."""
    with db.session_scope() as s:
        s.add_all(shape_store.MODELS[shapes.DAY](
            user_id=uid, name=about, word=state, on_date=ago(n), notes="", logged_by="claude", dedupe_key="made up", revision=1,
            created_at=NOW, updated_at=NOW) for n in back)


def text(uid, *show, **when) -> str:
    return " ".join(" ".join(held) for held in says(uid, *show, **when))


# ================================================================ a day ahead says the likely day

def day(n):
    return DAY + timedelta(days=n)


@pytest.mark.parametrize("why, first, middle, last, words", [
    (None, 50, 83, None, "it is reached on Fri 5 Feb 2027 at the soonest. It is as likely as not by Wed 10 Mar 2027. How late it can be "
                         "is not clear yet."),
    (None, 0, 0, None, "it may be reached any day now. It is as likely as not by Thu 17 Dec. How late it can be is not clear yet."),
    (None, 20, 30, 60, "it is most likely reached between Wed 6 Jan 2027 and Mon 15 Feb 2027."),  # with a last day, as before
    ("far", 200, None, None, "it is reached on Mon 5 Jul 2027 at the soonest. How late it can be is not clear yet."),  # none to say
    (None, 5, 90, None, "no day can be given yet: it could come soon or a long way off. A steady pace over more weeks would narrow it "
                        "down.")])
def test_a_first_day_alone_is_said_with_the_likely_one(why, first, middle, last, words):
    found = finish.Ahead(why, 1.0, 5.0, history=120, first=day(first), middle=middle if middle is None else day(middle),
                         last=last and day(last))
    assert finish.said(found, DAY) == f"{finish.going_by(120)} {words}"


@pytest.mark.parametrize("thing, seed, goal", [
    ("weight to 88 kg", 0, {"kind": "bodyweight", "target_value": 88}), ("weight to 90 kg", 1, {"kind": "bodyweight", "target_value": 90}),
    ("bench to 100 kg", 1, {"kind": "lift", "exercise": "Bench Press", "target_value": 100}),
    ("bench to 95 kg", 0, {"kind": "lift", "exercise": "Bench Press", "target_value": 95})])
def test_the_likely_day_is_the_one_the_history_gives(diary, thing, seed, goal):
    """Records that wander: a first day can be told and a last one can not."""
    r, level = random.Random(seed), 95.0
    for n in range(120, -1, -2):
        level -= .06 + r.gauss(0, .25)
        diary.weigh(ago(n), round(level + r.gauss(0, .3), 1))
        diary.lift(ago(n), ("Bench Press", round(80 + (120 - n) * .05 + r.gauss(0, 2.2), 1), 1))
    diary.save()
    measure = "weight" if goal["kind"] == "bodyweight" else "lift:bench-press"
    with db.new_session() as s:
        exercise = goal.get("exercise")
        stood = goals.standing(s, diary.uid, DAY, measure, names={exercise} if exercise else ())
        found = finish.ahead(stood.points, DAY, goal["target_value"], measure == "weight", best=stood.best,
                             since=DAY - timedelta(days=finish.MOST_DAYS))
    assert found.last is None and found.first < found.middle
    assert (f"it is reached on {formatting.day(found.first, DAY)} at the soonest. It is as likely as not by "
            f"{formatting.day(found.middle, DAY)}. How late it can be is not clear yet.") in text(diary.uid, thing)


# ================================================================ a small difference is not called none

def alternating(gap, drift=0.0, n=60):
    return [(ago(n - k), k % 2 == 0, 100 + gap * (k % 2 == 0) + k % 5 / 10 + drift * k) for k in range(n)]


@pytest.mark.parametrize("points, small, shown, want", [
    (alternating(3), 4, None, (3.0, "shown")), (alternating(-3), 4, None, (3.0, "shown")), (alternating(5), 4, None, None),
    (alternating(3), 4, 3.5, (3.5, "shown")), (alternating(3), 4, 6, (3.0, "average")), (alternating(3), 4, -1, None),
    (alternating(3), None, None, None), (alternating(3, n=18), 4, None, None),
    ([(d, on, 100 + k % 7) for k, (d, on, _) in enumerate(alternating(0))], 4, None, None)])  # nothing in it but the wobble
def test_a_small_difference_has_its_size(points, small, shown, want):
    found = chance.slight(points, small, shown)
    assert (found and (round(float(found.size), 1), found.of)) == want
    if found:
        assert chance.claim(points, small) == 0


def test_with_the_averages_apart_by_a_drift_the_size_is_what_is_left_without_it():
    """The first side came more often late in a climb: the averages are far apart, and the days next to each other are not."""
    points = [(ago(120 - k), k % 4 == 0 if k < 60 else k % 4 != 0, 100 + .2 * k + (k % 4 == 0 if k < 60 else k % 4 != 0) + k % 3 / 10)
              for k in range(120)]
    found = chance.slight(points, 2)
    assert found.of == "step" and .8 < found.size < 1.2 and chance.claim(points, 2) == 0


def test_where_nothing_differs_a_small_difference_is_no_oftener_said_than_a_claim_may_be():
    """Every kind of made-up record with no gap: with any least at all, at most 8 of 100 are called a difference."""
    held = [record(seed, *kind) for kind in KINDS if kind[2] == 0 for seed in range(100)]
    for small in (50, 1000):
        judged = [(chance.claim(points, small), chance.slight(points, small)) for points in held if chance.enough(points)]
        assert len(judged) > 600 and sum(bool(claim or found) for claim, found in judged) / len(judged) <= .08
        assert not any(claim and found for claim, found in judged)


def test_a_true_small_difference_is_found():
    judged = [chance.slight(record(seed, 120, .5, 300, .3), 400) for seed in range(100)]
    assert sum(found is not None for found in judged) >= 75


def by_workouts(diary, gap):
    """More food on days with a workout, the days between said to be rest."""
    for n in range(1, 61):
        diary.lift(ago(n), ("Bench Press", 60, 5)) if n % 2 == 0 else None
        diary.eat(ago(n), 2000 + gap * (n % 2 == 0) + n % 5)
    mark(diary.save().uid, "training", "rest", *range(1, 61, 2))
    return text(diary.uid, "food by workouts")


def by_sleep(diary, gap):
    for n in range(1, 81):
        diary.measure(ago(n), "sleep_hours", 8 if n // 5 % 2 else 5)
        diary.lift(ago(n), ("Bench Press", 138 + gap * (n // 5 % 2) + n % 3 / 10, 1))
    return text(diary.save().uid, "bench by sleep")


def by_start(diary, gap):
    for n in range(24):
        workout(diary, ago(3 * n + 1), (100 + gap * (n % 2) + n % 3 / 10, 1), start=(19, 0) if n % 2 else (7, 0))
    return " ".join(detail(diary.save().uid, "lift:bench-press~start:over-12"))


def by_rest(diary, gap):
    for n in range(12):
        workout(diary, ago(3 * n + 1), *[(100, 7 + (k < gap), {"rest_s": 180}) for k in range(5)], *[(100, 7, {"rest_s": 60})] * 5)
    return " ".join(detail(diary.save().uid, "lift:bench-press~rest:over-120"))


def left_right(diary, gap):
    for n in range(12):
        workout(diary, ago(3 * n + 1), (30, 1, LEFT), (30 - gap, 1, RIGHT))
    return " ".join(detail(diary.save().uid, "lift:bench-press~left-right"))


def every_flu(diary, gap):
    starts = [50 + 60 * n for n in range(5)]
    raised = {start - 3 - k for start in starts for k in range(28)}
    for n in range(1, 360):
        diary.measure(ago(n), "resting_hr", 55 + gap * (n in raised) + n % 2)
    ids = [happened(diary.save().uid, "ill", "flu", ago(n), ago(n - 2)) for n in starts]
    return " ".join(told_around(diary.uid, "resting-heart-rate", f"each:event-{ids[0]}"))


def steps_around(diary, gap):
    """Cardio: what is done, so it is said a week."""
    starts = [50 + 60 * n for n in range(5)]
    raised = {start - 3 - k for start in starts for k in range(28)}
    for n in range(1, 360):
        diary.cardio(ago(n), "Outdoor Run", 60 + gap * (n in raised) + n % 2)
    ids = [happened(diary.save().uid, "ill", "flu", ago(n), ago(n - 2)) for n in starts]
    return " ".join(told_around(diary.uid, "cardio", f"each:event-{ids[0]}"))


def before_quiet(diary, gap):
    quiet_record(diary, 5, high=2400 + gap)
    return " ".join(told_around(diary.uid, "food", "quiet"))


SMALL = "clear difference, but a small one: "


@pytest.mark.parametrize("ask, none, little, much, words", [
    (by_workouts, 0, 90, 300, "Food by workouts, of 84 days: 30 with it, 30 known to be without, 24 nobody spoke for. A " + SMALL
     + "90 kcal, under the 100 kcal that counts. " + NOT_WHY),
    (by_sleep, 0, 4, 12, "Bench Press by sleep: a " + SMALL + "4 kg, under the 5.6 kg that counts. " + NOT_WHY),
    (by_start, 0, 3, 9, "Bench Press by when the workout began: a " + SMALL + "3 kg, under the 4.1 kg that counts. " + NOT_WHY),
    (by_rest, 0, 4, None, "Bench Press, reps by rest: a " + SMALL + "0.8 reps, under the 1 rep that counts. " + NOT_WHY),
    (left_right, 0, 2, 6, "about the same. A " + SMALL + "2 kg, under the 3 kg that counts. " + NOT_WHY),
    (every_flu, 0, 1, 10, "Over all 5 times: a " + SMALL + "1 bpm. " + NOT_WHY),
    (steps_around, 0, 3, 60, "Over all 5 times: a " + SMALL + "21 min a week. " + NOT_WHY),
    (before_quiet, 0, 60, 500, "There is a " + SMALL + "54 kcal. " + NOT_WHY)])
def test_every_comparison_tells_none_from_small_from_one_that_counts(diary, make_user, ask, none, little, much, words):
    others = [Diary(make_user(time_zone="UTC").id) for _ in range(2)]
    said = ask(diary, little)
    assert words in said and "tend" not in said, said
    said = ask(others[0], none)
    assert "clear difference." in said and "small one" not in said and "tend" not in said, said
    if much:
        said = ask(others[1], much)
        assert ("tends to be" in said or "tend to be" in said) and "clear difference" not in said, said


# ================================================================ a count says what it counts

BESIDE = {"lift": lambda d, n: d.lift(ago(n), ("Bench Press", 80, 5)), "cardio": lambda d, n: d.cardio(ago(n), "Outdoor Run", 30, 5),
          "climb": lambda d, n: d.climb(ago(n), "V4")}


@pytest.mark.parametrize("logged, marked, count, words", [
    ({"lift": (2, 5, 8, 8)}, (), 4, ""),  # lift sessions alone, two of them on one day
    ({"lift": (2, 5, 8)}, (3, 6), 5, "That is 3 lift sessions and 2 days said to be trained."),
    ({"lift": (2,), "cardio": (3, 9, 9)}, (6,), 2, "That is 1 lift session and 1 day said to be trained. Not counted: "
                                                   "3 cardio entries."),
    ({"lift": (2, 5), "cardio": (2,), "climb": (7, 7)}, (), 2, "Not counted: 1 cardio entry and 2 climbs."),
    ({"cardio": (3, 4)}, (4, 6), 1, "That is 1 day said to be trained. Not counted: 2 cardio entries."),  # 4: the run's
    ({"lift": (2, 40), "cardio": (41,)}, (39,), 1, ""),  # of the 4 weeks asked for, and no other day
])
def test_a_number_of_workouts_says_what_is_in_it_and_what_is_not(diary, logged, marked, count, words):
    for kind, back in logged.items():
        for n in back:
            BESIDE[kind](diary, n)
    mark(diary.save().uid, "training", "trained", *marked)
    [held] = says(diary.uid, "workouts", over="4w")
    if any(n >= 28 for back in (*logged.values(), marked) for n in back):  # training in the 4 weeks before too: the change goes first
        change, told = held[0].split(". ", 1)
        assert change == "Workouts: down 1 a week since the weeks of 23 Oct to 19 Nov, from 2 to 1 workout"
        held = [told, *held[1:]]
    assert held[0].startswith(f"Workouts: {count} workout")
    said = " ".join(x for x in held if x.startswith(("That is", "Not counted")))
    assert said == words


def test_a_count_of_none_names_the_other_training_and_two_stretches_have_their_own(diary):
    for n in (40, 43):
        diary.lift(ago(n), ("Bench Press", 80, 5))
    for n in (2, 5, 41):
        diary.cardio(ago(n), "Outdoor Run", 30, 5)
    mark(diary.save().uid, "training", "trained", 45)
    assert says(diary.uid, "workouts", over="4w")[0][-1] == "Not counted: 2 cardio entries."
    held = says(diary.uid, "workouts against the time before", over="4w")[0]
    assert [x for x in held if "Not counted" in x or "that is" in x] == [
        "Not counted from 20 Nov to 17 Dec: 2 cardio entries.",
        "From 23 Oct to 19 Nov that is 2 lift sessions and 1 day said to be trained.",
        "Not counted from 23 Oct to 19 Nov: 1 cardio entry."]


def test_no_other_thing_says_what_a_workout_is(diary):
    for n in (2, 5):
        diary.lift(ago(n), ("Bench Press", 80, 5)), diary.cardio(ago(n), "Outdoor Run", 30, 5)
    mark(diary.save().uid, "training", "trained", 3)
    assert "That is" not in text(diary.uid, "cardio", "sets", "volume", over="4w")


# ================================================================ what is logged, in full

def test_what_is_logged_says_how_many_entries_have_a_time_of_day(diary, make_user):
    at = datetime(2026, 12, 15, 6, 30, tzinfo=timezone.utc)
    for n in range(1, 8):
        workout(diary, ago(n), (100, 5), start=(6, 30) if n % 3 else None)
    diary.cardio(ago(2), "Outdoor Run", 30).occurred_at = at
    diary.cardio(ago(5), "Outdoor Run", 30), diary.climb(ago(4), "V4"), diary.eat(ago(1), 500)
    for n in (2, 2, 3):  # two of water on one day are one value of the area
        diary.measure(ago(n), "water_ml", 500).occurred_at = at
    diary.measure(ago(2), "waist", 80), diary.weigh(ago(1), 80)
    gone = diary.weigh(ago(3), 81)
    gone.occurred_at, gone.deleted_at = at, NOW
    diary.save()
    theirs = Diary(make_user(time_zone="UTC").id)
    theirs.weigh(ago(1), 90).occurred_at = at
    theirs.save()
    out = data.what_is_logged(diary.uid)
    mcp_schemas.WhatIsLoggedResult.model_validate(out)
    held = {a["area"]: (a["with_time_of_day"], a["entries"]) for a in out["areas"] if "with_time_of_day" in a}
    assert held == {"lift_sessions": (5, 7), "cardio": (1, 2), "climbs": (0, 1), "weigh_ins": (0, 1), "measurements": (2, 3), "food": (0, 1)}
    assert "get_figures splits workouts by it: send workouts by start." in out["how"]
    assert "A start said for 5 of 7 workouts." in text(diary.uid, "workouts by start")  # the two answers agree
    with db.new_session() as s:
        from app.models import User
        assert fields.with_times(s, s.get(User, theirs.uid), DAY)["weigh_ins"] == 1


def test_what_spotter_never_keeps_is_the_list_get_figures_refuses_by(person):
    line = data.what_is_logged(person)["never_kept"]
    assert line.startswith("Spotter keeps no pain scores, ") and line.endswith(" or vo2 max.") and line.count(".") == 1
    refused = [*pieces.NOT_KEPT.values(), *(says_ for says_ in pieces.ELSEWHERE if "keeps no" in says_)]
    assert len(refused) == len(pieces.NOT_KEPT) + 2
    for sentence in refused:
        thing = sentence.partition(".")[0].rpartition("no ")[2]
        assert thing in line, sentence


# ================================================================ a day only part logged is marked where its total stands

PART = "Food may not be whole, so its figure is only what was logged: "


@pytest.fixture
def eaten(diary):
    """30 days of 2 meals. Of 4 of them the person said something."""
    for n in range(30):
        diary.eat(ago(n), 1500, meal="lunch", protein=60), diary.eat(ago(n), 600, meal="dinner", protein=40)
    mark(diary.save().uid, "food", "part", 3, 4, 9)
    mark(diary.uid, "food", "nothing", 12)
    return diary.uid


SOME = "13 Dec, 14 Dec (only part logged)"


@pytest.mark.parametrize("asked, words", [
    ({"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum"]}},
     "8 Dec, 13 Dec, 14 Dec (only part logged), 5 Dec (food logged on a day said to be of nothing eaten)."),
    ({"area": "food", "group_by": ["day", "meal"], "totals": {"protein_g": ["sum"]}, "from_date": 5}, f"{SOME}."),
    ({"area": "days", "fields": ["date", "kcal"], "from_date": 5}, f"{SOME}."),
    ({"area": "food", "totals": {"kcal": ["sum"]}, "from_date": 3, "to_date": 3}, "14 Dec (only part logged)."),
    ({"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum"]}, "limit": 5},
     "8 Dec, 13 Dec, 14 Dec (only part logged), 5 Dec (food logged on a day said to be of nothing eaten)."),  # its total has all days
    ({"area": "food", "totals": {"kcal": ["per_day"]}, "from_date": 3, "to_date": 3}, None),   # it is left out, and that is said
    ({"area": "days", "fields": ["date", "cardio_minutes"], "from_date": 5}, None),            # no figure of food
    ({"area": "food", "group_by": ["week"], "totals": {"kcal": ["per_day"]}}, None),           # no day's own total
    ({"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum"]}, "from_date": 2}, None)])
def test_a_day_only_part_logged_is_marked_where_its_total_stands(eaten, asked, words):
    asked = {**asked, **{k: ago(asked[k]).isoformat() for k in ("from_date", "to_date") if k in asked}}
    note = ok(data.get_data(eaten, asked)).get("note", "")
    assert (PART + words in note) if words else PART not in note, note


def test_a_week_said_to_be_whole_marks_its_other_days_and_a_page_says_so_too(diary):
    """4 days of a week said to be all: the other 3 are not said to be whole, as get_figures has it."""
    for n in range(4, 11):  # Monday 7 to Sunday 13 December
        diary.eat(ago(n), 2000)
    mark(diary.save().uid, "food", "all", 4, 5, 6, 7)
    out = ok(data.get_data(diary.uid, {"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum"]}}))
    assert out["note"].endswith(PART + "7 Dec, 8 Dec, 9 Dec (not said to be whole).")
    with db.new_session() as s:
        *_, page = data.get_page(diary.uid, {"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum"]}}, today=DAY, session=s)
    assert page.endswith("(not said to be whole).")


def test_the_figures_themselves_have_not_changed(eaten):
    out = ok(data.get_data(eaten, {"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum"]}}))
    assert [row[1] for row in out["rows"]] == [2100] * 28 and out["days_logged"] == 28
    assert Fraction(out["totals"]["values"][0]) == 28 * 2100
