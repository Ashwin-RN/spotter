"""What the page and get_figures say of an ask (Stage 10, the page contract): the figures, their sentences, and which things
a ready page holds. One today, one transaction that sees one moment, and one read of the lift history for a whole answer.

asked(user_id, show, over, on) -> (ask, missed) or {error, message, fix}
    pieces.named with finder's find: an assistant's words as an ask, and what in them could not be read.
finder(s, user, *, today, on) -> find
    find(word) for pieces.named: the person's own lifts, activities and goals a word names, as a link writes each.
pick(s, user, ask, *, today) -> [(piece, which)]
    What the ready pages of an ask hold, by a rule run on the record: never a thing nothing was ever logged of.
shown(user_id, ask) -> Shown
    All the page takes: its title, lead and drawings, its days, and what its links need, of one moment.
read(user_id, ask, *, page) -> (title, lead, drawings)
    The same three alone. page False leaves out the person's private notes, as answer does, and keeps the sentence on a
    lift's two figures where an answer says it; the page has it under the lifts, one lift's own as Shown.under.
answer(user_id, ask, missed=()) -> {results [{show, says}], from, to, summary[, note][, links {view}]}
    The same reads as sentences, at most MAX_BYTES. missed: asked's second half, said in note with Ask.unset. note also says
    that an import is still being written, when a day it is for is one that anything here is read to (_read_to).

A Read (pieces.Read) holds, beside its sentences:
    series   (label, marks): a mark is (its first day, number in the person's units, that number in words), or (its first
             day, None, why it has none). On a mark of several days: what is done on some days (lifting, cardio, climbs) is
             added up, none being 0, or not known when nobody spoke of its days (trends.spoken_for); an amount (food, sleep,
             steps, water) is averaged over its logged days, and a mark with none has no figure; today's own is so far, and is
             in no mark of several days until the day is over (compare.amounts); a level (tape, a lift) is averaged, and a
             mark with none is left out. Weight is its weigh-ins, and over more than 3 months each
             week's average (body.line). Where the record of a thing breaks off (day_rules.breaks) there is a mark with no figure too.
    groups   {key, said, value, words, days, share, text}: words its figure, days those an average rests on, text all of it
             in a sentence's words; for the body figure muscle, area, step (0 none, then 1 to 3, thirds of the top muscle:
             shades) and unit too.
    entries  {text, note, heading, date, kind, id, revision, source}: note the entry's own, in the person's words, or None:
             noted joins the two wherever an entry is printed, and text is never cut to take one out of it. heading the
             meal or the lift, or None; kind, id and revision are what an edit or a delete takes, None on a line that is
             no entry of its own. source: where a figure in it comes from when the person did not give it, for the page's
             line on it: a food's own, or MET for a cardio session's kcal.

An entry dated after today, which a change of time zone can leave, is one of today's in every figure and list
(metrics.on_or_before), and two of one day count as the store counts two.

A read of the record that one thing needs fails that thing alone: each is made in a savepoint, and what else needs the same
read says so of itself. What everything needs, the account and the record's first day, may fail the whole.

A period that ended before today is read as it stood on its last day: the lifts up to it (lifts.history), so a best is the
best by then, and the goals of it (goals.as_they_stood). Both are cut where the rows are read.

Sentences quote the services' figures. Each names its thing and its dates, since it may stand alone. None gives a cause.
What the page prints and an answer does not hold: the points of the lines inside a ready page, shades' ranges, and the
person's private notes.

What stands first in an answer of its own (pieces.ANSWERS), by one rule for every reader: what was asked, then what keeps it
from being read wrong, which is how few it stands on and what is not known, as far as FIRST and LETTERS go. How it was counted,
the line of each group, what was left out and what the picture's words mean are its rest (_first, _rest). Where nothing is
drawn the lines are the answer.

How somebody is doing as a whole is app/services/review.py's: its sentences lead the trends page and answer, its order is
theirs, and a goal or a target put beside what was asked for goes by its rule (review.beside, review.tells)."""
import json
import logging
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from functools import cache, cached_property, partial
from types import SimpleNamespace
from typing import NamedTuple

from app import around, chance, day_rules, db, details, exercises, finish, formatting, grades, links, metrics, pieces, rules, shapes, times, users, whole
from app.models import User
from app.pieces import Ask, Piece, Read, Want
from app.services.food import reached
from app.services import (areas, body, common, compare, context_activity, data, day_facts, days, due, fields, food, glance, goals, happened, lifts, log, memory,
                          places, progress, reads_around, reads_details, reads_labels, reads_worked, review, spells, subjects, targets, towards, trends,
                          wants as wants_kept)
from app.services.days import Counted
from app.services.glance import by_day
from app.thing_store import Thing

MAX_BYTES = 30_000
KEEP_FREE = 1_500    # of them, for the note, the link and a line on what did not fit
DAY_BY_DAY = 14      # days drawn each on its own; a longer stretch runs along time
FOOD_BEFORE = 28     # days before today in which food makes a day without any say so
SHOWN = 3            # lifts named in an area's line of the body, and in a day's lead
SESSIONS = 3         # a lift's last sessions
FIRST, LETTERS = 3, 200  # sentences that stand first in an answer, and their characters without the title: 6 lines on a phone
GROUPS_MOST = 30     # groups of one comparison, and grades of climbs, before "and 9 more"
ROWS = 100           # rows of a question
WEEKS_FROM = 14      # days from which what is done on some days is added up by the week
EXERCISED = ("lift_session", "cardio_entry")  # entry kinds whose heading is an exercise
MET = "met"          # an entry's source: Spotter's own estimate of what a cardio session burned
SAID_MOST = 30       # days listed of what was said of them
HOLES_NAMED = 2      # the longest stretches of a line with no figure that are named by their days; the others are counted
TARGETS_NAMED = 3    # the latest values of one target that are named; the others are counted
SPAN_WORDS = {1: ("on", "days", ""), 7: ("in", "weeks", " a week")}  # by how many days a target is for
# How a target stands while its day or week is not over, by its side and how many of the one figure are on it.
TARGET_SO_FAR = {("or more", 1): "and the target is met", ("or more", 0): "{} short of the target",
                 ("or less", 1): "with {} of the target left", ("or less", 0): "over the target already"}
MARK_DAYS = {"day": 1, "week": 7, "month": 31}
NOTES_LINE = "Read notes with get_data, area context."
MEASURE_WORDS = {"estimated_max": "estimated max", "heaviest_weight": "heaviest set", "most_reps": "most reps",
                 "least_help": "least help", "longest_hold": "longest hold", "heaviest_load": "heaviest load",
                 "longest_distance": "longest distance"}
MEASURE_QUANTITY = {"estimated_max": "estimated_max", "heaviest_weight": "weight_kg", "most_reps": "reps",
                    "least_help": "weight_kg", "longest_hold": "seconds", "heaviest_load": "weight_kg",
                    "longest_distance": "metres"}
# The kind of best (metrics.prs) that is of each measure.
BEST_OF = {"estimated_max": "estimated_max", "heaviest_weight": "weight", "most_reps": "reps", "least_help": "least_help",
           "longest_hold": "time", "heaviest_load": "carry"}

log_ = logging.getLogger("spotter.page_reads")


# The nouns the app has a word for one of already. Any other noun handed to _noun drops its s.
_ONE_OF = {many.split(" ")[-1]: one.split(" ")[-1] for one, many in (area.noun for area in fields.AREAS.values())
           } | dict(formatting.ONE_OF)


def _word(text: str, many: str) -> str:
    """What a number as it is written counts, named by its words for many: "more lifts" after 2, "more lift" after 1. The
    one place here that says one of a thing. Never for a symbol such as kg, which has its unit from formatting."""
    last = many.split(" ")[-1]
    return formatting.counted(text, many, {last: _ONE_OF.get(last, last.removesuffix("s"))})


def _noun(text: str, many: str) -> str:
    return f"{text} {_word(text, many)}"


def counts(name: str) -> str:
    """What a number of a counted thing is of: its unit, as with sets and steps, or its name, as with workouts."""
    return pieces.unit_of(name) or name.replace("-", " ")


def _count(n, many: str) -> str:
    return _noun(formatting.show(n, "count"), many)


def _lower(text: str) -> str:
    return text[:1].lower() + text[1:]


def _upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def _hours(value) -> str:
    """7.17 hours as it is said: 7 hours 10 minutes."""
    hours, minutes = divmod(compare.hours(value), 60)
    parts = [_count(n, word) for n, word in ((hours, "hours"), (minutes, "minutes")) if n]
    return " ".join(parts) or "0 hours"


def shades(top) -> tuple[tuple[float, float], ...]:
    """The set ranges of the figure's 3 steps past none: thirds of the top muscle's sets, in halves, as a set counts 1 or
    0.5. A step that holds no number of sets is left out."""
    halves = int(Fraction(str(top)) * 2)
    ends = [0, halves // 3, 2 * halves // 3, halves]
    return tuple(((lo + 1) / 2, hi / 2) for lo, hi in zip(ends, ends[1:]) if hi > lo)


class Went(NamedTuple):
    """How a thing went over the period, for a card, which has room for the answer alone. text: "Up 2.9 kg since 22 Dec", "" with
    nothing to compare. to: the figure it went to, in words, and on, its day, None for an average. Of a lift too: measure and value,
    what the figure is, and best, whether the last session set it as a new best. Of a goal: about, the goal in words, and goal, its
    numbers (goals.goal_numbers). ends: of what adds up over a day, (its figure before, the one it went to, the days of the first)."""
    text: str
    to: str
    on: date | None = None
    measure: str = ""
    value: float | None = None
    best: bool = False
    about: str = ""
    goal: Mapping | None = None
    ends: tuple[dict, dict, str] | None = None


class Now(NamedTuple):
    """The latest figure of a thing with a line, for a card. figure: app/whole.py's. on: what it is of, "11 to 17 Dec", when that is
    not one day that is over, else "". day: its day, or its days. before: what came before it, for what adds up over a day: "290 mg a
    day on average, the 4 logged days before"."""
    figure: dict
    on: str
    day: str
    before: str = ""


class Level(NamedTuple):
    """A thing that stands still: its figure and the day that is from, in words, and what else changed around that day."""
    figure: str
    since: date
    changed: tuple[str, ...]


class _Moment:
    """One answer's person, day and record, all in one open session, and the period it goes over."""

    def __init__(self, s, user, ask: Ask, today: date):
        self.s, self.user, self.ask, self.today = s, user, ask, today
        self.outs = {pieces.link_name(w)[1:] for w in ask.wants if w.out}
        self.asked = {pieces.link_name(w) for w in ask.wants if not w.out}
        self.units = users.units_for(user)
        self.own = common.own(s, user.id)
        self._reads: dict[str, tuple] = {}
        self.unsaid: frozenset[str] = frozenset()  # figures the person never wants brought up (memory.unsaid), for an assistant
        self.last = ask.on[1] if ask.on else today  # before period, which can ask what goals there are
        self.first, self.last = self.period(ask)
        self.under: dict[str, str] = {}  # Shown.under, noted by _gather
        self.line_of_weight: body.Line | None = None  # the line of body weight, once it is drawn
        self.holes: dict[str, list[tuple[date, date]]] = {}  # the stretches of a thing's line with no figure, and
        self.began: dict[str, date] = {}  # the first day it has one of, by the thing's name, both noted where the line is made
        self.each: dict[str, tuple[str, int]] = {}  # Shown.each, noted there too
        self.notes: dict[str, list[str]] = {}  # for a page, what goes with each strip's line (_noted)
        self.told_of: set[date] = set()  # the workouts with no details that a sentence has spoken of, by their days
        self.went: dict[str, Went] = {}  # Shown.went, noted where each is said
        self.level: dict[str, Level] = {}  # Shown.level, noted where it is said (reads_around.level)
        self.pairs: dict[str, _Pair] = {}  # each comparison, worked out once
        self.whole: review.Review | None = None  # the review a ready page starts with, for an answer that is too long
        self.led: review.Lead | None = None  # what a ready page starts with of what they work towards, once it does
        self.page = True  # whether a page is drawn, or, False, an assistant is answered (_gather)
        self.by = "web"  # who a drawing is for: the person on their own page, or claude for a card, which goes out through a chat
        self.hints: list[str] = []  # what to send for what could not be shown, for an answer's note and no page

    def left_out(self, name: str) -> bool:
        """Whether the ask leaves out a thing, by its link name or a dated one's. A thing asked for by itself is kept."""
        before, _, last = name.rpartition(":")
        undated = before if before and pieces._iso(last) else name
        kind = name.partition(":")[0].partition("~")[0]
        return name not in self.asked and bool({name, undated, kind, "goals" if kind == "goal" else kind} & (self.outs | self.unsaid))

    # ------------------------------------------------ the time

    def period(self, ask: Ask) -> tuple[date | None, date]:
        """The first and last day an ask goes over, the first None for all there is."""
        if ask.on is not None:
            return ask.on
        over = pieces.period(ask)
        if over is None:  # a day first: what else is there takes SPAN. A goal first: since it was set, or SPAN if longer
            first = next(w for w in ask.wants if not w.out)
            since = [date.fromisoformat(g["start_date"]) for g in self.known("goal_numbers", ())
                     if first.name == "goals" or str(g["goal_id"]) == first.which] if first.name in ("goal", "goals") else []
            over = pieces.SPAN
            if since:
                over = min(*since, self.today - timedelta(days=int(over[:-1]) * 7 - 1))
        return pieces.days_over(over, self.today)

    @cached_property
    def start(self) -> date:
        """The first day of the period; for all there is, of the record."""
        return self.first or min(fields.first_day(self.s, self.user, today=self.today) or self.last, self.last)

    @property
    def holds_any(self) -> bool:
        """Whether there is anything in the record: an entry, or a goal."""
        return bool(fields.first_day(self.s, self.user, today=self.today) or self.goal_numbers or self.limits)

    @property
    def days(self) -> int:
        return (self.last - self.start).days + 1

    @property
    def dates(self) -> str:
        return formatting.days(self.start, self.last, self.today)

    @property
    def within(self) -> str:
        """The period after "none" or "one measurement": in these 12 weeks, from 3 to 9 Nov."""
        if self.first is None:
            return "in all there is"
        if self.start == self.last:
            return f"on {formatting.day(self.last, self.today)}"
        if self.ask.on is None and not isinstance(self.ask.over, date) and self.days % 7 == 0:
            weeks = self.days // 7
            return "in these 7 days" if weeks == 1 else f"in these {weeks} weeks"
        return f"from {self.dates}"

    def on(self, day: date) -> str:
        """A day in a sentence: 2 Oct."""
        return formatting.days(day, day, self.today)

    def counts_for(self, day: date | str) -> date:
        """The day an entry of a date belongs to: one dated after today is today's."""
        return metrics.on_or_before(date.fromisoformat(day) if isinstance(day, str) else day, self.today)

    # ------------------------------------------------ the record, each part read once

    def _once(self, part: str, work: Callable):
        """work's answer, read once, in a savepoint of its own: a read that fails ends no transaction, and fails again for
        each thing that needs it without being tried again."""
        if part not in self._reads:
            try:
                with self.s.begin_nested():
                    self._reads[part] = work(), None
            except Exception as error:  # noqa: BLE001 - whatever it was, it is the error of the things that need it
                self._reads[part] = None, error
        held, error = self._reads[part]
        if error is not None:
            raise error
        return held

    def known(self, part: str, otherwise):
        """A part of the record, or otherwise when it cannot be read: for what is said beside a thing and is not it."""
        return self.tried(part, lambda: getattr(self, part), otherwise)

    def tried(self, part: str, work: Callable, otherwise):
        """work's answer, or otherwise when it cannot be read, in a savepoint of its own. part: what it is, for the log."""
        try:
            with self.s.begin_nested():
                return work()
        except Exception as error:  # noqa: BLE001 - as _once
            log_.error("A read beside the page failed: %s, %s.", part, type(error).__name__)
            return otherwise

    @property
    def past(self) -> bool:
        """Whether the period ended before today. Goals and bests are then as they stood on its last day."""
        return self.last < self.today

    def lifts_ever(self, *names: str | None) -> lifts.History:
        """These lifts over the whole record: for what was ever logged, whenever that was. None is no lift."""
        return lifts.once(self.s, self.user.id, self.today, {name for name in names if name is not None})

    def lifts_then(self, *names: str | None) -> lifts.History:
        """These lifts up to the period's last day."""
        return self.lifts_ever(*names).up_to(self.last)

    @property
    def whole_history(self) -> lifts.History:
        """Every lift of the whole record: for what goes over them all. One lift is asked for by lifts_ever."""
        return lifts.once(self.s, self.user.id, self.today)

    @property
    def history(self) -> lifts.History:
        """Every lift up to the period's last day. One lift is asked for by lifts_then."""
        return self.whole_history.up_to(self.last)

    @property
    def _stood(self) -> tuple[list[dict], list[dict]]:
        return self._once("stood", lambda: goals.as_they_stood(
            self.s, self.user, self.last, today=self.today, history=self.lifts_then(*lifts.of_goals(self.s, self.user.id))))

    @property
    def goal_numbers(self) -> list[dict]:
        """Every goal open on the period's last day, the one nearest to being reached first."""
        return self._to_tell(self._once("goals", lambda: goals.by_nearness(self._stood[0] if self.past else goals.open_numbers(
            self.s, self.user, self.today, charts=True))))

    @property
    def limits(self) -> list[dict]:
        """Every goal to keep inside limits that is open on the period's last day (goals.limit_numbers)."""
        return self._to_tell(self._once("limits", lambda: goals.limits_then(
            self.s, self.user, self.last, today=self.today, history=self.lifts_then(*lifts.of_goals(self.s, self.user.id)))
            if self.past else goals.open_limits(self.s, self.user, self.today)))

    @property
    def closed_goals(self) -> list[dict]:
        """Every goal closed by the period's last day."""
        held = self._stood[1] if self.past else goals.get_goals(
            self.user.id, True, today=self.today, session=self.s)["closed"]
        if not held or not self.unsaid:
            return held
        of = self._once("goals_of", lambda: goals.things(self.s, self.user))  # a closed one does not say itself what it is of
        return self._to_tell(held, lambda goal: of[goal["goal_id"]])

    def _to_tell(self, held: Iterable[dict], of=lambda goal: goal) -> list[dict]:
        """These goals, less those about a figure that is unsaid. of: what a goal is of, as towards.about_goal takes it."""
        return [goal for goal in held if not towards.is_quiet(towards.about_goal(of(goal)), self.unsaid)]

    @property
    def workout_week(self) -> tuple[Decimal, int | None]:
        """(the workouts from Monday to today, the target of a week). None with no target, and for one that a review calls
        missed where the person wants that only when they ask."""
        done = sum(self.figures("workouts", metrics.week_start(self.today), self.today).values(), Decimal(0))
        aim = self.held.aim("workouts")
        return done, aim if aim and review.tells(self.wants, "workouts" in self.missed) else None

    @property
    def missed(self) -> set[str]:
        """The targets that a review calls missed, by their names in targets.every."""
        return self._once("missed", lambda: {miss.about for miss in review.missed(
            self.s, self.user, self.today, trends.read(self.user.id, today=self.today, session=self.s).by_day, (), ())})

    @property
    def wants(self) -> wants_kept.Wants:
        """What the person wants of an answer."""
        return self._once("wants", lambda: wants_kept.of(self.s, self.user.id))

    @property
    def notes_kept(self) -> list:
        """Every note that goes along with an assistant's answer, those that ended too."""
        return self._notes_told or []

    @property
    def sends_notes(self) -> bool:
        """Whether an assistant gets the person's notes at all, by their own choice. True where they cannot be read: what needs
        them says that."""
        try:
            return self._notes_told is not None
        except Exception:  # noqa: BLE001 - it is the error of the things that need them, and is raised to each
            return True

    @property
    def _notes_told(self) -> list | None:
        return self._once("notes_kept", lambda: memory.told(self.s, self.user.id))

    @property
    def towards(self) -> list[towards.Toward]:
        """What they work towards, in their order: the goals as they stood on the period's last day, and the aims of today."""
        return self._once("towards", lambda: towards.of(
            self.s, self.user.id, (*self.goal_numbers, *self.limits),
            [note for note in self.known("notes_kept", ()) if memory.is_live(note, self.today)], self.unsaid))

    @property
    def lead(self) -> review.Lead:
        """What an answer on how they are doing starts with, over the period."""
        within = review.IN_28_DAYS if self.is_whole else self.within
        return self._once("lead", lambda: review.Lead(
            self.s, self.user, self.today, self.wants, self.towards, self.start, self.last, within, self.unsaid))

    @property
    def is_whole(self) -> bool:
        """Whether the period is a review's own, so that a review can be said of it."""
        return self.ask.on is None and self.ask.over is None and pieces.period(self.ask) == pieces.READY["trends"]

    @property
    def review(self) -> review.Review:
        """How they are doing as a whole today, as get_trends says it."""
        return self._once("review", lambda: review.build(
            self.s, self.user, self.today, self.wants, lead=self.lead, unsaid=self.unsaid))

    @property
    def exercise_names(self) -> list[str]:
        return self._once("exercises", lambda: [e.name for e in common.exercises(self.s, None, self.user.id)])

    @cached_property
    def _areas(self) -> dict:
        return {}

    def areas(self, area: str | None = None) -> dict:
        if area not in self._areas:
            self._areas[area] = areas.areas(self.s, self.user, self.first, self.last, today=self.today, area=area)
        return self._areas[area]

    def every(self, name: str) -> dict[date, Decimal]:
        """A thing's number for each day of the whole record."""
        return compare.daily(self.s, self.user, name, None, self.today, today=self.today)

    def _amount(self, name: str, *span: date) -> tuple[dict[date, Decimal], dict[date, Decimal]]:
        """compare.amounts of the period, or of a span of other days: its first and its last."""
        return compare.amounts(self.s, self.user, name, *(span or (self.start, self.last)), today=self.today)

    def figures(self, name: str, *span: date) -> dict[date, Decimal]:
        """Those of the period, or of a span, that an average and a line go by: a day of food that may not be whole is not
        one, nor is today's sum of what adds up through a day."""
        return self._amount(name, *span)[0]

    def begins(self, held: Iterable[date]) -> date:
        """The first day that a figure a week of the period goes by: with no first day asked for, the first of its own."""
        return self.start if self.first is not None else min(held, default=self.start)

    def not_whole(self, name: str) -> dict[date, Decimal | None]:
        """The period's days that have an entry and no figure of a thing: its food may not be whole, or a workout has no details. With what
        was logged of the day, where that is a sum. Today is one only where the person said that not all of it is logged."""
        if pieces.done(pieces.piece(name.partition(":")[0])):
            return dict.fromkeys(compare.unsure(name, self.trained, self.s, self.user, today=self.today))
        part = compare.told_of(self.s, self.user, (name,), self.today, today=self.today).get(name) == day_rules.PART
        return {day: value for day, value in self._amount(name)[1].items() if day != self.today or part}

    def partly(self, name: str) -> int:
        """How many of the period's days that leaves out since their food may not be whole."""
        return len(self._amount(name)[1]) - (self.open_figure(name) is not None)

    def open_figure(self, name: str, *span: date) -> Decimal | None:
        """Today's figure where that leaves it out, as the day is not over. span: as figures has it."""
        return self._amount(name, *span)[1].get(self.today) if name in self._growing else None

    @cached_property
    def _growing(self) -> frozenset[str]:
        return compare.growing(self.s, self.user, today=self.today)

    def so_far(self, name: str, on: date) -> str:
        """The words after a figure of one day: " so far" while it can still grow, else none."""
        return " so far" if on == self.today and name in self._growing else ""

    def is_over(self, name: str, last: date) -> bool:
        """Whether nothing more can come to a target's figure of the days up to last: that day has ended, or it is today and the
        person said that no more is to come, of its food or of its training. A workout said or logged leaves room for another."""
        if pieces.done(pieces.piece(name)):
            return last < self.today or self.told.get(last) in (days.REST, days.MISSED)
        return last < self.today or name not in self._growing

    @cached_property
    def _blocks(self) -> dict:
        return {}

    def blocks(self, first: date, last: date) -> list[dict]:
        """get_log's days, newest first."""
        if (first, last) not in self._blocks:
            sent = {} if last == self.today else {"date": last.isoformat()}
            self._blocks[first, last] = log.get_log(
                self.user.id, days=(last - first).days + 1, any_date=True, climbs=True, today=self.today, session=self.s,
                one_today=True, **sent)["days"]
        return self._blocks[first, last]

    def block(self, on: date, first: date | None = None, last: date | None = None) -> dict:
        """One day of them. first, last: the days read together."""
        return next(b for b in self.blocks(first or on, last or on) if b["date"] == on.isoformat())

    # ------------------------------------------------ names

    def link(self, exercise: str) -> str | None:
        """The link name of a lift or an activity by its name in the record."""
        own = self.own.rows.get(exercise)
        if own is not None:
            return f"{'activity' if own.kind == 'cardio' else 'lift'}:own:{own.id}"
        return pieces.exercise(exercise)

    def lift(self, exercise: str) -> str:
        """The same for a Read, for a lift that has left the list too: a name no link is made of."""
        return self.link(exercise) or f"lift:{links.slug(exercise)}"

    @cached_property
    def _names_then(self) -> dict[int, str]:
        return goals.names_on(self.s, self.user, self.last) if self.past else {}

    def called(self, exercise: str) -> str:
        """An exercise's name as it is said: the one it had on the period's last day."""
        own = self.own.rows.get(exercise)
        return exercise if own is None else self._names_then.get(own.id, exercise)

    def exercise(self, name: str) -> str | None:
        """The one exercise a lift's or an activity's link name stands for, or None."""
        which = name.partition(":")[2]
        found = compare.names(which)
        if len(found) == 1 and which not in pieces.CATEGORIES:
            return next(iter(found))
        if not name.startswith("lift:"):
            return None
        return next((x for x in self.whole_history["logged"] if self.lift(x) == name), None)

    def said(self, name: str) -> str:
        """A thing's name as the person reads it, never blank."""
        thing, _, which = name.partition(":")
        if which in pieces.CATEGORIES:
            return pieces.CATEGORIES[which][:2][-1].capitalize()
        if thing in ("lift", "activity"):
            exercise = self.exercise(name)
            return self.called(exercise) if exercise else "An exercise of your own"
        if thing in happened.THINGS:
            return happened.called(self.s, self.user, name, self.today)
        if thing == "area":
            return which.capitalize()
        if thing == "goal" and (g := next((g for g in self.goal_numbers if str(g["goal_id"]) == which), None)):
            about = _about(self, g)
            return self.said(about) if about else g["label"]
        return pieces.called(thing).capitalize()

    def inside(self, name: str) -> str:
        """The same inside a sentence, where a lift, an activity of the list and an exercise of the person's own keep
        their name as it is written, and any other word starts small."""
        said = self.said(name)
        return said if name.partition(":")[0] in ("lift", "activity") and self.exercise(name) or name.startswith("test:") else _lower(said)

    def number(self, value, quantity: str, *, signed: bool = False) -> str:
        """A figure and its unit, rounded once, here."""
        value = float(value) if isinstance(value, Fraction) else value
        if quantity == "hours":
            return _hours(value)
        text = formatting.show(value, quantity, units=self.units)
        return _noun(text, "reps") if quantity == "reps" else text

    def shown(self, name: str, value, average: bool = False) -> str:
        """A figure of a thing, not a lift, with its unit or its noun."""
        if name.startswith(f"{Thing.public_kind}:"):  # of their own
            return self.held.every[name].show(value)
        thing = pieces.NUMBERS.get(name, name).partition(":")[0]
        text = self.number(value, compare.quantity(name, average))
        return _noun(text, counts(thing)) if compare.counted(name) else text  # workouts, sets, climbs

    def change(self, value, quantity: str) -> str:
        """no change, up 2 cm, down 0.3 kg."""
        if quantity != "hours" and formatting.is_zero(value, quantity, units=self.units) or (
                quantity == "hours" and compare.hours(value) == 0):
            return "no change"
        return f"{'up' if value > 0 else 'down'} {self.number(abs(value), quantity)}"

    def plotted(self, value, quantity: str) -> int | float:
        """A figure as it is said, as a number alone in the person's unit: where a drawing has it."""
        return compare.hours(value) / 60 if quantity == "hours" else formatting.shown_number(
            float(value), quantity, units=self.units)

    def apart(self, one, other, quantity: str) -> float:
        """How far one figure is over another, by the two as they are said beside it, so that the three numbers agree."""
        return (self.plotted(one, quantity) - self.plotted(other, quantity)) / formatting.convert(1, quantity, self.units)

    # ------------------------------------------------ lines

    @property
    def trained(self) -> dict[date, frozenset[str]]:
        """Every day with any training, logged or said, and the kinds logged on it."""
        return self._once("trained", lambda: days.trained(self.s, self.user.id, today=self.today))

    @cached_property
    def eaten(self) -> Counted:
        """Whose food counts, of the whole record."""
        return days.food(self.s, self.user.id, rules.EARLIEST, self.today, self.today)

    @cached_property
    def told(self) -> dict[date, str]:
        """What the person said of the period's days of training."""
        return self.told_in(self.start, self.last)

    @cached_property
    def _told(self) -> dict[date, str]:
        return days.said(self.s, self.user.id, rules.EARLIEST, self.today, self.today).get(days.TRAINING, {})

    def told_in(self, first: date, last: date) -> dict[date, str]:
        """What they said of the days of training from first to last: one read, whatever is drawn."""
        return {day: word for day, word in self._told.items() if first <= day <= last}

    @cached_property
    def held(self) -> targets.Held:
        """What every target was, on every day."""
        return targets.held(self.s, self.user, self.today)

    def tells_of(self, name: str, first: date, last: date) -> None:
        """Notes the workouts with no details that a sentence speaks of when it says in how many weeks from first to last a
        thing is not known (trends.unknown_weeks): those of the weeks training is known for and the thing is not."""
        weeks, unsure = partial(trends.known, self.trained, self.told, first, last), compare.unsure(name, self.trained, self.s, self.user, today=self.today)
        for a, b in set(weeks()) - set(weeks(own=self.every(name), unsure=unsure)):
            self.told_of |= {day for day in unsure if a <= day <= b}

    def is_known(self, name: str, own: Collection[date], first: date, last: date) -> bool:
        """Whether how much of a thing was done from first to last is known: 0 is no guess there (trends.spoken_for, which has
        own, the days it was done)."""
        return trends.spoken_for(self.trained, self.told, first, last, own, compare.unsure(name, self.trained, self.s, self.user, today=self.today))

    def cut(self, figures: int, total: bool = False) -> tuple[str, int] | None:
        """The marks a line of so many figures is cut in, as pieces.grain gives them, or None where each figure is its own
        mark. total: as marks has it."""
        unit, size = pieces.grain(self.days)
        if total and unit == "day" and self.days >= WEEKS_FROM:
            unit = "week"
        return None if figures <= pieces.MARKS and not (total and unit != "day") else (unit, size)

    def seek(self, name: str, own: Collection[date], days: Iterable[date], cut: tuple[str, int] | None) -> None:
        """Notes what the words that go with a thing's line are of: its holes, and the first day of its own. Every line has its
        marks from marks or from stood, and both come here. own: the days with a figure logged. days: those the line has one
        of. cut: its marks."""
        unit, size = cut or ("day", 1)
        self.holes[name] = day_rules.holes(days, MARK_DAYS[unit] * size)
        self.each[name] = unit, size
        self.began[name] = min((*own, self.began.get(name, self.last)))

    def marks(self, name: str, by_day: Mapping[date, Decimal], say: Callable, *, total: bool, gaps: bool = False,
              so_far: tuple | None = None, breaks: Iterable[date] = (), whole: Collection[date] = ()) -> tuple:
        """The marks of a line, each with its figure or why it has none: one a day, or one a mark of pieces.grain when they are
        more than its MARKS, or are added up over a span of weeks. say(value) gives (the number to plot, the figure in words).
        gaps: a mark with nothing logged has no figure, and is not simply left out. total: of what is done on some days, so a
        mark with none is 0, or not known. so_far: today's own, where by_day leaves today out: it is one of them where each is
        a day, and in none of several days. breaks: day_rules.breaks of its record. whole: the days of all of the thing, where
        this line is of a part of it, as a grade is of climbs: what goes with the line is said of the thing."""
        cut, own = self.cut(len(by_day) + bool(so_far), total), whole or by_day
        self.seek(name, own, self._spoken_days(name, own, cut) if total else (*own, *(so_far or ())[:1]), cut)
        if cut is None:
            return _one_line((*((day, *say(value)) for day, value in by_day.items()), *([so_far] if so_far else ())), breaks)
        out = []
        for first, last in self._spans(*cut):
            held = [Fraction(v) for day, v in by_day.items() if first <= day <= last]
            if held or total and self.is_known(name, by_day, first, last):
                out.append((first, *say(sum(held, Fraction(0)) / (1 if total else len(held)))))
            elif gaps or total:
                out.append((first, None, pieces.NOT_KNOWN if total else pieces.NO_FIGURE))
        return tuple(out) if total else _one_line(out, breaks)

    def _spoken_days(self, name: str, own: Collection[date], cut: tuple[str, int] | None) -> Iterable[date]:
        """The days of the marks a line of what is done has a figure of, which can be 0."""
        return (first + timedelta(days=n) for first, last in self._spans(*(cut or ("day", 1)))
                if self.is_known(name, own, first, last) for n in range((last - first).days + 1))

    def stood(self, name: str, points: list[tuple], breaks: Iterable[date]) -> tuple:
        """The marks of a line that says how a thing stood: when they are more than its MARKS, the last of each. breaks: as
        marks has them."""
        cut, on = self.cut(len(points)), [p[0] for p in points]
        self.seek(name, on, on, cut)
        return _one_line(points if cut is None else (
            held[-1] for lo, hi in self._spans(*cut) if (held := [p for p in points if lo <= p[0] <= hi])), breaks)

    def _spans(self, unit: str, size: int) -> Iterable[tuple[date, date]]:
        at, n = self.start, 0
        while at <= self.last:
            n += size
            if unit == "month":
                months = self.start.month - 1 + n
                year, month = self.start.year + months // 12, months % 12 + 1
                last_day = (date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)).day
                then = date(year, month, min(self.start.day, last_day))
            else:
                then = self.start + timedelta(days=n * (7 if unit == "week" else 1))
            yield at, min(then - timedelta(days=1), self.last)
            at = then

    def line(self, name: str) -> tuple:
        """The one line of a thing that is a number a day."""
        piece = pieces.piece(name.partition(":")[0])
        done, today, held = pieces.done(piece), self.open_figure(name), self.figures(name)
        several = self.cut(len(held) + (today is not None), done) is not None  # each mark is of several days, and no day's own
        quantity = compare.quantity(name, several)

        def say(value):
            return self.plotted(value, quantity), self.shown(name, value, several)
        return (("", self.marks(
            name, held, say, total=done, gaps=piece.daily != "level" and not done,
            so_far=None if today is None else (self.today, say(today)[0], self.shown(name, today) + " so far"),
            breaks=() if done else day_rules.breaks(d for d in self.every(name) if d <= self.last))),)

    @cached_property
    def weighed(self) -> list[tuple[date, float]]:
        """Every weigh-in up to the period's last day, as logged, in the one order, on the day it counts for. A day's
        average is never one of them: what is called a weigh-in, or counted as one, comes from here."""
        rows = [(self.counts_for(b.date), b.kg) for b in body.weigh_ins(self.s, self.user.id, self.today)]
        return [row for row in rows if row[0] <= self.last]

    def weight_line(self) -> tuple:
        """Weight's line (body.line): each day's weigh-in, the later of two, or over a long period each week's average, called one."""
        held = body.line(self.weighed, self.today, self.start, self.last)

        def mark(point: body.Point) -> tuple:
            quantity, of = "weigh_in" if point.weigh_ins == 1 else "bodyweight_derived", ", the average of its week" if held.by == "week" else ""
            return point.first, self.plotted(point.kg, quantity), self.number(point.kg, quantity) + of
        points = [mark(point) for point in held.points]
        if not points:
            return (("", ()),)
        weighed = self.figures("weight")  # a week's point stands on its first day, whichever days it has: a hole is of the days
        self.seek("weight", weighed, weighed, ("week", 1) if held.by == "week" else None)
        self.line_of_weight = held
        return (("", _one_line(points, day_rules.breaks(day for day, _ in self.weighed))),)

    def lifted(self, exercise: str) -> dict:
        """A lift's figure on each day of the period (lifts.by_day), all in one of its measures."""
        return lifts.by_day(self.lifts_then(exercise), exercise, self.start, self.last)

    def lift_line(self, exercise: str) -> dict:
        """What a Read of a lift takes: its line, and which of its figures that is of."""
        held = self.lifted(exercise)
        quantity = MEASURE_QUANTITY[held["measure"]]

        def say(value):
            return self.plotted(value, "count_avg" if quantity == "reps" else quantity), self.number(value, quantity)
        return {"figure": held["measure"], "series": (("", self.marks(
            self.lift(exercise), {d: Decimal(str(v)) for d, v in held["days"].items()}, say, total=False,
            breaks=day_rules.breaks(on for on, _, _ in self.lifts_then(exercise).sets.get(exercise, ()) if on <= self.last))),)}


def _one_line(points: Iterable[tuple], breaks: Iterable[date]) -> tuple:
    """A line's marks with one more, of no figure, where its record breaks off (day_rules.breaks), so that the line stops there.
    A mark that holds both ends of a break is one mark."""
    ends = ((day + timedelta(days=1), None, pieces.NO_FIGURE) for day in breaks)
    return _trimmed(sorted((*points, *ends), key=lambda p: (p[0], p[1] is not None)))


def _trimmed(points: list[tuple]) -> tuple:
    """A line without the gaps before its first figure and after its last."""
    has = [n for n, p in enumerate(points) if p[1] is not None]
    return tuple(points[has[0]:has[-1] + 1]) if has else ()


# ================================================================ Reads

def _read(m: _Moment, name: str, says: Iterable[str] = (), *, series=None, groups=None, entries=None, state="ready",
          said: str | None = None, of: str | None = None, muscles: bool = False, small=None, figure: str | None = None,
          rest: Iterable[str] = (), aside: Iterable[str] = ()) -> Read:
    thing, _, which = name.partition(":")
    thing, tilde, by = thing.partition("~")
    return Read(pieces.piece(thing), (which or None) if not tilde else f"~{by}" + (f":{which}" if which else ""),
                tuple(x for x in says if x), series, tuple(groups) if groups else None, tuple(entries) if entries else None,
                state, said or m.said(name), of, muscles, small, figure, tuple(x for x in rest if x),
                tuple(x for x in aside if x))


def _first(title: str, says: Iterable[str]) -> tuple[list[str], list[str]]:
    """(what stands first in an answer, what is left for its rest). says: in the order they are needed. The first always
    stands, and each other as long as all before it do and they are at most FIRST sentences and LETTERS characters. One of
    NOT_CLEAR always does: without it, what stands before it reads as all that is known."""
    says = [x for x in says if x]
    at = 1
    while at < len(says):
        text = " ".join(says[:at + 1]).removeprefix(title)
        if len(_SENTENCE.findall(text)) > FIRST or len(text) > LETTERS:
            break
        at += 1
    return [*says[:at], *(x for x in says[at:] if x in NOT_CLEAR)], [x for x in says[at:] if x not in NOT_CLEAR]


OTHER_END = "The other end is not clear yet."
NOT_CLEAR = (finish.NO_LATEST, OTHER_END)  # the sentences that say an answer has one end of two
_SENTENCE = re.compile(r"[.?](?= |$)")


def _rows_said(said: str, groups: Iterable[Mapping] | None) -> str:
    """The line of each row of a picture that the sentences do not have, as one sentence."""
    texts = [g["text"] for g in groups or () if g["text"] not in said]
    return ". ".join(texts) + "." if texts else ""


def _rest(says: Iterable[str], rest: Iterable[str], groups: Iterable[Mapping] | None) -> list[str]:
    """The rest of an answer, with the line of each of its rows last."""
    rest = [x for x in rest if x]
    return [*rest, *filter(None, [_rows_said(" ".join([*says, *rest]), groups)])]


def _told(read: Read) -> Read:
    """An answer of its own as every one of them is told: what stands first (_first), and all else in its rest."""
    first, left = _first(read.said, read.says)
    return replace(read, says=tuple(first), rest=tuple(_rest(first, [*left, *read.rest], read.groups)))


def _empty(m: _Moment, name: str, **more) -> Read:
    """Nothing of a thing in the whole record, whatever was asked of it, with what a number of workouts leaves out."""
    thing = name.partition("~")[0].partition(":")[0]
    return _read(m, name, (pieces.piece(thing).empty, *_holds_words(m, thing, rules.EARLIEST, m.today)), state="empty", **more)


def _none_in(m: _Moment, name: str, last: str | None) -> tuple[str, ...]:
    """Nothing in the period, but some at another time. last: the latest before it and its day, in words."""
    return (f"{m.said(name)}: none {m.within}." + (f" The last was {last}." if last else ""),)


# ------------------------------------------------ over a period: a number a day

def _over_time(m: _Moment, name: str) -> Read:
    """Any piece that runs along time, over the period."""
    thing = name.partition(":")[0]
    if thing == "lift":
        return _lift(m, name)
    if thing == "climbs":
        return _climbs(m)
    if thing in happened.THINGS:
        return happened.over_time(m, name)
    every = m.every(name)
    if not every:
        return _empty(m, name)
    held = m.figures(name)
    if thing == "weight":
        return _read(m, name, (_weight_words(m),), series=m.weight_line())
    if not held and m.partly(name):
        return _read(m, name, (_none_whole(m, name, m.partly(name)), *_left_out(m, name)[1:]))
    if not held and m.open_figure(name) is not None:
        alone = "" if m.start == m.last else f", the one day logged {m.within}"
        m.went[name] = Went("", m.shown(name, m.open_figure(name)), m.last, "so_far_today")
        return _read(m, name, (f"{m.said(name)}: {m.shown(name, m.open_figure(name))} today so far{alone}.",
                               "There is no average until the day is over."), series=m.line(name))
    if not held:
        before = [d for d in every if d < m.start]
        return _read(m, name, (*_none_in(m, name, before and f"{m.shown(name, every[before[-1]])} on {m.on(before[-1])}"),
                               *_holds_words(m, name, m.start, m.last)))
    if thing in _TAPES:
        return _read(m, name, (f"{m.said(name)} {_tape_words(m, _TAPES[thing])}",), series=m.line(name))
    done = pieces.done(pieces.piece(thing))
    return _read(m, name, (_done_words if done else _daily_words)(m, name, held), series=m.line(name),
                 entries=_last_cardio(m, name, held) if thing == "activity" and not m.page else ())


def _last_cardio(m: _Moment, name: str, held: dict) -> list[dict]:
    """The last days of an activity, each entry with its day, as a lift has its last sessions."""
    out = []
    for on in list(held)[-SESSIONS:][::-1]:
        _, entries = _day_cardio(m, on, m.block(on), compare.names(name.partition(":")[2]))
        out += [{**e, "text": f"{formatting.day(on, m.today)}: {e['text']}", "heading": None} for e in entries or ()]
    return out


_TAPES = {rules.link_name(kind): kind for kind, (unit, *_) in rules.MEASUREMENTS.items()
          if unit in pieces.LEVELS}


def _day_word(name: str) -> str:
    return "night" if pieces.figure_of(name).night else "day"


def _went_from(m: _Moment, began: date) -> date | None:
    """The first day that how a thing went over the period goes by, as metrics.windows takes it. began: its first day in the
    record. One that begins inside the period has nothing before it, so its own first days are what its last are set beside."""
    return None if m.first is None or began >= m.first else m.first


def _average(held: Mapping[date, Decimal]) -> Fraction | None:
    return sum(map(Fraction, held.values()), Fraction(0)) / len(held) if held else None


def _went(m: _Moment, name: str) -> str:
    """The sentence before a thing's others over the period, how it has gone: "Food: down 480 kcal a day since the average of 8 Sep
    to 5 Oct, from 2,414 kcal to 1,934 kcal. " By its average, or by its figure a week where it is done on some days. "" where one
    of the two stretches (metrics.windows) has fewer days to go by than a comparison takes (around.LEAST)."""
    began, done = min(m.every(name)), pieces.done(pieces.piece(name.partition(":")[0]))
    spans, ends = metrics.windows(_went_from(m, began), m.last, began), []
    for span in spans or ():
        held = m.figures(name, *span)
        week = _a_week(m, name, held, *span) if done else None
        if (week.days if done else len(held)) < around.LEAST:
            return ""
        ends.append(week.figure if done else _average(held))
    if not ends:
        return ""
    quantity, (then, now) = compare.quantity(name, True), ends
    change = m.change(m.apart(now, then, quantity), quantity)
    since = f"since the {'weeks' if done else 'average'} of {formatting.days(*spans[0], m.today)}"
    if change != "no change":
        change += f" a {'week' if done else _day_word(name)}"
    figures = [_card_figure(m, name, end, [day for day in m.figures(name, *span)], True) for end, span in zip(ends, spans)]
    m.went[name] = Went(_upper(f"{change} {since}"), m.shown(name, now, True), ends=(*figures, formatting.days(*spans[0], m.today)))
    if change == "no change":
        return f"{m.said(name)}: {change} {since}. "
    return f"{m.said(name)}: {change} {since}, from {m.number(then, quantity)} to {m.went[name].to}. "


def _daily_words(m: _Moment, name: str, held: dict) -> tuple[str, ...]:
    """What a day has an amount of: food, sleep, steps, water."""
    said, days, growing = m.said(name), list(held), m.open_figure(name) is not None
    if len(days) == 1:
        one = "the one day that may be whole" if m.partly(name) else "the one day logged" + " before today" * growing
        return (f"{said}: {m.shown(name, held[days[0]])} on {m.on(days[0])}, {one} {m.within}.", *_left_out(m, name))
    out = [f"{_went(m, name)}{said}: {m.shown(name, _average(held), True)} a {_day_word(name)} on average, over "
           f"{_count(len(held), 'logged days')}, {m.dates}."]
    if "measurement" in pieces.piece(name).edits:
        first, last = held[days[0]], held[days[-1]]
        out.append(f"The first was {m.shown(name, first)} on {m.on(days[0])}, the {'last before today' if growing else 'latest'} "
                   f"{m.shown(name, last)} on {m.on(days[-1])}: {m.change(last - first, compare.quantity(name))}.")
    return (*out, *_left_out(m, name))


def _left_out(m: _Moment, name: str) -> tuple[str, ...]:
    """The days an average leaves out: how many may not be whole, then today with its figure so far."""
    today = m.open_figure(name)
    return _leaves_out(name, m.said(name), m.partly(name), today is not None, None if today is None else m.shown(name, today))


def _verb(name: str, one: str, more: str) -> str:
    """What stands after a thing's name, or after a comparison that begins with it: food leaves, carbs leave."""
    return more if pieces.piece(name.partition(":")[0]).plural else one


def _leaves_out(name: str, said: str, partly: int, today: bool, figure: str | None = None) -> tuple[str, ...]:
    """What the averages of a thing leave out. said: its name, or the comparison's. partly: how many days of food may not be
    whole. today: whether today is left out, as it is not over. figure: today's own, in words."""
    said, so_far = f"{said} {_verb(name, 'leaves', 'leave')} out", f": {figure} so far" if figure else ""
    return (*([f"{said} {_count(partly, 'days')} of food that may not be whole."] if partly else []),
            *([f"{said} today, which is not over yet{so_far}."] if today else []))


def _none_whole(m: _Moment, name: str, days: int) -> str:
    """Food logged in the period and no day of it known to be whole."""
    return (f"{m.said(name)}: logged on {_count(days, 'days')} {m.within}, none of them known to have all the food, so there "
            "is no average.")


# A thing that is a number of workouts, by the kind of days.RECORDS whose entries it counts. A day said to be trained with
# none of any kind logged is one more (days.unsure). What each kind's entries are called, for what is in it and what is not.
HOLDS = {"workouts": "lift"}
ENTRIES = {"lift": "lift sessions", "cardio": "cardio entries", "climb": "climbs"}


def _holds_words(m: _Moment, name: str, first: date, last: date, when: str = "") -> tuple[str, ...]:
    """What a number of workouts is of, where it is not lift sessions alone, and how much other training of the same days is not
    in it. when: the days in words, where a sentence is of more than one stretch of them."""
    kind = HOLDS.get(name)
    there = {day: kinds for day, kinds in m.trained.items() if first <= day <= last} if kind else {}
    marked = len(days.unsure(there))
    if not marked and all(kinds == {kind} for kinds in there.values()):
        return ()
    n = compare.entries(m.s, m.user, first, last, today=m.today)
    parts = [_count(n[kind], ENTRIES[kind])] * bool(n[kind]) + [f"{_count(marked, 'days')} said to be trained"]
    beside = [_count(n[other], what) for other, what in ENTRIES.items() if other != kind and n[other]]
    return (*([f"{_upper(f'{when} that is'.strip())} {formatting.joined(parts)}."] if marked else []),
            *([f"Not counted{when}: {formatting.joined(beside)}."] if beside else []))


class _Week(NamedTuple):
    """What is done of a thing a week. weeks: those of the stretch, spoken: those spoken for, known: those it is known for, and days:
    the days in these. figure: None with none."""
    figure: Fraction | None
    weeks: int
    spoken: int
    known: int
    days: int


def _a_week(m: _Moment, name: str, held: Mapping[date, Decimal], first: date, last: date) -> _Week:
    """From first to last. A week nobody spoke for is not a week of nothing (trends.week_blocks)."""
    weeks, spoken, _ = trends.week_blocks(m.trained, m.told, first, last)
    _, known, over = trends.week_blocks(m.trained, m.told, first, last, held, compare.unsure(name, m.trained, m.s, m.user, today=m.today))
    total = sum(map(Fraction, held.values()), Fraction(0))
    return _Week(total * trends.WEEK_DAYS / over if over else None, weeks, spoken, known, over)


def _done_words(m: _Moment, name: str, held: dict) -> tuple[str, ...]:
    """What is done on some days: how much in all, and a week."""
    total = sum(map(Fraction, held.values()), Fraction(0))
    start = m.begins(held)
    days = (m.last - start).days + 1
    span = formatting.days(start, m.last, m.today)
    week = ""
    if days > trends.WEEK_DAYS:
        figure, weeks, spoken, known, _ = _a_week(m, name, held, start, m.last)
        others = trends.unknown_weeks(weeks, spoken, known, pieces.piece(name.partition(":")[0]).silent)
        m.tells_of(name, start, m.last)
        week = f", {m.shown(name, figure, True)} a week" + (
            f" over {known} of {weeks} weeks, with " + formatting.joined([
                f"{what} in {'' if len(others) > 1 else 'the other '}{n}" for n, what in others]) if others else "")
    if pieces.piece(name.partition(":")[0]).edits[0] != "cardio_entry":
        return (f"{_went(m, name)}{m.said(name)}: {m.shown(name, total)}{week}, on {_count(len(held), 'days')}, {span}.",
                *_holds_words(m, name, start, m.last))
    rows = compare.rows(m.s, m.user, name, m.start, m.last, today=m.today)
    out = [f"{_went(m, name)}{m.said(name)}: {_count(len(rows), 'sessions')}, {m.shown(name, total)}{week}, {span}."]
    far = far_words(m, name, rows)
    return (*out, f"{far}.") if far else tuple(out)


def far_words(m: _Moment, name: str, rows: list[Mapping]) -> str:
    """How far some cardio entries went in all, with their pace: 68 km, pace 6:18 per km. "" when none has a distance."""
    far = [r for r in rows if r["distance_km"]]
    if not far:
        return ""
    km, minutes = (sum((Fraction(str(r[k])) for r in far), Fraction(0)) for k in ("distance_km", "minutes"))
    some = "" if len(far) == len(rows) else f" in {len(far)} of them"
    pace = "" if ":" not in name else (  # of one activity alone: a ride and a run have no pace together
        f", pace {formatting.show(float(minutes / km), 'pace', units=m.units)} per "
        f"{formatting.unit_word('distance', m.units)}")
    return f"{m.number(km, 'km')}{some}{pace}"


# ------------------------------------------------ over a period: what goes with what was asked for

def _noted(m: _Moment, reads: list[Read], page: bool) -> list[Read]:
    """The Reads of one thing asked for, each with what goes with its line: on how many of the days its target was met, and
    where the line has a hole."""
    return [_with(m, read, (*_met_words(m, pieces.read_name(read)), *_hole_words(m, read),
                                *reads_details.said_words(m, pieces.read_name(read))), page) if read.series else read
            for read in reads]


def _with(m: _Moment, read: Read, notes: tuple[str, ...], page: bool) -> Read:
    """A Read with sentences that go with it. A page has them under what it draws of the thing, as Shown.under, and with
    nothing drawn they are its own, or the rest of an answer."""
    if page and pieces._picture(read):
        m.notes.setdefault(pieces.strip_of(read), []).extend(notes)
        return read
    if pieces.answer(read.piece.name, pieces.read_name(read).partition("~")[2]):
        return replace(read, rest=(*read.rest, *notes))
    return replace(read, says=(*read.says, *notes)) if notes else read


def _in_one(reads: list[Read]) -> list[Read]:
    """An answer of its own and what comes with it: what is said of that is its rest, so one answer stands first."""
    if not reads or not pieces.answer(reads[0].piece.name, pieces.read_name(reads[0]).partition("~")[2]):
        return reads
    first, *beside = reads
    said = [text for read in beside for text in (*read.says, *read.rest)]
    return [replace(first, rest=tuple(dict.fromkeys((*first.rest, *said)))),
            *(replace(read, says=(), rest=()) for read in beside if read.series or read.groups)]


def _vague_noted(m: _Moment, answers: list[list[Read]], page: bool) -> None:
    """Says once, of all that was asked for, how many workouts of its days have no details, when any of it is of less than a
    workout: there may have been more of that than is said, and none logged is no better known. Those that a sentence has
    spoken of already are left out (told_of). It goes with the first such thing, with its line where it has one. With no
    first day asked for, the days are those since the first of any of their lines, or all there are when one of them was
    never logged."""
    narrow = [[(reads, n) for n, read in enumerate(reads) if _narrower(read)] for reads in answers]
    narrow = [[(reads, n) for reads, n in some if any(marks for _, marks in reads[n].series or ())] or some[:1]
              for some in narrow if some]
    if not narrow:
        return
    since = m.first or min(date.min if reads[n].state == "empty" else m.began.get(pieces.read_name(reads[n]), m.start)
                           for some in narrow for reads, n in some)
    left = {day for day in days.unsure(m.known("trained", {})) if since <= day <= m.last} - m.told_of
    if left:
        reads, n = narrow[0][0]
        reads[n] = _with(m, reads[n], (f"Not counted: {_count(len(left), 'workouts')} with no details.",), page)


def _narrower(read: Read) -> bool:
    """Whether what a Read is of, or is compared by, is of less than a whole workout. A line is of its strip's thing, and one
    with nothing ever logged says so of its own thing alone. A Read of one day is not asked: it says itself that the day is
    not known (_on_day)."""
    measure, _, by = (pieces.strip_of(read) if read.series else pieces.read_name(read)).partition("~")
    by = pieces.after(by)[0]
    held = (measure, *(() if read.state == "empty" else (pieces.limit(by) or (by,))[:1]))
    return pieces._day_of(read) is None and any(map(pieces.narrower, held))


def _met_words(m: _Moment, name: str, *span: date, when: str = "") -> tuple[str, ...]:
    """On how many days, or in how many weeks, of the period a thing met its target: "Protein target met on 17 of 23
    days: 120 g or more from 2 Oct, then 150 g or more from 11 Dec." One rule for the six (targets.OF). It goes by the days
    the average goes by, and by the weeks a thing is known for, each by the target it had. One that is not over is in no count,
    since a count of those that are met already would be too good, and is said for what it is (_so_far_words), by itself too.
    One of fewer days is in none, and is said beside a count. With no target nothing is. span: the first and last of other
    days, and when: those in words."""
    target = m.held.every.get(name)
    if target is None:
        return ()
    whole, short, still = _own_spans(m, target, *span) if target.thing else _spans_of(m, name, target, *span)
    met, judged, without = m.held.met(name, whole, target.seen(m.units))  # as printed: the count agrees with the figures
    if not judged or not review.tells(m.wants, met < judged):
        return tuple(still)
    on, spans, each = SPAN_WORDS[target.days]
    held = [("none" if value is None else f"{m.shown(name, value)} {side}{each}") + (
        f" from {m.on(since)}" if since else ", start not known") for value, since, side in m.held.of(name, whole)]
    others = len(held) - TARGETS_NAMED
    return (f"{target.word} met {on} {formatting.show(met, 'count')} of {_count(judged, spans)}{when}"
            + (f", with no target {on} the other {formatting.show(without, 'count')}" if without else "")
            + f": {', then '.join(held[-TARGETS_NAMED:])}" + (f", after {_count(others, 'others')}." if others > 0 else "."),
            *short, *still)


def _own_spans(m: _Moment, target: targets.Target, *span: date) -> tuple[dict, list[str], list[str]]:
    """_spans_of of a thing of their own. A day or a week with something of it not known is in no count (targets.stretches)."""
    held = targets.stretches(m.s, m.user, target, *(span or (m.start, m.last)), m.today)
    return ({one.last: one.held.value for one in held if one.known and one.over}, [],
            [words for one in held if not one.over and one.held.value is not None and m.today <= one.last
             for words in _so_far_words(m, target.column, one.first, one.last, one.held.value, one.held)])


def _spans_of(m: _Moment, name: str, target: targets.Target, *span: date) -> tuple[dict, list[str], list[str]]:
    """({the last of the days of each target: what they came to}, what is said of fewer days, what is said of those not over)."""
    first, last = span or (m.begins(m.figures(name)), m.last)
    so_far = m.open_figure(name, first, last)
    figures = {**m.figures(name, first, last), **({} if so_far is None else {m.today: so_far})}
    trained, told, unsure = (m.trained, m.told_in(first, last), compare.unsure(
        name, m.trained, m.s, m.user, today=m.today)) if pieces.done(pieces.piece(name)) else (
        (), figures, ())  # who speaks for a day: the training on it, or its own figure
    totals: dict[int, Fraction] = {}
    for day, value in figures.items():
        at = (day - first).days // target.days
        totals[at] = totals.get(at, Fraction(0)) + Fraction(value)
    whole, short, still = {}, [], []
    for a, b in trends.known(trained, told, first, last, target.days, figures, unsure):
        total = totals.get((a - first).days // target.days, Fraction(0))
        if (b - a).days + 1 < target.days:
            short.append(f"{formatting.days(a, b, m.today)} is in no count, as it is not {target.days} whole days: "
                         f"{m.shown(name, total)}.")
        elif not m.is_over(name, b):
            still += _so_far_words(m, name, a, b, total)
        else:
            whole[b] = total
    return whole, short, still


def _so_far_words(m: _Moment, name: str, first: date, last: date, total: Fraction, own: whole.Sum | None = None) -> list[str]:
    """A day or a week of a target that is not over, for what it is: "11 to 17 Dec is not over yet: 2 workouts so far, 1 short of
    the target." More can come to it, so what is said for good is a target of so much or more that is met, and one of so much
    or less that is passed. None with no target, and none short of it for a person who wants that only when they ask."""
    target = m.held.every[name]
    aim = m.held.aim(name, last)
    if aim is None:
        return []
    met, *_ = m.held.met(name, {last: total}, target.seen(m.units))
    if not review.tells(m.wants, not met):
        return []
    if own:
        so_far, away = targets.so_far(target, own), targets.about(own, target.show(abs(targets.apart(target, aim, total))))
    else:
        quantity = compare.quantity(name)
        so_far, away = f"{m.shown(name, total)} so far", m.number(abs(m.apart(aim, total, quantity)), quantity)
    return [f"{formatting.days(first, last, m.today)} is not over yet: {so_far}, "
            f"{TARGET_SO_FAR[m.held.side(name, last), met].format(away)}."]


def _hole_words(m: _Moment, read: Read) -> tuple[str, ...]:
    """The stretches of a Read's line with no figure between two that have one: "Back Squat: no figure for 17 days, 28 Sep to
    14 Oct." The longest are named and the others counted."""
    found = sorted(m.holes.get(pieces.read_name(read), ()), key=lambda hole: (hole[0] - hole[1], -hole[0].toordinal()))
    said = [f"for {_stretch(m, *hole)}" for hole in found[:HOLES_NAMED]]
    others = len(found) - HOLES_NAMED
    said += [f"in {_count(others, 'other stretches')}"] if others > 0 else []
    return (f"{read.said}: no figure {', and '.join(said)}.",) if said else ()


def _stretch(m: _Moment, first: date, last: date) -> str:
    """Days with none of a thing, by how many they are and which: 17 days, 28 Sep to 14 Oct. A break is said as a hole is."""
    return f"{_count((last - first).days + 1, 'days')}, {formatting.days(first, last, m.today)}"


def _climbs(m: _Moment) -> Read:
    """Climbs along time: a line a grade, completed of climbed. Spotter holds no order of grades, so most climbed first."""
    rows = [(metrics.on_or_before(on, m.today), scale, grade, climbed, done) for on, scale, grade, climbed, done
            in context_activity.climbs_over_time(m.s, m.user.id, None, None, m.ask.scale)]
    said = "Climbs" + (f" on the {m.ask.scale} scale" if m.ask.scale else "")
    if not rows:
        return _empty(m, "climbs")
    held = [r for r in rows if m.start <= r[0] <= m.last]
    if not held:
        before = [r[0] for r in rows if r[0] < m.start]
        return _read(m, "climbs", (f"{said}: none {m.within}." + (f" The last were on {m.on(max(before))}." if before else ""),))
    scales = {r[1] for r in held}
    grades: dict[tuple, list] = {}
    for on, scale, grade, climbed, done in held:
        grades.setdefault((scale, grade), []).append((on, climbed, done))
    ranked = sorted(grades, key=lambda g: (-sum(x[1] for x in grades[g]), g))
    says = [f"{said}: {sum(r[4] for r in held)} completed of {sum(r[3] for r in held)}, on "
            f"{_count(len({r[0] for r in held}), 'days')}, {m.dates}."]
    series, parts, every = [], [], {r[0] for r in held}
    for scale, grade in ranked[:GROUPS_MOST]:
        label = grade if len(scales) == 1 else f"{grade} ({scale})"
        climbed, done = ({}, {})
        for on, n, completed in grades[scale, grade]:
            climbed[on], done[on] = climbed.get(on, 0) + n, done.get(on, 0) + completed
        parts.append(f"{label}: {sum(done.values())} of {sum(climbed.values())}.")

        def plain(value):
            return int(value), str(int(value))
        both = zip(m.marks("climbs", done, plain, total=True, whole=every),
                   m.marks("climbs", climbed, plain, total=True, whole=every))
        series.append((label, tuple(a if a[1] is None else (a[0], a[1], f"{a[1]} of {b[1]}" if b[1] else "none")
                                    for a, b in both)))
    more = len(ranked) - GROUPS_MOST
    says.append("Completed of climbed, by grade. " + " ".join(parts) + (f" And {_count(more, 'more grades')}." if more > 0 else ""))
    return _read(m, "climbs", says, series=tuple(series))


# ------------------------------------------------ weight and tape

def _weight_words(m: _Moment) -> str:
    """Body weight as the scale said it (body.latest), with its day, and how far it is from the first weigh-in of the period."""
    readings = [p for p in m.weighed if p[0] >= m.start]
    if not readings:
        if not m.weighed:
            return f"Weight: none {m.within}."
        day, kg = body.latest(m.weighed, m.today)
        return f"Weight: none {m.within}. The last was {m.number(kg, 'weigh_in')} on {m.on(day)}."
    (first_day, first), (last_day, latest) = body.by_day(readings, m.today)[0], readings[-1]
    now = f"Weight {m.number(latest, 'weigh_in')} on {m.on(last_day)}"
    if (m.last - last_day).days > 6:  # none in the last 7 days: said as an old one, with no change up to now
        return f"{now}, the last weigh-in."
    if len(readings) == 1:
        return f"{now}. One weigh-in {m.within}, so no change to show."
    if first_day == last_day:
        return f"{now}, the last of that day's {_count(len(readings), 'weigh-ins')}. There are no others {m.within}."
    change = m.change(m.apart(latest, first, "weigh_in"), "weigh_in")
    m.went["weight"] = Went(_upper(f"{change} since {m.on(first_day)}"), m.number(latest, "weigh_in"), last_day)
    return f"{now}, the latest weigh-in: {change} since {m.number(first, 'weigh_in')} on {m.on(first_day)}."


def _tape(m: _Moment, kind: str) -> dict:
    return areas.readings(m.s, m.user.id, kind, m.first, m.last, today=m.today)


def _tape_words(m: _Moment, kind: str, held: dict | None = None) -> str:
    """After the tape's name: '84 cm on 20 Dec, down 2 cm since 2 Oct.' From its stored figures."""
    held = held or _tape(m, kind)
    quantity = rules.UNIT_QUANTITIES[rules.MEASUREMENTS[kind][0]]
    points, before = held["points"], held["before"]
    if not points:
        return f"none {m.within}." + (f" The last was {m.number(before[1], quantity)} on {m.on(before[0])}." if before else "")
    day, value = points[-1]
    text = f"{m.number(value, quantity)} on {m.on(day)}"
    if len(points) > 1:
        change = f"{m.change(held['change'], quantity)} since {m.on(points[0][0])}"
        m.went[rules.link_name(kind)] = Went(_upper(change), m.number(value, quantity), day)
        return f"{text}, {change}."
    return text + (f". One measurement {m.within}" if before else ". One measurement so far") + ", so no change to show."


# ------------------------------------------------ a lift

def _end(m: _Moment, end: dict, exercise: str) -> str:
    """One end of how a lift moved, without its measure's name: 92 kg, 36 kg a hand over 40 m, 45 s with 10 kg."""
    quantity, terms = MEASURE_QUANTITY[end["measure"]], end["terms"] or {}
    text = m.number(end["value"], quantity)
    if end["measure"] == "least_help":
        text += " of help"
    if end["measure"] == "heaviest_load":
        row = exercises.BY_NAME.get(exercise)
        text += " a hand" if row is not None and row.load_type == "per_hand" else ""
    if "weight_kg" in terms:
        text += f" with {m.number(terms['weight_kg'], 'weight_kg')}"
    if "distance_m" in terms:
        text += f" over {m.number(terms['distance_m'], 'metres')}"
    return text


def _named_end(m: _Moment, end: dict, exercise: str) -> str:
    """The same with the name of a figure that is not simply what was lifted: estimated max 92 kg."""
    name = "estimated max " if end["measure"] == "estimated_max" else ""
    return name + _end(m, end, exercise)


def _moved_words(m: _Moment, exercise: str, moved: dict) -> str:
    """After a lift's name: 'estimated max from 88 kg to 92 kg', its first and its last and no range, '20 kg of help, 5 kg less'."""
    now, then, last = moved["now"], moved["then"], moved["last"]
    if last is None:
        return "no figure to show"
    if now is None:
        return f"last done on {m.on(m.counts_for(moved['last_done']))}, {_named_end(m, last, exercise)}"
    if then is None:
        first = m.counts_for(moved["first_logged"])
        earlier = (metrics.windows(m.first, m.last, first) or [None])[0]
        if earlier is None or first > earlier[1]:
            return f"{_named_end(m, now, exercise)}, first logged on {m.on(first)}"
        return f"{_named_end(m, now, exercise)}, none {_span_words(m, *earlier)}"
    if moved["change"] is None:
        return f"{_named_end(m, now, exercise)} now, {_named_end(m, then, exercise)} earlier"
    quantity = MEASURE_QUANTITY[now["measure"]]
    if _end(m, now, exercise) == _end(m, then, exercise):
        return f"{_named_end(m, now, exercise)}, no change"
    if now["measure"] == "least_help":
        return f"{_end(m, now, exercise)}, {m.number(abs(moved['change']), quantity)} {'less' if moved['change'] < 0 else 'more'}"
    name = "estimated max " if now["measure"] == "estimated_max" else ""
    return f"{name}from {m.number(then['value'], quantity)} to {_end(m, now, exercise)}"


def _span_words(m: _Moment, first: date, last: date) -> str:
    return f"{'on' if first == last else 'from'} {formatting.days(first, last, m.today)}"


def _windows_words(m: _Moment) -> str:
    """Which days the two figures of each of several lifts are the best of. Over all there is, they are each lift's own first and
    last days."""
    if m.first is None:
        return "A lift's two figures are its best in its first 28 days and in its last 28, or in each half of a shorter record."
    earlier, recent = (formatting.days(*span, m.today) for span in metrics.windows(m.first, m.last, m.start))
    return f"A lift's two figures are its best of {earlier} and of {recent}."


def _sessions_in(m: _Moment, exercise: str) -> int:
    return sum(1 for on, _, _ in m.lifts_then(exercise).sets.get(exercise, ()) if m.start <= on <= m.last)


def _set_words(m: _Moment, exercise: str, rows: list[tuple]) -> str:
    """Some sets of one lift, without its name: 3 × 5 at 80 kg."""
    return lifts.sets_text([(exercise, *row) for row in rows], m.units).removeprefix(f"{exercise} ")


def _lift_alone(m: _Moment, exercise: str) -> tuple[dict, tuple | None]:
    """(how a lift by itself moved, as lifts.moved has it, the two stretches of days that is the best of, None without both)."""
    history = m.lifts_then(exercise)
    began = next((on for on, _, _ in history.sets.get(exercise, ())), m.last)
    for first in (_went_from(m, began), m.first):  # its own first days, where both they and its last have a session
        moved = lifts.moved(history, exercise, first, m.last)
        if moved["now"] and moved["then"]:
            return moved, metrics.windows(first, m.last, began)
    return moved, None


def _lift_sentence(m: _Moment, exercise: str, moved: dict | None = None) -> str:
    moved = moved or lifts.moved(m.lifts_then(exercise), exercise, m.first, m.last)
    n, began = _sessions_in(m, exercise), min((on for on, _, _ in m.lifts_then(exercise).sets.get(exercise, ())), default=m.start)
    if m.page and m.lift(exercise) not in m.went:  # one of several: the change is no sentence of the answer, and a card has it
        _lift_went(m, exercise, *_lift_alone(m, exercise))
    over = "so far" if began > m.start else m.within  # a period is never said to be longer than the record
    return f"{m.called(exercise)}: {_moved_words(m, exercise, moved)}" + (f", {_count(n, 'sessions')} {over}." if n else ".")


def _lift_went(m: _Moment, exercise: str, moved: dict, spans: tuple | None) -> str:
    """As _went, of a lift by itself: "Bench Press: up 4 kg since 1 Oct. ", the first day the earlier of the two was reached."""
    sets, kind, now = m.lifts_then(exercise).sets[exercise], lifts.best_kind(exercise), moved["now"]
    if now is not None:  # its day is the last it was done so well, and it is a new best where that was the last day and none was so good
        on = next((day for day, _, some in reversed(sets) if day <= m.last and lifts._top(kind, some) == now), None)
        best = on == max(day for day, *_ in sets if day <= m.last) and any(
            m.counts_for(hit["date"]) == on and hit["kind"] == BEST_OF.get(now["measure"])
            for hit in m.lifts_then(exercise)["bests"].get(exercise, ()))
        m.went[m.lift(exercise)] = Went("", _end(m, now, exercise), on, now["measure"], float(now["value"]), best)
    if moved["change"] is None:
        return ""
    quantity = MEASURE_QUANTITY[moved["measure"]]
    change = m.change(m.apart(moved["now"]["value"], moved["then"]["value"], quantity), quantity)
    if moved["measure"] == "least_help" and change != "no change":
        change += " of help"
    first, last = spans[0]
    since = next((on for on, _, some in sets if first <= on <= last and lifts._top(kind, some) == moved["then"]), first)
    name = m.lift(exercise)
    m.went[name] = m.went[name]._replace(text=_upper(f"{change} since {m.on(since)}"))
    # The best of some weeks beside the best of some before, and named as that: the change of its line goes first (_opened).
    return f"{m.called(exercise)}: its best {'has not changed' if change == 'no change' else f'is {change}'} since {m.on(since)}. "


# How progress.moves begins a lift's change over a period of so many days: the same two stretches as metrics.windows.
_CHANGE_OVER = {metrics.TWELVE_WEEKS_DAYS: "Over 12 weeks: ", metrics.A_YEAR_DAYS: "Over a year: "}


def _pace_of(m: _Moment, exercise: str, *, whole: bool, opened: str | None = None) -> list[str]:
    """What an assistant has of how a lift goes, beside how it moved over the period: each of its measures' pace, and its change
    over 12 weeks and over a year, up to the period's last day. whole: with the weeks the pace is over, for a lift by itself.
    opened: the quantity whose change over this very period the answer has begun with (_lift_went): it is not said again."""
    held = progress.moves(exercise, m.lifts_then(exercise), m.last, m.units)
    over = f" over {metrics.PROJECTION_DAYS // 7} weeks."
    out = []
    quantities = {measure: quantity for measure, _, quantity, _ in progress.MEASURES}
    for one in held:
        told = _CHANGE_OVER.get(m.days) if opened == quantities[one.measure] else None
        said = [one.trend if whole or not one.trend else f"{one.trend.removesuffix(over)}.",
                *(change for change in one.changes if not (told and change.startswith(told)))]
        text = " ".join(filter(None, said))
        out += [f"{one.best.partition(':')[0]}: {text}" if len(held) > 1 and text else text]
    return [text for text in out if text]


def _record_words(m: _Moment, exercise: str) -> str:
    """The best set of a lift, "" for one with nothing to go by."""
    history = m.lifts_then(exercise)
    record = lifts.records(history["sessions"]).get(exercise) or next(
        (history[kind][exercise] for kind in ("best_set", "reps_only") if exercise in history[kind]), None)
    if not record:
        return ""
    record = {"weight_kg": None, "time_s": None, "distance_m": None, **record}
    when = f"by {m.on(m.last)}" if m.past else "ever"
    return (f"Best set {when}: {lifts.record_words(exercise, record, m.units)} on "
            f"{m.on(m.counts_for(record['date']))}.")


def _bests(m: _Moment, want: Want) -> list[Read]:
    """Each day of the period a lift was better than on every day before it, with what it beat, the latest first. Of every lift,
    where the best of each stands and its latest."""
    name = pieces.link_name(want)
    names = [m.exercise(pieces.link_name(replace(want, by=None)))] if want.name == "lift" else sorted(m.history.sets)
    title = f"{m.said(pieces.link_name(replace(want, by=None))) if want.name == 'lift' else 'Every lift'}, new bests"
    if not any(x in m.lifts_ever(x).sets for x in names):
        return [_empty(m, name, said=title) if want.name == "lift" else
                _read(m, name, (pieces.NOTHING,), state="empty", said=title)]

    def said(on: date, new: list[dict]) -> str:
        return f"{formatting.day(on, m.today)}: {', and '.join(lifts.best_phrase(b, m.units) for b in new)}"
    says, rows, days_ = [], [], set()
    for exercise in names:
        history = m.lifts_then(exercise)
        new: dict[date, list[dict]] = {}
        for best in reversed(history["bests"].get(exercise, [])):
            if m.start <= (on := m.counts_for(best["date"])) <= m.last:
                new.setdefault(on, []).append(best)
        best = [one.best for one in progress.moves(exercise, history, m.last, m.units)] or [_record_words(m, exercise)]
        days_ |= new.keys()
        if want.name == "lift":
            says, rows = [*best], [said(on, some) for on, some in new.items()]
        elif any(best):
            rows.append(f"{m.called(exercise)}: {' '.join(best)}" + (
                f" New bests on {_count(len(new), 'days')}, the latest {said(*next(iter(new.items())))}." if new else ""))
    first = f", the latest first{f', {ROWS} of them here' if len(rows) > ROWS else ''}" if says and len(rows) > 1 else ""
    counted = f"{title}: {f'on {_count(len(days_), "days")}' if days_ else 'none'} {m.within}{first}."
    return [_read(m, name, (*says, counted) if says else (counted,), said=title, entries=[_entry(text) for text in rows[:ROWS]])]


def _last_sets(m: _Moment, exercise: str) -> list[tuple]:
    """The last sessions of a lift up to the period's last day, the latest first: (day, the session, its rows of that lift)."""
    out = []
    for t in reversed([t for t in m.lifts_then(exercise)["sessions"] if m.counts_for(t.date) <= m.last]):
        if rows := sorted((x for x in t.sets if x.exercise.name == exercise), key=lambda x: x.id):
            out.append((m.counts_for(t.date), t, rows))
        if len(out) == SESSIONS:
            break
    return out


def _lift(m: _Moment, name: str) -> Read:
    """A lift by itself: how it moved, its best set, its line, its last sessions and the areas it works."""
    exercise = m.exercise(name)
    history = m.lifts_then(exercise)
    rows = [r for r in history.sets.get(exercise, ()) if r[0] <= m.last]
    if not rows:
        ever = m.lifts_ever(exercise).sets.get(exercise)
        return _read(m, name, (f"{m.said(name)}: none by {m.on(m.last)}.",)) if ever else _empty(m, name)
    moved, spans = _lift_alone(m, exercise)
    went = _lift_went(m, exercise, moved, spans)
    says = [went + _lift_sentence(m, exercise, moved)]
    says += [] if m.page else _pace_of(m, exercise, whole=True, opened=MEASURE_QUANTITY[moved["measure"]] if went else None)
    says += filter(None, [_record_words(m, exercise)])
    held = m.lifted(exercise)
    if held["days"] and held["others"]:
        says.append(f"The line is its {MEASURE_WORDS[held['measure']]}, which {_count(held['others'], 'days')} of it "
                    f"{'has' if held['others'] == 1 else 'have'} no figure for.")
    works = {}
    for weight, muscle in sorted(((w, x) for x, w in _muscle_weights(exercise)), reverse=True):
        works.setdefault(next(a for a, muscles in exercises.AREAS.items() if muscle in muscles), weight)
    if works:
        half = [a for a, w in works.items() if w < 1]
        says.append(f"It counts for {formatting.joined([a for a in works if a not in half]) or 'no area in full'}"
                    + (f", and at half for {formatting.joined(half)}." if half else "."))
    entries = []
    for on, t, sets in _last_sets(m, exercise):
        done = [(x.weight_kg, x.reps, x.time_s, x.distance_m, lifts.only_part(details.load(x.details))) for x in sets]
        entries.append(_entry(f"{formatting.day(on, m.today)}: {_set_words(m, exercise, done)}", "lift_session",
                              {"id": t.id, "revision": getattr(t, "revision", None), "date": on.isoformat()}))
    return _read(m, name, says, entries=entries, **m.lift_line(exercise))


def _muscle_weights(exercise: str) -> list[tuple[str, float]]:
    return list(rules.works(exercise).muscles.items())


# ------------------------------------------------ a goal

def _goal(m: _Moment, name: str, *, line: str = "whole", beside: bool = False) -> list[Read]:
    """One goal. line: whole for its own line and the plan, plan for the plan alone (beside the line of what it is about),
    none for its sentence. beside: it stands beside what was asked for, so it goes by review.beside."""
    which = name.partition(":")[2]
    g = next((g for g in m.goal_numbers if str(g["goal_id"]) == which), None)
    if g is None:
        return [_closed_goal(m, name, beside)]
    if beside:
        g = review.beside(m.wants, g, m.units) or g
    about = _about(m, g)
    quantity = goals.goal_quantity(g["kind"], g["unit"])
    says = [f"{review.called(g, m.today)}."]
    if g["status"] == "reached":
        says.append(f"Reached by {m.on(m.last)}." if m.past else "Reached.")
    elif g["latest"] is not None and g["should_be_today"] is not None:  # a grade has no distance left: its line says it
        left = goals.apart(g["target_value"], g["latest"])
        says.append(f"{goals.figure(left, quantity, units=m.units)} left, from "
                    f"{goals.stands_figure(g['latest'], quantity, units=m.units)} {f'on {m.on(m.last)}' if m.past else 'now'}.")
    m.went[name] = _goal_went(m, g, quantity)
    if g["projected_note"]:  # when it may be reached, or the session that reached it: of the period's last day, as all here is
        says.append(g["projected_note"])
    where, told = f"Where it stood on {m.on(m.last)}" if m.past else "Where it stands", goals.told(g["status"])
    aside = ()
    if m.page or beside:
        says += filter(None, (g["plan_line"] or told and f"{where}: {told}.",))
    else:  # by itself, or among the goals, an assistant has the pace too, and what changes it
        pace = ", ".join(filter(None, (told, goals.pace_words(g, m.last, m.units))))
        says += filter(None, (g["plan_line"], pace and f"{where}: {pace}."))
        aside = goals.start_words(g, m.today, m.units), goals.to_change(g)

    def points(rows, quantity):
        out = []
        for row in rows:
            day = date.fromisoformat(str(row["date"])[:10])
            value = row["value"]
            out.append((day, goals.plotted(value, quantity, m.units), goals.figure(value, quantity, units=m.units)))
        return tuple(out)
    series = []
    if line == "whole" and (g["should_be_today"] is not None or g["path"]["actual"]):
        actual = [p for p in points(g["path"]["actual"], goals.AS_LOGGED.get(quantity, quantity)) if m.start <= p[0] <= m.last]
        series.append(("", m.stood(name, actual, map(date.fromisoformat, g["path"]["breaks"]))))
    if line != "none" and g["should_be_today"] is not None:
        series.append(("plan", points(_plan(m, g), quantity)))
    return [_read(m, name, says, series=tuple(series) or None, said=m.said(about) if about else g["label"], of=about, aside=aside)]


def _goal_went(m: _Moment, g: dict, quantity: str) -> Went:
    """Where a goal stands, for a card: to is its figure now, text "1.6 kg to go. On track.", and about the goal with its day."""
    about, now = f"{g['label']}{by_day(g, m.today)}", g["latest"]
    if now is None:
        return Went("Nothing logged yet.", "", about=about, goal=g)
    says = []
    if g["status"] == "reached":
        says.append("Reached.")
    elif isinstance(now, int | float | Decimal) and isinstance(g["target_value"], int | float | Decimal) and goals.KINDS[g["kind"]].amount:
        says.append(f"{glance.left(g, m.units)}.")
    if g["status"] != "reached" and g.get("target_date") and (told := goals.told(g["status"])):
        says.append(f"{_upper(told)}.")
    return Went(" ".join(says), goals.stands_figure(now, quantity, units=m.units), about=about, goal=g)


def _plan(m: _Moment, g: dict) -> list[dict]:
    """The plan line where it crosses the period: metrics.goal_path's own figure on the first and the last day."""
    start, target = date.fromisoformat(g["start_date"]), date.fromisoformat(g["target_date"])
    quantity = goals.goal_quantity(g["kind"], g["unit"])
    ends = dict.fromkeys((max(start, m.start), min(max(target, m.start), m.last)))
    return [{"date": day.isoformat(), "value": metrics.goal_path(start, g["start_value"], target, g["target_value"], [], day,
                                                                 g["direction"] == "down", quantity)["should_be_today"]}
            for day in ends if start <= day <= m.last]


def _about(m: _Moment, g: dict) -> str | None:
    """The link name of what a goal is about."""
    if g.get("exercise"):
        return m.link(g["exercise"])
    if g["kind"] == "measurement":
        return rules.link_name(g["measurement_kind"])
    return goals.KINDS[g["kind"]].of


def _closed_goal(m: _Moment, name: str, beside: bool = False) -> Read:
    g = next((g for g in m.closed_goals if str(g["goal_id"]) == name.partition(":")[2]), None)
    if g is None and (kept := next((n for n in m.limits if str(n["goal_id"]) == name.partition(":")[2]), None)):
        m.went[name] = Went(kept["line"], "", about=kept["label"])
        more = () if m.page or beside else (goals.start_words(kept, m.today, m.units), goals.to_change(kept))
        return _read(m, name, (kept["line"],), said=kept["label"], aside=more)
    if g is None and m.unsaid and name.partition(":")[2] in goals.ids(m.s, m.user):
        return _read(m, name, ("Nothing to say about this goal.",), state="empty", said="A goal")
    if g is None and m.past and name.partition(":")[2] in goals.ids(m.s, m.user):
        return _read(m, name, (f"This goal was set after {m.on(m.last)}.",), said="A goal")
    if g is None:
        return _read(m, name, ("This goal is not in the record.",), state="empty", said="A goal")
    return _read(m, name, (_closed_words(m, g),), said=g["label"])


def _closed_words(m: _Moment, g: dict) -> str:
    on = f" on {formatting.day(g['closed_on'], m.today)}" if g.get("closed_on") else (
        f" on {formatting.day_utc(g['closed_at'], m.user.time_zone, m.today)}" if g.get("closed_at") else "")
    if m.page:
        return f"{g['label']}: {g['status']}{on}."
    by = f" by {formatting.day(g['target_date'], m.today)}" if g.get("target_date") else ""
    return " ".join(filter(None, (f"{g['label']}{by}: {g['status']}{on}.", goals.to_change(g))))


def _same_scale(m: _Moment, g: dict) -> bool:
    """Whether a goal's figures and the line of what it is about are in one measure, so one strip can hold both. A time
    over a distance is not minutes in all, and an estimated max is not a heaviest set."""
    if not goals.KINDS[g["kind"]].on_line:
        return False
    return g["kind"] != "lift" or m.lifted(g["exercise"])["estimated"]


def _beside(m: _Moment, name: str, reads: Callable[[], list[Read]]) -> list[Read]:
    """The Reads of another thing that stands beside or inside what was asked: when they fail, that thing alone has."""
    try:
        with m.s.begin_nested():
            return reads()
    except Exception as error:  # noqa: BLE001 - as _gather
        return _failed(m, name, error)


def _goals_about(m: _Moment, name: str) -> list[Read]:
    """The open goals about a thing asked for by itself, their plan on its line where one strip can hold both. Nothing is
    read for a thing no goal is ever about."""
    if name.partition(":")[0] not in {*goals.KIND_OF, *(row.of for row in goals.KINDS.values())}:
        return []
    return _beside(m, "goals", lambda: [
        r for g in (*m.goal_numbers, *m.limits) if _about(m, g) == name and review.beside(m.wants, g, m.units)
        for r in _goal(m, f"goal:{g['goal_id']}", beside=True,
                       line="plan" if g.get("target_value") is not None and _same_scale(m, g) else "none")])


def _goal_first(m: _Moment, name: str) -> list[Read]:
    """A goal by itself: what is left, then the thing it is about, on one chart."""
    g = next((g for g in m.goal_numbers if str(g["goal_id"]) == name.partition(":")[2]), None)
    about = _about(m, g) if g else None
    if about is None:
        return _goal(m, name)
    thing = _over_time(m, about)
    if thing.series and _same_scale(m, g):
        return [*_goal(m, name, line="plan"), thing]
    return [*_goal(m, name), replace(thing, series=None)]


# ------------------------------------------------ the body

def _in_none(m: _Moment, text: str, one: bool, lift: str) -> str:
    """What a lift with no muscle listed has, said where it is in no sum. text: how much, one: whether that is one of it."""
    whose = "an exercise of your own" if lift in m.own.rows else "a lift"
    return f"{text} of {m.called(lift)}, {whose}, {'has no muscle listed, so it is' if one else 'have no muscle listed, so they are'} in none."


def _by_a_guess(m: _Moment, lifts: Iterable[str]) -> tuple[str, ...]:
    """Of the lifts in a sum by muscle, those that stand there by an estimate, in 1 sentence: their sets are what the person did."""
    names = [m.called(x) for x in dict.fromkeys(lifts) if rules.works(x).estimated]
    return (f"Which muscles {formatting.joined(names)} {'works' if len(names) == 1 else 'work'} is estimated by your AI.",) if names else ()


def _beside_muscles(m: _Moment) -> tuple[str, ...]:
    """What the sets by muscle of the period do not say of themselves: those in none, and which stand there by an estimate."""
    held = m.areas()
    return (*(_in_none(m, _sets_text(m, x["sets"]), x["sets"] == 1, x["name"]) for x in held["no_muscle"]),
            *_by_a_guess(m, held["done"]))


def _figure(m: _Moment, muscles: dict, name: str = "muscles", of: str | None = None, more: tuple[str, ...] = ()) -> Read:
    """Sets by muscle, on the figure: get_data's own numbers. more: what they leave out, in sentences."""
    steps = shades(max(muscles.values(), default=0))
    groups = [{"key": x, "muscle": x, "said": x.capitalize(), "value": n, "unit": "sets",
               "text": f"{x} {m.number(n, 'count_avg')}" if n else x,
               "area": next(a for a, held in exercises.AREAS.items() if x in held),
               "step": next((at for at, (_, hi) in enumerate(steps, 1) if n <= hi), 0) if n else 0}
              for x, n in sorted(muscles.items(), key=lambda row: (-row[1], row[0]))]
    says = (review.sets_by_muscle(m.dates, muscles) if any(muscles.values())
            else f"No sets {'for any muscle ' if more else ''}{m.within}.", *more)
    return _read(m, name, says, groups=groups, said="Muscles", of=of)


def _muscles(m: _Moment, *, alone: bool) -> Read:
    """alone: with what no muscle holds, which the body's page says among its own notes."""
    muscles = m.areas()["muscles"]
    if not m.whole_history["sessions"]:
        return _empty(m, "muscles")
    return _figure(m, muscles, more=_beside_muscles(m) if alone else ())


def _sets_text(m: _Moment, n) -> str:
    return _noun(m.number(n, "count_avg"), "sets")


def _sets_by_lift(m: _Moment) -> tuple[dict, int]:
    """({a lift done in the period: its sets, by what each counts for}, the warm-ups left out)."""
    n, warm = {}, 0
    for row in areas.sets(m.s, m.user, m.first, m.last, today=m.today):
        n[row["exercise"]] = n.get(row["exercise"], 0) + row["share"]
        warm += not row["share"]
    return n, warm


def _no_warm_ups(warm: int) -> str:
    return f"{_count(warm, 'warm-ups')} left out. " if warm else ""


def _tape_kinds(m: _Moment, row: dict) -> list[dict]:
    """The tapes of an area's row that have ever been measured by the period's end, without one the ask leaves out."""
    return [t for t in row["tape"] if (t["points"] or t["before"]) and not m.left_out(rules.link_name(t["kind"]))]


def _area_words(m: _Moment, row: dict, *, whole: bool) -> str:
    """'Chest: 96 sets. 102 cm on 20 Dec, up 1 cm since 2 Oct. Bench Press, estimated max from 88 kg to 92 kg. 2 more lifts.'
    whole: the area by itself, with its last day and no lifts, which have sentences of their own there."""
    name, tapes = row["area"], _tape_kinds(m, row)
    n = _sets_text(m, row["sets"]) if row["sets"] else "no sets"
    if whole:
        n += f" {m.within}" + (f", the last on {formatting.day(row['last_trained'], m.today)}" if row["last_trained"] else "")
    parts = [f"{name.capitalize()}: {n}."]
    alone = len(row["tape"]) == 1 and exercises.TAPE[row["tape"][0]["kind"]] == name
    parts += [("" if alone else f"{rules.KIND_WORDS[t['kind']]} ") + _tape_words(m, t["kind"], t) for t in tapes]
    if alone and tapes and not tapes[0]["points"]:
        parts[-1] = "Tape: " + parts[-1]
    if not whole:
        lifted = [x for x in row["lifts"] if not m.left_out(m.lift(x["name"]))]
        shown = lifted[:SHOWN]
        parts += [f"{m.called(x['name'])}, {_moved_words(m, x['name'], x['moved'])}." for x in shown]
        more = len(lifted) - len(shown)
        parts += [f"{_count(more, 'more lifts')}."] if more else []
    elif row["half"]:
        parts.append(f"Counted at half: {', '.join(m.called(x['name']) for x in row['half'])}.")
    return " ".join(parts)


def _body_lead(m: _Moment) -> tuple[str, ...]:
    """The tapes that changed, waist first, 2 at most; then the weight; then the areas with the most sets, 2 at most."""
    held = m.areas()["areas"]
    tapes = {t["kind"]: t for a in held for t in a["tape"]}
    quantity = "cm"
    changed = [k for k in exercises.TAPE if not m.left_out(rules.link_name(k)) and tapes[k]["change"]
               and not formatting.is_zero(tapes[k]["change"], quantity)]
    says = [f"{rules.KIND_WORDS[k]} {_tape_words(m, k, tapes[k])}" for k in changed[:2]]
    says += [_weight_words(m)] if not m.left_out("weight") and any(d <= m.last for d in m.every("weight")) else []
    most = sorted((a for a in held if a["sets"] and not m.left_out(f"area:{a['area']}")), key=lambda a: -a["sets"])[:2]
    if most:
        says.append(f"{formatting.joined([a['area'] for a in most]).capitalize()} had the most sets, "
                    f"{formatting.joined([m.number(a['sets'], 'count_avg') for a in most])}.")
    return (" ".join(says),) if says else ()


def _set_notes(m: _Moment, *, body_page: bool) -> tuple[str, ...]:
    """What makes the sets of the areas a whole: those with none, that one set can count twice, those in no area, and which
    days a lift's figures are of."""
    held = m.areas()
    done, says = [a for a in held["areas"] if a["sets"]], []
    if body_page and done:
        none = [a["area"] for a in held["areas"] if not a["sets"] and a["area"] != "neck"]
        says.append((f"No sets logged for {formatting.joined(none)}. " if none else "") + "One set can count for more than one of these.")
    says += [*_beside_muscles(m), *filter(None, [_no_warm_ups(held["warm_ups"]).strip()])]
    if any(x["moved"]["now"] and x["moved"]["then"] for a in done for x in a["lifts"]):
        says.append(_windows_words(m))
    return tuple(says)


def _area(m: _Moment, name: str) -> list[Read]:
    """One area by itself: its tape and sets, the figure, then one time line with the tape, the sets and each lift."""
    [row] = m.areas(name.partition(":")[2])["areas"]
    every = {x for x in m.whole_history["logged"]
             if any(muscle in areas.muscles_of(row["area"]) for muscle, _ in _muscle_weights(x))}
    tapes = _tape_kinds(m, row)
    if not every and not tapes:
        return [_empty(m, name)]
    out = [_read(m, name, (_area_words(m, row, whole=True),))]
    if every:
        out.append(_figure(m, m.areas()["muscles"], f"muscles:{name}", of=name, more=_beside_muscles(m)))
    for tape in tapes:
        word = rules.link_name(tape["kind"])
        out.append(_read(m, word, series=m.line(word), of=name))
    muscles = areas.muscles_of(row["area"])
    by_day: dict[date, Fraction] = {}
    for x in areas.sets(m.s, m.user, m.first, m.last, today=m.today):
        n = areas.counted(x, muscles)
        if n:
            by_day[x["day"]] = by_day.get(x["day"], Fraction(0)) + n
    if by_day:
        def say(value):
            return formatting.shown_number(float(value), "count_avg"), _sets_text(m, value)
        unit, size = pieces.grain(m.days)
        weeks = 0 if m.days < WEEKS_FROM else {"day": 1, "week": size}.get(unit, Fraction(size * 365, 84))
        points = m.marks(f"sets:{name}", dict(sorted(by_day.items())), say, total=True)
        out.append(_read(m, f"sets:{name}", series=(("", points),), said="Sets", of=name, small=float(chance.SMALL_SETS * weeks)))
    moved = [_read(m, m.lift(x["name"]), (_lift_sentence(m, x["name"]),), said=m.called(x["name"]), of=name,
                   **m.lift_line(x["name"])) for x in row["lifts"]]
    if any(x["moved"]["now"] and x["moved"]["then"] for x in row["lifts"]):
        out[0] = replace(out[0], says=(*out[0].says, _windows_words(m)))
    return out + moved


# ------------------------------------------------ a day

def _entry(text: str, kind: str | None = None, row: dict | None = None, heading: str | None = None) -> dict:
    """A line of a day, with what an edit takes. An entry's own note goes with it, apart from Spotter's words. text "": the
    line is the note of a whole workout."""
    row = row or {}
    return {"text": text, "note": row.get("notes") or None, "heading": heading, "date": row.get("date"), "kind": kind,
            "id": row.get("id"), "revision": row.get("revision"), "source": row.get("source")}


def noted(text: str, note: str | None) -> str:
    """An entry's words and its note as they are printed."""
    return text if not note else f"{text}. Note: {note}" if text else f"Workout note: {note}"


def _food_line(m: _Moment, e: dict) -> str:
    amount = _noun(formatting.show(e["servings"], "servings"), "servings") if e["servings"] is not None else (
        m.number(e["grams"], "grams") if e["grams"] is not None else e["portion"])
    guess = " estimated" if e["macros_estimated"] else ""
    macros = [f"{word} {m.number(e[key], 'grams')}{guess}" for key, word in
              (("protein_g", "protein"), ("carbs_g", "carbs"), ("fat_g", "fat")) if e[key] is not None]
    kcal = m.number(e["kcal"], "kcal") + (" estimated" if e["estimated"] else "")
    return ", ".join(str(x) for x in (e["saved_food_name"] or e["description"], amount, kcal, *macros) if x)


def _day_food(m: _Moment, on: date, block: dict, name: str) -> tuple:
    held, meals = block["food"], block["food"]["meals"]
    entries = [_entry(_food_line(m, e), "food_entry", e, meal.capitalize()) for meal, rows in meals.items() for e in rows]
    if on in m.eaten.nothing:
        return [f"{m.said(name)}: {m.shown(name, 0)}, as nothing was eaten."], []
    if m.eaten.left.get(on) == day_rules.NONE_LOGGED:
        return [f"{m.said(name)}: not known, as all of it was said to be logged and none is."], []
    if not entries:
        return None, None
    so_far = m.so_far(name, on)
    if name != "food":
        macro = (held.get("macros") or {}).get(name)
        if not macro or macro["g"] is None:
            return None, None
        left = macro["left_g"]
        return [f"{m.said(name)}: {m.number(macro['g'], 'grams')}{so_far}" + (
            "" if left is None else ", target reached" if reached(macro, name) else
            f", {m.number(abs(left), 'grams')} {'left' if left >= 0 else 'over'}") + "."], None
    says = [f"Food: {m.number(held['total_kcal'], 'kcal')}{so_far}" + (
        f", target {m.number(held['target_kcal'], 'kcal')}" if held["target_kcal"] is not None else "") + "."]
    return says, entries


def _day_workouts(m: _Moment, on: date, block: dict, exercise: str | None = None) -> tuple:
    entries = []
    for t in block["sessions"]:
        by_lift: dict[str, list] = {}
        for x in t["sets"]:
            by_lift.setdefault(x["exercise"], []).append(
                (x["weight_kg"], x["reps"], x["time_s"], x["distance_m"], lifts.only_part(x.get("details"))))
        rows = [x for x in by_lift if exercise in (None, x)]
        for x in rows:
            best = [b["text"].removeprefix(f"{x} ").rstrip(".") for b in t["new_bests"] if b["exercise"] == x]
            entries.append(_entry(_set_words(m, x, by_lift[x]) + (f". New best: {', and '.join(best)}" if best else ""),
                                  "lift_session", {k: t.get(k) for k in ("id", "revision", "date")}, m.called(x)))
        if rows and t.get("notes"):
            entries.append(_entry("", "lift_session", {k: t.get(k) for k in ("id", "revision", "date", "notes")}))
        elif not t["sets"] and exercise is None:
            entries.append(_entry("A workout with no sets", "lift_session", t))
    if exercise is None and on in days.unsure(m.trained):
        return [f"Workouts: 1 with no details on {formatting.day(on, m.today)}."], entries
    return ([], entries) if entries else (None, None)


def cardio_words(m: _Moment, minutes, km) -> list[str]:
    """How long and how far a cardio entry was, with its pace."""
    if not km:
        return [formatting.show(minutes, "session_time")]
    pace = formatting.show(minutes / km, "pace", units=m.units)
    return [formatting.show(minutes, "session_time"), m.number(km, "km"),
            f"pace {pace} per {formatting.unit_word('distance', m.units)}"]


def _day_cardio(m: _Moment, on: date, block: dict, wanted: frozenset | None = None, energy: bool = True) -> tuple:
    """energy: whether what each took is said."""
    entries = []
    for c in block["cardio"]:
        if wanted is not None and c["exercise"] not in wanted:
            continue
        parts = cardio_words(m, c["minutes"], c["distance_km"])
        if c["estimate"] and energy:
            parts.append(f"about {m.number(c['estimate']['kcal'], 'kcal')} estimated")
        if c["machine_kcal"] is not None and energy:
            parts.append(f"the machine said {m.number(c['machine_kcal'], 'kcal')}")
        entries.append(_entry(", ".join(parts), "cardio_entry", {**c, "source": MET if c["estimate"] else None},
                              m.called(c["exercise"])))
    return ([], entries) if entries else (None, None)


def _day_climbs(m: _Moment, on: date, block: dict) -> tuple:
    entries = [_entry(", ".join([c["grade"], context_activity.done_words(c), *context_activity.tries_words(c["attempts"])]),
                      "climb", c, "Climbs") for c in block.get("climbs", ()) if m.ask.scale in (None, c["scale"])]
    return ([], entries) if entries else (None, None)


def _day_weight(m: _Moment, on: date, block: dict) -> tuple:
    rows = block.get("readings") or ([block["weigh_in"]] if block["weigh_in"] else [])
    if not rows:
        return None, None
    says = [f"Weight: {m.number(rows[-1]['kg'], 'weigh_in')}, the last of {len(rows)} weigh-ins."] if len(rows) > 1 else []
    return says, [_entry(m.number(r["kg"], "weigh_in"), "bodyweight", r, "Weight") for r in rows]


def _day_measure(m: _Moment, on: date, block: dict, kind: str) -> tuple:
    row = next((x for x in block["measurements"] if x["kind"] == kind), None)
    if row is None:
        return None, None
    quantity = rules.UNIT_QUANTITIES[rules.MEASUREMENTS[kind][0]]
    events, so_far = row.get("events") or [], m.so_far(rules.link_name(kind), on)
    if len(events) > 1:
        total = f"{rules.KIND_WORDS[kind]}: {m.number(row['value'], quantity)}{so_far or ' in all'}."
        return [total], [_entry(m.number(e["value"], quantity), "measurement", e, rules.KIND_WORDS[kind]) for e in events]
    return [], [_entry(m.number(row["value"], quantity) + so_far, "measurement", events[0] if events else row,
                       rules.KIND_WORDS[kind])]


_KINDS = {rules.link_name(kind): kind for kind in rules.MEASUREMENTS}
# What a finished day holds, in its order.
DAY = ("food", "workouts", "cardio", "climbs", "weight", *_KINDS)


def _on_day(m: _Moment, name: str, on: date, *, named: bool, first: date | None = None, last: date | None = None) -> Read | None:
    """A thing on one day, or None when that day has none and it was not asked for by name. first, last: the days read
    together."""
    thing, _, which = name.partition(":")
    how = {"workouts": _day_workouts, "cardio": _day_cardio, "climbs": _day_climbs, "weight": _day_weight}
    block = m.block(on, first, last)
    if thing in pieces.FOOD_NAMES:
        says, entries = _day_food(m, on, block, thing)
    elif thing in _KINDS:
        says, entries = _day_measure(m, on, block, _KINDS[thing])
    elif thing == "lift":
        says, entries = _day_workouts(m, on, block, m.exercise(name) or "")
    elif thing == "activity":
        says, entries = _day_cardio(m, on, block, compare.names(which))
    elif thing in happened.THINGS:
        says, entries = happened.on_a_day(m, name, on)
    else:
        says, entries = how[thing](m, on, block)
    dated_name = f"{name}:{on.isoformat()}"
    if says is not None:
        return _read(m, dated_name, says, entries=entries, said=m.said(name))
    if thing == "food" and on == m.today and any(on - timedelta(days=FOOD_BEFORE) <= d < on for d in m.every("food")):
        return _read(m, dated_name, (pieces.piece("food").empty,), said=m.said(name))
    if not named:
        return None
    if on in compare.unsure(name, m.trained, m.s, m.user, today=m.today):
        m.told_of.add(on)
        known = f"not known on {formatting.day(on, m.today)}, a day of training said with no details."
    elif compare.days_of(m.s, m.user, name, None, m.today, today=m.today):
        known = f"none on {formatting.day(on, m.today)}."
    else:
        return _empty(m, dated_name, said=m.said(name))
    return _read(m, dated_name, (f"{m.said(name)}: {known}", *_holds_words(m, name, on, on)), said=m.said(name))


def _day_lead(m: _Moment, on: date) -> tuple[str, ...]:
    """The day in a sentence or two: '1,840 kcal so far, 360 kcal left. Bench Press done: 2 of 3 workouts this week.'"""
    says, food, sessions = [], m.block(on)["food"], m.block(on)["sessions"]
    if any(food["meals"].values()) and not m.left_out("food"):
        left = food["remaining_kcal"]
        says.append(m.number(food["total_kcal"], "kcal") + m.so_far("food", on) + (
            ", target reached" if reached(food, "food") else f", {m.number(left, 'kcal_left')}" if left is not None else "") + ".")
    done = list(dict.fromkeys(m.called(x["exercise"]) for t in sessions for x in t["sets"]))
    if sessions and not m.left_out("workouts"):
        names = [*done[:SHOWN], *([f"{len(done) - SHOWN} more"] if len(done) > SHOWN else [])]
        text = f"{formatting.joined(names)} done" if names else "A workout done"
        week = m.known("workout_week", None) if on == m.today else None
        if week:
            n, of = formatting.show(week[0], "count"), formatting.show(week[1], "count") if week[1] else ""
            text += f": {f'{n} of {of}' if of else n} {_word(of or n, 'workouts')} this week"
        says.append(text + ".")
    return (" ".join(says),) if says else ()


def _days_lead(m: _Moment, first: date, last: date) -> tuple[str, ...]:
    """Several days in one sentence."""
    def held(name):
        return {} if m.left_out(name) else compare.daily(m.s, m.user, name, first, last, today=m.today)
    eaten, done, moved = held("food"), held("workouts"), held("cardio")
    parts = [_count(sum(done.values()), "workouts")] if done else []
    parts += [m.shown("cardio", sum(moved.values())) + " of cardio"] if moved else []
    whole, left = m.eaten.split(eaten)
    without = days.without({day: m.eaten.left[day] for day in left})
    if whole:
        average = sum(map(Fraction, whole.values()), Fraction(0)) / len(whole)
        parts.append(f"{m.number(average, 'kcal')} a day on {_count(len(whole), 'days')} with food" + (
            f", without {without}" if without else ""))
    elif [m.eaten.left[day] for day in left] == [day_rules.NOT_OVER]:
        parts.append(f"{m.number(left[m.today], 'kcal')} of food today so far")
    elif left:
        parts.append(f"food on {without}")
    return (f"{formatting.days(first, last, m.today)}: {formatting.joined(parts)}.",) if parts else ()


# ------------------------------------------------ private notes

def _notes(m: _Moment, on: date | None, page: bool) -> list[Read]:
    """The person's own on their page, whatever they chose about sharing, and on a card in a chat only while they share them,
    else no part of it; to an assistant one line, the same always, with nothing read. memory's own gate says who may see one."""
    from app.services import memory
    name = "notes" if on is None else f"notes:{on.isoformat()}"
    if not page:
        return [_read(m, name, (NOTES_LINE,), said="Notes")]
    closed = memory.gate(m.s, m.user.id, "read", m.by) is not None
    if closed and m.by == "claude":
        return []
    held = None if closed else memory.own_notes(m.user.id, today=m.today, session=m.s)
    rows = [] if held is None else held["active"] if on is None else [
        n for part in ("active", "history") for n in held[part] if on.isoformat() in (n["for_date"], n["effective_on"])]
    if not rows:
        return [_read(m, name, (pieces.piece("notes").empty,), state="empty", said="Notes")]
    return [_read(m, name, entries=[{"text": n["text"], "heading": None, "date": n["for_date"] or n["effective_on"],
                                     "kind": "note", "id": n["id"], "revision": n["revision"]} for n in rows], said="Notes")]


# ------------------------------------------------ what the person said of a day

def _days_said(m: _Moment, on: date | None) -> Read:
    """What kind of day each was, as the person said it, over the period or of one day: how many of each, of how many days
    nothing was said, and the days, the latest first. The kinds and their words are app/shapes.py's."""
    name, called = "days-said" + (f":{on.isoformat()}" if on else ""), "Kind of day"
    every = [(m.counts_for(row.on_date), row, clash) for row, clash in day_facts.of_days(
        m.s, m.user.id, rules.EARLIEST, today=m.today)]
    if not every:
        return _empty(m, name, said=called)
    if on is not None:
        lines = [_entry(day_facts.sentence(row, clash), day_facts.KIND, day_facts.view(row))
                 for day, row, clash in every if day == on]
        said = () if lines else (f"Nothing said of {formatting.day(on, m.today)}.",)
        return _read(m, name, said, entries=lines, said=called)
    held = [x for x in every if m.start <= x[0] <= m.last]
    says, told = [], days.said(m.s, m.user.id, m.start, m.last, m.today)
    for kind in dict.fromkeys(row.name for _, row, _ in held):
        words = Counter(shapes.shown(kind, word) for _, word in sorted(told[kind].items()))
        left = m.days - words.total()
        said = getattr(shapes.named(kind), "label", kind)
        says.append(f"{said}, {m.dates}: "
                    + ", ".join(f"{shown} on {_count(n, 'days')}" for shown, n in words.items()) + "."
                    + (f" Nothing said of the other {_count(left, 'days')}." if left else ""))
    lines = [_entry(f"{formatting.day(day, m.today)}: {day_facts.sentence(row, clash)}", day_facts.KIND, day_facts.view(row))
             for day, row, clash in reversed(held)]
    if len(lines) > SAID_MOST:
        says.append(f"The latest {SAID_MOST} are listed, of {formatting.show(len(lines), 'count')}.")
    return _read(m, name, says or (f"{called}: nothing said {m.within}.",), entries=lines[:SAID_MOST], said=called)


# ================================================================ a comparison

# How a day's sleep is counted, said where the days are those a thing was done on: "after 7 hours of sleep" says it already.
FEW = "too few days to average"
NONE_WHOLE = "no day that counts"
NIGHT_BEFORE = "A day's sleep is read as the night before it."
# How the figure is said that a thing may get to, by its unit (pieces.Piece.ahead).
_GETS_TO = {"kg": "weight_kg", "cm": "cm", "min": "goal_time"}


def _by_itself(thing: str) -> bool:
    """Whether a thing's figure says what it is of: 8,000 steps, 3 climbs, and not 150 g."""
    return pieces.unit_of(thing) in (None, thing)


# A limit's two sides, by pieces.WAYS: what stands before and after the figure for the days that keep to it, and the others.
_LIMITS = {"under": (("under", ""), ("", "or more")), "over": (("over", ""), ("", "or less")),
           "from": (("", "or more"), ("under", "")), "upto": (("", "or less"), ("over", ""))}


def _sides(way: str, figure: str, at: str = "") -> tuple[str, str]:
    """A limit's two sides in words: under 80 kg, and 80 kg or more. at: the word before a figure that has none of its own."""
    inside, outside = (" ".join(filter(None, (before or at, figure, after))) for before, after in _LIMITS[way])
    return inside, outside


def _limit_words(m: _Moment, cut: tuple[str, str, str]) -> tuple[str, str, str]:
    """_side_words, for a limit the person named: after under 6 hours of sleep, after 6 hours or more."""
    thing = pieces.NUMBERS.get(cut[0], cut[0])
    said, night, level = m.inside(thing), _day_word(thing), pieces.piece(thing).daily == "level"
    inside, outside = _sides(cut[1], m.shown(thing, Decimal(cut[2])), "at" if level else "")
    if night == "night":
        return f"after {inside} of {said}", f"after {outside}", night
    if level:
        return f"with {said} {inside}", f"with it {outside}", "day"
    named = "" if _by_itself(thing) else f" of {said}"
    return f"with {inside}{named}", f"with {outside}", "day"


def _side_words(m: _Moment, by: str, middle) -> tuple[str, str, str]:
    """(the upper side's words, the lower side's, night or day)."""
    thing = pieces.NUMBERS.get(by, by)
    text, said = m.shown(thing, middle), m.inside(thing)
    if _day_word(thing) == "night":
        return f"after {text} of {said} or more", "after less", "night"
    if pieces.piece(thing).daily == "level":
        return f"with {said} at {text} or more", "with it lower", "day"
    if _by_itself(thing):
        return f"with {text} or more", "with fewer", "day"
    return f"with {text} of {said} or more", "with less", "day"


def _compared(m: _Moment, measure: str, by: str) -> str:
    """The name of a comparison: Bench Press by sleep, Food the day after Bench Press."""
    by, lag = pieces.after(by)
    name = measure.partition(":")[0]
    row, how = pieces.answer(name, by), pieces.grouping(name, by)
    other = pieces.days_against(by)
    if other:
        return f"{m.said(measure)} against {formatting.days(*other, m.today)}"
    if how == "ahead":
        figure, km, day = pieces.ahead_to(name, by)
        if day:
            return f"{m.said(measure)} by {formatting.day(day, m.today)}"
        said = m.number(figure, _GETS_TO[pieces.piece(name).ahead])
        return f"{m.said(measure)} {m.number(km, 'km')} in {said}" if km else f"{m.said(measure)} to {said}"
    if row:
        return row.words.format(m.said(measure))
    cut, group = pieces.limit(by), how == "group"
    if cut:
        inside, _ = _sides(cut[1], m.shown(cut[0], Decimal(cut[2])))
        of = m.inside(pieces.NUMBERS.get(cut[0], cut[0]))
        return f"{m.said(measure)} {lag.words} {of} {inside}"
    return f"{m.said(measure)} {lag.words} " + (
        "new bests" if by == "bests" else by.capitalize() if by in pieces.WEEKDAYS else
        by if group or by in pieces.SIDES else m.inside(by))


def _comparison(m: _Moment, want: Want) -> list[Read]:
    """X by Y with the line of each. A thing done and a number of the day are said both ways round: how much was lifted by the
    night, then, with the line of the nights, how they were by the days it was done. Not when the other way is asked for
    too, since it then has a Read of its own, and not with nothing to compare."""
    how = pieces.grouping(want.name, want.by)
    if how in readers():
        return [_told(read) if "~" in pieces.read_name(read) else read for read in readers()[how](m, want)]
    own = _one_way(m, want)
    if own.state == "empty":
        return [own]
    measure, (by, _) = pieces.link_name(replace(want, by=None)), pieces.after(want.by)
    by = pieces.limit(by)[0] if how == "limit" else by
    halves = [_half(m, measure)] + ([_half(m, pieces.NUMBERS.get(by, by))] if by == "calories" or (
        by not in pieces.SIDES and how in ("number", "days", "limit")) else [])
    other = pieces.other_way(want)
    if other and other not in (replace(w, by=pieces.NUMBERS.get(w.by, w.by)) for w in m.ask.wants) and not m.left_out(
            pieces.link_name(replace(other, by=None))):
        back = _one_way(m, other, told=next((m.dates for text in own.says if m.dates in text), None))
        if back.groups:  # so it has figures in these days, and a half to stand with
            if m.ask.wants[0] == replace(other, by=None):  # that thing opens the page, and this is no part of its opening
                own = replace(own, says=(*own.says, *back.says))
            else:
                halves[1] = replace(halves[1], says=back.says)
    return [own, *(r for r in halves if r is not None)]


@dataclass(frozen=True)
class _Pair:
    """X by Y as it is worked out, once for its sentences, its picture and its claim. held: compare.sides. two: the groups
    set against each other, the second None with one alone. known: whether the days of the second are known to be without
    Y, or are of the other side of a number or a weekday; False when nobody spoke for them. averages: whether there are
    days enough for them. claim: chance.claim, None where nothing can be claimed. small: the least change that matters.
    slight: chance.slight, the small difference there is where nothing is claimed."""
    held: dict
    two: tuple[dict, ...]
    known: bool
    averages: bool
    claim: int | None
    small: Fraction | None
    slight: chance.Slight | None = None


def _pair(m: _Moment, want: Want) -> _Pair:
    name, measure = pieces.link_name(want), pieces.link_name(replace(want, by=None))
    if name in m.pairs:
        return m.pairs[name]
    held = compare.sides(m.s, m.user, measure, want.by, m.start, m.last, today=m.today)  # the days the sentence names
    sides, known, second = {g["key"]: g for g in held["groups"]}, True, None
    if pieces.grouping(want.name, want.by) == "days" and sides:
        known = sides["without"]["days_with"] >= chance.SHOWN or sides["unknown"]["days_with"] < chance.SHOWN
        first, second = sides["with"], sides["without" if known else "unknown"]
    else:
        first, second = [*sides.values(), None, None][:2]
    two = tuple(g for g in (first, second) if g)
    points = [(day, g is first, value) for g in two for day, value in g.get("points", ())]
    small = None
    if points:
        of = m.lifted(m.exercise(measure))["measure"] if want.name == "lift" else None
        small = chance.small(measure, sum(value for _, _, value in points) / len(points), of)
    judged = known and len(two) > 1
    m.pairs[name] = _Pair(held, two, known, bool(two) and all(g["days_with"] >= chance.SHOWN for g in two),
                          chance.claim(points, small) if judged else None, small,
                          chance.slight(points, small) if judged else None)
    return m.pairs[name]


def _judged(m: _Moment, want: Want) -> bool:
    """Whether what can be claimed of two things is said with this way round. It is said once: with the number, by the days
    a thing was done on, unless only the other way has days enough."""
    other = pieces.other_way(want)
    if other is None or m.left_out(pieces.link_name(replace(other, by=None))):
        return True
    ways = sorted((want, other), key=lambda w: pieces.grouping(w.name, w.by) != "days")
    return next((w for w in ways if _pair(m, w).claim is not None), ways[0]) == want


def _small(m: _Moment, slight: chance.Slight, one, other, small, figure: Callable, quantity: str) -> str:
    """That a difference is there and small, and its size, in chance's words. one, other: the two figures that are shown. What
    they are apart is by them as they are said, so that the three agree, and is never more than the least it is under."""
    size = min(abs(m.apart(one, other, quantity)), small) if slight.of == "shown" else slight.size
    return chance.small_words(figure(size) if m.plotted(size, quantity) else None, slight.of)


def _slight_words(m: _Moment, slight: chance.Slight | None, one, other, small, figure: Callable, quantity: str) -> str:
    """What is said of two sides with nothing claimed: that no difference is clear, or that one is there and small (_small),
    with the least that counts. One for every comparison here and of reads_details."""
    if slight is None:
        return f"{chance.NONE}."
    said, least = _small(m, slight, one, other, small, figure, quantity), figure(small)
    alike = said == chance.small_words(least, slight.of)  # the size and the least that counts, the same once rounded
    return f"{said}{f'. It counts when it is over {least}' if alike else f', under the {least} that counts'}. {around.NOT_WHY}"


def _claim_words(m: _Moment, want: Want, pair: _Pair, title: str, head: str, side: str, counts: str = "",
                 slight: str = "") -> str:
    """What the days are enough to say, and the count of them (_counts_words). side: the days of the first group, in words.
    What is no claim stands after the counts, which name the comparison, or after its name. slight: _slight_words'."""
    def none(text: str) -> str:
        return f"{counts} {_upper(text)}" if counts else f"{title}: {text}"
    if not pair.known:
        return none(f"no claim, since a day with none logged can be a day nobody logged. {pieces.after(want.by)[1].settles}")
    if len(pair.two) < 2:
        return counts
    if pair.small is None:
        return none("two averages and no claim, since Spotter has no least difference that matters for this.")
    if pair.claim is None:
        return none(f"too few days to tell. That takes {chance.JUDGED} on each side, in {chance.SPELLS} separate spells.")
    if pair.claim == 0:
        return none(slight)
    return (f"{head} {_verb(want.name, 'tends', 'tend')} to be {'higher' if pair.claim > 0 else 'lower'} on {side}. The record "
            f"does not say why. {counts}").rstrip()


def _counts_words(m: _Moment, by: str, pair: _Pair, title: str, lag: pieces.Lag) -> str:
    """Every day of the period, by what is known of the thing it is compared by."""
    n = {g["key"]: g["days"] for g in pair.held["groups"]}
    whole = _count(sum(n.values()), "days")
    parts = [f"{formatting.show(n['with'], 'count')} with it",
             f"{formatting.show(n['without'], 'count') if n['without'] else 'none'} known to be without"]
    parts += [f"{formatting.show(n['other'], 'count')} with other training"] if n["other"] else []
    unsure, first = pair.held.get("no_details", 0), pair.held.get("first", False)
    if unsure:
        m.told_of |= {day for day in compare.unsure(by, m.trained, m.s, m.user, today=m.today) if m.start <= day <= m.last}
    for count, what in ((unsure, "with training said with no details"), (n["unknown"] - unsure - first, "nobody spoke for"),
                        (first, "with none before it")):
        parts += [f"{formatting.show(int(count), 'count')} {what}"] if count else []
    return f"{title}{lag.by}, of {whole}: {', '.join(parts)}."


def _days_words(m: _Moment, by: str, lag: pieces.Lag) -> dict[str, tuple[str, str]]:
    """The four groups of days with and without a thing, each as what is counted and which of them."""
    what = {"bests": "a new best", "workouts": "a workout", "climbs": "climbs"}.get(by) or m.inside(by)
    tails = {"with": f"with {what}", "without": lag.none, "other": "with other training", "unknown": "with none logged"}
    return {key: ("days", lag.group.format(tail)) for key, tail in tails.items()}


def _said_as(m: _Moment, measure: str, lift: dict | None) -> tuple[str, Callable, str]:
    """How the figures of a comparison's first thing are said: (its name, with what a lift goes by; a figure in words; the
    quantity it is shown at). lift: lifts.by_day's answer, None for anything else."""
    quantity = MEASURE_QUANTITY[lift["measure"]] if lift else compare.quantity(measure, True)
    reps = quantity == "reps"
    quantity = "count_avg" if reps else quantity

    def figure(value, average=True) -> str:
        if lift:
            return _noun(m.number(value, quantity), "reps") if reps else m.number(value, quantity)
        return m.shown(measure, value, average)

    head = m.said(measure)
    if lift:
        terms = lift["terms"] or {}
        at = [f"with {m.number(terms['weight_kg'], 'weight_kg')}"] if "weight_kg" in terms else [
            f"over {m.number(terms['distance_m'], 'metres')}"] if "distance_m" in terms else []
        head = ", ".join([head, " ".join([MEASURE_WORDS[lift["measure"]], *at])])
    return head, figure, quantity


ONE_SPELL = f"No claim is made of it: each time is 1 spell of days, and a claim takes {chance.SPELLS} on each side."


def _times(m: _Moment, want: Want) -> list[Read]:
    """One stretch of time against another, or since a break against before it. Two stretches are one spell each, so what
    differs between them is said and never claimed to last."""
    measure, name = pieces.link_name(replace(want, by=None)), pieces.link_name(want)
    title, exercise = _compared(m, measure, want.by), m.exercise(measure)
    ever = exercise in m.lifts_ever(exercise).sets if want.name == "lift" else bool(m.every(measure))
    if not ever:
        return [_empty(m, name, said=title)]
    first, rest = (m.start, m.last), []
    if want.by == pieces.BREAK:
        off = compare.around_break(m.s, m.user, measure, m.last, today=m.today)
        runs, half = off["runs"], _half(m, measure)
        whole = [half] if half else []
        if len(runs) < 2:
            m.hints += _break_hint(m, want, off)
            return [_read(m, name, (_no_break(m, measure, off),), said=title), *whole]
        before, since = runs[-2:]
        first, ended = (since[0], m.last), before[-1]
        as_long = ended - (first[1] - first[0])
        spans = [first, *([(as_long, ended)] if as_long > before[0] else []), (before[0], ended)]
        rest.append(f"The break was {_stretch(m, *day_rules.between(ended, since[0]))}, with no {m.inside(measure)} "
                    "logged.")
    else:
        whole, days_ = [], m.days
        other = pieces.days_against(want.by) or (
            m.start - timedelta(days=min(days_, (m.start - rules.EARLIEST).days)), m.start - timedelta(days=1))
        if want.by == pieces.BEFORE and (m.first is None or m.start <= rules.EARLIEST):
            return [_read(m, name, (f"{title}: there is no time before all there is.",), said=title)]
        if other[0] <= m.last and m.start <= other[1]:
            return [_read(m, name, (f"{title}: the two times share days, so they are not compared.",), said=title)]
        spans = [first, other]
    held = compare.times(m.s, m.user, measure, spans, today=m.today)
    lift = lifts.by_day(m.lifts_ever(exercise), exercise, None, m.today, spans) if exercise and want.name == "lift" else None
    head, figure, quantity = _said_as(m, measure, lift)
    done, by_week = pieces.done(pieces.piece(want.name)), held[0]["by_week"]
    for g in held if by_week else ():
        m.tells_of(measure, g["first"], g["last"])
    alone = all(g["days"] == 1 for g in held)  # a day against a day: a figure of each, and no average
    averages = done or alone or all(g["days_with"] >= chance.SHOWN for g in held)

    def when(g) -> str:
        return f"{'on' if g['days'] == 1 else 'from'} {formatting.days(g['first'], g['last'], m.today)}"

    def words(g) -> str:
        """What a stretch's figure rests on."""
        if done:
            if not by_week:
                return f" in {_count(g['days'], 'days')} {when(g)}"
            others = trends.unknown_weeks(g["weeks"], g["spoken"], g["known"], pieces.piece(want.name).silent) if g["known"] else []
            return f" {when(g)}" + (f", {figure(g['total'], False)} in all" if g["known"] else "") + (
                f", with {formatting.joined([f'{what} in {n}' for n, what in others])} of {g['weeks']} weeks" if others else "")
        return f" {when(g)}" if alone or g["so_far"] else f" on {rests(g)}"

    def rests(g) -> str:
        n = formatting.show(g["days_with"], "count")
        of = f" of {_count(g['days'], 'days')}" if want.name != "lift" and g["days_with"] < g["days"] else (
            f" {_word(n, 'days')}")
        return f"{n}{of} {when(g)}"

    def value(g):
        return g["average"] if by_week or not done else g["total"] if g["known"] or g["total"] else None

    groups, keys = [], ("since", "as-long", "before") if len(held) > 2 else ("since", "before") if want.by == pieces.BREAK else (
        "first", "second")
    for key, g in zip(keys, held):
        number = value(g) if averages else None
        if done:
            said = formatting.joined([what for _, what in trends.unknown_weeks(g["weeks"], g["spoken"], g["known"], pieces.piece(want.name).silent)]) if (
                number is None) else figure(number, by_week) + (" a week" if by_week else "")
        elif g["so_far"] or not g["days_with"] and g["today"] is not None:  # today alone: its own figure, and no average
            said = f"{figure(g['average'] if g['so_far'] else Fraction(g['today']), False)} so far"
        else:
            said = figure(number) if number is not None else FEW if g["days_with"] else NONE_WHOLE if g["left_out"] else (
                "none logged")
        label = {"since": "Since the break", "as-long": "As long a time before it", "before": "All of the time before it"}.get(key)
        span = formatting.days(g["first"], g["last"], m.today)
        groups.append({"key": key, "said": f"{label}, {span}" if label else span,
                       "value": None if number is None else m.plotted(number, quantity), "words": said,
                       "days": None if done else g["days_with"], "share": None,
                       "text": f"{said}{words(g)}" if averages or g["so_far"] else rests(g),
                       "points": None if done else [(day, m.plotted(v, quantity), figure(v)) for day, v in g["points"]]})
    today = next((g["today"] for g in held if g["today"] is not None), None)
    if not any(g["days_with"] or g["left_out"] for g in held) and today is None and not done:
        return [_read(m, name, (f"{m.said(measure)}: none logged {' or '.join(when(g) for g in held)}.",), said=title), *whole]
    few = "" if averages else f", {FEW}, which takes {chance.SHOWN} a side"
    says = [f"{head}{few}: {('. ' if by_week else ', ').join(g['text'] for g in groups)}."]
    small, gaps = None, []
    more, less = ("more", "fewer" if compare.counted(measure) else "less") if done else ("higher", "lower")
    if averages and value(held[0]) is not None:
        for g in held[1:]:
            if value(g) is None:
                continue
            gap = Fraction(value(held[0])) - Fraction(value(g))
            if small is None and (by_week or not done) and not alone:
                small = chance.small(measure, value(g), lift and lift["measure"])
            apart = m.apart(value(held[0]), value(g), quantity)
            gaps.append((gap, (f"{figure(abs(apart), not done or by_week)}{' a week' if by_week else ''} "
                               f"{more if apart > 0 else less} than" if apart else "the same as") + f" {when(g)}"))
        if gaps:
            rest += says
            says = [f"{title}: {', and '.join(text for _, text in gaps)}."]
            if small is not None and all(abs(gap) <= small for gap, _ in gaps):
                says.append(f"A change this small counts as none for {m.inside(measure)}.")
            elif not alone:
                says.append(ONE_SPELL)
    if any(g["so_far"] for g in held):
        says.append("Today is not over yet.")
    rest += [text for g in held for of in (_holds_words, _met_words) for text in of(
        m, measure, g["first"], g["last"], when=f" {when(g)}")]
    rest += _leaves_out(measure, title, held[0]["left_out"] + held[-1]["left_out"], today is not None,
                        None if today is None else figure(Fraction(today), False))
    return [_read(m, name, says, groups=groups, said=title, small=float(small or 0) * m.plotted(1, quantity), rest=rest), *whole]


def _ahead(m: _Moment, want: Want) -> list[Read]:
    """The days on which a thing with no goal may get to a figure, or the figure it may get to by a day: from the points a
    goal of it would have (goals.standing), by app.finish."""
    measure, name = pieces.link_name(replace(want, by=None)), pieces.link_name(want)
    title, (target, km, day) = _compared(m, measure, want.by), pieces.ahead_to(want.name, want.by)
    exercise = m.exercise(measure)
    stood = goals.standing(m.s, m.user.id, m.today, measure, km=km, lift_history=m.lifts_ever(exercise),
                           names={exercise} if exercise else compare.names(want.which) if want.which else ())
    points, now, best = stood.points, stood.now, stood.best
    half = _half(m, measure) if m.every(measure) else None

    def only(*says: str, state: str = "ready") -> list[Read]:
        first, rest = _first(title, (part for text in says for part in _APART.split(text)))
        return [_read(m, name, (" ".join(first),), state=state, said=title, rest=(" ".join(rest),)), *([half] if half else [])]
    if not points:
        if not m.every(measure) and not (best and m.lifts_ever(exercise)["last"].get(exercise)):
            return only(pieces.piece(want.name).empty, state="empty")
        return only(f"{title}: no day can be given. " + (f"No session of {m.number(km, 'km')} or more is logged." if km else
                                                       "This lift has no estimated max."))
    lower = best < 0 or (not best and target is not None and target < now)

    def reach(figure: float, lower: bool, points=points) -> finish.Ahead:  # the one call to finish
        return finish.ahead(points, m.today, figure, lower, best=best, since=m.today - timedelta(days=finish.MOST_DAYS))
    if day:
        return only(f"{title}. {_by_then(m, day, now, reach, points, _GETS_TO[pieces.piece(want.name).ahead])}")
    found = reach(target, lower)
    if found.why != "silent" and goals.reached(now, target, lower):
        return only(f"{title}: there already{f', in the last {metrics.RECENT_BEST_DAYS} days' if best else ''}.")
    return only(f"{title}. {finish.said(found, m.today)}")


_APART = re.compile(r"(?<=\.) (?=[A-Z])")  # between two sentences


def _by_then(m: _Moment, day: date, now: float, reach: Callable, points: list, quantity: str) -> str:
    """The figures between which a thing most likely gets to by a day: the furthest that finish has reached by then at the
    soonest, and the furthest it has reached by then at the latest. So the two answers, a day for a figure and a figure
    for a day, are one."""
    if day <= m.today:
        return "That day is no longer ahead: send the thing alone, with its period."
    found = reach(now, False)
    if found.why in ("silent", "few", "bunched"):
        return finish.said(found, m.today, what="figure")
    if (day - m.today).days > finish.TIMES_AHEAD * found.history:
        return (f"Too far off to give a figure. There are {_count(found.history // 7, 'weeks')} of entries, and one is given at "
                f"most {_count(finish.TIMES_AHEAD * (found.history // 7), 'weeks')} ahead.")
    pace, moves = finish.going_by(found.history), finish.stands(found, m.today, day, now, False) - found.now
    if round(moves * 7 / (day - m.today).days, 2) == 0:
        return f"{pace} it is not moving, so no figure is given for that day."
    down = moves < 0
    held = finish.held(points, m.today, m.today - timedelta(days=finish.MOST_DAYS))
    step = max(abs(moves), abs(now) / 1000) * (-1 if down else 1)

    away = [2 ** n for n in range(9)]

    def furthest(edge: str) -> float | None:
        def there(figure: float) -> bool:
            on = getattr(reach(figure, down, held), edge)
            return on is not None and on <= day
        near = next((now - step * n for n in (0, *away) if there(now - step * n)), None)
        far = next((now + step * n for n in away if not there(now + step * n)), None)
        if near is None or far is None:
            return None
        for _ in range(16):
            middle = (near + far) / 2
            near, far = (middle, far) if there(middle) else (near, middle)
        return near
    most, least = furthest("first"), furthest("last")
    if most is None:
        return "No figure can be given for that day."
    if least is None:
        return f"{pace} it most likely gets no {'lower' if down else 'higher'} than {m.number(most, quantity)}. {OTHER_END}"
    low, high = (m.number(n, quantity) for n in sorted((most, least)))
    return f"{pace} it most likely gets to " + (f"{low}." if low == high else f"between {low} and {high}.")


@cache
def readers() -> dict[str, Callable[[_Moment, Want], list[Read]]]:
    """The reader of each answer of its own, by its name in pieces.ANSWERS: reader(m, want) -> [Read]. A module of readers has
    its own table of them, and takes m as it is handed in. Asked for in an answer, never as this module is read, since
    those of them that use its words import it."""
    return {"times": _times, "break": _times, "ahead": _ahead, "best-list": _bests, **reads_worked.READERS, **reads_around.READERS,
            **reads_details.READERS, **reads_labels.READERS, **due.READERS}


def _no_break(m: _Moment, measure: str, off: dict) -> str:
    """Why there is no before and after: the record broke off and has not begun again, or it never broke off."""
    said, silent = m.said(measure), off["latest"] and not off["runs"]
    if silent:
        return (f"{said}: none logged since {m.on(off['latest'])}, {_count((m.last - off['latest']).days, 'days')}, so the break is "
                "not over and there is nothing after it to compare.")
    if off["gap"] is None:
        return f"{said}: logged on one day, so there is no break in it."
    first, last = day_rules.between(*off["gap"])
    longest = f", and its longest was {_stretch(m, first, last)}" if first <= last else ""
    return f"{said}: no break. That takes {_count(int(off['longest']), 'days')} or more with none logged{longest}."


def _break_hint(m: _Moment, want: Want, off: dict) -> list[str]:
    """The call that compares the two sides of the longest gap, where it is too short to be a break."""
    before, since = off["gap"] or (m.last, m.last)
    if not off["runs"] or (since - before).days < trends.WEEK_DAYS:  # less than a week off is no gap to ask about
        return []
    start = max(rules.EARLIEST, before - (m.last - since))
    return [f"To compare the two sides of that gap, send {_asked_as(replace(want, by=None))} against {start} to {before}, "
            f"with from_date {since}" + (f" and to_date {m.last}." if m.past else ".")]


def _one_way(m: _Moment, want: Want, told: str | None = None) -> Read:
    """told: the period that what stands before this has said already, so the same one is not said again."""
    dates, within = ("", "") if m.dates == told else (f", {m.dates}", f" {m.within}")
    measure = pieces.link_name(replace(want, by=None))
    name, (by, lag) = pieces.link_name(want), pieces.after(want.by)
    thing, how = want.name, pieces.grouping(want.name, by)
    title = _compared(m, measure, want.by)

    lift = m.lifted(m.exercise(measure)) if thing == "lift" and m.exercise(measure) else None
    ever = m.exercise(measure) in m.lifts_ever(m.exercise(measure)).sets if thing == "lift" else bool(m.every(measure))
    if not ever:
        return _empty(m, name, said=title)
    happens = pieces.piece(thing).daily == "happens"
    head, figure, quantity = _said_as(m, measure, lift)
    pair = _pair(m, want)
    held = pair.held
    if not held["groups"]:
        left, today = held.get("left_out", 0), held.get("today", False)
        if held["unmatched"]:
            none = f"No {_side_noun(m, by)} {'that counts' if left or today else 'logged'} {m.within}"
            says = (f"{none}, so there is nothing to compare {m.inside(measure)} by.", *_leaves_out(measure, title, left, today))
        elif left:
            says = (_none_whole(m, measure, left), *_leaves_out(measure, title, 0, today))
        elif today:
            says = (*_leaves_out(measure, title, 0, today), "There is no other day to compare yet.")
        else:
            says = (f"{head}: none {m.within}.",)
        return _read(m, name, says, said=title)

    def on_days(g, days: Callable[[int], str], averages: bool = True) -> str:
        """A side's figure and the days it rests on: '83.5 kg on 14 days after ...', or those days alone. days: them, by
        their number."""
        if happens:
            return f"on {formatting.show(g['days_with'], 'count')} of {days(g['days'])}" + (
                f", {figure(g['average'])} a day on those" if averages else "")
        return f"{figure(g['average'])} on {days(g['days_with'])}" if averages else days(g["days_with"])

    def side(g, label: str, text: str, averages: bool = True) -> dict:
        has = bool(g["days_with"]) and averages
        return {"key": g["key"], "said": label, "value": m.plotted(g["average"], quantity) if has else None,
                "words": figure(g["average"]) if has else FEW if g["days_with"] else "none",
                "days": g["days_with"], "share": None, "text": text,
                "points": [(day, m.plotted(value, quantity), figure(value)) for day, value in g["points"]]}

    groups, says, night_before = [], [], []
    if how == "group":
        shown = held["groups"][:GROUPS_MOST]
        for g in shown:
            label = "Not named" if g["key"] is None else str(g["key"])[:1].upper() + str(g["key"])[1:]
            words = figure(g["total"], False) + (f", {g['share']}%" if g["share"] is not None else "")
            groups.append({"key": g["key"], "said": label, "value": m.plotted(g["total"], quantity), "words": words,
                           "days": None, "share": g["share"], "text": f"{label}: {words}"})
        if by == "muscle":
            totals = {x: next((g["value"] for g in groups if g["key"] == x), 0) for x in exercises.MUSCLE_NAMES}
            steps = {g["key"]: g for g in _figure(m, totals).groups}
            texts = {g["key"]: g for g in groups}
            unit = "sets" if thing == "sets" else formatting.unit_word("weight", m.units)
            groups = [{**steps[x], **texts.get(x, {"words": "none", "text": f"{steps[x]['said']}: none"}), "unit": unit}
                      for x in steps]
        more = len(held["groups"]) - len(shown)
        says.append(f"{title}, {m.dates}, the most first" + (f", and {more} more" if more else "") + ".")
        if thing in ("sets", "volume") and by == "muscle":
            says.append("A set counts in full for a muscle it works most, and at half for the others.")
            says += [_in_none(m, figure(n, False), thing != "sets" or n == 1, lift_) for lift_, n in compare.unlisted(
                m.s, m.user, measure, m.start, m.last, today=m.today)]
            none = next((g["share"] for g in held["groups"] if g["key"] is None), None)
            says += [f"That is {none}% of the {thing}."] if none else []
            amount = compare._field(measure).value
            says += _by_a_guess(m, (row["exercise"] for row in compare.rows(m.s, m.user, measure, m.start, m.last, today=m.today)
                                    if amount(row)))
    elif how == "weekday":
        for g in held["groups"]:
            label = g["key"].capitalize()
            enough = g["days_with"] >= chance.SHOWN
            days_ = on_days(g, lambda n: _count(n, "days"), enough)
            text = f"{label}: {'' if enough else f'{FEW}, '}{days_}" if g["days_with"] else f"{label}: none"
            groups.append(side(g, label, text, enough))
        says.append(f"{title}, a day's average, {m.dates}.")
    else:
        sides = {g["key"]: g for g in held["groups"]}
        cut = pieces.limit(by)
        if how in ("number", "limit"):
            up, down, night = _limit_words(m, cut) if cut else _side_words(m, by, held["middle"])
            words = {"upper": ("days", f"{up}{lag.before}"), "lower": ("days", f"{down}{lag.before}")}
            words |= {"inside": words["upper"], "outside": words["lower"]}
        elif how == "days":
            words = _days_words(m, by, lag)
        else:
            words = {"those": ("weekend days" if by == "weekend" else f"{by.capitalize()}s", ""), "others": ("other days", "")}
        even = how == "number" and len(sides) == 1
        if even:
            words = {"upper": ("days", f"with {_side_noun(m, by)} logged{lag.before}")}

        def counted(key: str, n: int) -> str:
            what, which = words[key]
            return f"{_count(n, what)} {which}".rstrip()
        if how != "days":
            shown = list(sides.values())
        elif pair.averages:
            shown = list(pair.two)
        else:  # the days alone, of every group: what is done, by how many of its days it was done on
            shown = [g for g in sides.values() if g["days_with"] or happens and g["days"] and g["key"] != "unknown"]
        full = [g for g in shown if g["days_with"]]
        for g in shown:
            text = on_days(g, partial(counted, g["key"]), pair.averages) if g["days_with"] else (
                f"{counted(g['key'], g['days'])}: none with {m.inside(measure)}")
            what, which = words[g["key"]]
            groups.append(side(g, _upper(which or what), text, pair.averages))  # its number of days stands beside it
        texts = {g["key"]: g["text"] for g in groups}
        if full:
            few = "" if pair.averages else f", {FEW}, which takes {chance.SHOWN} a side"
            says.append(f"{head}{few}: {', '.join(texts[g['key']] for g in full)}{dates}.")
        says += [f"{texts[g['key']]}." for g in shown if g not in full]
        counts = _counts_words(m, by, pair, title, lag) if how == "days" else ""
        slight = _slight_words(m, pair.slight, *(g["average"] for g in pair.two), pair.small, figure, quantity) if (
            pair.claim == 0) else ""
        says.append(_claim_words(m, want, pair, title, head, " ".join(words[pair.two[0]["key"]]).rstrip(), counts, slight) if (
            pair.averages and not even and _judged(m, want)) else counts)
        if even:
            value = m.shown(pieces.NUMBERS.get(by, by), held["middle"])
            says.append(f"Every {night} was {value}, so there are no two sides.")
        elif cut:
            if len(sides) == 1:
                says.append(f"Every {night} with {_side_noun(m, by)} logged is on that side, so there is no other to compare.")
        elif how == "number":
            says.append(f"That is your middle {night}{within}." if held["true_middle"] else
                        f"Your middle {night}{within} was the lowest there is, and this is the next one up.")
        elif pieces.piece(thing).night and pieces.done_on_a_day(by):
            night_before = [NIGHT_BEFORE]
    if held["unmatched"]:
        n = held["unmatched"]
        says.append(f"{_count(n, 'days')} with {m.inside(measure)} "
                    f"{'has' if n == 1 else 'have'} no {_side_noun(m, by)} logged.")
    left = _leaves_out(measure, title, held.get("left_out", 0), held.get("today", False))
    if left and _judged(m, want):  # said with one way round alone
        says += left
    says += night_before
    small = 0 if how == "group" or pair.small is None else float(pair.small) * m.plotted(1, quantity)
    return _read(m, name, says, groups=groups, said=title, small=small)


def _side_noun(m: _Moment, by: str) -> str:
    by = pieces.limit(by)[0] if pieces.limit(by) else by
    return m.inside(pieces.NUMBERS.get(by, by))


def _half(m: _Moment, name: str) -> Read | None:
    """One of the two things compared, as its strip alone: the sentence is the comparison's."""
    if name.startswith("lift:"):
        exercise = m.exercise(name)
        return _read(m, name, **m.lift_line(exercise)) if exercise else None
    if name == "climbs":
        return replace(_climbs(m), says=())
    line = m.weight_line if name == "weight" else partial(m.line, name)
    return _read(m, name, series=line()) if m.figures(name) else None


# ================================================================ a question of the assistant's own

def _question(m: _Moment, n: int, sent: dict) -> Read:
    """What get_data answers, by its shape: a time group is a line, muscle the figure, any other group bars, none rows."""
    name = f"question:{n}"
    if str(sent.get("area", "")).strip().casefold() == pieces.NOTES_ASKED["area"]:  # the notes keep their one door
        return _read(m, name, (NOTES_LINE,), said="Notes")
    asked = {k: v for k, v in sent.items() if v not in (None, "", [], {})}
    if isinstance(asked.get("filters"), dict):
        asked["filters"] = {k: _names_back(m, v) for k, v in asked["filters"].items()}
    limit = asked.get("limit")
    asked = {"from_date": m.start.isoformat(), "to_date": m.last.isoformat(), **asked,
             "limit": min(limit, ROWS) if isinstance(limit, int) and not isinstance(limit, bool) else limit or ROWS}
    out, counted, more, beside, of_today = data.get_page(m.user.id, asked, today=m.today, session=m.s)
    if "error" in out:
        return _read(m, name, (out["message"], out["fix"]), state="failed", said="A question")
    by = asked.get("group_by") or []
    by = [by] if isinstance(by, str) else [str(b).strip().casefold() for b in by]
    said = str(out["area"]).replace("_", " ").capitalize() + (f" by {formatting.joined([b.replace('_', ' ') for b in by])}" if by else "")
    says, rows = [counted + (f", {_count(len(out['rows']), 'rows')} here and {formatting.show(more, 'count')} more." if more else ".")
                  , *([of_today] if of_today else [])], out["rows"]
    if not rows:
        return _read(m, name, says, said=said)
    at = [c["name"] if isinstance(c, dict) else str(c) for c in out["columns"]]

    rests = {one for some in beside.values() for one in some if one}  # each is said with the total it is of, and is no figure of its own

    def words(row, skip=()):
        held, out_, told = dict(zip(at, row)), [], set()
        for i, (column, value) in enumerate(zip(at, row)):
            if i in skip or column in rests:
                continue
            guess, without, of = beside.get(column, (None, None, None))
            missing, every = held.get(without) or 0, held.get(of) or 0
            if value is None and i >= len(by) and not (missing and missing == every):
                continue
            said = whole.listed(whole.figure(whole.Sum(value, held.get(guess) or 0, 0 if without in told else missing, every), "", _cell)) if (
                column in beside) else {"words": _cell(value)}
            told.add(without)  # once for all the totals of a field
            out_.append(whole.named(column.replace("_", " "), said))
        return ", ".join(out_)
    number = next((i for i in range(len(by), len(at)) if any(isinstance(r[i], (int, float)) for r in rows)
                   and at[i] not in ("days", "days_logged", *rests)), None)
    if len(by) == 1 and number is not None:
        if by[0] in ("day", "week", "month"):
            dated = sorted(((_first_of(r[0]), r[number], pieces.NO_FIGURE if r[number] is None else words(r, (0,)))
                            for r in rows), key=lambda p: p[0])
            return _read(m, name, says, series=((at[number].replace("_", " "), _trimmed(dated)),), said=said)
        groups = [{"key": r[0], "said": _cell(r[0]), "value": r[number], "unit": at[number].replace("_", " "), "days": None,
                   "words": words(r, (0,)), "share": None, "text": f"{_cell(r[0])}: {words(r, (0,))}"} for r in rows]
        if by[0] == "muscle":
            totals = {x: next((g["value"] or 0 for g in groups if g["key"] == x), 0) for x in exercises.MUSCLE_NAMES}
            texts = {g["key"]: g for g in groups}
            says += [f"Lifts with no muscle listed, so in none of these: {g['words']}." for g in groups if g["key"] is None]
            return _read(m, name, says, groups=[
                {**g, **texts.get(g["key"], {}), "said": g["said"], "unit": "sets" if at[number].startswith("sets") else groups[0]["unit"]}
                for g in _figure(m, totals).groups],
                         said=said, muscles=True)
        return _read(m, name, says, groups=groups, said=said)
    return _read(m, name, says, entries=[_entry(words(r)) for r in rows], said=said)


def _first_of(text: str) -> date:
    """The first day of a time group's key: 2026-12-22, or a month as 2026-12."""
    return date.fromisoformat(text if len(text) > 7 else f"{text}-01")


def _cell(value) -> str:
    return "none" if value is None else {True: "yes", False: "no"}[value] if isinstance(value, bool) else str(value)


def _names_back(m: _Moment, value):
    """A filter's own:<id> as that exercise's name."""
    if isinstance(value, list):
        return [_names_back(m, v) for v in value]
    if isinstance(value, str) and value.startswith("own:") and value[4:].isdigit():
        row = m.own.by_id(int(value[4:]))
        return row.name if row else value
    return value


# ================================================================ the ready pages

OF_DAYS = {"muscles": "sets"}  # the number of a day that says there is any of a thing with none of its own


def _picked(m: _Moment, want: Want) -> list[str]:
    """The Reads of a ready page, by their names, in its order."""
    if want.name == "day":
        first, last = (want.day, want.day) if want.day else m.ask.on or (m.today, m.today)
        if (last - first).days >= DAY_BY_DAY:
            return [name for name in DAY if any(first <= d <= last for d in compare.daily(
                m.s, m.user, name, first, last, today=m.today))]
        names = [f"{name}:{on.isoformat()}" for on in (last - timedelta(days=n) for n in range((last - first).days + 1))
                 for name in DAY if _on_day(m, name, on, named=False, first=first, last=last)]
        if first == last == m.today:
            open_ = m.known("goal_numbers", None)
            told = open_ and [g for g in open_ if review.beside(m.wants, g, m.units)]
            names += ["goals"] if open_ is None else [f"goal:{goals.nearest(told)['goal_id']}"] if told else []
        return names
    if want.name == "goals":
        return [f"goal:{g['goal_id']}" for g in (*m.goal_numbers, *m.limits)]
    if want.name == "trends":
        done = review.sets_by_lift(m.s, m.user, m.first, m.last, today=m.today)
        main = [m.lift(x) for x in review.main_lifts(done)]
        return [name for held in m.lead.drawn for name in (main if held == review.LIFTS else (held,))
                if m.every(OF_DAYS.get(name, name))]
    if want.name == "progress":
        n, _ = _sets_by_lift(m)
        return [m.lift(x) for x in sorted(n, key=lambda x: (-n[x], x))]
    held = m.areas()
    shown = [a for a in held["areas"] if a["sets"] or _tape_kinds(m, a)]
    tapes = [t for a in held["areas"] for t in a["tape"] if len({d for d, _ in t["points"]}) > 1]
    tapes.sort(key=lambda t: (bool(formatting.is_zero(t["change"], "cm")), list(exercises.TAPE).index(t["kind"])))
    lines = [*(["weight"] if len(m.figures("weight")) > 1 else []),
             *(rules.link_name(t["kind"]) for t in tapes)][:pieces.PICKED]
    trained = any(held["muscles"].values()) or held["no_muscle"]
    return [*(["muscles"] if any(held["muscles"].values()) else []), *(f"area:{a['area']}" for a in shown),
            *(["sets"] if trained else []), *lines]


def _ready(m: _Moment, want: Want, page: bool) -> list[Read]:
    names = [name for name in _picked(m, want) if not m.left_out(name)]
    lead, inside = (), []
    if want.name == "day":
        first, last = (want.day, want.day) if want.day else m.ask.on or (m.today, m.today)
        if (last - first).days >= DAY_BY_DAY:
            lead = _days_lead(m, first, last)
            inside = [_over_time(m, name) for name in names]
            inside = _few_lines(inside)
        else:
            lead = _day_lead(m, first) if first == last else _days_lead(m, first, last)
            for name in names:
                thing, _, on = name.rpartition(":")
                inside += _beside(m, "goals", lambda name=name: _goal(m, name, line="none", beside=True)) if name.startswith("goal") else [
                    _on_day(m, thing, date.fromisoformat(on), named=False, first=first, last=last)]
        if not names or (not lead and all(r.piece.name in ("goal", "goals") for r in inside)):
            some = any(m.every(name) for name in DAY)
            when = formatting.day(first, m.today) if first == last else formatting.days(first, last, m.today)
            lead = (f"Nothing logged for {when}.",) if some or names else (pieces.NOTHING,)
    elif want.name == "body":
        lead = _body_lead(m)
        for name in names:
            thing, _, which = name.partition(":")
            if thing == "area":
                row = next(a for a in m.areas()["areas"] if a["area"] == which)
                inside.append(_read(m, name, (_area_words(m, row, whole=False),)))
            elif name == "muscles":
                inside.append(_muscles(m, alone=False))
            elif name == "sets":
                inside.append(_read(m, name, _set_notes(m, body_page=True)))
            else:
                area = f"area:{exercises.TAPE[_KINDS[name]]}" if name in _KINDS else None
                inside.append(_read(m, name, series=m.weight_line() if name == "weight" else m.line(name), of=area))
    elif want.name == "progress":
        n, warm = _sets_by_lift(m)
        done = sum(n[m.exercise(name)] for name in names)
        if names:
            lead = (f"{_count(len(names), 'lifts')}, {_sets_text(m, float(done))}, {m.dates}, the most sets first. {_no_warm_ups(warm)}"
                    f"{_windows_words(m)}" + ("" if m.page else f" A trend is over {metrics.PROJECTION_DAYS // 7} weeks."),)
        for at, name in enumerate(names):
            exercise = m.exercise(name)
            says = _lift_sentence(m, exercise) if m.page else " ".join((
                _lift_sentence(m, exercise), *_pace_of(m, exercise, whole=False), *_goal_stands(m, exercise)))
            inside.append(_read(m, name, (says,), said=exercise,
                                **(m.lift_line(exercise) if at < pieces.PICKED else {})))
    elif want.name == "goals":
        if names:
            lead = (f"{_count(len(names), 'open goals')}{f' on {m.on(m.last)}' if m.past else ''}, the nearest to being "
                    "reached first.",)
        for at, name in enumerate(names):
            inside += _goal(m, name, line="whole" if at < pieces.PICKED else "none")
        if m.ask.closed:
            for g in m.closed_goals:
                inside.append(_read(m, f"goal:{g['goal_id']}", (_closed_words(m, g),), said=g["label"]))
            lead = lead or ((f"{_count(len(inside), 'closed goals')} and no open one.",) if inside else ())
            if names and not m.page:
                closed = _count(len(m.closed_goals), "closed goals") if m.closed_goals else "no closed one"
                lead = (f"{lead[0].removesuffix('.')}, then {closed}.",)
    else:
        if not m.outs and m.holds_any:  # days with no review of their own have what leads one
            m.led, m.whole = m.lead, m.review if m.is_whole else None  # a review is whole, and of its own days
            lead = tuple(filter(None, (m.whole.summary if m.whole else m.lead.alone(),)))
        inside = _review_reads(m, names, bool(m.whole), page)
    amounts = _amount_lines(m) if want.name == "goals" else ()
    if amounts and not lead:
        lead = (pieces.piece("goal").empty,)
    if not lead:
        if inside:
            return inside
        ever = any(m.every(name) for name in ("weight", "workouts", *(t for t in _TAPES))) if want.name == "body" else (
            bool(m.whole_history.sets) if want.name == "progress" else False)
        lead = (("" if page else f"{m.said(want.name)}: ") + f"Nothing logged for this {m.within}.",) if ever else (
            pieces.piece("goal").empty if want.name == "goals" else pieces.NOTHING,)
        return [_read(m, want.name, lead, state="ready" if ever else "empty")]
    more = _under_review(m) if want.name == "trends" and m.whole and not m.page else amounts
    return [_read(m, want.name, lead, said=pieces.TITLES[want.name], rest=more), *inside]


def _amount_lines(m: _Moment) -> list[str]:
    """Each amount kept to, a day or a week (targets.every), under a heading of their own, with how the last 7 days went or the week so
    far. They are no goals: none has a date, a share done or a pace."""
    out = []
    for name, target in m.held.on(m.last).every.items():
        aim = m.held.aim(name, m.last, target.days)
        if aim is None or m.left_out(name):
            continue
        first = metrics.week_start(m.last) if target.days == 7 else m.last - timedelta(days=trends.WEEK_DAYS - 1)
        told = () if target.days != m.held.every[name].days else _met_words(m, name, first, m.last, when="" if target.days == 7 else " in the last 7 days")
        out.append(" ".join((f"{target.said(aim, m.held.side(name, m.last))}.", *told)))
    return ["Daily and weekly amounts:", *out] if out else []


def _goal_stands(m: _Moment, exercise: str) -> list[str]:
    """Where the goals of a lift stand, in a word each, or in its line where there is no word for it."""
    held = [g for g in m.known("goal_numbers", ()) if g.get("exercise") == exercise and review.beside(m.wants, g, m.units)]
    words = [told for g in held if (told := goals.told(g["status"]))]
    return [*([f"Goal: {', '.join(words)}."] if words else []),
            *(f"Goal: {goals.said_line(g)}" for g in held if not goals.told(g["status"]))]


def _under_review(m: _Moment) -> list[str]:
    """What a review rests on and its own sentences do not have: the days of the weight's rate, or why it has none, how much of
    its food is an estimate, and each target that is unsaid (Review.unsaid). Only under one that says every part: somebody who wants the
    takeaway alone gets the review and nothing after it."""
    if not m.review.every:
        return []
    out, weight, food = [], m.review.figures["bodyweight"], m.review.figures["calories"]
    if weight:
        weighed = f"{_count(weight['weigh_ins_28d'], 'weigh-ins')} in the last 28 days."
        if weight["rate_window"]:
            first, last = (date.fromisoformat(weight["rate_window"][end]) for end in ("from", "to"))
            out.append(f"The weight's rate is from {formatting.days(first, last, m.today)}, with {weighed}")
        else:
            out.append(f"{m.review.figures['note']} There {'is' if weight['weigh_ins_28d'] == 1 else 'are'} {weighed}")
    if food and food["estimated_share_pct_28d"] is not None:
        out.append(f"Of the calories of the last 28 days, {formatting.show(food['estimated_share_pct_28d'], 'percent')} is estimates.")
    for aim in (review.PARTS[name].aim for name in m.review.unsaid):
        target = targets.OF[aim.of]
        out.append(f"{target.word}: {m.shown(aim.of, m.review.figures[aim.block][aim.field])} {m.held.side(aim.of)}"
                   f"{SPAN_WORDS[target.days][2] or ' a day'}.")
    return out


def _review_reads(m: _Moment, names: list[str], led: bool, page: bool) -> list[Read]:
    """What is drawn of a review, in its order: the first PICKED as pictures, the rest in their sentences. led: its own
    sentences stand first, so a picture of what they say needs none, and an answer has nothing more of the rest; what they
    leave out is said here."""
    out, unsaid = [], {name for part in m.review.left for name in review.PARTS[part].draws} if led else set()
    if led and not page and m.review.left:
        return []
    for at, name in enumerate(names):
        lift = m.exercise(name) if name.startswith("lift:") else None
        said = led and (review.LIFTS if lift else name) not in unsaid
        read = _read(m, name, (_lift_sentence(m, lift),), said=lift, **m.lift_line(lift)) if lift else (
            _muscles(m, alone=True) if name == "muscles" else _over_time(m, name))
        if at >= pieces.PICKED:
            read = replace(read, series=None, groups=None)
        elif said and name == "weight":
            read = replace(read, series=m.weight_line())
        unsaid_there = _by_a_guess(m, m.areas()["done"]) if name == "muscles" else ()
        out.append(replace(read, says=unsaid_there) if said and (at < pieces.PICKED or not page) else read)
    return out


def _few_lines(reads: list[Read]) -> list[Read]:
    """The first PICKED lines of a ready page; the rest stay in their sentences."""
    out, n = [], 0
    for read in reads:
        n += bool(read.series)
        out.append(replace(read, series=None) if n > pieces.PICKED else read)
    return out


# ================================================================ an ask

def _for_page(m: _Moment, reads: list[Read]) -> list[Read]:
    """A page's Reads, where an answer says two things in another way.

    Which days a lift's two figures are of stands in no lead: on a page of several lifts it is said once after them, in the
    Read sets, and a lift by itself has it as m.under alone, since it is about that lift's drawing and no other thing. A
    question get_data refuses was read, and says that Spotter does not show it: the reason is written for an assistant,
    and repeats words that a link can hold. So a Read of a page that failed is a source that could not be read."""
    def without(read: Read, note: str) -> Read:
        return replace(read, says=tuple(x for x in (s.replace(note, "").strip() for s in read.says) if x))
    out, whole = [], _windows_words(m)
    found = False
    for read in reads:
        note = m.under.get(pieces.read_name(read))
        if read.piece.name == pieces.QUESTION.name and read.state == "failed":
            read = replace(read, says=(pieces.NOT_SHOWN,), state="ready")
        if note and note in read.says:
            out.append(without(read, note))
        elif whole and read.piece.name in ("area", "progress") and any(whole in s for s in read.says):
            found = True
            out.append(without(read, whole))
        else:
            out.append(read)
    return [*out, _read(m, "sets", (whole,))] if found else out


def _wanted(m: _Moment, want: Want, page: bool) -> list[Read]:
    """Every Read of one name, its own first."""
    if want.by is not None:
        return _comparison(m, want)
    if want.name in pieces.READY:
        return [*_ready(m, want, page), *_next_step(m, want)]
    name = pieces.link_name(replace(want, day=None))
    on = want.day or (m.ask.on[0] if m.ask.on and m.ask.on[0] == m.ask.on[1] and pieces._has_day(want.name) else None)
    if want.name == "notes":
        return _notes(m, on, page)
    if want.name == "days-said":
        return [_days_said(m, on)]
    if want.name == "events":
        return [happened.events(m, on)]
    if on is not None:
        return [_on_day(m, name, on, named=True)]
    if want.name == "goal":
        return _goal_first(m, name)
    if want.name == "area":
        return _area(m, name)
    if want.name == "muscles":
        return [_muscles(m, alone=True)]
    return [_over_time(m, name), *_goals_about(m, name), *_next_step(m, want)]


def _next_step(m: _Moment, want: Want) -> list[Read]:
    """What Spotter adds unasked to a lift asked for by its name, and to today (due.UNASKED), unless it is asked for too."""
    if (want.day or m.last) != m.today or want.name not in ("lift", pieces.ONE_DAY):
        return []
    thing, place = pieces.link_name(replace(want, day=None)), due.TODAY if want.name == pieces.ONE_DAY else due.LIFT
    name = due.NAME if place == due.TODAY else f"{thing}~next"
    if any(one == name or one.startswith(f"{name}:") for one in m.asked):
        return []
    held = due.step(m, place, [m.exercise(thing)] if place == due.LIFT else ())
    title = due.TITLE if place == due.TODAY else pieces.answer("lift", "next").words.format(m.said(thing))
    return [due.read_of(m, name, title, held)] if held else []


def _failed(m: _Moment, name: str, error: Exception) -> list[Read]:
    log_.error("A read for the page failed: %s, %s.", name.partition(":")[0], type(error).__name__)
    said = "A question"
    if not name.startswith(f"{pieces.QUESTION.name}:"):
        try:
            with m.s.begin_nested():
                measure, _, by = name.partition("~")
                said = _compared(m, measure, by) if by else _thing(m, name)
        except Exception:  # noqa: BLE001 - the record that names an exercise can be the very thing that failed
            said = "Something else"
    return [_read(m, name, state="failed", said=said)]


def _gather(m: _Moment, page: bool) -> list[tuple[str, bool, list[Read]]]:
    """[(what was asked, whether it is a ready page, its Reads)] in the ask's order. One that fails is said so, and the
    rest are read: each in a savepoint of its own, so a failed statement does not end the transaction."""
    out, m.page = [], page
    asked = [(pieces.link_name(w), w.name in pieces.READY and w.by is None, lambda w=w: _wanted(m, w, page)) for w in m.ask.wants if not w.out]
    asked += [(f"{pieces.QUESTION.name}:{n}", False, lambda n=n, q=q: [_question(m, n, q)])
              for n, q in enumerate(m.ask.questions, 1)]
    for name, ready, reads in asked:
        try:
            with m.s.begin_nested():
                held = _for_page(m, [r for r in reads() if r is not None]) if page else reads()
                held = _noted(m, _left_in(m, held), page)
        except Exception as error:  # noqa: BLE001 - whatever it was, the other things are still drawn
            held = _left_in(m, _failed(m, name, error))
        out.append((name, ready, held))
    _vague_noted(m, [held for _, _, held in out], page)
    out = [(name, ready, _in_one(held)) for name, ready, held in out]
    for strip, notes in m.notes.items():
        if text := " ".join(dict.fromkeys((*([m.under[strip]] if strip in m.under else []), *notes))):
            m.under[strip] = text
    return out


def _left_in(m: _Moment, reads: list[Read]) -> list[Read]:
    """Without what the ask leaves out, by the rule compose draws by, so an answer holds what its page does."""
    return [r for r in reads if not m.left_out(pieces.read_name(r))]


def _merged(reads: Iterable[Read]) -> list[Read]:
    """One Read a name: what a second of the same name has beside the first is added to it, so a thing that is both inside
    a page and asked for by itself loses nothing."""
    out: dict[str, Read] = {}
    for read in reads:
        name = pieces.read_name(read)
        was = out.get(name)
        out[name] = read if was is None else replace(
            was, says=tuple(dict.fromkeys((*was.says, *read.says))), rest=tuple(dict.fromkeys((*was.rest, *read.rest))),
            series=was.series or read.series,
            groups=was.groups or read.groups, entries=was.entries or read.entries,
            state="ready" if "ready" in (was.state, read.state) else was.state)
    return list(out.values())


def _open(user_id: int, work, today: date | None = None):
    """work(session, user, today) on one snapshot, or no_account's refusal. today: the day an answer had, for its card."""
    with db.reading() as s:
        user = s.get(User, user_id)
        if user is None:
            return common.no_account()
        return work(s, user, today or users.today_for(user))


def pick(s, user, ask: Ask, *, today: date) -> list[tuple[Piece, str | None]]:
    m = _Moment(s, user, ask, today)
    names = [name for want in ask.wants if want.name in pieces.READY and not (want.out or want.by) for name in _picked(m, want)]
    return [(pieces.piece(name.partition(":")[0]), name.partition(":")[2] or None) for name in dict.fromkeys(names)]


@dataclass(frozen=True)
class Shown:
    """What /view prints, all read at one moment. first, last: the days it goes over. own_first: the first day of the
    subject's own time when a link gave another and the subject's is none of pieces.PERIODS, else None. today and at: the
    person's day and clock. names: the link name of each lift and activity an entry's heading names, None for one no link
    can say. under: {the link name of a strip's thing: the sentences that go under what is drawn of it}. paragraphs: the lead
    in its paragraphs, where it is a review; () for any other, which is printed as it is. holes: {the link name of a line's thing:
    the first and the last day of each stretch with no figure}, by the days logged and not by the marks (_Moment.seek). weighed:
    (the body.Line of body weight, [the latest weigh-in, its day] in words), None where none is drawn. went: {the link name of a
    thing: how it went over the period}. sets: {the link name of a lift asked for by itself, or set by set: _last_sets}. moved: {the
    link name of a thing with a line: how far that goes from its first figure to its last, "Up 14.2 kg since 9 Oct"}. For a card alone, by
    the link name of a thing: now, its latest figure. periods, {list, chosen} of the periods worth a button (_periods). level, of one
    that stands still. each, what 1 mark of its line is of, (day, week or month, how many of them). not_whole, for what adds up: the days
    with an entry and no figure (_Moment.not_whole). growing: the things whose sum of today can still grow, and open, those that today can still have
    something of (compare.still_open). And limits, goals.open_limits', and open_goals, [(the link name of what one is about, or None, its name, its
    numbers)], the nearest to being reached first."""
    title: str
    lead: str
    drawings: list[pieces.Drawing]
    first: date
    last: date
    own_first: date | None
    today: date
    at: str
    names: dict[str, str | None]
    under: dict[str, str]
    paragraphs: tuple[str, ...] = ()
    holes: Mapping[str, list[tuple[date, date]]] = field(default_factory=dict)
    weighed: tuple[body.Line, list[str]] | None = None
    went: Mapping[str, Went] = field(default_factory=dict)
    sets: Mapping[str, list[tuple]] = field(default_factory=dict)
    moved: Mapping[str, str] = field(default_factory=dict)
    now: Mapping[str, Now] = field(default_factory=dict)
    periods: Mapping[str, dict] = field(default_factory=dict)
    level: Mapping[str, Level] = field(default_factory=dict)
    each: Mapping[str, tuple[str, int]] = field(default_factory=dict)
    not_whole: Mapping[str, Mapping[date, Decimal | None]] = field(default_factory=dict)
    targets: "targets.Held | None" = None
    growing: frozenset[str] = frozenset()
    open: frozenset[str] = frozenset()
    open_goals: tuple[tuple[str | None, str, dict], ...] = ()
    limits: tuple[dict, ...] = ()


def _drawn(m: _Moment, page: bool) -> tuple[str, str, list[pieces.Drawing]]:
    return pieces.compose(m.ask, _merged(r for _, _, reads in _gather(m, page) for r in reads))


def _along(m: _Moment, read: Read) -> tuple[str, str] | None:
    """How a thing went by its own line, and since when: ("up 14.2 kg", "9 Oct"), from the first figure on it to the last, by the
    two as they are said. The card has it under the line, and the answer first, so a person is told one change (28 December 2026).
    Bars go by the change the answer has of them (_went), of weeks against weeks: one bar against another is luck, and can say
    no change where that one is up. None there where each bar is a day, with under 2, and for a line that is not the thing's
    own, such as how long its workouts were (its name has a "~")."""
    held = [(day, number) for label, points in read.series or () if not label for day, number, _ in points if number is not None]
    name = pieces.read_name(read)
    if len(held) < 2 or read.piece.about == "goal" or "~" in name:
        return None
    if read.piece.daily == "amount":
        cut, went = m.cut(pieces.MARKS + 1, pieces.done(read.piece)), m.went.get(name)  # a long line of this period, as this one is or not
        spans = () if cut is None or cut[0] == "day" else dict(m._spans(*cut))
        if not (went and went.text and all(day in spans for day, _ in held)):
            return None
        change, _, since = went.text.partition(" since ")
        return _lower(change), since
    days, ends = zip(held[0], held[-1])
    lift = read.piece.name == "lift"
    weighed = read.piece.name == "weight" and m.line_of_weight.by != "week"  # each a weigh-in, as the answer says it, and no average
    quantity = MEASURE_QUANTITY[read.figure] if lift else compare.quantity(name, not weighed)
    change = m.change((ends[-1] - ends[0]) / formatting.convert(1, quantity, m.units), quantity)
    if change != "no change":
        change = f"{change} of help" if read.figure == "least_help" else f"{change} {_word(change.rpartition(' ')[2], counts(name))}" if not lift and compare.counted(name) else change
    return change, formatting.days(days[0], days[0], m.today)


def _opened(m: _Moment, read: Read) -> Read:
    """Where a thing's sentences begin with how it went over the period (Went.text), the change its line shows goes before that,
    unless it is the same one. No other answer begins with a change, so none is added."""
    went = m.went.get(pieces.read_name(read))
    since = went.text.partition(" since ")[2] if went else ""
    along = _along(m, read) if since and read.says and since in read.says[0] else None
    if along is None or all(words in read.says[0] for words in along):
        return read
    return replace(read, says=(f"{read.said}: {' since '.join(along)}. {read.says[0]}", *read.says[1:]))


def _weighed(m: _Moment) -> tuple[body.Line, list[str]] | None:
    if m.line_of_weight is None:
        return None
    day, kg = body.latest(m.weighed, m.today)
    return m.line_of_weight, [m.number(kg, "weigh_in"), formatting.days(day, day, m.today)]


def _sets_asked(m: _Moment, drawings: list[pieces.Drawing]) -> dict[str, list[tuple]]:
    """Of the lifts that were read: where a lift could not be, the rest of the page still stands (_gather)."""
    there = {pieces.read_name(r).partition("~")[0] for d in drawings for r in d.data if r.state != "failed"}
    lifts_asked = {pieces.link_name(replace(want, by=None)) for want in m.ask.wants
                   if want.name == "lift" and not want.out and want.day is None and want.by in (None, "inside")}
    return {name: _last_sets(m, exercise) for name in lifts_asked & there if (exercise := m.exercise(name))}


def with_own_goals(user_id: int, ask: Ask, leans: Callable[[str, Mapping], bool], today: date | None = None) -> Ask:
    """An ask of the goals beside things by their names, for a picture: in place of every goal, those of the things and of what they lean
    on, after them. leans(a thing's name, what a goal is of): whether the goal goes with that thing though it is of another. The goals a
    thing carries by itself (_goals_about) are not asked for again. Any other ask is as it came: the goals alone are all of them, and so
    they are beside a ready page, such as the whole picture."""
    asked_ = [want for want in ask.wants if not want.out]
    named = [want for want in asked_ if want.name not in pieces.READY]
    if not named or [want.name for want in asked_ if want not in named] != ["goals"]:
        return ask
    whole = not (ask.on and ask.on[0] == ask.on[1])  # a thing of 1 day carries no goal
    things = {pieces.link_name(replace(want, by=None, day=None)): whole and want.by is None and want.day is None for want in named}

    def work(s, user, today):
        m, of = _Moment(s, user, ask, today), goals.things(s, user)
        open_ = (*m.goal_numbers, *m.limits)
        carried = {g["goal_id"] for g in open_ if things.get(_about(m, of[g["goal_id"]])) and review.beside(m.wants, g, m.units)}
        more = [one for one in (g["goal_id"] for g in (*open_, *(m.closed_goals if ask.closed else ()))) if one not in carried and (
            _about(m, of[one]) in things or any(leans(thing, of[one]) for thing in things))]
        return replace(ask, closed=False, wants=(*(want for want in ask.wants if want.out or want in named),
                                                 *(pieces._want(f"goal:{one}") for one in more)))
    return _open(user_id, work, today)


# ------------------------------------------------ for a card

EATEN = {"food": "kcal", **{name: column for column, name in food.MACRO_NAMES.items()}}  # what a food holds, by its link name: its column
PERIOD_WORDS = {"1w": "1 week", "4w": "4 weeks", "12w": "12 weeks", "1y": "1 year", "all": "All"}


def _card_figure(m: _Moment, name: str, value, days_: Collection[date], average: bool, lift: str | None = None) -> dict:
    """A thing's figure over some days, as app/whole.py has it: how much of it is an estimate, and how many entries have none, which
    only what a food holds can have. lift: which of a lift's figures it is."""
    quantity = MEASURE_QUANTITY[lift] if lift else compare.quantity(name, average)
    say = (lambda v: m.number(v, quantity)) if lift else (lambda v: m.shown(name, v, average))
    number = m.plotted(value, quantity)
    alone = "" if quantity == "hours" else formatting.show(float(value), quantity, units=m.units, unit=False)
    unit = say(value).removeprefix(alone).strip() if alone else "h"
    held = whole.Sum(number, 0, 0, 1)
    if name in EATEN:
        summed = food.day_sums(food.rows_on(m.s, m.user.id, days_))[EATEN[name]]
        guess = (summed.estimated or 0) / (len(days_) if average else 1)
        held = whole.Sum(number, number if summed.estimated and summed.estimated >= (summed.value or 0) else
                         formatting.shown_number(guess, quantity, units=m.units), summed.without, summed.of)
    return whole.figure(held, unit, lambda v: say(value) if v == number else say(v))


def _now(m: _Moment, read: Read) -> Now | None:
    """The latest figure of a thing's own line. None for a line of anything else, such as a grade of climb."""
    name, piece = pieces.read_name(read), read.piece
    marks = [mark for label, points in read.series or () if not label for mark in points if mark[1] is not None]
    if not marks or piece.about == "goal" or "~" in name:
        return None
    if piece.name == "weight":
        day, kg = body.latest(m.weighed, m.today)
        return Now(whole.figure(whole.Sum(m.plotted(kg, "weigh_in"), 0, 0, 1), formatting.unit_word("weight", m.units),
                                lambda _: m.number(kg, "weigh_in")), "", formatting.days(day, day, m.today))
    if piece.name == "lift":
        held = m.lifted(m.exercise(name))["days"]
        last = max(held)
        return Now(_card_figure(m, name, held[last], [last], False, read.figure), "", formatting.days(last, last, m.today))
    done, growing, held = pieces.done(piece), m.open_figure(name), m.figures(name)
    cut = m.cut(len(held) + (growing is not None), done)
    first = marks[-1][0]
    last = first if cut is None else dict(m._spans(*cut)).get(first, first)
    own = [day for day in held if first <= day <= last]
    words = formatting.days(first, last, m.today)
    if cut is None and growing is not None and first == m.today:
        return Now(_card_figure(m, name, growing, [first], False), "Today so far", words, _before(m, name, held, first, done))
    if cut is None:
        return Now(_card_figure(m, name, held[first], own, False), "", words, _before(m, name, held, first, done))
    total = sum((Fraction(held[day]) for day in own), Fraction(0))
    return Now(_card_figure(m, name, total if done else total / len(own), own, True),
               words if done else f"A {_day_word(name)} on average, {words}", words)


def _before(m: _Moment, name: str, held: Mapping[date, Decimal], last: date, done: bool) -> str:
    """What came before a day of what adds up over one: the day before it with one, of what is done on some days, and of what every
    day has, their average."""
    if pieces.piece(name.partition(":")[0]).daily != "amount":
        return ""
    before = {day: value for day, value in held.items() if day < last and not (done and not value)}
    if not before:
        return ""
    if done or len(before) == 1:
        return f"{m.shown(name, before[max(before)])} on {m.on(max(before))}"
    return f"{m.shown(name, _average(before), True)} a {_day_word(name)} on average, the {_count(len(before), 'logged days')} before"


def _logged_on(m: _Moment, name: str) -> list[date]:
    """The days of the whole record that a thing's line can have a figure of."""
    if name.startswith("lift:"):
        exercise = m.exercise(name)
        return [on for on, *_ in m.lifts_ever(exercise).sets.get(exercise, ())]
    every = m.every(name)
    if pieces.piece(name.partition(":")[0]).daily != "amount" or not every:
        return list(every)
    held = m.figures(name, min(every), m.last)
    return [day for day, value in held.items() if value or not pieces.done(pieces.piece(name.partition(":")[0]))]


def _points_over(m: _Moment, name: str, logged: Collection[date], over: str) -> tuple[int, list[date]]:
    """(how many points a thing's line has over a period, the logged days in it): a point is a mark with at least one entry."""
    first, last = pieces.days_over(over, m.today)
    first = first or min(fields.first_day(m.s, m.user, today=m.today) or last, last)
    held = [day for day in logged if first <= day <= last]
    if name == "weight":
        return len({metrics.week_start(day) for day in held} if (last - first).days + 1 > body.LINE_DAYS else set(held)), held
    span = SimpleNamespace(start=first, last=last, days=(last - first).days + 1)
    cut = _Moment.cut(span, len(held), pieces.done(pieces.piece(name.partition(":")[0])))
    return len(held) if cut is None else sum(any(a <= day <= b for day in held) for a, b in _Moment._spans(span, *cut)), held


def _periods(m: _Moment, name: str) -> dict | None:
    """The periods worth a button under a thing's line: each has a line of its own, and logged days that no shorter one of them has.
    chosen: the one whose days the answer has, None where none has them. None with under 2 to choose from."""
    logged, listed, seen = _logged_on(m, name), [], 0
    for over in pieces.PERIODS:
        points, held = _points_over(m, name, logged, over)
        if points >= places.POINTS and len(held) > seen:
            listed.append((over, len(held)))
            seen = len(held)
    if len(listed) < 2:
        return None
    here = sum(m.start <= day <= m.last for day in logged)
    return {"list": [[over, PERIOD_WORDS[over]] for over, _ in listed], "chosen": next((over for over, n in listed if n == here), None)}


def _long_enough(m: _Moment) -> Ask:
    """An ask with no time said in it, whose first thing has too few points for a line over its own time: over the next longer period
    that has enough. Any other is as it came, and so is one that no period is long enough for."""
    ask = m.ask
    wants = [want for want in ask.wants if not want.out]
    own = pieces.period(ask)
    if ask.timed or ask.questions or own not in pieces.PERIODS or not wants:
        return ask
    want = wants[0]
    if want.name in pieces.READY or want.by or want.day or not (piece := pieces.piece(want.name)).daily or piece.about == "goal":
        return ask
    name = pieces.link_name(want)
    if piece.name == "lift" and not m.exercise(name):
        return ask
    logged, overs = _logged_on(m, name), list(pieces.PERIODS)
    return next((ask if over == own else replace(ask, over=over) for over in overs[overs.index(own):]
                 if _points_over(m, name, logged, over)[0] >= places.POINTS), ask)


def to_eat(user_id: int, ask: Ask, unsaid: Collection[str], today: date | None = None) -> dict | None:
    """The part of a card that says how much to eat (reads_worked.to_eat_part). unsaid: what is not to be brought up."""
    def work(s, user, today):
        m = _Moment(s, user, ask, today)
        m.unsaid = frozenset(unsaid)
        held = reads_worked.to_eat(m)
        return held and reads_worked.to_eat_part(m, held)
    return _open(user_id, work, today)


def _for_a_card(m: _Moment, drawings: list[pieces.Drawing]) -> dict:
    """What Shown has for a card alone. A figure that cannot be read is left out, and takes nothing else with it."""
    reads = [read for drawing in drawings for read in drawing.data]
    now = {pieces.read_name(r): held for r in reads if (held := m.tried("now", partial(_now, m, r), None))}
    goals_ = [(_about(m, g), g) for g in m.known("goal_numbers", ())]
    return {"now": now, "periods": {name: held for name in now if (held := m.tried("periods", partial(_periods, m, name), None))},
            "level": m.level, "each": m.each,
            "not_whole": {name: m.tried("not whole", partial(m.not_whole, name), {}) for name in m.each if pieces.piece(name.partition(":")[0]).daily == "amount"},
            "targets": m.tried("targets", lambda: m.held, None), "growing": m.tried("growing", lambda: m._growing, frozenset()),
            "open": m.tried("open", lambda: compare.still_open(m.s, m.user, m.each, today=m.today), frozenset()),
            "open_goals": tuple((of, m.said(of) if of else g["label"], g) for of, g in goals_),
            "limits": tuple(m.known("limits", ()))}


def shown(user_id: int, ask: Ask, *, card: bool = False, today: date | None = None) -> Shown | dict:
    """card: with what only a card has. today: the day its answer had."""
    def work(s, user, today):
        m = _Moment(s, user, ask, today)
        m.by = "claude" if card else "web"
        title, lead, drawings = _drawn(m, True)
        own = replace(ask, over=None)
        own_first = m.period(own)[0] if ask.over is not None and pieces.period(own) is None else None
        headed = {e["heading"] for d in drawings for r in d.data for e in r.entries or () if e["kind"] in EXERCISED}
        more = _for_a_card(m, drawings) if card else {}
        return Shown(title, lead, drawings, m.start, m.last, own_first, today,
                     users.now_for(user).strftime("%H:%M"), {x: m.link(x) for x in headed if x}, m.under,
                     m.whole.paragraphs if m.whole and lead == m.whole.summary else (), m.holes, _weighed(m), m.went, _sets_asked(m, drawings),
                     {pieces.read_name(r): _upper(" since ".join(went)) for d in drawings for r in d.data if (went := _along(m, r))}, **more)
    return _open(user_id, work, today)


def read(user_id: int, ask: Ask, *, page: bool) -> tuple[str, str, list[pieces.Drawing]] | dict:
    return _open(user_id, lambda s, user, today: _drawn(_Moment(s, user, ask, today), page))


# ================================================================ the answer in words

def _thing(m: _Moment, name: str) -> str:
    """The name of what a link name is of, without its day and what it is compared by."""
    return m.said(re.sub(r":\d{4}-\d\d-\d\d$", "", name.partition("~")[0]))


def _named(m: _Moment, asked_: str, read: Read) -> Read:
    """An answer's sentence is read with no heading over it, so a piece's own empty sentence begins with the name of the
    thing unless it holds it: Bench Press: No sets of it logged yet. So does the one of a thing beside what was asked that
    could not be read. The sentence stays whole, as an answer holds every one its page has. The page has the name as a
    heading."""
    if read.state == "failed" and not read.says and pieces.read_name(read) != asked_:
        return replace(read, says=(f"{read.said}: {pieces.FAILED}",))
    empty = read.piece.empty
    if read.says[:1] != (empty,) or read.piece.name in pieces.READY:
        return read
    name = _thing(m, pieces.read_name(read)) if "~" in (read.which or "") else read.said
    return read if name.casefold() in empty.casefold() else replace(read, says=(f"{name}: {empty}", *read.says[1:]))


def _summary(m: _Moment, name: str, reads: list[Read], first: str) -> str:
    """The first sentence of an answer, by itself. The two that a page says under a heading get the name of the thing."""
    if first == pieces.FAILED:
        return f"{next(r.said for r in reads if r.state == 'failed')}: {first}"
    return f"{_thing(m, name)}: Nothing logged yet." if first == pieces.NOTHING else first


def lines(read: Read, today: date, *, points: bool, notes: bool = True, aside: bool = False) -> tuple[str, ...]:
    """Everything a Read prints, as sentences: what it says, then the rest of an answer. points: those of its line too, for a
    thing named by itself. notes: its entries' own, in the person's words. aside: what an assistant alone is given too."""
    says = list(read.says) or ([pieces.FAILED if read.state == "failed" else read.piece.empty] if read.state != "ready" else [])
    says += (*read.rest, *(read.aside if aside else ()))
    if rows := _rows_said(" ".join(says), read.groups):
        says.append(rows)
    for e in read.entries or ():
        words = noted(e["text"], e.get("note") if notes else None)
        if words:
            says.append((f"{e['heading']}: " if e["heading"] else "") + words.rstrip(".") + ".")
    if points and pieces._runs(read):
        for label, marks in read.series:
            name = read.said + (f", {label}" if label else "")
            says.append(f"{name}, from the day given: " + ", ".join(
                f"{formatting.days(p[0], p[0], today)} {p[2]}" for p in marks if p[1] is not None) + ".")
    return tuple(says)


def _size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "surrogatepass"))


def _first_words(reads: list[Read], today: date) -> str | None:
    """The first sentence of all of them, in Spotter's words alone: a note is the person's, and no summary quotes it."""
    return next((x for r in reads for x in lines(r, today, points=False, notes=False)), None)


def _all_lines(show: str, reads: list[Read], today: date, *, points: bool, aside: bool) -> list[str]:
    """What the Reads of one thing say, each text once, and once for each goal: its sentences do not name it, so two goals that
    are both reached both say so. A comparison's sentences all come before the points of its lines."""
    whole = [lines(r, today, points=points, aside=aside) for r in reads]
    if "~" in show:
        firsts = [len(lines(r, today, points=False, aside=aside)) for r in reads]
        whole = [*(x[:n] for x, n in zip(whole, firsts)), *(x[n:] for x, n in zip(whole, firsts))]
        return list(dict.fromkeys(x for part in whole for x in part))
    whose = [pieces.read_name(r) if r.piece.name == "goal" else "" for r in reads]
    return [x for _, x in dict.fromkeys((name, x) for name, part in zip(whose, whole) for x in part)]


CUT = "The rest of this does not fit in one answer. The page has it, and it can be asked for alone over a shorter time."
LEFT_OUT = "Where each began, and what changes it, is left out so that the rest fits: it comes with one asked for by its name."
ONE_SENTENCE = 250  # bytes


def _fitting(show: str, reads: list[Read], today: date, ready: bool, room: int, whole: review.Review | None = None) -> dict:
    """One thing's result in the bytes there are: without its points when they do not fit, then without what stands aside, then
    as many whole sentences as do. The last two say so. whole: the review these are of. What it never cuts stands, however
    little room there is."""
    for points, aside in ((True, True), (False, True), (False, False))[ready:]:
        left = [LEFT_OUT] if not aside and any(r.aside for r in reads) else []
        out = {"show": show, "says": [*_all_lines(show, reads, today, points=points, aside=aside), *left]}
        if _size(out) <= room:
            return out
    kept, room = [], room - _size({"show": show, "says": [CUT]})
    for text in out["says"]:
        if stays := bool(whole) and text == whole.summary:
            text = whole.within(lambda held, most=room: _size(held) < most)
        room -= _size(text) + 1
        if room < 0 and not stays:
            break
        kept.append(text)
    return {"show": show, "says": [*kept, CUT]}


def _least(show: str, whole: review.Review | None) -> int:
    """The bytes kept for a result before those ahead of it are fitted: one sentence of it, and of a review all that is never
    cut from one."""
    return max(ONE_SENTENCE, _size({"show": show, "says": [whole.within(lambda text: False), CUT]}) + 1 if whole else 0)


def _compare_note(ask: Ask, none: set[str]) -> str | None:
    """How to compare two things that were named side by side: the first pair, in the order named, that can be. none: the
    link names of things with nothing logged."""
    if any(w.by for w in ask.wants):
        return None
    wants = [w for w in ask.wants if not w.out and w.day is None and w.name not in pieces.READY and pieces.link_name(w) not in none]
    for at, a in enumerate(wants):
        for b in wants[at + 1:]:
            for x, y in ((a, b), (b, a)):
                if pieces._by(pieces.link_name(x), pieces.link_name(y)):
                    return f"To compare them, send {_asked_as(x)} by {_asked_as(y)}."
    return None


def _asked_as(want: Want) -> str:
    """A thing as show takes it: Spotter's own name for it, or, for one of the person's own, its link name."""
    row = exercises.BY_KEY.get((want.which or "").replace("-", "_"))
    if want.which is None:
        return want.name.replace("-", " ")
    return row.name if row else pieces.CATEGORIES[want.which][:2][-1] if want.which in pieces.CATEGORIES else pieces.link_name(want)


PERIODS_READ = "over takes 4w, 12w, 1y, all, this month, last week, June 2026 or since 1 June"


def missed_note(missed: Iterable[dict], used: str = "") -> str | None:
    """What pieces.named could not read, each with what to do about it, or its nearest names. used: the days that were taken
    in place of a period that was not read, in words; "" when they are days that were asked for."""
    out = []
    for miss in missed:
        if miss["field"] in ("over", "on") and not miss.get("why"):
            instead = f" The figures are {used}, which was not asked for." if used else ""
            if miss["field"] == "on":
                out.append(f"Not read: {miss['name']}.{instead} The first day comes before the last, and is not after today.")
                continue
            out.append(f"Not read: {miss['name']}.{instead} {PERIODS_READ}, and certain days go in from_date and to_date.")
            continue
        near = f" {miss['why']}" if miss.get("why") else f" Nearest: {', '.join(miss['nearest'])}." if miss["nearest"] else ""
        out.append(f"{miss['name']}: {pieces.FAILED}" if miss.get("failed") else f"Not read: {miss['name']}.{near}")
    return " ".join(out) or None


def _read_to(m: _Moment) -> date:
    """The last day that anything in an answer is read to: for each thing, its own day, that of the other days it is set
    against, or the period's; for a question, the last day it names; and today for what is read of the whole record whatever
    time is said."""
    ever = {**reads_around.READERS, **due.READERS}

    def of(want: Want) -> date:
        by = want.by or ""
        if other := pieces.days_against(by):
            return max(m.last, other[1])
        return m.today if by and pieces.grouping(want.name, by) in ever else want.day or m.last
    return max([*(of(w) for w in m.ask.wants if not w.out),
                *(rules.to_date(sent.get("to_date")) or m.last for sent in m.ask.questions)], default=m.last)


def answer(user_id: int, sent: Ask, missed: Iterable[dict] = (), begin: Callable | None = None) -> dict:
    """sent: the ask, which goes over a longer time where it names none and its own is too short for a line (_long_enough).
    begin(moment) -> (out -> out): what goes beside the figures of a question (bears_on.begin), in the same snapshot."""
    def work(s, user, today):
        m = _Moment(s, user, sent, today)
        ask = m.tried("period", lambda: _long_enough(m), sent)
        m = m if ask is sent else _Moment(s, user, ask, today)
        beside = begin(m) if begin else None
        results, said, room = [], [], MAX_BYTES - KEEP_FREE
        held = _gather(m, False)
        none = {name for name, _, reads in held if all(r.state != "ready" for r in reads)}
        used = m.within if sent.on is None and sent.over is None else ""  # the subject's own period, that nobody sent
        texts = " ".join(filter(None, (*(pieces.NOT_KEPT[w] for w in ask.less), missed_note((*missed, *ask.unset), used),
                                       _compare_note(ask, none))))
        room -= _size(texts)
        for at, (name, ready, reads) in enumerate(held):
            reads = [_opened(m, _named(m, name, r)) for r in reads if r is not None]
            said.append(reads)
            show = reads[0].said if name.startswith(f"{pieces.QUESTION.name}:") and reads else name
            later = sum(_least(after, m.whole if after == "trends" else None) for after, _, _ in held[at + 1:])
            result = _fitting(show, reads, today, ready, room - later, m.whole if name == "trends" else None)
            room -= _size(result) + 1
            results.append(result)
        first = next((_summary(m, name, reads, _first_words(reads, today) or r["says"][0])
                      for (name, _, _), reads, r in zip(held, said, results) if r["says"]),
                     texts or "Nothing to say about what show names.")
        if m.whole and first == m.whole.summary:
            first = m.whole.within(lambda text: _size(text) < KEEP_FREE // 2)
        out = {"results": results, "from": m.start.isoformat(), "to": m.last.isoformat(),
               "summary": first if _size(first) < KEEP_FREE // 2 else "The sentences are under results."}
        days = [w.day or today for w in ask.wants if not w.out and (w.day or w.name == "day")]
        if ask.on is None and days and len(days) == sum(not w.out for w in ask.wants) and not ask.questions:
            out["from"], out["to"] = min(days).isoformat(), max(days).isoformat()  # days alone: no period was read
        try:
            out["links"] = {"view": links.view(pieces.query(ask))}
        except pieces.NoLink:
            texts = f"{texts} No link can show this in full.".strip()
        from app.services import import_history  # here, not above, as in trends: it would import imports, a writer
        texts = " ".join(filter(None, (texts, *m.hints, import_history.span_note(s, user.id, today, None, _read_to(m)))))
        if texts:
            out["note"] = texts
        if wishes := wants_kept.wishes(m.wants):
            out["wishes"] = wishes
        out = beside(_less(out, m.unsaid)) if beside else out
        lines = " ".join((*(line for row in out["results"] for line in row["says"]), *out.get("working_towards", ())))
        # beside where a goal stands, never its name alone: a person who asked not to hear of a miss gets no more than that
        if how := goals.how_said(g for g in m.known("goal_numbers", ()) if (g["plan_line"] or g["label"]).partition(". ")[0] in lines):
            out["note"] = " ".join(filter(None, (out.get("note"), how)))
        return out
    return _open(user_id, work)


def _less(out: dict, unsaid: frozenset[str]) -> dict:
    """An answer without its sentences about figures the person never wants brought up. What is left says nothing of it."""
    if not unsaid:
        return out
    results = [{**row, "says": says} for row in out["results"] if (says := subjects.without(row["says"], unsaid))]
    summary = subjects.without(out["summary"], unsaid) or next((row["says"][0] for row in results), "Nothing to say about what "
                                                               "show names.")
    note = subjects.without(out.get("note", ""), unsaid)
    return {name: held for name, held in {**out, "results": results, "summary": summary, "note": note}.items()
            if name != "note" or held}


SUBJECTS = {**dict.fromkeys(pieces.SESSIONS, "training"), "food_entry": "food", "bodyweight": "body", "measurement": "body"}


def notes_of(user_id: int, ask: Ask) -> dict:
    """What the person's notes are looked for by, beside the answer of an ask (memory.fitting): the one lift or activity all
    of it is about, else the one subject, by the entries each thing is made of. Of more than one, or of none: every note."""
    def work(s, user, today):
        m = _Moment(s, user, ask, today)
        names = {pieces.link_name(replace(w, by=None, day=None)) for w in ask.wants if not w.out}
        if len(names) == 1 and not ask.questions and (exercise := m.exercise(*names)):
            return {"exercise": exercise}
        held = [pieces.piece(name) for name in names]
        about = {"aims"} if held and all(p.name in ("goal", "goals") for p in held) else {
            SUBJECTS.get(kind) for p in held for kind in p.edits or ("",)}
        return {"subject": about.pop()} if len(about) == 1 and not ask.questions else {}
    return _open(user_id, work)


# ================================================================ the names of an ask

def finder(s, user, *, today: date, on: tuple[date, date] | None = None) -> pieces.Find:
    """find for pieces.named, on an open session: the lift or activity a word names, as get_progress finds it, and after
    pieces.SPELL what was going on under that name (spells.named), the latest first. A plain word
    that fits several is each of them the person logged, or its first with none. pieces.FindFailed when the record that
    would say so cannot be read, which is that name's alone. on: the days asked about, whose goals are those that stood on
    the last of them."""
    m = _Moment(s, user, Ask((), (), on or (today, today), None, (), False, None, False), today)

    def goal(text: str) -> list[str]:
        held = (*m.goal_numbers, *m.limits)
        out = [f"goal:{g['goal_id']}" for g in held if (about := _about(m, g)) == text or (
            text.partition(":")[2] in pieces.CATEGORIES and g.get("exercise") in compare.names(text.partition(":")[2]))]
        return out or [f"goal:{g['goal_id']}" for g in held if rules.words_key(g["label"]) == rules.words_key(text)]

    def look(word: str) -> list[str]:
        if rules.name_key(word) in {rules.name_key(said) for said in ("kind of day", *shapes.finds())}:
            return ["days-said"]
        if rules.name_key(word) in {rules.name_key(said) for kind in shapes.of(shapes.EVENT) for said in (kind.noun, *kind.finds)}:
            return ["events"]
        if word.startswith("goal:"):
            return goal(word.removeprefix("goal:"))
        only, plain, candidates = rules.find_exercise(word, m.exercise_names)
        if only is None and plain is None:
            return happened.named(s, user.id, word)
        logged = {}
        if only is None:
            with s.begin_nested():
                logged = lifts.last_logged(s, user.id, list(candidates))
        found = [only] if only else [c for c in candidates if c in logged] or list(candidates[:1])
        return [link for x in found if (link := m.link(x))]

    def spell(word: str) -> list[str]:
        return [x.ref for x in spells.named(spells.compared(s, user, today=today), word, today=today)]

    def every(word: str) -> list[str]:
        return spells.kinds(spells.compared(s, user, today=today), word)

    def scale(word: str) -> list[str]:
        if ours := {**{name.casefold(): name for name in pieces.SCALES}, **grades.NAMED}.get(word):
            return [ours]
        held = context_activity.climbs_over_time(s, user.id, None, None)
        return list(dict.fromkeys(text for _, text, *_ in held if rules.words_key(text) == rules.words_key(word)))

    def find(word: str) -> list[str]:
        try:
            if word.startswith(pieces.SCALE):
                return scale(word.removeprefix(pieces.SCALE))
            if word.startswith(pieces.LABEL):
                return reads_labels.named(s, user.id, word.removeprefix(pieces.LABEL), today)
            if word.startswith(pieces.EVERY):
                return every(word.removeprefix(pieces.EVERY))
            return spell(word.removeprefix(pieces.SPELL)) if word.startswith(pieces.SPELL) else look(word)
        except Exception as error:  # noqa: BLE001 - as _gather: whatever it was, the other names are still read
            log_.error("A name could not be looked up: %s.", type(error).__name__)
            raise pieces.FindFailed("The record could not be read.") from error
    return find


def asked(user_id: int, show, over=None, on: tuple[date, date] | None = None) -> tuple[Ask, list[dict]] | dict:
    """What an assistant sent as an ask, and what in it could not be read. A period in words is read first (app.times), in
    over and in show; a name of the person's own that holds one stays a name."""
    def work(s, user, today, on=on):
        if on is not None and on[0] <= today < on[1]:  # 1 to 31 December, asked on the 17th: up to today
            on = (on[0], today)
        return times.asked(show, over, on, lambda days_: finder(s, user, today=today, on=days_), today=today,
                           pounds=users.units_for(user).weight == "lb")
    return _open(user_id, work)
