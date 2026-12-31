"""Every number and date a person reads. Pure functions on plain values: no database, no clock.

The one place a number is rounded for display. Rounding is Decimal(repr(value)), halves away from
zero (ROUND_HALF_UP), never Python's round. A quantity kept in minutes (m:ss, time_gap,
time_pace) is turned into seconds first, then rounded to whole seconds, or tenths widened.

Numbers
  STEP: {quantity: shown step, in the quantity's stored unit}, read-only. The widened step is a tenth of it.
  rounded(value, quantity, widened=False, step=None) gives a float, for a result field
      A quantity kept in minutes needs step, or it raises ValueError
  shown_number(value, quantity, *, units=None) gives an int or a float: a get_data cell, at the shown step in the
      shown unit, an int when whole. A quantity kept in minutes raises ValueError
  is_zero(value, quantity, *, units=None) gives a bool: whether the value rounds to 0 at the shown step
  widen([now, plan], quantity, *, units=None) gives a bool: close-call rule 2, the two print the same, the gap
      is real
  show(value, quantity, page=False, widened=False, *, unit=True, units=None) gives a str: the number and its unit
      unit=False gives the number alone, for a cell under a header that names the unit
  counted(number, unit, words) gives a str: the unit after a number as written, "step" after 1 and "steps" after 2
  amount(value, unit, page=False) gives a str: how much of a thing a person takes or follows, in a unit that is the person's
      own word. Rounded by its size, never by its unit or what it is of: whole from 100 up, 1 decimal from 1 up, and under
      1 the first 2 digits that count
  clock(minutes, widened=False) gives a str: the one m:ss function, "75:00" past 59 minutes
  field(value, quantity, *, units=None) gives a str: a form input's value, at the stored decimals
  convert(value, quantity, units) gives a float: the stored value in the shown unit, unrounded (the charts)
  unit_word(kind, units) gives "kg" or "lb" (weight), "km" or "mi" (distance), "km/h" or "mph" (speed)

Units (contract units.md). Every number is stored in kg and km. units is a Units(weight, distance): kg or lb,
km or mi, from users.units_for(user); None or KG_KM is kg and km, byte for byte as before. With weight lb, a
quantity in WEIGHT_QUANTITIES is divided by LB and shown at its lb row; with distance mi, km and speed are divided
by MI and pace is multiplied by it. A lb or mi row has its own shown step and widened step (_SHOWN_IN), and a form
field is filled at the shown step, so an untouched lb field reads back as it was shown. rounded takes no units:
it rounds number fields, which stay in kg and km.

Dates. Each takes a date, a datetime or an ISO string, and "today" the same way.
  day(d, today)                 "Tue 10 Nov", "Tue 10 Nov 2025" in another year
  day_heading(d, today)         "Today, Tuesday 10 November", "Sunday 8 November 2025"
  days(start, end, today)       "3 to 9 Nov", "28 Oct to 3 Nov", "29 Dec 2025 to 4 Jan 2026"
  day_utc(dt, zone, today)      a UTC time as the person's date, in the day() form
  weekday(d), weekday_letter(d) "Tue", "T"

A value that rounds to zero prints "0": never "-0", never "+0". No output ever has an exponent.
show(None, quantity) raises TypeError: the caller shows words instead. An unknown quantity raises
ValueError.
"""

import re
from datetime import date, datetime, timedelta, timezone, tzinfo
from decimal import MAX_EMAX, MIN_EMIN, ROUND_HALF_UP, Context, Decimal, localcontext
from types import MappingProxyType
from typing import NamedTuple
from zoneinfo import ZoneInfo


class Units(NamedTuple):
    """How a person's texts show weights and distances: weight "kg" or "lb", distance "km" or "mi"."""

    weight: str
    distance: str


KG_KM = Units("kg", "km")
LB = 0.45359237   # kg in a pound, exactly
MI = 1.609344     # km in a mile, exactly

# ---------------------------------------------------------------- the quantity table

# quantity: (shown step, unit text, decimals a form input keeps). For a quantity in minutes the
# step is in seconds. The unit is None when the number stands alone. One row per quantity kind.
_TABLE = {
    "weigh_in": ("0.01", "kg", 2),
    "weight_kg": ("0.01", "kg", 2),
    "bodyweight_derived": ("0.1", "kg", 2),
    "estimated_max": ("0.1", "kg", 2),
    "reps": ("1", None, 0),
    "kcal": ("1", "kcal", 0),
    "kcal_per_serving": ("1", "kcal", 2),
    "grams": ("0.01", "g", 2),
    "net_kcal": ("1", "kcal", 0),
    "kcal_left": ("1", "kcal", 0),
    "maintenance": ("10", "kcal", 0),
    "percent": ("1", "%", 0),
    "met": ("0.1", None, 2),
    "session_time": ("1", None, 2),
    "week_minutes": ("1", "min", 1),
    "km": ("0.01", "km", 2),
    "pace": ("1", None, 2),
    "speed": ("0.1", "km/h", 2),
    "incline": ("0.1", "%", 2),
    "bpm": ("1", "bpm", 2),
    "cm": ("0.1", "cm", 2),
    "hours": ("0.01", "h", 2),
    "steps": ("1", "steps", 0),
    "ml": ("1", "ml", 0),
    "servings": ("0.01", None, 2),
    "count": ("1", None, 0),
    "count_avg": ("0.1", None, 2),
    "rate": ("0.01", None, 2),
    "weight_change": ("0.01", "kg", 2),
    "time_pace": ("1", None, 2),
    "goal_time": ("1", None, 2),
    "goal_target": ("0.01", None, 2),
    "time_gap": ("1", None, 2),
    # A rate and a target that are weights: the same as rate and goal_target in kg, so a lb row can find them.
    "weight_rate": ("0.01", None, 2),
    "weight_target": ("0.01", None, 2),
    # get_data's (contract data-on-request.md): a number of minutes, never m:ss, and weight x reps.
    "minutes": ("0.01", "min", 2),
    # An average of those that are kept at 2 decimals: 1, as an average weight and an average count have.
    "minutes_avg": ("0.1", "min", 2),
    "grams_avg": ("0.1", "g", 2),
    "volume": ("0.1", "kg", 2),
    # A lift set's time and distance (contract exercise-list.md R14, R16): whole seconds, and metres up to 2 dp, on
    # every account.
    "seconds": ("1", "s", 0),
    # How much of a thing a person named, whose unit is their own: its step goes by its size (_own_step), as amount writes it.
    "amount": (None, None, 2),
    "metres": ("0.01", "m", 2),
}
# The shown rows in lb and in mi (decision 9): quantity -> (shown step, unit text, widened step). Pace's steps are
# seconds, as in _TABLE. A form field in lb or mi is filled at the shown step.
_SHOWN_IN = {
    "lb": {
        "weigh_in": ("0.05", "lb", "0.01"),
        "weight_kg": ("0.05", "lb", "0.01"),
        "weight_target": ("0.05", None, "0.01"),
        "bodyweight_derived": ("0.1", "lb", "0.01"),
        "estimated_max": ("0.1", "lb", "0.01"),
        "weight_change": ("0.01", "lb", "0.001"),
        "weight_rate": ("0.01", None, "0.001"),
        "volume": ("0.1", "lb", "0.01"),
    },
    "mi": {
        "km": ("0.01", "mi", "0.001"),
        "speed": ("0.1", "mph", "0.01"),
        "pace": ("1", None, "0.1"),
    },
}
WEIGHT_QUANTITIES = frozenset(_SHOWN_IN["lb"])
DISTANCE_QUANTITIES = frozenset(_SHOWN_IN["mi"])
_UNIT_WORDS = {"weight": {"kg": "kg", "lb": "lb"}, "distance": {"km": "km", "mi": "mi"},
               "speed": {"km": "km/h", "mi": "mph"}}
_MINUTES = {"session_time", "pace", "goal_time", "time_pace", "time_gap"}  # kept in minutes
_CLOCK = {"session_time", "pace", "goal_time"}                             # shown as m:ss
_SIGNED = {"rate", "weight_change", "time_pace", "weight_rate"}                           # a change: + or -
_NO_SPACE = {"percent", "incline"}                                         # "41%", "2.5%"

# A unit is a symbol (kg, h, bpm), the same after every number, or a word for a thing counted, which has a word of its
# own for exactly one. A unit that is a word goes here.
ONE_OF = MappingProxyType({"steps": "step", "seconds": "second", "reps": "rep", "stretches": "stretch"})

# Read-only: show never reads it, so a caller must not be able to change it.
STEP = MappingProxyType({q: (1 / 60 if q in _MINUTES else float(Decimal(step)))
                         for q, (step, _, _) in _TABLE.items() if step})

_SECOND = Decimal(60)
_NBSP = "\u00a0"
_PRECISION = 1000  # enough digits for any float at any step, so nothing is lost or put in an exponent
# The one Decimal context: every Decimal operation here runs in a copy of it, so a caller's own
# context (its precision, rounding or traps) never changes a figure.
_CTX = Context(prec=_PRECISION, rounding=ROUND_HALF_UP, Emax=MAX_EMAX, Emin=MIN_EMIN, traps=[], flags=[])


def _decimal(value) -> Decimal:
    """The value as Decimal(repr(value)). None and anything not a number raise TypeError."""
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise TypeError(f"A number is needed, not {type(value).__name__}.")
    number = value if isinstance(value, Decimal) else Decimal(repr(value))
    if not number.is_finite():
        raise ValueError("A finite number is needed.")
    return number


def _row(quantity: str) -> tuple:
    try:
        return _TABLE[quantity]
    except (KeyError, TypeError):
        raise ValueError(f"Unknown quantity: {quantity}.") from None


def _converted(quantity: str, units) -> tuple | None:
    """The lb or mi row of a quantity when these units show it converted, else None (shown as stored)."""
    if units is None:
        return None
    if quantity in WEIGHT_QUANTITIES and units.weight == "lb":
        return _SHOWN_IN["lb"][quantity]
    if quantity in DISTANCE_QUANTITIES and units.distance == "mi":
        return _SHOWN_IN["mi"][quantity]
    return None


def _in_units(number: Decimal, quantity: str) -> Decimal:
    """A stored number in the shown unit: a weight over LB, a distance or a speed over MI, a pace times MI."""
    with localcontext(_CTX):
        if quantity in WEIGHT_QUANTITIES:
            return number / Decimal(repr(LB))
        if quantity == "pace":
            return number * Decimal(repr(MI))
        return number / Decimal(repr(MI))


def _units(number: Decimal, step: Decimal) -> int:
    """How many steps the number is, halves away from zero. A whole number, so no -0."""
    with localcontext(_CTX):
        return int((number / step).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _shown(value, quantity: str, widened: bool, units=None) -> tuple[int, Decimal]:
    """(steps, step): the value rounded for display, in seconds for a quantity in minutes, in the shown unit."""
    with localcontext(_CTX):
        number = _decimal(value)
        step = Decimal(_row(quantity)[0] or _own_step(number))
        row = _converted(quantity, units)
        if row is not None:
            number = _in_units(number, quantity)
            step = Decimal(row[2] if widened else row[0])
        if quantity in _MINUTES:
            number *= _SECOND
        if widened and row is None:
            step /= 10
        return _units(number, step), step


def _digits(units: int, step: Decimal, keep_zeros: bool, commas: bool = True) -> str:
    """The size of units x step as plain digits: no sign, no exponent. Trailing zeros after the
    point go unless keep_zeros."""
    places = max(0, -step.as_tuple().exponent)
    with localcontext(_CTX):
        scaled = abs(units) * int(step.scaleb(places))  # the value in units of 10 ** -places
    whole, part = divmod(scaled, 10 ** places)
    text = f"{whole:,}" if commas else str(whole)
    if places:
        decimals = str(part).rjust(places, "0")
        decimals = decimals if keep_zeros else decimals.rstrip("0")
        if decimals:
            text += "." + decimals
    return text


def _sign(units: int, signed: bool) -> str:
    if units < 0:
        return "-"
    return "+" if signed and units > 0 else ""


def _time(tenths: int, hours: bool, widened: bool) -> str:
    """Tenths of a second as m:ss (or h:mm:ss when hours and an hour or more), signed."""
    sign = "-" if tenths < 0 else ""
    seconds, tenth = divmod(abs(tenths), 10)
    minutes, second = divmod(seconds, 60)
    if hours and minutes >= 60:
        hour, minute = divmod(minutes, 60)
        text = f"{hour}:{minute:02d}:{second:02d}"
    else:
        text = f"{minutes}:{second:02d}"
    return sign + text + (f".{tenth}" if widened else "")


# ---------------------------------------------------------------- numbers

def rounded(value, quantity: str, widened: bool = False, step: float | None = None) -> float:
    """A result field rounded at the quantity's shown step (or the widened step), as a float.

    step overrides the quantity's step and quantizes the value to it in its stored unit, with no
    conversion to seconds: 0.01 for a cardio time goal's should_be_today and ahead_by.
    A quantity kept in minutes needs step: without it, ValueError, since whole seconds as
    minutes (29.516666...) are no field's precision."""
    _row(quantity)
    with localcontext(_CTX):
        if step is None:
            if quantity in _MINUTES:
                raise ValueError(f"{quantity} is kept in minutes: pass step, such as step=0.01, to round it.")
            units, size = _shown(value, quantity, widened)
        else:
            size = _decimal(step)
            if widened:
                size /= 10
            units = _units(_decimal(value), size)
        return float(units * size) + 0.0


def is_zero(value, quantity: str, *, units=None) -> bool:
    """Whether the value rounds to 0 at the quantity's shown step, in the shown unit. The one rule for it."""
    return _shown(value, quantity, False, units)[0] == 0


def widen(pair, quantity: str, *, units=None) -> bool:
    """Close-call rule 2: now and plan print the same at the shown step, and the gap between
    them does not round to 0. The gap is now - plan, as floats. Judged in the shown unit (decision 10)."""
    now, plan = pair
    return (show(now, quantity, units=units) == show(plan, quantity, units=units)
            and not is_zero(now - plan, quantity, units=units))


def convert(value, quantity: str, units) -> float:
    """The stored value in the unit these units show the quantity in, unrounded: for the charts, which place
    points in the shown unit. A quantity shown as stored comes back as it is."""
    if _converted(quantity, units) is None:
        return float(value)
    return float(_in_units(_decimal(value), quantity))


def unit_word(kind: str, units=None) -> str:
    """The unit in use: kind weight ("kg" or "lb"), distance ("km" or "mi") or speed ("km/h" or "mph")."""
    units = units or KG_KM
    return _UNIT_WORDS[kind][units.weight if kind == "weight" else units.distance]


def clock(minutes, widened: bool = False) -> str:
    """Minutes as m:ss: 27.5 is "27:30", 75 is "75:00". Widened: tenths of a second, "29:30.0"."""
    units, _ = _shown(minutes, "goal_time", widened)
    return _time(units if widened else units * 10, False, widened)


def shown_number(value, quantity: str, *, units=None) -> int | float:
    """A result cell: the value rounded at the quantity's shown step in the shown unit, as a number, an int when it
    is whole, so a cell is never 100.0. A quantity kept in minutes raises ValueError, as rounded does: a pace is
    text."""
    if quantity in _MINUTES:
        raise ValueError(f"{quantity} is kept in minutes: show it as text.")
    steps, step = _shown(value, quantity, False, units)
    with localcontext(_CTX):
        number = steps * step
    return int(number) if number == number.to_integral_value() else float(number) + 0.0


def counted(number: str, unit: str, words=ONE_OF) -> str:
    """The unit as it stands after a number as written: "1" and "seconds a week" give "second a week", "1" and "kg" give
    "kg". words: each counted word to its word for one."""
    if number.lstrip("+-") != "1":
        return unit
    parts = unit.split(" ")
    at = next((n for n, word in enumerate(parts) if word in words), None)
    if at is not None:
        parts[at] = words[parts[at]]
    return " ".join(parts)


def show(value, quantity: str, page: bool = False, widened: bool = False, *, unit: bool = True,
         units=None) -> str:
    """The number and its unit, rounded by the quantity's rule. page=True puts a no-break space
    before the unit. widened=True rounds to the widened step and keeps every widened decimal.
    unit=False gives the number alone: the same rounding, comma, sign and decimals, no unit.
    units: the person's (see the module notes); None is kg and km."""
    row = _converted(quantity, units)
    written = _row(quantity)[1] if row is None else row[1]
    units, step = _shown(value, quantity, widened, units)
    if quantity in _CLOCK:
        return _time(units if widened else units * 10, quantity == "session_time", widened)
    digits = _digits(units, step, widened)
    if quantity == "time_gap":
        number, written = digits, "seconds"
    elif quantity == "time_pace":
        number, written = _sign(units, True) + digits, "seconds a week"
    elif quantity == "kcal_left":
        number, written = digits, ("kcal over" if units < 0 else "kcal left")
    else:
        number = _sign(units, quantity in _SIGNED) + digits
    if not unit or written is None:
        return number
    return number + ("" if quantity in _NO_SPACE else (_NBSP if page else " ")) + counted(number, written)


def _own_step(number: Decimal) -> Decimal:
    """The shown step of a number that has no quantity to give it one, by its size (amount)."""
    size = abs(number)
    if not size or size >= 100:
        return Decimal(1)
    return Decimal("0.1") if size >= 1 else Decimal(1).scaleb(size.adjusted() - 1)


SIZE_WORDS = ("small", "medium", "large")
UNIT_WORDS = {"g", "kg", "mg", "mcg", "ml", "l", "oz", "lb", "st", "tbsp", "tsp", "pc", "pcs", "min", "mins", "sec", "secs", "h", "hr", "hrs", "s",
              "m", "km", "cm", "mm", "mi", "in", "ft", "kcal", "bpm"}
IRREGULAR = {"child", "person", "man", "woman", "foot", "tooth", "mouse", "goose", "leaf", "loaf", "knife", "half",
             "fish", "sheep", "deer"}


def plural(word: str) -> str | None:
    """The word with a plain -s, or None when -s would be wrong or a guess (units, -o, -y, -s and the like)."""
    w = word.casefold()
    if not w.isalpha() or len(w) < 2 or w in UNIT_WORDS or w in IRREGULAR or w in SIZE_WORDS:
        return None
    if w.endswith(("s", "x", "z", "ch", "sh", "y", "o", "f", "fe")):
        return None
    return word + "s"


def _for_one(word: str) -> str:
    """The word with its plural s off: session, glass. As it stands where that would be a guess."""
    if len(word) < 4 or word in UNIT_WORDS or not word.endswith("s") or word.endswith(("ss", "us", "is", "ies")):
        return word
    return word[:-2] if word.endswith(("ches", "shes", "sses", "xes")) else word[:-1]


def of_so_many(number: str, unit: str) -> str:
    """A person's word for a unit as it stands after a number as written: 1 session, 2 sessions, 1.5 sessions. A short form, such as IU, iu
    or cfu, and more than 1 word stay as they were said."""
    if not (unit.isalpha() and unit.islower()) or not re.search("[aeiouy]", unit) or len(unit) < 4 and unit.endswith("u"):
        return unit
    return _for_one(unit) if number == "1" else plural(unit) or unit


def amount(value, unit: str | None, page: bool = False) -> str:
    """How much of a thing: "0.05 mg", "13.7 mcg", "2,361 IU", "1 session". unit: as it is written, or None for the number alone. page=True
    puts a no-break space before it."""
    with localcontext(_CTX):
        number = _decimal(value)
        step = _own_step(number)
        steps = _units(number, step)
    said = _sign(steps, False) + _digits(steps, step, False)
    return f"{said}{_NBSP if page else ' '}{of_so_many(said, unit)}" if unit else said


def amount_number(value) -> float:
    """The number that amount says, by itself."""
    with localcontext(_CTX):
        number = _decimal(value)
        step = _own_step(number)
        return float(_units(number, step) * step)


def field(value, quantity: str, *, units=None) -> str:
    """A form input's value: the number at the decimals the store keeps, trailing zeros dropped.
    No comma, no unit, no plus. A quantity in minutes stays decimal minutes. Parses again with
    rules.to_float. In lb or mi: the number in that unit at its shown step (80 kg is 176.35 lb)."""
    row = _converted(quantity, units)
    if row is not None:
        step, number = Decimal(row[0]), _in_units(_decimal(value), quantity)
    else:
        with localcontext(_CTX):
            step = Decimal(1).scaleb(-_row(quantity)[2])
        number = _decimal(value)
    steps = _units(number, step)
    return _sign(steps, False) + _digits(steps, step, False, commas=False)


# ---------------------------------------------------------------- dates

_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December")


def _date(value) -> date:
    """A date from a date, a datetime (its own date part) or an ISO date or datetime string."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        try:
            return date.fromisoformat(text)
        except ValueError:
            return datetime.fromisoformat(text).date()
    raise TypeError(f"A date is needed, not {type(value).__name__}.")


def _moment(value) -> datetime:
    """A datetime from a datetime, an ISO string or a date (midnight). No zone means UTC."""
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, date):
        moment = datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        moment = datetime.fromisoformat(value.strip())
    else:
        raise TypeError(f"A time is needed, not {type(value).__name__}.")
    if moment.tzinfo is None or moment.utcoffset() is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def _zone(zone) -> tzinfo:
    """A zone from a tzinfo or an IANA name. Unset or not a real zone is UTC, as users.zone_for."""
    if isinstance(zone, tzinfo):
        return zone
    if zone:
        try:
            return ZoneInfo(str(zone))
        except (KeyError, ValueError, OSError):
            pass
    return timezone.utc


def _short(d: date) -> str:
    return f"{d.day} {_MONTHS[d.month - 1][:3]}"


def day(d, today) -> str:
    """'Tue 10 Nov', and 'Tue 10 Nov 2025' in a year other than today's. Today too."""
    d, today = _date(d), _date(today)
    text = f"{weekday(d)} {_short(d)}"
    return text if d.year == today.year else f"{text} {d.year}"


def on_day(d, today) -> str:
    """A day inside a line or beside a figure on a page: '10 Nov', and '10 Nov 2025' once it is 12 months or more from today. No
    weekday: day() has it."""
    d, today = _date(d), _date(today)
    return f"{_short(d)} {d.year}" if abs(d - today) >= timedelta(days=365) else _short(d)


def day_heading(d, today) -> str:
    """'Today, Tuesday 10 November', 'Yesterday, Monday 9 November', else 'Sunday 8 November'.
    The year goes on when it is not today's year."""
    d, today = _date(d), _date(today)
    text = f"{_DAYS[d.weekday()]} {d.day} {_MONTHS[d.month - 1]}"
    if d.year != today.year:
        text += f" {d.year}"
    if d == today:
        return f"Today, {text}"
    if (today - d).days == 1:
        return f"Yesterday, {text}"
    return text


def days(start, end, today) -> str:
    """A range with "to" and no weekdays: '3 to 9 Nov', '28 Oct to 3 Nov'. Both ends in one other
    year: the year once, '3 to 9 Nov 2025'. Ends in two years each carry their year. One day
    alone: '9 Nov'."""
    start, end, today = _date(start), _date(end), _date(today)
    if start.year != end.year:
        return f"{_short(start)} {start.year} to {_short(end)} {end.year}"
    year = "" if start.year == today.year else f" {start.year}"
    if start == end:
        return _short(start) + year
    first = str(start.day) if start.month == end.month else _short(start)
    return f"{first} to {_short(end)}{year}"


def day_utc(dt, zone, today) -> str:
    """A UTC time as the person's own date, in the day() form. zone: a tzinfo or an IANA name."""
    return day(_moment(dt).astimezone(_zone(zone)).date(), today)


def on_day_utc(dt, zone, today) -> str:
    """A UTC time as the person's own date, in the on_day() form."""
    return on_day(_moment(dt).astimezone(_zone(zone)).date(), today)


def weekday(d) -> str:
    """'Tue'."""
    return _DAYS[_date(d).weekday()][:3]


def weekday_letter(d) -> str:
    """'T'."""
    return _DAYS[_date(d).weekday()][0]
