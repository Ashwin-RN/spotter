"""Frozen table of the first-time set-up, used by 0039 and app/want_store.py: what a person answered to each question of
app/wants.py (person_want), one row a person and question. No row: not asked. answer empty: skipped. No list of names or
answers stands here, so another question needs no migration. Never edit this file once 0039 has run on the host."""
import sqlalchemy as sa

from migrations.activity_v1 import owner


def tables(metadata, instant):
    """(person_want,)."""
    return (sa.Table("person_want", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("answer", sa.String(32)),  # null: skipped
        sa.Column("at", instant, nullable=False),  # when they last said it
        sa.Index("uq_person_want_name", "user_id", "name", unique=True)),)
