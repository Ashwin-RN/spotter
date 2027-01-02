"""The amounts a person keeps to, a day or a week: food, protein, carbs, fat, workouts, cardio, steps, sleep and water, each a row
of OF, and any thing of their own that adds up, such as a mineral or a drink. What each is now, what it was on a past day, and the one
way to set one (contracts figures-phase-1, 1b, and one-way-in).

every(s, user)             {its name: a Target} of all there is one of: the 9, and each of a thing of their own. Held.every and Aims.every
                           are the same. Whoever has a name from now or held asks there, and never asks which of the two it is. One of
                           their own goes by the thing's id (things.id_of), so a thing they call water is never taken for the water of OF

held(s, user, today) -> Held   what every one was: held.on(day) gives {target: value or None} for one day, and
                           held.earlier(first, last) the stretches of days that had others than those of now.
                           held.met(name, figures) counts the days or weeks that met one, each by the target it had, and
                           held.of(name, days) says what it was (contract 1o). held.changes(name) is each value from its day.
now(s, user)               {thing: its value} of those that are set
said(thing, value)         "10,000 steps a day or more", in one way everywhere
check(thing, value)        a value as it is kept, or what is wrong with it
put(s, user, thing, value, by) -> bool   sets one, None takes it away: whether anything changed. In the caller's locked transaction.
                           put_own is the same for a thing of their own, which has 1 target whichever side it has.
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
from functools import lru_cache
from itertools import groupby
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import object_session

from app import db, details, formatting, metrics, rules, users, whole
from app.fitness_store import AMOUNT, PlanChange, PlanGoal, kind_of, note_changes, plan_facts
from app.models import User
from app.services import common, things
from app.shape_store import TargetChange
from app.thing_store import Thing
from migrations.shapes_v1 import TARGETS  # account.TARGETS, as the table's own rule names them


class Target(NamedTuple):
    """column: its name in an answer, and for the six where it is kept. word: its name. side: a figure on it or on this side of it
    meets it, while they say no other and no goal turns it. turns: the kind of goal that does: while one that goes up is open, more
    is what is wanted. days: how many days it is for. quantity: how it is said (rules.UNIT_QUANTITIES, formatting). measured: the kind of
    measurement a day's figure of it is.

    Of a thing of their own, thing is its id and noun its name. quantity is then the unit it is kept in, None where each one of it
    counts 1, and it has no side by itself."""
    column: str
    word: str
    side: str | None
    days: int
    quantity: str | None
    measured: str | None = None
    turns: str | None = None
    thing: int | None = None
    noun: str = ""

    @property
    def called(self) -> str:
        """Its name in set_goal's amount_of, and in an answer."""
        return self.noun or THINGS[self.column]

    def show(self, value: float, unit: bool = True, page: bool = False) -> str:
        """A figure of it: "2,000 kcal", "400 mg", and "3" of what is counted. page: as formatting.show has it."""
        return (formatting.show(value, self.quantity, page, unit=unit) if self.thing is None else
                formatting.amount(value, self.quantity if unit else None, page))

    def _of(self, value: float) -> str:
        """What follows its figure, where the unit does not say what it is of."""
        if self.thing is not None:
            return f"of {self.noun}" if self.quantity else f"× {self.noun}"
        return self.called if self.quantity == "count" and value != 1 else NAMED.get(self.called, "")

    def said(self, value: float, side: str) -> str:
        """"2,000 kcal a day or less", "4 workouts a week or more", "8 h of sleep a day or more", "400 mg of magnesium a day or more",
        "3 × sauna a week or more"."""
        return " ".join(filter(None, (self.show(value), self._of(value), "a week" if self.days == 7 else "a day", side)))

    def left(self, value: float) -> str:
        """"2,300 kcal left", "130 g protein left", "4,000 steps left"."""
        word = NAMED.get(self.called, "") if self.thing is None else self._of(value)
        return " ".join(filter(None, (self.show(value), word.removeprefix("of "), "left")))

    def seen(self, units, average: bool = False) -> Callable[[float], float]:
        """A figure as its reader sees it, for one and its target to be judged by as they are printed (meets)."""
        from app.services import compare  # here, not above: compare reads the record through what reads the targets
        return compare.as_seen(self.called, units, average) if self.thing is None else lambda value: formatting.amount_number(float(value))


WORD = "target"  # what a person reads for a number to hold over a day or a week. A goal is what they are on the way to
SIDES = {"or less": operator.le, "or more": operator.ge}
WAYS = {"down": "or less", "up": "or more"}  # as a direction is kept, for the side it is
WAY_OF = {side: way for way, side in WAYS.items()}
OF = {thing: Target(column, *rest) for column, (thing, *rest) in zip(TARGETS, (
    ("food", f"Calorie {WORD}", "or less", 1, "kcal", None, "bodyweight"), ("protein", f"Protein {WORD}", "or more", 1, "grams"),
    ("carbs", f"Carbs {WORD}", "or more", 1, "grams"), ("fat", f"Fat {WORD}", "or more", 1, "grams"),
    ("workouts", f"Workout {WORD}", "or more", 7, "count"),
    ("cardio", f"Cardio {WORD}", "or more", 7, "week_minutes")), strict=True)} | {
    "steps": Target("steps_per_day", f"Steps {WORD}", "or more", 1, "steps", "steps"),
    "sleep": Target("sleep_hours_per_day", f"Sleep {WORD}", "or more", 1, "hours", "sleep_hours"),
    "water": Target("water_ml_per_day", f"Water {WORD}", "or more", 1, "ml", "water_ml")}
COLUMNS = tuple(target.column for target in OF.values())
THINGS = {target.column: thing for thing, target in OF.items()}
NAMED = {"workouts": "workout", "protein": "of protein", "carbs": "of carbs", "fat": "of fat", "cardio": "of cardio",
         "sleep": "of sleep", "water": "of water"}  # what follows a figure whose unit does not say what it is of


class Aims(dict):
    """{target: its value or None} of one day. words: {target: the side the person said themself}. up: whether a goal of a kind went
    up then."""
    words: Mapping[str, str] = {}
    up: Callable[[str], bool] = staticmethod(lambda kind: False)
    every: Mapping[str, Target] = OF

    def side(self, thing: str) -> str:
        """Which side of a target meets it. The one place that says it: their own word, else the goal that turns it, else what the
        thing is by itself."""
        return self.words.get(self.every[thing].column) or self.unsaid(thing)

    def unsaid(self, thing: str) -> str | None:
        """Its side for who said none."""
        target = self.every[thing]
        return "or more" if target.turns and self.up(target.turns) else target.side

    def other(self, thing: str) -> str | None:
        """Its side where it is not what the thing is by itself: what an answer and a page have to say of it. None where it is."""
        side = self.side(thing)
        return side if side != self.every[thing].side else None

    def least(self, thing: str) -> bool:
        """Whether a target is one to reach, and not one to stay under."""
        return self.side(thing) == "or more"


def as_aims(values: Mapping, up: Callable[[str], bool], words: Mapping[str, str], every: Mapping[str, Target] = OF) -> Aims:
    out = Aims(values)
    out.up, out.words, out.every = up, words, every
    return out


def said(thing: str, value: float, side: str) -> str:
    return OF[thing].said(value, side)


# ---------------------------------------------------------------- which there are

SPAN = "days"  # in the details of a row of their own thing: for how many days it is, where that is not 1
STARTED = "started"  # the same: that its thing was made or brought back for it. A change of the target takes this away


def _of_thing(row: PlanGoal, thing: Thing) -> Target:
    return Target(things.id_of(thing), f"{thing.name[:1].upper()}{thing.name[1:]} {WORD}", None, details.load(row.details).get(SPAN, 1),
                  thing.unit if thing.sort == things.SUBSTANCE else None, thing=thing.id, noun=thing.name)


class _Kept(NamedTuple):
    """rows: {its name: its row} of the amounts that have one, those taken away too. every: the targets there are, by their names."""
    rows: dict[str, PlanGoal]
    every: Mapping[str, Target]


def _kept(s, rows: Iterable[PlanGoal]) -> _Kept:
    """rows: of one person. Of two that are read as one thing the open one holds, else the one that was ended last."""
    rows = sorted(rows, key=lambda row: (row.status == "open", str(row.closed_at or ""), row.id))
    own = [row for row in rows if row.thing_id is not None]
    roots = things.roots(s, own[0].user_id) if own else {}
    named = {thing.id: thing for thing in s.scalars(select(Thing).where(Thing.id.in_({roots[row.thing_id] for row in own})))} if own else {}
    known = {row.id: _of_thing(row, named[roots[row.thing_id]]) for row in own}
    named = {known[row.id].column if row.id in known else details.load(row.details)["of"]: row for row in rows}
    return _Kept(named, {**OF, **{name: known[row.id] for name, row in named.items() if row.id in known}} if known else OF)


def _all(s, user_id: int) -> _Kept:
    return _kept(s, s.scalars(select(PlanGoal).where(PlanGoal.user_id == user_id, PlanGoal.kind == AMOUNT)))


def every(s, user: User) -> Mapping[str, Target]:
    return _all(s, user.id).every


def turning(s, user: User, today: date, kind: str) -> dict[str, tuple[float, str, str]]:
    """{thing: (its value, its side, its side had they said none)} today of the targets that a goal of this kind can turn."""
    if not (named := [thing for thing, target in OF.items() if target.turns == kind]):
        return {}
    aims = held(s, user, today).on(today)
    return {thing: (aims[OF[thing].column], aims.side(thing), aims.unsaid(thing)) for thing in named if aims[OF[thing].column] is not None}


def turned(before: Mapping, after: Mapping) -> str | None:
    """What a new goal did to the targets that were there, for the person: one it turned, or one whose side they said themself and
    that the goal wants the other way. before and after: turning's, on the 2 sides of it."""
    def says(thing: str, value: float, side: str, unsaid: str) -> str:
        if side != unsaid:
            return (f"Your {OF[thing].word.lower()} is {formatting.show(value, OF[thing].quantity)} {side}, as you said. "
                    "Does it still fit this goal?")
        whole = " ".join(filter(None, (formatting.show(value, OF[thing].quantity), NAMED.get(thing))))
        return (f"Your {whole} target was set before this goal. It now counts as "
                f"{formatting.show(value, OF[thing].quantity, unit=False)} {side}. Does it still fit?")
    return " ".join(says(thing, *now) for thing, now in after.items()
                    if thing in before and (before[thing][1] != now[1] or now[1] != now[2])) or None


def check(thing: str, value) -> tuple[float | int | None, dict | None]:
    target = OF[thing]
    if target.measured:
        return rules.measurement_value(target.measured, value)
    kept, err = rules.bounded(target.column, value)
    return kept, err and {**err, **{part: err[part].replace(target.column, "target_value") for part in ("message", "fix")}}


def row(s, user_id: int, thing: str) -> PlanGoal | None:
    """The row an amount has, one taken away too. None for one that never was, and for the six the account holds."""
    return _all(s, user_id).rows.get(thing)


def thing_of(row: PlanGoal) -> str:
    """What an amount's row is of, by its name in every."""
    return next(iter(_kept(object_session(row), [row]).rows))


KEEP = object()  # the side they said stays as it is


def put(s, user: User, thing: str, value: float | None, by: str, word=KEEP) -> bool:
    """word: the side the person said with it, None to take back the one they had. A target taken away takes its word with it."""
    target = OF[thing]
    if not target.measured:
        words = _words(_rows(s, user.id))
        word = None if value is None else words.get(target.column) if word is KEEP else word
        if aim(user, thing) == value and words.get(target.column) == word:
            return False
        changed(s, user, {target.column: value}, {target.column: word})
        setattr(user, target.column, value)
        s.flush()
        return True
    row, today = _all(s, user.id).rows.get(thing), users.today_for(user)
    stands = row is not None and row.status == "open"
    if value is not None and word is KEEP and stands:
        way = row.direction
    else:
        way = WAY_OF[target.side if value is None or word in (None, KEEP) else word]
    if row is None:
        if value is not None:
            s.add(PlanGoal(user_id=user.id, kind=AMOUNT, unit=rules.MEASUREMENTS[target.measured][0], start_value=0.0,
                           start_date=today, direction=way, target_value=value,
                           status="open", text="", details=details.dump({"of": thing})))
            s.flush()
        return value is not None
    return _moved(s, row, today, by, target_value=row.target_value if value is None else value,
                  status="dropped" if value is None else "open", direction=way)


def _moved(s, row: PlanGoal, today: date, by: str, **new) -> bool:
    """An amount's row as it is from today on, with what it was kept: whether anything changed."""
    if all(getattr(row, column) == held for column, held in new.items()):
        return False
    before = plan_facts(row)
    common.keep_version(s, row, by)
    for column, held in {**new, "closed_at": None if new["status"] == "open" else db.utcnow()}.items():
        setattr(row, column, held)
    s.flush()
    note_changes(s, row, today, before)
    s.flush()
    return True


def put_own(s, user: User, thing: Thing, row: PlanGoal | None, value: float | None, by: str, side: str = "", span: int = 1,
            started: bool = False) -> bool:
    """thing: as it is read now. row: the one that is changed, None for a first target. side and span: what it is from now on, for one that is set.
    started: whether its thing is there only for this."""
    today = users.today_for(user)
    if value is None:
        return row is not None and _moved(s, row, today, by, status="dropped")
    new = {"target_value": value, "status": "open", "direction": WAY_OF[side], "details": details.dump({**({SPAN: span} if span != 1 else {}), **({STARTED: True} if started else {})})}
    if row is not None:
        return _moved(s, row, today, by, **new)
    s.add(PlanGoal(user_id=user.id, kind=AMOUNT, unit="own", thing_id=thing.id, start_value=0.0, start_date=today, text="", **new))
    s.flush()
    return True


def started(row: PlanGoal) -> bool:
    """Whether a target stands as it did when its thing was made for it."""
    return bool(details.load(row.details).get(STARTED))


def settings(user: User) -> dict[str, int | None]:
    """{column: value or None} of the six that are settings of the account too, by the names whoami, the form and the export have
    for them. Nothing else reads where they are kept."""
    return Aims({name: getattr(user, name) for name in TARGETS})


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
    return _set_now(user, _all(s, user.id) if rows is None else _kept(s, rows))


def _set_now(user: User, kept: _Kept) -> dict[str, float]:
    held = _now(user, kept)
    return {name: value for name, target in kept.every.items() if (value := held.get(target.column)) is not None}


def amounts(s, user: User, rows: Iterable[PlanGoal] | None = None) -> dict[str, dict[str, str]]:
    """{amounts: {what each is of: what it is, in words}} for an answer, {} with none set. rows as now's. Two of one name, a pill and
    what a pill holds, stand together."""
    kept, out = now(s, user, rows), {}
    if not kept:
        return {}
    today = users.today_for(user)
    on = held(s, user, today).on(today)
    for name, value in kept.items():
        out.setdefault(on.every[name].called, []).append(on.every[name].said(value, on.side(name)))
    return {"amounts": {called: ", and ".join(each) for called, each in out.items()}}


def _now(user, kept: _Kept) -> dict[str, float | None]:
    """{target: its value or None}: the six of the account, and each of the others that was ever set."""
    return settings(user) | {
        kept.every[name].column: _plain(row.target_value) if row.status == "open" else None for name, row in kept.rows.items()}


def _words(rows: Iterable[TargetChange]) -> dict[str, str]:
    """{target: the side the person said} now, of the six: the latest change's."""
    last = {row.name: row.direction for row in sorted(rows, key=lambda row: (row.from_date or date.min))}
    return {name: WAYS[way] for name, way in last.items() if way}


def changed(s, user: User, values: dict, words: Mapping[str, str | None] | None = None) -> None:
    """The targets in values that are not what the account holds, written down. words: the side they said of each, where it is not
    the one there is. In the caller's locked transaction and before any of them is set."""
    rows = _rows(s, user.id)
    stood = _words(rows)
    said = {name: None if values[name] is None else (words or {}).get(name, stood.get(name)) for name in TARGETS if name in values}
    moved = {name: values[name] for name in said if values[name] != getattr(user, name) or said[name] != stood.get(name)}
    if not moved:
        return
    today, now = users.today_for(user), db.utcnow()
    kept = {(row.name, row.from_date): row for row in rows if row.name in moved}
    for (name, day), row in kept.items():
        if day is not None and day > today:  # the person's day went back with their zone: this change comes after it
            s.delete(row)
    known = {name for name, _ in kept}
    for name, value in moved.items():
        way = WAY_OF[said[name]] if said[name] else None
        if name not in known:
            s.add(TargetChange(user_id=user.id, name=name, value=getattr(user, name), from_date=None, created_at=now))
        same_day = kept.get((name, today))
        if same_day is not None:
            same_day.value, same_day.direction, same_day.created_at = value, way, now
        else:
            s.add(TargetChange(user_id=user.id, name=name, value=value, direction=way, from_date=today, created_at=now))
    s.flush()


def _rows(s, user_id: int) -> list[TargetChange]:
    return list(s.scalars(select(TargetChange).where(TargetChange.user_id == user_id)))


def _dated(row: PlanGoal, changes: Iterable[PlanChange]) -> dict[date | None, tuple[float | None, str, int]]:
    """{the day, None where nobody knows it: (the value, its side, for how many days it is) from then on} of an amount's row. changes: its own, the newest
    first. One made before another is never dated after it, as it is when the person's day went back with their zone between the two."""
    value, status, way, span, out, latest = row.target_value, row.status, row.direction, details.load(row.details).get(SPAN, 1), {}, date.max
    held = lambda: (value if status == "open" else None, WAYS[way], span)  # noqa: E731
    for change in changes:
        latest = min(latest, change.on_date)
        out.setdefault(latest, held())  # of two on one day, the later
        if change.field == "target_value":
            value = float(change.old)
        elif change.field == "status":
            status = change.old
        elif change.field == "direction":
            way = change.old
        elif change.field == SPAN:
            span = int(change.old)
    out.setdefault(None if details.load(row.details).get("before") else min(latest, row.start_date), held())
    return out


def meets(side: str, figure: float, aim: float, seen: Callable[[float], float] = float) -> bool:
    """Whether a figure is on the right side of a target. The one judgment of it."""
    return SIDES[side](seen(figure), seen(aim))


class Held:
    """Every target on every day, for one person. now: {target: its value or None}. changed_on: {target: {day: (the value, the side
    they said or None, and of a thing of their own for how many days it is) from then on}}, None for the day of one that held before anything was written down."""

    def __init__(self, now: Mapping[str, float | None], changed_on: Mapping[str, Mapping[date | None, tuple]], today: date,
                 up: Callable[[str], list[tuple[date, bool]]] = lambda kind: [], every: Mapping[str, Target] = OF):
        self.now, self.today, self._up = dict(now), today, lru_cache(maxsize=None)(up)  # read when a side is first asked for
        self.every = every
        (self._first, self._later), (self._first_word, self._words) = (_line(changed_on, today, part) for part in (0, 1))
        own = {target.column for target in every.values() if target.thing}
        self._first_span, self._spans = _line({name: days for name, days in changed_on.items() if name in own}, today, 2)

    def on(self, day: date) -> dict:
        """{target: its value that day, or None for no target}. One that was never set may be absent: aim has any. Its every has each
        for as many days as it was then."""
        every = self.every if not self._spans else {name: target._replace(days=_at(
            self._spans.get(target.column), day, self._first_span.get(target.column, target.days))) for name, target in self.every.items()}
        words = {name: word for name in {*self._first_word, *self._words}
                 if (word := _at(self._words.get(name), day, self._first_word.get(name)))}
        if not self._later or day >= self.today:
            return as_aims(self.now, self._went_up(day), words, every)
        return as_aims({name: self._then(name, day) for name in self.now}, self._went_up(day), words, every)

    def _went_up(self, day: date) -> Callable[[str], bool]:
        def up(kind: str) -> bool:
            turns = self._up(kind)
            at = bisect_right(turns, day, key=lambda turn: turn[0])
            return bool(at) and turns[at - 1][1]
        return up

    def side(self, thing: str, day: date | None = None) -> str:
        return self.on(day or self.today).side(thing)

    def least(self, thing: str, day: date | None = None) -> bool:
        return self.on(day or self.today).least(thing)

    def aim(self, thing: str, day: date | None = None, days: int | None = None) -> float | None:
        """What the target of a thing is, or was on a day. None for none. days: for how many days it has to be, those it is for now
        where nothing is said: a figure of a day never stands against a target of a week."""
        on = self.on(day or self.today)
        return on.get(self.every[thing].column) if on.every[thing].days == (days or self.every[thing].days) else None

    def earlier(self, first: date, last: date) -> list[tuple[date, date, dict]]:
        """(first day, last day, {target: its value then}) of each stretch of days in the range whose targets were not
        those of now, in order, each with the targets that differ and no other."""
        starts = sorted({first, *(day for changes in (*self._later.values(), *self._words.values(), *self._spans.values(), *(
            self._up(target.turns) for target in self.every.values() if target.turns)) for day, _ in changes if first < day <= last)})
        today = self.on(self.today)
        out = []
        for i, start in enumerate(starts):
            end = starts[i + 1] - timedelta(days=1) if i + 1 < len(starts) else last
            if end >= self.today:
                end = self.today - timedelta(days=1)
            then = self.on(start)
            apart = {target.column for name, target in self.every.items() if target.days != then.every[name].days}
            other = {name: value for name, value in then.items() if value != self.now[name] or value is not None and name in apart}
            if sides := {thing: then.side(thing) for thing, target in self.every.items()
                         if then.get(target.column) is not None and then.side(thing) != today.side(thing)}:
                other["sides"] = sides
            if not other or end < start:
                continue
            if out and out[-1][2] == other and out[-1][1] == start - timedelta(days=1):
                out[-1] = (out[-1][0], end, other)
            else:
                out.append((start, end, other))
        return out

    def told(self, day: date, values: Mapping) -> dict:
        """What earlier has of a day, for an answer. One of a thing of their own goes by its name and is in words, as amounts has it: an
        answer has no other place that says what its number is of. None for one there was not."""
        sides, on = values.get("sides", {}), self.on(day)
        own = [name for name, target in self.every.items() if target.thing and (target.column in values or name in sides)]
        if not own:
            return dict(values)
        out = {name: value for name, value in values.items() if name not in {"sides", *(self.every[name].column for name in own)}}
        rest = {name: side for name, side in sides.items() if name not in own}
        return out | ({"sides": rest} if rest else {}) | {"amounts": {self.every[name].called: (
            None if (aim := on.get(self.every[name].column)) is None else on.every[name].said(aim, on.side(name))) for name in own}}

    def met(self, name: str, figures: Mapping[date, float], seen: Callable[[float], float] = float) -> tuple[int, int, int]:
        """(how many met the target, how many had one, how many had none) of these figures, each by the target of its day. A
        figure of several days is given by the last of them. seen: how one is told from another, the target's own as well as the
        figure (compare.seen), so that both are in one unit."""
        aims = [(figure, self.aim(name, day), self.side(name, day)) for day, figure in figures.items()]
        judged = [meets(side, figure, aim, seen) for figure, aim, side in aims if aim is not None]
        return sum(judged), len(judged), len(aims) - len(judged)

    def of(self, name: str, days: Iterable[date]) -> list[tuple[float | None, date | None, str]]:
        """(the target, the day it was set or turned, its side) for each target these days had, in order, each change its own. (None,
        the day) is one cleared. The day is None where it is not known: before the first change that was kept. One for other days than now
        is none of these."""
        held = groupby((self.aim(name, day), self._since(name, day), self.side(name, day))
                       if self.on(day).every[name].days == self.every[name].days else (None, None, "") for day in sorted(days))
        return [one for one, _ in held if one[:2] != (None, None)]  # neither a target nor one cleared

    def changes(self, name: str) -> list[tuple[float | None, date]]:
        """(the value, the day it was set) of each change of a target, in order. None for one that took it away."""
        column = self.every[name].column
        days = sorted({day for day, _ in (*self._later.get(column, ()), *self._spans.get(column, ()))})
        return [(_plain(_at(self._later.get(column), day, self._first.get(column))), day) for day in days]

    def _since(self, name: str, day: date) -> date | None:
        """The day a target became what it was on a day: the later of its value's and the last its side turned, by whatever turned it."""
        column, turns_with, before = self.every[name].column, self.every[name].turns, timedelta(days=1)
        value = max((on for on, _ in (*self._later.get(column, ()), *self._spans.get(column, ())) if on <= day), default=None)
        turns = {on for on, _ in (*self._words.get(column, ()), *(self._up(turns_with) if turns_with else ())) if on <= day}
        turned = next((on for on in sorted(turns, reverse=True) if self.side(name, on) != self.side(name, on - before)), None)
        return max(filter(None, (value, turned if self.aim(name, day) is not None else None)), default=None)

    def _then(self, name: str, day: date):
        later = self._later.get(name)
        return self.now.get(name) if later is None else _plain(_at(later, day, self._first.get(name)))


# ---------------------------------------------------------------- what a thing of their own came to

class Stretch(NamedTuple):
    """A day, or the days of a week, of a target of their own. held: what is known of them, and how many entries have no figure. known:
    whether all of them is, so that a target can be judged by it. over: whether nothing more can come."""
    first: date
    last: date
    held: whole.Sum
    known: bool
    over: bool


def figures(s, user: User, target: Target, first: date, last: date, today: date):
    """amounts.ByDay of a thing of their own: by its unit, or how many of it."""
    from app.services import amounts as held  # here, not above: it reads the days through what reads the targets
    read = held.count_by_day if target.quantity is None else held.of_days
    return read(s, user, s.get(Thing, target.thing), first, last, today)


def stretches(s, user: User, target: Target, first: date, last: date, today: date) -> list[Stretch]:
    """From first to last, each as long as the target is for. A week is known where each of its days is: one with an entry by its
    figures, and where food counts each day, as a day with no food logged is not known. A week with no entry at all never is."""
    from app.services import amounts as held
    by, out, start = figures(s, user, target, first, last, today), [], first
    in_food = held.in_food_on(s, user, s.get(Thing, target.thing), today) if target.quantity is not None else lambda day: False
    while start <= last:
        end = start + timedelta(days=target.days - 1)
        on = [start + timedelta(days=n) for n in range(target.days) if start + timedelta(days=n) <= min(last, today)]
        some = [by.sums[day].every if day in by.sums else whole.Sum(0, 0, 0, 1) for day in on if day in by.sums or day in by.counted.nothing]
        total = whole.together(*some)
        known = total.value is not None and not total.without and all(
            day not in by.counted.left if day in by.sums else day in by.counted.nothing or not in_food(day) for day in on if day != today)
        out.append(Stretch(start, end, total, known, end < today or end == today and today in on and today not in by.counted.left))
        start = end + timedelta(days=1)
    return out


def so_far(target: Target, held: whole.Sum) -> str:
    """"260 mg so far (60 mg of it estimated, 1 of 3 not known)"."""
    note = whole.note(held, target.show)
    return f"{target.show(held.value)} so far{f' ({note})' if note else ''}"


def apart(target: Target, one: float, other: float) -> float:
    """How far one figure is over another, by the two as they are said. The one reader of a gap, so 0 is said only of 2 that read the same."""
    seen = target.seen(None)
    return whole.together(whole.Sum(seen(one)), whole.Sum(-seen(other))).value


def about(held: whole.Sum, apart: str) -> str:
    """What is left of a target, or how far it is, where some of what was logged has no figure."""
    return f"about {apart}" if held.without else apart


def _line(changed_on: Mapping[str, Mapping[date | None, tuple]], today: date, part: int) -> tuple[dict, dict]:
    """({target: what it was before anything was dated}, {target: [(day, what it was from then on)]}) of one part of what is kept,
    with no change that changed nothing."""
    first = {name: days[None][part] for name, days in changed_on.items() if None in days}
    dated: dict[str, dict] = {}
    for name, days in changed_on.items():
        for day in sorted(day for day in days if day is not None):
            dated.setdefault(name, {})[metrics.on_or_before(day, today)] = days[day][part]
    return first, {name: [change for change, before in zip(days.items(), [first.get(name), *days.values()]) if change[1] != before]
                   for name, days in dated.items()}


def _at(later, day: date, first):
    """What held on a day, of a line of _line's."""
    at = bisect_right(later or (), day, key=lambda change: change[0])
    return later[at - 1][1] if at else first


def _plain(value):
    """A kept value as it is said: a whole number where it is one, as every target of the account is."""
    return int(value) if value is not None and float(value).is_integer() else value


def held(s, user: User, today: date) -> Held:
    """today: the one day the whole answer is worked out on, so midnight never falls inside it."""
    dated: dict[str, dict] = {}
    for row in _rows(s, user.id):
        dated.setdefault(row.name, {})[row.from_date] = row.value, WAYS.get(row.direction)
    kept, since = _all(s, user.id), {}
    for change in s.scalars(select(PlanChange).where(
            PlanChange.user_id == user.id, PlanChange.kind == kind_of(PlanGoal), PlanChange.entry_id.in_([r.id for r in kept.rows.values()]))
            .order_by(PlanChange.id.desc())) if kept.rows else ():
        since.setdefault(change.entry_id, []).append(change)
    dated |= {kept.every[name].column: _dated(row, since.get(row.id, ())) for name, row in kept.rows.items()}
    from app.services import goals  # here, not above: goals keeps the amounts with this
    return Held(_now(user, kept), dated, today, lambda kind: goals.turns(s, user, kind, today), kept.every)
