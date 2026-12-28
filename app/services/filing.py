"""Where what a person wants is kept (contract one-way-in). set_goal is the one way in, and nobody chooses a place: what is sent says
it, by one rule in this order.

goal_id                     a change of that row: a goal's, or an amount's (amount)
an amount of something      amount_of names a thing of targets.OF: kept to each day or week, in services/targets.py (amount)
words with no number        a note of the kind aim, in services/memory.py (words)
anything else               a goal, by its kind, in services/goals.py

amount_of(data) -> (thing, the refusal)   what an amount in the call is of, None for no amount. A kind or a measurement that is one of
                                          these by another name, such as calories or sleep_hours, is read as it.
amount(s, user, thing, data, by, row)     sets, changes or takes away an amount, in set_goal's own locked transaction
is_words(data), words(user_id, data, by)  the person's own words, with nothing in them that Spotter counts

Every answer says its shape: REACH or STAY for a goal, AMOUNT, or WORDS."""
import re

from app import formatting, links, rules, users
from app.services import common, memory, subjects, targets

REACH, STAY, AMOUNT, WORDS = "reach", "stay", "amount", "words"
# What else says that a call is an amount of a thing: a word for it that people and older clients use.
CALLED = {rules.name_key(name.replace("_", " ")): thing for name, thing in (
    *((thing, thing) for thing in targets.OF), ("calories", "food"), ("kcal", "food"), ("sessions", "workouts"),
    ("cardio_weekly", "cardio"), *((target.measured, thing) for thing, target in targets.OF.items() if target.measured))}
LIMIT_OF = {"or more": "low", "or less": "high"}  # an amount sent as a limit to keep, by the side that is good
THE_WHOLE = "fitness"  # what words are about that name nothing Spotter knows, such as feel fitter: a note is about something
NO_FIELD = {"target_date": "an amount is kept to every day or week, so it has no date",
            "start_value": "an amount has no start", "exercise": "an amount is of everything of its kind"}
SAVED_WORDS = "Saved in your words. There is no number in it that Spotter counts, so it has no progress."
# With a number in the words, whoever sent them is told how it would count.
NUMBER_IN = "There is a number in the words. If it is a target, send it with kind and target_value, or with amount_of."
WORDS_NUMBER = "Saved in your words, so it has no progress."
WORDS_THERE = "This is saved in your words already."
NOTES_OFF = ("Not kept: there is no number in it that Spotter counts, so it would be a note, and notes are off for this account. "
             "You can turn them on, on Private notes under Settings.")


def amount_of(data: dict) -> tuple[str | None, dict | None]:
    asked = data.get("amount_of")
    if common.sent(asked):
        thing = _thing(asked)
        return thing, None if thing else rules.error(
            "invalid_field", f"amount_of '{rules.quote(asked)}' is not an amount Spotter keeps.",
            f"Use one of: {', '.join(targets.OF)}. For something else, leave amount_of out and send the person's words as text.",
            field="amount_of")
    if common.sent(data.get("goal_id")):
        return None, None
    kind = data.get("kind")
    return _thing(data.get("measurement_kind") if kind == "measurement" else kind), None


def _thing(name) -> str | None:
    return CALLED.get(rules.name_key(name.replace("_", " "))) if isinstance(name, str) else None


def amount(s, user, thing: str, data: dict, by: str, row=None) -> dict:
    """row: the amount's own, for a call that names it by goal_id."""
    target, status = targets.OF[thing], data.get("status") or None
    if status not in (None, "open", "dropped"):
        return rules.error("invalid_field", "An amount is never hit: it stands until the person takes it away.",
                           "To take it away, send status dropped.", field="status")
    was = targets.now(s, user).get(thing)
    raw = next((data[name] for name in ("target_value", LIMIT_OF[target.side]) if common.sent(data.get(name))), None)
    if raw is None and row is not None and status == "open":
        raw = row.target_value
    value, err = (None, None) if status == "dropped" else targets.check(thing, raw)
    if err:
        return {**err, "field": "target_value"}
    today = users.today_for(user)
    moved = targets.put(s, user, thing, value, by)
    held = targets.said(thing, was if value is None else value) if (value, was) != (None, None) else None
    if value is None:
        said = f"Taken away: {held}. The days it held for keep it." if moved else f"There was no {target.word.lower()}."
    elif moved:
        said = f"Saved: {held}, from {formatting.day(today, today)}." + (
            f" It was {formatting.show(was, target.quantity)}." if was is not None else "")
    else:
        said = f"Set already: {held}."
    kept = targets.row(s, user.id, thing)
    return {"kind": "goal", "shape": AMOUNT, "id": kept and kept.id, "saved": said, "summary": said,
            "amount": {"of": thing, "value": value, "was": was, "says": value is not None and held or None,
                       "revision": kept and kept.revision, "undo": _undo(thing, was) if moved else None},
            "warnings": [f"{name} was ignored: {why}." for name, why in NO_FIELD.items() if common.sent(data.get(name))],
            "links": {"goals": links.page("goals")}}


def _undo(thing: str, was) -> dict:
    """What set_goal takes to put an amount back as it was: the same for all of them, wherever one is kept."""
    return {"amount_of": thing, **({"status": "dropped"} if was is None else {"target_value": was})}


def is_words(data: dict) -> bool:
    """Whether a call holds the person's words and nothing that a goal or an amount is made of. A date stays with them."""
    return common.sent(data.get("text")) and not any(
        common.sent(value) for name, value in data.items() if name not in ("text", "target_date", "weight_unit", "key"))


def words(user_id: int, data: dict, by: str) -> dict:
    """What they said, as a note: the same for everyone whose notes Claude does not see, whatever is stored."""
    text, numbered = data["text"], bool(re.search(r"[0-9]", str(data["text"])))
    out = {"kind": "context", "shape": WORDS, "warnings": [NUMBER_IN] if numbered else [], "links": {"goals": links.page("goals")}}
    if not memory.kept(user_id):
        return {**out, "saved": False, "summary": NOTES_OFF}
    about = subjects.spoken(text)[:subjects.ABOUT_MAX] if isinstance(text, str) else []
    note = {"text": text, "kind": "aim", "about": about or [THE_WHOLE], "lasts": "until changed"}
    if common.sent(data.get("target_date")):
        note["for_date"] = data["target_date"]
    kept = memory.save(user_id, note, by)
    if "error" in kept:
        return kept
    said = WORDS_THERE if kept.get("duplicate") else WORDS_NUMBER if numbered else SAVED_WORDS
    return {**out, "saved": said, "summary": said,
            **({"id": kept["id"], "revision": kept["note"]["revision"]} if "note" in kept else {})}
