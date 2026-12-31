"""What a person took or did, as write_log takes it (kind taken): a pill, a scoop, a sauna. Nothing here names one. The thing is what
they called it (things.py), what it holds is amounts.py's, and one time of it is a Tally.

log       one time a thing was taken: how many, in what form, and what it holds where that was said. A name nobody has is kept at once.
          With no count, what the thing holds is kept and no time is logged, and only where a figure came: a name alone may be a pill
          the person took, so it is refused and never lost.
view      a time as every answer gives it. sentence: the same in words, with what it holds.
key       what makes two times the same, by its parts. key_of: of a time that is there. A figure that is another one makes them 2.
asks      what an answer asks for: how much of something the thing holds, where nobody knows.

A figure sent with a count is of that time alone where the thing has one, and the thing's from then on where it had none. No answer
says whether an amount is much or little."""
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import object_session

from app import db, formatting, links, rules, users
from app.models import User
from app.services import amounts, common, things, weight
from app.services.amounts import Told
from app.services.lifts import _joined
from app.thing_store import NAME, Amount, Tally, Thing, amounts_of

KIND = "taken"
CAN_CHANGE = ("date", "form", "notes")
SAID_EACH = 4  # amounts named one by one in an answer: more are counted
OTHERS_SHOWN = 40  # names a person has, beside a new one


# ---------------------------------------------------------------- in words

def _plain(value: float) -> int | float:
    return int(value) if value == int(value) else value


def _root(s, row) -> Thing:
    return s.get(Thing, things.roots(s, row.user_id)[row.thing_id])


def much(count: float, form: str | None) -> str:
    """'2 × scoop', and '2 ×' where no word for one was said."""
    return " ".join(filter(None, (f"{formatting.amount(count, None)} ×", form)))


def one_of(thing: Thing) -> str:
    return f"1 × {rules.quote(thing.unit or thing.name)}"


def _held(s, row) -> list[tuple[Amount, Thing]]:
    """Each amount of a time or of a thing, with what it is of, as that is read now."""
    roots = things.roots(s, row.user_id)
    return [(one, s.get(Thing, roots[one.thing_id])) for one in amounts_of(s, [row])[row.id]]


def as_said(one: Amount) -> str:
    """The figure as it was sent, and how many it is for: '200 mg per 2'."""
    return formatting.amount(one.said_value, one.said_unit) + (
        " for 1" if one.said_per is None else f" per {formatting.amount(one.said_per, None)}")


def _amount(one: Amount, thing: Thing) -> str:
    """'100 mg of magnesium', with the figure as it was sent where that is another, and whether it is an estimate."""
    figure = formatting.amount(one.value, thing.unit)
    told = "" if as_said(one) in (f"{figure} for 1", f"{figure} per 1") else f" ({as_said(one)})"
    return f"{figure} of {rules.quote(thing.name)}{told}{', estimated' if one.source in amounts.ESTIMATED else ''}"


def what_it_holds(s, row) -> str:
    """The amounts of a time or a thing that have a figure, in words; '' for none. Many are counted, known or not."""
    held = _held(s, row)
    if len(held) > SAID_EACH:
        return f"{formatting.show(len(held), 'count')} things in it"
    return _joined([_amount(one, thing) for one, thing in held if one.value is not None])


def sentence(row, today: date) -> str:
    """'Magnesium, 2 × pill, Thu 31 Dec: 200 mg of magnesium (100 mg for 1).'"""
    s = object_session(row)
    holds = what_it_holds(s, row)
    return (f"{rules.quote(_root(s, row).name)}, {much(row.value, row.word and rules.quote(row.word))}, "
            f"{formatting.day(row.date, today)}{f': {holds}' if holds else ''}.")


def holds_of(s, row) -> list[dict]:
    """The amounts of a row as an answer gives them, by the names a call sends."""
    return [{"name": thing.name, "amount": None if one.value is None else _plain(one.value), "unit": thing.unit, "from": one.source,
             **({} if one.value is None else {"as_said": as_said(one)})} for one, thing in _held(s, row)]


def view(row, *, holds: bool = True) -> dict:
    s = object_session(row)
    return {"id": row.id, "date": row.date.isoformat(), "name": _root(s, row).name, "count": _plain(row.value), "form": row.word,
            **({"holds": holds_of(s, row)} if holds else {}), **({"notes": row.notes} if row.notes else {}),
            "logged_by": row.logged_by, "zone": row.zone, "revision": row.revision,
            **{at: value.isoformat() if (value := getattr(row, at)) else None for at in ("created_at", "updated_at", "deleted_at")}}


def key(on: date, thing_id: int, count: float, form: str | None) -> str:
    return common.dedupe_key(on, KIND, thing_id, count, rules.words_key(form or ""))


def key_of(row) -> str:
    return key(row.date, row.thing_id, row.value, row.word)


# ---------------------------------------------------------------- what an answer asks

def asks(s, row, thing: Thing, new: bool) -> str:
    """What to do about what one of a thing holds and nobody knows, or ''. new: whether the thing was made just now, as the person is
    asked once."""
    lacks = [rules.quote(of.name) for one, of in _held(s, row) if one.value is None]
    if not lacks:
        return ""
    what = f"How much {_joined(lacks)} {one_of(thing)} holds is"
    send = "kind taken, the same name, holds with from: estimate and no count"
    say = "Say in your reply that it is an estimate."
    return (f"{what} not known. Ask once for the product or its label. If they cannot say, do not leave it: send your estimate of a usual "
            f"one, {send}, so that nothing is logged twice. {say}" if new else
            f"{what} still not known, and they were asked before. Send your estimate of a usual one now: {send}. {say}")


def _ids(s, user_id: int) -> set[int]:
    return set(s.scalars(select(Thing.id).where(Thing.user_id == user_id)))


def new_names(s, user_id: int, before: set[int]) -> str:
    """What is new to the person since there were only these things, beside what they had of the same sort, or ''."""
    live = s.scalars(select(Thing).where(Thing.user_id == user_id, Thing.deleted_at.is_(None)).order_by(Thing.id)).all()
    new = [thing for thing in live if thing.id not in before]
    if not new:
        return ""
    sorts = {thing.sort for thing in new}
    names = list(dict.fromkeys(rules.quote(thing.name) for thing in new))
    others = [name for name in dict.fromkeys(rules.quote(thing.name) for thing in live if thing.id in before and thing.sort in sorts)
              if name not in names]
    said = f"New: {_joined(names)}."
    if not others:
        return said
    more = len(others) - OTHERS_SHOWN
    others = [*others[:OTHERS_SHOWN], *([f"{formatting.show(more, 'count')} more"] if more > 0 else [])]
    which, those = (("it could be one of these", "the") if len(names) == 1 else ("any new one could be one they have", "those"))
    return (f"{said} The person also has {_joined(others)}. If {which}, ask them. Only on their yes, join {those} 2 names: "
            "edit_entry, kind thing.")


def _left_out(told: list[Told], names: list[str]) -> str:
    """The amounts that are a food's own numbers, each as it was sent, or ''."""
    figures = []
    for one in (one for one in told if one.name in names):
        figure = "" if one.value is None else formatting.amount(one.value, one.unit or None)
        itself = figure and rules.words_key(one.unit or "") in amounts.KEPT  # a unit that says what it is of, such as kcal
        figures.append(figure if itself else " ".join(filter(None, (figure, rules.quote(one.name)))))
    was = "was" if len(figures) == 1 else "were"
    return f"{_joined(figures)} {was} left out. Spotter counts these only on food entries." if figures else ""


def _unsaved(names: list[str]) -> str:
    """What a repeat brought that is not known yet."""
    said = _joined([rules.quote(name) for name in names]) if len(names) <= SAID_EACH else f"{len(names)} things"
    return f"How much {said} it holds was not saved. Send holds again with no count." if names else ""


def _filled(filled: int) -> str:
    return f"{formatting.show(filled, 'count')} logged before now {'has' if filled == 1 else 'have'} it too." if filled else ""


def _note(*parts: str) -> dict:
    said = " ".join(filter(None, parts))
    return {"note": said} if said else {}


# ---------------------------------------------------------------- logging one

def log(user_id: int, data: dict | None, by: str) -> dict:
    """Returns {kind, id, duplicate, entry, summary, links[, note]}, or for what a thing holds alone {kind thing, id, revision, changed,
    duplicate, summary, links[, note]}, or {error, message, fix}. data: name, count, form, holds (a list of {name, amount, unit,
    from}) and per, with date, notes and allow_repeat."""
    data, err = common.check_data(data)
    err = err or common.check_by(by)
    if err:
        return err
    with db.session_scope() as s:
        user = common.lock_user(s, user_id)
        if user is None:
            return common.no_account()
        limited = common.check_write_limit(s, user.id)
        if limited:
            return limited
        if not weight._allowed(s, user, by):
            return weight._refused()
        out, err = amounts.whole_or_none(s, _log, user, data, by)
        return err or out


def _log(s, user: User, data: dict, by: str) -> tuple[dict | None, dict | None]:
    today = users.today_for(user)
    name, no_name = things.line(data.get("name"), "name")
    told, wrong = amounts.sent(data.get("holds"), data.get("per"))
    on, no_day = rules.entry_date(data.get("date"), today)
    notes, long = common.entry_notes(data)
    form, no_form = things.line(data["form"], "form") if common.sent(data.get("form")) else (None, None)
    count, no_count = amounts.number(data["count"], "count") if common.sent(data.get("count")) else (None, None)
    errors = [err for err in (no_name, no_count, no_form, *wrong, no_day, long) if err]
    if errors:
        return None, rules.combine(errors)
    before = _ids(s, user.id)
    thing = things.find(s, user.id, name, things.OWN)
    known = any(one.value is not None and not amounts.of_a_food(one.name) for one in told)
    if count is None and (thing is None or not known):
        return None, rules.error("missing_field", f"No count was sent for {rules.quote(name)}.",
                                 f"{things.WROTE_NOTHING} Send count if they said how many they took. Otherwise ask.", field="count")
    if count is None:
        return _kept(s, thing, told, before, by, today)
    out = {"kind": KIND, "links": {"day": links.page("day", date=on)}}
    if thing is not None and not common.truthy(data.get("allow_repeat")):
        again = key(on, things.named(s, user.id, name, things.OWN).id, count, things.one_unit(form) if form else thing.unit)
        was = next((one for one in common.logged_under(s, Tally, user.id, on, again) if key_of(one) == again and not amounts.beside(s, one, told)[0]), None)
        if was is not None:
            left_out = common.note_left_out([(again, notes)], [(again, was.notes)])
            return {**out, "id": was.id, "duplicate": True, "entry": view(was, holds=False),
                    "summary": f"Already logged: {sentence(was, today)}{left_out}",
                    **_note(common.duplicate_note("entry"), _unsaved(amounts.beside(s, was, told)[1]) or asks(s, was, thing, False))}, None
    thing, err = (thing, None) if thing is not None else things.make(s, user.id, name, things.OWN, form)
    if not err and form:
        thing, err = things.word_for_one(s, thing, form, by)
    if err:
        return None, err
    new = thing.id not in before
    learned, err = amounts.first(s, thing, told) if new else amounts.holds(s, thing, told, by)
    if err:
        return None, err
    now, named = db.utcnow(), things.named(s, user.id, name, things.OWN)
    row = Tally(user_id=user.id, thing_id=named.id, name=NAME, value=count, word=thing.unit, date=on, notes=notes, logged_by=by,
                zone=user.time_zone, revision=1, created_at=now, updated_at=now, dedupe_key=key(on, named.id, count, thing.unit))
    s.add(row)
    s.flush()
    wrote, err = amounts.first(s, row, told)
    if err:
        return None, err
    return {**out, "id": row.id, "duplicate": False, "entry": view(row, holds=False), "summary": f"Logged {sentence(row, today)}",
            **_note(asks(s, row, thing, new), "" if new else _filled(learned[1]), _left_out(told, wrote.elsewhere), new_names(s, user.id, before))}, None


def _kept(s, thing: Thing, told: list[Told], before: set[int], by: str, today: date) -> tuple[dict | None, dict | None]:
    """What 1 of a thing holds, said with no time of it."""
    out, err = amounts.holds(s, thing, told, by)
    if err:
        return None, err
    wrote, filled = out
    there = amounts.there_already(s, thing, told, wrote.kept, "thing", thing.name)
    if there:
        return None, there
    of = f"{one_of(thing)} of {rules.quote(thing.name)}" if thing.unit else one_of(thing)
    return {"kind": "thing", "id": thing.id, "revision": thing.revision, "changed": ["holds"], "duplicate": False,
            "summary": " ".join(filter(None, (f"Nothing more was logged. Kept: what {of} holds.", _filled(filled),
                                              f"It holds {what_it_holds(s, thing)}."))),
            "links": {"day": links.page("day", date=today)},
            **_note(asks(s, thing, thing, False), _left_out(told, wrote.elsewhere), new_names(s, thing.user_id, before))}, None
