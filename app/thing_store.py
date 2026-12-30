"""The tables of migration 0044 as the code reads them: Thing, what a person takes or follows, ThingName, each name one goes by, and
Amount, how much of a thing a food or a thing that is taken holds. And Tally, one time a thing was taken: a row of day_fact, of the
shape shapes.TALLY, whose value is how many, whose word is the form as it was said and whose name is always NAME, so that a new name
for a thing touches no entry.

app/services/things.py reads and writes the first two, app/services/amounts.py the third. Their ids are the database's own."""
from app import shape_store, shapes
from app.models import Base, UtcDateTime
from migrations.things_v1 import amount_table, thing_tables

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
