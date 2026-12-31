"""The field list: every area get_data reads and every field in it, as data (contract data-on-request.md).

Both what_is_logged and get_data read AREAS and nothing else names an area or a field: a later area is a table, its
loader and its Field entries; a later field is a column and one Field (the scaling rule). Every rule an area or a
field has is a hook here (R9): a row's own quantity, the quantity of each total, a guard on a total, a ratio avg, the
divisor of per_day, how a filter value is matched and refused, whether a field is a default column, a group's key and
shown cell, a fan, which groups an area takes, its own days logged, its default order and the goals that ride with
it. app/services/data.py holds no area's or field's name: the words it shares with a field live here (ROW_KEYS,
FIELD_COLUMNS, PERIOD_CELLS, TIME_GROUPS, SUMMARY_AREAS).

A Row is a plain dict: date (the stored date), id, and each field's stored inputs. A loader takes (session, user,
first day, last day), either end None for open, and returns the person's live rows, deleted ones left out, an entry
dated after today counted as today's (metrics.on_or_before), in a fixed number of statements whatever the rows. Its
reads are kept on the session (session.info) for the call (kept), so the days area reads each table once.
first_day is where the record begins, for whatever goes over all there is.

what_is_logged reads no row of what it only counts: an area's alike hook has the database count the rows that are one in all
that is said of them, and gives one of each sort (Alike). The fields read those as they read a row, so whether a row holds a
value, and by what name, is worked out in one place.

What a person said of a set, a workout, a cardio entry or a climb is a field too, one for each row of shapes.DETAILS (_said_of),
read from its entry's details. With nothing said its value is None, never 0 and never false. Such a field has its missing words:
what_is_logged names it only for a person who has one, get_data shows it unasked only beside a row that has one, and an answer
that rests on it says for how many rows it was given. A set counts by lifting.share: a warm-up is in no count of sets and no
volume, and a set of one side is a half.

Every number field takes a filter (filter_value): one figure, or from and to, in the unit of the name it is sent under, held to
the number as it is shown.

Every stored weight is kg and every distance km; a field's value is in stored units. Its column name follows the
person's units (column): weight_kg or weight_lb, distance_km or distance_mi, speed_kmh or speed_mph, pace_per_km or
pace_per_mi. Either name finds the field (field_named, R3).

INTERNAL_COLUMNS names each area table's columns no field reads, and OTHER_TABLES every table no area reads, with
why: a test holds the two and the fields' columns to app/models.py.
"""

import dataclasses
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import partial
from types import MappingProxyType, SimpleNamespace
from typing import NamedTuple

from sqlalchemy import BigInteger, Select, String, and_, case, cast, exists, func, literal, or_, select, union_all
from sqlalchemy.orm import Session

from app import (day_rules, details, exercises, formatting, grades, lifting, measure_store, metrics, pieces, rules, shape_store, shapes,
                 users)
from app.fitness_store import (
    ActivityCardio as CardioEntry, ActivityClimb as Climb, ActivitySession as LiftSession, ActivitySet as LiftSet,
    FoodLog as FoodEntry, FoodSaved as SavedFood, PlanGoal as Goal,
)
from app.look_store import PersonLook
from app.models import FOOD_SOURCES, MEALS, Exercise, UsdaFood, User
from app.services import amounts, body, days, happened, holding, own_looks, taken, things, tracked
from app.services.common import own
from app.services.goals import DAILY_AMOUNTS, KINDS as GOALS, KINDS_NOW
from app.thing_store import Amount, Tally, Thing, link
from app.weight_store import Weight
from migrations.things_v1 import HOLDERS, SORTS, SOURCES

Row = dict

# ---------------------------------------------------------------- the words data.py shares with a field (R9)

ROW_KEYS = ("date", "id")
FIELD_COLUMNS = ("field", "meaning", "unit", "from", "totals", "filter", "group", "filled")
PERIOD_CELLS = ("days", "days_logged")
TIME_GROUPS = ("day", "week", "month")
# what_is_logged's summary counts these.
SUMMARY_AREAS = ("lift_sessions", "cardio", "climbs", "weigh_ins", "measurements", "food", "days_said", "events", "numbers",
                 "taken")
WINDOW = 28  # the days of a range left out, and what_is_logged's windows
TOTALS = ("sum", "avg", "max", "min", "count", "per_day", "share")
T = ("sum", "avg", "max", "min", "per_day", "share")  # every total beside count


# ---------------------------------------------------------------- the query a hook sees

@dataclass(frozen=True)
class Query:
    """A call's checked inputs: the area, the fields shown, the filters as matched (a field's base name to a frozenset
    of names or a bool), the groups, the totals as (field, total) in the order sent, the range, today and the
    person's units."""

    area: str
    fields: tuple[str, ...]
    filters: dict
    groups: tuple[str, ...]
    totals: tuple[tuple[str, str], ...]
    start: date
    end: date
    today: date
    units: formatting.Units


# ---------------------------------------------------------------- the two shapes

@dataclass(frozen=True)
class Field:
    name: str                 # the base name: weight_kg, distance_km, speed_kmh, pace_per_km, kcal
    meaning: str              # one line, model-read: what_is_logged gives it
    quantity: str | None      # the formatting quantity a value is shown at; None for text, ids, dates, bools
    unit: str | None          # weight, distance, speed, pace (the name and value follow the person's units),
    # a fixed unit word (kcal, min, bpm, %, g), or None
    stored: bool              # stored, or derived at read time
    totals: tuple[str, ...]   # beside count, which every field takes
    filter: bool              # a number field takes one whatever is said here, matched by _span (__post_init__)
    group: bool
    columns: tuple[str, ...]  # the stored columns it reads, "table.column": what the tie test checks
    value: Callable[[Row], object]   # the value on a row, in stored units (kg, km, minutes)
    row_quantity: Callable[[Row], str] | None = None   # a quantity per row: measurements.value, by its unit
    ratio: tuple[str, str] | None = None   # avg as sum(first) / sum(second) over rows holding both
    per_day_by: str = "area"  # area: divide by days_logged; rows: by the days this field's rows hold (R10)
    guard: Callable[[str, Query], dict | None] | None = None   # a refusal for a total in this query, or None
    fan: Callable[[Row], list[tuple[str, float]]] | None = None   # several keys a row, each with its weight (R13)
    weighted: bool = False    # under a fanned group, sum and per_day multiply by the fan's weight, share of those
    match: Callable[[object], tuple[object, dict | None]] | None = None   # a filter value to its stored form
    default: bool = True      # a default column with no fields sent, one of missing where a row here has it
    key: Callable[[Row], object] | None = None      # a group's key when it is not value
    shown: Callable[[list[Row]], object] | None = None   # a group's cell from its rows
    total_quantity: dict[str, str] = field(default_factory=dict)   # total to quantity; else the field's
    # The totals that go by whole days of what adds up through a day: some days are out of them (Area.counts). grows:
    # whether a row is of such a thing, for a field that holds several.
    by_day: tuple[str, ...] = ()
    grows: Callable[[Row], bool] = lambda row: True
    of_training: bool = False  # what is done in workouts: a day of training said with no details may have held some
    # A filter's matched value narrowed by the person's own rows, all time, after the load (data._narrowed): a plain
    # word on family takes the families of the candidates this person logged (exercise-list.md R18).
    narrow: Callable[[object, list[Row]], object] | None = None
    holds: Callable[[object, Row], bool] | None = None   # whether a row passes the matched filter, when not by value
    rank: Callable[[Row], object] | None = None      # what a row stands by in an order, when it is not its value. A Last
    # stands in none
    ranked: Callable[[Sequence[Row]], str | None] | None = None   # what an answer in this field's order says of it
    spelled: Callable[[list[Row], object], object] | None = None   # shown, for a fan: a key's cell from the rows that have it
    # The rows its names are counted over, each with how many, when they are not the area's own (Area.alike).
    named: Callable[[Session, User], list[tuple[Row, int]]] | None = None
    missing: str = ""         # of what a person may leave unsaid (shapes.DETAILS, a climb's tries): how it is said that nobody gave it
    miles: tuple[str, float] | None = None   # for who reads miles: the unit's word, and how many of unit it holds
    owed: bool = False        # every row has one to give: a row with none is one nobody knows, and a total says how many
    guessed: Callable[[Row], float] | None = None   # how much of a row's value is an estimate, of a field that can hold one
    placed: Callable[[Row], bool] | None = None   # whether a row stands under this field's value, as a group or a filter, by an estimate
    warm_ups: Callable[[Row], int] | None = None   # how many warm-ups of a row are not in the value

    def __post_init__(self):
        if is_number(self):
            object.__setattr__(self, "filter", True)
            object.__setattr__(self, "match", partial(_span, self))


@dataclass(frozen=True)
class Area:
    name: str
    meaning: str
    noun: tuple[str, str]     # the summary's words, one and many
    count_field: str          # the field that counts rows
    tables: tuple[str, ...]   # the tables it reads
    load: Callable[..., Sequence[Row]]  # (session, user, first day or None, last or None); one that a review names what is
    # logged by takes the answer's own today after them, so that no answer reads the clock twice
    fields: tuple[Field, ...]
    groups: tuple[str, ...] = TIME_GROUPS   # the time groups it takes
    ranged: bool = True       # False: every live row whatever the range; its loader counts in range
    logged_days: Callable[[Session, User, date | None, date | None], set[date]] | None = None
    order: tuple[str, ...] = ("-date", "-id")   # the default order of rows
    goals: Callable[[list[dict], Query], list[dict]] = lambda numbers, query: []
    goal_kinds: tuple[str, ...] = ()   # the goal kinds its goals hook can give: no other goal is read for it
    entries_are_days: bool = False     # what_is_logged counts its days with any entry as its entries
    # The days out of the totals that go by whole days (Field.by_day), and those of nothing eaten: days.food's answer.
    counts: Callable[[Session, int, date, date, date], days.Counted] = lambda *_: days.Counted()
    # (the days logged, counts) of the one thing a query is of, where each thing here has days of its own. None: it is of several.
    of_one: Callable[[Session, User, Query], tuple[set[date], days.Counted] | None] = lambda *_: None
    shape: str | None = None   # the shape (shapes.py) its rows are of, where its table keeps several
    of_training: bool = False  # its entries are done in workouts: a day of training said with no details may have held one
    to_come: bool = False      # an entry dated after today is one to come, and is not today's
    # Every live row there is, counted by the database, one of each sort. None: load gives few enough to count here.
    alike: "Callable[[Session, User, date], list[Alike]] | None" = None
    entry: Callable[[Row], bool] = lambda row: True   # whether a row is one of what_is_logged's entries
    # What show calls the thing a row is of, where the area holds several. None: every row is of the one its noun says.
    called: Callable[[Row], str] | None = None
    # The statement that counts those of its entries a time of day is kept for. None: a row of it is of no moment, as a set has
    # its workout's, and what is said of a day is of all of it.
    timed: "Callable[[User, date], Select] | None" = None
    # What a total here cannot tell from its rows alone, in words, of (the session, the user, the query, the rows it is of).
    unsaid: Callable[[Session, User, Query, Sequence[Row]], str | None] = lambda *_: None


# ---------------------------------------------------------------- names and units

_SWAPS = {"weight": ("_kg", "_lb"), "distance": ("_km", "_mi"), "speed": ("_kmh", "_mph"),
          "pace": ("_per_km", "_per_mi")}
OTHER_UNITS = formatting.Units("lb", "mi")  # those a field's other name is in


def _swap(f: Field) -> tuple[str, str] | None:
    """How the field's name ends in the units it is stored in, and in the other ones. None for a field with one name."""
    ends = (f"_{f.unit}", f"_{f.miles[0]}") if f.miles else _SWAPS.get(f.unit)
    return ends if ends and f.name.endswith(ends[0]) else None


def _converted(f: Field, units) -> bool:
    if f.unit == "weight":
        return units.weight == "lb"
    return (f.unit in _SWAPS or f.miles is not None) and units.distance == "mi"


def column(f: Field, units) -> str:
    """The field's name in the person's units: weight_lb on a lb account."""
    return names_of(f)[-1] if _converted(f, units) else f.name


def names_of(f: Field) -> tuple[str, ...]:
    """Every name the field answers to: its base name and, for a field in units, the other unit's (R3)."""
    ends = _swap(f)
    return (f.name,) if ends is None else (f.name, f.name[:-len(ends[0])] + ends[1])


def field_named(area: Area, name) -> Field | None:
    """The area's field of this name, in either unit."""
    if not isinstance(name, str):
        return None
    return next((f for f in area.fields if name in names_of(f)), None)


def said_in(area: Area, rows: Sequence[Row]) -> list[Field]:
    """The fields of what a person said (Field.missing) that one of these rows has."""
    return [f for f in area.fields if f.missing and any(f.value(row) is not None for row in rows)]


def unit_word(f: Field, units) -> str | None:
    """The field's unit in the person's units, as what_is_logged gives it."""
    if f.unit == "weight":
        return formatting.unit_word("weight", units)
    if f.unit in ("distance", "speed"):
        return formatting.unit_word(f.unit, units)
    if f.unit == "pace":
        return "m:ss per " + formatting.unit_word("distance", units)
    return f.miles[0] if f.miles and _converted(f, units) else f.unit


def is_pace(f: Field) -> bool:
    """A pace is text, m:ss, and sorts by its minutes."""
    return f.unit == "pace"


def is_number(f: Field) -> bool:
    return f.quantity is not None or f.row_quantity is not None


def number(f: Field, value, quantity: str, units):
    """A stored value of the field as a cell: at its step in these units, a pace as m:ss."""
    if is_pace(f):
        return formatting.show(value, quantity, unit=False, units=units)
    if f.miles and _converted(f, units):
        value /= f.miles[1]
    return formatting.shown_number(value, quantity, units=units)


# ---------------------------------------------------------------- filter values (the refusal table's words)

NAME_FIX = "Send one name or a list of names, or leave the filter out."


def as_sent(value) -> str:
    """A refused value as JSON writes it, cut by rules.quote, in single quotes when it is text: 5, 'yes', [1].
    Security part 2, D8: the text is built a piece at a time and stops once it is longer than rules.quote shows, so a
    huge value is never written out whole; what is shown is the same as from the whole text."""
    if isinstance(value, str):
        return f"'{rules.quote(value)}'"
    try:
        pieces, length = [], 0
        for piece in json.JSONEncoder(ensure_ascii=False).iterencode(value):
            pieces.append(piece)
            length += len(piece)
            if length > rules.QUOTE_MAX:  # enough for quote to cut it as it would cut the whole
                break
        text = "".join(pieces)
    except (TypeError, ValueError):
        text = repr(value)
    return rules.quote(text)


class Span(NamedTuple):
    """What a filter holds a number field to: the name it was sent under, whose unit the figures are in, and the least and
    the most, None for an open end. One figure is both. A pace's are in seconds."""
    name: str
    low: float | None
    high: float | None


def filter_value(f: Field, name: str, value) -> tuple[object, dict | None]:
    """A filter's value, sent under this name of the field, as it is matched, or the refusal."""
    return f.match(value, name) if is_number(f) else f.match(value)


ENDS = ("from", "to")


def _span(f: Field, value, name: str = "") -> tuple[Span | None, dict | None]:
    """The one rule of every number field: a figure, or from and to, either left out for open. name: the one it was sent
    under, when it is not the field's own."""
    name = name or f.name
    first, last = ('"5:00"', '"6:30"') if is_pace(f) else ("5", "8")
    kind = "a time as m:ss" if is_pace(f) else "a number"

    def refused(why: str) -> tuple[None, dict]:
        return None, rules.error("invalid_field", f"filters.{name} {why}.", (
            f"Send {name} as {kind}, such as {first}, or as {{\"from\": {first}, \"to\": {last}}} with either left out."))
    sent = value if isinstance(value, dict) else dict.fromkeys(ENDS, value)
    if any(key not in ENDS for key in sent):
        return refused(f"takes from and to, not {as_sent(next(key for key in sent if key not in ENDS))}")
    ends = []
    for key in ENDS:
        end = sent.get(key)
        blank = end is None or isinstance(end, str) and not end.strip()
        ends.append(None if blank else _seconds(end) if is_pace(f) else rules.to_float(end))
        if not blank and ends[-1] is None:
            return refused(f"takes {kind}, or from and to, not {as_sent(end)}")
    low, high = ends
    if low is None and high is None:
        return refused("holds neither from nor to")
    if low is not None and high is not None and low > high:
        return refused(f"has from {as_sent(sent['from'])} above to {as_sent(sent['to'])}")
    return Span(name, low, high), None


def _seconds(text) -> int | None:
    """A pace as it is shown, m:ss, in seconds, or None."""
    minutes, _, seconds = text.strip().partition(":") if isinstance(text, str) else ("", "", "")
    if not (minutes.isascii() and minutes.isdecimal() and len(minutes) < 6 and seconds.isascii() and seconds.isdecimal()
            and len(seconds) == 2 and seconds < "60"):
        return None
    return int(minutes) * 60 + int(seconds)


def outside(f: Field, held: Span) -> Callable[[Row], float | None]:
    """How far a row's number is outside the span, 0 inside it and None with no number: judged on the number as it is shown in
    the unit of the span's name, so that a figure read in an answer finds its own rows."""
    units = OTHER_UNITS if held.name != f.name else formatting.KG_KM
    low, high = (-float("inf") if held.low is None else held.low), (float("inf") if held.high is None else held.high)
    known: dict[tuple, float] = {}
    whole: dict[str, float] = {}  # a stored 1 of each quantity, in the shown unit

    def far(row: Row) -> float | None:
        value = f.value(row)
        if value is None:
            return None
        quantity = f.row_quantity(row) if f.row_quantity else f.quantity
        if quantity not in whole:
            whole[quantity] = (f.miles and _converted(f, units) and 1 / f.miles[1]) or formatting.convert(
                1, quantity, units) * (60 if is_pace(f) else 1)
        about = value * whole[quantity]  # no field is shown at a step over 1, so past 1 from an end the shown one is there too
        if low + 1 < about < high - 1:
            return 0
        if about < low - 1 or about > high + 1:
            return max(low - about, about - high)
        if (value, quantity) not in known:
            shown = number(f, value, quantity, units)
            shown = _seconds(shown) if is_pace(f) else shown
            known[value, quantity] = max(low - shown, shown - high, 0)
        return known[value, quantity]
    return far


def passes(f: Field, held) -> Callable[[Row], bool]:
    """Whether a row passes a filter on this field, its value as filter_value matched it."""
    if isinstance(held, Span):
        far = outside(f, held)
        return lambda row: far(row) == 0
    if f.holds is not None:
        return lambda row: f.holds(held, row)
    if f.fan is not None:
        return lambda row: any(key in held for key, _ in f.fan(row))
    if isinstance(held, bool):
        return lambda row: f.value(row) is held
    return lambda row: (f.key or f.value)(row) in held


def _sent_names(where: str, value) -> tuple[list[str] | None, dict | None]:
    """A name or a list of names, or the shape refusal."""
    if isinstance(value, str):
        return [value], None
    if isinstance(value, list) and not value:
        return None, rules.error("invalid_field", f"{where} holds no names.", NAME_FIX)
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return value, None
    return None, rules.error("invalid_field", f"{where} takes a name or a list of names, not {as_sent(value)}.",
                             NAME_FIX)


def _each(where: str, one: Callable[[str], tuple[str | tuple[str, ...] | None, dict | None]], most: int):
    """A match hook: every name through one, every refusal at once. one may give several names for one sent: a
    plain word's candidates. Security part 2, D8: each name once, in the order sent, and no more refusals than most,
    the number of values the filter can name."""
    def match(value) -> tuple[frozenset | None, dict | None]:
        names, err = _sent_names(where, value)
        if err:
            return None, err
        found, errors, seen = set(), [], set()
        for name in names:
            if name in seen:  # D8: an exact repeat is dropped, as the loop reaches it
                continue
            seen.add(name)
            hit, problem = one(name)
            if problem:
                errors.append(problem)
                if len(errors) >= most:  # D8: no more bad names than the filter can name
                    break
            elif isinstance(hit, tuple):
                found.update(hit)
            else:
                found.add(hit)
        return (None, rules.combine(errors)) if errors else (frozenset(found), None)
    return match


def on_list(field_name: str, names: list[str], kind: str = "lift"):
    """exercise, exercises and activity: rules.find_exercise over their list, unknown_exercise on a miss. A plain
    word that is not a name, such as squat, is a read (contract exercise-list.md, decision 4): it takes every one of
    its candidates, so the rows hold every candidate the person logged, and with none logged, none. The person's own
    exercises of the kind join the list (rules.OWN, loaded by the read), and their own names reach them."""
    def one(name):
        pool = names + _own_names(kind)
        hit, word, candidates = rules.find_exercise(name, pool)
        if hit or word:
            return hit or candidates, None
        return None, rules.unknown_exercise(name, pool, f"filters.{field_name}: ")
    return _each(f"filters.{field_name}", one, len(names))


def _own_names(kind: str) -> list[str]:
    """The person's own exercises of this kind that a matcher may reach (rules.OWN): none when nothing is loaded."""
    return [r.name for r in rules.OWN.get().rows.values() if r.kind == kind and not r.hidden]


def one_of(field_name: str, word: str, options) -> Callable:
    """category, region, muscle and source: case and outer spaces forgiven, against their list."""
    by_key = {o.casefold(): o for o in options}

    def one(name):
        hit = by_key.get(name.strip().casefold())
        if hit:
            return hit, None
        return None, rules.error("invalid_field", f"{word} '{rules.quote(name)}' is not a {word}.",
                                 f"Use one of: {', '.join(options)}.")
    return _each(f"filters.{field_name}", one, len(options))


def _kind(name):
    return rules.match_kind(name)


def _meal(name):
    hit, err = rules.match_meal(name, "filters")
    return (hit, None) if err is None else (None, {**err, "fix": f"Use one of: {', '.join(MEALS)}."})


def true_or_false(field_name: str):
    def match(value):
        if isinstance(value, bool):
            return value, None
        return None, rules.error("invalid_field", f"filters.{field_name} takes true or false, not {as_sent(value)}.",
                                 f"Send {field_name} as true or false, or leave it out.")
    return match


# ---------------------------------------------------------------- reading the tables

def _range(column_, start: date | None, end: date | None, today: date) -> list:
    """Both ends taken, None open; an entry dated after today is today's, so a range ending today has no upper end."""
    conditions = []
    if start is not None:
        conditions.append(column_ >= start)
    if end is not None and end < today:
        conditions.append(column_ <= end)
    return conditions


def kept(s: Session, user: User, today: date, key: tuple, read: Callable[[], object]):
    """A read kept on the session for the call, so each table is read once. It is one person's, as of one day of theirs, and
    nobody can change it (_fixed). No session writes and keeps a read: each answer that comes here opens one of its own."""
    held, key = s.info.setdefault("data_reads", {}), (user.id, today, *key)
    if key not in held:
        held[key] = _fixed(read())
    return held[key]


def _fixed(value):
    """A read as it can only be looked at: its lists as tuples, and its dicts as views that take no change."""
    if isinstance(value, list):
        return tuple(map(_fixed, value))
    return MappingProxyType(value) if isinstance(value, dict) else value


def first_day(s: Session, user: User, *, today: date) -> date | None:
    """The first day anything is known of, and None for a record of nothing: of every kind of entry, and of what the person
    said of a day. One dated after today is today's."""
    dated = [*days.RECORDS.values(), Weight, measure_store.Event, FoodEntry, shape_store.DayFact]
    first = kept(s, user, today, ("first day",), lambda: min(filter(None, s.scalars(union_all(*(
        select(func.min(m.date)).where(m.user_id == user.id, m.deleted_at.is_(None)) for m in dated)))), default=None))
    return first and metrics.on_or_before(first, today)


def _live(model, user: User, start=None, end=None, today: date | None = None) -> tuple:
    """The person's entries of a table, deleted ones left out, in a range or all there are."""
    return (model.user_id == user.id, model.deleted_at.is_(None), *(_range(model.date, start, end, today) if today else ()))


def _lifting(s: Session, user: User, start, end) -> Sequence[tuple]:
    """Every live session in range with its sets and lifts, in one statement: (session id, date, notes, set id, set
    number, weight, reps, time_s, distance_m, lift, category, the session's details, the set's), a session with no set once
    with nulls."""
    today = users.today_for(user)

    def read():
        return list(s.execute(
            select(LiftSession.id, LiftSession.date, LiftSession.notes, LiftSet.id, LiftSet.set_number,
                   LiftSet.weight_kg, LiftSet.reps, LiftSet.time_s, LiftSet.distance_m, Exercise.name,
                   Exercise.category, LiftSession.details, LiftSet.details)
            .outerjoin(LiftSet, LiftSet.session_id == LiftSession.id)
            .outerjoin(Exercise, Exercise.id == LiftSet.exercise_id)
            .where(*_live(LiftSession, user, start, end, today))
            .order_by(LiftSession.id, LiftSet.id)))
    return kept(s, user, today, ("lifting", start, end), read)


def load_sets(s: Session, user: User, start, end) -> list[Row]:
    rows = [{"date": d, "id": set_id, "session_id": sid, "exercise": lift, "category": category,
             "set_number": number, "weight_kg": weight, "reps": reps, "time_s": time_s, "distance_m": distance_m,
             "details": details.load(said)}
            for sid, d, _, set_id, number, weight, reps, time_s, distance_m, lift, category, _, said
            in _lifting(s, user, start, end) if set_id is not None]
    numbers = lifting.numbers(((row["session_id"], row["exercise"]), row["set_number"], row["details"]) for row in rows)
    return [{**row, "set_number": n} for row, n in zip(rows, numbers)]


def load_sessions(s: Session, user: User, start, end) -> list[Row]:
    """sets: (the lift, the weight, the reps, what its volume counts for, what it counts as among sets) of each."""
    out: dict[int, Row] = {}
    for sid, d, notes, set_id, _, weight, reps, _, _, lift, _, said, of_set in _lifting(s, user, start, end):
        row = out.get(sid)
        if row is None:
            row = out[sid] = {"date": d, "id": sid, "notes": notes, "sets": [], "details": details.load(said)}
        if set_id is not None:
            of_set = details.load(of_set)
            row["sets"].append((lift, weight, reps, set_share(of_set), set_count(of_set)))
    return list(out.values())


def load_cardio(s: Session, user: User, start, end) -> Sequence[Row]:
    today = users.today_for(user)
    c = CardioEntry

    def read():
        return [{"date": d, "id": i, "activity": name, "category": category, "minutes": minutes, "distance_km": km,
                 "speed_kmh": kmh, "incline_pct": incline, "avg_hr": hr, "machine_kcal": machine,
                 "estimated_kcal": estimate, "estimate_weight_kg": weight, "notes": notes, "details": details.load(said)}
                for i, d, name, category, minutes, km, kmh, incline, hr, machine, estimate, weight, notes, said in s.execute(
                    select(c.id, c.date, Exercise.name, Exercise.category, c.minutes, c.distance_km, c.speed_kmh,
                           c.incline_pct, c.avg_hr, c.machine_kcal, c.estimated_kcal, c.estimate_weight_kg, c.notes, c.details)
                    .join(Exercise, Exercise.id == c.exercise_id)
                    .where(*_live(c, user, start, end, today)).order_by(c.id))]
    return kept(s, user, today, ("cardio", start, end), read)


def load_climbs(s: Session, user: User, start, end, today: date | None = None) -> Sequence[Row]:
    today, c = today or users.today_for(user), Climb

    def read():
        return [{"date": d, "id": i, "scale": scale, "grade": grade, "attempts": attempts, "completed": completed,
                 "details": details.load(said)}
                for i, d, scale, grade, attempts, completed, said in s.execute(
                    select(c.id, c.date, c.scale, c.grade, c.attempts, c.completed, c.details)
                    .where(*_live(c, user, start, end, today)).order_by(c.id))]
    return kept(s, user, today, ("climbs", start, end), read)


def load_weigh_ins(s: Session, user: User, start, end) -> Sequence[Row]:
    today = users.today_for(user)

    def read():
        """In the one order (body.reading_order), so the last of a day is that day's weight."""
        query = select(Weight.id, Weight.date, Weight.kg, Weight.occurred_at).where(*_live(Weight, user, start, end, today))
        return [{"date": r.date, "id": r.id, "kg": r.kg, "occurrence": (r.occurred_at is None, r.occurred_at)}
                for r in sorted(s.execute(query), key=lambda r: body.reading_order(r, today))]
    return kept(s, user, today, ("weigh_ins", start, end), read)


def load_measurements(s: Session, user: User, start, end, today: date | None = None) -> Sequence[Row]:
    """One row a kind a day, as measure_store.days has it, its value the one fold; id is the deciding event's."""
    today = today or users.today_for(user)

    def read():
        e, held = measure_store.Event, {}
        for event in s.execute(select(e.id, e.date, e.kind, e.mode, e.value, e.unit, e.occurred_at).where(
                *_live(e, user, start, end, today)).order_by(e.id)):
            held.setdefault((metrics.on_or_before(event.date, today), event.kind), []).append(event)
        found = [(max(events, key=measure_store.order), on, events) for (on, _), events in held.items()]
        return [{"date": on, "id": last.id, "kind": last.kind, "value": measure_store.fold(events), "unit": last.unit}
                for last, on, events in sorted(found, key=lambda x: x[0].id)]
    return kept(s, user, today, ("measurements", start, end), read)


def load_food(s: Session, user: User, start, end) -> Sequence[Row]:
    today = users.today_for(user)
    e = FoodEntry

    def read():
        return [{"date": d, "id": i, "meal": meal, "description": text, "kcal": kcal, "source": source,
                 "estimated": estimated, "saved_food_id": saved, "servings": servings, "grams": grams,
                 "usda_fdc_id": fdc, "saved_name": saved_name, "usda_name": usda_name, "protein_g": protein,
                 "carbs_g": carbs, "fat_g": fat, "macros_estimated": marked, "portion": portion}
                for (i, d, meal, text, kcal, source, estimated, saved, servings, grams, fdc, saved_name, usda_name,
                     protein, carbs, fat, marked, portion)
                in s.execute(
                    select(e.id, e.date, e.meal, e.description, e.kcal, e.source, e.estimated, e.saved_food_id,
                           e.servings, e.grams, e.usda_fdc_id, SavedFood.name, UsdaFood.description, e.protein_g,
                           e.carbs_g, e.fat_g, e.macros_estimated, e.portion)
                    .outerjoin(SavedFood, and_(SavedFood.id == e.saved_food_id, SavedFood.user_id == e.user_id))
                    .outerjoin(UsdaFood, UsdaFood.fdc_id == e.usda_fdc_id)
                    .where(*_live(e, user, start, end, today)).order_by(e.id))]
    return kept(s, user, today, ("food", start, end), read)


def load_saved_foods(s: Session, user: User, start, end) -> Sequence[Row]:
    """Every live saved food whatever the range: times_logged counts its live entries in the range, last_logged is
    its latest live entry all time (as food._usage), and date is the day it was saved, in the person's zone."""
    today = users.today_for(user)
    zone = users.zone_for(user.time_zone)

    def read():
        e = FoodEntry
        in_range = _range(e.date, start, end, today)
        counted = func.sum(case((and_(*in_range), 1), else_=0)) if in_range else func.count()
        used = {fid: (n or 0, last) for fid, n, last in s.execute(
            select(e.saved_food_id, counted, func.max(e.date))
            .where(e.user_id == user.id, e.deleted_at.is_(None), e.saved_food_id.is_not(None))
            .group_by(e.saved_food_id))}
        return [{"date": f.created_at.astimezone(zone).date(), "id": f.id, "name": f.name,
                 "serving_label": f.serving_label, "kcal_per_serving": f.kcal_per_serving,
                 "grams_per_serving": f.grams_per_serving, "protein_g_per_serving": f.protein_g_per_serving,
                 "carbs_g_per_serving": f.carbs_g_per_serving, "fat_g_per_serving": f.fat_g_per_serving,
                 "estimated": f.estimated, "macros_estimated": f.macros_estimated,
                 "times_logged": used.get(f.id, (0, None))[0], "last_logged": used.get(f.id, (0, None))[1]}
                for f in s.scalars(select(SavedFood).where(SavedFood.user_id == user.id,
                                                            SavedFood.deleted_at.is_(None)).order_by(SavedFood.id))]
    return kept(s, user, today, ("saved_foods", start, end), read)


def saved_food_days(s: Session, user: User, start, end) -> set[date]:
    """The days in range with a food entry of a saved food."""
    today = users.today_for(user)
    return {metrics.on_or_before(r["date"], today) for r in load_food(s, user, start, end)
            if r["saved_food_id"] is not None}


def food_days(s: Session, user_id: int, first: date, last: date, today: date) -> days.Counted:
    """days.food's answer, read once a call for a range."""
    return kept(s, s.get(User, user_id), today, ("food days", first, last), lambda: days.food(s, user_id, first, last, today))


def load_days(s: Session, user: User, start, end) -> Sequence[Row]:
    """One row a day of the range, empty days included, from the other areas' loaders. Left open, the range runs
    from the first day there is (first_day) to today."""
    return kept(s, user, users.today_for(user), ("days", start, end), lambda: _days(s, user, start, end))


def _days(s: Session, user: User, start, end) -> list[Row]:
    today = users.today_for(user)
    first = first_day(s, user, today=today) if start is None else start
    last = today if end is None else end
    if first is None or first > last:
        return []
    out = {first + timedelta(days=n): {"date": first + timedelta(days=n), "id": None, "lift_sessions": 0,
                                       "lift_sets": 0, "volume_kg": 0, "cardio_entries": 0, "cardio_minutes": 0,
                                       "food_entries": 0, "kcal": None, "kcal_guessed": 0, "weigh_in": None, "measurements": 0,
                                       "warm_ups": 0}
           for n in range((last - first).days + 1)}
    for nothing in food_days(s, user.id, first, last, today).nothing:
        out[nothing]["kcal"] = 0

    def day(row) -> Row | None:
        return out.get(metrics.on_or_before(row["date"], today))

    for row in load_sessions(s, user, start, end):
        if (d := day(row)) is not None:
            d["lift_sessions"] += 1
            d["lift_sets"] += _sets_counted(row)
            d["volume_kg"] += _sets_volume(row)
            d["warm_ups"] += _warm_ups_in(row)
    for row in load_cardio(s, user, start, end):
        if (d := day(row)) is not None:
            d["cardio_entries"] += 1
            d["cardio_minutes"] += row["minutes"]
    for on, kcal, guessed in s.execute(select(FoodEntry.date, FoodEntry.kcal, FoodEntry.estimated).where(
            *_live(FoodEntry, user, start, end, today))):
        if (d := day({"date": on})) is not None:
            d["food_entries"] += 1
            d["kcal"] = (d["kcal"] or 0) + int(kcal)
            d["kcal_guessed"] += int(kcal) if guessed else 0
    for on, kg in body.by_day([(row["date"], row["kg"]) for row in load_weigh_ins(s, user, start, end)], today):
        if (d := day({"date": on})) is not None:
            d["weigh_in"] = kg
    for row in load_measurements(s, user, start, end):
        if (d := day(row)) is not None:
            d["measurements"] += 1
    return list(out.values())


def _any_entry(row: Row) -> bool:
    return bool(row["lift_sessions"] or row["cardio_entries"] or row["measurements"]
                or row["kcal"] is not None or row["weigh_in"] is not None)


def entry_days(s: Session, user: User, start, end) -> set[date]:
    """The days with any entry, a day of nothing eaten among them."""
    return {r["date"] for r in load_days(s, user, start, end) if _any_entry(r)}


# ---------------------------------------------------------------- every row there is, counted by the database

class Alike(NamedTuple):
    """Rows of an area that are one in all what_is_logged says of them: one of them, with the date and the id of the latest,
    how many there are, their first and last date, and how many are of the 28 days ending today and of the 28 before."""
    row: Row
    n: int
    first: date
    last: date
    recent: int
    prior: int


def _clock(model) -> Callable[[User, date], Select]:
    """An area's timed, where each row of the table is an entry of it."""
    return lambda user, today: select(func.count(model.occurred_at)).where(*_live(model, user))


def timed_kind_days(user: User, today: date) -> Select:
    """timed of the measurements: one a kind a day, as alike_measurements has them, where any of its entries has a time."""
    e = measure_store.Event
    return select(func.count()).select_from(select(e.kind, case((e.date > today, today), else_=e.date).label("on")).where(
        *_live(e, user), e.occurred_at.is_not(None)).distinct().subquery())


def with_times(s: Session, user: User, today: date) -> dict[str, int]:
    """{area: how many of its entries have a time of day}, of every area that can hold one, in one statement."""
    return {name: n for name, n in s.execute(union_all(*(
        select(literal(area.name), area.timed(user, today).scalar_subquery()) for area in AREAS.values() if area.timed)))}


def every(s: Session, user: User, area: Area, today: date) -> list[Alike]:
    """All the area's live rows there are, of all time, one of each sort."""
    if area.alike is not None:
        return area.alike(s, user, today)
    return [_alone(row, today) for row in area.load(s, user, None, None)]


def counts_on(row: Row, today: date) -> date:
    """The day a row counts for. as_dated: of a thing that can be yet to come, which is on no day but its own."""
    return row["date"] if row.get("as_dated") else metrics.on_or_before(row["date"], today)


def _alone(row: Row, today: date) -> Alike:
    age = (today - counts_on(row, today)).days
    return Alike(row, 1, row["date"], row["date"], int(0 <= age < WINDOW), int(WINDOW <= age < 2 * WINDOW))


_WIDE = 10 ** 12  # over every id, so that each is written with as many figures and the latest is the last as text


def _sorts(s: Session, rows, today: date, to_come: bool = False, **same) -> list[Alike]:
    """The rows of a statement with a column on, their date, a column id, and one for each thing that tells them apart: one of
    each sort, with how many there are. same: what is one for all of them. A number that no answer shows is there as any that
    has a value where it has one. to_come: Area's own, so that a day after today is in none of the 28."""
    c = rows.subquery().c
    apart = [column_ for column_ in c if column_.key not in ("on", "id")]
    newer, older = today - timedelta(days=WINDOW), today - timedelta(days=2 * WINDOW)
    latest = func.max(cast(c.on, String) + cast(literal(_WIDE, BigInteger) + c.id, String))
    found = s.execute(select(*apart, latest, func.count(), func.min(c.on), func.max(c.on),
                             func.sum(case((and_(c.on > newer, *([c.on <= today] if to_come else [])), 1), else_=0)),
                             func.sum(case((and_(c.on > older, c.on <= newer), 1), else_=0))).group_by(*apart))
    out = []
    for *values, at, n, first, last, recent, prior in found:
        if n:  # with nothing that tells them apart there is one row, of none too
            row = dict(zip((column_.key for column_ in apart), values))
            out.append(Alike({**same, **row, "date": last, "id": int(at[len(at) - len(str(_WIDE)):]) - _WIDE,
                              "details": details.load(row.get("details"))}, n, first, last, recent, prior))
    return out


def _there(column_):
    """1 where there is a value, else null."""
    return case((column_.is_not(None), 1))


def _lift_names(s: Session, user: User, today: date) -> dict[int, tuple[str, str]]:
    """(name, category) of each exercise there is for this person, by its id."""
    theirs = or_(Exercise.user_id.is_(None), Exercise.user_id == user.id)
    return kept(s, user, today, ("exercises",), lambda: {i: (name, category) for i, name, category in s.execute(
        select(Exercise.id, Exercise.name, Exercise.category).where(theirs))})


def _named(found: list[Alike], names: dict[int, tuple[str, str]], word: str) -> list[Alike]:
    for one in found:
        one.row[word], one.row["category"] = names[one.row["exercise_id"]]
    return found


def alike_sets(s: Session, user: User, today: date) -> list[Alike]:
    part, most = LiftSet, metrics.EPLEY_MAX_REPS
    rows = select(LiftSession.date.label("on"), part.id, part.exercise_id, part.details, _there(part.time_s).label("time_s"),
                  _there(part.distance_m).label("distance_m"),
                  # a weight and reps that have an estimated max where the set's own have one
                  case((part.weight_kg > 0, 1), else_=0).label("weight_kg"),
                  case((part.reps > most, most + 1), (part.reps.is_not(None), 1)).label("reps")).join(LiftSession, LiftSession.id == part.session_id).where(*_live(LiftSession, user))
    return _named(_sorts(s, rows, today, session_id=1, set_number=1), _lift_names(s, user, today), "exercise")


def alike_sessions(s: Session, user: User, today: date) -> list[Alike]:
    held = exists().where(LiftSet.session_id == LiftSession.id, LiftSet.user_id == LiftSession.user_id)
    rows = select(LiftSession.date.label("on"), LiftSession.id, LiftSession.details,
                  case((held, 1), else_=0).label("has_sets")).where(*_live(LiftSession, user))
    found = _sorts(s, rows, today, notes="")
    for one in found:  # a session with a set, of any lift: which there are is lifts_named's
        one.row["sets"] = [("a lift", 0, None, 1, 1)] if one.row["has_sets"] else []
    return found


def lifts_named(s: Session, user: User) -> list[tuple[Row, int]]:
    """Each lift there is a set of, as a session of it alone, with how many sessions hold it."""
    names = _lift_names(s, user, users.today_for(user))
    return [({"sets": [(names[i][0], 0, None, 1)]}, n) for i, n in s.execute(
        select(LiftSet.exercise_id, func.count(LiftSet.session_id.distinct()))
        .join(LiftSession, LiftSession.id == LiftSet.session_id).where(*_live(LiftSession, user)).group_by(LiftSet.exercise_id))]


def alike_cardio(s: Session, user: User, today: date) -> list[Alike]:
    c = CardioEntry
    rows = select(c.date.label("on"), c.id, c.exercise_id, c.details, *(_there(column_).label(column_.key) for column_ in (
        c.distance_km, c.speed_kmh, c.incline_pct, c.avg_hr, c.machine_kcal, c.estimated_kcal, c.estimate_weight_kg))).where(
        *_live(c, user))
    return _named(_sorts(s, rows, today, minutes=1, notes=""), _lift_names(s, user, today), "activity")


def alike_climbs(s: Session, user: User, today: date) -> list[Alike]:
    c = Climb
    rows = select(c.date.label("on"), c.id, c.scale, c.grade, _there(c.attempts).label("attempts"), c.completed,
                  c.details).where(*_live(c, user))
    return _sorts(s, rows, today)


def alike_weigh_ins(s: Session, user: User, today: date) -> list[Alike]:
    return _sorts(s, select(Weight.date.label("on"), Weight.id).where(*_live(Weight, user)), today, kg=1)


def alike_measurements(s: Session, user: User, today: date) -> list[Alike]:
    """One a kind a day with an entry, as measure_store.days has them: one dated after today is today's."""
    e = measure_store.Event
    days_with = select(e.kind, case((e.date > today, today), else_=e.date).label("on"), literal(1).label("id")).where(
        *_live(e, user)).distinct()
    return _sorts(s, days_with, today, value=1, unit="")


def alike_food(s: Session, user: User, today: date) -> list[Alike]:
    e = FoodEntry
    rows = select(e.date.label("on"), e.id, e.meal, e.description, e.source, e.estimated, e.saved_food_id, e.usda_fdc_id,
                  e.macros_estimated, *(_there(column_).label(column_.key) for column_ in (
                      e.servings, e.grams, e.protein_g, e.carbs_g, e.fat_g, e.portion))).where(*_live(e, user))
    found = _sorts(s, rows, today, kcal=1)
    saved = dict(s.execute(select(SavedFood.id, SavedFood.name).where(SavedFood.user_id == user.id)).all())
    usda = dict(s.execute(select(UsdaFood.fdc_id, UsdaFood.description).where(UsdaFood.fdc_id.in_(
        select(e.usda_fdc_id).where(*_live(e, user), e.usda_fdc_id.is_not(None))))).all())
    for one in found:
        one.row["saved_name"], one.row["usda_name"] = saved.get(one.row["saved_food_id"]), usda.get(one.row["usda_fdc_id"])
    return found


def _nothing_eaten(s: Session, user: User, logged: set[date], today: date) -> set[date]:
    """The days of nothing eaten there are, as days.food has them, from what was said to be one and what was said of today: no
    other word makes a day one. logged: the days with food."""
    said = shape_store.MODELS[shapes.DAY]
    rows = s.execute(select(said.id, said.on_date, said.word, said.updated_at).where(
        said.user_id == user.id, said.deleted_at.is_(None), said.name == days.FOOD,
        or_(said.word == day_rules.NOTHING, said.on_date >= today)))
    told = {metrics.on_or_before(row.on_date, today): row.word for row in days.in_turn(rows)}
    return day_rules.food_days(logged, told, today) - logged


def alike_days(s: Session, user: User, today: date) -> list[Alike]:
    """The days from the first there is to today, empty ones too, by what each has."""
    first = first_day(s, user, today=today)
    if first is None:
        return []
    of = {"lift_sessions": LiftSession, "cardio_entries": CardioEntry, "kcal": FoodEntry, "weigh_in": Weight,
          "measurements": measure_store.Event}
    has: dict[date, set[str]] = {}
    for what, day in s.execute(union_all(*(select(literal(what), model.date).where(*_live(model, user)).distinct()
                                           for what, model in of.items()))):
        has.setdefault(metrics.on_or_before(day, today), set()).add(what)
    for day in _nothing_eaten(s, user, {day for day, what in has.items() if "kcal" in what}, today):
        has.setdefault(day, set()).add("kcal")
    sorts: dict[frozenset, list[date]] = {}
    for n in range((today - first).days + 1):
        day = first + timedelta(days=n)
        sorts.setdefault(frozenset(has.get(day, ())), []).append(day)
    out = []
    for what, held in sorts.items():
        row = {"date": held[-1], "id": None, "lift_sets": 0, "volume_kg": 0, "cardio_minutes": 0, "food_entries": 0,
               "warm_ups": 0, **{key: 1 if key in what else None if key in ("kcal", "weigh_in") else 0 for key in of}}
        ages = [(today - day).days for day in held]
        out.append(Alike(row, len(held), held[0], held[-1], sum(age < WINDOW for age in ages),
                         sum(WINDOW <= age < 2 * WINDOW for age in ages)))
    return out


# ---------------------------------------------------------------- the goals that ride with the data

LIFT_CATEGORY = dict(exercises.LIFTS)
CARDIO_CATEGORY = {name: category for name, category, _, _ in exercises.CARDIO}


def _lift_passes(name: str | None, filters: dict) -> bool:
    """A lift goal rides when its lift passes every lift filter sent: a muscle at either weight (R13)."""
    shared = rules.linked_lift(name)  # a person's own lift: the shared one it is a kind of, for coverage alone
    checks = {"exercise": lambda: name, "exercises": lambda: name, "category": lambda: LIFT_CATEGORY.get(shared),
              "region": lambda: rules.region(name), "family": lambda: _family({"exercise": name})}
    for key, value_of in checks.items():
        if key in filters and value_of() not in filters[key]:
            return False
    return "muscle" not in filters or bool(set(rules.works(name).muscles) & filters["muscle"])


LIFT_GOALS, CARDIO_GOALS = (tuple(kind for kind, row in GOALS.items() if row.exercise == of) for of in ("lift", "cardio"))


def lift_goals(numbers: list[dict], query: Query) -> list[dict]:
    return [n for n in numbers if n["kind"] in LIFT_GOALS and _lift_passes(n["exercise"], query.filters)]


def cardio_goals(numbers: list[dict], query: Query) -> list[dict]:
    f = query.filters
    return [n for n in numbers if n["kind"] in CARDIO_GOALS
            and ("activity" not in f or n["exercise"] in f["activity"])
            and ("category" not in f or CARDIO_CATEGORY.get(n["exercise"]) in f["category"])]


def weight_goals(numbers: list[dict], query: Query) -> list[dict]:
    return [n for n in numbers if n["kind"] == "bodyweight"]


def measurement_goals(numbers: list[dict], query: Query) -> list[dict]:
    return [n for n in numbers if n["kind"] == "measurement"
            and ("kind" not in query.filters or n["measurement_kind"] in query.filters["kind"])]


def every_goal(numbers: list[dict], query: Query) -> list[dict]:
    return list(numbers)


# ---------------------------------------------------------------- the rules of measurements.value

DAILY = frozenset(DAILY_AMOUNTS)
DAILY_TEXT = "steps, sleep_hours or water_ml"


def value_guard(total: str, query: Query) -> dict | None:
    """value's totals need one kind; sum, per_day and share need a day's amount (steps, sleep_hours, water_ml).
    share needs a one-kind filter even under group_by kind: a share across kinds would be a percent of mixed units.
    count is never guarded."""
    if total == "count":
        return None
    kinds = query.filters.get("kind")
    grouped = "kind" in query.groups
    if not grouped and (kinds is None or len(kinds) != 1):
        return rules.error("invalid_field", "value holds more than one kind, so its totals mix units.",
                           "Filter on one kind, such as {\"kind\": \"waist\"}, or send group_by kind.")
    if total not in ("sum", "per_day", "share"):
        return None
    if grouped:
        if kinds is None or not kinds <= DAILY:
            return rules.error("invalid_field", f"value's {total} needs a kind filter of {DAILY_TEXT}: grouped by "
                                                "kind, it could take in a kind that is not a day's amount.",
                               f"Filter kind to {DAILY_TEXT}, or use avg, max or min.")
        if total == "share" and len(kinds) != 1:  # several day's amounts: a share across them mixes units
            return rules.error("invalid_field", "value's share needs one kind: it is a part of one kind's total.",
                               "Filter kind to one kind, such as {\"kind\": \"steps\"}, or leave share out.")
        return None
    (kind,) = kinds
    if kind not in DAILY:
        return rules.error("invalid_field", f"{kind} takes no {total}: it is not a day's amount.",
                           f"Use avg, max or min for {kind}. sum and per_day are for steps, sleep_hours and water_ml.")
    return None


# ---------------------------------------------------------------- small value hooks

def _at(key: str) -> Callable[[Row], object]:
    return lambda row: row.get(key)


def _guessed(field_name: str, mark: str) -> Callable[[Row], float]:
    """Field.guessed of a figure whose row says in one place whether it is an estimate."""
    return lambda row: row[field_name] if row[mark] else 0


def _one(row: Row) -> int:
    return 1


def volume(lift: str | None, weight_kg, reps) -> float | None:
    """One set's volume by its lift's load type and sides (contract exercise-list.md, "Load types and sides";
    metrics.set_volume): x 2 for a pair (per_hand), x 2 for one side at a time (sides each). None with no reps, 0 at
    0 kg or below. A name not on the list, a retired one, is weight x reps."""
    row = exercises.BY_NAME.get(lift) if isinstance(lift, str) and rules.own_row(lift) is None else None
    return metrics.set_volume(weight_kg, reps, pair=row is not None and row.load_type == "per_hand",
                              one_side=row is not None and row.sides == "each")


def set_share(said: dict) -> int | float:
    """What a set counts as, by what was said of it (lifting.share): 1, 0.5 for one side, 0 for a warm-up."""
    share = lifting.share(SimpleNamespace(details=said))
    return share.numerator if share.denominator == 1 else float(share)


def set_count(said: dict) -> int | float:
    """What a row counts as among sets (lifting.counts): its share, and 0 for a part of the set before it."""
    return 0 if lifting.goes_on(said) else set_share(said)


def _set_counted(row: Row) -> int | float | None:
    """A set as it counts, None for a warm-up and for a part of the set before it: neither is in any count."""
    return set_count(row["details"]) or None


def _volume(row: Row) -> float | None:
    share, whole = set_share(row["details"]), volume(row["exercise"], row["weight_kg"], row["reps"])
    return whole * share if share and whole is not None else None


def _warm_up(row: Row) -> int:
    return int(not set_share(row["details"]))


def _sets_volume(row: Row) -> float:
    """A session's volume: its sets' by the rule, a set with none (a hold, a carry) adding nothing."""
    return sum(v * share for v, share in ((volume(lift, w, r), share) for lift, w, r, share, _ in row["sets"]) if v is not None)


def _sets_counted(row: Row) -> int | float:
    return sum(count for *_, count in row["sets"])


def _warm_ups_in(row: Row) -> int:
    return sum(not share for _, _, _, share, _ in row["sets"])


def _family(row: Row) -> str | None:
    """The lift's family, as its default lift's name. None for a name not on the list, a retired one, and a person's
    own lift, linked or not: its bests are its own, so it is in no family."""
    lift = exercises.BY_NAME.get(row["exercise"]) if rules.own_row(row["exercise"]) is None else None
    return exercises.BY_KEY[lift.family].name if lift is not None and lift.kind == "lift" else None


def _family_of(name: str) -> str | None:
    """A listed lift's family, as its default lift's name; None for any other name, a person's own lift among them:
    never raises."""
    lift = exercises.BY_NAME.get(name) if rules.own_row(name) is None else None
    return exercises.BY_KEY[lift.family].name if lift is not None and lift.family in exercises.BY_KEY else None


CANDIDATE = "candidate:"  # a plain word's candidate in family's matched value, until family_narrow: no name holds ":"


def family_filter(names: list[str]):
    """family: any lift of a family names it, as its default lift's name. A plain word names its candidates, each as
    CANDIDATE + name, for family_narrow to take the families of those the person logged (contract
    exercise-list.md R18). Else unknown_exercise, as on_list refuses."""
    def one(name):
        pool = names + _own_names("lift")
        hit, word, candidates = rules.find_exercise(name, pool)
        if not (hit or word):
            return None, rules.unknown_exercise(name, pool, "filters.family: ")
        if hit:  # a person's own lift is in no family: its family filter holds nothing
            return tuple(f for f in (_family_of(hit),) if f is not None), None
        return tuple(CANDIDATE + c for c in candidates), None
    return _each("filters.family", one, len(names))


def family_narrow(held: frozenset, rows: list[Row]) -> frozenset:
    """family's filter after the load: a family named stays; a plain word's candidate gives its family only when the
    person has a set of it, so "dumbbell press" is not Overhead Press for someone who logged only Dumbbell Bench
    Press. rows: the person's own sets, all time."""
    logged = {r["exercise"] for r in rows}
    named = {x for x in held if not x.startswith(CANDIDATE)}
    return frozenset(named | {_family_of(x[len(CANDIDATE):]) for x in held
                              if x.startswith(CANDIDATE) and x[len(CANDIDATE):] in logged})


def _primary(row: Row) -> str | None:
    """The lift's primary muscle, None when nothing is known of what it works (rules.works)."""
    return next(iter(rules.works(row["exercise"]).muscles), None)


def _muscles(row: Row) -> list[tuple[str, float]]:
    return list(rules.works(row["exercise"]).muscles.items())


def _works_estimated(row: Row) -> bool:
    return rules.works(row["exercise"]).estimated


def _region(row: Row) -> str | None:
    return rules.region(row["exercise"])


def _lifts_in(row: Row) -> list[str]:
    return list(dict.fromkeys(lift for lift, *_ in row["sets"]))


def _pace(row: Row) -> float | None:
    return row["minutes"] / row["distance_km"] if row["distance_km"] else None


def _food_name(row: Row) -> str:
    return row["saved_name"] or row["usda_name"] or row["description"]


def _food_key(row: Row) -> tuple:
    if row["saved_food_id"] is not None:
        return "saved", row["saved_food_id"]
    if row["usda_fdc_id"] is not None:
        return "usda", row["usda_fdc_id"]
    return "text", " ".join(row["description"].split()).casefold()


def _some_words(where: str, *called: str) -> dict:
    """What makes a field a filter by words: a row passes with every word of one name sent in what it is called, all its names
    together. called: the keys of those names."""
    def match(value) -> tuple[frozenset | None, dict | None]:
        names, err = _sent_names(where, value)
        return (None, err) if err else (frozenset(tuple(name.casefold().split()) for name in names if name.split()), None)

    def holds(held: frozenset, row: Row) -> bool:
        name = " ".join(row[key] for key in called if row[key]).casefold()
        return any(all(word in name for word in words) for words in held)
    return {"match": match, "holds": holds}


def _latest(rows: Sequence[Row]) -> Row:
    return max(rows, key=lambda r: (r["date"], r["id"]))


def _food_shown(rows: list[Row]) -> str:
    """The saved food's name, else the cached USDA description, else the description on the group's latest entry."""
    latest = _latest(rows)
    return latest["saved_name"] or latest["usda_name"] or latest["description"]


def _measurement_quantity(row: Row) -> str:
    return rules.UNIT_QUANTITIES[row["unit"]]


LIFT_NAMES = [name for name, _ in exercises.LIFTS]
# A set's volume, in what_is_logged's words (contract exercise-list.md, Model-read text).
VOLUME = ("weight x reps, x 2 for a pair of weights, x 2 for one side at a time. None for a set of time or "
          "distance. 0 at 0 kg or below.")
# A session's and a day's: the same rule, a set of time or distance adding nothing.
ADDED_UP = ("weight x reps, x 2 for a pair of weights, x 2 for one side at a time, 0 at 0 kg or below. A set of time "
            "or distance adds nothing. A session of holds or carries alone counts 0.")
CARDIO_NAMES = [name for name, _, _, _ in exercises.CARDIO]
AVG = {"avg": "count_avg", "per_day": "count_avg"}
GRAMS_AVG = {"avg": "grams_avg", "per_day": "grams_avg"}
MINUTES_AVG = {"avg": "minutes_avg", "per_day": "minutes_avg"}
SUM = {"sum": "count_avg", "per_day": "count_avg"}


# ---------------------------------------------------------------- what a person said of an entry (shapes.DETAILS)

ADDS_UP = ("s", "min", "m")  # the units of an amount of time or length, which adds up. Reps left and an effort do not


def _said_of(level: str, column_: str) -> tuple[Field, ...]:
    """A field for each detail of a set or an entry, kept in this column."""
    return tuple(_detail_field(row, column_) for row in shapes.details_of(level))


def _detail_field(row: shapes.Detail, column_: str) -> Field:
    def said(entry: Row):
        return entry["details"].get(row.name)

    def words(entry: Row) -> list[tuple[str, float]]:
        return [(details.label_key(word), 1.0) for word in said(entry) or ()]

    def spelled(rows: list[Row], key) -> str:
        """The spelling said last."""
        return next(word for word in reversed(said(_latest([r for r in rows if key in dict(words(r))])))
                    if details.label_key(word) == key)

    def word(name: str):
        if not row.states:
            return details.label_key(name), None
        state = shapes.state(row, name)
        return (state.word if row.kept == shapes.CHOICE else details.label_key(state.word), None) if state else (
            None, rules.error("invalid_field", f"{row.name} '{rules.quote(name)}' is not one of its words.",
                              f"Use one of: {', '.join(one.word for one in row.states)}."))
    common = {"stored": True, "columns": (column_,), "missing": row.missing}
    miles = f", in {row.miles[0][0]} for who reads miles" if row.miles else ""
    meaning = f"{row.meaning[0].upper()}{row.meaning[1:]}{miles}. Null: {row.missing}."
    if row.kept == shapes.AMOUNT:
        unit = next((name for name, size in row.shows if size == 1 and name), None)
        return Field(row.name, meaning, row.quantity, unit, totals=T if unit in ADDS_UP else ("avg", "max", "min"), filter=True,
                     group=False, value=said, per_day_by="rows", miles=row.miles[0] if row.miles else None,
                     total_quantity={"avg": "count_avg"}, **common)
    named = {"quantity": None, "unit": None, "totals": (), "filter": True, "group": True, **common}
    if row.kept == shapes.FLAG:
        return Field(row.name, meaning, value=said, match=true_or_false(row.name), **named)
    most = len(row.states) or WORDS_ASKED
    if row.kept == shapes.CHOICE:
        return Field(row.name, meaning, value=said, match=_each(f"filters.{row.name}", word, most), **named)
    return Field(row.name, meaning + " Grouped by, a row is in the group of each of its words.",
                 value=lambda entry: ", ".join(said(entry) or ()) or None, fan=words, spelled=spelled,
                 match=_each(f"filters.{row.name}", word, most), **named)


WORDS_ASKED = 50  # the refusals of one filter of the person's own words, at most


# ---------------------------------------------------------------- climbs: a grade stands in its own scale (app/grades.py)

class Last(NamedTuple):
    """What stands in no order: after the rest, whichever way the order goes, by its words."""
    words: tuple[str, ...]


def _scale_key(scale: str) -> str:
    """One for every spelling of a scale that can be read, else its words."""
    return grades.place(scale, "").scale or " ".join(scale.split()).casefold()


def _scale_named(name: str):
    return _scale_key(name), None


def _grade_rank(row: Row):
    place = grades.place(row["scale"], row["grade"])
    return Last((row["scale"].casefold(), row["grade"].casefold())) if place.step is None else (place.scale, place.step)


def _grade_text(row: Row) -> str:
    """The grade with its scale, as the answer to a climb logged says it: French 6c."""
    return f"{row['scale']} {row['grade']}"


def _grade_named(name: str):
    return " ".join(name.split()), None


def _grade_holds(held: frozenset, row: Row) -> bool:
    """Whether the grade is one of these, each read in the row's own scale, or one of them as a group names it."""
    rank, grade = _grade_rank(row), row["grade"].casefold()
    return any(name.casefold() in (grade, _grade_text(row).casefold())
               or rank == _grade_rank({"scale": row["scale"], "grade": name}) for name in held)


def _grades_ranked(rows: Sequence[Row]) -> str | None:
    """What stands in no order, and that two scales have none between them."""
    ranks = [_grade_rank(row) for row in rows]
    scales = sorted({rank[0] for rank in ranks if not isinstance(rank, Last)})
    unread = sorted({_grade_text(row) for row, rank in zip(rows, ranks) if isinstance(rank, Last)}, key=str.casefold)
    says = [f"The grades are in order inside each scale alone: {', '.join(scales)}."] if len(scales) > 1 else []
    if unread:
        more = f" and {len(unread) - UNREAD_NAMED} more" if len(unread) > UNREAD_NAMED else ""
        says.append(f"In no order Spotter knows, so last and by name: {', '.join(unread[:UNREAD_NAMED])}{more}.")
    return " ".join(says) or None


UNREAD_NAMED = 5


# ---------------------------------------------------------------- the areas, in what_is_logged's order

LIFT_SETS = Area(
    "lift_sets", "One set of a lift, in a live session.", ("set", "sets"), "sets",
    ("activity_set", "activity_session", "exercise"), load_sets, (
        Field("date", "The day trained.", None, None, True, (), False, False,
              ("activity_session.date",), _at("date")),
        Field("session_id", "The session's id, for edit_entry with kind lift_session.", None, None, True, (), False,
              False, ("activity_set.session_id",), _at("session_id")),
        Field("exercise", "The lift, as list_exercises names it.", None, None, True, (), True, True,
              ("activity_set.exercise_id", "exercise.name"),
              _at("exercise"), match=on_list("exercise", LIFT_NAMES)),
        Field("family", "The lift's movement on any equipment, named by its usual lift, such as Bench Press for "
                        "Dumbbell Bench Press. A filter takes any lift of it, or a plain word such as squat.", None,
              None, False, (), True, True, (), _family, match=family_filter(LIFT_NAMES), narrow=family_narrow,
              default=False),
        Field("category", "The lift's movement: squat, hinge, push, pull, carry, core or accessory.", None, None, True,
              (), True, True, ("exercise.category",), _at("category"),
              match=one_of("category", "category", exercises.CATEGORIES)),
        Field("region", "The body region the lift trains: upper, lower, core or full_body.", None, None, False, (),
              True, True, (), _region, placed=_works_estimated,
              match=one_of("region", "region", exercises.REGION_NAMES)),
        Field("muscle", "A muscle the lift works, as free-exercise-db names it, such as chest or triceps. As a column, "
                        "the lift's primary muscle. Grouped by, a set counts 1 for each primary muscle and 0.5 for "
                        "each secondary, in sets and volume.", None, None, False, (), True, True, (), _primary,
              fan=_muscles, placed=_works_estimated, match=one_of("muscle", "muscle", exercises.MUSCLE_NAMES), default=False),
        Field("set_number", "The set's number within its lift in the session, from 1. A drop has its set's.", "count", None, True, (), False,
              False, ("activity_set.set_number",), _at("set_number")),
        Field("weight_kg", "The weight lifted: one hand's for a pair, a minus weight for help, 0 for bodyweight "
                           "work.", "weight_kg", "weight", True,
              ("avg", "max", "min"), False, False, ("activity_set.weight_kg",), _at("weight_kg")),
        Field("reps", "Reps in the set.", "reps", None, True, ("sum", "avg", "max", "min", "per_day"), False, False,
              ("activity_set.reps",), _at("reps"), total_quantity=AVG),
        Field("time_s", "A hold's or a carry's time in seconds, or null.", "seconds", "s", True,
              ("sum", "avg", "max", "min", "per_day"), False, False,
              ("activity_set.time_s",), _at("time_s")),
        Field("distance_m", "A carry's or a sled's distance in metres, or null.", "metres", "m", True,
              ("sum", "avg", "max", "min", "per_day"), False, False,
              ("activity_set.distance_m",), _at("distance_m")),
        Field("estimated_max_kg", "Epley's estimated one-rep max: weight times 1 plus reps over 30. Null outside 1 to "
                                  "10 reps or at 0 kg.", "estimated_max", "weight", False, ("avg", "max", "min"),
              False, False, (), lambda row: metrics.epley(row["weight_kg"], row["reps"])),
        Field("volume_kg", VOLUME, "volume", "weight", False, T, False, False, (), _volume, weighted=True, warm_ups=_warm_up),
        *_said_of("set", "activity_set.details"),
        Field("sets", "One for each set: count it, or sum it for sets weighted by muscle.", "count_avg", None, False,
              ("sum", "per_day", "share"), False, False, (), _set_counted, weighted=True, total_quantity=SUM,
              warm_ups=_warm_up),
    ),
    goals=lift_goals, goal_kinds=LIFT_GOALS, of_training=True, alike=alike_sets)

LIFT_SESSIONS = Area(
    "lift_sessions", "One live lift session.", ("session", "sessions"), "sessions",
    ("activity_session", "activity_set", "exercise"), load_sessions, (
        Field("date", "The day trained.", None, None, True, (), False, False,
              ("activity_session.date",), _at("date")),
        Field("id", "The session's id, for edit_entry with kind lift_session.", None, None, True, (), False, False,
              ("activity_session.id",), _at("id")),
        Field("exercises", "The lifts in it, in the order done. A filter keeps the sessions that hold any of them.",
              None, None, False, (), True, False, ("activity_set.exercise_id", "exercise.name"),
              lambda row: ", ".join(_lifts_in(row)) or None, fan=lambda row: [(n, 1.0) for n in _lifts_in(row)],
              match=on_list("exercises", LIFT_NAMES), named=lifts_named),
        Field("sets", "Sets in it.", "count_avg", None, False, ("sum", "avg", "max", "min", "per_day"), False, False,
              ("activity_set.id",), _sets_counted, total_quantity=AVG, warm_ups=_warm_ups_in),
        Field("volume_kg", "Its sets' volume added up: " + ADDED_UP, "volume", "weight", False, T, False, False,
              ("activity_set.weight_kg", "activity_set.reps"), _sets_volume,
              warm_ups=_warm_ups_in),
        Field("notes", "The person's notes.", None, None, True, (), False, False,
              ("activity_session.notes",),
              _at("notes")),
        *_said_of("lift_session", "activity_session.details"),
        Field("sessions", "One for each session: count it.", "count", None, False, ("share",), False, False, (), _one,
              total_quantity={"per_day": "count_avg"}),
    ),
    goals=lift_goals, goal_kinds=LIFT_GOALS, of_training=True, alike=alike_sessions, timed=_clock(LiftSession))

CARDIO = Area(
    "cardio", "One live cardio entry.", ("entry", "entries"), "entries",
    ("activity_cardio", "exercise"), load_cardio, (
        Field("date", "The day.", None, None, True, (), False, False,
              ("activity_cardio.date",), _at("date")),
        Field("id", "The entry's id, for edit_entry with kind cardio_entry.", None, None, True, (), False, False,
              ("activity_cardio.id",), _at("id")),
        Field("activity", "The activity, as list_exercises names it.", None, None, True, (), True, True,
              ("activity_cardio.exercise_id", "exercise.name"), _at("activity"),
              match=on_list("activity", CARDIO_NAMES, "cardio")),
        Field("category", "walk, run, cycle, row, swim, machine or other.", None, None, True, (), True, False,
              ("exercise.category",), _at("category"),
              match=one_of("category", "category", exercises.CARDIO_CATEGORIES)),
        Field("minutes", "How long.", "minutes", "min", True, T, False, False,
              ("activity_cardio.minutes",),
              _at("minutes"), total_quantity=MINUTES_AVG),
        Field("distance_km", "How far, when given.", "km", "distance", True, T, False, False,
              ("activity_cardio.distance_km",), _at("distance_km")),
        Field("pace_per_km", "Minutes per distance as m:ss. Its avg is total minutes over total distance. Its min is "
                             "the fastest.", "pace", "pace", False, ("avg", "max", "min"), False, False, (), _pace,
              ratio=("minutes", "distance_km")),
        Field("speed_kmh", "Speed, as given or worked out from distance and minutes.", "speed", "speed", True,
              ("max", "min"), False, False, ("activity_cardio.speed_kmh",), _at("speed_kmh")),
        Field("incline_pct", "Incline, when given.", "incline", "%", True, ("avg", "max", "min"), False, False,
              ("activity_cardio.incline_pct",), _at("incline_pct")),
        Field("avg_hr", "Average heart rate, when given.", "bpm", "bpm", True, ("avg", "max", "min"), False, False,
              ("activity_cardio.avg_hr",), _at("avg_hr"), total_quantity={"avg": "count_avg"}),
        Field("machine_kcal", "The machine's or watch's calories, when given.", "kcal", "kcal", True, T, False, False,
              ("activity_cardio.machine_kcal",), _at("machine_kcal")),
        Field("estimated_kcal", "Spotter's estimate: MET x 3.5 x body weight / 200 x minutes.", "kcal", "kcal", True, T,
              False, False, ("activity_cardio.estimated_kcal",), _at("estimated_kcal"), owed=True),
        Field("estimate_weight_kg", "The body weight the estimate used.", "bodyweight_derived", "weight", True, (),
              False, False,
              ("activity_cardio.estimate_weight_kg",), _at("estimate_weight_kg")),
        Field("notes", "The person's notes.", None, None, True, (), False, False,
              ("activity_cardio.notes",),
              _at("notes")),
        *_said_of("cardio_entry", "activity_cardio.details"),
        Field("entries", "One for each entry: count it.", "count", None, False, ("per_day", "share"), False, False, (),
              _one, total_quantity={"per_day": "count_avg"}),
    ),
    goals=cardio_goals, goal_kinds=CARDIO_GOALS, of_training=True, alike=alike_cardio, timed=_clock(CardioEntry))

CLIMBS = Area(
    "climbs", "One live climb.", ("climb", "climbs"), "climbs", ("activity_climb",), load_climbs, (
        Field("date", "The day.", None, None, True, (), False, False, ("activity_climb.date",), _at("date")),
        Field("id", "The climb's id, for edit_entry with kind climb.", None, None, True, (), False, False,
              ("activity_climb.id",), _at("id")),
        Field("scale", "The grade's scale, as the person names it.", None, None, True, (), True, True,
              ("activity_climb.scale",), _at("scale"), match=_each("filters.scale", _scale_named, WORDS_ASKED),
              key=lambda row: _scale_key(row["scale"]), shown=lambda rows: _latest(rows)["scale"]),
        Field("grade", "The grade, as the person writes it. Its order is of one scale alone: no grade is turned into another "
                       "scale's. Grouped by, it is named with its scale first.", None, None, True, (), True, True,
              ("activity_climb.grade",), _at("grade"), match=_each("filters.grade", _grade_named, WORDS_ASKED),
              key=_grade_rank, shown=lambda rows: _grade_text(_latest(rows)), holds=_grade_holds, rank=_grade_rank,
              ranked=_grades_ranked),
        Field("attempts", "How many tries, whether or not it was done. Null: nobody said how many.", "count", None, True,
              ("sum", "avg", "max", "min", "per_day"), False, False, ("activity_climb.attempts",), _at("attempts"),
              per_day_by="rows", total_quantity=AVG, missing="nobody said how many"),
        Field("completed", "true when it was done to the top.", None, None, True, (), True, True, ("activity_climb.completed",),
              _at("completed"), match=true_or_false("completed")),
        *_said_of("climb", "activity_climb.details"),
        Field("climbs", "One for each climb: count it.", "count", None, False, ("per_day", "share"), False, False, (), _one,
              total_quantity={"per_day": "count_avg"}),
    ), of_training=True, alike=alike_climbs, timed=_clock(Climb))

WEIGH_INS = Area(
    "weigh_ins", "Individual readings, including repeats on one day.", ("weigh-in", "weigh-ins"), "weigh_ins",
    ("weight_reading",),
    load_weigh_ins, (
        Field("date", "The day.", None, None, True, (), False, False, ("weight_reading.date",), _at("date")),
        Field("id", "The weigh-in's id, for edit_entry with kind bodyweight.", None, None, True, (), False, False,
              ("weight_reading.id",), _at("id")),
        Field("weight_kg", "Body weight.", "weigh_in", "weight", True, ("avg", "max", "min"), False, False,
              ("weight_reading.kg",), _at("kg")),
        Field("weigh_ins", "One for each weigh-in: count it.", "count", None, False, (), False, False, (), _one),
    ),
    goals=weight_goals, goal_kinds=("bodyweight",), order=("-date", "-occurrence", "-id"), alike=alike_weigh_ins,
    timed=_clock(Weight))

MEASUREMENTS = Area(
    "measurements", "One kind's value on one day: water and steps can come from several entries.",
    ("measurement", "measurements"), "values",
    ("measurement_event",), load_measurements, (
        Field("date", "The day.", None, None, True, (), False, False, ("measurement_event.date",),
              _at("date")),
        Field("id", "The id of the day's last entry of this kind. edit_entry with kind measurement changes that entry "
                    "alone, never the day's total: read_log gives each water and steps entry under events, with its own "
                    "id and value.", None, None, True, (), False, False,
              ("measurement_event.id",), _at("id")),
        Field("kind", "waist, hips, chest, arm, thigh, steps, sleep_hours, resting_hr or water_ml.", None, None, True,
              (), True, True, ("measurement_event.kind",), _at("kind"),
              match=_each("filters.kind", _kind, len(rules.MEASUREMENTS))),
        Field("value", "The day's value, in unit: for water and steps, what the day's entries come to. Its totals need "
                       "one kind. sum, per_day and share only for steps, sleep_hours and water_ml. Its per_day divides "
                       "by the days with that kind.", None, None, False, T,
              False, False, ("measurement_event.value",), _at("value"),
              row_quantity=_measurement_quantity,
              per_day_by="rows", guard=value_guard, by_day=("avg", "min", "per_day"),
              grows=lambda row: row["kind"] in measure_store.ADDING),
        Field("unit", "The kind's unit: cm, steps, h, bpm or ml.", None, None, True, (), False, False,
              ("measurement_event.unit",), _at("unit")),
        Field("values", "One for each measurement: count it.", "count", None, False, (), False, False, (), _one),
    ),
    goals=measurement_goals, goal_kinds=("measurement",), counts=days.growing, alike=alike_measurements,
    called=lambda row: pieces.called(rules.link_name(row["kind"])),
    timed=timed_kind_days)

FOOD = Area(
    "food", "One live food entry.", ("entry", "entries"), "entries",
    ("food_log", "food_saved", "usda_food"),
    load_food, (
        Field("date", "The day eaten.", None, None, True, (), False, False,
              ("food_log.date",), _at("date")),
        Field("id", "The entry's id, for edit_entry with kind food_entry.", None, None, True, (), False, False,
              ("food_log.id",), _at("id")),
        Field("meal", "breakfast, lunch, dinner or snack.", None, None, True, (), True, True,
              ("food_log.meal",),
              _at("meal"), match=_each("filters.meal", _meal, len(MEALS))),
        Field("description", "What was eaten, as written.", None, None, True, (), False, False,
              ("food_log.description",), _at("description")),
        Field("food", "The saved or USDA food's name, else the description: what group_by food groups on. As a filter, words that are in "
              "it.", None, None, False, (), True, True,
              ("food_saved.name", "usda_food.description"), _food_name, key=_food_key,
              shown=_food_shown, **_some_words("filters.food", "saved_name", "usda_name", "description")),
        Field("kcal", "Calories, whole.", "kcal", "kcal", True, T, False, False, ("food_log.kcal",),
              lambda row: int(row["kcal"]), by_day=("per_day",), owed=True, guessed=_guessed("kcal", "estimated")),
        Field("source", "Who gave the number: you_said, saved_food, usda or claude_estimate.", None, None, True, (),
              True, False,
              ("food_log.source",), _at("source"), match=one_of("source", "source", FOOD_SOURCES)),
        Field("estimated", "true when the number is an estimate.", None, None, True, (), True, False,
              ("food_log.estimated",), _at("estimated"), match=true_or_false("estimated")),
        Field("saved_food_id", "The saved food it came from, or null.", None, None, True, (), False, False,
              ("food_log.saved_food_id",), _at("saved_food_id")),
        Field("servings", "Servings of the saved food.", "servings", None, True, ("sum", "avg"), False, False,
              ("food_log.servings",), _at("servings")),
        Field("grams", "Grams of the USDA food.", "grams", "g", True, ("sum", "avg"), False, False,
              ("food_log.grams",), _at("grams"), total_quantity=GRAMS_AVG),
        Field("usda_fdc_id", "The USDA food's id, or null.", None, None, True, (), False, False,
              ("food_log.usda_fdc_id",), _at("usda_fdc_id")),
        # macros-and-asking.md decision 17: a macro's totals are Spotter's sums over the entries that hold it.
        Field("protein_g", "Protein in grams, or null: not logged, never 0 g. Its totals skip the nulls.", "grams", "g",
              True, T, False, False, ("food_log.protein_g",), _at("protein_g"), by_day=("per_day",), total_quantity=GRAMS_AVG,
              owed=True, guessed=_guessed("protein_g", "macros_estimated")),
        Field("carbs_g", "Carbs in grams, or null: not logged, never 0 g. Its totals skip the nulls.", "grams", "g",
              True, T, False, False, ("food_log.carbs_g",), _at("carbs_g"), by_day=("per_day",), total_quantity=GRAMS_AVG,
              owed=True, guessed=_guessed("carbs_g", "macros_estimated")),
        Field("fat_g", "Fat in grams, or null: not logged, never 0 g. Its totals skip the nulls.", "grams", "g", True,
              T, False, False, ("food_log.fat_g",), _at("fat_g"), by_day=("per_day",), total_quantity=GRAMS_AVG,
              owed=True, guessed=_guessed("fat_g", "macros_estimated")),
        Field("macros_estimated", "true when the grams are an estimate, null with none.", None, None, True, (), True,
              False, ("food_log.macros_estimated",), _at("macros_estimated"),
              match=true_or_false("macros_estimated")),
        Field("portion", "How much was eaten, in the person's words, or null.", None, None, True, (), False, False,
              ("food_log.portion",), _at("portion")),
        Field("entries", "One for each entry: count it.", "count", None, False, ("per_day", "share"), False, False, (),
              _one, total_quantity={"per_day": "count_avg"}, by_day=("per_day",)),
    ),
    counts=food_days, alike=alike_food, timed=_clock(FoodEntry))

SAVED_FOODS = Area(
    "saved_foods", "One live saved food. The range counts its use.", ("saved food", "saved foods"), "foods",
    ("food_saved", "food_log"), load_saved_foods, (
        Field("id", "The saved food's id, to log it by.", None, None, True, (), False, False,
              ("food_saved.id",),
              _at("id")),
        Field("name", "Its name.", None, None, True, (), True, False,
              ("food_saved.name",), _at("name"), **_some_words("filters.name", "name")),
        Field("serving_label", "What one serving is.", None, None, True, (), False, False,
              ("food_saved.serving_label",), _at("serving_label")),
        Field("kcal_per_serving", "Calories in one serving.", "kcal_per_serving", "kcal", True, ("avg", "max", "min"),
              False, False, ("food_saved.kcal_per_serving",), _at("kcal_per_serving")),
        Field("estimated", "true when the calories, or a part of a meal's, are an estimate.", None, None, True, (), True,
              False, ("food_saved.estimated",), _at("estimated"), match=true_or_false("estimated")),
        Field("grams_per_serving", "Grams in one serving, or null.", "grams", "g", True, (), False, False,
              ("food_saved.grams_per_serving",), _at("grams_per_serving")),
        Field("protein_g_per_serving", "Protein in grams in one serving, or null.", "grams", "g", True,
              ("avg", "max", "min"), False, False,
              ("food_saved.protein_g_per_serving",), _at("protein_g_per_serving"), total_quantity=GRAMS_AVG, owed=True),
        Field("carbs_g_per_serving", "Carbs in grams in one serving, or null.", "grams", "g", True,
              ("avg", "max", "min"), False, False,
              ("food_saved.carbs_g_per_serving",), _at("carbs_g_per_serving"), total_quantity=GRAMS_AVG, owed=True),
        Field("fat_g_per_serving", "Fat in grams in one serving, or null.", "grams", "g", True, ("avg", "max", "min"),
              False, False, ("food_saved.fat_g_per_serving",), _at("fat_g_per_serving"), total_quantity=GRAMS_AVG, owed=True),
        Field("macros_estimated", "true when the grams of protein, carbs and fat are an estimate.", None, None, True, (),
              True, False, ("food_saved.macros_estimated",), _at("macros_estimated"),
              match=true_or_false("macros_estimated")),
        Field("times_logged", "Live entries of it in the range.", "count", None, False, ("sum", "max"), False, False,
              (), _at("times_logged"), total_quantity=AVG),
        Field("last_logged", "The day of its latest live entry, or null.", None, None, False, (), False, False, (),
              _at("last_logged")),
        Field("foods", "One for each saved food: count it.", "count", None, False, (), False, False, (), _one),
    ),
    groups=(), ranged=False, logged_days=saved_food_days, order=("-times_logged", "name"))

DAYS = Area(
    "days", "One row a day of the range, empty days included.", ("day", "days"), "days", (), load_days, (
        Field("date", "The day.", None, None, False, (), False, False, (), _at("date")),
        Field("lift_sessions", "Lift sessions that day.", "count", None, False, ("sum", "avg", "max"), False, False,
              (), _at("lift_sessions"), total_quantity=AVG, of_training=True),
        Field("lift_sets", "Sets that day.", "count_avg", None, False, ("sum", "avg", "max"), False, False, (),
              _at("lift_sets"), total_quantity=AVG, warm_ups=_at("warm_ups"), of_training=True),
        Field("volume_kg", "That day's sets' volume added up: " + ADDED_UP, "volume", "weight", False,
              ("sum", "avg", "max"), False, False, (), _at("volume_kg"), warm_ups=_at("warm_ups"),
              of_training=True),
        Field("cardio_entries", "Cardio entries that day.", "count", None, False, ("sum", "avg", "max"), False, False,
              (), _at("cardio_entries"), total_quantity=AVG, of_training=True),
        Field("cardio_minutes", "Cardio minutes that day.", "minutes", "min", False, ("sum", "avg", "max"), False,
              False, (), _at("cardio_minutes"), total_quantity=MINUTES_AVG, of_training=True),
        Field("food_entries", "Food entries that day.", "count", None, False, ("sum", "avg", "max"), False, False, (),
              _at("food_entries"), total_quantity=AVG, by_day=("avg",)),
        Field("kcal", "Calories that day, 0 when nothing was eaten, or null with no food.", "kcal", "kcal", False,
              ("sum", "avg", "max", "min"), False, False, (), _at("kcal"), by_day=("avg", "min"), owed=True,
              guessed=_at("kcal_guessed")),
        Field("weight_kg", "The day's weigh-in, the later of two, or null.", "weigh_in", "weight", False, ("avg", "max", "min"), False,
              False, (), _at("weigh_in")),
        Field("measurements", "Measurements that day.", "count", None, False, ("sum",), False, False, (),
              _at("measurements"), total_quantity=AVG),
        Field("days", "One for each day: count it.", "count", None, False, (), False, False, (), _one),
    ),
    groups=("week", "month"), logged_days=entry_days, order=("-date",), goals=every_goal,
    goal_kinds=KINDS_NOW, entries_are_days=True, counts=food_days, alike=alike_days, entry=_any_entry)

# ---------------------------------------------------------------- what a person says of a day (app/shapes.py)

def load_days_said(s: Session, user: User, start, end) -> Sequence[Row]:
    today, Said = users.today_for(user), shape_store.MODELS[shapes.DAY]

    def read():
        query = select(Said.id, Said.on_date, Said.name, Said.word).where(
            Said.user_id == user.id, Said.deleted_at.is_(None), *_range(Said.on_date, start, end, today))
        return [{"date": d, "id": i, "about": name, "state": word}
                for i, d, name, word in s.execute(query.order_by(Said.id))]
    return kept(s, user, today, ("days_said", start, end), read)


def alike_days_said(s: Session, user: User, today: date) -> list[Alike]:
    said = shape_store.MODELS[shapes.DAY]
    return _sorts(s, select(said.on_date.label("on"), said.id, said.name.label("about"), said.word.label("state")).where(
        said.user_id == user.id, said.deleted_at.is_(None)), today)


def _state(name):
    """A filter's state by its own word, or by another word for it that says one thing alone."""
    hit = shapes.states().get(shapes.key(name))
    return (hit, None) if hit else (None, rules.error(
        "invalid_field", f"state '{rules.quote(name)}' is not one Spotter keeps.",
        " ".join(f"about {kind.name} takes {shapes.takes(kind)}." for kind in shapes.of(shapes.DAY))))


def _days_said() -> Area:
    kinds = shapes.of(shapes.DAY)
    return Area(
        "days_said", "What the person said of a day: " + " ".join(f"{kind.name}, {kind.meaning}." for kind in kinds)
        + " A day they said nothing of has no row, and is not known.", ("day marked", "days marked"), "days_said",
        ("day_fact",), load_days_said, (
            Field("date", "The day.", None, None, True, (), False, False, ("day_fact.on_date",), _at("date")),
            Field("id", "The entry's id, for edit_entry with kind day.", None, None, True, (), False, False,
                  ("day_fact.id",), _at("id")),
            Field("about", f"The kind of day: {', '.join(kind.name for kind in kinds)}.", None, None, True, (), True, True,
                  ("day_fact.name",), _at("about"), match=one_of("about", "kind of day", [kind.name for kind in kinds])),
            Field("state", "What was said: " + " ".join(f"{kind.name} takes {shapes.takes(kind)}." for kind in kinds), None,
                  None, True, (), True, True, ("day_fact.word",), _at("state"),
                  match=_each("filters.state", _state, sum(len(kind.states) for kind in kinds))),
            Field("days_said", "One for each: count it.", "count", None, False, (), False, False, (), _one)), shape=shapes.DAY,
        alike=alike_days_said)


def alike_events(s: Session, user: User, today: date) -> list[Alike]:
    said = shape_store.MODELS[shapes.EVENT]
    return _sorts(s, select(
        said.on_date.label("on"), said.id, said.name.label("about"), func.nullif(said.word, "").label("word"),
        case((said.until.is_not(None), 1)).label("until")).where(said.user_id == user.id, said.deleted_at.is_(None)),
        today, to_come=True, as_dated=True)


def alike_numbers(s: Session, user: User, today: date) -> list[Alike]:
    said = shape_store.MODELS[shapes.NUMBER]
    return _sorts(s, select(
        said.on_date.label("on"), said.id, said.name.label("about"), said.word, said.unit, said.moment, said.method,
        case((said.value.is_not(None), 1)).label("value")).where(said.user_id == user.id, said.deleted_at.is_(None)), today)


def _happened() -> tuple[Area, Area]:
    """What the person says happened, and the numbers of their own (services/happened.py)."""
    def about(shape: str) -> Field:
        kinds = shapes.of(shape)
        return Field("about", " ".join(f"{kind.name}: {kind.meaning}." for kind in kinds), None, None, True, (), True, True,
                     ("day_fact.name",), _at("about"), match=one_of("about", f"kind of {shape}", [kind.name for kind in kinds]))

    def an_id(shape: str) -> Field:
        return Field("id", f"The entry's id, for edit_entry with kind {shape}.", None, None, True, (), False, False,
                     ("day_fact.id",), _at("id"))

    def text(name: str, meaning: str, column_: str, **more) -> Field:
        return Field(name, meaning, None, None, True, (), bool(more.get("match")), bool(more.get("match")),
                     (f"day_fact.{column_}",), _at(name), **more)
    by_name = {"match": _each("filters.word", lambda name: (rules.words_key(name), None), 20),
               "narrow": lambda held, rows: frozenset(r["word"] for r in rows if r["word"] and rules.words_key(r["word"]) in held)}
    return Area(
        "events", "What the person said happened, by its days: one that touches the range is there, and one with no last day "
                  "goes on. One to come is in read_log and get_figures.", ("event", "events"), "events", ("day_fact",),
        lambda *asked: happened.load_events(*asked), (
            Field("date", "The first day.", None, None, True, (), False, False, ("day_fact.on_date",), _at("date")),
            an_id(shapes.EVENT), about(shapes.EVENT), text("word", "The person's own words.", "word", **by_name),
            text("until", "The last day, or null: none was said.", "until"),
            Field("events", "One for each: count it.", "count", None, False, (), False, False, (), _one)),
        shape=shapes.EVENT, to_come=True, alike=alike_events), Area(
        "numbers", "The scores and tests the person gave. get_figures averages them.", ("number", "numbers"), "numbers", ("day_fact",),
        lambda *asked: happened.load_numbers(*asked), (
            Field("date", "The day.", None, None, True, (), False, False, ("day_fact.on_date",), _at("date")),
            an_id(shapes.NUMBER), about(shapes.NUMBER), text("word", "A test's name.", "word", **by_name),
            Field("value", "The figure, in its unit.", "goal_target", None, True, (), False, False, ("day_fact.value",), _at("value")),
            text("unit", "What a test is measured in. null: a score, from 0 to 10.", "unit"),
            text("moment", "Before, during or after training, or null.", "moment",
                 match=one_of("moment", "moment", shapes.MOMENTS)),
            text("method", "How a test was done, or null.", "method"),
            Field("numbers", "One for each: count it.", "count", None, False, (), False, False, (), _one)), shape=shapes.NUMBER,
        alike=alike_numbers, called=lambda row: row["word"] or pieces.called(row["about"]))  # a test by its own name


# ---------------------------------------------------------------- what a person takes and tracks (app/thing_store.py)

THINGS_MOST = 20  # the names one filter refuses at most


def _by_names(s: Session, user: User, sort: str, today: date) -> dict[int, dict]:
    """{each thing of a sort: what a row of it is called, every name a filter finds it by, and the day from which it is asked of food, or
    None}, as it is read now."""
    into, names, held = things.roots(s, user.id), things.names_of(s, user.id), things.food_from(s, user.id, today)
    every_one = {thing.id: thing for thing in s.scalars(select(Thing).where(Thing.user_id == user.id))}
    return {at: {"thing": every_one[root].name, "unit": every_one[root].unit, "live": every_one[at].deleted_at is None,
                 "names": frozenset(map(rules.words_key, names[root])),
                 "in_food": held.get(root) if every_one[root].followed == things.IN_FOOD_TOO else None} for at, root in into.items() if every_one[root].sort == sort}


# The word calls and answers have for a kind, where its versions are kept under another.
_CALLED = {Tally.public_kind: taken.KIND}


def load_amounts(s: Session, user: User, start, end) -> Sequence[Row]:
    today = users.today_for(user)

    def read():
        of = {held["thing"]: held for held in _by_names(s, user, things.SUBSTANCE, today).values() if held["live"]}
        return [{**row, "called": _CALLED.get(row["kind"], row["kind"]), "names": of[row["thing"]]["names"],
                 "in_food": of[row["thing"]]["in_food"], "as_said": None if row["said_value"] is None else holding.sent(
                     row["said_value"], row["said_unit"], row["said_per"], of_food=row["kind"] == FoodEntry.public_kind)}
                for row in amounts.load(s, user, start, end, today)]
    return kept(s, user, today, ("amounts of", start, end), read)


def alike_amounts(s: Session, user: User, today: date) -> list[Alike]:
    of, out = _by_names(s, user, things.SUBSTANCE, today), []
    for model in amounts.ENTRIES:
        for one in _sorts(s, select(model.date.label("on"), model.id, Amount.thing_id, Amount.source, _there(Amount.value).label(
                "value")).join(Amount, and_(Amount.user_id == model.user_id, getattr(Amount, link(model)) == model.id)).where(
                    *_live(model, user)), today, kind=model.public_kind, name="", as_said=None):
            if of[one.row["thing_id"]]["live"]:
                one.row.update(of[one.row["thing_id"]], called=_CALLED.get(model.public_kind, model.public_kind),
                               as_said=one.row["value"])
                out.append(one)
    return out + _alike_counts(s, user, today)


def _alike_counts(s: Session, user: User, today: date) -> list[Alike]:
    """The same of the counts that are amounts (amounts.counted), one for each thing."""
    every, by = {thing.id: thing for thing in s.scalars(select(Thing).where(Thing.user_id == user.id))}, {}
    of = {held["thing"]: held for held in _by_names(s, user, things.SUBSTANCE, today).values() if held["live"]}
    for row in amounts.counted(s, user, None, None, today, every, things.roots(s, user.id)):
        if row["thing"] in of:
            by.setdefault(row["thing"], []).append(row)
    newer, older = today - timedelta(days=WINDOW), today - timedelta(days=2 * WINDOW)
    return [Alike({**max(rows, key=lambda row: (row["date"], row["id"])), **of[name], "called": taken.KIND, "as_said": 1}, len(rows),
                  min(row["date"] for row in rows), max(row["date"] for row in rows), sum(row["date"] > newer for row in rows),
                  sum(older < row["date"] <= newer for row in rows)) for name, rows in by.items()]


def load_taken(s: Session, user: User, start, end, today: date | None = None) -> Sequence[Row]:
    """An entry of a deleted thing is there: it is kept, and what it holds counts."""
    today = today or users.today_for(user)

    def read():
        of = _by_names(s, user, things.OWN, today)
        return [{"date": on, "id": at, "how_many": count, "form": form, "notes": notes or None, **of[thing_id]}
                for at, on, thing_id, count, form, notes in s.execute(select(
                    Tally.id, Tally.date, Tally.thing_id, Tally.value, Tally.word, Tally.notes).where(
                        *_live(Tally, user, start, end, today)).order_by(Tally.id))]
    return kept(s, user, today, ("taken", start, end), read)


def alike_taken(s: Session, user: User, today: date) -> list[Alike]:
    of = _by_names(s, user, things.OWN, today)
    found = _sorts(s, select(Tally.date.label("on"), Tally.id, Tally.thing_id, Tally.word.label("form"), _there(func.nullif(
        Tally.notes, "")).label("notes")).where(*_live(Tally, user)), today, how_many=1)
    for one in found:
        one.row.update(of[one.row["thing_id"]])
    return found


def _uses(user: User, start, end, today: date):
    """(on, thing_id) of each entry of a thing: a time it was taken, or an entry that holds it."""
    held = (select(model.date, Amount.thing_id).join(Amount, and_(
        Amount.user_id == model.user_id, getattr(Amount, link(model)) == model.id)).where(*_live(model, user, start, end, today))
        for model in amounts.ENTRIES)
    return union_all(select(Tally.date.label("on"), Tally.thing_id.label("thing_id")).where(
        *_live(Tally, user, start, end, today)), *held).subquery().c


def load_things(s: Session, user: User, start, end) -> Sequence[Row]:
    """Every live thing whatever the range, one that was joined to another among that one's names. times_logged counts its entries in
    the range, and date is the day it was made, in the person's zone."""
    today, zone = users.today_for(user), users.zone_for(user.time_zone)

    def read():
        into, names, times = things.roots(s, user.id), things.names_of(s, user.id), {}
        used = _uses(user, start, end, today)
        for at, count in s.execute(select(used.thing_id, func.count()).group_by(used.thing_id)):
            times[into[at]] = times.get(into[at], 0) + count
        every = {thing.id: thing for thing in s.scalars(select(Thing).where(Thing.user_id == user.id).order_by(Thing.id))}
        live = [thing for thing in every.values() if thing.deleted_at is None and into[thing.id] == thing.id]
        substances = {thing.name: thing.id for thing in live if thing.sort == things.SUBSTANCE}
        for row in amounts.counted(s, user, start, end, today, every, into):
            if (at := substances.get(row["thing"])) is not None:
                times[at] = times.get(at, 0) + 1
        holds = holding.each_in_words(s, [thing for thing in live if thing.sort == things.OWN])
        return [{"date": thing.created_at.astimezone(zone).date(), "id": thing.id, "name": thing.name, "sort": thing.sort,
                 "names": frozenset(map(rules.words_key, names[thing.id])),
                 "other_names": ", ".join(name for name in names[thing.id] if name != thing.name) or None,
                 "unit": thing.unit, "followed": str(tracked.shown(thing)).lower(), "holds": holds.get(thing.id) or None,
                 "times_logged": times.get(thing.id, 0)} for thing in live]
    return kept(s, user, today, ("things", start, end), read)


def thing_days(s: Session, user: User, start, end) -> set[date]:
    """The days in range with an entry of a thing."""
    today = users.today_for(user)
    return {metrics.on_or_before(on, today) for on in s.scalars(select(_uses(user, start, end, today).on).distinct())}


def _one_thing(name: str, why: str, total: str, query: Query, alone: tuple[str, ...] = ("share",)) -> dict | None:
    """A field's guard: its totals need one thing, or a row for each. alone: those that a row for each does not mend, as a share across
    things is a part of nothing, and days_logged speaks for one."""
    if total == "count" or len(query.filters.get("name", ())) == 1 or "name" in query.groups and total not in alone:
        return None
    return rules.error("invalid_field", f"{name} is of more than one thing, so its {f'{total} needs one of them' if total in alone else why}.",
                       "Filter on one name, as area things has it" + ("." if total in alone else ", or send group_by name."))


def days_of_one(s: Session, user: User, query: Query) -> tuple[set[date], days.Counted] | None:
    """Area.of_one of what is held: amounts.by_day says which days count. From food too, where the person tracks it there or the query
    asks for food by its kind."""
    of = {held["thing"]: (at, held) for at, held in _by_names(s, user, things.SUBSTANCE, query.today).items() if held["live"]}
    asked = [of[name] for name in query.filters.get("name", ()) if name in of]
    if len(asked) != 1:
        return None
    [(at, held)], food = asked, FoodEntry.public_kind
    from_day = (date.min if food in query.filters["kind"] else None) if "kind" in query.filters else held["in_food"]
    since = [(date.min, from_day == date.min), *([] if from_day in (None, date.min) else [(from_day, True)])]
    out = amounts.in_parts(s, user, s.get(Thing, at), since, query.start, query.end, query.today)
    return set(out.sums), dataclasses.replace(out.counted, of=lambda row: from_day is not None or row["kind"] != food)


def no_line(s: Session, user: User, query: Query, rows: Sequence[Row]) -> str | None:
    """How many foods of the range say nothing of what these rows are of, where the person tracks it in food, from the day it is asked."""
    if "kind" in query.filters and FoodEntry.public_kind not in query.filters["kind"]:
        return None
    asked, unsaid = {row["thing"] for row in rows if row["in_food"]}, []
    every_one = [row for row in load_amounts(s, user, query.start, query.end) if row["thing"] in asked]
    for name, day in {row["thing"]: row["in_food"] for row in every_one}.items():
        eaten = amounts.foods(s, user, query.start if day <= (query.start or date.min) else day, query.end, query.today)
        of = amounts.totals([row for row in every_one if row["thing"] == name and row["date"] >= day], eaten)
        if name in of and of[name].unsaid:
            unsaid.append((name, of[name].unsaid, eaten))
    says = [f"{formatting.show(n, 'count')} of {formatting.show(eaten, 'count')} {'food has' if eaten == 1 else 'foods have'} no line for "
            f"{rules.quote(name)}" for name, n, eaten in unsaid[:holding.SAID_EACH]]
    more = len(unsaid) - len(says)
    return f"{', '.join(says)}{f', and it is so of {more} more' if more > 0 else ''}." if says else None


_THING_NAMED = {"match": _each("filters.name", lambda name: (rules.words_key(name), None), THINGS_MOST),
                "narrow": lambda held, rows: frozenset(name for row in rows for name in (row.get("thing") or row["name"],)
                                                       if held & row["names"])}


def _things() -> tuple[Area, Area, Area]:
    def text(name: str, meaning: str, *columns: str, key: str = "", **more) -> Field:
        return Field(name, meaning, None, None, True, (), bool(more.get("match")), bool(more.get("match")), columns, _at(key or name), **more)
    entry_kinds = (FoodEntry.public_kind, taken.KIND)
    forms = {"match": _each("filters.form", lambda form: (rules.words_key(form), None), THINGS_MOST),
             "narrow": lambda held, rows: frozenset(r["form"] for r in rows if r["form"] and rules.words_key(r["form"]) in held)}
    return Area(
        "amounts", "How much of one thing one entry holds, such as a mineral in a food or a pill. A food's kcal, protein, carbs and "
                   "fat are in food.", ("amount", "amounts"), "amounts", ("amount", "food_log", "day_fact"), load_amounts, (
            Field("date", "The entry's day.", None, None, True, (), False, False, (), _at("date")),
            Field("id", "The entry's id, for edit_entry with the kind beside it.", None, None, True, (), False, False, (), _at("id")),
            text("kind", f"What holds it: {' or '.join(entry_kinds)}.", key="called", match=one_of("kind", "kind", entry_kinds)),
            text("in", "The food, or what was taken, in the person's words.", key="name"),
            text("name", "What it is an amount of. A filter takes any name the person has for it.", "thing.name", "thing_name.name",
                 key="thing", **_THING_NAMED),
            Field("value", "How much of it the whole entry holds, in unit, or null: not known, never 0. Its totals need one name, or "
                           "group_by name. avg is an entry's. per_day is a day's, of one name, over the days where every amount "
                           "is known.", "amount", None, True, T, False, False, ("amount.value",), _at("value"),
                  guard=partial(_one_thing, "value", "totals mix units", alone=("share", "per_day")), by_day=("per_day",),
                  grows=lambda row: row["kind"] == FoodEntry.public_kind, owed=True,
                  guessed=lambda row: row["value"] if row["source"] in amounts.ESTIMATED else 0),
            text("unit", "The unit of value.", "thing.unit"),
            text("source", "Where the figure is from: said, label, web or estimate. none: not known.", "amount.source",
                 match=one_of("source", "source", SOURCES)),
            Field("estimated", "true when value is an estimate: from the web, or the assistant's own. null: not known.", None, None,
                  False, (), True, False, (), lambda row: None if row["value"] is None else row["source"] in amounts.ESTIMATED,
                  match=true_or_false("estimated")),
            text("as_said", "The figure as it was sent, and how many it was for.", "amount.said_value", "amount.said_unit",
                 "amount.said_per"),
            Field("amounts", "One for each: count it.", "count", None, False, (), False, False, (), _one)),
        order=("-date", "kind", "-id"), alike=alike_amounts, unsaid=no_line, of_one=days_of_one,
        counts=lambda *asked: days.Counted(left=food_days(*asked).left)), Area(
        "taken", "One time the person took or did something, such as a pill or a sauna. What it holds is in amounts.",
        ("time taken", "times taken"), "times", ("day_fact",), load_taken, (
            Field("date", "The day.", None, None, True, (), False, False, ("day_fact.on_date",), _at("date")),
            Field("id", "The entry's id, for edit_entry with kind taken.", None, None, True, (), False, False, ("day_fact.id",),
                  _at("id")),
            text("name", "What it was. A filter takes any name the person has for it.", "day_fact.thing_id", key="thing", **_THING_NAMED),
            Field("how_many", "How many, such as 2 pills. Its totals need one name, or group_by name. Its per_day divides by the days "
                              "with it.", "amount", None, True, T, False, False, ("day_fact.value",), _at("how_many"),
                  per_day_by="rows", guard=partial(_one_thing, "how_many", "totals mix them"), by_day=("per_day",)),
            text("form", "The person's word for one, such as scoop, or null.", "day_fact.word", **forms),
            text("notes", "The person's note, or null.", "day_fact.notes"),
            Field("times", "One for each: count it.", "count", None, False, (), False, False, (), _one)),
        shape=shapes.TALLY, counts=days.growing, alike=alike_taken, called=_at("thing")), Area(
        "things", "One thing the person takes, does or tracks. The range counts its use.", ("thing", "things"), "things",
        ("thing", "thing_name"), load_things, (
            Field("id", "The thing's id, for edit_entry with kind thing.", None, None, True, (), False, False, ("thing.id",), _at("id")),
            text("name", "Its name. A filter takes any name the person has for it.", "thing.name", **_THING_NAMED),
            text("other_names", "The other names it goes by, or null.", "thing_name.name"),
            text("sort", f"{SORTS[0]}: what a food or a pill holds. {SORTS[1]}: what is taken or done.", "thing.sort",
                 match=one_of("sort", "sort", SORTS)),
            text("unit", "What it is kept in, such as mg, or the person's word for one of it. null: none.", "thing.unit"),
            text("followed", "Whether the person tracks it. true: yes, from food too where a food can hold it. "
                             f"{tracked.TAKEN_ALONE}: from what they take alone. false: no.", "thing.followed",
                 match=_followed),
            text("holds", "What one of it holds, or null."),
            Field("times_logged", "Its entries in the range, or those that hold it.", "count", None, False, ("sum", "max"), False, False,
                  (), _at("times_logged"), total_quantity=AVG),
            Field("things", "One for each: count it.", "count", None, False, (), False, False, (), _one)),
        groups=(), ranged=False, logged_days=thing_days, order=("-times_logged", "name"))


def _followed(value):
    """A filter's word for it, or true and false as they are."""
    return one_of("followed", "word for it", tracked.FOLLOW)(str(value).lower() if isinstance(value, bool) else value)


# ---------------------------------------------------------------- a look in a person's own words (app/own_look.py)

def load_looks(s: Session, user: User, start, end) -> Sequence[Row]:
    """Every look they have, whatever the range, as it was sent: one that Spotter can no longer wear or read too."""
    today, zone = users.today_for(user), users.zone_for(user.time_zone)

    def read():
        at = s.scalar(select(PersonLook.at).where(PersonLook.user_id == user.id))
        return [{"date": at.astimezone(zone).date(), "which": which, "look": text} for which, text in own_looks.kept(s, user.id)]
    return kept(s, user, today, ("looks",), read)


LOOKS = Area(
    "looks", "A look of cards and pages in the person's own words, as it was sent.", ("look", "looks"), "looks", ("person_look",),
    load_looks, (
        Field("date", "The day they were last changed or shown.", None, None, True, (), False, False, ("person_look.at",), _at("date")),
        Field("which", "now: the one that is on. before: the one before it. example: the one last shown.", None, None, False, (), True,
              True, (), _at("which"), match=one_of("which", "look", tuple(own_looks.WHICH.values()))),
        Field("look", "What set_look takes as own, as JSON. {} is Spotter's own look.", None, None, True, (), False, False,
              tuple(f"person_look.{column_}" for column_ in own_looks.WHICH), _at("look")),
        Field("looks", "One for each: count it.", "count", None, False, (), False, False, (), _one)),
    groups=(), ranged=False, order=())  # as own_looks gives them: now, before, example


AREAS: dict[str, Area] = {a.name: a for a in (LIFT_SETS, LIFT_SESSIONS, CARDIO, CLIMBS, WEIGH_INS, MEASUREMENTS, FOOD,
                                               SAVED_FOODS, DAYS, _days_said(), *_happened(), *_things(), LOOKS)}


_ENTRY = ("user_id", "dedupe_key", "logged_by", "created_at", "updated_at", "deleted_at")
# notes on the four that gained them with 0035: get_log gives an entry's note with the entry, and get_data has no field
# for it; a lift session's and a cardio entry's have been fields from the start.
INTERNAL_COLUMNS: dict[str, tuple[str, ...]] = {
    "weight_reading": (*_ENTRY, "revision", "original_unit", "original_value", "original_time", "zone", "occurred_at",
                       "notes"),
    "measurement_event": (*_ENTRY, "revision", "mode", "original_unit", "original_value", "original_time", "zone",
                          "occurred_at", "notes"),
    "activity_session": (*_ENTRY, "revision", "zone", "occurred_at", "original_time"),
    "activity_cardio": (*_ENTRY, "revision", "zone", "occurred_at", "original_time"),
    "activity_climb": (*_ENTRY, "revision", "zone", "occurred_at", "original_time", "notes"),
    "food_log": (*_ENTRY, "revision", "zone", "occurred_at", "original_time", "notes"),
    "activity_set": ("id", "user_id"),
    # What a person says (0036): an entry's own, its shape, which is its area, and place, which nothing writes.
    "day_fact": (*_ENTRY, "revision", "zone", "occurred_at", "original_time", "shape", "place"),
    # What a person takes or follows (0044). A joined one is a name of the one it is read as, and what holds an amount is its entry.
    "thing": ("user_id", "same_as", "revision", "created_at", "updated_at", "deleted_at"),
    "thing_name": ("id", "user_id", "thing_id", "sort", "name_key", "created_at"),
    "amount": ("id", "user_id", "thing_id", *HOLDERS.values(), "created_at"),
    "person_look": ("id", "user_id", "rules"),  # 0045
    # A saved meal's items: find_food and the Foods page show them (macros-and-asking.md).
    "food_saved": ("user_id", "name_key", "created_at", "updated_at", "deleted_at", "items", "revision"),
    # A person's own exercise (Stage 9, 0031): whose it is, what its sets record, the shared one it is a kind of, its
    # revision and times. list_exercises and the person's own page read them, never get_data.
    "exercise": ("id", "key", "kind", "met", "compendium_code", "retired", "user_id", "scope", "records", "linked_id",
                 "revision", "created_at", "updated_at", "primary_muscles", "secondary_muscles", "muscle_source"),
    "usda_food": ("fdc_id", "data_type", "kcal_per_100g", "fetched_at", "protein_g_per_100g", "carbs_g_per_100g",
                  "fat_g_per_100g", "macros_read"),
}
OTHER_TABLES: dict[str, str] = {
    "fitness_writer": "Each kind's counter.",
    "fitness_receipt": "Private retry protection.",
    "weight_proposal": "Private uncommitted changes.",
    "weight_revision": "Prior values available in the personal export.",
    "measurement_revision": "Prior values available in the personal export.",
    "fitness_revision": "Prior values available in the personal export.",
    "user": "The settings: whoami gives them.",
    "plan_goal": "get_figures, with show goals, reads goals; the open ones ride along with the data.",
    "plan_routine": "get_routines reads them.",
    "plan_program": "get_routines reads it.",
    "plan_change": "Dated plan changes available in the personal export.",
    # get_data with area context reads notes, under the two choices, as a branch
    # of its own, never through AREAS, so what_is_logged never counts them.
    "memory_note": "get_data with area context reads notes, only under the person's two choices.",
    "memory_revision": "Prior notes are private; the export carries them when the person ticks the box.",
    "memory_choice": "Private memory choices.",
    "person_order": "The order the person gave their goals and notes; the export carries it with the notes.",
    # The record of imports (Stage 9): no read takes it; a batch's undo and the import itself do.
    "import_batch": "Internal: the record of an import, for its token and its undo.",
    "import_item": "Internal: what an import wrote, for its undo and the next import of the same file.",
    "import_stage": "Internal: a file's rows held for an import, until they end.",
    "import_mapping": "A person's saved column choices, offered for the next file with the same columns; the export "
                      "carries them in import_mappings.csv.",
    "import_choice": "Internal: a staged import's choice for a day Spotter already holds.",
    "import_undo": "Internal: what an import's undo did, for the page that says so.",
    "import_shape_seen": "Internal: an account's count of a file's columns, kept as a hash.",
    "import_shape": "Internal: a file's columns, which the owner reads once 3 accounts bring them.",
    # An import written in parts (P6, 0034): no read takes them; the import page shows the run's progress.
    "import_run": "Internal: an import being written in parts, its state and counts, for its page and its undo.",
    "import_rows": "Internal: a large file's rows held for an import until the person's yes or its end.",
    "import_part": "Internal: one part of an import being written, for the writing and its undo.",
    "import_run_exercise": "Internal: the exercises an import being written names, kept until it is done.",
    # A person's own names for exercises (Stage 9, 0031): list_exercises gives them with each exercise.
    "exercise_alias": "list_exercises gives the person's own names for an exercise with it.",
    "call_log": "Internal: what calls did.",
    "write_key": "Internal: a write's own key.",
    "feedback": "Internal: the notes people send Spotter's maker.",
    "owner_action": "Internal: the owner's record of each suspend and lift.",  # owner-accounts.md decision 19
    "consent_event": "Internal: the person's choices, each yes and take-back.",  # consent-and-policy.md, 0018
    "usda_search": "Internal: the USDA lookup's cache.",
    # What a person says of a day, the targets they had and what Spotter asked them (0036).
    "target_change": "get_data gives the targets a past day had beside its rows, never as an area.",
    "question_asked": "Internal: what Spotter offered to ask the person, and whether they answered.",
    "question_choice": "whoami gives it as suggest_questions, and update_settings sets it.",
    # What a person wants of Spotter (0039).
    "person_want": "whoami gives the answers as wants, and update_settings sets them.",
}
