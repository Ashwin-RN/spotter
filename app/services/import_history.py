"""The person's imports on the import page, and the undo of one (Stage 9, package P5).

listing(user_id) -> [{id, when, source, kinds, state, said}]
    The person's published and undone batches, the newest first, SHOWN at most: when it published, in the person's
    own days, the source it named, what it wrote by kind, and its state (Imported, Undone, Partly undone: an undo
    that kept or could not reach some of what the batch wrote). said: an undone batch's sentences (said_lines).
record(user_id, batch_id) -> {id, when, source, kinds, replaced, state, undo, said} | None
    One batch as the page shows it after its yes: what it wrote by kind, the entries of the person's it replaced on
    held days, and, once undone, what the undo did in counts, and said (also undo.said): one sentence in the past for
    each kind of entry the undo did not bring back (RECORD_SAID), kept with the batch, so the page after the undo, a
    reload of it and the list say it for good. A batch written in parts also carries rows, the file's rows it wrote,
    read from its items, and unwritten, the sentence for the preview's rows it did not write (_rows_written).
undo_view(user_id, batch_id) -> {code, goes, back, kept, expired, gone} | None
    What an undo would do now, from import_undo.preview: what goes, what comes back where the import replaced the
    person's entry, what stays because the person changed it since (or its day would go out of range), what is not
    brought back because the import's entry that took its place stays, what is past undo, and what is already gone.
    Each with its count and up to EXAMPLES entries in words. code binds the yes. food: whether the import wrote food
    (the page names a food's entries only then); own: what the undo does to the own exercises the import made
    (import_file.undo_own), or None.
undo(user_id, batch_id, code) -> import_undo.confirm's answer, by web.
None, here and in record, is the one not found: another person's batch, a missing one and a malformed id alike.

An import written in parts (P6: a batch with a run, app/services/import_parts.py) is read from its run. listing's state
names a run still being written (RUN_STATES), and a finished one with days left for the person says how many; listing
and record carry progress, import_parts.progress as a dict (the page draws it), None for a batch with no run. Its
undo_view is counts and the code, read from its items and run, never import_undo.preview's members: an undo of it stops
the run and takes back what was written, in parts (import_parts.stop), and its undo answers {"batch": {"id", "status"},
"state", "entries", "written"}, the shape the page reads. For a batch with no run nothing of import_parts is called.
span_note(s, user_id, today, first, last) is the import_note get_log and get_trends carry, and get_figures has in its note,
while such an import is still being written for days they read.
"""

import json
from collections import Counter
from dataclasses import asdict
from datetime import timedelta

from sqlalchemy import func, select

from app import db, formatting, import_store, users
from app.models import User
from app.services import common, import_file, import_undo

SHOWN = 50  # batches the list shows
EXAMPLES = 5  # entries each list of an undo's preview shows in words
LISTED = ("published", "undone")
# Each kind as an entry Spotter holds: an item of the batch. A row of food is one item for each food in it, so food is
# counted in food entries, the unit an undo takes back; record adds the rows of food they came from.
KIND_COUNT = {"bodyweight": ("weigh-in", "weigh-ins"), "measurement": ("measurement", "measurements"),
              "lift_session": ("lift session", "lift sessions"), "cardio_entry": ("cardio entry", "cardio entries"),
              "food_entry": ("food entry", "food entries")}
ORDER = tuple(KIND_COUNT)
SOURCES = {"hevy": "Hevy", "myfitnesspal": "MyFitnessPal", "cronometer": "Cronometer", "strava": "Strava",
           "spotter": "A Spotter export"}
STATES = {"published": "Imported", "undone": "Undone", "partly": "Partly undone"}
# A run still being written, in the list's words (P6); done and stopped read as their batch does.
RUN_STATES = {"queued": "Accepted", "writing": "Writing", "waiting": "Waiting", "paused": "Paused",
              "undoing": "Undoing"}
STOPPABLE = ("queued", "writing", "waiting", "paused", "done")  # the run states import_parts.stop takes


def kinds_line(counts: dict, food_rows: int | None = None) -> str:
    """{kind: count} in words, in ORDER: '3 weigh-ins, 1 lift session'. Nothing: 'nothing'. With food_rows, the food
    entries say the rows of the file they came from: '6 food entries from 2 rows of food'."""
    parts = []
    for k in ORDER:
        if n := counts.get(k, 0):
            part = f"{formatting.show(n, 'count')} {KIND_COUNT[k][0] if n == 1 else KIND_COUNT[k][1]}"
            if k == "food_entry" and food_rows:
                part += f" from {formatting.show(food_rows, 'count')} {'row' if food_rows == 1 else 'rows'} of food"
            parts.append(part)
    return ", ".join(parts) if parts else "nothing"


def wrote_line(written: dict, filled: int) -> str:
    """What an import did, in the list of them: kinds_line of what it wrote, and how many entries it only filled in
    (imports.fill). The page of one import says the second in a sentence of its own."""
    more = f"{formatting.show(filled, 'count')} filled in" if filled else ""
    return ", ".join(filter(None, (kinds_line(written) if any(written.values()) or not filled else "", more)))


def source_words(namespace: str | None) -> str:
    if namespace is None:
        return "No app named"
    return SOURCES.get(namespace, namespace)


def _state(batch, undone) -> str:
    if batch.status == "undone" and undone is not None and (undone.kept or undone.expired):
        return "partly"
    return batch.status


def _items(s, user_id: int, batch_ids: list[int]) -> dict:
    """{batch id: {"written": Counter(kind), "updated": Counter(kind)}}."""
    item = import_store.Item
    out = {b: {"written": Counter(), "updated": Counter()} for b in batch_ids}
    if not batch_ids:
        return out
    for batch_id, kind, outcome, n in s.execute(
            select(item.batch_id, item.kind, item.outcome, func.count()).where(
                item.user_id == user_id, item.batch_id.in_(batch_ids))
            .group_by(item.batch_id, item.kind, item.outcome)):
        out[batch_id][outcome][kind] = n
    return out


def _runs(s, user_id: int, batch_ids: list[int]) -> dict:
    """{batch id: its run} for the batches written in parts (P6); the rest have none."""
    run = import_store.Run
    if not batch_ids:
        return {}
    return {r.batch_id: r for r in s.scalars(select(run).where(run.user_id == user_id, run.batch_id.in_(batch_ids)))}


def _progress(s, user_id: int, batch_id: int) -> dict | None:
    """import_parts.progress as a dict, or None. Called only for a batch with a run."""
    from app.services import import_parts  # here, not above: at load time it would import imports, a writer
    found = import_parts.progress(s, user_id, batch_id)
    return None if found is None else asdict(found)


def _state_words(batch, undone, run, progress: dict | None) -> str:
    """The list's state: a run still being written by its own word, else the batch's, with the days a finished run
    left for the person."""
    if run is not None and run.state in RUN_STATES:
        return RUN_STATES[run.state]
    words = STATES[_state(batch, undone)]
    review = (progress or {}).get("review") or 0
    if run is not None and run.state == "done" and review:
        words += f", {formatting.show(review, 'count')} {'day' if review == 1 else 'days'} to look at"
    return words


# ---------------------------------------------------------------- an import still being written (P6)
# An accepted import is written in parts after its yes (app/services/import_parts.py). While a
# run of the account is queued, writing, waiting or paused (import_parts.UNFINISHED but undoing), its todo parts'
# dates are writing_span's, and a read whose days meet them says so: get_log, get_log_page and the day page
# (app/services/log.py) for the days they show, get_trends for every day, as its trend and weeks read every weigh-in
# and workout, and get_figures up to the last day anything in it is read to (page_reads.answer). For an account with no such run, nothing is read or said.

def span_note(s, user_id: int, today, first=None, last=None) -> str | None:
    """agent_text.IMPORT_SPAN_NOTE when an import still being written holds a day from first to last (None: no bound
    on that side), else None. One look for such a run first, so an account with none never reaches
    import_parts.writing_span."""
    from app.services import import_parts  # here, not above: at load time it would import imports, a writer
    writing = [state for state in import_parts.UNFINISHED if state != "undoing"]
    run = import_store.Run
    if s.scalar(select(run.batch_id).where(run.user_id == user_id, run.state.in_(writing)).limit(1)) is None:
        return None
    span = import_parts.writing_span(s, user_id)
    if span is None or (first is not None and span.last < first) or (last is not None and span.first > last):
        return None
    from app import agent_text  # here: it imports the services
    return agent_text.IMPORT_SPAN_NOTE.format(days=formatting.days(span.first, span.last, today))


def _undos(s, user_id: int, batch_ids: list[int]) -> dict:
    undo = import_store.Undo
    if not batch_ids:
        return {}
    return {u.batch_id: u for u in s.scalars(select(undo).where(undo.user_id == user_id,
                                                                 undo.batch_id.in_(batch_ids)))}


def listing(user_id: int) -> list[dict]:
    """See the module notes. A read."""
    batch = import_store.Batch
    with db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return []
        today = users.today_for(user)
        rows = list(s.scalars(select(batch).where(batch.user_id == user_id, batch.status.in_(LISTED))
                              .order_by(batch.published_at.desc(), batch.id.desc()).limit(SHOWN)))
        ids = [b.id for b in rows]
        counted, undone, runs = _items(s, user_id, ids), _undos(s, user_id, ids), _runs(s, user_id, ids)
        progress = {b: _progress(s, user_id, b) for b in runs}
        return [{"id": b.id, "when": _when(b.published_at, user, today), "source": source_words(b.namespace),
                 "kinds": wrote_line(counted[b.id]["written"], import_file.filled_count(s, user_id, b.id)),
                 "state": _state_words(b, undone.get(b.id), runs.get(b.id), progress.get(b.id)),
                 "said": said_lines(b), "progress": progress.get(b.id)}
                for b in rows]


def _when(at, user, today) -> str:
    """A UTC time as the person's own day, in formatting.day's words."""
    return formatting.day(users.today_for(user, at), today)


def record(user_id: int, batch_id) -> dict | None:
    """See the module notes. A read."""
    with db.new_session() as s:
        user = s.get(User, user_id)
        batch = import_file._batch(s, user_id, batch_id) if user is not None else None
        if batch is None or batch.status not in LISTED:
            return None
        today = users.today_for(user)
        counted, undone = _items(s, user_id, [batch.id])[batch.id], _undos(s, user_id, [batch.id]).get(batch.id)
        item = import_store.Item
        food_rows = s.scalar(select(func.count()).select_from(item).where(  # a row's first food is its part 0
            item.user_id == user_id, item.batch_id == batch.id, item.kind == "food_entry",
            item.outcome == "written", item.part == 0))
        run = _runs(s, user_id, [batch.id]).get(batch.id)
        progress = _progress(s, user_id, batch.id) if run is not None else None
        out = {"id": batch.id, "when": _when(batch.published_at, user, today), "source": source_words(batch.namespace),
               "app": source_words(batch.namespace) if batch.namespace else None,
               "kinds": kinds_line(counted["written"], food_rows), "written": sum(counted["written"].values()),
               "replaced": sum(counted["updated"].values()), "state": _state_words(batch, undone, run, progress),
               "undone": batch.status == "undone", "undo": None, "said": said_lines(batch), "progress": progress}
        if run is not None:  # P6: what was written, from its items, never the preview's count (F11)
            out.update(_rows_written(s, user_id, batch, counted["written"], food_rows))
        if undone is not None:
            out["undo"] = {"when": _when(undone.created_at, user, today), "reverted": undone.reverted,
                           "kept": undone.kept, "expired": undone.expired, "gone": undone.gone,
                           "said": out["said"]}
        return out


def _rows_written(s, user_id: int, batch, written: Counter, food_rows: int) -> dict:
    """{rows, unwritten} of a batch written in parts (P6): rows, the file's rows it wrote, read from its items (a row of
    food is its foods' items, counted once by its first, part 0); unwritten, the sentences for the preview's rows it
    did not write, or None when it wrote them all: those on a day left for the person and kept as theirs (its review
    or kept parts, a unit a row), and the rest, which a stop came before."""
    part = import_store.Part
    units = [u for text in s.scalars(select(part.payload).where(
        part.user_id == user_id, part.batch_id == batch.id, part.state.in_(("review", "kept")))) if text
        for u in json.loads(text).get("units", [])]
    page = json.loads(batch.page) if batch.page else {}
    lines, in_file = page.get("row_lines"), page.get("file_counts")
    if lines and isinstance(in_file, dict):
        # The page counted the preview's rows in the file's rows (import_file.file_counts): these are counted so too,
        # by the sent rows their items and units came from (an item's position, a unit's k: the row's n as sent)
        item = import_store.Item
        at = s.scalars(select(item.position).where(item.user_id == user_id, item.batch_id == batch.id,
                                                   item.outcome == "written", item.position.is_not(None)).distinct())
        size = import_file._size(page)
        rows, kept = size(list(at)), size([u["k"] for u in units])
        ready = in_file.get("ready") or 0
    else:
        rows, kept = sum(n for kind, n in written.items() if kind != "food_entry") + food_rows, len(units)
        ready = batch.ready or 0
    missing = max(0, ready - rows)
    kept = min(kept, missing)
    lines = []
    for n, why in ((kept, "Spotter kept your entries on {its}."), (missing - kept, "the import was stopped first.")):
        if n:
            lines.append(f"{formatting.show(n, 'count')} {'row was' if n == 1 else 'rows were'} not written: "
                         + why.format(its="its day" if n == 1 else "their days"))
    return {"rows": rows, "unwritten": " ".join(lines) or None}


# An undone batch's sentence for each entry its undo left deleted in its place (import_undo.REPLACED_SAID), said in the
# past, so it stays true whatever is changed later: the result page after the undo, its reload and the list say it.
RECORD_SAID = {
    "replaced_deleted": ("{n} you had before this import {verb} not brought back by its undo: you had deleted the "
                         "import's entry that took {its} place."),
    "replaced_later": ("{n} you had before this import {verb} not brought back by its undo: a later import had taken "
                       "{its} place."),
}


def said_lines(batch) -> list[str]:
    """RECORD_SAID's sentences for an undone batch, from the counts its undo kept (import_undo.said_counts)."""
    counts = import_undo.said_counts(batch)
    return [RECORD_SAID[why].format(n="1 entry" if n == 1 else f"{formatting.show(n, 'count')} entries",
                                    verb="was" if n == 1 else "were", its="its" if n == 1 else "their")
            for why, n in counts.items() if why in RECORD_SAID]


def undo_view(user_id: int, batch_id) -> dict | None:
    """See the module notes. A read: nothing is set."""
    with db.new_session() as s:
        batch = import_undo._batch(s, user_id, batch_id)
        run = _runs(s, user_id, [batch.id]).get(batch.id) if batch is not None else None
        if run is not None:
            return _run_view(s, user_id, batch, run)
    found = import_undo.preview(user_id, batch_id)
    if "error" in found:
        return None
    with db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return None
        today = users.today_for(user)
        item = import_store.Item
        outcome = {(i.kind, i.entry_id): i.outcome for i in s.scalars(
            select(item).where(item.user_id == user_id, item.batch_id == found["batch"]["id"]))}
        models = import_store.destinations()

        def lines(members):
            out = []
            for m in members[:EXAMPLES]:
                model = models[m["kind"]]
                row = s.scalar(select(model).where(model.user_id == user_id, model.id == m["id"]))
                if row is not None:
                    out.append(import_file._entry_line(row, today))
            return out

        def group(members):
            return {"count": len(members), "kinds": kinds_line(Counter(m["kind"] for m in members)),
                    "examples": lines(members)}

        goes = [m for m in found["revert"] if outcome.get((m["kind"], m["id"])) == "written"]
        back = [m for m in found["revert"] if outcome.get((m["kind"], m["id"])) == "updated"]
        changed = [m for m in found["kept"] if m.get("why") == "changed"]
        replaced = [m for m in found["kept"] if m.get("why") in REPLACED]
        held = [m for m in found["kept"] if m.get("why") not in ("changed", *REPLACED)]
        batch = import_undo._batch(s, user_id, found["batch"]["id"])
        return {"batch": found["batch"]["id"], "code": found["code"], "goes": group(goes), "back": group(back),
                "changed": group(changed), "replaced": group(replaced), "held": group(held),
                "expired": group(found["expired"]),
                "gone": len(found["gone"]), "any": bool(found["revert"]), "said": found.get("said", []),
                "food": any(kind == "food_entry" and how == "written" for (kind, _), how in outcome.items()),
                "own": import_file.undo_own(s, user_id, batch) if batch is not None else None}


# The members an undo leaves deleted because what took their place stands, or was deleted since (import_undo._plan)
REPLACED = ("replaced_changed", "replaced_later", "replaced_deleted")


def _run_view(s, user_id: int, batch, run) -> dict | None:
    """undo_view of a batch written in parts: what it wrote and replaced so far, in counts, and the code. None when
    its run is not one stop takes (still checked, being undone, or ended). An undo of a run done more than
    common.VERSION_DAYS ago reaches nothing (import_parts.stop's old), so its members count as expired."""
    if batch.status != "published" or run.state not in STOPPABLE:
        return None
    counted = _items(s, user_id, [batch.id])[batch.id]
    old = run.done_at is not None and run.done_at <= db.utcnow() - timedelta(days=common.VERSION_DAYS)

    def group(kinds: Counter) -> dict:
        return {"count": sum(kinds.values()), "kinds": kinds_line(kinds), "examples": []}

    none = group(Counter())
    written, updated = counted["written"], counted["updated"]
    return {"batch": batch.id, "code": import_undo._code(batch),
            "goes": none if old else group(written), "back": none if old else group(updated),
            "changed": none, "replaced": none, "held": none,
            "expired": group(written + updated) if old else none, "gone": 0,
            "any": run.state != "done" or (not old and bool(written or updated)), "said": [],
            "progress": _progress(s, user_id, batch.id), "food": bool(written.get("food_entry")),
            "own": import_file.undo_own(s, user_id, batch)}


def undo(user_id: int, batch_id, code) -> dict:
    """import_undo.confirm, by web. A batch written in parts is stopped and taken back in parts there, under the same
    locks (import_undo._stop, import_parts.stop): no caller can undo one inline. See the module notes."""
    return import_undo.confirm(user_id, batch_id, code, "web")
