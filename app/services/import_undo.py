"""Batch undo (Stage 9, package P1): an import's entries taken back together. The import page
offers it (import_history; the owner's pick D7: Settings only, no assistant function).

preview(user_id, batch_id) -> {batch, code, revert, kept, expired, gone}
confirm(user_id, batch_id, code[, by]) -> {batch, reverted, kept, expired, gone}

code binds a confirm to the batch its preview read: its id, account, creation and token. A batch's id is never given
again (import_v1: AUTOINCREMENT on SQLite, a sequence on Postgres), and a code for an erased batch names no later one:
it is not_found.

Each list holds members: {kind, id, revision (the entry's now, or None when it is gone), committed (its revision
once the batch committed)}, and a kept member its why. A member is an entry the batch wrote (an item, outcome written)
or changed (outcome updated: the import page's "take the file's" choice deletes the person's entry of a held day, and an
entry already there is given what nobody had said of it, imports.fill).
    revert   unchanged by the person since the batch: each change since, if any, is another import's or the undo of one
             (import_store.own_steps), and it is live, or, for an updated entry the batch deleted, still deleted. A
             written entry is deleted through the delete's own path (entries.remove), whatever a later import filled in
             of it, an updated one the batch deleted comes back as it was, and one it filled loses what this batch
             gave it and nothing else (_take_out): what a later import gave stays. Any other updated one is put back
             to the version this batch's own edit kept, through its store's undo. Each is a new revision: no row is
             deleted outright.
             A day of measurements goes back together: what goes of it and what comes back is judged as the day will
             then stand (measure.judged), and when it could not, all of it is kept and the day is left as it is.
    kept     left as it is, and reported, with why: changed (edited, deleted and restored, or deleted by the person
             since: a later edit is never lost to an undo), out_of_range (of a day whose value would then be outside the
             kind's range), refused (of a day that holds another live value of a kind with one a day, or one its store's
             undo refused at the confirm), replaced_changed (an entry the batch deleted in its day's place,
             left deleted because the batch's entry that took its place on that day, of that kind and activity, is
             kept as changed: both back would count the day twice).
    expired  past what undo can rest on: a batch published more than common.VERSION_DAYS (90) days ago, or an
             updated entry that no longer keeps the version from before the batch, or keeps a newer one that is no
             fill's. Reported, never touched.
    gone     the entry no longer exists, or the undo of the import that wrote it took it away, and with it what this
             batch filled in.
preview and confirm decide the members by the same rules (_decided), so what a preview says comes back does. confirm
reverts every member of revert together (_revert), in one transaction under the person's lock after the write limit; a
member reverts only when something was put back. The batch is marked undone only when one did: a confirm that reverts nothing leaves it
published, and says so. An undo that reverted something leaves its counts in import_undo (0032), for the page and the
export, and the counts behind its sentences (said) on the batch (SAID_KEY, said_counts), so its page says them for
good. Every other member is reported as it stands. A batch already undone, or one that never
published, is nothing_to_undo; another person's, one erased, or a code that is not this batch's, is not_found.
Erasure wins over undo: the purge and the account's delete remove every batch. A re-import after an undo previews
afresh: the undone entries are deleted imported rows, already there, so none comes back silently.

A batch written in parts (P6, import_parts) is undone in parts by its runner: undo_members decides and reverts whole
groups, or up to import_parts.UNDO_PART ungrouped written items, by the same rules (_decided); end_in_parts closes the
batch from the recorded decisions. Inline or in parts, each item keeps what the undo decided of it (undo, undo_why):
import_store.own_steps knows an undo's own changes by it.
A batch with no run undoes inline here. Either undo's end, once something was reverted here or once the
runner's undo in parts ends, takes back the own exercises the batch's preview made by cancel's rule, hides one that
only its own entries name (the owner's ruling of 2026-12-21, "Hide it") and keeps its hidden marks
(import_file.after_undo). A restore of one of those entries (_restore, as entries.restore_entry) shows such an
exercise again (exercises_own.show_for). Every change is by whoever asked for the undo.
"""

import json
import logging
from datetime import timedelta

from sqlalchemy import func, or_, and_, select
from sqlalchemy.orm import selectinload

from app import db, details, fitness_store, import_store, metrics, users
from app.models import User
from app.rules import error
from app.services import common, entries, measure, weight
from app.services.common import check_write_limit, lock_user, no_account, not_found

log = logging.getLogger(__name__)

KIND = "import"
NOTHING = ("nothing_to_undo", "This import has nothing to undo: it was undone already, or never written.",
           "Read the import again.")
LISTS = ("revert", "kept", "expired", "gone")
ROWS_AT_ONCE = 1_000  # entry ids one read of a kind holds (P6)


def preview(user_id: int, batch_id) -> dict:
    """What confirm would do now, and the code a confirm sends back. A read: nothing is set."""
    with db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        batch = _batch(s, user_id, batch_id)
        if batch is None:
            return not_found(KIND)
        plan = _plan(s, batch)
        out = {"batch": _out(batch), "code": _code(batch), **{name: [_member(m) for m in plan[name]] for name in LISTS}}
        said = _said(plan["kept"])
        return {**out, "said": said} if said else out


def confirm(user_id: int, batch_id, code, by: str = "web") -> dict:
    """Revert the unchanged members together and, when one reverted, mark the batch undone; report the rest. See the
    module notes."""
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if not weight._allowed(s, user, by):
            return weight._refused()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        batch = _batch(s, user.id, batch_id, lock=True)  # the account first, then the batch, as every import path
        if batch is None or not isinstance(code, str) or code != _code(batch):
            return not_found(KIND)
        run = s.get(import_store.Run, (user.id, batch.id))
        if run is not None:  # P6: a batch written in parts is never undone inline, whoever asks
            return _stop(s, user, batch, run, code, by)
        if batch.status != "published":
            return error(*NOTHING)
        plan = _plan(s, batch)
        reverted, refused = _revert(s, user, plan["revert"], by)
        kept = plan["kept"] + refused
        if reverted:
            batch.status = "undone"
            _decided_so(reverted, kept, plan)
            # What this undo did, in counts (0032): the page says it, and a batch with any member kept or expired
            # reads as partly undone.
            s.add(import_store.Undo(user_id=user.id, batch_id=batch.id, reverted=len(reverted), kept=len(kept),
                                    expired=len(plan["expired"]), gone=len(plan["gone"]), created_at=db.utcnow()))
            _keep_said(batch, kept)
            # The own exercises its preview made taken back, and its hidden marks kept (P6 fix: the one end of an
            # undo, inline here, in parts by the runner)
            from app.services import import_file  # here, not above, as the other services read the import page's
            import_file.after_undo(s, user.id, batch)
        s.flush()
        out = {"batch": _out(batch), "reverted": [_member(m) for m in reverted], "kept": [_member(m) for m in kept],
               "expired": [_member(m) for m in plan["expired"]], "gone": [_member(m) for m in plan["gone"]]}
        said = _said(kept)
        return {**out, "said": said} if said else out


def _stop(s, user, batch, run, code: str, by: str) -> dict:
    """The undo of a batch written in parts (P6), in confirm's transaction (the account, the person's say, the write
    limit and the batch held, the code checked): import_parts.stop holds the run, stops it and takes back what was
    written, in parts, by the runner. {"batch": {"id", "status"}, "state", "entries", "written"}, the shape the import
    page reads (context_web reads done["batch"]["id"]), or the refusal. A run never accepted (checking, ready) has
    nothing written to take back."""
    from app.services import import_parts  # here, not above: import_parts reads this module back
    if run.state in ("checking", "ready"):
        return error(*NOTHING)
    done = import_parts.stop(s, user, batch, code, by)
    if done.error == "not_found":
        return not_found(KIND)
    if done.error == "nothing_to_undo":
        return error(*NOTHING)
    if done.error is not None:
        return error(done.error, "Spotter could not stop that import.", "Read the import again.")
    return {"batch": {"id": batch.id, "status": batch.status}, "state": done.state, "entries": done.entries,
            "written": done.written}


def _batch(s, user_id: int, batch_id, lock: bool = False):
    """The person's own batch by its id, or None: another person's, an erased one and a malformed id alike. lock: its
    row held (FOR UPDATE) to the end of the transaction."""
    found = common.entry_id(batch_id)
    if found is None:
        return None
    query = select(import_store.Batch).where(import_store.Batch.user_id == user_id, import_store.Batch.id == found)
    return s.scalar(query.with_for_update() if lock else query)


def _code(batch) -> str:
    """What binds a confirm to this batch and no other: its account, id, creation, digest and token's hash."""
    return common.fingerprint("import_undo", {
        "user": batch.user_id, "id": batch.id, "created_at": batch.created_at.isoformat(),
        "digest": batch.source_digest, "proposal": batch.proposal})[:24]


def _plan(s, batch) -> dict:
    """What _decided says of every item of a published batch; four empty lists for any other."""
    if batch.status != "published":
        return {name: [] for name in LISTS}
    old = batch.published_at <= db.utcnow() - timedelta(days=common.VERSION_DAYS)
    items = list(s.scalars(select(import_store.Item).where(import_store.Item.user_id == batch.user_id,
                                                           import_store.Item.batch_id == batch.id)
                           .order_by(import_store.Item.id)))
    return _decided(s, batch.user_id, items, old, _replaced_later(s, batch))


def _decided(s, user_id: int, items: list, old: bool, later: set) -> dict:
    """{revert, kept, expired, gone}: each a list of (item, entry row or None, why or None), in the order the batch
    wrote them. The one set of rules: preview's, confirm's and an undo part's. old: past what an undo can reach. later:
    _replaced_later of the batch."""
    from app.services import imports  # here, not above, as the other services read the import's
    out = {name: [] for name in LISTS}
    rows = _rows(s, user_id, items)
    # every import's items of those that moved on since: whose each change was
    every = imports._items_of(s, user_id, {
        (item.kind, item.entry_id) for item in items
        if (row := rows.get((item.kind, item.entry_id))) is not None and row.revision != item.revision})
    given = _given(s, user_id, [(item, rows.get((item.kind, item.entry_id))) for item in items])
    for item in items:
        row, others = rows.get((item.kind, item.entry_id)), every.get((item.kind, item.entry_id), ())
        name, why = _written_rule(item, row, old, others) if item.outcome == "written" else \
            _updated_rule(s, item, row, old, others, given)
        out[name].append((item, row, why))
    # An entry the batch deleted in its day's place comes back only when what took its place goes: a live entry of
    # the batch on that day, of that kind and activity, kept because the person changed it since, still stands in
    # for it (replaced_changed). Both on the day would count it twice, and the person's later edit is never lost to an
    # undo. Nor does it come back when the batch's entry that took its place was deleted since: by a later import that
    # took that day in its turn (replaced_later), or by the person (replaced_deleted, the owner's pick by the lead:
    # their own delete of the day's entry stands, and the answer says so).
    standing = _standing([m for m in out["kept"] if m[0].outcome == "written"], later)
    back = [m for m in out["revert"] if _comes_back(m)]
    left = {m[0].id: why for m in back if (why := standing.get(_place(m[0], m[1]))) is not None}
    left |= _days_left(s, user_id, [m for m in out["revert"] if m[0].id not in left])
    out["kept"] += [(item, row, left[item.id]) for item, row, _ in out["revert"] if item.id in left]
    out["kept"].sort(key=lambda m: m[0].id)
    out["revert"] = [m for m in out["revert"] if m[0].id not in left]
    return out


def _comes_back(member) -> bool:
    """Whether a member of revert is an entry the batch deleted in its day's place, which an undo brings back."""
    item, row, _ = member
    return item.outcome == "updated" and row.deleted_at is not None


def _days_left(s, user_id: int, revert: list) -> dict:
    """{item id: why} of every measurement to revert whose day could not hold what the undo would leave on it:
    out_of_range, or refused for a second live value of a kind that has one a day. A day goes back whole or is left as it
    is, so each member of such a day is here. One put back to an earlier version of itself is its own undo's to judge."""
    days = [m for m in revert if m[0].kind == "measurement" and (m[0].outcome == "written" or _comes_back(m))]
    faults = measure.judged(s, user_id, [row for item, row, _ in days if item.outcome == "written"],
                            [row for item, row, _ in days if item.outcome == "updated"])
    if not faults:
        return {}
    today, out = users.today_for(s.get(User, user_id)), {}
    for item, row, _ in days:
        fault = faults.get((row.kind, metrics.on_or_before(row.date, today)))
        if fault:
            out[item.id] = "out_of_range" if fault["error"] == "invalid_field" else "refused"
    return out


def _revert(s, user, members: list, by) -> tuple[list, list]:
    """(the members reverted, those their store's undo refused): what the batch wrote is deleted first, then what it took
    the place of comes back, so no day holds both in between. Then what it filled is taken out (_take_out)."""
    reverted, refused, filled = [], [], []
    for item, row, _ in sorted(members, key=lambda m: m[0].outcome != "written"):
        if item.outcome == "written":
            entries.remove(s, row, by)
        elif row.deleted_at is not None:
            _restore(s, row, by)
        elif _filled(item):
            filled.append((item, row))
            continue
        elif entries._undo_edit(s, user, fitness_store.kind_of(row), row, by).get("undone") is not True:
            refused.append((item, row, "refused"))  # nothing was put back: left, and reported
            continue
        reverted.append((item, row, None))
    taken = _take_out(s, user.id, filled, by)
    for item, row in filled:
        (reverted if item.id in taken else refused).append((item, row, None if item.id in taken else "refused"))
    return reverted, refused


def _rows(s, user_id: int, items) -> dict:
    """{(kind, entry id): row} of the entries these items name, ROWS_AT_ONCE ids a read of a kind (P6)."""
    models = import_store.destinations()
    by_kind: dict[str, set] = {}
    for item in items:
        by_kind.setdefault(item.kind, set()).add(item.entry_id)
    out = {}
    for kind, ids in by_kind.items():
        model, ordered = models[kind], sorted(ids)
        whole = [selectinload(model.sets)] if hasattr(model, "sets") else []  # a workout is deleted and kept with its sets
        for start in range(0, len(ordered), ROWS_AT_ONCE):
            for row in s.scalars(select(model).options(*whole).where(
                    model.user_id == user_id, model.id.in_(ordered[start:start + ROWS_AT_ONCE]))):
                out[(kind, row.id)] = row
    return out


def _untouched(item, row, others) -> bool:
    """Whether nobody but an import has changed an entry since this item's own change of it. others: every import's items
    of it."""
    return set(range(item.revision, row.revision)) <= import_store.own_steps(others)


def _written_rule(item, row, old: bool, others) -> tuple:
    """(list, why) for an entry the batch wrote: gone, expired, kept (changed) or revert."""
    if row is None:
        return "gone", None
    if old:
        return "expired", None
    if row.deleted_at is not None or not _untouched(item, row, others):
        return "kept", "changed"
    return "revert", None


def _updated_rule(s, item, row, old: bool, others, given: dict) -> tuple:
    """(list, why) for an entry the batch changed (deleted in its day's place, or filled), before the standing check.
    given: what it gave each entry it filled (_given)."""
    if row is None:
        return "gone", None
    if old:
        return "expired", None
    if row.deleted_at is not None and row.revision == item.revision:
        return "revert", None  # the batch deleted it in its day's place, and nothing since
    if row.deleted_at is not None and _untouched(item, row, others) and any(
            x.outcome == "written" and x.undo == "reverted" for x in others):
        return "gone", None  # filled, and taken away since by the undo of the import that wrote it
    if row.deleted_at is not None or not _untouched(item, row, others):
        return "kept", "changed"
    if item.id not in given if _filled(item) else not _version_kept(s, item, row):
        return "expired", None
    return "revert", None


def _replaced_later(s, batch) -> set:
    """(kind, entry id) of each entry a later published batch of the person's deleted in its day's place, never one it only
    filled: later by published_at, then id (P6: a batch written in parts publishes at its yes, and ids no longer follow that order)."""
    item, other = import_store.Item, import_store.Batch
    if batch.published_at is None:
        later = other.id > batch.id
    else:
        later = or_(other.published_at > batch.published_at,
                    and_(other.published_at == batch.published_at, other.id > batch.id))
    return {(kind, entry_id) for kind, entry_id in s.execute(
        select(item.kind, item.entry_id).join(other, (other.user_id == item.user_id) & (other.id == item.batch_id))
        .where(item.user_id == batch.user_id, item.outcome == "updated", ~import_store.is_filled(item), other.id != batch.id,
               other.status == "published", later))}


def _standing(written: list, later: set) -> dict:
    """{place: why} the kept written members of a batch, or of one group, stand in for: replaced_changed for one left
    live, else replaced_later or replaced_deleted for one deleted since."""
    standing: dict[tuple, str] = {}
    for item, row, _ in written:
        if row is None:
            continue
        place = _place(item, row)
        if row.deleted_at is None:
            standing[place] = "replaced_changed"
        elif place not in standing:
            standing[place] = "replaced_later" if (item.kind, item.entry_id) in later else "replaced_deleted"
    return standing


def undo_members(s, user, batch, members: list, old: bool, later: set, by: str) -> None:
    """One undo part's members (P6, section 6.6), whole groups or written items with no group, decided by _decided's rules
    on live rows and reverted at once, each item's undo and undo_why written as decided. The rest of a day of measurements
    one of them is of goes with them (_rest_of_days), as a day goes back together. old: frozen at the stop. later:
    _replaced_later of the batch."""
    members = sorted(members + _rest_of_days(s, user, batch, members), key=lambda item: item.id)
    found = _decided(s, batch.user_id, members, old, later)
    reverted, refused = _revert(s, user, found["revert"], by)
    _decided_so(reverted, found["kept"] + refused, found)
    s.flush()


def _decided_so(reverted: list, kept: list, found: dict) -> None:
    """What an undo decided of each member, on its item."""
    for name, some in (("reverted", reverted), ("kept", kept), ("expired", found["expired"]), ("gone", found["gone"])):
        for item, _, why in some:
            item.undo, item.undo_why = name, why


def _rest_of_days(s, user, batch, members: list) -> list:
    """The batch's other measurements not decided yet, of the days those among members count on: a part's cut falls where
    it falls, and a day is undone whole."""
    Item, Event = import_store.Item, import_store.destinations()["measurement"]
    here = [item for item in members if item.kind == "measurement"]
    if not here:
        return []
    today, taken = users.today_for(user), {item.id for item in here}
    days = {(row.kind, metrics.on_or_before(row.date, today)) for row in _rows(s, batch.user_id, here).values()}
    dates, out = sorted({on for _, on in days}), []
    for start in range(0, len(dates), measure.DATES_AT_ONCE):
        some = dates[start:start + measure.DATES_AT_ONCE]
        dated = Event.date.in_(some) if today not in some else or_(Event.date.in_(some), Event.date > today)
        for item, kind, on in s.execute(select(Item, Event.kind, Event.date).join(
                Event, and_(Event.user_id == Item.user_id, Event.id == Item.entry_id)).where(
                Item.user_id == batch.user_id, Item.batch_id == batch.id, Item.kind == "measurement",
                Item.undo.is_(None), dated)):
            if item.id not in taken and (kind, metrics.on_or_before(on, today)) in days:
                out.append(item)
    return out


def end_in_parts(s, user, batch) -> None:
    """The end of an undo in parts (P6): when anything was reverted, the batch undone, one import_undo row of the
    recorded counts and the sentences' counts kept (_keep_said); else the batch stays published."""
    Item = import_store.Item
    counts = dict(s.execute(select(Item.undo, func.count()).where(Item.user_id == batch.user_id,
                                                                    Item.batch_id == batch.id,
                                                                    Item.undo.is_not(None)).group_by(Item.undo)).all())
    if not counts.get("reverted"):
        return
    batch.status = "undone"
    s.add(import_store.Undo(user_id=batch.user_id, batch_id=batch.id, reverted=counts.get("reverted", 0),
                            kept=counts.get("kept", 0), expired=counts.get("expired", 0), gone=counts.get("gone", 0),
                            created_at=db.utcnow()))
    kept = [(None, None, why) for why in s.scalars(select(Item.undo_why).where(
        Item.user_id == batch.user_id, Item.batch_id == batch.id, Item.undo == "kept"))]
    _keep_said(batch, kept)
    s.flush()


# The undo's answer, in one plain sentence each, for what an undo leaves deleted in the batch's place
REPLACED_SAID = {
    "replaced_deleted": ("{n} you had before this import {verb} not brought back: you deleted the import's entry that "
                         "took {its} place, and that delete stands."),
    "replaced_later": ("{n} you had before this import {verb} not brought back: a later import took {its} place, and "
                       "that one stands."),
}


def _said(kept: list) -> list[str]:
    """The answer's sentences for the members an undo leaves deleted in the batch's place (REPLACED_SAID)."""
    out = []
    for why, words in REPLACED_SAID.items():
        n = sum(1 for _, _, w in kept if w == why)
        if n:
            out.append(words.format(n="1 entry" if n == 1 else f"{n} entries", verb="is" if n == 1 else "are",
                                    its="its" if n == 1 else "their"))
    return out


# Where an undone batch keeps the counts behind its undo's sentences (_said), so the page says them after the undo, on
# a reload and for good: the batch's made record, which nothing reads once a batch has published. A stored value with
# no column of its own: import_undo would hold them as two counts, as it holds reverted and kept, once a migration
# adds them.
SAID_KEY = "undo_said"


def _not_back(kept: list) -> dict:
    """{why: count} of the members an undo leaves deleted in the batch's place that its sentences name (REPLACED_SAID),
    the ones with none left out."""
    counts = {why: sum(1 for _, _, w in kept if w == why) for why in REPLACED_SAID}
    return {why: n for why, n in counts.items() if n}


def _keep_said(batch, kept: list) -> None:
    """The counts behind this undo's sentences kept on the batch (SAID_KEY), when there are any."""
    counts = _not_back(kept)
    if counts:
        held = json.loads(batch.made) if batch.made else {}
        batch.made = json.dumps({**held, SAID_KEY: counts}, separators=(",", ":"))


def said_counts(batch) -> dict:
    """{why: count} an undone batch's undo left deleted in its place, as _keep_said kept them: {} when none."""
    if batch.status != "undone" or not batch.made:
        return {}
    try:
        counts = json.loads(batch.made).get(SAID_KEY) or {}
    except (ValueError, AttributeError) as unread:
        log.warning("An undone import batch's stored counts could not be read: %s", type(unread).__name__)
        return {}
    return {why: n for why, n in counts.items() if why in REPLACED_SAID and isinstance(n, int) and n > 0}


def _place(item, row) -> tuple:
    """An entry's place on its day: its kind, its date, and a cardio entry's activity or a measurement's kind (P6: a
    waist kept stands in for no hip)."""
    part = getattr(row, "exercise_id", None) if item.kind == "cardio_entry" else \
        getattr(row, "kind", None) if item.kind == "measurement" else None
    return item.kind, row.date, part


def _filled(item) -> bool:
    """Whether an updated item is of an entry its batch filled (import_store.is_filled)."""
    return item.content.startswith(import_store.FILLED)


def _version_kept(s, item, row) -> bool:
    """Whether an updated entry's newest kept version is the one this batch's own edit kept: an edit, of the
    revision the entry held before the batch (prior_revision), no older than common.VERSION_DAYS. Only then does its
    store's undo put back what the batch changed."""
    version = common.newest_version(s, row)  # as entries._undo_edit reads it
    return (version is not None and version.why == "edit"
            and json.loads(version.before).get("revision") == item.prior_revision)


def _given(s, user_id: int, changed: list[tuple]) -> dict:
    """{item id: what its batch gave the entry it filled (imports.fill), by name: {start, details, sets: the names of each
    set in its order}}, read from the version the fill kept and what the entry was next. None of an item that filled
    nothing, or whose entry keeps that version no more. Where nobody but an import has changed the entry since, its sets
    stand as they did. changed: (item, its entry or None)."""
    from app.services import imports  # here, not above, as the other services read the import's
    filled = [(item, row) for item, row in changed if row is not None and _filled(item)]
    states, out = imports._states(s, user_id, {(item.kind, item.entry_id): row for item, row in filled}), {}

    def more(a: dict, b: dict) -> set:
        return set(b) - set(a)

    for item, _ in filled:
        stood = states[(item.kind, item.entry_id)]
        for was, now in zip(stood, stood[1:]):
            if was.get("revision") == item.prior_revision:
                out[item.id] = {
                    "start": bool(now.get("occurred_at")) and not was.get("occurred_at"),
                    "details": more(*(details.load(x.get("details")) for x in (was, now))),
                    "sets": [more(common.set_said(a), common.set_said(b)) for a, b in zip(
                        common.version_sets(was.get("sets", [])), common.version_sets(now.get("sets", [])))]}
                break
    return out


def _take_out(s, user_id: int, filled: list[tuple], by) -> set:
    """What a batch gave each entry it filled (item, entry), out of it again (_given), at the entry's next revision, with
    its version kept as an undo keeps it: the ids of the items it was done for. Whatever else an entry holds stays, a later
    import's fill too."""
    done = set()

    def without(text, names):
        return details.dump({name: value for name, value in details.load(text).items() if name not in names})

    for start in range(0, len(filled), ROWS_AT_ONCE):
        some = filled[start:start + ROWS_AT_ONCE]
        given = {k: x for k, x in _given(s, user_id, some).items() if x["start"] or x["details"] or any(x["sets"])}
        mine = [(row, given[item.id]) for item, row in some if item.id in given]
        common.keep_versions(s, [row for row, _ in mine], by, "undo")
        for row, its in mine:
            if its["start"]:
                row.occurred_at = row.original_time = None
            row.details = without(row.details, its["details"])
            for x, names in zip(sorted(row.sets, key=lambda x: x.id) if any(its["sets"]) else (), its["sets"]):
                x.details = without(x.details, names)
        s.flush()
        done |= set(given)
    return done


def _restore(s, row, by) -> None:
    """A deleted entry back in its place, at its next revision, as restore_entry restores one. Its day was judged with
    the rest of the undo (_days_left)."""
    common.move_on(s, row, by, "restore")
    row.deleted_at = None
    s.flush()
    from app.services import exercises_own  # an own exercise an import's undo hid, shown again as restore_entry does
    exercises_own.show_for(s, row.user_id, row, by)


def _member(member) -> dict:
    item, row, why = member
    out = {"kind": item.kind, "id": item.entry_id, "revision": None if row is None else row.revision,
           "committed": item.revision}
    return {**out, "why": why} if why else out


def _out(batch) -> dict:
    return {"id": batch.id, "status": batch.status, "published_at": batch.published_at.isoformat()
            if batch.published_at else None,
            "counts": {name: getattr(batch, name) for name in import_store.COUNTS}}
