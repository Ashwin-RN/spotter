"""Four rules every reader of days shares: where a record breaks off, which days of food count as whole, that today is not
over (contract figures-phase-1, 1m), and where a line has a hole (1o).

Pure: no database, no clock. A caller hands over days and gets days back."""
from bisect import bisect_left
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from statistics import median, median_low

BREAK_DAYS = 21  # a gap is a break when it is longer than this
BREAK_TIMES = 3  # and longer than this many times the person's usual gap for the same thing
HOLE_DAYS = 7    # a hole in a line is no shorter than this
HOLE_TIMES = 2   # and the figures on its two sides are this many times the usual gap apart, or more
AVERAGE_DAYS = 4  # whole days that an average needs (library/data.md)
WHOLE_DAYS = 4   # in a Monday to Sunday week with this many days said to be whole, only those days count

ALL, PART, NOTHING = "all", "part", "nothing"  # what a person says of a day's food
# Why a day's food is in no average, in the words an answer gives.
NOT_OVER, NONE_LOGGED, NOT_SAID = "not over yet", "nothing logged", "not said to be whole"
WHY = {PART: "only part logged", NOTHING: "food logged on a day said to be of nothing eaten"}


def break_after(days: Iterable[date]) -> float:
    """The longest gap, in days, that is still no break in this record."""
    held = sorted(set(days))
    gaps = [(b - a).days for a, b in zip(held, held[1:])]
    return max(BREAK_DAYS, BREAK_TIMES * median(gaps)) if gaps else BREAK_DAYS


def runs(days: Iterable[date]) -> list[list[date]]:
    """The days in order, cut wherever the record breaks off."""
    held = sorted(set(days))
    longest, out = break_after(held), []
    for day in held:
        if out and (day - out[-1][-1]).days <= longest:
            out[-1].append(day)
        else:
            out.append([day])
    return out


def breaks(days: Iterable[date]) -> list[date]:
    """The last day before each time the record breaks off, in order. Of all the days a thing was logged, whichever of them a
    line shows: from the shown days alone, a record would break off otherwise in every period."""
    return [run[-1] for run in runs(days)[:-1]]


def parted(points: Iterable[tuple], ends: Iterable[date]) -> list[list[tuple]]:
    """A line in as many as its record breaks into. points: (day, ...) in order. ends: breaks'. A part with no point in it is
    none."""
    held, out = sorted(ends), {}
    for point in points:
        out.setdefault(bisect_left(held, point[0]), []).append(point)
    return list(out.values())


def between(one: date, other: date) -> tuple[date, date]:
    """The first and the last day of those between two: what a gap is named by, and counted by."""
    return one + timedelta(days=1), other - timedelta(days=1)


def current_run(days: Iterable[date], today: date) -> list[date]:
    """The days since the last break; none when the record has been silent for a break up to today."""
    held = sorted({d for d in days if d <= today})
    if not held or (today - held[-1]).days > break_after(held):
        return []
    return runs(held)[-1]


def holes(days: Iterable[date], mark: int = 1) -> list[tuple[date, date]]:
    """(first day, last day) of each stretch of a line with no figure between two that have one, in order, where the thing
    is usually there more often than that. days: those with a figure. mark: how many days one mark of the line is, for a
    shorter stretch leaves none of them empty. It goes by the length and not by which marks are empty, so the stretches and
    their days are the same however a period cuts its weeks."""
    held = sorted(set(days))
    gaps = [((b - a).days, *between(a, b)) for a, b in zip(held, held[1:])]
    usual = median_low([apart for apart, _, _ in gaps] or [0])
    return [(first, last) for apart, first, last in gaps if apart > max(HOLE_DAYS, mark) and apart >= HOLE_TIMES * usual]


def not_over(today: date | None, said: Mapping[date, str]) -> set[date]:
    """Today, while its sum can still grow, else no day. It is asked of what adds up through a day: food with everything in
    it, water and steps. Any other entry is whole when it is logged. today: the person's own date, or None for a reader
    that takes every day as over. said: what the person said of a day's food; nothing is ever said of water or steps.
    Food said to be all is over, and so is a day of nothing eaten."""
    return set() if today is None or said.get(today) in (ALL, NOTHING) else {today}


def food_days(logged: Iterable[date], said: Mapping[date, str], today: date | None = None) -> set[date]:
    """The days whose food can be averaged. logged: days with food in the record. said: what the person said of a day.
    today: as not_over takes it. The same rule gives the days of water and of steps, of which nothing is said.

    A day said to be part is never one. A day said to be all needs food logged on it: with none, its figure is not known.
    A day of nothing eaten counts, as 0, and with food logged on it nobody can call it whole: it is none. A day nobody
    spoke of counts when food is logged, but not in a week that holds WHOLE_DAYS or more days said to be whole, and not
    while it is not over."""
    logged = set(logged)
    whole = {d for d in logged if said.get(d) == ALL} | {d for d, word in said.items() if word == NOTHING and d not in logged}
    weeks: dict[date, int] = {}
    for day in whole:
        weeks[_monday(day)] = weeks.get(_monday(day), 0) + 1
    unsaid = logged - said.keys() - not_over(today, said)
    return whole | {d for d in unsaid if weeks.get(_monday(d), 0) < WHOLE_DAYS}


def left_out(logged: Iterable[date], said: Mapping[date, str], today: date | None = None) -> dict[date, str]:
    """{day: why}, in order: the days food_days leaves out of those somebody logged food on or said to be all of it."""
    logged, open_ = set(logged), not_over(today, said)
    others = (logged | {d for d, word in said.items() if word == ALL}) - food_days(logged, said, today)
    return {day: NOT_OVER if day in open_ else NONE_LOGGED if day not in logged else WHY.get(said.get(day), NOT_SAID)
            for day in sorted(others)}


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())
