"""What a person has, in the first call (contract figures-phase-2.md, 2k): whoami's index, so an assistant knows where to
look before it asks for anything. It says that something is there and on which days, never what it says.

of(s, user, today)
    {index: {...}}, or {} for an account with nothing in it. In it, each part only when there is any of it:
    areas         {area: [first day, last day, days with an entry in the 28 ending today]}, for each area of fields.AREAS
                  that keeps a day of its own. An entry dated after today is today's, but in an area whose entries can be
                  to come: its last day is then the day it has, and none after today is counted. days and saved_foods keep
                  no day: a day of the one is the other areas' days, and a saved food has none.
    measurements  the kinds of measurement they have, in rules' order.
    details       the names of the details they give, in shapes.DETAILS' order: never a value, a label's words least of all.
    goals         what each open goal is about, the first SHOWN in get_goals' order. Its target is not said: for body
                  weight or a waist it is a figure of the body.
    routines      the names of their routines, the first SHOWN in get_routines' order.
    program       the name of their program.
    A list that leaves some out ends with how many: "and 3 more".

It is at most MOST bytes as an answer writes it. When names are long, fewer of them are given, each whole.

Four statements whatever the record: one for every area, then the goals, the routines and the program. The first reads
no row as an object: the database works out the days, and looks for each name in each different text of details, where a
name is written as a key, "name":, which no value can hold, as a quote in one is escaped."""
import json
from datetime import date, timedelta
from functools import cache

from sqlalchemy import Date, bindparam, case, distinct, exists, func, literal, null, select, union_all
from sqlalchemy.orm import Session

from app import fitness_store, formatting, measure_store, rules, shapes, users, weight_store
from app.models import Base, Exercise, User
from app.services import goals, programs, targets
from app.services.data import AREAS, DATE, WINDOW

MOST = 2_000  # bytes of the index as compact JSON, so always under 2 KB
SHOWN = 5     # the goals, and the routines, given by name
# The tables that hold entries: an area names others beside them (the exercise list, the USDA foods).
LIVE = {model.__tablename__ for model in (*fitness_store.SWITCHED, weight_store.Weight, measure_store.Event)}
KINDS = tuple(rules.MEASUREMENTS)
DETAILS = tuple(row.name for row in shapes.DETAILS)
USER, TODAY, SINCE = bindparam("user"), bindparam("today", type_=Date), bindparam("since", type_=Date)


def _tables(area):
    """(the table of the area's rows, the column of their day), or None for an area that keeps no day. The day can be
    in the table the rows belong to, as a set's is its session's."""
    named = [column.split(".") for field in area.fields if field.name == DATE for column in field.columns]
    day = next((Base.metadata.tables[table].c[column] for table, column in named if table in LIVE), None)
    if day is None:
        return None
    rows = (Base.metadata.tables[name] for name in area.tables if name in LIVE)
    return next(t for t in rows if t is day.table or any(key.column.table is day.table for key in t.foreign_keys)), day


def _found(words):
    """The words that hold, in one text with a space after each. words: (word, whether it holds) pairs."""
    text = literal("")
    for word, holds in words:
        text = text + case((holds, f"{word} "), else_="")
    return text


def _read(area):
    """An area's one row: (its name, the first day, the last, the days in the window, the kinds, the details). Each is a
    question of its own, so an index answers it without going over the rows."""
    found = _tables(area)
    if found is None:
        return None
    rows, column = found
    entry = column.table
    live = (entry.c.user_id == USER, entry.c.deleted_at.is_(None), *([entry.c.shape == area.shape] if area.shape else []))
    whole = entry if rows is entry else entry.join(rows)
    held = live if rows is entry else (*live, exists().where(whole.onclause))
    recent = func.count(distinct(case((column > TODAY, null() if area.to_come else TODAY), else_=column)))
    kinds = details = literal("")
    if rows is measure_store.Event.__table__:
        kinds = _found((kind, exists().where(*live, rows.c.kind == kind)) for kind in KINDS)
    if "details" in rows.c:  # each text once, as most sets of a person say the same few things
        said = select(rows.c.details).select_from(whole).where(*live, rows.c.details.is_not(None)).distinct().subquery()
        details = select(_found(
            (name, func.max(case((said.c.details.contains(f'"{name}":', autoescape=True), 1), else_=0)) == 1)
            for name in DETAILS)).scalar_subquery()
    return select(literal(area.name).label("area"),
                  select(func.min(column)).where(*held).scalar_subquery().label("first"),
                  select(func.max(column)).where(*held).scalar_subquery().label("last"),
                  select(recent).where(*held, column > SINCE).scalar_subquery().label("days"),
                  kinds.label("kinds"), details.label("details"))


@cache
def _statement(names: tuple[str, ...]):
    """The one read of these areas: the same for every person and day, so it is put together once."""
    return union_all(*(read for name in names if (read := _read(AREAS[name])) is not None))


def _open(s: Session, user: User) -> tuple[list[str], dict]:
    """(what each open goal is about, targets.amounts), by id, in one read, as one table holds both. About: its lift or activity and
    distance, its measurement, or else its kind."""
    goal, units = fitness_store.PlanGoal, users.units_for(user)
    rows = s.execute(select(goal, Exercise.name).outerjoin(Exercise, Exercise.id == goal.exercise_id)
                     .where(goal.user_id == user.id, goal.status == "open").order_by(goal.id)).all()
    return [" ".join(filter(None, (exercise, g.measurement_kind and goals.measurement_name(g.measurement_kind),
                                   g.distance_km and formatting.show(g.distance_km, "km", units=units)))) or g.kind
            for g, exercise in rows if g.kind != fitness_store.AMOUNT], targets.amounts(
                s, user, [g for g, _ in rows if g.kind == fitness_store.AMOUNT])


def _size(value) -> int:
    return len(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode())


def _fitted(out: dict, names: dict[str, list[str]]) -> dict:
    """out with as many of each list's names as SHOWN and MOST let in: the list that shows most gives one up first."""
    shown = {part: min(len(held), SHOWN) for part, held in names.items()}

    def whole() -> dict:
        lists = {part: (held[:shown[part]], len(held) - shown[part]) for part, held in names.items() if held}
        return out | {part: [*first, *([f"and {left} more"] if left else [])] for part, (first, left) in lists.items()}

    while _size(whole()) > MOST and any(shown.values()):
        shown[max(shown, key=shown.get)] -= 1
    return whole()


def of(s: Session, user: User, today: date) -> dict:
    """See the module notes."""
    given = {"user": user.id, "today": today, "since": today - timedelta(days=WINDOW)}
    rows = [row for row in s.execute(_statement(tuple(AREAS)), given) if row.first is not None]
    kinds, details = ({word for row in rows for word in text(row).split()}
                      for text in (lambda row: row.kinds, lambda row: row.details))
    about, amounts = _open(s, user)
    names = {"goals": about, "routines": [name for name, _ in programs.live_routines(s, user.id)]}
    program = programs.live_program(s, user.id)
    out = {"areas": {row.area: [*(day.isoformat() if AREAS[row.area].to_come else min(day, today).isoformat()
                                  for day in (row.first, row.last)), row.days] for row in rows},
           "measurements": [kind for kind in KINDS if kind in kinds],
           "details": [name for name in DETAILS if name in details],
           "program": program and program.name}
    out = _fitted({part: held for part, held in out.items() if held}, names)
    return {**amounts, **({"index": out} if out else {})}
