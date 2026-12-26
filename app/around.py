"""The days before, during and after something that happened, and what may be said of them (contract figures-phase-3, 3e, 3f).

Pure: no database, no clock. A spell is anything with source, id, first, last (None: no last day was said) and said (how it
is said, "Flu"), as services/spells.py makes them. Two spells are times of one thing when they have one source and are said
alike (shapes.key), so said tells one thing from another within its source. A private note is never handed over: it is
only drawn.

times(spells) -> [Time], by first day
    Spells of one thing that overlap or touch are one time.
cut(spell, others, days, today, length=28, happened=None) -> Cut
    others: every other spell held, the spell itself among them or not. Where only those near are handed over, happened is how
    many times the thing has. From chance.SPELLS times on the LATE days just before a start are in no average, and stand
    beside the days of its side: both sides have as many days that count. days: the days that have a figure of the thing, all
    there are and not only those near. A break is a silence longer than day_rules.break_after of them. It is counted without
    the event's own days, so a silence that is only as long as the event is none, and up to today. For many events
    of one thing, record(days, today) sorts them once and stands in for days.
told(cuts, figures, small) -> Told
    cuts: one for each time it happened. figures: {day: figure} of the days that count, as the first of compare.amounts:
    a sum of today that can still grow is not among them. small: chance.small's, the least change that matters."""
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from fractions import Fraction
from typing import NamedTuple

from app import chance, day_rules, shapes

LENGTH = 28  # days before, and after, when the person names no other number
LEAST = 7    # days each before there is a comparison
MOST = 6     # spells named, or marked on one chart, before the rest are a count
LATE = 7     # days just before each start that are in no average and no claim, once there can be one: beside LENGTH, not in it

BEFORE, DURING, AFTER, SINCE = "before", "during", "after", "since"
AHEAD, SHORT = "ahead", "short"  # why there is no stretch: its first day has not come; a side has too few days

NO_LAST = "no last day said"
OFTEN = {1: "once", 2: "twice"}
CAN_NOT_SAY = "It has happened {}, so the record can not say whether it was this."
ANYTHING_ELSE = "Anything else that changed in those days would look the same."
CLAIMS = {1: "tends to be higher after", -1: "tends to be lower after", 0: chance.NONE}
NOT_WHY = "The record does not say why."

_DAY = timedelta(days=1)


class Time(NamedTuple):
    """One time a thing happened. known: the last day anything was said of. ended: whether that was said to be its last."""
    source: str
    said: str
    first: date
    known: date
    ended: bool
    ids: tuple

    @property
    def last(self) -> date | None:
        return self.known if self.ended else None

    @property
    def thing(self) -> tuple[str, str]:
        return self.source, shapes.key(self.said)


class Stretch(NamedTuple):
    first: date
    last: date

    @property
    def days(self) -> int:
        return max(0, (self.last - self.first).days + 1)

    def shared(self, other: "Stretch") -> int:
        return Stretch(max(self.first, other.first), min(self.last, other.last)).days


class Record(NamedTuple):
    """The days that have a figure of a thing, in order and up to today, and the longest gap that is no break among them."""
    days: list[date]
    longest: float


class Beside(NamedTuple):
    """Another time with days in the stretches. inside: the names of those stretches. same: it has the very days of the event,
    so the record can not tell the two apart. throughout: it runs through all of the days compared, and changed in none."""
    time: Time
    inside: tuple[str, ...]
    same: bool
    throughout: bool


class Cut(NamedTuple):
    """stretches: before, during and after, or before and since when no last day was said. Empty when why says why there are
    none. short: how many days each side that is too short lacks. beside: what changed in those days first, the one with the
    most of them before the others, then what ran all through them."""
    time: Time
    stretches: dict[str, Stretch]
    why: str | None = None
    short: Mapping[str, int] = {}
    beside: tuple[Beside, ...] = ()


class Side(NamedTuple):
    """days: how many have a figure and count. average: None under chance.SHOWN of them."""
    days: int
    average: Fraction | None


class Around(NamedTuple):
    """One time. sides: by the name of the stretch. last_before, first_after: (day, figure) in the stretches, or None, the days
    left out of the averages among them. difference: the later average less the one before. over: whether that is more than
    the small change, None when either is not known."""
    cut: Cut
    sides: dict[str, Side]
    last_before: tuple | None
    first_after: tuple | None
    difference: Fraction | None
    over: bool | None


class Told(NamedTuple):
    """times: how often it has happened. each: those that can be compared, in order. before, after, difference, over: over
    all of them, from chance.SPELLS times on, else None. left_out: the days with a figure that are in no average, as they
    are just before a start. claim: chance.claim's, None when nothing can be told. words: what is said after the figures.
    slight: chance.slight's, where the claim is none: its words want its size, which the reader has in the thing's unit."""
    times: int
    each: tuple[Around, ...]
    before: Side | None
    after: Side | None
    difference: Fraction | None
    over: bool | None
    left_out: tuple[date, ...]
    claim: int | None
    words: tuple[str, ...]
    slight: chance.Slight | None = None


def times(spells: Iterable) -> list[Time]:
    each = [Time(s.source, s.said, s.first, s.last or s.first, s.last is not None, (s.id,)) for s in spells]
    held: dict[tuple, list[Time]] = {}
    for new in sorted(each, key=lambda t: (t.first, t.known, str(t.ids))):
        same = held.setdefault(new.thing, [])
        if same and new.first <= same[-1].known + _DAY:
            old = same.pop()
            known, ended = max((old.known, old.ended), (new.known, new.ended))
            new = old._replace(known=known, ended=ended, ids=tuple(dict.fromkeys(old.ids + new.ids)))
        same.append(new)
    return sorted((t for same in held.values() for t in same), key=lambda t: (t.first, t.known, t.thing))


def record(days: Iterable[date], today: date) -> Record:
    held = sorted({d for d in days if d <= today})
    return Record(held, day_rules.break_after(held))


def cut(spell, others: Iterable, days: Iterable[date] | Record, today: date, length: int = LENGTH, happened: int | None = None) -> Cut:
    held, longest = days if isinstance(days, Record) else record(days, today)
    every = times([spell, *others])
    [mine] = times([spell])
    own = next(t for t in every if t.thing == mine.thing and t.first <= mine.first <= t.known)
    if own.first > today:
        return Cut(own, {}, AHEAD)
    later, start = (AFTER, own.known + _DAY) if own.ended else (SINCE, own.first)
    turn = min(own.known, today) if own.ended else own.first
    across = _silent(held, own.first, turn, today, longest)
    again = [t for t in every if t.thing == own.thing and t != own]
    many = (happened or sum(t.thing == own.thing and t.first <= today for t in every)) >= chance.SPELLS
    span, late = timedelta(days=length), timedelta(days=LATE if many else 0)
    before = Stretch(max(own.first - span - late,
                         _unbroken(own.first, reversed(held[:bisect_left(held, own.first)]), longest),
                         *(t.known + _DAY for t in again if t.first < own.first)), own.first - _DAY)
    after = Stretch(start, min(start + span - _DAY,
                               _unbroken(turn, () if across else [*held[bisect_right(held, turn):], today], longest),
                               *(t.first - _DAY for t in again if t.first > own.first)))
    counts = {BEFORE: before.days - late.days, later: after.days}
    short = {name: LEAST - max(n, 0) for name, n in counts.items() if n < LEAST}
    if short:
        return Cut(own, {}, SHORT, short)
    size = timedelta(days=min(counts.values()))
    stretches = {BEFORE: Stretch(own.first - size - late, own.first - _DAY),
                 **({DURING: Stretch(own.first, own.known)} if own.ended else {}),
                 later: Stretch(start, start + size - _DAY)}
    return Cut(own, stretches, beside=_beside(own, stretches, every, today))


def _silent(held: list[date], first: date, turn: date, today: date, longest: float) -> bool:
    """Whether the record breaks off across an event with nothing logged in it, by the days before it and after it together:
    its own days are no part of the silence. What is after it is then on the other side of a break. A silence that is a break
    before the event already is the side before's."""
    last, after = held[:bisect_left(held, first)][-1:], [*held[bisect_left(held, first):], today][0]
    return bool(last) and after > turn and (first - last[0]).days <= longest < (after - last[0]).days - (turn - first).days


def _unbroken(day: date, others: Iterable[date], longest: float) -> date:
    """The furthest of the others, in order away from a day, that no break stands before; the day itself when one does at once."""
    for other in others:
        if abs((other - day).days) > longest:
            break
        day = other
    return day


def _beside(own: Time, stretches: dict[str, Stretch], every: list[Time], today: date) -> tuple[Beside, ...]:
    """A time with no last day said is taken to go on up to the next time of the same thing, or up to today."""
    [first, *_, last], found = stretches.values(), []
    whole = Stretch(first.first, last.last)
    for time in every:
        more = [t.first - _DAY for t in every if t.thing == time.thing and t.first > time.first]
        reach = Stretch(time.first, time.known if time.ended else min([today, *more]))
        inside = tuple(name for name, stretch in stretches.items() if reach.shared(stretch))
        if inside and time != own:
            held = Beside(time, inside, (time.first, time.last) == (own.first, own.last), reach.shared(whole) == whole.days)
            found.append((held.throughout, -reach.shared(whole), held))
    return tuple(held for *_, held in sorted(found, key=lambda f: f[:2]))


def told(cuts: Iterable[Cut], figures: Mapping[date, object], small: float | Fraction | None) -> Told:
    happened = sorted({c.time: c for c in cuts if c.why != AHEAD}.values(), key=lambda c: c.time.first)
    many = len(happened) >= chance.SPELLS
    late = {c.time.first - n * _DAY for c in happened for n in range(1, LATE + 1)} if many else set()
    compared = [c for c in happened if c.stretches]
    each = tuple(_around(c, figures, late, small) for c in compared)
    left_out = {d for c in compared for d in _held(c.stretches[BEFORE], figures) + _held(_later(c), figures) if d in late}
    if not many:
        words = (CAN_NOT_SAY.format(OFTEN.get(len(happened), f"{len(happened)} times")), ANYTHING_ELSE) if happened else ()
        return Told(len(happened), each, None, None, None, None, (), None, words)
    points = [(day, after, Fraction(figures[day])) for day, after in _nearest(compared, figures).items() if day not in late]
    before, after = (_side([v for _, side, v in points if side is on]) for on in (False, True))
    claim = chance.claim(points, small)
    words = () if claim is None else (CLAIMS[claim], NOT_WHY)
    return Told(len(happened), each, before, after, *_differ(before, after, small), tuple(sorted(left_out)), claim, words,
                chance.slight(points, small))


def _later(c: Cut) -> Stretch:
    return c.stretches[AFTER if c.time.ended else SINCE]


def _held(stretch: Stretch, figures: Mapping[date, object]) -> list[date]:
    return [d for d in (stretch.first + n * _DAY for n in range(stretch.days)) if d in figures]


def _side(values: list[Fraction]) -> Side:
    return Side(len(values), sum(values) / len(values) if len(values) >= chance.SHOWN else None)


def _differ(before: Side, after: Side, small) -> tuple[Fraction | None, bool | None]:
    if before.average is None or after.average is None:
        return None, None
    gap = after.average - before.average
    return gap, None if small is None else abs(gap) > small


def _around(c: Cut, figures: Mapping[date, object], late: set[date], small) -> Around:
    sides = {name: _side([Fraction(figures[d]) for d in _held(stretch, figures) if d not in late or name == DURING])
             for name, stretch in c.stretches.items()}
    before, after = _held(c.stretches[BEFORE], figures), _held(_later(c), figures)
    return Around(c, sides, (before[-1], figures[before[-1]]) if before else None, (after[0], figures[after[0]]) if after else None,
                  *_differ(sides[BEFORE], sides[AFTER if c.time.ended else SINCE], small))


def _nearest(compared: list[Cut], figures: Mapping[date, object]) -> dict[date, bool]:
    """{day: whether it is after}. A day can be after one time and before the next. It counts once, for the time it is nearer
    to, and for the one it is after when it is as near to both."""
    found = []
    for c in compared:
        before, after = c.stretches[BEFORE], _later(c)
        found += [(-(before.last - d).days, False, d) for d in _held(before, figures)]
        found += [(-(d - after.first).days, True, d) for d in _held(after, figures)]
    return {day: after for _, after, day in sorted(found)}
