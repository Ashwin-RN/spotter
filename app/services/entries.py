"""Any entry by its id: read it, edit it, delete it, restore it.

The kinds are the entry tables themselves (models.entry_models(), named by table), so a table a
later stage adds is readable, deletable and restorable here with no new code. A goal can also be
read by id; it is never deleted, only closed with set_goal (status dropped).

get_entry(user_id, kind, entry_id)       -> {kind, id, entry, links, updated_at}
entry_to_delete(user_id, kind, entry_id) -> {kind, id, entry, summary}: the delete page's read
edit_entry(user_id, kind, entry_id, changes, by[, drawn_at])
                                         -> {kind, id, changed, before, after, summary, links[, note]}
delete_entry(user_id, kind, entry_id[, by, confirm])
                                         -> {kind, id, deleted: true, entry, note}
                                            by claude: also dry_run false, or a preview
                                            {kind, id, deleted: false, dry_run: true, entry, confirm, note}
                                            by claude on a page-confirm account: only the preview
                                            {kind, id, deleted: false, dry_run: true, entry, note, links}
restore_entry(user_id, kind, entry_id[, by, undo_edit])
                                         -> {kind, id, restored: true, entry, replaced [entries][, note]}
                                            with undo_edit, also {undone, duplicate, summary[, before]}
revision_asked(user_id, function, kind, entry_id[, undo_edit, may_delete])
                                         -> {error missing_field, message, fix, field, kind, id, entry, revision}:
                                            one of the three over chat with no revision, every store switched

- Every lookup goes through common.owned(). Someone else's id, a deleted entry (for read and
  delete) and an id that does not exist all give the same not_found.
- Delete is soft: it sets deleted_at. Restore clears it. A restore of an entry that is not deleted
  is refused with not_deleted.
- A delete through an assistant (by claude) takes two calls (contract switch). After the lock, the write limit and
  the lookup, a call whose confirm is not the entry's code (confirm_code) is a preview: nothing of the row is set,
  and the answer carries the entry, the code and a note. With the code, it deletes. The code is worked out from the
  account, the kind, the id and updated_at, which moves with every change of the row, a delete and a restore among
  them, so the code holds only for the entry as the person saw it. It is not a secret: it guards against a skipped
  step, not against a caller that means to skip it. Any other caller (the web's own clicks, a direct call) deletes at
  once, as before, and its answer has no dry_run.
- Where the person confirms (BACKLOG DELETE-LINK): the two calls above are for an account that chose to confirm in the
  chat (user.delete_in_chat, read on the locked row). Every other account, a new one's default, confirms on a Spotter
  page: a call by claude never deletes. With no confirm it is the preview, with no confirm code and with links.delete,
  the page (links.delete_page) where the person presses Delete. With any confirm it is confirm_on_page, which carries
  the same link: no code, a right one included, lets an assistant delete with no person there.
- One live entry per day. A table with a partial unique index on live rows (bodyweight: one per
  person and date) cannot hold two live rows for the same values. Restoring an entry there
  soft-deletes the live one in its place, and the result names it under "replaced", so the swap
  can itself be undone with another restore. The live one leaves the index before the restored
  one returns, because SQLite checks the index statement by statement. From the web (by web) the
  restore is refused with day_taken instead, and nothing changes: no page brings a set-aside
  entry back.
- An edit changes the entry in place (the id stays): a session's date, notes or whole set list; a
  weigh-in's date or kg; a measurement's date or value. Every value passes the same check a log
  would, so an edit can never store what logging refuses. A new date that already holds a live
  weigh-in (or a measurement of that kind) is refused with day_taken; nothing is replaced. The
  dedupe_key is worked out again, so a repeat of the new content is a duplicate (a lift session has
  no guard). An imported row (logged_by "import") keeps the key it was imported under, so the same
  import never writes it again.
- An edit keeps the row as it stood before it (common.keep_version, contract edit-history.md), and so does
  save_food on a food that exists. restore_entry with undo_edit puts the newest kept version back on a live
  entry: every stored column, a session's sets, a food entry's link, a cardio estimate. What it replaces is
  kept as a version in turn (why undo). An undo is one step, once: when the newest version is an undo's,
  the last edit is already undone and nothing changes (duplicate true), at any age. To get an edit back the
  entry is edited again, and that edit can be undone like any other. An undo never replaces another entry:
  one that would move a weigh-in or a measurement onto a day that holds another live one is refused with
  day_taken, as an edit is, before anything is kept, and replaced is always empty. With undo_edit off,
  restore_entry is what it was, but for one more sentence in not_deleted's fix and the web's refusal above.
- A routine (contract routines.md) is deleted and restored by id as a saved food is, the two calls included. A
  restore that would make one live past rules.ROUTINES_MAX is too_many_routines, as a save is. It is never edited
  here and keeps no version: undo_edit on it is nothing_to_undo. The program (contract routines-and-programs.md,
  decision 19, R12) is the same, with no cap: a person holds one row ever. A routine's delete, restore or edit never
  reads the program.
- A web edit form sends the entry's updated_at as its page drew it (drawn_at, from get_entry). An entry that
  changed since is refused with entry_changed, under the lock, and nothing is saved.
- Edit, delete and restore are writes: lock_user first, then common.check_write_limit.
- An edit's summary names each change in words, every value through app.formatting: "Weigh-in
  changed: kg from 74.8 to 78.4." The entry's id is the result's id, never in the summary.
- Units (contract units.md R13). An edit takes lb beside kg, distance_mi beside distance_km and speed_mph beside
  speed_kmh (one of each pair), and weight_lb in sets, each kept in kg and km; a refusal of one is said in its unit.
  The summary follows the person's setting: on a lb account a changed weight is named in words with its unit
  ("Weigh-in changed: weight from 185 lb to 184 lb."), on a mi account a changed distance or speed ("distance from
  3 mi to 3.4 mi"), and sets go through lifts.sets_text; a kg weight, a km distance and a km/h speed keep the
  field's name, as before. A weight in lb or a distance or speed in miles, while the person has not chosen,
  carries units_note. delete_entry's preview and delete carry summary: the entry in one line in the person's units
  for a session, a weigh-in, a cardio entry, a routine and the program, none for the other kinds.
- A food entry's macros and portion (contract macros-and-asking.md): protein_g, carbs_g and fat_g, each sent replaces
  the stored one and a null clears it. One mark covers the three (the owner's pick of 2026-11-23, "Stays an
  estimate"): macros_estimated becomes false only when the edit sends every macro the entry holds after it, as the
  page's Confirm does; an edit of fewer leaves it as it is. In such an edit a macro sent at its stored value while
  the mark is true is changed too, as a restated kcal is: the person confirmed it. With no macro left the mark is
  null. A kcal edit leaves the macros and their mark as they are. portion is the person's words; a null clears it.
- Kind words (contract log-and-guide.md, decision 52). edit_entry, delete_entry and restore_entry take log's five
  kind words as well as the table words: log_shape.table_word maps lifts, food and cardio to lift_session,
  food_entry and cardio_entry at the door, before the kind check and before confirm_code hashes the kind. So a
  preview by one word and a confirm by the other match, and every answer echoes the table word.
- Plans on the switched store (fitness_store.active("plan"), Stage 6, note of 2026-12-19): a routine and the program
  are PlanRoutine and PlanProgram rows. A delete and a restore check authority and revision, keep no version and move
  the revision, as a saved food's do. undo_edit undoes their last save (EDITORS names the function to change one) and,
  for a goal, its last set_goal change: restore_entry takes kind goal with undo_edit only, and a goal is still never
  deleted or restored. An undo of a goal or the program writes its own plan_change rows. On the old store a routine and
  the program are nothing_to_undo and a goal unknown_kind, as before.
- One edit (_edit) and one undo (_undo_edit) for every kind, a weigh-in, a measurement, a climb and a day among them:
  the same order of checks, every wrong field named at once, the same words, one version kept. What a table's entries
  have of their own, such as a cardio entry's speed or the range of a day's water, is its row in EDITS. A date that
  moves takes the entry's time of day with it, and its zone is then the person's own at the edit.
- What a person says of a day (kind day, shapes.py) is changed, deleted, restored and undone here as every switched
  entry is, once every store has switched. A day holds one live answer of each kind, by the rules of
  the one-a-day kinds above; day_facts.day_taken says which one is there.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field as made
from datetime import timezone
from typing import NamedTuple

from sqlalchemy import Index, or_, select

from app import fitness_store, import_store, measure_store, shape_store
from app import weight_store as store
from app.services import measure, weight
from app import db, formatting, links, metrics, rules, shapes, users
from app.log_shape import table_word
from app.models import (
    CLAUDE_CAN, IMPORTED, Bodyweight, CardioEntry, Exercise, FoodEntry, Goal, Measurement, Program,
    Routine, SavedFood, User, entry_models,
)
from app.rules import error, quote
from app.services import (
    body, cardio, context_activity, day_facts, food, goals, lifts, measurements, programs, routines, slips, usda,
)
from app.services.common import (
    KIND_LABELS, check_by, check_data, check_write_limit, dedupe_key, entry_changed, exercises, keep_version, lock_user,
    move_on, newest_version, no_account, not_found, owned, pair, put_back, read_version, row_dict, sent, takes_notes,
    truthy, with_units_note,
)
from app.services.goals import goal_dict
from app.services.lifts import session_dict

# What an edit may change, per kind. Every other field is refused.
EDITABLE = {
    "lift_session": ("date", "notes", "sets"),
    "bodyweight": ("date", "kg"),
    "measurement": ("date", "value"),
    "food_entry": ("date", "meal", "description", "kcal", "protein_g", "carbs_g", "fat_g", "portion"),
    "cardio_entry": ("date", "exercise", "minutes", "distance_km", "incline_pct", "speed_kmh", "avg_hr",
                     "machine_kcal", "notes"),
}
# The kinds only a switched store edits, with their fields. A refusal of a kind does not name them.
OWN_EDIT = {"climb": context_activity.CLIMB_FIELDS, day_facts.KIND: day_facts.CAN_CHANGE}


def editable(kind: str) -> tuple:
    """The fields an edit of this kind may change: its own, and its notes on a surface where it takes them
    (common.takes_notes)."""
    fields = {**EDITABLE, **OWN_EDIT}[kind]
    return fields if "notes" in fields or not takes_notes(kind) else (*fields, "notes")


SESSION_NOTE = "Bests are worked out from history: get_progress shows them."
KCAL_NOTE = "The number is now the person's own: tagged you_said."
MACROS_NOTE = "The macros are now the person's own grams."
CLEARABLE = ("distance_km", "incline_pct", "speed_kmh", "avg_hr", "machine_kcal", *rules.MACROS, "portion")
REESTIMATE_NOTE = "The calorie estimate was worked out again, from body weight now."
# A number an edit may send in the other unit, per kind (decision 4): (stored field, field in lb or mi). Each is
# taken beside EDITABLE, which the refusals still list.
IN_OTHER_UNITS = {"bodyweight": (("kg", "lb"),),
                  "cardio_entry": (("distance_km", "distance_mi"), ("speed_kmh", "speed_mph"))}
# How a refusal of one is said in its unit: (its stored range, the quantity it is shown at, the unit word).
OTHER_RANGES = {"lb": (rules.BODYWEIGHT_KG, "weigh_in", None),
                "distance_mi": (rules.NUMBERS["distance_km"][:2], "km", None),
                "speed_mph": (rules.NUMBERS["speed_kmh"][:2], "speed", "mph")}
ONE_A_DAY = ("bodyweight", "measurement")  # the kinds day_taken is asked about
FACTS = (day_facts.KIND,)  # what a person says of a day (shapes.py): one a day and kind
# A delete through an assistant: the preview's two notes (contract switch, "A delete, call by call").
PREVIEW_NOTE = ("Nothing was deleted. Show the person this entry and ask. Send the same kind and id with this confirm "
                "only when they say yes.")
MISMATCH_NOTE = ("That confirm does not match this entry as it stands, so nothing was deleted. Show the person the "
                 "entry and ask again.")
# A delete through an assistant on an account that confirms on a page (BACKLOG DELETE-LINK): the preview's note, and the
# refusal of any confirm.
LINK_NOTE = ("Nothing was deleted. Show the person this entry and give them links.delete: they delete it on that page. "
             "Send no confirm: it deletes nothing on this account.")
ON_PAGE = ("confirm_on_page", "This account confirms each delete on a Spotter page, so nothing was deleted.",
           "Send no confirm. Give the person links.delete: they delete the entry on that page.")
ROUTINE_LIVE = "Nothing to do: it is live. get_routines shows it."  # not_deleted's fix for a routine or the program
EDITORS = {"saved_food": "save_food", "routine": "save_routine", "program": "save_program", "goal": "set_goal"}


# The models whose writes check authority and revision.
SWITCHED = (store.Weight, measure_store.Event, *fitness_store.SWITCHED)


def entry_kinds() -> dict[str, type]:
    """Every entry kind, by table name."""
    return {m.__tablename__: store.model() if m is Bodyweight else measure_store.model() if m is Measurement
            else fitness_store.pick(m) for m in entry_models()}


def _deletable() -> dict[str, type]:
    """What delete_entry and restore_entry take: every entry kind, a saved food, a routine and the program."""
    climb = {"climb": fitness_store.ActivityClimb} if fitness_store.active("activity") else {}
    facts = {kind: shape_store.MODELS[kind] for kind in FACTS} if shape_store.active() else {}
    return {**entry_kinds(), "saved_food": fitness_store.pick(SavedFood), "routine": fitness_store.pick(Routine),
            "program": fitness_store.pick(Program), **climb, **facts}


def _readable() -> dict[str, type]:
    return {**_deletable(), "goal": fitness_store.pick(Goal)}


def _model(kinds: dict[str, type], kind):
    """The model for a kind, or None. Only a string names a kind; anything else is no kind."""
    return kinds.get(kind) if isinstance(kind, str) else None


def _unknown(kind, kinds: dict[str, type]) -> dict:
    if kind == "goal":
        return error("unknown_kind", "A goal is not deleted or restored: it is closed or reopened.",
                     "Use set_goal with goal_id and status dropped (or open).")
    return error("unknown_kind", f"'{quote(kind)}' is not a kind of entry.", f"Use one of: {', '.join(kinds)}.")


def entry_dict(row) -> dict:
    if isinstance(row, day_facts.Said):
        return day_facts.view(row)
    if isinstance(row, fitness_store.SESSIONS):
        return session_dict(row)
    if isinstance(row, fitness_store.GOALS):
        return goal_dict(row)
    if isinstance(row, fitness_store.FOOD_ENTRIES):
        return {**food.entry_dict(row), "deleted_at": row.deleted_at.isoformat() if row.deleted_at else None}
    if isinstance(row, fitness_store.CARDIO):
        return cardio.cardio_dict(row)
    if isinstance(row, fitness_store.SAVED):
        return {**food.food_dict(row), "deleted_at": row.deleted_at.isoformat() if row.deleted_at else None}
    if isinstance(row, fitness_store.ROUTINES):
        return {**routines.routine_dict(row), "deleted_at": row.deleted_at.isoformat() if row.deleted_at else None}
    if isinstance(row, fitness_store.PROGRAMS):
        return {**programs.program_dict(row), "deleted_at": row.deleted_at.isoformat() if row.deleted_at else None}
    return row_dict(row)


def _links(row) -> dict:
    if isinstance(row, fitness_store.GOALS):
        return {"goals": links.page("goals")}
    if isinstance(row, fitness_store.SAVED):
        return {"foods": links.page("foods")}
    if isinstance(row, (*fitness_store.ROUTINES, *fitness_store.PROGRAMS)):
        return {"routines": links.page("routines")}
    return {"day": links.page("day", date=row.date)}


def _live_unique(model) -> list[list[str]]:
    """The column sets of each partial unique index on live rows, beyond user_id."""
    out = []
    for index in model.__table__.indexes:
        if not isinstance(index, Index) or not index.unique:
            continue
        where = [index.dialect_options[d].get("where") for d in ("sqlite", "postgresql")]
        if any(w is not None and "deleted_at" in str(w) for w in where):
            out.append([c.name for c in index.columns if c.name != "user_id"])
    return out


def get_entry(user_id: int, kind: str, entry_id) -> dict:
    kinds = _readable()
    model = _model(kinds, kind)
    if model is None:
        return _unknown(kind, kinds)
    with db.new_session() as s:
        row = owned(s, model, user_id, entry_id)
        if row is None:
            return not_found(kind)
        return {"kind": kind, "id": row.id, "entry": entry_dict(row), "links": _links(row),
                "updated_at": row.updated_at.isoformat()}


def entry_to_delete(user_id: int, kind: str, entry_id) -> dict:
    """The delete page's read (BACKLOG DELETE-LINK): one of the person's live entries, saved foods, routines or their
    program, with summary as delete_entry's preview gives it (None for a measurement, a food entry or a saved food),
    and lines, the page's words for a session or a cardio entry (entry_lines; None for any other kind).
    Another person's, a deleted one, a goal and an id that does not exist are not_found or unknown_kind, as for
    delete_entry. A read: no lock, no write."""
    kind = table_word(kind)
    kinds = _deletable()
    model = _model(kinds, kind)
    if model is None:
        return _unknown(kind, kinds)
    with db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        row = owned(s, model, user_id, entry_id)
        if row is None:
            return not_found(kind)
        today, units = users.today_for(user), users.units_for(user)
        return {"kind": kind, "id": row.id, "entry": entry_dict(row), "summary": entry_words(row, today, units),
                "lines": entry_lines(row, today, units)}


def confirm_code(user_id: int, kind: str, row) -> str:
    """The code a delete through an assistant must send back: the first 12 hex characters of a SHA-256 over the
    account, the kind, the row's id and its updated_at. Worked out, never stored. Not a secret: see the module notes."""
    at = row.updated_at.astimezone(timezone.utc).isoformat()
    return hashlib.sha256(f"{user_id}|{kind}|{row.id}|{at}".encode()).hexdigest()[:12]


def delete_entry(user_id: int, kind: str, entry_id, by: str | None = None, confirm=None, may_delete=None, revision=None) -> dict:
    """may_delete (hardening D1): with by claude, the switch is checked again on the locked row, so a switch turned to
    log while the call waited refuses it. may_delete(claude_can) is None to go on, or the refusal, returned as it is:
    the MCP wrapper passes its own not_allowed. With by claude and none passed, only log_delete goes on; anything else
    raises before anything changes. The web passes no by: the person's own click is never checked."""
    if (note := _note(kind)) is not None:  # a private note (Stage 7): memory.py's own delete
        return note.delete(user_id, entry_id, by or "web", confirm, may_delete, revision)
    kind = table_word(kind)
    kinds = _deletable()
    model = _model(kinds, kind)
    if model is None:
        return _unknown(kind, kinds)
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if by == "claude":
            if may_delete is not None:
                refused = may_delete(user.claude_can)
                if refused is not None:
                    return refused
            elif user.claude_can != CLAUDE_CAN[0]:  # fails closed: log_delete, the one setting that lets a delete on
                raise PermissionError
        limited = check_write_limit(s, user_id)
        if limited:
            return limited
        row = owned(s, model, user_id, entry_id)
        if row is None:
            return not_found(kind)
        if model in SWITCHED:
            if not weight._allowed(s, user, by):
                return weight._refused()
            if conflict := fitness_store.stale(row, revision):
                return conflict
            if model is measure_store.Event and (conflict := measure.removable(s, row)):
                return conflict
        if by == "claude" and not user.delete_in_chat:  # confirmed on a page: this call never deletes
            page = {"delete": links.delete_page(kind, row.id)}
            if confirm is not None:
                return {**error(*ON_PAGE), "links": page}
            return _with_summary({"kind": kind, "id": row.id, "deleted": False, "dry_run": True,
                                  "entry": entry_dict(row), "note": LINK_NOTE, "links": page}, row, user)
        if by == "claude":
            code = confirm_code(user_id, kind, row)
            if model in SWITCHED:
                scope = weight._authority(s, user)
                code = hashlib.sha256(f"{code}|{scope}|{row.revision}".encode()).hexdigest()[:12]
            if confirm != code:  # a preview: nothing of the row is set
                return _with_summary({"kind": kind, "id": row.id, "deleted": False, "dry_run": True,
                                      "entry": entry_dict(row), "confirm": code,
                                      "note": PREVIEW_NOTE if confirm is None else MISMATCH_NOTE}, row, user)
        remove(s, row, by)
        out = {"kind": kind, "id": row.id, "deleted": True, "entry": entry_dict(row),
               "note": "Deleted. restore_entry with the same kind and id brings it back."}
        return _with_summary({**out, "dry_run": False} if by == "claude" else out, row, user)


def remove(s, row, by) -> None:
    """The soft delete itself, under the caller's lock and after its checks: a weigh-in or a measurement keeps the row
    as it stood as a version, a switched entry moves to its next revision, and deleted_at is set. delete_entry's, and
    a batch undo's (import_undo), so an undone import leaves each entry as a delete would."""
    move_on(s, row, by, "delete")
    row.deleted_at = db.utcnow()
    s.flush()


def entry_lines(row, today, units=None) -> list[str] | None:
    """The delete page's words for a session or a cardio entry, whose one line can run past a page's 25 words a
    sentence: a head, then one line a lift or one a part, the words of entry_words. None for any other kind."""
    if isinstance(row, fitness_store.SESSIONS):
        groups: dict[str, list[tuple]] = {}
        for x in sorted(row.sets, key=lambda x: x.id):
            groups.setdefault(x.exercise.name, []).append((x.exercise.name, x.weight_kg, x.reps, x.time_s,
                                                           x.distance_m))
        return [f"Lift session on {formatting.day(row.date, today)}."] + [lifts.sets_text(sets, units)
                                                                         for sets in groups.values()]
    if isinstance(row, fitness_store.CARDIO):
        head, *rest = cardio.summary_parts(row, today, units)
        return [f"{head}."] + [part[:1].upper() + part[1:] for part in rest]
    return None


def entry_words(row, today, units=None) -> str | None:
    """The entry in one line, in the person's units (R14), for delete_entry: a session, a weigh-in, a cardio entry,
    a routine, the program and what a person said of a day. None for any other kind."""
    if isinstance(row, fitness_store.SESSIONS):
        sets = [(x.exercise.name, x.weight_kg, x.reps, x.time_s, x.distance_m)
                for x in sorted(row.sets, key=lambda x: x.id)]
        return f"Lift session on {formatting.day(row.date, today)}: {lifts.sets_text(sets, units)}."
    if isinstance(row, (Bodyweight, store.Weight)):
        return body.weigh_in_text(row.kg, row.date, today, units)
    if isinstance(row, fitness_store.CARDIO):
        return cardio.summary(row, today, units)
    if isinstance(row, fitness_store.ROUTINES):  # routines-and-programs.md C5a: with no lift it places, the name alone
        words = routines.lift_words(json.loads(row.lifts), units=units)
        return f"{row.name}: {words}." if words else f"{row.name}."
    if isinstance(row, fitness_store.PROGRAMS):  # routines-and-programs.md, the note of 2026-11-23: words before a yes
        return programs.program_words(row, today)
    if isinstance(row, day_facts.Said):
        return f"{formatting.day(row.date, today)}: {day_facts.sentence(row)}"
    return None


def _with_summary(out: dict, row, user) -> dict:
    """delete_entry's answer, with summary when the kind has one."""
    words = entry_words(row, users.today_for(user), users.units_for(user))
    return {**out, "summary": words} if words is not None else out


def restore_entry(user_id: int, kind: str, entry_id, by: str | None = None, undo_edit: bool = False, revision=None,
                  take_place: bool = True) -> dict:
    """See the module notes. take_place false: a one-a-day entry whose day holds another live one is refused with
    day_taken, as on the web, in place of setting that one aside. A restore that is one item of several is sent so: it
    never replaces an entry the call did not name."""
    if (note := _note(kind)) is not None:
        return note.restore(user_id, entry_id, by or "web", undo_edit, revision)
    kind = table_word(kind)
    kinds = _deletable()
    if kind == "goal" and truthy(undo_edit) and fitness_store.active("plan"):  # a goal's change is undone, never more
        kinds = {**kinds, "goal": fitness_store.PlanGoal}
    model = _model(kinds, kind)
    if model is None:
        return _unknown(kind, kinds)
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        limited = check_write_limit(s, user_id)
        if limited:
            return limited
        if model in SWITCHED:
            if not weight._allowed(s, user, by):
                return weight._refused()
            found = owned(s, model, user_id, entry_id, deleted=not truthy(undo_edit))
            if found is not None and (conflict := fitness_store.stale(found, revision)):
                return conflict
        if truthy(undo_edit):
            return _undo_edit(s, model, kind, user, entry_id, by)
        row = owned(s, model, user_id, entry_id, deleted=True)
        if row is None:
            return not_found(kind)
        if row.deleted_at is None:
            return error("not_deleted", "This entry is not deleted, so there is nothing to restore.",
                         ROUTINE_LIVE if kind in ("routine", "program") else
                         "Nothing to do: it is live. get_log shows it on its day. To undo its last edit, send "
                         "undo_edit true.")
        if model is measure_store.Event:  # its day's total, or the one value its day holds
            return measure.restore(s, row, by, take_place=take_place)
        if kind == "routine" and routines.live_count(s, user_id) >= rules.ROUTINES_MAX:
            return routines.too_many()  # a restore makes a routine live, so the cap counts it (decision 4)
        if (by == "web" or not take_place) and kind in DAY_TAKEN:
            # No page brings a set-aside entry back, so the web's restore never replaces another entry.
            taken = DAY_TAKEN[kind](s, row, row.date, "then restore this one again")
            if taken:
                return taken
        replaced = []
        for columns in _live_unique(model):
            replaced += list(s.scalars(select(model).where(
                model.user_id == user_id, model.deleted_at.is_(None), model.id != row.id,
                *[getattr(model, c) == getattr(row, c) for c in columns])))
        now = db.utcnow()
        for other in replaced:
            move_on(s, other, by, "replace")  # set aside as a delete sets it aside: at its next revision
            other.deleted_at = now
        s.flush()  # the live one leaves the index first
        move_on(s, row, by, "restore")
        row.deleted_at = None
        s.flush()
        from app.services import exercises_own  # here, not above: it reads the services this module serves
        exercises_own.show_for(s, user_id, row, by or "web")  # an own exercise an import's undo hid, shown again
        out = {"kind": kind, "id": row.id, "restored": True, "entry": entry_dict(row),
               "replaced": [entry_dict(r) for r in replaced]}
        if replaced:
            out["note"] = ("Restored. It took the place of the live entry for the same day, which is now deleted: "
                           "restore_entry with that id swaps them back.")
        return out


def _undo_edit(s, model, kind: str, user: User, entry_id, by) -> dict:
    """restore_entry with undo_edit, under the lock and after the write limit: a live entry goes back to its
    newest kept version, and what it held is kept as a version in turn (why undo). See the module notes."""
    err = check_by(by)
    if err:
        return err
    user_id = user.id
    row = owned(s, model, user_id, entry_id)
    if row is None:
        return not_found(kind)
    if model is Routine:  # on the old store a replace keeps no version (decision 6): said again, it is back
        return error("nothing_to_undo", "A routine has no earlier values kept.",
                     "Save it again with save_routine, as it was.")
    if model is Program:  # the same: a save replaces it and keeps no version (R12)
        return error("nothing_to_undo", "A program has no earlier values kept.",
                     "Save it again with save_program, as it was.")
    version = newest_version(s, row)
    editor = EDITORS.get(kind, "edit_entry")
    if version is None:
        return error("nothing_to_undo", "This entry has no earlier values kept.", f"Edit it with {editor}.")
    own, label, before = EDITS.get(model, Own()), _label(kind), entry_dict(row)
    out = {"kind": kind, "id": row.id, "restored": True, "entry": before, "replaced": [], "undone": False,
           "duplicate": False, **own.tells(s, row)}
    if version.why == "undo":  # one step, once: the newest version is what that undo replaced
        return {**out, "duplicate": True, "summary": f"{label}: the last edit was already undone, so nothing changed.",
                "note": f"There is nothing more to undo. To change it, use {editor}."}
    values = read_version(model, version)
    if model in EDITS:  # an undo never replaces another entry: a day it cannot go back to refuses it, as it does an edit
        no_room = _no_room(s, row, kind, values.get(model.date.property.columns[0].name, row.date), values,
                           "then send the same call again")
        if no_room:
            return no_room
    if kind == "goal" and values.get("status") == "open" and row.status != "open" \
            and goals._open_goals(s, user_id) >= goals.GOALS_OPEN:
        return goals.too_many_goals()  # an undo that reopens a goal counts against the cap, as a reopen does
    hold_usda_food(s, kind, values)
    facts = fitness_store.plan_facts(row)
    keep_version(s, row, by, "undo")
    put_back(s, row, values)
    if model in EDITS and "dedupe_key" not in values and row.logged_by != IMPORTED:  # a version with no key of its own
        row.dedupe_key = own.key(row)
        s.flush()
    fitness_store.note_changes(s, row, users.today_for(user), facts)  # an undo is a change of a goal or the program
    return {**out, "entry": entry_dict(row), "undone": True, "before": before, **own.tells(s, row),
            "summary": f"{label}: the edit was undone."}


def hold_usda_food(s, kind: str, values: dict) -> None:
    """D32: an undo whose put-back values name a USDA food (an edit cleared the id; put_back sets it again by column
    name) takes the share lock a food write takes on it (usda.hold_statement), under the person's lock and held until
    the undo commits, so the clean-up cannot delete it in between. A food already gone is not looked up again: the
    undo goes on with the entry's own numbers, and no USDA request is made."""
    fdc_id = values.get("usda_fdc_id") if kind == "food_entry" else None
    if fdc_id is not None:
        s.scalars(usda.hold_statement([fdc_id])).all()


# ---------------------------------------------------------------- edit

def _quantity(field: str) -> str | None:
    """The quantity a number field is shown in, in an edit summary."""
    return "weigh_in" if field == "kg" else rules.NUMBER_QUANTITIES.get(field)


def _in_words(field: str, units) -> str | None:
    """The word a summary names a changed weight, distance or speed by when the person's setting shows it in lb or
    mi (R13), its figure carrying its unit; None where the field's name stays, as before."""
    if field == "kg" and units.weight == "lb":
        return "weight"
    if field in ("distance_km", "speed_kmh") and units.distance == "mi":
        return field.split("_")[0]
    return None


def _stored_units(kind: str, changes: dict) -> tuple[dict, dict, list[dict]]:
    """(the changes with each lb or mile field in its stored field, in the order sent, {stored field: the value as
    sent in lb or mi}, errors). Both of a pair is invalid_field. A null in lb or mi stands for the stored field's: it
    clears a distance or a speed, and beside a weight, which cannot be empty, it is nothing sent."""
    pairs = dict((other, stored) for stored, other in IN_OTHER_UNITS.get(kind, ()))
    out, sent_in, errors = {}, {}, []
    for field, value in changes.items():
        stored = pairs.get(field)
        if stored is None:
            out.setdefault(field, value)
        elif stored in changes and (stored in CLEARABLE or (sent(value) and sent(changes[stored]))):
            errors.append(rules.both_sent(stored, field))
        elif sent(value):
            out[stored] = rules.converted(value, rules.OTHER_FIELDS[field][1])
            sent_in[stored] = (field, value)
        else:
            out.setdefault(stored, value)
    return out, sent_in, errors


def _label(kind: str) -> str:
    """How a summary of a change of this kind begins."""
    return KIND_LABELS[kind][0].capitalize()


def _shown(field: str, value, row, today) -> str:
    """One stored value in an edit summary, through the formatter. A number takes its field's quantity,
    with no unit (the field names it), except a measurement's value, which carries its own; a date is
    the page form (D13). Never called on an empty value: the summary says "cleared" or "set to"."""
    if field == "date":
        return formatting.day(value, today)
    if field == "value":
        return measurements.shown(row.kind, value)
    if field == "state":
        return shapes.shown(row.name, value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    if _quantity(field) and isinstance(value, (int, float)):
        return formatting.show(value, _quantity(field), unit=False)
    return str(value)


def _change(field: str, old, new, row, today) -> tuple[str, str]:
    """A before and an after, widened together when they would print the same (common.pair)."""
    if field == "value":
        return measurements.shown_pair(row.kind, old, new)
    if _quantity(field) and isinstance(old, (int, float)) and isinstance(new, (int, float)):
        return pair(old, new, _quantity(field), unit=False)
    return _shown(field, old, row, today), _shown(field, new, row, today)


# ---------------------------------------------------------------- what a day may hold

def _shares_its_day(row) -> bool:
    """Whether a day holds any number of these: a switched weigh-in, and a measurement whose entries add up."""
    return isinstance(row, store.Weight) or (isinstance(row, measure_store.Event) and row.kind in measure_store.ADDING)


def day_taken(s, row, on, then: str = "or choose another date") -> dict | None:
    """day_taken when another live row of this person (and, for a measurement, this kind) sits on `on`, the one place
    a day has for it. `then` is what the fix says after "first": an edit can choose another date, an undo can only be
    sent again."""
    if _shares_its_day(row):
        return None
    model = type(row)
    same_day = select(model).where(model.user_id == row.user_id, model.date == on, model.deleted_at.is_(None),
                                   model.id != row.id)
    measured = hasattr(row, "kind")
    if measured:
        same_day = same_day.where(model.kind == row.kind)
    taken = s.scalar(same_day.order_by(model.id).limit(1))
    if taken is None:
        return None
    what = f"a {measurements.kind_word(row.kind).lower()} measurement" if measured else "a weigh-in"
    return error("day_taken", f"{on.isoformat()} already has {what} (id {taken.id}).",
                 f"Edit or delete {taken.id} first, {then}. Nothing was changed.",
                 entry_id=taken.id)


# The kinds that may have one live entry a day: who says that another holds it.
DAY_TAKEN = {**dict.fromkeys(ONE_A_DAY, day_taken), **dict.fromkeys(FACTS, day_facts.day_taken)}


def _no_room(s, row, kind: str, on, values: dict, then: str) -> dict | None:
    """The refusal when a day cannot hold an entry as an edit or an undo would leave it, or None: another live one has
    the day's one place, or the day's total would leave its range (Own.fits). values: what the change sets."""
    taken = DAY_TAKEN[kind](s, row, on, then) if kind in DAY_TAKEN and on != row.date else None
    return taken or EDITS[type(row)].fits(s, row, on, values)


# ---------------------------------------------------------------- what each kind has of its own in an edit

@dataclass
class Edit:
    """One edit under way: what the call sent, and the entry before anything of it is set."""
    s: object
    user: User
    by: str
    row: object
    today: object
    sent: dict  # as sent, before a unit is converted and without the revision
    approved: bool
    old: dict = made(default_factory=dict)  # {field: the value it has}, for each field sent
    new: dict = made(default_factory=dict)  # {field: the value it is to have}
    changed: list = made(default_factory=list)
    worked_out: set = made(default_factory=set)  # the changed fields nobody sent
    note: str | None = None
    ends: str | None = None  # a sentence after the summary

    def miles(self) -> bool:
        return any(sent(self.sent.get(f)) for f in ("distance_mi", "speed_mph"))

    def pounds(self) -> bool:
        sets = self.sent.get("sets")
        return sent(self.sent.get("lb")) or (isinstance(sets, list) and any(
            isinstance(x, dict) and sent(x.get("weight_lb")) for x in sets))


def _nothing(*_) -> None:
    return None


class Own(NamedTuple):
    """What the entries of one table have of their own in an edit and an undo. All else is the same for every kind."""
    dated: str = "entries"                              # what its dates are dates of, in a refusal
    key: Callable = _nothing                            # (row) -> its duplicate key, as it stands
    of_set: Callable = _nothing                         # (row) -> what it is, when its key is of all it was logged with
    beside: tuple = ()                                  # what may be sent with a field, and is none itself
    confirms: Callable = lambda row, new: set()         # -> the fields a person confirms by sending the value they have
    fits: Callable = _nothing                           # (s, row, on, values) -> a refusal: out of a day's range
    check: Callable = _nothing                          # (Edit) -> a refusal, or a question for the person's yes
    settle: Callable = _nothing                         # (Edit): what else of the entry moves with what changed
    tells: Callable = lambda s, row: {}                 # -> what an answer gives beside the entry
    note: str | None = None


def _session_key(row) -> str:
    return lifts.session_key(row.date, row.notes, lifts.set_rows(row))


def _sets_wait(e: Edit) -> dict | None:
    """The question for sets far above everything lifted: the whole edit is held for the person's yes (slips)."""
    if e.approved or "sets" not in e.new:
        return None
    on = e.new.get("date", e.row.date)
    waits = slips.doubts(e.s, e.user, e.by, e.new["sets"], on, had=e.old["sets"])
    return slips.asked(slips.ask(e.s, e.user, e.by, [{
        "session": e.row.id, "date": on.isoformat(), "rows": e.new["sets"], "waits": waits,
        "changes": {**e.sent, "revision": e.row.revision}}])) if waits else None


def _cardio_key(row) -> str:
    """The numbers as a log keys them (logic-audit.md, R5): a speed that equals distance over minutes is taken as
    worked out and left out of the key."""
    numbers = {f: getattr(row, f) for f in cardio.NUMBER_FIELDS}
    if row.speed_kmh is not None and row.speed_kmh == metrics.speed(row.distance_km, row.minutes):
        numbers["speed_kmh"] = None
    return cardio.cardio_key(row.date, row.exercise_id, numbers)


def _speed(e: Edit) -> dict | None:
    """A speed that does not fit its distance and minutes is refused; one worked out from them is worked out again."""
    def said(err, values):
        return cardio.in_miles(err, e.sent, values) if e.miles() else err

    values = {f: e.new.get(f, getattr(e.row, f)) for f in ("speed_kmh", "distance_km", "minutes")}
    err = cardio.speed_disagrees(values) if "speed_kmh" in e.changed else None
    if err:
        return said(err, values)
    moved, err = _cardio_speed(e.row, e.new, e.changed)
    if err:
        return said(err, {**values, "speed_kmh": e.row.speed_kmh})
    e.old = {"speed_kmh": e.row.speed_kmh, **e.old}
    e.new.update(moved)
    e.worked_out = set(moved)
    e.changed += [f for f in moved if f not in e.changed]


def _estimated(e: Edit) -> None:
    est = cardio.estimate(e.s, e.user, e.row.exercise, e.row.minutes, e.today)
    e.row.estimated_kcal = est["kcal"] if est else None
    e.row.estimate_weight_kg = est["weight_kg"] if est else None
    e.note = REESTIMATE_NOTE if est else cardio.NO_WEIGH_IN


def _food_key(row) -> str:
    return food.entry_key(row.date, [food.entry_tuple(row)])


def _food_of_set(row) -> str | None:
    """The key a food is logged under is its whole set's. Folded, an edit that leaves what the food is, such as its notes or
    portion, leaves the key too, so the same set sent again is still found."""
    return _food_key(row) if import_store.folded() else None


def _all_macros(row, new: dict) -> set:
    """The macros the entry holds after the edit, when the edit sends each of them, else none: one mark covers the three,
    so they become the person's own only together, as the page's Confirm sends them."""
    held = {m for m in rules.MACROS if new.get(m, getattr(row, m)) is not None}
    return held if held <= set(new) else set()


def _confirmed(row, new: dict) -> set:
    """A stated number makes an estimate the person's, even when it is the number already there (stage-4.md, decision 1:
    "yes, that's right" is the same number, stated). On a saved or USDA entry the same number is no change, so its link,
    servings and grams stay (logic-audit.md, R8)."""
    kcal = {"kcal"} & set(new) if row.source == "claude_estimate" else set()
    return kcal | (_all_macros(row, new) if row.macros_estimated is True else set())


def _marks(e: Edit) -> None:
    """Whose number a food's kcal and macros are, once one is edited."""
    row, notes = e.row, []
    if "kcal" in e.changed:
        row.source, row.estimated = "you_said", False  # an edited number is the person's number
        row.saved_food_id = row.servings = row.usda_fdc_id = row.grams = None
        notes.append(KCAL_NOTE)
    if set(rules.MACROS) & set(e.changed):
        if all(getattr(row, m) is None for m in rules.MACROS):
            row.macros_estimated = None
        elif _all_macros(row, e.new):  # every macro held was sent: the person's own grams
            row.macros_estimated = False
        if row.macros_estimated is False:
            notes.append(MACROS_NOTE)
    e.note = " ".join(notes) or None


def _day_said(e: Edit) -> None:
    """What the person now says of the day answers the question about it, and what the day's record says otherwise ends
    the summary."""
    if "state" in e.changed:
        day_facts._answers(e.s, e.user.id, e.row.name)
    e.ends = day_facts._clash_of(e.s, e.user.id, e.row, e.today)


# Every table an entry is edited in. A climb's and a day's are there once their store has switched (_deletable).
EDITS = {
    **dict.fromkeys(fitness_store.SESSIONS, Own("sessions", _session_key, check=_sets_wait, note=SESSION_NOTE)),
    **dict.fromkeys(fitness_store.CARDIO, Own("cardio sessions", _cardio_key, check=_speed, settle=_estimated)),
    **dict.fromkeys(fitness_store.FOOD_ENTRIES, Own("meals", _food_key, _food_of_set, confirms=_confirmed, settle=_marks)),
    Bodyweight: Own("weigh-ins", lambda row: body.weigh_in_key(row.date, row.kg)),
    store.Weight: Own("weigh-ins", lambda row: body.weigh_in_key(row.date, row.kg), check=weight.waits,
                      settle=weight.note_sent),
    Measurement: Own("measurements", lambda row: measurements.measurement_key(row.date, row.kind, row.value)),
    measure_store.Event: Own("measurements", lambda row: measure.key(row.date, row.kind, row.value, row.mode,
                                                                     row.occurred_at),
                             beside=("unit",), fits=measure.fits, settle=measure.note_sent, tells=measure.told),
    fitness_store.ActivityClimb: Own("climbs", lambda row: dedupe_key(row.date, row.scale, row.grade, row.attempts,
                                                                      row.completed)),
    day_facts.Said: Own("days", lambda row: day_facts._key(row.date, row.name, row.word), settle=_day_said),
}


# ---------------------------------------------------------------- a field's check, the same as logging's

def _sets(e: Edit, value) -> tuple:
    by_name = {x.name: x for x in exercises(e.s, "lift", e.row.user_id)}
    _, checked, err = rules.check_session(None, value, list(by_name), e.today)
    if err:
        return None, err
    new, had = lifts.number_sets(checked, by_name), e.old["sets"]
    same = [(lift, *of) for lift, _, *of in new] == [(lift, *of) for lift, _, *of in had]
    return (had if same else new), None  # the same sets in the same order: a gap in their numbers is no change


def _attempts(e: Edit, value) -> tuple:
    if type(value) is int and 1 <= value <= 1000:
        return value, None
    return None, error("invalid_field", f"attempts '{quote(value)}' is not a whole number from 1 to 1,000.",
                       "Give attempts as a whole number from 1 to 1,000.")


def _completed(e: Edit, value) -> tuple:
    return (value, None) if type(value) is bool else (
        None, error("invalid_field", f"completed '{quote(value)}' is not true or false.",
                    "Give completed as true or false."))


def _state(e: Edit, value) -> tuple:
    state, err = day_facts._state(shapes.named(e.row.name), value)
    return (state.word if state else None), err


def _date(e: Edit, value) -> tuple:
    """The day an entry has is no change, however long ago it is."""
    own = e.old["date"]
    return (own, None) if rules.to_date(value) == own else rules.changed_date(value, e.today, EDITS[type(e.row)].dated)


CHECKS = {
    "date": _date,
    "notes": lambda e, value: rules.text(value, "notes"),  # null or a blank clears it
    "sets": _sets,
    "kg": lambda e, value: body.stored_kg(value),
    "value": lambda e, value: measure.changed_value(e.row, e.sent),
    "meal": lambda e, value: rules.match_meal(value),
    "description": lambda e, value: rules.required_text(value, "description"),
    "exercise": lambda e, value: cardio.match_cardio(e.s, value, e.row.user_id),
    "portion": lambda e, value: rules.portion(value),  # as a log reads it: no portion clears it (logic-audit.md, R6)
    "scale": lambda e, value: rules.required_text(value, "scale", limit=32),
    "grade": lambda e, value: rules.required_text(value, "grade", limit=24),
    "attempts": _attempts,
    "completed": _completed,
    "state": _state,
}


def _number(field: str, value) -> tuple:
    """Every other field's check: a number in its range, or nothing for one that can be cleared."""
    return (None, None) if field in CLEARABLE and not sent(value) else rules.bounded(field, value)


def _held(row, field: str):
    """The value an entry has for a field, as its check gives a new one."""
    if field == "sets":
        return lifts.set_rows(row)
    return int(row.kcal) if field == "kcal" else getattr(row, COLUMN.get(field, field))


COLUMN = {"state": "word"}  # the fields whose column has another name


def _note(kind):
    """memory.py when kind is context and notes have switched, else None: every other kind goes on as before."""
    from app.services import memory
    return memory if memory.active() and memory.is_context(kind) else None


def _not_editable(kind) -> dict | None:
    """edit_entry's refusal of a kind it does not edit (a table word), or None."""
    if kind == "goal":
        return error("unknown_kind", "A goal is not edited here.",
                     "Use set_goal with goal_id and the fields to change.")
    if kind == "saved_food":
        return error("unknown_kind", "A saved food is not edited here.",
                     "Use save_food with the same name and the new serving or kcal.")
    if kind == "routine":
        return error("unknown_kind", "A routine is not edited here.",
                     "Use save_routine with the same name and the whole routine.")
    if kind == "program":
        return error("unknown_kind", "A program is not edited here.", "Use save_program with the whole program.")
    if _model(_deletable(), kind) not in EDITS:
        return error("unknown_kind", f"'{quote(kind)}' is not a kind of entry that can be edited.",
                     f"Use one of: {', '.join(EDITABLE)}.")
    return None


# A change over chat sent with no revision, once every store has switched (Stage 8, pick 5): the refusal's own words.
REVISION_ASKED = ("missing_field", "revision is missing: a change over chat needs the entry's revision.",
                  "Nothing was changed. entry is the entry as it stands: send the same call again with this revision.")


def revision_asked(user_id: int, function: str, kind, entry_id, *, undo_edit=False, may_delete=None) -> dict:
    """edit_entry, delete_entry or restore_entry through an assistant with no revision, once every store has switched
    (mcp_server's revision_needed). Nothing is written. The answer is missing_field with field revision, as before,
    and the entry as it stands (kind, id, entry) with its revision, so the next call can carry it.

    It is reached through the same checks as the call itself, in its order, before anything of the entry is shown:
    the MCP wrapper's (a note's choices, the delete switch, the write limit, under weight.atomic's lock), then the
    call's own opening. delete_entry's is its own preview (delete_entry with no confirm, which sets nothing), the
    delete switch again on the locked row among it. A note's delete (whose own path refuses a call with no revision
    before its preview), edit_entry's and restore_entry's is _as_it_stands. A refusal on the way is answered as the
    call answers it: not_allowed, the same not_found for another account's id as for an unknown one, and for a note
    the one memory.not_allowed() unless keep and share are both on."""
    if function == "delete_entry" and _note(kind) is None:
        found = delete_entry(user_id, kind, entry_id, "claude", may_delete=may_delete)
    else:
        found = _as_it_stands(user_id, function, kind, entry_id, truthy(undo_edit), may_delete)
    if "error" in found or "errors" in found:
        return found
    return {**error(*REVISION_ASKED, field="revision"), "kind": found["kind"], "id": found["id"],
            "entry": found["entry"], "revision": found["entry"]["revision"]}


# A change sent with an old revision, folded: what it answers beside the entry as it stands (as_it_stands). An undo is
# never told to try again: with the new revision it would take back the later change.
CHANGED_SINCE = ("It changed since. This is how it stands now.",
                 "If the change still fits, send it again with this revision.")
CHANGED_SINCE_UNDO = ("It changed since, so an undo now would take back that later change. This is how it stands now.",
                      "Change what the person names with edit_entry.")


def as_it_stands(refused: dict, user_id: int, function: str, kind, entry_id, *, undo_edit=False,
                 may_delete=None) -> dict:
    """A stale_revision answer to an assistant's change, with the entry as it stands (kind, id, entry, revision), so
    the next call needs no read between. The entry is read through every check of the call itself (revision_asked):
    when that answers anything but the entry, the refusal stays as it was. Any other answer is given back as it came."""
    if refused.get("error") != "stale_revision":
        return refused
    found = revision_asked(user_id, function, kind, entry_id, undo_edit=undo_edit, may_delete=may_delete)
    if found.get("field") != "revision" or "entry" not in found:
        return refused
    undo = function == "restore_entry" and truthy(undo_edit)
    message, fix = CHANGED_SINCE_UNDO if undo else CHANGED_SINCE
    return {**refused, "message": message, "fix": fix,
            **{k: found[k] for k in ("kind", "id", "entry", "revision")}}


def _as_it_stands(user_id: int, function: str, kind, entry_id, undo: bool, may_delete=None) -> dict:
    """edit_entry's or restore_entry's opening, or a note's delete, run as the call runs it up to the lookup and no
    further: the kind, the lock, the write limit, the person's consent and the row, a note's through memory's own gate
    and, for its delete, the delete switch (may_delete) after it, as memory.delete has them. {kind, id, entry} or the
    refusal. A read: nothing is set. Live rows only, but for restore_entry without undo_edit, which looks at a deleted
    row too, as it does (its not_deleted comes after the revision)."""
    deleted = function == "restore_entry" and not undo
    if (note := _note(kind)) is not None:
        with db.session_scope() as s:
            user, refused = note._open(s, user_id, "change", "claude")
            if user is None or refused is not None:
                return refused
            if function == "delete_entry" and may_delete is not None and (
                    no := may_delete(user.claude_can)) is not None:
                return no
            row = note._owned(s, user_id, entry_id, deleted=deleted)
            return note._not_found() if row is None else {"kind": "context", "id": row.id, "entry": note.view(row)}
    kind = table_word(kind)
    kinds = _deletable()
    if function == "edit_entry":
        refused = _not_editable(kind)
        if refused is not None:
            return refused
    elif kind == "goal" and undo and fitness_store.active("plan"):  # a goal's change is undone, never more
        kinds = {**kinds, "goal": fitness_store.PlanGoal}
    model = _model(kinds, kind)
    if model is None:
        return _unknown(kind, kinds)
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        limited = check_write_limit(s, user_id)
        if limited:
            return limited
        if model in SWITCHED and not weight._allowed(s, user, "claude"):
            return weight._refused()
        row = owned(s, model, user_id, entry_id, deleted=deleted)
        if row is None:
            return not_found(kind)
        return {"kind": kind, "id": row.id, "entry": entry_dict(row)}


def edit_entry(user_id: int, kind: str, entry_id, changes: dict | None, by: str, drawn_at=None, approved=False) -> dict:
    """Change one entry in place. changes holds only the fields to change:
    lift_session {date?, notes?, sets?}, bodyweight {date?, kg?}, measurement {date?, value?}, and notes for every
    kind once every store has switched (editable): null or a blank clears a note, a call without it leaves it.
    sets, when given, replace the whole set list, numbered per exercise in the order given.

    Returns {kind, id, changed [fields whose stored value differs], before, after, summary,
    links {day}[, note]} or {error, message, fix}. The same values again are a success with
    changed []. A goal is edited with set_goal. drawn_at, from a web form only: the entry's updated_at as
    its page drew it. An entry that changed since is entry_changed. An assistant's edit with a set far above everything
    lifted is held whole for the person's yes (slips), which makes it with approved.
    """
    if (note := _note(kind)) is not None:
        return note.edit(user_id, entry_id, changes, by)
    kind = table_word(kind)
    refused = _not_editable(kind)
    if refused is not None:
        return refused
    changes, err = check_data(changes)
    err = err or check_by(by) or _misread(kind, changes)
    if err:
        return err
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        limited = check_write_limit(s, user.id)
        return limited or _edit(s, user, kind, entry_id, changes, by, drawn_at, approved)


def approved_edit(s, user: User, kind: str, entry_id, changes: dict, by: str) -> dict:
    """An edit the person has said yes to (weight.resolve), in the yes's own transaction and after its write limit."""
    return _misread(kind, changes) or _edit(s, user, kind, entry_id, changes, by, approved=True)


def _parts_of(kind: str, changes: dict) -> tuple[dict, object, dict, dict, list[dict]]:
    """An edit's changes as sent: (what is changed, the revision beside it, then _stored_units of the first). An old
    table's row has no revision, so there one is a field like any other."""
    revision = changes.get("revision") if (switched := _deletable()[kind] in SWITCHED) else None
    asked = {k: v for k, v in changes.items() if not (switched and k == "revision")}
    return asked, revision, *_stored_units(kind, asked)


def _misread(kind: str, changes: dict) -> dict | None:
    """What is wrong with an edit before its entry is looked at: a number sent in two units, no field at all, or
    fields the kind does not have, each named."""
    _, _, stored, _, errors = _parts_of(kind, changes)
    if errors:
        return rules.combine(errors)
    fields, beside = editable(kind), EDITS[_deletable()[kind]].beside
    noun = _label(kind).lower()
    unknown = [error("invalid_field", f"'{quote(f)}' cannot be edited on a {noun}.",
                     f"A {noun} can change: {', '.join(fields)}.") for f in stored if f not in (*fields, *beside)]
    if not unknown and not set(stored) & set(fields):
        return error("nothing_to_change", "No field to change was given.", f"Give one or more of: {', '.join(fields)}.")
    return rules.combine(unknown)


def _edit(s, user: User, kind: str, entry_id, changes: dict, by: str, drawn_at=None, approved=False) -> dict:
    """The one edit, of every kind: under the lock, after the write limit and _misread. What a kind has of its own is
    its row in EDITS and its fields' checks. Nothing of the entry is set until every check has passed."""
    model = _deletable()[kind]
    if model in SWITCHED and not weight._allowed(s, user, by):
        return weight._refused()
    row = owned(s, model, user.id, entry_id)
    if row is None:
        return not_found(kind)
    asked, revision, stored, sent_in, _ = _parts_of(kind, changes)
    stale = fitness_store.stale(row, revision) or entry_changed(row, drawn_at)
    if stale:
        return stale
    own, fields = EDITS[model], editable(kind)
    held = {f: _held(row, f) for f in fields if f in stored}
    e = Edit(s, user, by, row, users.today_for(user), asked, approved, old=held)
    before, errors = entry_dict(row), []
    for field, value in stored.items():
        if field not in fields:
            continue
        e.new[field], err = CHECKS[field](e, value) if field in CHECKS else _number(field, value)
        if err and field in sent_in:
            other, raw = sent_in[field]
            limits, quantity, word = OTHER_RANGES[other]
            err = rules.in_unit(err, other, raw, limits, quantity, word=word)
        if err:
            errors += err.get("errors", [err])
    if errors:
        return rules.combine(errors)
    confirmed = own.confirms(row, e.new)
    e.changed = [f for f in fields if f in e.new and (e.new[f] != e.old[f] or f in confirmed)]
    out = {"kind": kind, "id": row.id, "changed": e.changed, "before": before, "after": before}
    if not e.changed:
        summary = f"{_label(kind)}: nothing changed. Every value given is already stored."
    else:
        moved = "date" in e.changed and hasattr(row, "zone")
        # the time of day was of the day it left
        times = {"occurred_at": None, "original_time": None, "zone": user.time_zone} if moved else {}
        refused = _no_room(s, row, kind, e.new.get("date", row.date), {**e.new, **times}, "or choose another date")
        refused = refused or own.check(e)
        if refused:
            return refused
        parts, was = [_said(e, field) for field in e.changed], own.of_set(row)
        keep_version(s, row, by)  # every check has passed and something changes: the row as it stands is kept
        _set(e, times)
        own.settle(e)
        s.flush()
        # The key it is found by when it is logged again. One an import wrote keeps the key it came under, which
        # app.services.imports reads on every re-run, and one that is still what it was in its set keeps the set's.
        if row.logged_by != IMPORTED and (was is None or own.of_set(row) != was):
            row.dedupe_key = own.key(row)
        row.updated_at = db.utcnow()
        s.flush()
        out["after"] = entry_dict(row)
        summary = " ".join(filter(None, (f"{_label(kind)} changed: {'. '.join(parts)}.", e.ends)))
    out |= {"summary": summary, "links": {"day": links.page("day", date=row.date)}, **own.tells(s, row)}
    if note := e.note or own.note:
        out["note"] = note
    return with_units_note(out, user, e.pounds(), e.miles())


def _set(e: Edit, times: dict) -> None:
    """The row takes its new values."""
    row = e.row
    for column, value in times.items():
        setattr(row, column, value)
    for field in e.changed:
        if field == "sets":  # old first (hardening D9): no moment holds two sets with one session, lift and number
            row.sets = []
            e.s.flush()
            row.sets = [lifts.new_set(k) for k in e.new["sets"]]
        elif field == "exercise":
            row.exercise_id, row.exercise = e.new["exercise"].id, e.new["exercise"]
        else:
            setattr(row, COLUMN.get(field, field), e.new[field])


def _said(e: Edit, field: str) -> str:
    """One changed field in the summary's words: what it was and what it is."""
    old, new, units = e.old[field], e.new[field], users.units_for(e.user)
    if field == "sets":
        name_of = dict(e.s.execute(select(Exercise.id, Exercise.name).where(  # a retired lift too
            or_(Exercise.user_id.is_(None), Exercise.user_id == e.row.user_id))).all())

        def written(rows):  # "Back Squat 3 × 5 @ 60 kg", cut to a sane length
            return quote(lifts.sets_text([(name_of.get(x, "?"), w, r, t, d) for x, _, w, r, t, d in rows], units))

        return f"sets from {written(old)} to {written(new)}"
    if field == "notes":
        return "notes changed"
    if field == "exercise":
        return f"activity from {old.name} to {new.name}"
    word = _in_words(field, units)
    if word:
        shown = lambda v: formatting.show(v, _quantity(field), units=units)  # noqa: E731
    elif field in ("description", "portion"):
        shown = lambda v: f"'{quote(v)}'"  # noqa: E731
    else:
        shown = lambda v: _shown(field, v, e.row, e.today)  # noqa: E731
    name, worked_out = word or field, field in e.worked_out
    if new is None:  # a cleared value, in words: never "none", never Python's None
        return f"{name} {shown(old)} cleared" + (" with the distance" if worked_out else "")  # the speed goes with it
    how = ", worked out from distance and minutes" if worked_out else ""
    if old is None:  # an empty field filled
        return f"{name} set to {shown(new)}{how}"
    if old == new and not worked_out:
        return f"{name} {shown(new)} confirmed by the person"
    if word:
        was, now = pair(old, new, _quantity(field), units=units)
    elif field in ("description", "portion"):
        was, now = shown(old), shown(new)
    else:
        was, now = _change(field, old, new, e.row, e.today)
    return f"{name} from {was} to {now}{how}"


def _cardio_speed(row: CardioEntry, new: dict, changed: list) -> tuple[dict, dict | None]:
    """The speed after an edit of distance or minutes. A worked-out speed is worked out again; a speed
    the person gave stays theirs only while it still fits the new distance and minutes (within 20%);
    speed_kmh sent as null is worked out from them."""
    distance = new["distance_km"] if "distance_km" in changed else row.distance_km
    minutes = new["minutes"] if "minutes" in changed else row.minutes
    if "speed_kmh" in changed:
        if new["speed_kmh"] is not None or not distance:
            return {}, None
        values, err = cardio.with_speed({"distance_km": distance, "minutes": minutes, "speed_kmh": None})
        return ({}, err) if err else ({"speed_kmh": values["speed_kmh"]}, None)
    if not ({"distance_km", "minutes"} & set(changed)):
        return {}, None
    was_worked_out = row.speed_kmh is not None and row.speed_kmh == metrics.speed(row.distance_km, row.minutes)
    if row.speed_kmh is not None and not was_worked_out:
        if cardio.speed_disagrees({"speed_kmh": row.speed_kmh, "distance_km": distance, "minutes": minutes}):
            worked = metrics.speed(distance, minutes)
            return {}, error("invalid_field",
                             f"{cardio.ran(distance, minutes)} is {formatting.show(worked, 'speed')}; the speed you "
                             f"gave, {formatting.field(row.speed_kmh, 'speed')}, no longer fits.",
                             "Send speed_kmh too, or speed_kmh as null to have it worked out from distance and "
                             "minutes.")
        return {}, None
    values, err = cardio.with_speed({"distance_km": distance, "minutes": minutes, "speed_kmh": None})
    if err:
        return {}, err
    return ({"speed_kmh": values["speed_kmh"]} if values["speed_kmh"] != row.speed_kmh else {}), None
