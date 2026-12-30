"""How much of a thing a food or a thing that is taken holds (migration 0044): the one writer and the one reader. Nothing here
names one, but for what a food keeps in columns of its own (KEPT).

first     the amounts a new entry comes with.
add       an amount where there is none, or none known. One that has a figure stays as it is, an estimate too, and is handed back.
change    an amount written over.
load      each amount of the live entries of some days, food and what was taken alike. The one read of them.
totals    what they come to, a thing.

What holds an amount is a food eaten, one time a thing was taken, a saved food or a thing. Of the first two it is for the whole
entry, of the last two for 1 of it, and only the first two are ever added up. Two things that were joined are one here.

The writers work in the caller's transaction, under the person's lock. Each gives (a Wrote, None) or (None, an error of
rules.error), and an error has written nothing, a new thing included. add and change keep the entry as it stood and move it to its
next revision once, however many they write, and not at all where they write none."""
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import NamedTuple

from sqlalchemy import and_, delete, func, select

from app import db, fitness_store, pieces, rules, users, whole
from app.fitness_store import FoodLog
from app.services import common, things
from app.thing_store import Amount, Tally, Thing
from migrations.things_v1 import HOLDERS, MOST, SOURCES

NONE = "none"  # the source of an amount nobody knows
ESTIMATED = ("web", "estimate")  # the sources a sum counts as estimated
# What is added up, a thing that happened on a day, and what each is called: its own words, or the thing that was taken.
ENTRIES = {FoodLog: FoodLog.description, Tally: Tally.thing_id}
AMOUNTS_MOST = 150  # on one entry or thing
# What a food keeps in columns of its own, by the words people use.
KEPT = frozenset(map(rules.words_key, (*pieces.SIDES["calories"], *rules.MACROS, *(
    word for name in pieces.SEVERAL["macros"] for word in (name, *pieces.ALSO.get(name, ()))))))


class Told(NamedTuple):
    """One amount as it was said: a name, and the figure on the label or from wherever it came. per: how many the figure is for,
    as in 200 mg per 2, and None for a figure of the whole."""
    name: str
    source: str
    value: float | None = None
    unit: str | None = None
    per: float | None = None


class Wrote(NamedTuple):
    """written: the things whose amount was written. kept: the amounts that had a figure and stay. elsewhere: the names that are
    columns of a food, and are not kept here."""
    written: list[Thing]
    kept: list[Amount]
    elsewhere: list[str]


def link(row_or_model) -> str:
    """The column of amount that names a row of this table."""
    return HOLDERS[row_or_model.__table__.name]


def of(s, rows: list) -> dict[int, list[Amount]]:
    """{the id of each row: its amounts, in the order they were written}, for rows of one person and table."""
    held = {row.id: [] for row in rows}
    if rows:
        on = getattr(Amount, link(rows[0]))
        for amount in s.scalars(select(Amount).where(Amount.user_id == rows[0].user_id, on.in_(held)).order_by(Amount.id)):
            held[getattr(amount, link(rows[0]))].append(amount)
    return held


# ---------------------------------------------------------------- writing

def _figure(value, field: str, name: str, *, above: bool = False) -> tuple[float | None, dict | None]:
    """A number the database takes, as it was sent."""
    held = rules.to_float(value)
    if held is None or not 0 <= held <= MOST or above and held == 0:
        return None, rules.error(
            "out_of_range", f"{rules.quote(name)}: {field} '{rules.quote(value)}' is not a number {'above' if above else 'from'} 0 "
                            f"and at most {MOST}.", f"Send {field} as such a number. {things.WROTE_NOTHING}")
    return held, None


def _known(told: Told, unit: str, count: float) -> tuple[dict | None, dict | None]:
    """The columns of a figure: its value in the thing's unit, and the figure as it was said."""
    said, err = _figure(told.value, "value", told.name)
    per, wrong = (None, None) if told.per is None else _figure(told.per, "per", told.name, above=True)
    if err or wrong:
        return None, err or wrong
    words, no_unit = things.line(told.unit, "unit")
    held, err = (None, no_unit) if no_unit else things.in_unit(said, words, unit)
    if err:
        return None, {**err, "message": f"{rules.quote(told.name)}: {err['message']}"}
    if per is not None:
        held = held / Decimal(str(per)) * Decimal(str(count))
    value, err = _figure(float(held), "value", told.name)
    return (None, err) if err else (dict(value=value, said_value=said, said_unit=words, said_per=per), None)


def _worked_out(s, user_id: int, told: Told, count: float) -> tuple[tuple[Thing, dict] | None, dict | None]:
    """The thing an amount is of, made where the person has none of that name, and the columns of the amount."""
    at = rules.quote(told.name)
    if told.source not in SOURCES:
        return None, rules.error("invalid_field", f"{at}: source '{rules.quote(told.source)}' is not one of {', '.join(SOURCES)}.",
                                 f"Send source: {', '.join(SOURCES)}. {things.WROTE_NOTHING}")
    if (told.source == NONE) != (told.value is None):
        return None, rules.error("invalid_field", f"{at}: source is {NONE} exactly when no value is known.",
                                 f"Send a value with where it is from, or source {NONE} alone. {things.WROTE_NOTHING}")
    thing = things.named(s, user_id, told.name, things.SUBSTANCE)
    if thing is None:
        thing, err = things.make(s, user_id, told.name, things.SUBSTANCE, told.unit)
        if err:
            return None, err
    figure, err = (dict.fromkeys(("value", "said_value", "said_unit", "said_per")), None) if told.value is None else _known(
        told, thing.unit, count)
    return (None, err) if err else ((thing, {"thing_id": thing.id, "source": told.source, **figure}), None)


def _write(s, row, told: Iterable[Told], count: float, by: str | None, over: bool) -> tuple[Wrote | None, dict | None]:
    """The one writer. by: who, for an entry that was there before, and None for a new one. over: whether a figure is replaced."""
    kept, elsewhere, sent, new = [], [], [], {}
    if isinstance(row, Thing) and row.sort != things.OWN:
        return None, rules.error("cannot_hold", f"{rules.quote(row.name)} is held by others and holds nothing itself.",
                                 f"Give what was taken or eaten. {things.WROTE_NOTHING}")
    _, err = _figure(count, "count", "How many")
    if err:
        return None, err
    for one in told:
        if rules.words_key(one.name) in KEPT:
            elsewhere.append(one.name)
            continue
        found, err = _worked_out(s, row.user_id, one, count)
        if err:
            return None, err
        sent.append(found)
    roots = things.roots(s, row.user_id)
    for thing, columns in sent:
        if roots[thing.id] in new:
            return None, rules.error("sent_twice", f"{rules.quote(thing.name)} was sent twice.",
                                     f"Send it once. {things.WROTE_NOTHING}")
        new[roots[thing.id]] = (thing, columns)
    held: dict[int, list[Amount]] = {}
    for amount in of(s, [row])[row.id]:
        held.setdefault(roots[amount.thing_id], []).append(amount)
    if len(held.keys() | new.keys()) > AMOUNTS_MOST:
        return None, rules.error("too_many_amounts", f"One entry holds {AMOUNTS_MOST} amounts at most.",
                                 f"Send fewer. {things.WROTE_NOTHING}")
    for root in [*new]:
        there = held.get(root, [])
        known = [amount for amount in there if amount.value is not None]
        if known and not over:
            kept += known
            del new[root]
        elif [{name: getattr(amount, name) for name in new[root][1]} for amount in there] == [new[root][1]]:
            del new[root]  # it says so already
    if new:
        if by is not None:
            common.keep_version(s, row, by)
        gone = [amount.id for root in new for amount in held.get(root, [])]
        s.execute(delete(Amount).where(Amount.user_id == row.user_id, Amount.id.in_(gone)))
        now = db.utcnow()
        s.add_all(Amount(user_id=row.user_id, created_at=now, **{link(row): row.id}, **columns) for _, columns in new.values())
        s.flush()
    return Wrote([thing for thing, _ in new.values()], kept, elsewhere), None


def _whole(s, *of_one) -> tuple[Wrote | None, dict | None]:
    """All of a write or none of it."""
    point = s.begin_nested()
    out = _write(s, *of_one)
    point.commit() if out[1] is None else point.rollback()
    return out


def first(s, row, told: Iterable[Told], *, count: float = 1) -> tuple[Wrote | None, dict | None]:
    """The amounts a new entry or thing comes with. count: how many of what a label's figure is per were eaten or taken."""
    return _whole(s, row, told, count, None, False)


def add(s, row, told: Iterable[Told], by: str, *, count: float = 1) -> tuple[Wrote | None, dict | None]:
    return _whole(s, row, told, count, by, False)


def change(s, row, told: Iterable[Told], by: str, *, count: float = 1) -> tuple[Wrote | None, dict | None]:
    return _whole(s, row, told, count, by, True)


# ---------------------------------------------------------------- reading

def _between(model, user_id: int, first_: date | None, last: date | None, today: date) -> tuple:
    """A person's live entries of some days, both ends taken. One dated after today is today's."""
    return (model.user_id == user_id, model.deleted_at.is_(None), *((model.date >= first_,) if first_ is not None else ()),
            *((model.date <= last,) if last is not None and last < today else ()))


def _kept(s, user, today: date, key: tuple, read):
    from app.services import fields  # here: its areas load what is read from modules such as this one
    return fields.kept(s, user, today, ("amounts", *key), read)


def load(s, user, first_: date | None, last: date | None, today: date | None = None) -> Iterable[Mapping]:
    """fields.Area's loader: a row for each amount of a live entry, by day, then as they were written. Not of a deleted thing."""
    today = today or users.today_for(user)

    def read():
        every = {thing.id: thing for thing in s.scalars(select(Thing).where(Thing.user_id == user.id))}
        roots, out = things.roots(s, user.id), []
        names = {thing_id: every[root].name for thing_id, root in roots.items()}
        for model, called in ENTRIES.items():
            for amount, on, entry, name in s.execute(
                    select(Amount, model.date, model.id, called).join(model, and_(
                        model.user_id == Amount.user_id, model.id == getattr(Amount, link(model)))).where(
                        Amount.user_id == user.id, *_between(model, user.id, first_, last, today))):
                if every[amount.thing_id].deleted_at is None:
                    thing = every[roots[amount.thing_id]]
                    out.append({"date": on, "id": entry, "kind": fitness_store.kind_of(model),
                                "name": names.get(name, name), "thing": thing.name,
                                "value": amount.value, "unit": thing.unit, "source": amount.source, "said_value": amount.said_value,
                                "said_unit": amount.said_unit, "said_per": amount.said_per, "at": amount.id})
        return sorted(out, key=lambda row: (row["date"], row["at"]))
    return _kept(s, user, today, ("rows", first_, last), read)


def foods(s, user, first_: date | None, last: date | None, today: date | None = None) -> int:
    """How many foods were eaten on some days."""
    today = today or users.today_for(user)
    return _kept(s, user, today, ("foods", first_, last), lambda: s.scalar(
        select(func.count()).select_from(FoodLog).where(*_between(FoodLog, user.id, first_, last, today))))


class Total(NamedTuple):
    """held: the sum of a thing, out of the entries that say something of it. unsaid: how many foods beside them say nothing."""
    held: whole.Sum
    unsaid: int


def totals(rows: Iterable[Mapping], eaten: int) -> dict[str, Total]:
    """{each thing: what the rows of load come to}. eaten: how many foods there were on those days (foods)."""
    by: dict[str, list[Mapping]] = {}
    for row in rows:
        by.setdefault(row["thing"], []).append(row)
    food = fitness_store.kind_of(FoodLog)
    return {thing: Total(whole.added((row["value"], row["source"] in ESTIMATED) for row in held),
                         eaten - len({row["id"] for row in held if row["kind"] == food})) for thing, held in by.items()}
