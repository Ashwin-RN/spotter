"""What a person says happened, and the numbers of their own (contract figures-phase-3, 3a to 3c): an illness, a trip, a race, a
training block, a change in their days, a score from 0 to 10, and a test they name. app/shapes.py lists the kinds. Nothing here
names one, but by what its row says of it.

log       one event or one number. The same event, first day and words again is a repeat and writes nothing, and so is the same
          number, day, moment and value, unless allow_repeat.
view      a row as every answer gives it. said, sentence: the same in words.
on_days   what a day's log and page show of each day. An event is on each day from its first to its last. With no last day said
          it is on its first day and on today, as nobody knows of the others. One to come is on the day it begins, and is
          counted down to.
CHANGES   what an edit may change of each, how each field is checked, and what moves with it (entries.EDITS).

What is let in goes by what a number is measured in (UNITS), and by the row of an event, never by a list of what is forbidden: a
score that has a row, or a test in a length, a weight, a time or a plain count. A name that finds a thing Spotter keeps is sent
to that thing's own kind. The words of an event are the person's: kept, shown, and read by no rule.

lines     the entries of one number, cut into what may be set side by side: one line a moment, a way of doing it and a sort of
          unit. A day's figure is the average of its entries on one line, and no two lines are ever averaged together.
by_day    the days of the one line a comparison goes by: of the 12 weeks up to the latest entry, the line with the most days,
          then the latest. called names it. Nothing else chooses it, so a sentence and its picture are of one line.
over_time, on_a_day, events   what page_reads says of a number over a period and on a day, and of what happened.

Two names of a test are one when rules.words_key gives one key. The first entry of a name fixes its spelling and its unit. A name
that is only near is never joined: the answer names it."""
import re
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from decimal import Decimal
from difflib import SequenceMatcher
from fractions import Fraction
from typing import NamedTuple
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app import around, chance, day_rules, db, formatting, links, log_shape, metrics, pieces, reading, rules
from app import shape_store, shapes, users
from app.models import User
from app.services import common, weight

EVENT, NUMBER = shapes.EVENT, shapes.NUMBER
KINDS = (EVENT, NUMBER)
MODELS = {shape: shape_store.MODELS[shape] for shape in KINDS}
ROWS = tuple(MODELS.values())
NOUNS = {EVENT: "events", NUMBER: "numbers"}
AHEAD = 366        # days ahead an event may start: a year, either side of a leap day
TEST_MAX = 32      # characters of a test's name
WORDS_MAX = 200    # of the words of an event, and of how a test is done
RECENT = 84        # days up to the latest entry that say which line a comparison goes by: a page's own period
LISTED = 30        # events listed over a period
WROTE_NOTHING = "Nothing was written."
A_NOTE = "A private note can hold it in your own words."

TEST = next(kind for kind in shapes.of(NUMBER) if kind.top is None)
SCORES = {kind.name: kind for kind in shapes.of(NUMBER) if kind.top is not None}
THINGS = {**dict.fromkeys(SCORES, "count_avg"), TEST.name: "goal_target"}  # each as a piece, with how its figure is rounded

_DAY = timedelta(days=1)


# ================================================================ units

class Unit(NamedTuple):
    """sort: what it measures. by: how many it is of the first of its sort. words: how it is said."""
    sort: str
    by: float
    words: tuple[str, ...]


_INCH, _SAID = rules.UNITS["length_unit"]["in"], reading.UNIT_WORDS
UNITS = {
    "cm": Unit("length", 1, ("cm", "centimetre", "centimetres", "centimeter", "centimeters")),
    "mm": Unit("length", 0.1, ("mm", "millimetre", "millimetres", "millimeter", "millimeters")),
    "m": Unit("length", 100, _SAID["distance"]["m"]), "km": Unit("length", 100_000, _SAID["distance"]["km"]),
    "in": Unit("length", _INCH, ("in", "inch", "inches")), "ft": Unit("length", 12 * _INCH, ("ft", "foot", "feet")),
    "mi": Unit("length", 100_000 * formatting.MI, _SAID["distance"]["mi"]),
    "kg": Unit("weight", 1, _SAID["weight"]["kg"]), "lb": Unit("weight", formatting.LB, _SAID["weight"]["lb"]),
    "st": Unit("weight", rules.STONE, _SAID["weight"]["st"]),
    "s": Unit("time", 1, _SAID["time"]["s"]), "min": Unit("time", 60, _SAID["time"]["min"]),
    "h": Unit("time", 3600, _SAID["time"]["h"]),
    "count": Unit("count", 1, ("count", "times", "reps", "rep", "repetitions")),
}
_UNIT_OF = {reading.key(word): unit for unit, row in UNITS.items() for word in row.words}
_OUT_OF = re.compile(r"(?:(?:out )?of|/) ?([0-9]+)")  # of 10, out of 10, /10: a score's
_WITH_IT = re.compile(r"\s*([+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+))\s*([^0-9\s.].*?)\s*", re.DOTALL)  # 7 of 10, 50 kg
SORTS = "a length, a weight, a time or a count"


def _in_unit(value: float, unit: str, kept: str) -> float:
    """A figure of one unit in another of its sort, as an entry keeps it."""
    return value if unit == kept else rules.keep(value * UNITS[unit].by / UNITS[kept].by, 2)


def amount(value, unit: str | None, top: int | None = None) -> str:
    """7 of 10, 52.5 kg, or 14, which is a count."""
    if top is not None:
        return f"{formatting.show(value, THINGS[next(iter(SCORES))])} of {top}"
    text = formatting.show(value, THINGS[TEST.name])
    return text if unit in (None, "count") else f"{text} {unit}"


# ================================================================ a row in words

def _kind(row) -> shapes.Kind | None:
    return shapes.named(row.name, row.shape)


def _label(row) -> str:
    kind = _kind(row)
    return kind.label if kind else row.name.capitalize()


def _figure(row) -> str:
    kind = _kind(row)
    return amount(row.value, row.unit, kind.top if kind else None)


def said(row) -> str:
    """'Ill: flu', 'Energy 7 of 10, before training', 'Grip 52.5 kg, seated'. The person's words as they wrote them."""
    if row.shape == EVENT:
        return ": ".join(filter(None, (_label(row), row.word)))
    return ", ".join(filter(None, (f"{row.word or _label(row)} {_figure(row)}", _moment_words(row.moment), row.method)))


def _moment_words(moment: str | None) -> str:
    return f"{moment} training" if moment else ""


def dates(row, today: date) -> str:
    """'8 to 12 Nov', 'Sun 14 Mar, 79 days to go' or 'from 8 Nov, no last day said'."""
    if row.until is None:
        text = f"from {formatting.days(row.on_date, row.on_date, today)}, {around.NO_LAST}"
    else:
        text = formatting.day(row.on_date, today) if row.until == row.on_date else formatting.days(row.on_date, row.until, today)
    return text + (f", {_count(to_go, 'day')} to go" if (to_go := (row.on_date - today).days) > 0 else "")


def sentence(row, today: date) -> str:
    """A row with its days: 'Ill: flu, 8 to 12 Nov.'"""
    return f"{said(row)}, {dates(row, today) if row.shape == EVENT else formatting.day(row.on_date, today)}."


def _count(n: int, one: str) -> str:
    return f"{formatting.show(n, 'count')} {one if n == 1 else one + 's'}"


def _plain(value: float) -> int | float:
    return int(value) if value == int(value) else value


def view(row) -> dict:
    """One row as every answer gives it, without the columns its shape does not have."""
    own = {"word": row.word or "", "until": row.until and row.until.isoformat()} if row.shape == EVENT else {
        **({"word": row.word} if row.word else {}), "value": _plain(row.value), "unit": row.unit,
        **{name: value for name in ("moment", "method") if (value := getattr(row, name))}}
    return {"id": row.id, "date": row.on_date.isoformat(), "about": row.name, **own, "shown": said(row),
            **({"notes": row.notes} if row.notes else {}), "logged_by": row.logged_by, "zone": row.zone,
            "revision": row.revision, **{at: value.isoformat() if value else None for at, value in (
                ("created_at", row.created_at), ("updated_at", row.updated_at), ("deleted_at", row.deleted_at))}}


def shown_of(row, today: date) -> dict:
    """A row in a day of get_log and on the day page: view, its days in words, and for one to come how many there are to go."""
    to_go = (row.on_date - today).days
    return {**view(row), **({"dates": dates(row, today)} if row.shape == EVENT else {}),
            **({"days_to_go": to_go} if row.shape == EVENT and to_go > 0 else {})}


# ================================================================ what an event is about

def _words(text) -> set[str]:
    """The words of a text as they are compared: no case, no mark, a last s less."""
    return {word.removesuffix("s") for word in re.findall(r"[^\W_]+", str(text).casefold())}


def is_about(row, name) -> bool:
    """Whether a name is what an event is about: its kind by any name it has (shapes.KINDS), or words the person said of it. A
    name of several words is met when each is one of the event's."""
    kind = _kind(row)
    called = (kind.name, kind.label, kind.noun, *kind.finds) if kind else (row.name,)
    asked = _words(name)
    return bool(asked) and asked <= {word for text in (*called, row.word or "") for word in _words(text)}


# ================================================================ the days

def over(s, user_id: int, first: date | None, last: date | None) -> list:
    """The live events that touch a period (shape_store.over)."""
    return shape_store.over(s, user_id, first, last)


def _on(row, day: date, today: date) -> bool:
    """Whether a day shows an event."""
    if row.on_date > today:
        return day == row.on_date
    return day in (row.on_date, today) if row.until is None else row.on_date <= day <= row.until


def on_days(s, user_id: int, first: date, last: date | None, today: date, *, one_today: bool = False) -> dict[str, dict]:
    """{shape: {day: its rows}} from first to last, each day that has any. last: None for all from first on, with what is yet to
    come on the day it begins. one_today: a number dated after today is today's, as every figure counts it, and nothing
    to come is given."""
    events, numbers = {}, {}
    for row in over(s, user_id, first, last):
        ends = row.until or today
        for n in range((min(ends, last or today) - max(row.on_date, first)).days + 1):
            day = max(row.on_date, first) + n * _DAY
            if day <= today and _on(row, day, today):
                events.setdefault(day, []).append(row)
        if row.on_date > today and not one_today and row.on_date >= first:
            events.setdefault(row.on_date, []).append(row)
    for row in shape_store.live(s, user_id, NUMBER, first, None if one_today and last == today else last):
        day = metrics.on_or_before(row.on_date, today) if one_today else row.on_date
        numbers.setdefault(day, []).append(row)
    return {EVENT: events, NUMBER: numbers}


# ================================================================ what is let in

def _refused(s, user, by: str, sentence_: str, fix: str, field: str, *, note: bool = True) -> dict:
    """What Spotter does not keep, said in one sentence. Where the person keeps private notes, that a note can hold it."""
    from app.services import memory  # here: it reads the services that read this module
    offered = [A_NOTE] if note and memory.gate(s, user.id, "save", by) is None else []
    return rules.error("not_kept", " ".join((sentence_, WROTE_NOTHING, *offered)), fix, field=field)


def _not_kept(text: str) -> str | None:
    """The sentence of pieces.NOT_KEPT for the longest words of a text that find a row of it, or None."""
    words, known = re.findall(r"[^\W_]+", text), pieces._not_kept()  # whatever mark stands between two words
    spans = sorted(((a, b) for a in range(len(words)) for b in range(a + 1, len(words) + 1)), key=lambda x: x[0] - x[1])
    found = next((known[key] for a, b in spans if (key := pieces._key(" ".join(words[a:b]))) in known), None)
    return found and pieces.NOT_KEPT[found]


def _kept_as(s, user, name: str) -> tuple[str, str] | None:
    """(what a name finds that Spotter keeps, what to send for it), or None: a measurement, food, a lift, a score."""
    score = _named(name, SCORES.values())
    if score:
        return score.label, f"Send about {score.name}, with value from 0 to {score.top}."
    found = log_shape.resolve_kind(name)
    if found and found[1]:
        return rules.KIND_WORDS[found[1]], f"Log it with kind {found[1]}."
    if found:
        return name, f"Log it with kind {found[0]}."
    kinds = {table: kind for kind, table in log_shape.TABLE_WORDS.items()}
    for thing in pieces._words().meant.get(pieces._key(name), ()):
        thing = pieces.figure_of(thing)
        if thing and thing.daily and thing.edits and thing.edits[0] in kinds:
            return name, f"Log it with kind {kinds[thing.edits[0]]}."
    rows = common.exercises(s, None, user.id)
    only, plain, candidates = rules.find_exercise(name, [row.name for row in rows])
    if only or plain:
        what = next(row.kind for row in rows if row.name == (only or candidates[0]))
        return only or plain, f"Log it with kind {'cardio' if what == 'cardio' else 'lifts'}."
    return None


def _named(word, kinds: Iterable[shapes.Kind]) -> shapes.Kind | None:
    """The kind of these a word names, by its name, its label or another word for it."""
    asked = shapes.key(word) if isinstance(word, str) else None
    return next((kind for kind in kinds if asked in {shapes.key(x) for x in (kind.name, kind.label, *kind.finds)}), None)


def _takes(shape: str) -> str:
    return " ".join(f"{kind.name}: {kind.meaning}." for kind in shapes.of(shape))


def _missing(field: str, what: str, fix: str) -> dict:
    return rules.error("missing_field", f"{field} is missing: {what}.", fix, field=field)


def _wrong(field: str, message: str, fix: str) -> dict:
    return rules.error("invalid_field", message, fix, field=field)


def _text(value, field: str, limit: int = WORDS_MAX) -> tuple[str | None, dict | None]:
    """The person's own words as they wrote them, None for none that can be seen."""
    text, err = rules.text(value, field, limit)
    return (None, {**err, "field": field}) if err else (text if rules.visible(text) else None, None)


# ---------------------------------------------------------------- an event

def _first_day(value, today: date) -> tuple[date | None, dict | None]:
    """A first day: as any entry's, or up to a year ahead."""
    on = rules.to_date(value)
    if on is not None and today < on <= today + AHEAD * _DAY:
        return on, None
    if on is not None and on > today:
        return None, rules.error("date_in_future", f"date {on.isoformat()} is more than 1 year ahead.",
                                 "An event can start up to 1 year after today.")
    return rules.entry_date(value, today, NOUNS[EVENT])


def _last_day(value, first: date, today: date, kind: shapes.Kind | None) -> tuple[date | None, dict | None]:
    """A last day: None for none said, the first day itself for what is over the day it began."""
    one_day = kind is not None and kind.one_day
    if not common.sent(value):
        return (first if one_day else None), None
    word = reading.key(value)
    last = rules.to_date(value) or (None if word in rules.WEEKDAYS else rules.said_date(value, today))
    if last is None:
        return None, rules.error("invalid_date", f"until '{rules.quote(value)}' is not a date.",
                                 "Give the last day as YYYY-MM-DD, or leave until out when none was said.", field="until")
    if one_day and last != first:
        return None, _wrong("until", f"{kind.label} is of one day, {first.isoformat()}, and until is {last.isoformat()}.",
                            "Leave until out, and log each day of it as one of its own.")
    if last < first:
        return None, rules.error("invalid_date", f"until {last.isoformat()} is before its first day, {first.isoformat()}.",
                                 "Check the two days: date is the first, until the last.", field="until")
    if last > max(first, today) + AHEAD * _DAY:
        return None, rules.error("date_in_future", f"until {last.isoformat()} is more than 1 year ahead.",
                                 "Leave until out while the last day is not known.", field="until")
    return last, None


def _event(s, user, data: dict, today: date, by: str) -> tuple[dict | None, dict | None]:
    """(the columns of an event, None), or (None, the refusal)."""
    about, kinds = data.get("about"), shapes.of(EVENT)
    kind = _named(about, kinds)
    if kind is None:
        said_ = " ".join(x for x in (about, data.get("word")) if isinstance(x, str))
        no = _not_kept(said_)
        if no:
            return None, _refused(s, user, by, no, "Do not log it under another name.", "about")
        if not common.sent(about):
            return None, _missing("about", "what kind of thing happened", f"Send details.about. {_takes(EVENT)}")
        names = rules.either([kind.name for kind in kinds])
        return None, _refused(s, user, by, f"'{rules.quote(about)}' is no kind of event Spotter keeps: {names}.",
                              _takes(EVENT), "about")
    word, wrong = _text(data.get("word"), "word")
    on, late = _first_day(data.get("date"), today)
    until, out = _last_day(data.get("until"), on, today, kind) if on else (None, None)
    if errors := [err for err in (wrong, late, out) if err]:
        return None, rules.combine(errors)
    return {"name": kind.name, "word": word or "", "on_date": on, "until": until}, None


# ---------------------------------------------------------------- a number

def _scores() -> str:
    return f"Spotter keeps a score of {rules.either([kind.label.lower() for kind in SCORES.values()])}."


def _taken_apart(value, unit) -> tuple[object, str | None, dict | None]:
    """(the number as sent, its unit in one text, an error): "50 kg" is both, and a unit beside it must say the same. Where the
    two differ, the unit is the one beside it."""
    beside = str(unit).strip() if common.sent(unit) else None
    found = _WITH_IT.fullmatch(value) if isinstance(value, str) else None
    if not found:
        return value, beside, None
    inside = found[2]
    if beside and _unit(beside) != _unit(inside):
        return None, beside, _wrong("unit", f"value '{rules.quote(value)}' and unit '{rules.quote(beside)}' differ.",
                                  "Send the number in value and its unit in unit.")
    return found[1], inside, None


def _unit(text: str) -> str:
    """A unit by its one name, or as it was sent for one that is none of UNITS."""
    return _UNIT_OF.get(reading.key(text), reading.key(text))


def _is_score(raw, unit: str | None) -> bool:
    """Whether a number is out of another, as 7 of 10 is: a score is never over what it is out of, so 120/80 is none."""
    of, number = _OUT_OF.fullmatch(shapes.key(unit)) if unit else None, rules.to_float(raw)
    return bool(of) and number is not None and number <= int(of[1])


def _score(kind: shapes.Kind, value, unit) -> tuple[float | None, dict | None]:
    fix = f"Give {kind.label.lower()} from 0 to {kind.top}, as the person said it."
    raw, sent, err = _taken_apart(value, unit)
    if err:
        return None, err
    of = _OUT_OF.fullmatch(shapes.key(sent)) if sent else None
    if sent and (not of or int(of[1]) != kind.top):
        return None, _wrong("unit", f"{kind.label} is out of {kind.top}, not in '{rules.quote(sent)}'.", fix)
    if not common.sent(raw):
        return None, _missing("value", "the score", fix)
    number = rules.to_float(raw)
    if number is None or not 0 <= number <= kind.top or rules.keep(number, 1) != number:
        return None, _wrong("value", f"value '{rules.quote(raw)}' is not a score from 0 to {kind.top}, with 1 decimal at most.",
                            fix)
    return number, None


def _measured(name: str, value, unit, kept: str | None) -> tuple[float | None, str | None, dict | None]:
    """(the figure as it is kept, its unit, an error) of a test. kept: the unit its name is kept in, None for a new name."""
    raw, sent, err = _taken_apart(value, unit)
    if err:
        return None, None, err
    if sent is None:
        return None, None, _missing("unit", f"what {name} is measured in", f"{name} is kept in {kept}: send unit." if kept else (
            f"Send unit: {', '.join(UNITS)}."))
    one = _unit(sent)
    if kept and UNITS[one].sort != UNITS[kept].sort:
        return None, None, _wrong("unit", f"{name} is kept in {kept}, and {one} does not turn into it. {WROTE_NOTHING}",
                                  f"Send it in {kept}, or give it a name of its own.")
    if not common.sent(raw):
        return None, None, _missing("value", f"the figure of {name}", "Send the number in value.")
    number, err = rules.number(raw, float, "value")
    if err:
        return None, None, {**err, "field": "value"}
    into = kept or one
    held = _in_unit(number, one, into)
    whole = rules.to_float(raw)
    if abs(held) > 1_000_000 or (held < 0 and UNITS[into].sort != "length") or (into == "count" and whole != int(whole)):
        return None, None, _wrong("value", f"value {rules.as_sent(raw)} is no figure of a test in {into}.",
                                  "A weight, a time and a count are 0 or more, a count is whole, and none is over 1,000,000.")
    if whole and not formatting.shown_number(held, THINGS[TEST.name]):
        return None, None, _wrong("value", f"{rules.as_sent(raw)} {one} is too little to keep in {into}.", (
            f"{name} is kept in {into}." if kept else "Send it in a smaller unit."))
    return held, into, None


def _names(s, user_id: int, apart: int | None = None) -> dict[str, tuple[str, str]]:
    """{the key of each test: (its name, its unit)}, both as the first of its live entries has them. apart: an entry that is
    left out."""
    row = MODELS[NUMBER]
    firsts = select(func.min(row.id)).where(row.user_id == user_id, row.name == TEST.name, row.deleted_at.is_(None),
                                            *([row.id != apart] if apart else [])).group_by(row.word)
    out: dict[str, tuple[str, str]] = {}
    for word, unit in s.execute(select(row.word, row.unit).where(row.id.in_(firsts)).order_by(row.id)):
        out.setdefault(rules.words_key(word), (word, unit))
    return out


def _near(name: str, held: Iterable[str]) -> str | None:
    """A name that is near this one and is not it: one has all the words of the other, or they are spelled nearly alike."""
    def words(text: str) -> set[str]:
        return {rules.words_key(word) for word in re.split(r"[\s_/-]+", text) if word}
    mine, key = words(name), rules.words_key(name)
    alike = {other: SequenceMatcher(None, key, rules.words_key(other)).ratio() for other in held}
    near = [other for other, ratio in alike.items() if rules.words_key(other) != key and (
        ratio >= pieces.NEAR_CUTOFF or mine <= words(other) or words(other) <= mine)]
    return max(near, key=alike.get, default=None)


def _name_let_in(s, user, name: str, by: str, field: str) -> dict | None:
    """The refusal of a test's name, or None: one Spotter does not keep, or one it keeps as something else."""
    if no := _not_kept(name):
        return _refused(s, user, by, no, "Do not log it under another name.", field)
    if kept := _kept_as(s, user, name):
        return _refused(s, user, by, f"{kept[0][:1].upper()}{kept[0][1:]} is kept as itself, and not as a test.", kept[1], field,
                        note=False)
    if len(name) > TEST_MAX:
        return _wrong(field, f"{field} is {len(name)} characters. A test's name has at most {TEST_MAX}.", "Give it a shorter name.")
    return None


def _number(s, user, data: dict, today: date, by: str) -> tuple[dict | None, dict | None]:
    """(the columns of a number, None), or (None, the refusal). A name that is in about, and is no kind, is a test's."""
    about, kinds = data.get("about"), shapes.of(NUMBER)
    kind = _named(about, kinds)
    word, wrong = _text(data.get("word"), "word")
    if wrong:
        return None, wrong
    if kind is None or kind is TEST:
        stray = " ".join(str(about).split()) if kind is None and common.sent(about) else None
        name = word and " ".join(word.split()) or stray
        for text in filter(None, (stray, name)):
            if refused := _name_let_in(s, user, text, by, "word" if text == word else "about"):
                return None, refused
        raw, sent, _ = _taken_apart(data.get("value"), data.get("unit"))
        if _is_score(raw, sent) or stray and not sent:
            return None, _refused(s, user, by, _scores(), _takes(NUMBER), "about")
        if sent and _unit(sent) not in UNITS:
            return None, _refused(s, user, by, f"Spotter keeps a test measured in {SORTS}. {rules.quote(sent)} is none of these.",
                                  f"Do not send it as a count or in another unit. A test's units: {', '.join(UNITS)}.", "unit")
        if name is None:
            return None, _missing("word", "the name of the test", "Send details.word, such as grip.") if kind else _missing(
                "about", "what the number is of", f"Send details.about. {_takes(NUMBER)}")
        if stray and word:
            return None, _wrong("about", f"about '{rules.quote(about)}' is no kind of number.", _takes(NUMBER))
        kind, word = TEST, name
        word, kept = _names(s, user.id).get(rules.words_key(name), (name, None))
        value, unit, figure = _measured(word, data.get("value"), data.get("unit"), kept)
    else:
        word_wrong = _own_only(word, "word", kind)
        (value, figure), unit = _score(kind, data.get("value"), data.get("unit")), None
        figure = rules.combine([err for err in (figure, word_wrong) if err])
        word = None
    method, bad = _text(data.get("method"), "method")
    bad = bad or (_own_only(method, "method", kind) if kind is not TEST else None)
    moment, when = _moment(data.get("moment"))
    on, late = rules.entry_date(data.get("date"), today, NOUNS[NUMBER])
    if errors := [err for err in (figure, bad, when, late) if err]:
        return None, rules.combine(errors)
    return {"name": kind.name, "word": word, "on_date": on, "value": value, "unit": unit, "moment": moment, "method": method}, None


def _own_only(sent, field: str, kind: shapes.Kind) -> dict | None:
    """The refusal of a field that only a test has."""
    return _wrong(field, f"{field} is of a test, and {kind.label.lower()} is a score.", "Send what else was said in notes.") if (
        sent) else None


def _moment(value) -> tuple[str | None, dict | None]:
    if not common.sent(value):
        return None, None
    word = shapes.key(value).removesuffix(" training").removesuffix(" workout") if isinstance(value, str) else None
    if word in shapes.MOMENTS:
        return word, None
    return None, _wrong("moment", f"moment '{rules.quote(value)}' is not before, during or after training.",
                        "Send before, during or after, or leave it out.")


# ================================================================ logging one

_READ_AS = {EVENT: _event, NUMBER: _number}


def _repeats(row, was) -> bool:
    """Whether a row says what another of its day does: the same thing in the same words, and of a number the same moment and
    the same figure, whatever unit of its sort each is kept in."""
    if row.name != was.name or rules.words_key(row.word or "") != rules.words_key(was.word or ""):
        return False
    return row.shape == EVENT or row.moment == was.moment and (row.value == was.value if row.unit == was.unit else (
        UNITS[row.unit].sort == UNITS[was.unit].sort and _in_unit(was.value, was.unit, row.unit) == row.value))


def key(row) -> str:
    """The key of what a row says, as every entry has one (Own.key). Whether it is a repeat is _repeats' to say."""
    word = rules.words_key(row.word or "")
    return common.dedupe_key(row.shape, row.name, word, row.on_date, *(
        () if row.shape == EVENT else (row.moment, row.value, row.unit)))


def log(user_id: int, shape: str, data: dict | None, by: str) -> dict:
    """Returns {kind, id, duplicate, entry, summary, links[, note]} or {error, message, fix}. data: the fields of the shape
    (log_shape.SHAPE_DETAILS), with date, notes and allow_repeat."""
    data, err = common.check_data(data)
    err = err or common.check_by(by)
    if err:
        return err
    with db.session_scope() as s:
        user = common.lock_user(s, user_id)
        if user is None:
            return common.no_account()
        limited = common.check_write_limit(s, user.id)
        return limited or _record(s, user, shape, data, by)


def _record(s, user: User, shape: str, data: dict, by: str) -> dict:
    if not weight._allowed(s, user, by):
        return weight._refused()
    if not isinstance(users.zone_for(user.time_zone), ZoneInfo):
        return rules.error("time_zone_not_set", "A local time zone is needed.", "Set it with update_settings.")
    today = users.today_for(user)
    held, refused = _READ_AS[shape](s, user, data, today, by)
    notes, long = common.entry_notes(data)
    if refused or long:
        return refused if refused and not long else rules.combine([
            *(refused.get("errors", [refused]) if refused else ()), long])
    model, now = MODELS[shape], db.utcnow()
    names = _names(s, user.id) if held["name"] == TEST.name else {}
    near = _near(held["word"], [name for name, _ in names.values()]) if names and rules.words_key(held["word"]) not in names else None
    row = model(user_id=user.id, shape=shape, notes=notes, logged_by=by, zone=user.time_zone, created_at=now, updated_at=now, **held)
    row.dedupe_key = key(row)
    was = None if shape == NUMBER and data.get("allow_repeat") is True else next(
        (one for one in shape_store.live(s, user.id, shape, row.on_date, row.on_date) if _repeats(row, one)), None)
    if was is None:
        s.add(row)
        s.flush()
        told, note = "", f"'{near}' is a test of its own. If the two are one, edit_entry with word renames an entry." if near else None
    else:
        left = [name for name in ("until", "method") if getattr(row, name) not in (None, getattr(was, name))]
        told = f" Its {' and '.join(left)} was not changed: edit_entry does that." if left else ""
        told += common.note_left_out([(was.dedupe_key, notes)], [(was.dedupe_key, was.notes)])
        note = "It was there already, so nothing was written." + (
            " Send allow_repeat true when the person says that it was a second one." if shape == NUMBER else "")
        row = was
    return {"kind": shape, "id": row.id, "duplicate": was is not None, "entry": view(row),
            "summary": f"{'Already logged: ' if was is not None else ''}{sentence(row, today)}{told}",
            "links": {"day": links.page("day", date=row.on_date)}, **({"note": note} if note else {})}


# ================================================================ changing one

class Changes(NamedTuple):
    """What entries.py's one edit asks of a shape. fields: what may change. checks: {field: (Edit, value) -> (new, error)}, for
    those whose check is not every entry's. beside, check, settle: entries.Own's."""
    fields: tuple[str, ...]
    checks: dict[str, Callable]
    beside: tuple[tuple[str, str], ...]
    check: Callable
    settle: Callable


def _new_first(e, value) -> tuple:
    if rules.to_date(value) == e.row.on_date:
        return e.row.on_date, None
    return _first_day(value, e.today) if common.sent(value) else rules.changed_date(value, e.today, NOUNS[EVENT])


def _new_last(e, value) -> tuple:
    first = rules.to_date(e.sent.get("date")) or e.row.on_date
    return _last_day(value, first, e.today, _kind(e.row))


def _days_fit(e) -> dict | None:
    """An event's last day is not before its first. One that is over the day it began has it for its last."""
    kind, first = _kind(e.row), e.new.get("date", e.row.on_date)
    last = e.new.get("until", e.row.until)
    if last is None or kind is not None and kind.one_day or last >= first:
        return None
    return rules.error("invalid_date", f"Its last day, {last.isoformat()}, is before {first.isoformat()}.",
                       "Send date and until together.", field="date")


def _days_settled(e) -> None:
    kind = _kind(e.row)
    if kind is not None and kind.one_day:
        e.row.until = e.row.on_date


def _new_name(e, value) -> tuple:
    if e.row.name != TEST.name:
        return None, _own_only(value, "word", _kind(e.row) or TEST)
    text, err = _text(value, "word")
    if err or text is None:
        return None, err or _missing("word", "the name of the test", "Send word, such as grip.")
    text = " ".join(text.split())
    if text != e.row.word and (refused := _name_let_in(e.s, e.user, text, e.by, "word")):
        return None, refused
    if rules.words_key(text) == rules.words_key(e.row.word):
        return text, None
    return _names(e.s, e.user.id, e.row.id).get(rules.words_key(text), (text, None))[0], None


def _new_value(e, value) -> tuple:
    kind, unit = _kind(e.row), e.sent.get("unit")
    if kind is not None and kind.top is not None:
        return _score(kind, value, unit)
    raw, sent, _ = _taken_apart(value, unit)
    if sent and _unit(sent) not in UNITS:
        return None, _wrong("unit", f"{rules.quote(sent)} is not {SORTS}.", f"Units: {', '.join(UNITS)}.")
    held, _, err = _measured(e.row.word, value, unit if sent else e.row.unit, e.row.unit)
    return held, err


def _new_method(e, value) -> tuple:
    text, err = _text(value, "method")
    return text, err or (_own_only(text, "method", _kind(e.row) or TEST) if e.row.name != TEST.name else None)


def _kept_in(e) -> str | None:
    """The unit the entries under a test's new name are kept in, or None when the name stays or is new."""
    if "word" not in e.changed:
        return None
    return _names(e.s, e.user.id, e.row.id).get(rules.words_key(e.new["word"]), (None, None))[1]


def _there(e) -> tuple[float | None, str | None, dict | None]:
    """(the figure, its unit, an error) of a number under its new name, by the one check of a figure (_measured)."""
    unit = _kept_in(e)
    return _measured(e.new["word"], e.new.get("value", e.row.value), e.row.unit, unit) if unit else (None, None, None)


def _units_fit(e) -> dict | None:
    _, _, wrong = _there(e)
    return wrong and {**wrong, "field": "word", "fix": "Give this one a name of its own."}


def _unit_settled(e) -> None:
    value, unit, _ = _there(e)
    if unit and unit != e.row.unit:
        e.row.value, e.row.unit = value, unit
        e.ends = f"It is {_figure(e.row)} there."


CHANGES = {
    EVENT: Changes(("date", "word", "until", "notes"), {
        "date": _new_first, "until": _new_last, "word": lambda e, value: _text_or_blank(value)}, (), _days_fit, _days_settled),
    NUMBER: Changes(("date", "word", "value", "moment", "method", "notes"), {
        "word": _new_name, "value": _new_value, "moment": lambda e, value: _moment(value), "method": _new_method}, (("unit", "value"),),
        _units_fit, _unit_settled)}


def _text_or_blank(value) -> tuple:
    text, err = _text(value, "word")
    return (None, err) if err else (text or "", None)


def shown_field(field: str, value, row, today: date) -> str:
    """One stored value in an edit's summary."""
    if isinstance(value, date):
        return formatting.day(value, today)
    return _figure(row) if field == "value" and value == row.value else amount(value, row.unit, (
        _kind(row) or TEST).top) if field == "value" else f"'{rules.quote(value)}'"


# ================================================================ a number of their own, over time

class Line(NamedTuple):
    """The entries of one number that may be set side by side. days: {day: its figure, the average of the day's entries}, by day,
    in unit. rows: {day: the entries}."""
    moment: str | None
    method: str | None
    unit: str | None
    days: dict[date, Decimal]
    rows: dict[date, list]


def _once(s, user, today: date, key_: tuple, read: Callable):
    """What is read once for an answer, and nobody can change (fields.kept)."""
    from app.services import fields  # here: its areas load what is read from this module
    return fields.kept(s, user, today, ("happened", *key_), read)


def _word_of(s, user, which: str) -> str | None:
    """The name of the test a link names by the id of one of its entries, one taken out since too. None for no entry of theirs."""
    row = MODELS[NUMBER]
    return s.scalar(select(row.word).where(row.id == int(which), row.user_id == user.id, row.name == TEST.name)) if which else None


def entries(s, user, name: str, today: date) -> list:
    """The live entries of a score, or of the test a link names (test:41), in the order they were logged: rows of columns, which
    said and view take as they take an entry."""
    (thing, _, which), table = name.partition(":"), shape_store.facts

    def read() -> list:
        wanted = rules.words_key(_word_of(s, user, which) or "") if which else ""
        return [row for row in s.execute(select(table).where(
            table.c.user_id == user.id, table.c.shape == NUMBER, table.c.name == thing, table.c.deleted_at.is_(None)).order_by(
            table.c.id)) if rules.words_key(row.word or "") == wanted]
    return _once(s, user, today, ("of", name), read)


def lines(s, user, name: str, today: date) -> tuple[Line, ...]:
    """Its lines, the one that began first at the head."""
    return _once(s, user, today, ("lines", name), lambda: _cut(s, user, name, today))


def _cut(s, user, name: str, today: date) -> list[Line]:
    return _lines_of(entries(s, user, name, today), today)


def _lines_of(some: Iterable, today: date) -> list[Line]:
    held: dict[tuple, list] = {}
    for row in some:
        sort = UNITS[row.unit].sort if row.unit in UNITS else row.unit
        held.setdefault((row.moment, rules.words_key(row.method or ""), sort), []).append(row)
    out = []
    for (moment, _, _), rows in held.items():
        unit, days = rows[0].unit, {}
        for row in sorted(rows, key=lambda row: (row.on_date, row.id)):
            days.setdefault(metrics.on_or_before(row.on_date, today), []).append(row)
        figures = {day: _average([Decimal(str(_in_unit(row.value, row.unit, unit) if unit else row.value)) for row in some])
                   for day, some in days.items()}
        out.append(Line(moment, rows[0].method, unit, figures, days))
    return sorted(out, key=lambda line: min(line.days))


def _average(values: list[Decimal]) -> Decimal:
    return sum(values) / len(values)


def _one_line(held: Iterable[Line]) -> Line | None:
    """The line a comparison goes by."""
    if not held:
        return None
    since = max(max(line.days) for line in held) - RECENT * _DAY
    return max(held, key=lambda line: (sum(day > since for day in line.days), max(line.days)))


def by_day(s, user, name: str, first: date | None, last: date, *, today: date) -> dict[date, Decimal]:
    line = _one_line(lines(s, user, name, today))
    return {day: value for day, value in line.days.items() if (first is None or day >= first) and day <= last} if line else {}


def every_number(s, user, today: date) -> list[tuple[str, str, Line]]:
    """(its link name, its name, the line a comparison goes by) of each number of their own, by 1 read, in the order they came."""
    table, held = shape_store.facts, {}
    for row in s.execute(select(table).where(table.c.user_id == user.id, table.c.shape == NUMBER, table.c.deleted_at.is_(None)).order_by(table.c.id)):
        held.setdefault((row.name, rules.words_key(row.word or "")), []).append(row)
    return [(name if name in SCORES else f"{name}:{rows[0].id}", SCORES[name].label if name in SCORES else rows[0].word, _one_line(_lines_of(rows, today)))
            for (name, _), rows in held.items()]


def _title(s, user, name: str, today: date) -> str:
    thing, _, which = name.partition(":")
    if thing in SCORES:
        return SCORES[thing].label
    held = entries(s, user, name, today)
    return held[0].word if held else _word_of(s, user, which) or "A test of your own"


def _of_line(title: str, line: Line, every: Iterable[Line], unit: str = "") -> str:
    """The name of a line among all there are: "Energy before training", "Grip in kg, seated". What nobody said of it is named
    where another line has it."""
    head = " ".join(filter(None, (title, _moment_words(line.moment), unit)))
    how = [line.method] if line.method else ["no way of doing it said"] if any(x.method for x in every) else []
    when = ["no moment said"] if line.moment is None and any(x.moment for x in every) else []
    return ", ".join([head, *when, *how])


def called(s, user, name: str, today: date) -> str:
    """A number's name in a comparison: with the line that it goes by, and a test's with its unit, as its figures go without."""
    held, title = lines(s, user, name, today), _title(s, user, name, today)
    line = _one_line(held)
    return _of_line(title, line, held, f"in {line.unit}" if line.unit not in (None, "count") else "") if line else title


def named(s, user_id: int, word: str) -> list[str]:
    """The link name of the test a word names, by the id of its first live entry, or none."""
    row, asked = MODELS[NUMBER], rules.words_key(word)
    found = s.execute(select(func.min(row.id), row.word).where(
        row.user_id == user_id, row.name == TEST.name, row.deleted_at.is_(None)).group_by(row.word))
    ids = [at for at, name in found if asked and rules.words_key(name) == asked]
    return [f"{TEST.name}:{min(ids)}"] if ids else []


# ================================================================ what page_reads says. m: its _Moment

NO_CLAIM = "Spotter has no least change that matters for a test, so it is shown and nothing is claimed of it."


def _read(name: str, title: str, says: Iterable[str], *, series=None, entries_=None, state: str = "ready") -> pieces.Read:
    thing, _, which = name.partition(":")
    return pieces.Read(pieces.piece(thing), which or None, tuple(filter(None, says)), series, None, tuple(entries_) if entries_ else None,
                       state, title)


def over_time(m, name: str) -> pieces.Read:
    """A number over the period: each of its lines by itself, in words and in the picture."""
    held, title = lines(m.s, m.user, name, m.today), _title(m.s, m.user, name, m.today)
    if not held:
        return _read(name, title, (pieces.piece(name.partition(":")[0]).empty,), state="empty")
    top = getattr(SCORES.get(name), "top", None)
    apart = len({(x.method or "").casefold() for x in held}) > 1
    whole = {day for line in held for day in line.days if m.start <= day <= m.last}
    if not whole:
        before = max(((day, line) for line in held for day in line.days if day < m.start), default=None, key=lambda x: x[0])
        return _read(name, title, (f"{title}: none {m.within}." + (
            f" The last was {amount(before[1].days[before[0]], before[1].unit, top)} on {m.on(before[0])}." if before else ""),))
    says, series = [], []
    for line in held:
        days = {day: value for day, value in line.days.items() if m.start <= day <= m.last}
        if not days:
            continue
        head = _of_line(title, line, held)
        says += _line_words(m, head, line, days, top)

        def point(value, line=line):
            return m.plotted(Fraction(value), THINGS[name.partition(":")[0]]), amount(float(value), line.unit, top)
        label = head.removeprefix(title).strip(" ,") if len(held) > 1 else ""
        series.append((label, m.marks(name, days, point, total=False, whole=whole,
                                      breaks=day_rules.breaks(day for day in line.days if day <= m.last))))
    if apart:
        says.append(f"{title} is one line for each way of doing it, and the lines are not set against each other.")
    return _read(name, title, (*says, NO_CLAIM if top is None else ""), series=tuple(series))


def _line_words(m, head: str, line: Line, days: dict[date, Decimal], top: int | None) -> list[str]:
    """A line in the period. A score is averaged from 5 days on. A test never is: its first and its latest are said."""
    def figure(value) -> str:
        return amount(float(value), line.unit, top)
    on = sorted(days)
    first, last = days[on[0]], days[on[-1]]
    if len(on) == 1:
        return [f"{head}: {figure(first)} on {m.on(on[0])}, the one day with a figure {m.within}."]
    apart = m.apart(last, first, THINGS[TEST.name if top is None else next(iter(SCORES))])
    ends = (f"{figure(first)} on {m.on(on[0])} and {figure(last)} on {m.on(on[-1])}: "
            + (f"{'up' if apart > 0 else 'down'} {amount(abs(apart), line.unit)}" if apart else "no change"))
    if top is None:
        return [f"{head}: {ends}, over {_count(len(on), 'day')} with a figure."]
    if len(on) < chance.SHOWN:
        return [f"{head}: {_count(len(on), 'day')} with a figure, {m.dates}, too few for an average. {ends[:1].upper()}{ends[1:]}."]
    return [f"{head}: {figure(_average(list(days.values())))} on average, over {_count(len(on), 'day')} with a figure, {m.dates}.",
            f"It was {ends}."]


def on_a_day(m, name: str, on: date) -> tuple[tuple[str, ...] | None, list[dict]]:
    """(its sentences, its entries) of one day, as page_reads' own of a day: None and none when it has none. The day's figure is
    said where it is an average of several."""
    from app.services import page_reads
    title, top = _title(m.s, m.user, name, m.today), getattr(SCORES.get(name), "top", None)
    says, held, every = [], [], lines(m.s, m.user, name, m.today)
    for line in every:
        rows = line.rows.get(on, ())
        held += [page_reads._entry(said(row), NUMBER, view(row)) for row in rows]
        if len(rows) > 1:
            says.append(f"{_of_line(title, line, every)}: {amount(float(line.days[on]), line.unit, top)}"
                        f", the average of {formatting.show(len(rows), 'count')}.")
    return (tuple(says) if held else None), held


def events(m, on: date | None) -> pieces.Read:
    """What happened, over the period or on one day, the latest first, then what is to come."""
    from app.services import page_reads, spells
    called_, today = "Events", m.today

    def times(rows) -> int:
        """How many times something happened: an event that is there twice is one time of it (around.times)."""
        return len(around.times(map(spells.event, rows)))

    def entry(row) -> dict:
        return page_reads._entry(sentence(row, today).removesuffix("."), EVENT, view(row))
    if on is not None:
        rows = [row for row in over(m.s, m.user.id, on, on) if _on(row, on, today)]
        return _read(f"events:{on.isoformat()}", called_, () if rows else (f"Nothing said of {formatting.day(on, today)}.",),
                     entries_=map(entry, rows))
    every = over(m.s, m.user.id, None, None)
    if not every:
        return _read("events", called_, (pieces.piece("events").empty,), state="empty")
    held = [row for row in every if row.on_date <= min(m.last, today) and (row.until is None or row.until >= m.start)]
    ahead = [row for row in every if row.on_date > today] if m.last == today else []
    says = [f"{called_}: {formatting.show(times(held), 'count') if held else 'none'} {m.within}"
            + (f", and {formatting.show(times(ahead), 'count')} to come" if ahead else "") + "."]
    if len(held) > LISTED:
        says.append(f"The latest {LISTED} are listed.")
    return _read("events", called_, says, entries_=[*map(entry, ahead), *map(entry, held[::-1][:LISTED])])


# ================================================================ get_data's rows

def load_events(s, user, first: date | None, last: date | None, today: date | None = None) -> Iterable[dict]:
    """fields.Area's loader of the events that touch a range: one that is to come is in none, and is there with no range. A row
    counts on its own first day, and never on today for want of it."""
    return _once(s, user, today or users.today_for(user), ("events", first, last), lambda: [
        {"date": row.on_date, "id": row.id, "about": row.name, "word": row.word or None, "until": row.until,
         "as_dated": True} for row in over(s, user.id, first, last)])


def load_numbers(s, user, first: date | None, last: date | None, today: date | None = None) -> Iterable[dict]:
    today = today or users.today_for(user)
    ends = last if last is not None and last < today else None  # one dated after today is today's
    return _once(s, user, today, ("numbers", first, last), lambda: [
        {"date": row.on_date, "id": row.id, "about": row.name, "word": row.word, "value": row.value, "unit": row.unit,
         "moment": row.moment, "method": row.method} for row in shape_store.live(s, user.id, NUMBER, first, ends)])
