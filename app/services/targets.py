"""The amounts a person keeps to, a day or a week: food, protein, carbs, fat, workouts, cardio, steps, sleep and water, each a row
of OF. What each is now, what it was on a past day, and the one way to set one (contracts figures-phase-1, 1b, and one-way-in).

held(s, user, today) -> Held   what every one was: held.on(day) gives {target: value or None} for one day, and
                           held.earlier(first, last) the stretches of days that had others than those of now.
                           held.met(name, figures) counts the days or weeks that met one, each by the target it had, and
                           held.of(name, days) says what it was (contract 1o). held.changes(name) is each value from its day.
now(s, user)               {thing: its value} of those that are set
said(thing, value)         "10,000 steps a day or more", in one way everywhere
check(thing, value)        a value as it is kept, or what is wrong with it
put(s, user, thing, value, by) -> bool   sets one, None takes it away: whether anything changed. In the caller's locked transaction.
settings(user), aim(user, thing)   the six that are settings of the account too, and one of them
changed(s, user, values)   put's, before it sets one of those six: each that moves is written down, dated the
                           person's own day, in the zone they have as they make the change. The first time one
                           moves, the value it had is written too with no day: it held before, since when is not known.
                           A second change on one day takes the place of the first. A target cleared changes to none.

Where one is kept. Six are columns of the account's own row, with what they were in target_change. Those with a kind of their own
(Target.measured) are a plan_goal row of the kind amount, one a person and thing for good: dropped when it is taken away, open again
when it is set again, and what it was is in plan_change, as for any goal. Whoever reads one goes by this module, never by where it is.

Today and a day to come take what is kept now, which is the last change by its nature. A target nobody has changed
since these rows are kept has no row, and reads as it is now on every day, as it did before. A change dated after the
person's today, for one who has moved west since, is today's (metrics.on_or_before). One put back on its own day is no
change."""
import operator
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping
from datetime import date, timedelta
from itertools import groupby
from typing import NamedTuple

from sqlalchemy import select

from app import db, details, formatting, metrics, rules, users
from app.fitness_store import AMOUNT, PlanChange, PlanGoal, kind_of, note_changes, plan_facts
from app.models import User
from app.services import common
from app.shape_store import TargetChange
from migrations.shapes_v1 import TARGETS  # account.TARGETS, as the table's own rule names them


class Target(NamedTuple):
    """column: its name in an answer, and for the six where it is kept. word: its name. side: a figure on it or on this side of it
    meets it. days: how many days it is for. unit: how it is said (rules.UNIT_QUANTITIES, formatting). measured: the kind of
    measurement a day's figure of it is."""
    column: str
    word: str
    side: str
    days: int
    quantity: str
    measured: str | None = None


SIDES = {"or less": operator.le, "or more": operator.ge}
OF = {thing: Target(column, *rest) for column, (thing, *rest) in zip(TARGETS, (
    ("food", "Calorie target", "or less", 1, "kcal"), ("protein", "Protein target", "or more", 1, "grams"),
    ("carbs", "Carbs target", "or more", 1, "grams"), ("fat", "Fat target", "or more", 1, "grams"),
    ("workouts", "Workout target", "or more", 7, "count"),
    ("cardio", "Cardio target", "or more", 7, "week_minutes")), strict=True)} | {
    "steps": Target("steps_per_day", "Steps target", "or more", 1, "steps", "steps"),
    "sleep": Target("sleep_hours_per_day", "Sleep target", "or more", 1, "hours", "sleep_hours"),
    "water": Target("water_ml_per_day", "Water target", "or more", 1, "ml", "water_ml")}
COLUMNS = tuple(target.column for target in OF.values())
THINGS = {target.column: thing for thing, target in OF.items()}
NAMED = {"workouts": "workout", "protein": "of protein", "carbs": "of carbs", "fat": "of fat", "cardio": "of cardio",
         "sleep": "of sleep", "water": "of water"}  # what follows a figure whose unit does not say what it is of


def said(thing: str, value: float) -> str:
    """"2,000 kcal a day or less", "4 workouts a week or more", "8 h of sleep a day or more"."""
    target = OF[thing]
    word = NAMED.get(thing, "")
    if target.quantity == "count":
        word = word if value == 1 else thing
    per = "a week" if target.days == 7 else "a day"
    return " ".join(filter(None, (formatting.show(value, target.quantity), word, per, target.side)))


def check(thing: str, value) -> tuple[float | int | None, dict | None]:
    target = OF[thing]
    if target.measured:
        return rules.measurement_value(target.measured, value)
    kept, err = rules.bounded(target.column, value)
    return kept, err and {**err, **{part: err[part].replace(target.column, "target_value") for part in ("message", "fix")}}


def _rows_of(s, user_id: int) -> dict[str, PlanGoal]:
    """{thing: its row} of the amounts that have one, those taken away too."""
    return _by_thing(s.scalars(select(PlanGoal).where(PlanGoal.user_id == user_id, PlanGoal.kind == AMOUNT).order_by(PlanGoal.id)))


def _by_thing(rows: Iterable[PlanGoal]) -> dict[str, PlanGoal]:
    return {thing_of(row): row for row in rows}


def row(s, user_id: int, thing: str) -> PlanGoal | None:
    """The row an amount has, one taken away too. None for one that never was, and for the six the account holds."""
    return _rows_of(s, user_id).get(thing)


def thing_of(row: PlanGoal) -> str:
    """What an amount's row is of."""
    return details.load(row.details)["of"]


def put(s, user: User, thing: str, value: float | None, by: str) -> bool:
    target = OF[thing]
    if not target.measured:
        if aim(user, thing) == value:
            return False
        changed(s, user, {target.column: value})
        setattr(user, target.column, value)
        s.flush()
        return True
    row, today = _rows_of(s, user.id).get(thing), users.today_for(user)
    if row is None:
        if value is not None:
            s.add(PlanGoal(user_id=user.id, kind=AMOUNT, unit=rules.MEASUREMENTS[target.measured][0], start_value=0.0,
                           start_date=today, direction="down" if target.side == "or less" else "up", target_value=value,
                           status="open", text="", details=details.dump({"of": thing})))
            s.flush()
        return value is not None
    new = {"target_value": row.target_value if value is None else value, "status": "dropped" if value is None else "open"}
    if all(getattr(row, column) == held for column, held in new.items()):
        return False
    before = plan_facts(row)
    common.keep_version(s, row, by)
    for column, held in {**new, "closed_at": db.utcnow() if value is None else None}.items():
        setattr(row, column, held)
    s.flush()
    note_changes(s, row, today, before)
    s.flush()
    return True


def settings(user: User) -> dict[str, int | None]:
    """{column: value or None} of the six that are settings of the account too, by the names whoami, the form and the export have
    for them. Nothing else reads where they are kept."""
    return {name: getattr(user, name) for name in TARGETS}


def aim(user: User, thing: str) -> int | None:
    """What one of those six is now, None for none."""
    return settings(user)[OF[thing].column]


def cleared(user: User) -> list[str]:
    """Takes the six away, with the account's record: the columns that held one. What they were goes with its own rows."""
    held = [name for name, value in settings(user).items() if value is not None]
    for name in held:
        setattr(user, name, None)
    return held


def now(s, user: User, rows: Iterable[PlanGoal] | None = None) -> dict[str, float]:
    """rows: the amounts' own rows, for a caller that has read the open ones already."""
    every = _now(user, _rows_of(s, user.id) if rows is None else _by_thing(rows))
    return {thing: held for thing, target in OF.items() if (held := every.get(target.column)) is not None}


def amounts(s, user: User, rows: Iterable[PlanGoal] | None = None) -> dict[str, dict[str, str]]:
    """{amounts: {thing: what it is, in words}} for an answer, {} with none set. rows as now's."""
    held = {thing: said(thing, value) for thing, value in now(s, user, rows).items()}
    return {"amounts": held} if held else {}


def _now(user, rows: Mapping[str, PlanGoal]) -> dict[str, float | None]:
    """{target: its value or None}: the six of the account, and each of the others that was ever set."""
    return settings(user) | {
        OF[thing].column: _plain(row.target_value) if row.status == "open" else None for thing, row in rows.items()}


def changed(s, user: User, values: dict) -> None:
    """The targets in values that are not what the account holds, written down. In the caller's locked transaction and
    before any of them is set."""
    moved = {name: values[name] for name in TARGETS if name in values and values[name] != getattr(user, name)}
    if not moved:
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


def _dated(row: PlanGoal, changes: Iterable[PlanChange]) -> dict[date | None, float | None]:
    """{the day, None where nobody knows it: the value from then on} of an amount's row. changes: its own, the newest first. One made
    before another is never dated after it, as it is when the person's day went back with their zone between the two."""
    value, status, out, latest = row.target_value, row.status, {}, date.max
    held = lambda: value if status == "open" else None  # noqa: E731
    for change in changes:
        latest = min(latest, change.on_date)
        out.setdefault(latest, held())  # of two on one day, the later
        if change.field == "target_value":
            value = float(change.old)
        elif change.field == "status":
            status = change.old
    out.setdefault(None if details.load(row.details).get("before") else min(latest, row.start_date), held())
    return out


def meets(name: str, figure: float, aim: float, seen: Callable[[float], float] = float) -> bool:
    """Whether a figure is on the right side of a target. The one judgment of it."""
    return SIDES[OF[name].side](seen(figure), seen(aim))


class Held:
    """Every target on every day, for one person. now: {target: its value or None}. changed_on: {target: {day: the value from then
    on}}, None for the day of one that held before anything was written down."""

    def __init__(self, now: Mapping[str, float | None], changed_on: Mapping[str, Mapping[date | None, float | None]], today: date):
        self.now, self.today = dict(now), today
        self._first = {name: days[None] for name, days in changed_on.items() if None in days}
        dated: dict[str, dict[date, float | None]] = {}
        for name, days in changed_on.items():
            for day in sorted(day for day in days if day is not None):
                dated.setdefault(name, {})[metrics.on_or_before(day, today)] = days[day]
        self._later = {name: [change for change, before in zip(days.items(), [self._first.get(name), *days.values()])
                              if change[1] != before] for name, days in dated.items()}

    def on(self, day: date) -> dict:
        """{target: its value that day, or None for no target}. One that was never set may be absent: aim has any."""
        if not self._later or day >= self.today:
            return dict(self.now)
        return {name: self._then(name, day) for name in self.now}

    def aim(self, thing: str, day: date | None = None) -> float | None:
        """What the target of a thing is, or was on a day. None for none."""
        return (self.now if day is None else self.on(day)).get(OF[thing].column)

    def earlier(self, first: date, last: date) -> list[tuple[date, date, dict]]:
        """(first day, last day, {target: its value then}) of each stretch of days in the range whose targets were not
        those of now, in order, each with the targets that differ and no other."""
        starts = sorted({first, *(day for changes in self._later.values() for day, _ in changes if first < day <= last)})
        out = []
        for i, start in enumerate(starts):
            end = starts[i + 1] - timedelta(days=1) if i + 1 < len(starts) else last
            if end >= self.today:
                end = self.today - timedelta(days=1)
            other = {name: value for name, value in self.on(start).items() if value != self.now[name]}
            if not other or end < start:
                continue
            if out and out[-1][2] == other and out[-1][1] == start - timedelta(days=1):
                out[-1] = (out[-1][0], end, other)
            else:
                out.append((start, end, other))
        return out

    def met(self, name: str, figures: Mapping[date, float], seen: Callable[[float], float] = float) -> tuple[int, int, int]:
        """(how many met the target, how many had one, how many had none) of these figures, each by the target of its day. A
        figure of several days is given by the last of them. seen: how one is told from another, the target's own as well as the
        figure (compare.seen), so that both are in one unit."""
        aims = [(figure, self.aim(name, day)) for day, figure in figures.items()]
        judged = [meets(name, figure, aim, seen) for figure, aim in aims if aim is not None]
        return sum(judged), len(judged), len(aims) - len(judged)

    def of(self, name: str, days: Iterable[date]) -> list[tuple[float | None, date | None]]:
        """(the target, the day it was set) for each target these days had, in order, each change its own. (None, the day)
        is one cleared. The day is None where it is not known: before the first change that was kept."""
        column = OF[name].column
        held = groupby((self.aim(name, day), self._since(column, day)) for day in sorted(days))
        return [one for one, _ in held if one != (None, None)]  # neither a target nor one cleared

    def changes(self, name: str) -> list[tuple[float | None, date]]:
        """(the value, the day it was set) of each change of a target, in order. None for one that took it away."""
        return [(_plain(value), day) for day, value in self._later.get(OF[name].column, ())]

    def _since(self, column: str, day: date) -> date | None:
        later = self._later.get(column, [])
        at = bisect_right(later, day, key=lambda change: change[0])
        return later[at - 1][0] if at else None

    def _then(self, name: str, day: date):
        later = self._later.get(name)
        if later is None:
            return self.now.get(name)
        at = bisect_right(later, day, key=lambda change: change[0])
        return _plain(later[at - 1][1] if at else self._first.get(name))


def _plain(value):
    """A kept value as it is said: a whole number where it is one, as every target of the account is."""
    return int(value) if value is not None and float(value).is_integer() else value


def held(s, user: User, today: date) -> Held:
    """today: the one day the whole answer is worked out on, so midnight never falls inside it."""
    dated: dict[str, dict] = {}
    for row in _rows(s, user.id):
        dated.setdefault(row.name, {})[row.from_date] = row.value
    rows, since = _rows_of(s, user.id), {}
    for change in s.scalars(select(PlanChange).where(
            PlanChange.user_id == user.id, PlanChange.kind == kind_of(PlanGoal), PlanChange.entry_id.in_([r.id for r in rows.values()]))
            .order_by(PlanChange.id.desc())) if rows else ():
        since.setdefault(change.entry_id, []).append(change)
    dated |= {OF[thing].column: _dated(row, since.get(row.id, ())) for thing, row in rows.items()}
    return Held(_now(user, rows), dated, today)
