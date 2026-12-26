"""The record of imports (Stage 9): a batch for each import, an item for each entry a published batch wrote, the
rows a file's preview stages, the mappings a person saved on the import page and the choices made for a staged
import's held days (0030), the shapes of files the page did not recognise and the record of each undo (0032), and an
import written in parts: its run, a large send's rows, its parts and the exercises its plan names (0034). An item also
holds the moment and the time zone its row was read in, and a digest of what the row said beside its numbers (0037). app/services/imports.py writes them,
app/services/import_undo.py reads them back, and the delete, the purge and the sweep remove them."""
import hashlib

from sqlalchemy import text
from sqlalchemy.dialects import postgresql, sqlite

from app import fitness_store, measure_store, weight_store
from app.models import Base, UtcDateTime
from migrations import details_v1
from migrations.import_v1 import COUNTS, STATUSES, tables
from migrations.import_v2 import CHOICES, MAPPING_CHARACTERS, tables as page_tables
from migrations.import_v3 import FILE_KINDS, SHAPE_ACCOUNTS, SHAPE_CHARACTERS, UNDO_COUNTS, tables as shape_tables
from migrations.import_v4 import (ITEM_UNDO, PART_REASONS, PART_STATES, RUN_BY, RUN_COUNTS, RUN_REASONS, RUN_STATES,
                                  extend, tables as part_tables)

batches, items, stages = tables(Base.metadata, UtcDateTime())
extend(batches, items)  # 0034: import_batch.page; import_item's place, group and undo columns
details_v1.extend(items, instant=UtcDateTime())  # 0037: import_item's moment, zone and said, as imported
mappings, choices = page_tables(Base.metadata, UtcDateTime())
shapes_seen, shapes, undos = shape_tables(Base.metadata, UtcDateTime())
runs, row_chunks, parts, run_exercises = part_tables(Base.metadata, UtcDateTime())
__all__ = ("CHOICES", "COUNTS", "FILE_KINDS", "ITEM_UNDO", "MAPPING_CHARACTERS", "PART_REASONS", "PART_STATES",
           "RUN_BY", "RUN_COUNTS", "RUN_REASONS", "RUN_STATES", "SHAPE_ACCOUNTS", "SHAPE_CHARACTERS", "STATUSES",
           "UNDO_COUNTS", "Batch", "Choice", "Item", "Mapping", "Part", "Rows", "Run", "RunExercise", "Shape",
           "ShapeSeen", "Stage", "Undo")


class Batch(Base):
    __tablename__ = batches.name
    __table__ = batches


class Item(Base):
    __tablename__ = items.name
    __table__ = items


class Stage(Base):
    __tablename__ = stages.name
    __table__ = stages


class Mapping(Base):
    __tablename__ = mappings.name
    __table__ = mappings


class Choice(Base):
    __tablename__ = choices.name
    __table__ = choices


class ShapeSeen(Base):
    """One account's count of one unrecognised file shape: the hash alone (0032)."""
    __tablename__ = shapes_seen.name
    __table__ = shapes_seen


class Shape(Base):
    """A shape's names and confirmed mapping, readable, while SHAPE_ACCOUNTS accounts or more have brought it. No
    owner (0032)."""
    __tablename__ = shapes.name
    __table__ = shapes


class Undo(Base):
    """What one undo of a batch did, in counts (0032)."""
    __tablename__ = undos.name
    __table__ = undos


class Run(Base):
    """A batch written in parts: its state, the plan version its yes accepted, the runner's claim and its counts
    (0034). Keyed by the batch's (user_id, batch_id)."""
    __tablename__ = runs.name
    __table__ = runs


class Rows(Base):
    """A large send's rows until its yes, a chunk of up to 1,000 a row, compressed (0034)."""
    __tablename__ = row_chunks.name
    __table__ = row_chunks


class Part(Base):
    """One part of a run's plan: its frozen units and its state (0034)."""
    __tablename__ = parts.name
    __table__ = parts


class RunExercise(Base):
    """An exercise a run's plan names, with the revision the plan read (0034). Its key to exercise has no ON DELETE
    action: a reserved exercise cannot be deleted."""
    __tablename__ = run_exercises.name
    __table__ = run_exercises


# The content of the item of an entry a batch filled (imports.fill): this mark before its digest. An updated item without
# it is of an entry a held day's "file" choice deleted. A digest alone holds no colon, so neither is read as the other.
FILLED = "filled:"


def filled(kind: str, entry_id: int) -> str:
    """The content of the item of a filled entry, in the column's 64 characters."""
    return (FILLED + hashlib.sha256(f"{kind}:{entry_id}".encode()).hexdigest())[:64]


def is_filled(item):
    """The condition that an item is of an entry its batch filled."""
    return (item.outcome == "updated") & item.content.startswith(FILLED)


def took_back(item):
    """The condition that the undo of an item's batch took its entry back. An undo from before its items said so is read as
    one that did."""
    return item.undo.is_(None) | (item.undo == "reverted")


def own_steps(items) -> set[int]:
    """The revisions of one entry at which an import, or the undo of one, made its next: no change of the person's. items:
    every item of the entry. An item that changed it was one step, from its prior revision to the next. One that an undo
    took back (undo, reverted) was one more, and an undo takes nothing back past a change of the person's: so the steps of
    the undos follow what they took back with only other steps of imports between. An undo from before its items said so
    counts as the person's: an entry is kept rather than lost. The step before its first revision, 0, is there where an
    import wrote it."""
    out, owed, at = {0} if any(item.outcome == "written" for item in items) else set(), 0, 1
    for item in sorted(items, key=lambda item: (item.prior_revision or 0, item.id)):
        if item.prior_revision:
            while owed and at < item.prior_revision:
                out.add(at)
                at, owed = at + 1, owed - 1
            out.add(item.prior_revision)
        at = item.revision
        owed += item.undo == "reverted"
    return out | set(range(at, at + owed))


def hold(s, user_id: int, *names: str) -> None:
    """The rest of this transaction serialised against every other that holds one of these names: a staging of the
    account's file (import_file._stage), a file shape's count (import_shapes). On PostgreSQL a transaction-scoped
    advisory lock for each name, keyed by the first 8 bytes of its SHA-256, taken in sorted order so two holders never
    wait on each other in a circle, and released at commit or rollback; under READ COMMITTED each statement after it
    reads what every earlier holder committed. On SQLite one writer holds the whole database: a write that changes
    nothing (common.lock_statement, on user_id's row) takes it now, before anything the caller reads next."""
    if s.get_bind().dialect.name == "postgresql":
        for name in sorted(set(names)):
            key = int.from_bytes(hashlib.sha256(name.encode("utf-8")).digest()[:8], "big", signed=True)
            s.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
        return
    from app.services.common import lock_statement
    s.execute(lock_statement("sqlite", user_id))


def upsert(s, table, keys: tuple[str, ...], values: dict, changes: dict) -> None:
    """One row inserted, or, where a row with the same keys is there already (another request's, committed a moment
    ago), changes made to it instead: never a unique violation (usda._upsert's way)."""
    insert = (postgresql if s.get_bind().dialect.name == "postgresql" else sqlite).insert
    s.execute(insert(table).values(**values).on_conflict_do_update(index_elements=list(keys), set_=changes))


def destinations() -> dict:
    """The model of each kind an item names, on the switched stores."""
    return {"bodyweight": weight_store.Weight, "measurement": measure_store.Event,
            "lift_session": fitness_store.ActivitySession, "cardio_entry": fitness_store.ActivityCardio,
            "food_entry": fitness_store.FoodLog}
