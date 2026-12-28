"""What a person said of a set, a workout, a cardio entry, a climb or a goal beside its numbers: checked, kept, carried
through an edit and said back. Every name, range, unit and word is a row of shapes.DETAILS.

A detail is part of its set or its entry and is kept in it, as a short JSON text (load, dump). One nobody gave is not
there: it is never 0, never "no" and never worked out from another set.

  check(level, sent, entry, where)  what a call sent of one of shapes.LEVELS, as it is kept, or what is wrong with it
  load(text), dump(details)         the kept text and the dict of it
  carried(had, sent)                the details of each set of an edited list, by the one rule of whose they are
  weight_shown(kg)                  a weight as it is told from another: the one rule of when two are the same
  label_key(word)                   what two spellings of one label have in common: the one rule of when two are one
  words(details, units)             "2 reps left, paused"

Pure: no database, no account, no clock."""
import json
from collections import Counter
from collections.abc import Callable, Sequence
from decimal import MAX_EMAX, MIN_EMIN, ROUND_HALF_UP, Context, Decimal, localcontext
from typing import NamedTuple

from app import formatting, rules, shapes
from app.shapes import AMOUNT, CHOICE, FLAG, Detail, Way


# ---------------------------------------------------------------- what is sent

def check(level: str, sent, entry: dict | None = None, where: str = "") -> tuple[dict, dict | None]:
    """({name: value}, None) for the details a call sent of a level, in the rows' order, or ({}, the refusal, with every
    fault in it). A name sent as null, blank or an empty list is None: it clears what was there, and dump leaves it out.
    entry: the entry's own values, in whatever form they came, for a detail that cannot pass one of them (at_most). With
    no number there the detail is kept as it is, and the writer checks it again when the number comes. where: "Set 3", for
    a refusal."""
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
    low, high = (rules.as_sent(float(end)) for end in _ends(row, way))
    span = f"more than {low} and at most {high}" if row.above else f"{low} to {high}"
    step = None if row.step is None else row.step / abs(way.by if way else 1)
    return span + ("" if step is None else ", a whole number" if step == 1 else f", in steps of {rules.as_sent(step)}")


def _ends(row: Detail, way: Way | None) -> tuple[Decimal, Decimal]:
    """The least and the most an amount may be said as. In another way they are the row's own ends turned into it, as they
    are or as they are shown, whichever reaches further, so that what is read back is taken: 20,000 m reads 65,617 ft."""
    ends = [_decimal(row.low), _decimal(row.high)]
    if way is None:
        return ends[0], ends[1]
    with localcontext(_EXACT):
        ends = [(end - _decimal(way.zero)) / _decimal(way.by) for end in ends]
        ends += [_decimal(formatting.rounded(end, row.quantity)) for end in ends]
    return (min(ends) if way.least is None else max(min(ends), _decimal(way.least))), max(ends)


def _takes(level: str) -> str:
    names = [row.name for row in shapes.details_of(level)]
    noun = shapes.LEVELS[level]
    return f"{noun.capitalize()} takes: {', '.join(names)}." if names else f"{noun.capitalize()} takes no details."


def _blank(value) -> bool:
    return value is None or (isinstance(value, list | tuple) and not value) or (isinstance(value, str) and not value.strip())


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


# Every sum on a number sent is done in decimals and in a copy of this, so that a caller's own never changes it.
_EXACT = Context(prec=50, rounding=ROUND_HALF_UP, Emax=MAX_EMAX, Emin=MIN_EMIN)


def _decimal(number) -> Decimal:
    return Decimal(repr(number)) if isinstance(number, float) else Decimal(number)


def _written(value) -> Decimal | None:
    """A number as it was written, each of its places kept, or None for what rules.to_float takes for none."""
    if not isinstance(value, str | int | float) or rules.to_float(value) is None:
        return None
    return _decimal(value.strip() if isinstance(value, str) else value)


def _amount(row: Detail, way: Way | None, value, entry: dict) -> tuple:
    """The number as it is kept. It is judged as it was written: in its range, in its steps or over 0. Only then is it put
    at its places. What passes the row's end by no more than its way of being shown does (_ends) is that end."""
    name, ends = (way or row).name, limits(row, way)
    fix = (way.fix if way else "") or f"Send {name} as a number: {ends}."
    said = _written(value)
    if said is None:
        return None, _wrong(row, value, "is not a number", fix, name)
    low, high = _ends(row, way)
    if not low <= said <= high:
        return None, _wrong(row, value, f"is not in its range, {ends}", fix, name)
    with localcontext(_EXACT) as exact:
        exact.prec += len(said.as_tuple().digits)  # so no place of it is lost
        whole = _decimal(way.zero) + _decimal(way.by) * said if way else said
        kept = _kept(row, whole)
        if row.step is not None and kept % _decimal(row.step):
            return None, _wrong(row, value, f"is not in its steps: {ends}", fix, name)
        most = _written(entry.get(row.at_most)) if row.at_most else None
        over = most is not None and kept > _kept(row, most)
    if row.above and whole <= _decimal(row.low):
        return None, _wrong(row, value, f"is not in its range, {ends}", fix, name)
    if whole and not kept:
        return None, _wrong(row, value, "is over 0 and too small to keep",
                            f"Send {name} as {'more' if row.above else '0 or as more'}.", name)
    if over:
        return None, _wrong(row, value, f"is more than {row.at_most}, {rules.as_sent(entry[row.at_most])}",
                            f"Send {name} as at most {row.at_most}.", name)
    return int(kept) if kept == int(kept) else float(kept), None


def _kept(row: Detail, number: Decimal) -> Decimal:
    """A number between the row's ends, at its places when it has no steps."""
    number = min(max(number, _decimal(row.low)), _decimal(row.high))
    return number if row.step is not None else number.quantize(Decimal(1).scaleb(-row.places))


def _choice(row: Detail, value) -> tuple:
    if isinstance(value, str) and shapes.key(value) in {shapes.key(word) for word in row.nothing}:
        return None, None
    found = shapes.state(row, value)
    return (found.word, None) if found else (None, _not_listed(row, value))


def _not_listed(row: Detail, value) -> dict:
    words = " or ".join(one.word for one in row.states)
    return _wrong(row, value, f"is not {words}", f"Send {row.name} as {words}.")


def label_key(word: str) -> str:
    """Two labels are one when this is the same of both: the one rule of a person's own words (rules.words_key)."""
    return rules.words_key(word)


def _label(row: Detail, value) -> tuple:
    """The person's own words, each spelling as said. Two spellings of one word (label_key) are that word once, as it was
    said last. One word may come as text."""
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
        held[label_key(word)] = word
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
    number is the set_number the caller named, or None, and details are those it named, None for one to clear. A number is
    a whole number from 1. Anything else there, true among it, names no set."""
    lift: int | str
    number: int | None
    weight_kg: float | None
    reps: int | None
    time_s: int | None = None
    distance_m: float | None = None
    details: dict | None = None


class Carried(NamedTuple):
    """details: those of each sent set, in the order sent. gone: the sets taken out that had any, as they stood. was: the
    place each sent set had among the old ones, None for a new one."""
    details: list[dict]
    gone: list[Set]
    was: list[int | None]


# Two weights are shown the same when they read the same in lb, whose step is the widest a weight is shown at: a set read
# as 176.35 lb and sent back so is the set of 80 kg it was, unless there is one nearer to it.
POUNDS = formatting.Units("lb", "km")
NUMBERS = 4  # a set's weight, reps, time and distance: what a set taken out or put in counts as, in numbers changed


def carried(had: Sequence, sent: Sequence) -> Carried:
    """Whose details each set of an edited list has: the one rule, for each lift by itself.

    1. A set sent with its set_number is that set. A number said of two sets names neither.
    2. One with the very same numbers is the same set, then one shown the same, the nearest first: of those as near, first
       those in the same order, then those that moved.
    3. One whose numbers changed is the old set it took the place of, by the fewest changes between the two lists. A set
       that moved counts there as taken out and put in, so one that moved past many does not part them from what they were.
    4. An old set left over is gone, and its details with it. Of old sets with the very same numbers it is the last. A new
       one left over has none.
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
    return Carried([_given({**(old or {}), **(row.details or {})}) for old, row in zip(was, sent)], gone,
                   [source.get(j) for j in range(len(sent))])


def _sources(old: list[Set], new: list[Set]) -> dict[int, int]:
    """{a new set of one lift: the old one it is}, by their places."""
    places, said = _numbered(old), _numbered(new)
    found = {j: places[number] for number, j in said.items() if number in places}
    named = set(found)
    was, now = [_as_shown(row) for row in old], [_as_shown(row) for row in new]
    apart = {(i, j): _apart(old[i], new[j]) for i in range(len(old)) if i not in found.values()
             for j in range(len(new)) if j not in found and was[i] == now[j]}  # the pairs shown the same, in order

    def free(i: int, j: int) -> bool:
        return j not in found and i not in found.values()

    def changes(i: int, j: int) -> int | None:
        return 0 if found.get(j) == i else sum(a != b for a, b in zip(was[i], now[j])) if free(i, j) else None

    def in_order(far: Decimal) -> list[tuple[int, int]]:
        """The pairs in order, when those found so far, and those this far apart, are the same sets."""
        same = set(found.items()) | {(j, i) for (i, j), at in apart.items() if at == far and free(i, j)}
        return _fewest(len(old), len(new), lambda i, j: (j, i) in same, changes)

    while (near := min((far for at, far in apart.items() if free(*at)), default=None)) is not None:
        found |= {j: i for i, j in in_order(near) if free(i, j) and apart.get((i, j)) == near}
        for (i, j), far in apart.items():  # those that moved
            if far == near and free(i, j):
                found[j] = i
    found |= {j: i for i, j in _fewest(len(old), len(new), lambda i, j: False, changes)}  # those that changed
    return _last_left(old, found, named)


def _numbered(rows: list[Set]) -> dict[int, int]:
    """{a set's number: its place}, for each number that one set alone has. A number is a whole number from 1."""
    numbers = [row.number if type(row.number) in (int, float) and row.number >= 1 and row.number.is_integer() else None
               for row in rows]
    times = Counter(numbers)
    return {number: place for place, number in enumerate(numbers) if number is not None and times[number] == 1}


def _last_left(old: list[Set], found: dict[int, int], named: set[int]) -> dict[int, int]:
    """found, with the old sets that have the very same numbers dealt again in their order, so that the last of them is the
    one left over. The sets named by their number stay as they are."""
    settled = {found[j] for j in named}
    alike: dict[tuple, list[int]] = {}
    for i, row in enumerate(old):
        if i not in settled:
            alike.setdefault(row[2:6], []).append(i)
    taken: dict[tuple, list[int]] = {}
    for j in sorted(found.keys() - named):
        taken.setdefault(old[found[j]][2:6], []).append(j)
    return found | {j: i for numbers, places in taken.items() for j, i in zip(places, alike[numbers])}


def weight_shown(kg: float) -> float:
    """A weight as it reads in POUNDS: 80 kg said as 176.4 lb is 80 kg, and either is at the other or more."""
    return formatting.shown_number(kg, "weight_kg", units=POUNDS)


def _as_shown(row: Set) -> tuple:
    """A set's numbers as a person reads them back."""
    return (None if row.weight_kg is None else weight_shown(row.weight_kg), *row[3:6])


def _apart(old: Set, new: Set) -> Decimal:
    """How far the weights of two sets that are shown the same are apart: 0 when their numbers are the very same."""
    return Decimal(0) if old.weight_kg is None else abs(_decimal(old.weight_kg) - _decimal(new.weight_kg))


def _fewest(old: int, new: int, same: Callable, cost: Callable) -> list[tuple[int, int]]:
    """The pairs of places that turn a list of old sets into one of new ones, in order: as many of the same set as can be,
    then by the fewest changes. A set in one list alone counts as all its NUMBERS. Of ways that are alike in both, the
    earliest pairs."""
    most = [[(0, 0)] * (new + 1) for _ in range(old + 1)]  # from here on: (- the same, changes)
    ways: dict[tuple[int, int], int] = {}
    for a in range(old, -1, -1):
        for b in range(new, -1, -1):
            options = []  # (score, which way), the pair first
            if a < old and b < new:
                equal, change = same(a, b), cost(a, b)
                if equal or change is not None:
                    kept, moved = most[a + 1][b + 1]
                    options.append(((kept - equal, moved + (0 if equal else change)), 0))
            if a < old:
                options.append(((most[a + 1][b][0], most[a + 1][b][1] + NUMBERS), 1))
            if b < new:
                options.append(((most[a][b + 1][0], most[a][b + 1][1] + NUMBERS), 2))
            if options:
                most[a][b], ways[a, b] = min(options)
    a = b = 0
    pairs = []
    while (a, b) in ways:
        way = ways[a, b]
        if way == 0:
            pairs.append((a, b))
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
    unit, size = next((one for one in shows if value and value % one[1] == 0), shows[-1])
    number = formatting.show(value / size, row.quantity)
    if 0 < value / size < formatting.STEP[row.quantity]:  # under the step it is shown at: said at its first place
        first = 10.0 ** _decimal(value / size).adjusted()
        number = rules.as_sent(formatting.rounded(value / size, row.quantity, step=first))
    return f"{number} {formatting.counted(number, unit)}".rstrip()
