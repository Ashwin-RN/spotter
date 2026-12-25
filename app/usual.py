"""A person's usual range: what a figure has been on most of the last 28 days (contract figures-phase-3, 3g).

Pure: no database, no clock. It is said as what was, never as a chance. Days next to each other are alike, so the day after
is outside more often than the days counted are: on made-up records of 20 to 28 days where nothing changes, 19 to 32 of 100
against 11 to 15. Three days in a row, each by its own range, are all outside in up to 13 of 100, so a row is stated and never
called a sign of anything.

usual(figures, today, logged=None, so_far=False) -> Usual | Short
"""
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta

from app import day_rules

WINDOW_DAYS = 28  # the range is of the last 28 days before today
LEAST_DAYS = 20   # with fewer that have a figure there is none

DAYS = "days"     # what a Count is of


@dataclass(frozen=True)
class Count:
    """One thing a figure rests on: what, how many there are, and how many it takes."""
    what: str
    have: int
    need: int

    @property
    def missing(self) -> int:
        return max(0, self.need - self.have)


@dataclass(frozen=True)
class Short:
    """No figure, as there is too little for one. counts: all it rests on, in order, those there are enough of too."""
    counts: tuple[Count, ...]


@dataclass(frozen=True)
class Usual:
    """low, high: the two ends, both in the range. days: how many days it is of, the first and the last of them beside it.
    inside: how many of those are in it, which a tie at an end makes more. today: today's own figure, or None. side: 1 when
    it is above the range, -1 below, 0 in it, None when that can not be said. row: the days up to today that were all
    outside on one side, each by its own usual range, as it would have been said on that day. Where today can not be
    judged they end yesterday."""
    low: float
    high: float
    days: int
    first: date
    last: date
    inside: int
    today: float | None
    side: int | None
    row: tuple[date, ...]


def rank(days: int) -> int:
    """Which lowest and which highest day the range ends at: a tenth of one more than the days, a half rounded up, as every
    number is. 3 of 28, 2 of 20."""
    return (days + 1 + 5) // 10


def usual(figures: Mapping[date, float], today: date, logged: Iterable[date] | None = None,
          so_far: bool = False) -> Usual | Short:
    """The range of the days before today. figures: one for each day that has one, today's too. logged: every day the thing
    was logged, for a thing some of whose days have no figure here, as food has: a record breaks off where nothing was
    logged. so_far: today's figure can still grow (day_rules.not_over), so it is above the range or it can not be said."""
    run = day_rules.current_run(figures if logged is None else logged, today)
    since = run[0] if run else today

    def before(day: date) -> list[date]:
        back = (day - timedelta(days=n) for n in range(WINDOW_DAYS, 0, -1))
        return [d for d in back if d >= since and d in figures]

    def side(day: date) -> int | None:
        held = before(day)
        if day not in figures or len(held) < LEAST_DAYS:
            return None
        low, high = _ends([figures[d] for d in held])
        way = (figures[day] > high) - (figures[day] < low)
        return None if so_far and day == today and way != 1 else way

    held = before(today)
    if len(held) < LEAST_DAYS:
        return Short((Count(DAYS, len(held), LEAST_DAYS),))
    low, high = _ends([figures[d] for d in held])
    now = side(today)
    day = today if now is not None else today - timedelta(days=1)
    way, row = side(day), []
    while way and side(day) == way:
        row.append(day)
        day -= timedelta(days=1)
    return Usual(low, high, len(held), held[0], held[-1], sum(low <= figures[d] <= high for d in held),
                 figures.get(today), now, tuple(reversed(row)))


def _ends(values: list[float]) -> tuple[float, float]:
    """The r-th lowest and the r-th highest."""
    held, r = sorted(values), rank(len(values))
    return held[r - 1], held[-r]
