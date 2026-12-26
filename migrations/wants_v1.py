"""Frozen tables of the first-time set-up, used by 0039 and app/want_store.py. person_want: what a person answered to each
question of app/wants.py, one row a person and question. No row: not asked. answer empty: skipped. No list of names or
answers stands here, so another question needs no migration. person_app: each AI app the person got an answer through, one
row a person and app, so that what is offered once an app is offered once (app/services/first_use.py). app: the SHA-256 of the
id it signed in with, whatever its length. Never edit this file once 0039 has run on the host."""
import sqlalchemy as sa

from migrations.activity_v1 import owner


def tables(metadata, instant):
    """(person_want, person_app)."""
    return (sa.Table("person_want", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("answer", sa.String(32)),  # null: skipped
        sa.Column("at", instant, nullable=False),  # when they last said it
        sa.Index("uq_person_want_name", "user_id", "name", unique=True)),
        sa.Table("person_app", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("app", sa.String(64), nullable=False),
        sa.Column("at", instant, nullable=False),  # the first answer it got
        sa.Index("uq_person_app_app", "user_id", "app", unique=True)))
