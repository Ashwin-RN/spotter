"""Frozen columns, used by 0041 and the mapping of saved foods: whose the numbers of a saved food are. The two marks a food
entry has had from the start, estimated for its calories and macros_estimated for its protein, carbs and fat, so an entry
logged from the food says of its numbers what the food does.

mark_columns gives one definition to the migration and the mapping, its server default included: a food saved before reads
false, and so does a row whose insert names no mark. Never edit this file once 0041 has run on the host."""
import sqlalchemy as sa

TABLE = "food_saved"
MARKS = ("estimated", "macros_estimated")


def mark_columns() -> list[sa.Column]:
    return [sa.Column(name, sa.Boolean, nullable=False, server_default=sa.false()) for name in MARKS]


def extend(saved) -> None:
    """The mapped food_saved with its marks, last, as ALTER TABLE adds them."""
    for column in mark_columns():
        saved.append_column(column)
