"""The targets a person had on a past day (contract figures-phase-1, 1b). The account's own row holds the targets as they
are now; target_change holds what they were, one row a target and day of change.

changed(s, user, values)   update_settings', before it sets them: each target that moves is written down, dated the
                           person's own day, in the zone they have as they make the change. The first time a target
                           moves, the value it had is written too with no day: it held before, since when is not known.
                           A second change on one day takes the place of the first. A target cleared changes to none.
held(s, user) -> Held      what every target was: held.on(day) gives {target: value or None} for one day, and
                           held.earlier(first, last) the stretches of days that had others than those of now.
                           held.met(name, figures) counts the days or weeks that met one, each by the target it had, and
                           held.of(name, days) says what it was (contract 1o). OF: the six, by the thing each is about.

Today and a day to come take the account's own row, which is the last change by its nature. A target nobody has changed
since these rows are kept has no row, and reads as it is now on every day, as it did before. A change dated after the
person's today, for one who has moved west since, is today's (metrics.on_or_before). One put back on its own day is no
change.

Kept once every store has switched (shape_store.active). With them not switched nothing is written, and every day reads
the targets of now."""
import operator
from bisect import bisect_right
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from itertools import groupby
from typing import NamedTuple

from sqlalchemy import select

from app import db, metrics, shape_store, users
from app.models import User
from app.shape_store import TargetChange
from migrations.shapes_v1 import TARGETS  # account.TARGETS, as the table's own rule names them


class Target(NamedTuple):
    """column: where it is kept. word: its name. side: a figure on it or on this side of it meets it. days: how many days it
    is for."""
    column: str
    word: str
    side: str
    days: int


SIDES = {"or less": operator.le, "or more": operator.ge}
OF = {thing: Target(column, *rest) for column, (thing, *rest) in zip(TARGETS, (
    ("food", "Calorie target", "or less", 1), ("protein", "Protein target", "or more", 1),
    ("carbs", "Carbs target", "or more", 1), ("fat", "Fat target", "or more", 1),
    ("workouts", "Workout target", "or more", 7), ("cardio", "Cardio target", "or more", 7)), strict=True)}


def changed(s, user: User, values: dict) -> None:
    """The targets in values that are not what the account holds, written down. In the caller's locked transaction and
    before any of them is set."""
    moved = {name: values[name] for name in TARGETS if name in values and values[name] != getattr(user, name)}
    if not moved or not shape_store.active():
        return
    today, now = users.today_for(user), db.utcnow()
    kept = {(row.name, row.from_date): row for row in _rows(s, user.id) if row.name in moved}
    for (name, day), row in kept.items():
        if day is not None and day > today:  # the person's day went back with their zone: this change comes after it
            s.delete(row)
    known = {name for name, _ in kept}
    for name, value in moved.items():
        if name not in known:
            s.add(TargetChange(user_id=user.id, name=name, value=getattr(user, name), from_date=None, created_at=now))
        same_day = kept.get((name, today))
        if same_day is not None:
            same_day.value, same_day.created_at = value, now
        else:
            s.add(TargetChange(user_id=user.id, name=name, value=value, from_date=today, created_at=now))
    s.flush()


def _rows(s, user_id: int) -> list[TargetChange]:
    return list(s.scalars(select(TargetChange).where(TargetChange.user_id == user_id)))


class Held:
    """Every target on every day, for one person."""

    def __init__(self, user, rows=(), today: date | None = None):
        self.now = {name: getattr(user, name) for name in TARGETS}
        self.today = today
        self._first = {row.name: row.value for row in rows if row.from_date is None}
        dated: dict[str, dict[date, float | None]] = {}
        for row in sorted((r for r in rows if r.from_date is not None), key=lambda r: r.from_date):
            dated.setdefault(row.name, {})[metrics.on_or_before(row.from_date, today)] = row.value
        self._later = {name: [change for change, before in zip(days.items(), [self._first.get(name), *days.values()])
                              if change[1] != before] for name, days in dated.items()}

    def on(self, day: date) -> dict:
        """{target: its value that day, or None for no target}."""
        if not self._later or day >= self.today:
            return dict(self.now)
        return {name: self._then(name, day) for name in TARGETS}

    def earlier(self, first: date, last: date) -> list[tuple[date, date, dict]]:
        """(first day, last day, {target: its value then}) of each stretch of days in the range whose targets were not
        those of now, in order, each with the targets that differ and no other."""
        starts = sorted({first, *(day for changes in self._later.values() for day, _ in changes if first < day <= last)})
        out = []
        for i, start in enumerate(starts):
            end = starts[i + 1] - timedelta(days=1) if i + 1 < len(starts) else last
            if self.today is not None and end >= self.today:
                end = self.today - timedelta(days=1)
            other = {name: value for name, value in self.on(start).items() if value != self.now[name]}
            if not other or end < start:
                continue
            if out and out[-1][2] == other and out[-1][1] == start - timedelta(days=1):
                out[-1] = (out[-1][0], end, other)
            else:
                out.append((start, end, other))
        return out

    def met(self, name: str, figures: Mapping[date, float]) -> tuple[int, int, int]:
        """(how many met the target, how many had one, how many had none) of these figures, each by the target of its day. A
        figure of several days is given by the last of them."""
        target = OF[name]
        aims = [(figure, self.on(day)[target.column]) for day, figure in figures.items()]
        judged = [SIDES[target.side](figure, aim) for figure, aim in aims if aim is not None]
        return sum(judged), len(judged), len(aims) - len(judged)

    def of(self, name: str, days: Iterable[date]) -> list[tuple[float | None, date | None]]:
        """(the target, the day it was set) for each target these days had, in order, each change its own. (None, the day)
        is one cleared. The day is None where it is not known: before the first change that was kept."""
        column = OF[name].column
        held = groupby((self.on(day)[column], self._since(column, day)) for day in sorted(days))
        return [one for one, _ in held if one != (None, None)]  # neither a target nor one cleared

    def _since(self, column: str, day: date) -> date | None:
        later = self._later.get(column, [])
        at = bisect_right(later, day, key=lambda change: change[0])
        return later[at - 1][0] if at else None

    def _then(self, name: str, day: date):
        later = self._later.get(name)
        if later is None:
            return self.now[name]
        at = bisect_right(later, day, key=lambda change: change[0])
        return _plain(later[at - 1][1] if at else self._first.get(name))


def _plain(value):
    """A kept value as the account's own row holds it: a whole number, for every target is one."""
    return int(value) if value is not None and float(value).is_integer() else value


def held(s, user: User, today: date) -> Held:
    """today: the one day the whole answer is worked out on, so midnight never falls inside it."""
    if not shape_store.active():
        return Held(user)
    return Held(user, _rows(s, user.id), today)
