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
reads are kept on the session (session.info) for the call (kept), so the days area and what_is_logged read each table once.
first_day is where the record begins, for whatever goes over all there is.

Every stored weight is kg and every distance km; a field's value is in stored units. Its column name follows the
person's units (column): weight_kg or weight_lb, distance_km or distance_mi, speed_kmh or speed_mph, pace_per_km or
pace_per_mi. Either name finds the field (field_named, R3).

INTERNAL_COLUMNS names each area table's columns no field reads, and OTHER_TABLES every table no area reads, with
why: a test holds the two and the fields' columns to app/models.py.
"""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from types import MappingProxyType

from sqlalchemy import and_, case, func, select, union_all
from sqlalchemy.orm import Session

from app import exercises, formatting, measure_store, metrics, rules, shape_store, shapes, users
from app.fitness_store import (
    ActivityCardio as CardioEntry, ActivitySession as LiftSession, ActivitySet as LiftSet, FoodLog as FoodEntry,
    FoodSaved as SavedFood,
)
from app.models import FOOD_SOURCES, MEALS, Exercise, UsdaFood, User
from app.services import body, days, happened
from app.services.goals import DAILY_AMOUNTS, KINDS as GOALS, KINDS_NOW
from app.weight_store import Weight

Row = dict

# ---------------------------------------------------------------- the words data.py shares with a field (R9)

ROW_KEYS = ("date", "id")
FIELD_COLUMNS = ("field", "meaning", "unit", "from", "totals", "filter", "group", "filled")
PERIOD_CELLS = ("days", "days_logged")
TIME_GROUPS = ("day", "week", "month")
# what_is_logged's summary counts these.
SUMMARY_AREAS = ("lift_sessions", "cardio", "weigh_ins", "measurements", "food", "days_said", "events", "numbers")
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
    filter: bool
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
    default: bool = True      # a default column with no fields sent
    key: Callable[[Row], object] | None = None      # a group's key when it is not value
    shown: Callable[[list[Row]], object] | None = None   # a group's cell from its rows
    total_quantity: dict[str, str] = field(default_factory=dict)   # total to quantity; else the field's
    # The totals that go by whole days of what adds up through a day: some days are out of them (Area.counts). grows:
    # whether a row is of such a thing, for a field that holds several.
    by_day: tuple[str, ...] = ()
    grows: Callable[[Row], bool] = lambda row: True
    # A filter's matched value narrowed by the person's own rows, all time, after the load (data._narrowed): a plain
    # word on family takes the families of the candidates this person logged (exercise-list.md R18).
    narrow: Callable[[object, list[Row]], object] | None = None


@dataclass(frozen=True)
class Area:
    name: str
    meaning: str
    noun: tuple[str, str]     # the summary's words, one and many
    count_field: str          # the field that counts rows
    tables: tuple[str, ...]   # the tables it reads
    load: Callable[[Session, User, date | None, date | None], Sequence[Row]]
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
    shape: str | None = None   # the shape (shapes.py) its rows are of, where its table keeps several
    to_come: bool = False      # an entry dated after today is one to come, and is not today's


# ---------------------------------------------------------------- names and units

_SWAPS = {"weight": ("_kg", "_lb"), "distance": ("_km", "_mi"), "speed": ("_kmh", "_mph"),
          "pace": ("_per_km", "_per_mi")}


def _converted(f: Field, units) -> bool:
    if f.unit == "weight":
        return units.weight == "lb"
    return f.unit in _SWAPS and units.distance == "mi"


def column(f: Field, units) -> str:
    """The field's name in the person's units: weight_lb on a lb account."""
    if f.unit in _SWAPS and _converted(f, units) and f.name.endswith(_SWAPS[f.unit][0]):
        return f.name[:-len(_SWAPS[f.unit][0])] + _SWAPS[f.unit][1]
    return f.name


def names_of(f: Field) -> tuple[str, ...]:
    """Every name the field answers to: its base name and, for a field in units, the other unit's (R3)."""
    if f.unit in _SWAPS and f.name.endswith(_SWAPS[f.unit][0]):
        return f.name, f.name[:-len(_SWAPS[f.unit][0])] + _SWAPS[f.unit][1]
    return (f.name,)


def field_named(area: Area, name) -> Field | None:
    """The area's field of this name, in either unit."""
    if not isinstance(name, str):
        return None
    return next((f for f in area.fields if name in names_of(f)), None)


def unit_word(f: Field, units) -> str | None:
    """The field's unit in the person's units, as what_is_logged gives it."""
    if f.unit == "weight":
        return formatting.unit_word("weight", units)
    if f.unit in ("distance", "speed"):
        return formatting.unit_word(f.unit, units)
    if f.unit == "pace":
        return "m:ss per " + formatting.unit_word("distance", units)
    return f.unit


def is_pace(f: Field) -> bool:
    """A pace is text, m:ss, and sorts by its minutes."""
    return f.unit == "pace"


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


def _lifting(s: Session, user: User, start, end) -> Sequence[tuple]:
    """Every live session in range with its sets and lifts, in one statement: (session id, date, notes, set id, set
    number, weight, reps, time_s, distance_m, lift, category), a session with no set once with nulls."""
    today = users.today_for(user)

    def read():
        return list(s.execute(
            select(LiftSession.id, LiftSession.date, LiftSession.notes, LiftSet.id, LiftSet.set_number,
                   LiftSet.weight_kg, LiftSet.reps, LiftSet.time_s, LiftSet.distance_m, Exercise.name,
                   Exercise.category)
            .outerjoin(LiftSet, LiftSet.session_id == LiftSession.id)
            .outerjoin(Exercise, Exercise.id == LiftSet.exercise_id)
            .where(LiftSession.user_id == user.id, LiftSession.deleted_at.is_(None),
                   *_range(LiftSession.date, start, end, today))
            .order_by(LiftSession.id, LiftSet.id)))
    return kept(s, user, today, ("lifting", start, end), read)


def load_sets(s: Session, user: User, start, end) -> list[Row]:
    return [{"date": d, "id": set_id, "session_id": sid, "exercise": lift, "category": category,
             "set_number": number, "weight_kg": weight, "reps": reps, "time_s": time_s, "distance_m": distance_m}
            for sid, d, _, set_id, number, weight, reps, time_s, distance_m, lift, category
            in _lifting(s, user, start, end) if set_id is not None]


def load_sessions(s: Session, user: User, start, end) -> list[Row]:
    out: dict[int, Row] = {}
    for sid, d, notes, set_id, _, weight, reps, _, _, lift, _ in _lifting(s, user, start, end):
        row = out.setdefault(sid, {"date": d, "id": sid, "notes": notes, "sets": []})
        if set_id is not None:
            row["sets"].append((lift, weight, reps))
    return list(out.values())


def load_cardio(s: Session, user: User, start, end) -> Sequence[Row]:
    today = users.today_for(user)
    c = CardioEntry

    def read():
        return [{"date": d, "id": i, "activity": name, "category": category, "minutes": minutes, "distance_km": km,
                 "speed_kmh": kmh, "incline_pct": incline, "avg_hr": hr, "machine_kcal": machine,
                 "estimated_kcal": estimate, "estimate_weight_kg": weight, "notes": notes}
                for i, d, name, category, minutes, km, kmh, incline, hr, machine, estimate, weight, notes in s.execute(
                    select(c.id, c.date, Exercise.name, Exercise.category, c.minutes, c.distance_km, c.speed_kmh,
                           c.incline_pct, c.avg_hr, c.machine_kcal, c.estimated_kcal, c.estimate_weight_kg, c.notes)
                    .join(Exercise, Exercise.id == c.exercise_id)
                    .where(c.user_id == user.id, c.deleted_at.is_(None), *_range(c.date, start, end, today))
                    .order_by(c.id))]
    return kept(s, user, today, ("cardio", start, end), read)


def load_weigh_ins(s: Session, user: User, start, end) -> Sequence[Row]:
    today = users.today_for(user)

    def read():
        query = select(Weight.id, Weight.date, Weight.kg, Weight.occurred_at).where(
            Weight.user_id == user.id, Weight.deleted_at.is_(None), *_range(Weight.date, start, end, today))
        return [{"date": d, "id": i, "kg": kg, "occurrence": (at is None, at)}
                for i, d, kg, at in s.execute(query.order_by(Weight.id))]
    return kept(s, user, today, ("weigh_ins", start, end), read)


def load_measurements(s: Session, user: User, start, end) -> Sequence[Row]:
    """One row a kind a day, its value the one fold (measure_store.days); id is the deciding event's."""
    today = users.today_for(user)

    def read():
        found = measure_store.days(s, user.id, start=start, end=end if end is not None and end < today else None,
                                   today=today)
        return [{"date": d.date, "id": d.id, "kind": d.kind, "value": d.value, "unit": d.unit}
                for d in sorted(found, key=lambda d: d.id)]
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
                    .where(e.user_id == user.id, e.deleted_at.is_(None), *_range(e.date, start, end, today))
                    .order_by(e.id))]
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
                 "times_logged": used.get(f.id, (0, None))[0], "last_logged": used.get(f.id, (0, None))[1]}
                for f in s.scalars(select(SavedFood).where(SavedFood.user_id == user.id,
                                                            SavedFood.deleted_at.is_(None)).order_by(SavedFood.id))]
    return kept(s, user, today, ("saved_foods", start, end), read)


def saved_food_days(s: Session, user: User, start, end) -> set[date]:
    """The days in range with a food entry of a saved food."""
    today = users.today_for(user)
    return {metrics.on_or_before(r["date"], today) for r in load_food(s, user, start, end)
            if r["saved_food_id"] is not None}


def load_days(s: Session, user: User, start, end) -> list[Row]:
    """One row a day of the range, empty days included, from the other areas' loaders. Left open, the range runs
    from the first day there is (first_day) to today."""
    today = users.today_for(user)
    first = first_day(s, user, today=today) if start is None else start
    last = today if end is None else end
    if first is None or first > last:
        return []
    out = {first + timedelta(days=n): {"date": first + timedelta(days=n), "id": None, "lift_sessions": 0,
                                       "lift_sets": 0, "volume_kg": 0, "cardio_entries": 0, "cardio_minutes": 0,
                                       "food_entries": 0, "kcal": None, "weigh_in": None, "measurements": 0}
           for n in range((last - first).days + 1)}
    for nothing in days.food(s, user.id, first, last, today).nothing:
        out[nothing]["kcal"] = 0

    def day(row) -> Row | None:
        return out.get(metrics.on_or_before(row["date"], today))

    for row in load_sessions(s, user, start, end):
        if (d := day(row)) is not None:
            d["lift_sessions"] += 1
            d["lift_sets"] += len(row["sets"])
            d["volume_kg"] += _sets_volume(row)
    for row in load_cardio(s, user, start, end):
        if (d := day(row)) is not None:
            d["cardio_entries"] += 1
            d["cardio_minutes"] += row["minutes"]
    for row in load_food(s, user, start, end):
        if (d := day(row)) is not None:
            d["food_entries"] += 1
            d["kcal"] = (d["kcal"] or 0) + int(row["kcal"])
    readings = sorted(load_weigh_ins(s, user, start, end), key=lambda r: metrics.order_key(r["date"], r["id"], today))
    for on, kg in body.series([(row["date"], row["kg"]) for row in readings], today):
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


# ---------------------------------------------------------------- the goals that ride with the data

LIFT_CATEGORY = dict(exercises.LIFTS)
CARDIO_CATEGORY = {name: category for name, category, _, _ in exercises.CARDIO}


def _lift_passes(name: str | None, filters: dict) -> bool:
    """A lift goal rides when its lift passes every lift filter sent: a muscle at either weight (R13)."""
    shared = rules.linked_lift(name)  # a person's own lift: the shared one it is a kind of, for coverage alone
    checks = {"exercise": lambda: name, "exercises": lambda: name, "category": lambda: LIFT_CATEGORY.get(shared),
              "region": lambda: exercises.REGIONS.get(shared), "family": lambda: _family({"exercise": name})}
    for key, value_of in checks.items():
        if key in filters and value_of() not in filters[key]:
            return False
    return "muscle" not in filters or bool(set(exercises.MUSCLES.get(shared, {})) & filters["muscle"])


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


def _one(row: Row) -> int:
    return 1


def volume(lift: str | None, weight_kg, reps) -> float | None:
    """One set's volume by its lift's load type and sides (contract exercise-list.md, "Load types and sides";
    metrics.set_volume): x 2 for a pair (per_hand), x 2 for one side at a time (sides each). None with no reps, 0 at
    0 kg or below. A name not on the list, a retired one, is weight x reps."""
    row = exercises.BY_NAME.get(lift) if isinstance(lift, str) and rules.own_row(lift) is None else None
    return metrics.set_volume(weight_kg, reps, pair=row is not None and row.load_type == "per_hand",
                              one_side=row is not None and row.sides == "each")


def _volume(row: Row) -> float | None:
    return volume(row["exercise"], row["weight_kg"], row["reps"])


def _sets_volume(row: Row) -> float:
    """A session's volume: its sets' by the rule, a set with none (a hold, a carry) adding nothing."""
    return sum(v for v in (volume(lift, w, r) for lift, w, r in row["sets"]) if v is not None)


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
    """The lift's primary muscle; a person's own lift's from the lift it is a kind of, None when it is linked to
    none (rules.linked_lift)."""
    return next((m for m, w in exercises.MUSCLES.get(rules.linked_lift(row["exercise"]), {}).items() if w == 1), None)


def _muscles(row: Row) -> list[tuple[str, float]]:
    return list(exercises.MUSCLES.get(rules.linked_lift(row["exercise"]), {}).items())


def _region(row: Row) -> str | None:
    return exercises.REGIONS.get(rules.linked_lift(row["exercise"]))


def _lifts_in(row: Row) -> list[str]:
    return list(dict.fromkeys(lift for lift, _, _ in row["sets"]))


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


def _food_shown(rows: list[Row]) -> str:
    """The saved food's name, else the cached USDA description, else the description on the group's latest entry."""
    latest = max(rows, key=lambda r: (r["date"], r["id"]))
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
SUM = {"sum": "count_avg", "per_day": "count_avg"}


# ---------------------------------------------------------------- the areas, in what_is_logged's order

LIFT_SETS = Area(
    "lift_sets", "One set of a lift, in a live session.", ("set", "sets"), "sets",
    ("lift_set", "activity_set", "lift_session", "activity_session", "exercise"), load_sets, (
        Field("date", "The day trained.", None, None, True, (), False, False,
              ("lift_session.date", "activity_session.date"), _at("date")),
        Field("session_id", "The session's id, for edit_entry with kind lift_session.", None, None, True, (), False,
              False, ("lift_set.session_id", "activity_set.session_id"), _at("session_id")),
        Field("exercise", "The lift, as list_exercises names it.", None, None, True, (), True, True,
              ("lift_set.exercise_id", "activity_set.exercise_id", "exercise.name"),
              _at("exercise"), match=on_list("exercise", LIFT_NAMES)),
        Field("family", "The lift's movement on any equipment, named by its usual lift, such as Bench Press for "
                        "Dumbbell Bench Press. A filter takes any lift of it, or a plain word such as squat.", None,
              None, False, (), True, True, (), _family, match=family_filter(LIFT_NAMES), narrow=family_narrow,
              default=False),
        Field("category", "The lift's movement: squat, hinge, push, pull, carry, core or accessory.", None, None, True,
              (), True, True, ("exercise.category",), _at("category"),
              match=one_of("category", "category", exercises.CATEGORIES)),
        Field("region", "The body region the lift trains: upper, lower, core or full_body.", None, None, False, (),
              True, True, (), _region,
              match=one_of("region", "region", exercises.REGION_NAMES)),
        Field("muscle", "A muscle the lift works, as free-exercise-db names it, such as chest or triceps. As a column, "
                        "the lift's primary muscle. Grouped by, a set counts 1 for each primary muscle and 0.5 for "
                        "each secondary, in sets and volume.", None, None, False, (), True, True, (), _primary,
              fan=_muscles, match=one_of("muscle", "muscle", exercises.MUSCLE_NAMES), default=False),
        Field("set_number", "The set's number within its lift in the session, from 1.", "count", None, True, (), False,
              False, ("lift_set.set_number", "activity_set.set_number"), _at("set_number")),
        Field("weight_kg", "The weight lifted: one hand's for a pair, a minus weight for help, 0 for bodyweight "
                           "work.", "weight_kg", "weight", True,
              ("avg", "max", "min"), False, False, ("lift_set.weight_kg", "activity_set.weight_kg"), _at("weight_kg")),
        Field("reps", "Reps in the set.", "reps", None, True, ("sum", "avg", "max", "min", "per_day"), False, False,
              ("lift_set.reps", "activity_set.reps"), _at("reps"), total_quantity=AVG),
        Field("time_s", "A hold's or a carry's time in seconds, or null.", "seconds", "s", True,
              ("sum", "avg", "max", "min", "per_day"), False, False,
              ("lift_set.time_s", "activity_set.time_s"), _at("time_s")),
        Field("distance_m", "A carry's or a sled's distance in metres, or null.", "metres", "m", True,
              ("sum", "avg", "max", "min", "per_day"), False, False,
              ("lift_set.distance_m", "activity_set.distance_m"), _at("distance_m")),
        Field("estimated_max_kg", "Epley's estimated one-rep max: weight times 1 plus reps over 30. Null outside 1 to "
                                  "10 reps or at 0 kg.", "estimated_max", "weight", False, ("avg", "max", "min"),
              False, False, (), lambda row: metrics.epley(row["weight_kg"], row["reps"])),
        Field("volume_kg", VOLUME, "volume", "weight", False, T, False, False, (), _volume, weighted=True),
        Field("sets", "One for each set: count it, or sum it for sets weighted by muscle.", "count", None, False,
              ("sum", "per_day", "share"), False, False, (), _one, weighted=True, total_quantity=SUM),
    ),
    goals=lift_goals, goal_kinds=LIFT_GOALS)

LIFT_SESSIONS = Area(
    "lift_sessions", "One live lift session.", ("session", "sessions"), "sessions",
    ("lift_session", "activity_session", "lift_set", "activity_set", "exercise"), load_sessions, (
        Field("date", "The day trained.", None, None, True, (), False, False,
              ("lift_session.date", "activity_session.date"), _at("date")),
        Field("id", "The session's id, for edit_entry with kind lift_session.", None, None, True, (), False, False,
              ("lift_session.id", "activity_session.id"), _at("id")),
        Field("exercises", "The lifts in it, in the order done. A filter keeps the sessions that hold any of them.",
              None, None, False, (), True, False, ("lift_set.exercise_id", "activity_set.exercise_id", "exercise.name"),
              lambda row: ", ".join(_lifts_in(row)) or None, fan=lambda row: [(n, 1.0) for n in _lifts_in(row)],
              match=on_list("exercises", LIFT_NAMES)),
        Field("sets", "Sets in it.", "count", None, False, ("sum", "avg", "max", "min", "per_day"), False, False,
              ("lift_set.id", "activity_set.id"), lambda row: len(row["sets"]), total_quantity=AVG),
        Field("volume_kg", "Its sets' volume added up: " + ADDED_UP, "volume", "weight", False, T, False, False,
              ("lift_set.weight_kg", "activity_set.weight_kg", "lift_set.reps", "activity_set.reps"), _sets_volume),
        Field("notes", "The person's notes.", None, None, True, (), False, False,
              ("lift_session.notes", "activity_session.notes"),
              _at("notes")),
        Field("sessions", "One for each session: count it.", "count", None, False, ("share",), False, False, (), _one,
              total_quantity={"per_day": "count_avg"}),
    ),
    goals=lift_goals, goal_kinds=LIFT_GOALS)

CARDIO = Area(
    "cardio", "One live cardio entry.", ("entry", "entries"), "entries",
    ("cardio_entry", "activity_cardio", "exercise"), load_cardio, (
        Field("date", "The day.", None, None, True, (), False, False,
              ("cardio_entry.date", "activity_cardio.date"), _at("date")),
        Field("id", "The entry's id, for edit_entry with kind cardio_entry.", None, None, True, (), False, False,
              ("cardio_entry.id", "activity_cardio.id"), _at("id")),
        Field("activity", "The activity, as list_exercises names it.", None, None, True, (), True, True,
              ("cardio_entry.exercise_id", "activity_cardio.exercise_id", "exercise.name"), _at("activity"),
              match=on_list("activity", CARDIO_NAMES, "cardio")),
        Field("category", "walk, run, cycle, row, swim, machine or other.", None, None, True, (), True, False,
              ("exercise.category",), _at("category"),
              match=one_of("category", "category", exercises.CARDIO_CATEGORIES)),
        Field("minutes", "How long.", "minutes", "min", True, T, False, False,
              ("cardio_entry.minutes", "activity_cardio.minutes"),
              _at("minutes")),
        Field("distance_km", "How far, when given.", "km", "distance", True, T, False, False,
              ("cardio_entry.distance_km", "activity_cardio.distance_km"), _at("distance_km")),
        Field("pace_per_km", "Minutes per distance as m:ss. Its avg is total minutes over total distance. Its min is "
                             "the fastest.", "pace", "pace", False, ("avg", "max", "min"), False, False, (), _pace,
              ratio=("minutes", "distance_km")),
        Field("speed_kmh", "Speed, as given or worked out from distance and minutes.", "speed", "speed", True,
              ("max", "min"), False, False, ("cardio_entry.speed_kmh", "activity_cardio.speed_kmh"), _at("speed_kmh")),
        Field("incline_pct", "Incline, when given.", "incline", "%", True, ("avg", "max", "min"), False, False,
              ("cardio_entry.incline_pct", "activity_cardio.incline_pct"), _at("incline_pct")),
        Field("avg_hr", "Average heart rate, when given.", "bpm", "bpm", True, ("avg", "max", "min"), False, False,
              ("cardio_entry.avg_hr", "activity_cardio.avg_hr"), _at("avg_hr"), total_quantity={"avg": "count_avg"}),
        Field("machine_kcal", "The machine's or watch's calories, when given.", "kcal", "kcal", True, T, False, False,
              ("cardio_entry.machine_kcal", "activity_cardio.machine_kcal"), _at("machine_kcal")),
        Field("estimated_kcal", "Spotter's estimate: MET x 3.5 x body weight / 200 x minutes.", "kcal", "kcal", True, T,
              False, False, ("cardio_entry.estimated_kcal", "activity_cardio.estimated_kcal"), _at("estimated_kcal")),
        Field("estimate_weight_kg", "The body weight the estimate used.", "bodyweight_derived", "weight", True, (),
              False, False,
              ("cardio_entry.estimate_weight_kg", "activity_cardio.estimate_weight_kg"), _at("estimate_weight_kg")),
        Field("notes", "The person's notes.", None, None, True, (), False, False,
              ("cardio_entry.notes", "activity_cardio.notes"),
              _at("notes")),
        Field("entries", "One for each entry: count it.", "count", None, False, ("per_day", "share"), False, False, (),
              _one, total_quantity={"per_day": "count_avg"}),
    ),
    goals=cardio_goals, goal_kinds=CARDIO_GOALS)

WEIGH_INS = Area(
    "weigh_ins", "Individual readings, including repeats on one day.", ("weigh-in", "weigh-ins"), "weigh_ins", ("bodyweight", "weight_reading"),
    load_weigh_ins, (
        Field("date", "The day.", None, None, True, (), False, False, ("bodyweight.date", "weight_reading.date"), _at("date")),
        Field("id", "The weigh-in's id, for edit_entry with kind bodyweight.", None, None, True, (), False, False,
              ("bodyweight.id", "weight_reading.id"), _at("id")),
        Field("weight_kg", "Body weight.", "weigh_in", "weight", True, ("avg", "max", "min"), False, False,
              ("bodyweight.kg", "weight_reading.kg"), _at("kg")),
        Field("weigh_ins", "One for each weigh-in: count it.", "count", None, False, (), False, False, (), _one),
    ),
    goals=weight_goals, goal_kinds=("bodyweight",), order=("-date", "-occurrence", "-id"))

MEASUREMENTS = Area(
    "measurements", "One kind's value on one day: water and steps can come from several entries.",
    ("measurement", "measurements"), "values",
    ("measurement", "measurement_event"), load_measurements, (
        Field("date", "The day.", None, None, True, (), False, False, ("measurement.date", "measurement_event.date"),
              _at("date")),
        Field("id", "The id of the day's last entry of this kind. edit_entry with kind measurement changes that entry "
                    "alone, never the day's total: get_log gives each water and steps entry under events, with its own "
                    "id and value.", None, None, True, (), False, False,
              ("measurement.id", "measurement_event.id"), _at("id")),
        Field("kind", "waist, hips, chest, arm, thigh, steps, sleep_hours, resting_hr or water_ml.", None, None, True,
              (), True, True, ("measurement.kind", "measurement_event.kind"), _at("kind"),
              match=_each("filters.kind", _kind, len(rules.MEASUREMENTS))),
        Field("value", "The day's value, in unit: for water and steps, what the day's entries come to. Its totals need "
                       "one kind. sum, per_day and share only for steps, sleep_hours and water_ml. Its per_day divides "
                       "by the days with that kind.", None, None, False, T,
              False, False, ("measurement.value", "measurement_event.value"), _at("value"),
              row_quantity=_measurement_quantity,
              per_day_by="rows", guard=value_guard, by_day=("avg", "min", "per_day"),
              grows=lambda row: row["kind"] in measure_store.ADDING),
        Field("unit", "The kind's unit: cm, steps, h, bpm or ml.", None, None, True, (), False, False,
              ("measurement.unit", "measurement_event.unit"), _at("unit")),
        Field("values", "One for each measurement: count it.", "count", None, False, (), False, False, (), _one),
    ),
    goals=measurement_goals, goal_kinds=("measurement",), counts=days.growing)

FOOD = Area(
    "food", "One live food entry.", ("entry", "entries"), "entries",
    ("food_entry", "food_log", "saved_food", "food_saved", "usda_food"),
    load_food, (
        Field("date", "The day eaten.", None, None, True, (), False, False,
              ("food_entry.date", "food_log.date"), _at("date")),
        Field("id", "The entry's id, for edit_entry with kind food_entry.", None, None, True, (), False, False,
              ("food_entry.id", "food_log.id"), _at("id")),
        Field("meal", "breakfast, lunch, dinner or snack.", None, None, True, (), True, True,
              ("food_entry.meal", "food_log.meal"),
              _at("meal"), match=_each("filters.meal", _meal, len(MEALS))),
        Field("description", "What was eaten, as written.", None, None, True, (), False, False,
              ("food_entry.description", "food_log.description"), _at("description")),
        Field("food", "The saved or USDA food's name, else the description: what group_by food groups on.", None,
              None, False, (), False, True,
              ("saved_food.name", "food_saved.name", "usda_food.description"), _food_name, key=_food_key,
              shown=_food_shown),
        Field("kcal", "Calories, whole.", "kcal", "kcal", True, T, False, False, ("food_entry.kcal", "food_log.kcal"),
              lambda row: int(row["kcal"]), by_day=("per_day",)),
        Field("source", "Who gave the number: you_said, saved_food, usda or claude_estimate.", None, None, True, (),
              True, False,
              ("food_entry.source", "food_log.source"), _at("source"), match=one_of("source", "source", FOOD_SOURCES)),
        Field("estimated", "true when the number is an estimate.", None, None, True, (), True, False,
              ("food_entry.estimated", "food_log.estimated"), _at("estimated"), match=true_or_false("estimated")),
        Field("saved_food_id", "The saved food it came from, or null.", None, None, True, (), False, False,
              ("food_entry.saved_food_id", "food_log.saved_food_id"), _at("saved_food_id")),
        Field("servings", "Servings of the saved food.", "servings", None, True, ("sum", "avg"), False, False,
              ("food_entry.servings", "food_log.servings"), _at("servings")),
        Field("grams", "Grams of the USDA food.", "grams", "g", True, ("sum", "avg"), False, False,
              ("food_entry.grams", "food_log.grams"), _at("grams")),
        Field("usda_fdc_id", "The USDA food's id, or null.", None, None, True, (), False, False,
              ("food_entry.usda_fdc_id", "food_log.usda_fdc_id"), _at("usda_fdc_id")),
        # macros-and-asking.md decision 17: a macro's totals are Spotter's sums over the entries that hold it.
        Field("protein_g", "Protein in grams, or null: not logged, never 0 g. Its totals skip the nulls.", "grams", "g",
              True, T, False, False, ("food_entry.protein_g", "food_log.protein_g"), _at("protein_g"), by_day=("per_day",)),
        Field("carbs_g", "Carbs in grams, or null: not logged, never 0 g. Its totals skip the nulls.", "grams", "g",
              True, T, False, False, ("food_entry.carbs_g", "food_log.carbs_g"), _at("carbs_g"), by_day=("per_day",)),
        Field("fat_g", "Fat in grams, or null: not logged, never 0 g. Its totals skip the nulls.", "grams", "g", True,
              T, False, False, ("food_entry.fat_g", "food_log.fat_g"), _at("fat_g"), by_day=("per_day",)),
        Field("macros_estimated", "true when the grams are an estimate, null with none.", None, None, True, (), True,
              False, ("food_entry.macros_estimated", "food_log.macros_estimated"), _at("macros_estimated"),
              match=true_or_false("macros_estimated")),
        Field("portion", "How much was eaten, in the person's words, or null.", None, None, True, (), False, False,
              ("food_entry.portion", "food_log.portion"), _at("portion")),
        Field("entries", "One for each entry: count it.", "count", None, False, ("per_day", "share"), False, False, (),
              _one, total_quantity={"per_day": "count_avg"}, by_day=("per_day",)),
    ),
    counts=days.food)

SAVED_FOODS = Area(
    "saved_foods", "One live saved food. The range counts its use.", ("saved food", "saved foods"), "foods",
    ("saved_food", "food_saved", "food_entry", "food_log"), load_saved_foods, (
        Field("id", "The saved food's id, to log it by.", None, None, True, (), False, False,
              ("saved_food.id", "food_saved.id"),
              _at("id")),
        Field("name", "Its name.", None, None, True, (), False, False,
              ("saved_food.name", "food_saved.name"), _at("name")),
        Field("serving_label", "What one serving is.", None, None, True, (), False, False,
              ("saved_food.serving_label", "food_saved.serving_label"), _at("serving_label")),
        Field("kcal_per_serving", "Calories in one serving.", "kcal_per_serving", "kcal", True, ("avg", "max", "min"),
              False, False, ("saved_food.kcal_per_serving", "food_saved.kcal_per_serving"), _at("kcal_per_serving")),
        Field("grams_per_serving", "Grams in one serving, or null.", "grams", "g", True, (), False, False,
              ("saved_food.grams_per_serving", "food_saved.grams_per_serving"), _at("grams_per_serving")),
        Field("protein_g_per_serving", "Protein in grams in one serving, or null.", "grams", "g", True,
              ("avg", "max", "min"), False, False,
              ("saved_food.protein_g_per_serving", "food_saved.protein_g_per_serving"), _at("protein_g_per_serving")),
        Field("carbs_g_per_serving", "Carbs in grams in one serving, or null.", "grams", "g", True,
              ("avg", "max", "min"), False, False,
              ("saved_food.carbs_g_per_serving", "food_saved.carbs_g_per_serving"), _at("carbs_g_per_serving")),
        Field("fat_g_per_serving", "Fat in grams in one serving, or null.", "grams", "g", True, ("avg", "max", "min"),
              False, False, ("saved_food.fat_g_per_serving", "food_saved.fat_g_per_serving"), _at("fat_g_per_serving")),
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
              (), _at("lift_sessions"), total_quantity=AVG),
        Field("lift_sets", "Sets that day.", "count", None, False, ("sum", "avg", "max"), False, False, (),
              _at("lift_sets"), total_quantity=AVG),
        Field("volume_kg", "That day's sets' volume added up: " + ADDED_UP, "volume", "weight", False,
              ("sum", "avg", "max"), False, False, (), _at("volume_kg")),
        Field("cardio_entries", "Cardio entries that day.", "count", None, False, ("sum", "avg", "max"), False, False,
              (), _at("cardio_entries"), total_quantity=AVG),
        Field("cardio_minutes", "Cardio minutes that day.", "minutes", "min", False, ("sum", "avg", "max"), False,
              False, (), _at("cardio_minutes")),
        Field("food_entries", "Food entries that day.", "count", None, False, ("sum", "avg", "max"), False, False, (),
              _at("food_entries"), total_quantity=AVG, by_day=("avg",)),
        Field("kcal", "Calories that day, 0 when nothing was eaten, or null with no food.", "kcal", "kcal", False,
              ("sum", "avg", "max", "min"), False, False, (), _at("kcal"), by_day=("avg", "min")),
        Field("weight_kg", "Daily mean of live readings, or null.", "weigh_in", "weight", False, ("avg", "max", "min"), False,
              False, (), _at("weigh_in")),
        Field("measurements", "Measurements that day.", "count", None, False, ("sum",), False, False, (),
              _at("measurements"), total_quantity=AVG),
        Field("days", "One for each day: count it.", "count", None, False, (), False, False, (), _one),
    ),
    groups=("week", "month"), logged_days=entry_days, order=("-date",), goals=every_goal,
    goal_kinds=KINDS_NOW, entries_are_days=True, counts=days.food)

# ---------------------------------------------------------------- what a person says of a day (app/shapes.py)

def load_days_said(s: Session, user: User, start, end) -> Sequence[Row]:
    today, Said = users.today_for(user), shape_store.MODELS[shapes.DAY]

    def read():
        query = select(Said.id, Said.on_date, Said.name, Said.word).where(
            Said.user_id == user.id, Said.deleted_at.is_(None), *_range(Said.on_date, start, end, today))
        return [{"date": d, "id": i, "about": name, "state": word}
                for i, d, name, word in s.execute(query.order_by(Said.id))]
    return kept(s, user, today, ("days_said", start, end), read)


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
            Field("days_said", "One for each: count it.", "count", None, False, (), False, False, (), _one)), shape=shapes.DAY)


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
    by_name = {"match": _each("filters.word", lambda name: (rules.name_key(name), None), 20),
               "narrow": lambda held, rows: frozenset(r["word"] for r in rows if r["word"] and rules.name_key(r["word"]) in held)}
    return Area(
        "events", "What the person said happened, by its days: one that touches the range is there, and one with no last day "
                  "goes on. One to come is in get_log and get_figures.", ("event", "events"), "events", ("day_fact",),
        lambda *asked: happened.load_events(*asked), (
            Field("date", "The first day.", None, None, True, (), False, False, ("day_fact.on_date",), _at("date")),
            an_id(shapes.EVENT), about(shapes.EVENT), text("word", "The person's own words.", "word", **by_name),
            text("until", "The last day, or null: none was said.", "until"),
            Field("events", "One for each: count it.", "count", None, False, (), False, False, (), _one)),
        shape=shapes.EVENT, to_come=True), Area(
        "numbers", "The scores and tests the person gave. get_figures averages them.", ("number", "numbers"), "numbers", ("day_fact",),
        lambda *asked: happened.load_numbers(*asked), (
            Field("date", "The day.", None, None, True, (), False, False, ("day_fact.on_date",), _at("date")),
            an_id(shapes.NUMBER), about(shapes.NUMBER), text("word", "A test's name.", "word", **by_name),
            Field("value", "The figure, in its unit.", "goal_target", None, True, (), False, False, ("day_fact.value",), _at("value")),
            text("unit", "What a test is measured in. null: a score, from 0 to 10.", "unit"),
            text("moment", "Before, during or after training, or null.", "moment",
                 match=one_of("moment", "moment", shapes.MOMENTS)),
            text("method", "How a test was done, or null.", "method"),
            Field("numbers", "One for each: count it.", "count", None, False, (), False, False, (), _one)), shape=shapes.NUMBER)


AREAS: dict[str, Area] = {a.name: a for a in (LIFT_SETS, LIFT_SESSIONS, CARDIO, WEIGH_INS, MEASUREMENTS, FOOD,
                                               SAVED_FOODS, DAYS, _days_said(), *_happened())}


_ENTRY = ("user_id", "dedupe_key", "logged_by", "created_at", "updated_at", "deleted_at")
# notes on the three that gained them with 0035: get_log gives an entry's note with the entry, and get_data has no field
# for it; a lift session's and a cardio entry's have been fields from the start.
INTERNAL_COLUMNS: dict[str, tuple[str, ...]] = {
    "weight_reading": (*_ENTRY, "revision", "original_unit", "original_value", "original_time", "zone", "occurred_at",
                       "notes"),
    "measurement_event": (*_ENTRY, "revision", "mode", "original_unit", "original_value", "original_time", "zone",
                          "occurred_at", "notes"),
    "lift_session": _ENTRY, "bodyweight": _ENTRY, "measurement": _ENTRY, "food_entry": _ENTRY, "cardio_entry": _ENTRY,
    "lift_set": ("id",),
    "activity_session": (*_ENTRY, "revision", "zone", "occurred_at", "original_time"),
    "activity_cardio": (*_ENTRY, "revision", "zone", "occurred_at", "original_time"),
    "food_log": (*_ENTRY, "revision", "zone", "occurred_at", "original_time", "notes"),
    "activity_set": ("id", "user_id"),
    # What a person says (0036): an entry's own, its shape, which is its area, and place, which nothing writes.
    "day_fact": (*_ENTRY, "revision", "zone", "occurred_at", "original_time", "notes", "shape", "place"),
    # A saved meal's items: find_food and the Foods page show them (macros-and-asking.md).
    "saved_food": ("user_id", "name_key", "created_at", "updated_at", "deleted_at", "items"),
    "food_saved": ("user_id", "name_key", "created_at", "updated_at", "deleted_at", "items", "revision"),
    # A person's own exercise (Stage 9, 0031): whose it is, what its sets record, the shared one it is a kind of, its
    # revision and times. list_exercises and the person's own page read them, never get_data.
    "exercise": ("id", "key", "kind", "met", "compendium_code", "retired", "user_id", "scope", "records", "linked_id",
                 "revision", "created_at", "updated_at"),
    "usda_food": ("fdc_id", "data_type", "kcal_per_100g", "fetched_at", "protein_g_per_100g", "carbs_g_per_100g",
                  "fat_g_per_100g", "macros_read"),
}
OTHER_TABLES: dict[str, str] = {
    "fitness_writer": "Storage generation and allocation floor.",
    "fitness_receipt": "Private retry protection.",
    "weight_proposal": "Private uncommitted changes.",
    "weight_revision": "Prior values available in the personal export.",
    "measurement_revision": "Prior values available in the personal export.",
    "athlete_context_permission": "Private memory choices.",
    "athlete_context_record": "Memory is served only under the context permissions.",
    "athlete_context_version": "Prior notes are private.",
    "athlete_context_receipt": "Retry protection for notes.",
    "context_climb": "Climbs are available through the activity service.",
    "activity_climb": "Climbs are available through the activity service.",
    "fitness_revision": "Prior values available in the personal export.",
    "user": "The settings: whoami gives them.",
    "goal": "get_goals reads goals; the open ones ride along with the data.",
    "routine": "get_routines reads them.",
    "program": "get_routines reads it.",
    "plan_goal": "get_goals reads goals; the open ones ride along with the data.",
    "plan_routine": "get_routines reads them.",
    "plan_program": "get_routines reads it.",
    "plan_change": "Dated plan changes available in the personal export.",
    # get_data with area context reads notes, under the two choices, as a branch
    # of its own, never through AREAS, so what_is_logged never counts them.
    "memory_note": "get_data with area context reads notes, only under the person's two choices.",
    "memory_revision": "Prior notes are private; the export carries them when the person ticks the box.",
    "memory_choice": "Private memory choices.",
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
    "entry_version": "Internal: an entry as it stood before an edit.",
    "feedback": "Internal: the notes people send Spotter's maker.",
    "owner_action": "Internal: the owner's record of each suspend and lift.",  # owner-accounts.md decision 19
    "consent_event": "Internal: the person's choices, each yes and take-back.",  # consent-and-policy.md, 0018
    "usda_search": "Internal: the USDA lookup's cache.",
    # What a person says of a day, the targets they had and what Spotter asked them (0036).
    "target_change": "get_data gives the targets a past day had beside its rows, never as an area.",
    "question_asked": "Internal: what Spotter offered to ask the person, and whether they answered.",
    "question_choice": "whoami gives it as suggest_questions, and update_settings sets it.",
}
