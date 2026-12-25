"""The rules of details that a review of them asked for (contract figures-phase-2, 2b to 2d and section C), each held for
every kind of set, for 0 to 60 sets, in kg and in lb, and for every row there is. The random ones run from a fixed seed.
No network."""

import json
import random
from collections import Counter
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import (
    calllog, db, details, fitness_store, formatting, lifting, measure_store, rules, services, shapes, weight_store,
)
from app.details import Set, carried, check, words
from app.formatting import KG_KM, LB, Units
from app.services import common
from migrations import details_v1

POUNDS, MILES = Units("lb", "km"), Units("lb", "mi")
AMOUNTS = [(level, row) for row in shapes.DETAILS if row.kept == shapes.AMOUNT for level in row.of]
WAYS = [(level, row, way) for level, row in AMOUNTS for way in row.ways]
ENDS = {"rpe": (7, 10), "climbed_ft": (0, 65_617)}  # of each other way: 10 less 3 reps left to none, and 20,000 m in ft
SIZES = [*range(0, 9), 12, 20, 33, 47, 60]

# ---------------------------------------------------------------- whose details a set has

KINDS = {  # a set's weight, reps, time and distance, of few enough values that many are alike and some 0.01 kg apart
    "weight": lambda pick: (pick.choice([60, 80, 80.01, 80.02, 82.5, 100]), pick.choice([5, 8]), None, None),
    "reps only": lambda pick: (0, pick.randint(5, 9), None, None),
    "time": lambda pick: (pick.choice([0, 20, 20.01]), None, pick.choice([30, 45, 60]), None),
    "distance": lambda pick: (pick.choice([32, 32.01]), None, pick.choice([None, 40]), pick.choice([20.0, 40.0, 40.5])),
}


def in_pounds(numbers):
    """A set as a person reads it in lb and sends it back, kept as a log keeps it."""
    shown = formatting.field(numbers[0], "weight_kg", units=POUNDS)
    return (rules.keep(rules.to_float(rules.converted(shown, LB)), 2), *numbers[1:])


def had(rows):
    return [Set("a lift", n, *row, {"rest_s": n}) for n, row in enumerate(rows, 1)]


def sources(rows, sent, numbers=None):
    """Which old set each sent one is, by its number, or None."""
    found = carried(had(rows), [Set("a lift", None if numbers is None else numbers[j], *row) for j, row in enumerate(sent)])
    whose = [one.get("rest_s") for one in found.details]
    known = [n for n in whose if n is not None]
    assert len(set(known)) == len(known)  # no old set is two
    assert sorted(known + [row.number for row in found.gone]) == list(range(1, len(rows) + 1))  # each is there or gone
    return whose


def shown(numbers):
    return (formatting.field(numbers[0], "weight_kg", units=POUNDS), *numbers[1:])


def judge(rows, sent, whose):
    """What holds of every edit. The very same numbers come first, then those shown the same, and of old sets that are
    alike the last ones are left over."""
    for numbers in set(sent):
        very_same = sum(n is not None and rows[n - 1] == numbers for n, row in zip(whose, sent) if row == numbers)
        assert very_same == min(rows.count(numbers), sent.count(numbers)), (rows, sent, whose)
    old, new = Counter(map(shown, rows)), Counter(map(shown, sent))
    same = Counter(shown(row) for n, row in zip(whose, sent) if n is not None and shown(rows[n - 1]) == shown(row))
    assert same == old & new, (rows, sent, whose)
    for numbers in set(rows):
        alike = [n for n, row in enumerate(rows, 1) if row == numbers]
        used = [n for n in alike if n in whose]
        assert used == alike[:len(used)], (rows, sent, whose)


@pytest.mark.parametrize("unit", ["kg", "lb"])
@pytest.mark.parametrize("kind", KINDS)
def test_the_very_same_numbers_come_first_and_of_equal_sets_the_last_is_left_over(kind, unit):
    pick, moved = random.Random(f"{kind} {unit} 20261225"), 0
    for size in SIZES * 6:
        rows = [KINDS[kind](pick) for _ in range(size)]
        sent = pick.sample(rows, pick.randint(0, size))  # some taken out, the rest in any order
        sent = [in_pounds(row) for row in sent] if unit == "lb" else sent
        for _ in range(pick.randint(0, 2)):
            sent.insert(pick.randint(0, len(sent)), KINDS[kind](pick))  # and some put in, or changed
        whose = sources(rows, sent)
        judge(rows, sent, whose)
        moved += [n for n in whose if n] != sorted(n for n in whose if n)
    assert moved > 20
    assert sources([], []) == [] and sources([], [KINDS[kind](pick)]) == [None]


def test_the_examples_of_the_review():
    assert sources([(80, 5, None, None), (80.01, 5, None, None)], [(80.01, 5, None, None)]) == [2]  # 176.4 lb
    assert sources([(80, 5, None, None)] * 2 + [(90, 5, None, None)], [(90, 5, None, None), (80, 5, None, None)]) == [3, 1]
    assert sources([(80, 5, None, None), (80.01, 5, None, None)],
                   [(80.01, 5, None, None), (80, 5, None, None)]) == [2, 1]  # nearer before in order


@pytest.mark.parametrize("kind", KINDS)
def test_a_set_s_number_is_a_whole_number_from_1_and_anything_else_names_none(kind):
    pick = random.Random(f"{kind} numbers")
    for size in SIZES[1:]:
        rows = [KINDS[kind](pick) for _ in range(size)]
        order = pick.sample(range(1, size + 1), pick.randint(1, size))
        sent = [KINDS[kind](pick) for _ in order]
        assert sources(rows, sent, order) == order  # the number wins over the numbers of the set
        unnamed = sources(rows, sent)
        for nothing in (True, False, 0, -1, 1.5, "1", "", float("nan"), float("inf"), [1], {}, size + 1):
            assert sources(rows, sent, [nothing] * len(sent)) == unnamed, nothing
        named = [True, *([1] if len(sent) > 1 else []), *[None] * (len(sent) - 2)]  # true is no 1, so 1 is said once
        assert len(sent) == 1 or sources(rows, sent, named)[1] == 1


# ---------------------------------------------------------------- a number is judged as it was written

TINY = "0" * 40 + "1"  # far past the places a float holds


def dotted(number) -> str:
    text = f"{Decimal(repr(number)):f}"
    return text if "." in text else text + "."


@pytest.mark.parametrize("level, row", AMOUNTS, ids=lambda x: x if isinstance(x, str) else x.name)
def test_a_number_just_past_an_end_or_a_step_is_refused_as_it_was_written(level, row):
    for name, (low, high) in {row.name: (row.low, row.high), **{way.name: ENDS[way.name] for way in row.ways}}.items():
        past = dotted(float(high)) + TINY
        assert check(level, {name: past})[1]["message"].startswith(f"{name} '"), past
        if low > 0:  # just under it
            under = dotted(float(low - 1)).rstrip("0") + "9" * 40
            assert "not in its range" in check(level, {name: under})[1]["message"]
        if row.step is not None:
            middle = dotted(float(low + (high - low) / 2)) + TINY
            assert "not in its steps" in check(level, {name: middle})[1]["message"], middle
            assert check(level, {name: middle[:-len(TINY)]})[1] is None


def test_a_number_that_only_rounds_to_one_that_is_taken_is_refused():
    for sent in ({"rpe": "6.99999999999999999"}, {"reps_left": "2.5000000000000001"}, {"rpe": "8.5" + TINY}):
        assert check("set", sent)[1]["error"] == "invalid_field", sent


# ---------------------------------------------------------------- an amount held to another

HELD = [(level, row) for level, row in AMOUNTS if row.at_most]


def test_an_amount_is_held_to_another_as_a_number_whatever_form_it_came_in():
    assert HELD
    for level, row in HELD:
        for most in (45, 45.0, "45", " 45 ", "45.00", "+45"):
            assert check(level, {row.name: "45"}, {row.at_most: most}) == ({row.name: 45}, None)
            assert row.at_most in check(level, {row.name: 45.1}, {row.at_most: most})[1]["message"], most
        for none in ({}, None, *({row.at_most: x} for x in (None, "", "an hour", True, [45], {}, float("nan")))):
            assert check(level, {row.name: 46}, none) == ({row.name: 46}, None), none  # nothing to hold it to
        for far in (1e300, "9" * 200, "45." + TINY * 5):
            assert check(level, {row.name: 45}, {row.at_most: far}) == ({row.name: 45}, None), far
        for both in ("45.06", "45.08", "44.95", 0.05):  # never stopped: the two are the same time
            assert check(level, {row.name: both}, {row.at_most: both})[1] is None, both


# ---------------------------------------------------------------- the ends of another way, and what is said is taken back

def said_number(row, value, units):
    text = words({row.name: value}, units)
    return next(part for part in text.replace(",", "").split() if part[0].isdigit())


@pytest.mark.parametrize("level, row, way", WAYS, ids=lambda x: x if isinstance(x, str) else x.name)
def test_the_ends_of_another_way_are_the_row_s_own(level, row, way):
    low, high = ENDS[way.name]
    kept = {check(level, {way.name: end})[0][row.name] for end in ENDS[way.name]}
    assert (row.high in kept or row.low in kept) and all(row.low <= value <= row.high for value in kept)
    assert check(level, {way.name: low - 1})[1] and check(level, {way.name: high + 1})[1]
    assert {way.name for _, _, way in WAYS} == set(ENDS)
    assert not {"low", "high"} & set(way.__dataclass_fields__)  # never written beside the row's
    assert details.limits(row, way).startswith(f"{rules.as_sent(float(low))} to {rules.as_sent(float(high))}")


def test_climbing_is_taken_back_as_it_is_shown_from_end_to_end():
    row = next(row for row in shapes.DETAILS if row.name == "climbed_m")
    pick = random.Random(3048)
    values = [0, 0.01, 0.02, 0.15, 0.3, 0.49, 0.5, 1, 19_999.85, 19_999.99, 20_000]
    for value in values + [round(pick.uniform(0, top), 2) for top in (1, 10, 1_000, 20_000) for _ in range(300)]:
        for name, units in (("climbed_m", KG_KM), ("climbed_ft", MILES)):
            number = said_number(row, value, units)
            assert (float(number) == 0) == (value == 0), (value, number)  # over 0 is never said as 0
            back, err = check("cardio_entry", {name: number})
            assert err is None and words(back, units) == words({"climbed_m": value}, units), (value, name, number, err)


def test_an_amount_over_0_is_never_said_as_0_nor_kept_as_0():
    found, _ = check("cardio_entry", {"climbed_ft": 1})
    assert found == {"climbed_m": 0.3} and words(found) == "0.3 m climbed" and words(found, MILES) == "1 ft climbed"
    assert words({"climbed_m": 0}) == "0 m climbed"
    for level, row in AMOUNTS:
        for value in ("0.5", "0.1", "0.04", "0.004", "0.0000001"):
            kept, err = check(level, {row.name: value}, {})
            assert err or not words(kept).startswith("0 "), (row.name, value, kept)


# ---------------------------------------------------------------- when two labels are one

MARKS = [".", "/", "-", "&", "'", "...", "?", "--", "+", "#"]
SPELLED = [("Blue Pegasus", "blue-pegasus"), ("crimps", "Crimp"), ("chalk & tape", "chalk and tape"), ("seat 4", "Seat  4")]


def test_two_labels_are_one_by_one_rule_wherever_they_are_told_apart():
    said = [*MARKS, *(word for pair in SPELLED for word in pair), "seat 5", "Pegasus"]
    day = date(2026, 12, 25)
    for a in said:
        for b in said:
            one = details.label_key(a) == details.label_key(b)
            assert one == (a == b or (a, b) in SPELLED or (b, a) in SPELLED), (a, b)
            assert len(check("climb", {"climb": [a, b]})[0]["climb"]) == 2 - one
            assert len(lifting.by_label([(day, 5, [a]), (day, 6, [b])])) == 2 - one
            tried = [(day, unfinished(word)) for word in (a, b)]
            assert len(lifting.never_done(tried)[0]) == 2 - one


def unfinished(name):
    return SimpleNamespace(scale="V", grade="V4", attempts=2, completed=False, details={"climb": [name]})


def test_a_set_that_moved_does_not_part_the_ones_that_changed_from_what_they_were():
    """With 3 or more: of 2, one moved and one changed is no fewer changes than one taken out and one put in."""
    for many in (3, 12, 60):
        had = [Set("a", n, 40 + 5 * n, 5, details={"rest_s": n}) for n in range(1, many + 1)]
        sent = [had[-1]._replace(number=None, details=None),
                *(row._replace(number=None, weight_kg=row.weight_kg + 1, details=None) for row in had[:-1])]
        got = carried(had, sent)
        assert ([d.get("rest_s") for d in got.details], got.gone) == ([many, *range(1, many)], []), many


def test_nought_and_an_amount_too_small_are_said_as_they_are():
    assert words({"rest_s": 0}) == "0 s rest"
    kept, wrong = check("cardio_entry", {"moving_min": .04}, {"minutes": 30})
    assert kept == {} and "too small to keep" in wrong["message"] and wrong["fix"] == "Send moving_min as more."
    assert "is not in its range" in check("cardio_entry", {"moving_min": 0})[1]["message"]


@pytest.mark.parametrize("nothing", [None, "", "  ", [], ()])
def test_no_words_at_all_are_nothing_to_keep(nothing):
    assert check("set", {"technique": nothing}) == ({"technique": None}, None)


def test_the_steps_of_another_way_are_the_row_s_own_turned_into_it():
    row = next(one for one in shapes.DETAILS if one.name == "rest_s")
    assert details.limits(row, shapes.Way("rest_min", by=60)).endswith(f"in steps of {rules.as_sent(1 / 60)}")
    assert details.limits(row, shapes.Way("rest_ms", by=.001)) == "0 to 3600000, in steps of 1000"


# ---------------------------------------------------------------- nothing said leaves nothing

def test_a_row_and_a_version_have_the_name_only_when_something_was_said():
    models = {m.__tablename__: m for m in fitness_store.SWITCHED if m.__tablename__ in details_v1.TABLES}
    assert set(models) == set(details_v1.TABLES)
    for model in models.values():
        row = model(user_id=1)
        assert "details" not in common.row_dict(row) and "details" not in common.version_of(row), model
        row.details = '{"effort":7}'
        assert common.row_dict(row)["details"] == common.version_of(row)["details"] == row.details


def test_an_undo_takes_back_what_was_said_first_by_the_edit(make_user):
    entry = services.log_cardio(make_user().id, {"exercise": "Outdoor Run", "minutes": 30}, "web")["id"]
    with db.new_session() as s:
        row = s.get(fitness_store.ActivityCardio, entry)
        before = common.read_version(type(row), SimpleNamespace(before=json.dumps(common.version_of(row))))
        row.details, row.notes = '{"effort":7}', "hard"
        common.put_back(s, row, before)
        assert (row.details, row.notes) == (None, before.get("notes", ""))
        s.rollback()


def test_every_history_row_holds_the_request_that_made_it(make_user):
    uid = make_user().id
    made = {weight_store.history: ("bodyweight", {"kg": 80}, {"kg": 81}, services.log_bodyweight),
            measure_store.history: ("measurement", {"kind": "waist", "value": 84}, {"value": 83}, services.log_measurement)}
    for table, (kind, first, then, log) in made.items():
        entry = log(uid, first, "claude")["id"]
        steps = [lambda: services.edit_entry(uid, kind, entry, then, "web"),
                 lambda: services.restore_entry(uid, kind, entry, "web", undo_edit=True),
                 lambda: services.delete_entry(uid, kind, entry, "web"),
                 lambda: services.restore_entry(uid, kind, entry, "web")]
        ids = [f"{n:016x}" for n in range(1, len(steps) + 1)]
        for request, step in zip(ids, steps):
            held = calllog.REQUEST_ID.set(request)
            try:
                assert "error" not in step()
            finally:
                calllog.REQUEST_ID.reset(held)
        with db.new_session() as s:
            rows = s.execute(select(table.c.action, table.c.request_id).where(table.c.entry_id == entry)
                             .order_by(table.c.revision)).all()
        assert rows == list(zip(["edit", "undo", "delete", "restore"], ids)), kind
