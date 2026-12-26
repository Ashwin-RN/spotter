"""Whether two groups of days differ by more than luck.

Pure: no database, no clock. A point is (day, side, value): one day's figure, and whether the day is on the first side.

Days next to each other are alike: a person eats today much as they ate yesterday. So a run of days on one side is worth
less than as many days spread out, and a difference between two such runs is often luck. clear allows for that. The rule
was measured on made-up records of 168 kinds, with 10, 20 and 30 days a side: where nothing was going on, a claim was made
in at most 8 of 100 in any kind.

claim says a difference that is more than luck and more than the least that matters for the thing. One that is more than luck
alone is slight's: it is there, and it is small. What is left could be luck, and that alone is NONE."""
from collections.abc import Iterable
from datetime import date
from fractions import Fraction
from math import sqrt
from typing import NamedTuple

from app import pieces

SHOWN = 5     # days a side before an average is given
JUDGED = 10   # days a side before a difference can be claimed
SPELLS = 4    # separate spells a side before a difference can be claimed: days in a row on one side are one spell

Point = tuple[date, bool, float]

SMALL_SETS = 2  # sets a week, for one muscle or area

# What is said of two sides with no claim: the first of a difference that could be luck, the other of a small one.
NONE, SMALL = "no clear difference", "a clear difference, but a small one"
# How big a small difference is, by what its size is of (Slight). The size by itself is of the two figures that are shown.
SIZES = {"shown": "{}", "average": "{} on average over all of them",
         "step": "{} once a slow change over all the days is taken out"}

_PAIRS = 5         # neighbours it takes to say how alike two of them are
_PRIOR = 4         # how much a short record's likeness is raised, since a short record reads as less alike than it is
_MOST_ALIKE = .95
_NIL = 1e-9        # of the largest figure: anything smaller is only the computer's own rounding


def small(name: str, usual, figure: str | None = None) -> Fraction | None:
    """The least change of a thing that matters, by its link name, in its own unit, as its row in pieces.PIECES says it. A
    smaller difference is never claimed, and a chart's height covers at least 4 of them. usual: its usual figure, which some
    are a part of. figure: the one it goes by here, for a thing with several, as a lift has; left out, the one its least
    change is of. None: it has none."""
    thing = pieces.figure_of(name)
    if thing is None or figure not in (None, thing.least_of):
        return None
    if thing.part:
        return abs(Fraction(usual)) * Fraction(str(thing.part))
    return Fraction(str(thing.least)) if thing.least else None


def spells(points: Iterable[Point]) -> int:
    """How many separate spells the side with fewer of them comes in."""
    count, last = {True: 0, False: 0}, None
    for _, side, _ in sorted(points, key=lambda p: p[0]):
        if side != last:
            count[side] += 1
            last = side
    return min(count.values())


def enough(points: Iterable[Point]) -> bool:
    """Whether there are days enough on each side, in spells enough, to say anything of the difference."""
    held = list(points)
    first = sum(1 for _, side, _ in held if side)
    return min(first, len(held) - first) >= JUDGED and spells(held) >= SPELLS


def clear(points: Iterable[Point], least: float | Fraction = 0) -> int:
    """1 when the first side is higher by more than luck and by more than least, -1 when it is lower, 0 when that can not be
    told."""
    step = _over_luck(points)
    return 0 if abs(step) <= least else 1 if step > 0 else -1


def _over_luck(points: Iterable[Point]) -> float:
    """How far the first side is over the other, once a drift is out, where that is more than luck, else 0.

    A straight line through time and one step between the sides are fitted by least squares, so a slow drift is not taken
    for a difference. How alike neighbouring days are is read from what is left over, at whatever gap they stand. The step
    is clear when it is outside its 95% limit on Student's t, counted as no surer than the number of separate spells."""
    held = sorted(points, key=lambda p: p[0])
    if spells(held) < SPELLS:
        return 0.0
    at = [(day - held[0][0]).days for day, _, _ in held]
    values = [float(value) for _, _, value in held]
    step = _step([float(side) for _, side, _ in held], [day / (at[-1] + 1) for day in at])
    if step is None:
        return 0.0
    weights, left = step
    gap, rest = sum(w * v for w, v in zip(weights, values)), left(values)
    size = _NIL * max(map(abs, values))
    if abs(gap) <= size:
        return 0.0
    free, squares = len(held) - 3, sum(e * e for e in rest)
    if squares <= len(held) * size * size:  # each side is the same to the last figure: there is no luck in it
        return gap

    alike = _alike(at, rest, squares)
    gaps = [b - a for a, b in zip(at, at[1:])]
    own = sum(w * w for w in weights)
    shared = carried = 0.0  # what the days have in common, day by day: each looks back at all before it
    for before, weight, days in zip(weights, weights[1:], gaps):
        carried = (carried + before) * alike ** days
        shared += weight * carried
    error = squares / free * max(own + 2 * shared, own)
    if alike:  # days alike are worth fewer days
        usual = alike ** (sum(gaps) / len(gaps))
        free *= (1 - usual) / (1 + usual)
    changes = sum(a[1] != b[1] for a, b in zip(held, held[1:]))
    free = max(2.0, min(free, changes - 1))
    return 0.0 if abs(gap) <= _limit(free) * sqrt(error) else gap


def _step(side: list[float], time: list[float]):
    """What each value counts for in the step between the sides once a level and a drift are taken out, and what is left
    of the values after all three. None when the sides and time can not be told apart."""
    n = len(side)

    def without(values: list[float], basis: list[list[float]]) -> list[float]:
        for unit in basis:
            along = sum(u * v for u, v in zip(unit, values))
            values = [v - along * u for u, v in zip(unit, values)]
        return values

    level = [1 / sqrt(n)] * n
    drift = without(time, [level])
    length = sqrt(sum(d * d for d in drift))
    if length < _NIL:
        return None
    basis = [level, [d / length for d in drift]]
    alone = without(without(side, basis), basis)
    square = sum(a * a for a in alone)
    if square < _NIL:
        return None
    own = [a / sqrt(square) for a in alone]
    return [a / square for a in alone], lambda values: without(without(values, [*basis, own]), [*basis, own])


def _alike(at: list[int], rest: list[float], squares: float) -> float:
    """How alike two figures a day apart are, 0 to _MOST_ALIKE, from each reading and the next."""
    pairs = len(rest) - 1
    if pairs < _PAIRS:
        return 0.0
    found = sum(a * b for a, b in zip(rest, rest[1:])) / pairs / (squares / len(rest))
    found += (1 + _PRIOR * found) / pairs
    apart = (at[-1] - at[0]) / pairs
    return min(_MOST_ALIKE, max(0.0, found) ** (1 / apart))


def _limit(free: float) -> float:
    """Student's t at 95%, two sided, by its series in 1/free."""
    z = 1.959964
    return (z + (z ** 3 + z) / (4 * free) + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * free ** 2)
            + (3 * z ** 7 + 19 * z ** 5 + 17 * z ** 3 - 15 * z) / (384 * free ** 3))


def claim(points: Iterable[Point], small: float | Fraction | None) -> int | None:
    """What may be said of the difference: 1 the first side tends to be higher, -1 lower, 0 neither, None too few days or
    spells to tell. Of 0 slight says whether there is one all the same. small: the least difference that matters for the thing.
    With none there is no claim. The two averages, which a person is shown, and the step once a drift is out both have to pass
    it, on the same side."""
    held = list(points)
    if small is None or not enough(held):
        return None
    side = clear(_by_day(held), small)
    return side if side * _gap(held) > small else 0


class Slight(NamedTuple):
    """A difference that is there and small. size: how big, in the thing's own unit, more than 0 and never over the least that
    matters. of: what it is the size of, a name of SIZES."""
    size: float | Fraction
    of: str


def slight(points: Iterable[Point], small: float | Fraction | None, shown: float | Fraction | None = None) -> Slight | None:
    """The difference claim says nothing of because it is small, None where there is none that is more than luck, or where it
    is no small one. claim takes the averages and the step once a drift is out, both over small on the same side. So of two on
    the same side one at least is small here, and the first that is says how big the difference is. shown: how far the first
    side is over the other by the two figures a person is shown, where those are not the averages of the points."""
    held = list(points)
    if small is None or not enough(held):
        return None
    gap, step = _gap(held), _over_luck(_by_day(held))
    sizes = {"shown": gap if shown is None else shown, "average": gap, "step": step}
    if any(size * step <= 0 for size in sizes.values()):
        return None
    return next((Slight(abs(size), of) for of, size in sizes.items() if abs(size) <= small), None)


def small_words(size: str | None, of: str) -> str:
    """What is said of a small difference, by its size in words, None for one that is under what the figures are shown to."""
    return f"{SMALL}: {SIZES[of].format(size or 'less than these figures show')}"


def _gap(held: list[Point]) -> Fraction:
    """How far the average of the first side is over that of the other."""
    sides = {side: [Fraction(value) for _, on, value in held if on is side] for side in (True, False)}
    return sum(sides[True]) / len(sides[True]) - sum(sides[False]) / len(sides[False])


def _by_day(points: Iterable[Point]) -> list[Point]:
    """One point for each side of a day, the average of its figures there: the sets of a workout are alike, so 5 of them are
    no 5 separate signs of a difference."""
    held: dict[tuple[date, bool], list[Fraction]] = {}
    for day, side, value in points:
        held.setdefault((day, bool(side)), []).append(Fraction(value))
    return [(day, side, sum(some) / len(some)) for (day, side), some in held.items()]
