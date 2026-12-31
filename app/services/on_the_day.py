"""What the page of a day says, in words, of what was taken or done on it, and of what its foods hold of the things a person tracks. It
reads the rows as holding.py does, adds nothing up and names no thing."""
from datetime import date

from sqlalchemy import select

from app import db, formatting
from app.fitness_store import FoodLog
from app.services import amounts, holding, taken, things
from app.thing_store import Amount, Tally, Thing


def of(user_id: int, on: date) -> dict:
    """{taken: a row for each thing taken or done that day, in the order they were logged, in_foods: {the id of each food that holds
    something the person tracks in food: that, in words}}."""
    with db.new_session() as s:
        names = {thing.id: thing for thing in s.scalars(select(Thing).where(Thing.user_id == user_id))}  # 1 read of every name
        took, eaten = (list(s.scalars(select(table).where(table.user_id == user_id, table.deleted_at.is_(None), table.date == on)
                                      .order_by(table.id))) for table in (Tally, FoodLog))
        roots = things.roots(s, user_id)
        return {"taken": [_row(row, names[roots[row.thing_id]].name, each) for row, each in _with_amounts(s, took)],
                "in_foods": {row.id: _line(tracked) for row, each in _with_amounts(s, eaten)
                             if (tracked := [(one, thing) for one, thing in each if thing.followed == things.IN_FOOD_TOO])}}


def _with_amounts(s, rows: list) -> list[tuple]:
    held = holding._held(s, rows)
    return [(row, held[row.id]) for row in rows]


def _row(row: Tally, name: str, each: list[tuple[Amount, Thing]]) -> dict:
    """facts: the amounts one by one, only where the line does no more than count them."""
    return {"id": row.id, "name": name, "much": taken.much(row.value, None), "line": _line(each), "notes": row.notes,
            "facts": [{"name": holding.start(thing.name), "says": _figure(one, thing) or "Not known", "estimated": _a_guess(one)}
                      for one, thing in each] if _many(each) else []}


def _many(each: list) -> bool:
    return len(each) > holding.SAID_EACH


def _line(each: list[tuple[Amount, Thing]]) -> str:
    return f"{formatting.show(len(each), 'count')} things in it" if _many(each) else ". ".join(_words(one, thing) for one, thing in each)


def _words(one: Amount, thing: Thing) -> str:
    figure = _figure(one, thing)
    return (f"{figure} of {thing.name}{', estimated' if _a_guess(one) else ''}" if figure
            else f"{holding.start(thing.name)} amount not known")


def _figure(one: Amount, thing: Thing) -> str | None:
    return None if one.value is None else formatting.amount(one.value, thing.unit)


def _a_guess(one: Amount) -> bool:
    return one.value is not None and one.source in amounts.ESTIMATED
