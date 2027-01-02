"""The table of migration 0039 as the code reads it: PersonWant, what a person answered to a question of app/wants.py.
app/services/wants.py reads and writes it, and keeps there too which things a person stopped following."""
from app.models import Base, UtcDateTime
from migrations.wants_v1 import tables

(wants,) = tables(Base.metadata, UtcDateTime())


class PersonWant(Base):
    __tablename__ = wants.name
    __table__ = wants
