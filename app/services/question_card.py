"""The card of an answer to a question: the figures it draws (get_figures).

It reads what the answer's own link reads (page_reads.shown), so the card, the page behind the link and the answer's words are
one set of figures. Nothing is worked out here but how a line is cut and how high it stands, and that by the page's own rules:

- A line stops where its record breaks off, at the mark of no figure the page's line has there, and says for how long.
- What the answer left out, since the person never wants it brought up, is not drawn either.
- A graph is never less high than a few times the least change that matters (charts._line), so a small wobble stays small.

of(user_id, out)
    out: the finished answer of get_figures.
    Returns None when there is nothing to draw, or the figures cannot be read: the words go out as they are. Else
    {title, lead, view, ask, parts}

    ask: {show, over}, what the card sends get_figures again to go further back or to add a thing. show is empty when the answer
    is of certain days or of a question's own, which no period changes.

    part: {id, show, kind, name, says}, and by its kind. show: the name get_figures has for it, or for what a goal is about
        line    lines  [{show, name, note, says, of, by, latest, adds, points [[day, number, words, when]], breaks [{after, says}], low, high, plans}]
                       note, says: the first the answer says of it, and the rest. of: what the figures are, when the name does not
                       say it, such as an estimated max. by, latest: for a line of each week's average, what its points are, and
                       [words, day] of the latest figure itself, which stands large; None for any other. adds: its figures add up
                       over a day, as food's do, and are drawn as bars from 0. when: a mark's day, or its days. after: the place of the last figure before a break.
                       plans: a goal's way, [{label, points}]. number None: a mark with no figure
        body    muscles {name: [its words, its shade]}, the answer's first one first, shades [[shade, words]]: 0 for none, then 1 to 3
        bars    rows   [{name, number, words}]
        list    rows   [text], the latest first
        words          its sentences alone
"""

import functools
import itertools
import logging
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace

from app import calllog, charts, day_rules, db, formatting, metrics, pieces, users
from app.models import User
from app.services import memory, page_reads, subjects

log_ = logging.getLogger("spotter.cards")

KINDS = {"strips": "line", "figure": "body", "bars": "bars", "entries": "list", None: "words"}  # by a Drawing's picture
WEIGHED_DAYS = metrics.TWELVE_WEEKS_DAYS  # up to so many days, a weight's line is the weigh-ins themselves. Over more, a week's average
WEEKLY = "Average of each week"
LISTED = 5  # the entries a card lists: the rest are behind the link


def of(user_id: int, out: dict) -> dict | None:
    """See the module notes. It never raises."""
    try:
        view = (out.get("links") or {}).get("view", "")
        with db.new_session() as s:
            user = s.get(User, user_id)
            if user is None or "?" not in view:
                return None
            today = users.today_for(user)
            unsaid = _left_out(memory.unsaid(s, user_id, today), out)
        ask = pieces.read_link(view.partition("?")[2], today)
        held = page_reads.shown(user_id, ask) if ask else None
        if held is None or isinstance(held, dict):
            return None
        weight = any(read.piece.name == "weight" for drawing in held.drawings for read in drawing.data)
        weighed = _weighed(user_id, ask, today) if weight else None
        parts = [part for drawing in held.drawings if (part := _part(drawing, held, unsaid, weighed))]
        if all(part["kind"] == "words" for part in parts):
            return None  # one sentence is the whole answer, and the chat has said it
        return {"title": held.title, "lead": subjects.without(held.lead, unsaid), "view": view, "ask": _again(ask), "parts": parts}
    except Exception as error:  # noqa: BLE001 - no answer fails for its card
        log_.error("A question's card could not be worked out: %s.", calllog.crash_text(error))
        return None


def _again(ask) -> dict:
    """What gives this card once more over another time."""
    wants = [want for want in ask.wants if not want.out]
    moves = ask.on is None and not ask.questions and len(wants) == len(ask.wants) and any(
        want.name != pieces.ONE_DAY and want.day is None and not pieces._own_time(want) for want in wants)
    over = pieces.period(ask)
    return {"show": [pieces.link_name(want) for want in wants] if moves else [], "over": over if isinstance(over, str) else None}


def _left_out(unsaid, out: dict) -> frozenset[str]:
    """Of the figures the person never wants brought up, those the answer left out. It gives one they asked for by name, and what
    it gives is drawn."""
    said = " ".join([out.get("summary", ""), *(text for row in out.get("results") or () for text in row["says"])])
    return frozenset(name for name in unsaid if not subjects.quiet(said, {name}))


def _weighed(user_id: int, ask, today: date) -> dict | None:
    """A weight's line: {points, by, latest}, None with no weigh-in in the period. A stand-in, until the services give the same
    from one function: the read's own line is still of 7-day averages, and so is its sentence, which _lines leaves out for it."""
    with db.new_session() as s:
        m = page_reads._Moment(s, s.get(User, user_id), ask, today)
        own = [(day, kg) for day, kg in m.weighed if day >= m.start]
        if not own:
            return None

        def point(day, kg, quantity):
            return day, m.plotted(kg, quantity), m.number(kg, quantity)
        weekly = m.days > WEIGHED_DAYS
        points = [point(first, sum(some) / len(some), "bodyweight_derived") for first, last in m._spans("week", 1)
                  if (some := [kg for day, kg in own if first <= day <= last])] if weekly else [
            point(day, kg, "weigh_in") for day, kg in dict(own).items()]
        day, kg = own[-1]
        return {"points": page_reads._one_line(points, day_rules.breaks(day for day, _ in m.weighed)), "by": WEEKLY if weekly else None,
                "latest": [m.number(kg, "weigh_in"), formatting.day(day, today)] if weekly else None}


def _part(drawing, held, unsaid, weighed) -> dict | None:
    reads = [read for read in drawing.data if not subjects.quiet(read.said, unsaid)]
    if not reads:
        return None
    lines = _lines(reads, held, unsaid, weighed) if drawing.picture == "strips" else []
    of_all = () if lines else (x for read in reads for x in read.says)  # what is said of one line goes with it
    says = _said((*drawing.says, *of_all), unsaid)
    part = {"id": drawing.id, "show": _about(reads[0]), "kind": KINDS[drawing.picture], "name": reads[0].said, "says": says}
    if part["kind"] == "line":
        part["lines"] = lines
    elif part["kind"] == "body":
        groups = [group for read in reads for group in read.groups or ()]
        drawn = charts.body_figure(groups, part["name"])
        order = [group["key"] for group in groups if group.get("key") in drawn["muscles"]]
        part["muscles"] = {name: [drawn["muscles"][name][key] for key in ("said", "shade")] for name in (*order, *drawn["muscles"])}
        part["shades"] = [list(one) for one in drawn["ranges"]]
    elif part["kind"] == "bars":
        part["rows"] = [_row(group) for read in reads for group in read.groups or ()]
    elif part["kind"] == "list":
        part["rows"] = [entry["text"] for read in reads for entry in read.entries or ()][:LISTED]
    return part if says or any(part.get(key) for key in ("lines", "rows", "muscles")) else None


def _about(read) -> str:
    """The name of the thing a read is of: a goal's is what the goal is about, so its words come and go with that."""
    return (read.of if read.piece.about == "goal" else None) or pieces.read_name(read)


def _said(texts, unsaid) -> list[str]:
    return [said for text in texts if (said := subjects.without(text, unsaid))]


def _note(name: str, lead: str, says: list[str]) -> tuple[str, list[str]]:
    """(what the first text about a thing says of it by its name, without the name, the sentences of it that are left)."""
    by_name = (f"{name}: ", f"{name}, ")
    for text in (lead, *says):
        every = list(itertools.dropwhile(lambda x: not x.startswith(by_name), subjects.sentences(text)))
        if named := [x.removeprefix(name)[2:] for x in itertools.takewhile(lambda x: x.startswith(by_name), every)]:
            left = every[len(named):] if text is not lead else []  # the lead's others are of other things
            return " ".join(x[:1].upper() + x[1:] for x in named), [*left, *(x for x in says if x != text)]
    return "", says


def _row(group: dict) -> dict:
    name, number, words = charts._group(group)
    return {"name": name, "number": None if number is None else float(number), "words": words}


def _lines(reads: list, held, unsaid, weighed) -> list[dict]:
    """A line for each thing in the part, and one for each kind of it, such as a grade of climb."""
    by_strip: dict[str, list] = {}
    for read in reads:
        by_strip.setdefault(pieces.strip_of(read), []).append(read)
    out = []
    for name, some in by_strip.items():
        own, lead = next((read for read in some if read.piece.about != "goal"), some[0]), held.lead
        weight = weighed if own.piece.name == "weight" and own.series else None
        if weight:
            stands = replace(own, series=(("", weight["points"]),), says=())
            some, own, lead = [stands if read is own else read for read in some], stands, ""
        said = (*(x for read in some for x in read.says), *subjects.sentences(held.under.get(name, "")))
        note, says = _note(own.said, subjects.without(lead, unsaid), _said(said, unsaid))
        for row in charts._strip_rows(some, held.first, held.last):
            points, adds, total = row["points"], own.piece.daily == "amount", pieces.done(own.piece)
            low, high = charts._line(points, row["small"], [number for plan in row["plans"] for _, number, _ in plan])[1]
            when, spans = _when(points, total, held)
            if weight:
                when = _week(held) if weight["by"] else functools.partial(formatting.day, today=held.today)
            breaks = _breaks(points, held.today)
            says = [x for x in says if not any(one["says"].lower() in x.lower() for one in breaks)]  # said where the line stops
            out.append({"show": name, "name": f"{own.said}, {row['label']}" if row["label"] else own.said, "note": note, "says": says,
                        "of": "a day, on average" if adds and spans and not total else (own.figure or "").replace("_", " "),
                        "adds": adds, "by": weight and weight["by"], "latest": weight and weight["latest"],
                        "points": _points(points, when), "breaks": breaks,
                        "low": 0.0 if adds else float(low), "high": float(high),
                        "plans": [{"label": label, "points": _points(plan, functools.partial(formatting.day, today=held.today))}
                                  for label, plan in zip(row["keys"], row["plans"])]})
            note, says = "", []  # said once, under the first
    return out


def _week(held):
    return lambda day: formatting.days(day, min(day + timedelta(days=6), held.last), held.today)


def _points(points: list, when) -> list[list]:
    return [[day.isoformat(), number, words, when(day)] for day, number, words in points]


def _when(points: list, total: bool, held) -> tuple:
    """(what gives a mark's days in words, whether a mark is of several). A long line is cut into weeks or months from its first
    day (page_reads.cut): a line with every figure on such a day is one that was."""
    days = (held.last - held.first).days + 1
    unit, size = pieces.grain(days)
    if total and unit == "day" and days >= page_reads.WEEKS_FROM:
        unit = "week"
    spans = {} if unit == "day" else dict(page_reads._Moment._spans(SimpleNamespace(start=held.first, last=held.last), unit, size))
    if spans and all(day in spans for day, number, _ in points if number is not None):
        return lambda day: formatting.days(day, spans.get(day, day), held.today), True
    return lambda day: formatting.day(day, held.today), False


def _breaks(points: list, today: date) -> list[dict]:
    """Where a line stops for want of a figure, and the days between. A mark that is only not known is drawn, not said."""
    out, at = [], None  # at: the place of the last figure
    for place, (day, number, _) in enumerate(points):
        if number is None:
            continue
        between = points[at + 1:place] if at is not None else []
        if any(words == pieces.NO_FIGURE for _, _, words in between):
            first, last = between[0][0], day - timedelta(days=1)
            long = formatting.show((last - first).days + 1, "count")
            out.append({"after": at, "says": f"No figure for {long} days, {formatting.days(first, last, today)}"})
        at = place
    return out
