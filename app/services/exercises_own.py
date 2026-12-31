"""A person's own exercises and their own names for exercises (Stage 9, package PX-A).

A name Spotter does not know is kept as the person wrote it and tracked as their own exercise, made here on the
person's own say (the import page, or the assistant on their yes), or by the log, routine or goal that names it first
(new_names, keeping). Never on a guess: a name that may be a listed one is asked about. It is never merged into a
shared lift by a guess: its bests, records, progress and goals are its own.

    create(user_id, name, records, linked_to=None, by="claude", *, kind="lift")
        A new own exercise. records: what a set of an own lift records, "reps" (weight and reps, the default), "time"
        or "distance and time"; none for cardio (kind "cardio"), which gets no calorie estimate. linked_to: one
        shared exercise of the same kind it is a kind of, for its category, muscles and region in coverage only.
    rename(user_id, exercise, name, by="claude")
    link(user_id, exercise, linked_to, by="claude")      linked_to None takes the link off
    set_muscles(user_id, exercise, main, also=None, given="estimate", by="claude", *, over=False)
        The muscles an own lift works most and those that help, of Spotter's 17 (rules.works says when they count). given:
        said, by the person, or estimate, worked out by their assistant. Without over, what is there is never written over.
        With over and no main, nothing is known of it again. give_muscles is the same for a row that is held already.
    undo_muscles(s, row, by)                             the last change taken back, when it was to the muscles
    works_words(name)                                    what a lift works, as a sentence
    hide(user_id, exercise, by="claude")
        Deleted when nothing points at it (no set, cardio entry, goal, routine, note or kept version of one); else
        hidden: never matched again, its entries still read.
    merge_into(user_id, exercise, into, by="claude")
        On the person's yes only: every set, cardio entry, goal, routine item, note and name of theirs that points at
        the own exercise points at `into` instead, in one transaction; the own exercise is hidden and its name kept as
        a name of theirs for `into`. Each entry moved keeps its version and moves to its next revision.
    alias(user_id, words, exercise, by="claude")
        The person's own words for an exercise, shared or their own, matched before anything else (rules.find_exercise).
        exercise None takes the name off.
    mergeable(user_id)
        A read: the own exercises whose name Spotter's list now takes, each with the shared one, to offer a merge.

Package PX-B adds the ways in that make one on the person's say:
    keep_named(user_id, wanted, by)
        wanted: [(name, kind, records, linked_to)], each name as a log, an import or the import page sends it.
        Each made through create, in turn; one that is the person's own already is left as it is, and one that
        Spotter's list takes is left to that one and said (pick 5). {made: [items, each with brought_back], said:
        [each one's line][, taken: [those of the names left to a listed one]]} or the first refusal. A lift with no
        linked_to is a kind of the one listed lift its name holds (rules.kind_of). Its callers run it in all_or_none, with what they write after it,
        so a refusal of any part keeps none of the names made.
    new_names(user_id, sent, kind)
        A read: the names of a call that are of no exercise yet, which the call then keeps (mcp_server.with_new_names).
    keeping(user_id, named, work, by)
        work(), a routine's or a goal's save, with each new name of named, [(name, kind, records)], kept first. One
        transaction: a refused save keeps no name. records_of(parts) says what the sets of a lift record.
    word_for(user_id, words, exercise, by)
        What a word of theirs is: an own exercise merged into another, or a name of theirs for one (alias).
    sent_names(value, field) -> ([names], None) | (None, refusal)
        log's details.own and import_entries' own as sent: a name, or a list of 1 to OWN_NAMES_MOST names.
    own_lift_names(user_id)
        A read: the person's own lifts by name, hidden ones too, for their pages' addresses.
    listing(user_id)
        A read for the person's own page: their own exercises (hidden ones too) with what each records, its link,
        whether it is hidden, what it works (a lift) and their names for it, their other names, the merges to offer and
        Spotter's names a link or a name may point at.

exercise and into: an id, or a name as written (an own exercise by its exact name; into by the person's list).
Each write locks the account first (common.lock_user), checks the write limit, then the person's consent to change
health data by that channel, refuses at the cap and on a name the list already takes (the shared one is used, and the
answer says so), and keeps the row's version in fitness_revision (kind exercise or exercise_alias) before it changes,
as the plan store's changes are kept. Answers: {exercise | alias, summary} or {error, message, fix}."""
import json
import logging

from sqlalchemy import and_, delete, func, or_, select

from app import db, exercises as exercise_list, fitness_store, formatting, import_store, pieces, rules
from app.memory_store import MemoryNote
from app.models import Exercise, ExerciseAlias
from app.services import things, weight
from app.services.common import (
    add_version, check_by, check_write_limit, exercises, keep_version, lock_user, newest_version, no_account, own, row_dict,
    turn,
)
from app.services.lifts import _joined
from migrations.exercise_v2 import NAME_LENGTH, RECORDS, WORDS_LENGTH
from migrations.notebook_v1 import names, written
from migrations.things_v1 import MUSCLES

log = logging.getLogger(__name__)

KINDS = ("lift", "cardio")
CAP = 500  # the most own exercises a person holds, hidden ones too: the owner's pick 10 was 200; 500 is the lead's pick
# (2026-12-21), the most own names one send of the import page may keep (import_file.OWN_SENT), so any one file fits
NAMES_CAP = 1_000  # the most own names (aliases) a person holds: a cap of this package's, named as one
NOT_LINKED = "not linked"  # the category of an own exercise linked to no shared one: a missing value, said so
NOTE_KEY = "own:{}"  # a note's lift key for an own exercise: no shared key holds ":" (exercises.key_of)
REVISION_KIND, ALIAS_KIND = "exercise", "exercise_alias"


def note_key(exercise_id: int) -> str:
    return NOTE_KEY.format(exercise_id)


def _about_own(exercise_id: int):
    """The SQL of a note that is about this own exercise: its name among those the note is about."""
    return MemoryNote.about.contains(f'"lift:{note_key(exercise_id)}"', autoescape=True)


def note_id(key) -> int | None:
    """The own exercise's id a note's key names (own:<id>); None for a shared key or none."""
    if not isinstance(key, str) or not key.startswith("own:") or not key[4:].isdigit():
        return None
    return int(key[4:])


def _item(e: Exercise, mine: rules.Own) -> dict:
    """An own exercise as these answers give it."""
    row = mine.rows.get(e.name)
    return {"id": e.id, "name": e.name, "kind": e.kind, "records": e.records,
            "linked_to": row.linked if row is not None else None, "hidden": bool(e.retired), "revision": e.revision}


def _keep(s, row, kind: str, by: str, extra: dict | None = None, why: str = "edit") -> None:
    """The row as it stands kept as its newest version in fitness_revision (common.add_version, which drops the
    versions past the limit), and the row moved to its next revision: keep_version's way, for a row that is no entry."""
    before = row_dict(row, ("id", "user_id"))
    if extra:
        before.update(extra)
    add_version(s, fitness_store.Revision, kind, row, before, by, why)
    turn(row)
    s.flush()


def _write(user_id: int, by: str, work) -> dict:
    """work(s, user) inside the account lock, after the write limit and the consent check. A
    refusal keeps nothing of work. Inside a caller's transaction (all_or_none, a web write) work is a savepoint of it:
    a refusal takes back this write alone, and what the caller wrote before it stays for the caller to keep or not."""
    err = check_by(by)
    if err:
        return err
    with db.session_scope() as s:
        nested = db.transaction.get() is s
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        if not weight._allowed(s, user, by):
            return weight._refused()
        point = s.begin_nested() if nested else None
        out = work(s, user)
        if "error" in out:
            point.rollback() if point is not None else s.rollback()
        elif point is not None:
            point.commit()
        return out


def all_or_none(user_id: int, work, refused=lambda out: "error" in out, first=None) -> dict:
    """work() with every write it makes in one transaction under the account lock: an answer refused (by default, one
    with an error) keeps none of them. The own exercises and names an import makes for its rows, and the rows'
    preview, go together: a refusal of any part leaves nothing made (the cap reached at the third name, a unit
    refused after the names). first(s), when given, runs right after the account lock and before work: the stage
    hold (import_file._one_stage). The lock order everywhere is the account, then the hold (P6)."""
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if first is not None:
            first(s)
        token = db.transaction.set(s) if db.transaction.get() is None else None
        held = s.info.get("locked_account")
        s.info["locked_account"] = user
        try:
            out = work()
        finally:
            if token is not None:
                db.transaction.reset(token)
            if held is None:
                s.info.pop("locked_account", None)
        if refused(out):
            s.rollback()
        return out


def _name(value, field: str = "name") -> tuple[str | None, dict | None]:
    """A name as the person wrote it, its spaces folded: 1 to 64 characters on one line, holding a letter or a
    number."""
    kept, err = rules.required_text(value, field, limit=NAME_LENGTH)
    if err:
        return None, err
    if any(ch in kept for ch in "\n\r\t"):
        return None, rules.error("invalid_field", f"{field} must be one line.", f"Send {field} on one line.")
    kept = " ".join(kept.split())
    if not rules.name_key(kept) or not exercise_list.key_of(kept) or len(exercise_list.key_of(kept)) > NAME_LENGTH:
        return None, rules.error("invalid_field", f"{field} '{rules.quote(kept)}' holds no letter or number.",
                                 f"Send {field} with a letter or a number.")
    return kept, None


def _shared_rows(s, kind: str | None = None, retired: bool = True) -> list[Exercise]:
    query = select(Exercise).where(Exercise.user_id.is_(None))
    if not retired:
        query = query.where(Exercise.retired.is_(False))
    if kind is not None:
        query = query.where(Exercise.kind == kind)
    return list(s.scalars(query))


def _taken(s, name: str, mine: rules.Own, user_id: int, exercise_id: int | None = None) -> dict | None:
    """name_taken when Spotter's list, or the person's own, already takes this name (pick 5), else None. A shared
    name, alias, "Name (Equipment)" form or plain word the matcher takes: the shared one is used, and the answer says
    so. A lift Spotter no longer lists, by its exact name, is taken too. exercise_id: the own exercise being renamed,
    which may keep its own name."""
    key = rules.name_key(name)
    shared = _shared_rows(s)
    live = [e.name for e in shared if not e.retired]
    with rules.owning(rules.NO_ONE):
        hit, word, candidates = rules.find_exercise(name, live)
    if hit is not None:
        return rules.error("name_taken", f"'{rules.quote(name)}' is Spotter's {hit}: that one is used.",
                           f"Log it as {hit}. Nothing was made.", exercise=hit)
    if word is not None:
        return rules.error("name_taken", f"'{rules.quote(name)}' names Spotter's {rules.either(candidates)}.",
                           f"Ask the person which, and log it as that one. Nothing was made.",
                           closest=list(candidates))
    retired = next((e.name for e in shared if e.retired and rules.name_key(e.name) == key), None)
    if retired is not None:
        return rules.error("name_taken", f"'{rules.quote(name)}' is a lift Spotter used to list.",
                           "Choose another name. Nothing was made.")
    stored = exercise_list.key_of(name)  # the key a row is stored by, one a person's: it folds more than name_key
    for row in mine.rows.values():
        if row.id == exercise_id:
            continue
        if rules.name_key(row.name) == key:
            return rules.error("name_taken", f"'{rules.quote(name)}' is already one of the person's own exercises"
                                             f"{', hidden' if row.hidden else ''}.",
                               "Use that one, or choose another name. Nothing was made.", exercise=row.name)
        if exercise_list.key_of(row.name) == stored:  # "Zorbo (Machine)" and "Zorbo - Machine": one stored key
            return rules.error("name_taken", f"'{rules.quote(name)}' is already one of the person's own exercises, "
                                             f"as {rules.quote(row.name)}{', hidden' if row.hidden else ''}.",
                               "Use that one, or choose another name. Nothing was made.", exercise=row.name)
    target = mine.aliases.get(key)
    if target is not None and (exercise_id is None or mine.rows.get(target) is None
                               or mine.rows[target].id != exercise_id):
        return rules.error("name_taken", f"'{rules.quote(name)}' is already the person's name for {target}.",
                           "Choose another name. Nothing was made.", exercise=target)
    return None


def _linked(s, value, kind: str) -> tuple[Exercise | None, dict | None]:
    """The shared exercise of this kind an own one is a kind of, by its name or alias; a plain word asks which."""
    rows = {e.name: e for e in _shared_rows(s, kind, retired=False)}
    with rules.owning(rules.NO_ONE):
        hit, _ = rules.match_exercise(value, list(rows))
        if hit is None:
            err = rules.unknown_exercise(value, list(rows), "linked_to: ")
            return None, {**err, "fix": f"{err['fix']} Or leave linked_to out."}
    return rows[hit], None


def _owned(s, user_id: int, exercise) -> Exercise | None:
    """The person's own exercise by its id or its exact name (name_key), hidden ones too; None for anything else,
    another person's included."""
    query = select(Exercise).where(Exercise.user_id == user_id)
    if isinstance(exercise, int) and not isinstance(exercise, bool):
        return s.scalar(query.where(Exercise.id == exercise))
    if not isinstance(exercise, str) or not rules.name_key(exercise):
        return None
    key = rules.name_key(exercise)
    return next((e for e in s.scalars(query) if rules.name_key(e.name) == key), None)


def _not_own(exercise) -> dict:
    shown = rules.quote(exercise) if isinstance(exercise, str) else "That id"
    return rules.error("not_found", f"{shown} is not one of the person's own exercises.",
                       "Use a name or an id of their own, as list_exercises marks them.")


# ---------------------------------------------------------------- writes

def create(user_id: int, name, records=None, linked_to=None, by: str = "claude", *, kind: str = "lift") -> dict:
    def work(s, user):
        mine = own(s, user.id)
        errors = []
        kept, err = _name(name)
        errors += [err] if err else []
        if kind not in KINDS:
            errors.append(rules.error("invalid_field", f"kind '{rules.quote(kind)}' is not one of lift or cardio.",
                                      "Send kind lift or cardio."))
        what = records
        if kind == "lift":
            what = "reps" if records in (None, "") else records
            if what not in RECORDS:
                errors.append(rules.error("invalid_field", f"records '{rules.quote(records)}' is not one Spotter takes.",
                                          f"Send records: {', '.join(RECORDS)}."))
        elif kind == "cardio" and records not in (None, ""):
            errors.append(rules.error("invalid_field", "A cardio activity records its minutes and distance: send no "
                                                       "records.", "Leave records out for cardio."))
            what = None
        else:
            what = None
        link = None
        if linked_to not in (None, "") and kind in KINDS:
            link, err = _linked(s, linked_to, kind)
            errors += [err] if err else []
        if errors:
            return rules.combine(errors)
        hidden = next((r for r in mine.rows.values() if r.hidden and rules.name_key(r.name) == rules.name_key(kept)
                       and r.kind == kind and r.records == what), None)
        named = mine.aliases.get(rules.name_key(kept)) if hidden is not None else None
        if named is not None and named != hidden.name:
            # Merged before: its name is the person's name for the exercise it went into, and a set logged by that
            # name goes there. Shown again with the name still pointing there, it would be shown and never logged.
            return rules.error("name_taken", f"{hidden.name} was merged into {named}, and '{rules.quote(kept)}' is "
                                             f"the person's name for {named} now. Take that name off first to show "
                                             f"{hidden.name} again.",
                               f"Take the name '{rules.quote(kept)}' off first. Nothing was changed.", exercise=named)
        if hidden is not None:  # the same exercise, hidden before: brought back, as it was
            row = s.get(Exercise, hidden.id)
            _show(s, row, by)
            if link is not None:
                row.linked_id, row.category = link.id, link.category
            s.flush()
            mine = own(s, user.id)
            return {"exercise": _item(row, mine), "brought_back": True,
                    "summary": f"{row.name} is one of the person's own exercises again."}
        err = _taken(s, kept, mine, user.id)
        if err:
            return err
        held = s.scalar(select(func.count()).select_from(Exercise).where(Exercise.user_id == user.id))
        if held >= CAP:
            return rules.error("too_many_exercises", f"The person has {CAP} own exercises, the most Spotter keeps.",
                               "Hide or merge one first. Nothing was made.")
        now = db.utcnow()
        row = Exercise(key=exercise_list.key_of(kept), name=kept, kind=kind,
                       category=link.category if link is not None else NOT_LINKED, met=None, compendium_code=None,
                       retired=False, user_id=user.id, scope=user.id, records=what,
                       linked_id=link.id if link is not None else None, revision=1, created_at=now, updated_at=now)
        s.add(row)
        s.flush()
        mine = own(s, user.id)
        records_said = f", recording {what}" if what else ""
        link_said = f", a kind of {link.name}" if link is not None else ""
        no_estimate = " It gets no calorie estimate." if kind == "cardio" else ""
        return {"exercise": _item(row, mine),
                "summary": f"Made {kept}, the person's own {kind}{records_said}{link_said}.{no_estimate}"}
    return _write(user_id, by, work)


def rename(user_id: int, exercise, name, by: str = "claude") -> dict:
    """A new name for an own exercise. The person's routines that name it follow, each keeping its version."""
    def work(s, user):
        row = _owned(s, user.id, exercise)
        if row is None:
            return _not_own(exercise)
        kept, err = _name(name)
        if err:
            return err
        if kept == row.name:
            return rules.error("nothing_to_change", f"{row.name} already has that name.", "Send a new name.")
        mine = own(s, user.id)
        err = _taken(s, kept, mine, user.id, exercise_id=row.id)
        if err:
            return err
        was = row.name
        _keep(s, row, REVISION_KIND, by)
        row.name, row.key = kept, exercise_list.key_of(kept)
        s.flush()
        _rename_in_routines(s, user.id, {was: kept}, by)
        mine = own(s, user.id)
        return {"exercise": _item(row, mine), "summary": f"{was} is now {kept}."}
    return _write(user_id, by, work)


def link(user_id: int, exercise, linked_to, by: str = "claude") -> dict:
    """The shared exercise an own one is a kind of, for coverage only; None takes the link off."""
    def work(s, user):
        row = _owned(s, user.id, exercise)
        if row is None:
            return _not_own(exercise)
        target = None
        if linked_to not in (None, ""):
            target, err = _linked(s, linked_to, row.kind)
            if err:
                return err
        if (target.id if target else None) == row.linked_id:
            return rules.error("nothing_to_change", f"{row.name} is already linked that way.", "Send another link.")
        _keep(s, row, REVISION_KIND, by)
        row.linked_id = target.id if target else None
        row.category = target.category if target else NOT_LINKED
        s.flush()
        mine = own(s, user.id)
        said = f"{row.name} is a kind of {target.name}, for coverage only: its bests stay its own." if target \
            else f"{row.name} is linked to no Spotter exercise now."
        return {"exercise": _item(row, mine), "summary": said}
    return _write(user_id, by, work)


# ---------------------------------------------------------------- what a lift works

_MUSCLE_OF = {rules.name_key(muscle): muscle for muscle in exercise_list.MUSCLE_NAMES}


def _muscles(value, field: str) -> tuple[list[str], list[dict]]:
    """(the muscles sent, one or a list, each once and by its name on Spotter's list; an error for each that is not on it)."""
    sent = value if isinstance(value, list) else [] if value in (None, "") else [value]
    odd = [one for one in sent if rules.name_key(one) not in _MUSCLE_OF]
    if odd:
        return [], [rules.error("invalid_field", f"'{rules.quote(one)}' is not a muscle Spotter counts.",
                                f"{things.WROTE_NOTHING} Use one of: {', '.join(exercise_list.MUSCLE_NAMES)}.", field=field)
                    for one in odd]
    return list(dict.fromkeys(_MUSCLE_OF[rules.name_key(one)] for one in sent)), []


def _in_a_row(muscles: list[str], counts) -> list[tuple]:
    """'A', 'A and B', 'A, B and C', in pieces: each muscle with what a set counts for it, the words between them with None."""
    said = []
    for at, muscle in enumerate(muscles):
        between = "" if not at else " and " if at == len(muscles) - 1 else ", "
        said += [(between, None), (muscle, counts)] if between else [(muscle, counts)]
    return said


def works_said(name: str) -> dict:
    """What a lift works, by rules.works, in pieces, so a page can mark each muscle: {parts: [(words, what a set counts for the muscle
    they name, 1 for a main one, or None for the words between)], estimate: the sentence that it is one, or None}."""
    held = rules.works(name)
    if held.of is not None:
        return {"parts": [(f"Works what {held.of} works.", None)], "estimate": None}
    if not held.muscles:
        return {"parts": [("Muscles not known.", None)], "estimate": None}
    main = [muscle for muscle, counts in held.muscles.items() if counts == 1]
    also = [muscle for muscle in held.muscles if muscle not in main]
    helping = [(", and ", None), *_in_a_row(also, 0.5), (" at half", None)] if also else []
    return {"parts": [("Works ", None), *_in_a_row(main, 1), *helping, (".", None)],
            "estimate": "Estimated by your AI." if held.estimated else None}


def works_of(user_id: int, name: str) -> dict:
    """works_said for this person, whose own lifts are read first: for a page that shows 1 lift."""
    with db.new_session() as s:
        own(s, user_id)
        return works_said(name)


def works_words(name: str) -> str:
    """works_said in 1 line, for a person and an assistant to read."""
    said = works_said(name)
    return " ".join(filter(None, ("".join(words for words, _ in said["parts"]), said["estimate"])))


def no_main() -> dict:
    return rules.error("missing_field", "main is missing: the muscles it works most.", f"{things.WROTE_NOTHING} Send main with 1 or more.",
                       field="main")


def set_muscles(user_id: int, exercise, main, also=None, given: str = rules.ESTIMATE, by: str = "claude", *,
                over: bool = False) -> dict:
    """See the module notes."""
    def work(s, user):
        row = _owned(s, user.id, exercise)
        return _not_own(exercise) if row is None else give_muscles(s, row, main, also, given, by, over=over)
    return _write(user_id, by, work)


def give_muscles(s, row: Exercise, main, also, given: str, by: str, *, over: bool) -> dict:
    """set_muscles of an own exercise that is held already, in the caller's transaction and under the person's lock. A muscle sent
    as main and as helping is main."""
    if row.kind != "lift":
        return rules.error("invalid_field", f"{row.name} is an activity: Spotter keeps no muscles of one.",
                           f"{things.WROTE_NOTHING} Leave main and also out.", field="main")
    (most, errors), (helping, wrong) = _muscles(main, "main"), _muscles(also, "also")
    if not (most or errors) and (helping or wrong or not over):
        errors = [no_main()]
    errors = errors + wrong
    if given not in (rules.SAID, rules.ESTIMATE):
        errors.append(rules.error("invalid_field", f"from '{rules.quote(given)}' is not said or estimate.",
                                  f"{things.WROTE_NOTHING} Send from: said when the person told you, estimate when you worked "
                                  "it out.", field="from"))
    if errors:
        return rules.combine(errors)
    helping = [muscle for muscle in helping if muscle not in most]
    values = (json.dumps(most), json.dumps(helping) if helping else None, given) if most else (None, None, None)
    mine = own(s, row.user_id)
    if most and given == rules.ESTIMATE and (of := rules.linked_lift(row.name)) in exercise_list.MUSCLES:  # it comes first (rules.works)
        return rules.error("already_known", f"What {row.name} works is known: it is a kind of {of}.",
                           f"{things.WROTE_NOTHING} An estimate would not count. Send from: said if the person told you.", field="from")
    if values != tuple(getattr(row, column) for column in MUSCLES):
        if row.muscle_source is not None and not over:
            return rules.error("already_known", f"{row.name} (id {row.id}) has its muscles already. {works_words(row.name)}",
                               f"{things.WROTE_NOTHING} To change them: edit_entry, kind exercise, entry_id {row.id}, revision "
                               f"{row.revision}, details with main, also and from.")
        mine = _take_muscles(s, row, values, by)
    return {"exercise": _item(row, mine), "summary": f"{row.name}: {works_words(row.name)}"}


def _take_muscles(s, row: Exercise, values, by: str, why: str = "edit") -> rules.Own:
    """The one place that writes the muscles of an own lift: its version kept first. The person's list, read afresh."""
    _keep(s, row, REVISION_KIND, by, why=why)
    for column, value in zip(MUSCLES, values):
        setattr(row, column, value)
    s.flush()
    return own(s, row.user_id)


def undo_muscles(s, row: Exercise, by: str) -> tuple[Exercise | None, dict | None]:
    """The last change of an own lift taken back, one step and once, as things.undo does it for a thing, in the caller's
    transaction and under the person's lock. Only a change of its muscles: its name, its link and whether it is hidden are changed
    on the person's page."""
    version = newest_version(s, row, REVISION_KIND)
    if version is not None and version.why == "undo":
        return row, None
    held = json.loads(version.before) if version is not None else {}
    values = [held.get(column) for column in MUSCLES]  # a version says nothing of a column that was empty (common.row_dict)
    if version is None or values == [getattr(row, column) for column in MUSCLES]:
        return None, rules.error("nothing_to_undo", f"The last change of {row.name} was not to its muscles.",
                                 "Nothing was changed. Send edit_entry with main and also as they are to be.")
    _take_muscles(s, row, values, by, "undo")
    return row, None


def _routines(s, user_id: int) -> list:
    return list(s.scalars(select(fitness_store.PlanRoutine).where(fitness_store.PlanRoutine.user_id == user_id)))


def _names_in(routine) -> set:
    try:
        items = json.loads(routine.lifts)
    except (TypeError, ValueError) as unread:
        log.warning("A routine's stored lifts could not be read: %s", type(unread).__name__)
        return set()
    return {x.get("exercise") for x in items if isinstance(x, dict)} if isinstance(items, list) else set()


def _rename_in_routines(s, user_id: int, renamed: dict, by: str) -> list[int]:
    """Each routine of the person's that names one of renamed's keys names its value instead, keeping its version
    first. Returns their ids."""
    moved = []
    for routine in _routines(s, user_id):
        if not _names_in(routine) & set(renamed):
            continue
        items = json.loads(routine.lifts)
        keep_version(s, routine, by)
        routine.lifts = json.dumps([{**x, "exercise": renamed.get(x.get("exercise"), x.get("exercise"))}
                                    if isinstance(x, dict) else x for x in items])
        moved.append(routine.id)
    s.flush()
    return moved


_VERSION_ID = '"exercise_id": {}'
_VERSION_SET = "[{}, "


def _in_use(s, user_id: int, row: Exercise, besides: int | None = None, but: dict | None = None) -> bool:
    """Whether anything of the person's points at the own exercise: a set or a cardio entry (deleted ones too), a
    goal, a routine item, a note, a kept version of a session, a cardio entry or a goal, or an import plan. A version is
    read by its text, so one that only looks like it counts too: then the exercise is hidden, never deleted.
    besides: an import batch that made the exercise, whose own plan (its reservations) is never a use of what it made.
    but: {kind: entry ids, as a subquery}, entries of a kind in UNDONE_KINDS that are no use here, with their kept
    versions: an import's own entries its undo takes back (import_file._not_a_use). They still exist, so an exercise
    only they name may be hidden, never deleted (import_file._take_back, the owner's ruling of 2026-12-21, "Hide it")."""
    S, C, G, R = (fitness_store.ActivitySet, fitness_store.ActivityCardio, fitness_store.PlanGoal,
                  fitness_store.Revision)
    gone = {kind: ids for kind, ids in (but or {}).items() if kind in UNDONE_KINDS}
    sets = select(func.count()).select_from(S).where(S.user_id == user_id, S.exercise_id == row.id)
    if "lift_session" in gone:
        sets = sets.where(S.session_id.not_in(gone["lift_session"]))
    if s.scalar(sets):
        return True
    cardio = select(func.count()).select_from(C).where(C.user_id == user_id, C.exercise_id == row.id)
    if "cardio_entry" in gone:
        cardio = cardio.where(C.id.not_in(gone["cardio_entry"]))
    if s.scalar(cardio):
        return True
    if s.scalar(select(func.count()).select_from(G).where(G.user_id == user_id, G.exercise_id == row.id)):
        return True
    if any(row.name in _names_in(r) for r in _routines(s, user_id)):
        return True
    if s.scalar(select(func.count()).select_from(MemoryNote).where(MemoryNote.user_id == user_id, _about_own(row.id))):
        return True
    text = or_(R.before.like(f"%{_VERSION_ID.format(row.id)},%"), R.before.like(f"%{_VERSION_ID.format(row.id)}}}%"),
               R.before.like(f"%{_VERSION_SET.format(row.id)}%"))
    if row.id in _reserved(s, user_id, besides):  # an import still being written, or a plan, names it (P6)
        return True
    versions = select(func.count()).select_from(R).where(
        R.user_id == user_id, R.kind.in_(("lift_session", "cardio_entry", "goal")), text)
    for kind, ids in gone.items():  # a kept version of one of those entries is that entry's: no use either
        versions = versions.where(~and_(R.kind == kind, R.entry_id.in_(ids)))
    return bool(s.scalar(versions))


UNDONE_KINDS = ("lift_session", "cardio_entry")  # the entries an import writes that name an exercise


def _reserved(s, user_id: int, besides: int | None = None) -> set[int]:
    """The own exercise ids an import plan of the person's names (import_parts.reserved);
    besides: that batch's own plan left out, read from the same rows (import_run_exercise)."""
    if besides is not None:
        R = import_store.RunExercise
        return set(s.scalars(select(R.exercise_id).where(R.user_id == user_id, R.batch_id != besides)))
    from app.services import import_parts
    return import_parts.reserved(s, user_id)


# An own exercise an import's undo hid (import_file._take_back): the version kept at that hide says so (HIDDEN_BY), so
# a restore of one of its entries shows it again (show_for) while it is as that undo left it. Any other hide (the
# person's, a file's hidden mark) is never undone by a restore.
HIDDEN_BY, UNDO_HIDE = "hidden_by", "import_undo"


def _show(s, row: Exercise, by: str) -> None:
    """A hidden own exercise shown again, as it was: its version kept first. The one way back for a hidden one: create
    (the person's say, an import's own names included) and a restore of an entry an undo's hide left under it."""
    _keep(s, row, REVISION_KIND, by)
    row.retired = False
    s.flush()


def hide_undone(s, row: Exercise, by: str) -> None:
    """An own exercise hidden by an import's undo (import_file._take_back): its version kept first, marked as that
    undo's (HIDDEN_BY), then hidden. Nothing is deleted: its entries stay, and a restore of one shows it again."""
    _keep(s, row, REVISION_KIND, by, extra={HIDDEN_BY: UNDO_HIDE})
    row.retired = True
    s.flush()


def hidden_by_undo(s, row: Exercise) -> bool:
    """Whether this hidden own exercise was hidden by an import's undo and is as that undo left it: its newest kept
    version is that hide's (HIDDEN_BY) and it moved one revision since, the hide itself."""
    if not row.retired:
        return False
    R = fitness_store.Revision
    newest = s.scalar(select(R.before).where(R.user_id == row.user_id, R.kind == REVISION_KIND, R.entry_id == row.id)
                      .order_by(R.id.desc()).limit(1))
    if newest is None:
        return False
    before = json.loads(newest)
    return before.get(HIDDEN_BY) == UNDO_HIDE and before.get("revision") == row.revision - 1


def show_for(s, user_id: int, entry, by: str) -> None:
    """An entry just brought back (restore_entry, or an undo putting back an entry an import deleted): each own exercise
    it names that an import's undo hid, and that is as that undo left it (hidden_by_undo), shown again (_show), so its
    entry is never live under an exercise the lists leave out. A hide of any other cause stays."""
    if isinstance(entry, fitness_store.ActivitySession):
        ids = {x.exercise_id for x in entry.sets}
    elif isinstance(entry, fitness_store.ActivityCardio):
        ids = {entry.exercise_id}
    else:
        return
    shown = False
    for row in s.scalars(select(Exercise).where(Exercise.user_id == user_id, Exercise.id.in_(sorted(ids)),
                                                Exercise.retired.is_(True))):
        if hidden_by_undo(s, row):
            _show(s, row, by)
            shown = True
    if shown:
        own(s, user_id)  # the person's list read afresh in this transaction


def hide(user_id: int, exercise, by: str = "claude") -> dict:
    """Deleted when nothing points at it, else hidden (pick 9). The person's own names for it go with a delete."""
    def work(s, user):
        row = _owned(s, user.id, exercise)
        if row is None:
            return _not_own(exercise)
        if row.retired:
            return rules.error("nothing_to_change", f"{row.name} is already hidden.", "Nothing to do.")
        name = row.name
        if not _in_use(s, user.id, row):
            _keep(s, row, REVISION_KIND, by)
            s.execute(delete(ExerciseAlias).where(ExerciseAlias.user_id == user.id,
                                                  ExerciseAlias.exercise_id == row.id))
            s.delete(row)
            s.flush()
            return {"exercise": {"id": row.id, "name": name, "deleted": True},
                    "summary": f"{name} was deleted: nothing was logged with it."}
        _keep(s, row, REVISION_KIND, by)
        row.retired = True
        s.flush()
        mine = own(s, user.id)
        return {"exercise": _item(row, mine),
                "summary": f"{name} is hidden: it is no longer matched, and its entries stay as they are."}
    return _write(user_id, by, work)


def _measures(e: Exercise) -> tuple[str, ...]:
    """What a set of this lift records, read from its own row: an own lift's records, a shared lift's list row. Never
    by its name alone, which an own lift and a shared one may both hold."""
    if e.user_id is not None:
        return rules.OWN_MEASURES.get(e.records, ("weight", "reps"))
    with rules.owning(rules.NO_ONE):
        return rules.measures_of(e.name)


def _helped(e: Exercise) -> bool:
    if e.user_id is not None:
        return False
    with rules.owning(rules.NO_ONE):
        return rules.takes_help(e.name)


def _fits(row: Exercise, into: Exercise) -> dict | None:
    """None when an own exercise's entries mean the same on `into`: the same kind, and for a lift the same measures
    as a set records them, with no help. Else the refusal, in words."""
    if row.kind == into.kind and (row.kind == "cardio" or (_measures(row) == _measures(into) and not _helped(into))):
        return None
    shared = "Spotter's " if into.user_id is None else ""
    if row.kind != into.kind:
        said = f"{row.name} is {'a lift' if row.kind == 'lift' else 'a cardio activity'} and {shared}{into.name} is not."
    elif _helped(into):
        said = f"{shared}{into.name} takes help, a weight that makes it easier, and {row.name} does not."
    elif "weight" in _measures(row) and "weight" not in _measures(into):
        said = f"{row.name} keeps a weight and {shared}{into.name} keeps none."
    else:
        said = (f"{row.name} records {rules.RECORDS.get(_measures(row), 'reps')} and {shared}{into.name} records "
                f"{rules.RECORDS.get(_measures(into), 'other things')}.")
    return rules.error("invalid_field", f"{said} Its sets would not mean the same there.",
                       "Merge it into an exercise that records what it records. Nothing was moved.")


def merge_into(user_id: int, exercise, into, by: str = "claude") -> dict:
    """On the person's yes: everything of theirs that points at the own exercise points at `into` (module notes)."""
    def work(s, user):
        row = _owned(s, user.id, exercise)
        if row is None:
            return _not_own(exercise)
        if row.id in _reserved(s, user.id):  # its plan would write to a retired exercise (P6)
            return rules.error("in_use", "An import still being written names it: merge it once that import is done.",
                               "Wait for the import to finish, then merge it.")
        # Spotter's live exercises of its kind and the person's own, but this one: a shared one that took its name
        # (pick 8) is here too, the one a merge is for.
        mine = own(s, user.id)
        listed = {e.name: e for e in s.scalars(select(Exercise).where(
            Exercise.retired.is_(False), Exercise.kind == row.kind, Exercise.id != row.id,
            or_(Exercise.user_id.is_(None), Exercise.user_id == user.id)).order_by(Exercise.id))}
        if isinstance(into, int) and not isinstance(into, bool):
            target = next((e for e in listed.values() if e.id == into), None)
            if target is None:
                return rules.error("not_found", "That id is not an exercise the person can use.",
                                   "Use a name from list_exercises.")
        else:
            others = rules.Own(user.id, {n: r for n, r in mine.rows.items() if r.id != row.id}, {})
            with rules.owning(others):
                hit, _ = rules.match_exercise(into, list(listed))
                if hit is None:
                    return rules.unknown_exercise(into, list(listed), "into: ")
            target = listed[hit]
        refused = _fits(row, target)
        if refused:
            return refused
        moved = _move(s, user.id, row, target, by)
        _keep(s, row, REVISION_KIND, by, extra={"merged_into": target.id, "moved": moved})
        row.retired = True
        s.flush()
        mine = own(s, user.id)
        key = rules.name_key(row.name)
        if mine.aliases.get(key) is None and rules.find_exercise(row.name, [target.name])[0] != target.name:
            now = db.utcnow()
            s.add(ExerciseAlias(user_id=user.id, words=row.name[:WORDS_LENGTH], words_key=key,
                                exercise_id=target.id, scope=target.scope, revision=1, created_at=now, updated_at=now))
            s.flush()
        mine = own(s, user.id)
        counted = sum(len(ids) for ids in moved.values())
        return {"exercise": _item(row, mine), "into": target.name, "moved": moved,
                "summary": f"{row.name} is merged into {target.name}: {counted} entries and names moved."}
    return _write(user_id, by, work)


def _move(s, user_id: int, row: Exercise, target: Exercise, by: str) -> dict:
    """Every set, cardio entry, goal, routine item, note and name of the person's on row, on target instead. Each
    entry keeps its version first and moves to its next revision. A set takes the next numbers of target's in its
    session. Returns {kind: [ids moved]}."""
    S, Session_, C, G = (fitness_store.ActivitySet, fitness_store.ActivitySession, fitness_store.ActivityCardio,
                         fitness_store.PlanGoal)
    moved = {"sets": [], "cardio": [], "goals": [], "routines": [], "notes": [], "names": []}
    sessions = list(s.scalars(select(Session_).where(Session_.user_id == user_id, Session_.id.in_(
        select(S.session_id).where(S.user_id == user_id, S.exercise_id == row.id)))))
    for session in sessions:
        keep_version(s, session, by)
        top = max((x.set_number for x in session.sets if x.exercise_id == target.id), default=0)
        for x in sorted((x for x in session.sets if x.exercise_id == row.id), key=lambda x: (x.set_number, x.id)):
            top += 1  # after target's own sets in the session: a number no set of target's holds
            x.exercise_id, x.set_number = target.id, top
            moved["sets"].append(x.id)
    s.flush()
    for entry in s.scalars(select(C).where(C.user_id == user_id, C.exercise_id == row.id)):
        keep_version(s, entry, by)
        entry.exercise_id = target.id
        moved["cardio"].append(entry.id)
    for goal in s.scalars(select(G).where(G.user_id == user_id, G.exercise_id == row.id)):
        keep_version(s, goal, by)
        goal.exercise_id = target.id
        moved["goals"].append(goal.id)
    s.flush()
    moved["routines"] = _rename_in_routines(s, user_id, {row.name: target.name}, by)
    shared_key = None if target.user_id is not None else next(
        (m for m in exercise_list.MOVEMENTS if m.name == target.name), None)
    to_key = note_key(target.id) if target.user_id is not None else (shared_key.key if shared_key else None)
    from app.services import memory
    for note in s.scalars(select(MemoryNote).where(MemoryNote.user_id == user_id, _about_own(row.id))):
        memory._keep_version(s, note, by, "edit")
        old, new = (f"lift:{key}" for key in (note_key(row.id), to_key))
        note.about = written([new if name == old else name for name in names(note.about)])
        moved["notes"].append(note.id)
    for name in s.scalars(select(ExerciseAlias).where(ExerciseAlias.user_id == user_id,
                                                      ExerciseAlias.exercise_id == row.id)):
        _keep(s, name, ALIAS_KIND, by)
        name.exercise_id, name.scope = target.id, target.scope
        moved["names"].append(name.id)
    s.flush()
    return moved


def alias(user_id: int, words, exercise, by: str = "claude") -> dict:
    """The person's own words for an exercise (pick 6): saved, pointed elsewhere, or with exercise None taken off."""
    def work(s, user):
        kept, err = _name(words, "words")
        if err:
            return err
        if len(kept) > WORDS_LENGTH:
            return rules.error("invalid_field", f"words is {len(kept)} characters, and the most is {WORDS_LENGTH}.",
                               f"Shorten words to {WORDS_LENGTH} characters or fewer.")
        key = rules.name_key(kept)
        held = s.scalar(select(ExerciseAlias).where(ExerciseAlias.user_id == user.id, ExerciseAlias.words_key == key))
        if exercise in (None, ""):
            if held is None:
                return rules.error("not_found", f"'{rules.quote(kept)}' is not one of the person's names.",
                                   "Nothing to take off.")
            _keep(s, held, ALIAS_KIND, by)
            s.delete(held)
            s.flush()
            own(s, user.id)
            return {"alias": {"words": kept, "exercise": None},
                    "summary": f"'{kept}' is no longer the person's name for anything."}
        listed = {e.name: e for e in exercises(s, None, user.id)}
        mine = rules.OWN.get()
        if isinstance(exercise, int) and not isinstance(exercise, bool):
            hit = next((n for n, e in listed.items() if e.id == exercise), None)
            if hit is None:
                return rules.error("not_found", "That id is not an exercise the person can use.",
                                   "Use a name from list_exercises.")
        else:
            with rules.owning(rules.Own(user.id, mine.rows, {})):  # by its own name, never through a name of theirs
                hit, _ = rules.match_exercise(exercise, list(listed))
                if hit is None:
                    return rules.unknown_exercise(exercise, list(listed), "exercise: ")
        target = listed[hit]
        with rules.owning(rules.NO_ONE):
            shared_hit = rules.find_exercise(kept, [e.name for e in _shared_rows(s, retired=False)])[0]
        if shared_hit is not None and shared_hit != target.name:
            return rules.error("name_taken", f"'{rules.quote(kept)}' is Spotter's {shared_hit}.",
                               f"Log it as {shared_hit}, or choose other words. Nothing was saved.",
                               exercise=shared_hit)
        own_named = next((r for r in mine.rows.values() if rules.name_key(r.name) == key), None)
        if own_named is not None and own_named.id != target.id:
            return rules.error("name_taken", f"'{rules.quote(kept)}' is one of the person's own exercises.",
                               "Choose other words. Nothing was saved.", exercise=own_named.name)
        if held is not None:
            if held.exercise_id == target.id:
                return rules.error("nothing_to_change", f"'{kept}' is already the person's name for {target.name}.",
                                   "Nothing to do.")
            _keep(s, held, ALIAS_KIND, by)
            held.exercise_id, held.scope, held.words = target.id, target.scope, kept
        else:
            count = s.scalar(select(func.count()).select_from(ExerciseAlias).where(ExerciseAlias.user_id == user.id))
            if count >= NAMES_CAP:
                return rules.error("too_many_names", f"The person has {formatting.show(NAMES_CAP, 'count')} names saved, the most Spotter "
                                                     "keeps.", "Take one off first. Nothing was saved.")
            now = db.utcnow()
            s.add(ExerciseAlias(user_id=user.id, words=kept, words_key=key, exercise_id=target.id, scope=target.scope,
                                revision=1, created_at=now, updated_at=now))
        s.flush()
        own(s, user.id)
        return {"alias": {"words": kept, "exercise": target.name},
                "summary": f"'{kept}' is the person's name for {target.name}."}
    return _write(user_id, by, work)


# ---------------------------------------------------------------- reads

def mergeable(user_id: int) -> dict:
    """{exercises: [{name, id, shared}]}: each own exercise, not hidden, whose name Spotter's list now takes (a name, an
    alias, a "Name (Equipment)" form or a plain word, by its first lift) and whose sets would mean the same there, to offer a
    merge on the person's yes."""
    with db.new_session() as s:
        mine = own(s, user_id)
        live = {e.name: e for e in _shared_rows(s, retired=False)}
        found = []
        for r in mine.rows.values():
            with rules.owning(rules.NO_ONE):
                hit, _, candidates = rules.find_exercise(r.name, list(live))
            shared = hit or next(iter(candidates), None)
            if shared and not r.hidden and _fits(s.get(Exercise, r.id), live[shared]) is None:
                found.append({"name": r.name, "id": r.id, "shared": shared})
    return {"exercises": found}


# ---------------------------------------------------------------- the ways in of package PX-B

OWN_NAMES_MOST = 50  # names one log or import call may ask to keep


def sent_names(value, field: str) -> tuple[list[str] | None, dict | None]:
    """details.own or own as sent: a name, or a list of 1 to OWN_NAMES_MOST names, each text (agent_text.OWN_SHAPE
    says so)."""
    from app import agent_text
    names = [value] if isinstance(value, str) else value
    if not isinstance(names, list) or not 0 < len(names) <= OWN_NAMES_MOST or not all(
            isinstance(n, str) and n.strip() for n in names):
        message, fix = agent_text.OWN_SHAPE
        return None, rules.error("invalid_field", message.format(field=field, most=OWN_NAMES_MOST),
                                 fix.format(field=field), field=field)
    return list(dict.fromkeys(names)), None


def unused(field: str, name: str, where: str) -> dict:
    """A name sent to keep that the call's parts or rows do not hold (agent_text.OWN_UNUSED)."""
    from app import agent_text
    message, fix = agent_text.OWN_UNUSED
    return rules.error("invalid_field", message.format(field=field, name=rules.quote(name), where=where),
                       fix.format(field=field, where=where), field=field)


def keep_named(user_id: int, wanted: list[tuple], by: str = "claude") -> dict:
    """See the module notes. Each create is its own write, under the account lock, as create is. Inside all_or_none
    they are one: a refusal keeps none of them."""
    made, said, taken = [], [], []
    for name, kind, records, linked_to in wanted:
        kept = rules.keepable(name)
        with db.session_scope() as s:  # the caller's transaction when there is one: the names it made are there
            mine = own(s, user_id)
        theirs = [r.name for r in mine.rows.values() if not r.hidden and r.kind == kind]
        if kept is not None and rules.match_exercise(kept, theirs)[0] in theirs:
            continue  # theirs already: sent again or said another way, or kept by an earlier call
        if linked_to in (None, "") and kind == "lift" and kept is not None:
            linked_to = _kind_of(kept)  # its muscles, and never its bests
        out = create(user_id, kept if kept is not None else name, records, linked_to, by, kind=kind)
        if out.get("error") == "name_taken" and kept is not None and _shared_takes(kept):
            said.append(out["message"])
            taken.append(out["message"])
            continue
        if "error" in out:
            return out
        made.append({**out["exercise"], "brought_back": bool(out.get("brought_back"))})
        said.append(out["summary"])
    return {"made": made, "said": said, **({"taken": taken} if taken else {})}


def new_names(user_id: int, sent: list, kind: str = "lift") -> list[str]:
    """A read: the names a call sends that are of no exercise of Spotter's or the person's (rules.new_name), once each, as
    sent. Never a word for another thing Spotter keeps, such as sleep or waist."""
    with db.session_scope() as s:
        listed = [e.name for e in exercises(s, None, user_id)]
    return list({rules.name_key(name): name for name in sent
                 if rules.new_name(name, listed, kind) is not None and not _another_thing(name)}.values())


def records_of(parts: list[dict]) -> str:
    """What an own lift records, read from what is said of its sets: reps, else a distance with its time, else a time."""
    said = {field for part in parts for field, value in part.items() if value is not None}
    if "reps" in said:
        return "reps"
    if any(field.startswith("distance_") for field in said):
        return "distance and time"
    return "time" if said & {"time_s", "minutes"} else "reps"


def keeping(user_id: int, named: list[tuple], work, by: str = "claude") -> dict:
    """See the module notes: the one way a save that is no log keeps a name said for the first time there."""
    wanted = [(name, kind, records if kind == "lift" else None, None) for name, kind, records in named
              if name in new_names(user_id, [name], kind)]
    if not wanted:
        return work()

    def kept_first():
        kept = keep_named(user_id, wanted, by)
        return kept if "error" in kept else work()
    return all_or_none(user_id, kept_first)


def _another_thing(name: str) -> bool:
    """Whether a name is a word the record reads for something that is no exercise: sleep, waist, protein."""
    return pieces._key(name) in pieces._words().meant


def _kind_of(name: str) -> str | None:
    """The listed lift a new name is a kind of (rules.kind_of)."""
    with db.new_session() as s:
        live = [e.name for e in _shared_rows(s, "lift", retired=False)]
    return rules.kind_of(name, live)


def word_for(user_id: int, words: str, exercise: str, by: str = "claude") -> dict:
    """What the person says a word of theirs is: an own exercise of that name is merged into the one it is, with all that was
    logged under it; any other word is saved as their name for it. {said: the sentence} or a refusal."""
    with db.session_scope() as s:
        mine = own(s, user_id)
    held = next((r for r in mine.rows.values() if not r.hidden and rules.name_key(r.name) == rules.name_key(words)), None)
    if held is not None and rules.name_key(exercise) != rules.name_key(held.name):
        out = merge_into(user_id, held.id, exercise, by)
        return out if "error" in out else {"said": out["summary"]}
    out = alias(user_id, words, exercise, by)
    if "error" in out:
        return out
    kept = out["alias"]
    return {"said": f"{kept['words'][:1].upper()}{kept['words'][1:]} is now your name for {kept['exercise']}."}


def _shared_takes(name: str) -> bool:
    """Whether Spotter's list takes this name (a name, an alias, a "Name (Equipment)" form or a plain word)."""
    with db.new_session() as s:
        live = [e.name for e in _shared_rows(s, retired=False)]
    with rules.owning(rules.NO_ONE):
        hit, word, _ = rules.find_exercise(name, live)
    return hit is not None or word is not None


def own_lift_names(user_id: int) -> list[str]:
    """The person's own lifts by name, hidden ones too, in the order they were made: each one's page."""
    with db.new_session() as s:
        return list(s.scalars(select(Exercise.name).where(Exercise.user_id == user_id, Exercise.kind == "lift")
                              .order_by(Exercise.id)))


def listing(user_id: int) -> dict:
    """See the module notes. {exercises: [{id, name, kind, records, linked_to, hidden, works, works_said, aliases}], names: [{words,
    exercise}], mergeable: [{name, id, shared}], shared: {lift: [names], cardio: [names]}}. works: works_words of a lift, and
    works_said: the same in parts, for the page. None for an activity, which has no muscles."""
    with db.new_session() as s:
        mine = own(s, user_id)
        rows = list(s.scalars(select(Exercise).where(Exercise.user_id == user_id).order_by(Exercise.id)))
        shared = {kind: sorted((e.name for e in _shared_rows(s, kind, retired=False)), key=str.casefold)
                  for kind in KINDS}
    words = sorted(mine.words.items(), key=lambda item: item[0].casefold())
    items = [{**_item(e, mine), "works": works_words(e.name) if e.kind == "lift" else None,
              "works_said": works_said(e.name) if e.kind == "lift" else None,
              "aliases": [w for w, name in words if name == e.name]} for e in rows]
    names = [{"words": w, "exercise": name} for w, name in words]
    return {"exercises": items, "names": names, "mergeable": mergeable(user_id)["exercises"], "shared": shared}
