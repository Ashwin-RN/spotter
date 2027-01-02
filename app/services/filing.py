"""Where what a person wants is kept (contract one-way-in). set_goal is the one way in, and nobody chooses a place: what is sent says
it, by one rule in this order.

goal_id                     a change of that row: a goal's, or an amount's (amount)
an amount of something      amount_of names a thing of targets.OF: kept to each day or week, in services/targets.py (amount). Any other
                            name is of a thing of the person's own, such as a mineral or a drink, there or to be (own_amount)
words with no number        a note of the kind aim, in services/memory.py (words)
anything else               a goal, by its kind, in services/goals.py

amount_of(data) -> (thing, the refusal)   what an amount in the call is of, OWN for one of their own, None for no amount. A kind or a
                                          measurement that is one of the 9 by another name, such as calories or sleep_hours, is read as it.
amount(s, user, thing, data, by, row)     sets, changes or takes away an amount, in set_goal's own locked transaction. Of a thing of their
                                          own the number has its unit and its days in it (own_amount)
is_words(data), words(user_id, data, by)  the person's own words, with nothing in them that Spotter counts

Every answer says its shape: REACH or STAY for a goal, AMOUNT, or WORDS."""
import re
from typing import NamedTuple

from app import formatting, links, pieces, rules, shapes, users
from app.services import amounts, cardio, common, food, happened, holding, memory, subjects, targets, things
from app.thing_store import Thing

REACH, STAY, AMOUNT, WORDS = "reach", "stay", "amount", "words"
# What else says that a call is an amount of a thing: a word for it that people and older clients use.
CALLED = {rules.name_key(name.replace("_", " ")): thing for name, thing in (
    *((thing, thing) for thing in targets.OF), ("calories", "food"), ("kcal", "food"), ("sessions", "workouts"),
    ("cardio_weekly", "cardio"), *((target.measured, thing) for thing, target in targets.OF.items() if target.measured))}
FOOD_HAS = {"kcal": "food", **food.MACRO_NAMES}  # what a food keeps a number of in a column, as one of the 9
OWN = "own"  # what amount_of gives for a name that is none of the 9
NEVER_HIT = ("An amount is never hit: it stands until the person takes it away.", "To take it away, send status dropped.")
LIMIT_OF = {"or more": "low", "or less": "high"}  # what an amount is sent as where the person said a side: at least, at most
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
        if not isinstance(asked, str) or len(asked) > things.WORDS:  # no name of anything
            return None, _no_amount(asked)
        in_food = None if happened._named(asked, shapes.of(shapes.NUMBER)) else amounts.KEPT.get(rules.words_key(asked))
        return _thing(asked) or FOOD_HAS.get(in_food) or OWN, None
    if common.sent(data.get("goal_id")):
        return None, None
    kind = data.get("kind")
    return _thing(data.get("measurement_kind") if kind == "measurement" else kind), None


def _no_amount(name) -> dict:
    return rules.error("invalid_field", f"amount_of '{rules.quote(name)}' is not an amount Spotter keeps.",
                       f"Use one of: {', '.join(targets.OF)}. For something else, leave amount_of out and send the person's words as text.",
                       field="amount_of")


def _thing(name) -> str | None:
    return CALLED.get(rules.name_key(name.replace("_", " "))) if isinstance(name, str) else None


# ---------------------------------------------------------------- a thing of their own

SAID = re.compile(r"\s*([-+]?[0-9][0-9.,]*)\s*(.*?)\s*(?:(?:\b(?:a|an|per|each|every)\s+|/\s*)(day|week)|\b(daily|weekly))?\s*", re.IGNORECASE | re.DOTALL)
TIMES = {"times", "time", "x", "×"}  # how a count is said: any other word beside a number is a unit
_THOUSANDS = re.compile(r"[-+]?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]*)?")


class _Asked(NamedTuple):
    """What a call says of an amount. field: where its number was sent. days: None where it says none."""
    field: str
    raw: object
    number: object
    unit: str
    days: int | None
    side: str | None


def _asked(data: dict, given: dict) -> _Asked:
    """"400 mg", "14 units a week" or 400."""
    field, raw = next(iter(given.items()), ("low", None))
    found = SAID.fullmatch(raw) if isinstance(raw, str) else None
    number, unit, every, each = found.groups() if found else (raw, "", None, None)
    if found and _THOUSANDS.fullmatch(number):
        number = number.replace(",", "")
    side = next((side for side, limit in LIMIT_OF.items() if limit == field), targets.WAYS.get(data.get("direction")))
    return _Asked(field, raw, number, unit, {"day": 1, "daily": 1, "week": 7, "weekly": 7}.get((every or each or "").casefold()), side)


def own_amount(s, user, data: dict, by: str, row=None) -> dict:
    """All of it or none: a target that is refused starts no thing. row: as amount's."""
    if (data.get("status") or None) not in (None, "open", "dropped"):
        return rules.error("invalid_field", *NEVER_HIT, field="status")
    out, err = amounts.whole_or_none(s, _own_amount, user, data, by, row)
    return err or out


def _counted(name: str, unit: str) -> bool:
    """Whether a number is of how many times, not of a unit: "3 times", or "3 saunas" of sauna."""
    return unit.casefold() in TIMES or bool(unit) and rules.words_key(unit) in {rules.words_key(name), rules.words_key(f"{name}s")}


def _meant(s, user_id: int, name: str, unit: str):
    """The thing of theirs a name is of. What a food or a pill holds comes first. What a unit measures, a mass or a time, is
    of nothing else, so that it is the same target whether it or a time of the thing came first. A count is of the thing itself."""
    sorts = ((things.SUBSTANCE,) if things.one_unit(unit) in things.MEASURED else (things.OWN,) if _counted(name, unit)
             else (things.SUBSTANCE, things.OWN))
    return next(filter(None, (things.find(s, user_id, name, sort) for sort in sorts)), None)


def named_by(s, row, thing: str, data: dict) -> bool:
    """Whether an amount's row is of what amount_of names. thing: as amount_of gives it."""
    if thing != OWN:
        return targets.thing_of(row) == thing
    named = (look(s, row.user_id, data["amount_of"], sort) for sort in things.SORTS for look in (things.find, things.gone))
    return targets.thing_of(row) in {things.id_of(one) for one in named if one is not None}


def _adds_up(s, user_id: int, name: str) -> bool:
    """Whether a name that is of no thing of theirs can become one: what Spotter keeps by it is no reading, such as a mood or a waist."""
    kind = rules.match_kind(name)[0] or next((kind for kind, word in rules.KIND_WORDS.items() if rules.name_key(word) == rules.name_key(name)), None)
    return not (happened._named(name, shapes.of(shapes.NUMBER)) or kind or _is_weight(name) or happened.named(s, user_id, name))


def _is_training(s, user_id: int, name: str) -> bool:
    """Whether a name is of a lift or an activity, theirs too: those are logged as what they are, and never as something taken."""
    lift, word, _ = rules.find_exercise(name, [e.name for e in common.exercises(s, "lift", user_id)])
    return bool(lift or word or cardio.match_cardio(s, name, user_id, plain=True)[0])


def _is_weight(name: str) -> bool:
    return rules.name_key(name) in {rules.name_key(word) for word in ("weight", *pieces.ALSO["weight"])}


def _own_amount(s, user, data: dict, by: str, row) -> tuple[dict | None, dict | None]:
    no = lambda *said, field="amount_of", code="invalid_field": (None, rules.error(code, *said, field=field))  # noqa: E731
    today, status = users.today_for(user), data.get("status") or None
    given = {name: data[name] for name in ("target_value", *LIMIT_OF.values()) if common.sent(data.get(name))}
    if len(given) > 1:
        return no("An amount has one number.", "Ask which one they want: at least, low alone, or at most, high alone.", field=list(given)[-1])
    asked, had = _asked(data, given), holding.before(s, user.id)
    every, stands = targets.every(s, user), targets.held(s, user, today).on(today)
    thing, name = (s.get(Thing, every[targets.thing_of(row)].thing), None) if row is not None else (None, data.get("amount_of"))
    both = row is not None and common.sent(data.get("amount_of"))  # the way back names the target and the thing that came with it
    if thing is None:
        name, err = things.line(name, "amount_of")
        if err:
            return None, {**err, "field": "amount_of"}
        thing = _meant(s, user.id, name, asked.unit)
        if thing is None and _is_training(s, user.id, name):
            return None, _no_amount(name)
        if thing is None and not _adds_up(s, user.id, name):
            return no(f"'{rules.quote(name)}' does not add up over a day, so it takes no target.", things.WROTE_NOTHING)
    held = every.get(things.id_of(thing)) if thing is not None else None
    its = row or (targets.row(s, user.id, things.id_of(thing)) if thing is not None else None)
    was = stands.get(held.column) if held else None
    stood = held if was is not None else None
    before = stood and stood.said(was, stands.side(stood.column))
    if status == "dropped":
        if held is None:
            return no(f"There is no target on {rules.quote(name or thing.name)}.", things.WROTE_NOTHING)
        moved = targets.put_own(s, user, thing, its, None, by)
        said = f"Taken away: {before}. The days it held for keep it." if moved else f"There was no {held.word.lower()}."
        goes = both and moved and targets.started(its) and amounts.unused(s, thing)
        _, err = things.delete(s, thing, by) if goes else (None, None)
        too = f"{rules.quote(thing.name)} is gone too: it was there only for this target, and nothing was logged of it. undo brings back both." if goes else ""
        return {**_own_answer(its, thing, said, was, _own_undo(its, stood, was, stands, goes and thing) if moved else None, data), **holding.said(too)}, err
    if not given:
        if row is None or status != "open":
            return no(f"The amount of {rules.quote(name or thing.name)} is missing.", f"{things.WROTE_NOTHING} Send low for at least, high for at most.",
                      field="low", code="missing_field")
        asked = asked._replace(number=row.target_value, side=targets.WAYS[row.direction], days=held.days)  # as it was
    if thing is None and not asked.unit:
        return no(f"'{rules.quote(name)}' is not an amount Spotter keeps yet, and '{rules.quote(asked.raw)}' has no unit.",
                  'Nothing was started. Ask them which unit, then send it with the number, such as "400 mg", '
                  'or "3 times a week" for something they do.')
    side = asked.side or (stands.side(stood.column) if stood else None)
    if side is None:
        return no(f"At least or at most {rules.quote(asked.raw)}?", f"{things.WROTE_NOTHING} Send low for at least, high for at most.", field="low")
    value, err = amounts.number(asked.number, "amount", name or thing.name, above=side == "or more")  # at most 0 is none at all
    if err:
        return None, {**err, "field": asked.field}
    started = thing is None or both and thing.deleted_at is not None
    if started:
        thing, err = things.make(s, user.id, *((thing.name, thing.sort, thing.unit) if thing is not None else
                                               (name, things.OWN) if _counted(name, asked.unit) else (name, things.SUBSTANCE, asked.unit)))
        if err:
            return None, err
        thing = holding.read_as(s, thing)
    if thing.sort == things.SUBSTANCE or things.one_unit(asked.unit) in things.MEASURED:  # a count takes no number of a unit
        kept = thing.unit if thing.sort == things.SUBSTANCE else "times"
        turned, err = things.in_unit(value, asked.unit or kept, kept)
        if err:
            return None, {**err, "field": asked.field}
        value = float(turned)
    its = its or targets.row(s, user.id, things.id_of(thing))  # a thing that was made, or is back
    err = None if its is not None and its.status == "open" else things.no_target(s, thing)
    if err:
        return None, err
    if thing.followed == things.NOT_FOLLOWED:
        things.follow(s, thing, things.IN_FOOD_TOO if thing.sort == things.SUBSTANCE else things.WHEN_TAKEN, by)
    days = asked.days or (stood.days if stood else 1)
    moved = targets.put_own(s, user, thing, its, value, by, side, days, started)
    its, now = its or targets.row(s, user.id, things.id_of(thing)), targets.every(s, user)[things.id_of(thing)]
    says, extra = now.said(value, side), ""
    if thing.sort == things.OWN:
        extra = f"Each one they log is kind taken, name {rules.quote(thing.name)}, count."
    said = f"Saved: {says}, from {formatting.day(today, today)}." if moved else f"Set already: {says}."
    if moved and stood:
        each = "" if stood.days == days else " a week" if stood.days == 7 else " a day"
        said += f" It was {stood.show(was)}{each} {stands.side(stood.column)}."
    if thing.sort == things.SUBSTANCE:
        said += (" Counts what you take. Food is not counted." if thing.followed != things.IN_FOOD_TOO else
                 " Counts food and what you take." if thing.id in things.food_from(s, user.id, today) else
                 " Counts what you log of it. Food counts once a food or a pill says how much it holds.")
    news, _ = holding.news(s, user.id, had)
    both = started and amounts.unused(s, thing)
    back = "To take back both: set_goal as undo has it." if both else ""
    out = _own_answer(its, thing, said, was, _own_undo(its, stood, was, stands, both and thing) if moved else None, data, says, holding.plain(value))
    return {**out, **holding.said(news, back, extra)}, None


def _own_undo(its, stood, was, stands, both: Thing | bool = False) -> dict:
    """What set_goal takes to put it back as it was. its: the row that was changed: 2 things of theirs can have 1 name. The number is the one that is kept,
    whole, and not as it is read. both: the thing that comes or goes with it, which is then named too."""
    row = {"goal_id": its.id, "revision": its.revision, **({"amount_of": both.name} if both else {})}  # sent after a later change, it is refused as stale
    if stood is None:
        return {**row, "status": "dropped"}
    number = " ".join(filter(None, (formatting.whole(was), stood.quantity)))
    return {**row, LIMIT_OF[stands.side(stood.column)]: f"{number} a {'week' if stood.days == 7 else 'day'}"}


def _own_answer(its, thing, said: str, was, undo: dict | None, data: dict, says: str | None = None, value=None) -> dict:
    return {"kind": "goal", "shape": AMOUNT, "id": its.id, "saved": said, "summary": said,
            "amount": {"of": thing.name, "value": value, "was": was, "says": says, "revision": its.revision, "undo": undo},
            "warnings": _ignored(data), "links": {"goals": links.page("goals")}}


def _ignored(data: dict) -> list[str]:
    return [f"{name} was ignored: {why}." for name, why in NO_FIELD.items() if common.sent(data.get(name))]


# ---------------------------------------------------------------- one of the 9


def amount(s, user, thing: str, data: dict, by: str, row=None) -> dict:
    """row: the amount's own, for a call that names it by goal_id, after joined_since. That call changes this row and no other."""
    if thing not in targets.OF:
        return own_amount(s, user, data, by, row)
    target, status, today = targets.OF[thing], data.get("status") or None, users.today_for(user)
    if status not in (None, "open", "dropped"):
        return rules.error("invalid_field", *NEVER_HIT, field="status")
    stands = targets.held(s, user, today).on(today)
    was, had, words = targets.now(s, user).get(thing), stands.side(thing), stands.words.get(target.column)
    given = {name: data[name] for name in ("target_value", *LIMIT_OF.values()) if common.sent(data.get(name))}
    way = data.get("direction") if common.sent(data.get("direction")) else None
    said = {side for side, name in LIMIT_OF.items() if name in given}
    said |= {targets.WAYS.get(way)} if way else set()  # None: they take the word back
    if way not in (None, "none", *targets.WAYS) or len(given) < 2 and len(said) > 1:
        return rules.error("invalid_field", "direction of an amount is up, down or none.", "At least so much: up. At most so much: "
                           "down. To take back which: none.", field="direction")
    if len(given) > 1:
        return rules.error("invalid_field", "An amount has one number.", "At least so much: send low alone. At most so much: send high "
                           "alone. Neither said: send target_value.", field=list(given)[-1])
    raw = next(iter(given.values()), None)
    word = said.pop() if said else targets.KEEP
    if raw is None and row is not None and status == "open":
        raw = row.target_value
    value, err = (None, None) if status == "dropped" else targets.check(thing, raw)
    if err:
        return {**err, "field": "target_value"}
    moved = targets.put(s, user, thing, value, by, word)
    on = targets.held(s, user, today).on(today)
    side = had if value is None else on.side(thing)
    held = targets.said(thing, was if value is None else value, side) if (value, was) != (None, None) else None
    if value is None:
        said = f"Taken away: {held}. The days it held for keep it." if moved else f"There was no {target.word.lower()}."
    elif (value, side) != (was, had):
        stood = None if was is None else formatting.show(was, target.quantity) + (f" {had}" if side != had else "")
        said = f"Saved: {held}, from {formatting.day(today, today)}." + (f" It was {stood}." if stood else "")
    else:
        said = f"Set already: {held}."
    kept = targets.row(s, user.id, thing)
    return {"kind": "goal", "shape": AMOUNT, "id": kept and kept.id, "saved": said, "summary": said,
            "amount": {"of": thing, "value": value, "was": was, "says": value is not None and held or None,
                       "revision": kept and kept.revision,
                       "undo": _undo(thing, was, words, on.words.get(target.column)) if moved else None,
                       **({"stood": stood} if value is not None and was is not None and (value, side) != (was, had) else {})},
            "warnings": _ignored(data),
            "links": {"goals": links.page("goals")}}


def joined_since(s, user, row) -> dict | None:
    """The refusal of a change by the id of an amount whose thing is read as another since, where the one that stands for both is another
    row. Else None."""
    stands = targets.row(s, user.id, targets.thing_of(row))
    if stands.id == row.id:
        return None
    called = rules.quote(targets.every(s, user)[targets.thing_of(stands)].called)
    return rules.error("stale_revision", f"This target changed: what it is of was joined to {called}, which has a target of its own.",
                       f"{things.WROTE_NOTHING} The target of {called} now: goal_id {stands.id}, revision {stands.revision}.")


def _undo(thing: str, was, word: str | None, stands: str | None) -> dict:
    """What set_goal takes to put an amount back as it was: the same for all of them, wherever one is kept. word: the side they
    had said. stands: the one that is there now, None when the amount was taken away."""
    if was is None:
        return {"amount_of": thing, "status": "dropped"}
    if word in ((stands,) if stands else (None, targets.OF[thing].side)):  # the number alone puts it back
        return {"amount_of": thing, "target_value": was}
    return {"amount_of": thing, **({LIMIT_OF[word]: was} if word else {"target_value": was, "direction": "none"})}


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
