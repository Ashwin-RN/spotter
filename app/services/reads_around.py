"""What a thing was like around a spell, and beside another (contract figures-phase-3: 3f, and of 3g before and after, side by
side, and before the record goes quiet). Readers as those of page_reads: each takes its moment and a Want and gives Reads,
with the sentences, the picture's rows and, where there is too little, what is missing.

asked(by) -> Side | None, as pieces reads a link: which reader, the spells by Spell.ref, the days. READERS has them by name:
    around:event-41, around:event-41:14d    before, during and after one spell; 14 days a side where the person names them
    each:event-41                           every time the same thing happened, together
    beside:program-2026-01-05.event-41      2 or 3 spells, week by week
    level                                   since when a lift, body weight or a tape is level, and what else is of those days
    off, off:14d                            before and after the time off that lasted about so long, or the last there was
    quiet                                   the 4 weeks before each time off against the other days

The spells are the whole record's (spells.compared), whatever period is asked over. Since when a thing is level is as of the
last day asked for: nothing after it is read, and a past one is named where today's answer says now.
Of the private notes only what the person tries is one of them.
The days are cut by app/around.py and judged by app/chance.py. No sentence says why.

What is done on some days (lifting, cardio, climbs) counts 0 on a day without it in a week, Monday to Sunday, that somebody
spoke for (trends.known), and nothing in any other: a day nobody spoke for is not a day of nothing. It is said a week.

A Read's says is the answer: how far one side is from the other, whether that counts or, from 4 times, what may be claimed, and
what the record can not say. The figure of each side, each time by itself and what else was going on are its rest.

groups are the picture's rows, as page_reads has them, each with lines too: [(its name, [(n, number, words, counts)])], for a
drawing on one line of days or weeks. counts: False on a day that is in no average, to be drawn hollow.
    Around a spell n is a day counted from it: -1 is the day before it. In during and since 0 is its first day, and in after 1
    is the day after its last. What is said a week has a mark for each 7 whole days instead, all of them together, at the
    middle one, so that the marks and the average are one kind of figure. Each group has too:
        span     the first and the last n of its stretch, of the longest where there are several
        late     how many of its last days are in no average
        near     the most days from one mark to the next that a line goes over, None for any: a figure of a day nobody spoke for
                 is not known, and how a thing stood between two readings is
        middle   [(n, number)] over several times, their middle one, where over half of their lines go
    Side by side n is a week from its start, or, below 0, before its day, and end is the name of a line in two parts."""
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from datetime import date, timedelta
from fractions import Fraction
from itertools import groupby
from statistics import median
from typing import NamedTuple

from app import around, chance, day_rules, formatting, metrics, pieces, rules
from app.services import areas, compare, context_plan, days, fields, lifts, page_reads, progress, spells, trends
from app.services.spells import Spell

WEEKS_LEAST = 3        # weeks with a figure in each, side by side
WEEKS_MOST = 12        # and no more than these before a day: a page's own period
QUIET_LEAST = 4        # times off before what came before them is looked at
QUIET_DAYS = 28        # the days before each that are
ABOUT = Fraction(3, 2)  # a time off is about as long as they say up to so many times longer, or shorter
NEAR = ("sets", "food", "sleep", "weight")  # what may have moved around the day a thing went level, in the order it is said
CHANGED_MOST = 3       # things that changed around that day, in the answer: every one is in its rest

GONE = "This is not in the record."
NO_LEVEL = "This is looked at for a lift, body weight or a tape."
RATHER_FEW = "Too few days to tell. That takes {} on each side, in {} separate spells."
ONE_EACH = f"No claim is made, since that takes {chance.SPELLS} times on each side."
NO_LEAST = "There is no claim, since Spotter has no least difference that matters for this."

_DAY = timedelta(days=1)


asked = pieces.around_side  # a side of these, as a link writes it


# ================================================================ a thing's figures

class _Thing(NamedTuple):
    """A thing's figures over the whole record. by_day: of the days that count, with a 0 where that is known of what is done.
    logged: those of them that somebody logged. left: those in no average (compare.amounts). every: the days its record is
    of, which says where it breaks off. least: the least change that matters, by a usual figure of a day. weekly: whether it is
    said a week. figure: a day's or an average's words. plain: whether every day has one figure at most to be had, so that a
    count of days is of all there are. stands: whether it is a level, which is there between two readings too."""
    name: str
    head: str
    by_day: Mapping[date, Fraction]
    logged: Mapping[date, Fraction]
    left: Mapping[date, Fraction]
    every: frozenset[date]
    quantity: str
    figure: Callable
    least: Callable
    weekly: bool
    plain: bool
    stands: bool

    def rate(self, average):
        """A day's average as it is said: a week's of what is done."""
        return average * trends.WEEK_DAYS if self.weekly else average

    def said(self, average) -> str:
        return self.figure(self.rate(average)) + (" a week" if self.weekly else " on average")


def _all_told(m) -> Mapping[date, str]:
    """What the person said of the training of every day there is."""
    return fields.kept(m.s, m.user, m.today, ("training said",), lambda: dict(
        days.said(m.s, m.user.id, rules.EARLIEST, m.today, m.today).get(days.TRAINING, {})))


def _spoken(m, own: Mapping[date, object], unsure: Iterable[date], last: date) -> set[date]:
    """The days up to last whose training is known: those of the weeks somebody spoke for. Today is one once it has some, or the
    person said that there is none."""
    trained, told = m.trained, _all_told(m)
    every = [*trained, *told]
    if not every:
        return set()
    weeks = trends.known(trained, told, metrics.week_start(min(every)), last, own=own, unsure=set(unsure))
    open_ = set() if m.today in own or told.get(m.today) in (days.REST, days.MISSED) else {m.today}
    return {a + n * _DAY for a, b in weeks for n in range((b - a).days + 1)} - open_


def _record(m, name: str) -> Iterable[date]:
    """The days a thing's record is of, which say where it breaks off, whatever a lift goes by."""
    if name.startswith("lift:"):
        return compare.days_of(m.s, m.user, name, None, m.today, today=m.today)
    return _thing(m, name).every


def _thing(m, name: str, spans: Iterable[tuple[date, date]] = (), since: date | None = None, last: date | None = None) -> _Thing:
    """spans: the stretches a lift's one measure is chosen by, since days outside them choose nothing. Nothing else has a
    choice, so it is worked out once. since and last: the first and the last day that are read of it, None for all there are."""
    last = last or m.today
    if name.startswith("lift:"):
        return _worked_out(m, name, spans, since, last)
    return fields.kept(m.s, m.user, m.today, ("around", name, since, last), lambda: _worked_out(m, name, (), since, last))


def _worked_out(m, name: str, spans: Iterable[tuple[date, date]], since: date | None, last: date) -> _Thing:
    exercise = m.exercise(name) if name.startswith("lift:") else None
    lift = lifts.by_day(m.lifts_ever(exercise), exercise, since, last, spans) if exercise else None
    if lift:
        logged, left = {day: Fraction(str(value)) for day, value in lift["days"].items()}, {}
        every = {day for day in _record(m, name) if day <= last}
    else:
        logged, left = ({day: Fraction(value) for day, value in some.items()} for some in compare.amounts(
            m.s, m.user, name, since, last, today=m.today))
        every = {*logged, *left}
    head, figure, quantity = page_reads._said_as(m, name, lift)
    piece = pieces.piece(name.partition(":")[0])
    done = pieces.done(piece)
    by_day = _with_none(m, logged, compare.unsure(name, m.trained, m.s, m.user, today=m.today), last) if done else logged
    return _Thing(name, head, by_day, logged, left, frozenset({*every, *by_day}), quantity, figure,
                  lambda usual: _least_a_day(name, usual, lift and lift["measure"], done), done, not lift, piece.daily == "level")


def _least_a_day(name: str, usual, measure: str | None, done: bool) -> Fraction | None:
    """The least change that matters of a figure a day. What is done is said a week, and so is a least that is no part of it."""
    if not done:
        return chance.small(name, usual, measure)
    small = chance.small(name, usual * trends.WEEK_DAYS, measure)
    return None if small is None else small / trends.WEEK_DAYS


def _with_none(m, logged: Mapping[date, Fraction], unsure: Iterable[date], last: date) -> dict[date, Fraction]:
    known = _spoken(m, logged, unsure, last)
    return dict(sorted({**dict.fromkeys(known, Fraction(0)), **logged}.items()))


def _sets(m, exercise: str, since: date, last: date) -> _Thing | None:
    """The sets for the muscles a lift works in full, from a day on, or None for one with no muscle listed."""
    muscles = frozenset(x for x, weight in page_reads._muscle_weights(exercise) if weight == 1)
    if not muscles:
        return None
    logged: dict[date, Fraction] = {}
    for row in areas.sets(m.s, m.user, since, last, today=m.today):
        if n := areas.counted(row, muscles):
            logged[row["day"]] = logged.get(row["day"], Fraction(0)) + n
    by_day = _with_none(m, logged, days.unsure(m.trained), last)
    return _Thing("sets", f"Sets for {formatting.joined(sorted(muscles))}", by_day, logged, {}, frozenset(by_day), "count_avg",
                  lambda value, average=True: page_reads._sets_text(m, value),
                  lambda usual: Fraction(chance.SMALL_SETS, trends.WEEK_DAYS), True, True, False)


def _held(by_day: Mapping[date, Fraction], first: date, last: date) -> dict[date, Fraction]:
    return {day: by_day[day] for n in range((last - first).days + 1) if (day := first + n * _DAY) in by_day}


def _average(values: Iterable[Fraction]) -> Fraction | None:
    held = list(values)
    return sum(held, Fraction(0)) / len(held) if len(held) >= chance.SHOWN else None


class _Sum(NamedTuple):
    """What some days of a thing come to. average: a day's, None where there is none to give. words: the figure by itself.
    text: with the days it rests on."""
    average: Fraction | None
    words: str
    text: str


def _sum(m, thing: _Thing, held: Mapping[date, Fraction], length: int | None) -> _Sum:
    """held: the thing's figures of the days. length: how many days there are, or None where they are not counted. What is done
    is said a week over 7 days or more, and in all over fewer."""
    average = _average(held.values())
    n = formatting.show(len(held), "count")
    of = f"{n} of {page_reads._count(length, 'days')}" if thing.plain and length else page_reads._count(len(held), "days")
    if thing.weekly:
        if not held:
            return _Sum(None, "not known", "nobody spoke for these days")
        total, on = f"{thing.figure(sum(held.values()), False)} in all", f"on the {of} that somebody spoke for"
        if average is None or length is not None and length < trends.WEEK_DAYS:
            return _Sum(None, total, f"{total}, {on}")
        return _Sum(average, thing.said(average), f"{thing.said(average)}, {total}, {on}")
    if not held:
        return _Sum(None, "none", "no figure that counts")
    if average is None:
        return _Sum(None, page_reads.FEW, f"{of} with a figure, {page_reads.FEW}")
    return _Sum(average, thing.said(average), f"{thing.said(average)}, on {of}")


def _apart(m, thing: _Thing, one: Fraction, other: Fraction) -> str:
    """How far one average is from another: 2 bpm higher, 3 sets a week fewer, or nothing when they are the same as said."""
    apart = m.apart(thing.rate(one), thing.rate(other), thing.quantity)
    up, down = ("more", "fewer" if thing.quantity.startswith("count") else "less") if thing.weekly else ("higher", "lower")
    return f"{thing.figure(abs(apart))}{' a week' if thing.weekly else ''} {up if apart > 0 else down}" if apart else ""


def _against(m, thing: _Thing, sides: Iterable[tuple[str, Fraction | None]]) -> str:
    """The first of some sides against each other one, by its words: 2 bpm higher after than before. A side with no average
    is named instead, since nothing can be set against it."""
    sides = list(sides)
    if short := [words for words, average in sides if average is None]:
        return f"too few days {formatting.joined(short)} to compare"
    (words, one), *others = sides
    out = []
    for than, other in others:
        apart = _apart(m, thing, one, other)
        out.append(" ".join(filter(None, (apart or "the same", "" if out else words, "than" if apart else "as", than))))
    return ", and ".join(out)


def _small(m, thing: _Thing, slight: chance.Slight, one: Fraction, other: Fraction, small: Fraction) -> str:
    """That a difference is there and small, as every comparison says it (page_reads._small), a week's of what is done."""
    return page_reads._small(m, slight._replace(size=thing.rate(slight.size)), thing.rate(one), thing.rate(other), thing.rate(small),
                             lambda value: thing.figure(value) + (" a week" if thing.weekly else ""), thing.quantity)


def _counts(thing: _Thing, gaps: list[Fraction], small: Fraction | None) -> list[str]:
    """Whether a difference, or how many of several, is more than the least change that matters."""
    if small is None or not gaps:
        return []
    n = sum(abs(gap) > small for gap in gaps)
    which = f"and {n} of the {len(gaps)} {'is' if n == 1 else 'are'}" if len(gaps) > 1 else (
        "and this is one" if n else "so this is none")
    return [f"A change counts when it is over {thing.figure(thing.rate(small))}{' a week' if thing.weekly else ''}, {which}."]


def _leaves_out(m, thing: _Thing, spans: Iterable[tuple[date, date]]) -> tuple[str, ...]:
    """The days of food that may not be whole, and today while it is not over, of the days that are compared."""
    held = {day for day in thing.left if any(a <= day <= b for a, b in spans)}
    today = m.today in held and thing.name in m._growing
    return page_reads._leaves_out(thing.name, thing.head, len(held) - today, today,
                                  thing.figure(thing.left[m.today], False) if today else None)


# ================================================================ what else was going on

def _reach(times: list[around.Time], today: date) -> list[tuple[around.Time, date]]:
    """Each time with the last day it can be taken to go on to: its last, or, with none said, the day before the next time of
    the same thing, or today. times: around.times'."""
    following: dict[tuple, date] = {}
    out = []
    for time in reversed(times):
        thing = time.thing
        out.append((time, time.last or max(time.known, min(today, following.get(thing, date.max) - _DAY))))
        following[thing] = time.first
    return out[::-1]


def _dates(m, time) -> str:
    """5 to 9 Nov, or from 5 Nov, no last day said."""
    if time.last is None:
        return f"from {m.on(time.first)}, {around.NO_LAST}"
    return formatting.days(time.first, time.last, m.today)


def _when(m, spans: list[tuple[date, date | None]]) -> str:
    """Some times in a sentence, the days of one month together: on 8, 18 and 28 Oct, from 3 to 9 Nov, from 1 Dec. Past
    around.MOST of them the latest, and how many more."""
    out, more = [], len(spans) - around.MOST
    for one_day, some in groupby(sorted(spans, key=lambda x: x[0])[-around.MOST:], key=lambda x: x[0] == x[1]):
        if one_day:
            months = [[first for first, _ in held] for _, held in groupby(some, key=lambda x: (x[0].year, x[0].month))]
            out.append("on " + ", ".join(formatting.joined([*(str(day.day) for day in month[:-1]), m.on(month[-1])])
                                         for month in months))
        else:
            out += [f"from {formatting.days(first, last, m.today) if last else m.on(first)}" for first, last in some]
    return ", ".join(out) + (f" and {page_reads._count(more, 'more times')}" if more > 0 else "")


def _beside_words(m, cuts: Iterable[around.Cut]) -> list[str]:
    """What else has days in the same stretches, each thing once with its dates: all that changed in them in one sentence, then
    what covers the very same days, and what ran all through them, since those change what can be told."""
    held: dict = {}
    for cut in cuts:
        for beside in cut.beside:
            was = held.get(beside.time)
            if was is None or (beside.same, not beside.throughout) > (was.same, not was.throughout):
                held[beside.time] = beside
    kinds: dict[tuple[bool, bool], dict[tuple, list]] = {}
    for time, beside in held.items():
        kinds.setdefault((beside.same, beside.throughout), {}).setdefault(time.thing, []).append(time)

    def named(things: dict[tuple, list]) -> str:
        said = [f"{times[0].said} {_when(m, [(t.first, t.last) for t in times])}" for times in things.values()]
        more = len(said) - around.MOST
        said = said[:around.MOST] + ([page_reads._count(more, "more things")] if more > 0 else [])
        return ", and ".join(filter(None, (", ".join(said[:-1]), said[-1])))
    out = []
    for (same, throughout), things in sorted(kinds.items(), key=lambda kind: kind[0][::-1]):
        one_ = len(things) == 1
        out.append(f"{named(things)} {'covers' if one_ else 'cover'} the very same days, so the record can not tell "
                   f"{'the two' if one_ else 'them'} apart." if same else
                   f"{named(things)} ran all through these days, so nothing of {'it' if one_ else 'them'} changed in them."
                   if throughout else f"Also in those days: {named(things)}.")
    return out


# ================================================================ before, during and after

def _title(m, name: str, what: str) -> str:
    return f"{m.said(name)} around {what}"


def _name(name: str, by: str) -> str:
    return f"{name}~{by}"


def _measure(want) -> str:
    return pieces.link_name(replace(want, by=None))


def _logged_ever(m, name: str) -> bool:
    return m.exercise(name) in m.lifts_ever(m.exercise(name)).sets if name.startswith("lift:") else bool(m.every(name))


def _nothing(m, name: str, by: str, title: str):
    return page_reads._empty(m, _name(name, by), said=title)


class _Around(NamedTuple):
    """One thing and every time of a spell. own: the time that was asked for. cuts: one a time, in order."""
    thing: _Thing
    own: around.Time
    cuts: list[around.Cut]
    told: around.Told
    small: Fraction | None
    late: frozenset[date]

    def counted(self, key: str, day: date) -> bool:
        """Whether a day of a stretch can be in its average: around.told leaves out those just before a start, once there
        can be a claim."""
        return key == around.DURING or day not in self.late


def _around(m, name: str, spell: Spell, length: int, every: list[Spell] | None = None) -> _Around:
    """every: the spells of the record, where some of them are told as one thing (spells.as_one)."""
    every, of = every or spells.compared(m.s, m.user, today=m.today), around.record(_record(m, name), m.today)
    by_ref, times = {(x.source, x.id): x for x in every}, _reach(around.times(every), m.today)

    def cut(time: around.Time) -> around.Cut:
        """around.cut with the spells that reach the days it can take. The others change nothing of it."""
        first, last = time.first - (length + around.LATE) * _DAY, time.known + length * _DAY
        near = [by_ref[t.source, one_] for t, end in times if t.first <= last and end >= first for one_ in t.ids]
        return around.cut(by_ref[time.source, time.ids[0]], near, of, m.today, length, happened)
    own = next(t for t, _ in times if t.source == spell.source and spell.id in t.ids)
    happened = sum(t.thing == own.thing and t.first <= m.today for t, _ in times)
    cuts = [cut(t) for t, _ in times if t.thing == own.thing]
    thing = _thing(m, name, [s for c in cuts for s in c.stretches.values()])
    sides = [v for c in cuts for key, s in c.stretches.items() if key != around.DURING
             for v in _held(thing.by_day, *s).values()]
    small = thing.least(sum(sides, Fraction(0)) / len(sides)) if sides else None
    told = around.told(cuts, thing.by_day, small)
    late = frozenset(c.time.first - n * _DAY for c in cuts if c.why != around.AHEAD for n in range(1, around.LATE + 1)
                     if told.times >= chance.SPELLS)
    return _Around(thing, own, cuts, told, small, late)


def _row(m, thing: _Thing, key: str, said: str, some: _Sum, **more) -> dict:
    """A row of the picture. more: its days, points, lines and middle."""
    return {"key": key, "said": said, "value": None if some.average is None else m.plotted(
        thing.rate(some.average), thing.quantity), "words": some.words, "share": None, "text": some.text, "middle": [], **more}


def _least(m, thing: _Thing, small: Fraction | None) -> float:
    """The least change that matters on the picture's own scale, which is a week's for what is said a week."""
    return float(thing.rate(small or 0)) * m.plotted(1, thing.quantity)


def _later(cut: around.Cut) -> str:
    """The name of the stretch after a time: since, when no last day was said."""
    return [*cut.stretches][-1]


def _numbered(key: str, stretch: around.Stretch, day: date) -> int:
    """A day of a stretch as its place on the one line of days: see groups at the top."""
    return (day - stretch.last).days - 1 if key == around.BEFORE else (day - stretch.first).days + (key == around.AFTER)


def _sevens(key: str, stretch: around.Stretch) -> Iterable[list[date]]:
    """The whole 7 days of a stretch, one after the other away from the spell."""
    days_ = [stretch.first + n * _DAY for n in range(stretch.days)]
    week = trends.WEEK_DAYS
    firsts = range(len(days_) % week, len(days_), week) if key == around.BEFORE else range(0, len(days_) - week + 1, week)
    return (days_[n:n + week] for n in firsts)


def _along(line: list[tuple], near: int | None) -> dict[int, float]:
    """{n: where a line stands}: at its own marks, and between two of them where it goes over any number of days."""
    out = {n: number for n, number, *_ in line}
    if near is None:
        for (a, low, *_), (b, high, *_) in zip(line, line[1:]):
            out |= {n: low + (high - low) * (n - a) / (b - a) for n in range(a + 1, b)}
    return out


def _group(m, held: _Around, key: str, stretches: list[tuple[around.Cut, str]], some: _Sum, days_: int | None = None) -> dict:
    """One stretch of some times, each with its own name for it, as a row of the picture. One time has a dot for each day
    that its average is of. Several have their lines alone, and days_ is how many days theirs is of."""
    thing, lines, own = held.thing, [], []
    near = trends.WEEK_DAYS if thing.weekly else None if thing.stands else 1

    def mark(name: str, stretch: around.Stretch, over: list[date]) -> tuple:
        value = sum(thing.by_day[day] for day in over)
        return (_numbered(key, stretch, over[len(over) // 2]), m.plotted(value, thing.quantity), thing.figure(value, False),
                all(held.counted(name, day) for day in over))
    for cut, name in stretches:
        stretch = cut.stretches[name]
        by_day = _held(thing.by_day, *stretch)
        of = [seven for seven in _sevens(key, stretch) if all(day in by_day for day in seven)] if thing.weekly else [
            [day] for day in by_day]
        lines.append((_dates(m, cut.time), [mark(name, stretch, over) for over in of]))
        own += [day for day in by_day if held.counted(name, day)]
    at: dict[int, list] = {}
    for _, line in lines:
        for n, number in _along(line, near).items():
            at.setdefault(n, []).append(number)
    longest = max(cut.stretches[name].days for cut, name in stretches)
    first = -longest if key == around.BEFORE else int(key == around.AFTER)
    return _row(m, thing, key, key.capitalize(), some, lines=lines, days=len(own) if len(lines) == 1 else days_,
                span=(first, first + longest - 1), late=around.LATE if key == around.BEFORE and held.late else 0, near=near,
                points=None if thing.weekly or len(lines) > 1 else [
                    (day, m.plotted(thing.by_day[day], thing.quantity), thing.figure(thing.by_day[day], False)) for day in own],
                middle=[(n, median(values)) for n, values in sorted(at.items()) if 2 * len(values) > len(lines) > 1])


def _counted(m, held: _Around, key: str, stretches: list[around.Stretch]) -> _Sum:
    """What the days of some stretches that can count come to."""
    every = {day for s in stretches for n in range(s.days) if held.counted(key, day := s.first + n * _DAY)}
    return _sum(m, held.thing, {day: held.thing.by_day[day] for day in every if day in held.thing.by_day}, len(every))


def _claimed(m, held: _Around, gaps: list[Fraction]) -> tuple[list[str], list[str]]:
    """What may be said of all the times, and what stands beside that. Up to 3 times: whether the differences count, and that
    the record can not say. From 4 the words of phase 1, which go by the least change themselves, and of a small one its size."""
    told, times, counts = held.told, f"Over all {held.told.times} times: ", _counts(held.thing, gaps, held.small)
    if told.times < chance.SPELLS:
        can_not_say, *more = told.words
        return [*counts, can_not_say], more
    late = [f"The {around.LATE} days before each start are in no average and no claim, since many a spell begins after a "
            "poor week."] if told.left_out else []
    if told.claim is None:
        return [times + page_reads._lower(NO_LEAST if held.small is None else RATHER_FEW.format(
            chance.JUDGED, chance.SPELLS))], [*counts, *late]
    says, *more = told.words
    if told.slight:
        says = _small(m, held.thing, told.slight, told.after.average, told.before.average, held.small)
    return [f"{times}{'the figure ' if told.claim else ''}{says}.", *more], [*counts, *late]


def _why_none(m, cut: around.Cut) -> list[str]:
    """Why a time has no before and after: 'Only 3 days since. It takes 7.'"""
    if cut.why == around.AHEAD:
        away = (cut.time.first - m.today).days
        return [f"It is {page_reads._count(away, 'days')} away, on {m.on(cut.time.first)}, so there is nothing to compare yet."]
    counts = [(side, around.LEAST - lacks) for side, lacks in cut.short.items()]
    said = formatting.joined([f"{page_reads._count(n, 'days')} {side}" for side, n in counts])
    return [f"Only {said}. It takes {around.LEAST}{' each' if len(counts) > 1 else ''}."]


def one(m, want) -> list:
    """Before, during and after one spell, with what the record holds of the other times it happened."""
    side = asked(want.by)
    spell = spells.back(spells.compared(m.s, m.user, today=m.today), side.refs[0])
    return _one(m, _measure(want), want.by, spell, side.days or around.LENGTH)


def _one(m, name: str, by: str, spell: Spell | None, length: int, also: Iterable[str] = ()) -> list:
    """also: sentences on how the spell was found."""
    if spell is None:
        return [page_reads._read(m, _name(name, by), (GONE,), state="empty", said=_title(m, name, "something else"))]
    title = _title(m, name, spell.called)
    if not _logged_ever(m, name):
        return [_nothing(m, name, by, title)]
    held = _around(m, name, spell, length)
    cut, thing = next(c for c in held.cuts if c.time == held.own), held.thing
    head = f"{title}, {_dates(m, held.own)}"
    if not cut.stretches:
        return [page_reads._read(m, _name(name, by), [f"{head}.", *_why_none(m, cut)], said=title, rest=also)]
    [told] = [x for x in held.told.each if x.cut == cut]
    groups, rest = [], [*also]
    for key, stretch in cut.stretches.items():
        some = _counted(m, held, key, [stretch])
        rest.append(f"{key.capitalize()}, {formatting.days(stretch.first, stretch.last, m.today)}: {some.text}.")
        groups.append(_group(m, held, key, [(cut, key)], some))
    before, later = cut.stretches[around.BEFORE], cut.stretches[_later(cut)]
    was, then = (_held(thing.logged, s.first, s.last) for s in (before, later))
    if was and then:
        ends = max(was), min(then)
        rest.append("The last one before was {} on {}, the first one {} {} on {}.".format(
            thing.figure(was[ends[0]], False), m.on(ends[0]), "since" if held.own.last is None else "after",
            thing.figure(then[ends[1]], False), m.on(ends[1])))
    claim, more = _claimed(m, held, [told.difference] if told.difference is not None else [])
    says = [f"{head}: {_against(m, thing, _sides(told))}.", *claim]
    rest += [*more, *_beside_words(m, [cut]), *_leaves_out(m, thing, cut.stretches.values())]
    return [page_reads._read(m, _name(name, by), says, groups=groups, said=title,
                             small=_least(m, thing, held.small), rest=rest)]


def _sides(told: around.Around) -> list[tuple[str, Fraction | None]]:
    """What is set against what of one time: after it, or since, against before."""
    return [(key, told.sides[key].average) for key in (_later(told.cut), around.BEFORE)]


def every_time(m, want) -> list:
    """The same spell each time it happened, or every one of a kind, such as each race whatever it was called: what each was
    like, and over all of them where there are enough."""
    name, side = _measure(want), asked(want.by)
    [ref], every = side.refs, spells.compared(m.s, m.user, today=m.today)
    spell = spells.back(every, ref)
    if spell is None:
        every = spells.as_one(every, ref)
        spell = next((x for x in reversed(every) if x.every == ref), None)
    if spell is None or not _logged_ever(m, name):
        return _one(m, name, want.by, spell, around.LENGTH)
    held = _around(m, name, spell, side.days or around.LENGTH, every)
    thing, told, title = held.thing, held.told, _title(m, name, f"every {spell.called.removeprefix('the ')}")
    ahead = [c for c in held.cuts if c.why == around.AHEAD]
    whole = [x for x in told.each if x.difference is not None]
    short = [c.time for c in held.cuts if c not in ahead and c not in [x.cut for x in whole]]
    left = [f"Too few days to compare: {_when(m, [(t.first, t.last) for t in short])}."] if short else []
    left += [f"Yet to come: {formatting.joined([m.on(c.time.first) for c in ahead])}."] if ahead else []
    some = [x.cut for x in told.each]
    if not some:
        if not told.times:
            return [page_reads._read(m, _name(name, want.by), [f"{title}: it has not happened yet.", *left], said=title)]
        latest = [c for c in held.cuts if c not in ahead][-1]
        return [page_reads._read(m, _name(name, want.by), [
            f"{title}: it has happened {around.OFTEN.get(told.times, f'{told.times} times')}, and none can be compared.",
            *(f"The latest, {_dates(m, latest.time)}: {page_reads._lower(why)}" for why in _why_none(m, latest))],
            said=title, rest=left)]
    rest = [f"{page_reads._upper(_dates(m, x.cut.time))}: {thing.said(b)} before, {thing.said(a)} after."
            for x in whole[-around.MOST:] for a, b in [[average for _, average in _sides(x)]]]
    more = len(whole) - around.MOST
    rest += [f"{page_reads._count(more, 'earlier ones')} not listed."] if more > 0 else []
    rest += left
    later = min(map(_later, some))  # after, where any of them has ended, else since
    kinds = {around.BEFORE: [(c, around.BEFORE) for c in some],
             around.DURING: [(c, around.DURING) for c in some if around.DURING in c.stretches],
             later: [(c, _later(c)) for c in some]}
    groups, sums = [], {around.BEFORE: told.before, around.AFTER: told.after, around.SINCE: told.after}
    for key, have in kinds.items():
        side = sums.get(key)
        all_ = _Sum(None, page_reads._count(len(have), "times"), "") if not side or side.average is None else _Sum(
            side.average, thing.said(side.average), f"{thing.said(side.average)}, on {page_reads._count(side.days, 'days')}")
        rest += [f"Over all of them, {key}: {all_.text}."] if all_.text else []
        groups += [_group(m, held, key, have, all_, side.days if side else None)] if have else []
    # From 4 times they are compared all together, and up to 3 each by itself, the oldest first.
    if told.times >= chance.SPELLS:
        gaps = [told.difference] if told.difference is not None else []
        answer = _against(m, thing, [(later, told.after.average), (around.BEFORE, told.before.average)])
    else:
        gaps = [x.difference for x in whole]
        answer = _against(m, thing, _sides(whole[0] if whole else told.each[-1])) if len(whole) < 2 else (
            f"{later} against before, " + formatting.joined([
                _apart(m, thing, *(average for _, average in _sides(x))) or "the same" for x in whole]))
        answer = f"{len(whole)} of the {told.times} times, {answer}" if 0 < len(whole) < told.times else answer
    claim, more = _claimed(m, held, gaps)
    rest += [*more, *_beside_words(m, reversed(some)), *_leaves_out(m, thing, [s for c in some for s in c.stretches.values()])]
    return [page_reads._read(m, _name(name, want.by), [f"{title}: {answer}.", *claim], groups=groups, said=title,
                             small=_least(m, thing, held.small), rest=rest)]


def off(m, want) -> list:
    """What a time off did: the latest that lasted about as long as they say, or the latest there is. One that goes on now has
    nothing after it, so it is none of them."""
    name, by, length = _measure(want), want.by, asked(want.by).days
    held = [x for x in spells.compared(m.s, m.user, today=m.today) if x.source == "off" and x.last]
    if not held:
        return [page_reads._read(m, _name(name, by), (
            f"There is no stretch of {trends.WEEK_DAYS} days or more, and over twice the usual gap, with no training logged "
            "that has ended.",), said=_title(m, name, "a time off"))]

    def long(x) -> int:
        return (x.last - x.first).days + 1
    fits = [x for x in held if length is None or length / ABOUT <= long(x) <= length * ABOUT]
    if not fits:
        longest = max(held, key=lambda x: (long(x), x.first))
        return [page_reads._read(m, _name(name, by), (
            f"No stretch of about {page_reads._count(length, 'days')} has no training logged. The longest is "
            f"{page_reads._stretch(m, longest.first, longest.last)}.",), said=_title(m, name, "a time off"))]
    also = [f"It is the latest of {page_reads._count(len(fits), 'stretches')}{' about as long' if length else ''}."] if len(fits) > 1 else []
    return _one(m, name, by, fits[-1], around.LENGTH, also)


# ================================================================ side by side

class _Weeks(NamedTuple):
    """The whole weeks of one spell, in order. n: each one's number."""
    time: around.Time
    spans: list[tuple[date, date]]


def _weeks(m, time: around.Time, end: date, since: date) -> _Weeks:
    """From its start to end, or, for a thing of one day, the weeks before that day, as far back as since, the first day the
    thing was logged."""
    if time.last == time.first:
        many = min(WEEKS_MOST, max(0, (time.first - since).days // trends.WEEK_DAYS))
        firsts = [time.first - timedelta(weeks=n) for n in range(many, 0, -1)] if time.first <= m.today else []
    else:
        many = ((min(end, m.today) - time.first).days + 1) // trends.WEEK_DAYS
        firsts = [time.first + timedelta(weeks=n) for n in range(min(many, pieces.MARKS))]
    return _Weeks(time, [(first, first + timedelta(days=trends.WEEK_DAYS - 1)) for first in firsts])


def side_by_side(m, want) -> list:
    """2 or 3 spells by week, as many weeks of each: from the start, or before the day for things of one day."""
    name, by = _measure(want), want.by
    every = spells.compared(m.s, m.user, today=m.today)
    found = [spells.back(every, ref) for ref in asked(by).refs]
    title = f"{m.said(name)} side by side"

    def only(*says: str, state: str = "ready") -> list:
        return [page_reads._read(m, _name(name, by), says, state=state, said=title)]
    if None in found:
        return only(GONE, state="empty")
    if not _logged_ever(m, name):
        return [_nothing(m, name, by, title)]
    reach = dict(_reach(around.times(every), m.today))
    times = list(dict.fromkeys(next(t for t in reach if t.source == x.source and x.id in t.ids) for x in found))
    if len(times) < 2:
        return only(f"{title}: these are one and the same spell.")
    one_day = {t.last == t.first for t in times}
    if len(one_day) > 1:
        return only(f"{title}: one is a day and another goes on for days, so their weeks do not stand side by side.")
    before = one_day == {True}
    logged = _record(m, name)
    held = [_weeks(m, t, reach[t], min(logged)) for t in times]
    called = [f"{w.time.said}, {_from(m, w.time)}" for w in held]

    def fewest(counts: list[int]) -> str:
        short = [(name_, n) for name_, n in zip(called, counts) if n < WEEKS_LEAST]
        return " and ".join(f"{name_}, has {n if at else page_reads._count(n, 'weeks') + ' with a figure'}"
                            for at, (name_, n) in enumerate(short))
    too_few = fewest([sum(any(a + n * _DAY in logged for n in range(trends.WEEK_DAYS)) for a, _ in w.spans) for w in held])
    if not too_few:
        many = min(len(w.spans) for w in held)
        held = [w._replace(spans=w.spans[-many:] if before else w.spans[:many]) for w in held]
        spans = [span for w in held for span in w.spans]
        rows = compare.times(m.s, m.user, name, spans, today=m.today)
        rows = [rows[n * many:(n + 1) * many] for n in range(len(held))]
        too_few = fewest([sum(_week_figure(row) is not None for row in some) for some in rows])
    if too_few:
        return only(f"{title}: {too_few} to set beside the other. It takes {WEEKS_LEAST} in each.")
    thing = _thing(m, name, spans)
    rest = [f"By the {page_reads._count(many, 'weeks')} {'before each' if before else 'from the start of each'}."]
    groups, averages = [], []
    for called_, w, weeks in zip(called, held, rows):
        inside = _held(thing.by_day, w.spans[0][0], w.spans[-1][1]) if not thing.weekly else {
            day: thing.logged.get(day, Fraction(0)) for span, row in zip(w.spans, weeks) if _week_figure(row) is not None
            for day in (span[0] + n * _DAY for n in range(trends.WEEK_DAYS))}  # the days of the weeks that have a figure
        some = _sum(m, thing, inside, many * trends.WEEK_DAYS)
        line = [(n - many if before else n + 1, m.plotted(value, thing.quantity), _week_words(thing, value))
                for n, row in enumerate(weeks) if (value := _week_figure(row)) is not None]
        said = f"{line[0][2]} {_week_name(line[0][0])}, {line[-1][2]} {_week_name(line[-1][0])}"
        text = f"{said}. All {many} weeks: {some.text}"
        rest.append(f"{called_}: {text}.")
        averages.append(some.average)
        groups.append({**_row(m, thing, w.time.ids[0], called_, some, days=len(inside), points=None if thing.weekly else [
            (d, m.plotted(v, thing.quantity), thing.figure(v, False)) for d, v in inside.items()],
            lines=[(called_, [(*mark, True) for mark in line])], end=(w.time.said, _from(m, w.time))), "text": text})
    small = None if None in averages else thing.least(sum(averages) / len(averages))
    # A side is a day and the weeks from it, or before it: a name can be the other's too, and stands beside its line. So two
    # spells of one day are one side, with nothing between them, and that is said.
    sides = {f"{'before' if before else 'from'} {m.on(t.first)}": average for t, average in zip(times, averages)}
    first, *others = sides.values()
    gaps = [] if None in averages else [first - other for other in others]
    named = [[t.said for t in times if t.first == day] for day in dict.fromkeys(t.first for t in times)]
    answers = [_against(m, thing, sides.items())] if others else []
    answers += [f"{formatting.joined(some)} have the same weeks, {on}, so the record can not tell them apart"
                for on, some in zip(sides, named) if len(some) > 1]
    answer, *shared = answers
    rest = [*(f"{text}." for text in shared), *rest, *_leaves_out(m, thing, [(w.spans[0][0], w.spans[-1][1]) for w in held])]
    return [page_reads._read(m, _name(name, by), [f"{title}: {answer}.", *_counts(thing, gaps, small), ONE_EACH],
                             groups=groups, said=title, small=_least(m, thing, small), rest=rest)]


def _from(m, time: around.Time) -> str:
    return f"{'on' if time.last == time.first else 'from'} {m.on(time.first)}"


def _week_name(n: int) -> str:
    return f"in week {n}" if n > 0 else f"{page_reads._count(-n, 'weeks')} before"


def _week_figure(row: Mapping) -> Fraction | None:
    """compare.times' figure of one week: what was done in it, or an average of its days."""
    return row["average"] if row["average"] is not None else row["total"] if row["known"] or row["total"] else None


def _week_words(thing: _Thing, value: Fraction) -> str:
    return thing.figure(value, not thing.weekly)


# ================================================================ why it is level

BASIS = {"up": "lift", "down": "cardio_best"}  # metrics.goal_now_series' kinds, for a lift whose best is its highest or lowest
STOOD = {"lift": ", its best of 28 days,", "cardio_best": ", its best of 28 days,", "bodyweight": ", its 7-day average,",
         "measurement": ""}


def _spells_then(m) -> list[Spell]:
    """The spells begun by the last day asked for, each with no last day yet where that came after it."""
    held = spells.compared(m.s, m.user, today=m.today)
    return [x._replace(last=x.last if x.last and x.last <= m.last else None) for x in held if x.first <= m.last] if m.past else held


def _stood(m, name: str) -> tuple[_Thing, str, list[tuple[date, float]]]:
    """(the thing, the kind of goal it would be, how it stood on each day it was logged since its record last broke off)."""
    thing = _thing(m, name, last=m.last)
    run = day_rules.current_run(thing.logged, m.last)
    points = [(day, float(thing.logged[day])) for day in run]
    if name.startswith("lift:"):
        kind = BASIS[lifts.by_day(m.lifts_ever(m.exercise(name)), m.exercise(name), None, m.last)["better"]]
    else:
        kind = "bodyweight" if name == "weight" else "measurement"
    return thing, kind, metrics.goal_now_series(kind, points, m.last, run[0]) if run else []


def _goes_on(stood: list[tuple[date, float]], today: date, days_: int, small: Fraction) -> tuple[int, Fraction, Fraction] | None:
    """(so many days, what a thing moved in the last of them, and in as many before) of one that moves on as it did: the same
    way, at least half as far, and by more than its small change over both. None: it does not. days_: how long it has kept
    within its small change, which a slow thing does for weeks without a stop."""
    days_ = max(days_, around.LENGTH)
    at = [next((Fraction(str(value)) for day, value in reversed(stood) if day <= today - n * days_ * _DAY), None) for n in range(3)]
    if None in at:
        return None
    late, early = at[0] - at[1], at[1] - at[2]
    return (days_, late, early) if late * early > 0 and 2 * abs(late) >= abs(early) and abs(late + early) > small else None


class _Still(NamedTuple):
    """How a thing stands still, or does not. says: that, in a sentence or two. rest: its figures. since: the day it is level
    from, None for one that is not. cut: the days before and after that day, None where nothing is set beside them. thing: it.
    now: its latest figure in words."""
    says: tuple[str, ...]
    rest: tuple[str, ...] = ()
    since: date | None = None
    cut: around.Cut | None = None
    thing: _Thing | None = None
    now: str = ""


def _still(m, name: str) -> _Still:
    """The one judgement of it, of a thing by itself and of each lift in turn."""
    thing, kind, stood = _stood(m, name)
    has, now_, by = ("had", f"on {m.on(m.last)}", f" by {m.on(m.last)}") if m.past else ("has", "now", "")
    if not stood:
        return _Still((f"{m.said(name)}: none logged since {m.on(max(thing.every))}, so nothing can be said of it {now_}." if thing.logged
                       else f"{m.said(name)}: no figure to go by{f", up to {m.on(m.last)}" if m.past else ""}.",))
    now = Fraction(str(stood[-1][1]))
    small = thing.least(now) or Fraction(0)
    low = high = now
    since, was = stood[-1][0], None
    for day, value in reversed(stood):
        value = Fraction(str(value))
        low, high = min(low, value), max(high, value)
        if high - low > small:
            was = day, value
            break
        since = day
    # Weight is judged by its average and told by what the scale said on those days: the average is nobody's weight.
    own = thing.logged if kind == "bodyweight" else {d: Fraction(str(v)) for d, v in stood}
    held, last = [own[d] for d, _ in stood if d >= since], own[stood[-1][0]]
    head, least = f"{thing.head}{STOOD[kind]}", f" by more than {thing.figure(small)}" if small else ""
    if since == stood[-1][0]:
        moved = f"{thing.figure(last)} that day" if kind == "bodyweight" else f"from {thing.figure(was[1])} to {thing.figure(now)}" if was else ""
        return _Still((f"{head} moved{least} as late as {m.on(since)}, its latest figure{by}: {moved}." if was else
                       f"{head} {has} a figure on {m.on(since)} alone{by} since its record last began, "
                       "so nothing can be said of it standing still.", around.NOT_WHY))
    apart = (m.last - since).days
    n, on = page_reads._count(apart, "days"), _goes_on(stood, m.last, apart, small)
    answer = f"{head} {has} not moved{least} since {m.on(since)}, {n} {f'before {m.on(m.last)}' if m.past else 'ago'}."
    rest = [f"In that time {thing.figure(min(held))} at the lowest, {thing.figure(max(held))} at the highest, "
            f"{thing.figure(last)} {now_}.",
            f"It stood at {thing.figure(own[was[0]])} on {m.on(was[0])}, before that." if was else
            "That is as far back as its entries go without a break."]
    cut = around.cut(Spell("level", 0, since, None, "", ""), _spells_then(m), thing.every, m.last)
    if not cut.stretches:
        return _Still((answer, *_why_none(m, cut)), (*rest, around.NOT_WHY), since)
    if on:
        many, *moves = on
        late, early = (f"{'up' if x > 0 else 'down'} {thing.figure(abs(x))}" for x in moves)
        span = page_reads._count(many, "days")
        return _Still((f"{head} {has} not stalled: {late} in the {f'{span} to {m.on(m.last)}' if m.past else f'last {span}'}, {early} in the "
                       f"{formatting.show(many, 'count')} before.",), (answer, *rest), thing=thing)
    return _Still((answer,), tuple(rest), since, cut, thing, thing.figure(last))


def level(m, want) -> list:
    """Since when a thing is level, and what else is of the days around that: what changed, what did not, and which days
    nobody spoke for. It gives no reason. The answer names what changed, and the rest has the figures of it. One that goes on
    as it did is not said to be level, nor is one with a single figure, or whose latest figure is a move."""
    name, by = _measure(want), want.by
    if name in pieces.READY:
        return _every_lift(m, want)
    title = f"{m.said(name)}, since when it is level"
    piece = pieces.piece(name.partition(":")[0])
    if piece.daily == "level" and piece.ahead and not _logged_ever(m, name):
        return [_nothing(m, name, by, title)]
    held = _still(m, name) if piece.daily == "level" and piece.ahead else _Still((NO_LEVEL,))
    says, rest = (held.says, held.rest) if held.cut is None else _beside(m, name, held)
    more = _before_advice(m, m.exercise(name)) if want.name == "lift" and not m.page else ()
    return [page_reads._read(m, _name(name, by), says, said=title, rest=[*rest, *more]),
            *(half for half in [held.thing and page_reads._half(m, name)] if half)]


def _every_lift(m, want) -> list:
    """The same for each lift logged: those that are level for long enough to be looked at, the longest first, then the others."""
    names = [m.lift(exercise) for exercise in sorted(m.history.sets)]
    title = "Every lift, since when it is level"
    on = m.on(m.last)
    if not names:
        none = f"No lift was logged by {on}." if m.past and m.whole_history.sets else pieces.NOTHING
        return [page_reads._read(m, _name(want.name, want.by), (none,), state="empty", said=title)]
    held = {name: _still(m, name) for name in names}
    order = sorted(names, key=lambda name: (held[name].cut is None, held[name].since or m.today))
    still = [name for name in order if held[name].cut]
    lead = (f"{f'By {on}, ' if m.past else ''}{formatting.show(len(still), 'count')} of {page_reads._count(len(names), 'lifts')} "
            f"{'had' if m.past else 'has' if len(still) == 1 else 'have'} not moved, the longest {m.said(still[0])}, since "
            f"{m.on(held[still[0]].since)}." if still else f"None of {page_reads._count(len(names), 'lifts')} "
            f"{f'was at a standstill on {on}' if m.past else 'is at a standstill'}.")
    return [page_reads._read(m, _name(want.name, want.by), (lead,), said=title, rest=[
        *(held[name].says[0] for name in order), around.NOT_WHY])]


def _before_advice(m, exercise: str) -> list[str]:
    """What to go through before advice on a lift that has stopped, as get_progress' review has it: how much of the program was
    done, how often it was trained, body weight and food of the same weeks, the one question to ask, and the limit."""
    if m.past:
        return []
    out, plan = [], context_plan.compare_plan(m.s, m.user, exercise, m.today)
    if plan:
        first, last = (date.fromisoformat(plan[end]) for end in ("start", "end"))
        out += [f"The program planned it on {page_reads._count(plan['planned'], 'days')}, {formatting.days(first, last, m.today)}, "
                f"and it was logged on {formatting.show(plan['days_with_lift'], 'count')} of them.", plan["basis"]]
    else:
        out.append("No day of a program that is running had it.")
    history = m.lifts_then(exercise)
    trained = [on for on, _, _ in history.sets.get(exercise, ())]
    recent, before = (sum(first <= on <= last for on in trained) for first, last in _twelve_weeks(m.today))
    out.append(f"It was trained on {page_reads._count(recent, 'days')} of the last 12 weeks" + (
        f", and on {formatting.show(before, 'count')} of the 12 before." if trained and min(trained) <= _twelve_weeks(m.today)[1][0]
        else "."))
    out.append(progress.same_weeks(m.s, m.user.id, m.today, m.units))
    asleep = any(on >= _twelve_weeks(m.today)[0][0] for on in m.every("sleep"))
    question = progress.plateau_question(exercise, history["logged"].get(exercise, 0), "sleep", asleep)
    return [*filter(None, out), *([f"Ask first: {question}"] if question else []), progress.PLATEAU_LIMIT,
            "How to go through it with them: guide, topic plateau."]


def _twelve_weeks(today: date) -> tuple[tuple[date, date], tuple[date, date]]:
    """The last 12 weeks, and the 12 before, as metrics.how_moved has them."""
    first = today - (metrics.TWELVE_WEEKS_DAYS - 1) * _DAY
    return (first, today), (first - metrics.TWELVE_WEEKS_DAYS * _DAY, first - _DAY)


def _beside(m, name: str, held: _Still) -> tuple[list[str], list[str]]:
    """What is of the days around the one a thing is level from: (its answer, the rest)."""
    cut, rest = held.cut, list(held.rest)
    before, after = cut.stretches.values()
    rest.append(f"Before is {formatting.days(*before, m.today)}, since is {formatting.days(*after, m.today)}.")
    changed, through = ([b for b in cut.beside if b.throughout is on] for on in (False, True))
    moved, still, silent = [], [], []
    for thing_ in _nearby(m, name, metrics.week_start(before.first)):
        inside = [_held(thing_.by_day, *s) for s in (before, after)]
        a, b = (_average(x.values()) for x in inside)
        missing = before.days + after.days - sum(map(len, inside))
        if missing:
            silent.append(f"{page_reads._lower(thing_.head)} on {formatting.show(missing, 'count')}")
        if a is None or b is None:
            continue
        apart = abs(b - a) > (thing_.least((a + b) / 2) or 0)
        (moved if apart else still).append((thing_.head, f"{thing_.head}: {thing_.said(a)} before, {thing_.said(b)} since."))
    names = list(dict.fromkeys([*(b.time.said for b in changed), *(page_reads._lower(head) for head, _ in moved)]))
    dated = {b.time.said: f"{b.time.said} {_when(m, [(b.time.first, b.time.last)])}" for b in changed}
    m.level[name] = page_reads.Level(held.now, held.since, tuple(map(page_reads._upper, [*dated.values(), *(text for _, text in moved)][:CHANGED_MOST])))
    more = len(names) - CHANGED_MOST
    named = formatting.joined(names[:CHANGED_MOST] + ([page_reads._count(more, "more things")] if more > 0 else []))
    rest += _beside_words(m, [cut._replace(beside=tuple(changed))])
    rest += [f"Moved by more than its least change that counts: {text}" for _, text in moved]
    rest += _beside_words(m, [cut._replace(beside=tuple(through))])
    rest += [f"Did not move by as much: {text}" for _, text in still]
    rest += [f"Of these {before.days + after.days} days, there is nothing to go by for {formatting.joined(silent)}."] if silent else []
    return [*held.says, f"Changed around that day: {named}." if named else "Spotter sees no change around that day.",
            around.NOT_WHY], rest


def _nearby(m, name: str, since: date) -> list[_Thing]:
    """What is looked at beside a thing that is level, without the thing itself: the sets for what a lift works, then each
    other by its own name. since: as _thing has it."""
    out = []
    for near in NEAR:
        thing = (_sets(m, m.exercise(name), since, m.last) if name.startswith("lift:") else None) if near == "sets" else (
            _thing(m, near, since=since, last=m.last) if near != name else None)
        out += [thing] if thing else []
    return out


# ================================================================ before the record goes quiet

def before_quiet(by_day: Mapping[date, Fraction], held: Iterable[Spell], today: date) -> tuple[dict, dict]:
    """The figures of the 4 weeks before each stretch, and of every other day: the days of the stretches are in neither."""
    held = list(held)
    silent = {x.first + n * _DAY for x in held for n in range(((x.last or today) - x.first).days + 1)}
    late = {x.first - n * _DAY for x in held for n in range(1, QUIET_DAYS + 1)}
    before, others = {}, {}
    for day, value in by_day.items():
        if day not in silent:
            (before if day in late else others)[day] = value
    return before, others


def quiet(m, want) -> list:
    """The 4 weeks before each stretch with no training logged, against every other day but those of the stretches."""
    name, by = _measure(want), want.by
    title = f"{m.said(name)} before the record goes quiet"
    if not _logged_ever(m, name):
        return [_nothing(m, name, by, title)]
    held = [x for x in spells.compared(m.s, m.user, today=m.today) if x.source == "off"]
    listed = [formatting.days(x.first, x.last, m.today) if x.last else f"from {m.on(x.first)} on" for x in held]
    more = len(listed) - around.MOST
    named = formatting.joined(listed[-around.MOST:]) + (f", and {formatting.show(more, 'count')} before those" if more > 0 else "")
    stretches = f"{page_reads._count(len(held), 'stretches')} with no training logged" + (f": {named}" if held else "")
    if len(held) < QUIET_LEAST:
        return [page_reads._read(m, _name(name, by), (f"{title}: it takes {QUIET_LEAST} stretches, and there "
                                                      f"{'is' if len(held) == 1 else 'are'} {stretches}.",), said=title)]
    thing = _thing(m, name)
    sides, rest, groups = before_quiet(thing.by_day, held, m.today), [f"There are {stretches}."], []
    for key, some, label in zip(("before", "others"), sides, (
            f"In the {QUIET_DAYS // trends.WEEK_DAYS} weeks before each", "On the other days")):
        all_ = _sum(m, thing, some, None)
        rest.append(f"{label}: {all_.text}.")
        groups.append(_row(m, thing, key, label, all_, days=len(some), points=None if thing.weekly else [
            (d, m.plotted(v, thing.quantity), thing.figure(v, False)) for d, v in some.items()]))
    a, b = (_average(some.values()) for some in sides)
    against = _against(m, thing, [(f"in the {QUIET_DAYS // trends.WEEK_DAYS} weeks before", a), ("on the other days", b)])
    says, small = [f"{title}: {against}."], None
    if None not in (a, b):
        points = [(day, some is sides[0], value) for some in sides for day, value in some.items()]
        small = thing.least(sum(value for *_, value in points) / len(points))
        rest += _counts(thing, [a - b], small)
        claim = chance.claim(points, small)
        slight = chance.slight(points, small)
        says += [NO_LEAST] if small is None else [RATHER_FEW.format(chance.JUDGED, chance.SPELLS)] if claim is None else [
            f"The figure tends to be {'higher' if claim > 0 else 'lower'} before the record goes quiet." if claim else
            f"There is {_small(m, thing, slight, a, b, small) if slight else chance.NONE}.", around.NOT_WHY]
    rest += _leaves_out(m, thing, [(min(thing.every), m.today)])
    return [page_reads._read(m, _name(name, by), says, groups=groups, said=title,
                             small=_least(m, thing, small), rest=rest)]


# By the names of pieces.ANSWERS.
READERS = {"around": one, "each": every_time, "beside": side_by_side, "level": level, "off": off, "quiet": quiet}
