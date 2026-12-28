"""The card of an answer to a question: the figures it draws (get_figures).

It reads what the answer's own link reads (page_reads.shown), so the card, the page behind the link and the answer's words are
one set of figures. Nothing is worked out here but how a line is cut and how high it stands, and that by the page's own rules:

- A line stops where its record breaks off, at the mark of no figure the page's line has there, and says for how long.
- What the answer left out, since the person never wants it brought up, is not drawn either.
- A graph is never less high than a few times the least change that matters (charts._line), so a small wobble stays small.

of(user_id, out)
    out: the finished answer of get_figures.
    Returns None when there is nothing to draw, or the figures cannot be read: the words go out as they are. Else
    {title, lead, from, to, view, parts}

    part: {id, kind, name, says}, and by its kind
        line    lines  [{label, unit, adds, points [[day, number, words]], breaks [{after, says}], low, high, plans}]
                       adds: its figures add up over a day, as food's do, and are drawn as bars from 0. after: the place of the last
                       point before a break. plans: a goal's way, [{label, points}]. number None: a day with no figure
        body    rows   [{name, number, words, muscle, step}]
        bars    rows   [{name, number, words}]
        list    rows   [text], the latest first
        words          its sentences alone
"""

import logging
from datetime import date, timedelta

from app import calllog, charts, db, formatting, pieces, users
from app.models import User
from app.services import memory, page_reads, subjects

log_ = logging.getLogger("spotter.cards")

KINDS = {"strips": "line", "figure": "body", "bars": "bars", "entries": "list", None: "words"}  # by a Drawing's picture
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
        parts = [part for drawing in held.drawings if (part := _part(drawing, held, unsaid))]
        if all(part["kind"] == "words" for part in parts):
            return None  # one sentence is the whole answer, and the chat has said it
        return {"title": held.title, "lead": subjects.without(held.lead, unsaid), "from": held.first.isoformat(),
                "to": held.last.isoformat(), "view": view, "parts": parts}
    except Exception as error:  # noqa: BLE001 - no answer fails for its card
        log_.error("A question's card could not be worked out: %s.", calllog.crash_text(error))
        return None


def _left_out(unsaid, out: dict) -> frozenset[str]:
    """Of the figures the person never wants brought up, those the answer left out. It gives one they asked for by name, and what
    it gives is drawn."""
    said = " ".join([out.get("summary", ""), *(text for row in out.get("results") or () for text in row["says"])])
    return frozenset(name for name in unsaid if not subjects.quiet(said, {name}))


def _part(drawing, held, unsaid) -> dict | None:
    reads = [read for read in drawing.data if not subjects.quiet(read.said, unsaid)]
    if not reads:
        return None
    says = [said for one in (*drawing.says, *(x for read in reads for x in read.says)) if (said := subjects.without(one, unsaid))]
    part = {"id": drawing.id, "kind": KINDS[drawing.picture], "name": reads[0].said, "says": says}
    if part["kind"] == "line":
        part["lines"] = _lines(reads, held)
    elif part["kind"] in ("body", "bars"):
        part["rows"] = [_row(group) for read in reads for group in read.groups or ()]
    elif part["kind"] == "list":
        part["rows"] = [entry["text"] for read in reads for entry in read.entries or ()][:LISTED]
    return part if says or part.get("lines") or part.get("rows") else None


def _row(group: dict) -> dict:
    name, number, words = charts._group(group)
    return {"name": name, "number": None if number is None else float(number), "words": words,
            **{key: group[key] for key in ("muscle", "step") if group.get(key) is not None}}


def _lines(reads: list, held) -> list[dict]:
    """A line for each thing in the part, and one for each kind of it, such as a grade of climb."""
    by_strip: dict[str, list] = {}
    for read in reads:
        by_strip.setdefault(pieces.strip_of(read), []).append(read)
    out = []
    for some in by_strip.values():
        own = next((read for read in some if read.piece.about != "goal"), some[0])
        for row in charts._strip_rows(some, held.first, held.last):
            points = row["points"]
            beside = [number for plan in row["plans"] for _, number, _ in plan]
            low, high = charts._line(points, row["small"], beside)[1]
            adds = own.piece.daily == "amount"
            out.append({"label": row["label"] or own.said, "unit": own.piece.unit, "adds": adds,
                        "points": _points(points), "breaks": _breaks(points, held.today),
                        "low": 0.0 if adds else float(low), "high": float(high),
                        "plans": [{"label": label, "points": _points(plan)} for label, plan in zip(row["keys"], row["plans"])]})
    return out


def _points(points: list) -> list[list]:
    return [[day.isoformat(), number, words] for day, number, words in points]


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
