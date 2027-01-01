"""The answers that rest on what a person said of a set or a workout (contract figures-phase-2, 2h and 2i): one workout set by
set, left against right, stronger or closer to failure, reps by rest, the time a workout began, how long workouts take, sets
by reps left, and the next weight.

Each is a reader as page_reads has them: reader(m, want) -> [Read]. m is page_reads' _Moment, one person's record in one open
session. want is a pieces.Want whose by names the answer, with what the person named after a colon:

    inside         lift:bench-press~inside
    left_right     lift:bench-press~left-right
    strength       lift:bench-press~reps-left
    by_rest        lift:bench-press~rest, ~rest:under-90          seconds
    by_start       lift:bench-press~start, ~start:over-18:30      the clock at the place
    start_hours    workouts~start
    length         workouts~length, ~length:45                    minutes to fill
    near_failure   sets~near-failure, ~near-failure:chest
    next_weight    lift:bench-press~next, ~next:8                 the reps aimed for

A reader hands plain sets to the sum in app/lifting.py and says what comes back. _workouts is the one read of the record, as
columns, of the lift or the days that are asked about. "Now" is the last day of the period, so one that ended is read as it
stood then. A detail nobody gave is not known: every answer says for how many it was said, and never takes silence for 0 or
for no. Too few is a Read with the counts in its sentence. Nothing is given a cause. What stands first in
an answer, and what is its rest, is page_reads' rule.

page_reads can not be imported by name here, since it imports the readers: it is asked as they answer."""
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from datetime import date, datetime, time
from fractions import Fraction
from statistics import median
from types import SimpleNamespace
from typing import NamedTuple

from sqlalchemy import select

from app import around, chance, day_rules, details, exercises, formatting, lifting, metrics, pieces, rules, users
from app.fitness_store import ActivitySession as Session, ActivitySet, PlanRoutine
from app.models import Exercise
from app.pieces import Read, Want
from app.services import compare, fields, lifts, page_reads, reads_worked, routines, slips, trends
from app.services.reads_worked import _as_of, _group, _never, _thing

WARM_UPS = "Warm-ups alone."
NO_SIDE = "the sets with no side said"
NO_CAUSE = around.NOT_WHY
BEFORE_IT = {"under": ("before {}", "at {} or later"), "over": ("after {}", "at {} or earlier"),
             "from": ("at {} or later", "before {}"), "upto": ("at {} or earlier", "after {}")}  # the clock, by pieces.WAYS


# ================================================================ the record

class Set(NamedTuple):
    """A set as lifting reads one, and its number in its lift. then: its drops and rest-pauses, which are no sets of their
    own, so what is asked of sets is asked of a set as it began."""
    exercise: str
    weight_kg: float | None
    reps: int | None
    time_s: int | None
    distance_m: float | None
    details: dict
    number: int
    then: tuple = ()

    @property
    def figures(self) -> tuple:
        return self.weight_kg, self.reps, self.time_s, self.distance_m

    @property
    def parts(self) -> tuple:
        """All that was lifted in it: what a best goes by, since a weight lifted was lifted."""
        return self, *self.then


class Workout(NamedTuple):
    """day: the one it counts for. began: the clock at the place, None when no start was said. minutes: how long it took."""
    day: date
    began: time | None
    minutes: float | None
    sets: list[Set]


def _workouts(m, exercise: str | None = None, first: date | None = None) -> list[Workout]:
    """The live workouts up to the period's last day in the one order, with their sets in order: those of one lift with its
    sets alone, or all of them. first: the first day that is read, None for all there is."""
    query = select(Session.id, Session.date, Session.occurred_at, Session.original_time, Session.zone, Session.details,
                   Exercise.name, ActivitySet.weight_kg, ActivitySet.reps, ActivitySet.time_s, ActivitySet.distance_m,
                   ActivitySet.details, ActivitySet.set_number)
    on = (query.join(ActivitySet, ActivitySet.session_id == Session.id).join(Exercise, Exercise.id == ActivitySet.exercise_id)
          .where(Exercise.name == exercise) if exercise is not None else
          query.outerjoin(ActivitySet, ActivitySet.session_id == Session.id)
          .outerjoin(Exercise, Exercise.id == ActivitySet.exercise_id))
    on = on.where(Session.user_id == m.user.id, Session.deleted_at.is_(None), *([Session.date >= first] if first else []),
                  *([Session.date <= m.last] if m.past else []))
    held: dict[int, tuple] = {}
    for at, day, instant, sent, zone, said, name, *figures, of_set, number in m.s.execute(
            on.order_by(Session.id, ActivitySet.id)):
        if at not in held:
            held[at] = metrics.order_key(day, at, m.today), Workout(
                m.counts_for(day), _clock(instant, sent, zone), details.load(said).get("minutes"), [])
        if name is not None:
            held[at][1].sets.append(Set(name, *figures, details.load(of_set), number))
    return [workout._replace(sets=_whole(workout.sets)) for _, workout in sorted(held.values(), key=lambda one: one[0])]


def _whole(rows: list[Set]) -> list[Set]:
    """The rows of a workout as its sets, each with its parts and the number the person is told. With no part among them each
    row is a set, under the number it is kept under (lifting.numbers)."""
    if not any(lifting.goes_on(x.details) for x in rows):
        return rows
    told = lifting.numbers((x.exercise, x.number, x.details) for x in rows)
    return [first._replace(then=tuple(then)) for first, *then in lifting.whole(
        [x._replace(number=n) for x, n in zip(rows, told)])]


def _clock(instant: datetime | None, sent: str | None, zone: str | None) -> time | None:
    """The clock where they trained: the time as it was sent, by its own offset. An offset of 0 is how a moment is written that
    names no place, so that one, like a time with none sent, is read in the entry's zone."""
    if instant is None:
        return None
    said = datetime.fromisoformat(sent) if sent else None
    return (said if said is not None and said.utcoffset() else instant.astimezone(users.zone_for(zone))).time()


# ================================================================ what every one of them says

def _read(want: Want, title: str, says: Iterable[str], rest: Iterable[str] = (), *, groups=None, **more) -> list[Read]:
    """says: in the order they are needed (page_reads._told)."""
    return reads_worked._read(want, title, says, rest, groups=groups, **more)


def _title(m, want: Want) -> str:
    return pieces.answer(want.name, want.by).words.format(m.said(_thing(want)))


def _count(n, many: str) -> str:
    """How many of a thing, a half among them: 4.5 sets."""
    return page_reads._noun(formatting.show(float(n), "count_avg"), many)


def _drawn(want: Want, title: str, says: Iterable[str], rest: Iterable[str], groups, small) -> list[Read]:
    """An answer with rows, on a scale that holds 4 of the least change that matters, in the unit it is drawn in."""
    [read] = _read(want, title, says, rest, groups=groups)
    return [replace(read, small=float(small or 0))]


def _said(what: str, said: lifting.Said, many: str, where: str = "") -> str:
    """For how many of them a thing was said: Reps left said for 12 of 40 sets. where: which ones, after them."""
    if not said.of:
        return ""
    given = formatting.show(float(said.given), "count_avg") if said.given else "none"
    return f"{what} said for {given} of {_count(said.of, many)}{where}."


def _nobody(m, want: Want, title: str, said: str, more: str = "", rest: Iterable[str] = ()) -> list[Read]:
    """The answer where nobody said what it goes by, for none of so many (_said)."""
    return _read(want, title, (f"{title}: {page_reads._lower(said)[:-1]}, {m.dates}.", more), rest)


def _bar(key: str, said: str, value, words: str, text: str) -> dict:
    """A row of the picture that is one figure, and is of no days."""
    return {"key": key, "said": said, "value": value, "words": words, "days": None, "share": None, "text": text}


def _left_out(sets: Iterable[Set]) -> str:
    n = lifting.warm_ups(sets)
    return f"{_count(n, 'warm-ups')} left out." if n else ""


def _asked(m, want: Want) -> tuple[str, str, list[Workout], list[Read] | None]:
    """(the lift, the answer's name, every workout of it, or the answer when there is none)."""
    exercise, title = m.exercise(_thing(want)), _title(m, want)
    found = _workouts(m, exercise) if exercise else []
    if found:
        return exercise, title, found, None
    if m.past and exercise in m.lifts_ever(exercise).sets:
        return exercise, title, [], _read(want, title, (f"{title}: none by {m.on(m.last)}.",))
    return exercise, title, [], _never(m, want, title)


def _within(m, found: list[Workout]) -> list[Workout]:
    return [w for w in found if w.day >= m.start]


def _none(m, want: Want, title: str, found: list[Workout]) -> list[Read]:
    """Nothing in the period, and when the last was."""
    return _read(want, title, (f"{title}: none {m.within}. The last was on {m.on(found[-1].day)}.",))


def _rows(found: Iterable[Workout]) -> list[tuple[date, list[Set]]]:
    """As lifting takes the workouts of a lift."""
    return [(w.day, w.sets) for w in found]


def _measured(m, thing: str, exercise: str, found: list[Workout]) -> tuple[dict, Callable[[Set], float | None]]:
    """What a lift goes by in some workouts, by the rule every line of it is made by (lifts.by_day), and the figure of one set
    in that, None for a set that has none under the same terms."""
    held = lifts.by_day(SimpleNamespace(sets={exercise: [(w.day, w.day, [p.figures for x in w.sets for p in x.parts]) for w in found]}),
                        exercise, None, m.last)
    term, at = lifts.TERMS.get(held["measure"], (None, 0))
    terms = (held["terms"] or {}).get(term)
    kinds = [figure for name, figure in lifts.MEASURED[lifts.best_kind(exercise)] if name == held["measure"]]

    def of(x: Set) -> float | None:
        if term and (x.figures[at] or None) != terms:
            return None
        return next((value for figure in kinds if (value := figure(*x.figures)) is not None), None)
    return held, of


def _claimed(claim: int | None, small, less: str, more: str, many: str, slight: str) -> str:
    """What may be said of two sides, by phase 1's rule. more, less: the whole sentence of either. slight: what is said where
    neither is claimed (page_reads._slight_words)."""
    if small is None:
        return "Two averages and no claim, since Spotter has no least difference that matters for this."
    if claim is None:
        return f"Too few {many} to tell. That takes {chance.JUDGED} on each side, in {chance.SPELLS} separate spells."
    return page_reads._upper(slight) if claim == 0 else f"{more if claim > 0 else less} {NO_CAUSE}"


def _slight(m, cut: lifting.Cut, small, figure: Callable, quantity: str) -> str:
    return page_reads._slight_words(m, cut.slight, cut.two.on.average, cut.two.off.average, small, figure, quantity)


def _dots(m, points: Iterable[tuple[date, bool, float]], figure: Callable, quantity: str) -> dict[bool, list[tuple]]:
    """The dots of two sides, one a day: the average of what a day has on a side. points: (day, on the first side, figure)."""
    held: dict[bool, dict[date, list[float]]] = {True: {}, False: {}}
    for day, first, value in points:
        held[first].setdefault(day, []).append(value)
    return {first: [(day, m.plotted(sum(some) / len(some), quantity), figure(sum(some) / len(some)))
                    for day, some in sorted(by_day.items())] for first, by_day in held.items()}


def _two(m, cut: lifting.Cut, title: str, head: str, words: tuple[str, str], figure: Callable, quantity: str,
         dots: Mapping[bool, list], many: str, claim: str) -> tuple[str, list[str], list[dict]]:
    """(the answer, its rest, the rows of the picture) of lifting's two sides: what may be said of them, and the figure of each
    in the rest, or, with too few for a figure, how many there are of each. head: the name with what the figures are of. words:
    the sides. dots: _dots'. many: what is counted on a side."""
    on, off = cut.two.on, cut.two.off
    enough = None not in (on.average, off.average)
    groups = []
    for key, half, said in (("inside", on, words[0]), ("outside", off, words[1])):
        text = (f"{figure(half.average)} on " if enough else "") + f"{_count(half.count, many)} {said}"
        groups.append(_group(key, page_reads._upper(said), dots[key == "inside"],
                             m.plotted(half.average, quantity) if enough else None,
                             figure(half.average) if enough else f"too few {many}" if half.count else "none", text))
    sides = ", and ".join(g["text"] for g in groups)
    if not enough:
        return f"{title}: {sides}: too few {many} to average, which takes {chance.SHOWN} a side, {m.dates}.", [], groups
    return f"{title}: {page_reads._lower(claim)}", [f"{head}: {sides}, {m.dates}."], groups


# ================================================================ one workout

def _set_words(m, exercise: str, x: Set) -> str:
    """5 reps at 100 kg, 2 reps left, 3 min rest. A set with drops in one line, as every answer has it."""
    if x.then:
        line, said = lifts.set_text([(exercise, *p.figures, p.details) for p in x.parts], m.units)
        return ", ".join(filter(None, (line, said)))
    done = lifts.record_words(exercise, dict(zip(("weight_kg", "reps", "time_s", "distance_m"), x.figures)), m.units)
    return ", ".join(filter(None, (done, details.words(x.details, m.units))))


_QUANTITY = {"weight_kg": "weight_kg", "reps": "reps", "time_s": "seconds", "distance_m": "metres"}


def _figure(m, name: str, value) -> str:
    """One number of a set in words. A weight under 0 is help, and is said as that, as every set of it is."""
    if name == "weight_kg" and value < 0:
        return f"{m.number(-value, _QUANTITY[name])} help"
    return m.number(value, _QUANTITY[name])


def _under(m, x: Set, up: str, change: Iterable[str]) -> tuple[str, ...]:
    """The short lines under a set in the picture, by what they are of: each other number that is not the same in every set,
    the reps left and the rest before it. Blank where nobody said."""
    left, rest = x.details.get("reps_left"), x.details.get("rest_s")
    others = [(name, getattr(x, name)) for name in change if name != up]
    return (*("" if value is None else _figure(m, name, value) for name, value in others),
            "" if left is None else f"{formatting.show(left, 'count_avg')} left",
            "" if rest is None else details.words({"rest_s": rest}))


def inside(m, want: Want) -> list[Read]:
    """The sets of the latest workout of the period that holds the lift, in their order."""
    exercise, title, found, none = _asked(m, want)
    if none:
        return none
    held = _within(m, found)
    if not held:
        return _none(m, want, title, found)
    workout = held[-1]
    sets, that_day = workout.sets, sum(w.day == workout.day for w in held)
    head = f"{title}, {m.on(workout.day)}: {page_reads._count(len(sets), 'sets')}"
    later = f"That day has {page_reads._count(that_day, 'workouts')} with it, and this is the last." if that_day > 1 else ""
    course = lifting.inside(sets)
    if course is None:
        return _read(want, title, (f"{head}, {page_reads._set_words(m, exercise, [(*p.figures, p.details) for x in sets for p in x.parts])}.", later,
                                   f"It takes {lifting.INSIDE} sets to show how a workout went."))
    quantity = _QUANTITY[course.up]
    change = [name for name in lifting.FIGURES if len({getattr(x, name) for x in sets}) > 1]
    same = [_figure(m, name, getattr(sets[0], name)) for name in lifting.FIGURES
            if name not in change and name != course.up and getattr(sets[0], name)]
    groups = [{**_bar(str(x.number), f"Set {x.number}", None if value is None else m.plotted(value, quantity),
                      "none" if value is None else _figure(m, course.up, value), f"set {x.number}: {_set_words(m, exercise, x)}"),
               "under": _under(m, x, course.up, change)} for x, value in zip(sets, course.values)]
    warm = [str(x.number) for x in sets if not lifting.share(x)]
    says = [f"{head}.", later]
    for name in change:
        ends = [value for x in sets if lifting.share(x) and (value := getattr(x, name)) is not None]
        if len(ends) > 1:
            first, last = (_figure(m, name, value) for value in (ends[0], ends[-1]))
            says.append(f"{first} in the first set{' that is no warm-up' if warm else ''}, "
                        f"{'and' if first == last else last} in the last.")
    says.append(f"Every set had {formatting.joined(same)}." if same else "")
    rest = [f"{'Warm-up' if len(warm) == 1 else 'Warm-ups'}: set {formatting.joined(warm)}." if warm else "",
            _said("Reps left", course.reps_left, "sets"), _said("Rest", course.rest_s, "sets")]
    least = {"weight_kg": lifting.PLATES[m.units.weight], "reps": lifting.LEAST_REPS}.get(course.up, 0)
    return _drawn(want, title, says, rest, groups, float(least) * formatting.convert(1, quantity, m.units))


# ================================================================ two sides

def left_right(m, want: Want) -> list[Read]:
    exercise, title, found, none = _asked(m, want)
    if none:
        return none
    thing = _thing(want)
    sided = [w for w in found if any(x.details.get("side") for x in w.sets)]
    lift, of = _measured(m, thing, exercise, sided or found)
    if lift["better"] == "down":
        return _read(want, title, (f"{title}: no figure, since this lift goes by its help, which is no weight lifted.",))
    head, figure, quantity = page_reads._said_as(m, thing, lift)
    two = lifting.left_right(_rows(found), m.last, of)
    span = f"in the {lifting.SIDE_WEEKS} weeks up to {m.on(m.last)}"
    said, sides = _said("A side", two.said, "sets"), (("Left", two.left), ("Right", two.right))
    if two.gap is None:
        return _read(want, title, (
            f"{title}: {page_reads._count(two.left.workouts, 'workouts')} with the left said and "
            f"{formatting.show(two.right.workouts, 'count')} with the right, {span}. It takes {lifting.ENDS} of each.",
            said or f"No sets of it {span}."))
    apart = m.apart(max(two.left.now, two.right.now), min(two.left.now, two.right.now), quantity)
    stronger, weaker = ("left", "right") if two.left.now > two.right.now else ("right", "left")
    share = formatting.show(float(two.gap) * 100, "count_avg")
    says = [f"{title}: the {weaker} is {figure(abs(apart))} under the {stronger}, "
            f"{'about the same' if two.same else f'{share}% less'}." if apart else f"{title}: the two sides are the same.",
            _claimed(two.claim, 1, "The right tends to be stronger.", "The left tends to be stronger.", "workouts",
                     page_reads._slight_words(m, two.slight, two.left.now, two.right.now, lifting.SAME * Fraction(
                         max(two.left.now, two.right.now)), figure, quantity))]
    rest = [f"{head}: left {figure(two.left.now)}, right {figure(two.right.now)}, each the middle of its last "
            f"{lifting.ENDS} workouts, {span}."]
    rest += [f"{name} was {figure(side.start)} in its first {lifting.ENDS} workouts, and is "
             f"{_moved(m, side.start, side.now, figure, quantity, lift['measure'], thing)}."
             for name, side in sides if side.start is not None]
    groups = [_bar(name.lower(), name, m.plotted(side.now, quantity), figure(side.now), f"{name.lower()} {figure(side.now)}")
              for name, side in sides]
    return _read(want, title, (*says, said), rest, groups=groups)


def _moved(m, then: float, now: float, figure: Callable, quantity: str, measure: str, thing: str) -> str:
    """How a figure moved: up 5 kg, or about the same when that is no more than the least change that matters."""
    small, apart = chance.small(thing, then, measure), m.apart(now, then, quantity)
    if not apart or small is not None and abs(Fraction(now) - Fraction(then)) <= small:
        return "about the same now"
    return f"{'up' if apart > 0 else 'down'} {figure(abs(apart))}"


def strength(m, want: Want) -> list[Read]:
    """The estimated max as it is, and with the reps left counted in: whether the lift is stronger, or closer to failure."""
    exercise, title, found, none = _asked(m, want)
    if none:
        return none
    held = _within(m, found)
    if not held:
        return _none(m, want, title, found)
    beside, thing = lifting.strength_beside(_rows(held)), _thing(want)
    if not beside.points:
        return _read(want, title, (f"{title}: this lift has no estimated max {m.within}.",))

    def shown(value) -> str:
        return m.number(value, "estimated_max")

    def line(at: int) -> tuple:
        """A line of the two: the best of each day that has one."""
        by_day: dict[date, float] = {}
        for point in beside.points:
            if point[at] is not None:
                by_day[point[0]] = max(point[at], by_day.get(point[0], point[at]))
        return m.marks(pieces.link_name(want), {day: Fraction(str(value)) for day, value in by_day.items()},
                       lambda value: (m.plotted(value, "estimated_max"), shown(value)), total=False,
                       breaks=day_rules.breaks(w.day for w in found))
    said = _said(f"{lifting.NEAR} reps left or fewer", beside.said, "workouts")
    how = (f"Reps left count as reps done, by the one rule of an estimated max, in sets with {lifting.NEAR} left or fewer and "
           f"{metrics.EPLEY_MAX_REPS} reps or fewer in all.")
    counted_in = line(2)
    series = (("", line(1)), *([("with the reps left counted in", counted_in)] if counted_in else []))
    least = m.plotted(float(chance.small(thing, Fraction(str(median(point[1] for point in beside.points))))), "estimated_max")
    if beside.start is None:
        few = f"{title}: too few workouts to tell, {m.dates}. It takes {lifting.ENDS} with the reps left at each end."
        return _read(want, title, (few, said), (how,), series=series, small=least)
    start, now = beside.start, beside.now

    def course(then: float, last: float) -> str:
        moved = _moved(m, then, last, shown, "estimated_max", "estimated_max", thing)
        return f"{shown(then)}, then {shown(last)}, {moved.removesuffix(' now')}"
    return _read(want, title, (
        f"{title}: the estimated max was {course(start.plain, now.plain)}. With the reps left counted in it was "
        f"{course(start.with_left, now.with_left)}.", said), (
        f"Each is the middle of {lifting.ENDS} workouts: {formatting.days(start.first, start.last, m.today)}, and "
        f"{formatting.days(now.first, now.last, m.today)}.", how), series=series, small=least)


def _keeps(limit: tuple[str, int] | None) -> lifting.Limit | None:
    """A limit of pieces.WAYS as lifting takes one."""
    return limit and (lambda number: compare.WITHIN[limit[0]](number, limit[1]))


def by_rest(m, want: Want) -> list[Read]:
    exercise, title, found, none = _asked(m, want)
    if none:
        return none
    held = _within(m, found)
    if not held:
        return _none(m, want, title, found)
    sets, limit = [(w.day, x) for w in held for x in w.sets], pieces.rest_side(want.by)
    keeps = _keeps(limit)
    cut = lifting.reps_by_rest(sets, keeps)
    if not cut.said.given:
        every = lifting.counted(x for _, x in sets)
        return _nobody(m, want, title, _said("Rest", lifting.Said(0, every), "sets") or WARM_UPS)
    at = m.number(cut.weight_kg, "weight_kg")
    head = f"{m.said(_thing(want))} at {at}, reps by the rest before a set" if cut.weight_kg > 0 else title

    def rest(seconds) -> str:
        return details.words({"rest_s": float(seconds)})
    told = [(day, x, x.details["rest_s"]) for day, x in sets if lifting.share(x) and x.reps is not None
            and x.weight_kg == cut.weight_kg and x.details.get("rest_s") is not None]
    said = _said("Rest", cut.said, "sets", f" at {at}" if cut.weight_kg > 0 else "")
    if limit is None and cut.at is None:
        return _read(want, title, (f"{head}: every set had {rest(told[0][2])}, so there are no two sides, {m.dates}.", said))
    way, seconds = limit or ("from", cut.at)
    words = tuple(f"after {side}" for side in page_reads._sides(way, rest(seconds)))

    def figure(value) -> str:
        return _count(value, "reps")
    first = keeps or (lambda number: number >= cut.at)
    dots = _dots(m, [(day, first(seconds), x.reps) for day, x, seconds in told], figure, "count_avg")
    more, less = (f"Reps tend to be {way} {words[0]}." for way in ("higher", "lower"))
    answer, sides, groups = _two(m, cut, title, head, words, figure, "count_avg", dots, "sets",
                                 _claimed(cut.two.claim, lifting.LEAST_REPS, less, more, "sets",
                                          _slight(m, cut, lifting.LEAST_REPS, figure, "count_avg")))
    return _drawn(want, title, (answer, said), (*sides, _middle_words(cut, [s for *_, s in told], "rest", limit),
                                                _left_out(x for _, x in sets)), groups, lifting.LEAST_REPS)


def _middle_words(cut: lifting.Cut, numbers: list, what: str, limit) -> str:
    """How two sides were told apart where no limit was named, in the words a comparison has for it."""
    if limit:
        return ""
    return f"The two sides are cut at your middle {what}." if sorted(numbers)[len(numbers) // 2] == cut.at else (
        f"Your middle {what} was the lowest there is, so they are cut at the next one up.")


# ================================================================ when a workout began

def _at(hour) -> str:
    """18.5 hours as a clock has them: 18:30."""
    return formatting.clock(float(hour))


def by_start(m, want: Want) -> list[Read]:
    """The best of the lift in each workout by the clock it began at."""
    exercise, title, found, none = _asked(m, want)
    if none:
        return none
    held = _within(m, found)
    if not held:
        return _none(m, want, title, found)
    thing, limit = _thing(want), pieces.start_side(want.by)
    lift, of = _measured(m, thing, exercise, held)
    head, figure, quantity = page_reads._said_as(m, thing, lift)
    best = [(w, max((v for x in w.sets for p in x.parts if (v := of(p)) is not None), default=None)) for w in held]
    figures = [(w, abs(value) if lift["better"] == "down" else value) for w, value in best if value is not None]
    if not figures:
        return _read(want, title, (f"{title}: no figure of it, {m.dates}.",))
    keeps = _keeps(limit)
    small = chance.small(thing, sum(Fraction(str(v)) for _, v in figures) / len(figures), lift["measure"])
    cut = lifting.by_start([(w.day, w.began, v) for w, v in figures], small, keeps and (lambda hour: keeps(hour * 60)))
    said = _said("A start", cut.said, "workouts")
    if not cut.said.given:
        return _nobody(m, want, title, said)
    if limit is None and cut.at is None:
        began = next(w.began for w, _ in figures if w.began is not None)
        return _read(want, title, (f"{title}: every one began at {began:%H:%M}, so there are no two sides, {m.dates}.", said))
    way, at = (limit[0], Fraction(limit[1], 60)) if limit else ("from", cut.at)
    words = tuple(f"begun {side.format(_at(at))}" for side in BEFORE_IT[way])
    told = [(w.day, w.began.hour + Fraction(w.began.minute, 60), v) for w, v in figures if w.began is not None]
    dots = _dots(m, [(day, compare.WITHIN[way](hour, at), v) for day, hour, v in told], figure, quantity)
    of_it = head.removeprefix(f"{m.said(thing)}, ")  # the title has the name
    more, less = (f"{of_it} tends to be {side} in workouts {words[0]}." for side in ("higher", "lower"))
    answer, sides, groups = _two(m, cut, title, head, words, figure, quantity, dots, "workouts",
                                 _claimed(cut.two.claim, small, less, more, "workouts", _slight(m, cut, small, figure, quantity)))
    return _drawn(want, title, (answer, said), (*sides, _middle_words(cut, [hour for _, hour, _ in told], "start", limit)), groups,
                  float(small or 0) * formatting.convert(1, quantity, m.units))


def start_hours(m, want: Want) -> list[Read]:
    title, held, none = _every(m, want)
    if none:
        return none
    hours, count = lifting.starts(w.began for w in held)
    said = _said("A start", count, "workouts")
    if hours is None:
        return _nobody(m, want, title, said, f"It takes {lifting.HOURS} to say anything of the hours.")
    groups = [_bar(str(hour), span, n, page_reads._count(n, "workouts"), f"{span}, {page_reads._count(n, 'workouts')}")
              for hour, n in hours.items() for span in (f"{hour}:00 to {hour}:59",)]
    return _read(want, title, (f"{title}, {m.dates}.", said), groups=groups)


# ================================================================ how long a workout takes

def _every(m, want: Want) -> tuple[str, list[Workout], list[Read] | None]:
    """(the answer's name, every workout of the period, or the answer when there is none)."""
    title, held = _title(m, want), _within(m, _workouts(m, first=m.first))
    if held:
        return title, held, None
    every = m.every(_thing(want))
    return title, [], _read(want, title, (f"{title}: none with sets {m.within}.",)) if every else _never(m, want, title)


def length(m, want: Want) -> list[Read]:
    title, held, none = _every(m, want)
    if none:
        return none
    fill = pieces.length_side(want.by)
    found = lifting.lengths((w.day, w.minutes, w.sets) for w in held)
    said = _said("A length", found.said, "workouts")
    if not found.minutes:
        return _nobody(m, want, title, said)

    def shown(minutes) -> str:
        return m.number(minutes, "minutes")
    values = [minutes for _, minutes in found.minutes]
    day, latest = found.minutes[-1]
    took = (f"{title}: {shown(median(values))} in the middle of {page_reads._count(len(values), 'workouts')}, from "
            f"{shown(min(values))} to {shown(max(values))}, {m.dates}. The latest was {shown(latest)} on {m.on(day)}."
            if len(values) > 1 else f"{title}: {shown(latest)} on {m.on(day)}, the one with a length said, {m.dates}.")
    if found.a_set is None:
        paced = page_reads._count(found.paced, "workouts")
        at_pace = f"There is no pace for a set yet: {paced} with a length and sets that count, and it takes {lifting.PACE}."
    else:
        pace = f"about {shown(found.a_set)} a set, the middle of the last {page_reads._count(found.paced, 'workouts')}"
        at_pace = f"Your pace is {pace}." if fill is None else (
            f"{shown(fill)} is about {page_reads._count(float(found.fits(fill)), 'sets')} at your pace: {pace}.")
    answer, beside = (at_pace, took) if fill else (took, at_pace)
    return _read(want, title, (answer, said), (beside,), series=(("", _marks(m, want, found.minutes, shown)),))


def _marks(m, want: Want, points: list[tuple[date, Fraction]], shown: Callable) -> tuple:
    """A line with a mark for each workout, or, for more of them than a line has marks, the average of each stretch."""
    name, breaks = pieces.link_name(want), day_rules.breaks(day for day in m.every(_thing(want)) if day <= m.last)
    if m.cut(len(points)) is None:
        return m.stood(name, [(day, m.plotted(value, "minutes"), shown(value)) for day, value in points], breaks)
    by_day: dict[date, list[Fraction]] = {}
    for day, value in points:
        by_day.setdefault(day, []).append(value)
    return m.marks(name, {day: sum(some) / len(some) for day, some in by_day.items()},
                   lambda value: (m.plotted(value, "minutes"), shown(value)), total=False, breaks=breaks)


# ================================================================ sets by reps left

def near_failure(m, want: Want) -> list[Read]:
    """Sets a week by muscle: those with 3 reps left or fewer, those with more, and those nobody spoke for."""
    place, (title, held, none) = pieces.near_side(want.by), _every(m, want)
    if none:
        return none
    if place:
        title = f"{title}, {place}"
    of = page_reads.areas.muscles_of(place) if place else frozenset(exercises.MUSCLE_NAMES)
    sets = [(w.day, x) for w in held for x in w.sets if not place or of & dict(page_reads._muscle_weights(x.exercise)).keys()]
    if not sets:
        return _read(want, title, (f"{title}: no sets for it {m.within}.",))
    def counted(some) -> lifting.HardWeeks:
        return lifting.hard_sets(some, lambda lift: dict(page_reads._muscle_weights(lift)))
    found, (known, weeks, days) = counted(sets), _near_weeks(m)
    said, warm = _said("Reps left", found.said, "sets"), _left_out(x for _, x in sets)
    by_muscle: dict[str | None, list[Fraction]] = {}
    spoken_for = {day for day in {day for day, _ in sets} if any(a <= day <= b for a, b in known)}
    for week in counted((day, x) for day, x in sets if day in spoken_for).weeks.values():
        for muscle, hard in week.items():
            by_muscle[muscle] = [a + b for a, b in zip(by_muscle.get(muscle, (0, 0, 0)), hard)]
    if not found.said.given:
        return _nobody(m, want, title, said or WARM_UPS, rest=[warm])

    times = Fraction(trends.WEEK_DAYS, days) if days >= trends.WEEK_DAYS else 1  # under a week there is no figure a week

    def a_week(n) -> str:
        return formatting.show(float(n * times), "count_avg")

    def row(muscle: str, near, far, unsaid) -> dict:
        """What is known of a muscle. With nothing said of any of its sets, no number of those near failure is known: not 0."""
        told = near + far > 0
        more = [f"{a_week(far)} with more left"] * (far > 0) + [f"{a_week(unsaid)} with nothing said"] * (unsaid > 0)
        number = formatting.shown_number(float(near * times), "count_avg")
        return _bar(muscle, muscle.capitalize(), number if told else None, f"{a_week(near)}{' a week' * (days >= trends.WEEK_DAYS)}" if told else "nobody said",
                    f"{muscle} {', '.join([a_week(near)] * told + more)}")
    groups = [row(muscle, *some) for muscle, some in sorted(by_muscle.items(), key=lambda one: (
        -one[1][0], -one[1][1], -one[1][2], one[0] or "")) if muscle in of]
    head = f"{title}{', a week' * (days >= trends.WEEK_DAYS)}, {m.dates}"
    if len(known) < weeks:
        head += f", over the {formatting.show(len(known), 'count')} of {_count(weeks, 'weeks')} that somebody spoke for"
    rest = [f"With {lifting.NEAR} or fewer: {'. '.join(g['text'] for g in groups)}."] if groups else []
    if None in by_muscle:
        rest.append(f"In none of these: {_count(sum(by_muscle[None]), 'sets')} of lifts with no muscle listed.")
    rest.append("A set counts in full for a muscle it works most, and at half for the others.")
    rest += page_reads._by_a_guess(m, (x.exercise for day, x in sets if day in spoken_for and lifting.share(x)))
    return _read(want, title, (f"{head}.", said), (*rest, warm), groups=groups)


class Near(NamedTuple):
    """near: the sets with 3 reps left or fewer of each day on which any were said, of all lifts. silent: the days with sets
    on which nobody said any. said: of each day, for how many sets, and of how many."""
    near: Mapping[date, Fraction]
    silent: frozenset[date]
    said: Mapping[date, lifting.Said]


def near_days(s, user, today: date) -> Near:
    """The figure of a day behind hard sets (pieces.PIECES), read once in an answer."""
    def read() -> Near:
        sets: dict[date, list] = {}
        rows = [(day, (at, lift), details.load(of_set)) for day, at, lift, of_set in s.execute(select(
            Session.date, Session.id, ActivitySet.exercise_id, ActivitySet.details).join(ActivitySet, ActivitySet.session_id == Session.id)
            .where(Session.user_id == user.id, Session.deleted_at.is_(None)).order_by(ActivitySet.id))]
        for (day, _, said), *then in lifting.whole(rows, lambda row: row[1], lambda row: row[2]):
            sets.setdefault(metrics.on_or_before(day, today), []).append(SimpleNamespace(
                details=said, then=[SimpleNamespace(details=its) for *_, its in then]))
        held = {day: lifting.Hard.of(some) for day, some in sets.items()}
        told = {day: hard for day, hard in held.items() if hard.near + hard.far}
        return Near({day: hard.near for day, hard in told.items()}, frozenset(
            day for day, hard in held.items() if hard.unsaid and day not in told),
            {day: lifting.Said(hard.near + hard.far, sum(hard)) for day, hard in held.items()})
    return fields.kept(s, user, today, ("near failure",), read)


def said_words(m, name: str) -> tuple[str, ...]:
    """For how many of the period's sets the reps left were said, with a line of hard sets."""
    if name != "hard-sets":
        return ()
    some = [said for day, said in near_days(m.s, m.user, m.today).said.items() if m.start <= day <= m.last]
    return (_said("Reps left", lifting.Said(sum(x.given for x in some), sum(x.of for x in some)), "sets"),)


def _near_weeks(m) -> tuple[list[tuple[date, date]], int, int]:
    """(the weeks of the period whose hard sets are known, how many weeks there are, the days a figure a week is over), by the
    one rule of a figure a week (trends.known), as for the figure of hard sets by itself."""
    told = {day for day in near_days(m.s, m.user, m.today).near if m.start <= day <= m.last}
    start = m.begins(told)
    known = trends.known(m.trained, m.told, start, m.last, own=told,
                         unsure=compare.unsure("hard-sets", m.trained, m.s, m.user, today=m.today))
    return known, -(-((m.last - start).days + 1) // trends.WEEK_DAYS), sum((b - a).days + 1 for a, b in known)


# ================================================================ the next weight

class Aims(dict):
    """{the reps a lift is done for: the names of the routines that have them}."""

    @property
    def one(self) -> int | None:
        """The reps, where every routine that has the lift has the same."""
        return next(iter(self)) if len(self) == 1 else None


def saved_routines(m) -> list[PlanRoutine]:
    """The routines there are, in get_routines' order, read once in an answer."""
    return m._once("routines", lambda: m.s.scalars(select(PlanRoutine).where(
        PlanRoutine.user_id == m.user.id, PlanRoutine.deleted_at.is_(None)).order_by(PlanRoutine.name_key, PlanRoutine.id)).all())


def items_of(m, row: PlanRoutine) -> list[dict]:
    """A routine's items, each under the name its exercise has in the record now: Spotter's list may have renamed it since
    the routine was saved, and the old name still finds it."""
    def now(name: str) -> str:
        if name in m.exercise_names:
            return name
        only, plain, _ = rules.find_exercise(name, m.exercise_names)
        return only or plain or name
    return [{**item, "exercise": now(item["exercise"])} for item in map(routines.placed, routines._stored(row)) if item]


def aims(m, exercise: str, rows: Iterable[PlanRoutine] | None = None) -> Aims:
    """The reps of a lift in some routines, or in all there are."""
    out = Aims()
    for row in saved_routines(m) if rows is None else rows:
        for item in items_of(m, row):
            if item["exercise"] == exercise and item.get("reps") and row.name not in out.setdefault(item["reps"], []):
                out[item["reps"]].append(row.name)
    return out


def rule_of(m, exercise: str, aim: int | None, found: list[Workout]) -> lifting.Next:
    """The next weight of a lift by the rule of 2009, as it stood on the period's last day. found: every workout of it. The
    reps it has in the saved routines, and the aim, are the ones its workouts were done for."""
    rows = _rows(found)
    theirs = lifting.done_for(rows, aim, aims(m, exercise))
    return lifting.next_weight(rows, aim, lifting.steps_used(theirs), m.last, theirs=theirs, waits=_waits(m, exercise),
                               unit=m.units.weight)


def weight_words(m, exercise: str, rule: lifting.Next) -> str:
    """The weight the rule gives, as it is loaded: 12.5 kg in each hand."""
    row = exercises.BY_NAME.get(exercise)
    return m.number(rule.weight_kg, "weight_kg") + (" in each hand" if row is not None and row.load_type == "per_hand" else "")


def lighter_side(rule: lifting.Next) -> str:
    """The side a next weight goes by, where one lifted less than another, in a line of a list; "" where none did."""
    sides = formatting.joined([side or NO_SIDE for side in dict.fromkeys(side for _, side in rule.lighter)])
    return f"by the side that lifted less: {sides}" if sides else ""


def _lighter_sides(m, rule: lifting.Next) -> tuple[str, ...]:
    """The same as a sentence, with the days."""
    held: dict[str | None, list[date]] = {}
    for day, side in rule.lighter:
        held.setdefault(side, []).append(day)
    said = [f"{side or NO_SIDE} on {' and on '.join(map(m.on, on))}" for side, on in held.items()]
    return (f"It goes by the side that lifted less: {formatting.joined(said)}.",) if said else ()


def _waits(m, exercise: str) -> bool:
    """Whether a set of the lift waits for the person's yes, on a day by the period's last."""
    ids = set(m.s.scalars(select(Exercise.id).where(Exercise.name == exercise)))
    return any(part["rows"][place][0] in ids for _, data in slips._standing(m.s, m.user.id) for part in data["parts"]
               if (day := slips._day(m.s, m.user.id, part)) is not None and m.counts_for(day) <= m.last
               for place, *_ in part["waits"])


def next_weight(m, want: Want) -> list[Read]:
    exercise, title, found, none = _asked(m, want)
    if none:
        return none
    said = pieces.next_side(want.by)
    held = aims(m, exercise)
    aim = said or held.one
    rule = rule_of(m, exercise, aim, found)
    title += _as_of(m)
    if rule.stop:
        if rule.stop == lifting.NO_AIM:
            m.hints.append(f"On their answer, send next weight for {page_reads._asked_as(want)} for {_count(min(held, default=8), 'reps')}, "
                           "with their number.")
        return _read(want, title, (f"{title}: none is given. {_stopped(m, rule, found, aim, held)}",))
    source = "what you said" if said else f"from your routine {formatting.joined(held[aim])}"
    from_ = f"The {_count(aim, 'reps')} aimed for {'is' if aim == 1 else 'are'} {source}."
    if rule.rule == lifting.UP:
        return _read(want, title, given(m, exercise, title, aim, rule), (from_,))
    return _read(want, title, given(m, exercise, title, aim, rule), (f"It goes by {_done(m, exercise, rule.read)}.", from_))


def given(m, exercise: str, title: str, aim: int, rule: lifting.Next) -> tuple[str, ...]:
    """The weight the rule gives and why, with what a large step takes. rule: one with a weight (Next.stop is None)."""
    weight = weight_words(m, exercise, rule)
    if rule.rule == lifting.UP:
        large = (f"The step of {m.number(rule.step_kg, 'weight_kg')} is a large one, over 10%.",) if rule.large else ()
        return (f"{title}: the usual rule, of 2009, says {weight} next: you did {_done(m, exercise, rule.read)}, and each last set "
                f"had 1 rep more than {formatting.show(aim, 'reps')}, or 1 or more left.", *_lighter_sides(m, rule), *large)
    first, *rest = (lack_words(m, lack, aim) for lack in rule.lacks)
    lacks = ". ".join([first, *(text[0].upper() + text[1:] for text in rest)])
    return (f"{title}: the usual rule, of 2009, says {weight} again: {lacks}.", *_lighter_sides(m, rule))


def _done(m, exercise: str, read: Iterable[tuple[date, int, Set]]) -> str:
    """3 x 10 at 60 kg twice, on 14 and on 17 Dec: the sets a next weight goes by."""
    by_day: dict[date, list[tuple]] = {}
    for day, _, x in read:
        by_day.setdefault(day, []).append(x.figures)
    words = {day: page_reads._set_words(m, exercise, some) for day, some in by_day.items()}
    if len(words) == 2 and len(set(words.values())) == 1:
        return f"{next(iter(words.values()))} twice, on {' and '.join(m.on(day) for day in words)}"
    return " and ".join(f"{text} on {m.on(day)}" for day, text in words.items())


def lack_words(m, lack: lifting.Lack, aim: int) -> str:
    """Why the weight stays, of one thing the rule asks for."""
    on = m.on(lack.day)
    if lack.what == lifting.ONCE:
        return f"the workout on {on} was at another weight"
    if lack.what == lifting.ONE_SIDE:
        return f"the workout on {on} has no weight that each side lifted for reps"
    if lack.what == lifting.SHORT:
        return f"set {lack.number} was {lack.reps} of {aim} on {on}"
    left = "with nothing said of the reps left" if lack.left is None else f"with {_count(lack.left, 'reps')} left"
    return f"set {lack.number} was {lack.reps} of {aim} on {on}, {left}"


def _stopped(m, rule: lifting.Next, found: list[Workout], aim: int | None, aims: Mapping[int, list[str]]) -> str:
    """What stops a next weight, and what it takes. aims: the reps the lift has in the routines."""
    if rule.stop == lifting.NO_AIM and aims:
        named = [f"{_count(reps, 'reps')} in {formatting.joined(names)}" for reps, names in sorted(aims.items())]
        return f"How many reps are you aiming for? Your routines have {formatting.joined(named)}."
    latest = f"The last workout of it was on {m.on(rule.day)}" if rule.day else ""
    lifted = any(any(lifting.heaviest(w.sets).values()) for w in found if w.day == rule.day)
    several = aim is not None and len({aim, *aims}) > 1
    return {lifting.NO_AIM: "How many reps are you aiming for?",
            lifting.WAITS: "A set of this lift waits for your yes or no.",
            lifting.BREAK: f"{latest}, and the record of it broke off. It takes 2 workouts since the break.",
            lifting.NO_WEIGHT: f"{latest}, with no weight {'that each side ' if lifted else ''}"
                               "lifted for reps.",
            lifting.FEW: f"It takes 2 workouts for {_count(aim, 'reps')}, warm-ups left out, with no break since." if several
            else "It takes 2 workouts of it, warm-ups left out."}[rule.stop]


# By the names of pieces.ANSWERS.
READERS = {"inside": inside, "left-right": left_right, "reps-left": strength, "rest": by_rest, "start": by_start,
           "start-hours": start_hours, "length": length, "near-failure": near_failure, "next": next_weight}
