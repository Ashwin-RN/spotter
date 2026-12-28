"""What was going on and from when to when, whoever said it (contract figures-phase-3, 3d): the one form that the marks on a
chart, before and after, side by side and the list beside a "why" read. Reads alone.

of(s, user, first, last, page, *, today=None) -> [Spell], by first day
    Every spell with a day from first to last. One with no last day said goes on. page: True for the person's own page, False
    for an assistant, which is given a private note only when notes are kept and shared.
happened(user_id, today) -> [Spell], by first day
    Only what the person said happened, over the whole record, for the charts of Progress and of a lift's page.
compared(s, user, *, today=None) -> [Spell], by first day
    Every spell of the record that a comparison may take or name. Of the private notes only what the person tries is one,
    from its day to its end (contract one-read, F2), and only when notes are kept and shared. Any other is only drawn.
named(held, text, *, today) -> [Spell], the latest first, and those yet to come after them, the next first
    Those of held that a person's words name: by the word alone, the kind alone, or both. "Next" before it asks for those yet
    to come, and "last" for the others.
kinds(held, text) -> [ref]
    The kinds of them that a person's words name, as a link writes one: every race, whatever each was called.
back(held, ref) -> Spell | None
    The one a link names.
as_one(held, ref) -> [Spell]
    held, with those of the kind a link names without their own words, so that they are times of one thing.

SOURCES is the one table, a row a source. Each is read whole, in a fixed number of statements, once for an answer
(fields.kept), so nothing is asked again for each spell. today: the one day of the answer. Left out, it is theirs now."""
import re
import textwrap
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from itertools import groupby
from typing import NamedTuple

from sqlalchemy import select

from app import day_rules, db, formatting, metrics, rules, shapes, users
from app.fitness_store import PlanChange, PlanProgram, plan_facts
from app.memory_store import MemoryNote
from app.models import User
from app.shape_store import MODELS, TargetChange
from app.services import compare, days, fields, memory, targets, trends

_DAY = timedelta(days=1)
TITLE_MOST = 80  # the characters of what a person tries that name it in a sentence: a note can hold 1,024


class Spell(NamedTuple):
    """last: None when no last day was said, or when it is not over. label: what kind of thing it is, in Spotter's word, and
    word: the person's own, as written. Either can be empty. id: with the source, one spell of one person. noun: of what the
    person said happened, what it is (shapes.Kind). kind: with the source, what kind of thing, as a link writes it, and names:
    what else that kind is called."""
    source: str
    id: int | str
    first: date
    last: date | None
    label: str
    word: str
    noun: str = ""
    kind: str = ""
    names: tuple[str, ...] = ()

    @property
    def said(self) -> str:
        """Both, so that a race and a trip of one name are two things, to a reader and to around.times."""
        return ": ".join(filter(None, (self.label, self.word)))

    @property
    def called(self) -> str:
        """In a sentence: around flu, around the illness, around protein target: 150 g."""
        if self.noun:
            return self.word or f"the {self.noun}"
        return self.said[:1].lower() + self.said[1:]

    @property
    def ref(self) -> str:
        """How a link names it: ids, dates and Spotter's own words, never the person's."""
        return f"{self.source}-{self.id}"

    @property
    def every(self) -> str:
        """How a link names its kind."""
        return f"{self.source}-{self.kind}"


def event(row) -> Spell:
    """What the person said happened. Its days are as said: one that is yet to come is no day of today's."""
    kind = shapes.named(row.name, shapes.EVENT)
    return Spell("event", row.id, row.on_date, row.until, kind.label if kind else row.name.capitalize(), row.word or "",
                 kind.noun if kind else "", row.name, shapes.names(kind) if kind else ())


def _events(s, user, today: date, page: bool) -> Iterable[Spell]:
    model = MODELS[shapes.EVENT]
    return map(event, s.scalars(select(model).where(model.user_id == user.id, model.deleted_at.is_(None))))


_READ = {"start_on": date.fromisoformat, "weeks": int}  # a value of plan_change, which is text, back as plan_facts has it


def _programs(s, user, today: date, page: bool) -> Iterable[Spell]:
    """The program and those before it, each from its start to the next one's, or to the end of its weeks. A program goes by
    its start: one changed and still starting that day is the same one, as it was last. One replaced by its first day was
    never on. The changes of one day are one, as with targets."""
    row = s.scalar(select(PlanProgram).where(PlanProgram.user_id == user.id))
    if row is None:
        return
    changes = s.scalars(select(PlanChange).where(PlanChange.user_id == user.id, PlanChange.kind == "program")
                        .order_by(PlanChange.id.desc()))
    facts, stood = plan_facts(row), [(plan_facts(row), None)]  # each with the day it was replaced, the latest first
    for day, rows in groupby(changes, key=lambda change: change.on_date):
        facts = {**facts, **{change.field: _READ.get(change.field, str)(change.old) for change in rows}}
        stood.append((facts, day))
    following = date.max
    for facts, replaced in stood:
        first = facts["start_on"]
        last = min(first + timedelta(weeks=facts["weeks"]), following) - _DAY
        if last < first or replaced is not None and replaced <= first:
            continue
        following = first
        if replaced is not None or row.deleted_at is None:
            yield Spell("program", first.isoformat(), first, last, "Program", facts["name"], kind="program")


def _targets(s, user, today: date, page: bool) -> Iterable[Spell]:
    """Each value a target was set to, from the day it was set. The one before the first change has no first day anybody
    knows, so it is none."""
    rows = list(s.scalars(select(TargetChange).where(TargetChange.user_id == user.id)))
    held = targets.Held(user, rows, today)
    for thing, target in targets.OF.items():
        on = {metrics.on_or_before(row.from_date, today) for row in rows if row.name == target.column and row.from_date}
        since = [(value, day) for value, day in held.of(thing, on) if day is not None]
        for (value, day), (_, after) in zip(since, [*since[1:], (None, None)]):
            yield Spell("target", f"{thing}-{day.isoformat()}", day, after and after - _DAY, target.word, _aim(thing, value),
                        kind=thing)


def _aim(thing: str, value: float | None) -> str:
    """2,000 kcal, 3 workouts a week, or none for a target that was cleared."""
    if value is None:
        return "none"
    kind = compare.quantity(thing)
    text = formatting.show(value, kind)
    text = f"{text} {formatting.counted(text, thing, {thing: thing.removesuffix('s')})}" if kind == "count" else text
    return text + (" a week" if targets.OF[thing].days == trends.WEEK_DAYS else "")


def _off(s, user, today: date, page: bool) -> Iterable[Spell]:
    """A stretch of 7 days or more, and over twice the usual gap, with no training logged or said: day_rules.holes of the days
    of training. The one that goes on now has no last day."""
    trained = days.trained(s, user.id, today=today)
    over = day_rules.holes(trained)
    now = [hole for hole in day_rules.holes([*trained, today])[-1:] if hole not in over and hole[1] == today - _DAY]
    for first, last in [*over, *((first, None) for first, _ in now)]:
        yield Spell("off", first.isoformat(), first, last, "No training logged", "", kind="training")


def _notes(s, user, today: date, page: bool) -> Iterable[Spell]:
    """A private note that carries a day or an end: that day, or from its own date to its end, and no further than the day it
    was ended on. One they are trying is a spell of its own (_tries). memory's own gate says who may see one."""
    if memory.gate(s, user.id, "read", "web" if page else "claude") is not None:
        return
    for note in s.scalars(select(MemoryNote).where(MemoryNote.user_id == user.id, MemoryNote.deleted_at.is_(None),
                                                   MemoryNote.kind != TRYING)):
        first, last = note.for_date or note.effective_on, note.for_date or note.until
        if last is not None and first <= (last := min(last, note.ended_on or last)):
            yield Spell("note", note.id, first, last, "", note.text)


def tried(note) -> Spell:
    """A note of what the person tries, as a spell: from its day to its end, or to the day it was ended on."""
    last = min(filter(None, (memory.end(note), note.ended_on)), default=None)
    word = textwrap.shorten(note.text, TITLE_MOST, placeholder="")
    return Spell(TRYING, note.id, note.effective_on, last and max(last, note.effective_on), "Trying", word, kind=TRYING,
                 names=(note.text,))


def _tries(s, user, today: date, page: bool) -> Iterable[Spell]:
    if memory.gate(s, user.id, "read") is not None:
        return
    yield from map(tried, s.scalars(select(MemoryNote).where(
        MemoryNote.user_id == user.id, MemoryNote.deleted_at.is_(None), MemoryNote.kind == TRYING)))


class Source(NamedTuple):
    """read: (s, user, today, page) -> its spells. compared: whether a comparison may take one, or name it. drawn: whether it
    is marked on a chart."""
    read: Callable
    compared: bool = True
    drawn: bool = True


TRYING = "trying"  # a source, and the kind of the notes it reads
SOURCES = {"event": Source(_events), "program": Source(_programs), "target": Source(_targets), "off": Source(_off),
           "note": Source(_notes, compared=False), TRYING: Source(_tries, drawn=False)}


def _held(s, user, today: date | None, page: bool, sources: Iterable[str]) -> list[Spell]:
    today = today or users.today_for(user)
    every = [spell for name in sources for spell in fields.kept(
        s, user, today, ("spells", name, page), lambda name=name: list(SOURCES[name].read(s, user, today, page)))]
    return sorted(every, key=lambda x: (x.first, x.last or date.max, x.source, str(x.id)))


def of(s, user, first: date, last: date, page: bool, *, today: date | None = None) -> list[Spell]:
    drawn = [name for name, source in SOURCES.items() if source.drawn]
    return [x for x in _held(s, user, today, page, drawn) if x.first <= last and (x.last is None or x.last >= first)]


def happened(user_id: int, today: date) -> list[Spell]:
    """Only what the person said happened, for Progress and a lift's page: at most 6 are marked, and a long gap or a target
    would take the place of an illness. A chart takes those that touch its own days (app/marks.py)."""
    with db.new_session() as s:
        return _held(s, s.get(User, user_id), today, True, ["event"])


def compared(s, user, *, today: date | None = None) -> list[Spell]:
    return _held(s, user, today, False, [name for name, source in SOURCES.items() if source.compared])


_WHICH = re.compile(r"(next|upcoming|coming|last|latest|previous|most recent) (.+)")


def named(held: Iterable[Spell], text: str, *, today: date) -> list[Spell]:
    held, which = list(held), _WHICH.fullmatch(" ".join(text.split()).casefold())

    def fit(words: str) -> list[Spell]:
        asked = rules.words_key(words)
        return [x for x in held if asked and asked in {
            rules.words_key(name) for name in (x.word, x.said.replace(":", ""), x.label, x.noun, *x.names)}]
    out, to_come = fit(text), False
    if not out and which:
        out, to_come = fit(which[2]), which[1] in ("next", "upcoming", "coming")
    ahead = sorted((x for x in out if x.first > today), key=lambda x: x.first)
    return ahead if to_come else sorted((x for x in out if x.first <= today), key=lambda x: x.first, reverse=True) + ahead


def kinds(held: Iterable[Spell], text: str) -> list[str]:
    asked = rules.words_key(text)
    return list(dict.fromkeys(x.every for x in held if asked and asked in {
        rules.words_key(name) for name in (x.label, x.noun, *x.names)}))


def back(held: Iterable[Spell], ref: str) -> Spell | None:
    return next((x for x in held if x.ref == ref), None)


def as_one(held: Iterable[Spell], ref: str) -> list[Spell]:
    return [x._replace(word="") if x.every == ref else x for x in held]
