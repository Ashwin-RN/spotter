"""Data on request (contract data-on-request.md): two reads over the person's own entries, from the field list.

what_is_logged(user_id)
    Every area of fields.AREAS, in order: what one row is, how many rows the person has (deleted ones left out),
    the first and last dates, the rows in the 28 days ending today and the 28 before, each field as one list in
    FIELD_COLUMNS' order (its name in the person's units, meaning, unit word, stored or derived, its totals, filter,
    group, and the rows that hold a value, all time), and the names logged by field, most used first, at most
    NAMES_MOST a field (a fanned field's keys; for muscle, by weighted sets). An area with no entry lists no field. What a person may say of an entry
    (Field.missing) is listed for one who has said it. The database counts the rows, and none is read (fields.every).
    An area whose entries can hold a time of day says how many do (Area.timed). never_kept is what Spotter has no place for,
    in one line, from the sentences get_figures refuses it by (pieces.NOT_KEPT and ELSEWHERE).
    Then every open goal (OpenGoal: as get_goals works it), the daily and weekly amounts as whoami gives them (targets), how get_data works out each
    total (HOW), and a summary over fields.SUMMARY_AREAS.

get_data(user_id, data)
    One query over one area: data holds area and, each optional, fields, filters, from_date, to_date, group_by,
    totals, order, limit and cursor. A null or a blank text is left out (R2). Every problem of a call comes back at
    once (rules.combine) and nothing is read then. Each list is read once in the order sent, an exact repeat dropped,
    a repeated problem reported once, and a list stops checking once its bad items reach the number of values it can
    name; group_by stops at its first repeat too (security part 2, D8). The range is both ends taken, left out the
    28 days ending today, never before log.oldest_day: a from_date before that reads from it, and range_note says so.
    Rows are lists under columns, in the person's units, the unit in each column's name. A number field is filtered by
    one figure, or by from and to, held to the number as it is shown in the unit of the name it was sent under; when nothing has it, the nearest there is is said. What a person said of an
    entry is a column when a row here has it, and an answer that rests on it says for how many rows it was given. Warm-ups
    are in no count of sets and no volume, and the answer says how many it left out. With group_by, one row a
    group: its keys, a week's or month's days and days_logged, then each total. A day whose food may not be whole is in no
    average, and the note says how many: where its own figure stands, in a row or in totals of that day alone, it names the day.
    Totals are worked from the stored numbers (exact fractions), then converted once to the person's units and
    rounded once at the quantity's shown step (formatting.shown_number). Shares are a group's whole percent of the
    sum over every group, by largest remainder, before order and paging (R8). Under a fanned group (muscle), a
    weighted field's sum and per_day carry the fan's weight (R13); the range totals never do.

    The page: limit rows (100, at most 300) from the cursor's offset, cut further while the answer as compact JSON
    passes CEILING (R7); more is then a cursor: "c1." and base64url of {q: the query's hash, f, t: the range of the
    first page, o: the rows given before}. No state is kept between calls. The open goals the query is about ride
    along (the area's goals hook), with the daily and weekly amounts: over days that are gone, the goals of their last day.

Both are reads: no lock, no write limit, nothing written. Neither names an area or a field: every such word is in
app/services/fields.py, so a later area or field is an entry there, never a branch here (R9).
"""

import base64
import binascii
import dataclasses
import difflib
import hashlib
import json
import re
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from datetime import date, timedelta
from decimal import Context, Decimal, Inexact, localcontext
from fractions import Fraction
from functools import cache

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import day_rules, db, formatting, pieces, rules, users
from app.fitness_store import PlanGoal as Goal, goals_of
from app.mcp_schemas import NEAR_CUTOFF
from app.models import User
from app.services import days as day_records
from app.services import goals as goal_reads
from app.services import lifts, log
from app.services import targets as targets_held
from app.services.amounts import NOT_ALL_KNOWN
from app.services.common import no_account, own
from app.services.days import Counted
from app.services.fields import (
    AREAS, FIELD_COLUMNS, PERIOD_CELLS, ROW_KEYS, SUMMARY_AREAS, TIME_GROUPS, TOTALS, WINDOW, Area, Field, Last, Query, Span,
    as_sent, column, counts_on, every, field_named, filter_value, is_number, names_of, number, outside, passes, said_in, unit_word,
    with_times,
)
from app.services.imports import PROBLEMS_SHOWN

DATE, ID = ROW_KEYS
DAY, WEEK, MONTH = TIME_GROUPS
PERIOD_DAYS, PERIOD_LOGGED = PERIOD_CELLS
SUM, AVG, MAX, MIN, COUNT, PER_DAY, SHARE = TOTALS
# What a query of an area takes. view is not among them: it is for area context, the notes', which memory.py reads.
TAKES = ("area", "fields", "filters", "from_date", "to_date", "group_by", "totals", "order", "limit", "cursor")
LIMIT = (1, 100, 300)       # the least, left out, the most
CEILING = 30_000            # the answer's characters as compact JSON, at most (R7)
NAMES_MOST = 50             # names a field in what_is_logged
CURSOR = "c1."
OPEN_GOAL = ("goal_id", "label", "status", "target_date", "plan_line")  # OpenGoal: GoalNumbers' fields of that name
EARLIER_MOST = 20           # the stretches of days with other targets that an answer gives, the latest ones
GOALS_MOST = 10             # the open goals that ride along with get_data, in get_goals' order
CURSOR_MOST = 200           # characters: Spotter's cursors are about 90, so a longer one is never Spotter's
SIZE_NOTE = "The rows stop at the size limit: send more for the rest."
EMPTY_NOTE = "Nothing is logged yet: every area is empty."
HOW = (
    "sum, avg, max and min are over the rows' values, nulls left out, and null when no row holds one. count counts "
    "the rows with a value. per_day is the sum over the days with an entry in the area, in the range or in the "
    "group's week or month: days_logged says how many. For a measurement's value, it is the days with that kind. "
    "share is a group's whole percent of the sum over every group, and the shares sum to 100. Grouped by muscle, a "
    "set counts in each muscle its lift works, 1 for a primary and 0.5 for a secondary, in the sums, per_day and "
    "share, and count counts the sets that work it, so the groups add up to more than the range totals, which count "
    "each set once. A pace's avg is total minutes over total distance. Weeks run Monday to Sunday and months are "
    "calendar months: a week or month group gives its days in range and its days logged. Totals are worked out from "
    "the stored numbers, then shown in the person's units. After the totals, a column that ends in _estimated is how much of a "
    "sum or an average is an estimate, one in _without how many rows have no figure for it, which is not 0, and one in _of how "
    "many rows there are. Deleted entries are never counted. with_time_of_day is how many of "
    "an area's entries have the time they were at: read_log gives it with the entry, and get_figures splits workouts by it: "
    "send workouts by start."
)
# What how adds: today is out of what goes by whole days until it is over.
TODAY_HOW = (" Today's food, water and steps can still grow: until the day is over they are in no per_day, nor in the avg and "
             "min of a day's own figure. days_logged beside those is without today too, and get_data's note says so. Today's "
             "food counts once the person says it is all they ate. A day whose food may not be whole, by what the person said "
             "of it or of its week, is out of them the same way, and a day of nothing eaten is in them as 0.")


# ---------------------------------------------------------------- small pieces

def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _expand(err: dict) -> list[dict]:
    """A refusal as its parts: a combined one gives back each of its problems."""
    return list(err.get("errors") or [err])


WHOLE = Fraction(1)  # the weight of a row in a group of its own


def _exact(value) -> Fraction:
    """A stored number as an exact fraction of its shortest decimal, so sums and halves are what they read as."""
    return Fraction(value) if isinstance(value, int) else Fraction(repr(float(value)))


def _total(values: list) -> Fraction:
    """The sum of stored numbers, each as _exact has it, so nothing of it is lost."""
    try:
        with localcontext(Context(prec=200, traps=[Inexact])):
            return Fraction(sum((Decimal(v) if isinstance(v, int) else Decimal(repr(float(v))) for v in values), Decimal(0)))
    except Inexact:  # numbers too far apart for 200 figures
        return sum(map(_exact, values), Fraction(0))


def _compact(value) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _earlier(s, user: User, query: Query) -> tuple[dict, str | None]:
    """({earlier_targets: the days of the range with other targets than those of now}, a note when some are left out),
    each empty when there are none."""
    kept = targets_held.held(s, user, query.today)
    held = kept.earlier(query.start, query.end)
    if not held:
        return {}, None
    rows = [{"from": a.isoformat(), "to": b.isoformat(), **kept.told(a, values)} for a, b, values in held[-EARLIER_MOST:]]
    left = len(held) - len(rows)
    return {"earlier_targets": rows}, None if not left else (
        f"{formatting.count(left, 'earlier stretch', 'earlier stretches')} of days with other targets left out: ask for fewer days.")


def _targets(user: User) -> dict:
    """The daily and weekly amounts, as whoami gives them (R5), the daily targets in grams too (macros-and-asking.md)."""
    return targets_held.settings(user)


def _open_rows(s, user: User, kinds=None) -> list[Goal]:
    query = (select(Goal).where(*goals_of(user.id, open_only=True)).order_by(Goal.id)
             .options(selectinload(Goal.exercise)))
    return list(s.scalars(query if kinds is None else query.where(Goal.kind.in_(kinds))))


def _open_goals(s, user: User, today: date, units, kinds=None, day: date | None = None) -> list[dict]:
    """The open goals' numbers, as get_goals reads them (goal_numbers, then rounded_numbers), of these kinds. day: the last
    day asked about. When it is over, they are all the goals of its end, as get_figures has them (goals.as_they_stood)."""
    if day is not None and day < today:
        held, _ = goal_reads.as_they_stood(s, user, day, today=today, history=lifts.history(
            s, user.id, today, day, lifts.of_goals(s, user.id)))
        return goal_reads.rounded_numbers(held)
    return _numbers_now(s, user, _open_rows(s, user, kinds), today, units)


def _numbers_now(s, user: User, rows: list[Goal], today: date, units) -> list[dict]:
    return goal_reads.rounded_numbers(goal_reads.goal_numbers(
        rows, goal_reads.load_numbers(s, user.id, today, rows), today, units=units))


def _told_beside(s, user: User, numbers: list[dict], units) -> list[dict]:
    """Those of these goals that this person wants beside what they asked for, each as they want it (review.beside)."""
    from app.services import review, wants  # here, not above: a review reads the record through this module
    held = wants.of(s, user.id) if numbers else None
    return [told for goal in numbers if (told := review.beside(held, goal, units)) is not None]


def _open_goal(numbers: dict) -> dict:
    return {key: numbers[key] for key in OPEN_GOAL}


def _span(start: date, end: date, today: date) -> str:
    return ("on " if start == end else "from ") + formatting.days(start, end, today)


# ---------------------------------------------------------------- what_is_logged

def what_is_logged(user_id: int) -> dict:
    """See the module notes."""
    with db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        own(s, user.id)  # the person's own exercises, for the muscles and region of each lift (rules.OWN)
        today = users.today_for(user)
        units = users.units_for(user)
        timed = with_times(s, user, today)
        areas = [_logged(s, user, area, today, units, timed.get(area.name)) for area in AREAS.values()]
        open_rows = _open_rows(s, user)
        goals = [_open_goal(n) for n in _numbers_now(s, user, open_rows, today, units)]
        out = {"today": today.isoformat(), "field_columns": list(FIELD_COLUMNS), "areas": areas, "goals": goals,
               "targets": _targets(user), **targets_held.amounts(s, user), "how": HOW + TODAY_HOW, "never_kept": never_kept(),
               "summary": _logged_summary(areas, sum(map(goal_reads.stands, open_rows)), today)}
        if all(a["entries"] == 0 for a in areas):
            out["note"] = EMPTY_NOTE
        return out


_NO = re.compile(r"^Spotter keeps (?:[^.]* )?no ([^.]+)\.")  # how a sentence says that a thing is not kept


@cache
def never_kept() -> str:
    """What Spotter never keeps, in one line: each thing that a sentence of pieces says so of, in their order."""
    *some, last = dict.fromkeys(held[1] for text in (*pieces.NOT_KEPT.values(), *pieces.ELSEWHERE) if (held := _NO.match(text)))
    return f"Spotter keeps no {', '.join(some)} or {last}."


def _logged(s, user: User, area: Area, today: date, units, timed: int | None) -> dict:
    """One area as what_is_logged gives it. One with no entry lists no field: there is nothing in it to ask get_data for. timed: how
    many of its entries have a time of day, None where none can."""
    rows = every(s, user, area, today)
    held = [one for one in rows if area.entry(one.row)]
    listed = []
    for f in area.fields if held else ():
        filled = sum(one.n for one in rows if f.value(one.row) is not None)
        if filled or not f.missing:
            listed.append([column(f, units), f.meaning, unit_word(f, units), "stored" if f.stored else "derived",
                           ", ".join((COUNT, *f.totals)), f.filter, f.group, filled])
    out = {"area": area.name, "meaning": area.meaning, "entries": sum(one.n for one in held),
           "first": min(one.first for one in held).isoformat() if held else None,
           "last": max(one.last for one in held).isoformat() if held else None,
           "last_28d": sum(one.recent for one in held), "prior_28d": sum(one.prior for one in held), "fields": listed}
    if timed is not None:
        out["with_time_of_day"] = timed
    counted = [(one.row, one.n) for one in rows]
    names = {f.name: _names(f, f.named(s, user) if f.named else counted) for f in area.fields
             if (f.filter or f.group) and not is_number(f)}
    names = {name: held for name, held in names.items() if held}
    if names:
        out["names"] = names
    return out


def _names(f: Field, rows: list[tuple[dict, int]]) -> list[str]:
    """A field's names logged, all time, most rows first (weighted for a fan), ties by name; text only. rows: each with how
    many there are of it."""
    tally: dict = {}
    by_key: dict = {}
    for r, n in rows:
        for key, weight in _keys(f, r):
            if key is not None and not isinstance(key, bool):
                tally[key] = tally.get(key, 0) + (n if weight == 1 else n * _exact(weight))
                by_key.setdefault(key, []).append(r)
    named = [(_group_cell(f, key, by_key[key]), n) for key, n in tally.items()]
    named = [(name, n) for name, n in named if isinstance(name, str)]
    return [name for name, _ in sorted(named, key=lambda p: (-p[1], p[0]))[:NAMES_MOST]]


def _once_a_row(f: Field) -> Field:
    """The field, its value worked out once for each row of an answer, however many groups the row is in."""
    known: dict[int, object] = {}

    def value(row):
        if id(row) not in known:
            known[id(row)] = f.value(row)
        return known[id(row)]
    return dataclasses.replace(f, value=value)


def _keys(f: Field, row: dict) -> list[tuple[object, float]]:
    """The groups of the field a row is in, each with its weight."""
    return f.fan(row) if f.fan is not None else [(f.key(row) if f.key else f.value(row), 1)]


def _group_cell(f: Field, key, rows: list):
    """A group's cell, from its key and its rows."""
    return f.spelled(rows, key) if f.spelled else f.shown(rows) if f.shown else key


def _logged_summary(areas: list[dict], goals: int, today: date) -> str:
    """'{entries} entries in {areas} areas, from {first day} to {last day}. {n} open goals.'"""
    counted = [a for a in areas if a["area"] in SUMMARY_AREAS and a["entries"]]
    entries = sum(a["entries"] for a in counted)
    goal_text = formatting.count(goals, "open goal", "open goals") + "." if goals else "No open goals."
    if not entries:
        return "No entries yet. " + goal_text
    first = min(a["first"] for a in counted)
    last = max(a["last"] for a in counted)
    return (f"{formatting.count(entries, 'entry', 'entries')} in {formatting.count(len(counted), 'area', 'areas')}, from "
            f"{formatting.day(first, today)} to {formatting.day(last, today)}. {goal_text}")


# ---------------------------------------------------------------- get_data: checking the call

class Plan:
    """A checked call: the area, the query a hook sees, and how the answer is laid out."""

    def __init__(self, **values):
        self.__dict__.update(values)


def _no_area(raw) -> dict:
    names = list(AREAS)
    near = difflib.get_close_matches(raw.strip(), names, n=1, cutoff=0.6) if isinstance(raw, str) else []
    return rules.error("invalid_field", f"area {as_sent(raw)} is not an area Spotter reads.",
                       f"Use one of: {', '.join(names)}." + (f" The nearest is {near[0]}." if near else ""))


def _no_field(area: Area, name, units) -> dict:
    taken = [column(f, units) for f in area.fields]
    near = (difflib.get_close_matches(name, taken, n=1, cutoff=NEAR_CUTOFF)
            if isinstance(name, str) and len(name) <= rules.NAME_MAX else [])
    nearest = f" The nearest field is {near[0]}." if near else ""
    return rules.error("invalid_field", f"{as_sent(name)} is not a field of {area.name}.",
                       f"{area.name} takes: {', '.join(taken)}.{nearest}")


def _sent_day(name: str, raw, errors: list) -> date | None:
    if _blank(raw):
        return None
    day = rules.to_date(raw) if isinstance(raw, str) else None
    if day is None:
        errors.append(rules.error("invalid_date", f"{name} {as_sent(raw)} is not a date.",
                                  f"Give {name} as YYYY-MM-DD, or leave it out."))
    return day


def _dates(data: dict, today: date, floor: date, errors: list) -> tuple[date | None, date | None]:
    """from_date and to_date as sent, each checked: a real day, not after today, and to_date not before the account's floor.
    A from_date before the floor is taken as it is: nothing is there, so _plan reads from the floor and the answer says so."""
    start = _sent_day("from_date", data.get("from_date"), errors)
    end = _sent_day("to_date", data.get("to_date"), errors)
    if end is not None and end < floor:
        errors.append(rules.error("date_too_old", f"to_date {end.isoformat()} is before {floor.isoformat()}, the oldest day "
                                                  "this account can hold.",
                                  f"Give a date from {floor.isoformat()} to today, or leave to_date out."))
    if end is not None and end > today:
        errors.append(rules.error("date_in_future", f"to_date {end.isoformat()} is after today ({today.isoformat()}).",
                                  "Give to_date as today or earlier, or leave it out for today."))
    elif start is not None and end is not None and start > end:
        errors.append(rules.error("invalid_field", f"from_date {start.isoformat()} is after to_date {end.isoformat()}.",
                                  "Give from_date on or before to_date."))
    elif start is not None and end is None and start > today:
        errors.append(rules.error("date_in_future",
                                  f"from_date {start.isoformat()} is after today ({today.isoformat()}).",
                                  "Give from_date as today or earlier, or leave it out."))
    return start, end


def _once_each(errors: list[dict]) -> list[dict]:
    """D8: a repeated problem once: the same code and message twice is one, kept where it first came."""
    seen, out = set(), []
    for e in errors:
        mark = (e.get("error"), e.get("message"))
        if mark not in seen:
            seen.add(mark)
            out.append(e)
    return out


def _once(items):
    """D8: each item of a list once, in the order sent, one at a time, so a check that stops early reads nothing past
    where it stopped. A text, a number, a boolean or null is its own mark (with its type, so 1 and true differ); any
    other item is turned to text (as_sent) only when it is reached."""
    seen = set()
    for item in items:
        mark = _mark(item)
        if mark not in seen:
            seen.add(mark)
            yield item


def _mark(item):
    """D8: an item of a sent list as its repeat check keys it (_once)."""
    if item is None or isinstance(item, (str, int, float, bool)):
        return (type(item).__name__, item)
    return ("text", as_sent(item))


def _cursor_of(raw) -> dict | None:
    """A cursor Spotter gave, decoded: {q, f, t, o}; else None."""
    if not isinstance(raw, str) or len(raw) > CURSOR_MOST or not raw.startswith(CURSOR):
        return None
    body = raw[len(CURSOR):]
    try:
        held = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode("utf-8"))
        first, last = date.fromisoformat(held["f"]), date.fromisoformat(held["t"])
        offset, digest = held["o"], held["q"]
    except (binascii.Error, ValueError, TypeError, KeyError, UnicodeDecodeError, AttributeError, RecursionError):
        return None
    if not isinstance(digest, str) or not isinstance(offset, int) or isinstance(offset, bool) or offset < 0 \
            or first > last:
        return None
    return {"q": digest, "f": first, "t": last, "o": offset}


def _cursor(digest: str, first: date, last: date, offset: int) -> str:
    text = _compact({"q": digest, "f": first.isoformat(), "t": last.isoformat(), "o": offset})
    return CURSOR + base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def _limit(raw, errors: list) -> int:
    lo, default, hi = LIMIT
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, int) or not lo <= raw <= hi:
        errors.append(rules.error("invalid_field", f"limit {as_sent(raw)} is outside {lo} to {hi}.",
                                  f"Give limit from {lo} to {hi}."))
        return default
    return raw


def _fields(area: Area, data: dict, grouped: bool, units, errors: list) -> list[Field] | None:
    sent = data.get("fields")
    if sent is None:
        return None
    if not isinstance(sent, list):
        errors.append(rules.error("invalid_field", f"fields must be a list, not {as_sent(sent)}.",
                                  "Send fields as a list."))
        return None
    if not sent:
        errors.append(rules.error("invalid_field", "fields holds no fields.",
                                  "Name at least one field, or leave fields out for every field."))
    asked, bad = [], 0
    for name in _once(sent):
        f = field_named(area, name)
        if f is None:
            errors.append(_no_field(area, name, units))
            bad += 1
            if bad >= len(area.fields):  # D8: no more bad names than the area has fields
                break
        else:
            asked.append(f)
    if grouped:
        errors.append(rules.error("invalid_field", "fields and group_by do not go together: with group_by each row is "
                                                   "a group.",
                                  "Leave fields out with group_by, and name in totals what to work out for each "
                                  "group."))
    return asked


def _filters(area: Area, data: dict, errors: list) -> dict:
    sent = data.get("filters")
    if not sent:
        return {}
    if not isinstance(sent, dict):
        errors.append(rules.error("invalid_field", f"filters must be an object of named fields, not {as_sent(sent)}.",
                                  "Send filters as an object, such as {\"exercise\": \"Back Squat\"}."))
        return {}
    taken = [f.name for f in area.fields if f.filter]
    if not taken:
        errors.append(rules.error("invalid_field", f"{area.name} takes no filters.",
                                  f"Leave filters out for {area.name}."))
        return {}
    matched, bad = {}, 0
    for key, value in sent.items():
        f = field_named(area, key)
        if f is None or not f.filter:
            errors.append(rules.error("invalid_field", f"{as_sent(key)} is not a filter of {area.name}.",
                                      f"{area.name} filters on: {', '.join(taken)}."))
            bad += 1
            if bad >= len(taken):  # D8: no more bad names than the area has filters
                break
        elif not _blank(value):
            held, err = filter_value(f, key, value)
            if err:
                errors.extend(_expand(err))
            else:
                matched[f.name] = held
    return matched


def _groups(area: Area, data: dict, errors: list) -> list[str]:
    sent = data.get("group_by")
    if not sent:
        return []
    if not isinstance(sent, list):
        errors.append(rules.error("invalid_field", f"group_by must be a list, not {as_sent(sent)}.",
                                  "Send group_by as a list."))
        return []
    taken = [*area.groups, *(f.name for f in area.fields if f.group)]
    if not taken:
        errors.append(rules.error("invalid_field", f"{area.name} takes no group_by.",
                                  f"Leave group_by out for {area.name}."))
        return []
    lo, hi = 1, 2
    if len(sent) > hi:
        errors.append(rules.error("invalid_field", f"group_by holds {len(sent)} items: it takes {lo} to {hi}.",
                                  f"Send {lo} to {hi} items in group_by."))
    kept, bad, seen = [], 0, set()
    for name in sent:
        mark = _mark(name)
        if mark in seen and name not in taken:
            break  # D8: it stops at its first repeat, a repeated bad name too, with that name refused once already
        seen.add(mark)
        if name not in taken:
            errors.append(rules.error("invalid_field", f"{as_sent(name)} is not a group of {area.name}.",
                                      f"{area.name} groups by: {', '.join(taken)}."))
            bad += 1
            if bad >= len(taken):  # D8: no more bad names than the area has groups
                break
        elif name in kept:
            errors.append(rules.error("invalid_field", f"group_by names {name} twice.", "Name each group once."))
            break  # D8: it stops at its first repeat
        else:
            kept.append(name)
    times = [name for name in kept if name in TIME_GROUPS]
    if len(times) > 1:
        errors.append(rules.error("invalid_field", f"group_by holds {times[0]} and {times[1]}: one of day, week and "
                                                   "month at most.", "Keep one of day, week and month in group_by."))
    return kept


def _totals(area: Area, data: dict, query: Query, grouped: bool, units, errors: list) -> list[tuple[Field, str]]:
    sent = data.get("totals")
    if not sent:
        return []
    if not isinstance(sent, dict):
        errors.append(rules.error("invalid_field", f"totals must be an object of named fields, not {as_sent(sent)}.",
                                  "Send totals as an object, such as {\"kcal\": [\"sum\"]}."))
        return []
    asked, shared, bad, shapes = [], False, 0, 0
    for key, value in sent.items():
        f = field_named(area, key)
        if f is None:
            errors.append(_no_field(area, key, units))
            bad += 1
            if bad >= len(area.fields):  # D8: no more bad names than the area has fields
                break
            continue
        if value is None:
            continue
        if not isinstance(value, list) or not all(isinstance(total, str) for total in value):  # D8: the shape
            errors.append(rules.error("invalid_field", f"totals.{key} takes a list of totals, not {as_sent(value)}.",
                                      f"Send totals.{key} as a list, such as [\"sum\"]."))
            shapes += 1
            if shapes >= PROBLEMS_SHOWN:  # D8: no more lists of the wrong type than the schema refusal shows
                break
            continue
        if not value:
            errors.append(rules.error("invalid_field", f"totals.{key} holds no totals.",
                                      f"Name at least one total for {key}, or leave it out."))
        taken, wrong = (COUNT, *f.totals), 0
        for total in _once(value):
            if not isinstance(total, str) or total not in TOTALS:
                errors.append(rules.error("invalid_field", f"{as_sent(total)} is not a total.",
                                          f"Use: {', '.join(TOTALS)}."))
                wrong += 1
                if wrong >= len(TOTALS):  # D8: no more bad totals than there are totals
                    break
            elif total not in taken:
                errors.append(rules.error("invalid_field", f"{key} takes no {total}.", f"{key} takes: "
                                                                                      f"{', '.join(taken)}."))
            elif total == SHARE and not grouped:
                shared = True
            elif (refused := f.guard(total, query) if f.guard else None) is not None:
                if refused not in errors:
                    errors.append(refused)
            else:
                asked.append((f, total))
    if shared:
        errors.append(rules.error("invalid_field", "share needs group_by: it is a group's part of the range.",
                                  "Send group_by with share, or leave share out."))
    return asked


def _layout(area: Area, shown: list[Field], groups: list[str], totals: list, units) -> tuple[list[str], dict]:
    """The answer's columns in these units, and every other spelling of each (the other unit's), to its column."""
    columns, other = [], {}
    if not groups:
        for f in shown:
            columns.append(column(f, units))
            other.update(dict.fromkeys(names_of(f), column(f, units)))
        return columns, other
    for name in groups:
        f = field_named(area, name)
        columns.append(name if f is None else column(f, units))
    if any(name in (WEEK, MONTH) for name in groups):
        columns += list(PERIOD_CELLS)
    for f, total in totals:
        columns.append(f"{column(f, units)}_{total}")
        other.update({f"{name}_{total}": f"{column(f, units)}_{total}" for name in names_of(f)})
    return columns, other


def _not_taken(area: Area, data: dict) -> list[dict]:
    """A refusal for each field sent that no area of entries takes (TAKES): a read would go on as if it had not been sent."""
    return [rules.error("invalid_field", f"area {area.name} does not take {rules.quote(name)}.",
                        f"Leave {rules.quote(name)} out. An area of entries takes {', '.join(TAKES[1:])}.",
                        field=rules.quote(name))
            for name, value in data.items() if name not in TAKES and not _blank(value)]


def _plan(data: dict, today: date, floor: date, units) -> "Plan | dict":
    """The call checked: a Plan, or every problem at once. The one place that asks what an area takes, of every field sent
    and before any read, for a call of its own and for each of several (context_queries), so a refused one reads nothing."""
    errors: list[dict] = []
    raw_area = data.get("area")
    area = None
    if _blank(raw_area):
        errors.append(rules.error("missing_field", "area is missing.", "Give area, as what_is_logged names it."))
    else:
        area = AREAS.get(raw_area.strip()) if isinstance(raw_area, str) else None
        if area is None:
            errors.append(_no_area(raw_area))
    start_asked, end_sent = _dates(data, today, floor, errors)
    start_sent = start_asked and max(start_asked, floor)
    raw_cursor = data.get("cursor")
    held = None if _blank(raw_cursor) else _cursor_of(raw_cursor)
    if held is not None and (held["f"] < floor or held["t"] > today):  # never a range Spotter gave
        held = None
    if not _blank(raw_cursor) and held is None:
        errors.append(rules.error("invalid_field", "cursor is not one Spotter gave.",
                                  "Send more from the last get_data answer as it came, or leave cursor out to start "
                                  "from the first rows."))
    limit = _limit(data.get("limit"), errors)
    if area is None:
        return rules.combine(_once_each(errors))
    errors += _not_taken(area, data)

    grouped = bool(data.get("group_by"))
    asked = _fields(area, data, grouped, units, errors)
    filters = _filters(area, data, errors)
    groups = _groups(area, data, errors)
    if held is not None:
        start, end = held["f"], held["t"]
    else:
        end = end_sent or today
        start = start_sent or max(end - timedelta(days=WINDOW - 1), floor)
    query = Query(area.name, (), filters, tuple(groups), (), start, end, today, units)
    totals = _totals(area, data, query, grouped, units, errors)
    sent_totals = list(totals)
    if groups and not totals:
        totals = [(field_named(area, area.count_field), COUNT)]
    shown = asked if asked is not None else [f for f in area.fields if f.default and f.name != area.count_field]
    columns, other = _layout(area, shown, groups, totals, units)

    order = None
    raw_order = data.get("order")
    if not _blank(raw_order) and columns:  # no columns: the fields' own refusal says why
        text = raw_order.strip() if isinstance(raw_order, str) else ""
        desc = text.startswith("-")
        name = text[1:] if desc else text
        name = name if name in columns else other.get(name)
        if name is None:
            errors.append(rules.error("invalid_field", f"order {as_sent(raw_order)} is not a column of this answer.",
                                      f"Order by one of: {', '.join(columns)}, or with a minus sign first, such as "
                                      f"-{columns[-1]}."))
        else:
            order = (columns.index(name), desc)
    if errors:
        return rules.combine(_once_each(errors))

    base, _ = _layout(area, shown, groups, totals, formatting.KG_KM)
    canon = {"area": area.name, "fields": None if asked is None else [f.name for f in asked],
             "filters": {k: sorted(v) if isinstance(v, frozenset) else v for k, v in filters.items()},
             "group_by": groups, "totals": [[f.name, total] for f, total in sent_totals],
             "order": None if order is None else ("-" if order[1] else "") + base[order[0]]}
    digest = hashlib.sha256(json.dumps(canon, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                            .encode("utf-8")).hexdigest()[:16]
    if held is not None and (held["q"] != digest or start_sent not in (None, held["f"])
                             or end_sent not in (None, held["t"])):
        return rules.combine([rules.error(
            "cursor_changed", "This cursor is for another query.",
            "Send the cursor with the same area, fields, filters, from_date, to_date, group_by, totals and order as "
            "the call that gave it, or leave cursor out to start again.")])
    query = Query(area.name, tuple(f.name for f in shown), filters, tuple(groups),
                  tuple((f.name, total) for f, total in totals), start, end, today, units)
    return Plan(area=area, query=query, shown=shown, groups=groups, totals=totals, columns=columns, order=order,
                limit=limit, offset=0 if held is None else held["o"], digest=digest,
                from_left_out=start_sent is None, from_before=start_asked != start_sent, to_left_out=end_sent is None,
                named=asked is not None)


# ---------------------------------------------------------------- get_data: working it out

def _passes(area: Area, filters: dict) -> Callable[[dict], bool]:
    """Whether a row passes every one of these filters."""
    tests = [passes(field_named(area, name), held) for name, held in filters.items()]
    return lambda row: all(test(row) for test in tests)


def _sorted(items: list, keys: list) -> list:
    """Stable sort by each (value of, largest first) in turn, the first deciding most; whichever way, what stands in no
    order (Last) after the rest, then the nulls."""
    for value_of, desc in reversed(keys):
        held, last, empty = [], [], []
        for item in items:
            value = value_of(item)
            (empty if value is None else last if isinstance(value, Last) else held).append(item)
        items = sorted(held, key=value_of, reverse=desc) + sorted(last, key=value_of) + empty
    return items


def _quantity(f: Field, total: str | None, rows: list) -> str | None:
    if total is not None and total in f.total_quantity:
        return f.total_quantity[total]
    if f.row_quantity is not None and rows:
        return f.row_quantity(rows[0])
    return f.quantity


def _cell(f: Field, value, row: dict, units):
    """A row's value as its cell: a number at its step in the person's units, a pace as m:ss, a date as text."""
    if value is None:
        return None
    quantity = _quantity(f, None, [row])
    if quantity is None:
        return value.isoformat() if isinstance(value, date) else value
    return number(f, value, quantity, units)


def _grows(f: Field, r: dict, counts: Counted) -> bool:
    """Whether what a row says of a field is left out of what goes by whole days with a day that is."""
    return f.grows(r) if counts.of is None else counts.of(r)


def _raw(area: Area, f: Field, total: str, members: list, days: set[date], weighted: bool, today: date, counts: Counted):
    """A total of these (row, weight) members, exact, before units and rounding. days: those per_day divides by, a day of
    nothing eaten among them. counts: Area.counts, whose days left out are in no total that goes by whole days
    (Field.by_day). With no value, a total is null, but over days of nothing eaten alone, where it is 0."""
    if total in f.by_day:
        members = [(r, w) for r, w in members if (counts.of is None or counts.of(r)) and not (
            counts_on(r, today) in counts.left and _grows(f, r, counts))]
        days = days - counts.left.keys()
    held = [(f.value(r), w, r) for r, w in members]
    held = [(v, w, r) for v, w, r in held if v is not None]
    if total == COUNT:  # a row counts as what its area's count field says of it
        n = _total([v for v, _, _ in held]) if f.name == area.count_field else len(held)
        return int(n) if n == int(n) else float(n)
    if total == AVG and f.ratio is not None:
        top, bottom = (field_named(area, name) for name in f.ratio)
        pairs = [(top.value(r), bottom.value(r)) for r, _ in members]
        pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
        under = _total([b for _, b in pairs])
        return _total([a for a, _ in pairs]) / under if pairs and under else None
    if not held:
        return Fraction(0) if total in (SUM, PER_DAY) and days and days <= counts.nothing else None
    if total in (SUM, PER_DAY, SHARE):
        by_weight: dict = {}  # a weight's own object is its key: there are few, and to compare fractions is slow
        for v, w, _ in held:
            w = w if weighted and f.weighted else WHOLE
            by_weight.setdefault(id(w), (w, []))[1].append(v)
        whole = sum((w * _total(values) for w, values in by_weight.values()), Fraction(0))
        if total != PER_DAY:
            return whole
        if f.per_day_by != "area":
            days = {counts_on(r, today) for _, _, r in held}
        return whole / len(days) if days else None
    if total == AVG:
        return _total([v for v, _, _ in held]) / len(held)
    return _exact((max if total == MAX else min)(v for v, _, _ in held))


def _total_cell(f: Field, total: str, value, rows: list, units):
    if value is None or total in (COUNT, SHARE):
        return value
    return number(f, float(value), _quantity(f, total, rows), units)


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _periods(level: str, start: date, end: date) -> list:
    """Every period of the range, newest first: a day, a week's Monday, a month's first day."""
    if level == DAY:
        return [end - timedelta(days=n) for n in range((end - start).days + 1)]
    if level == WEEK:
        weeks = (_monday(end) - _monday(start)).days // 7
        return [_monday(end) - timedelta(days=7 * n) for n in range(weeks + 1)]
    out, month = [], end.replace(day=1)
    while month >= start.replace(day=1):
        out.append(month)
        month = (month - timedelta(days=1)).replace(day=1)
    return out


def _period_of(level: str, d: date) -> date:
    return d if level == DAY else _monday(d) if level == WEEK else d.replace(day=1)


def _period_days(level: str, key: date, start: date, end: date) -> set[date]:
    if level == DAY:
        last = key
    elif level == WEEK:
        last = key + timedelta(days=6)
    else:
        last = (key + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    first, last = max(key, start), min(last, end)
    return {first + timedelta(days=n) for n in range((last - first).days + 1)} if first <= last else set()


def _period_cell(level: str, key: date) -> str:
    return key.isoformat()[:7] if level == MONTH else key.isoformat()


class _Level:
    """One group of group_by: a time group, or a field (its key, its fan, its shown cell)."""

    def __init__(self, area: Area, name: str, query: Query, kept: list):
        self.name = name
        self.time = name in TIME_GROUPS
        self.field = None if self.time else field_named(area, name)
        self.periods = _periods(name, query.start, query.end) if self.time else []
        self.only = query.filters.get(name) if self.field is not None and self.field.fan else None
        self.weights: dict = {}
        self.names: dict = {}
        self.ranks: dict = {}  # what each key stands by in an order, when it is not its cell
        if self.field is not None and (self.field.shown or self.field.spelled):
            rows_of: dict = {}
            for r in kept:
                for key, _ in _keys(self.field, r):
                    rows_of.setdefault(key, []).append(r)
            self.names = {key: _group_cell(self.field, key, rows) for key, rows in rows_of.items()}
            if self.field.rank:
                self.ranks = {key: self.field.rank(rows[0]) for key, rows in rows_of.items()}

    def keys(self, row: dict, today: date) -> list[tuple[object, Fraction]]:
        if self.time:
            return [(_period_of(self.name, counts_on(row, today)), WHOLE)]
        f = self.field
        keys = [(k, WHOLE if w == 1 else self.weights.setdefault(w, _exact(w))) for k, w in _keys(f, row)
                if self.only is None or k in self.only]
        return keys or [(None, WHOLE)]

    def cell(self, key):
        if key is None:
            return None
        if self.time:
            return _period_cell(self.name, key)
        return self.names.get(key, key)


def _grouped(area: Area, plan: Plan, kept: list, logged: set[date], counted: set[date], units,
             counts: Counted) -> list[dict]:
    """One row a group, in the default order (R8's shares worked over them all): {cells, sorts, rows}. counted: the days a
    week's or month's days_logged is of. counts: as _raw takes it, but in a group of one day, whose figure is that day's
    own, none is left out."""
    query = plan.query
    levels = [_Level(area, name, query, kept) for name in plan.groups]
    fanned = any(level.field is not None and level.field.fan is not None for level in levels)
    timed = next((level for level in levels if level.time), None)
    first = plan.totals[0]
    counts = dataclasses.replace(counts, left={}) if timed is not None and timed.name == DAY else counts

    def divisor(prefix: tuple) -> set[date]:
        if timed is None:
            return logged
        key = prefix[levels.index(timed)] if len(prefix) > levels.index(timed) else None
        return logged if key is None else logged & _period_days(timed.name, key, query.start, query.end)

    def build(members: list, depth: int, prefix: tuple) -> list:
        if depth == len(levels):
            return [(prefix, members)]
        level = levels[depth]
        if level.time:
            buckets = {p: [] for p in level.periods}
            for r, w in members:
                buckets[level.keys(r, query.today)[0][0]].append((r, w))
            return [item for p in level.periods for item in build(buckets[p], depth + 1, prefix + (p,))]
        buckets: dict = {}
        for r, w in members:
            for key, weight in level.keys(r, query.today):
                buckets.setdefault(key, []).append((r, weight if w is WHOLE else w if weight is WHOLE else w * weight))
        if not buckets:
            return [(prefix + (None,) * (len(levels) - depth), [])] if depth else []
        f, total = first
        lead = SUM if total == SHARE else total

        def rank(key):
            value = _raw(area, f, lead, buckets[key], divisor(prefix), fanned, query.today, counts)
            text = level.cell(key)
            return (value is None, -(value or 0), text is None, str(text or ""))

        return [item for key in sorted(buckets, key=rank) for item in build(buckets[key], depth + 1, prefix + (key,))]

    out = []
    for keys, members in build([(r, WHOLE) for r in kept], 0, ()):
        rows = [r for r, _ in members]
        days = divisor(keys)
        cells = [level.cell(key) for level, key in zip(levels, keys)]
        sorts = [level.ranks.get(key, cell) for level, key, cell in zip(levels, keys, cells)]
        if timed is not None and timed.name != DAY:
            span = _period_days(timed.name, keys[levels.index(timed)], query.start, query.end)
            cells += [len(span), len(span & counted)]
            sorts += cells[-2:]
        raws = [_raw(area, f, total, members, days, fanned, query.today, counts) for f, total in plan.totals]
        weights = [_raw(area, f, SUM, members, days, fanned, query.today, counts) if total == SHARE else None
                   for f, total in plan.totals]
        rests = plan.rests.cells(lambda f, total: _total_cell(f, total, _raw(
            area, f, total, members, days, fanned, query.today, counts), rows, units), rows)
        out.append({"cells": cells, "sorts": sorts, "raws": raws, "weights": weights, "rows": rows, "rests": rests})
    for i, (f, total) in enumerate(plan.totals):
        if total == SHARE:
            for row, share in zip(out, _shares([row["weights"][i] for row in out])):
                row["raws"][i] = share
    for row in out:
        totals = [_total_cell(f, total, raw, row["rows"], units) for (f, total), raw in zip(plan.totals, row["raws"])]
        row["sorts"] += [None if raw is None else float(raw) for raw in row["raws"]]
        row["cells"] = row["cells"] + totals + row["rests"]
    return out


def _shares(sums: list) -> list:
    """Whole percents of the sum over every group, summing to 100 by largest remainder: a tie goes to the larger
    value, then the earlier group. A null sum has a null share; nothing to share gives every share null."""
    whole = sum((s for s in sums if s is not None), Fraction(0))
    if not whole:
        return [None] * len(sums)
    exact = [None if s is None else s * 100 / whole for s in sums]
    shares = [None if e is None else int(e) for e in exact]
    left = 100 - sum(s for s in shares if s is not None)
    ranked = sorted((i for i, e in enumerate(exact) if e is not None),
                    key=lambda i: (-(exact[i] - shares[i]), -sums[i], i))
    for i in ranked[:left]:
        shares[i] += 1
    return shares


def _plain(area: Area, plan: Plan, kept: list) -> list[dict]:
    """One row a row of the area, in the area's default order, its cells not worked out yet (_Cells)."""
    keys = []
    for key in area.order:
        name = key.lstrip("-")
        f = field_named(area, name)
        keys.append(((f.rank or f.value if f else (lambda r, name=name: r.get(name))), key.startswith("-")))
    out = []
    for r in _sorted(kept, keys):
        out.append({"row": r, "sorts": [f.rank(r) if f.rank else f.value(r) for f in plan.shown]})
    return out


ADDED = (SUM, AVG, PER_DAY)  # the totals that every row's figure is a part of, so that a part of them can be an estimate


class _Rests:
    """What the totals of an answer rest on, in columns after them: how much of a sum or an average is an estimate, and how many
    rows have no figure, of how many. A column is there for each row of an answer or for none: where nothing is an estimate and
    each row has a figure, there is none."""

    def __init__(self, plan: Plan, kept: list):
        def placed(names) -> list[Field]:
            return [f for f in (field_named(plan.area, name) for name in names) if f is not None and f.placed]
        self.held_to, self.split = placed(plan.query.filters), placed(plan.query.groups)
        self.guesses = [(f, total) for f, total in plan.totals if total in ADDED and any(
            f.value(r) is not None and self._part(f, r) for r in kept)]
        self.owed = list({f.name: f for f, total in plan.totals if total != COUNT and f.owed and any(
            f.value(r) is None for r in kept)}.values())
        self.columns = [*(f"{column(f, plan.query.units)}_{total}_estimated" for f, total in self.guesses),
                        *(f"{column(f, plan.query.units)}_{end}" for f in self.owed for end in ("without", "of"))]

    def _part(self, f: Field, row, split: bool = True) -> float:
        """How much of a row's value is an estimate: all of it where the row stands under a filter by one, or, with split, under a
        group."""
        if any(by.placed(row) for by in (*self.held_to, *(self.split if split else ()))):
            return f.value(row)
        return f.guessed(row) if f.guessed else 0

    def cells(self, total_of: Callable[[Field, str], object], rows: list, split: bool = True) -> list:
        """total_of: the cell of a field's total over these rows. split: whether they are those of a group."""
        return [*(total_of(self._guess(f, split), total) for f, total in self.guesses),
                *(n for f in self.owed for n in (sum(f.value(r) is None for r in rows), len(rows)))]

    def beside(self, plan: Plan) -> dict[str, tuple]:
        """{the column of a total: the columns of what it rests on, (estimated, without, of), None for each that is not there}."""
        guessed, owed = {(f.name, total) for f, total in self.guesses}, {f.name for f in self.owed}
        out = {}
        for f, total in plan.totals:
            name = column(f, plan.query.units)
            out[f"{name}_{total}"] = (f"{name}_{total}_estimated" if (f.name, total) in guessed else None,
                                      *((f"{name}_without", f"{name}_of") if f.name in owed and total != COUNT else (None, None)))
        return out

    def _guess(self, f: Field, split: bool) -> Field:
        return dataclasses.replace(f, value=lambda r: None if f.value(r) is None else self._part(f, r, split))


def _range_totals(area: Area, plan: Plan, kept: list, logged: set[date], units, counts: Counted) -> dict | None:
    """The totals over the whole range, each row once, every total but share (R12: none asked, none given)."""
    asked = [(f, total) for f, total in plan.totals if total != SHARE]
    if not asked:
        return None
    members = [(r, WHOLE) for r in kept]
    # A range total is one figure over every row: a field's guard is asked of the query with no groups, and where it
    # refuses (value over several kinds, say), the cell is null rather than a figure that mixes units.
    whole = dataclasses.replace(plan.query, groups=())

    def cell(f: Field, total: str):
        refused = f.guard is not None and f.guard(total, whole) is not None
        return None if refused else _total_cell(
            f, total, _raw(area, f, total, members, logged, False, plan.query.today, counts), kept, units)
    return {"columns": [*(f"{column(f, plan.query.units)}_{total}" for f, total in asked), *plan.rests.columns],
            "values": [*(cell(f, total) for f, total in asked), *plan.rests.cells(cell, kept, split=False)]}


def _left_out(area: Area, plan: Plan, kept: list, logged: set[date], counts: Counted, units) -> tuple[str | None, set[date]]:
    """(what an answer says of the days its totals leave out: of today while it is not over, and that a figure of today alone
    is so far, then of those whose food may not be whole or that have an amount nobody knows, by their dates, since a day's own row still has its sum; None when
    no figure here goes by whole days of what adds up through one. The days that days_logged counts, which are those its
    totals rest on, each of nothing eaten among them)."""
    if not kept:
        return None, logged | counts.nothing
    today = {day for day, why in counts.left.items() if why == day_rules.NOT_OVER}

    def of(f: Field, days: Callable[[date], bool]) -> set[date]:
        """Those of these days that this field has a figure of."""
        return {on for r in kept if days(on := counts_on(r, plan.query.today)) and _grows(f, r, counts) and f.value(r) is not None}

    def leaves(days: set[date]) -> dict[str, Field]:
        """The totals that leave out one of these days, by their columns."""
        return {f"{column(f, units)}_{total}": f for f, total in plan.totals if total in f.by_day and (
            of(f, days.__contains__) or total == PER_DAY and f.per_day_by == "area" and days & logged)}
    own_row = any(f.by_day and of(f, today.__contains__) for f, _ in plan.totals) if DAY in plan.groups else (
        area.entries_are_days and not plan.groups and any(f.by_day and of(f, today.__contains__) for f in plan.shown))
    says, left, notes = ["its own row is so far"] if own_row else [], leaves(today), []
    others = {day for day in counts.left.keys() - today if day in logged}
    if left:
        says.append(f"{', '.join(left)}{' in totals' if own_row else ''} and days_logged leave it out")
    if says:
        notes.append(f"Today is not over yet: {', and '.join(says)}.")
    if left and not counts.nothing and not any(of(f, lambda on: on not in counts.left) for f in left.values()):
        notes.append("There is no other day to average: ask for sum to have today so far.")
    unknown = {day for day in others if counts.left[day] == NOT_ALL_KNOWN}
    for some, why in ((others - unknown, "of food that may not be whole"), (unknown, "with an amount that is not known")):
        if more := leaves(some):
            left |= more
            notes.append(f"{', '.join(more)}{' in totals' if DAY in plan.groups else ''} and days_logged leave out "
                         f"{formatting.count(len(some), DAY, PERIOD_DAYS)} {why}. {'It is' if len(some) == 1 else 'They are'} "
                         f"{_named_days(some, plan.query.today)}.")
    if left:
        logged = logged - counts.left.keys()
    return " ".join(notes) or None, logged | counts.nothing


def _not_known(s, user: User, plan: Plan, kept: list, table: list, counts: Counted) -> str | None:
    """The days that are not known in full and are counted in a figure here all the same: food that may not be whole, with
    why, and training said with no details. A figure counts a day in its own row, or in a total of any stretch of days that
    does not go by whole ones (Field.by_day). Today while it is not over is _left_out's."""
    area, query = plan.area, plan.query
    figures = [(kept, f, total) for f, total in plan.totals]
    if area.entries_are_days and not plan.groups:
        page = [row["row"] for row in table[plan.offset:plan.offset + plan.limit]]
        figures += [(page, f, None) for f in plan.shown]
    known_in_part: dict[str, set[date]] = {}
    for rows, f, total in figures:
        for r in rows if f.by_day and total not in f.by_day else ():
            why = counts.left.get(on := counts_on(r, query.today), day_rules.NOT_OVER)
            if why != day_rules.NOT_OVER and _grows(f, r, counts) and f.value(r) is not None:
                known_in_part.setdefault(why, set()).add(on)
    unknown = known_in_part.pop(NOT_ALL_KNOWN, None)
    training = day_records.unsure(day_records.trained(s, user.id, query.start, query.end, query.today)) if (
        area.of_training or any(f.of_training for _, f, _ in figures)) else set()
    if not area.of_training:  # a row is a day: those that a filter leaves out are in no figure
        training &= {r[DATE] for rows, f, _ in figures if f.of_training for r in rows}
    named = [f"{_named_days(some, query.today)} ({why})" for why, some in known_in_part.items()]
    says = [f"Food may not be whole, so its figure is only what was logged: {', '.join(named)}."] if named else []
    says += [f"Not every amount is known, so the figure is only of those that are: {_named_days(unknown, query.today)}."] if unknown else []
    if training:
        was, held = ("was", "it") if len(training) == 1 else ("were", "they")
        says.append(f"{formatting.count(len(training), DAY, PERIOD_DAYS)} of training {was} said with no details, so what {held} held is in "
                    f"no figure here: {_named_days(training, query.today)}.")
    return " ".join(says) or None


DAYS_NAMED = 10


def _named_days(some: set[date], today: date) -> str:
    """The latest of these days by their dates, in order, and how many stand before them."""
    held, more = sorted(some)[-DAYS_NAMED:], len(some) - DAYS_NAMED
    text = ", ".join(formatting.days(day, day, today) for day in held)
    return f"{text}, and {formatting.count(more, DAY, PERIOD_DAYS)} before those" if more > 0 else text


def _nothing(s, user: User, area: Area, query: Query, counts: Counted) -> str:
    """The note when no entry in range matches: that nothing was eaten there, the last one's date, or that nothing is logged.
    A day of nothing eaten is as good as an entry of it."""
    span = _span(query.start, query.end, query.today)
    if counts.nothing:
        return (f"Nothing was eaten on {formatting.count(len(counts.nothing), DAY, PERIOD_DAYS)} {span}: such a day is 0, with no entry "
                "of its own.")
    rows = area.load(s, user, None, None)
    held = {*(r[DATE] for r in filter(_passes(area, query.filters), rows)),
            *area.counts(s, user.id, rules.EARLIEST, query.today, query.today).nothing}
    if held and area.ranged:
        return f"Nothing in {area.name} {span}. The last one is on {formatting.day(max(held), query.today)}."
    if rows:
        return " ".join([f"Nothing in {area.name} matches these filters yet.", *_nearest(area, query, rows)])
    return f"Nothing is logged in {area.name} yet."


def _nearest(area: Area, query: Query, rows: list) -> list[str]:
    """For each number asked for, the nearest one there is, of the rows that pass the other filters: the latest of them."""
    out = []
    for name, held in query.filters.items():
        if not isinstance(held, Span):
            continue
        f, others = field_named(area, name), {other: value for other, value in query.filters.items() if other != name}
        far = outside(f, held)
        there = [(off, r) for r in filter(_passes(area, others), rows) if (off := far(r)) is not None]
        if there:
            least = min(off for off, _ in there)
            near = max((r for off, r in there if off == least), key=lambda r: (r[DATE], r.get(ID) or 0))
            out.append(f"The nearest {column(f, query.units)}{' with the others' if others else ''} is "
                       f"{_cell(f, f.value(near), near, query.units)}, on {formatting.day(near[DATE], query.today)}.")
    return out


def _told(area: Area, query: Query, used: list[Field], rows: list) -> str | None:
    """For how many rows each thing here that a person may say of an entry was said, of those the other filters leave. None
    when each was said for all of them."""
    said = list({f.name: f for f in used if f.missing}.values())
    if not said:
        return None
    others = {name: held for name, held in query.filters.items() if not field_named(area, name).missing}
    there = list(filter(_passes(area, others), rows))
    if not there:
        return None
    (name, n), *more = [(column(f, query.units), sum(f.value(r) is not None for r in there)) for f in said]
    if all(given == len(there) for given in (n, *(n for _, n in more))):
        return None
    return ", ".join([f"{name} was said for {formatting.count(n)} of {formatting.count(len(there), *area.noun)}",
                      *(f"{name} for {formatting.count(n)}" for name, n in more)]) + "."


def _warm_ups_out(used: list[Field], rows: list, units) -> str | None:
    """How many warm-ups the counts of sets and the volumes here leave out."""
    of = list({f.name: f for f in used if f.warm_ups}.values())
    n = sum(of[0].warm_ups(r) for r in rows) if of else 0
    return f"{formatting.count(n, 'warm-up', 'warm-ups')} left out of {', '.join(column(f, units) for f in of)}." if n else None


def _counted(plan: Plan, total: int) -> str:
    """How many rows an answer has in all, and over which days: 143 sets from 25 Sep to 17 Dec."""
    one, many = ("group", "groups") if plan.groups else plan.area.noun
    span = _span(plan.query.start, plan.query.end, plan.query.today)
    return f"{formatting.count(total, one, many)} {span}" if total else f"No {many} {span}"


def _summary(plan: Plan, total: int, offset: int, n: int, more: bool) -> str:
    head = _counted(plan, total)
    if not total:
        return f"{head}."
    if not n:
        return f"{head}, none here: the cursor is past the last row."
    if not offset and n == total:
        return f"{head}, all here."
    return f"{head}, rows {formatting.count(offset + 1)} to {formatting.count(offset + n)} here." + (" Send more for the rest." if more
                                                                               else "")


def _range_note(plan: Plan) -> str | None:
    if plan.from_before:
        return ("from_date is before the oldest day this account can hold, so this reads from "
                f"{formatting.day(plan.query.start, plan.query.today)}.")
    if not plan.from_left_out:
        return None
    q = plan.query
    days = formatting.count((q.end - q.start).days + 1, DAY, PERIOD_DAYS)
    if plan.to_left_out and q.end == q.today:
        return f"No range was given: this is the last {days}, {formatting.days(q.start, q.end, q.today)}."
    return f"No from_date was given: this is the {days} ending {formatting.days(q.end, q.end, q.today)}."


def get_data(user_id: int, data: dict, *, today: date | None = None, session=None) -> dict:
    """See the module notes. Area context is memory.py's own read. today and session: an
    answer's own one day and one open session, when several sources make it."""
    return _get(user_id, data, today, session)[0]


def get_page(user_id: int, data: dict, *, today: date, session) -> tuple[dict, str | None, int, dict[str, tuple], str | None]:
    """(get_data's answer, how many rows there are in all, in words with the dates, how many of them it does not hold, which of its
    columns say what a total rests on (_Rests.beside), and what its note says of today and of days that are not known in full), for a
    reader that cannot send its cursor. (the refusal, None, 0, {}, None) for a call get_data refuses."""
    out, plan = _get(user_id, data, today, session)
    if plan is None:
        return out, None, 0, {}, None
    return out, _counted(plan, plan.total), plan.total - len(out["rows"]), plan.rests.beside(plan), plan.of_today


def _get(user_id: int, data: dict, today: date | None, session) -> tuple[dict, Plan | None]:
    """(the answer, the call as it was checked), or (a refusal or a read of the notes, None)."""
    data = data if isinstance(data, dict) else {}
    from app.services import memory
    if memory.is_context(data.get("area")):
        return memory.read(user_id, data), None
    with (db.reading() if session is None else nullcontext(session)) as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account(), None
        today = today or users.today_for(user)
        units = users.units_for(user)
        own(s, user.id)  # the person's own exercises and names, for the filters and each lift's coverage (rules.OWN)
        plan = _plan(data, today, log.oldest_day(user, s), units)
        if isinstance(plan, dict):
            return plan, None
        return _answer(s, user, plan, units), plan


def _narrowed(s, user: User, area: Area, query: Query) -> Query:
    """The query with each filter whose field narrows (Field.narrow) narrowed by the person's own rows, all time: a
    plain word on family takes the families of the candidates this person logged (exercise-list.md R18). The rows
    are the person's alone, so another account's lifts never widen it."""
    hooks = {name: f.narrow for name in query.filters if (f := field_named(area, name)) is not None and f.narrow}
    if not hooks:
        return query
    rows = area.load(s, user, None, None)
    return dataclasses.replace(query, filters={**query.filters,
                                               **{name: narrow(query.filters[name], rows)
                                                  for name, narrow in hooks.items()}})


def _answer(s, user: User, plan: Plan, units) -> dict:
    plan.query = _narrowed(s, user, plan.area, plan.query)
    area, query = plan.area, plan.query
    rows = area.load(s, user, query.start, query.end)
    logged = (area.logged_days(s, user, query.start, query.end) if area.logged_days
              else {counts_on(r, query.today) for r in rows})
    logged = {d for d in logged if query.start <= d <= query.end}
    kept = list(filter(_passes(area, query.filters), rows))
    if not plan.groups and not plan.named:  # with no fields sent, what nobody said of an entry here is no column
        said, by = said_in(area, kept), plan.shown[plan.order[0]] if plan.order else None
        plan.shown = [f for f in plan.shown if not f.missing or f is by or f in said]
        plan.columns = [column(f, units) for f in plan.shown]
        plan.order = plan.order and (plan.shown.index(by), plan.order[1])
    worked = {f.name: _once_a_row(f) for f, _ in plan.totals}
    plan.totals = [(worked[f.name], total) for f, total in plan.totals]
    plan.rests = _Rests(plan, kept)
    if plan.groups:
        plan.columns = [*plan.columns, *plan.rests.columns]
    used = [*(field_named(area, name) for name in query.filters), *(f for f, _ in plan.totals),
            *(filter(None, (field_named(area, name) for name in plan.groups)) if plan.groups else plan.shown)]
    counts = area.counts(s, user.id, query.start, query.end, query.today)
    if (its := area.of_one(s, user, query)) is not None:  # its days are those of a total only where one goes by them
        logged, counts = its if any(total in f.by_day for f, total in plan.totals) else (
            logged, dataclasses.replace(its[1], nothing=frozenset()))
    plan.of_today, counted = _left_out(area, plan, kept, logged, counts, units)
    logged = logged | counts.nothing
    table = [] if not kept and not counts.nothing else (
        _grouped(area, plan, kept, logged, counted, units, counts) if plan.groups else _plain(area, plan, kept))
    says = [_warm_ups_out(used, kept, units), _told(area, query, used, rows),
            area.unsaid(s, user, query, kept) if any(total != COUNT for _, total in plan.totals) else None]
    if plan.order is not None:
        at, desc = plan.order
        table = _sorted(table, [(lambda row: row["sorts"][at], desc)])
        by = (field_named(area, plan.groups[at]) if at < len(plan.groups) else None) if plan.groups else plan.shown[at]
        if by is not None and by.ranked:
            says.append(by.ranked(kept))
    plan.of_today = " ".join(filter(None, (plan.of_today, _not_known(s, user, plan, kept, table, counts)))) or None
    goals, more_goals = [], None
    if area.goal_kinds:
        riding = area.goals(_open_goals(s, user, query.today, units, area.goal_kinds, query.end), query)
        riding = _told_beside(s, user, riding, units)
        goals = [_open_goal(n) for n in riding[:GOALS_MOST]]
        if len(riding) > GOALS_MOST:
            more = formatting.count(len(riding) - GOALS_MOST, "more open goal", "more open goals")
            more_goals = f"{more} then." if query.end < query.today else f"{more}: get_figures, with show goals, has them all."
    head = {"area": area.name, "from": query.start.isoformat(), "to": query.end.isoformat()}
    note = _range_note(plan)
    if note:
        head["range_note"] = note
    head.update({"days_in_range": (query.end - query.start).days + 1, "days_logged": len(counted),
                 "columns": plan.columns})
    tail = {}
    totals = _range_totals(area, plan, kept, logged, units, counts)
    if totals is not None:
        tail["totals"] = totals
    empty = _nothing(s, user, area, query, counts) if not kept else None
    earlier, left_out = _earlier(s, user, query)
    more_goals = " ".join(filter(None, (*says, plan.of_today, more_goals, left_out))) or None
    return _paged(plan, head, {**tail, **targets_held.amounts(s, user), **earlier}, goals, _targets(user), _Cells(plan, table, units), empty, more_goals)


class _Cells:
    """The cells of an answer's rows, those of a plain row worked out when its page is taken."""

    def __init__(self, plan: Plan, table: list, units) -> None:
        self.plan, self.table, self.units = plan, table, units

    def __len__(self) -> int:
        return len(self.table)

    def __getitem__(self, part: slice) -> list:
        if self.plan.groups:
            return [row["cells"] for row in self.table[part]]
        return [[_cell(f, f.value(row["row"]), row["row"], self.units) for f in self.plan.shown] for row in self.table[part]]


def _paged(plan: Plan, head: dict, tail: dict, goals: list, targets: dict, cells: Sequence, empty: str | None,
           more_goals: str | None = None) -> dict:
    """The answer at the page the cursor and limit give, cut while it passes CEILING (R7), never below one row, so
    more always moves on. more_goals: the note on today and on the open goals past GOALS_MOST, after any other note."""
    plan.total = total = len(cells)
    offset = plan.offset
    page = cells[offset:offset + plan.limit]
    sizes = [len(_compact(row)) + 1 for row in page]

    def answer(n: int) -> dict:
        more = offset + n < total
        out = {**head, "rows": page[:n], **tail}
        if more:
            out["more"] = _cursor(plan.digest, plan.query.start, plan.query.end, offset + n)
        out.update({"goals": goals, "targets": targets, "summary": _summary(plan, total, offset, n, more)})
        note = " ".join(text for text in (SIZE_NOTE if n < len(page) else empty, more_goals) if text)
        if note:
            out["note"] = note
        return out

    n = len(page)
    out = answer(n)
    while n > 1 and (over := len(_compact(out)) - CEILING) > 0:
        cut = 0
        while n > 1 and cut < over:
            n -= 1
            cut += sizes[n]
        out = answer(n)
    return out
