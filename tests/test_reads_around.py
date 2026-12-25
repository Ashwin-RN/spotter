"""app/services/reads_around.py: before and after a spell, the same spell each time, side by side, since when a thing is level,
what a time off did, and before the record goes quiet (contract figures-phase-3, 3f and 3g). Every figure expected here is
worked out by hand from the entries above it. Made-up records in the switched stores. No network, no clock but the test's."""
import gc
import random
import re
import time
from datetime import timedelta
from fractions import Fraction

import pytest
from sqlalchemy import event as on_event

from app import chance, db, pieces, users
from app.models import User
from app.pieces import Ask, Want
from app.services import day_facts, page_reads, reads_around, spells
from tests import text_rules
from tests.test_pieces_areas import ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person  # noqa: F401 - fixtures
from tests.test_spells import NEVER, SECRET, aim, clock, everything, happened, note  # noqa: F401 - a fixture among them

ONCE = "It has happened once, so the record can not say whether it was this."
ANY = "Anything else that changed in those days would look the same."
NOT_WHY = "The record does not say why."


def moment(s, uid, name):
    first, _, which = name.partition(":")
    user = s.get(User, uid)
    ask = Ask((Want(first, which or None, None, None, False),), (), None, None, (), False, None, False)
    return page_reads._Moment(s, user, ask, users.today_for(user))


def reads(uid, name, by):
    """The Reads of a thing by a side of this module's."""
    first, _, which = name.partition(":")
    with db.new_session() as s:
        return reads_around.READERS[reads_around.asked(by).reader](
            moment(s, uid, name), Want(first, which or None, by, None, False))


def says(uid, name, by):
    """All it says: the answer, then what stands beside it."""
    read = reads(uid, name, by)[0]
    return read.says + read.rest


def daily(diary, name, figures):
    """figures: {how many days ago: the figure}."""
    for n, value in figures.items():
        diary.eat(ago(n), value) if name == "food" else diary.weigh(ago(n), value) if name == "weight" else (
            diary.measure(ago(n), name, value))
    diary.save()


def around(low, high, flu=None, last=60, first=1):
    """A figure a day: low up to a flu 34 to 30 days ago, flu in it, high after."""
    return {n: low if n > 34 else high if n < 30 else flu or high for n in range(first, last + 1)}


# ================================================================ the sides, as a link writes them

@pytest.mark.parametrize("by, side", [
    ("around:event-41", ("around", ("event-41",), None)), ("around:event-41:14d", ("around", ("event-41",), 14)),
    ("around:program-2026-01-05", ("around", ("program-2026-01-05",), None)),
    ("around:target-food-2026-01-05:7d", ("around", ("target-food-2026-01-05",), 7)), ("each:event-41", ("each", ("event-41",), None)),
    ("beside:event-1.event-2", ("beside", ("event-1", "event-2"), None)),
    ("beside:event-1.event-2.off-2026-01-05", ("beside", ("event-1", "event-2", "off-2026-01-05"), None)),
    ("off", ("off", (), None)), ("off:14d", ("off", (), 14)), ("level", ("level", (), None)), ("quiet", ("quiet", (), None)),
    ("beside:event-1", None), ("beside:event-1.event-2.event-3.event-4", None), ("around:", None), ("around:flu", None),
    ("around:event-41:0d", None), ("around:Event-41", None), ("sleep", None), ("off:", None), ("level:3d", None)])
def test_a_side_is_read_whole_or_not_at_all(by, side):
    assert reads_around.asked(by) == (side and pieces.AroundSide(*side))


# ================================================================ before and after one spell

def test_a_spell_that_happened_once_gives_each_stretch_with_its_days_and_claims_nothing(diary):
    figures = around(55, 57, flu=64, last=70)
    del figures[10]
    daily(diary, "resting_hr", figures)
    flu = happened(diary.uid, "ill", "flu", ago(34), ago(30))
    [read] = reads(diary.uid, "resting-heart-rate", f"around:event-{flu}")
    assert read.says == ("Resting heart rate around flu, 13 to 17 Nov: 2 bpm higher after than before.",
                         "A change counts when it is over 3 bpm, so this is none.", ONCE)
    assert read.rest == (
        "Before, 16 Oct to 12 Nov: 55 bpm on average, on 28 of 28 days.",
        "During, 13 to 17 Nov: 64 bpm on average, on 5 of 5 days.",
        "After, 18 Nov to 15 Dec: 57 bpm on average, on 27 of 28 days.",
        "The last one before was 55 bpm on 12 Nov, the first one after 57 bpm on 18 Nov.", ANY)
    before, during, after = read.groups
    assert [(g["key"], g["value"], g["words"], g["days"]) for g in read.groups] == [
        ("before", 55, "55 bpm on average", 28), ("during", 64, "64 bpm on average", 5), ("after", 57, "57 bpm on average", 27)]
    assert before["lines"] == [("13 to 17 Nov", [(n, 55, "55 bpm", True) for n in range(-28, 0)])]
    assert [n for n, *_ in during["lines"][0][1]] == [0, 1, 2, 3, 4]
    assert [n for n, *_ in after["lines"][0][1]] == [n for n in range(1, 29) if n != 20]
    assert before["points"][0] == (ago(62), 55, "55 bpm") and before["middle"] == [] and read.small == 3
    assert (read.piece.name, read.which, read.state) == ("resting-heart-rate", f"~around:event-{flu}", "ready")


def test_a_change_over_the_least_that_counts_is_said_to_be_one(diary):
    daily(diary, "resting_hr", around(55, 59, last=70))
    flu = happened(diary.uid, "ill", "flu", ago(34), ago(30))
    assert says(diary.uid, "resting-heart-rate", f"around:event-{flu}")[:2] == (
        "Resting heart rate around flu, 13 to 17 Nov: 4 bpm higher after than before.",
        "A change counts when it is over 3 bpm, and this is one.")


def test_with_no_last_day_there_is_since_and_no_during(diary):
    daily(diary, "resting_hr", {n: 55 if n > 10 else 58 for n in range(0, 60)})
    nights = happened(diary.uid, "routine", "nights", ago(10))
    [read] = reads(diary.uid, "resting-heart-rate", f"around:event-{nights}")
    assert read.says[0] == ("Resting heart rate around nights, from 7 Dec, no last day said: 3 bpm higher since than "
                            "before.")
    assert read.rest == ("Before, 26 Nov to 6 Dec: 55 bpm on average, on 11 of 11 days.",
                         "Since, 7 to 17 Dec: 58 bpm on average, on 11 of 11 days.",
                         "The last one before was 55 bpm on 6 Dec, the first one since 58 bpm on 7 Dec.", ANY)


@pytest.mark.parametrize("first, last, said", [
    (4, 3, "Only 3 days after. It takes 7."), (2, None, "Only 3 days since. It takes 7."), (0, 0, "Only 0 days after. It takes 7."),
    (58, 57, "Only 1 day before. It takes 7."), (100, 95, "Only 0 days before and 0 days after. It takes 7 each."),
    (-88, -88, "It is 88 days away, on 15 Mar 2027, so there is nothing to compare yet.")])
def test_too_few_days_says_which_side_is_short(diary, first, last, said):
    daily(diary, "resting_hr", dict.fromkeys(range(0, 60), 55))
    of = happened(diary.uid, "race", "10 km", ago(first), None if last is None else ago(last))
    [read] = reads(diary.uid, "resting-heart-rate", f"around:event-{of}")
    assert read.says[1:] == (said,) and read.groups is None


def test_a_person_names_another_number_of_days(diary):
    daily(diary, "resting_hr", around(55, 57, last=70))
    flu = happened(diary.uid, "ill", "flu", ago(34), ago(30))
    assert says(diary.uid, "resting-heart-rate", f"around:event-{flu}:10d")[3:6:2] == (
        "Before, 3 to 12 Nov: 55 bpm on average, on 10 of 10 days.", "After, 18 to 27 Nov: 57 bpm on average, on 10 of 10 days.")


def test_under_5_days_is_a_count_and_no_average(diary):
    daily(diary, "resting_hr", {n: 55 for n in range(1, 70) if n > 25 or n in (3, 5, 7)})
    flu = happened(diary.uid, "ill", "flu", ago(26), ago(24))
    [read] = reads(diary.uid, "resting-heart-rate", f"around:event-{flu}")
    assert read.says == ("Resting heart rate around flu, 21 to 23 Nov: too few days after to compare.", ONCE)
    assert read.rest[1:3] == ("During, 21 to 23 Nov: 1 of 3 days with a figure, too few days to average.",
                              "After, 24 Nov to 17 Dec: 3 of 24 days with a figure, too few days to average.")


def test_a_lift_goes_by_one_measure_in_the_persons_own_unit(diary):
    for n in range(1, 70, 3):
        diary.lift(ago(n), ("Bench Press", 80 if n > 34 else 90, 1))
    diary.save()
    with db.session_scope() as s:
        s.get(User, diary.uid).weight_unit = "lb"
    flu = happened(diary.uid, "ill", "flu", ago(34), ago(30))
    told = says(diary.uid, "lift:bench-press", f"around:event-{flu}")
    assert told[3:6] == ("Before, 16 Oct to 12 Nov: 176.4 lb on average, on 9 days.",
                         "During, 13 to 17 Nov: 2 days with a figure, too few days to average.",
                         "After, 18 Nov to 15 Dec: 198.4 lb on average, on 9 days.")
    assert told[0].endswith(": 22 lb higher after than before.") and all("kg" not in x for x in told)


def test_what_is_done_is_said_a_week_and_a_day_nobody_spoke_for_is_not_0(diary):
    """Two runs a week before. In two of the 4 weeks after nothing at all is logged or said, so nobody knows of them."""
    monday = DAY - timedelta(days=DAY.weekday())  # 14 Dec
    for week in (*range(9, 4, -1), 4, 1):
        for day in (0, 3):
            diary.cardio(monday - timedelta(weeks=week, days=-day), "Outdoor Run", 30)
    diary.save()
    flu = happened(diary.uid, "ill", "flu", monday - timedelta(weeks=5), monday - timedelta(weeks=5, days=-6))
    [read] = reads(diary.uid, "cardio", f"around:event-{flu}")
    assert read.rest[:3] == (
        "Before, 12 Oct to 8 Nov: 60 min a week, 240 min in all, on the 28 of 28 days that somebody spoke for.",
        "During, 9 to 15 Nov: 60 min a week, 60 min in all, on the 7 of 7 days that somebody spoke for.",
        "After, 16 Nov to 13 Dec: 60 min a week, 120 min in all, on the 14 of 28 days that somebody spoke for.")
    assert read.says[0].endswith(": the same after as before.") and all(g["points"] is None for g in read.groups)


def test_a_day_of_other_training_is_a_0_and_today_is_none_until_it_is_over(diary):
    for n in range(0, 60, 2):
        diary.lift(ago(n), ("Bench Press", 80, 5))
    for n in range(20, 60, 2):
        diary.cardio(ago(n), "Outdoor Run", 30)
    diary.save()
    of = happened(diary.uid, "routine", "nights", ago(9))
    since = reads(diary.uid, "cardio", f"around:event-{of}")[0].rest[1]
    assert since == "Since, 8 to 17 Dec: 0 min a week, 0 min in all, on the 9 of 10 days that somebody spoke for."


def test_part_days_of_food_and_today_are_left_out_and_said(diary):
    daily(diary, "food", {n: 2000 if n > 9 else 2300 for n in range(0, 40)})
    for n in (4, 20):
        ok(day_facts.log_day(diary.uid, {"about": "food", "state": "part", "date": ago(n).isoformat()}, "claude"))
    cut = happened(diary.uid, "block", "cut", ago(9))
    told = reads(diary.uid, "food", f"around:event-{cut}")[0].rest
    assert told[1] == "Since, 8 to 17 Dec: 2,300 kcal on average, on 8 of 10 days."
    assert told[-2:] == ("Food leaves out 1 day of food that may not be whole.",
                         "Food leaves out today, which is not over yet: 2,300 kcal so far.")


# ================================================================ what else was going on

def test_what_else_is_in_the_same_days_is_named_with_its_dates(diary, clock):
    daily(diary, "resting_hr", around(55, 57, last=90))
    uid = diary.uid
    flu = happened(uid, "ill", "flu", ago(34), ago(30))
    happened(uid, "away", "Lisbon", ago(32), ago(20))
    happened(uid, "race", "10 km", ago(34), ago(30))
    happened(uid, "block", "build", ago(80))
    happened(uid, "ill", "a cold", ago(5), ago(1))   # outside the 28 days, but for its first 4
    happened(uid, "ill", "sore throat", ago(88), ago(86))
    for n in (52, 45, 15):
        happened(uid, "race", "Match", ago(n), ago(n))
    aim(uid, clock, 25, protein_target_g=150)
    assert says(uid, "resting-heart-rate", f"around:event-{flu}")[-4:] == (
        ANY, "Also in those days: Protein target: 150 g from 22 Nov, Away: Lisbon from 15 to 27 Nov, Ill: a cold from 12 to 16 Dec, "
        "and Race: Match on 26 Oct, 2 Nov, 2 Dec.",
        "Race: 10 km from 13 to 17 Nov covers the very same days, so the record can not tell the two apart.",
        "Block: build from 28 Sep ran all through these days, so nothing of it changed in them.")


def test_a_long_list_of_other_things_is_counted(diary):
    daily(diary, "resting_hr", around(55, 57, last=70))
    flu = happened(diary.uid, "ill", "flu", ago(34), ago(30))
    for n in range(9):
        happened(diary.uid, "race", f"race {n}", ago(40 + n), ago(40 + n))
    told = says(diary.uid, "resting-heart-rate", f"around:event-{flu}")
    assert told[-1].count("Race: race ") == 6 and told[-1].endswith(", and 3 more things.")
    assert sum("Race: " in x for x in told) == 1


@pytest.mark.parametrize("page", [False, True])
def test_a_private_note_is_in_no_answer(diary, clock, page):
    """Kept and shared, and in the same days as every spell: it is only drawn, so no reader here says a word of it."""
    uid = diary.uid
    everything(uid, diary, clock, more=4)
    daily(diary, "resting_hr", dict.fromkeys(range(0, 330), 55))
    note(uid, SECRET, ago(330), until=ago(0))
    with db.new_session() as s:
        every = spells.compared(s, s.get(User, uid))
        assert any(x.word.startswith(SECRET) for x in spells.of(s, s.get(User, uid), ago(400), ago(0), page))
    refs = [x.ref for x in every]
    assert not [x for x in refs if x.startswith("note")]
    for by in (*(f"around:{ref}" for ref in refs), f"each:{refs[0]}", f"beside:{refs[0]}.{refs[-1]}", "off", "quiet"):
        assert "shoulder" not in repr(reads(uid, "resting-heart-rate", by)), by
    assert "shoulder" not in repr(reads(uid, "lift:bench-press", "level"))
    with db.new_session() as s:
        shared = next(x for x in spells.of(s, s.get(User, uid), ago(400), ago(0), page) if x.source == "note")
    assert says(uid, "resting-heart-rate", f"around:{shared.ref}") == (reads_around.GONE,)


def test_another_persons_spell_is_not_in_the_record(diary, make_user):
    daily(diary, "resting_hr", dict.fromkeys(range(0, 60), 55))
    theirs = happened(make_user(time_zone="UTC").id, "ill", "measles", ago(30), ago(28))
    mine = happened(diary.uid, "ill", "flu", ago(30), ago(28))
    for by in (f"around:event-{theirs}", f"each:event-{theirs}", f"beside:event-{mine}.event-{theirs}"):
        [read] = reads(diary.uid, "resting-heart-rate", by)
        assert (read.says, read.state) == ((reads_around.GONE,), "empty")
    assert "measles" not in " ".join(says(diary.uid, "resting-heart-rate", f"around:event-{mine}"))


# ================================================================ several times

def often(diary, times, low=55, high=55, apart=60):
    """A flu of 3 days every so many days, the figure high for the 28 days after each, and a bit more on every second day."""
    starts = [20 + 30 + apart * n for n in range(times)]
    raised = {start - 3 - k for start in starts for k in range(28)}
    daily(diary, "resting_hr", {n: (high if n in raised else low) + n % 2 for n in range(1, starts[-1] + 60)})
    return [happened(diary.uid, "ill", "flu", ago(n), ago(n - 2)) for n in starts]


@pytest.mark.parametrize("high, says_", [
    (65, "Over all 4 times: the figure tends to be higher after."), (45, "Over all 4 times: the figure tends to be lower after."),
    (55, "Over all 4 times: no clear difference.")])
def test_from_4_times_there_is_a_claim_or_none_and_the_last_week_is_left_out(diary, high, says_):
    ids = often(diary, 4, high=high)
    [read] = reads(diary.uid, "resting-heart-rate", f"each:event-{ids[0]}")
    apart = "the same after as before" if high == 55 else (
        f"{abs(high - 55)} bpm {'higher' if high > 55 else 'lower'} after than before")
    assert read.says == (f"Resting heart rate around every flu: {apart}.", says_, NOT_WHY)
    assert [x for x in read.rest if x.startswith("Over all of them")] == [
        "Over all of them, before: 56 bpm on average, on 94 days.",       # 4 x 28, less 6 a gap that are nearer the time before
        f"Over all of them, after: {high + 1} bpm on average, on 112 days."]
    before, during, after = read.groups
    assert [n for n, *_, counts in before["lines"][0][1] if not counts] == list(range(-7, 0))  # drawn, and hollow
    assert len(before["lines"]) == len(during["lines"]) == len(after["lines"]) == 4
    assert [n for n, _ in after["middle"]] == list(range(1, 29)) and after["value"] == high + 1
    told = says(diary.uid, "resting-heart-rate", f"around:event-{ids[0]}")
    assert says_ in told and any(x.startswith("Before,") and x.endswith("on 28 of 28 days.") for x in told)


@pytest.mark.parametrize("times", [1, 2, 3])
def test_up_to_3_times_nothing_is_claimed_however_large_the_step(diary, times):
    ids = often(diary, times, high=95)
    for by in ("around", "each"):
        told = says(diary.uid, "resting-heart-rate", f"{by}:event-{ids[0]}")
        assert ANY in told and not re.search(r"tends|clear difference|average and no claim", " ".join(told))
        assert f"It has happened {('once', 'twice', '3 times')[times - 1]}, so the record can not say whether it was this." in told
    lines = [x for x in says(diary.uid, "resting-heart-rate", f"each:event-{ids[0]}") if "average before," in x]
    assert len(lines) == times and all(x.endswith("56 bpm on average before, 96 bpm on average after.") for x in lines)


def test_4_times_with_too_little_to_compare_says_so_and_a_thing_with_no_least_change_too(diary):
    ids = often(diary, 4, high=65)
    for n in range(1, 290, 3):
        diary.measure(ago(n), "water_ml", 2000)
    for n in range(6, 290, 14):
        diary.measure(ago(n), "waist", 80)
    diary.save()
    assert "Over all 4 times: there is no claim, since Spotter has no least difference that matters for this." in says(
        diary.uid, "water", f"each:event-{ids[0]}")
    assert "Over all 4 times: too few days to tell. That takes 10 on each side, in 4 separate spells." in says(
        diary.uid, "waist", f"each:event-{ids[0]}")


def test_a_time_ahead_is_counted_down_to_and_is_no_time_yet(diary):
    ids = often(diary, 2)
    happened(diary.uid, "ill", "flu", DAY + timedelta(days=20), DAY + timedelta(days=21))
    assert says(diary.uid, "resting-heart-rate", f"each:event-{ids[0]}")[0] == (
        "Resting heart rate around every flu: after against before, the same and the same.")
    assert "Yet to come: 6 Jan 2027." in reads(diary.uid, "resting-heart-rate", f"each:event-{ids[0]}")[0].rest


def test_what_has_not_happened_yet_is_said_with_its_day(diary):
    daily(diary, "resting_hr", dict.fromkeys(range(0, 60), 55))
    race = happened(diary.uid, "race", "York", DAY + timedelta(days=30), DAY + timedelta(days=30))
    [read] = reads(diary.uid, "resting-heart-rate", f"each:event-{race}")
    assert read.says == ("Resting heart rate around every York: it has not happened yet.", "Yet to come: 16 Jan 2027.")


def test_the_times_with_too_few_days_are_one_sentence_with_their_dates(diary):
    """Three 60 days apart that can be compared, and two with no figure for 4 weeks on either side."""
    daily(diary, "resting_hr", dict.fromkeys(range(1, 230), 55))
    for n in (40, 100, 160, 300, 400):
        flu = happened(diary.uid, "ill", "flu", ago(n), ago(n))
    [read] = reads(diary.uid, "resting-heart-rate", f"each:event-{flu}")
    assert [x for x in read.rest if "Too few" in x] == ["Too few days to compare: on 12 Nov 2025, 20 Feb."]


# ================================================================ side by side

def test_a_build_against_the_last_by_as_many_weeks_of_each(diary):
    """The first 5 weeks long and 1 kg a week up from 80, this one 3 whole weeks so far, half a kg a week up from 84."""
    for n in range(0, 100):
        diary.weigh(ago(n), 80 + (95 - n) // 7 if 60 < n <= 95 else 84 + (23 - n) // 7 * .5 if n <= 23 else 82)
    diary.save()
    last, this = happened(diary.uid, "block", "build", ago(95), ago(61)), happened(diary.uid, "block", "build", ago(23))
    [read] = reads(diary.uid, "weight", f"beside:event-{this}.event-{last}")
    assert read.says == ("Weight side by side: 3.5 kg higher from 24 Nov than from 13 Sep.",
                         "A change counts when it is over 0.4 kg, and this is one.", reads_around.ONE_EACH)
    assert read.rest == (
        "By the 3 weeks from the start of each.",
        "Block: build, from 24 Nov: 84 kg in week 1, 85 kg in week 3. All 3 weeks: 84.5 kg on average, on 21 of 21 days.",
        "Block: build, from 13 Sep: 80 kg in week 1, 82 kg in week 3. All 3 weeks: 81 kg on average, on 21 of 21 days.")
    assert [g["lines"][0][1] for g in read.groups] == [
        [(1, 84, "84 kg", True), (2, 84.5, "84.5 kg", True), (3, 85, "85 kg", True)],
        [(1, 80, "80 kg", True), (2, 81, "81 kg", True), (3, 82, "82 kg", True)]]


def test_three_programs_and_what_is_done_in_them(lifter_in_three):
    diary, refs = lifter_in_three
    [read] = reads(diary.uid, "workouts", "beside:" + ".".join(refs))
    assert read.rest[0] == "By the 4 weeks from the start of each." and len(read.groups) == 3
    assert [g["value"] for g in read.groups] == [3, 2, 1]
    assert read.says[0] == ("Workouts side by side: 1 workout a week more from 21 Sep than from 19 Oct, and 2 workouts a week more "
                            "than from 16 Nov.")


@pytest.fixture
def lifter_in_three(diary, clock):
    from tests.test_spells import planned
    from app.services import routines
    ok(routines.save_routine(diary.uid, {"name": "Push", "lifts": [{"exercise": "Bench Press", "sets": 3, "reps": 5}]}, "claude"))
    monday, refs = DAY - timedelta(days=DAY.weekday()), []
    for name, back, a_week in (("Two", 8, 2), ("One", 4, 1), ("Three", 12, 3)):
        start = monday - timedelta(weeks=back)
        refs.append((a_week, start, name))
        for week in range(4):
            for day in range(a_week):
                diary.lift(start + timedelta(weeks=week, days=2 * day), ("Bench Press", 80, 5))
    diary.save()
    for _, start, name in sorted(refs, key=lambda r: r[1]):
        clock((DAY - start).days)
        planned(diary.uid, name, start, 4)
    clock()
    return diary, [f"program-{start}" for _, start, _ in sorted(refs, reverse=True)]


def test_a_thing_of_one_day_is_set_by_the_weeks_before_it(diary):
    daily(diary, "resting_hr", {n: 60 if 50 < n <= 78 else 55 for n in range(0, 200)})
    spring, autumn = (happened(diary.uid, "race", name, ago(n), ago(n)) for name, n in (("Leeds", 150), ("York", 50)))
    [read] = reads(diary.uid, "resting-heart-rate", f"beside:event-{autumn}.event-{spring}")
    assert read.says[0] == "Resting heart rate side by side: 3 bpm higher before 28 Oct than before 20 Jul."
    assert read.rest[:3] == (
        "By the 7 weeks before each.",  # 49 days of the record before the first
        "Race: York, on 28 Oct: 55 bpm 7 weeks before, 60 bpm 1 week before. All 7 weeks: 58 bpm on average, on 49 of 49 days.",
        "Race: Leeds, on 20 Jul: 55 bpm 7 weeks before, 55 bpm 1 week before. All 7 weeks: 55 bpm on average, on 49 of 49 days.")
    assert [n for n, *_ in read.groups[0]["lines"][0][1]] == list(range(-7, 0))


def test_what_can_not_stand_side_by_side_says_why(diary):
    daily(diary, "resting_hr", dict.fromkeys([*range(0, 20), *range(60, 100)], 55))
    uid = diary.uid
    old, new = happened(uid, "block", "build", ago(99), ago(65)), happened(uid, "block", "build", ago(18))
    race, silent = happened(uid, "race", "York", ago(70), ago(70)), happened(uid, "block", "cut", ago(59), ago(25))
    again = happened(uid, "block", "Build", ago(64), ago(60))

    def of(*ids):
        return says(uid, "resting-heart-rate", "beside:" + ".".join(f"event-{n}" for n in ids))[0]
    head = "Resting heart rate side by side: "
    assert of(new, old) == head + (
        "Block: build, from 29 Nov, has 2 weeks with a figure to set beside the other. It takes 3 in each.")
    assert of(old, silent) == head + (
        "Block: cut, from 19 Oct, has 0 weeks with a figure to set beside the other. It takes 3 in each.")
    assert of(old, race) == head + "one is a day and another goes on for days, so their weeks do not stand side by side."
    assert of(old, again) == head + "these are one and the same spell."


# ================================================================ a time off

def gaps(diary, *off, last=130):
    """A bench every second day but in the times off, 5 kg less after the latest."""
    out = {n for first, end in off for n in range(end, first + 1)}
    latest = min((end for _, end in off), default=0)
    for n in range(1, last):
        if n not in out and n % 2:
            diary.lift(ago(n), ("Bench Press", 100 if n > latest else 95, 1))
    diary.save()


def test_two_weeks_off_are_found_with_no_event_said(diary):
    gaps(diary, (54, 40), (100, 92))
    [read] = reads(diary.uid, "lift:bench-press", "off:14d")
    assert read.says == ("Bench Press around no training logged, 24 Oct to 7 Nov: 5 kg lower after than before.",
                         "A change counts when it is over 4 kg, and this is one.",
                         "It has happened twice, so the record can not say whether it was this.")
    assert read.rest[:3] == ("Before, 26 Sep to 23 Oct: 100 kg on average, on 14 days.",
                        "During, 24 Oct to 7 Nov: no figure that counts.",
                        "After, 8 Nov to 5 Dec: 95 kg on average, on 14 days.")
    assert read.rest[4] == ANY


def test_a_time_off_that_does_not_fit_names_the_longest_there_is(diary):
    gaps(diary, (54, 40), (100, 92))
    assert says(diary.uid, "lift:bench-press", "off:60d") == (
        "No stretch of about 60 days has no training logged. The longest is 15 days, 24 Oct to 7 Nov.",)
    assert ", 8 to 16 Sep: " in says(diary.uid, "lift:bench-press", "off:8d")[0]
    [latest] = reads(diary.uid, "lift:bench-press", "off")
    assert "24 Oct to 7 Nov: " in latest.says[0] and latest.rest[0] == "It is the latest of 2 stretches."


def test_no_time_off_and_one_that_goes_on_have_nothing_after_them(diary):
    none = ("There is no stretch of 7 days or more, and over twice the usual gap, with no training logged that has ended.",)
    gaps(diary)
    assert says(diary.uid, "lift:bench-press", "off:14d") == none


def test_no_stretch_crosses_a_break_of_5_months(diary):
    gaps(diary, (200, 50), last=260)
    told = ("", *reads(diary.uid, "lift:bench-press", "off")[0].rest)
    assert told[1].startswith("Before, 3 to 30 May") and told[3].startswith("After, 29 Oct to 25 Nov")  # 28 days each side of it


# ================================================================ since when it is level

def test_level_is_answered_in_the_fixed_order_and_gives_no_reason(diary, clock):
    """Up 1 kg a session to 40 days ago, then the same weight. From that day on less is eaten and sleep is as it was."""
    for n in range(0, 120, 2):
        diary.lift(ago(n), *[("Bench Press", 100 - max(0, n - 40) / 2, 1)] * (3 if n > 40 else 6))
    for n in range(1, 120):
        diary.eat(ago(n), 2500 if n > 40 else 2000)
        diary.measure(ago(n), "sleep_hours", 7) if n % 4 else None
    diary.save()
    happened(diary.uid, "ill", "flu", ago(47), ago(45))
    happened(diary.uid, "block", "build", ago(119))
    read, half = reads(diary.uid, "lift:bench-press", "level")
    # 100 kg now and 4% of it is 4 kg: its best of 28 days was 96 kg 48 days ago, 4 kg under, and 95 kg 2 days before that.
    assert read.says == (
        "Bench Press, estimated max, its best of 28 days, has not moved by more than 4 kg since 30 Oct, 48 days ago.",
        "Changed around that day: Ill: flu, sets for chest and food.", NOT_WHY)
    assert read.rest == (
        "In that time 96 kg at the lowest, 100 kg at the highest, 100 kg now.",
        "It stood at 95 kg on 28 Oct, before that.",
        "Before is 2 to 29 Oct, since is 30 Oct to 26 Nov.",
        "Also in those days: Ill: flu from 31 Oct to 2 Nov.",
        "Moved by more than its least change that counts: Sets for chest: 10.5 sets a week before, 18 sets a week since.",
        "Moved by more than its least change that counts: Food: 2,500 kcal on average before, 2,143 kcal on average since.",
        "Block: build from 20 Aug ran all through these days, so nothing of it changed in them.",
        "Did not move by as much: Sleep: 7 hours on average before, 7 hours on average since.",
        "Of these 56 days, there is nothing to go by for sleep on 14 and weight on 56.")
    assert half.series and not half.says


def test_level_when_nothing_changed_and_when_it_is_too_soon(diary):
    daily(diary, "weight", {n: 90 - (70 - n) * .1 if n > 40 else 87 for n in range(0, 70)})
    told, answer = says(diary.uid, "weight", "level"), reads(diary.uid, "weight", "level")[0].says
    assert told[0].startswith("Weight, its 7-day average, has not moved by more than 0.4 kg since ")
    assert answer[1:] == ("Nothing that Spotter holds changed around that day.", NOT_WHY)
    assert not [x for x in told if x.startswith("Weight: ")]  # it is not set beside itself


def test_a_lift_that_goes_up_is_not_said_to_be_level_for_long(diary):
    for n in range(0, 100, 2):
        diary.lift(ago(n), ("Bench Press", 100 - n, 1))
    diary.save()
    told = says(diary.uid, "lift:bench-press", "level")
    assert told[0].endswith("since 13 Dec, 4 days ago.")
    assert told[1:] == ("Only 5 days since. It takes 7.", "In that time 96 kg at the lowest, 100 kg at the highest, 100 kg now.",
                        "It stood at 94 kg on 11 Dec, before that.", NOT_WHY)


def test_level_is_for_a_lift_weight_or_a_tape_that_is_still_logged(diary):
    daily(diary, "food", dict.fromkeys(range(0, 30), 2000))
    daily(diary, "weight", dict.fromkeys(range(60, 90), 80))
    assert says(diary.uid, "food", "level") == (reads_around.NO_LEVEL,)
    assert says(diary.uid, "weight", "level") == ("Weight: none logged since 18 Oct, so nothing can be said of it now.",)
    assert says(diary.uid, "waist", "level") == ("No waist logged yet.",)


# ================================================================ before the record goes quiet

def quiet_record(diary, times, low=2400, high=2400):
    """10 weeks of training and 10 days off, so many times over: high eaten in the 28 days before each time off."""
    for n in range(1, 80 * times + 60):
        at = n % 80  # 1 to 10: off, 11 to 38: the 4 weeks before
        off = 1 <= at <= 10 and n <= 80 * times and n > 40
        if not off and n % 2:
            diary.lift(ago(n), ("Bench Press", 80, 5))
        diary.eat(ago(n), (high if 11 <= at <= 38 and 40 < n <= 80 * times + 38 else low) + n % 3)
    diary.save()


@pytest.mark.parametrize("high, says_", [
    (2900, "The figure tends to be higher before the record goes quiet."), (1900, "The figure tends to be lower before the record goes "
                                                                           "quiet."), (2400, "There is no clear difference.")])
def test_the_4_weeks_before_each_time_off_against_the_other_days(diary, high, says_):
    quiet_record(diary, 5, high=high)
    [read] = reads(diary.uid, "food", "quiet")
    assert read.says[1] == says_ and read.says[2] == NOT_WHY
    assert read.rest[0].startswith("There are 4 stretches with no training logged: ")
    assert read.rest[1] == f"In the 4 weeks before each: {high + 1:,} kcal on average, on 112 days."
    assert [g["key"] for g in read.groups] == ["before", "others"] and read.groups[0]["days"] == 112


def test_under_4_times_off_they_are_named_with_their_dates(diary):
    quiet_record(diary, 2)
    [told] = says(diary.uid, "food", "quiet")
    assert re.fullmatch(r"Food before the record goes quiet: it takes 4 stretches, and there is 1 stretch with no training logged: "
                        r".+ to .+\.", told)


def test_what_comes_before_quiet_is_seldom_claimed_where_nothing_goes_on():
    """300 made-up records, each day alike to the one before it by 0, 0.5 or 0.8, the times off after the lowest week there is or
    after any. At most 8 of 100 may claim anything, in any sort."""
    today, r = ago(0), random.Random(6)
    for alike in (0, .5, .8):
        found = 0
        for _ in range(100):
            wobble, by_day = r.gauss(0, 1), {}
            for n in range(500, 0, -1):
                wobble = alike * wobble + (1 - alike ** 2) ** .5 * r.gauss(0, 1)
                by_day[ago(n)] = Fraction(wobble)
            held = [spells.Spell("off", n, ago(first := at + r.randrange(20)), ago(first - 9), "", "")
                    for n, at in enumerate((40, 130, 220, 310, 400))]
            before, others = reads_around.before_quiet(by_day, held, today)
            assert len(before) + len(others) == 450
            points = [(day, some is before, value) for some in (before, others) for day, value in some.items()]
            found += chance.claim(points, 0) != 0
        assert found <= 8, alike


# ================================================================ every person, every sentence

def logs_nothing(diary):
    pass


def has_1_entry(diary):
    diary.lift(ago(40), ("Bench Press", 80, 5)), diary.weigh(ago(40), 80), diary.eat(ago(40), 2000)


def logs_everything(diary):
    for n in range(0, 200):
        if not (60 <= n <= 74 or 120 <= n <= 129):
            diary.lift(ago(n), ("Bench Press", 80 + n % 4, 5)) if n % 2 else diary.cardio(ago(n), "Outdoor Run", 30, 5)
        diary.eat(ago(n), 2200 + 37 * (n % 7), protein=120), diary.weigh(ago(n), 80 + n % 5 / 10)
        diary.measure(ago(n), "sleep_hours", 7 + n % 3 / 2), diary.measure(ago(n), "waist", 80 + n % 2)


def forgets_and_stops(diary):
    r = random.Random(3)
    for n in range(0, 420):
        if not 150 <= n <= 300 and r.random() > .33:
            diary.lift(ago(n), ("Bench Press", 80, 5)) if n % 3 == 0 else None
            diary.eat(ago(n), 900 if ago(n).weekday() > 4 else 2300), diary.weigh(ago(n), 82)


PEOPLE = (logs_nothing, has_1_entry, logs_everything, forgets_and_stops)
THINGS = ("lift:bench-press", "food", "weight", "waist", "sleep", "cardio", "workouts", "activity:run", "carbs")


@pytest.mark.parametrize("unit", ["kg", "lb"])
@pytest.mark.parametrize("fill", PEOPLE)
def test_every_sentence_is_plain_and_gives_no_reason(diary, fill, unit):
    uid = diary.uid
    fill(diary)
    diary.save()
    with db.session_scope() as s:
        s.get(User, uid).weight_unit = unit
    flu = [happened(uid, "ill", "flu", ago(n), ago(n - 3)) for n in (40, 85, 110, 145, 190)]
    race, old = happened(uid, "race", "York", ago(30), ago(30)), happened(uid, "race", "Leeds", ago(115), ago(115))
    build, last = happened(uid, "block", "build", ago(26)), happened(uid, "block", "build", ago(100), ago(76))
    sides = (f"around:event-{flu[0]}", f"around:event-{race}", f"around:event-{build}", f"each:event-{flu[0]}", f"each:event-{last}",
             f"beside:event-{build}.event-{last}", f"beside:event-{race}.event-{old}", "off", "off:14d", "quiet", "level")
    told = 0
    for name in THINGS:
        for by in sides:
            for read in reads(uid, name, by):
                assert read.says or read.series, (name, by)
                assert read.state in pieces.STATES and read.said.strip()
                for text in (*read.says, *read.rest, *(g["text"] for g in read.groups or ()), *(g["said"] for g in read.groups or ())):
                    told += 1
                    assert not NEVER.search(text), text
                    assert not text_rules.check(text, text_rules.SUMMARY, rules=(
                        "characters", "words", "shapes", "semicolons", "at_ampersand", "brackets", "iso_dates", "plus_zero",
                        "trailing_zero", "thousands")), text
                    assert unit == "kg" or not re.search(r"\d kg\b", text), text
                if fill is logs_nothing:
                    assert read.groups is None and not any(re.search(r"average|tends", x) for x in read.says + read.rest)
                page_reads.lines(read, DAY, points=True)
                pieces._picture(read)
    assert told >= 99


def test_every_answer_is_drawn_and_read_by_what_there_is(diary):
    """The rows of the picture are those app/charts.py takes, and the sentences those page_reads prints: no text of a row is
    said twice."""
    from app import charts
    logs_everything(diary)
    diary.save()
    ids = [happened(diary.uid, "ill", "flu", ago(n), ago(n - 3)) for n in (40, 85, 110, 145)]
    for name in ("food", "cardio"):
        for by in (f"around:event-{ids[0]}", f"each:event-{ids[0]}"):
            [read] = reads(diary.uid, name, by)
            assert str(charts.bars_svg(read.groups, read.said, read.small)).count("<li>") == 3
            assert page_reads.lines(read, DAY, points=True) == read.says + read.rest


# ================================================================ few reads, and fast

def statements(uid, name, by):
    with db.new_session() as s:
        m, seen = moment(s, uid, name), []
        first, _, which = name.partition(":")

        def count(conn, cursor, statement, *more):
            if not statement.startswith(("SAVEPOINT", "RELEASE")):
                seen.append(statement)
        engine = s.get_bind()
        on_event.listen(engine, "before_cursor_execute", count)
        try:
            reads_around.READERS[reads_around.asked(by).reader](m, Want(first, which or None, by, None, False))
        finally:
            on_event.remove(engine, "before_cursor_execute", count)
        return len(seen)


@pytest.mark.parametrize("name", ["lift:bench-press", "food", "cardio"])
def test_an_answer_reads_as_little_with_40_spells_as_with_2(diary, name):
    logs_everything(diary)
    diary.save()
    flu = [happened(diary.uid, "ill", "flu", ago(n), ago(n - 1)) for n in (195, 40)]
    sides = (f"around:event-{flu[0]}", f"each:event-{flu[0]}", f"beside:event-{flu[0]}.event-{flu[1]}", "off", "quiet", "level")
    few = [statements(diary.uid, name, by) for by in sides]
    for n in range(38):
        happened(diary.uid, "ill" if n % 2 else "away", "flu", ago(190 - 4 * n), ago(189 - 4 * n))
    assert [statements(diary.uid, name, by) for by in sides] == few and max(few) <= 20


def test_10_years_and_40_events_are_answered_in_time(diary, request):
    """The processor's own time, so that a busy machine is not a red test, and with no clearing of what the tests before it
    left. A lift's record is read by lifts.once, which every answer of a lift shares, and is not this module's."""
    gc.disable()
    request.addfinalizer(gc.enable)
    for n in range(0, 3650):
        diary.lift(ago(n), ("Bench Press", 80 + n % 7, 5)) if n % 3 == 0 and n % 400 > 12 else None
        diary.eat(ago(n), 2200 + n % 300)
    diary.save()
    flu = [happened(diary.uid, "ill", "flu", ago(90 * n + 4), ago(90 * n)) for n in range(1, 41)]
    for name in ("food", "workouts", "lift:bench-press"):
        for by in (f"around:event-{flu[0]}", f"each:event-{flu[0]}", "off", "quiet", "level"):
            first, _, which = name.partition(":")
            with db.new_session() as s:
                m = moment(s, diary.uid, name)
                m.whole_history if which else None
                at = time.process_time()
                [read, *_] = reads_around.READERS[reads_around.asked(by).reader](m, Want(first, which or None, by, None, False))
                assert time.process_time() - at < .4, (name, by)
            assert read.says and len(" ".join(read.says + read.rest)) < 3000
