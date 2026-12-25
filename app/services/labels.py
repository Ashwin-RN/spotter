"""The words a person has said for a kind of label (contract figures-phase-2, 2d): what they held before a new one, and one
word changed everywhere. The kinds are the rows of shapes.DETAILS whose words are the person's own, and two spellings are one
word by details.label_key.

new_words(s, user_id, said, had) -> "New gear: Pegasus. Held before: blue Pegasus, road bike." or ""
    said: what a write says, before it is written, a dict of details a set or an entry. had: what the entry has already. A
    word is new when no live entry of the person holds it. Nothing is read when no word of said is beside had's.
asked(changes) -> (Change, None) or (None, the refusal)
    what edit_entry with kind label is sent: label, from and to.
holding(s, user_id, change) -> ({kind of entry: ids}, None) or ({}, the refusal of a word nobody said)
changed(entry, change) -> [(the entry or a set of it, its details as they are to be kept)], for those that change
renamed(kept, change) -> what a question that waits keeps, with the new word in it
"""
from collections.abc import Iterable, Iterator
from difflib import SequenceMatcher
from typing import NamedTuple

from sqlalchemy import Integer, String, cast, literal, or_, select, union_all

from app import details, rules, shapes
from app.fitness_store import ActivityCardio, ActivityClimb, ActivitySession, ActivitySet
from app.rules import error, quote
from app.services.common import sent

KIND = "label"  # edit_entry's kind for one word changed everywhere: no entry has it
FIELDS = ("label", "from", "to")
SHOWN = 5  # the words an answer lists of those held
# Every level of shapes.LEVELS that is an entry or is in one: what holds its details, and the entry.
HELD_IN = {"set": (ActivitySet, ActivitySession), **{model.public_kind: (model, model) for model in (
    ActivitySession, ActivityCardio, ActivityClimb)}}
LABELS = {row.name: row for row in shapes.DETAILS if row.kept == shapes.LABEL}


class Change(NamedTuple):
    row: shapes.Detail
    was: str
    now: str


def _held(s, user_id: int, rows: Iterable[shapes.Detail]) -> Iterator[tuple[str, int, dict]]:
    """(the kind of entry, its id, details) for everything live of the person's that has one of these labels, the last used
    first: by its day, then by when it was logged. One statement."""
    parts = []
    for level, (held, entry) in HELD_IN.items():
        names = [row.name for row in rows if level in row.of]
        if not names:
            continue
        inside = held.id if held is not entry else literal(0)
        query = select(literal(entry.public_kind, String).label("kind"), entry.id.label("entry"), entry.date.label("day"),
                       entry.created_at.label("made"), cast(inside, Integer).label("place"), held.details.label("details")).where(
            entry.user_id == user_id, entry.deleted_at.is_(None),
            or_(*(held.details.contains(f'"{name}":', autoescape=True) for name in names)))
        parts.append(query if held is entry else query.join(entry, held.session_id == entry.id))
    found = union_all(*parts).subquery()
    for kind, entry, text in s.execute(select(found.c.kind, found.c.entry, found.c.details).order_by(
            found.c.day.desc(), found.c.made.desc(), found.c.entry.desc(), found.c.place.desc())):
        yield kind, entry, details.load(text)


def _words(said: Iterable[dict], name: str) -> dict[str, str]:
    """{the key of each word of a label: the first spelling met}."""
    out: dict[str, str] = {}
    for one in said:
        for word in one.get(name) or ():
            out.setdefault(details.label_key(word), word)
    return out


def new_words(s, user_id: int, said: Iterable[dict], had: Iterable[dict] = ()) -> str:
    said, had, asks = list(said), list(had), {}
    for name, row in LABELS.items():
        there = _words(had, name)
        words = {key: word for key, word in _words(said, name).items() if key not in there}
        if words and not row.states:
            asks[name] = words
    if not asks:
        return ""
    record, lines = [held for *_, held in _held(s, user_id, [LABELS[name] for name in asks])], []
    for name, words in asks.items():
        before = _words(record, name)
        new = [word for key, word in words.items() if key not in before]
        if new and before:
            lines.append(f"New {LABELS[name].label.lower()}: {', '.join(new)}. "
                         f"Held before: {', '.join([*before.values()][:SHOWN])}.")
    return " ".join(lines)


def told(out: dict, new: str) -> dict:
    """A log's answer with new_words' sentence at the end of its summary, and under its own name for an answer of several
    entries (items), which has other words. A refusal stays as it is."""
    return {**out, "summary": f"{out['summary']} {new}", "new_words": new} if new and "error" not in out else out


# ---------------------------------------------------------------- one word changed everywhere

def asked(changes: dict) -> tuple[Change | None, dict | None]:
    problems = [error("invalid_field", f"'{quote(name)}' does not go with kind {KIND}.", f"Send {', '.join(FIELDS)}.")
                for name in changes if name not in FIELDS]
    problems += [error("missing_field", f"{name} is missing.", "Send label, the kind of label, from, the word as it is, and "
                       "to, the word it becomes.") for name in FIELDS if not sent(changes.get(name))]
    if problems:
        return None, rules.combine(problems)
    kind = changes["label"]
    row = next((row for row in LABELS.values() if isinstance(kind, str) and shapes.key(kind) == shapes.key(row.name)), None)
    if row is None:
        return None, error("invalid_field", f"'{quote(kind)}' is not a kind of label.", f"Use one of: {', '.join(LABELS)}.")
    words = {}
    for name in FIELDS[1:]:
        if not isinstance(changes[name], str):
            problems.append(error("invalid_field", f"{name} is not one word or name.", f"Send {name} as text."))
            continue
        found, err = details.check(row.of[0], {row.name: changes[name]}, where=name)
        problems += err.get("errors", [err]) if err else []
        words[name] = (found.get(row.name) or [None])[0]
    return (None, rules.combine(problems)) if problems else (Change(row, words["from"], words["to"]), None)


def holding(s, user_id: int, change: Change) -> tuple[dict[str, list[int]], dict | None]:
    row, key = change.row, details.label_key(change.was)
    found: dict[str, dict[int, None]] = {}
    others: dict[str, str] = {}
    for kind, entry, held in _held(s, user_id, [row]):
        words = _words([held], row.name)
        if key in words:
            found.setdefault(kind, {})[entry] = None
        for other, word in words.items():
            others.setdefault(other, word)
    if found:
        return {kind: list(ids) for kind, ids in found.items()}, None
    near = sorted(others, key=lambda other: SequenceMatcher(None, key, other).ratio(), reverse=True)[:SHOWN]
    return {}, error("not_found", f"No entry has the {row.label.lower()} '{quote(change.was)}'.",
                     f"The nearest held: {', '.join(others[other] for other in near)}. Send one of them as from." if near else
                     f"No {row.label.lower()} is held yet, so there is nothing to change.")


def _changed(words: list | None, change: Change) -> list | None:
    """The words of a label with the new one in place of the old one, and of any other spelling of the new, each once; None
    without the old."""
    was = details.label_key(change.was)
    if was not in map(details.label_key, words or ()):
        return None
    both = (was, details.label_key(change.now))
    return [*dict.fromkeys(change.now if details.label_key(word) in both else word for word in words)]


def changed(entry, change: Change) -> list[tuple[object, str]]:
    """(the entry itself or a set of it, its details as they are to be kept) for each that has the word otherwise now."""
    held = [(one, details.load(one.details)) for one in (entry, *(entry.sets if isinstance(entry, ActivitySession) else ()))]
    now = [(one, details.dump({**said, change.row.name: words})) for one, said in held
           if (words := _changed(said.get(change.row.name), change)) is not None]
    return [(one, text) for one, text in now if text != one.details]


def renamed(kept, change: Change):
    """What is kept of a question that waits (slips), with the word changed wherever this label is said in it."""
    if isinstance(kept, list):
        return [renamed(one, change) for one in kept]
    if not isinstance(kept, dict):
        return kept
    return {name: (_changed([value] if isinstance(value, str) else value, change) or value) if (
        name == change.row.name and isinstance(value, str | list)) else renamed(value, change) for name, value in kept.items()}
