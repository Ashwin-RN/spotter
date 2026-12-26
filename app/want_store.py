"""The tables of migration 0039 as the code reads them: PersonWant, what a person answered to a question of app/wants.py
(app/services/wants.py reads and writes it), and PersonApp, an AI app they got an answer through (app/services/first_use.py)."""
from app.models import Base, UtcDateTime
from migrations.wants_v1 import tables

wants, apps = tables(Base.metadata, UtcDateTime())


class PersonWant(Base):
    __tablename__ = wants.name
    __table__ = wants


class PersonApp(Base):
    __tablename__ = apps.name
    __table__ = apps
