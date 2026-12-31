"""Frozen table of a person's open look, used by 0045 and app/look_store.py (person_look), one row a person. No row: Spotter's own
look, and never another. A look is kept as it was sent, as JSON text: what may stand in one is app/own_look.py's to say, so another
choice in a look needs no migration. Never edit this file once 0045 has run on the host."""
import sqlalchemy as sa

from migrations.activity_v1 import owner


def tables(metadata, instant):
    """(person_look,)."""
    return (sa.Table("person_look", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("look", sa.Text),  # the look now. null: Spotter's own
        sa.Column("before", sa.Text),  # the look before it. null: none to go back to. {}: Spotter's own
        sa.Column("shown", sa.Text),  # the example last shown, not kept. null: none
        sa.Column("rules", sa.Integer),  # the number of the rules that look, the look now, passed. null: it is Spotter's own
        sa.Column("at", instant, nullable=False),  # when the row was last written
        sa.CheckConstraint("rules BETWEEN 1 AND 1000", name="rules"),  # as attempts: a number of Spotter's own, from 1 up by 1
        sa.Index("uq_person_look_user_id", "user_id", unique=True)),)
