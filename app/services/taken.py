"""What a person took or did, as write_log takes it (kind taken): a pill, a scoop, a sauna. Nothing here names one. The thing is what
they called it (things.py), what it holds is amounts.py's, and one time of it is a Tally.

log       one time a thing was taken: how many, in what form, and what it holds where that was said. A name nobody has is kept at once.
          With no count, what the thing holds is kept and no time is logged, and only where a figure came: a name alone may be a pill
          the person took, so it is refused and never lost.
view      a time as every answer gives it. sentence: the same in words, with what it holds.
come_to   some times of one thing as a card says them: how many, and the amount that stands for them.
on_days   some times as a day's log has them. tracked: what the things they track come to on each day. over: the same over some days.
key       what makes two times the same, by its parts. key_of: of a time that is there. A figure that is another one makes them 2.
What it holds, in the words of an answer, is holding.py's.

A figure sent with a count is of that time alone where the thing has one, and the thing's from then on where it had none. What one holds
belongs to the word it was said for (1 tablet): a time logged by another word never changes either, and what one of that holds is not known
until it is said, with that word as form and no count. Then the thing takes both. No answer
says whether an amount is much or little."""
from datetime import date, timedelta
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import object_session

from app import day_rules, db, formatting, links, rules, users, whole
from app.models import User
from app.services import amounts, common, holding, things
from app.services.amounts import Told
from app.thing_store import NAME, Tally, Thing

KIND = "taken"
CAN_CHANGE = ("date", "count", "form", "notes", "holds")

# ---------------------------------------------------------------- in words

def much(count: float, form: str | None) -> str:
    """'2 × scoop', and '2 ×' where no word for one was said."""
    return " ".join(filter(None, (f"{formatting.amount(count, None)} ×", form)))


def many(s, thing: Thing, count: float, word: str | None, name: str | None = None) -> str:
    """How many of a thing: "6 min" and "1 session" where the word for 1 is a unit (amounts.unit_of), else "2 × pill". name: what stands after
    the × in place of the word."""
    unit = word and amounts.unit_of(s, thing, word)
    return formatting.amount(count, unit) if unit else much(count, word if name is None else name)


def called(s, row) -> Thing:
    """What was taken, as it is read now."""
    return holding.read_as(s, s.get(Thing, row.thing_id))


def counted_in(s, row) -> tuple[Thing, str]:
    """(what was taken, the word for 1 of it). A time said with no word has the one that the thing has now, as log gives it."""
    thing = called(s, row)
    return thing, row.word or thing.unit or thing.name


class ComesTo(NamedTuple):
    """thing: what was taken, as it is read now. one: the word for 1 of it. count: how many. of: what they hold that stands for them, the only
    thing 1 of them holds or the only one it is named for, else None. held: how much of that. many: how many, in words."""
    thing: Thing
    one: str
    count: float
    of: Thing | None
    held: whole.Sum
    many: str

    @property
    def said(self) -> str:
        """'2 × magnesium pill': the name, and the word for 1 where the name does not end with it."""
        name = self.thing.name
        return much(self.count, name if rules.words_key(name).endswith(rules.words_key(self.one)) else f"{name} {self.one}")


def come_to(s, rows: list[Tally]) -> ComesTo:
    """rows: of one thing and one word for 1 of it (counted_in)."""
    (thing, one_), each = counted_in(s, rows[0]), [pair for row in rows for pair in holding.held(s, row)]
    of = list({one.id: one for _, one in each}.values())
    of = of if len(of) == 1 else things.named_for(s, thing, of)
    leads = of[0] if len(of) == 1 else None
    count = whole.added((row.value, False) for row in rows).value
    return ComesTo(thing, one_, count, leads, whole.added(
        (one.value, one.source in amounts.ESTIMATED) for one, of_ in each if of_ is leads), many(s, thing, count, one_))


def _said(s, row, thing: Thing, holds: str, on: str = "") -> str:
    return f"{rules.quote(thing.name)}, {rules.quote(many(s, thing, row.value, row.word))}{on}{f': {holds}' if holds else ''}."


def sentence(row, today: date) -> str:
    """'Magnesium, 2 × pill, Thu 31 Dec: 200 mg of magnesium (100 mg for 1).'"""
    s = object_session(row)
    return _said(s, row, called(s, row), holding.in_words(s, row), f", {formatting.day(row.date, today)}")


def view(row, *, holds: bool = True) -> dict:
    s = object_session(row)
    return _view(row, called(s, row).name, {"holds": holding.of(s, row)} if holds else {})


def _view(row, name: str, holds: dict) -> dict:
    return {"id": row.id, "date": row.date.isoformat(), "name": name, "count": holding.plain(row.value), "form": row.word,
            **holds, **({"notes": row.notes} if row.notes else {}),
            "logged_by": row.logged_by, "zone": row.zone, "revision": row.revision,
            **{at: value.isoformat() if (value := getattr(row, at)) else None for at in ("created_at", "updated_at", "deleted_at")}}


# ---------------------------------------------------------------- over some days

def on_days(s, rows: list[Tally]) -> dict[int, tuple[dict, str]]:
    """{the id of each time: (its view, with what it holds where it holds something, the same in words with no day)}, for one person."""
    if not rows:
        return {}
    roots, holds, words = things.roots(s, rows[0].user_id), holding.of_each(s, rows), holding.words_of(s, rows)
    of = {row.id: s.get(Thing, roots[row.thing_id]) for row in rows}
    return {row.id: (_view(row, of[row.id].name, holds[row.id]), _said(s, row, of[row.id], words[row.id])) for row in rows}


def _in_words(thing: Thing, held: whole.Sum, colon: str = "", after: str = "") -> str:
    """'Magnesium 210 mg (90 mg of it estimated)', by the words a card has in a list."""
    figure = whole.listed(whole.figure(held, thing.unit, lambda v: formatting.amount(v, thing.unit)))
    return whole.named(f"{rules.quote(thing.name)}{colon}", {**figure, "words": f"{figure['words']}{after}"})


def tracked(held: list[tuple[Thing, amounts.ByDay]], today: date) -> dict[date, str]:
    """{day: what the things they track come to on it, in words}, of the days that have any. held: as amounts.tracked gives it."""
    by: dict[date, list[str]] = {}
    for thing, days in held:
        for day, total in days.sums.items():
            by.setdefault(day, []).append(_in_words(thing, total.every))
    return {day: f"{things.TRACKED.capitalize()}{' so far' if day == today else ''}: {', '.join(said)}." for day, said in by.items()}


def over(held: list[tuple[Thing, amounts.ByDay]], first: date, last: date) -> list[str]:
    """What each thing they track comes to a day over some days, and over how many. With too few whole ones for that, on how many it was
    logged. One with no figure on any of them is left out."""
    out, every = [], (last - first + timedelta(days=1)).days
    for thing, days in held:
        known = sum(total.held.value is not None for total in days.sums.values())
        mean, guess, count = days.average()
        if count >= day_rules.AVERAGE_DAYS:
            out.append(f"{_in_words(thing, whole.Sum(mean, guess, 0, count), ':', ' a day')}, average of {count} full days.")
        elif known:
            out.append(f"{rules.quote(thing.name)}: {known}{'' if known == every else f' of {every}'} days logged.")
    return out


def key(on: date, thing_id: int, count: float, form: str | None) -> str:
    return common.dedupe_key(on, KIND, thing_id, count, rules.words_key(form or ""))


def key_of(row) -> str:
    return key(row.date, row.thing_id, row.value, row.word)


# ---------------------------------------------------------------- logging one

def log(user_id: int, data: dict | None, by: str) -> dict:
    """Returns {kind, id, duplicate, entry, summary, links[, note]}, or for what a thing holds alone {kind thing, id, revision, changed,
    duplicate, summary, links[, note]}, or {error, message, fix}. data: name, count, form, holds (a list of {name, amount, unit,
    from}) and per, with date, notes and allow_repeat."""
    return holding.whole_write(user_id, data, by, _log)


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
    before = holding.before(s, user.id)
    thing = things.find(s, user.id, name, things.OWN)
    known = any(one.value is not None and not amounts.of_a_food(one.name) for one in told)
    if count is None and (thing is None or not known):
        return None, rules.error("missing_field", f"No count was sent for {rules.quote(name)}.",
                                 f"{things.WROTE_NOTHING} Send count if they said how many they took. Otherwise ask.", field="count")
    kept = thing is not None and bool(amounts.figures_of_one(s, user.id, thing).get(thing.id))
    # With no word sent it is the thing's own, but for a figure beside a unit: that is for 1 of the unit only where what is kept is.
    by_its = thing is not None and (not known or amounts.for_one(told, thing.unit) and (kept or amounts.is_one(thing.unit, None)))
    word = things.one_unit(form) if form else thing.unit if by_its else None
    out = {"kind": KIND, "links": {"day": links.page("day", date=on)}}
    if count is not None and thing is not None and not common.truthy(data.get("allow_repeat")):
        again = key(on, things.named(s, user.id, name, things.OWN).id, count, word)
        was = next((one for one in common.logged_under(s, Tally, user.id, on, again) if key_of(one) == again and not amounts.beside(s, one, told).others), None)
        if was is not None:
            left_out = common.note_left_out([(again, notes)], [(again, was.notes)])
            return {**out, "id": was.id, "duplicate": True, "entry": view(was, holds=False),
                    "summary": f"Already logged: {sentence(was, today)}{left_out}",
                    **holding.said(common.duplicate_note("entry"),
                                   holding.unsaved(amounts.beside(s, was, told).lacks) or holding.asks(s, was, thing, False))}, None
    own = "" if thing is not None and not form and word != thing.unit and not kept else None  # its own was a unit, and goes
    if count is None:
        return _kept(s, thing, told, before, by, today, word or own)
    thing, err = (thing, None) if thing is not None else things.make(s, user.id, name, things.OWN, word if word and amounts.can_be_its(told, word) else None)
    if err:
        return None, err
    new, days = thing.id not in before, []
    own = word if word and not new and amounts.takes_word(s, thing, told, word) else own
    its = amounts.is_one(word, thing.unit if own is None else own) and amounts.for_one(told, word)
    _, err = (None, None) if new else amounts.holds(s, thing, told if its else [], by, filled_on=days, word=own)
    if err:
        return None, err
    first_by_it = new or not amounts.is_one(word, thing.unit) and not _by_word(s, thing, word)
    now, named = db.utcnow(), things.named(s, user.id, name, things.OWN)
    row = Tally(user_id=user.id, thing_id=named.id, name=NAME, value=count, word=word, date=on, notes=notes, logged_by=by,
                zone=user.time_zone, revision=1, created_at=now, updated_at=now, dedupe_key=key(on, named.id, count, word))
    s.add(row)
    s.flush()
    wrote, err = amounts.first(s, row, told)
    _, err = (None, err) if err or not new else amounts.first(s, thing, amounts.learned(s, thing, told, word))
    if err:
        return None, err
    things.follow_named(s, thing, holding.held(s, thing), by)
    news, made = holding.news(s, user.id, before)
    return {**out, "id": row.id, "duplicate": False, "entry": view(row, holds=False), "summary": f"Logged {sentence(row, today)}",
            **holding.said(holding.asks(s, row, thing, first_by_it), holding.filled(days, today),
                           holding.left_out(row, told, wrote.elsewhere), news), **({"new": made} if made else {})}, None


def _by_word(s, thing: Thing, word: str) -> bool:
    """Whether a time of a thing was logged by this word before."""
    words = s.scalars(select(Tally.word).where(Tally.user_id == thing.user_id, Tally.deleted_at.is_(None), Tally.word.is_not(None),
                                               Tally.thing_id.in_(things.joined_to(s, thing))).distinct())
    return any(things.same_word(word, one) for one in words)


def _kept(s, thing: Thing, told: list[Told], before: dict[int, bool], by: str, today: date,
          word: str | None) -> tuple[dict | None, dict | None]:
    """What 1 of a thing holds, said with no time of it. word: what one of it is called, as amounts.holds has it."""
    days = []
    out, err = amounts.holds(s, thing, told, by, filled_on=days, word=word)
    if err:
        return None, err
    wrote, _ = out
    there = amounts.there_already(s, thing, told, wrote.kept, "thing", thing.name)
    if there:
        return None, there
    things.follow_named(s, thing, holding.held(s, thing), by)
    news, made = holding.news(s, thing.user_id, before)
    of = f"{holding.one_of(thing)} of {rules.quote(thing.name)}" if thing.unit else holding.one_of(thing)
    return {"kind": "thing", "id": thing.id, "revision": thing.revision, "changed": ["holds"], "duplicate": False,
            "summary": " ".join(filter(None, (f"Nothing more was logged. Kept: what {of} holds.", holding.filled(days, today),
                                              f"It holds {holding.in_words(s, thing)}."))),
            "links": {"day": links.page("day", date=today)},
            **holding.said(holding.asks(s, thing, thing, False), holding.left_out(thing, told, wrote.elsewhere), news),
            **({"new": made} if made else {})}, None
