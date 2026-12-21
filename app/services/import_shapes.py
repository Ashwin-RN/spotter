"""The shapes of files the import page did not recognise (Stage 9, package P5): which unknown exports people bring, so
a reader can be written in code later. Live only on the folded surface, where the page that sends them is.

A shape is the file kind (csv or json) and its column names, each normalised (spaces folded, case folded) and the
list sorted: its fingerprint is the SHA-256 of that, as canonical JSON. The page sends, for each file it did not
recognise by a known signature and that the person mapped and previewed, the kind, the names and the mapping the
person confirmed. Never a cell value, a file name or a row: the page sends none, and nothing here would keep one.

record(s, user_id, shapes, now)
    Each shape counted against the account: one import_shape_seen row per account and fingerprint, times and first and
    last seen. Only the hash is kept per account. Once THRESHOLD different accounts hold a row for a fingerprint, its
    names and the mapping this send confirmed are kept readable in import_shape (the last confirmed mapping wins).
forget(s, user_id)
    Erasure's part: the account's rows deleted, and any shape that falls under THRESHOLD accounts loses its readable
    names. The purge and the account's delete call it, before the account's rows go.
listing() -> [{fingerprint, file_kind, columns, mapping, accounts, times, first_seen, last_seen}]
    The readable shapes held by THRESHOLD accounts or more, the most accounts first: the owner's page reads it.
"""

import hashlib
import json

from sqlalchemy import delete, func, select

from app import db, import_store

THRESHOLD = import_store.SHAPE_ACCOUNTS  # the one constant: 3 different accounts before any name is kept readable
SHAPES_SENT = 20  # shapes one send records, one a file (import_file.MAPPINGS)
NAMES = 200  # column names a shape holds (import_file.HEADERS)
NAME_CHARACTERS = 200


def normalised(name: str) -> str:
    """A column name as a shape holds it: its spaces folded to one, ends trimmed, case folded."""
    return " ".join(name.split()).casefold()


def columns(headers: list[str]) -> list[str]:
    """The shape's names: each normalised, sorted. A name the file repeats stays twice."""
    return sorted(normalised(h) for h in headers)


def fingerprint(file_kind: str, headers: list[str]) -> str:
    return hashlib.sha256(json.dumps({"kind": file_kind, "columns": columns(headers)}, ensure_ascii=False,
                                     separators=(",", ":"), sort_keys=True).encode("utf-8")).hexdigest()


def _text(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def record(s, user_id: int, shapes: list[dict], now) -> None:
    """See the module notes. shapes: as import_file.posted keeps them ({file_kind, headers, kind, fields,
    date_format}). Nothing is recorded off the folded surface. Each fingerprint is held first (_hold), so the
    count below reads every other account's row committed for it, whatever the timing: two accounts that take a
    shape over THRESHOLD at the same instant keep its names readable, and neither raises."""
    if not shapes or not import_store.folded():
        return
    seen = import_store.ShapeSeen
    sent = [(fingerprint(shape["file_kind"], shape["headers"]), shape) for shape in shapes[:SHAPES_SENT]]
    _hold(s, user_id, [mark for mark, _ in sent])
    for mark, shape in sent:
        import_store.upsert(s, seen.__table__, ("user_id", "fingerprint"),
                            {"user_id": user_id, "fingerprint": mark, "times": 1, "first_seen": now, "last_seen": now},
                            {"times": seen.__table__.c.times + 1, "last_seen": now})
        if _accounts(s, mark) < THRESHOLD:
            continue
        names = _text(columns(shape["headers"]))
        mapping = _text({"kind": shape["kind"], "date_format": shape.get("date_format"),
                         "fields": [[normalised(h), f] for h, f in zip(shape["headers"], shape["fields"])]})
        if len(names) > import_store.SHAPE_CHARACTERS or len(mapping) > import_store.SHAPE_CHARACTERS:
            continue
        import_store.upsert(s, import_store.Shape.__table__, ("fingerprint",),
                            {"fingerprint": mark, "file_kind": shape["file_kind"], "columns": names, "mapping": mapping,
                             "created_at": now, "updated_at": now}, {"mapping": mapping, "updated_at": now})


def _hold(s, user_id: int, marks: list[str]) -> None:
    """Every fingerprint here held until this transaction ends (import_store.hold): a record and a forget of one shape,
    whichever accounts send them, take their turns, so each counts what the others committed."""
    import_store.hold(s, user_id, *(f"import_shape:{mark}" for mark in sorted(set(marks))))


def _accounts(s, mark: str) -> int:
    seen = import_store.ShapeSeen
    return s.scalar(select(func.count(func.distinct(seen.user_id))).where(seen.fingerprint == mark))


def forget(s, user_id: int) -> int:
    """See the module notes. Returns the account's rows deleted. Each of the account's fingerprints is held first
    (_hold), so two erasures at the same instant count in turn: once any of them commits, a shape held by fewer than
    THRESHOLD accounts has no readable names, whatever the timing."""
    seen = import_store.ShapeSeen
    marks = sorted(set(s.scalars(select(seen.fingerprint).where(seen.user_id == user_id))))
    if not marks:
        return 0
    _hold(s, user_id, marks)
    s.execute(delete(seen).where(seen.user_id == user_id).execution_options(synchronize_session=False))
    for mark in marks:
        if _accounts(s, mark) < THRESHOLD:
            s.execute(delete(import_store.Shape).where(import_store.Shape.fingerprint == mark)
                      .execution_options(synchronize_session=False))
    return len(marks)


def listing() -> list[dict]:
    """See the module notes. A read."""
    seen = import_store.ShapeSeen
    with db.new_session() as s:
        counts = select(seen.fingerprint, func.count(func.distinct(seen.user_id)).label("accounts"),
                        func.sum(seen.times).label("times"), func.min(seen.first_seen).label("first_seen"),
                        func.max(seen.last_seen).label("last_seen")).group_by(seen.fingerprint).subquery()
        rows = s.execute(select(import_store.Shape, counts.c.accounts, counts.c.times, counts.c.first_seen,
                                counts.c.last_seen)
                         .join(counts, counts.c.fingerprint == import_store.Shape.fingerprint)
                         .where(counts.c.accounts >= THRESHOLD)
                         .order_by(counts.c.accounts.desc(), counts.c.times.desc(), import_store.Shape.id)).all()
        return [{"fingerprint": shape.fingerprint, "file_kind": shape.file_kind, "columns": json.loads(shape.columns),
                 "mapping": json.loads(shape.mapping), "accounts": accounts, "times": times,
                 "first_seen": first, "last_seen": last}
                for shape, accounts, times, first, last in rows]
