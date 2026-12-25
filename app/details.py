"""What a person said of a set, a workout, a cardio entry, a climb or a goal beside its numbers: checked, kept, carried
through an edit and said back. Every name, range, unit and word is a row of shapes.DETAILS.

A detail is part of its set or its entry and is kept in it, as a short JSON text (load, dump). One nobody gave is not
there: it is never 0, never "no" and never worked out from another set.

  check(level, sent, entry, where)  what a call sent of one of shapes.LEVELS, as it is kept, or what is wrong with it
  load(text), dump(details)         the kept text and the dict of it
  carried(had, sent)                the details of each set of an edited list, by the one rule of whose they are
  words(details, units)             "2 reps left, paused"

Pure: no database, no account, no clock."""
import json
import re
from collections import Counter
from collections.abc import Callable, Sequence
from itertools import pairwise
from typing import NamedTuple

from app import formatting, rules, shapes
from app.shapes import AMOUNT, CHOICE, FLAG, Detail, Way


# ---------------------------------------------------------------- what is sent

def check(level: str, sent, entry: dict | None = None, where: str = "") -> tuple[dict, dict | None]:
    """({name: value}, None) for the details a call sent of a level, in the rows' order, or ({}, the refusal, with every
    fault in it). A name sent as null, blank or an empty list is None: it clears what was there, and dump leaves it out.
    entry: the entry's own values, for a detail that cannot pass one of them (at_most). where: "Set 3", for a refusal."""
    if sent is None:
        return {}, None
    at = f"{where}: " if where else ""
    if not isinstance(sent, dict):
        return {}, rules.error("invalid_field", f"{at}details must be names with their values, not {rules.quote(sent)}.",
                               _takes(level))
    names, found, errors = shapes.detail_names(level), {}, []
    said_as: dict[str, str] = {}  # each detail given a value: the name it was sent by
    for name, value in sent.items():
        row, way = names.get(shapes.key(name), (None, None))
        err = None
        if row is None:
            err = rules.error("invalid_field", f"'{rules.quote(name)}' is not a detail of {shapes.LEVELS[level]}.",
                              _takes(level))
        elif _blank(value):
            found.setdefault(row.name, None)  # a blank beside a value, under another of its names, says nothing
        elif row.name in said_as:
            err = rules.error("invalid_field", f"{said_as[row.name]} and {rules.quote(name)} are one detail: send one.",
                              f"Send {row.name} alone.")
        else:
            said_as[row.name] = rules.quote(name)
            found[row.name], err = _value(row, way, value, entry or {})
        if err:
            errors.append({**err, "message": at + err["message"]})
    if errors:
        return {}, rules.combine(errors)
    return _in_order(found), None


def limits(row: Detail, way: Way | None = None) -> str:
    """What an amount, or a way of saying it, may be: "0 to 10, in steps of 0.5", "more than 0 and at most 600"."""
    low, high = (rules.as_sent(float(end)) for end in ((way or row).low, (way or row).high))
    span = f"more than {low} and at most {high}" if row.above and way is None else f"{low} to {high}"
    return span + ("" if row.step is None else ", a whole number" if row.step == 1 else f", in steps of {row.step}")


def _takes(level: str) -> str:
    names = [row.name for row in shapes.details_of(level)]
    noun = shapes.LEVELS[level]
    return f"{noun.capitalize()} takes: {', '.join(names)}." if names else f"{noun.capitalize()} takes no details."


def _blank(value) -> bool:
    return value is None or value == [] or (isinstance(value, str) and not value.strip())


def _in_order(details: dict) -> dict:
    """The rows' order first, then any name the table no longer has: one content, one text."""
    rows = [row.name for row in shapes.DETAILS]
    return {name: details[name] for name in (*(n for n in rows if n in details), *(n for n in details if n not in rows))}


def _value(row: Detail, way: Way | None, value, entry: dict) -> tuple:
    if row.kept == AMOUNT:
        return _amount(row, way, value, entry)
    if row.kept == FLAG:
        return (value, None) if type(value) is bool else (None, _wrong(row, value, "is not true or false",
                                                                       f"Send {row.name} as true or false."))
    if row.kept == CHOICE:
        return _choice(row, value)
    return _label(row, value)


def _wrong(row: Detail, value, why: str, fix: str, name: str = "") -> dict:
    return rules.error("invalid_field", f"{name or row.name} '{rules.as_sent(value)}' {why}.", fix)


def _amount(row: Detail, way: Way | None, value, entry: dict) -> tuple:
    """The number as it is kept: in its range as it was said and as it is kept, in its steps or at its places."""
    name, ends = (way or row).name, limits(row, way)
    fix = (way.fix if way else "") or f"Send {name} as a number: {ends}."
    said = rules.to_float(value)
    if said is None:
        return None, _wrong(row, value, "is not a number", fix, name)
    kept = way.zero + way.by * said if way else said
    if row.step is None:
        kept = rules.keep(kept, row.places)
    held = kept > row.low if row.above else kept >= row.low
    if not ((way or row).low <= said <= (way or row).high and held and kept <= row.high):
        return None, _wrong(row, value, f"is not in its range, {ends}", fix, name)
    if row.step is not None and kept % row.step:
        return None, _wrong(row, value, f"is not in its steps: {ends}", fix, name)
    most = entry.get(row.at_most) if row.at_most else None
    if most is not None and kept > most:
        return None, _wrong(row, value, f"is more than {row.at_most}, {rules.as_sent(most)}",
                            f"Send {name} as at most {row.at_most}.", name)
    return int(kept) if kept == int(kept) else kept, None


def _choice(row: Detail, value) -> tuple:
    if isinstance(value, str) and shapes.key(value) in {shapes.key(word) for word in row.nothing}:
        return None, None
    found = shapes.state(row, value)
    return (found.word, None) if found else (None, _not_listed(row, value))


def _not_listed(row: Detail, value) -> dict:
    words = " or ".join(one.word for one in row.states)
    return _wrong(row, value, f"is not {words}", f"Send {row.name} as {words}.")


def _label(row: Detail, value) -> tuple:
    """The person's own words, each spelling as said. Two spellings of one word (rules.name_key) are that word once, as
    it was said last. One word may come as text."""
    said = [value] if isinstance(value, str) else value
    if not isinstance(said, list | tuple):
        return None, _wrong(row, value, "is not a list of words", f"Send {row.name} as a list of words.")
    held: dict[str, str] = {}
    for one in said:
        word, err = rules.required_text(" ".join(one.split()) if isinstance(one, str) else one, row.name,
                                        limit=shapes.WORD_MAX)
        if err:
            return None, err
        if row.states:
            found = shapes.state(row, word)
            if found is None:
                return None, _not_listed(row, word)
            word = found.word
        held[rules.name_key(word) or word] = word
    if len(held) > shapes.WORDS:
        return None, _wrong(row, f"{len(held)} words", f"is over {shapes.WORDS}",
                            f"Send at most {shapes.WORDS} words for {row.name}.")
    return list(held.values()), None


# ---------------------------------------------------------------- what is kept

def load(text: str | None) -> dict:
    """The details kept in a column: {} when nobody gave any."""
    return json.loads(text) if text else {}


def _given(details: dict | None) -> dict:
    """What there is of them, in the rows' order: a name set to None is not there."""
    return {name: value for name, value in _in_order(details or {}).items() if value is not None}


def dump(details: dict | None) -> str | None:
    """The details as the column keeps them, None with none: one text for one content, whatever order they came in."""
    kept = _given(details)
    return json.dumps(kept, ensure_ascii=False, separators=(",", ":"), allow_nan=False) if kept else None


# ---------------------------------------------------------------- an edit of the sets

class Set(NamedTuple):
    """A set as an edit compares it, in the order of lifts.number_sets' items, its details after them. In a sent list
    number is the set_number the caller named, or None, and details are those it named, None for one to clear."""
    lift: int | str
    number: int | None
    weight_kg: float | None
    reps: int | None
    time_s: int | None = None
    distance_m: float | None = None
    details: dict | None = None


class Carried(NamedTuple):
    """details: those of each sent set, in the order sent. gone: the sets taken out that had any, as they stood."""
    details: list[dict]
    gone: list[Set]


# Two weights are one within half the step a weight is shown at in lb: a set read as 176.35 lb and sent back so is the
# set of 80 kg it was.
ONE_WEIGHT = 0.025 * formatting.LB + 1e-9
NUMBERS = 4  # a set's weight, reps, time and distance: what a set taken out or put in counts as, in numbers changed


def carried(had: Sequence, sent: Sequence) -> Carried:
    """Whose details each set of an edited list has: the one rule, for each lift by itself.

    1. A set sent with its set_number is that set. A number said of two sets names neither.
    2. One with the same numbers is the same set: first those in the same order, then those that moved.
    3. One whose numbers changed is the old set it took the place of, by the fewest changes between the two lists.
    4. An old set left over is gone, and its details with it. A new one left over has none.
    5. A detail the edit names wins, and None clears it.

    had: the sets as kept, in their order. sent: the whole new list, in its order. Each is a Set, or its items."""
    had, sent = [Set(*row) for row in had], [Set(*row) for row in sent]
    source: dict[int, int] = {}  # a sent set: the old one it is
    for lift in dict.fromkeys(row.lift for row in sent):
        old = [i for i, row in enumerate(had) if row.lift == lift]
        new = [j for j, row in enumerate(sent) if row.lift == lift]
        source |= {new[j]: old[i] for j, i in _sources([had[i] for i in old], [sent[j] for j in new]).items()}
    was = [had[source[j]].details if j in source else None for j in range(len(sent))]
    gone = [row for i, row in enumerate(had) if row.details and i not in source.values()]
    return Carried([_given({**(old or {}), **(row.details or {})}) for old, row in zip(was, sent)], gone)


def _sources(old: list[Set], new: list[Set]) -> dict[int, int]:
    """{a new set of one lift: the old one it is}, by their places."""
    places, said = {row.number: i for i, row in enumerate(old)}, Counter(row.number for row in new)
    named = {j: places[row.number] for j, row in enumerate(new) if row.number in places and said[row.number] == 1}
    settled = set(named.values())

    def same(i: int, j: int) -> bool:
        return named.get(j) == i if j in named or i in settled else _changes(old[i], new[j]) == 0

    def cost(i: int, j: int) -> int | None:
        return None if j in named or i in settled else _changes(old[i], new[j])

    in_order = [(i, j) for i, j in _fewest(range(len(old)), range(len(new)), same, cost) if same(i, j)]
    found = {j: i for i, j in in_order}
    left = [i for i in range(len(old)) if i not in found.values()]
    for j in [j for j in range(len(new)) if j not in found]:  # those that moved
        moved = next((i for i in left if same(i, j)), None)
        if moved is not None:
            found[j] = moved
            left.remove(moved)
    for (i, j), (next_i, next_j) in pairwise([(-1, -1), *in_order, (len(old), len(new))]):  # changed, between two that stand
        found |= {b: a for a, b in _fewest([a for a in left if i < a < next_i],
                                           [b for b in range(j + 1, next_j) if b not in found], same, cost)}
    return found


def _changes(old: Set, new: Set) -> int:
    """How many of a set's numbers differ."""
    a, b = old.weight_kg, new.weight_kg
    weight = a != b if a is None or b is None else abs(a - b) > ONE_WEIGHT
    return weight + (old.reps != new.reps) + (old.time_s != new.time_s) + (old.distance_m != new.distance_m)


def _fewest(old: Sequence[int], new: Sequence[int], same: Callable, cost: Callable) -> list[tuple[int, int]]:
    """The pairs that turn one list into the other in order: as many of the same set as can be, then by the fewest
    changes. A set in one list alone counts as all its NUMBERS. Of lists that are alike in both, the earliest pairs, so
    the last of some equal sets is the one left over."""
    most = [[(0, 0)] * (len(new) + 1) for _ in range(len(old) + 1)]  # from here on: (- the same, changes)
    ways: dict[tuple[int, int], int] = {}
    for a in range(len(old), -1, -1):
        for b in range(len(new), -1, -1):
            options = []  # (score, which way), the pair first
            if a < len(old) and b < len(new):
                equal, change = same(old[a], new[b]), cost(old[a], new[b])
                if equal or change is not None:
                    kept, moved = most[a + 1][b + 1]
                    options.append(((kept - equal, moved + (0 if equal else change)), 0))
            if a < len(old):
                options.append(((most[a + 1][b][0], most[a + 1][b][1] + NUMBERS), 1))
            if b < len(new):
                options.append(((most[a][b + 1][0], most[a][b + 1][1] + NUMBERS), 2))
            if options:
                most[a][b], ways[a, b] = min(options)
    a = b = 0
    pairs = []
    while (a, b) in ways:
        way = ways[a, b]
        if way == 0:
            pairs.append((old[a], new[b]))
        a, b = a + (way != 2), b + (way != 1)
    return pairs


# ---------------------------------------------------------------- what is said

def words(details: dict | None, units: formatting.Units | None = None) -> str:
    """What was said, in the rows' order: "2 reps left, paused". "" with nothing said. units: the person's. A name the
    table no longer has is said by itself with its value."""
    rows = {row.name: row for row in shapes.DETAILS}
    return ", ".join(part for name, value in _given(details).items()
                     for part in (_said(rows[name], value, units) if name in rows else [f"{name} {value}"]))


def _said(row: Detail, value, units) -> list[str]:
    if row.kept == FLAG:
        return [row.says if value else row.says_no]
    if row.kept == AMOUNT:
        return [row.says.format(_in_unit(row, value, units))]
    return [row.says.format(word) for word in ([value] if row.kept == CHOICE else value)]


def _in_unit(row: Detail, value, units) -> str:
    shows = row.miles if row.miles and units is not None and units.distance == "mi" else row.shows
    unit, size = next((one for one in shows if value % one[1] == 0), shows[-1])
    number = formatting.show(value / size, row.quantity)
    return f"{number} {formatting.counted(number, unit)}".rstrip()
