"""A thing by the calls an assistant has: started with write_log, kind thing, and changed, undone and deleted with the functions that
change an entry. The rules of a thing are things.py's, and of what it holds amounts.py's. This says which of them a call asks for,
makes 1 version of 1 call, and tells the answer.

start     a thing by its name, followed or not. It only adds: one that is there and stands otherwise is refused, with how to change it.
edit      another name, the thing it is read as, whether it is followed, the word for one, and what 1 of it holds. All of it or none.
undo      the last change, as things.undo gives it.

with_figures  a name get_figures could not read that is of a tracked thing says where its figures are.

entries.py hands a kind of its OWN_WAY here, as a thing is no entry of a day: view, sentence, misread, edit, undo, kept_from (why it
cannot be deleted), delete, and what is said once it is gone and once it is back."""
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import object_session

from app import db, links, rules, users
from app.models import User
from app.services import amounts, common, holding, things
from app.thing_store import Thing, ThingName

KIND, MODEL = Thing.public_kind, Thing
CAN_CHANGE = ("name", "same_as", "follow", "form", "holds")
BESIDE = {"per": "holds"}  # what is sent with a field and is none itself
# Whether a thing is followed, as a call says it, and as an answer does: from food too, or from what is taken alone.
TAKEN_ALONE = "taken"
FOLLOW = {"true": things.IN_FOOD_TOO, TAKEN_ALONE: things.WHEN_TAKEN, "false": things.NOT_FOLLOWED}
_SHOWN = {things.IN_FOOD_TOO: True, things.WHEN_TAKEN: TAKEN_ALONE, things.NOT_FOLLOWED: False}
_HOW = {things.IN_FOOD_TOO: f"{things.TRACKED} in food and in what they take", things.WHEN_TAKEN: f"{things.TRACKED} in what they take",
        things.NOT_FOLLOWED: f"not {things.TRACKED}"}


def _followed(thing: Thing, value) -> tuple[str | None, dict | None]:
    """The word a thing keeps for what was sent. What is taken or done is in no food."""
    word = FOLLOW.get(str(value).strip().casefold())
    if word is None:
        return None, rules.error("invalid_field", f"follow '{rules.quote(value)}' is not one of {', '.join(FOLLOW)}.",
                                 f"{things.WROTE_NOTHING} Send follow: true, false, or {TAKEN_ALONE} to leave food out.", field="follow")
    return (things.WHEN_TAKEN if word == things.IN_FOOD_TOO and thing.sort == things.OWN else word), None


# ---------------------------------------------------------------- in words

def shown(thing: Thing) -> bool | str:
    """Whether a thing is followed, as an answer says it (FOLLOW). What is taken or done is in no food."""
    return True if thing.sort == things.OWN and thing.followed != things.NOT_FOLLOWED else _SHOWN[thing.followed]


def view(thing: Thing) -> dict:
    s = object_session(thing)
    into = holding.read_as(s, thing)
    own = thing.sort == things.OWN
    return {"id": thing.id, "name": thing.name, "sort": thing.sort, "form" if own else "unit": thing.unit,
            "follow": shown(thing),
            "same_as": None if into is thing else into.name, **({"holds": holding.of(s, thing)} if own else {}),
            "revision": thing.revision, "deleted_at": thing.deleted_at.isoformat() if thing.deleted_at else None}


def _stands(thing: Thing) -> dict:
    """What an edit can change of a thing, as it stands."""
    return {field: value for field, value in view(thing).items() if field in CAN_CHANGE}


def _how(thing: Thing) -> str:
    if thing.sort == things.OWN and thing.followed != things.NOT_FOLLOWED:
        return things.TRACKED
    s = object_session(thing)
    if thing.followed == things.IN_FOOD_TOO and holding.read_as(s, thing).id not in things.food_from(
            s, thing.user_id, users.today_for(s.get(User, thing.user_id))):
        return f"{things.TRACKED} by what they log of it"
    return _HOW[thing.followed]


def sentence(thing: Thing) -> str:
    """'Magnesium: kept in mg, tracked in what they take. 14 entries hold it.'"""
    s = object_session(thing)
    into, count = holding.read_as(s, thing), amounts.entries_of(s, thing).count
    own, holds = thing.sort == things.OWN, holding.in_words(s, thing)
    kept = "" if own else f"kept in {rules.quote(thing.unit)}, "
    return " ".join(filter(None, (
        f"{holding.start(thing.name)}: {kept}{_how(thing)}.", f"{holding.start(holding.one_of(thing))} holds {holds}." if holds else "",
        f"Joined to {rules.quote(into.name)}." if into is not thing else "", holding.entries(count, own))))


def gone(thing: Thing) -> str:
    return holding.is_gone(object_session(thing), thing)


def back(thing: Thing) -> str:
    return holding.is_back(object_session(thing), thing)


AREA = {things.SUBSTANCE: "amounts", things.OWN: "taken"}  # get_data's area that has the figures of a thing (fields.py)


def _held_in(s, user_id: int, text: str) -> Thing | None:
    """The tracked thing with the longest name that a text holds, as the one it is read as."""
    words = rules.quote(text).split()
    keys = {rules.words_key(" ".join(words[at:to])): to - at for at in range(len(words)) for to in range(at + 1, len(words) + 1)}
    found = [(keys[key], sort == things.SUBSTANCE, thing_id) for key, sort, thing_id in s.execute(
        select(ThingName.name_key, ThingName.sort, ThingName.thing_id).where(
            ThingName.user_id == user_id, ThingName.name_key.in_(keys)))]
    into = things.roots(s, user_id)
    held = (s.get(Thing, into[thing_id]) for *_, thing_id in sorted(found, reverse=True))
    return next((thing for thing in held if thing.deleted_at is None and thing.followed != things.NOT_FOLLOWED), None)


def with_figures(user_id: int, missed: list[dict]) -> list[dict]:
    """The names get_figures could not read (pieces.named), each that is of a tracked thing with where its figures are."""
    def why(s, miss: dict) -> dict:
        thing = None if miss["field"] != "show" or miss.get("why") or miss.get("failed") else _held_in(s, user_id, miss["name"])
        return miss if thing is None else {**miss, "why": (
            f"{holding.start(thing.name)} is something the person tracks: its figures come from get_data, area {AREA[thing.sort]}.")}
    if not missed:
        return missed
    with db.reading() as s:
        return [why(s, miss) for miss in missed]


def _links(user: User) -> dict:
    return {"day": links.page("day", date=users.today_for(user))}


# ---------------------------------------------------------------- starting one

def start(user_id: int, data: dict | None, by: str) -> dict:
    """Returns {kind, id, revision, changed, duplicate, summary, links[, note, new]} or {error, message, fix}. data: name, follow, and
    unit, which something nobody has yet needs."""
    return holding.whole_write(user_id, data, by, _start)


def _there(s, user_id: int, name: str, unit) -> Thing | None:
    """The thing meant, a deleted one too: what a food or a pill holds first. A unit is of nothing else."""
    sorts = (things.SUBSTANCE,) if common.sent(unit) else (things.SUBSTANCE, things.OWN)
    return next(filter(None, (things.named(s, user_id, name, sort, deleted=True) for sort in sorts)), None)


def _start(s, user: User, data: dict, by: str) -> tuple[dict | None, dict | None]:
    name, err = things.line(data.get("name"), "name")
    if err:
        return None, err
    had, thing = holding.before(s, user.id), _there(s, user.id, name, data.get("unit"))
    if thing is None or thing.deleted_at is not None:
        sort, unit = (things.SUBSTANCE, data.get("unit")) if thing is None else (thing.sort, thing.unit)
        thing, err = things.make(s, user.id, name, sort, unit)
        if err:
            return None, err
    thing = holding.read_as(s, thing)
    word, err = _followed(thing, data.get("follow", True))
    if err:
        return None, err
    stands, there = thing.followed == word, had.get(thing.id) is False
    if there and not stands:
        return None, rules.error(
            "already_known", f"{holding.start(thing.name)} (id {thing.id}) is there already, {_how(thing)}.",
            f"{things.WROTE_NOTHING} To change that: edit_entry, kind {KIND}, entry_id {thing.id}, revision {thing.revision}, details: "
            f"{{follow: {str(data.get('follow', True)).casefold()}}}.", entry_id=thing.id)
    if not stands:
        thing, _ = things.follow(s, thing, word, by)
    news, made = holding.news(s, user.id, had)
    return {"kind": KIND, "id": thing.id, "revision": thing.revision, "changed": [] if there else ["name", "follow"], "duplicate": there,
            "summary": f"{'Already so' if there else 'Kept'}. {sentence(thing)}", "links": _links(user),
            **holding.said(news), **({"new": made} if made else {})}, None


# ---------------------------------------------------------------- changing one

def misread(changes: dict) -> dict | None:
    """What is wrong with an edit before the thing is looked at."""
    sent = [field for field in changes if field != "revision"]
    takes, noun = ", ".join((*CAN_CHANGE, *BESIDE)), common.KIND_LABELS[KIND][0]
    wrong = [rules.error("invalid_field", f"'{rules.quote(field)}' cannot be edited on {noun}.",
                         f"{things.WROTE_NOTHING} In details, {KIND} takes: {takes}.") for field in sent
             if field not in (*CAN_CHANGE, *BESIDE)]
    wrong += [rules.error("invalid_field", f"{field} was sent with no {of}.", f"Send {field} with {of}, or leave it out.")
              for field, of in BESIDE.items() if field in sent and of not in sent]
    if not sent:
        return rules.error("nothing_to_change", "No field to change was given.", f"Give one or more of: {takes}.")
    return rules.combine(wrong) if wrong else None


def _joined_to(s, thing: Thing, value) -> tuple[Thing | None, dict | None]:
    """Read as another from now on, by its name or its id, or as itself again."""
    if not common.sent(value):
        return things.separate(s, thing, None)
    into = things.named(s, thing.user_id, value, thing.sort) if isinstance(value, str) else common.owned(s, Thing, thing.user_id, value)
    if into is None:
        return None, rules.error("not_found", f"same_as '{rules.quote(value)}' is nothing the person has.",
                                 f"{things.WROTE_NOTHING} Send the name or the id of the one it is the same as.", field="same_as")
    return things.join(s, thing, into, None)


def _follows(s, thing: Thing, value) -> tuple[Thing | None, dict | None]:
    word, err = _followed(thing, value)
    return (None, err) if err else things.follow(s, thing, word, None)


STEPS = {"name": lambda s, thing, value: things.rename(s, thing, value, None), "same_as": _joined_to, "follow": _follows,
         "form": lambda s, thing, value: things.word_for_one(s, thing, value, None)}


def _said(field: str, was: dict, now: dict, thing: Thing) -> str:
    """One changed field: what it was and what it is."""
    old, new = was.get(field), now.get(field)
    if field == "holds":
        return holding.moved(old, new)
    if field == "same_as":
        return f"joined to {rules.quote(new)}" if new else f"no longer joined to {rules.quote(old)}"
    if field == "follow":
        return f"now {_how(thing)}"
    return f"{field} from {rules.quote(old)} to {rules.quote(new)}" if old else f"{field} set to {rules.quote(new)}"


def edit(s, user: User, thing: Thing, changes: dict, by: str) -> dict:
    """entries.edit_entry's answer, for a thing. After misread, under the lock."""
    point = s.begin_nested()
    out, err = _edit(s, user, thing, changes, by)
    point.commit() if out and out["changed"] else point.rollback()
    return err or out


def _edit(s, user: User, thing: Thing, changes: dict, by: str) -> tuple[dict | None, dict | None]:
    before, was, figures, had = view(thing), _stands(thing), amounts.figures_of_one(s, user.id), holding.before(s, user.id)
    common.keep_version(s, thing, by, of_amounts="holds" in changes)  # the 1 version of the call: no step keeps its own
    errors = [err for field, step in STEPS.items() if field in changes for err in [step(s, thing, changes[field])[1]] if err]
    told, wrong = amounts.sent(changes.get("holds"), changes.get("per"))
    errors += wrong
    if errors:
        return None, rules.combine(errors)
    days, today = [], users.today_for(user)
    wrote, err = amounts.corrected(s, thing, told) if told else (None, None)
    err = err or (amounts.misfit(s, thing) if "form" in changes else None)
    _, err = (None, err) if err else amounts.fill(s, user.id, figures, by, filled_on=days)
    if err:
        return None, err
    things.follow_named(s, thing, holding.held(s, thing), by)
    things.follow_aimed(s, user.id, by)
    now, label = _stands(thing), common.KIND_LABELS[KIND][0].capitalize()
    changed = [field for field in CAN_CHANGE if was.get(field) != now.get(field)]
    news, made = holding.news(s, user.id, had)
    return {"kind": KIND, "id": thing.id, "changed": changed, "before": before, "after": (view(thing) | ({"new": made} if made else {})) if changed else before,
            "summary": f"{label} changed: {'. '.join(_said(field, was, now, thing) for field in changed)}." if changed else
                       f"{label}: nothing changed. Every value given is already stored.",
            "links": _links(user), **holding.said(
                holding.stays(s, wrote.kept) if wrote else "", holding.earlier(s, thing, figures),
                holding.filled(days, today) if wrote else holding.filled_from(s, thing, days, today),
                holding.left_out(thing, told, wrote.elsewhere) if wrote else "", news)}, None


def _undone(s, thing: Thing, figures: dict, by: str, days: list[date]) -> tuple[int | None, dict | None]:
    _, err = things.undo(s, thing, by)
    if not err:
        things.follow_aimed(s, thing.user_id, by)
    return (None, err) if err else amounts.fill(s, thing.user_id, figures, by, filled_on=days)


def undo(s, thing: Thing, by: str) -> dict:
    """restore_entry's answer with undo_edit, for a thing."""
    was, figures, days = view(thing), amounts.figures_of_one(s, thing.user_id), []
    _, err = amounts.whole_or_none(s, _undone, thing, figures, by, days)
    if err:
        return err
    now, label = view(thing), common.KIND_LABELS[KIND][0].capitalize()
    out = {"kind": KIND, "id": thing.id, "restored": True, "entry": now, "replaced": []}
    if now["revision"] == was["revision"]:
        return {**out, "undone": False, "duplicate": True, "summary": f"{label}: the last edit was already undone, so nothing changed.",
                "note": "There is nothing more to undo. To change it, use edit_entry."}
    return {**out, "undone": True, "duplicate": False, "before": was, "summary": f"{label}: the edit was undone.",
            **holding.said(holding.earlier(s, thing, figures), holding.filled_from(s, thing, days, users.today_for(s.get(User, thing.user_id))))}


# ---------------------------------------------------------------- deleting one

def kept_from(thing: Thing) -> dict | None:
    return things.in_use(object_session(thing), thing)


def delete(thing: Thing, by: str) -> None:
    things.delete(object_session(thing), thing, by)
