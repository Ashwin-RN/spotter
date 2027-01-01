"""The card of an answer to a question: the figures it draws (get_figures).

It reads what the answer's own link reads (page_reads.shown), so the card, the page behind the link and the answer's words are
one set of figures. Nothing is worked out here but how a line is cut and how high it stands, and that by the page's own rules:

- A line stops where its record breaks off, at the mark of no figure the page's line has there, and says for how long.
- What the person never wants brought up is not drawn either, unless they asked for it by name (by_name.py).
- A thing carries its own goal. The goals beside a thing asked for by its name are those of it and of what it leans on
  (page_reads.with_own_goals), so a question on body weight does not draw a lift's. The words the assistant has keep every goal.
- A line needs places.POINTS points. With fewer, what adds up over a day is the card of its days that read_log has (read_cards.by_days), and
  anything else, as a thing with one entry, its latest figure in words.
- A graph is never less high than a few times the least change that matters (plots._line), so a small wobble stays small.

of(user_id, out, question, show, then, wanted, began)
    out: the finished answer of get_figures. The others: as the call sent them. wanted: its card, False when the assistant wants none.
    began: when the call began, whose day is today for all of the card, as cards.of has it.
    Returns None when the card cannot be worked out: the words go out as they are. cards.NOTHING when there is nothing to draw, for an
    answer with no figures, as talk or a refusal, and for a person who wants no cards. Else {"card": {parts, lines[, title], view, ask[, look]}}
    by its places (places.py, and docs/contracts/card-says.md for what stands where): a part for each thing, or one for where all their
    goals stand. How much to eat is a part where it was named to show or asked in just those words (pieces.TO_EAT), and nowhere else. look: of a person with a look of their own (app/look.py).

    ask: {show, over}, what the card sends get_figures again to go further back or to add a thing, each name as it stands here:
    the first may hold the pass of a figure asked for by name (by_name.py). show is empty when the answer
    is of certain days or of a question's own, which no period changes.

    One rule for every question on how a thing goes: the answer, which is its latest figure and how far it has moved, then its graph, with
    the least words. How a figure was made and what an average leaves out are the chat's to say.

What the answer draws is read first into its things (_part), and the parts of the card are made of those (_placed).

    thing: {id, show, kind, name, says}, and by its kind. show: the name get_figures has for it, or for what a goal is about
        line    lines  [{show, name, note, best, sets, of, latest, points [[day, number, words, when]], drawn}]
                       note: how it went, "Up 2.9 kg since 22 Dec." (Shown.went), "" for none. best: its last session is a new best.
                       sets: whether it is the one lift asked for, whose last sessions stand on the card. of: what the figures are, when the
                       name does not say it, such as an estimated max. latest: [words, day] of the figure that stands large where that is
                       no point of the line, else None. A thing with no line has it and no points. drawn: its line (places.line), or None.
                       by_days: of what adds up over a day, so that its days are counted too
        body    muscles {name: [its words, its shade]}, the answer's first one first, shades [[shade, words]]: 0 for none, then 1 to 3
        bars    rows   [{name, number, words}]
        list    rows   [text], the latest first
        words          of a goal, 2 says: the goal with its day, and where it stands. Of anything else its first sentences, ROW characters of them
                       at most, and none where the first is longer: that is the chat's to say
"""

import functools
import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from app import around, calllog, db, formatting, pieces, plots, users
from app.models import User
from app.services import bears_on, by_name, cards, common, compare, glance, goals, looks, memory, page_reads, places, read_cards, subjects

log_ = logging.getLogger("spotter.cards")

KINDS = {"strips": "line", "figure": "body", "bars": "bars", "entries": "list", None: "words"}  # by a Drawing's picture
WEEKLY = "Average of each week"
LISTED = 5  # the entries a card lists: the rest are behind the link
ROW = 110  # characters of a sentence that stands by itself on a card
THINGS = 4  # the most parts of a card by its places
NO_CHANGE = "Spotter sees no change around that day"
OVERALL = ("goals", "trends")  # what asks how a person is doing, and of no one thing: one part, with a row for each


def of(user_id: int, out: dict, question: str | None = None, show=None, then=None, wanted=None, began: datetime | None = None) -> dict | None:
    """See the module notes. It never raises."""
    if wanted is False:
        return cards.NOTHING
    try:
        return _drawn(user_id, (out.get("links") or {}).get("view", ""), question, show, began)
    except Exception as error:  # noqa: BLE001 - no answer fails for its card
        log_.error("A question's card could not be worked out: %s.", calllog.crash_text(error))
        return None


def _drawn(user_id: int, view: str, question: str | None, show, began: datetime | None) -> dict | None:
    """of's card, all of it read at one moment. view: the answer's own link."""
    with db.reading() as s:
        user = s.get(User, user_id)
        look = looks.worn(s, user_id)
        if not look.draws("question"):
            return cards.NOTHING
        if user is None:
            return None
        if "?" not in view:
            return cards.NOTHING
        today = users.today_for(user, began)
        notes = memory.shared(s, user_id, today)
        common.own(s, user_id)  # their own lifts, as the answer read the question with them
        asked_for = by_name.given(user_id, notes, question, show)
        unsaid = memory.unsaid_of(notes) - asked_for
        ask = pieces.read_link(view.partition("?")[2], today)
        ask = ask and by_name.left(ask, unsaid)
        ask = ask and page_reads.with_own_goals(user_id, ask, bears_on.leans, today)
        eat = page_reads.to_eat(user_id, ask, unsaid, today) if ask and any(want.by == pieces.TO_EAT for want in ask.wants) else None
        held = page_reads.shown(user_id, ask, card=True, today=today) if ask and (ask.wants or ask.questions) else None
        if held is None or isinstance(held, dict):
            return _alone(eat, view, look)
        drawn = {pieces.strip_of(read) for drawing in held.drawings if drawing.picture != "bars" for read in drawing.data}
        units = users.units_for(user)
        sets = _latest_sets(held, units, unsaid)
        things = [part for drawing in held.drawings if (part := _part(drawing, held, unsaid, sets, drawn, units))]
        if not any(part["kind"] != "words" or part["says"] for part in things):
            return _alone(eat, view, look)  # one sentence is the whole answer, and the chat has said it
        title = things[0]["name"] if subjects.quiet(held.title, unsaid) else held.title
        lead, sent = subjects.without(held.lead, unsaid), {"look": sent} if (sent := look.sent()) else {}
        again = _again(ask, lambda show: by_name.with_passes(show, user_id, notes, asked_for))
        days = lambda names: read_cards.by_days(user_id, names, held.first, held.last, held.today, ask.timed)  # noqa: E731
        parts = _placed(ask, held, things, lead, units, unsaid, bool(again["show"]), eat, days)
        return {"card": cards.worded({"parts": parts, "lines": [], **({"title": title} if len(parts) > 1 else {}), "view": view, "ask": again, **sent})} if parts else cards.NOTHING


def _alone(eat: dict | None, view: str, look) -> dict:
    """The card of an answer with nothing to draw but how much to eat."""
    if eat is None:
        return cards.NOTHING
    return {"card": cards.worded({"parts": [eat], "lines": [], "view": view, "ask": {"show": [], "over": None}, **({"look": sent} if (sent := look.sent()) else {})})}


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


def _latest_sets(held, units, unsaid) -> dict[str, list[str]]:
    """{the link name of a lift asked for: [the figure of its last session, the day of it]}."""
    return {name: [cards.placed_sets(name, rows[0].exercise.name, cards.sets_of(rows, units), units, unsaid)["figure"], _day(day, held.today)]
            for name, last in held.sets.items() if last for day, _, rows in last[:1]}


def _short(texts) -> list[str]:
    """The first sentences of some texts, as many as ROW holds."""
    out = ""
    for sentence in (x for text in texts for x in subjects.sentences(text)):
        if len(out) + len(sentence) >= ROW:
            break
        out = f"{out} {sentence}".strip()
    return [out] if out else []


def _part(drawing, held, unsaid, sets, drawn, units) -> dict | None:
    """One thing the answer draws. sets: _latest_sets. drawn: the things that have more than bars on this card."""
    reads = [read for read in drawing.data if not subjects.quiet(read.said, unsaid)]
    if not reads:
        return None
    first, lines = reads[0], []
    part = {"id": drawing.id, "show": _about(first), "kind": KINDS[drawing.picture], "name": first.said, "says": []}
    of = pieces.strip_of(first).partition("~")[0]
    if drawing.picture == "strips":
        lines = _lines(reads, held, unsaid, sets, units)
    elif drawing.picture == "bars" and of in sets and pieces.read_name(first) == f"{of}~inside":
        if of in drawn:  # its sets stand under its own figure
            return None
        lines = [_figure(first, of, sets[of], sets=True)]
    elif drawing.picture in (None, "entries") and first.piece.about != "goal" and (went := held.went.get(pieces.strip_of(first))) and went.to:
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


def _of_one(sets: dict, name: str) -> bool:
    """Whether a lift is the one lift asked for."""
    return len(sets) == 1 and name in sets


def _figure(read, show: str, latest: list, *, of: str = "", note: str = "", best: bool = False, sets: bool = False) -> dict:
    """A thing with no line to draw: its figure, and its sets."""
    return {"show": show, "name": read.said.partition(", set by set")[0], "note": note, "best": best, "sets": sets, "of": of, "latest": latest, "points": [],
            "drawn": None}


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


def _lines(reads: list, held, unsaid, sets, units) -> list[dict]:
    """A line for each thing in the part, and one for each kind of it, such as a grade of climb. drawn: the same as places.line has it,
    None with too few points."""
    by_strip: dict[str, list] = {}
    for read in reads:
        by_strip.setdefault(pieces.strip_of(read), []).append(read)
    out = []
    for name, some in by_strip.items():
        own = next((read for read in some if read.piece.about != "goal"), some[0])
        weight = _weighed(held) if own.piece.name == "weight" and held.weighed else None
        went = held.went.get(pieces.read_name(own)) if own.piece.about != "goal" else None
        own_sets, first = _of_one(sets, name), True
        for row in plots._strip_rows(some, held.first, held.last):
            points, adds, total = row["points"], own.piece.daily == "amount", pieces.done(own.piece)
            when, spans = _when(points, total, held)
            if weight:
                when = lambda day, own=weight["when"]: own.get(day) or _day(day, held.today)  # noqa: E731
                if weight["by"]:  # what each is an average of is said once, by the line
                    points = [(day, number, words.partition(", ")[0]) for day, number, words in points]
            note = [held.moved.get(pieces.read_name(own), ""),
                    _best(points, when, own.figure == "least_help") if own.piece.name == "lift" else ""] if first else ()
            breaks = _breaks(points, held.today, held.holes.get(pieces.read_name(own), ()))
            latest = weight["latest"][0] if weight and weight["latest"] else next((words for _, n, words in reversed(points) if n is not None), "")
            one = {"show": name, "name": f"{own.said}, {row['label']}" if row["label"] else own.said,
                   "note": subjects.without(". ".join(filter(None, note)), unsaid), "best": bool(first and went and went.best), "sets": own_sets,
                   "of": "a day on average" if adds and spans and not total else (own.figure or "").replace("_", " "),
                   "latest": weight and weight["latest"], "points": _points(points, when), "drawn": None, "by_days": adds and not total}
            out.append(one)
            logged = [point for point in points if _stands(point[1], total)]
            if len(logged) < places.POINTS:
                one |= {"points": [], "latest": one["latest"] or ([logged[-1][2], when(logged[-1][0])] if logged else ["", ""])}
            else:
                each, size = held.each.get(pieces.read_name(own), ("day", 1))
                part = held.not_whole.get(pieces.read_name(own), {})
                marks, stops, bare = _every_mark(points, breaks, spans, total, part, held) if adds else (points, breaks, {})
                by_day = adds and not (total or spans)
                marks, torn = _so_far(marks, part, bare, name) if by_day else (marks, ())
                going = held.today if by_day and held.targets and marks[-1][0] == held.today and name in (held.open if marks[-1][1] is None else held.growing) else None
                drawn = places.line(
                    _points(marks, when), row["small"], [{"after": gap["after"], "words": gap["says"].removesuffix(".")} for gap in stops],
                    None if row["label"] else _aimed(name, own, held, units, unsaid), row["label"] and one["name"], adds, weight and weight["by"],
                    [{"label": label, "points": _points(plan, functools.partial(_day, today=held.today))} for label, plan in zip(row["keys"], row["plans"])],
                    each, places.empty({marks[place][0]: entry for place, entry in (bare | dict.fromkeys(torn, True)).items()}, each if size == 1 else "bar", going))
                if drawn and by_day and held.targets:
                    drawn = places.signs(drawn, held.targets, name, torn, going is not None)
                one["drawn"] = drawn
            first, own_sets = False, False  # said once, under the first
    return out


# ------------------------------------------------ the parts of the card (docs/contracts/card-says.md)

def _placed(ask, held, parts: list[dict], lead: str, units, unsaid, moves: bool, eat: dict | None,
            by_days: Callable[[list[str]], dict]) -> list[dict]:
    """The parts of a card, one for each thing. moves: whether another period changes what the card says. eat: how much to eat, where it was named.
    by_days: read_cards' of the days of this answer, asked once for all that is counted by them."""
    asked = {want.name for want in ask.wants if not want.out}
    lines: dict[str, list[dict]] = {}
    for one in (one for part in parts for one in part.get("lines", ())):
        lines.setdefault(one["show"], []).append(one)
    if asked and asked <= {*OVERALL} and ("trends" in asked or len(held.open_goals) > 1):
        return _overall("trends" if "trends" in asked else "goals", held, lines, lead, units, unsaid)
    counted = [name for name, some in lines.items() if some[0].get("by_days")]
    days = by_days(counted) if counted else {}
    out: dict[str, dict | None] = {}
    for part in parts:
        if part["kind"] == "line":
            for one in part["lines"]:
                if one["show"] not in out:
                    out[one["show"]] = _thing(one["show"], lines[one["show"]], held, units, unsaid, moves, *days.get(one["show"], (None, "")))
        elif part["show"] not in out and part["show"] not in lines and not (eat and part["show"] == f"food~{pieces.TO_EAT}"):
            goal = _goals_of(part["show"], held, unsaid) if part["kind"] == "words" else []
            out[part["show"]] = _aim(part, goal, held, units) if goal else _drawing(part, lead if part is parts[0] else "")
    some = [part for part in out.values() if part]
    if eat:  # where it was named among the others
        some.insert([want.by for want in ask.wants if not want.out].index(pieces.TO_EAT), eat)
    return some[:THINGS]


def _goals_of(name: str, held, unsaid) -> list:
    """Where each goal that the answer reads of a thing stands, as Shown.went has it."""
    reads = (read for drawing in held.drawings for read in drawing.data if read.piece.about == "goal" and not subjects.quiet(read.said, unsaid))
    some = (went for read in reads if _about(read) == name and (went := held.went.get(pieces.read_name(read))))
    return [went for went in some if not (went.goal and subjects.quiet(went.goal["label"], unsaid))]  # "Back Squat" can be 2 times body weight


def _next(name: str, wents: list, held, units, measures: str) -> list[dict]:
    """Where the goals of a thing stand. measures: what its large figure is."""
    return [*places.aims([went.goal for went in wents if went.goal], units, held.today, measures or next((went.goal["kind"] for went in wents if went.goal), "")),
            *({"kind": "stands", "words": said} for went in wents if not went.goal and (said := places.short(went.text)))]


def _measures(name: str, of: str) -> str:
    """What the large figure of a thing is, as places.aims takes it. "" for a thing whose goals can only be of that."""
    return "bodyweight" if name == "weight" else of.replace(" ", "_") if name.startswith("lift:") else "amount" if name.startswith("activity:") else ""


def _aimed(name: str, read, held, units, unsaid) -> dict | None:
    """The goal that a thing's line runs to, for the first one of the same measure."""
    for went in _goals_of(name, held, unsaid):
        goal, measures = went.goal, _measures(name, read.figure or "")
        if goal and goals.KINDS[goal["kind"]].amount and (not measures or places.MEASURES.get(goal["kind"], goal["kind"]) == measures):
            quantity = goals.goal_quantity(goal["kind"], goal["unit"])
            return {"number": goals.plotted(goal["target_value"], quantity, units),
                    "words": goals.figure(goal["target_value"], quantity, units=units)}
    return None


def _sessions(name: str, held, units, unsaid) -> list[dict]:
    """The last sessions of a lift, the latest first: each has its blocks, and its words for a card that draws none."""
    out = []
    for day, _, rows in held.sets[name]:
        when, row = _day(day, held.today), cards.placed_sets(name, rows[0].exercise.name, cards.sets_of(rows, units), units, unsaid)
        out.append({"kind": "session", "words": places.cut(f"{when}: {row['text']}", places.WORDS), "when": when, "figure": row["figure"],
                    "text": row["text"], "blocks": places.blocks(row["blocks"])})
    return out


def _thing(name: str, lines: list[dict], held, units, unsaid, moves: bool, by_days: dict | None, met: str) -> dict | None:
    """A thing by itself: its latest figure, what it is held against, its line, and where its goals stand. With no line, by_days, its part by
    its days, where it has one. met: on how many of them its target was met, "" for none."""
    first, now, level = lines[0], held.now.get(name), held.level.get(name)
    drawn = [one["drawn"] for one in lines if one["drawn"]]
    picture = {"kind": "line", "lines": drawn} if drawn else None
    of = _upper(first["of"]) if name.startswith("lift:") else ""
    if level:
        changed = [said for text in level.changed or [NO_CHANGE] if (said := places.short(text)) and not subjects.quiet(said, unsaid)]
        return places.part(name, first["name"], {"words": f"Level at {level.figure} since {_day(level.since, held.today)}"},
                           [{"kind": "changed", "words": said} for said in changed],
                           [{"kind": "sure", "words": around.NOT_WHY.removesuffix(".")}, {"kind": "ask", "words": "What do you think changed then?"}], picture, of)
    stands = _next(name, _goals_of(name, held, unsaid), held, units, _measures(name, first["of"]))
    if by_days and not picture:
        return by_days | {"next": [*by_days["next"], *stands][:places.NEXT]}
    if picture and moves and name in held.periods:
        picture["periods"] = held.periods[name]
    words, day = (now.figure["words"], now.day) if now else first["latest"] or next(
        ([point[2], point[3]] for point in reversed(first["points"]) if point[1] is not None), ["", ""])
    if not words:
        return None
    answer = now.figure if now else {"words": words}
    note = [of, "a new best" if first["best"] else "",
            now.on if now and now.on else day if not picture or any(one["adds"] for one in drawn) else ""]  # a line ends on its day, and bars may not
    said = subjects.sentences(first["note"])
    compared = [{"kind": "before" if text.startswith("Best: ") else "since", "words": text.removesuffix(".")} for text in said if text]
    if now and now.before and not compared:
        compared.append({"kind": "before", "words": now.before})
    compared += [{"kind": "target", "words": met}] if met else []
    compared += _sessions(name, held, units, unsaid) if first["sets"] else []
    return places.part(name, first["name"].partition(", ")[0] if len(lines) > 1 else first["name"], answer, compared, stands, picture,
                       _upper(", ".join(filter(None, note))), first["best"])


def _aim(part: dict, wents: list, held, units) -> dict:
    """A goal, or the goals of one thing, with nothing else asked of it."""
    goal = wents[0].goal
    if goal is None or goal["latest"] is None or not wents[0].to:
        answer, compared = {"words": places.cut(wents[0].about, places.WORDS)}, []
    else:
        answer, compared = {"words": wents[0].to}, [{"kind": "target", "words": places.cut(wents[0].about, places.WORDS)}]
    return places.part(part["show"], part["name"], answer, compared, _next(part["show"], wents, held, units, ""))


def _drawing(part: dict, lead: str) -> dict | None:
    """What is no line and no goal: bars side by side, the body, a list, or a sentence. Its answer is its own first sentence."""
    rows, picture = part.get("rows") or [], None
    if part["kind"] == "bars" and rows:
        picture = {"kind": "amounts", "rows": [{**row, "name": places.cut(row["name"])} for row in rows]}
    elif part["kind"] == "body" and part.get("muscles"):
        picture = {"kind": "body", "muscles": part["muscles"], "shades": part["shades"]}
    elif part["kind"] == "list" and rows:
        picture = {"kind": "list", "rows": [places.cut(row, places.WORDS) for row in rows]}
    says = places.short(" ".join(part["says"])) or places.short(lead)
    if not says and picture:
        most = max((row for row in rows if isinstance(row, dict) and row["number"] is not None), key=lambda row: row["number"], default=None)
        says = (f"Most: {most['name']}, {most['words']}" if most else next((said for said, _ in part["muscles"].values()), "") if part["kind"] == "body"
                else f"{formatting.show(len(rows), 'count')} listed")
    return places.part(part["show"], part["name"], {"words": places.cut(says, places.WORDS)}, (), (), picture) if says else None


def _overall(name: str, held, lines: dict[str, list[dict]], lead: str, units, unsaid) -> list[dict]:
    """How a person is doing: how many goals go well, a row for each thing with a goal, then for the others drawn, and the goal nearest to
    being reached. No row says that anybody is behind."""
    some = [(of or f"goal:{goal['goal_id']}", said, goal) for of, said, goal in held.open_goals if not subjects.quiet(goal["label"], unsaid)]
    rows: dict[str, dict] = {}
    for of, said, goal in some:
        quantity = goals.goal_quantity(goal["kind"], goal["unit"])
        row = {"id": of, "name": places.cut(said), **_moved(of, held, lines)}
        if "now" not in row and goal["latest"] is not None and goals.KINDS[goal["kind"]].amount:
            words = goals.stands_figure(goal["latest"], quantity, units=units)
            row["now"] = places.done(goals.plotted(goal["latest"], quantity, units), goals.unit_word(goal["unit"], units), words)
        stands = {"stands": goal["status"]} if goal["status"] in glance.GOING_WELL else {}
        if name == "goals":  # what each goal is, and how far, a row each
            left, reached = glance.left(goal, units), goal["status"] == "reached"
            to_go = f"{left}{glance.by_day(goal, held.today)}" if left else "Reached" if reached else "Nothing logged yet"
            of = f"goal:{goal['goal_id']}" if of in rows else of
            row, stands = {**row, "id": of, "left": {"kind": "goal", "words": f"{goal['label']}. {to_go}"}}, {} if reached else stands
        rows.setdefault(of, {**row, **stands})
    for of, one in lines.items() if name == "trends" else ():
        if of not in rows and "now" in (row := _moved(of, held, lines)):
            piece = pieces.piece(of.partition(":")[0])
            each = " a week" if pieces.done(piece) else f" a {page_reads._day_word(of)}" if piece.daily == "amount" else ""
            rows[of] = {"id": of, "name": places.cut(one[0]["name"] + (each if "was" in row else "")), **row}
    standing = glance.standing([goal for *_, goal in some], [limit for limit in held.limits if not subjects.quiet(limit["label"], unsaid)])
    answer = standing.said if standing else places.short(lead) or f"{formatting.show(len(rows), 'count')} things logged"
    near = next(((said, left) for _, said, goal in some if name == "trends" and goal["target_date"] and (left := glance.left(goal, units))), None)
    next_ = [{"kind": "nearest", "words": places.cut(f"Nearest: {near[0]}, {near[1]}", places.WORDS)}] if near else []
    return [places.part(name, held.title, {"words": answer}, rows.values(), next_)] if rows or standing else []


def _moved(name: str, held, lines) -> dict:
    """{now, was, when} of a thing over the period: its figure, the first one, and the day of that."""
    now, went = held.now.get(name), held.went.get(name)
    if went and went.ends:
        was, to, when = went.ends
        return {"now": to, "was": was, "when": when}
    if now is None:
        return {}
    first = next((point for one in lines.get(name, ())[:1] for point in one["points"] if point[1] is not None), None)
    if first is None or pieces.piece(name.partition(":")[0]).daily != "level" or first[3] == now.day:
        return {"now": now.figure}
    return {"now": now.figure, "was": places.done(first[1], now.figure["unit"], first[2]), "when": first[3]}


def _upper(text: str) -> str:
    return text[:1].upper() + text[1:]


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


def _every_mark(points: list, breaks: list[dict], spans: dict, total: bool, not_whole, period) -> tuple[list, list[dict], dict[int, bool]]:
    """What adds up, with a mark for every day or week from its first sum to its last, or for each day of a week, whose marks have their
    names: (the marks, the breaks among them, {the place of each empty mark outside a break: whether it has an entry}). spans: as _when has
    it, empty where a mark is a day. total: of what is done on some days, whose days without it are no gap. not_whole: the days with an
    entry and no figure. period: has the first day and the last."""
    held = {day: (day, number, words) for day, number, words in points if number is not None or day in spans}
    figures = [day for day, number, _ in held.values() if number is not None]
    if not figures:
        return [], [], {}
    first, last = min(figures), max(figures)
    if not spans and not total:
        logged = [*figures, *(day for day, value in not_whole.items() if value is not None)]
        first, last = (period.first, period.last) if (period.last - period.first).days < places.NAMED else (min(logged), max(logged))
        held = {mark[0]: mark for mark in places.every_day(held, first, last)}
    marks = [held[day] for day in sorted(held) if first <= day <= last]
    at = {day: place for place, (day, _, _) in enumerate(marks)}
    stops = [{**gap, "after": at[points[gap["after"]][0]]} for gap in breaks]
    said, inside, bare = {gap["after"] for gap in stops}, False, {}  # inside: in a break, whose own words say it
    for place, (day, number, _) in enumerate(marks):
        if number is not None:
            inside = place in said
        elif not inside:
            bare[place] = any(day <= on <= spans.get(day, day) for on in not_whole)
    return marks, stops, bare


def _so_far(marks: list, part, bare: dict[int, bool], name: str) -> tuple[list, list[int]]:
    """(the marks, with what was logged of a day that is not whole, the places of those). bare: as _every_mark has it: a day inside a break
    stays in it, whose words say it. Today has its figure so far already."""
    torn = [n for n, (day, number, _) in enumerate(marks) if part.get(day) is not None and (number is not None or n in bare)]
    for n in torn:
        day, number, _ = marks[n]
        if number is None:
            marks[n] = (day, float(part[day]), formatting.show(part[day], compare.quantity(name)))
    return marks, torn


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
