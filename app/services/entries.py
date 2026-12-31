"""Any entry by its id: read it, edit it, delete it, restore it.

The kinds are the stores' own (_deletable), each by the name a person and an assistant know it by. A goal can also be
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
drop_about(user_id, about[, kind, entry_id, may_delete])
                                         -> delete_entry's answer for the one note or event that fits, or
                                            {deleted: false, dry_run: true, matches, note}
restore_entry(user_id, kind, entry_id[, by, undo_edit])
                                         -> {kind, id, restored: true, entry, replaced [entries][, note]}
                                            with undo_edit, also {undone, duplicate, summary[, before]}
revision_asked(user_id, function, kind, entry_id[, undo_edit, may_delete])
                                         -> {error missing_field, message, fix, field, kind, id, entry, revision}:
                                            one of the three over chat with no revision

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
- What the person says of themselves (a private note, and an event such as a trip) is dropped at once through an assistant
  too, on their word in the chat, with no page and no code (contract notebook, E): it holds no figure, and restore_entry
  brings it back. By its id with its revision, or by what it is about (drop_about).
- What an assistant logged in the last hour (JUST_LOGGED, by when it was written, not its day) goes at its first call too, on either
  setting, so "undo that" is answered in the chat: any entry of the log that stands as it was logged. What it had set aside as it
  was written stands again (_stands_again). One the assistant has changed since is a preview with a code, whose note leads to
  undo_edit, but for its own estimate of a macro nobody gave, which changed nothing the person said (_only_estimated_since); one the person has changed since is their own, and goes as an older one does.
- One live entry per day: a measurement of a kind with one value a day, and each kind of thing said of a day.
  Restoring one soft-deletes the live one in its place, and the result names it under "replaced", so the swap
  can itself be undone with another restore. Where a partial unique index on live rows holds it (day_fact), the live
  one leaves the index before the restored one returns, because SQLite checks the index statement by statement. From
  the web (by web) the restore is refused with day_taken instead, and nothing changes: no page brings a set-aside
  entry back.
- An edit changes the entry in place (the id stays): a session's date, notes or whole set list; a
  weigh-in's date or kg; a measurement's date or value. Every value passes the same check a log
  would, so an edit can never store what logging refuses. A new date that already holds the one a day has
  (above) is refused with day_taken; nothing is replaced. The
  dedupe_key is worked out again, so a repeat of the new content is a duplicate (a lift session has
  no guard). An imported row (logged_by "import") keeps the key it was imported under, so the same
  import never writes it again.
- An edit keeps the row as it stood before it (common.keep_version, contract edit-history.md), and so does
  save_food on a food that exists. restore_entry with undo_edit puts the newest kept version back on a live
  entry: every stored column, a session's sets, a food entry's link, a cardio estimate. What it replaces is
  kept as a version in turn (why undo). An undo is one step, once: when the newest version is an undo's,
  the last edit is already undone and nothing changes (duplicate true), at any age. To get an edit back the
  entry is edited again, and that edit can be undone like any other. An undo never replaces another entry:
  one that would move a measurement onto a day that holds another live one is refused with
  day_taken, as an edit is, before anything is kept, and replaced is always empty.
- A routine (contract routines.md) is deleted and restored by id as a saved food is, the two calls included. A
  restore that would make one live past rules.ROUTINES_MAX is too_many_routines, as a save is. It is never edited
  here. The program (contract routines-and-programs.md, decision 19, R12) is the same, with no cap: a person holds one
  row ever. A routine's delete, restore or undo never reads the program. undo_edit undoes the last save of either, and
  a goal's last set_goal change (EDITORS names the function to change one): restore_entry takes kind goal with
  undo_edit only, and a goal is never deleted or restored. An undo of a goal or the program writes its own plan_change
  rows.
- A web edit form sends the entry's updated_at as its page drew it (drawn_at, from get_entry). An entry that
  changed since is refused with entry_changed, under the lock, and nothing is saved.
- Edit, delete and restore are writes, with one opening (_opened): lock_user first, then common.check_write_limit, then
  whether the account may write, and only then the entry (_row_for), so an account that may not is told so whatever id
  it sends.
- An edit's summary names each change in words, every value through app.formatting: "Weigh-in
  changed: kg from 74.8 to 78.4." The entry's id is the result's id, never in the summary.
- Units (contract units.md R13). An edit takes lb beside kg, distance_mi beside distance_km and speed_mph beside
  speed_kmh (one of each pair), and weight_lb in sets, each kept in kg and km; a refusal of one is said in its unit.
  What is sent beside another is settled with it before any is read (_stored_units, Own.beside): used, or refused by
  name. The order they came in changes nothing.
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
  estimated true beside kcal or a macro says the assistant worked the new numbers out: they are kept as an estimate, never
  as the person's own (first-chat.md, the note of 2026-12-28).
- An amount of food that was corrected takes its numbers with it (_amount), by whose they are. Those of a saved or a USDA
  food are worked out again from the food (food.reworked), by the servings or the grams sent. An estimate is of the
  portion it was made for, so a new portion through an assistant comes with a new estimate, or is refused by name. A number the
  person stated stays, and the note asks for it to be asked about once. An undo brings back the amount and the numbers, since
  a version holds both.
- Kind words (contract log-and-guide.md, decision 52). edit_entry, delete_entry and restore_entry take log's five
  kind words as well as the table words: log_shape.table_word maps lifts, food and cardio to lift_session,
  food_entry and cardio_entry at the door, before the kind check and before confirm_code hashes the kind. So a
  preview by one word and a confirm by the other match, and every answer echoes the table word.
- Every edit, delete, restore and undo checks authority (weight._allowed) and the revision sent, and moves the entry to
  its next revision. A delete and a restore keep no version, but of a weigh-in and a measurement (common.move_on).
- One edit (_edit) and one undo (_undo_edit) for every kind, a weigh-in, a measurement, a climb and a day among them:
  the same order of checks, every wrong field named at once, the same words, one version kept. The numbers sent are held
  to each other as they were sent, before one that is stored already is left out as no change. What a table's entries
  have of their own, such as a cardio entry's speed or a day of water as it will stand, is its row in EDITS. A date that
  moves takes the entry's time of day with it, and its zone is then the person's own at the edit.
- What was said of an entry or of a set beside its numbers (contract figures-phase-2.md, 2a and 2b; app/details.py). An
  edit takes details, for each kind that has any: a name sent replaces that one, a null clears it, the others stay. One
  that can not pass a number of the entry (moving_min, minutes) is checked again when the number moves. sets keeps the
  details of every set it does not name any for, by details.carried, whose set each is told by its set_number where that
  is sent, and what went with a set is said. set_details changes what was said of the sets it names and touches no number:
  [{exercise, set_number, details}], or the names beside those two.
- A label's word (contract figures-phase-2.md, 2d; labels.py). An edit that brings a word new to the person ends its summary
  with those of that kind they held before. Kind label, with no entry's id, changes one word in every entry that has it.
- What a person says of a day (kind day, shapes.py) is changed, deleted, restored and undone here as every entry is.
  A day holds one live answer of each kind, by the rules of the one-a-day kinds above; day_facts.day_taken says which
  one is there. A day of measurements is judged as it will stand (measure.judged): its range and its one value.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field as made
from datetime import timedelta, timezone
from typing import NamedTuple

from sqlalchemy import Index, or_, select
from sqlalchemy.orm import object_session, selectinload

from app import db, details, fitness_store, formatting, lifting, links, metrics, reading, rules, shapes, users
from app.fitness_store import (
    ActivityCardio as CardioEntry, ActivityClimb as Climb, ActivitySession as LiftSession, FoodLog as FoodEntry,
    FoodSaved as SavedFood, PlanGoal as Goal, PlanProgram as Program, PlanRoutine as Routine,
)
from app.log_shape import table_word
from app.measure_store import Event
from app.models import CLAUDE_CAN, IMPORTED, Exercise, User
from app.rules import error, quote
from app.services import (
    amounts, body, cardio, context_activity, day_facts, food, goals, happened, holding, labels, lifts, measure, measurements, own_works, programs,
    routines, slips, taken, targets, things, tracked, usda, weight,
)
from app.services.common import (
    KIND_LABELS, changed_by, check_by, check_data, check_write_limit, dedupe_key, entry_changed, exercises, first_version, keep_version,
    keep_versions, lock_user, move_on, newest_version, no_account, not_found, own as own_lifts, owned, pair, put_back, read_version, row_dict, sent,
    set_said, takes_notes, truthy, version_of, with_details, with_units_note,
)
from app.services.goals import goal_dict
from app.services.lifts import session_dict
from app.thing_store import Tally, Thing, amounts_of, replace as replace_amounts, said as amount_said
from app.weight_store import Weight

# What an edit may change, per kind. Every other field is refused.
EDITABLE = {
    "lift_session": ("date", "notes", "sets", "set_details", "details"),
    "bodyweight": ("date", "kg"),
    "measurement": ("date", "value"),
    "food_entry": ("date", "meal", "description", "kcal", "protein_g", "carbs_g", "fat_g", "portion", "servings", "grams", "holds"),
    "cardio_entry": ("date", "exercise", "minutes", "distance_km", "incline_pct", "speed_kmh", "avg_hr",
                     "machine_kcal", "notes", "details"),
}
# Two more, with their fields. A refusal of a kind does not name them.
OWN_EDIT = {"climb": context_activity.CLIMB_FIELDS, day_facts.KIND: day_facts.CAN_CHANGE,
            **{shape: row.fields for shape, row in happened.CHANGES.items()}, taken.KIND: taken.CAN_CHANGE}


def editable(kind: str) -> tuple:
    """The fields an edit of this kind may change: its own, its notes where it takes them (common.takes_notes), and its
    details where there are any of its kind (shapes.LEVELS)."""
    fields = {**EDITABLE, **OWN_EDIT}[kind]
    more = [name for name, takes in (("notes", takes_notes(kind)), ("details", kind in shapes.LEVELS)) if takes]
    return (*fields, *(name for name in more if name not in fields))


SESSION_NOTE = "Bests are worked out from history: get_figures shows them."
KCAL_NOTE = "The number is now the person's own: tagged you_said."
ESTIMATE_NOTE = "The number is still an estimate: say so in your reply."
MACROS_NOTE = "The macros are now the person's own grams."
STATED_NOTE = "{what} stayed as the person stated: ask them once whether to change it too for the new amount."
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
# A delete through an assistant: the preview's two notes (contract switch, "A delete, call by call").
PREVIEW_NOTE = ("Nothing was deleted. Show the person this entry and ask. Send the same kind and id with this confirm "
                "only when they say yes.")
MISMATCH_NOTE = ("That confirm does not match this entry as it stands, so nothing was deleted. Show the person the "
                 "entry and ask again.")
# A delete through an assistant on an account that confirms on a page (BACKLOG DELETE-LINK): the preview's note, and the
# refusal of any confirm.
LINK_NOTE = ("Nothing was deleted. Show the person this entry and give them links.delete: they delete it on that page. "
             "Send no confirm: it deletes nothing on this account.")
DROPPED_NOTE = ("Dropped: it is hidden and goes along with no answer. Say so in a few words, and that they can have it back: "
                "restore_entry with the same kind and id brings it back.")
DELETED_NOTE = "Deleted. restore_entry with the same kind and id brings it back."
STANDS_NOTE = " What it had taken the place of stands again."
# What an assistant has just logged goes at the first call, on either setting (contract switch, its note of 2026-12-28).
JUST_LOGGED = timedelta(hours=1)
CHANGED_NOTE = ("Nothing was deleted: this entry was changed since it was logged. To take back only the last change, such as sets "
                "added to a workout, send restore_entry with undo_edit true. To delete all of it, ask the person, and on their yes "
                "send the same kind and id with this confirm.")
# drop_about with no one thing that fits.
WHICH_NOTE = ("More than one fits, so nothing was dropped. Drop the one the person means by its kind, entry_id and revision. "
              "Ask only when their words do not say which.")
NEAR_NOTE = ("Nothing is about exactly that, so nothing was dropped. These are near it. Drop the one the person means by its kind, "
             "entry_id and revision. Ask when their words do not say which.")
NONE_NOTE = "Nothing of the person's that holds now is about that, so nothing was dropped."
# The same where the choices keep notes from an assistant: the same words whatever is stored.
NO_EVENT_NOTE = "No event of the person's that holds now is about that, so nothing was dropped."
NOT_LOOKED_NOTE = "Notes were not looked at: on this account they are off or not shared with you."
NAMES_NOTE = "Their notes are about: {names}."
ON_PAGE = ("confirm_on_page", "This account confirms each delete on a Spotter page, so nothing was deleted.",
           "Send no confirm. Give the person links.delete: they delete the entry on that page.")
ROUTINE_LIVE = "Nothing to do: it is live. get_routines shows it."  # not_deleted's fix for a routine or the program
EDITORS = {"saved_food": "save_food", "routine": "save_routine", "program": "save_program", "goal": "set_goal"}


def entry_kinds() -> dict[str, type]:
    """The five kinds log has had from the start, each with its model."""
    return {"bodyweight": Weight, "cardio_entry": CardioEntry, "food_entry": FoodEntry, "lift_session": LiftSession,
            "measurement": Event}


def _deletable() -> dict[str, type]:
    """What delete_entry and restore_entry take, in the order a refusal names them."""
    return {**entry_kinds(), "saved_food": SavedFood, "routine": Routine, "program": Program, "climb": Climb,
            day_facts.KIND: day_facts.Said, **happened.MODELS, taken.KIND: Tally, tracked.KIND: Thing}


# The kinds that are no entry of a day: their own module looks at an edit, changes one, undoes that and deletes one, and says what an
# answer tells. The opening of each call, its checks and its preview are every kind's.
OWN_WAY = {tracked.KIND: tracked, own_works.KIND: own_works}
UNDONE_ALONE = {"goal": Goal, own_works.KIND: own_works.MODEL}  # a change of one is undone, and never more: none is deleted here


def _readable() -> dict[str, type]:
    return {**_deletable(), **UNDONE_ALONE}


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
    if isinstance(row, happened.ROWS):
        return happened.view(row)
    if isinstance(row, Tally):
        return taken.view(row)
    if isinstance(row, Thing):
        return tracked.view(row)
    if isinstance(row, own_works.MODEL):
        return own_works.view(row)
    if isinstance(row, LiftSession):
        return session_dict(row)
    if isinstance(row, Goal):
        return goal_dict(row)
    if isinstance(row, FoodEntry):
        return {**food.entry_dict(row), **holding.of_each(object_session(row), [row])[row.id], "deleted_at": row.deleted_at.isoformat() if row.deleted_at else None}
    if isinstance(row, CardioEntry):
        return cardio.cardio_dict(row)
    if isinstance(row, SavedFood):
        return {**food.food_dict(row), **holding.of_each(object_session(row), [row])[row.id], "deleted_at": row.deleted_at.isoformat() if row.deleted_at else None}
    if isinstance(row, Routine):
        return {**routines.routine_dict(row), "deleted_at": row.deleted_at.isoformat() if row.deleted_at else None}
    if isinstance(row, Program):
        return {**programs.program_dict(row), "deleted_at": row.deleted_at.isoformat() if row.deleted_at else None}
    return with_details(row_dict(row), getattr(row, "details", None))


def _links(row) -> dict:
    if isinstance(row, Goal):
        return {"goals": links.page("goals")}
    if isinstance(row, SavedFood):
        return {"foods": links.page("foods")}
    if isinstance(row, (Routine, Program)):
        return {"routines": links.page("routines")}
    if isinstance(row, Thing):
        return {"today": links.page("today")}
    return {"day": links.page("day", date=row.date)}


def _live_unique(model) -> list[list[str]]:
    """The column sets of each partial unique index on live rows, beyond user_id."""
    out = []
    for index in model.__table__.indexes:
        if not isinstance(index, Index) or not index.unique:
            continue
        where = [index.dialect_options[d].get("where") for d in ("sqlite", "postgresql")]
        shape = getattr(model, "public_kind", None) if "shape" in model.__table__.columns else None
        if shape and any(w is not None and "shape = " in str(w) and f"'{shape}'" not in str(w) for w in where):
            continue  # an index of the same table that is of another shape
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

    def switch(user):
        if by != "claude":
            return None
        if may_delete is not None:
            return may_delete(user.claude_can)
        if user.claude_can != CLAUDE_CAN[0]:  # fails closed: log_delete, the one setting that lets a delete on
            raise PermissionError
        return None

    with db.session_scope() as s:
        user, row, refused = _opened(s, user_id, by, model, kind, entry_id, revision, first=switch)
        if refused:
            return refused
        if model is Event and (conflict := measure.removable(s, row)):
            return conflict
        own_way = _model(OWN_WAY, kind)
        if own_way and (used := own_way.kept_from(row)):
            return used
        fresh = by == "claude" and _just_logged(row)
        changers = changed_by(s, row) if fresh else set()
        fresh = fresh and changers <= {"claude"}  # one the person has changed since is their own hand's
        undo = fresh and (not changers or _only_estimated_since(s, row))
        at_once = by == "claude" and (undo or _said_of_themselves(model))
        if by == "claude" and not (at_once or fresh or user.delete_in_chat):  # confirmed on a page: this call never deletes
            page = {"delete": links.delete_page(kind, row.id)}
            if confirm is not None:
                return {**error(*ON_PAGE), "links": page}
            return _with_summary({"kind": kind, "id": row.id, "deleted": False, "dry_run": True,
                                  "entry": entry_dict(row), "note": LINK_NOTE, "links": page}, row, user)
        if by == "claude" and not at_once:
            code = f"{confirm_code(user_id, kind, row)}|{weight._authority(s, user)}|{row.revision}"
            code = hashlib.sha256(code.encode()).hexdigest()[:12]
            if confirm != code:  # a preview: nothing of the row is set
                return _with_summary({"kind": kind, "id": row.id, "deleted": False, "dry_run": True,
                                      "entry": entry_dict(row), "confirm": code,
                                      "note": MISMATCH_NOTE if confirm is not None else CHANGED_NOTE if fresh else PREVIEW_NOTE},
                                     row, user)
        own_way.delete(row, by) if own_way else remove(s, row, by)
        stands = _stands_again(s, row, by) if undo else False
        out = {"kind": kind, "id": row.id, "deleted": True, "entry": entry_dict(row),
               "note": own_way.gone(row) if own_way else
               (DROPPED_NOTE if _said_of_themselves(model) else DELETED_NOTE) + (STANDS_NOTE if stands else "")}
        return _with_summary({**out, "dry_run": False} if by == "claude" else out, row, user)


def _just_logged(row) -> bool:
    """Whether an entry of the log is one an assistant wrote in the last hour, whatever day it is of."""
    return type(row) in EDITS and row.logged_by == "claude" and db.utcnow() - row.created_at < JUST_LOGGED


def _only_estimated_since(s, row) -> bool:
    """Whether all that an assistant changed since a food was logged is its own estimate of a macro nobody gave, or of something else
    it holds (food.py's note asks for both): what the person said stands as it was, so the food is still "that". A figure that was
    there and moved, a note, a portion or another day is a change."""
    if not isinstance(row, FoodEntry):
        return False
    was, now = first_version(s, row), version_of(row)
    moved = {name for name in now if name not in ("revision", "updated_at", "dedupe_key") and now[name] != was.get(name)}
    if moved and not row.macros_estimated:
        return False
    held = [amount_said(one) for one in amounts_of(s, [row])[row.id]]
    known = [one for one in was.get("amounts", []) if one["value"] is not None]
    return (moved <= {*rules.MACROS, "macros_estimated"} and all(was.get(name) is None for name in moved)
            and all(one in held for one in known)
            and all(one in known or one["value"] is None or one["source"] in amounts.ESTIMATED for one in held))


def _stands_again(s, row, by) -> bool:
    """What a log set aside as it was written comes back when that log is undone: a day's first waist, say. The one was set
    aside at the moment the other was made. Whether there was any."""
    model, once = type(row), EDITS[type(row)].once(row)
    aside = list(s.scalars(select(model).where(model.user_id == row.user_id, model.id != row.id, model.deleted_at == row.created_at,
                                               *once))) if once else []
    for other in aside:
        move_on(s, other, by, "restore")
        other.deleted_at = None
    s.flush()
    return bool(aside)


def _said_of_themselves(model) -> bool:
    """Whether an entry is what the person said happened, with no figure in it: an event."""
    return model is happened.MODELS[shapes.EVENT]


def drop_about(user_id: int, about, kind=None, entry_id=None, may_delete=None) -> dict:
    """delete_entry through an assistant by what a note or an event is about, in place of an id. The person's live notes and
    their events that are not over are looked at. One that is about every name sent, the same thing and nothing near it, is a
    match (subjects.same, happened.is_about), and so is a note that is shown by those names: any bench and Bench Press are shown
    alike. The one match is dropped. With more than one, each is listed; with none,
    those near it are (subjects.meets, or one name of several), and nothing is dropped. Notes are looked at only where the
    person's choices let an assistant change one: with kind context their refusal is the answer, with no kind the events are
    left, and it is said that notes were not looked at."""
    from app.services import memory, subjects
    if entry_id is not None or not (kind is None or memory.is_context(kind)):
        return error("invalid_field", "about goes with kind context, or no kind, and with no entry_id.",
                     "Send about alone, or kind, entry_id and revision.", field="about")
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        closed = memory.gate(s, user_id, "change")
        refused = (closed if kind is not None else None) or (may_delete(user.claude_can) if may_delete else None) or (
            None if weight._allowed(s, user, "claude") else weight._refused()) or check_write_limit(s, user_id)
        if refused:
            return refused
        own_lifts(s, user_id)
        asked = subjects.read(about, errors := [])
        if not asked and not errors:
            errors.append(error("missing_field", "about names nothing.", "Send what the note or event is about.", field="about"))
        if errors:
            return rules.combine(errors)
        today = users.today_for(user)
        notes = [] if closed else memory.live(s, user_id, today)
        ahead = happened.over(s, user_id, today, None)

        said = {reading.key(name) for name in subjects.split(about)}

        def fit(note_fits, how):
            """The notes, and the events, that fit. how: all for every name sent, any for one of them."""
            return ([note for note in notes if note_fits(note)],
                    [row for row in ahead if how(happened.is_about(row, name) for name in subjects.split(about))])
        found, events = fit(lambda note: subjects.same(asked, memory.names(note.about))
                            or said <= {reading.key(name) for name in memory.shown_about(note)}, all)
        if len(found) + len(events) == 1:
            if found:
                return memory.dropped(s, found[0], "claude")
            [row] = events
            remove(s, row, "claude")
            return _with_summary({"kind": shapes.EVENT, "id": row.id, "deleted": True, "entry": entry_dict(row),
                                  "note": DROPPED_NOTE, "dry_run": False}, row, user)
        several = bool(found or events)
        if not several:
            found, events = fit(lambda note: subjects.meets(asked, memory.names(note.about)), any)
        matches = [{"kind": "context", "entry_id": note.id, "revision": note.revision, "date": note.effective_on.isoformat(),
                    "words": note.text} for note in found]
        matches += [{"kind": shapes.EVENT, "entry_id": row.id, "revision": row.revision, "date": row.on_date.isoformat(),
                     "words": happened.sentence(row, today)} for row in events]
        names = dict.fromkeys(name for note in notes for name in memory.shown_about(note))
        says = [WHICH_NOTE if several else NEAR_NOTE if matches else NO_EVENT_NOTE if closed else NONE_NOTE]
        if names and not matches:
            says.append(NAMES_NOTE.format(names=", ".join(names)))
        if closed:
            says.append(NOT_LOOKED_NOTE)
        return {"deleted": False, "dry_run": True, "matches": matches, "note": " ".join(says)}


def remove(s, row, by) -> None:
    """The soft delete itself, under the caller's lock and after its checks: a weigh-in or a measurement keeps the row
    as it stood as a version, every entry moves to its next revision, and deleted_at is set. delete_entry's, and
    a batch undo's (import_undo), so an undone import leaves each entry as a delete would."""
    move_on(s, row, by, "delete")
    row.deleted_at = db.utcnow()
    s.flush()


def entry_lines(row, today, units=None) -> list[str] | None:
    """The delete page's words for a session or a cardio entry, whose one line can run past a page's 25 words a
    sentence: a head, then one line a lift or one a part, the words of entry_words. None for any other kind."""
    if isinstance(row, LiftSession):
        groups: dict[str, list[tuple]] = {}
        for x in sorted(row.sets, key=lambda x: x.id):
            groups.setdefault(x.exercise.name, []).append((x.exercise.name, *lifts.set_row(x)[2:]))
        return [f"Lift session on {formatting.day(row.date, today)}."] + [lifts.sets_text(sets, units)
                                                                         for sets in groups.values()]
    if isinstance(row, CardioEntry):
        head, *rest = cardio.summary_parts(row, today, units)
        return [f"{head}."] + [part[:1].upper() + part[1:] for part in rest]
    return None


def entry_words(row, today, units=None) -> str | None:
    """The entry in one line, in the person's units (R14), for delete_entry: a session, a weigh-in, a cardio entry,
    a routine, the program and what a person said of a day. None for any other kind."""
    if isinstance(row, LiftSession):
        return f"Lift session on {formatting.day(row.date, today)}: {lifts.stored_text(row, units)}."
    if isinstance(row, Weight):
        return body.weigh_in_text(row.kg, row.date, today, units)
    if isinstance(row, CardioEntry):
        return cardio.summary(row, today, units)
    if isinstance(row, Routine):  # routines-and-programs.md C5a: with no lift it places, the name alone
        words = routines.lift_words(json.loads(row.lifts), units=units)
        return f"{row.name}: {words}." if words else f"{row.name}."
    if isinstance(row, Program):  # routines-and-programs.md, the note of 2026-11-23: words before a yes
        return programs.program_words(row, today)
    if isinstance(row, day_facts.Said):
        return f"{formatting.day(row.date, today)}: {day_facts.sentence(row)}"
    if isinstance(row, happened.ROWS):
        return happened.sentence(row, today)
    if isinstance(row, Tally):
        return taken.sentence(row, today)
    if isinstance(row, Thing):
        return tracked.sentence(row)
    if isinstance(row, own_works.MODEL):
        return own_works.sentence(row)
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
    if _model(UNDONE_ALONE, kind) and truthy(undo_edit):
        kinds = _readable()
    model = _model(kinds, kind)
    if model is None:
        return _unknown(kind, kinds)
    with db.session_scope() as s:
        user, row, refused = _opened(s, user_id, by, model, kind, entry_id, revision, deleted=not truthy(undo_edit))
        if refused:
            return refused
        if truthy(undo_edit):
            return _undo_edit(s, user, kind, row, by)
        if row.deleted_at is None:
            return error("not_deleted", "This entry is not deleted, so there is nothing to restore.",
                         ROUTINE_LIVE if kind in ("routine", "program") else
                         "Nothing to do: it is live. read_log shows it on its day. To undo its last edit, send "
                         "undo_edit true.")
        if model is Event:  # its day's total, or the one value its day holds
            return measure.restore(s, row, by, take_place=take_place)
        if kind == "routine" and routines.live_count(s, user_id) >= rules.ROUTINES_MAX:
            return routines.too_many()  # a restore makes a routine live, so the cap counts it (decision 4)
        if (by == "web" or not take_place) and kind in DAY_TAKEN:
            # No page brings a set-aside entry back, so the web's restore never replaces another entry.
            taken = DAY_TAKEN[kind](s, row, row.date, "then restore this one again")
            if taken:
                return taken
        no_way_in = things.no_way_in(s, row)
        if no_way_in:
            return no_way_in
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
        elif kind in OWN_WAY:
            out["note"] = OWN_WAY[kind].back(row)
        return out


def _opened(s, user_id: int, by, model, kind: str, entry_id, revision=None, drawn_at=None, *, deleted=False,
            first=None) -> tuple:
    """The one opening of a delete, a restore and an edit: (user, row, None) to go on, else (None, None, the refusal). The
    lock, then first(user) where the caller has a question of its own to ask the locked account (a delete's switch), the
    write limit, the account's say and the row (_row_for). model None: a change of no one entry, whose row is None."""
    user = lock_user(s, user_id)
    if user is None:
        return None, None, no_account()
    refused = (first(user) if first else None) or check_write_limit(s, user_id)
    if refused:
        return None, None, refused
    row, refused = _row_for(s, user, by, model, kind, entry_id, revision, drawn_at, deleted=deleted)
    return (None, None, refused) if refused else (user, row, None)


def _row_for(s, user: User, by, model, kind: str, entry_id, revision=None, drawn_at=None, *, deleted=False) -> tuple:
    """(the person's entry, None), or (None, the refusal), under the lock: whether the account may write, before
    anything is looked up, then the entry, then whether the caller has it as it stands. deleted: a deleted one too."""
    if not weight._allowed(s, user, by):
        return None, weight._refused()
    if model is None:
        return None, None
    row = owned(s, model, user.id, entry_id, deleted=deleted)
    if row is None:
        return None, not_found(kind)
    stale = fitness_store.stale(row, revision) or entry_changed(row, drawn_at)
    return (None, stale) if stale else (row, None)


def _undo_edit(s, user: User, kind: str, row, by) -> dict:
    """restore_entry with undo_edit, under the lock and after the opening: a live entry goes back to its
    newest kept version, and what it held is kept as a version in turn (why undo). See the module notes."""
    err = check_by(by)
    if err:
        return err
    if kind in OWN_WAY:
        return OWN_WAY[kind].undo(s, row, by)
    user_id, model = user.id, type(row)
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
    no_way_back = things.no_way_back(s, row, values, editor)
    if no_way_back:
        return no_way_back
    if kind == "goal" and row.kind != fitness_store.AMOUNT and values.get("status") == "open" and row.status != "open" \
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


# What a person calls a field whose name is not a word of theirs. A field that is not here is called by its name.
FIELD_WORDS = {"kg": "weight", "kcal": "calories", **food.MACRO_NAMES, "grams": "amount", "exercise": "activity", "minutes": "time",
               "distance_km": "distance", "incline_pct": "incline", "speed_kmh": "speed", "avg_hr": "heart rate",
               "machine_kcal": "the machine's calories"}


def _stored_units(kind: str, changes: dict) -> tuple[dict, dict, list[dict]]:
    """(the changes with each lb or mile field in its stored field, {stored field: (the field, the value as sent) in lb
    or mi}, errors). Each pair is settled as a pair, whatever order its two came in. Both of a pair is invalid_field. A
    null in lb or mi stands for the stored field's: it clears a distance or a speed, and beside a weight, which cannot be
    empty, it is nothing sent."""
    out, sent_in, errors = dict(changes), {}, []
    for stored, other in IN_OTHER_UNITS.get(kind, ()):
        if other not in out:
            continue
        value = out.pop(other)
        if stored in out and (stored in CLEARABLE or (sent(value) and sent(out[stored]))):
            errors.append(rules.both_sent(stored, other))
        elif sent(value):
            out[stored] = rules.converted(value, rules.OTHER_FIELDS[other][1])
            sent_in[stored] = (other, value)
        else:
            out.setdefault(stored, value)
    return out, sent_in, errors


def _label(kind: str) -> str:
    """How a summary of a change of this kind begins."""
    return KIND_LABELS[kind][0].capitalize()


def _shown(field: str, value, row, today, units) -> str:
    """One stored value in an edit summary, through the formatter. A number is said with its unit, in the
    person's setting; a date is the page form (D13); a food's words and those for one of a thing are quoted. Never called on an empty value: the summary says "cleared" or "set to"."""
    if isinstance(row, happened.ROWS):
        return happened.shown_field(field, value, row, today)
    if field == "date":
        return formatting.day(value, today)
    if field == "value":
        return measurements.shown(row.kind, value)
    if field == "state":
        return shapes.shown(row.name, value)
    if field == "count":
        return formatting.amount(value, None)
    if isinstance(value, bool):
        return "yes" if value else "no"
    if field in ("description", "portion", "form"):
        return f"'{quote(value)}'"
    if _quantity(field) and isinstance(value, (int, float)):
        return formatting.show(value, _quantity(field), units=units)
    return str(value)


def _change(field: str, old, new, row, today, units) -> tuple[str, str]:
    """A before and an after, widened together when they would print the same (common.pair)."""
    if field == "value" and isinstance(row, Event):
        return measurements.shown_pair(row.kind, old, new)
    if _quantity(field) and isinstance(old, (int, float)) and isinstance(new, (int, float)):
        return pair(old, new, _quantity(field), units=units)
    return _shown(field, old, row, today, units), _shown(field, new, row, today, units)


# ---------------------------------------------------------------- what a day may hold

# The kinds whose table holds one live row a day (_live_unique): who says that another holds it. A measurement's day is
# judged whole (measure.judged).
DAY_TAKEN = {day_facts.KIND: day_facts.day_taken}


def _no_room(s, row, kind: str, on, values: dict, then: str) -> dict | None:
    """The refusal when a day cannot hold an entry as an edit or an undo would leave it, or None: another live one has
    the day's one place, or the day as it will stand cannot be (Own.fits). values: what the change sets. then: what the
    fix says after "first": an edit can choose another date, an undo can only be sent again."""
    taken = DAY_TAKEN[kind](s, row, on, then) if kind in DAY_TAKEN and on != row.date else None
    return taken or EDITS[type(row)].fits(s, row, on, values, then)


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
    gone: list = made(default_factory=list)  # the sets taken out that had details (details.Set)
    note: str | None = None
    stated: set = made(default_factory=set)  # the numbers of a food that stay for a new amount, as note says
    ends: str | None = None  # a sentence after the summary
    moves: dict = made(default_factory=dict)  # what a new amount of the entry makes of the amounts it holds (amounts.moved)
    plan: amounts.Plan | None = None  # what is written of the amounts it holds
    held_note: str | None = None  # what the note says of the amounts, for an answer of several
    brought: list = made(default_factory=list)  # the things nobody had before it (holding.news)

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
    beside: tuple = ()                                  # (what may be sent with a field and is none itself, the field or fields)
    works: Callable = _nothing                          # (Edit) -> a refusal: what else has to move with what was sent
    confirms: Callable = lambda e: set()                # (Edit) -> the fields a person confirms by sending the value they have
    fits: Callable = _nothing                           # (s, row, on, values, then) -> a refusal: a day can not hold it
    check: Callable = _nothing                          # (Edit) -> a refusal, or a question for the person's yes
    settle: Callable = _nothing                         # (Edit): what else of the entry moves with what changed
    once: Callable = lambda row: ()                     # (row) -> what picks the day's others, for a kind kept once a day
    says: Callable = lambda e: [_said(e, field) for field in e.changed]  # -> a sentence for each thing that changed
    tells: Callable = lambda s, row: {}                 # -> what an answer gives beside the entry
    note: str | None = None
    checks: dict = {}                                   # {field: (Edit, value) -> (new, error)}, before CHECKS' own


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


def _went(e: Edit) -> None:
    """What was said of a set goes with it, so it is named: an undo brings both back."""
    units = users.units_for(e.user)
    told = [(row, details.words({k: v for k, v in row.details.items() if k != lifting.SAME_SET}, units)) for row in e.gone]
    e.ends = " ".join(f"The set of {lifts.set_words(*row[2:6], units)} with {words} was taken out."
                      for row, words in told if words) or None


def _cardio_key(row) -> str:
    """The numbers as a log keys them (logic-audit.md, R5): a speed that equals distance over minutes is taken as
    worked out and left out of the key."""
    numbers = {f: getattr(row, f) for f in cardio.NUMBER_FIELDS}
    if row.speed_kmh is not None and row.speed_kmh == metrics.speed(row.distance_km, row.minutes):
        numbers["speed_kmh"] = None
    return cardio.cardio_key(row.date, row.exercise_id, numbers)


def _speed(e: Edit) -> dict | None:
    """A speed that does not fit its distance and minutes is refused, one that is stored already too: it was said beside
    them. One worked out from them is worked out again."""
    def said(err, values):
        return cardio.in_miles(err, e.sent, values) if e.miles() else err

    values = {f: e.new.get(f, getattr(e.row, f)) for f in ("speed_kmh", "distance_km", "minutes")}
    err = cardio.speed_disagrees(values) if "speed_kmh" in e.new else None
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
    """An estimate is of an activity and its minutes, from body weight when it was made. An edit of either makes a new one,
    and any other leaves it as it is."""
    if not {"exercise", "minutes"} & set(e.changed):
        return
    est = cardio.estimate(e.s, e.user, e.row.exercise, e.row.minutes, e.today)
    e.row.estimated_kcal = est["kcal"] if est else None
    e.row.estimate_weight_kg = est["weight_kg"] if est else None
    e.note = REESTIMATE_NOTE if est else cardio.no_estimate(e.row.exercise)


def _food_key(row) -> str:
    return food.entry_key(row.date, [food.entry_tuple(row)])


def _worked_out(e: Edit) -> bool:
    """Whether the call says that the food numbers it sends were worked out by the assistant: they stay an estimate."""
    return truthy(e.sent.get("estimated"))


def _all_macros(row, new: dict) -> set:
    """The macros the entry holds after the edit, when the edit sends each of them, else none: one mark covers the three,
    so they become the person's own only together, as the page's Confirm sends them."""
    held = {m for m in rules.MACROS if new.get(m, getattr(row, m)) is not None}
    return held if held <= set(new) else set()


def _confirmed(e: Edit) -> set:
    """A stated number makes an estimate the person's, even when it is the number already there (stage-4.md, decision 1:
    "yes, that's right" is the same number, stated). On a saved or USDA entry the same number is no change, so its link,
    servings and grams stay (logic-audit.md, R8). The same number sent as worked out is one the person did not give: it
    goes back to an estimate, and still of its food. USDA's own number is nobody's guess."""
    row, new = e.row, e.new
    if _worked_out(e):
        return {field for field, theirs in (("kcal", not row.estimated and row.source != "usda"), *((m, row.macros_estimated is False)
                for m in rules.MACROS)) if theirs and new.get(field) is not None}
    kcal = {"kcal"} & set(new) if row.estimated else set()
    return kcal | (_all_macros(row, new) if row.macros_estimated is True else set())


def _names(fields, held=()) -> str:
    """The numbers of a food in words. held: the names of what else it holds."""
    return " and ".join([*["kcal"] * ("kcal" in fields), *(food.MACRO_NAMES[m] for m in rules.MACROS if m in fields),
                         *(quote(name) for name in held)])


def _stated(fields, held=()) -> str:
    """That these stay for another amount, as the person stated them."""
    names = _names(fields, held)
    return STATED_NOTE.format(what=names if fields else holding.start(names))


def _amount(e: Edit) -> dict | None:
    """A corrected amount of food: the numbers that are of the amount move with it, and what the person stated stays."""
    row, of, sent_as = e.row, food.amount_of(e.row), [f for f in ("servings", "grams") if e.new.get(f) is not None]
    numbers = {f for f in ("kcal", *rules.MACROS) if f in e.new}
    if sent_as:
        return _new_amount(e, of, sent_as, numbers)
    if e.by == "web" or e.new.get("portion") in (None, row.portion):
        return None
    if of and "kcal" not in numbers:
        return error("invalid_field", f"The portion was sent with no {of[0]}: this entry's numbers are worked out from its "
                                      f"{of[0]}.", f"Send {of[0]} with the new amount, and Spotter works the numbers out.")
    guesses = {f for f in ("kcal",) if row.estimated} | {
        m for m in rules.MACROS if row.macros_estimated and getattr(row, m) is not None}
    held = [(one, thing) for one, thing in holding.held(e.s, row) if one.value is not None]
    sent_too = amounts.answered(e.s, row, e.new.get("holds", []))
    guessed = {thing.name: thing.id in sent_too for one, thing in held if one.source in amounts.ESTIMATED}
    if guesses - numbers or not all(guessed.values()):
        lacks = _names(guesses - numbers, [name for name, came in guessed.items() if not came])
        return error("invalid_field", f"The portion was sent with no new {lacks}: what is stored is an estimate for the old one.",
                     f"Send portion with a new estimate of {_names(guesses, guessed)} for it, and estimated true. Say that it is an "
                     "estimate.")
    stated = {f for f in ("kcal", *rules.MACROS) if getattr(row, f) is not None} - guesses - numbers
    if stated and not of:
        e.note, e.stated = _stated(stated), stated
    e.moves = {one.id: None for one, thing in held if thing.name not in guessed}
    return None


def _new_amount(e: Edit, of: tuple | None, sent_as: list[str], numbers: set) -> dict | None:
    row = e.row
    if of is None:
        return error("invalid_field", f"{sent_as[0]} was sent, and this entry is of no saved or USDA food to work it out from.",
                     "Send portion with the new amount. Where the kcal is an estimate, send a new one with it, and estimated "
                     "true.")
    if numbers or len(sent_as) == 2:
        return error("invalid_field", f"{sent_as[0]} was sent with {_names(numbers) or sent_as[1]}.",
                     f"Send {of[0]} alone: Spotter works out the kcal and the macros.")
    amount, field = e.new[sent_as[0]], of[0]
    if sent_as != [field]:
        saved = e.s.get(SavedFood, row.saved_food_id) if field == "servings" else None
        if saved is None or not saved.grams_per_serving:
            return error("invalid_field", f"{sent_as[0]} was sent, and this entry is kept in {field}.",
                         f"Send {field}. It has {formatting.show(getattr(row, field), field)} now.")
        amount, err = rules.bounded("servings", e.new.pop(sent_as[0]) / saved.grams_per_serving)
        if err:
            return err
        e.new[field] = amount
        e.old[field] = getattr(row, field)
    if amount == getattr(row, field):
        return None
    values, stays, errors = food.reworked(e.s, row, amount)
    e.moves, err = amounts.moved(e.s, row, getattr(row, field), amount, not food.by_its_food(e.s, row))
    errors += [err] if err else []
    if errors:
        return rules.combine(errors)
    if row.portion is not None and "portion" not in e.new:  # the words for the amount before are not true of this one
        values["portion"] = None
    e.old |= {f: _held(row, f) for f in values}
    e.new |= values
    e.worked_out = set(values)
    if stays:
        e.note, e.stated = _stated(stays), set(stays)
    return None


def _marks(e: Edit) -> None:
    """Whose number a food's kcal and macros are, once one is edited."""
    row, notes, guess = e.row, [e.note], _worked_out(e)
    if "kcal" in e.changed and "kcal" not in e.worked_out:  # the person's number, unless the call says it was worked out
        row.estimated = guess
        if e.new["kcal"] != e.old["kcal"] or row.source in ("you_said", "claude_estimate"):  # a food's own is still the food's
            row.source = "claude_estimate" if guess else "you_said"
            row.saved_food_id = row.servings = row.usda_fdc_id = row.grams = None
        notes.append(ESTIMATE_NOTE if guess else KCAL_NOTE)
    if set(rules.MACROS) & (set(e.changed) - e.worked_out):
        if all(getattr(row, m) is None for m in rules.MACROS):
            row.macros_estimated = None
        elif guess:
            row.macros_estimated = True
        elif _all_macros(row, e.new):  # every macro held was sent: the person's own grams
            row.macros_estimated = False
        if row.macros_estimated is False:
            notes.append(MACROS_NOTE)
    e.note = " ".join(filter(None, notes)) or None
    if "kcal" in e.changed and {"grams", "servings", "portion"} & set(e.changed):  # what the new amount makes of its day
        e.s.flush()
        day = food.day_numbers(e.user, *food._day_rows(e.s, e.user.id, row.date), targets.held(e.s, e.user, e.today).on(row.date))
        e.ends = food.day_text(day).strip()


def _food_said(e: Edit) -> list[str]:
    """A food in a person's words: for a new amount, what it was of and what that makes it, then each other field that changed."""
    def grams(field) -> str:
        return f"{formatting.show(e.new[field], 'grams')} of {food.MACRO_NAMES[field]}"

    def amount(values) -> str:
        if "grams" in e.changed:
            return formatting.show(values["grams"], "grams")
        n = formatting.show(values["servings"], "servings")
        return f"{n} serving{'' if n == '1' else 's'}"

    says, rest = [], list(e.changed)
    if e.worked_out & set(e.changed):
        was = amount(e.old) + (f" and {formatting.show(e.old['kcal'], 'kcal')}" if "kcal" in e.changed else "")
        makes = [*([formatting.show(e.new["kcal"], "kcal")] if "kcal" in e.changed else []),
                 *(grams(m) for m in rules.MACROS if m in e.worked_out & set(e.changed) and e.new[m] is not None)]
        if makes:
            says = [f"It was {was}", f"{amount(e.new)} makes it {lifts._joined(makes)}"]
            rest = [f for f in rest if f not in e.worked_out | {"grams", "servings"}]
    return [*says, *(_said(e, field) for field in rest)]


def _day_said(e: Edit) -> None:
    """What the person now says of the day answers the question about it, and what the day's record says otherwise ends
    the summary."""
    if "state" in e.changed:
        day_facts._answers(e.s, e.user.id, e.row.name)
    e.ends = day_facts._clash_of(e.s, e.user.id, e.row, e.today)


def _planned(e: Edit) -> dict | None:
    """What was sent of the amounts, as the entry will hold them. No check that refuses comes after it but a day's, and that is
    before anything is set: the things it names are made here."""
    if "holds" not in e.new and not e.moves:
        return None
    told, had = e.new.get("holds", []), holding.before(e.s, e.user.id)
    count, err = food.measured(e.row, told, e.new) if isinstance(e.row, FoodEntry) else (e.new.get("count"), None)
    e.plan, err = (None, err) if err else amounts.planned(e.s, e.row, told, count=count, moves=e.moves)
    if err:
        return err
    e.old.setdefault("holds", _held(e.row, "holds"))
    e.new["holds"] = holding.after(e.s, e.row, e.plan) if e.plan.new else e.old["holds"]
    news, e.brought = holding.news(e.s, e.user.id, had)
    stated = list(dict.fromkeys(holding.read_as(e.s, e.s.get(Thing, one.thing_id)).name for one in e.plan.stated))
    if stated:
        e.note = None
    e.held_note = holding.said(_stated(e.stated, stated) if stated else "", holding.stays(e.s, e.plan.wrote.kept),
                               holding.left_out(e.row, told, e.plan.wrote.elsewhere), news).get("note")
    e.note = holding.said(e.note, e.held_note).get("note")
    return None


def _of_food(e: Edit) -> dict | None:
    return _amount(e) or _planned(e)


def _of_taken(e: Edit) -> dict | None:
    """What it holds goes by the count."""
    if e.new.get("count", e.row.value) != e.row.value:
        e.moves, err = amounts.moved(e.s, e.row, e.row.value, e.new["count"], True)
        if err:
            return err
    return _planned(e)


# Every table an entry is edited in. The key a food is logged under is its whole set's (of_set): an edit that leaves what
# the food is, such as its notes or portion, leaves the key too, so the same set sent again is still found.
EDITS = {
    LiftSession: Own("sessions", _session_key, check=_sets_wait, settle=_went, note=SESSION_NOTE),
    CardioEntry: Own("cardio sessions", _cardio_key, check=_speed, settle=_estimated),
    FoodEntry: Own("meals", _food_key, of_set=_food_key, beside=(("estimated", ("kcal", *rules.MACROS)), ("per", "holds")),
                   works=_of_food, confirms=_confirmed, says=_food_said, settle=_marks),
    Weight: Own("weigh-ins", lambda row: body.weigh_in_key(row.date, row.kg), check=weight.waits, settle=weight.note_sent),
    Event: Own("measurements", lambda row: measure.key(row.date, row.kind, row.value, row.mode, row.occurred_at),
               beside=(("unit", "value"),), once=measure.once, fits=measure.fits, settle=measure.note_sent, tells=measure.told),
    Climb: Own("climbs", context_activity.climb_key),
    day_facts.Said: Own("days", lambda row: day_facts._key(row.date, row.name, row.word), settle=_day_said,
                         once=lambda row: (day_facts.Said.name == row.name, day_facts.Said.on_date == row.date)),
    **{happened.MODELS[shape]: Own(happened.NOUNS[shape], happened.key, beside=row.beside, check=row.check, settle=row.settle,
                                   checks=row.checks) for shape, row in happened.CHANGES.items()},
    Tally: Own("entries", taken.key_of, beside=(("per", "holds"),), works=_of_taken),
}


# ---------------------------------------------------------------- a field's check, the same as logging's

def _sets(e: Edit, value) -> tuple:
    by_name = {x.name: x for x in exercises(e.s, "lift", e.row.user_id)}
    _, checked, err = rules.check_session(None, value, list(by_name), e.today)
    said, errors = _said_of_sets(value)
    if err or errors:
        return None, rules.combine([*(err["errors"] if err else []), *errors])
    had, sent_sets = e.old["sets"], lifts.number_sets(checked, by_name)
    kept = details.carried([(row[0], n, *row[2:6], set_said(row)) for row, n in zip(had, lifts.set_numbers(had))],
                           [(row[0], raw.get("set_number"), *row[2:], of) for row, raw, of in zip(sent_sets, value, said)])
    kept = kept._replace(details=lifts.still_whole(had, sent_sets, kept, said))
    e.gone = kept.gone
    new = lifts.number_sets([{**x, "details": of} for x, of in zip(checked, kept.details)], by_name)
    same = [(lift, *of) for lift, _, *of in new] == [(lift, *of) for lift, _, *of in had]
    return (had if same else new), None  # the same sets in the same order: a gap in their numbers is no change


def _said_of_sets(rows) -> tuple[list[dict], list[dict]]:
    """(what each set of an edit's list says beside its numbers, None in it for what it clears, errors)."""
    rows = [row if isinstance(row, dict) else {} for row in rows[:rules.SESSION_SETS[1]]] if isinstance(rows, list) else []
    found = [details.check("set", row.get("details"), where=f"Set {n}") for n, row in enumerate(rows, 1)]
    return [said for said, _ in found], [one for _, err in found if err for one in err.get("errors", [err])]


def _set_details(e: Edit, value) -> tuple:
    """The session's sets with what the edit says of those it names, by lift and number as Spotter's answers give them.
    Every other set, and every number, stays."""
    if "sets" in e.sent:
        return None, error("invalid_field", "sets and set_details were both sent.",
                           "Send what was said of a set in its row of sets, or send set_details alone.")
    if not isinstance(value, list) or not 1 <= len(value) <= rules.SESSION_SETS[1]:
        return None, error("invalid_field", f"set_details is not a list of 1 to {rules.SESSION_SETS[1]} sets.",
                           "Send a row for each set: exercise, set_number, and what was said of it.")
    own_lifts(e.s, e.row.user_id)  # the person's own names, for find_exercise
    by_name = {x.exercise.name: x.exercise_id for x in e.row.sets}  # a word is of the session's own lifts
    by_key = {rules.name_key(name): name for name in by_name}  # by its very name, one hidden since it was logged too
    had = e.old["set_details"]
    rows, errors, named = dict(enumerate(had)), [], set()
    places: dict[tuple, int] = {}  # a set by its lift and number: its first row. What is said of a set is said of that
    for place, (row, n) in enumerate(zip(had, lifts.set_numbers(had))):
        places.setdefault((row[0], n), place)
    for n, sent_row in enumerate(value, 1):
        sent_row, where = sent_row if isinstance(sent_row, dict) else {}, f"set_details row {n}"
        lift, number = (sent_row.get(field) for field in lifts.WHICH_SET)
        said = {k: v for k, v in sent_row.items() if k not in lifts.WHICH_SET}  # by their names, or as one dict, details
        name, _, candidates = rules.find_exercise(lift, list(by_name))
        name = by_key.get(rules.name_key(lift)) or name or (candidates[0] if len(candidates) == 1 else None)
        which = places.get((by_name.get(name), number)) if type(number) is int else None
        if which is None:
            errors.append(error("invalid_set_reference", f"{where}: the session has no {quote(lift)} set {quote(number)}.",
                                "Send exercise and set_number as the session's sets give them."))
            continue
        if which in named:
            errors.append(error("invalid_field", f"{where}: {name} set {number} is in two rows.", "Send one row a set."))
            continue
        named.add(which)
        found, err = details.check("set", said["details"] if set(said) == {"details"} else said, where=where)
        errors += err.get("errors", [err]) if err else []
        rows[which] = lifts.with_said(rows[which], found)
    return (None, rules.combine(errors)) if errors else (lifts.begun(rows.values()), None)


def _details(e: Edit, value) -> tuple:
    """The details the entry will have: those it has, with each name sent replaced, or cleared by a null."""
    kind = fitness_store.kind_of(e.row)
    found, err = details.check(kind, value, _beside(e, kind))
    return (None, err) if err else (details.load(details.dump({**e.old["details"], **found})), None)


def _beside(e: Edit, kind: str) -> dict:
    """The numbers of the entry as it will stand that a detail of its kind can not pass (Detail.at_most)."""
    return {name: e.new.get(name, getattr(e.row, name)) for name in {x.at_most for x in shapes.details_of(kind)} - {""}}


def _still_fits(e: Edit, kind: str) -> dict | None:
    """The refusal when a number the edit moves leaves a detail the entry keeps past it: a time moving over the minutes."""
    if not set(e.changed) & set(_beside(e, kind)):
        return None
    kept = e.new.get("details", details.load(e.row.details))
    _, err = details.check(kind, {x.name: kept[x.name] for x in shapes.details_of(kind) if x.at_most and x.name in kept},
                           _beside(e, kind))
    return rules.combine([{**one, "fix": f"{one['fix']} In details of the same edit, or null there to clear it."}
                          for one in err.get("errors", [err])]) if err else None


def _holds(e: Edit, value) -> tuple:
    told, errors = amounts.sent(value, e.sent.get("per"))
    return (None, rules.combine(errors)) if errors else (told, None)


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
    "set_details": _set_details,
    "details": _details,
    "kg": lambda e, value: body.stored_kg(value),
    "value": lambda e, value: measure.changed_value(e.row, e.sent),
    "meal": lambda e, value: rules.match_meal(value),
    "description": lambda e, value: rules.required_text(value, "description"),
    "exercise": lambda e, value: cardio.match_cardio(e.s, value, e.row.user_id),
    "portion": lambda e, value: rules.portion(value),  # as a log reads it: no portion clears it (logic-audit.md, R6)
    **{name: lambda e, value, check=check: check(value) for name, check in context_activity.CLIMB_CHECKS.items()},
    "state": _state,
    "form": lambda e, value: things.line(value, "form") if sent(value) else (None, None),
    "holds": _holds,
    "count": lambda e, value: amounts.number(value, "count"),
}


def _number(field: str, value) -> tuple:
    """Every other field's check: a number in its range, or nothing for one that can be cleared."""
    return (None, None) if field in CLEARABLE and not sent(value) else rules.bounded(field, value)


def _held(row, field: str):
    """The value an entry has for a field, as its check gives a new one."""
    if field in ("sets", "set_details"):
        return lifts.set_rows(row)
    if field == "details":
        return details.load(row.details)
    if field == "holds":
        return holding.of(object_session(row), row)
    return int(row.kcal) if field == "kcal" else getattr(row, COLUMN.get(field, field))


COLUMN = {"state": "word", "form": "word", "count": "value"}  # the fields whose column has another name


def _note(kind):
    """memory.py when kind is context, else None."""
    from app.services import memory
    return memory if memory.is_context(kind) else None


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
    if _model(_deletable(), kind) not in EDITS and _model(OWN_WAY, kind) is None:
        return error("unknown_kind", f"'{quote(kind)}' is not a kind of entry that can be edited.",
                     f"Use one of: {', '.join(EDITABLE)}.")
    return None


# A change over chat sent with no revision (Stage 8, pick 5): the refusal's own words.
REVISION_ASKED = ("missing_field", "revision is missing: a change over chat needs the entry's revision.",
                  "Nothing was changed. entry is the entry as it stands: send the same call again with this revision.")


def revision_asked(user_id: int, function: str, kind, entry_id, *, undo_edit=False, may_delete=None) -> dict:
    """edit_entry, delete_entry or restore_entry through an assistant with no revision (mcp_server's
    revision_needed). Nothing is written. The answer is missing_field with field revision, and the entry as it stands
    (kind, id, entry) with its revision, so the next call can carry it.

    It is reached through the same checks as the call itself, in its order, before anything of the entry is shown:
    the MCP wrapper's (a note's choices, the delete switch, the write limit, under weight.atomic's lock), then the
    call's own opening, by _as_it_stands, the delete switch again on the locked row among it. Never by the call itself: a
    delete of what goes at once would be done. A refusal on the way is answered as the
    call answers it: not_allowed, the same not_found for another account's id as for an unknown one, and for a note
    the one memory.not_allowed() unless keep and share are both on."""
    found = _as_it_stands(user_id, function, kind, entry_id, truthy(undo_edit), may_delete)
    if "error" in found or "errors" in found:
        return found
    return {**error(*REVISION_ASKED, field="revision"), "kind": found["kind"], "id": found["id"],
            "entry": found["entry"], "revision": found["entry"]["revision"]}


# A change sent with an old revision: what it answers beside the entry as it stands (as_it_stands). An undo is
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
    """The opening of edit_entry, restore_entry or delete_entry, run as the call runs it up to the lookup and no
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
        kinds = _readable()
    elif _model(UNDONE_ALONE, kind) and undo:
        kinds = _readable()
    model = _model(kinds, kind)
    if model is None:
        return _unknown(kind, kinds)
    with db.session_scope() as s:
        may = (lambda user: may_delete(user.claude_can)) if function == "delete_entry" and may_delete is not None else None
        _, row, refused = _opened(s, user_id, "claude", model, kind, entry_id, deleted=deleted, first=may)
        return refused or {"kind": kind, "id": row.id, "entry": entry_dict(row)}


def edit_entry(user_id: int, kind: str, entry_id, changes: dict | None, by: str, drawn_at=None, approved=False) -> dict:
    """Change one entry in place. changes holds only the fields to change:
    lift_session {date?, notes?, sets?, set_details?}, bodyweight {date?, kg?}, measurement {date?, value?}, notes for
    every kind and details for a session, a cardio entry and a climb (editable): null or a blank clears a note, a call
    without it leaves it.
    kind label takes no id: {label, from, to} changes one word of a label in every entry that has it (_change_word).
    sets, when given, replace the whole set list, numbered per exercise in the order given. Each keeps the details of the
    set it was. set_details, sent without sets, changes what was said of the sets it names. See the module notes.

    Returns {kind, id, changed [fields whose stored value differs], before, after, summary,
    links {day}[, note][, new_words]} or {error, message, fix}. new_words: the end of the summary, which names the words
    the person held before a label's new one (labels.new_words), for an answer of several. The same values again are a
    success with changed []. A goal is edited with set_goal. drawn_at, from a web form only: the entry's updated_at as
    its page drew it. An entry that changed since is entry_changed. An assistant's edit with a set far above everything
    lifted is held whole for the person's yes (slips), which makes it with approved.
    """
    if (note := _note(kind)) is not None:
        return note.edit(user_id, entry_id, changes, by)
    if kind == labels.KIND:
        return _change_word(user_id, changes, by)
    kind = table_word(kind)
    refused = _not_editable(kind)
    if refused is not None:
        return refused
    changes, err = check_data(changes)
    own_way = _model(OWN_WAY, kind)
    err = err or check_by(by) or (own_way.misread(changes) if own_way else _misread(kind, changes))
    if err:
        return err
    with db.session_scope() as s:
        user, row, refused = _opened(s, user_id, by, _readable()[kind], kind, entry_id, changes.get("revision"), drawn_at)
        if own_way and not refused:
            return own_way.edit(s, user, row, changes, by)
        return refused or _edit(s, user, kind, row, changes, by, approved)


CHANGED_AT_ONCE = 500  # the entries one statement of _change_word reads or writes


def _change_word(user_id: int, changes: dict | None, by: str) -> dict:
    """edit_entry with kind label: every live entry of the person that holds one word of a label gets the new one, each with
    its version and its next revision, CHANGED_AT_ONCE of them in as many statements as one. So does every set that waits
    for a yes. Nothing else of any of them moves. All of them or none. The answer is that of a call of items with the one
    change in it, since no one entry is its own: {results [{item, kind, changed, summary}], summary}."""
    changes, err = check_data(changes)
    err = err or check_by(by)
    change, err = (None, err) if err else labels.asked(changes)
    if err:
        return err
    with db.session_scope() as s:
        user, _, refused = _opened(s, user_id, by, None, labels.KIND, None)
        if refused:
            return refused
        held, refused = labels.holding(s, user_id, change)
        if refused:
            return refused
        changed = 0
        for kind, ids in held.items():
            model = _deletable()[kind]
            for at in range(0, len(ids), CHANGED_AT_ONCE):
                query = select(model).where(model.user_id == user_id, model.id.in_(ids[at:at + CHANGED_AT_ONCE]))
                query = query.options(selectinload(LiftSession.sets)) if model is LiftSession else query
                rows = [(row, now) for row in s.scalars(query.order_by(model.id)) if (now := labels.changed(row, change))]
                keep_versions(s, [row for row, _ in rows], by)  # each as it stands, before it changes
                for one, text in (kept for _, now in rows for kept in now):
                    one.details = text
                s.flush()
                changed += len(rows)
        slips.rename(s, user_id, change)
    summary = (f"{change.row.label} changed from {change.was} to {change.now} in {formatting.show(changed, 'count')} "
               f"{'entry' if changed == 1 else 'entries'}." if changed else
               f"{change.row.label}: nothing changed. Each entry that has {change.now} has it so already.")
    return {"results": [{"item": 0, "kind": labels.KIND, "changed": bool(changed), "summary": summary}], "summary": summary}


def approved_edit(s, user: User, kind: str, entry_id, changes: dict, by: str) -> dict:
    """An edit the person has said yes to (weight.resolve), in the yes's own transaction and after its write limit."""
    refused = _misread(kind, changes)
    if refused:
        return refused
    row, refused = _row_for(s, user, by, _deletable()[kind], kind, entry_id, changes.get("revision"))
    return refused or _edit(s, user, kind, row, changes, by, approved=True)


def _asked(changes: dict) -> dict:
    """What an edit changes, without the revision sent beside it."""
    return {k: v for k, v in changes.items() if k != "revision"}


def _misread(kind: str, changes: dict) -> dict | None:
    """What is wrong with an edit before its entry is looked at: a number sent in two units, no field at all, fields the
    kind does not have, or one sent without the field it goes with, each named."""
    stored, _, errors = _stored_units(kind, _asked(changes))
    if errors:
        return rules.combine(errors)
    fields, beside = editable(kind), dict(EDITS[_deletable()[kind]].beside)
    noun = _label(kind).lower()
    unknown = [error("invalid_field", f"'{quote(f)}' cannot be edited on a {noun}.",
                     f"A {noun} can change: {', '.join(fields)}.") for f in stored if f not in (*fields, *beside)]
    if not unknown and not set(stored) & set(fields) and not any(sent(stored.get(f)) for f in beside):
        return error("nothing_to_change", "No field to change was given.", f"Give one or more of: {', '.join(fields)}.")
    goes_with = {f: of if isinstance(of, tuple) else (of,) for f, of in beside.items()}
    alone = [error("invalid_field", f"{f} was sent with no {of[0]}.", f"Send {f} with {of[0]}, or leave it out.")
             for f, of in goes_with.items() if sent(stored.get(f)) and not set(of) & set(stored)]
    return rules.combine(unknown + alone)


def _edit(s, user: User, kind: str, row, changes: dict, by: str, approved=False) -> dict:
    """The one edit, of every kind: after _misread and the opening. What a kind has of its own is its row in EDITS and
    its fields' checks. Nothing of the entry is set until every check has passed."""
    asked = _asked(changes)
    stored, sent_in, _ = _stored_units(kind, asked)
    own, fields = EDITS[type(row)], editable(kind)
    held = {f: _held(row, f) for f in fields if f in stored}
    e = Edit(s, user, by, row, users.today_for(user), asked, approved, old=held)
    before, errors = entry_dict(row), []
    for field, value in ((f, stored[f]) for f in fields if f in stored):
        check = own.checks.get(field) or CHECKS.get(field)
        e.new[field], err = check(e, value) if check else _number(field, value)
        if err and field in sent_in:
            other, raw = sent_in[field]
            limits, quantity, word = OTHER_RANGES[other]
            err = rules.in_unit(err, other, raw, limits, quantity, word=word)
        if err:
            errors += err.get("errors", [err])
    if errors:
        return rules.combine(errors)
    if refused := own.works(e):
        return refused
    confirmed = own.confirms(e)
    e.changed = [f for f in fields if f in e.new and (e.new[f] != e.old[f] or f in confirmed)]
    out = {"kind": kind, "id": row.id, "changed": e.changed, "before": before, "after": before}
    if not e.changed:
        summary = f"{_label(kind)}: nothing changed. Every value given is already stored."
    else:
        # the time of day was of the day it left
        times = {"occurred_at": None, "original_time": None, "zone": user.time_zone} if "date" in e.changed else {}
        refused = _no_room(s, row, kind, e.new.get("date", row.date), {**e.new, **times}, "or choose another date")
        refused = refused or _still_fits(e, kind) or own.check(e)
        if refused:
            return refused
        parts, was = own.says(e), own.of_set(row)
        new = labels.new_words(s, user.id, _all_said(e, e.new), _all_said(e, e.old))
        # Every check has passed and something changes: the row as it stands is kept.
        keep_version(s, row, by, of_amounts="holds" in e.changed)
        _set(e, times)
        own.settle(e)
        s.flush()
        # The key it is found by when it is logged again. One an import wrote keeps the key it came under, which
        # app.services.imports reads on every re-run, and one that is still what it was in its set keeps the set's.
        if row.logged_by != IMPORTED and (was is None or own.of_set(row) != was):
            row.dedupe_key = own.key(row)
        s.flush()
        out["after"] = entry_dict(row) | ({"new": e.brought} if e.brought else {})
        summary = " ".join(filter(None, (f"{_label(kind)} changed: {'. '.join(parts)}.", e.ends, new)))
        out |= {"new_words": new} if new else {}
    out |= {"summary": summary, "links": {"day": links.page("day", date=row.date)}, **own.tells(s, row)}
    if note := e.note or own.note:
        out["note"] = note
    if e.held_note:
        out["held_note"] = e.held_note
    return with_units_note(out, user, e.pounds(), e.miles())


def _all_said(e: Edit, values: dict) -> list[dict]:
    """What is said beside the numbers in values, e.old or e.new: of the whole and of each set, where the edit changes it."""
    return [*([values["details"]] if "details" in e.changed else []),
            *(set_said(row) for field in ("sets", "set_details") if field in e.changed for row in values[field])]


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
        elif field == "set_details":  # in their place: no number of a set moves
            for x, now in zip(sorted(row.sets, key=lambda x: x.id), e.new[field], strict=True):
                x.details = details.dump(set_said(now))
        elif field == "details":
            row.details = details.dump(e.new[field])
        elif field == "holds":
            replace_amounts(e.s, row, e.plan.gone, e.plan.new)
        elif field == "exercise":
            row.exercise_id, row.exercise = e.new["exercise"].id, e.new["exercise"]
        else:
            setattr(row, COLUMN.get(field, field), e.new[field])


_FROM = {"speed_kmh": ("distance", "distance and minutes")}  # what a worked-out field goes with, and is worked out from


def _said(e: Edit, field: str) -> str:
    """One changed field in the summary's words: what it was and what it is."""
    old, new, units = e.old[field], e.new[field], users.units_for(e.user)
    if field in ("sets", "set_details"):
        name_of = dict(e.s.execute(select(Exercise.id, Exercise.name).where(  # a retired lift too
            or_(Exercise.user_id.is_(None), Exercise.user_id == e.row.user_id))).all())

        def written(rows):  # "Back Squat 3 × 5 @ 60 kg", cut to a sane length
            return quote(lifts.sets_text([(name_of.get(x[0], "?"), *x[2:]) for x in rows], units))

        if field == "sets":
            return f"sets from {written(old)} to {written(new)}"
        return ". ".join(_said_now(f"{name_of.get(now[0], '?')} set {n}", set_said(was), set_said(now), units)
                         for was, now, n in zip(old, new, lifts.set_numbers(old)) if was != now)
    if field == "details":
        return _said_now("details", old, new, units)
    if field == "notes":
        return "notes changed"
    if field == "holds":
        return holding.moved(old, new)
    if field == "exercise":
        return f"{FIELD_WORDS[field]} from {old.name} to {new.name}"
    shown = lambda v: _shown(field, v, e.row, e.today, units)  # noqa: E731
    name, worked_out = FIELD_WORDS.get(field, field), field in e.worked_out
    if new is None:  # a cleared value, in words: never "none", never Python's None
        return f"{name} {shown(old)} cleared" + (f" with the {_FROM.get(field, ('old amount',))[0]}" if worked_out else "")
    how = f", worked out from {_FROM.get(field, ('', 'the new amount'))[1]}" if worked_out else ""
    if old is None:  # an empty field filled
        return f"{name} set to {shown(new)}{how}"
    if old == new and not worked_out:
        return f"{name} {shown(new)} {'an estimate again' if _worked_out(e) else 'confirmed by the person'}"
    was, now = _change(field, old, new, e.row, e.today, units)
    return f"{name} from {was} to {now}{how}"


def _said_now(what: str, old: dict, new: dict, units) -> str:
    """What was said of a set or of the whole, before and after, in words."""
    was, now = (quote(details.words(said, units)) for said in (old, new))
    return f"{what} from {was} to {now}" if old and new else f"{what} set to {now}" if new else f"{what} {was} cleared"


def _cardio_speed(row: CardioEntry, new: dict, changed: list) -> tuple[dict, dict | None]:
    """The speed after an edit of distance or minutes. A worked-out speed is worked out again; a speed
    the person gave stays theirs only while it still fits the new distance and minutes (within 20%);
    speed_kmh sent as null is worked out from them. new: what was sent, whether it changes the entry or not."""
    distance = new["distance_km"] if "distance_km" in changed else row.distance_km
    minutes = new["minutes"] if "minutes" in changed else row.minutes
    if "speed_kmh" in new:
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
                             f"{cardio.ran(distance, minutes)} is {formatting.show(worked, 'speed')}. The speed you "
                             f"gave, {formatting.field(row.speed_kmh, 'speed')}, no longer fits.",
                             "Send speed_kmh too, or speed_kmh as null to have it worked out from distance and "
                             "minutes.")
        return {}, None
    values, err = cardio.with_speed({"distance_km": distance, "minutes": minutes, "speed_kmh": None})
    if err:
        return {}, err
    return ({"speed_kmh": values["speed_kmh"]} if values["speed_kmh"] != row.speed_kmh else {}), None
