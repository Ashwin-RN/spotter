"""The targets a person had on a past day (contract figures-phase-1, 1b). The account's own row holds the targets as they
are now; target_change holds what they were, one row a target and day of change.

changed(s, user, values)   update_settings', before it sets them: each target that moves is written down, dated the
                           person's own day, in the zone they have as they make the change. The first time a target
                           moves, the value it had is written too with no day: it held before, since when is not known.
                           A second change on one day takes the place of the first. A target cleared changes to none.
held(s, user) -> Held      what every target was: held.on(day) gives {target: value or None} for one day, and
                           held.earlier(first, last) the stretches of days that had others than those of now.

Today and a day to come take the account's own row, which is the last change by its nature. A target nobody has changed
since these rows are kept has no row, and reads as it is now on every day, as it did before.

Kept once every store has switched (shape_store.active). With them not switched nothing is written, and every day reads
the targets of now."""
from bisect import bisect_right
from datetime import date, timedelta

from sqlalchemy import select

from app import db, shape_store, users
from app.models import User
from app.shape_store import TargetChange
from migrations.shapes_v1 import TARGETS  # account.TARGETS, as the table's own rule names them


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
        self._later: dict[str, list] = {}
        for row in sorted((r for r in rows if r.from_date is not None), key=lambda r: r.from_date):
            self._later.setdefault(row.name, []).append((row.from_date, row.value))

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
