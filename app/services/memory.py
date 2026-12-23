"""Private notes (Stage 7, "memory"): what the person asked Spotter to keep so that advice fits them, such as "trains
at home, dumbbells only" or "left shoulder sore". A note is never a number: weight, measurements, goals and workouts
stay in their own tables. Only with the memory store switched (fitness_store.active("memory")).

Two choices, set on Settings only (set_choices), and kept in memory_choice with their revision: keep and share. With
no row, both are off. Every reader of the choices takes them from choices(), the pilot's review path included.
- Keep off: every note call through the assistant answers not_allowed(), one fixed refusal, whatever existed before.
  Turning keep off erases the person's notes, their versions and any pilot rows from before the switch, and turns
  share off. Keep on again starts empty. Every change of the choices scrubs the answers kept for the person's write
  keys (weight.invalidate), so a retry after it answers already_done whatever it sends.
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
a note's text field (and in the Markdown view asked for), never in a description, a guide, an error or a summary.

relevant() is the assistant's read: the lift named is resolved first (a name, an alias, or a plain word read as the
union of its candidates), then notes match by the lift, its family and the body region its muscles cover, then the
general notes of the subject asked. Constraints first, then intentions, facts and preferences; newest effective_on
first; ties by id. Pages go by BUDGET bytes, never by count, and a note is whole or not sent. The cursor is bound to
the account, the filters, the authority and every note's revision.

With every store switched (import_store.folded()), a note may have no kind and no subject. A loose note, one on nothing
(_loose), fits every question for LOOSE_DAYS days, its own day the first (_rides); after that only a read that names
words (filters.query) or days (from_date, to_date) finds it, and a read that leaves one out says so. The person's own
page and download always show it. A new note from an assistant says what it is about, or it is not kept (says_about,
asked in from_log alone). With another store not switched, every answer and refusal is as it was: kind fact when left
out, subject needed, and none of the three filters."""

import base64
import hashlib
import hmac
import json
import unicodedata
from contextlib import nullcontext
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete as erase, select

from app import db, exercises, fitness_store, import_store, links, reading, rules, users
from app.context_models import ContextPermission, ContextReceipt, ContextRecord, ContextVersion
from app.memory_store import MemoryChoice, MemoryNote, revisions
from app.models import User
from app.services import common, consent
from migrations.memory_v1 import KINDS, STATES, SUBJECTS

TEXT_MAX = 1024
BUDGET = 30_000  # bytes of notes one read sends, the pilot's batch budget
LOOSE_DAYS = 14  # the owner's starting cap, to be set from a trial with a real assistant
QUERY_MAX = 200
ORDER = {"constraint": 0, "intention": 1, "fact": 2, "preference": 3}  # read by _order: a note with no kind is last
LIFT_SUBJECTS = ("training", "body", "aims")  # the general notes a read about one lift takes, with no subject named
ENDS = {"resolved": ("fact", "constraint", "preference", None), "done": ("intention",), "cancelled": ("intention",)}
ABOUT = tuple(word for word in SUBJECTS if word != "life")  # what an assistant may file a new note under
SAYS_IT = ("exercise", "body_region", "date", "for_date")  # with no subject, any one of these says what it is about
# A body region: a muscle name of the exercise list, or knee, read as the muscles around it.
REGIONS = {**{m: (m,) for m in exercises.MUSCLE_NAMES}, "knee": ("quadriceps", "hamstrings", "calves")}
REGION_WORDS = reading._REGION_WORDS  # a region's other words: one list, the reader's
SAVE_FIELDS = ("text", "kind", "subject", "exercise", "body_region", "date", "for_date", "until", "supersedes",
               "allow_repeat")
EDIT_FIELDS = ("text", "note_kind", "subject", "exercise", "body_region", "date", "for_date", "until", "state")
FILTERS = ("exercise", "subject", "on", "history")
FOLDED_FILTERS = (*FILTERS, "query")  # with every store switched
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

def active() -> bool:
    return fitness_store.active("memory")


def choices(s, user_id: int) -> dict:
    """The two choices as every reader takes them: {keep, share, revision}; share counts only with keep. Switched:
    memory_choice, with no row both off. Not switched: the pilot's own table, read as the pilot reads it, revision 0."""
    if active():
        row = s.get(MemoryChoice, user_id, populate_existing=True)
        keep = bool(row is not None and row.keep)
        return {"keep": keep, "share": bool(keep and row.share), "revision": row.revision if row is not None else 0}
    row = s.get(ContextPermission, user_id)
    keep = bool(row is not None and row.retain)
    return {"keep": keep, "share": bool(keep and row.share), "revision": 0}


def choice_key(s, user_id: int) -> list:
    """The choices as weight._authority carries them."""
    found = choices(s, user_id)
    return [found["keep"], found["share"], found["revision"]]


def set_choices(user_id: int, *, keep, share, revision) -> dict:
    """Settings' one write of the two choices, by the person. revision: the choices' revision the form was drawn
    with (0 before the first); another is stale_revision and changes nothing, so a form sent again later never turns
    keep off a second time. Share goes off with keep. Keep needs the health boxes and share the assistant box too.
    Keep off erases (purge_notes). Every change scrubs the answers kept for the person's write keys, as
    weight.invalidate does, so no retry after it tells one text from another. Returns {keep, share, revision} or a
    refusal."""
    from app.services import weight
    if not active():  # memory_choice is there only from 0028, and read only once notes have switched
        return not_allowed()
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
        if not keep:
            purge_notes(s, user_id)
        weight.invalidate(s, user_id)
        if row is None:
            row = MemoryChoice(user_id=user_id)
            s.add(row)
        row.keep, row.share, row.revision, row.updated_at = keep, share, current + 1, db.utcnow()
        s.flush()
        return {"keep": keep, "share": share, "revision": row.revision}


def purge_notes(s, user_id: int) -> None:
    """Every note of the person and its versions, any pilot row of theirs from before the switch, and the answers kept
    for their write keys (receipts carry no kind, so every kept answer goes, as weight.invalidate does). In the
    caller's transaction, under its lock."""
    from app.services import weight
    s.execute(erase(revisions).where(revisions.c.user_id == user_id))
    s.execute(erase(MemoryNote).where(MemoryNote.user_id == user_id).execution_options(synchronize_session=False))
    for model in (ContextVersion, ContextReceipt, ContextRecord, ContextPermission):
        s.execute(erase(model).where(model.user_id == user_id).execution_options(synchronize_session=False))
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
    """For the MCP wrapper: the gate of a note call, as gate(s, user) -> refusal or None. The wrapper runs it before
    a bad key, a delete the account does not allow or a limit is answered, and a write runs it again under the lock
    before its kept answer is looked up (weight.atomic). None for any other call, and always None with memory not
    switched. A note call: log, edit_entry, delete_entry or restore_entry with kind context, get_data with area
    context."""
    if not active() or not isinstance(sent, dict):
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


def view(note) -> dict:
    """A note as an answer shows it. exercise and family by the list's names; a note on one of the person's own
    exercises (its key own:<id>) by that exercise's name, read from the note's own session."""
    move = exercises.BY_KEY.get(note.exercise) if note.exercise else None
    family = exercises.FAMILIES.get(note.family) if note.family else None
    name = move.name if move else _own_name(note)
    return {"id": note.id, "revision": note.revision, "kind": note.kind, "subject": note.subject, "text": note.text,
            "exercise": name, "family": family[0].name if family else None,
            "body_region": note.body_region, "effective_on": _iso(note.effective_on), "for_date": _iso(note.for_date),
            "until": _iso(note.until), "state": note.state, "ended_on": _iso(note.ended_on),
            "superseded_by": note.superseded_by, "created_at": _iso(note.created_at),
            "updated_at": _iso(note.updated_at)}


def _own_name(note) -> str | None:
    """The name of the person's own exercise a note is keyed to (own:<id>), never another person's; None for any
    other key, or one whose exercise is gone."""
    from sqlalchemy.orm import object_session
    from app.models import Exercise
    from app.services import exercises_own
    own_id = exercises_own.note_id(note.exercise)
    s = object_session(note)
    if own_id is None or s is None:
        return None
    row = s.get(Exercise, own_id)
    return row.name if row is not None and row.user_id == note.user_id else None


class _OwnMove:
    """One of the person's own exercises as a note's read takes it: key own:<id>, no family, and the muscles of the
    lift on Spotter's list it is a kind of (none when it is linked to none), for a body region's match."""

    def __init__(self, own):
        from app.services import exercises_own
        self.key, self.family, self.name = exercises_own.note_key(own.id), None, own.name
        linked = exercises.BY_NAME.get(own.linked) if own.linked else None
        self.primary_muscles = linked.primary_muscles if linked else ()
        self.secondary_muscles = linked.secondary_muscles if linked else ()


def _names() -> list[str]:
    """The names a note's exercise is matched on: Spotter's list, then the person's own (rules.OWN, loaded)."""
    return [m.name for m in exercises.MOVEMENTS] + list(rules.OWN.get().names().values())


STORED = ("kind", "subject", "text", "exercise", "family", "body_region", "effective_on", "for_date", "until", "state",
          "ended_on", "superseded_by")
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


def _optional(value, field: str, allowed, errors: list):
    """A note's kind or subject with every store switched: none when it is left out, null or blank."""
    return None if _blank(value) else _choice(value, field, allowed, errors)


def says_about(sent: dict) -> bool:
    """Whether a new note's fields say what it is about (N9). False for subject life, whatever is beside it, and for no
    subject with none of SAYS_IT. Null and blank are not sent. Any other word, one Spotter does not take among them, is
    left to _choice. The note's text is never judged."""
    subject = sent.get("subject")
    if _blank(subject):
        return any(not _blank(sent.get(name)) for name in SAYS_IT)
    word = subject.strip().lower() if isinstance(subject, str) else None
    return word in ABOUT or word not in SUBJECTS


def _choice(value, field: str, allowed, errors: list, default=None):
    if value is None:
        if default is None:
            errors.append(rules.error("missing_field", f"A note needs {field}.",
                                      f"Send {field}: {', '.join(allowed)}.", field=field))
        return default
    if not isinstance(value, str) or value.strip().lower() not in allowed:
        errors.append(rules.error("invalid_field", f"{field} is not one Spotter takes.",
                                  f"Send {field}: {', '.join(allowed)}.", field=field))
        return None
    return value.strip().lower()


def _movement(name, errors: list):
    """(movement key, family key) of the lift or activity named, or (None, family) for a plain word whose candidates
    share one family."""
    if name is None:
        return None, None
    hit, word, candidates = rules.find_exercise(name, _names())
    own = rules.own_row(hit) if hit else None
    if own is not None:  # one of the person's own: its own key, in no family
        return _OwnMove(own).key, None
    if hit:
        move = exercises.BY_NAME[hit]
        return move.key, move.family
    families = {exercises.BY_NAME[c].family for c in candidates}
    if word and len(families) == 1 and None not in families:
        return None, families.pop()
    errors.append(rules.error("invalid_field", "exercise is not one name on the exercise list.",
                              "Send a name as list_exercises gives it, or leave exercise out.", field="exercise"))
    return None, None


def _region(value, errors: list):
    if value is None:
        return None
    word = " ".join(value.casefold().replace("_", " ").split()) if isinstance(value, str) else None
    word = REGION_WORDS.get(word, word)
    if word not in REGIONS:
        errors.append(rules.error("invalid_field", "body_region is not one Spotter takes.",
                                  f"Send one of: {', '.join(REGIONS)}.", field="body_region"))
        return None
    return word


def _values(data: dict, today: date, errors: list) -> dict:
    """A new note's columns from what a save sent, each problem in errors. Depends on what was sent alone."""
    unknown = [k for k in data if k not in SAVE_FIELDS and k != "key"]
    for name in unknown:
        errors.append(rules.error("invalid_field", f"'{rules.quote(name)}' is not a field of a note.",
                                  f"A note takes: {', '.join(SAVE_FIELDS)}.", field=rules.quote(name)))
    text = _text(data.get("text"), errors)
    if import_store.folded():
        kind = _optional(data.get("kind"), "kind", KINDS, errors)
        subject = _optional(data.get("subject"), "subject", SUBJECTS, errors)
    else:
        kind = _choice(data.get("kind"), "kind", KINDS, errors, default="fact")
        subject = _choice(data.get("subject"), "subject", SUBJECTS, errors)
    exercise, family = _movement(data.get("exercise"), errors)
    region = _region(data.get("body_region"), errors)
    effective = _day(data.get("date"), "date", errors) or today
    if effective > today:
        errors.append(rules.error("invalid_date", "date is after today.",
                                  "Send the day the note became true, today or earlier, or leave date out.",
                                  field="date"))
    for_date = _day(data.get("for_date"), "for_date", errors)
    until = _day(data.get("until"), "until", errors)
    if for_date is not None and kind != "intention":
        errors.append(rules.error("invalid_field", "for_date is for an intention.",
                                  "Send kind intention, or leave for_date out.", field="for_date"))
    if until is not None and until < effective:
        errors.append(rules.error("invalid_date", "until is before the note's date.",
                                  "Send until on or after date.", field="until"))
    if "allow_repeat" in data and type(data["allow_repeat"]) is not bool:
        errors.append(rules.error("invalid_field", "allow_repeat is true or false.", "Send true or false.",
                                  field="allow_repeat"))
    return dict(text=text, kind=kind, subject=subject, exercise=exercise, family=family, body_region=region,
                effective_on=effective, for_date=for_date, until=until)


def zone_problem(user, by: str = "claude") -> dict | None:
    """The refusal of a log on an account with no time zone, or None. An assistant is told the whole way out of it with
    every store switched (agent_text.NO_ZONE)."""
    if isinstance(users.zone_for(user.time_zone), ZoneInfo):
        return None
    fix = "Set it with update_settings."
    if by == "claude" and import_store.folded():
        from app import agent_text
        fix = agent_text.NO_ZONE
    return rules.error("time_zone_not_set", "A local time zone is needed.", fix)


# ---------------------------------------------------------------- a note on nothing, and its days

def _loose(note) -> bool:
    """A note on no exercise, family, body region or subject. Its kind does not count."""
    return note.exercise is None and note.family is None and note.body_region is None and note.subject is None


def _rides(note, today: date) -> bool:
    """Whether a loose note still comes with advice: LOOSE_DAYS days, its own day the first. today: the person's day
    now, whatever day a read asks about. A note dated after it (a flight west) rides."""
    return (today - note.effective_on).days < LOOSE_DAYS


def _end(note):
    """The last day a note is in the default read, or None: its until, else an intention's own day."""
    return note.until if note.until is not None else note.for_date if note.kind == "intention" else None


def _loose_line(note, today: date, by: str) -> str:
    """What a save's or an edit's summary says to the assistant of how long a loose note comes with advice; nothing for
    a note on something, for one that does not come with advice at all, and for the person's own page."""
    end = _end(note)
    if by == "web" or not _loose(note) or note.state != "active" or (end is not None and end < today):
        return ""
    from app import agent_text
    if not _rides(note, today):
        return " " + agent_text.LOOSE_PAST
    last = note.effective_on + timedelta(days=LOOSE_DAYS - 1)
    return " " + agent_text.LOOSE_RIDES.format(day=(last if end is None else min(last, end)).isoformat())


# ---------------------------------------------------------------- save, edit, delete, restore

def from_log(user_id: int, sent: dict, problems=()) -> dict:
    """log with kind context: details are the note's fields; date is the day it became true. parts and notes are
    refused, after the gate, so a refusal never says more than the choices let it. Every new note from an assistant
    comes through here and nothing else does, so here alone, with every store switched, it must say what it is about
    (says_about). problems: what the reader refused in the call (reading.Tidied.problems, reading.fill), answered with
    the rest and, as the rest is, after the gate."""
    problems = list(problems)
    for name in sent:
        if name not in LOG_TOP:
            problems.append(rules.error("invalid_field", f"'{rules.quote(name)}' is not a field of log.",
                                        "log with kind context takes details, date, allow_repeat and key.",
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
    if import_store.folded():
        data = {k: v for k, v in data.items() if k not in SAYS_IT or not _blank(v)}  # null and blank are not sent
        if not says_about(data):
            from app import agent_text
            problems.append(rules.error("ask_first", *agent_text.NOTE_ABOUT, field="subject"))
    return save(user_id, data, "claude", problems=problems)


def save(user_id: int, data, by: str = "claude", problems=()) -> dict:
    """A new note. See the module notes for what each pair of choices answers. supersedes: the id of the person's
    active note this one replaces, which goes to history with its end, today (sharing on, or the person's page)."""
    data, err = common.check_data(data)
    with db.session_scope() as s:
        user, refused = _open(s, user_id, "save", by)
        if user is None or refused is not None:
            return refused
        private = by == "claude" and not choices(s, user_id)["share"]
        errors = list(problems) + ([err] if err else [])
        today = users.today_for(user)
        values = _values(data, today, errors)
        if private and data.get("supersedes") is not None:  # never looked up: no stored id answers here
            errors.append(rules.error("invalid_field", "supersedes needs notes shared with Claude.",
                                      "Leave supersedes out: the person ends the old note on Settings.",
                                      field="supersedes"))
        if errors:
            return rules.combine(errors)
        zone = zone_problem(user, by)
        if zone:
            return zone
        old = None
        if data.get("supersedes") is not None:
            old = _owned(s, user_id, data["supersedes"])
            if old is None or old.state != "active":
                return _not_found()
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
            s.flush()
        if private:
            return saved_privately()
        summary = "Note saved." + (" The note it replaces is kept as history." if old is not None else "")
        summary += _loose_line(note, today, by)
        return {"kind": "context", "id": note.id, "duplicate": False, "note": view(note), "summary": summary}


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
    """A correction of a note, with its revision: its text, kind (sent as note_kind), subject, exercise (its family
    follows it), body_region, date (the day it became true), an intention's for_date, until, or state. exercise,
    body_region, for_date and until sent as null clear them, and with every store switched so do note_kind and subject.
    A field left out stays; the note's day never moves with another field. state: resolved for a fact, constraint or preference no
    longer true, done or cancelled for an intention, active to open it again; an end dates it today (ended_on). The
    note as it would stand is checked as a save checks it: for_date only on an intention, until not before the date,
    an end that fits the kind. A replaced note's fields can be corrected, but it is never opened again. The note as
    it stood is kept (_keep_version)."""
    changes, err = common.check_data(changes)
    with db.session_scope() as s:
        user, refused = _open(s, user_id, "change", by)
        if user is None or refused is not None:
            return refused
        if err:
            return err
        unknown = [k for k in changes if k not in (*EDIT_FIELDS, "revision")]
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
        word = _optional if import_store.folded() else _choice
        if "text" in changes:
            new["text"] = _text(changes["text"], errors)
        if "note_kind" in changes:
            new["kind"] = word(changes["note_kind"], "note_kind", KINDS, errors)
        if "subject" in changes:
            new["subject"] = word(changes["subject"], "subject", SUBJECTS, errors)
        if "exercise" in changes:
            new["exercise"], new["family"] = _movement(changes["exercise"], errors)
        if "body_region" in changes:
            new["body_region"] = _region(changes["body_region"], errors)
        if "state" in changes:
            new["state"] = _choice(changes["state"], "state", ("active", *ENDS), errors)
            if new["state"] is not None and note.state == "superseded":
                errors.append(rules.error("invalid_field", "A replaced note stays history.",
                                          "Save a new note instead.", field="state"))
        if "for_date" in changes:
            new["for_date"] = _day(changes["for_date"], "for_date", errors)
        if "until" in changes:
            new["until"] = _day(changes["until"], "until", errors)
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
            kindless = merged["kind"] is None
            errors.append(rules.error("invalid_field", f"state {merged['state']} is not for a note " +
                                      ("with no kind." if kindless else f"of kind {merged['kind']}."),
                                      f"resolved ends a fact, constraint{', ' if kindless else ' or '}preference"
                                      f"{' or a note with no kind' if kindless else ''}; done or cancelled an "
                                      "intention.", field="state" if "state" in changes else "note_kind"))
        if merged["for_date"] is not None and merged["kind"] != "intention":
            errors.append(rules.error("invalid_field", "for_date is for an intention.",
                                      "Send note_kind intention, or for_date null.",
                                      field="for_date" if "for_date" in changes else "note_kind"))
        if merged["until"] is not None and merged["until"] < merged["effective_on"]:
            errors.append(rules.error("invalid_date", "until is before the note's date.",
                                      "Send until on or after date.", field="until" if "until" in changes else "date"))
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
        names = list(dict.fromkeys(SENT_AS.get(k, k) for k in changed))
        return {"kind": "context", "id": note.id, "changed": names, "before": before, "after": view(note),
                "summary": ("Note updated." if changed else "Nothing changed.") + _loose_line(note, today, by)}


SENT_AS = {"effective_on": "date", "kind": "note_kind", "family": "exercise"}  # a column by the field an edit sends


def delete(user_id: int, note_id, by: str = "claude", confirm=None, may_delete=None, revision=None) -> dict:
    """A note set aside, as delete_entry sets aside an entry: through the assistant a preview first, by the
    person's delete choice (a Spotter page by default, or a confirm code in the chat). restore_entry brings it back.
    Erasing it for good is the person's, on Settings."""
    from app.services import entries, weight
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
        if by == "claude" and not user.delete_in_chat:
            page = {"delete": links.delete_page("context", note.id)}
            if confirm is not None:
                return {**rules.error(*entries.ON_PAGE), "links": page}
            return {"kind": "context", "id": note.id, "deleted": False, "dry_run": True, "entry": view(note),
                    "note": entries.LINK_NOTE, "links": page}
        if by == "claude":
            code = entries.confirm_code(user_id, "context", note)
            code = hashlib.sha256(f"{code}|{weight._authority(s, user)}|{note.revision}".encode()).hexdigest()[:12]
            if confirm != code:
                return {"kind": "context", "id": note.id, "deleted": False, "dry_run": True, "entry": view(note),
                        "confirm": code, "note": entries.PREVIEW_NOTE if confirm is None else entries.MISMATCH_NOTE}
        note.revision += 1
        note.deleted_at = note.updated_at = max(db.utcnow(), note.updated_at + timedelta(microseconds=1))
        s.flush()
        out = {"kind": "context", "id": note.id, "deleted": True, "entry": view(note),
               "note": "Deleted. restore_entry with the same kind and id brings it back."}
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
        values = json.loads(newest.snapshot)
        _keep_version(s, note, by, "undo")
        for name in STORED:
            value = values.get(name)
            setattr(note, name, date.fromisoformat(value) if name in DATES and value else value)
        s.flush()
        return {**out, "entry": view(note), "undone": True, "duplicate": False, "before": before,
                "summary": "Note: the edit was undone."}


# ---------------------------------------------------------------- reads

def _movements(name):
    """The movements a read names: one for a name or an alias, the candidates of a plain word; (moves, refusal)."""
    if name is None:
        return (), None
    hit, word, candidates = rules.find_exercise(name, _names())
    own = rules.own_row(hit) if hit else None
    if own is not None:
        return (_OwnMove(own),), None
    if hit:
        return (exercises.BY_NAME[hit],), None
    if word:
        return tuple(exercises.BY_NAME[c] for c in candidates), None
    return (), rules.error("invalid_field", "exercise is not one name on the exercise list.",
                           "Send a name as list_exercises gives it, or leave exercise out.", field="filters.exercise")


def _shown(note, day: date, history: bool) -> bool:
    """In the default read: active, and not past its until, nor an intention for a day gone by. history: all."""
    if history:
        return True
    if note.state != "active":
        return False
    end = _end(note)
    return end is None or end >= day


def _matches(note, moves, subject, found: bool) -> bool:
    """Whether a note fits the lifts or the subject asked. A loose note is on nothing, so it fits every question, but
    only when found: while it rides, or in a read by words or days."""
    if _loose(note):
        return found
    if not moves:  # a note on a lift or a body part that names no subject is never ruled out by the one asked
        return subject is None or note.subject in (None, subject)
    keys = {m.key for m in moves}
    families = {m.family for m in moves if m.family}
    muscles = {x for m in moves for x in (*m.primary_muscles, *m.secondary_muscles)}
    if note.exercise in keys or (note.family is not None and note.family in families):
        return True
    if note.body_region is not None and set(REGIONS.get(note.body_region, ())) & muscles:
        return True
    general = note.exercise is None and note.family is None and note.body_region is None
    return general and note.subject in ((subject,) if subject else LIFT_SUBJECTS)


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


def relevant(user_id: int, *, exercise=None, subject=None, on=None, history=False, query=None, from_date=None,
             to_date=None, cursor=None, session=None, by="claude", budget: int | None = None) -> dict:
    """The notes that fit a question, a page at a time. See the module notes. query: words the note's text must hold,
    each of them; from_date, to_date: dates its effective_on must be within. Any of the three also finds a loose note
    whose days are past. Returns {area, relevant, returned, unread_constraints, complete, cursor (when more), exercises
    (the lifts a named one was read as), summary}."""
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
        common.own(s, user_id)  # the person's own exercises, which a note may be on (rules.OWN)
        moves, error = _movements(exercise)
        if error:
            return error
        if subject is not None and subject not in SUBJECTS:
            return rules.error("invalid_field", "subject is not one Spotter takes.",
                               f"Send subject: {', '.join(SUBJECTS)}.", field="filters.subject")
        today = users.today_for(user)
        day = on or today
        words = _fold(query or "").split()
        searched = bool(words) or from_date is not None or to_date is not None
        # One read of every note of the person's, deleted ones too: the page is picked from the live ones and the
        # cursor's digest worked out from the same rows (_digest).
        rows = s.scalars(select(MemoryNote).where(MemoryNote.user_id == user_id)
                         .execution_options(populate_existing=True)).all()
        live = [n for n in rows if n.deleted_at is None and _shown(n, day, history)]
        picked = sorted((n for n in live if _matches(n, moves, subject, searched or _rides(n, today))
                         and _found(n, words, from_date, to_date)), key=_rank)
        asked = {"exercise": [m.key for m in moves], "subject": subject, "on": day.isoformat(), "history": history}
        if import_store.folded():  # today too: past midnight the same question may draw from other notes
            asked.update(query=words, from_date=_iso(from_date), to_date=_iso(to_date), today=today.isoformat())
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
        unread = sum(1 for n in rest if n.kind == "constraint" and n.state == "active")
        out = {"area": "context", "relevant": page, "returned": len(page), "unread_constraints": unread,
               "complete": not rest}
        if rest:
            out["cursor"] = _cursor(digest, offset + len(page))
        if moves:
            out["exercises"] = [m.name for m in moves]
        out["summary"] = (f"{len(page)} note{'s' if len(page) != 1 else ''} on this page." +
                          ("" if not rest else f" More remain, {unread} of them constraints: read on with cursor "
                                               "before advising." if unread else " More remain: send cursor."))
        if not searched and any(_loose(n) and not _rides(n, today) for n in live):
            from app import agent_text
            out["summary"] += " " + agent_text.OLDER_LOOSE
        return out


def fitting(user_id: int, *, exercise=None, subject=None) -> dict:
    """The notes that ride on an answer asked with context true (Stage 8: get_progress, the plateau review through it,
    get_trends and get_goals, with every store switched): {context, context_complete[, context_cursor,
    context_filters]}, or {} (nothing to add). Through the one gate, as get_data with area context reads them
    (relevant), whole and inside BUDGET; the cursor and its filters read on in get_data with area context. exercise:
    the lift asked about, read as relevant reads it; a name relevant does not take (a cardio activity, climbing) reads
    as subject training. {} with keep off, share off, nothing that fits, or any refusal: the answer is then the same
    bytes as one not asked, with no count, id or hint. The choices are read again before it returns, so share turned
    off meanwhile adds nothing; the MCP wrapper's authority check runs on the whole reply after (weight.shared_authority,
    which carries the choices), as for a get_data read of area context."""
    if not active():
        return {}
    if exercise is not None:
        with db.new_session() as s:
            common.own(s, user_id)  # the person's own exercises, which a note may be on (rules.OWN)
    if exercise is not None and _movements(exercise)[1] is not None:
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


HEADINGS = {"constraint": "Constraints", "intention": "Intentions", "fact": "Facts", "preference": "Preferences",
            None: "Other notes"}


def markdown(answer: dict) -> str:
    """The notes of one read as Markdown, built for this request and never stored: a heading a kind, a line a note,
    its text whole, a line after its first indented."""
    lines, heading = ["# Notes"], ""  # no kind's own word, and not the None of a note with no kind
    for note in answer["relevant"]:
        if note["kind"] != heading:
            heading = note["kind"]
            lines += ["", f"## {HEADINGS[heading]}", ""]
        about = ", ".join(x for x in (note["subject"], note["exercise"], note["body_region"]) if x)
        dated = f"since {note['effective_on']}" + (f", until {note['until']}" if note["until"] else "") + (
            f", {note['state']} {note['ended_on']}" if note["state"] != "active" else "")
        text = note["text"].replace("\n", "\n  ")
        about = f"{about}; " if about else ""
        lines.append(f"- {text} ({about}{dated}; id {note['id']}, revision {note['revision']})")
    return "\n".join(lines) + "\n"


def _page_order(note):
    """The page's and the download's order: by kind, as a read ranks them, then newest effective_on, then id."""
    return _order(note.kind), -note.effective_on.toordinal(), note.id


def own_notes(user_id: int, today: date | None = None, session=None) -> dict | None:
    """The person's own page (Settings), which needs keep only: every note of theirs, each as view() gives it with
    source and deleted_at, in three parts: active (in the default read today), history (ended, replaced, or past
    its until or its day) and deleted. None with keep off, or with memory not switched. A read: no lock, no write.
    today and session: the day and the open session of a caller that reads several things at one moment."""
    if not active():
        return None
    with nullcontext(session) if session is not None else db.new_session() as s:
        user = s.get(User, user_id)
        if user is None or not choices(s, user_id)["keep"]:
            return None
        day = today or users.today_for(user)
        rows = sorted(s.scalars(select(MemoryNote).where(MemoryNote.user_id == user_id)), key=_page_order)
        out = {"active": [], "history": [], "deleted": []}
        for note in rows:
            part = "deleted" if note.deleted_at is not None else "active" if _shown(note, day, False) else "history"
            out[part].append({**view(note), "source": note.source, "deleted_at": _iso(note.deleted_at)})
        return out


def own_note(user_id: int, note_id) -> dict | None:
    """One live note of the person's, for the delete page a note's links.delete names: as own_notes gives it, or
    None (keep off, another person's, deleted, missing, or memory not switched)."""
    if not active() or type(note_id) is not int:
        return None
    with db.new_session() as s:
        if not choices(s, user_id)["keep"]:
            return None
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
    versions still kept (90 days), each snapshot as the JSON it holds. In the export's own transaction."""
    row = s.get(MemoryChoice, user_id)
    kept = None if row is None else {"keep": row.keep, "share": row.share, "revision": row.revision,
                                     "updated_at": _iso(row.updated_at)}
    columns = [c for c in MemoryNote.__table__.c if c.name != "user_id"]
    notes = [{c.name: _iso(v) if hasattr(v, "isoformat") else v for c, v in zip(columns, line)}
             for line in s.execute(select(*columns).where(MemoryNote.user_id == user_id).order_by(MemoryNote.id))]
    since = db.utcnow() - timedelta(days=common.VERSION_DAYS)
    earlier = [{"note_id": r.note_id, "revision": r.revision, "at": _iso(r.at), "actor": r.actor, "action": r.action,
                "snapshot": json.loads(r.snapshot)}
               for r in s.execute(select(revisions).where(revisions.c.user_id == user_id, revisions.c.at >= since)
                                  .order_by(revisions.c.note_id, revisions.c.revision))]
    return {"choices": kept, "notes": notes, "revisions": earlier}


def read(user_id: int, data: dict, session=None, budget: int | None = None) -> dict:
    """get_data with area context: filters exercise, subject, on and history, cursor, and view markdown; with every
    store switched, the filter query too, and get_data's own from_date and to_date, the days a note is dated within.
    The gate first, so a refusal never says more than the choices let it. session: a batched get_data's snapshot (its queries'
    one moment); budget: the bytes of notes this read may send, less than BUDGET when other queries share the answer."""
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
        errors, folded = [], import_store.folded()
        known, days = (FOLDED_FILTERS, ("from_date", "to_date")) if folded else (FILTERS, ())
        for name in data:
            if name not in ("area", "filters", "cursor", "view", *days):
                errors.append(rules.error("invalid_field", f"area context does not take {rules.quote(name)}.",
                                          f"Send filters ({', '.join(known)}), {''.join(f'{d}, ' for d in days)}"
                                          "cursor and view.", field=rules.quote(name)))
        filters = data.get("filters") or {}
        if not isinstance(filters, dict):
            errors.append(rules.error("invalid_field", "filters must be an object.",
                                      "Send filters such as {\"exercise\": \"Bench Press\"}.", field="filters"))
            filters = {}
        for name in filters:
            if name not in known:
                errors.append(rules.error("invalid_field", f"{rules.quote(name)} is not a filter of area context.",
                                          f"Filter by {', '.join(known)}.", field=f"filters.{rules.quote(name)}"))
        view_sent = data.get("view")
        if view_sent not in (None, "markdown"):
            errors.append(rules.error("invalid_field", "view is markdown or left out.", "Send view markdown.",
                                      field="view"))
        history = filters.get("history", False)
        if type(history) is not bool:
            errors.append(rules.error("invalid_field", "filters.history is true or false.", "Send true or false.",
                                      field="filters.history"))
        on = _day(filters.get("on"), "filters.on", errors)
        query = filters.get("query") if folded else None
        if query is not None and not (isinstance(query, str) and 1 <= len(query.strip()) <= QUERY_MAX):
            errors.append(rules.error("invalid_field", f"filters.query is words to find, 1 to {QUERY_MAX} characters.",
                                      "Send a word or two the note's text holds, or leave query out.",
                                      field="filters.query"))
        first, last = (_day(data.get(name) if folded else None, name, errors) for name in ("from_date", "to_date"))
        if first is not None and last is not None and first > last:
            errors.append(rules.error("invalid_date", "from_date is after to_date.",
                                      "Send from_date on or before to_date.", field="from_date"))
        exercise, subject = filters.get("exercise"), filters.get("subject")
        if exercise is not None and not isinstance(exercise, str):
            errors.append(rules.error("invalid_field", "filters.exercise is a name.", "Send one name.",
                                      field="filters.exercise"))
            exercise = None
        cursor = data.get("cursor")
        if cursor is not None and not isinstance(cursor, str):
            return _stale_cursor()
        if errors:
            return rules.combine(errors)
        answer = relevant(user_id, exercise=exercise, subject=subject, on=on, history=history, query=query,
                          from_date=first, to_date=last, cursor=cursor, session=s, budget=budget)
        if "error" in answer or view_sent is None:
            return answer
        text = markdown(answer)
        return {"area": "context", "view": "markdown", "markdown": text,
                **{k: answer[k] for k in ("returned", "unread_constraints", "complete", "cursor", "exercises")
                   if k in answer}, "summary": answer["summary"]}
