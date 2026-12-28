"""What a person works towards: their open goals, their goals to stay inside of and their live aims, in their own order
(contract first-chat, B). The one reader of that, for a review (review.py) and for what stands beside a question (bears_on.py).

of(s, user_id, goals, notes, unsaid) -> [Toward]
    In the order the person gave (person_order). What has no place comes after it: the goals by the nearest end, one with no
    end last, then the aims, the newest first. One that is only about figures the person never wants brought up is not in it
    (is_quiet), and of one about more than those they are no part.
Log(s, user, first, last, today)
    What the record holds on the names a thing is about: the days each was logged on over a period, and the last there is.
    A lift or an activity is found by what was done, a figure by its own days, a part of the body by its tape's too, and a meal
    by the days with that meal in them. Never a score, and never a word on whether it helps.

A goal is as goals.goal_numbers or goals.limit_numbers gives it, an aim is its note. A read."""
from collections.abc import Collection, Iterable, Mapping
from datetime import date
from functools import cached_property
from typing import NamedTuple

from sqlalchemy import select

from app import metrics, rules
from app.fitness_store import ActivityCardio, ActivitySession, ActivitySet
from app.memory_store import PersonOrder
from app.models import Exercise, User
from app.services import areas, compare, fields, goals as goal_rows, memory, subjects
from app.services.common import own

GOAL, NOTE = "goal", "note"  # the kinds of person_order
DONE = ("lift:", "family:", "part:", "sort:")  # names of what can be done, and has days it was done on
LIFTS, CARDIO = "done:lifts", "done:cardio"  # the two lists a thing that was done can be in
MEALS = {f"word:{meal}": meal for meal in rules.MEALS}  # names of a part of what was eaten
# A name that is no figure, and the figure it is of: a meal is of food, and a part of the body of its tape.
HAS = dict.fromkeys(MEALS, "figure:food") | subjects.TAPES
MEASURED = {rules.link_name(kind): kind for kind in rules.MEASUREMENTS}


class Toward(NamedTuple):
    """held: the goal's numbers, or the note. about: what it is about, stored."""
    kind: str
    ref: int
    held: object
    about: tuple[str, ...]


def about_goal(goal: Mapping) -> tuple[str, ...]:
    """What a goal is about, as a note's names are stored."""
    if goal.get("exercise"):
        return tuple(subjects.stored(goal["exercise"]))
    kind = goal.get("measurement_kind")
    thing = rules.link_name(kind) if kind else goal_rows.KINDS[goal["kind"]].of
    return (f"figure:{thing}",)


def newest(note) -> tuple[int, int]:
    """Sorts notes, the newest first."""
    return -note.effective_on.toordinal(), -note.id


def of(s, user_id: int, goals: Iterable[Mapping], notes: Iterable, unsaid: Collection[str] = ()) -> list[Toward]:
    """goals: of both kinds, open. notes: those that go along today (memory.shared); the aims are picked here."""
    own(s, user_id)
    placed = {(row.kind, row.ref_id): row.place for row in s.scalars(select(PersonOrder).where(PersonOrder.user_id == user_id))}
    held = [Toward(GOAL, goal["goal_id"], goal, about_goal(goal)) for goal in goals]
    held += [Toward(NOTE, note.id, note, tuple(memory.subjects_of(note))) for note in notes if note.kind == "aim"]
    held = [one._replace(about=_told(one.about, unsaid)) for one in held if not is_quiet(one.about, unsaid)]

    def order(one: Toward) -> tuple:
        place = placed.get((one.kind, one.ref))
        own_turn = (0, one.held["target_date"] or "9999", one.ref) if one.kind == GOAL else (1, *newest(one.held))
        return place is None, place or 0, *own_turn
    return sorted(held, key=order)


def _told(about: Iterable[str], unsaid: Collection[str]) -> tuple[str, ...]:
    """Those of some names that are no figure the person never wants brought up."""
    return tuple(name for name in about if subjects.TAPES.get(name, name).removeprefix("figure:") not in unsaid)


def is_quiet(about: Collection[str], unsaid: Collection[str]) -> bool:
    """Whether a goal or an aim is about such figures and nothing else, so that nothing is said of it."""
    return bool(about) and not _told(about, unsaid)


class Log:
    """What was logged from first to last, and before it, by what a thing is about."""

    def __init__(self, s, user: User, first: date, last: date, today: date):
        self.s, self.user, self.first, self.last, self.today = s, user, first, last, today

    @cached_property
    def _done(self) -> list[tuple[str, tuple[str, ...], set[date]]]:
        """(the list it is in, the names it is stored as, its days) of each lift and activity that was ever done."""
        out = []
        for name, model, query in (
                (LIFTS, ActivitySession, select(Exercise.name, ActivitySession.date).distinct()
                 .join(ActivitySet, ActivitySet.exercise_id == Exercise.id)
                 .join(ActivitySession, ActivitySession.id == ActivitySet.session_id)),
                (CARDIO, ActivityCardio, select(Exercise.name, ActivityCardio.date).distinct()
                 .join(ActivityCardio, ActivityCardio.exercise_id == Exercise.id))):
            days: dict[str, set[date]] = {}
            for exercise, on in self.s.execute(query.where(
                    *fields._live(model, self.user, None, areas.until(self.last, self.today), self.today))):
                days.setdefault(exercise, set()).add(metrics.on_or_before(on, self.today))
            out += [(name, tuple(subjects.stored(exercise)), held) for exercise, held in days.items()]
        return out

    def _figure(self, name: str, first: date | None) -> set[date]:
        """The days a figure was logged on. All that is measured comes in one read, the one a review names it by."""
        if (kind := MEASURED.get(name)) is None:
            return compare.days_of(self.s, self.user, name, first, self.last, today=self.today)
        held = fields.load_measurements(self.s, self.user, first, self.last, self.today)
        return {row["date"] for row in held if row["kind"] == kind}

    def _meal(self, meal: str, first: date | None) -> set[date]:
        """The days with something logged for a meal."""
        held = fields.load_food(self.s, self.user, first, areas.until(self.last, self.today))
        return {metrics.on_or_before(row["date"], self.today) for row in held if row["meal"] == meal}

    def _days_of(self, name: str, first: date | None) -> set[date]:
        return self._meal(MEALS[name], first) if name in MEALS else self._figure(HAS.get(name, name).partition(":")[2], first)

    def lists(self, about: Iterable[str]) -> list[str]:
        """What a review's parts go by: the figures among some names, and the list each thing that was done is in."""
        doing = [name for name in about if name.startswith(DONE)]
        found = [where for where, stored, _ in self._done if subjects.meets(stored, doing)] if doing else []
        return list(dict.fromkeys([*found, *_figures(about)]))

    def days(self, about: Iterable[str]) -> set[date]:
        """The days of the period any of it was logged on; with none, those before it."""
        doing = [name for name in about if name.startswith(DONE)]
        done = set().union(*(held for _, stored, held in self._done if subjects.meets(stored, doing))) if doing else set()

        def since(first: date | None) -> set[date]:
            figures = (self._days_of(name, first) for name in about if _is_figure(name))
            return set().union({day for day in done if first is None or day >= first}, *figures)
        return since(self.first) or since(None)


def _figures(about: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(HAS.get(name, name) for name in about if _is_figure(name)))


def _is_figure(name: str) -> bool:
    return name.startswith("figure:") or name in HAS


def known(about: Iterable[str]) -> list[str]:
    """Those of some names that the record can hold days of."""
    return [name for name in about if name.startswith(DONE) or _is_figure(name)]
