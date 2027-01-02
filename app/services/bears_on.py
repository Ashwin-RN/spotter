"""What bears on a question, beside the figures it asks for (contract one-read).

PARTS is the one table: a row a part, in the order an answer gives them. A row says what the part is about, whether a
broad question gets it, and how it is read. A new part is a new row, and its field in mcp_schemas.Figures.

asked() reads what an assistant sent: the question, what it is about, and the time to set beside now. The subjects of a
question are the names in about and in show, and those Spotter knows that stand in the question, together (subjects.py). With
none it is a broad question. begin() takes that and the answer's own moment (page_reads._Moment), so every part is read in the
one snapshot of the figures it stands beside.

Every part quotes a service or the person: a figure that a service works out is worked out nowhere else, and nothing here
says why a thing is so. A note is found by what it is about and never by its words, and changes no number. A part that cannot
be read is named in the answer's note and logged by its name alone (UNREAD), with nothing of what it holds: a read never fails
for what stands beside it, and an assistant that got no limits knows whether there are any.

What the person never wants brought up (memory.unsaid) is left out of all of it and of the figures, and nothing says so. A
figure asked for by its name is given."""
import json
import logging
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from fractions import Fraction
from functools import cached_property, partial
from itertools import groupby
from typing import NamedTuple

from sqlalchemy import select

from app import around, chance, db, formatting, pieces, rules, times, users
from app.fitness_store import ActivityCardio, ActivitySession, ActivitySet
from app.measure_store import Event
from app.models import Exercise, User
from app.services import (asks, by_name, common, compare, due, fields, food, happened, lifts, memory, page_reads, reads_around, reads_worked, review,
                          routines, spells, subjects, targets, towards)

log_ = logging.getLogger("spotter.bears_on")

UNREAD = "Could not be read this time: {}."

NOTES_ROOM = 5_000   # bytes of notes other than limits in one answer: to be set again by the trial of the 200 notes
QUESTION_MOST = 4_000  # characters of a question: a long message, word for word
SHOWN_MOST = 4       # names shown when a question came with none in show
SUBJECTS_MOST = 20   # subjects named, of the notes there was no room for
STRETCH = around.LENGTH  # days on each side of then and now, when no period is asked about
WEEK = 7
LATELY = memory.LOOSE_DAYS  # days that are given as they were done
MEALS_MOST, MEALS_LEAST = 3, 2  # foods named of a meal, and the days one was logged on to be usual
LIFTS_MOST = 12      # lifts in then and now
STORY_MOST, SAID_MOST = 16, 8  # lines of so_far, and those of them that are words
EATEN_LEAST = 7      # whole days of food before the higher ones are looked at

_DAY = timedelta(days=1)
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# What a part is about: names as they are stored, or every name of a sort, with nothing after its colon.
FOOD = ("figure:food", "figure:weight", "figure:protein", "figure:carbs", "figure:fat", *(f"word:{meal}" for meal in rules.MEALS))
DONE = towards.DONE
TRAINING = (*DONE, "kit:", "figure:workouts", "figure:cardio", "figure:climbs", "figure:sets", "figure:volume",
            "figure:hard-sets", "figure:effort-minutes")
KINDS = {"lift": "workouts", "cardio": "cardio", "climb": "climbs"}  # each kind of days.RECORDS: the figure its entries are of


# ================================================================ what was sent

@dataclass(frozen=True)
class Asked:
    """names: the subjects, stored, the person's own words among them. by_name: the figures the question asks for by
    name (by_name.given). then: the earlier time, as sent.
    show: what to show when nothing was sent in show: the things that about names and that the question's own words ask about."""
    names: tuple[str, ...]
    by_name: frozenset[str]
    then: str | None
    show: tuple[str, ...]


def asked(user_id: int, question=None, about=None, show=None, then=None) -> Asked | dict:
    """What a question is about, or the refusal of a text that cannot be read, or of an about that is no list of names."""
    with db.reading() as s:
        user = s.get(User, user_id)
        if user is None:
            return common.no_account()
        common.own(s, user_id)
        errors: list[dict] = []
        named = subjects.read(about, errors) if about is not None else []
        question, then = (_text(value, field, errors) for value, field in ((question, "question"), (then, "then")))
        if errors:
            return rules.combine(errors)
        texts = [name for name in common.listed(show) or () if isinstance(name, str)]
        names = dict.fromkeys([*named, *(name for text in (*texts, question) for name in subjects.spoken(text))])
        notes = _guarded("a question", user_id, lambda _, __, notes: notes) or ()  # begin says that they could not be read
        asked_for = by_name.given(user_id, notes, question)
        unsaid = _unsaid(notes, asked_for)
        shows = [subjects.called(name, user_id) for name in (subjects.TAPES.get(name, name) for name in (*named, *subjects.asked_about(question)))
                 if name.startswith(("lift:", "family:", "sort:", "figure:")) and name.removeprefix("figure:") not in unsaid]
    shows = _whole(user_id, question) or shows
    return Asked(tuple(names), asked_for, then or None, tuple(filter(None, dict.fromkeys(shows)))[:SHOWN_MOST] or ("trends",))


def _whole(user_id: int, question: str) -> list[str]:
    """The answer of its own that a question is, word for word, as "How much should I eat?": it is what is asked for."""
    read = page_reads.asked(user_id, [question]) if question else {}
    wants = [] if isinstance(read, dict) or read[1] else read[0].wants
    return [pieces.link_name(want) for want in wants if pieces._own_time(want)]


def _text(value, field: str, errors: list) -> str:
    text, wrong = rules.text(value, field, QUESTION_MOST)
    errors += [{**wrong, "field": field}] if wrong else []
    return text or ""


def _unsaid(notes, asked_for: frozenset[str]) -> frozenset[str]:
    """The figures the person never wants brought up, less those they asked for by name."""
    return memory.unsaid_of(notes) - asked_for


# ================================================================ one answer

class _Room:
    """The bytes there are for notes other than limits."""

    def __init__(self, room: int):
        self.left = room

    def takes(self, *lines: str) -> bool:
        size = sum(len(line.encode("utf-8", "surrogatepass")) for line in lines)
        if size > self.left:
            return False
        self.left -= size
        return True


class _Notes(NamedTuple):
    """The notes other than limits that go along. aims: those of what they work towards. lines: the others. said: the lines of
    so_far that are their words, each (the day, its order in the day, the words). left: the notes there was no room for."""
    aims: list
    lines: list[str]
    said: list[tuple[date, int, str]]
    left: list


def _live(notes: Iterable, day: date) -> list:
    return [note for note in notes if memory.is_live(note, day)]


class _Beside:
    """One question, with the moment its figures are read in. broad: about nothing that a part or a figure is about, so that a
    word Spotter does not know finds the notes about it and takes nothing away."""

    def __init__(self, asked_: Asked, m: page_reads._Moment):
        self.asked, self.m, self.names = asked_, m, asked_.names
        self.broad = not _known(self.names)
        self.unsaid = _unsaid(_live(m.known("notes_kept", ()), m.today), asked_.by_name)
        self.out: dict = {}  # the figures' own answer, once there is one

    @property
    def told(self) -> list:
        """Every note, those that ended too. Raises where they cannot be read, for each part that needs them."""
        return self.m.notes_kept

    @cached_property
    def live(self) -> list:
        return _live(self.told, self.m.today)

    @cached_property
    def now(self) -> tuple[date, date]:
        """The period asked about, from a week up, else the last STRETCH days."""
        m = self.m
        if (m.ask.on or m.ask.over) and m.first is not None and m.days >= WEEK:
            return m.start, m.last
        return m.today - (STRETCH - 1) * _DAY, m.today

    @cached_property
    def trying(self) -> list:
        """What they tried in the days asked about that the question is about: the nearest first, then the latest."""
        first, last = self.now
        held = [(subjects.nearness(memory.subjects_of(n), self.names), n) for n in self.told if n.kind == spells.TRYING
                and n.effective_on <= last and (spells.tried(n).last or last) >= first]
        return [n for near, n in sorted(held, key=lambda x: (-x[0], *towards.newest(x[1]))) if near]

    # ------------------------------------------------ what was done

    @cached_property
    def lifted(self) -> dict[str, list[tuple]]:
        """{a lift: a row for each time, (the day, the date sent, its sets)}, of the whole record."""
        return self._told("workouts", self.m.whole_history.sets)

    def _told(self, figure: str, held: dict[str, list]) -> dict[str, list]:
        """What was done that a figure is of, by name: all of it, or, with that figure unsaid, only what the question names."""
        if figure not in self.unsaid:
            return held
        return {x: rows for x, rows in held.items()
                if any(subjects.near(one, name) > 1 for one in subjects.stored(x) for name in self.names)}

    @cached_property
    def trained(self) -> dict[date, Collection[str]]:
        """The days they trained on, less those with nothing but what is unsaid."""
        quiet = {kind for kind, figure in KINDS.items() if figure in self.unsaid}
        return {day: kinds for day, kinds in self.m.trained.items() if not kinds or set(kinds) - quiet}

    @cached_property
    def cardio(self) -> dict[str, list]:
        """{an activity: its entries}, of the whole record."""
        out: dict[str, list] = {}
        for row in fields.load_cardio(self.m.s, self.m.user, None, None):
            out.setdefault(row["activity"], []).append(row)
        return self._told("cardio", out)

    @cached_property
    def stored(self) -> dict[str, list[str]]:
        """{a lift or an activity that was done: the names it is stored as}."""
        return {x: subjects.stored(x) for x in (*self.lifted, *self.cardio)}

    @cached_property
    def did(self) -> dict[date, list[str]]:
        """{a day: what was done on it, by name}."""
        out: dict[date, list[str]] = {}
        for lift, rows in self.lifted.items():
            for on, *_ in rows:
                out.setdefault(on, []).append(self.m.called(lift))
        for activity, rows in self.cardio.items():
            for row in rows:
                out.setdefault(self.m.counts_for(row["date"]), []).append(self.m.called(activity))
        return out

    # ------------------------------------------------ the notes

    @cached_property
    def notes(self) -> _Notes:
        """While all fit, all go. Past that, in this order: the aims, what they try, what the question is about, the remarks
        that still go along, what so_far quotes, and the rest while there is room."""
        near = {n.id: subjects.nearness(memory.subjects_of(n), self.names) for n in self.live}

        def order(note) -> tuple:
            group = 0 if note.kind == spells.TRYING else 1 if near[note.id] else 2 if note.lasts == memory.PASSING else 3
            return group, -near[note.id], towards.newest(note)
        kept = [n for n in self.live if n.kind != "limit"]
        aims = [one.held for one in self.m.towards if one.kind == towards.NOTE]
        others = sorted((n for n in kept if n not in aims), key=order)
        rest = [n for n in others if order(n)[0] == 3]
        room, taken, said = _Room(NOTES_ROOM), set(), []
        if room.takes(*map(note_line, kept)):
            taken, said = {n.id for n in kept}, self._said(room)
        else:
            for some in (aims, others[:len(others) - len(rest)], rest):
                said = self._said(room) if some is rest else said
                taken |= {n.id for n in some if room.takes(note_line(n))}
        return _Notes([n for n in aims if n.id in taken], [note_line(n) for n in others if n.id in taken], said,
                      [n for n in (*aims, *others) if n.id not in taken])

    @cached_property
    def of_subject(self) -> list:
        """The notes about a part of the body, a lift or an activity that the question is about, those that ended too."""
        names = _things(self.names)
        return [n for n in self.told if n.kind != "limit" and subjects.meets(memory.subjects_of(n), names)]

    @cached_property
    def linked(self) -> list[str]:
        """What so_far follows: the lifts and activities the question is about, those that work a part of the body in it, and
        those a note about it names too."""
        names = {*_things(self.names), *(x for n in self.of_subject for x in memory.subjects_of(n) if _sort(x) in _DOINGS)}
        return [x for x, stored in self.stored.items() if subjects.meets(stored, names)]

    def _said(self, room: _Room) -> list[tuple[date, int, str]]:
        """What the person said about the subject, the latest first: their notes, with the day one stopped being so, and what
        they said with an entry of it. As much as there is room for."""
        out = []
        for n in self.of_subject:
            out.append((n.effective_on, 0, f"said {review.quoted(n.text)}"))
            if n.state != "active" and n.ended_on:
                out.append((n.ended_on, 2, f"no longer so: {review.quoted(n.text)}"))
        out += [(on, 1, f"said with it {review.quoted(text)}") for on, text in self._remarks()]
        return [x for x in sorted(out, reverse=True)[:SAID_MOST] if room.takes(x[2])]

    def _remarks(self) -> Iterable[tuple[date, str]]:
        """What they said with a workout or a cardio entry of the subject, found by what is in it."""
        if not self.linked:
            return
        lifts_ = {on for lift in self.linked for on, *_ in self.lifted.get(lift, ())}
        for on, text in self.m.s.execute(select(ActivitySession.date, ActivitySession.notes).where(
                ActivitySession.user_id == self.m.user.id, ActivitySession.deleted_at.is_(None), ActivitySession.notes != "")):
            if (day := self.m.counts_for(on)) in lifts_:
                yield day, text
        for activity in self.linked:
            yield from ((self.m.counts_for(row["date"]), row["notes"]) for row in self.cardio.get(activity, ()) if row["notes"])


_DOINGS = ("lift", "family", "sort")


def _sort(name: str) -> str:
    return name.partition(":")[0]


def _things(names: Iterable[str]) -> list[str]:
    """Those of some names that can be done, or are a part of the body."""
    return [name for name in names if _matches(DONE, name)]


def _known(names: Iterable[str]) -> list[str]:
    """Those of some names that a part or a figure is about."""
    return [name for name in names if name.startswith("figure:") or any(_matches(part.about or (), name) for part in PARTS)]


def _matches(about: Iterable[str], name: str) -> bool:
    """Whether a stored name is one of these: a name near it, or a sort with nothing after its colon."""
    return any(name.startswith(one) if one.endswith(":") else subjects.near(one, name) for one in about)


def note_line(note) -> str:
    """A note as an answer gives it: its day, its kind, how long it holds and the person's own words."""
    last = memory.end(note)
    until = f", until {last.isoformat()}" if last else ""
    return f'{note.effective_on.isoformat()}, {note.kind or "said"}{until}: "{note.text}" (id {note.id})'


# ================================================================ limits, goals and notes

def _limits(b: _Beside) -> list[str]:
    held = [n for n in b.live if n.kind == "limit"]
    return [note_line(n) for n in sorted(held, key=towards.newest)]


def _working_towards(b: _Beside) -> list[str]:
    """The goals and the aims in the person's order, less those that the figures' own answer starts with already. A goal is with
    its day and where it stands, or, missed and wanted only when they ask about it, its name alone."""
    lead, aims, out = b.m.led, {note.id for note in b.notes.aims}, []
    told = " ".join((b.out.get("summary", ""), *(text for row in b.out.get("results", ()) for text in row["says"])))
    for one in b.m.towards:
        said = lead and lead.whole(one) and lead.said_of(one) in told
        if one.kind == towards.NOTE:
            out += [note_line(one.held)] if one.ref in aims and not said else []
        elif (kept := review.beside(b.m.wants, one.held, b.m.units)) is None and subjects.meets(one.about, b.names):
            out.append(review.goal_line(one.held, b.m.today))  # they ask now, and nothing before this says it
        elif not said:
            out.append(review.goal_line(kept, b.m.today) if kept else f"{review.called(one.held, b.m.today)}.")
    return out


def _going_on(b: _Beside) -> list[str]:
    """What the person said is happening, or is to come: every event that is not over, by its first day."""
    return [f"{x.said}, {happened.between(x.first, x.last, b.m.today)}"
            for x in spells.compared(b.m.s, b.m.user, today=b.m.today)
            if x.source == "event" and (x.last is None or x.last >= b.m.today) and not subjects.quiet(x.called, b.unsaid)]


def _more_notes(b: _Beside) -> str | None:
    """How many notes there was no room for, each under the first thing it is about, and never what one says."""
    counts: dict[str, int] = {}
    for note in b.notes.left:
        name = next(iter(memory.shown_about(note)), "nothing named")
        counts[name] = counts.get(name, 0) + 1
    if not counts:
        return None
    ranked = sorted(counts.items(), key=lambda x: (-x[1], x[0]))
    more = len(ranked) - SUBJECTS_MOST
    said = ", ".join(f"{name} {n}" for name, n in ranked[:SUBJECTS_MOST]) + (f", and {more} other subjects" if more > 0 else "")
    return f"{len(b.notes.left)} more, by what they are about: {said}. {OPEN}"


# Where an assistant gets no notes: the same words whatever is kept.
NOT_SENT = ("This account does not let an assistant read notes, so none are here, and whether there are any is not known. Only the "
            "person can change that, on Settings.")
OPEN = 'To read those of one: get_data, area context, filters {"about": its name}, view markdown.'


# ================================================================ beside an answer that is no question's

_ROW = ("item", "kind", "id", "ids", "revision", "date", "duplicate")  # what a saved row says of itself, whatever it is of
_ASKS = ("proposal", "expires_at", "note")  # how an answer asks for a yes to what waits
ENTRY_OF = {"bodyweight": "weight", "lift_session": "workouts", "cardio_entry": "cardio", "climb": "climbs"}  # what an entry is of


def whoami(user_id: int, out: dict) -> dict:
    """Whose account it is, without the targets of what the person never wants brought up."""
    unsaid = _guarded("whoami", user_id, lambda s, user, notes: memory.unsaid_of(notes)) if "targets" in out else None
    if not unsaid:
        return out
    left = {target.column for thing, target in targets.OF.items() if thing in unsaid}
    held = {thing: said for thing, said in out.get("amounts", {}).items() if thing not in unsaid}
    out = {name: value for name, value in out.items() if name != "amounts"} | ({"amounts": held} if held else {})
    return {**out, "targets": {name: value for name, value in out["targets"].items() if name not in left}}


def at_save(user_id: int, out: dict) -> dict:
    """The answer to a save with the limits that meet what was saved, by what they are about, and without the figures the person
    never wants brought up. Whether a thing was saved, and what waits for a yes, are always said."""
    rows = [row for row in out.get("results") or [out] if row.get("kind") and "error" not in row]
    found = rows and _guarded("the answer to a save", user_id, lambda s, user, notes: (
        [note_line(n) for n in notes if n.kind == "limit" and subjects.meets(memory.subjects_of(n), _saved(s, user, rows))],
        memory.unsaid_of(notes), _taped(s, user, rows)))
    if not found:
        return out
    met, unsaid, taped = found
    if unsaid:
        several = {"results": [_less(row, unsaid, taped) for row in out["results"]]} if out.get("results") else {}
        asks = {name: out[name] for name in _ASKS if name in out} if any(row.get("waiting") for row in rows) else {}
        out = {**subjects.without(_bare(out, unsaid, taped), unsaid), **several, **asks}
    return {**out, "limits": met} if met else out


def _less(row: dict, unsaid: Collection[str], taped: dict[int, str]) -> dict:
    """One saved entry of several, without these figures. A note's row holds the person's own words and stays as it is, and so does
    an entry that waits: nobody can say yes to a number they are not told."""
    if memory.is_context(row.get("kind")) or row.get("waiting"):
        return row
    row = _bare(row, unsaid, taped)
    line = {"summary": subjects.facts_without(row["summary"], unsaid)} if row.get("summary") else {}
    return {name: held for name, held in {**subjects.without(row, unsaid), **line}.items() if held != ""}


def _bare(row: dict, unsaid: Collection[str], taped: dict[int, str]) -> dict:
    """A saved entry that is itself of an unsaid figure, less all but what it is known by: its own fields need not name it, as
    84 cm and V5 do not."""
    figure = taped.get(row.get("id")) if row.get("kind") == "measurement" else ENTRY_OF.get(row.get("kind"))
    return {name: held for name, held in row.items() if name in _ROW} if figure in unsaid else row


def _guarded(where: str, user_id: int, work: Callable):
    """work(session, user, the live notes that are shared), or None with none of them or where they cannot be read."""
    try:
        with db.reading() as s, s.begin_nested():
            user = s.get(User, user_id)
            notes = memory.shared(s, user_id, users.today_for(user)) if user else []
            if not notes:
                return None
            common.own(s, user_id)
            return work(s, user, notes)
    except Exception as error:  # noqa: BLE001 - no answer fails for the notes beside it
        log_.error("The notes beside %s could not be read: %s.", where, type(error).__name__)
        return None


def _saved(s, user, rows: Iterable[dict]) -> list[str]:
    """What was saved, as the names a note can be about: a lift or an activity with its kit, or the figures of its kind."""
    ids: dict[str, set[int]] = {}
    for row in rows:
        ids.setdefault(row["kind"], set()).update(filter(None, [row.get("id"), *(row.get("ids") or ())]))
    done = [*s.scalars(select(Exercise.name).distinct().join(ActivitySet, ActivitySet.exercise_id == Exercise.id).join(
                ActivitySession, ActivitySession.id == ActivitySet.session_id).where(
                ActivitySession.user_id == user.id, ActivitySession.id.in_(ids.get("lift_session", ())))),
            *s.scalars(select(Exercise.name).distinct().join(ActivityCardio, ActivityCardio.exercise_id == Exercise.id).where(
                ActivityCardio.user_id == user.id, ActivityCardio.id.in_(ids.get("cardio_entry", ()))))]
    names = [name for x in done for name in (*subjects.stored(x), *subjects.kit_of(x))]
    names += [f"figure:{figure}" for figure in dict.fromkeys(_taped(s, user, rows).values())]
    names += [f"figure:{p.name}" for p in pieces.PIECES if p.edits and p.edits[0] in ids and p.edits[0] != "measurement"]
    return names


def _taped(s, user, rows: Iterable[dict]) -> dict[int, str]:
    """{the id of a measurement that was saved: the figure it is of}."""
    ids = [row["id"] for row in rows if row["kind"] == "measurement" and row.get("id")]
    return {n: rules.link_name(kind) for n, kind in s.execute(
        select(Event.id, Event.kind).where(Event.user_id == user.id, Event.id.in_(ids)))} if ids else {}


# ================================================================ then and now

# A figure's row goes with a question about any of these. One that is not here goes with a question about itself.
ROWS = {**dict.fromkeys(("weight", "food", "protein", "carbs", "fat"), FOOD), "workouts": TRAINING}
# Worked out from what other rows say already: shown when it is asked about, and with no broad question.
WITHIN = ("sets", "volume", "hard-sets", "effort-minutes", "cardio")
TOO_EARLY = "They began to try {} on {}. It takes {} days of it to compare with before."
WENT_WITH = f"What differs went with these days. {around.NOT_WHY}"


def leans(thing: str, goal: Mapping) -> bool:
    """Whether a goal goes with a figure though it is of another, by ROWS, as a goal on body weight does with food."""
    return any(_matches(ROWS.get(thing, ()), name) for name in towards.about_goal(goal))


def _figures(b: _Beside, names: Collection[str]) -> list[str]:
    """The figures that go with these names, or, with none, all but those of WITHIN."""
    every, names = [name.replace(" ", "-") for name in subjects.figures()], _known(names)
    return [x for x in every if x not in b.unsaid and (
        any(_matches(ROWS.get(x, (f"figure:{x}",)), name) for name in names) if names else x not in WITHIN)]


def _doings(b: _Beside, names: Collection[str], of: Iterable[str], spans: Collection[tuple[date, date]]) -> list[str]:
    """Of some lifts or activities, those done in these stretches that go with these names, or with none all: the most often
    first."""
    names = _known(names)
    whole = not names or any(_matches(("figure:workouts",), name) for name in names)
    counts = {x: sum(first <= day <= last for day in _days(b, x) for first, last in spans)
              for x in of if whole or subjects.meets(b.stored[x], names)}
    return sorted((x for x, n in counts.items() if n), key=lambda x: (-counts[x], x))


def _days(b: _Beside, name: str) -> list[date]:
    return [on for on, *_ in b.lifted.get(name, ())] or [b.m.counts_for(row["date"]) for row in b.cardio.get(name, ())]


def _then_and_now(b: _Beside) -> list[str]:
    said = None if b.asked.then else next(iter(b.trying), None)
    spell = said and spells.back(spells.compared(b.m.s, b.m.user, today=b.m.today), spells.tried(said).ref)
    n = (b.m.today - spell.first).days + 1 if spell else 0
    if n >= WEEK:
        lines = _around_it(b, said, spell)
    else:
        lines = _side_by_side(b)
        if spell:
            lines.insert(0, TOO_EARLY.format(review.quoted(said.text), b.m.on(spell.first), WEEK))
    return [x for x in map(lambda text: subjects.without(text, b.unsaid), lines) if x]


def _around_it(b: _Beside, note, spell) -> list[str]:
    """What a thing they try went with, before its first day and since, by the one reader of before and after: each figure the
    note or the question names, or, with none named, what they log."""
    m, names = b.m, {*b.names, *memory.subjects_of(note)}
    spans = [(spell.first - STRETCH * _DAY, spell.last or m.today)]
    done = [m.lift(x) for x in _doings(b, names, b.lifted, spans)] + [m.link(x) for x in _doings(b, names, b.cardio, spans)]
    things = [*_figures(b, names), *done[:LIFTS_MOST]] or _figures(b, ())
    out = [f"Before and since they began to try {review.quoted(note.text)} on {m.on(spell.first)}."]
    for thing in things:
        if ":" not in thing and not m.every(thing):
            continue
        [read] = reads_around._one(m, thing, f"around:{spell.ref}", spell, STRETCH)
        out += [*read.says, *read.rest]
    return [*dict.fromkeys(out), *_not_logged(b, names), WENT_WITH]


def _not_logged(b: _Beside, names: Iterable[str]) -> list[str]:
    """The figures among some names that have nothing logged, each with what to log."""
    asked_of = {name.partition(":")[2] for name in names if name.startswith("figure:")}
    return [f"{b.m.said(x)}: nothing logged, so it cannot be compared. Logged on most days, it can."
            for x in _figures(b, names) if x in asked_of and not b.m.every(x)]


def _side_by_side(b: _Beside) -> list[str]:
    """Each figure over now and over the earlier time, then the best set of each lift in both, and what else changed."""
    m = b.m
    first, last, how = _earlier(b)
    now = (max(b.now[0], last + _DAY), b.now[1])
    if (now[1] - now[0]).days + 1 < WEEK:
        now = b.now
        first, last, how = (*_before(now), " It is the time before now, since what was asked for reaches into now.")
    spans = [now, (first, last)]
    other = page_reads._Moment(m.s, m.user, replace(m.ask, wants=(), questions=(), on=now, over=None), m.today)
    side = pieces.side_of((first, last))
    things = [x for x in _figures(b, b.names) if m.every(x) and any(m.figures(x, *span) for span in spans)]
    moved = [m.link(x) for x in _doings(b, b.names, b.cardio, spans)]
    rows = [_too_few(b, x, spans) or _compared(page_reads._times(other, pieces._want(f"{x}~{side}"))[0]) for x in (*things, *moved)]
    rows += filter(None, (_far(b, x, spans) for x in moved))
    done = _doings(b, b.names, b.lifted, spans)
    rows += [_best_sets(b, x, spans) for x in done[:LIFTS_MOST]]
    none = _not_logged(b, b.names)
    if not rows:
        return none
    if len(done) > LIFTS_MOST:
        rows.append(f"{len(done) - LIFTS_MOST} more lifts were done in these days.")
    return [f"Now is {formatting.days(*now, m.today)}. Then is {formatting.days(first, last, m.today)}.{how}", *rows, *none,
            *_changed(b, first, now[1]), WENT_WITH]


def _too_few(b: _Beside, thing: str, spans: list[tuple[date, date]]) -> str | None:
    """A figure with too few days for an average on either side, by the last there is in each. None for one with enough, and for
    what is done, which is said a week."""
    m = b.m
    if pieces.done(pieces.piece(thing.partition(":")[0])):
        return None
    held = [m.figures(thing, *span) for span in spans]
    if all(len(some) >= chance.SHOWN for some in held):
        return None

    def said(some) -> str:
        if len(some) >= chance.SHOWN:
            return f"{m.shown(thing, sum(some.values()) / len(some), True)} on average, over {len(some)} days"
        last = max(some, default=None)
        return "none" if last is None else f"{m.shown(thing, some[last])} on {m.on(last)}, the last of {len(some)}"
    return f"{m.said(thing)}: now {said(held[0])}, then {said(held[1])}."


def _far(b: _Beside, link: str, spans: list[tuple[date, date]]) -> str | None:
    """How far an activity went in each, with its pace."""
    m = b.m
    said = [page_reads.far_words(m, link, compare.rows(m.s, m.user, link, *span, today=m.today)) for span in spans]
    return f"{m.said(link)}: now {said[0] or 'no distance'}, then {said[1] or 'no distance'}." if any(said) else None


def _compared(read) -> str:
    """The figures of both sides, and whether a change of that size counts as one."""
    figures = read.rest[0] if len(read.says) > 1 and read.rest else read.says[0]
    return " ".join([figures, *(x for x in read.says[1:] if x != page_reads.ONE_SPELL)])


def _best_sets(b: _Beside, lift: str, spans: Iterable[tuple[date, date]]) -> str:
    said = []
    for when, (first, last) in zip(("now", "then"), spans):
        sets = [x for on, _, held in b.lifted[lift] if first <= on <= last for x in held]
        best = next((max(found, key=lambda x: x[0])[1] for _, figure in lifts.MEASURED[lifts.best_kind(lift)]
                     if (found := [(value, x) for x in sets if (value := figure(*x)) is not None])), None)
        words = best and lifts.record_words(lift, dict(zip(("weight_kg", "reps", "time_s", "distance_m"), best)), b.m.units)
        said.append(f"{words} {when}" if words else f"not done {when}")
    return f"{b.m.called(lift)}, best set: {', '.join(said)}."


def _changed(b: _Beside, first: date, last: date) -> list[str]:
    """What began or ended in these days, of all the record can name."""
    m = b.m
    held = [x for x in spells.compared(m.s, m.user, today=m.today) if not subjects.quiet(x.called, b.unsaid)
            and (first < x.first <= last or x.last is not None and first <= x.last < last)]
    said = [f"{x.called} {reads_around._when(m, [(x.first, x.last)])}" for x in held]
    more = [f"{len(said) - around.MOST} more"] if len(said) > around.MOST else []
    return [f"What else changed in these days: {', '.join([*said[-around.MOST:], *more])}."] if said else []


def _before(now: tuple[date, date]) -> tuple[date, date]:
    """As many days before some days."""
    length = (now[1] - now[0]).days + 1
    return now[0] - length * _DAY, now[0] - _DAY


def _earlier(b: _Beside) -> tuple[date, date, str]:
    """The earlier time to set beside now, and how it was found: the time before now, or what then says: best, a period by its
    name, or the time before something they told Spotter, an event by its name or a note by what it is about."""
    then, m = " ".join((b.asked.then or "").split()), b.m
    if not then:
        return *_before(b.now), ""
    if then.casefold() == "best":
        end = _strongest(b)
        return (end - (STRETCH - 1) * _DAY, end, " It is the 4 weeks up to when their lifts stood highest.") if end else (
            *_before(b.now), " No lift is logged to say when they stood highest, so it is the time before.")
    ask, missed = times.asked(["workouts"], then, None, lambda on: page_reads.finder(m.s, m.user, today=m.today, on=on), today=m.today)
    if (ask.on or ask.over) and not missed:
        time = page_reads._Moment(m.s, m.user, ask, m.today)
        return time.start, time.last, ""
    if began := _told_of(b, then):
        day, said = began
        return day - STRETCH * _DAY, day - _DAY, f" It is the 4 weeks before {said}."
    return *_before(b.now), f" Nothing kept is about {review.quoted(then)}, so it is the time before."


def _told_of(b: _Beside, then: str) -> tuple[date, str] | None:
    """(the first day, what it is) of what they told Spotter by this name: what happened, else a note about it."""
    m = b.m
    held = spells.named(spells.compared(m.s, m.user, today=m.today), then, today=m.today)
    if past := [x for x in held if x.first <= m.today]:
        return past[0].first, past[0].called
    names = subjects.read(then, [])
    found = [(subjects.nearness(names, memory.subjects_of(n)), n) for n in b.told if n.effective_on <= m.today]
    best = min((x for x in found if x[0]), key=lambda x: (-x[0], *towards.newest(x[1])), default=None)
    return best and (best[1].effective_on, f"they said {review.quoted(best[1].text)}")


def _strongest(b: _Beside) -> date | None:
    """The day the lifts asked about stood highest together: each one's figure (lifts.by_day) at its last time in the STRETCH
    days up to a day, as a share of its own best, averaged over the lifts there are in them, so that one more lift makes nobody
    stronger. With none asked about, those done in at least a quarter of the weeks there are."""
    m, met = b.m, [x for x in b.lifted if subjects.meets(b.stored[x], _things(b.names))]
    if not met:
        weeks = {x: {day.isocalendar()[:2] for day in _days(b, x)} for x in b.lifted}
        every = len(set().union(*weeks.values()))
        met = [x for x, held in weeks.items() if len(held) * 4 >= every]
    shares: dict[date, list[float]] = {}
    held = [_of_best(lifts.by_day(m.whole_history, lift, None, m.today)) for lift in met]
    for days_ in held:
        on = None
        for end in sorted({day for some in held for day in some}):
            on = end if end in days_ else on
            if on and (end - on).days < STRETCH:
                shares.setdefault(end, []).append(days_[on])
    return max(shares, key=lambda day: (round(sum(shares[day]) / len(shares[day]), 4), day), default=None)


def _of_best(held: dict) -> dict[date, float]:
    """{a day: a lift's figure of it, as a share of its best}, of lifts.by_day's. None for one with no figure above 0."""
    days_ = {day: v for day, v in held["days"].items() if v > 0}
    if held["better"] == "down":
        return {day: min(days_.values()) / v for day, v in days_.items()}
    return {day: v / max(days_.values()) for day, v in days_.items()}


# ================================================================ food

def _usual_meals(b: _Beside) -> list[str]:
    """For each meal, the foods logged on the most days of the last STRETCH, up to MEALS_MOST. One logged once is not usual."""
    m, days_ = b.m, {}
    for row in fields.load_food(m.s, m.user, b.m.today - (STRETCH - 1) * _DAY, m.today):
        name = row["saved_name"] or row["description"]
        if name:
            days_.setdefault(row["meal"], {}).setdefault(name.casefold().strip(), (name, set()))[1].add(m.counts_for(row["date"]))
    out = []
    for meal in (*rules.MEALS, None):
        usual = sorted((x for x in days_.get(meal, {}).values() if len(x[1]) >= MEALS_LEAST), key=lambda x: (-len(x[1]), x[0]))
        if usual:
            said = ", ".join(f"{name} on {len(on)} days" for name, on in usual[:MEALS_MOST])
            out.append(f"{meal.capitalize() if meal else 'With no meal named'}: {said}.")
    return out and [f"Logged most often in the last {STRETCH} days.", *out]


def _food_today(b: _Beside) -> str | None:
    m = b.m
    held = m.block(m.today, m.today - (LATELY - 1) * _DAY, m.today)["food"]
    text = food.day_text(held).strip() if any(held["meals"].values()) or held["target_kcal"] is not None else ""
    return subjects.without(text, b.unsaid) or None


def _calories(b: _Beside) -> list[str] | None:
    """What to eat for the goal they have, and the ways to it."""
    held = reads_worked.to_eat(b.m)
    return held and reads_worked.to_eat_says(b.m, held)


def _higher_days(b: _Beside) -> str | None:
    """What makes the days they eat the most differ from their others: the foods that add the most to one."""
    m, last = b.m, b.m.today - _DAY
    first = m.today - (STRETCH - 1) * _DAY
    eaten = {day: Fraction(v) for day, v in compare.amounts(m.s, m.user, "food", first, last, today=m.today)[0].items() if v}
    if len(eaten) < EATEN_LEAST:
        return None
    usual = sum(eaten.values()) / len(eaten)
    high = {day for day, v in eaten.items() if v > usual}
    rest = eaten.keys() - high
    if not high or not rest:
        return None
    of_high, of_rest = (sum(eaten[day] for day in some) / len(some) for some in (high, rest))
    gap = of_high - of_rest
    if gap < usual / 10:
        return None
    adds, on = {}, {}
    for row in fields.load_food(m.s, m.user, first, m.today):
        if (day := m.counts_for(row["date"])) in eaten and (name := row["saved_name"] or row["description"]):
            adds[name] = adds.get(name, 0) + Fraction(row["kcal"] or 0) / (len(high) if day in high else -len(rest))
            on.setdefault(name, set()).add(day)

    def kcal(value) -> str:
        return m.number(round(value), "kcal")
    top = [(name, v) for name, v in sorted(adds.items(), key=lambda x: (-x[1], x[0]))[:MEALS_MOST] if v >= gap / 10]
    of = sorted({day.weekday() for day in high})
    says = [f"Of the last {len(eaten)} whole days of food, {len(high)} were over their own average: {kcal(of_high)} a day against "
            f"{kcal(of_rest)} on the other {len(rest)}."]
    says += [f"All were on a {' or a '.join(_WEEKDAYS[n] for n in of)}."] if len(of) < 3 else []
    says += ["What adds the most to such a day: " + ". ".join(
        f"{name}, {kcal(v)} a day more, on {len(on[name] & high)} of the {len(high)} and {len(on[name] & rest)} of the {len(rest)}"
        for name, v in top) + "."] if top else []
    return " ".join(says)


# ================================================================ training

_DONE_ON = {"lift": page_reads._day_workouts, "cardio": partial(page_reads._day_cardio, energy=False),
            "climb": page_reads._day_climbs}


def _last_2_weeks(b: _Beside) -> list[str]:
    """Each day of the last LATELY as it was done, the latest first, with what they said about it."""
    m, out = b.m, []
    first = m.today - (LATELY - 1) * _DAY
    for block in m.blocks(first, m.today):
        on = date.fromisoformat(block["date"])
        held = [read(m, on, block) for kind, read in _DONE_ON.items() if KINDS[kind] not in b.unsaid]
        words = [text.rstrip(".") for says, entries in held for text in (
            *(says or ()), *((f"{e['heading']}: " if e["heading"] else "") + page_reads.noted(e["text"], e["note"]) for e in entries or ()))]
        if words:
            out.append(f"{formatting.day(on, m.today)}: {'. '.join(words)}.")
    return out


def _usual_week(b: _Beside) -> list[str]:
    """The weekdays they train on in at least half of the last weeks, of asks.FEWEST or more, and what they do on them in at
    least half of those."""
    m, out = b.m, []
    for day in sorted((m.today + n * _DAY for n in range(WEEK)), key=lambda day: day.weekday()):
        n, of = asks.on_this_weekday(b.trained, day)
        if of < asks.FEWEST or n * 2 < of:
            continue
        done = [set(b.did.get(on, ())) for k in range(1, of + 1) if (on := day - k * WEEK * _DAY) in b.trained]
        often = sorted({x for some in done for x in some if sum(x in other for other in done) * 2 >= len(done)})
        out.append(f"{_WEEKDAYS[day.weekday()]}, {n} of the last {of}: {', '.join(often) or 'not one thing most weeks'}.")
    return out


def _saved_workouts(b: _Beside) -> list[str]:
    held = routines.get_routines(b.m.user.id)
    program = [held["program"]["words"]] if held.get("program") else []
    return [*program, *(f"{row['name']}: {row['words']}" for row in held.get("routines", ()))]


def _so_far(b: _Beside) -> list[str]:
    """What they said and did about a part of the body, a lift or an activity, in the order of the days."""
    m, said, did = b.m, b.notes.said, []
    for name in b.linked:
        did += [(on, 1, f"did {m.called(name)}, {page_reads._set_words(m, name, sets)}") for on, _, sets in b.lifted.get(name, ())]
        did += [(m.counts_for(row["date"]), 1, f"did {m.called(name)}, " + ", ".join(
            page_reads.cardio_words(m, row["minutes"], row["distance_km"]))) for row in b.cardio.get(name, ())]
    did.sort(key=lambda x: x[0], reverse=True)
    room = STORY_MOST - len(said)
    lines = [f"{day.isoformat()}: " + ", ".join(text for _, _, text in rows)
             for day, rows in groupby(sorted([*said, *did[:room]], key=lambda x: x[:2]), key=lambda x: x[0])]
    return [f"{len(did) - room} earlier times are not listed.", *lines] if len(did) > room else lines


# ================================================================ the table

class Part(NamedTuple):
    """field: its name in the answer. read: what gives it, None or empty for nothing to say. about: what it is about, None for
    a part that always goes. broad: whether a broad question gets it. of: the figure all of it is about, so that with that one
    unsaid there is none of it. lead: whether it stands before the figures, for a broad question and for one that is about
    something. binds: whether whatever is put to the person has to fit it, so that it goes with a plan too (beside_a_plan)."""
    field: str
    read: Callable[[_Beside], object]
    about: tuple[str, ...] | None = None
    broad: bool = True
    of: str | None = None
    lead: tuple[bool, bool] = (False, False)
    binds: bool = False


PARTS = (
    Part("limits", _limits, lead=(True, True), binds=True),
    Part("notes", lambda b: b.notes.lines, lead=(False, True), binds=True),  # what they said of it binds the whole answer, whatever its kind
    Part("going_on", _going_on, lead=(False, True), binds=True),
    Part("calories", _calories, ("figure:food",), broad=False, of="food", lead=(False, True)),
    Part("working_towards", _working_towards, lead=(True, False)),
    Part("then_and_now", _then_and_now),
    Part("more_notes", _more_notes, binds=True),
    Part("notes_off", lambda b: None if b.m.sends_notes else NOT_SENT, binds=True),
    Part("usual_meals", _usual_meals, FOOD),
    Part("food_today", _food_today, FOOD),
    Part("higher_eating_days", _higher_days, FOOD, of="food"),
    Part("last_2_weeks", _last_2_weeks, TRAINING),
    Part("usual_week", _usual_week, TRAINING, of="workouts"),
    Part("saved_workouts", _saved_workouts, TRAINING, of="workouts"),
    Part("so_far", _so_far, DONE, broad=False),
)


def _goes(b: _Beside, part: Part) -> bool:
    if part.of in b.unsaid:
        return False
    return part.about is None or (part.broad if b.broad else any(_matches(part.about, name) for name in b.names))


def _read(b: _Beside, part: Part, unread: list[str]):
    """A part, or None where there is nothing to say. One that cannot be read goes in unread, by its name, and is logged with no
    word of what it holds."""
    try:
        with b.m.s.begin_nested():
            return part.read(b) or None
    except Exception as error:  # noqa: BLE001 - whatever it was, the figures and the other parts are still given
        log_.error("A part beside the figures could not be read: %s, %s.", part.field, type(error).__name__)
        unread.append(part.field.replace("_", " "))
        return None


def _hold_back(m: page_reads._Moment, unsaid: frozenset[str]) -> None:
    """Has a moment read nothing of these figures. Before it reads anything."""
    m.unsaid, m.ask = unsaid, by_name.left(m.ask, unsaid)
    m.asked = {pieces.link_name(want) for want in m.ask.wants if not want.out}


def beside_a_plan(user_id: int, out: dict) -> dict:
    """An answer that is itself a plan, such as the saved workouts, and before it what the person told Spotter that any plan has to
    fit: the parts that bind, as a broad question gets them. An assistant changes a plan from its answer alone, and asks for no
    advice first. The plan is whole without them: where they cannot be read, the note says so."""
    if "error" in out:
        return out

    def work(s, user, today) -> dict:
        m = page_reads._Moment(s, user, due.NO_ASK, today)
        b, unread = _Beside(Asked((), frozenset(), None, ()), m), []
        _hold_back(m, b.unsaid)
        return _noted({part.field: held for part in PARTS if part.binds and (held := _read(b, part, unread)) is not None}, unread, out)
    try:
        first = page_reads._open(user_id, work)
    except Exception as error:  # noqa: BLE001 - the plan is read, and is given
        log_.error("What binds a plan could not be read: %s.", type(error).__name__)
        first = _noted({}, [part.field.replace("_", " ") for part in PARTS if part.binds], out)
    return {**first, **{name: held for name, held in out.items() if name not in first}}


def _noted(first: dict, unread: list[str], out: dict) -> dict:
    """What stands first, and before all else what could not be read, so that nobody takes what is missing for none."""
    return {"note": " ".join(filter(None, (UNREAD.format(", ".join(unread)), out.get("note")))), **first} if unread else first


def begin_quiet(show, m: page_reads._Moment) -> Callable[[dict], dict]:
    """begin for an answer with no question: nothing is put beside it, and what the person never wants brought up is left out of it
    as of any other. show: as it was sent, with the passes of the card that sent it."""
    from app import agent_text  # here, not above: it imports the functions, which import this
    notes = _live(m.known("notes_kept", ()), m.today)
    _hold_back(m, _unsaid(notes, by_name.given(m.user.id, notes, show=show)))
    held = ", ".join(sorted(subjects.figures_in(json.dumps(by_name.names(show))) & m.unsaid)).replace("-", " ")
    said = agent_text.HELD_BACK.format(figures=held) if held else None
    return lambda out: {**out, "note": " ".join(filter(None, (said, out.get("note"))))} if said else out


def begin(asked_: Asked, m: page_reads._Moment) -> Callable[[dict], dict]:
    """Takes a question to the moment its figures are read in, before any is read, and gives what puts the parts beside them:
    out -> out. What is unsaid is left out of the figures too, by the moment's own rule."""
    b = _Beside(asked_, m)
    _hold_back(m, b.unsaid)

    def beside(out: dict) -> dict:
        b.out, unread = out, []
        found = [(part, value) for part in PARTS if _goes(b, part) and (value := _read(b, part, unread)) is not None]
        first = {part.field: value for part, value in found if part.lead[not b.broad]}
        first = _noted(first, unread, out)
        return {**first, **{name: held for name, held in out.items() if name not in first},
                **{part.field: value for part, value in found if part.field not in first}}
    return beside
