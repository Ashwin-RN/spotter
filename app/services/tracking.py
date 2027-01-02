"""What a person tracks, and with which figures: 1 answer for the page "What you track", for the number beside its row on Progress, and
for whoever asks later. It adds nothing up: an amount is amounts.of_days', a count amounts.count_by_day's, a day of food food.day_sums',
and a target what targets.held says.

shown(s, user, today)  their own things that they track, then what Spotter knows by itself and they have ever logged: food and its 3
                       macros, body weight, measurements, and numbers of their own. Those with a target come first.
count(s, user, today)  how many rows that is, with no figure of them worked out.
Tracked.kept           the names of what a food or a pill of theirs holds that they do not track.

A Row has the 7 days up to today. A day is 1 of 4 things: a figure, a figure with something of it not known (torn), not known, or
nothing logged, which is never a 0. reading: it does not add up, as a weight does not, so its figure is the last one there is, however
long ago, and since says of which day. week: of a target for a week, the days since Monday."""
from collections.abc import Callable, Iterable, Mapping
from datetime import date, timedelta
from functools import cached_property, partial
from itertools import chain
from typing import NamedTuple

from sqlalchemy import func, select

from app import day_rules, formatting, measure_store, metrics, pieces, rules, users, whole
from app.fitness_store import FoodLog
from app.look import figure_of
from app.models import User
from app.services import amounts, body, days, food, happened, measure, measurements, places, targets, things
from app.thing_store import Thing

DAYS = 7
NOTHING = whole.Sum()
NONE_EATEN = whole.Sum(0, 0, 0, 1)  # they said that they ate nothing: known, and 0


class Day(NamedTuple):
    """held: of nothing where nothing is logged. torn: whether not all of the day is known."""
    on: date
    held: whole.Sum
    torn: bool = False


class Row(NamedTuple):
    """id: as a limit and a look name it. say: a figure in words. now: that of today, of this week, or the last reading's, on the day
    since, None where there is none. aim: what the target is, None without one. less: whether it is one to stay under. week: what the
    days since Monday come to, where the target is for a week. counts: what counts for it, "" where nothing has to be said."""
    id: str
    name: str
    days: tuple[Day, ...]
    say: Callable[[float], str]
    now: dict | None
    since: date
    reading: bool = False
    aim: float | None = None
    less: bool = False
    goal: str = ""
    week: whole.Sum | None = None
    counts: str = ""


class Tracked(NamedTuple):
    shown: tuple[Row, ...]
    kept: tuple[str, ...]


COUNTS = {things.IN_FOOD_TOO: "Food and pills", things.WHEN_TAKEN: "Pills only"}


def shown(s, user: User, today: date) -> Tracked:
    read = _Read(s, user, today)
    return Tracked(tuple(sorted((row() for row in read.rows()), key=lambda row: row.aim is None)), tuple(read.kept()))


def count(s, user: User, today: date) -> int:
    return sum(1 for _ in _Read(s, user, today).rows())


class _Read:
    """rows says which rows there are, and each is worked out when it is called."""

    def __init__(self, s, user: User, today: date):
        self.s, self.user, self.today = s, user, today
        self.first = today - timedelta(days=DAYS - 1)
        self.things = s.scalars(select(Thing).where(Thing.user_id == user.id, Thing.same_as.is_(None), Thing.deleted_at.is_(None))
                                .order_by(Thing.id)).all()

    @cached_property
    def aims(self) -> targets.Held:
        return targets.held(self.s, self.user, self.today)

    @cached_property
    def in_food(self) -> Mapping[int, date]:
        return things.food_from(self.s, self.user.id, self.today)

    @cached_property
    def part(self) -> set[date]:
        """The days whose food they said is not all logged."""
        said = days.said(self.s, self.user.id, self.first, self.today, self.today).get(days.FOOD, {})
        return {day for day, word in said.items() if word == day_rules.PART}

    def rows(self) -> Iterable[Callable[[], Row]]:
        return chain(self.own(), self.eaten(), self.weighed(), self.measured(), self.numbers())

    def kept(self) -> Iterable[str]:
        return (thing.name for thing in self.things if thing.sort == things.SUBSTANCE and thing.followed == things.NOT_FOLLOWED)

    def _row(self, id_: str, name: str, unit: str, say: Callable[[float], str], sums: Mapping[date, whole.Sum], *, part=lambda day: False,
             reading: bool = False, counts: str = "") -> Row:
        """sums: of the days that have any, and of a reading every day it was ever read."""
        week = [self.first + timedelta(days=n) for n in range(DAYS)]
        held = tuple(Day(day, sums.get(day, NOTHING), day in sums and (bool(sums[day].without) or part(day))) for day in week)
        since = max(sums, default=self.today) if reading else self.today
        now, row = sums.get(since, NOTHING), Row(id_, name[:1].upper() + name[1:], held, say, None, since, reading, counts=counts)
        if (target := self.aims.every.get(id_)) and (aim := self.aims.aim(id_)) is not None:
            less = not self.aims.least(id_)
            row = row._replace(aim=float(aim), less=less, goal=" ".join((
                "At most" if less else "At least", target.show(aim), "a week" if target.days == 7 else "a day")))
            if target.days == 7:
                now = whole.together(*(day.held for day in held if day.on >= metrics.week_start(self.today)))
                row = row._replace(week=now)
        return row._replace(now=whole.figure(now, unit, say) if now.of else None)

    def own(self) -> Iterable[Callable[[], Row]]:
        return (partial(self._own, thing) for thing in self.things if thing.followed != things.NOT_FOLLOWED)

    def _own(self, thing: Thing) -> Row:
        """What is theirs, by the same function that a card and an answer ask."""
        held_in = thing.sort == things.SUBSTANCE
        found = (amounts.of_days if held_in else amounts.count_by_day)(self.s, self.user, thing, self.first, self.today, self.today)
        in_food = amounts.in_food_on(self.s, self.user, thing, self.today)
        return self._row(things.id_of(thing), thing.name, thing.unit or "", lambda v: formatting.amount(v, thing.unit),
                         dict.fromkeys(found.counted.nothing, NONE_EATEN) | {day: total.every for day, total in found.sums.items()},
                         part=lambda day: held_in and day in self.part and in_food(day),
                         counts=COUNTS[thing.followed] if thing.id in self.in_food else "")

    def eaten(self) -> Iterable[Callable[[], Row]]:
        columns = tuple(places.COLUMN_OF.items())
        ever = self.s.execute(select(*(func.count(getattr(FoodLog, column)) for _, column in columns)).where(
            FoodLog.user_id == self.user.id, FoodLog.deleted_at.is_(None))).one()
        return (partial(self._ate, word, column) for (word, column), some in zip(columns, ever) if some)

    @cached_property
    def food_by_day(self) -> dict[date, Mapping[str, whole.Sum]]:
        by: dict[date, list] = {}
        for entry in self.s.scalars(select(FoodLog).where(
                FoodLog.user_id == self.user.id, FoodLog.deleted_at.is_(None), FoodLog.date >= self.first).order_by(FoodLog.id)):
            by.setdefault(metrics.on_or_before(entry.date, self.today), []).append(entry)
        nothing = days.food(self.s, self.user.id, self.first, self.today, self.today).nothing
        return dict.fromkeys(nothing, dict.fromkeys(places.WORD_OF, NONE_EATEN)) | {day: food.day_sums(some) for day, some in by.items()}

    def _ate(self, word: str, column: str) -> Row:
        id_ = figure_of(word)
        return self._row(id_, word, pieces.piece(id_).unit, targets.OF[id_].show,
                         {day: held[column] for day, held in self.food_by_day.items()}, part=self.part.__contains__)

    def weighed(self) -> Iterable[Callable[[], Row]]:
        units = users.units_for(self.user)
        by = dict(body.by_day([(row.date, row.kg) for row in body.weigh_ins(self.s, self.user.id, self.today)], self.today))
        if by:
            yield partial(self._reading, "weight", "Body weight", units.weight, lambda kg: formatting.show(kg, "weigh_in", units=units), by)

    def _reading(self, id_: str, name: str, unit: str, say: Callable[[float], str], by: Mapping[date, float]) -> Row:
        return self._row(id_, name, unit, say, {day: whole.Sum(float(value), 0, 0, 1) for day, value in by.items()}, reading=True)

    def measured(self) -> Iterable[Callable[[], Row]]:
        by: dict[str, dict[date, float]] = {}
        for day in measure_store.days(self.s, self.user.id, today=self.today):
            by.setdefault(day.kind, {})[day.date] = day.value
        for kind in (kind for kind in rules.MEASUREMENTS if kind in by):
            row = self._reading if kind not in measure.ADDING else self._sums
            yield partial(row, rules.link_name(kind), measurements.kind_word(kind), rules.MEASUREMENTS[kind][0],
                          lambda v, kind=kind: measurements.shown(kind, v), by[kind])

    def _sums(self, id_: str, name: str, unit: str, say: Callable[[float], str], by: Mapping[date, float]) -> Row:
        return self._row(id_, name, unit, say, {day: whole.Sum(float(value), 0, 0, 1) for day, value in by.items()})

    def numbers(self) -> Iterable[Callable[[], Row]]:
        for name, title, line in happened.every_number(self.s, self.user, self.today):
            top = happened.SCORES[name].top if name in happened.SCORES else None
            yield partial(self._reading, name, title, line.unit or "", lambda v, unit=line.unit, top=top: happened.amount(float(v), unit, top), line.days)
