"""The record of imports (Stage 9): a batch for each import, an item for each entry a published batch wrote, the
rows a file's preview stages, the mappings a person saved on the import page and the choices made for a staged
import's held days (0030), and the shapes of files the page did not recognise and the record of each undo (0032). Written only on the folded surface (folded: the rebuild on and every store switched),
where an item can point at an entry's revision; with any store not switched nothing reads or writes them, and every
answer is as it was. app/services/imports.py writes them, app/services/import_undo.py reads them back, and the delete,
the purge and the sweep remove them."""
import hashlib

from sqlalchemy import text
from sqlalchemy.dialects import postgresql, sqlite

from app import fitness_store, measure_store, weight_store
from app.models import Base, UtcDateTime
from migrations.import_v1 import COUNTS, STATUSES, tables
from migrations.import_v2 import CHOICES, MAPPING_CHARACTERS, tables as page_tables
from migrations.import_v3 import FILE_KINDS, SHAPE_ACCOUNTS, SHAPE_CHARACTERS, UNDO_COUNTS, tables as shape_tables

batches, items, stages = tables(Base.metadata, UtcDateTime())
mappings, choices = page_tables(Base.metadata, UtcDateTime())
shapes_seen, shapes, undos = shape_tables(Base.metadata, UtcDateTime())
__all__ = ("CHOICES", "COUNTS", "FILE_KINDS", "MAPPING_CHARACTERS", "SHAPE_ACCOUNTS", "SHAPE_CHARACTERS", "STATUSES",
           "UNDO_COUNTS", "Batch", "Choice", "Item", "Mapping", "Shape", "ShapeSeen", "Stage", "Undo", "folded")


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


def folded() -> bool:
    """mcp_server.build_server's folded, for the services: the rebuild on, and weight, measurements, activities, food,
    plans and notes all switched, as this process's settings select them."""
    return bool(weight_store.active() and measure_store.active()
                and all(fitness_store.active(domain) for domain in ("activity", "food", "plan", "memory")))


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
