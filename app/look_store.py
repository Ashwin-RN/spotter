"""The table of migration 0045 as the code reads it: PersonLook, a person's open look (app/own_look.py), the one before it and the
example last shown, each as it was sent."""
from app.models import Base, UtcDateTime
from migrations.looks_v1 import tables

(looks,) = tables(Base.metadata, UtcDateTime())


class PersonLook(Base):
    __tablename__ = looks.name
    __table__ = looks
