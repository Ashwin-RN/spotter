"""The tables of migration 0044 as the code reads them: Thing, what a person takes or follows, ThingName, each name one goes by, and
Amount, how much of a thing a food or a thing that is taken holds. And Tally, one time a thing was taken: a row of day_fact, of the
shape shapes.TALLY, whose value is how many, whose word is the form as it was said and whose name is always NAME, so that a new name
for a thing touches no entry.

app/services/things.py reads and writes the first two, app/services/amounts.py the third. Their ids are the database's own."""
from sqlalchemy import delete, insert, select

from app import db, shape_store, shapes
from app.models import Base, UtcDateTime
from migrations.things_v1 import HOLDERS, amount_table, thing_tables

NAME = "thing"

things, names = thing_tables(Base.metadata, UtcDateTime())
amounts = amount_table(Base.metadata, UtcDateTime())


class Thing(Base):
    __tablename__ = things.name
    __table__ = things
    public_kind = "thing"


class ThingName(Base):
    __tablename__ = names.name
    __table__ = names


class Amount(Base):
    __tablename__ = amounts.name
    __table__ = amounts


Tally = shape_store.of_shape(shapes.TALLY)

# What an amount says, beside whose it is and what holds it.
SAID = ("thing_id", "value", "source", "said_value", "said_unit", "said_per")


def link(row_or_model) -> str | None:
    """The column of amount that names a row of this table. None: the table holds no amounts."""
    return HOLDERS.get(row_or_model.__table__.name)


def amounts_of(s, rows: list) -> dict[int, list[Amount]]:
    """{the id of each row: its amounts, in the order they were written}, for rows of one person and table."""
    held = {row.id: [] for row in rows}
    if rows:
        on = getattr(Amount, link(rows[0]))
        for amount in s.scalars(select(Amount).where(Amount.user_id == rows[0].user_id, on.in_(held)).order_by(Amount.id)):
            held[getattr(amount, link(rows[0]))].append(amount)
    return held


def said(amount: Amount) -> dict:
    return {name: getattr(amount, name) for name in SAID}


def replace(s, row, gone: list[Amount], new: list[dict]) -> None:
    """replace_each of one row."""
    replace_each(s, [(row, gone, new)])


def replace_each(s, changes: list[tuple]) -> None:
    """The one place an amount is written or taken off a row, for rows of one person. changes: (row, the amounts that go, what each
    new one says (SAID))."""
    if not changes:
        return
    s.execute(delete(Amount).where(Amount.user_id == changes[0][0].user_id,
                                   Amount.id.in_([amount.id for _, gone, _ in changes for amount in gone])))
    now = db.utcnow()
    s.flush()
    rows = [{"user_id": row.user_id, "created_at": now, link(row): row.id, **one} for row, _, new in changes for one in new]
    if rows:
        s.execute(insert(amounts), rows)
