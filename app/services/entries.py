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
- What a person says of a day (kind day, shapes.py) is changed by day_facts.edit, and deleted, restored and undone here
  as every switched entry is, once every store has switched. A day holds one live answer of each kind, by the rules of
  the one-a-day kinds above; day_facts.day_taken says which one is there.
"""

import hashlib
import json
from datetime import timezone

from sqlalchemy import Index, or_, select

from app import fitness_store, import_store, measure_store, shape_store
from app import weight_store as store
from app.services import measure, weight
from app import db, formatting, links, metrics, rules, users
from app.log_shape import table_word
from app.models import (
    CLAUDE_CAN, IMPORTED, Bodyweight, CardioEntry, Exercise, FoodEntry, Goal, Measurement, Program,
    Routine, SavedFood, User, entry_models,
)
from app.rules import error, quote
from app.services import body, cardio, day_facts, food, goals, lifts, measurements, programs, routines, slips, usda
from app.services.common import (
    KIND_LABELS, check_by, check_data, check_write_limit, entry_changed, exercises, keep_version, lock_user,
    newest_version, no_account, not_found, owned, pair, put_back, read_version, row_dict, sent, takes_notes,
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


def editable(kind: str) -> tuple:
    """EDITABLE's fields for a kind, and its notes on a surface where that kind takes them (common.takes_notes)."""
    fields = EDITABLE[kind]
    return fields if "notes" in fields or not takes_notes(kind) else (*fields, "notes")


LABELS = {"lift_session": "Lift session", "bodyweight": "Weigh-in", "measurement": "Measurement",
          "food_entry": "Food entry", "cardio_entry": "Cardio entry"}
NOUNS = {"lift_session": "sessions", "bodyweight": "weigh-ins", "measurement": "measurements",
         "food_entry": "meals", "cardio_entry": "cardio sessions"}
SESSION_NOTE = "Bests are worked out from history: get_progress shows them."
KCAL_NOTE = "The number is now the person's own: tagged you_said."
MACROS_NOTE = "The macros are now the person's own grams."
CLEARABLE = ("distance_km", "incline_pct", "speed_kmh", "avg_hr", "machine_kcal", *rules.MACROS, "portion")
REESTIMATE_NOTE = "The calorie estimate was worked out again, from body weight now."
CARDIO_NUMBERS = ("minutes", "distance_km", "incline_pct", "speed_kmh", "avg_hr", "machine_kcal")
# A number an edit may send in the other unit, per kind (decision 4): (stored field, field in lb or mi). Each is
# taken beside EDITABLE, which the refusals still list.
IN_OTHER_UNITS = {"bodyweight": (("kg", "lb"),),
                  "cardio_entry": (("distance_km", "distance_mi"), ("speed_kmh", "speed_mph"))}
# How a refusal of one is said in its unit: (its stored range, the quantity it is shown at, the unit word).
OTHER_RANGES = {"lb": (rules.BODYWEIGHT_KG, "weigh_in", None),
                "distance_mi": (rules.NUMBERS["distance_km"][:2], "km", None),
                "speed_mph": (rules.NUMBERS["speed_kmh"][:2], "speed", "mph")}
ONE_A_DAY = ("bodyweight", "measurement")  # the kinds _day_taken is asked about: one live entry a day
FACTS = (day_facts.KIND,)  # what a person says of a day (shapes.py): one a day and kind, day_facts.day_taken's to ask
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
    if isinstance(row, store.Weight):
        weight.keep(s, row, by, "delete")
    if isinstance(row, measure_store.Event):
        measure.keep(s, row, by, "delete")
    fitness_store.turn(row)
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
        if model is measure_store.Event:
            if not weight._allowed(s, user, by):
                return weight._refused()
            row = owned(s, model, user_id, entry_id, deleted=not truthy(undo_edit))
            if row is None:
                return not_found(kind)
            if conflict := fitness_store.stale(row, revision):
                return conflict
            return measure.undo(s, row, by) if truthy(undo_edit) else measure.restore(s, row, by, take_place=take_place)
        if model is store.Weight:
            if not weight._allowed(s, user, by):
                return weight._refused()
            row = owned(s, model, user_id, entry_id, deleted=not truthy(undo_edit))
            if row is None:
                return not_found(kind)
            if conflict := fitness_store.stale(row, revision):
                return conflict
            if truthy(undo_edit):
                return weight.undo(s, row, by)
            if row.deleted_at is None:
                return error("not_deleted", "This weigh-in is already live.", "Read it on its day.")
            weight.keep(s, row, by, "restore")
            row.deleted_at = None
            s.flush()
            return dict(kind=kind, id=row.id, restored=True, entry=entry_dict(row), replaced=[])
        if model in fitness_store.SWITCHED:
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
        if kind == "routine" and routines.live_count(s, user_id) >= rules.ROUTINES_MAX:
            return routines.too_many()  # a restore makes a routine live, so the cap counts it (decision 4)
        if (by == "web" or not take_place) and kind in ONE_A_DAY:
            # No page brings a set-aside entry back, so the web's restore never replaces another entry.
            taken = _day_taken(s, model, row, row.date, user_id, "then restore this one again")
            if taken:
                return taken
        if (by == "web" or not take_place) and kind in FACTS:
            taken = day_facts.day_taken(s, row, row.date, "then restore this one again")
            if taken:
                return taken
        replaced = []
        for columns in _live_unique(model):
            replaced += list(s.scalars(select(model).where(
                model.user_id == user_id, model.deleted_at.is_(None), model.id != row.id,
                *[getattr(model, c) == getattr(row, c) for c in columns])))
        now = db.utcnow()
        for other in replaced:
            if kind in FACTS:  # set aside as a second answer sets it aside: at its next revision
                fitness_store.turn(other)
            other.deleted_at = now
        s.flush()  # the live one leaves the index first
        fitness_store.turn(row)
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
    label, before = KIND_LABELS[kind][0].capitalize(), entry_dict(row)
    out = {"kind": kind, "id": row.id, "restored": True, "entry": before, "replaced": [], "undone": False,
           "duplicate": False}
    if version.why == "undo":  # one step, once: the newest version is what that undo replaced
        return {**out, "duplicate": True, "summary": f"{label}: the last edit was already undone, so nothing changed.",
                "note": f"There is nothing more to undo. To change it, use {editor}."}
    values = read_version(model, version)
    if kind in ONE_A_DAY and values.get("date", row.date) != row.date:
        # An undo never replaces another entry: a day that holds another live one refuses it, as it does an edit.
        taken = _day_taken(s, model, row, values["date"], user_id, "then send the same call again")
        if taken:
            return taken
    if kind in FACTS and values["on_date"] != row.date:
        taken = day_facts.day_taken(s, row, values["on_date"], "then send the same call again")
        if taken:
            return taken
    if kind == "goal" and values.get("status") == "open" and row.status != "open" \
            and goals._open_goals(s, user_id) >= goals.GOALS_OPEN:
        return goals.too_many_goals()  # an undo that reopens a goal counts against the cap, as a reopen does
    hold_usda_food(s, kind, values)
    facts = fitness_store.plan_facts(row)
    keep_version(s, row, by, "undo")
    put_back(s, row, values)
    fitness_store.note_changes(s, row, users.today_for(user), facts)  # an undo is a change of a goal or the program
    return {**out, "entry": entry_dict(row), "undone": True, "before": before,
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
    sent in lb or mi}, errors). Both of a pair is invalid_field. A null in lb or mi stands for the stored field's."""
    pairs = dict((other, stored) for stored, other in IN_OTHER_UNITS.get(kind, ()))
    out, sent_in, errors = {}, {}, []
    for field, value in changes.items():
        stored = pairs.get(field)
        if stored is None:
            out.setdefault(field, value)
        elif stored in changes:
            errors.append(rules.both_sent(stored, field))
        else:
            out[stored] = rules.converted(value, rules.OTHER_FIELDS[field][1]) if sent(value) else value
            if sent(value):
                sent_in[stored] = (field, value)
    return out, sent_in, errors


def _shown(field: str, value, row, today) -> str:
    """One stored value in an edit summary, through the formatter. A number takes its field's quantity,
    with no unit (the field names it), except a measurement's value, which carries its own; a date is
    the page form (D13). Never called on an empty value: the summary says "cleared" or "set to"."""
    if field == "date":
        return formatting.day(value, today)
    if field == "value":
        return measurements.shown(row.kind, value)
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


def _checked(field: str, value, row, s, today, kind: str) -> tuple[object, dict | None]:
    """A new value for one field, through the same check logging uses."""
    if field == "date":
        return rules.changed_date(value, today, NOUNS[kind])
    if field == "notes":
        return rules.text(value, "notes")
    if field == "sets":
        by_name = {e.name: e for e in exercises(s, "lift", row.user_id)}
        _, checked, err = rules.check_session(None, value, list(by_name), today)
        return (None, err) if err else (lifts.number_sets(checked, by_name), None)
    if field == "kg":
        return body.check_kg(value)
    if field == "value":
        return rules.measurement_value(row.kind, value)
    if field == "meal":
        return rules.match_meal(value)
    if field == "description":
        return rules.required_text(value, "description")
    if field == "kcal":
        return rules.bounded("kcal", value)
    if field == "exercise":
        return cardio.match_cardio(s, value, row.user_id)
    if field == "portion":  # as a log reads it (logic-audit.md, R6): no portion, invisible characters too, clears it
        return rules.portion(value)
    if field in CLEARABLE and (value is None or (isinstance(value, str) and not value.strip())):
        return None, None  # an optional cardio number or a macro can be cleared
    return rules.bounded(field, value)


def _day_taken(s, model, row, on, user_id: int, then: str = "or choose another date") -> dict | None:
    """day_taken when another live row of this person (and, for a measurement, this kind) sits on `on`. `then` is
    what the fix says after "first": an edit can choose another date, an undo can only be sent again."""
    same_day = select(model).where(model.user_id == user_id, model.date == on, model.deleted_at.is_(None),
                                   model.id != row.id)
    if model is Measurement:
        same_day = same_day.where(Measurement.kind == row.kind)
    taken = s.scalar(same_day.order_by(model.id).limit(1))
    if taken is None:
        return None
    what = "a weigh-in" if model is Bodyweight else f"a {measurements.kind_word(row.kind).lower()} measurement"
    return error("day_taken", f"{on.isoformat()} already has {what} (id {taken.id}).",
                 f"Edit or delete {taken.id} first, {then}. Nothing was changed.",
                 entry_id=taken.id)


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
    if isinstance(kind, str) and kind in FACTS and shape_store.active():
        return None
    if not (isinstance(kind, str) and (kind in EDITABLE or (kind == "climb" and fitness_store.active("activity")))):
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
    err = err or check_by(by)
    if err:
        return err
    if kind == "bodyweight" and store.active():
        with db.session_scope() as s:
            user = lock_user(s, user_id)
            if user is None:
                return no_account()
            limited = check_write_limit(s, user.id)
            return limited or weight.edit(s, user, entry_id, changes, by, drawn_at=drawn_at)
    if kind == "measurement" and measure_store.active():
        with db.session_scope() as s:
            user = lock_user(s, user_id)
            if user is None:
                return no_account()
            limited = check_write_limit(s, user.id)
            return limited or measure.edit(s, user, entry_id, changes, by, drawn_at=drawn_at)
    if kind == "climb" and fitness_store.active("activity"):
        from app.services import context_activity
        with db.session_scope() as s:
            user = lock_user(s, user_id)
            if user is None:
                return no_account()
            limited = check_write_limit(s, user.id)
            return limited or context_activity.edit_climb(s, user, entry_id, changes, by)
    if kind in FACTS:
        with db.session_scope() as s:
            user = lock_user(s, user_id)
            if user is None:
                return no_account()
            limited = check_write_limit(s, user.id)
            return limited or day_facts.edit(s, user, entry_id, changes, by)
    revision = None
    if kind in EDITABLE and entry_kinds()[kind] in fitness_store.SWITCHED:
        changes = dict(changes)
        revision = changes.pop("revision", None)  # the caller's revision is checked, never stored
    sent_changes = changes
    changes, sent_in, errors = _stored_units(kind, changes)
    if errors:
        return rules.combine(errors)
    fields = editable(kind)
    if not changes:
        return error("nothing_to_change", "No field to change was given.",
                     f"Give one or more of: {', '.join(fields)}.")
    unknown = [f for f in changes if f not in fields]
    if unknown:
        noun = LABELS[kind].lower()
        return rules.combine([error("invalid_field", f"'{quote(f)}' cannot be edited on a {noun}.",
                                    f"A {noun} can change: {', '.join(fields)}.") for f in unknown])
    model = entry_kinds()[kind]
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        row = owned(s, model, user.id, entry_id)
        if row is None:
            return not_found(kind)
        if model in fitness_store.SWITCHED and not weight._allowed(s, user, by):
            return weight._refused()
        stale = fitness_store.stale(row, revision) or entry_changed(row, drawn_at)
        if stale:
            return stale
        today = users.today_for(user)
        units = users.units_for(user)
        before = entry_dict(row)
        new, errors = {}, []
        for field, value in changes.items():
            new[field], err = _checked(field, value, row, s, today, kind)
            if err and field in sent_in:
                other, raw = sent_in[field]
                limits, quantity, word = OTHER_RANGES[other]
                err = rules.in_unit(err, other, raw, limits, quantity, word=word)
            if err:
                errors += err.get("errors", [err])
        if errors:
            return rules.combine(errors)
        if "sets" in new:
            had, on = lifts.set_rows(row), new.get("date", row.date)
            if [(lift, *of) for lift, _, *of in new["sets"]] == [(lift, *of) for lift, _, *of in had]:
                new["sets"] = had  # the same sets in the same order: a gap in their numbers is no change
            waits = [] if approved else slips.doubts(s, user, by, new["sets"], on, had=had)
            if waits:
                return slips.asked(slips.ask(s, user, by, [{
                    "session": row.id, "date": on.isoformat(), "rows": new["sets"], "waits": waits,
                    "changes": {**sent_changes, "revision": row.revision}}]))

        miles = any(sent(sent_changes.get(f)) for f in ("distance_mi", "speed_mph"))
        pounds = sent(sent_changes.get("lb")) or (isinstance(sent_changes.get("sets"), list) and any(
            isinstance(x, dict) and sent(x.get("weight_lb")) for x in sent_changes["sets"]))

        current = {f: getattr(row, f, None) for f in fields if f not in ("sets", "exercise")}
        if kind == "lift_session":
            current["sets"] = lifts.set_rows(row)
        if kind == "cardio_entry":
            current["exercise"] = row.exercise
        if kind == "food_entry" and "kcal" in new:
            current["kcal"] = int(row.kcal)
        # A stated number makes an estimate the person's, even when it is the number already there (stage-4.md,
        # decision 1: "yes, that's right" is the same number, stated). On a saved or USDA entry the same number is no
        # change, so its link, servings and grams stay (logic-audit.md, R8).
        restated = kind == "food_entry" and "kcal" in new and row.source == "claude_estimate"
        # One mark covers the three macros, so they become the person's own only when the edit sends every macro the
        # entry holds after it, as the page's Confirm does; one sent at the value an estimate holds is then the
        # person's confirmation, as a restated kcal is. An edit of fewer leaves the mark as it is.
        held_after = [m for m in rules.MACROS if kind == "food_entry" and new.get(m, getattr(row, m)) is not None]
        stated = bool(held_after) and all(m in new for m in held_after)
        confirmed = stated and row.macros_estimated is True
        changed = [f for f in fields if f in new and (new[f] != current[f] or (f == "kcal" and restated)
                                                               or (f in rules.MACROS and confirmed
                                                                   and new[f] is not None))]
        if not changed:
            out = {"kind": kind, "id": row.id, "changed": [], "before": before, "after": before,
                   "summary": f"{LABELS[kind]}: nothing changed. Every value given is already stored.",
                   "links": {"day": links.page("day", date=row.date)}}
            if kind == "lift_session":
                out["note"] = SESSION_NOTE
            return with_units_note(out, user, pounds, miles)
        if "date" in changed and kind in ONE_A_DAY:
            taken = _day_taken(s, model, row, new["date"], user.id)
            if taken:
                return taken

        worked_out = set()
        if kind == "cardio_entry":
            if "speed_kmh" in changed:
                values = {f: new.get(f, getattr(row, f)) for f in ("speed_kmh", "distance_km", "minutes")}
                err = cardio.speed_disagrees(values)
                if err:
                    return cardio.in_miles(err, sent_changes, values) if miles else err
            moved, err = _cardio_speed(row, new, changed)
            if err:
                values = {f: new[f] if f in changed else getattr(row, f) for f in ("distance_km", "minutes")}
                return cardio.in_miles(err, sent_changes, {**values, "speed_kmh": row.speed_kmh}) if miles else err
            new.update(moved)
            worked_out = set(moved)
            changed += [f for f in moved if f not in changed]
        parts = []
        for field in changed:
            if field == "sets":
                name_of = dict(s.execute(select(Exercise.id, Exercise.name).where(  # a retired lift too
                    or_(Exercise.user_id.is_(None), Exercise.user_id == row.user_id))).all())

                def written(rows):  # "Back Squat 3 × 5 @ 60 kg", cut to a sane length
                    return quote(lifts.sets_text([(name_of.get(e, "?"), w, r, t, d) for e, _, w, r, t, d in rows],
                                                 units))

                parts.append(f"sets from {written(current['sets'])} to {written(new['sets'])}")
            elif field == "notes":
                parts.append("notes changed")
            elif field == "description":
                parts.append(f"description from '{quote(current[field])}' to '{quote(new[field])}'")
            elif field == "portion":
                parts.append(f"portion '{quote(current[field])}' cleared" if new[field] is None
                             else f"portion set to '{quote(new[field])}'" if current[field] is None
                             else f"portion from '{quote(current[field])}' to '{quote(new[field])}'")
            elif field in rules.MACROS and current[field] == new[field]:
                parts.append(f"{field} {_shown(field, new[field], row, today)} confirmed by the person")
            elif field == "exercise":
                parts.append(f"activity from {current[field].name} to {new[field].name}")
            elif field == "kcal" and current[field] == new[field]:
                parts.append(f"kcal {_shown(field, new[field], row, today)} confirmed by the person")
            elif _in_words(field, units):
                word, quantity = _in_words(field, units), _quantity(field)
                shown = lambda v: formatting.show(v, quantity, units=units)  # noqa: E731
                if new[field] is None:
                    with_distance = " with the distance" if field in worked_out else ""
                    parts.append(f"{word} {shown(current[field])} cleared{with_distance}")
                elif current[field] is None:
                    how = ", worked out from distance and minutes" if field in worked_out else ""
                    parts.append(f"{word} set to {shown(new[field])}{how}")
                else:
                    how = ", worked out from distance and minutes" if field in worked_out else ""
                    old, now = pair(current[field], new[field], quantity, units=units)
                    parts.append(f"{word} from {old} to {now}{how}")
            elif new[field] is None:  # a cleared value, in words: never "none", never Python's None
                old = _shown(field, current[field], row, today)
                with_distance = " with the distance" if field in worked_out else ""  # the speed goes with it
                parts.append(f"{field} {old} cleared{with_distance}")
            else:
                how = ", worked out from distance and minutes" if field in worked_out else ""  # the stored value
                if current[field] is None:  # an empty field filled: never Python's None in a summary
                    parts.append(f"{field} set to {_shown(field, new[field], row, today)}{how}")
                else:
                    old, now = _change(field, current[field], new[field], row, today)
                    parts.append(f"{field} from {old} to {now}{how}")
        eaten = food.entry_tuple(row) if kind == "food_entry" else None  # what the food is, before the change
        keep_version(s, row, by)  # every check has passed and something changes: the row as it stands is kept
        if "sets" in changed:  # old first (hardening D9): no moment holds two sets with one session, lift and number
            row.sets = []
            s.flush()
            row.sets = [lifts.new_set(k) for k in new["sets"]]
        if "date" in changed and getattr(row, "occurred_at", None) is not None:
            row.occurred_at = row.original_time = None  # the time belonged to the day it left
        for field in changed:
            if field == "exercise":
                row.exercise_id, row.exercise = new["exercise"].id, new["exercise"]
            elif field != "sets":
                setattr(row, field, new[field])
        note = SESSION_NOTE if kind == "lift_session" else None
        if kind == "food_entry" and "kcal" in changed:
            row.source, row.estimated = "you_said", False  # an edited number is the person's number
            row.saved_food_id = row.servings = row.usda_fdc_id = row.grams = None
            note = KCAL_NOTE
        if kind == "food_entry" and set(rules.MACROS) & set(changed):
            held = any(getattr(row, m) is not None for m in rules.MACROS)
            if not held:
                row.macros_estimated = None
            elif stated:  # every macro held was sent: the person's own grams
                row.macros_estimated = False
            if row.macros_estimated is False:
                note = f"{note} {MACROS_NOTE}" if note else MACROS_NOTE
        if kind == "cardio_entry":
            est = cardio.estimate(s, user, row.exercise, row.minutes, today)
            row.estimated_kcal = est["kcal"] if est else None
            row.estimate_weight_kg = est["weight_kg"] if est else None
            note = REESTIMATE_NOTE if est else cardio.NO_WEIGH_IN
        if row.logged_by == IMPORTED:
            pass  # it keeps the key it was imported under: app.services.imports reads it on every re-run
        elif isinstance(row, fitness_store.SESSIONS):
            row.dedupe_key = lifts.session_key(row.date, row.notes, new.get("sets", current["sets"]))
        elif isinstance(row, (Bodyweight, store.Weight)):
            row.dedupe_key = body.weigh_in_key(row.date, row.kg)
        elif isinstance(row, fitness_store.FOOD_ENTRIES):
            # The key a food is logged under is its whole set's. Folded, an edit that leaves what the food is, such as
            # its notes or portion, leaves the key too, so the same set sent again is still found
            if not import_store.folded() or "date" in changed or food.entry_tuple(row) != eaten:
                row.dedupe_key = food.entry_key(row.date, [food.entry_tuple(row)])
        elif isinstance(row, fitness_store.CARDIO):
            # The numbers as a log keys them (logic-audit.md, R5): a speed that equals distance over minutes, on the
            # row as it now stands, is taken as worked out and left out of the key.
            numbers = {f: getattr(row, f) for f in CARDIO_NUMBERS}
            if row.speed_kmh is not None and row.speed_kmh == metrics.speed(row.distance_km, row.minutes):
                numbers["speed_kmh"] = None
            row.dedupe_key = cardio.cardio_key(row.date, row.exercise_id, numbers)
        else:
            row.dedupe_key = measurements.measurement_key(row.date, row.kind, row.value)
        row.updated_at = db.utcnow()
        s.flush()
        out = {"kind": kind, "id": row.id, "changed": changed, "before": before, "after": entry_dict(row),
               "summary": f"{LABELS[kind]} changed: {'. '.join(parts)}.",
               "links": {"day": links.page("day", date=row.date)}}
        if note:
            out["note"] = note
        return with_units_note(out, user, pounds, miles)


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
