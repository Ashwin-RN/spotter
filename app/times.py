"""A period said in words, as its first and last day: this month, last week, June, the last 3 months, since 1 June.

Pure: no database, no clock. today is always handed in.

read(text, today) -> Span | None
    What a text says, whole, or None: it is no period, it is still to come, or it could be more than one ("recently").
    A week is Monday to Sunday. "Last week" is the week before this one, and "the last week" the 7 days up to today; months,
    quarters and years go by the same rule. A period not over yet ends today. What is said from now (last week, 2 months ago)
    is counted from today, whichever end of a period it is. What is said without its year is the nearest there is (_nearest).
split(text, today) -> (what is left, Span | None, Span | BEFORE | None)
    A name of show without its period, and what that is set against: "food this month vs last month" is food, this month
    and last month. BEFORE: as long a time, just before it.
ahead(text, today) -> (what is left, date | None)
    A name of show without the day to come that it ends with: "weight in 8 weeks", "weight by 1 March".
sent(span, today) -> (over, on)
    A Span as app.pieces takes a period: over, or the first and last of certain days, the other None.
named(show, over, on, whole, *, today) -> (show, over, on, missed)
    What an assistant sent, each period in it as app.pieces takes one, so that pieces.named reads the rest: a period in
    over, and one that stands in show. A name with a time of its own, which is days it is set against, a day to come or one
    day it is asked of, is a pieces.Timed: what is left of the name, and those days. A call has one period: a name with
    another is a miss that says so. What over sets the period against is for every name, and one with a time of its own keeps
    it (pieces.Timed.shared). whole(text): whether a text is a name as it stands, which always wins ("Glute Bridge March").
asked(show, over, on, find_for, *, today, pounds=False) -> (Ask, missed)
    What an assistant sent as an ask, and what in it could not be read: named, then pieces.named with what named left. The one
    reader of show, for the app and for whoever reads a call again. find_for(on) gives pieces.named's find for the days asked
    about, or for None."""
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, timedelta

from app import pieces, rules

BEFORE = pieces.BEFORE
UNITS = ("day", "week", "month", "quarter", "year")
_UNIT = {**{word: unit for unit in UNITS for word in (unit, unit + "s")}, "d": "day", "w": "week", "wk": "week", "wks": "week",
         "mo": "month", "mos": "month", "mth": "month", "mths": "month", "y": "year", "yr": "year", "yrs": "year"}
_NUMBER = {word: n for n, word in enumerate(
    ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"), 1)} | {
    "a": 1, "an": 1, "a couple of": 2, "couple of": 2, "couple": 2}
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
           "december")
_MONTH = {**{m: n for n, m in enumerate(_MONTHS, 1)}, **{m[:3]: n for n, m in enumerate(_MONTHS, 1)}, "sept": 9}
_DAYS = {day.casefold(): n for n, day in enumerate(rules.WEEKDAYS)}

_N = rf"([0-9]{{1,4}}|{'|'.join(sorted(_NUMBER, key=len, reverse=True))})"
_U = rf"({'|'.join(sorted(_UNIT, key=len, reverse=True))})"
_M = rf"({'|'.join(sorted(_MONTH, key=len, reverse=True))})"
_W = rf"({'|'.join(_DAYS)})"
_Y = r"((?:19|20)[0-9]{2})"
_ALL = re.compile(r"all|ever|lifetime|(?:(?:the|my) )?(?:whole|entire|full) (?:time|record|history)|all (?:the )?time|all there is|"
                  r"since (?:the )?(?:start|beginning)|since i (?:started|began)")
_COUNTED = re.compile(rf"(?:last |past )?{_N} ?{_U}")
_AGO = re.compile(rf"(?:(week|month|quarter|year) )?{_N} ?{_U} ago")
_LEAD = re.compile(r"(?:(?:in|on|over|during|for|from|within|across) )?(?:(the|my) )?")
_SET = re.compile(r",? (?:versus|vs\.?|against|compared? (?:to|with)|compare (?:to|with)|than|by|and) ")
_BEFORE = re.compile(rf"(?:the )?(?:(?:same time|one|time|period|previous (?:one|period|time)|(?:{_N} )?{_U}|as long) )?before"
                     r"(?: (?:it|that|then|this|them))?|(?:the )?previous (?:one|period|time)")
_TIMED = re.compile(rf"[0-9]|\b(?:all|ever|lifetime|time|record|history|today|yesterday|started|began|start|beginning|weekend|"
                    rf"fortnight|date|before|previous|ytd|mtd|{'|'.join((*UNITS, *(u + 's' for u in UNITS), *_MONTH, *_DAYS))})\b")


@dataclass(frozen=True)
class Span:
    """first None: all there is. unit and back: a calendar week, month, quarter or year, and how many before today's.
    moves: so many weeks back from whatever day it is read on, and no day of its own."""
    first: date | None
    last: date
    unit: str | None = None
    back: int = 0
    moves: bool = False


# ---------------------------------------------------------------- the calendar

def _months_on(day: date, n: int) -> date:
    """The same day n months on, or the last day of a shorter month."""
    year, month = divmod(day.year * 12 + day.month - 1 + n, 12)
    for at in range(day.day, 27, -1):
        try:
            return date(year, month + 1, at)
        except ValueError:
            continue
    return date(year, month + 1, min(day.day, 28))


def _start(unit: str, day: date) -> date:
    if unit == "week":
        return day - timedelta(days=day.weekday())
    if unit == "day":
        return day
    return date(day.year, {"month": day.month, "quarter": (day.month - 1) // 3 * 3 + 1, "year": 1}[unit], 1)


def _on(unit: str, day: date, n: int) -> date:
    """n of a unit on from a day."""
    if unit in ("day", "week"):
        return day + timedelta(days=n * (7 if unit == "week" else 1))
    return _months_on(day, n * {"month": 1, "quarter": 3, "year": 12}[unit])


def calendar(unit: str, back: int, today: date) -> Span:
    """This week, month, quarter or year (back 0), or the one so many before it. This one ends today."""
    first = _on(unit, _start(unit, today), -back)
    return Span(first, min(today, _on(unit, first, 1) - timedelta(days=1)), None if unit == "day" else unit, back)


def _counted(n: int, unit: str, today: date) -> Span:
    """The last n of a unit, up to today. One year is the 364 days that 1y is."""
    if unit == "year" and n == 1:
        return Span(today - timedelta(days=363), today, moves=True)
    first = _on(unit, today, -n) + timedelta(days=1)
    return Span(first, today, moves=((today - first).days + 1) % 7 == 0 and unit in ("day", "week"))


# ---------------------------------------------------------------- the reading

def _clean(text: str) -> str:
    return " ".join(text.casefold().replace("_", " ").split()).strip(" ?!.,")


def _number(text: str) -> int:
    return _NUMBER.get(text) or int(text)


def _iso(text: str) -> date | None:
    try:
        return date.fromisoformat(text) if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text, re.ASCII) else None
    except ValueError:
        return None


def _nearest(dated: Callable[[int], date], near: date, ahead: bool = False) -> date | None:
    """A day said without its year, by the day it is in a year: the latest up to near, or with ahead the first after it."""
    for n in range(9):  # a 29 February is at most 8 years off
        try:
            day = dated(near.year + (n if ahead else -n))
        except ValueError:
            continue
        if (day > near) == ahead:
            return day
    return None


def _day(text: str, today: date, near: date, ahead: bool = False) -> date | None:
    """One day: yesterday, a date, June 1st 2026, and by _nearest a weekday, 1 June."""
    if text in ("today", "yesterday"):
        return today - timedelta(days=text == "yesterday")
    if _iso(text):
        return _iso(text)
    weekday = re.fullmatch(rf"(?:last |this )?{_W}", text)
    if weekday:
        back = (near.weekday() - _DAYS[weekday[1]]) % 7
        return near - timedelta(days=back or 7 * text.startswith("last "))
    said = re.fullmatch(rf"([0-9]{{1,2}})(?:st|nd|rd|th)? (?:of )?{_M}(?:,? {_Y})?", text)
    month_first = re.fullmatch(rf"{_M} ([0-9]{{1,2}})(?:st|nd|rd|th)?(?:,? {_Y})?", text)
    if not (said or month_first):
        return None
    number, month, year = (said[1], said[2], said[3]) if said else (month_first[2], month_first[1], month_first[3])

    def dated(year: int) -> date:
        return date(year, _MONTH[month], int(number))
    return dated(int(year)) if year else _nearest(dated, near, ahead)


def _point(text: str, today: date, near: date) -> Span | None:
    """A period with an end of its own, or one day. near: what is said without its year is the latest up to that day."""
    if text in ("this weekend", "last weekend", "weekend"):
        saturday = _start("week", today) + timedelta(days=5)
        if text == "last weekend" or text == "weekend" and saturday > today:
            saturday -= timedelta(days=7)
        return Span(saturday, min(today, saturday + timedelta(days=1)))
    this = re.fullmatch(r"(this|current|last|previous|past) (week|month|quarter|year)", text)
    if this:
        return calendar(this[2], int(this[1] not in ("this", "current")), today)
    if text in ("ytd", "mtd") or re.fullmatch(r"(week|month|quarter|year) to date", text):
        return calendar({"ytd": "year", "mtd": "month"}.get(text) or text.split()[0], 0, today)
    before_last = re.fullmatch(r"(week|month|quarter|year) before last", text)
    if before_last:
        return calendar(before_last[1], 2, today)
    ago = _AGO.fullmatch(text)
    if ago:
        n, unit = _number(ago[2]), _UNIT[ago[3]]
        if ago[1] == "month" and unit == "year":
            return calendar("month", 12 * n, today)
        # "a year ago" is a day as often as a year, and "the week 2 months ago" is any of several.
        return None if (ago[1] or ("month" if unit == "year" else unit)) != unit else calendar(unit, n, today)
    named = re.fullmatch(rf"(?:{_M}|q([1-4]))(?: {_Y})?", text)
    if named:
        unit, n = ("month", _MONTH[named[1]]) if named[1] else ("quarter", int(named[2]) * 3 - 2)
        first = date(int(named[3]), n, 1) if named[3] else _nearest(lambda year: date(year, n, 1), near)
        months = (today.year - first.year) * 12 + _start(unit, today).month - n
        return calendar(unit, months // (3 if unit == "quarter" else 1), today)
    if re.fullmatch(_Y, text):
        return calendar("year", today.year - int(text), today)
    day = _day(text, today, near)
    return Span(day, day) if day else None


def _said(text: str, today: date) -> Span | None:
    if _ALL.fullmatch(text):
        return Span(None, today)
    between = text.startswith("between ")
    ends = None if text.endswith(" to date") else re.fullmatch(
        r"(?:from |between )?(.+?)(?: (?:to|until|till|through|up to|and) |/|\.\.)(.+)", text)
    if ends and (between or " and " not in text):
        last = _point(_LEAD.sub("", ends[2], count=1), today, today)
        if last is None:
            return None
        first = ends[1]
        if re.fullmatch(r"[0-9]{1,2}(?:st|nd|rd|th)?", first):  # 1 to 15 June
            month = re.search(_M, ends[2])
            first = f"{first} {month[1]}" if month else first
        start = _point(_LEAD.sub("", first, count=1), today, last.last)  # June to August: the June before that August
        return Span(start.first, last.last) if start and start.first <= last.last else None
    if text.startswith(("since ", "from ")):
        start = _LEAD.sub("", text.partition(" ")[2], count=1)
        ago = _AGO.fullmatch(start)
        if ago and not ago[1]:  # since 2 months ago: that day
            return Span(_on(_UNIT[ago[3]], today, -_number(ago[2])), today)
        point = _point(start, today, today)
        return Span(point.first, today) if point else None
    lead = _LEAD.match(text)
    text, whose = text[lead.end():], lead[1]
    bare = re.fullmatch(r"(?:(last|past) )?(week|month|quarter|year)", text)
    if bare and (whose or bare[1] != "last"):  # the last month, the past month, a month: up to today
        return _counted(1, bare[2], today)
    if text in ("fortnight", "last fortnight", "past fortnight"):
        return _counted(2, "week", today)
    counted = _COUNTED.fullmatch(text)
    if counted and _number(counted[1]):
        return _counted(_number(counted[1]), _UNIT[counted[2]], today)
    return _point(text, today, today)


def read(text, today: date) -> Span | None:
    if not isinstance(text, str) or len(text) > rules.NAME_MAX:
        return None
    try:
        span = _said(_clean(text), today)
    except (ValueError, OverflowError):  # a year past the calendar's ends
        return None
    if span is None or span.first is not None and not rules.EARLIEST <= span.first <= span.last or span.last > today:
        return None
    return span


# A day to come. "In 8 weeks" is never the last 8: those are "in the last 8 weeks".
_AHEAD = re.compile(rf"(?:in {_N} ?{_U}(?: time)?|{_N} ?{_U} (?:from now|from today|ahead))")
_AHEAD_BY = re.compile(r"(on|by) (?:the )?(end of )?(?:(this|next) )?(.+)")


def _to_come(text: str, today: date) -> date | None:
    counted = _AHEAD.fullmatch(text)
    if counted:
        n, unit = (counted[1], counted[2]) if counted[1] else (counted[3], counted[4])
        return _on(_UNIT[unit], today, _number(n))
    said = _AHEAD_BY.fullmatch(text)
    if not said:
        return None
    if said[2]:  # the end of March, of this month, of next year
        month = re.fullmatch(rf"{_M}(?: {_Y})?", said[4])
        if month and not said[3]:
            def ends(year: int) -> date:
                return _on("month", date(year, _MONTH[month[1]], 1), 1) - timedelta(days=1)
            return ends(int(month[2])) if month[2] else _nearest(ends, today, True)
        unit = _UNIT.get(said[4].removeprefix("the "))
        return _on(unit, _start(unit, today), 1 + (said[3] == "next")) - timedelta(days=1) if unit else None
    if said[3] or said[4] in _DAYS:  # food by Monday is a comparison
        return None
    return _day(said[4], today, today, ahead=said[1] == "by")


def ahead(text: str, today: date) -> tuple[str, date | None]:
    text = _clean(text)
    for at in re.finditer(r" (?=(?:in|on|by|[0-9]+|a|an) )", text):
        try:
            day = _to_come(text[at.end():], today)
        except (ValueError, OverflowError):  # a year past the calendar's end, or no such day
            continue
        if day and day > today:
            return text[:at.start()].rstrip(" ,"), day
    return text, None


# What a text ends with has to say that it is a time: "food by month" has none, nor has "Glute Bridge March", "carry 40 m" or
# "food over 2000".
_NOT_SAID = re.compile(rf"(?:the |a |my )?(?:{'|'.join(_UNIT)}|{'|'.join(_MONTH)}|{'|'.join(_DAYS)}|weekend|all|ever|fortnight)|"
                       rf"(?:(?:on|over|for|within|across) )?{_Y}|[0-9]+ ?(?!w|{_M}$)[a-z]{{1,3}}")
_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_OWN_DAY = re.compile(rf"(?:on )?(?:today|yesterday|{_DATE})")  # pieces reads it, but where it is set against another time
_COMPARE = re.compile(r"compar(?:e|ing) (?:my )?")


def _ending(text: str, today: date, side: bool = False) -> tuple[str, Span | None]:
    """A text without the period it ends with, the longest that reads. side: of a text set against another time, where a day
    of its own is one too: food today vs yesterday."""
    at = [m.start() for m in re.finditer(r"(?<=\s)\S|^\S", text)]
    for n in at:
        said = text[n:]
        if _NOT_SAID.fullmatch(said) and not (n == 0 and re.fullmatch(rf"{_M}|{_Y}", said)):  # June alone is June
            continue
        if _OWN_DAY.fullmatch(said) and not (side and n):
            continue
        span = read(said, today)
        if span is not None:
            return text[:n].strip(" ,"), span
    return text, None


def _one_day(span: Span | None) -> bool:
    return span is not None and span.unit is None and span.first == span.last


def split(text: str, today: date) -> tuple[str, Span | None, "Span | str | None"]:
    text = _clean(text)
    if not _TIMED.search(text) or pieces.BREAK_SAID.search(text):  # a break is found in the record, not on the calendar
        return text, None, None
    asked = _COMPARE.match(text)
    if asked:  # compare food this month with last month
        found = split(re.sub(r" (?:with|to|and) (?!date)", " vs ", text[asked.end():]), today)
        return found if found[2] is not None else (text, None, None)
    for mark in _SET.finditer(text):
        left, right = text[:mark.start()], text[mark.end():]
        bare = _NOT_SAID.fullmatch(right) or _OWN_DAY.fullmatch(right)
        other = None if bare and mark[0].strip(" ,") in ("by", "and") else read(right, today)
        head, span = _ending(left, today, side=True)
        if other is None and _BEFORE.fullmatch(right):
            other = BEFORE
        if other is None:  # food this month vs food last month
            again, other = _ending(right, today, side=True)
            other = other if again == head else None
        if other is None or mark[0].strip(" ,") == "and" and span is None:
            continue
        if span is not None and span.unit and other == BEFORE:
            other = calendar(span.unit, span.back + 1, today)
        if span is None and isinstance(other, Span) and other.unit and other.back:  # food vs last month
            span = calendar(other.unit, 0, today)
        return head, span, other
    return (*_ending(text, today), None)


def sent(span: Span, today: date) -> tuple[str | date | None, tuple[date, date] | None]:
    if span.first is None:
        return "all", None
    days = (span.last - span.first).days + 1
    if span.last != today or days == 1:
        return None, (span.first, span.last)
    if span.moves and days // 7 < 1000:
        return f"{days // 7}w", None
    return span.first, None


ONE_TIME = "A call has one period: ask for this in a call of its own."
# A name with the time that is read in it, as a miss gives it back. Sent in these words, it is read too where a name is not
# looked into for a period, as a link's own is not: "lift:own:41 against 2026-11-01 to 2026-11-30".
_AS_GIVEN = re.compile(rf"(.+) (?:against (?:the time before|({_DATE}) to ({_DATE}))|ahead to ({_DATE}))", re.ASCII)


def _set_against(name: str, other: Span | str) -> pieces.Timed:
    """A name set against other days, or against as long a time before it. All there is is no other time than that one."""
    if other == BEFORE or other.first is None:
        other = BEFORE
    against = other if other == BEFORE else (other.first, other.last)
    return pieces.Timed(pieces.set_against(name, against), name, against=against)


def _as_given(name: str, today: date) -> pieces.Timed | str:
    found = _AS_GIVEN.fullmatch(" ".join(name.casefold().split()).strip(" ?!."))
    if not found:
        return name
    text, first, last, to = found.groups()
    if to:
        return pieces.Timed(name, text, to=_iso(to)) if _iso(to) else name
    other = read(f"{first} to {last}", today) if first else BEFORE
    return replace(_set_against(text, other), words=name) if other else name


def named(show, over, on: tuple[date, date] | None, whole: Callable[[str], bool], *, today: date):
    return _named(show, over, on, whole, today)[:-1]


def _named(show, over, on: tuple[date, date] | None, whole: Callable[[str], bool], today: date):
    """named, and last what over sets every name against, as a pieces.Timed has it, or None."""
    missed: list[dict] = []
    several = isinstance(show, (list, tuple))
    names = list(show) if several else [show]
    held, other = None, None  # the period, and what every name is set against
    if isinstance(over, str) and not _iso(_clean(over)):
        left, held, other = split(over, today)
        if left or held is None:
            held, other = read(over, today), None
        if other is None and _one_day(held) and re.search(_M, _clean(over)):
            held = Span(held.first, today)  # 1 June in over is the first day, as a date is
    given = sent(held, today) if held else (over, None)

    out: list = []
    shown = None  # the period that show says
    for name in names:
        if not isinstance(name, str):
            out.append(name)
            continue
        if len(name) > rules.NAME_MAX or not name.isprintable() or "~" in name or ":" in name:
            out.append(_as_given(name, today))
            continue
        what, day = (name, None) if whole(_clean(name)) else ahead(name, today)
        if day:
            out.append(pieces.Timed(f"{what} ahead to {day}", what, to=day))
            continue
        head, span, against = split(name, today)
        if span is None and against is None and head == _clean(name):
            out.append(_as_given(name, today))
            continue
        if not head and _one_day(span) or head and whole(_clean(name)):  # a day's own page, or a name as it stands
            out.append(name)
            continue
        if _one_day(span) and against is None:
            out.append(pieces.Timed(f"{head} {span.first}", head, on=span.first))
            continue
        if span is not None and shown not in (None, span):
            missed.append({"field": "show", "name": rules.as_sent(name), "nearest": [], "why": ONE_TIME})
            continue
        shown = span or shown
        if head or against:
            out.append(_set_against(head, against) if against else head)
    if shown is not None:
        period = sent(shown, today)
        if (over is not None or on is not None) and period != (given[0], on or given[1]):
            missed.append({"field": "over", "name": rules.as_sent(over if over is not None else "from_date"), "nearest": [],
                           "why": "show names a time of its own, and that one is used."})
            other = None
        given, on = period, None
    if other is not None:
        out = [replace(_set_against(name, other), shared=True) if isinstance(name, str) else name for name in out]
    if shown is not None and not out:  # a time alone: what was done in it
        out, given, on = ["day"], (None, None), (shown.first or rules.EARLIEST, shown.last)
    over, days = given
    return ((out if several or len(out) != 1 else out[0]), over, days if on is None else on, missed,
            _set_against("", other).against if other else None)


def asked(show, over, on: tuple[date, date] | None, find_for: Callable[[tuple[date, date] | None], pieces.Find], *,
          today: date, pounds: bool = False) -> tuple[pieces.Ask, list[dict]]:
    find = find_for(on)
    names, period, days, unread, other = _named(show, over, on, lambda text: bool(pieces.plain(text, find, today)), today)
    ask, missed = pieces.named(names, period, days, find if days == on else find_for(days), today=today, pounds=pounds, against=other)
    return ask, [*unread, *missed]
