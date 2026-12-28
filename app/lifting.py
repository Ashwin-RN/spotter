"""The sums on sets, workouts and climbs that rest on what a person said of them (contract figures-phase-2, 2h and 2i).

Pure: no database, no clock. A caller hands over plain lists and gets figures with their counts, or what is missing. It
writes no sentence: that is the reader's. Every day handed over is the entry's effective one (metrics.on_or_before).

A set is read by its names alone: exercise, weight_kg, reps, time_s, distance_m, and details, a dict that is empty when
nobody said anything of it. A climb by scale, grade, attempts, completed and details. A detail nobody gave is not known:
it is never 0 and never "no", so each answer has a Said, for how many it was given and of how many. So it is with a climb's
attempts: None where nobody said how many tries it took.

What a set counts for
  whole(rows)         rows as sets: a drop or a rest-pause is a part of the set before it. The one home of that rule
  numbers(rows)       the number of the set each row is of
  share(x)            0 for a warm-up, a half for one side, else 1: what a row's volume counts for. The one home of both rules
  counts(x)           what it counts for as a set: its share, and 0 for a part, whose set is counted already
  counted(sets)       how many sets these are
Two sides, each by phase 1's rule for a claim (app.chance)
  left_right(workouts, today, of)             left against right, and each against its own start
  reps_by_rest(sets, limit, weight_kg)        reps of a set by the rest before it
  by_start(workouts, least, limit)            a figure of a workout by the time it began. starts(...): how many each hour
Sums
  inside(sets)        one lift's sets in one workout, and which of their numbers goes up
  hard_sets(sets, muscles)                    sets a week by muscle: near failure, further off, nobody said
  strength_beside(workouts)                   the estimated max as it is, and with the reps left counted in
  lengths(workouts)                           how long workouts take, minutes a set, and what fits
  training_weeks(entries)                     effort x minutes a week
  tries(climbs), first_tries(climbs)          the tries that were given, and how many climbs were done at the first
  by_grade(climbs, place), never_done(climbs) climbs by grade, and those with a name and none done
  by_label(entries), first_last(entries, holds), days_since(done, today), weeks_kept(days, known, today)
The next weight
  next_weight(workouts, aim, steps, today)    what the rule of 2009 says, or what stops it. steps_used(workouts),
                                              done_for(workouts, aim, others)"""
from collections import Counter
from collections.abc import Callable, Collection, Hashable, Iterable, Mapping, Sequence
from datetime import date, time, timedelta
from fractions import Fraction
from itertools import count
from statistics import median
from typing import NamedTuple

from app import chance, day_rules, details, formatting, grades, metrics, rules

NEAR = 3               # reps left or fewer: a set near failure. Spotter's own number
ENDS = 3               # workouts at each end of a line, or on a side, whose middle one is its figure
NAMED_SIDES = ("left", "right")
SIDE_WEEKS = 12        # the weeks left and right are read over
SAME = Fraction(1, 10)  # a gap between the sides under this part of the stronger one is about the same. Spotter's own
LEAST_REPS = 1         # the least difference in reps that matters: a rep is the least there is
INSIDE = 3             # sets in a workout before it has a course
PACE, PACE_OF = 5, 12  # workouts with a length before there is a pace, and how many of the latest it is the middle of
HOURS = 5              # workouts with a start before their hours say anything
WEEKS_SAID, SAID_OF = 4, Fraction(3, 4)  # weeks it takes, each with both numbers said for this part of its entries
GRADE = 10             # climbs in a grade before a share of them is given
TIMES = 3              # times a thing was done before the days since it are counted
KEPT = 12              # weeks at each end of a habit
STEP, LARGE = Fraction(2, 100), Fraction(10, 100)  # the rule of 2009: add 2 to 10%
PLATES = {"kg": Fraction(5, 2), "lb": 5 * Fraction(str(formatting.LB))}  # the step for a person who has used none, in kg
KG = {"kg": Fraction(1), "lb": Fraction(str(formatting.LB))}  # of each unit a bar is loaded in

Workout = tuple[date, Sequence]  # a day, and the sets of one lift, in order
Limit = Callable[[Fraction], bool]


class Said(NamedTuple):
    """For how many a detail was given, of how many it could be."""
    given: Fraction | int
    of: Fraction | int


def _exact(value) -> Fraction:
    return Fraction(str(value))


# ---------------------------------------------------------------- which rows are one set

SAME_SET = "same_set"  # the detail of a row that is the set before it going on (shapes.DETAILS)


def goes_on(said: Mapping) -> bool:
    """Whether what was said of a row makes it a part of the set before it."""
    return bool(said.get(SAME_SET))


def whole(rows: Iterable, lift: Callable = lambda x: x.exercise, said: Callable = lambda x: x.details) -> list[list]:
    """The rows of one workout, in order, as its sets in the order they began: each a list, the set's first row and then
    every part of it. A part is of the last set of its own lift, so another lift between them parts nothing. One that has
    none before it is a set."""
    out, last = [], {}
    for x in rows:
        of = lift(x)
        if of in last and goes_on(said(x)):
            last[of].append(x)
        else:
            last[of] = [x]
            out.append(last[of])
    return out


def numbers(rows: Iterable[tuple[Hashable, int, Mapping]]) -> list[int]:
    """For each row of one workout, in order, the number of its set: a part has its set's, and the next set the next one.
    rows: (its lift, the number it is kept under, what was said of it). Each row is kept under a number of its own, so a
    workout with no part in it has the numbers it is kept under."""
    out, last, parts = [], {}, Counter()
    for lift, number, said in rows:
        if lift in last and goes_on(said):
            parts[lift] += 1
        else:
            last[lift] = number - parts[lift]
        out.append(last[lift])
    return out


# ---------------------------------------------------------------- what a set counts for

def share(x) -> Fraction:
    """What a row's work counts for wherever volume is added up: nothing when it is said to be a warm-up, a half when it is
    said to be of one side, so that left and right are one set together, else 1. One of which nothing was said counts whole.
    A best is no count: a weight lifted was lifted."""
    return Fraction(0) if x.details.get("warm_up") else Fraction(1, 2) if x.details.get("side") else Fraction(1)


def counts(x) -> Fraction:
    """What a row counts for wherever sets are counted: its share, and nothing for a part of the set before it."""
    return Fraction(0) if goes_on(x.details) else share(x)


def counted(sets: Iterable) -> Fraction:
    return sum(map(counts, sets), Fraction(0))


def warm_ups(sets: Iterable) -> int:
    """How many sets were left out as warm-ups."""
    return sum(1 for x in sets if not share(x))


def _told(x, name: str) -> bool:
    return x.details.get(name) is not None


def estimated_max(x) -> float | None:
    return metrics.epley(x.weight_kg, x.reps)


def _best(sets: Iterable, of: Callable) -> float | None:
    return max((v for v in map(of, sets) if v is not None), default=None)


# ---------------------------------------------------------------- two sides

class Half(NamedTuple):
    """One side of a comparison. average: None with fewer than chance.SHOWN."""
    count: Fraction | int
    average: Fraction | None


class Two(NamedTuple):
    """on: the first side. claim: as chance.claim has it, 1 when the first side tends to be higher, None for too few."""
    on: Half
    off: Half
    claim: int | None


class Cut(NamedTuple):
    """Two sides told apart by a number. on: those that keep to the limit, or stand at the middle or over. at: where the
    middle cuts them, None for a limit or when all stand at one figure. said: how many had the number. slight: the small
    difference there is where nothing is claimed, as chance.slight has it."""
    two: Two
    at: Fraction | None
    said: Said
    weight_kg: float | None = None
    slight: chance.Slight | None = None


def _two(points: Iterable[tuple[date, bool, float, Fraction]], least) -> Two:
    """points: (day, on the first side, figure, what it counts for). Within a day the first side comes first, so a workout
    is one spell of a side at most, however its sets take turns."""
    held = sorted(points, key=lambda p: (p[0], not p[1]))
    halves = []
    for side in (True, False):
        values = [_exact(v) for _, on, v, _ in held if on is side]
        parts = sum((part for _, on, _, part in held if on is side), Fraction(0))
        halves.append(Half(parts, sum(values) / len(values) if parts >= chance.SHOWN else None))
    enough = min(half.count for half in halves) >= chance.JUDGED
    return Two(*halves, chance.claim([(day, on, _exact(v)) for day, on, v, _ in held], least) if enough else None)


def _slight(points: Iterable[tuple[date, bool, float, Fraction]], least, claim: int | None,
            shown: Fraction | None = None) -> chance.Slight | None:
    """chance.slight of _two's points, of which nothing is said with too few of them for a claim. shown: as it has it."""
    return None if claim is None else chance.slight([(day, on, _exact(v)) for day, on, v, _ in points], least, shown)


def _cut(points: list[tuple[date, Fraction, float, Fraction]], least, limit: Limit | None, said: Said, **more) -> Cut:
    """points: (day, the number that tells the sides apart, figure, what it counts for). With no limit named the middle one
    cuts them, by phase 1's rule: one on it is on the upper side, and with none under it the next higher number cuts."""
    at = None
    if limit is None:
        ranked = sorted(number for _, number, _, _ in points)
        at = next((n for n in ranked[len(ranked) // 2:] if n > ranked[0]), None)
    keeps = limit or (lambda number: at is None or number >= at)
    held = [(day, keeps(number), v, part) for day, number, v, part in points]
    two = _two(held, least)
    return Cut(two, at, said, slight=_slight(held, least, two.claim), **more)


class Side(NamedTuple):
    """workouts: those with a figure of this side in the weeks read. now: the middle of the last 3, None with fewer.
    start: the middle of the first 3 since the last break, None until there are 3 more after them."""
    workouts: int
    now: float | None
    start: float | None


class LeftRight(NamedTuple):
    """gap: how far the weaker side is under the stronger one, a part of it, None without both figures. same: whether that
    is about the same. claim: 1 the left tends to be stronger, -1 the right, 0 no clear difference, None too few to tell.
    said: the sets with a side, of all in the weeks read. slight: a small difference where the claim is 0, as Cut has it."""
    left: Side
    right: Side
    gap: Fraction | None
    same: bool | None
    claim: int | None
    said: Said
    slight: chance.Slight | None = None


def left_right(workouts: Iterable[Workout], today: date, of: Callable = estimated_max) -> LeftRight:
    """The best set of each side of one lift, over the last 12 weeks. A side starts again after a break of the lift. of:
    what a set is measured by, for a lift that has no estimated max. What is claimed is what the two figures show."""
    held, after = sorted(workouts, key=lambda w: w[0]), today - timedelta(weeks=SIDE_WEEKS)
    run = set(day_rules.runs(day for day, _ in held)[-1]) if held else set()
    points, sides = [], []
    for name in NAMED_SIDES:
        bests = [(day, best) for day, sets in held if day in run
                 and (best := _best((x for x in sets if x.details.get("side") == name), of)) is not None]
        now = [(day, best) for day, best in bests if day > after]
        points += [(day, name == "left", best, Fraction(1)) for day, best in now]
        sides.append(Side(len(now), _middle(now[-ENDS:]) if len(now) >= ENDS else None,
                          _middle(bests[:ENDS]) if len(bests) >= 2 * ENDS else None))
    lately = [x for day, sets in held if day in run and day > after for x in sets]
    said = Said(counted(x for x in lately if _told(x, "side")), counted(lately))
    left, right = (side.now for side in sides)
    if left is None or right is None:
        return LeftRight(*sides, None, None, None, said)
    strong = _exact(max(left, right))
    gap = abs(_exact(left) - _exact(right)) / strong if strong else Fraction(0)
    claim, shown = _two(points, SAME * strong).claim, 0 if gap < SAME else 1 if left > right else -1
    return LeftRight(*sides, gap, gap < SAME, claim if claim in (None, shown) else 0, said,
                     _slight(points, SAME * strong, claim, _exact(left) - _exact(right)))


def _middle(points: Iterable[tuple[date, float]]) -> float:
    return median(value for _, value in points)


def reps_by_rest(sets: Iterable[tuple[date, object]], limit: Limit | None = None, weight_kg: float | None = None) -> Cut:
    """The reps of a set by the rest said before it, at one weight of one lift. sets: (the workout's day, a set). limit:
    which rests, in seconds, are on the first side, else those at the middle one or over. weight_kg: the weight, else the
    one with the most sets a rest was said for, the heavier of two."""
    held = [(day, x) for day, x in sets if share(x) and x.reps is not None and x.weight_kg is not None]
    rested = [(day, x) for day, x in held if _told(x, "rest_s")]
    if weight_kg is None and rested:
        at_weight: dict[float, Fraction] = {}
        for _, x in rested:
            at_weight[x.weight_kg] = at_weight.get(x.weight_kg, 0) + share(x)
        weight_kg = max(at_weight, key=lambda w: (at_weight[w], w))
    points = [(day, _exact(x.details["rest_s"]), x.reps, share(x)) for day, x in rested if x.weight_kg == weight_kg]
    said = Said(sum((part for *_, part in points), Fraction(0)), counted(x for _, x in held if x.weight_kg == weight_kg))
    return _cut(points, LEAST_REPS, limit, said, weight_kg=weight_kg)


def _hour(at: time) -> Fraction:
    return at.hour + Fraction(at.minute, 60)


def by_start(workouts: Iterable[tuple[date, time | None, float | None]], least, limit: Limit | None = None) -> Cut:
    """A figure of each workout by the time it began. workouts: (day, the clock at the place, the figure), either None when
    there is none. least: the least change of the figure that matters (chance.small). limit: which hours, 18.5 for half past
    six, are on the first side."""
    held = [(day, at, value) for day, at, value in workouts if value is not None]
    points = [(day, _hour(at), value, Fraction(1)) for day, at, value in held if at is not None]
    return _cut(points, least, limit, Said(len(points), len(held)))


def starts(began: Iterable[time | None]) -> tuple[dict[int, int] | None, Said]:
    """How many workouts began in each hour that has one, in order. None with fewer than 5 starts said."""
    every = list(began)
    hours = sorted(at.hour for at in every if at is not None)
    return ({hour: hours.count(hour) for hour in hours} if len(hours) >= HOURS else None), Said(len(hours), len(every))


# ---------------------------------------------------------------- sets

FIGURES = ("weight_kg", "reps", "time_s", "distance_m")


class Inside(NamedTuple):
    """up: the set's number a line of them goes by. values: that of each set, in order. reps_left, rest_s: how many sets
    each was said for."""
    up: str
    values: tuple
    reps_left: Said
    rest_s: Said


def inside(sets: Sequence) -> Inside | None:
    """One lift's sets in one workout, in order. The first of their numbers that changes goes up, and where none does, what
    was done with the weight. None with fewer than 3 sets, or none with a number."""
    if len(sets) < INSIDE:
        return None
    held = {name: [getattr(x, name) for x in sets] for name in FIGURES}
    apart = {name: len({v for v in values if v is not None}) for name, values in held.items()}
    ranked = [name for name in FIGURES if apart[name] > 1] + [name for name in (*FIGURES[1:], FIGURES[0]) if apart[name]]
    if not ranked:
        return None
    return Inside(ranked[0], tuple(held[ranked[0]]), *(Said(sum(_told(x, name) for x in sets), len(sets))
                                                       for name in ("reps_left", "rest_s")))


class Hard(NamedTuple):
    """Sets by how near failure they went: 3 reps left or fewer, more than that, and those nobody spoke for."""
    near: Fraction = Fraction(0)
    far: Fraction = Fraction(0)
    unsaid: Fraction = Fraction(0)

    @staticmethod
    def of(sets: Iterable) -> "Hard":
        """What these sets come to, each by its share. A set given with its parts (then) went as near failure as the
        nearest of them."""
        held = Counter(("unsaid" if left is None else "near" if left <= NEAR else "far", counts(x))
                       for x in sets for left in [min((one.details["reps_left"] for one in (x, *getattr(x, "then", ()))
                                                       if _told(one, "reps_left")), default=None)])
        return Hard(**{place: sum((part * n for (at, part), n in held.items() if at == place), Fraction(0)) for place in Hard._fields})

    def plus(self, other: "Hard", part: Fraction = Fraction(1)) -> "Hard":
        """This and another, of which part counts here."""
        return Hard(*(a + b * part for a, b in zip(self, other)))


class HardWeeks(NamedTuple):
    """weeks: {Monday: {muscle: Hard}}, in order, of the weeks that hold a set. A lift with no muscle known is under None.
    said: the sets it was said for, each once whatever muscles it works. warm_ups: how many were left out."""
    weeks: dict[date, dict[str | None, Hard]]
    said: Said
    warm_ups: int


def hard_sets(sets: Iterable[tuple[date, object]], muscles: Callable[[str], Mapping[str, float]]) -> HardWeeks:
    """sets: (day, a set of any lift). muscles: what a set of a lift counts for in each muscle, as exercises.MUSCLES has
    it."""
    held = sorted(sets, key=lambda s: s[0])
    alike: dict[tuple[date, str], list] = {}  # the sets of a lift in a week, which all work the same muscles
    for day, x in held:
        if share(x):
            alike.setdefault((metrics.week_start(day), x.exercise), []).append(x)
    weeks: dict[date, dict[str | None, Hard]] = {}
    total = Hard()
    for (monday, lift), some in alike.items():
        these, week = Hard.of(some), weeks.setdefault(monday, {})
        total = total.plus(these)
        for muscle, part in (muscles(lift) or {None: 1}).items():
            week[muscle] = week.get(muscle, Hard()).plus(these, _exact(part))
    return HardWeeks(weeks, Said(total.near + total.far, sum(total)), warm_ups(x for _, x in held))


def with_left(x) -> float | None:
    """The estimated max of a set as if it had gone on until no rep was left: weight x (1 + (reps + left) / 30), by the one
    rule every estimated max goes by (metrics.epley), so with none left it is the same figure. None where nobody said how
    many were left, for more than 3 left, or for more than 10 reps in all."""
    left = x.details.get("reps_left")
    return None if x.reps is None or left is None or left > NEAR else metrics.epley(x.weight_kg, x.reps + left)


class Strength(NamedTuple):
    """The estimated max of some workouts, as it is and with the reps left counted in: the middle one of each."""
    first: date
    last: date
    plain: float
    with_left: float


class Beside(NamedTuple):
    """points: (day, as it is, with the reps left counted in or None) of each workout that has an estimated max. start, now:
    the first and the last 3 workouts it was said for, both None with fewer than 6 of those."""
    points: list[tuple[date, float, float | None]]
    start: Strength | None
    now: Strength | None
    said: Said


def strength_beside(workouts: Iterable[Workout]) -> Beside:
    """Of one lift: whether it got stronger, or came closer to failure. The two figures of an end are of the same workouts."""
    points = [(day, plain, _best(sets, with_left)) for day, sets in sorted(workouts, key=lambda w: w[0])
              if (plain := _best(sets, estimated_max)) is not None]
    both = [p for p in points if p[2] is not None]
    ends = [Strength(some[0][0], some[-1][0], median(p[1] for p in some), median(p[2] for p in some))
            for some in (both[:ENDS], both[-ENDS:])] if len(both) >= 2 * ENDS else [None, None]
    return Beside(points, *ends, Said(len(both), len(points)))


# ---------------------------------------------------------------- workouts

class Lengths(NamedTuple):
    """minutes: (day, minutes) of each workout with a length. a_set: minutes for a set, the middle of the last 12 workouts
    with a length and sets that count. None with fewer than 5 of those. paced: how many it is of."""
    minutes: list[tuple[date, Fraction]]
    a_set: Fraction | None
    paced: int
    said: Said

    def fits(self, minutes) -> Fraction | None:
        """How many sets that is at this pace."""
        return _exact(minutes) / self.a_set if self.a_set else None


def lengths(workouts: Iterable[tuple[date, float | None, Sequence]]) -> Lengths:
    """workouts: (day, minutes or None, every set of it)."""
    held = sorted(workouts, key=lambda w: w[0])
    timed = [(day, _exact(minutes), counted(sets)) for day, minutes, sets in held if minutes is not None]
    paces = [minutes / sets for _, minutes, sets in timed if sets][-PACE_OF:]
    return Lengths([(day, minutes) for day, minutes, _ in timed], median(paces) if len(paces) >= PACE else None,
                   len(paces), Said(len(timed), len(held)))


class Week(NamedTuple):
    """load: effort x minutes of the entries both were said for, None when that is under 3 of 4 of them."""
    monday: date
    load: Fraction | None
    said: Said


def training_weeks(entries: Iterable[tuple[date, float | None, float | None]]) -> tuple[list[Week], bool]:
    """(each week that holds an entry, in order; whether enough of them have a load to say anything of them). entries: (day,
    effort, minutes) of every workout and cardio entry, None for what nobody said. A week with no load is one that lacks
    it, and is no week of nothing. An entry left out of a load is in its count, never made up for."""
    weeks: dict[date, list] = {}
    for day, effort, minutes in entries:
        weeks.setdefault(metrics.week_start(day), []).append((effort, minutes))
    out = []
    for monday, held in sorted(weeks.items()):
        both = [_exact(effort) * _exact(minutes) for effort, minutes in held if None not in (effort, minutes)]
        out.append(Week(monday, sum(both) if len(both) >= SAID_OF * len(held) else None, Said(len(both), len(held))))
    return out, sum(week.load is not None for week in out) >= WEEKS_SAID


# ---------------------------------------------------------------- climbs

def tries(climbs: Iterable) -> tuple[int | None, int]:
    """(the tries of some climbs added up, for how many of them they were given). None with none given. The one sum of
    tries."""
    given = [x.attempts for x in climbs if x.attempts is not None]
    return sum(given) if given else None, len(given)


def first_tries(climbs: Iterable) -> int:
    """How many were done at the first try, of those whose tries were given."""
    return sum(x.completed and x.attempts == 1 for x in climbs)


class Grade(NamedTuple):
    """first_try, tries, tries_each and first_share are of the climbs whose tries were given, given of them. tries: None with
    none given. tries_each: all the tries at the grade for each climb done, None with none done. done_share, first_share:
    None with fewer than 10 climbs to be a share of."""
    scale: str
    grade: str
    climbed: int
    done: int
    first_try: int
    tries: int | None
    tries_each: Fraction | None
    done_share: Fraction | None
    first_share: Fraction | None
    given: int


def by_grade(climbs: Iterable, place: Callable[[str, str], object | None]) -> list[Grade]:
    """Climbs by grade, scale by scale, the hardest first. place: where a grade stands in its own scale, the higher the
    harder, None for one that can not be read (app.grades). Two spellings that stand at one place are one grade, and what
    can not be read stands last, by name, a scale as a grade. Each is shown as it was written last."""
    held: dict[str, dict[Hashable, list]] = {}
    for x in climbs:
        at = place(x.scale, x.grade)
        held.setdefault(rules.name_key(x.scale), {}).setdefault(
            (at is not None, x.grade.strip().casefold() if at is None else at), []).append(x)
    out = []
    for _, by_place in sorted(held.items(), key=lambda scale: (not any(read for read, _ in scale[1]), scale[0])):
        for some in grades.in_order(by_place.values(), lambda some: place(some[-1].scale, some[-1].grade),
                                    lambda some: some[-1].grade.strip()):
            done, first, (added, given) = [x for x in some if x.completed], first_tries(some), tries(some)
            told = sum(x.attempts is not None for x in done)
            out.append(Grade(some[-1].scale, some[-1].grade, len(some), len(done), first, added,
                             Fraction(added, told) if told else None,
                             *(Fraction(k, n) if n >= GRADE else None for k, n in ((len(done), len(some)), (first, given))), given))
    return out


class Tried(NamedTuple):
    """tries: those given, for given of the entries. None with none given."""
    name: str
    first: date
    last: date
    entries: int
    tries: int | None
    given: int


def never_done(climbs: Iterable[tuple[date, object]]) -> tuple[list[Tried], Said]:
    """The climbs with a name that were tried and never done, the latest first, and how many entries have a name. climbs:
    (day, a climb). One name is one climb, whatever grade was written for it."""
    every = sorted(climbs, key=lambda c: c[0])
    named: dict[str, list] = {}
    for day, x in every:
        for key, name in _once(x.details.get("climb")).items():
            named.setdefault(key, []).append((day, name, x))
    out = [Tried(some[-1][1], some[0][0], some[-1][0], len(some), *tries(x for _, _, x in some))
           for some in named.values() if not any(x.completed for _, _, x in some)]
    return sorted(out, key=lambda t: (-t.last.toordinal(), t.name)), Said(
        sum(bool(x.details.get("climb")) for _, x in every), len(every))


# ---------------------------------------------------------------- words, days and weeks

def _once(words: Iterable[str] | None) -> dict[str, str]:
    """The words said of one entry, each once, by the key that makes two spellings one."""
    return {details.label_key(word): word for word in words or ()}


class Labelled(NamedTuple):
    """What the entries with a word come to. word: as it was said last, None for those with none. total: None when none of
    them has an amount. entries: how many there are. measured: how many of them have an amount."""
    word: str | None
    total: Fraction | None
    entries: int
    measured: int
    first: date
    last: date


def by_label(entries: Iterable[tuple[date, float | None, Iterable[str] | None]]) -> list[Labelled]:
    """entries: (day, an amount or None, the words of one kind). The most first, by amount and then by entries, and those
    with no word last. An entry with two words is in both rows."""
    held: dict[str | None, list] = {}
    for day, amount, words in sorted(entries, key=lambda e: e[0]):
        for key, word in (_once(words) or {None: None}).items():
            held.setdefault(key, []).append((day, amount, word))
    out = []
    for some in held.values():
        amounts = [_exact(amount) for _, amount, _ in some if amount is not None]
        out.append(Labelled(some[-1][2], sum(amounts) if amounts else None, len(some), len(amounts), some[0][0], some[-1][0]))
    return sorted(out, key=lambda r: (r.word is None, -(r.total or 0), -r.entries, r.word or ""))


def first_last(entries: Iterable[tuple], holds: Callable[[tuple], bool]) -> tuple[tuple, tuple, int] | None:
    """The first and the last entry that holds, and how many do. entries: (day, ...). None when none does."""
    found = sorted((e for e in entries if holds(e)), key=lambda e: e[0])
    return (found[0], found[-1], len(found)) if found else None


class Since(NamedTuple):
    name: str
    last: date
    days: int
    times: int


def days_since(done: Iterable[tuple[date, str]], today: date) -> list[Since]:
    """The days since each lift or muscle, the longest ago first, of those done on 3 days or more. done: (day, name)."""
    held: dict[str, set[date]] = {}
    for day, name in done:
        held.setdefault(name, set()).add(day)
    out = [Since(name, max(days), (today - max(days)).days, len(days)) for name, days in held.items() if len(days) >= TIMES]
    return sorted(out, key=lambda s: (-s.days, s.name))


class Weeks(NamedTuple):
    """Some weeks in a row, by the Monday of the first. held: those with the thing. unknown: those nobody can speak for."""
    monday: date
    of: int
    held: int
    unknown: int


def weeks_kept(days: Iterable[date], known: Collection[date], today: date) -> tuple[Weeks | None, Weeks | None]:
    """(the first 12 weeks, the last 12) of a thing, from the week it was first done. The first is None with fewer than 12
    weeks in all, and the last is then the weeks there are. This week is one only once it holds the thing, as in the
    workout streak. known: the Monday of each week that can be spoken for, which one that holds the thing always can."""
    held = {metrics.week_start(day) for day in days}
    if not held:
        return None, None
    week, this = timedelta(weeks=1), metrics.week_start(today)
    first, last = min(held), this if this in held else this - week
    every = [first + week * n for n in range((last - first) // week + 1)]

    def some(mondays: list[date]) -> Weeks:
        return Weeks(mondays[0], len(mondays), len(held.intersection(mondays)), len(set(mondays) - held - set(known)))
    return some(every[:KEPT]) if len(every) >= KEPT else None, some(every[-KEPT:])


# ---------------------------------------------------------------- the next weight

UP, SAME_AGAIN = "up", "the same again"
WAITS, BREAK, NO_WEIGHT, FEW, NO_AIM = "a set waits", "a break", "no weight", "too few workouts", "no aim"
SHORT, NOT_SPARE, ONCE, ONE_SIDE = "short of the aim", "no rep to spare", "one workout at this weight", "a side with no weight"


class Lack(NamedTuple):
    """What the rule asks for and a workout does not show. what: SHORT, with the set's number and reps. NOT_SPARE, of a last
    set that reached the aim: left is what was said to be left, None when nobody said. ONCE: the workout before, on day, was
    at another weight. ONE_SIDE: it has none that each side lifted."""
    what: str
    day: date
    number: int | None = None
    reps: int | None = None
    left: float | None = None


class Next(NamedTuple):
    """rule: UP or SAME_AGAIN, with the weight. step_kg, large: of UP, and whether the step is over 10%. lacks: of
    SAME_AGAIN, why it is not up. read: (day, the set's number, the set) of each it goes by. lighter: (day, the side, None
    for no side said) of each side it goes by in a workout where another side lifted more. stop: with no weight, the first
    of WAITS, BREAK, NO_WEIGHT, FEW and NO_AIM that holds. day: the workout that BREAK and NO_WEIGHT speak of."""
    rule: str | None = None
    weight_kg: float | None = None
    step_kg: float | None = None
    large: bool = False
    lacks: tuple[Lack, ...] = ()
    read: tuple = ()
    lighter: tuple[tuple[date, str | None], ...] = ()
    stop: str | None = None
    day: date | None = None


def _working(sets: Sequence) -> list[tuple[int, object]]:
    """The sets a weight was lifted for reps in, warm-ups out, each with its number in the workout, from 1."""
    return [(n, x) for n, x in enumerate(sets, 1) if share(x) and (x.weight_kg or 0) > 0 and x.reps is not None]


def _sides(sets: Iterable) -> set[str]:
    """The sides named in the work of a workout, or of several."""
    return {side for x in sets if share(x) and (side := x.details.get("side"))}


def heaviest(sets: Sequence, sides: Collection[str] = ()) -> dict[str | None, float]:
    """The heaviest weight each side lifted for reps in a workout, 0 for one that lifted none. sides: those it is asked of
    besides the ones it names. Sets with no side said stand, as None, for each side the workout does not name: where it names
    both, for none."""
    most = {side: 0 for side in _sides(sets)}
    for _, x in _working(sets):
        side = x.details.get("side")
        most[side] = max(most.get(side, 0), x.weight_kg)
    if len(most.keys() - {None}) == len(NAMED_SIDES):
        most.pop(None, None)
    elif set(sides) - most.keys():
        most.setdefault(None, 0)
    return most


def _top(sets: Sequence, sides: Collection[str] = ()) -> float | None:
    """The heaviest weight that counts for a workout: the most that every side lifted. sides: heaviest's."""
    return min(heaviest(sets, sides).values(), default=None) or None


def _at_top(sets: Sequence, sides: Collection[str] = ()) -> list[tuple[int, object]]:
    """The sets at that weight, each with its number, of the sides that lifted no more: to one that did they were lighter ones."""
    top, most = _top(sets, sides), heaviest(sets, sides)
    return [(n, x) for n, x in _working(sets) if x.weight_kg == top == most.get(x.details.get("side"), top)]


def done_for(workouts: Iterable[Workout], aim: int | None, others: Collection[int] = ()) -> list[Workout]:
    """The workouts of a lift that were done for the reps aimed at. others: the other numbers of reps it is done for. A
    workout is for the nearest of them to its first set at its heaviest weight, both in a tie, and for none with no weight
    lifted for reps. With one number of reps, or no aim, they are all of the workouts."""
    reps = {aim, *others}

    def far(sets: Sequence) -> dict[int, int]:
        first = next((x.reps for _, x in _at_top(sets)), None)
        return {n: abs(n - first) for n in reps} if first is not None else {}
    if aim is None or len(reps) == 1:
        return list(workouts)
    return [(day, sets) for day, sets in workouts if (away := far(sets)) and away[aim] == min(away.values())]


def _kept(weight: Fraction) -> Fraction:
    """A weight at the 0.01 a set keeps it at."""
    return round(weight, 2)


def _loaded(kg: float | Fraction, unit: str) -> Fraction:
    """A weight as it was put on the bar, in the person's unit. A set keeps kg to 0.01, so 135 lb comes back as 134.99, and 5
    lb between two of them as 4.98: in lb it is taken to the nearest 0.05, which no two plates are closer than."""
    kg = Fraction(str(kg))
    return kg if unit == "kg" else Fraction(round(kg / KG[unit] * 20), 20)


def steps_used(workouts: Iterable[Workout]) -> list[float]:
    """Each step up in the heaviest weight that counts, in kg, from one workout of a lift to the next, the smallest first."""
    tops = [_top(sets) for _, sets in sorted(workouts, key=lambda w: w[0])]
    tops = [_exact(top) for top in tops if top is not None]
    return [float(step) for step in sorted({b - a for a, b in zip(tops, tops[1:]) if b > a})]


def _last_two(workouts: Sequence[Workout], run: Collection[date], today: date) -> list[Workout]:
    """The last 2 of these workouts, in order, that are in run, with no break between them or since. A silence is held to what
    was usual before it: with a few workouts in all, it would else be the usual one itself."""
    days, out, then = [day for day, _ in workouts], [], today
    for n in range(len(workouts), max(len(workouts) - 2, 0), -1):
        day = days[n - 1]
        if day not in run or (then - day).days > day_rules.break_after(days[:n]):
            break
        out, then = [workouts[n - 1], *out], day
    return out


def next_weight(workouts: Iterable[Workout], aim: int | None, steps: Iterable[float], today: date, *,
                theirs: Iterable[Workout] | None = None, waits: bool = False, unit: str = "kg") -> Next:
    """The next weight of one lift by the rule of 2009: up when every set of the last 2 workouts done for the aim, both at
    the same heaviest weight, reached it, and each last set had 1 rep more than it or 1 left. workouts: every one of the
    lift, each with all its sets of it, so that a break is seen, which goes by them all. aim: the reps aimed for. theirs:
    those of them done for it (done_for), None for all. It goes by the last 2 of these, so they have no break between them or
    since either, by their own days. steps: steps_used's, of the same ones. waits: whether a set of the lift waits for a yes.
    A weight counts where every side that the 2 name lifted it, so where the sides differ it goes by the lighter one. The step
    is the smallest one used of 2% to 10%, which are the rule's own ends. With none, 2.5 kg or 5 lb by unit, as many times as
    makes 2%, or a smaller one used. So one jump of 20 kg is never taken as the step."""
    def worked(some: Iterable[Workout]) -> list[Workout]:
        return sorted(((day, sets) for day, sets in some if day <= today and any(map(share, sets))), key=lambda w: w[0])
    held = worked(workouts)
    run = set(day_rules.current_run((day for day, _ in held), today))
    lately = _last_two(held, run, today)
    theirs = lately if theirs is None else _last_two(worked(theirs), run, today)
    sides = _sides(x for _, sets in theirs for x in sets)
    top = _top(theirs[-1][1], sides) if theirs else None
    none = [day for some, named in ((lately, ()), (theirs, sides)) for day, sets in some[-1:] if _top(sets, named) is None]
    stop = (WAITS if waits else BREAK if len(lately) < min(2, len(held)) else NO_WEIGHT if none else FEW if len(theirs) < 2
            else NO_AIM if aim is None else None)
    if stop:
        return Next(stop=stop, day=held[-1][0] if stop == BREAK else none[0] if stop == NO_WEIGHT else None)

    read, lacks, lighter = [], [], []
    for day, sets in theirs:
        its = _top(sets, sides)
        at_top, lifted = _at_top(sets, sides) if its == top else [], heaviest(sets, sides)
        if not at_top:
            lacks.append(Lack(ONE_SIDE if its is None else ONCE, day))
        elif max(lifted.values()) > top:
            lighter += [(day, side) for side, kg in lifted.items() if kg == top]
        read += [(day, n, x) for n, x in at_top]
        lacks += [Lack(SHORT, day, n, x.reps) for n, x in at_top if x.reps < aim]
        for n, x in {x.details.get("side"): (n, x) for n, x in at_top}.values():  # the last set, of each side
            left = x.details.get("reps_left")
            if x.reps == aim and (left is None or left < 1):
                lacks.append(Lack(NOT_SPARE, day, n, x.reps, left))
    if lacks:
        return Next(SAME_AGAIN, top, lacks=tuple(lacks), read=tuple(read), lighter=tuple(lighter))
    weight = _loaded(top, unit)
    least, most = _kept(STEP * weight), _kept(LARGE * weight)
    plates = next(s for s in (_loaded(PLATES[unit], unit) * n for n in count(1)) if s >= least)
    step = min((s for s in (_loaded(kg, unit) for kg in steps) if least <= s <= max(most, plates)), default=plates)
    return Next(UP, float(_kept((weight + step) * KG[unit])), float(_kept(step * KG[unit])), step > most, read=tuple(read),
                lighter=tuple(lighter))
