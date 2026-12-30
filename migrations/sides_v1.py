"""Frozen column, used by 0043 and app/shape_store.py: which way a person said a target goes. direction is plan_goal's own word for
it (plan_v1): down, at most so much, up, at least so much. Null: they never said. Never edit this file once 0043 has run on the
host."""
import sqlalchemy as sa

TABLE, NAME = "target_change", "direction"


def side_column() -> sa.Column:
    return sa.Column(NAME, sa.String(4), sa.CheckConstraint("direction IN ('up', 'down')", name="direction"))


def extend(changes) -> None:
    """The mapped target_change with it, last, as ALTER TABLE adds it."""
    changes.append_column(side_column())
