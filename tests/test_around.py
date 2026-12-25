"""app/around.py: the days before, during and after something that happened, and what may be said of them
(docs/contracts/figures-phase-3.md, 3e and 3f). No database, no clock."""
import ast
import inspect
import random
import re
from datetime import date, timedelta
from fractions import Fraction
from typing import NamedTuple

import pytest

from app import around, chance

TODAY = date(2026, 12, 20)  # a Sunday


class Spell(NamedTuple):
    source: str
    id: int
    first: date
    last: date | None
    said: str


def day(text: str) -> date:
    """"8 11": the 8th of November 2026. "14 3 2027" for another year."""
    d, m, *y = (int(part) for part in text.split())
    return date(*(y or [2026]), m, d)


def each(first: str, last: str) -> list[date]:
    a, b = day(first), day(last)
    return [a + timedelta(days=n) for n in range((b - a).days + 1)]


def spell(first: str, last: str | None, said: str = "Flu", id: int = 1, source: str = "events") -> Spell:
    return Spell(source, id, day(first), day(last) if last else None, said)


# The one record: something logged every day from 2 March to 30 June and from 15 September to today, and nothing between.
RECORD = each("2 3", "30 6") + each("15 9", "20 12")

FLU = ("8 11", "12 11")
WHOLE = {"before": ("11 10", "7 11"), "during": FLU, "after": ("13 11", "10 12")}  # 28 days each

# (what it is, the spell, the others, its stretches). Each day was worked out by hand on a calendar.
CUTS = [
    ("several days", FLU, [], WHOLE),
    ("one day long", ("10 4", "10 4"), [],
     {"before": ("13 3", "9 4"), "during": ("10 4", "10 4"), "after": ("11 4", "8 5")}),
    ("no end", ("1 11", None), [], {"before": ("4 10", "31 10"), "since": ("1 11", "28 11")}),
    ("no end, 11 days ago", ("10 12", None), [], {"before": ("29 11", "9 12"), "since": ("10 12", "20 12")}),
    ("no end, the 7th day is today", ("14 12", None), [], {"before": ("7 12", "13 12"), "since": ("14 12", "20 12")}),
    ("7 days since its last", ("10 12", "13 12"), [],
     {"before": ("3 12", "9 12"), "during": ("10 12", "13 12"), "after": ("14 12", "20 12")}),
    ("the 8th day of the record", ("9 3", "9 3"), [],
     {"before": ("2 3", "8 3"), "during": ("9 3", "9 3"), "after": ("10 3", "16 3")}),
    ("over a break, longer than it", ("29 6", "20 9"), [],
     {"before": ("1 6", "28 6"), "during": ("29 6", "20 9"), "after": ("21 9", "18 10")}),
    ("a week after a break", ("22 9", "22 9"), [],
     {"before": ("15 9", "21 9"), "during": ("22 9", "22 9"), "after": ("23 9", "29 9")}),
    ("10 days before a break", ("20 6", "20 6"), [],
     {"before": ("10 6", "19 6"), "during": ("20 6", "20 6"), "after": ("21 6", "30 6")}),
    ("touching one of the same", FLU, [("13 11", "15 11")],
     {"before": ("11 10", "7 11"), "during": ("8 11", "15 11"), "after": ("16 11", "13 12")}),
    ("overlapping one of the same", FLU, [("10 11", "16 11")],
     {"before": ("11 10", "7 11"), "during": ("8 11", "16 11"), "after": ("17 11", "14 12")}),
    ("nested in one of the same", ("5 11", "6 11"), [("1 11", "20 11")],
     {"before": ("4 10", "31 10"), "during": ("1 11", "20 11"), "after": ("21 11", "18 12")}),
    ("said again", FLU, [FLU], WHOLE),
    ("no end, then said to its end", ("8 11", None), [("9 11", "12 11")], WHOLE),
    ("its end, then on with no end", FLU, [("13 11", None)], {"before": ("11 10", "7 11"), "since": ("8 11", "5 12")}),
    ("a time of the same before", FLU, [("20 10", "25 10")],
     {"before": ("26 10", "7 11"), "during": FLU, "after": ("13 11", "25 11")}),
    ("a time of the same after", FLU, [("24 11", "26 11")],
     {"before": ("28 10", "7 11"), "during": FLU, "after": ("13 11", "23 11")}),
    ("no end, and then the next time", ("1 11", None), [("20 11", "22 11")],
     {"before": ("13 10", "31 10"), "since": ("1 11", "19 11")}),
    ("a time of the same before, with no end", FLU, [("30 10", None)],
     {"before": ("31 10", "7 11"), "during": FLU, "after": ("13 11", "20 11")}),
]

# (what it is, the spell, the others, how many days each short side lacks). None: it is ahead.
NONE = [
    ("ending today", ("15 12", "20 12"), [], {"after": 7}),
    ("ended yesterday", ("15 12", "19 12"), [], {"after": 6}),
    ("not over until Thursday", ("18 12", "24 12"), [], {"after": 7}),
    ("no end, since today", ("20 12", None), [], {"since": 6}),
    ("no end, 6 days", ("15 12", None), [], {"since": 1}),
    ("ahead", ("14 3 2027", "14 3 2027"), [], None),
    ("ahead by a day, with no end", ("21 12", None), [], None),
    ("the first day of the record", ("2 3", "4 3"), [], {"before": 7}),
    ("the first week of the record", ("6 3", "8 3"), [], {"before": 3}),
    ("before the record", ("10 2", "12 2"), [], {"before": 7}),
    ("in the silence", ("1 8", "5 8"), [], {"before": 7, "after": 7}),
    ("3 days after a break", ("18 9", "18 9"), [], {"before": 4}),
    ("4 days before a break", ("26 6", "26 6"), [], {"after": 3}),
    ("5 days before the next time of the same", FLU, [("18 11", "19 11")], {"after": 2}),
]


def made(first, others, said="Flu"):
    return spell(*first), [spell(*o, id=n, said=said) for n, o in enumerate(others, 2)]


@pytest.mark.parametrize("first, others, stretches", [c[1:] for c in CUTS], ids=[c[0] for c in CUTS])
def test_the_days_of_each_spell(first, others, stretches):
    own, others = made(first, others)
    cut = around.cut(own, others, RECORD, TODAY)
    assert {name: (s.first, s.last) for name, s in cut.stretches.items()} == {
        name: (day(a), day(b)) for name, (a, b) in stretches.items()}
    assert (cut.why, cut.short) == (None, {})
    sides = [s.days for name, s in cut.stretches.items() if name != "during"]
    assert sides[0] == sides[1] >= 7
    assert around.cut(own, [own, *reversed(others)], RECORD[::-1], TODAY) == cut  # no order, and itself among them


@pytest.mark.parametrize("first, others, short", [c[1:] for c in NONE], ids=[c[0] for c in NONE])
def test_no_comparison_says_which_side_is_short(first, others, short):
    own, others = made(first, others)
    cut = around.cut(own, others, RECORD, TODAY)
    assert (cut.stretches, cut.beside) == ({}, ())
    assert (cut.why, cut.short) == (("ahead", {}) if short is None else ("short", short))


def test_every_spell_of_one_time_gives_the_same_cut():
    three = [spell("8 11", "10 11", "Flu"), spell("10 11", "11 11", "flu ", 2), spell("12 11", "12 11", "FLU", 3)]
    cuts = [around.cut(s, three, RECORD, TODAY) for s in three]
    assert cuts[0] == cuts[1] == cuts[2]
    assert (cuts[0].time.said, cuts[0].time.first, cuts[0].time.last, cuts[0].time.ids) == ("Flu", day("8 11"), day("12 11"), (1, 2, 3))
    assert [t.said for t in around.times([*three, spell("8 11", "12 11", "Cold"), spell("8 11", "12 11", source="program")])] == [
        "Cold", "Flu", "Flu"]


def test_a_person_names_another_number_of_days():
    cut = around.cut(spell(*FLU), [], RECORD, TODAY, 10)
    assert [(s.first, s.last) for s in cut.stretches.values()] == [
        (day("29 10"), day("7 11")), (day("8 11"), day("12 11")), (day("13 11"), day("22 11"))]
    assert around.cut(spell("1 11", "1 11"), [], RECORD, TODAY, 90).stretches["before"].first == day("15 9")  # the break: 47 days
    assert around.cut(spell(*FLU), [], RECORD, TODAY, 5).short == {"before": 2, "after": 2}


def test_a_thing_never_logged_and_a_break_of_its_own():
    assert around.cut(spell(*FLU), [], [], TODAY).short == {"before": 7, "after": 7}
    monthly = [date(2026, m, 1) for m in range(1, 13)]  # 31 days apart is no break when that is the usual gap
    assert around.cut(spell(*FLU), [], monthly, TODAY).stretches["before"].days == 28
    # Silent since the day before it, up to today: the record broke off, and none of those days are after it.
    assert around.cut(spell(*FLU), [], each("1 10", "7 11"), TODAY).short == {"after": 7}


def test_a_day_ahead_in_the_record_is_not_read():
    assert around.cut(spell("15 12", None), [], RECORD + each("21 12", "31 12"), TODAY).short == {"since": 1}


def beside(first, *others):
    return [(b.time.said, b.inside, b.same, b.throughout) for b in around.cut(spell(*first), others, RECORD, TODAY).beside]


def test_another_event_in_the_same_days_is_named_and_takes_no_day():
    trip = spell("10 11", "14 11", "Lisbon", 2)
    assert around.cut(spell(*FLU), [trip], RECORD, TODAY).stretches == around.cut(spell(*FLU), [], RECORD, TODAY).stretches
    assert beside(FLU, trip) == [("Lisbon", ("during", "after"), False, False)]
    assert beside(FLU, spell(*FLU, "Lisbon", 2)) == [("Lisbon", ("during",), True, False)]
    assert beside(("1 11", None), spell("1 11", None, "Nights", 2)) == [("Nights", ("since",), True, False)]


def test_what_changed_is_named_first_and_what_is_outside_is_not_named():
    held = [spell("1 9", "31 12", "Build", 2, "program"), spell("7 11", "7 11", "Race", 3), spell("1 10", "15 10", "2,000 kcal", 4, "targets"),
            spell("16 10", None, "2,200 kcal", 5, "targets"), spell("1 10", "10 10", "Trip", 6), spell("11 12", "12 12", "Meet", 7),
            spell("1 1 2027", None, "Cut", 8)]
    assert beside(FLU, *held) == [
        ("2,200 kcal", ("before", "during", "after"), False, False), ("2,000 kcal", ("before",), False, False),
        ("Race", ("before",), False, False), ("Build", ("before", "during", "after"), False, True)]


def test_a_time_with_no_last_day_is_said_so_and_goes_on_up_to_the_next():
    nights, again = spell("1 10", None, "Nights", 2), spell("20 10", "22 10", "Nights", 3)
    assert beside(FLU, nights) == [("Nights", ("before", "during", "after"), False, True)]
    assert beside(FLU, nights, again) == [("Nights", ("before",), False, False)] * 2
    assert beside(FLU, spell("30 10", None, id=2)) == [("Flu", ("before",), False, False)]  # it may not have been over


def test_the_sentence_that_names_it():
    flu = around.cut(spell("10 11", "14 11", "Lisbon"), [spell(*FLU, id=2)], RECORD, TODAY).beside[0]
    assert around.falls(flu, TODAY) == "Flu, 8 to 12 Nov, falls inside the same days."
    race, nights = around.cut(spell(*FLU), [spell("7 11", "7 11", "Race", 2), spell("9 11", None, "Nights", 3)], RECORD, TODAY).beside[::-1]
    assert around.falls(race, TODAY) == "Race, 7 Nov, falls inside the same days."
    assert around.falls(nights, date(2027, 1, 2)) == "Nights, 9 Nov 2026, no last day said, falls inside the same days."


# ---------------------------------------------------------------- 3f: what may be said

ONCE = ("It has happened once, so the record can not say whether it was this.",
        "Anything else that changed in those days would look the same.")


def told(spells, figures, small=1, today=TODAY):
    return around.told([around.cut(s, spells, figures, today) for s in spells], figures, small)


def test_one_time_gives_its_figures_and_claims_nothing():
    figures = {d: 60 if d < day("8 11") else 66 if d <= day("12 11") else 62 for d in RECORD} | {day("7 11"): 58, day("13 11"): 65}
    del figures[day("20 11")]
    out = told([spell(*FLU)], figures)
    [one] = out.each
    # before: 27 of 60 and one of 58. after: 28 days, one with no figure, 26 of 62 and one of 65.
    assert one.sides == {"before": (28, Fraction(1678, 28)), "during": (5, 66), "after": (27, Fraction(1677, 27))}
    assert (one.last_before, one.first_after) == ((day("7 11"), 58), (day("13 11"), 65))
    assert one.difference == Fraction(1677, 27) - Fraction(1678, 28) and one.over is True
    assert (out.times, out.claim, out.before, out.after, out.left_out, out.words) == (1, None, None, None, (), ONCE)


@pytest.mark.parametrize("small, over", [(2, False), (Fraction(199, 100), True), (None, None)])
def test_over_the_small_change_is_more_than_it(small, over):
    [one] = told([spell(*FLU)], {d: 60 + 2 * (d > day("12 11")) for d in RECORD}, small).each
    assert (one.difference, one.over) == (2, over)


def test_under_5_days_with_a_figure_is_a_count_and_no_average():
    figures = dict.fromkeys(RECORD, 60)
    for gone in each("13 11", "6 12"):
        del figures[gone]  # 24 of the 28 days after: 4 have one
    cut = around.cut(spell(*FLU), [], RECORD, TODAY)
    [one] = around.told([cut], figures, 1).each
    assert (one.sides["after"], one.difference, one.over) == ((4, None), None, None)
    assert one.first_after == (day("7 12"), 60)
    [none] = around.told([cut], {}, 1).each
    assert (none.sides["before"], none.last_before, none.first_after) == ((0, None), None, None)


def test_how_often_it_happened_counts_a_time_once_and_none_that_is_ahead():
    twice = [spell("20 4", "21 4"), spell("22 4", "23 4", id=2), spell("15 12", "16 12", id=3), spell("5 1 2027", None, id=4)]
    out = told(twice, dict.fromkeys(RECORD, 60))
    assert (out.times, len(out.each)) == (2, 1)  # the second has 4 days since, so it has no figures
    assert out.words == ("It has happened twice, so the record can not say whether it was this.", ONCE[1])
    three = told([spell("1 4", "1 4"), spell("1 5", "1 5", id=2), spell("1 11", "1 11", id=3)], dict.fromkeys(RECORD, 60))
    assert three.words[0] == "It has happened 3 times, so the record can not say whether it was this."
    assert told([spell("5 1 2027", None)], {}) == around.Told(0, (), None, None, None, None, (), None, ())


LONG = [date(2025, 1, 1) + timedelta(days=n) for n in range(400)]


def often(times: int, apart: int = 70) -> list[Spell]:
    firsts = [LONG[40 + apart * n] for n in range(times)]
    return [Spell("events", n, f, f + timedelta(days=2), "Flu") for n, f in enumerate(firsts)]


def after_each(spells, low, high):
    """high for the 30 days from each first day on, low on any other, 1 more on every second day."""
    raised = {s.first + timedelta(days=n) for s in spells for n in range(31)}
    return {d: (high if d in raised else low) + n % 2 for n, d in enumerate(LONG)}


@pytest.mark.parametrize("low, high, claim, words", [
    (10, 20, 1, "tends to be higher after"), (20, 10, -1, "tends to be lower after"), (10, 10, 0, "no clear difference")])
def test_from_4_times_on_there_is_a_claim_or_none(low, high, claim, words):
    spells = often(4)
    out = told(spells, after_each(spells, low, high), today=LONG[-1])
    assert (out.times, out.claim, out.words) == (4, claim, (words, "The record does not say why."))
    assert (out.before.days, out.after.days) == (4 * 21, 4 * 28)
    assert round(out.difference) == high - low and out.over is (high != low)
    three = told(spells[:3], after_each(spells, low, high), today=LONG[-1])
    assert (three.claim, three.left_out, three.each[0].sides["before"].days) == (None, (), 28)


def test_the_week_before_each_start_is_in_no_average_and_no_claim():
    spells = often(4)
    late = {s.first - timedelta(days=n) for s in spells for n in range(1, 8)}
    figures = {d: v - 500 * (d in late) for d, v in after_each(spells, 10, 10).items()}
    out = told(spells, figures, today=LONG[-1])
    # Each start is on an even day, so of the 21 days before it that count 11 have 10 and 10 have 11.
    assert set(out.left_out) == late and out.claim == 0 and out.before.average == Fraction(220, 21)
    assert all(one.sides["before"].average > 10 for one in out.each)
    assert out.each[0].last_before == (spells[0].first - timedelta(days=1), figures[spells[0].first - timedelta(days=1)])
    # Times 24 days apart: the week before the next start is after this one too, and is left out of that as well.
    close = told(often(5, 24), dict.fromkeys(LONG, 10), today=LONG[-1])
    assert close.each[0].sides["after"].days == 21 - 7


def test_a_day_between_two_times_counts_once_for_the_nearer():
    """20 days between: 1 to 10 are nearer the time before, 11 to 13 the next, and the 7 left are just before its start."""
    out = told(often(4, 23), {d: n % 2 for n, d in enumerate(LONG)}, today=LONG[-1])
    assert (out.after.days, out.before.days) == (3 * 10 + 20, 13 + 3 * 3)


def test_4_times_with_too_little_to_compare_and_a_thing_with_no_small_change_claim_nothing():
    spells = often(4)
    figures = after_each(spells, 10, 20)
    assert (told(spells, figures, None, LONG[-1]).claim, told(spells, figures, None, LONG[-1]).words) == (None, ())
    last = spells[-1].last + timedelta(days=3)
    out = told(spells, {d: v for d, v in figures.items() if d <= last}, today=last)
    assert (out.times, len(out.each), out.claim, out.words) == (4, 3, None, ())


# ---------------------------------------------------------------- the trial, a small one: 1 scatter is the size of a day's own

def record(r, times, alike, poor=False, step=0.0, apart=(60, 90)):
    size = 70 + apart[1] * times
    wobble, values = r.gauss(0, 1), []
    for _ in range(size):
        wobble = alike * wobble + (1 - alike ** 2) ** .5 * r.gauss(0, 1)
        values.append(wobble)
    spells, at = [], 30 - apart[0]
    for k in range(times):
        choice = range(at + apart[0], at + apart[1] + 1)
        at = min(choice, key=lambda n: sum(values[n - 7:n])) if poor else r.choice(choice)
        spells.append(Spell("events", k, LONG[0] + timedelta(days=at), LONG[0] + timedelta(days=at + 3), "Flu"))
        for n in range(at, min(size, at + 32)):
            values[n] += step
    return spells, {LONG[0] + timedelta(days=n): v for n, v in enumerate(values)}


def claims(count, *sort, small=0, **more):
    r = random.Random(f"{sort} {sorted(more.items())}")
    return [told(*held, small, max(held[1])).claim for held in (record(r, *sort, **more) for _ in range(count))]


def test_no_claim_from_1_2_or_3_times_on_any_record():
    for times in (1, 2, 3):
        for alike in (0, .8):
            assert set(claims(25, times, alike, True) + claims(25, times, alike, step=5.0)) == {None}


@pytest.mark.parametrize("poor", [False, True])
@pytest.mark.parametrize("apart", [(60, 90), (30, 45)])
def test_nothing_going_on_is_seldom_claimed(poor, apart):
    held = [c for times in (4, 6) for alike in (0, .5, .8) for c in claims(50, times, alike, poor, apart=apart)]
    assert None not in held and sum(c != 0 for c in held) / len(held) <= .08


def test_a_true_step_as_large_as_a_day_s_scatter_is_found():
    """At least 60 of 100 with 4 times and 85 with 6, where a day keeps up to half of the day before's scatter. Where it keeps
    0.8 of it the full trial finds fewer, so nothing is pinned for that here."""
    for times, least in ((4, .6), (6, .85)):
        for alike in (0, .5):
            found = claims(100, times, alike, step=1.0, small=.25)
            assert found.count(1) / 100 >= least and -1 not in found


# ---------------------------------------------------------------- the words

def test_no_sentence_gives_a_reason():
    """Rule A4, over every text in the module that is no docstring."""
    tree = ast.parse(inspect.getsource(around))
    docs = {ast.get_docstring(n, clean=False) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef))}
    texts = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value not in docs]
    never = re.compile(r"\b(because|caused?|cost|helped|hurt|due to|effect|thanks to|worked)\b", re.I)
    assert len(texts) > 20 and [t for t in texts if never.search(t)] == []


def test_the_numbers_are_the_contract_s():
    assert (around.LENGTH, around.LEAST, around.LATE, chance.SHOWN, chance.JUDGED, chance.SPELLS) == (28, 7, 7, 5, 10, 4)
