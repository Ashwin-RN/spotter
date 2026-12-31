"""One answer shape (Stage 8, package B): the fields every answer carries where it has them, on the surface with every
store switched only (mcp_server.build_server sets Wrapper.shaped). Nothing is renamed, and nothing is removed but the
names of INNER.

A write's answer gains, where it has an entry: id, when it names one entry by ids alone (a food log of one entry);
revision, the same number as the entry's own revision in the answer (after, entry, session, weigh_in, measurement,
note, goal, food, routine, program, or the one entry of entries); and summary, where it had none. A read's answer gains
summary where it had none.

Outside it, gaining nothing on any path: every refusal (error or errors), the fixed private save
(memory.saved_privately, which weight.atomic knows a kept private save by, byte for byte) and memory.not_allowed (a
refusal). Every new summary is Spotter's fixed words: no note text, no id, no count of notes.

2 things are done to every answer, a refusal too (weighed): a body weight is given at a weigh-in's step, and what is
Spotter's own, INNER, is left out wherever it stands."""

from app.services import body, memory

# Where an answer keeps its entry, in the order looked at: the first whose id is the answer's own gives revision.
ENTRY_KEYS = ("after", "entry", "session", "weigh_in", "measurement", "note", "goal", "amount", "food", "routine", "program")
GOAL_SAVED = "Goal saved."
GOAL_ALREADY = "This goal was already set: nothing new was saved."
DELETE_PREVIEW = "Nothing was deleted: this is a preview."
DELETED = "Deleted. restore_entry brings it back."
RESTORED = "Restored."


def _revision(answer: dict) -> int | None:
    """The revision of the answer's own entry, or None when it shows none."""
    for key in ENTRY_KEYS:
        entry = answer.get(key)
        if isinstance(entry, dict) and type(entry.get("revision")) is int and entry.get("id") in (None, answer["id"]):
            return entry["revision"]
    entries = answer.get("entries")
    if isinstance(entries, list) and len(entries) == 1 and isinstance(entries[0], dict) \
            and type(entries[0].get("revision")) is int and entries[0].get("id") == answer["id"]:
        return entries[0]["revision"]
    return None


def _write_summary(function: str, answer: dict) -> str | None:
    from app import calllog
    if function == "set_goal":
        return GOAL_ALREADY if calllog.noted("goal") == "duplicate" else GOAL_SAVED
    if function == "delete_entry":
        return DELETE_PREVIEW if answer.get("dry_run") is True else DELETED if answer.get("deleted") is True else None
    if function == "restore_entry" and answer.get("restored") is True:
        return RESTORED
    return None


def _read_summary(function: str, answer: dict) -> str | None:
    if function == "whoami" and isinstance(answer.get("today"), str):
        return f"Today for the person is {answer['today']}."
    if function == "list_exercises" and isinstance(answer.get("exercises"), list):
        n = len(answer["exercises"])
        return f"{n} exercise{'s' if n != 1 else ''} listed."
    if function == "guide" and isinstance(answer.get("topic"), str):
        return f"How to use {answer['topic']}, as this answer gives it."
    return None


def exempt(answer) -> bool:
    """True for an answer that gains no field: not an object, a refusal, or the fixed private save."""
    return (not isinstance(answer, dict) or "error" in answer or "errors" in answer
            or answer == memory.saved_privately())


# Spotter's own ids and times, which no assistant is given: the row of an account, its sign-in, when a row was written or changed.
INNER = frozenset({"sign_in", "account_id", "user_id", "created_at", "updated_at"})
WEIGHTS = ("kg", "mean_kg")  # the fields a weigh-in's kg, or a day's mean of them, is given in


def weighed(answer):
    """The answer with each body weight at a weigh-in's step, 0.01 kg (body.sent_kg), wherever it stands: an entry, the
    entry as it was, a day's mean, the entry a refusal shows. The store keeps a pound's exact kg (150.3 lb is
    68.17493321100001), and an assistant quotes a number as it is given. Every other kg Spotter keeps is at 2 decimals
    already, so it stays as it is. The names of INNER are left out at every depth. An answer with nothing to round or to
    leave out is handed back itself, not a copy: atomic knows a private save by its exact bytes."""
    if isinstance(answer, dict):
        kept = {k: v for k, v in answer.items() if k not in INNER}
        out = {k: body.sent_kg(v) if k in WEIGHTS and type(v) is float else weighed(v) for k, v in kept.items()}
        same = len(kept) == len(answer) and all(out[k] is v or type(v) is float and out[k] == v for k, v in kept.items())
        return answer if same else out
    if isinstance(answer, list):
        out = [weighed(v) for v in answer]
        return answer if all(new is old for new, old in zip(out, answer)) else out
    return answer


def shape(function: str, answer: dict, write: bool) -> dict:
    """The answer with the shape's fields it lacks (module notes), or as it is when it is exempt; its body weights as an
    assistant is given them either way (weighed)."""
    answer = weighed(answer)
    if exempt(answer):
        return answer
    out = dict(answer)
    if write:
        ids = out.get("ids")
        if "id" not in out and isinstance(ids, list) and len(ids) == 1 and type(ids[0]) is int:
            out["id"] = ids[0]
        if "revision" not in out and type(out.get("id")) is int:
            revision = _revision(out)
            if revision is not None:
                out["revision"] = revision
        if "summary" not in out:
            words = _write_summary(function, out)
            if words is not None:
                out["summary"] = words
    elif "summary" not in out:
        words = _read_summary(function, out)
        if words is not None:
            out["summary"] = words
    return out
