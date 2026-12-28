"""Private notes (Stage 7, "memory"): what the person asked Spotter to keep so that advice fits them, such as "trains
at home, dumbbells only" or "left shoulder sore". A note is never a number: weight, measurements, goals and workouts
stay in their own tables.

Two choices, set on Settings only (set_choices), and kept in memory_choice with their revision: keep and share. With
no row, both are off. Every reader of the choices takes them from choices().
- Keep off: every note call through the assistant answers not_allowed(), one fixed refusal, whatever existed before.
  Turning keep off saves and sends nothing more, turns share off and erases nothing: the person's page still shows every
  note, and with keep on again they go along again. Erasing them all is the person's own act, on that page (erase_all).
  Every change of the choices scrubs the answers kept for the person's write keys (weight.invalidate), so a retry after it
  answers already_done whatever it sends.
- Keep on, share off: a save through the assistant writes a new note and answers saved_privately(), the same bytes
  whatever is stored, on a retry, and with 0 or 5 notes: no id, revision, count or duplicate flag. A keyed retry
  answers the same whatever text it sends (weight.atomic, private_save). Every other note call through the
  assistant answers not_allowed().
- Keep and share on: a save answers the note with its id and revision; edit, delete and restore send the revision the
  last answer gave (stale_revision otherwise) and keep the note as it stood in memory_revision (10 versions, 90 days,
  as common.keep_version keeps an entry's). A save never overwrites.

The gate (gate, gate_for) runs before a write's kept answer is looked up (weight.atomic), and before a bad key, a
delete the account does not allow or a limit is answered (mcp_server.Wrapper), so an old key never answers
already_done where the refusal is due and a refusal is always the same bytes. Note text is data: it is only ever in
a note's text field, in the Markdown view asked for, and in quotes in the answer to a save, which names what the person said
before about the same thing. Never in a description, a guide or an error.

A note is what the person said, what it is about and how long it holds (contract notebook). about is a list of names
(subjects.py). lasts is until changed, until day or passing, as it was said, and end() is the one place that says the last day
a note goes along: its last day, the last of LOOSE_DAYS for a passing one, an aim's own day. After it a note is no longer live,
and is still found by what it is about, by words, by days and in history.

relevant() is the assistant's read. A note is found by what it is about (subjects.meets), never by its wording but in the
search asked for by name (filters.query). subjects_of is what it is about; a limit's about also holds the figures it keeps
quiet (subjects.unsaid; contract one-read, E), sent and shown as unsaid, and those are no subject of it. unsaid() is every one
that holds on a day, for whoever puts something beside what was asked for. Limits first, then aims, what they are trying, facts and the notes with no kind;
newest effective_on first; ties by id. Pages go by BUDGET bytes, never by count, and a note is whole or not sent. The cursor
is bound to the account, the filters, the authority and every note's revision.

exercise, subject and body_region, the fields a note had before 0040, and until are still read where they are sent, into about
and lasts. As a filter, exercise and subject also bring the general notes they brought before (_fits). What a kept version held
before 0040 is read by notebook_v1.fold."""

import base64
import hashlib
import hmac
import json
import logging
import unicodedata
from contextlib import nullcontext
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete as erase, select, update

from app import db, exercises, reading, rules, users
from app.memory_store import MemoryChoice, MemoryNote, PersonOrder, revisions
from app.models import ConsentEvent, User
from app.services import common, consent, subjects
from migrations.notebook_v1 import GENERAL, KIND_NOW, KINDS, SUBJECT_NOW, fold, names, written

log_ = logging.getLogger("spotter.memory")

TEXT_MAX = 1024
BUDGET = 30_000  # bytes of notes one read sends
LOOSE_DAYS = 14  # the owner's starting cap, to be set from a trial with a real assistant
QUERY_MAX = 200
SAID_BEFORE = 5  # the most earlier notes the answer to a save names
ORDER = {"limit": 0, "aim": 1, "trying": 2, "fact": 3}  # read by _order: a note with no kind is last
LIFT_SUBJECTS = [SUBJECT_NOW[word] for word in ("training", "body", "aims")]  # what a read of one lift takes beside it
ENDS = {"resolved": ("limit", "trying", "fact", None), "done": ("aim", "trying"), "cancelled": ("aim", "trying")}
# How long a note holds, as it is sent and stored: one of these two, or its last day (stored as DAY, with until).
CHANGED, PASSING, DAY = "until changed", "passing", "until day"
HOLDS = f"{CHANGED}, {PASSING}, or its last day as YYYY-MM-DD"
SAVE_FIELDS = ("text", "about", "lasts", "kind", "unsaid", "date", "supersedes", "allow_repeat")
EDIT_FIELDS = ("text", "about", "lasts", "note_kind", "unsaid", "date", "state")
FILTERS = ("about", "on", "history", "query")
# The fields a note had before 0040, each with the names of an about that it stands for. Read wherever they are sent.
OF_BEFORE = {"exercise": lambda name: name.startswith(("lift:", "family:")), "body_region": lambda name: name.startswith("part:"),
             "subject": lambda name: name in SUBJECT_NOW.values() or name == GENERAL}
STILL_READ = (*OF_BEFORE, "until", "for_date")  # for_date: an aim's own day
LOG_TOP = ("kind", "details", "date", "allow_repeat", "key", "parts", "notes")


# ---------------------------------------------------------------- the fixed answers

def not_allowed() -> dict:
    """The one refusal of a note call the choices do not allow: the same words whatever is stored."""
    return rules.error("not_allowed", "This account does not let Claude do this with notes.",
                       "Only the person can change this, on Settings.")


def saved_privately() -> dict:
    """A save's answer with keep on and share off: the same bytes whatever is stored."""
    return {"saved": True, "message": "Saved. The note is private: only the person sees it, on Settings."}


def _not_found() -> dict:
    return rules.error("not_found", "No note with that id.",
                       "Check the id and the kind: use an id from get_data with area context.")


def _stale_cursor() -> dict:
    return rules.error("stale_cursor", "The notes or the choices changed since that page, or the cursor is not "
                                       "this read's.", "Read again without cursor, from the first page.")


def _stale() -> dict:
    return rules.error("stale_revision", "This note changed.", "Read it again with get_data before making a change.")


def _no_revision() -> dict:
    return rules.error("missing_field", "A change of a note needs its revision.",
                       "Send the revision get_data or the last answer gave.", field="revision")


# ---------------------------------------------------------------- the choices

def choices(s, user_id: int) -> dict:
    """The two choices as every reader takes them: {keep, share, revision}; share counts only with keep. Until the person
    chooses on Settings there is no row, and the boxes they ticked say it (consent.notes). One read."""
    rows = s.execute(select(MemoryChoice, ConsentEvent).select_from(User)
                     .outerjoin(MemoryChoice, MemoryChoice.user_id == User.id)
                     .outerjoin(ConsentEvent, ConsentEvent.user_id == User.id)
                     .where(User.id == user_id).order_by(ConsentEvent.id).execution_options(populate_existing=True)).all()
    row = rows[0][0] if rows else None
    if row is None:
        return {**consent.notes([event for _, event in rows if event is not None]), "revision": 0}
    return {"keep": bool(row.keep), "share": bool(row.keep and row.share), "revision": row.revision}


def choice_key(s, user_id: int) -> list:
    """The choices as weight._authority carries them."""
    found = choices(s, user_id)
    return [found["keep"], found["share"], found["revision"]]


def set_choices(user_id: int, *, keep, share, revision) -> dict:
    """Settings' one write of the two choices, by the person. revision: the choices' revision the form was drawn
    with (0 before the first); another is stale_revision and changes nothing, so a form sent again later never turns
    keep off a second time. Share goes off with keep. Keep needs the health boxes and share the assistant box too.
    Keep off erases nothing (erase_all does). Every change scrubs the answers kept for the person's write keys, as
    weight.invalidate does, so no retry after it tells one text from another. Returns {keep, share, revision} or a
    refusal."""
    from app.services import weight
    if type(keep) is not bool or type(share) is not bool or type(revision) is not int:
        return rules.error("invalid_field", "keep and share are true or false, and revision a whole number.",
                           "Send the form again from Settings.")
    share = share and keep
    with db.session_scope() as s:
        user = common.lock_user(s, user_id)
        if user is None:
            return common.no_account()
        if user.status != "active" or user.delete_started_at is not None:
            return weight._refused()
        row = s.get(MemoryChoice, user_id, populate_existing=True)
        current = row.revision if row is not None else 0
        if revision != current:
            return rules.error("stale_revision", "These choices changed since this page was drawn.",
                               "Open Settings again and choose.")
        if (keep and not consent.can_log(user_id, s)) or (share and not consent.can_share(user_id, s)):
            return weight._refused()
        weight.invalidate(s, user_id)
        if row is None:
            row = MemoryChoice(user_id=user_id)
            s.add(row)
        row.keep, row.share, row.revision, row.updated_at = keep, share, current + 1, db.utcnow()
        s.flush()
        return {"keep": keep, "share": share, "revision": row.revision}


def erase_all(user_id: int) -> dict:
    """Erase all my notes: the person's own act, on their notes page, with keep on or off. Nothing brings them back."""
    from app.services import weight
    with db.session_scope() as s:
        user = common.lock_user(s, user_id)
        if user is None:
            return common.no_account()
        if user.status != "active" or user.delete_started_at is not None:
            return weight._refused()
        purge_notes(s, user_id)
        return {"erased": True}


def purge_notes(s, user_id: int) -> None:
    """Every note of the person, its versions and its place in their order, and the answers kept for their write keys (receipts
    carry no kind, so every kept answer goes, as weight.invalidate does). In the
    caller's transaction, under its lock."""
    from app.services import weight
    s.execute(erase(revisions).where(revisions.c.user_id == user_id))
    s.execute(erase(PersonOrder).where(PersonOrder.user_id == user_id, PersonOrder.kind == "note"))
    s.execute(erase(MemoryNote).where(MemoryNote.user_id == user_id).execution_options(synchronize_session=False))
    weight.invalidate(s, user_id)


# ---------------------------------------------------------------- the gate

def gate(s, user_id: int, operation: str, by: str = "claude") -> dict | None:
    """None when the choices let this call go on, else not_allowed(). operation: save, or anything else. The person's
    own page (by web) needs keep only."""
    found = choices(s, user_id)
    if not found["keep"]:
        return not_allowed()
    if by == "claude" and not found["share"] and operation != "save":
        return not_allowed()
    return None


def is_context(word) -> bool:
    return isinstance(word, str) and " ".join(word.casefold().replace("_", " ").split()) == "context"


def gate_for(function: str, sent):
    """For the MCP wrapper: the gate of a note call, as gate(s, user) -> refusal or None. The wrapper runs it before a
    bad key, a delete the account does not allow or a limit is answered, and a write runs it again under the lock before
    its kept answer is looked up (weight.atomic). None for any other call. A note call: log, edit_entry, delete_entry or
    restore_entry with kind context, get_data with area context."""
    if not isinstance(sent, dict):
        return None
    if function == "get_data" and is_context(sent.get("area")):
        operation = "read"
    elif not is_context(sent.get("kind")):
        return None
    elif function == "log":
        operation = "save"
    elif function in ("edit_entry", "delete_entry", "restore_entry"):
        operation = "change"
    else:
        return None
    return lambda s, user: gate(s, user.id, operation)


def check(user_id: int, gate_of) -> dict | None:
    """The wrapper's first run of a note call's gate (gate_for), in a read of its own: the refusal or None."""
    with db.new_session() as s:
        user = s.get(User, user_id)
        return None if user is None else gate_of(s, user)


def kept(user_id: int) -> bool:
    """Whether the person's notes are on. With them off, nothing of a note sent beside entries is judged (D2). Asked in the
    middle of a save too, so it reads through that save's own session."""
    with db.session_scope() as s:
        return choices(s, user_id)["keep"]


def private_save(s, user_id: int) -> bool:
    """Whether a save through the assistant is private now: keep on, share off. weight.atomic then answers a keyed
    retry the same whatever text it sends."""
    found = choices(s, user_id)
    return found["keep"] and not found["share"]


def _open(s, user_id: int, operation: str, by: str):
    """Under the lock: (the user, None) to go on, or (None, the refusal)."""
    from app.services import weight
    user = common.lock_user(s, user_id)
    if user is None:
        return None, common.no_account()
    common.own(s, user_id)  # the person's own exercises, which a note may be on (rules.OWN)
    if not weight._allowed(s, user, by):
        return None, weight._refused()
    refused = gate(s, user_id, operation, by)
    if refused is not None:
        return None, refused
    return user, common.check_write_limit(s, user_id)


# ---------------------------------------------------------------- a note as answers show it

def _iso(value):
    return value.isoformat() if value is not None else None


def subjects_of(note) -> list[str]:
    """What a note is about, as it is stored."""
    return subjects.of(names(note.about))


def shown_about(note) -> list[str]:
    """What a note is about, each name as it is shown. The person's own exercises must be loaded (common.own)."""
    return list(dict.fromkeys(filter(None, (subjects.called(name, note.user_id) for name in subjects_of(note)))))


def view(note) -> dict:
    """A note as an answer shows it. lasts as it was said, and until the last day it goes along, if it has one. unsaid only on a
    limit that keeps a figure quiet."""
    quiet = [name.replace("-", " ") for name in subjects.unsaid(names(note.about))]
    return {"id": note.id, "revision": note.revision, "kind": note.kind, "text": note.text, "about": shown_about(note),
            **({"unsaid": quiet} if quiet else {}),
            "lasts": _iso(note.until) or note.lasts, "effective_on": _iso(note.effective_on),
            "for_date": _iso(note.for_date), "until": _iso(end(note)), "state": note.state, "ended_on": _iso(note.ended_on),
            "superseded_by": note.superseded_by, "created_at": _iso(note.created_at),
            "updated_at": _iso(note.updated_at)}


STORED = ("kind", "text", "about", "lasts", "effective_on", "for_date", "until", "state", "ended_on", "superseded_by")
DATES = ("effective_on", "for_date", "until", "ended_on")


def _stored(note) -> dict:
    return {name: _iso(getattr(note, name)) if name in DATES else getattr(note, name) for name in STORED}


def _keep_version(s, note, by: str, action: str) -> None:
    """Keep the note as it stands in memory_revision, then move it to its next revision. Then the note's versions
    beyond the newest common.VERSIONS_KEPT, and every one older than common.VERSION_DAYS, are deleted."""
    now = db.utcnow()
    s.execute(revisions.insert().values(user_id=note.user_id, note_id=note.id, revision=note.revision, at=now,
                                        actor=by or "web", action=action,
                                        snapshot=json.dumps(_stored(note), ensure_ascii=False)))
    note.revision += 1
    note.updated_at = max(now, note.updated_at + timedelta(microseconds=1))
    mine = (revisions.c.user_id == note.user_id, revisions.c.note_id == note.id)
    s.execute(erase(revisions).where(*mine, (revisions.c.revision < note.revision - common.VERSIONS_KEPT) |
                                      (revisions.c.at < now - timedelta(days=common.VERSION_DAYS))))


def _owned(s, user_id: int, note_id, *, deleted=False):
    return common.owned(s, MemoryNote, user_id, note_id, deleted=deleted)


# ---------------------------------------------------------------- checks of what was sent

def _day(value, field: str, errors: list):
    if value is None:
        return None
    if isinstance(value, str) and len(value) == 10:
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    errors.append(rules.error("invalid_date", f"{field} must be a date, YYYY-MM-DD.", f"Send {field} as YYYY-MM-DD.",
                              field=field))
    return None


def _text(value, errors: list):
    if value is None or (isinstance(value, str) and not value.strip()):
        errors.append(rules.error("missing_field", "A note needs text.",
                                  "Send text, 1 to 1,024 characters, in the person's words.", field="text"))
        return None
    kept, err = rules.text(value, "text", TEXT_MAX)
    if err:
        errors.append({**err, "field": "text"})  # its words never quote text sent as text
        return None
    if not rules.visible(kept):
        errors.append(rules.error("invalid_field", "text holds nothing that can be seen.",
                                  "Send the note in words.", field="text"))
        return None
    return kept


def _blank(value) -> bool:
    """Nothing sent: null, or text of spaces alone."""
    return value is None or (isinstance(value, str) and not value.strip())


def _kind(value, field: str, errors: list):
    """A note's kind: none when it is left out, null or blank. A word of before 0040 is read as what it is now."""
    if _blank(value):
        return None
    return _choice(KIND_NOW.get(value.strip().lower(), value) if isinstance(value, str) else value, field, KINDS, errors)


def _choice(value, field: str, allowed, errors: list):
    if value is None:
        errors.append(rules.error("missing_field", f"A note needs {field}.", f"Send {field}: {', '.join(allowed)}.",
                                  field=field))
        return None
    if not isinstance(value, str) or value.strip().lower() not in allowed:
        errors.append(rules.error("invalid_field", f"{field} is not one Spotter takes.",
                                  f"Send {field}: {', '.join(allowed)}.", field=field))
        return None
    return value.strip().lower()


def _about(data: dict, text, errors: list, held=()) -> list[str] | None:
    """What a note is about, from what was sent: about is all of it, and each field of before 0040 stands for its own names
    in what the note had (held). None when none of them was sent, and GENERAL for one that says nothing."""
    sent = [name for name in ("about", *OF_BEFORE) if name in data]
    if not sent:
        return None
    found = [] if "about" in sent or list(held) == [GENERAL] else [
        name for name in held if not any(OF_BEFORE[field](name) for field in sent)]
    from app import agent_text
    if "about" in sent and not subjects.split(data["about"]):
        errors.append(rules.error("missing_field", *agent_text.NOTE_ABOUT, field="about"))
    for field in sent:
        found += subjects.read(data[field], errors, field)
        if (sided := subjects.side_not_said(data[field], text)) is not None:
            errors.append(rules.error("invalid_field", f"about '{rules.quote(sided)}' has a side that text does not say.",
                                      "Put the side in text: about keeps the part of the body alone.", field=field))
    return list(dict.fromkeys(found)) or [GENERAL]


def _unsaid(data: dict, kind, errors: list, held=()) -> list[str]:
    """The figures a note keeps quiet, stored: those sent, or, with none sent, those it had (held). Only a limit has any."""
    found = [name for name in held if name.startswith(subjects.UNSAID)]
    if "unsaid" in data:
        found = [] if _blank(data["unsaid"]) else subjects.unsaid_read(data["unsaid"], errors)
        if found and kind != "limit":
            errors.append(rules.error("invalid_field", "unsaid is for a limit.", "Send kind limit, or leave unsaid out.",
                                      field="unsaid"))
    return found if kind == "limit" else []


def _lasts(data: dict, errors: list) -> tuple | None:
    """(lasts, until) as they are stored, from lasts as sent, or from until, its name before 0040. None when neither was."""
    sent = [name for name in ("lasts", "until") if name in data]
    read = []
    for field in sent:
        said = data[field]
        word = reading.key(said) if isinstance(said, str) else said
        if _blank(said) or (field == "lasts" and word in (CHANGED, PASSING)):
            read.append((PASSING if word == PASSING else CHANGED, None))
            continue
        day = _day(said, field, wrong := [])
        errors += wrong and [rules.error("invalid_field", f"{field} is not one Spotter takes.", f"Send lasts: {HOLDS}.",
                                         field=field)]
        read.append((DAY, day))
    if len(set(read)) > 1:
        errors.append(rules.error("invalid_field", "lasts and until are one thing, sent with two values.",
                                  f"Send lasts alone: {HOLDS}.", field="lasts"))
    return read[0] if read else None


def _values(data: dict, today: date, errors: list) -> dict:
    """A new note's columns from what a save sent, each problem in errors. Depends on what was sent alone."""
    unknown = [k for k in data if k not in (*SAVE_FIELDS, *STILL_READ, "key")]
    for name in unknown:
        errors.append(rules.error("invalid_field", f"'{rules.quote(name)}' is not a field of a note.",
                                  f"A note takes: {', '.join(SAVE_FIELDS)}.", field=rules.quote(name)))
    text = _text(data.get("text"), errors)
    kind = _kind(data.get("kind"), "kind", errors)
    about = _about(data, data.get("text"), errors) or [GENERAL]
    lasts, until = _lasts(data, errors) or (PASSING if about == [GENERAL] else CHANGED, None)
    effective = _day(data.get("date"), "date", errors) or today
    if effective > today:
        errors.append(rules.error("invalid_date", "date is after today.",
                                  "Send the day the note became true, today or earlier, or leave date out.",
                                  field="date"))
    for_date = _day(data.get("for_date"), "for_date", errors)
    if for_date is not None and kind != "aim":
        errors.append(rules.error("invalid_field", "for_date is for an aim.",
                                  "Send kind aim, or leave for_date out.", field="for_date"))
    if until is not None and until < effective:
        errors.append(_before_its_day("lasts" if "lasts" in data else "until"))
    if "allow_repeat" in data and type(data["allow_repeat"]) is not bool:
        errors.append(rules.error("invalid_field", "allow_repeat is true or false.", "Send true or false.",
                                  field="allow_repeat"))
    return dict(text=text, kind=kind, about=written([*about, *_unsaid(data, kind, errors)]), lasts=lasts, effective_on=effective, for_date=for_date,
                until=until)


def _before_its_day(field: str) -> dict:
    return rules.error("invalid_date", "The note's last day is before its date.", "Send a last day on or after date.",
                       field=field)


def zone_problem(user, by: str = "claude") -> dict | None:
    """The refusal of a log on an account with no time zone, or None. An assistant is told the whole way out of it
    (agent_text.NO_ZONE)."""
    if isinstance(users.zone_for(user.time_zone), ZoneInfo):
        return None
    fix = "Set it with update_settings."
    if by == "claude":
        from app import agent_text
        fix = agent_text.NO_ZONE
    return rules.error("time_zone_not_set", "A local time zone is needed.", fix)


# ---------------------------------------------------------------- how long a note goes along

def end(note) -> date | None:
    """The last day a note goes along, or None for one with no end: the last day it was given, else the last of a passing
    one's LOOSE_DAYS, its own day the first, or an aim's own day, whichever is sooner."""
    if note.until is not None:
        return note.until
    passing = note.effective_on + timedelta(days=LOOSE_DAYS - 1) if note.lasts == PASSING else None
    return min(filter(None, (passing, note.for_date)), default=None)


def is_live(note, day: date) -> bool:
    """Whether a note goes along on a day: active, and not past its end."""
    return note.state == "active" and ((last := end(note)) is None or last >= day)


def _will(note, today: date) -> str:
    """What a save or an edit says a note will do, and until when."""
    from app import agent_text
    if note.state != "active":
        return ""
    last = end(note)
    if not is_live(note, today):
        return " " + agent_text.NOTE_PAST.format(day=last.isoformat())
    until = agent_text.NOTE_NO_END if last is None else agent_text.NOTE_TO_DAY.format(day=last.isoformat())
    about = ", ".join(shown_about(note))
    quiet = ", ".join(name.replace("-", " ") for name in subjects.unsaid(names(note.about)))
    return " " + agent_text.NOTE_KEPT[note.kind].format(about=about, until=until) + (
        " " + agent_text.NOTE_UNSAID.format(figures=quiet) if quiet else "")


def live(s, user_id: int, day: date) -> list:
    """The person's notes that go along on a day, the oldest first."""
    rows = s.scalars(select(MemoryNote).where(MemoryNote.user_id == user_id, MemoryNote.deleted_at.is_(None),
                                              MemoryNote.state == "active").order_by(MemoryNote.id)).all()
    return [note for note in rows if is_live(note, day)]


def told(s, user_id: int) -> list:
    """Every note there is, those past their end too, the oldest first, for what goes along with an assistant's answer: none
    unless the person's notes are kept and shared. One whose names cannot be read is left out, and logged by its id alone, so
    that no answer fails for it."""
    if gate(s, user_id, "read") is not None:
        return []
    out = []
    for note in s.scalars(select(MemoryNote).where(MemoryNote.user_id == user_id, MemoryNote.deleted_at.is_(None))
                          .order_by(MemoryNote.id)):
        try:
            subjects_of(note)
        except (ValueError, TypeError, AttributeError) as error:
            log_.error("A note was left out of an answer: id %s, %s.", note.id, type(error).__name__)
        else:
            out.append(note)
    return out


def shared(s, user_id: int, day: date) -> list:
    """Those of told that go along on a day."""
    return [note for note in told(s, user_id) if is_live(note, day)]


def unsaid(s, user_id: int, day: date) -> frozenset[str]:
    """The figures the person never wants brought up, by their keys, of the limits that hold on a day and are shared."""
    return unsaid_of(shared(s, user_id, day))


def unsaid_of(notes) -> frozenset[str]:
    return frozenset(name for note in notes if note.kind == "limit" for name in subjects.unsaid(names(note.about)))


def listed(note) -> str:
    """A note in an answer to a write: what a change of it takes, its day, and its words in quotes."""
    return (f"[entry_id {note.id}, revision {note.revision}, {note.effective_on.isoformat()}, {note.kind or 'no kind'}] "
            f'"{" ".join(note.text.split())}"')


def _said_before(s, note, today: date) -> str:
    """What the person said before about the same thing: live notes, the nearest subject first, then the newest. For an aim
    their other live aims too."""
    from app import agent_text
    mine = subjects_of(note)
    found = [(subjects.nearness(mine, subjects_of(n)), n) for n in live(s, note.user_id, today) if n.id != note.id]
    found = sorted((x for x in found if x[0] or note.kind == x[1].kind == "aim"),
                   key=lambda x: (-x[0], -x[1].effective_on.toordinal(), -x[1].id))[:SAID_BEFORE]
    return f" {agent_text.NOTE_BEFORE} {' '.join(listed(n) for _, n in found)} {agent_text.NOTE_ENDING}" if found else ""


# ---------------------------------------------------------------- save, edit, delete, restore

def from_log(user_id: int, sent: dict, problems=()) -> dict:
    """log with kind context: the note a call holds (_sent), saved."""
    data, problems = _sent(sent, problems)
    return save(user_id, data, "claude", problems=problems)


def _sent(sent: dict, problems) -> tuple[dict, list[dict]]:
    """(a new note's fields, what is wrong with how they were sent): details are the note's fields; date is the day it
    became true. parts and notes are refused, after the gate, so a refusal never says more than the choices let it. Every
    new note from an assistant comes through here and nothing else does, so here alone it must say what it is about and how
    long it holds. problems: what the reader refused in the call (reading.Tidied.problems, reading.fill), answered with the
    rest and, as the rest is, after the gate."""
    problems = list(problems)
    for name in sent:
        if name not in LOG_TOP:
            problems.append(rules.error("invalid_field", f"'{rules.quote(name)}' is not a field of write_log.",
                                        "write_log with kind context takes details, date, allow_repeat and key.",
                                        field=rules.quote(name)))
    if sent.get("parts") not in (None, []):
        problems.append(rules.error("invalid_field", "context takes no parts.",
                                    "Leave parts out and send the note's fields in details.", field="parts"))
    if sent.get("notes") is not None:
        problems.append(rules.error("invalid_field", "context takes no notes.",
                                    "Send the note itself as details.text.", field="notes"))
    details = sent.get("details")
    if details is not None and not isinstance(details, dict):
        problems.append(rules.error("invalid_field", "details must be an object of the note's fields.",
                                    "Send details as an object: guide with topic context gives them.",
                                    field="details"))
        details = {}
    data = dict(details or {})
    for name in ("date", "allow_repeat"):
        if sent.get(name) is not None:
            data[name] = sent[name]
    data = {k: v for k, v in data.items() if k not in ("about", "lasts", *STILL_READ) or not (_blank(v) or v == [])}
    from app import agent_text
    if not any(name in data for name in ("about", *OF_BEFORE)):
        problems.append(rules.error("missing_field", *agent_text.NOTE_ABOUT, field="about"))
    if not any(name in data for name in ("lasts", "until", "for_date")):
        problems.append(rules.error("missing_field", *agent_text.NOTE_LASTS, field="lasts"))
    return data, problems


def _to_save(s, user, data, by: str, private: bool, problems) -> tuple[dict, dict, MemoryNote | None, dict | None]:
    """(the note's fields, what is stored of them, the note it replaces, the refusal): every check of a new note, and no
    write."""
    data, err = common.check_data(data)
    errors = list(problems) + ([err] if err else [])
    values = _values(data, users.today_for(user), errors)
    if private and data.get("supersedes") is not None:  # never looked up: no stored id answers here
        errors.append(rules.error("invalid_field", "supersedes needs notes shared with Claude.",
                                  "Leave supersedes out: the person ends the old note on Settings.", field="supersedes"))
    refused, old = rules.combine(errors) or zone_problem(user, by), None
    if refused is None and data.get("supersedes") is not None:
        old = _owned(s, user.id, data["supersedes"])
        if old is None or old.state != "active":
            refused = _not_found()
    return data, values, old, refused


def save(user_id: int, data, by: str = "claude", problems=()) -> dict:
    """A new note. See the module notes for what each pair of choices answers. supersedes: the id of the person's
    active note this one replaces, which goes to history with its end, today (sharing on, or the person's page). The new one
    takes its place in the person's order."""
    with db.session_scope() as s:
        user, refused = _open(s, user_id, "save", by)
        if user is None or refused is not None:
            return refused
        private = by == "claude" and not choices(s, user_id)["share"]
        data, values, old, refused = _to_save(s, user, data, by, private, problems)
        if refused is not None:
            return refused
        today = users.today_for(user)
        if not private and old is None and data.get("allow_repeat") is not True:  # a replacement is never a repeat
            twin = _duplicate(s, user_id, values)
            if twin is not None:
                return {"kind": "context", "id": twin.id, "duplicate": True, "note": view(twin),
                        "summary": common.duplicate_note("note")}
        note = MemoryNote(user_id=user_id, state="active", source="chat" if by == "claude" else "web", **values)
        s.add(note)
        s.flush()
        if old is not None:
            _keep_version(s, old, by, "supersede")
            old.state, old.ended_on, old.superseded_by = "superseded", today, note.id
            s.execute(update(PersonOrder).where(PersonOrder.user_id == user_id, PersonOrder.kind == "note",
                                                PersonOrder.ref_id == old.id).values(ref_id=note.id))
            s.flush()
        if private:
            return saved_privately()
        summary = "Note saved." + (" The note it replaces is kept as history." if old is not None else "")
        if by == "claude":
            from app import agent_text
            summary += f"{_will(note, today)} {agent_text.NOTE_TELL}{_said_before(s, note, today)}"
        return {"kind": "context", "id": note.id, "duplicate": False, "note": view(note), "summary": summary}


# ---------------------------------------------------------------- a note beside entries (items.run)

def beside(user_id: int, item: dict, problems=()) -> dict:
    """A note that is one of several items: its own save's answer. With keep off the person's choice holds and the entries
    beside it are saved: nothing of it is judged, not what the reader refused either (problems), and it is said that notes
    are off."""
    return from_log(user_id, item, problems) if kept(user_id) else {"saved": False, "message": NOTES_OFF}


def refused_beside(user_id: int, item: dict, problems=()) -> dict | None:
    """beside's refusal, or None, with nothing written and no lock taken: what a look-up outside waits for."""
    with db.new_session() as s:
        user, found = s.get(User, user_id), choices(s, user_id)
        if user is None or not found["keep"]:
            return None
        common.own(s, user_id)
        data, problems = _sent(item, problems)
        return _to_save(s, user, data, "claude", not found["share"], problems)[-1]


NOTES_OFF = "Not kept: notes are off for this account. The person can turn them on, on Private notes under Settings."


def row(out: dict) -> dict:
    """A note's row in the answer to items, from its own answer: the same bytes with sharing off, whatever is stored."""
    if "note" not in out:
        return out
    return {"id": out["id"], "revision": out["note"]["revision"], **({"duplicate": True} if out["duplicate"] else {}),
            "summary": out["summary"]}


def wrote(out: dict) -> bool:
    """Whether a note's own answer says that one was written."""
    return not out.get("duplicate") and out.get("saved") is not False


def counted(outs: list[dict]) -> list[str]:
    """The sentences of a call's notes in its summary: how many were kept, how many were there, how many are not kept."""
    there = sum(bool(out.get("duplicate")) for out in outs)
    off = sum(out.get("saved") is False for out in outs)
    saved = sum(map(wrote, outs))
    return [f"{n} {'note' if n == 1 else 'notes'} {said}." for n, said in (
        (saved, "saved"), (there, "there already"), (off, "not kept: notes are off, on Settings")) if n]


def _duplicate(s, user_id: int, values: dict):
    """The person's active note saved in the last common.DUPLICATE_MINUTES with every field a save sets the same."""
    since = db.utcnow() - timedelta(minutes=common.DUPLICATE_MINUTES)
    same = [getattr(MemoryNote, name) == value for name, value in values.items()]  # == None reads as IS NULL
    return s.scalar(select(MemoryNote).where(
        MemoryNote.user_id == user_id, MemoryNote.deleted_at.is_(None), MemoryNote.state == "active", *same,
        MemoryNote.created_at >= since).order_by(MemoryNote.id).limit(1))


def _revision(changes: dict, note) -> dict | None:
    if "revision" not in changes:
        return _no_revision()
    if type(changes["revision"]) is not int or changes["revision"] != note.revision:
        return _stale()
    return None


def edit(user_id: int, note_id, changes, by: str = "claude") -> dict:
    """A correction of a note, with its revision: its text, about, lasts, kind (sent as note_kind), date (the day it became
    true) or state. note_kind sent as null clears it. A field left out stays; the note's day never moves with another field.
    state: resolved for one no longer true, done or cancelled for an aim or something they tried, active to open it again; an
    end dates it today (ended_on). The note as it would stand is checked as a save checks it: for_date only on an aim, its
    last day not before its date, an end that fits the kind. A replaced note's fields can be corrected, but it is never
    opened again. The note as it stood is kept (_keep_version)."""
    changes, err = common.check_data(changes)
    with db.session_scope() as s:
        user, refused = _open(s, user_id, "change", by)
        if user is None or refused is not None:
            return refused
        if err:
            return err
        unknown = [k for k in changes if k not in (*EDIT_FIELDS, *STILL_READ, "revision")]
        if unknown:
            return rules.combine([rules.error("invalid_field", f"'{rules.quote(k)}' cannot be changed on a note.",
                                              f"A note can change: {', '.join(EDIT_FIELDS)}.") for k in unknown])
        note = _owned(s, user_id, note_id)
        if note is None:
            return _not_found()
        conflict = _revision(changes, note)
        if conflict:
            return conflict
        today, errors, new = users.today_for(user), [], {}
        if "text" in changes:
            new["text"] = _text(changes["text"], errors)
        if "note_kind" in changes:
            new["kind"] = _kind(changes["note_kind"], "note_kind", errors)
        about = _about(changes, changes.get("text", note.text), errors, subjects_of(note))
        about = [*(subjects_of(note) if about is None else about),
                 *_unsaid(changes, new.get("kind", note.kind), errors, names(note.about))]
        if about != names(note.about):
            new["about"] = written(about)
        if (lasts := _lasts(changes, errors)) is not None:
            new["lasts"], new["until"] = lasts
        if "state" in changes:
            new["state"] = _choice(changes["state"], "state", ("active", *ENDS), errors)
            if new["state"] is not None and note.state == "superseded":
                errors.append(rules.error("invalid_field", "A replaced note stays history.",
                                          "Save a new note instead.", field="state"))
        if "for_date" in changes:
            new["for_date"] = _day(changes["for_date"], "for_date", errors)
        if "date" in changes:
            new["effective_on"] = _day(changes["date"], "date", errors) or note.effective_on
            if new["effective_on"] > today:
                errors.append(rules.error("invalid_date", "date is after today.", "Send today or earlier.",
                                          field="date"))
        if errors:
            return rules.combine(errors)
        merged = {name: new.get(name, getattr(note, name)) for name in ("kind", "state", "for_date", "until",
                                                                       "effective_on")}
        if merged["state"] in ENDS and merged["kind"] not in ENDS[merged["state"]]:
            errors.append(rules.error("invalid_field", f"state {merged['state']} is not for a note " + (
                                      "with no kind." if merged["kind"] is None else f"of kind {merged['kind']}."),
                                      "resolved ends a limit, a fact, something they try or a note with no kind. done or "
                                      "cancelled ends an aim or something they try.",
                                      field="state" if "state" in changes else "note_kind"))
        if merged["for_date"] is not None and merged["kind"] != "aim":
            errors.append(rules.error("invalid_field", "for_date is for an aim.",
                                      "Send note_kind aim, or for_date null.",
                                      field="for_date" if "for_date" in changes else "note_kind"))
        if merged["until"] is not None and merged["until"] < merged["effective_on"]:
            errors.append(_before_its_day(next((name for name in ("lasts", "until") if name in changes), "date")))
        if errors:
            return rules.combine(errors)
        changed = [k for k, v in new.items() if getattr(note, k) != v]
        before = view(note)
        if changed:
            _keep_version(s, note, by, "edit")
            for name in changed:
                setattr(note, name, new[name])
            if "state" in changed:
                note.ended_on = None if note.state == "active" else today
            s.flush()
        said = list(dict.fromkeys(SENT_AS.get(k, k) for k in changed))
        return {"kind": "context", "id": note.id, "changed": said, "before": before, "after": view(note),
                "summary": ("Note updated." if changed else "Nothing changed.") + (
                    _will(note, today) if changed and by == "claude" else "")}


SENT_AS = {"effective_on": "date", "kind": "note_kind", "until": "lasts"}  # a column by the field an edit sends


def delete(user_id: int, note_id, by: str = "claude", confirm=None, may_delete=None, revision=None) -> dict:
    """A note set aside at once, on the person's word in the chat or their click on a page: it is hidden, holds no figure,
    and restore_entry brings it back. Erasing them for good is the person's, on their notes page (erase_all). confirm: what a
    preview gave before notes were dropped at once, and nothing asks for now."""
    with db.session_scope() as s:
        user, refused = _open(s, user_id, "change", by)
        if user is None or refused is not None:
            return refused
        if by == "claude" and may_delete is not None and (no := may_delete(user.claude_can)) is not None:
            return no
        note = _owned(s, user_id, note_id)
        if note is None:
            return _not_found()
        conflict = _revision({"revision": revision} if revision is not None else {}, note)
        if conflict:
            return conflict
        return dropped(s, note, by)


def dropped(s, note, by: str) -> dict:
    """The drop itself, under the caller's lock and after its checks."""
    from app.services import entries
    note.revision += 1
    note.deleted_at = note.updated_at = max(db.utcnow(), note.updated_at + timedelta(microseconds=1))
    s.flush()
    out = {"kind": "context", "id": note.id, "deleted": True, "entry": view(note),
           "note": entries.DROPPED_NOTE if by == "claude" else entries.DELETED_NOTE}
    return {**out, "dry_run": False} if by == "claude" else out


def restore(user_id: int, note_id, by: str = "claude", undo_edit: bool = False, revision=None) -> dict:
    """A deleted note back, or with undo_edit a live note's last edit undone (its newest version no older than
    common.VERSION_DAYS put back, and what it held kept in turn). Either is a new revision."""
    with db.session_scope() as s:
        user, refused = _open(s, user_id, "change", by)
        if user is None or refused is not None:
            return refused
        undo = common.truthy(undo_edit)
        note = _owned(s, user_id, note_id, deleted=not undo)
        if note is None:
            return _not_found()
        conflict = _revision({"revision": revision} if revision is not None else {}, note)
        if conflict:
            return conflict
        out = {"kind": "context", "id": note.id, "restored": True, "replaced": []}
        if not undo:
            if note.deleted_at is None:
                return rules.error("not_deleted", "This note is not deleted, so there is nothing to restore.",
                                   "To undo its last edit, send undo_edit true.")
            note.revision += 1
            note.deleted_at = None
            note.updated_at = max(db.utcnow(), note.updated_at + timedelta(microseconds=1))
            s.flush()
            return {**out, "entry": view(note)}
        newest = s.execute(select(revisions).where(
            revisions.c.user_id == user_id, revisions.c.note_id == note.id,
            revisions.c.at >= db.utcnow() - timedelta(days=common.VERSION_DAYS))
            .order_by(revisions.c.revision.desc()).limit(1)).first()
        if newest is None or newest.action == "supersede":
            return rules.error("nothing_to_undo", "This note has no earlier values kept.", "Edit it with edit_entry.")
        before = view(note)
        if newest.action == "undo":
            return {**out, "entry": before, "undone": False, "duplicate": True,
                    "summary": "Note: the last edit was already undone, so nothing changed.",
                    "note": "There is nothing more to undo. To change it, use edit_entry."}
        values = fold(json.loads(newest.snapshot))  # one kept before 0040 is read in the new form
        _keep_version(s, note, by, "undo")
        for name in STORED:
            value = values.get(name)
            setattr(note, name, date.fromisoformat(value) if name in DATES and value else value)
        s.flush()
        return {**out, "entry": view(note), "undone": True, "duplicate": False, "before": before,
                "summary": "Note: the edit was undone."}


# ---------------------------------------------------------------- reads

def _lifts(name) -> list[str]:
    """The lifts or the activity a name is read as: one, each a plain word fits, or none."""
    hit, _, candidates = rules.find_exercise(name, subjects._exercise_names())
    return [hit] if hit else list(candidates)


def _fits(note, about: list, wide: list, on_a_lift: bool) -> bool:
    """Whether a note is about what was asked. about: the names asked. wide: what exercise or subject, as filters and as the
    reads with context true ask by them, bring beside it: the subject's own notes and those about nothing in particular.
    With a lift asked (on_a_lift) such a note is about no other lift or part; with a subject alone, one about lifts and parts
    and nothing else is never ruled out."""
    held = subjects_of(note)
    if subjects.meets(held, about) or not (about or wide):
        return True
    if not wide:
        return False
    of_body = [name.startswith(subjects.OF_BODY) for name in held]
    if any(of_body) and on_a_lift:
        return False
    aim = [SUBJECT_NOW["aims"]] if note.kind == "aim" else []
    return all(of_body) or subjects.meets([*held, *aim], wide)


def _order(kind) -> int:
    """A kind's place in every order of notes: a note with none comes last."""
    return ORDER.get(kind, len(ORDER))


def _rank(note):
    return (note.state != "active", _order(note.kind), -note.effective_on.toordinal(), note.id)


def _fold(text: str) -> str:
    """Text as a search compares it: its case folded, an accent one character however it was typed."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", text).casefold())


def _found(note, words, first, last) -> bool:
    """Every word of the search in the note's text, and its day within first and last, both included."""
    text = _fold(note.text)
    return (all(word in text for word in words) and (first is None or note.effective_on >= first)
            and (last is None or note.effective_on <= last))


def _digest(s, user, filters: dict, notes) -> str:
    """The digest a page's cursor is bound to: the person, the read's filters, the choices' authority, and every note
    of the person's, deleted ones too, by id and revision. notes: the rows the page was picked from (relevant), so
    the digest and the page come from one read: a note changed after it, such as one promoted to a constraint,
    changes the next read's digest, and the held cursor is then stale, never a page that skips it."""
    from app.services import weight
    every = sorted([note.id, note.revision] for note in notes)
    bound = [user.id, filters, weight._authority(s, user, include_zone=False), every]
    return hashlib.sha256(json.dumps(bound, sort_keys=True, default=str).encode()).hexdigest()


def _cursor(digest: str, offset: int) -> str:
    return base64.urlsafe_b64encode(f"{offset}.{digest}".encode()).decode().rstrip("=")


def _offset(cursor, digest: str) -> int | None:
    """The offset a cursor holds when it is this read's, else None: any cursor that does not decode to a whole
    number, a dot and plain text is None, never an error."""
    try:
        text = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode("ascii")
        offset, held = text.split(".", 1)
        number = int(offset)
    except (TypeError, ValueError, AttributeError):  # a UnicodeDecodeError and a base64 error are ValueErrors
        return None
    return number if number >= 0 and hmac.compare_digest(held.encode(), digest.encode()) else None


def relevant(user_id: int, *, about=None, exercise=None, subject=None, on=None, history=False, query=None, from_date=None,
             to_date=None, cursor=None, session=None, by="claude", budget: int | None = None) -> dict:
    """The notes that fit a question, a page at a time. See the module notes. about: names, any of which a note may be about.
    query: words the note's text must hold, each of them; from_date, to_date: dates its effective_on must be within. Any of
    the four also finds a note past its end. Returns {area, relevant, returned, unread_constraints (the limits not on the
    page), complete, cursor (when more), exercises (the lifts a named one was read as), summary}."""
    with (db.new_session() if session is None else nullcontext(session)) as s:
        from app.services import weight
        user = s.get(User, user_id)
        if user is None:
            return common.no_account()
        if not weight._allowed(s, user, by):
            return weight._refused()
        refused = gate(s, user_id, "read", by)
        if refused is not None:
            return refused
        common.own(s, user_id)  # the person's own exercises, which a note may be about (rules.OWN)
        errors = []
        asked_of = subjects.read(about, errors, "filters.about")
        asked_of += subjects.read(exercise, errors, "filters.exercise")
        wide = subjects.read(subject, errors, "filters.subject")
        if errors:
            return rules.combine(errors)
        if exercise is not None or subject is not None:
            wide = [*(wide or LIFT_SUBJECTS), GENERAL]
        today = users.today_for(user)
        day = on or today
        words = _fold(query or "").split()
        searched = about is not None or bool(words) or from_date is not None or to_date is not None
        # One read of every note of the person's, deleted ones too: the page is picked from the live ones and the
        # cursor's digest worked out from the same rows (_digest).
        rows = s.scalars(select(MemoryNote).where(MemoryNote.user_id == user_id)
                         .execution_options(populate_existing=True)).all()
        fit = [n for n in rows if n.deleted_at is None and (history or n.state == "active")
               and _fits(n, asked_of, wide, exercise is not None) and _found(n, words, from_date, to_date)]
        picked = sorted((n for n in fit if history or searched or is_live(n, day)),
                        key=lambda n: (n.state == "active" and not is_live(n, day), _rank(n)))
        asked = {"about": asked_of, "wide": wide, "on": day.isoformat(), "history": history,
                 "query": words, "from_date": _iso(from_date), "to_date": _iso(to_date),
                 "today": today.isoformat()}  # today too: past midnight the same question may draw from other notes
        digest = _digest(s, user, asked, rows)
        offset = 0
        if cursor is not None:
            offset = _offset(cursor, digest)
            if offset is None or offset > len(picked):
                return _stale_cursor()
        page, used = [], 2  # the list's brackets
        for note in picked[offset:]:
            item = view(note)
            size = len(json.dumps(item, separators=(",", ":"), ensure_ascii=False).encode()) + 1
            if page and used + size > (BUDGET if budget is None else budget):
                break
            page.append(item)
            used += size
        rest = picked[offset + len(page):]
        unread = sum(1 for n in rest if n.kind == "limit" and is_live(n, day))
        out = {"area": "context", "relevant": page, "returned": len(page), "unread_constraints": unread,
               "complete": not rest}
        if rest:
            out["cursor"] = _cursor(digest, offset + len(page))
        if exercise is not None and (lifts := _lifts(exercise)):
            out["exercises"] = lifts
        out["summary"] = (f"{len(page)} note{'s' if len(page) != 1 else ''} on this page." +
                          ("" if not rest else f" More remain, {unread} of them limits: read on with cursor "
                                               "before advising." if unread else " More remain: send cursor."))
        if len(fit) > len(picked):
            from app import agent_text
            out["summary"] += " " + agent_text.OLDER_NOTES
        return out


def fitting(user_id: int, *, exercise=None, subject=None) -> dict:
    """The notes that ride on an answer asked with context true (Stage 8: get_progress, the plateau review through it,
    get_trends and get_goals): {context, context_complete[, context_cursor,
    context_filters]}, or {} (nothing to add). Through the one gate, as get_data with area context reads them
    (relevant), whole and inside BUDGET; the cursor and its filters read on in get_data with area context. exercise:
    the lift asked about, read as relevant reads it; a name relevant does not take (a cardio activity, climbing) reads
    as subject training. {} with keep off, share off, nothing that fits, or any refusal: the answer is then the same
    bytes as one not asked, with no count, id or hint. The choices are read again before it returns, so share turned
    off meanwhile adds nothing; the MCP wrapper's authority check runs on the whole reply after (weight.shared_authority,
    which carries the choices), as for a get_data read of area context."""
    if exercise is not None:
        with db.new_session() as s:
            common.own(s, user_id)  # the person's own exercises, which a note may be on (rules.OWN)
    if exercise is not None and not _lifts(exercise):
        exercise, subject = None, subject or "training"
    found = relevant(user_id, exercise=exercise, subject=subject)
    if "error" in found or not found["relevant"]:
        return {}
    with db.new_session() as s:
        if gate(s, user_id, "read") is not None:  # keep and share on at delivery
            return {}
    out = {"context": found["relevant"], "context_complete": found["complete"]}
    if not found["complete"]:
        filters = {"exercise": exercise} if exercise is not None else {"subject": subject} if subject else {}
        out.update(context_cursor=found["cursor"], context_filters=filters)
    return out


HEADINGS = {"limit": "Limits", "aim": "Aims", "trying": "Trying", "fact": "Facts", None: "Other notes"}


def markdown(answer: dict) -> str:
    """The notes of one read as Markdown, built for this request and never stored: a heading a kind, a line a note,
    its text whole, a line after its first indented."""
    lines, heading = ["# Notes"], ""  # no kind's own word, and not the None of a note with no kind
    for note in answer["relevant"]:
        if note["kind"] != heading:
            heading = note["kind"]
            lines += ["", f"## {HEADINGS[heading]}", ""]
        about = ", ".join(note["about"])
        dated = f"since {note['effective_on']}" + (f", until {note['until']}" if note["until"] else "") + (
            f", {note['state']} {note['ended_on']}" if note["state"] != "active" else "")
        text = note["text"].replace("\n", "\n  ")
        about = f"{about}, " if about else ""
        lines.append(f"- {text} ({about}{dated}, id {note['id']}, revision {note['revision']})")
    return "\n".join(lines) + "\n"


def _page_order(note):
    """The page's and the download's order: by kind, as a read ranks them, then newest effective_on, then id."""
    return _order(note.kind), -note.effective_on.toordinal(), note.id


def own_notes(user_id: int, today: date | None = None, session=None) -> dict | None:
    """The person's own page (Settings), whatever they chose: every note of theirs, each as view() gives it with
    source and deleted_at, in three parts: active (live today), history (ended, replaced, or past its end) and deleted. None
    with no account. A read: no lock, no write.
    today and session: the day and the open session of a caller that reads several things at one moment."""
    with nullcontext(session) if session is not None else db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return None
        common.own(s, user_id)
        day = today or users.today_for(user)
        rows = sorted(s.scalars(select(MemoryNote).where(MemoryNote.user_id == user_id)), key=_page_order)
        out = {"active": [], "history": [], "deleted": []}
        for note in rows:
            part = "deleted" if note.deleted_at is not None else "active" if is_live(note, day) else "history"
            out[part].append({**view(note), "source": note.source, "deleted_at": _iso(note.deleted_at)})
        return out


def own_note(user_id: int, note_id) -> dict | None:
    """One live note of the person's, for the delete page a note's links.delete names: as own_notes gives it, or
    None (another person's, deleted or missing)."""
    if type(note_id) is not int:
        return None
    with db.new_session() as s:
        if not choices(s, user_id)["keep"]:
            return None
        common.own(s, user_id)
        note = _owned(s, user_id, note_id)
        return None if note is None else {**view(note), "source": note.source, "deleted_at": None}


def own_markdown(user_id: int) -> str | None:
    """The Markdown download of the person's own page: every note not deleted, built for this request and never
    stored (markdown). None as own_notes gives it."""
    found = own_notes(user_id)
    if found is None:
        return None
    kept = sorted(found["active"] + found["history"],
                  key=lambda n: (_order(n["kind"]), -date.fromisoformat(n["effective_on"]).toordinal(), n["id"]))
    return markdown({"relevant": kept})


def export(s, user_id: int) -> dict:
    """context.json of the export, only when the person ticks Include my private notes: the choices as stored (None
    with no row), every note of the person's with every column but the owner's id, deleted ones included, and the
    versions still kept (90 days), each snapshot as the JSON it holds, and the order they gave their goals and notes. What a note is about is its names as they are shown,
    in a note and in a version, one of before 0040 too. In the export's own transaction."""
    common.own(s, user_id)

    def named(held: dict) -> dict:
        about = (subjects.called(name, user_id) for name in names(held["about"]))
        return {**held, "about": list(dict.fromkeys(filter(None, about)))}

    row = s.get(MemoryChoice, user_id)
    kept = {**choices(s, user_id), "updated_at": None if row is None else _iso(row.updated_at)}
    columns = [c for c in MemoryNote.__table__.c if c.name != "user_id"]
    notes = [named({c.name: _iso(v) if hasattr(v, "isoformat") else v for c, v in zip(columns, line)})
             for line in s.execute(select(*columns).where(MemoryNote.user_id == user_id).order_by(MemoryNote.id))]
    since = db.utcnow() - timedelta(days=common.VERSION_DAYS)
    earlier = [{"note_id": r.note_id, "revision": r.revision, "at": _iso(r.at), "actor": r.actor, "action": r.action,
                "snapshot": named(fold(json.loads(r.snapshot)))}
               for r in s.execute(select(revisions).where(revisions.c.user_id == user_id, revisions.c.at >= since)
                                  .order_by(revisions.c.note_id, revisions.c.revision))]
    order = [{"kind": r.kind, "id": r.ref_id, "place": r.place} for r in s.scalars(
        select(PersonOrder).where(PersonOrder.user_id == user_id).order_by(PersonOrder.kind, PersonOrder.place, PersonOrder.id))]
    return {"choices": kept, "notes": notes, "revisions": earlier, "order": order}


def read(user_id: int, data: dict, session=None, budget: int | None = None) -> dict:
    """get_data with area context: filters about, on, history and query, exercise, subject and body_region as before 0040,
    get_data's own from_date and to_date (the days a note is dated within), cursor, and view markdown. The gate first, so a refusal never says more
    than the choices let it. session: a batched get_data's snapshot (its queries' one moment); budget: the bytes of
    notes this read may send, less than BUDGET when other queries share the answer."""
    with (db.new_session() if session is None else nullcontext(session)) as s:
        from app.services import weight
        user = s.get(User, user_id)
        if user is None:
            return common.no_account()
        if not weight._allowed(s, user, "claude"):
            return weight._refused()
        refused = gate(s, user_id, "read")
        if refused is not None:
            return refused
        errors = []
        for name in data:
            if name not in ("area", "filters", "cursor", "view", "from_date", "to_date"):
                errors.append(rules.error("invalid_field", f"area context does not take {rules.quote(name)}.",
                                          f"Send filters ({', '.join(FILTERS)}), from_date, to_date, "
                                          "cursor and view.", field=rules.quote(name)))
        filters = data.get("filters") or {}
        if not isinstance(filters, dict):
            errors.append(rules.error("invalid_field", "filters must be an object.",
                                      "Send filters such as {\"about\": \"Bench Press\"}.", field="filters"))
            filters = {}
        for name in filters:
            if name not in (*FILTERS, *OF_BEFORE):
                errors.append(rules.error("invalid_field", f"{rules.quote(name)} is not a filter of area context.",
                                          f"Filter by {', '.join(FILTERS)}.", field=f"filters.{rules.quote(name)}"))
        view_sent = data.get("view")
        if view_sent not in (None, "markdown"):
            errors.append(rules.error("invalid_field", "view is markdown or left out.", "Send view markdown.",
                                      field="view"))
        history = filters.get("history", False)
        if type(history) is not bool:
            errors.append(rules.error("invalid_field", "filters.history is true or false.", "Send true or false.",
                                      field="filters.history"))
        on = _day(filters.get("on"), "filters.on", errors)
        query = filters.get("query")
        if query is not None and not (isinstance(query, str) and 1 <= len(query.strip()) <= QUERY_MAX):
            errors.append(rules.error("invalid_field", f"filters.query is words to find, 1 to {QUERY_MAX} characters.",
                                      "Send a word or two the note's text holds, or leave query out.",
                                      field="filters.query"))
        first, last = (_day(data.get(name), name, errors) for name in ("from_date", "to_date"))
        if first is not None and last is not None and first > last:
            errors.append(rules.error("invalid_date", "from_date is after to_date.",
                                      "Send from_date on or before to_date.", field="from_date"))
        exercise, subject = filters.get("exercise"), filters.get("subject")
        about = [*subjects.split(filters.get("about")), *subjects.split(filters.get("body_region"))] or None
        cursor = data.get("cursor")
        if cursor is not None and not isinstance(cursor, str):
            return _stale_cursor()
        if errors:
            return rules.combine(errors)
        answer = relevant(user_id, about=about, exercise=exercise, subject=subject, on=on, history=history, query=query,
                          from_date=first, to_date=last, cursor=cursor, session=s, budget=budget)
        if "error" in answer or view_sent is None:
            return answer
        text = markdown(answer)
        return {"area": "context", "view": "markdown", "markdown": text,
                **{k: answer[k] for k in ("returned", "unread_constraints", "complete", "cursor", "exercises")
                   if k in answer}, "summary": answer["summary"]}
