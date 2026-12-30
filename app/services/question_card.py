"""The card of an answer to a question: the figures it draws (get_figures).

It reads what the answer's own link reads (page_reads.shown), so the card, the page behind the link and the answer's words are
one set of figures. Nothing is worked out here but how a line is cut and how high it stands, and that by the page's own rules:

- A line stops where its record breaks off, at the mark of no figure the page's line has there, and says for how long.
- What the person never wants brought up is not drawn either, unless they asked for it by name (by_name.py).
- A thing carries its own goal. The goals beside a thing asked for by its name are those of it and of what it leans on
  (page_reads.with_own_goals), so a question on body weight does not draw a lift's. The words the assistant has keep every goal.
- A line needs cards.POINTS points. With fewer it is its latest figure in words, as a thing with one entry is.
- A graph is never less high than a few times the least change that matters (plots._line), so a small wobble stays small.

of(user_id, out, question, show)
    out: the finished answer of get_figures. question, show: as the call sent them.
    Returns None when there is nothing to draw, or the figures cannot be read: the words go out as they are. cards.NOTHING for a
    person who wants no cards. Else {title, lead, view, ask, parts}, and look for a person with a look of their own (app/look.py)

    ask: {show, over}, what the card sends get_figures again to go further back or to add a thing, each name as it stands here:
    the first may hold the pass of a figure asked for by name (by_name.py). show is empty when the answer
    is of certain days or of a question's own, which no period changes.

    One rule for every question on how a thing goes: the answer, which is its latest figure and how far it has moved, then its graph, with
    the least words. How a figure was made and what an average leaves out are the chat's to say.

    part: {id, show, kind, name, says}, and by its kind. show: the name get_figures has for it, or for what a goal is about
        line    lines  [{show, name, note, best, sets, says, of, by, latest, adds, points [[day, number, words, when]], breaks [{after, says}], low, high, plans}]
                       note: how it went, "Up 2.9 kg since 22 Dec." (Shown.went), "" for none. best: its last session is a new best.
                       sets: of the one lift asked for, its last sessions, {when} and cards.drawn_sets each. says: where a goal of
                       it stands. of: what the figures are, when the name does not say it, such as an estimated max.
                       by: for a line of each week's average, what its points are. latest: [words, day] of the figure that stands
                       large where that is no point of the line, else None. A thing with no line has it and no points.
                       adds: its figures add up over a day, as food's do, and are drawn as bars from 0. when: a mark's day, or its days. after: the place of the last figure before a break.
                       plans: a goal's way, [{label, points}]. number None: a mark with no figure
        body    muscles {name: [its words, its shade]}, the answer's first one first, shades [[shade, words]]: 0 for none, then 1 to 3
        bars    rows   [{name, number, words}]
        list    rows   [text], the latest first
        words          of a goal, 2 says: the goal with its day, and where it stands. Of anything else its first sentences, ROW characters of them at most, and none where the first is longer: that is the chat's to
                       say. A thing with none has its name alone, so that it can still be offered
"""

import functools
import logging
from collections.abc import Callable
from datetime import date, timedelta
from types import SimpleNamespace

from app import calllog, db, formatting, pieces, plots, users
from app.models import User
from app.services import bears_on, by_name, cards, common, looks, memory, page_reads, subjects

log_ = logging.getLogger("spotter.cards")

KINDS = {"strips": "line", "figure": "body", "bars": "bars", "entries": "list", None: "words"}  # by a Drawing's picture
WEEKLY = "Average of each week"
LISTED = 5  # the entries a card lists: the rest are behind the link
ROW = 110  # characters of a sentence that stands by itself on a card


def of(user_id: int, out: dict, question: str | None = None, show=None) -> dict | None:
    """See the module notes. It never raises."""
    try:
        view = (out.get("links") or {}).get("view", "")
        with db.new_session() as s:
            user = s.get(User, user_id)
            look = looks.of(s, user_id)
            if not look.draws("question"):
                return cards.NOTHING
            if user is None or "?" not in view:
                return None
            today = users.today_for(user)
            notes = memory.shared(s, user_id, today)
            common.own(s, user_id)  # their own lifts, as the answer read the question with them
        asked_for = by_name.given(user_id, notes, question, show)
        unsaid = memory.unsaid_of(notes) - asked_for
        ask = pieces.read_link(view.partition("?")[2], today)
        ask = ask and by_name.left(ask, unsaid)
        ask = ask and page_reads.with_own_goals(user_id, ask, bears_on.leans)
        held = page_reads.shown(user_id, ask) if ask and (ask.wants or ask.questions) else None
        if held is None or isinstance(held, dict):
            return None
        sets = _sets(held, users.units_for(user), unsaid)
        drawn = {pieces.strip_of(read) for drawing in held.drawings if drawing.picture != "bars" for read in drawing.data}
        parts = [part for drawing in held.drawings if (part := _part(drawing, held, unsaid, sets, drawn))]
        if not any(part["kind"] != "words" or part["says"] for part in parts):
            return None  # one sentence is the whole answer, and the chat has said it
        title = parts[0]["name"] if subjects.quiet(held.title, unsaid) else held.title
        return cards.worded({"title": title, "lead": subjects.without(held.lead, unsaid), "view": view,
                            "ask": _again(ask, lambda show: by_name.with_passes(show, user_id, notes, asked_for)),
                            "parts": parts, **({"look": sent} if (sent := look.sent()) else {})})
    except Exception as error:  # noqa: BLE001 - no answer fails for its card
        log_.error("A question's card could not be worked out: %s.", calllog.crash_text(error))
        return None


def _again(ask, passed: Callable[[list[str]], list[str]]) -> dict:
    """What gives this card once more over another time. passed: puts the passes on the names."""
    wants = [want for want in ask.wants if not want.out]
    moves = ask.on is None and not ask.questions and len(wants) == len(ask.wants) and any(
        want.name != pieces.ONE_DAY and want.day is None and not pieces._own_time(want) for want in wants)
    over = None if all(want.name == "goals" for want in wants) else pieces.period(ask)  # where goals stand is of today, whatever was asked
    return {"show": passed([pieces.link_name(want) for want in wants]) if moves else [], "over": over.isoformat() if isinstance(over, date) else over}


def _weighed(held) -> dict:
    """What the marks of a weight's line are, which the read has drawn (Shown.weighed): {by, latest, when}. by, latest: None unless
    each is a week's average. when: a week's first day to its days in words, and nothing of a line by the day."""
    line, latest = held.weighed
    if line.by != "week":
        return {"by": None, "latest": None, "when": {}}
    return {"by": WEEKLY, "latest": latest, "when": {point.first: formatting.days(point.first, point.last, held.today) for point in line.points}}


def _sets(held, units, unsaid) -> dict[str, list[dict]]:
    """{the link name of a lift asked for: its last sessions, the latest first, as cards.drawn_sets has them}."""
    return {name: [{"when": formatting.days(day, day, held.today),
                    **cards.drawn_sets(rows[0].exercise.name, cards.sets_of(rows, units), units, unsaid)} for day, _, rows in last]
            for name, last in held.sets.items() if last}


def _short(texts) -> list[str]:
    """The first sentences of some texts, as many as ROW holds."""
    out = ""
    for sentence in (x for text in texts for x in subjects.sentences(text)):
        if len(out) + len(sentence) >= ROW:
            break
        out = f"{out} {sentence}".strip()
    return [out] if out else []


def _part(drawing, held, unsaid, sets, drawn) -> dict | None:
    """One thing the answer draws. sets: _sets. drawn: the things that have more than bars on this card."""
    reads = [read for read in drawing.data if not subjects.quiet(read.said, unsaid)]
    if not reads:
        return None
    first, lines = reads[0], []
    part = {"id": drawing.id, "show": _about(first), "kind": KINDS[drawing.picture], "name": first.said, "says": []}
    of = pieces.strip_of(first).partition("~")[0]
    if drawing.picture == "strips":
        lines = _lines(reads, held, unsaid, sets)
    elif drawing.picture == "bars" and of in sets and pieces.read_name(first) == f"{of}~inside":
        if of in drawn:  # its sets stand under its own figure
            return None
        lines = [_figure(first, of, [sets[of][0]["figure"], sets[of][0]["when"]], sets=sets[of])]
    elif drawing.picture in (None, "entries") and first.piece.about != "goal" and (went := held.went.get(of)) and went.to:
        when = _day(went.on, held.today) if went.on else ""
        what = went.measure.replace("_", " ") or ("" if went.on else "a week" if pieces.done(first.piece) else "a day on average")
        lines = [_figure(first, of, [" ".join(went.to.split(" ")[:2]), when], of=what, note=went.text, best=went.best, sets=_of_one(sets, of))]
    if lines:
        return {**part, "kind": "line", "lines": lines}
    goal = next((held.went[name] for read in reads if read.piece.about == "goal" and (name := pieces.read_name(read)) in held.went), None)
    texts = _said((f"{goal.about}.", f"Now {goal.to}. {goal.text}".strip() if goal.to else goal.text) if goal else
                  (*drawing.says, *(x for read in reads for x in read.says)), unsaid)
    says = part["says"] = texts if goal else _short(subjects.sentences(texts[0])[:1] if texts else ())
    if part["kind"] == "words" and says and not goal and first.said.casefold() not in says[0].casefold():
        says.clear()  # a sentence of how figures are made, and of no thing
    if part["kind"] == "body":
        groups = [group for read in reads for group in read.groups or ()]
        drawn = plots.body_figure(groups, part["name"])
        order = [group["key"] for group in groups if group.get("key") in drawn["muscles"]]
        part["muscles"] = {name: [drawn["muscles"][name][key] for key in ("said", "shade")] for name in (*order, *drawn["muscles"])}
        part["shades"] = [list(one) for one in drawn["ranges"]]
    elif part["kind"] == "bars":
        part["rows"] = [row for read in reads for group in read.groups or () if not subjects.quiet(f"{(row := _row(group))['name']} {row['words']}", unsaid)]
    elif part["kind"] == "list":
        part["rows"] = [text for read in reads for entry in read.entries or () if (text := _row_said(entry["text"], unsaid))][:LISTED]
    return part if texts or any(part.get(key) for key in ("rows", "muscles")) else None


def _of_one(sets: dict, name: str) -> list[dict]:
    """A lift's last sessions, where it is the one lift asked for."""
    return sets.get(name, []) if len(sets) == 1 else []


def _figure(read, show: str, latest: list, *, of: str = "", note: str = "", best: bool = False, sets=()) -> dict:
    """A thing with no line to draw: its figure, and its sets."""
    return {"show": show, "name": read.said.partition(", set by set")[0], "note": note, "best": best, "sets": list(sets), "says": [], "of": of, "adds": False,
            "by": None, "latest": latest, "points": [], "breaks": [], "low": 0.0, "high": 0.0, "plans": []}


def _about(read) -> str:
    """The name of the thing a read is of: a goal's is what the goal is about, so its words come and go with that."""
    return (read.of if read.piece.about == "goal" else None) or pieces.read_name(read)


def _said(texts, unsaid) -> list[str]:
    return [said for text in texts if (said := subjects.without(text, unsaid))]


def _row_said(text: str, unsaid) -> str:
    """An entry's row, less its facts about these figures."""
    return subjects.facts_without(text, unsaid).rstrip(".") if subjects.quiet(text, unsaid) else text


def _best(points: list, when, least: bool) -> str:
    """The best of a lift's line, where that is not its latest: "Best: 92.5 kg on 18 Dec"."""
    held = [point for point in points if point[1] is not None]
    if not held:
        return ""
    top = (min if least else max)(number for _, number, _ in held)
    day, _, words = next(point for point in reversed(held) if point[1] == top)
    return "" if top == held[-1][1] else f"Best: {words} on {when(day)}"


def _day(day: date, today: date) -> str:
    return formatting.days(day, day, today)


def _row(group: dict) -> dict:
    name, number, words = plots._group(group)
    return {"name": name, "number": None if number is None else float(number), "words": words}


def _lines(reads: list, held, unsaid, sets) -> list[dict]:
    """A line for each thing in the part, and one for each kind of it, such as a grade of climb."""
    by_strip: dict[str, list] = {}
    for read in reads:
        by_strip.setdefault(pieces.strip_of(read), []).append(read)
    out = []
    for name, some in by_strip.items():
        own = next((read for read in some if read.piece.about != "goal"), some[0])
        weight = _weighed(held) if own.piece.name == "weight" and held.weighed else None
        went = held.went.get(pieces.read_name(own)) if own.piece.about != "goal" else None
        says = _said((f"{aim.about}. {aim.text}".strip() for read in some if read.piece.about == "goal" and (aim := held.went.get(pieces.read_name(read)))), unsaid)
        own_sets, first = _of_one(sets, name), True
        for row in plots._strip_rows(some, held.first, held.last):
            points, adds, total = row["points"], own.piece.daily == "amount", pieces.done(own.piece)
            low, high = plots._line(points, row["small"], [number for plan in row["plans"] for _, number, _ in plan])[1]
            when, spans = _when(points, total, held)
            if weight:
                when = lambda day, own=weight["when"]: own.get(day) or _day(day, held.today)  # noqa: E731
                if weight["by"]:  # what each is an average of is said once, by the line
                    points = [(day, number, words.partition(", ")[0]) for day, number, words in points]
            note = [held.moved.get(pieces.read_name(own), ""),
                    _best(points, when, own.figure == "least_help") if own.piece.name == "lift" else ""] if first else ()
            breaks = _breaks(points, held.today, held.holes.get(pieces.read_name(own), ()))
            latest = weight["latest"][0] if weight and weight["latest"] else next((words for _, n, words in reversed(points) if n is not None), "")
            out.append({"show": name, "name": f"{own.said}, {row['label']}" if row["label"] else own.said, "says": says,
                        "note": subjects.without(". ".join(filter(None, note)), unsaid), "best": bool(first and went and went.best), "sets": own_sets,
                        "of": "a day on average" if adds and spans and not total else (own.figure or "").replace("_", " "),
                        "adds": adds, "by": weight and weight["by"], "latest": weight and weight["latest"],
                        "points": _points(points, when), "breaks": breaks,
                        "low": 0.0 if adds else float(low), "high": float(high),
                        "plans": [{"label": label, "points": _points(plan, functools.partial(_day, today=held.today))}
                                  for label, plan in zip(row["keys"], row["plans"])]})
            logged = [point for point in points if _stands(point[1], total)]
            if len(logged) < cards.POINTS:
                out[-1] |= {"points": [], "breaks": [], "plans": [], "by": None,
                            "latest": out[-1]["latest"] or ([logged[-1][2], when(logged[-1][0])] if logged else ["", ""])}
            first, says, own_sets = False, [], []  # said once, under the first
    return out


def _stands(number, total: bool) -> bool:
    """Whether a mark is a point: at least 1 entry stands behind it. A sum of what is done on some days is 0 only where nothing was.
    Any other 0 is a figure somebody gave, such as a lift with no help."""
    return number is not None and not (total and number == 0)


def _points(points: list, when) -> list[list]:
    return [[day.isoformat(), number, words, when(day)] for day, number, words in points]


def _when(points: list, total: bool, held) -> tuple:
    """(what gives a mark's days in words, the last day of each mark that is of several). A long line is cut into weeks or months from its first
    day (page_reads.cut): a line with every figure on such a day is one that was."""
    days = (held.last - held.first).days + 1
    unit, size = pieces.grain(days)
    if total and unit == "day" and days >= page_reads.WEEKS_FROM:
        unit = "week"
    spans = {} if unit == "day" else dict(page_reads._Moment._spans(SimpleNamespace(start=held.first, last=held.last), unit, size))
    if spans and all(day in spans for day, number, _ in points if number is not None):
        return lambda day: formatting.days(day, spans.get(day, day), held.today), spans
    return lambda day: _day(day, held.today), {}


def _breaks(points: list, today: date, holes) -> list[dict]:
    """Where a line stops for want of a figure, and the days between, as the answer has them (Shown.holes): a mark can stand for
    a week, and begins before the first figure in it. A mark that is only not known is drawn, not said."""
    out, at = [], None  # at: the place of the last figure
    for place, (day, number, _) in enumerate(points):
        if number is None:
            continue
        between = points[at + 1:place] if at is not None else []
        if any(words == pieces.NO_FIGURE for _, _, words in between):
            first = between[0][0]
            last = dict(holes).get(first, day - timedelta(days=1))
            out.append({"after": at, "says": f"No figure {'on' if first == last else 'from'} {formatting.days(first, last, today)}."})
        at = place
    return out
