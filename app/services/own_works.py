"""What a lift of a person's own works, by the calls an assistant has: sent with write_log, kind exercise, and changed and undone with
the functions that change an entry. The rules of it are exercises_own.py's (give_muscles, undo_muscles), and how it counts is rules.works.

start     the muscles of a lift that has none yet. No set is logged.
edit      the muscles as they are now to be, and who says so.
undo      the last change, when it was of the muscles.
asked     the question for a lift that is new and whose muscles nobody knows, for the answer that made it.

entries.py hands this kind here (OWN_WAY), as an exercise is no entry of a day: view, sentence, misread, edit and undo. It is not
deleted or restored by a call: a person hides one on their own page."""
import json

from sqlalchemy.orm import object_session

from app import exercises, links, rules, users
from app.models import Exercise, User
from app.services import common, exercises_own, holding, things

KIND, MODEL = Exercise.public_kind, Exercise
CAN_CHANGE = ("main", "also", "from")
SENDS_ONLY = ("exercise takes only which muscles a lift of theirs works.",
              f"{things.WROTE_NOTHING} To log what they did: kind lifts or cardio, with parts.")


# ---------------------------------------------------------------- in words

def view(row: Exercise) -> dict:
    return {"id": row.id, "name": row.name, "main": json.loads(row.primary_muscles or "[]"),
            "also": json.loads(row.secondary_muscles or "[]"), "from": row.muscle_source, "revision": row.revision}


def sentence(row: Exercise) -> str:
    """'zorbo fly: Works chest, and shoulders at half. Estimated by your AI.'"""
    common.own(object_session(row), row.user_id)
    return f"{row.name}: {exercises_own.works_words(row.name)}"


def asked(s, user_id: int, names: list[str]) -> str:
    """The question of each of these lifts whose muscles are not known as the record stands now, whole; "" for none."""
    common.own(s, user_id)
    return " ".join(
        f"Which muscles {name} works is not known. Work it out from the name or how they do it, and send it: kind {KIND}, details: "
        f"{{name, main, also}}, of {', '.join(exercises.MUSCLE_NAMES)}. Ask how it is done only when neither says."
        for name in names if not rules.works(name).muscles)


def _links(user: User) -> dict:
    return {"day": links.page("day", date=users.today_for(user))}


def _changed(was: dict, now: dict) -> list[str]:
    return [field for field in CAN_CHANGE if was[field] != now[field]]


def _summary(row: Exercise, changed: list[str]) -> str:
    return sentence(row) if changed else f"{row.name}: nothing changed. Every value given is already stored."


# ---------------------------------------------------------------- sending them

def start(user_id: int, data: dict | None, by: str) -> dict:
    """Returns {kind, id, revision, changed, duplicate, summary, links} or {error, message, fix}. data: name, main, also, and from,
    which left out is an estimate."""
    return holding.whole_write(user_id, data, by, _start)


def _start(s, user: User, data: dict, by: str) -> tuple[dict | None, dict | None]:
    name, err = things.line(data.get("name"), "name")
    if err:
        return None, err
    row = exercises_own._owned(s, user.id, name)
    if row is None:
        return None, exercises_own._not_own(name)
    was = view(row)
    out = exercises_own.give_muscles(s, row, data.get("main"), data.get("also"), data.get("from", rules.ESTIMATE), by, over=False)
    if "error" in out:
        return None, out
    changed = _changed(was, view(row))
    return {"kind": KIND, "id": row.id, "revision": row.revision, "changed": changed, "duplicate": not changed,
            "summary": _summary(row, changed), "links": _links(user)}, None


# ---------------------------------------------------------------- changing them

def misread(changes: dict) -> dict | None:
    """What is wrong with an edit before the lift is looked at. What is left out is asked for, never read as cleared."""
    sent = [field for field in changes if field != "revision"]
    if not sent:
        return rules.error("nothing_to_change", "No field to change was given.", f"Give one or more of: {', '.join(CAN_CHANGE)}.")
    odd = next((field for field in sent if field not in CAN_CHANGE), None)
    wrong = [] if odd is None else [rules.error("invalid_field", *SENDS_ONLY, field=odd)]
    if "main" not in sent:
        wrong.append(exercises_own.no_main())
    if "from" not in sent:
        wrong.append(rules.error(
            "missing_field", "from is missing.", f"{things.WROTE_NOTHING} Send main and also as they are now to be, and from: said when "
                                                 "the person told you, estimate when you worked it out.", field="from"))
    return rules.combine(wrong) if wrong else None


def edit(s, user: User, row: Exercise, changes: dict, by: str) -> dict:
    """entries.edit_entry's answer, for what a lift works. After misread, under the lock."""
    before = view(row)
    out = exercises_own.give_muscles(s, row, changes["main"], changes.get("also"), changes["from"], by, over=True)
    if "error" in out:
        return out
    after = view(row)
    changed = _changed(before, after)
    return {"kind": KIND, "id": row.id, "changed": changed, "before": before, "after": after, "summary": _summary(row, changed),
            "links": _links(user)}


def undo(s, row: Exercise, by: str) -> dict:
    """restore_entry's answer with undo_edit, for what a lift works."""
    was = view(row)
    _, err = exercises_own.undo_muscles(s, row, by)
    if err:
        return err
    now = view(row)
    out = {"kind": KIND, "id": row.id, "restored": True, "entry": now, "replaced": []}
    if now["revision"] == was["revision"]:
        return {**out, "undone": False, "duplicate": True, "summary": f"{row.name}: the last edit was already undone, so nothing changed.",
                "note": "There is nothing more to undo. To change it, use edit_entry."}
    return {**out, "undone": True, "duplicate": False, "before": was, "summary": sentence(row)}
