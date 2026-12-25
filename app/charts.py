"""Inline SVG charts for the web pages. Pure functions: a service's figures in, markup out, and a goal's quantity
asked of the service that sets it (goals.goal_quantity).

  chart_svg(chart)                    a lift's estimated max over time, its goal line and projection
  bodyweight_svg(chart)               Progress: weigh-ins, the smoothed trend, the goal line
  weight_small_svg(series, today)     Today's chart card: the smoothed weight over 4 weeks, no axis
  weight_sheet_svg(series, today)     the Weight sheet: the same line, three labelled grid lines
  eaten_small_svg(days, today)        Today's chart card: a bar a day for 7 days, the calorie target
  eaten_sheet_svg(days, today)        the Calories sheet: seven bars, each with its kcal and weekday
  goal_svg(goal, today)               Goals: the plan line, the actual line, the projection, today
  pace_svg(sessions, activity, today) an activity's page: a dot per session with its pace

and, for the page a link opens, three that take what app/pieces.py's Reads hold (see "the page of a link" below):

  strips_svg(strips, first, last)     one row of dates, a strip over it for each thing
  bars_svg(groups)                    a bar for each side or group of a comparison
  body_figure(groups, title)          the words and the shades of the body in _figure.html

The two framed charts (chart_svg, bodyweight_svg) also draw graph paper under the plot and the slider at rest
(contract drawn-chart-card.md): a thin line at the latest point and its read-out above the plot, the goal's
words ending short of that line.

Units (contract units.md R17). Each chart of a weight, a distance or a pace takes units, the person's (None is kg
and km), and is drawn in the shown unit: every point, the goal line and the projection are placed by
formatting.convert, the tick lists are the same (KG_STEPS serves lb), and every label is in that unit. A tick is
already a number in the shown unit, so its label is show(unit=False) with no units; every figure from the data is
show(stored, units=units), never a converted number. A goal of a weight takes its word from unit_word, never from
its stored unit, which stays "kg".

The data comes from app.services: progress (lift_chart, bodyweight_chart), get_trends, get_days,
goal_charts and get_cardio. Every chart is one <svg> with role="img", a <title> and a <desc> that state
its figures, so it reads without the picture. Text from the data is escaped. Colours, strokes, text
sizes and motion come from the stylesheet, through the class names: no style attribute, no script, no
outside reference. Every series line carries pathLength="1", which the stylesheet draws in once on load.

Every number and date goes through app.formatting, with a plain space before a unit (text inside an
SVG): show, with unit=False on an axis tick, and day. today is the person's own date, for the date
form, and a point dated after it counts as today (section E1). A chart with too little to draw returns
empty markup, and the page says why in its own words.

A line over time is made by one function, _line, for every drawing here: it breaks where the record does, and its height
holds at least LEAST_CHANGES of the least change that matters, so a small wobble looks small. A stretch of one day is a dot.

Text never leaves the canvas. Each margin is worked out from the widest label it holds, at the text
size the stylesheet sets on a phone (AXIS, SMALL_AXIS chart units), the largest a chart's text is
drawn at in its own units. A label is placed by its estimated width, and labels that would collide give
way, the latest keeping its own.
"""

import math
import re
from datetime import date, timedelta
from fractions import Fraction

from markupsafe import Markup, escape

from app import chance, day_rules, exercises, formatting, pieces
from app.services import fields, goals

SVG_NS = "http://www.w3.org/2000/svg"

# Text size in chart units: the stylesheet's svg.chart .axis and svg.chart.small .axis on a phone, the
# largest any chart text is drawn at. tests/test_css.py holds the stylesheet to these.
AXIS = 15
SMALL_AXIS = 30
# A character's width in ems, by kind, at least IBM Plex Sans 400's widest of each kind as measured
# 2026-12-02 (digits 0.6, narrow 0.4, capitals 0.71, lower case 0.58): figures are tabular. M, W, m and w
# are wider than other letters (Plex's W is 0.9 em), so they take their own width. Text set at 600 and up
# is a little wider.
EMS = {"digit": 0.6, "narrow": 0.4, "upper": 0.71, "lower": 0.58, "wide": 0.94}
WIDE = frozenset("MWmw")
BOLDER = 1.06
ROOM = 4  # headroom beyond a label's estimated width
GAP = 6   # between a label and what it labels, and between two labels

# Scale steps a grid may use, in each quantity's stored unit, finest first. None finer than the
# quantity's shown step; a time in whole seconds. Past the end of a list, the steps go on growing.
KG_STEPS = (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100)
WHOLE_STEPS = (1, 2, 5, 10, 20, 50, 100)
LIFT_STEPS = (1, 2, 2.5, 5, 10, 20, 25, 50, 100)
SECOND_STEPS = tuple(s / 60 for s in (1, 2, 5, 10, 15, 20, 30, 60, 120, 300, 600, 1200))
STEPS = {"bodyweight_derived": KG_STEPS, "estimated_max": KG_STEPS, "cm": KG_STEPS, "bpm": WHOLE_STEPS,
         "goal_time": SECOND_STEPS, "pace": SECOND_STEPS}
MOST_TICKS = 5


# ---------------------------------------------------------------- the parts every chart shares

def _c(value: float) -> str:
    """A coordinate: two decimals at most, no trailing zeros. Geometry, not a figure a person reads."""
    rounded = round(float(value), 2)
    return str(int(rounded)) if rounded == int(rounded) else repr(rounded)


def _date(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def _on(d: date, today: date | None) -> date:
    """The date a point is drawn at: a point dated after today counts as today (E1)."""
    return d if today is None or d <= today else today


def _em(ch: str) -> float:
    if ch.isdigit():
        return EMS["digit"]
    if ch in " ,.:;'-":
        return EMS["narrow"]
    if ch in WIDE:
        return EMS["wide"]
    return EMS["upper"] if ch.isupper() else EMS["lower"]


def text_width(text: str, size: float = AXIS, bold: bool = False) -> float:
    """A label's estimated width in chart units."""
    return sum(_em(ch) for ch in text) * size * (BOLDER if bold else 1)


def _count(n: int, one: str, many: str) -> str:
    return f"{formatting.show(n, 'count')} {one if n == 1 else many}"


# What a figure counts, many to one. A unit is one of two things. A thing counted has a word for one of it: get_data's
# areas name theirs, and the rest are here. Any other unit is a symbol (kg, s, ms, bpm, m/s): it is the same after every
# number. A new counted thing goes here; until it does, it is written as it was handed over, and no symbol is ever cut.
COUNTED = {many.split(" ")[-1]: one.split(" ")[-1] for one, many in (area.noun for area in fields.AREAS.values())} | {
    **formatting.ONE_OF, "climbs": "climb", "workouts": "workout", "lifts": "lift", "exercises": "exercise",
    "bests": "best", "goals": "goal", "servings": "serving", "values": "value", "times": "time", "floors": "floor",
    "rounds": "round", "watts": "watt", "minutes": "minute", "hours": "hour", "weeks": "week"}


def _figure(shown: str, unit: str | None) -> str:
    """A number as it is shown, and its unit: "0.5 sets", "1 set", "1 entry", "1 set a week", "1 s", "41%". The one place
    here that joins the two when formatting.show has not. It goes by the number as written, so 1.004 is "1 set"."""
    if not unit:
        return shown
    if unit == "%":
        return f"{shown}%"
    return f"{shown} {formatting.counted(shown, unit, COUNTED)}"


def _svg_open(element_id: str, title: str, desc: str, width: int, height: int, small: bool = False) -> list[str]:
    """The opening tag, title and description. Every piece of text, the element id included, is escaped."""
    eid = escape(element_id)
    tid, did = f"{eid}-title", f"{eid}-desc"
    kind = "chart small" if small else "chart"
    return [f'<svg class="{kind}" id="{eid}" viewBox="0 0 {width} {height}" role="img" '
            f'aria-labelledby="{tid} {did}" xmlns="{SVG_NS}">',
            f'<title id="{tid}">{escape(title)}</title>', f'<desc id="{did}">{escape(desc)}</desc>']


def _close(out: list[str]) -> Markup:
    out.append("</svg>")
    return Markup("\n".join(out))


def _steps(steps: tuple):
    """The steps in order, then on past the last: times 2, 5 and 10, and so on."""
    yield from steps
    base = steps[-1]
    for _ in range(12):
        for m in (2, 5, 10):
            yield base * m
        base *= 10


def _ticks(lo: float, hi: float, steps: tuple, most: int = MOST_TICKS) -> list[float]:
    """Evenly spaced scale marks, the outer two enclosing lo to hi: the finest step that needs at most
    `most` marks. Never more than `most`."""
    lo, hi = min(lo, hi), max(lo, hi)
    for step in _steps(steps):
        start = math.floor(lo / step + 1e-9) * step
        end = math.ceil(hi / step - 1e-9) * step
        if end - start < step / 2:
            end = start + step
        count = int(round((end - start) / step)) + 1
        if count <= most:
            return [round(start + n * step, 6) for n in range(count)]
    return [lo, hi]


def _three_ticks(lo: float, hi: float, steps: tuple) -> list[float]:
    """Exactly three scale marks, evenly spaced, enclosing lo to hi: the finest step that reaches."""
    for step in _steps(steps):
        start = math.floor(min(lo, hi) / step + 1e-9) * step
        if start + 2 * step >= max(lo, hi) - 1e-9:
            return [round(start + n * step, 6) for n in range(3)]
    return [lo, (lo + hi) / 2, hi]


def _scale(lo: float, hi: float, top: float, bottom: float):
    """value -> y, with lo at the bottom and hi at the top."""
    span = (hi - lo) or 1.0

    def y(v: float) -> float:
        return bottom - (v - lo) / span * (bottom - top)

    return y


def _dates(first: date, last: date, left: float, right: float):
    """date -> x, from first at the left to last at the right."""
    span = max((last - first).days, 1)

    def x(d: date) -> float:
        return left + (d - first).days / span * (right - left)

    return x


LEAST_CHANGES = 4  # a line's height holds this many of its thing's least changes that matter


def _covers(low, high, small) -> tuple:
    """The two ends of a scale that holds at least LEAST_CHANGES of the least change that matters, with the figures in its
    middle, so that a small wobble is never drawn as a large one."""
    short = LEAST_CHANGES * float(small or 0) - float(high - low)
    return (float(low) - short / 2, float(high) + short / 2) if short > 0 else (low, high)


def _line(points, small=None, beside=()) -> tuple[list[list], tuple]:
    """What every line over time is drawn by: the stretches between its gaps, and the two ends of its height (_covers).
    points: (day, figure, ...) in order, a figure of None a gap. beside: the figures drawn with it, a goal's or a plan's."""
    runs: list[list] = [[]]
    for p in points:
        if p[1] is None:
            runs.append([])
        else:
            runs[-1].append(p)
    figures = [p[1] for run in runs for p in run] + list(beside)
    return [run for run in runs if run], _covers(min(figures), max(figures), small)


def _broken(points: list) -> list:
    """A line's points with a gap wherever its days break off (day_rules.runs)."""
    starts, out = {run[0] for run in day_rules.runs(p[0] for p in points)[1:]}, []
    for p in points:
        if p[0] in starts:
            starts.remove(p[0])
            out.append((p[0], None))
        out.append(p)
    return out


def _usual(points: list) -> Fraction:
    """The usual figure of a line, which a least change that matters may be a part of (chance.small)."""
    held = [Fraction(p[1]) for p in points if p[1] is not None]
    return sum(held) / len(held)


def _tick_labels(ticks: list[float], quantity: str, unit: str | None) -> list[str]:
    """Each tick's label at the quantity's shown step. The unit is named once, on the top tick."""
    labels = [formatting.show(v, quantity, unit=False) for v in ticks]
    if unit:
        labels[-1] = _figure(labels[-1], unit)
    return labels


def _margin(labels: list[str], size: float = AXIS) -> float:
    """The room a column of end-anchored labels needs, with the gap to the plot."""
    return max(text_width(t, size) for t in labels) + GAP + ROOM


def _grid(out: list[str], ticks: list[float], labels: list[str], y, left: float, right: float) -> None:
    """A grid line and its label at each tick, the labels end-anchored at the plot's left edge."""
    for v, label in zip(ticks, labels):
        out.append(f'<line class="grid" x1="{_c(left)}" x2="{_c(right)}" y1="{_c(y(v))}" y2="{_c(y(v))}" />')
        out.append(f'<text class="axis end" x="{_c(left - GAP)}" y="{_c(y(v) + AXIS / 3)}">{escape(label)}</text>')


def _box(text: str, centre: float, width: float, size: float = AXIS, bold: bool = False,
         start: float = ROOM / 2) -> tuple[float, float]:
    """A label's left and right edge, centred on `centre` where it fits, held inside start to width."""
    w = text_width(text, size, bold)
    left = min(max(centre - w / 2, start), width - w - ROOM / 2)
    return left, left + w


def _label(out: list[str], cls: str, text: str, box: tuple[float, float], y: float) -> None:
    """A label written start-anchored at its box's left edge."""
    out.append(f'<text class="{cls}" x="{_c(box[0])}" y="{_c(y)}">{escape(text)}</text>')


def _end_dates(out: list[str], first: tuple[date, float], last: tuple[date, float], y_text: float,
               width: float, today: date) -> None:
    """The first date under the plot's left end and the last under its right end, each inside the
    canvas. When they would meet, or are one date, only the last is written."""
    first_text, last_text = formatting.day(first[0], today), formatting.day(last[0], today)
    w_first, w_last = text_width(first_text), text_width(last_text)
    left_box = (max(first[1], ROOM / 2), max(first[1], ROOM / 2) + w_first)
    right_edge = min(max(last[1], w_last + ROOM / 2), width - ROOM / 2)
    right_box = (right_edge - w_last, right_edge)
    if first[0] != last[0] and left_box[1] + GAP <= right_box[0]:
        _label(out, "axis", first_text, left_box, y_text)
    _label(out, "axis", last_text, right_box, y_text)


def _points(pairs) -> str:
    return " ".join(f"{_c(x)},{_c(y)}" for x, y in pairs)


def _box_of(text: str, x: float, y: float, anchor: str = "start", bold: bool = True) -> tuple:
    """A label's box (left, right, top, bottom) at AXIS size, as it is written: its left edge, or its right with
    anchor "end"."""
    w = text_width(text, AXIS, bold)
    left = x - w if anchor == "end" else x
    return left, left + w, y - 0.75 * AXIS, y + 0.25 * AXIS


def _apart(a: tuple, b: tuple) -> bool:
    return a[1] <= b[0] or b[1] <= a[0] or a[3] <= b[2] or b[3] <= a[2]


PAPER_MAX = 40  # a paper square is at most this tall, in chart units


def _drawn(out: list[str], runs: list, cls: str = "series") -> None:
    """A line of its own for each stretch, from the places of its points: a stretch of one has its dot alone."""
    out += [f'<polyline class="{cls}" pathLength="1" points="{_points(run)}" />' for run in runs if len(run) > 1]


def _paper(out: list[str], ticks: list, y, left: float, right: float) -> None:
    """Graph paper under the plot, drawn by the chart so it lines up: a row line on every key and evenly between
    keys, columns of the nearest width that fills the plot exactly, so no square is cut at an edge."""
    top, bottom = y(ticks[-1]), y(ticks[0])
    gap = (bottom - top) / (len(ticks) - 1)
    pitch = gap
    while pitch > PAPER_MAX:  # the gap between keys, halved until a square fits
        pitch /= 2
    rows = round((bottom - top) / pitch)
    cols = max(1, round((right - left) / pitch))
    step = (right - left) / cols
    d = [f"M{_c(left)} {_c(top + i * pitch)}H{_c(right)}" for i in range(rows + 1)]
    d += [f"M{_c(left + j * step)} {_c(top)}V{_c(bottom)}" for j in range(cols + 1)]
    out.append(f'<path class="paper" d="{"".join(d)}" />')


READOUT_GAP = 8  # the goal's words end this far short of the slider's line


def _readout(text: str, at_x: float, left: float, width: float, baseline: float) -> tuple:
    """The slider's read-out at rest: its words centred over the latest point's x where they fit, held between the
    plot's left edge (so it never meets the tick labels) and 8 units inside the canvas' right edge. Its box."""
    w = text_width(text, AXIS, bold=True)
    x0 = min(max(at_x - w / 2, left), width - 2 * ROOM - w)  # clear of the edge, halo included
    return _box_of(text, x0, baseline)


def _rest(out: list[str], text: str, at_x: float, box: tuple, bottom: float) -> None:
    """The slider at rest: the read-out's words, and a thin line from under them down to the lowest key."""
    out.append(f'<line class="scrub" x1="{_c(at_x)}" x2="{_c(at_x)}" y1="{_c(box[3] + 2)}" y2="{_c(bottom)}" />')
    # Anchored where the words were held, so smaller text on a laptop stays by the line: centred on it, or with
    # the box's edge that the clamp set.
    mid = (box[0] + box[1]) / 2
    if abs(mid - at_x) < 0.01:
        cls, x = "readout mid", at_x
    elif mid < at_x:
        cls, x = "readout end", box[1]
    else:
        cls, x = "readout", box[0]
    out.append(f'<text class="{cls}" x="{_c(x)}" y="{_c(box[3] - 0.25 * AXIS)}">{escape(text)}</text>')


def _goal_words(out: list[str], words: str, y_line: float, above: float, at_x: float, left: float, right: float,
                readout: tuple) -> None:
    """The goal line's words, ending READOUT_GAP short of the slider's line at the latest point. Where they would
    pass the plot's left edge, they start READOUT_GAP past the line instead, or, with no room there either, end at
    the plot's right edge. Above the goal line, or under it where they would meet the read-out (a goal on the top
    key)."""
    w = text_width(words, AXIS, bold=True)
    if at_x - READOUT_GAP - w >= left:
        x, anchor = at_x - READOUT_GAP, "end"
    elif at_x + READOUT_GAP + w <= right:
        x, anchor = at_x + READOUT_GAP, "start"
    else:
        x, anchor = right, "end"
    y = y_line - above
    halo = 0.15 * AXIS  # the read-out's paper edge reaches this far past its words
    held = (readout[0] - halo, readout[1] + halo, readout[2] - halo, readout[3] + halo)
    if not _apart(_box_of(words, x, y, anchor), held):
        y = y_line + 0.75 * AXIS + above
    cls = "goal-label end" if anchor == "end" else "goal-label"
    out.append(f'<text class="{cls}" x="{_c(x)}" y="{_c(y)}">{escape(words)}</text>')


def _goal_weight(value, units=None) -> str:
    """A goal's target weight, as entered, in the person's unit: "100 kg", "220.45 lb"."""
    return _figure(formatting.show(value, "weight_target", units=units), formatting.unit_word("weight", units))


# ---------------------------------------------------------------- a lift: estimated max over time

LIFT_W, LIFT_H = 360, 200
LIFT_TOP, LIFT_BOTTOM = 30, 166


def chart_svg(chart: dict | None, element_id: str = "progress-chart", today: date | None = None,
              units=None) -> Markup:
    """Estimated max per session for one lift, a horizontal goal line at the target, and the
    projection as a dotted line from the latest point to the projected value at the goal date. A lift
    page's chart card. units: the person's; the chart is drawn in its weight unit.

    chart: {lift, points [{date, value}], latest {date, value}, goal {target_kg, target_date, status,
    projected} | None}, or None (renders nothing). A goal date already passed draws no projection, and
    then the desc names none. A projection far outside the data is held inside the plot instead of
    stretching it; the desc keeps its figure.
    """
    if not chart or not chart.get("points"):
        return Markup("")
    def shown(v: float) -> float:  # a stored kg in the unit the chart is drawn in
        return formatting.convert(v, "estimated_max", units)

    raw = [(_date(p["date"]), float(p["value"])) for p in chart["points"]]
    today = _date(today) if today else max(d for d, _ in raw)
    pts = sorted(((_on(d, today), shown(v), d, v) for d, v in raw), key=lambda p: p[0])
    goal = chart.get("goal") or None
    stored_target = float(goal["target_kg"]) if goal and goal.get("target_kg") is not None else None
    target = shown(stored_target) if stored_target is not None else None
    goal_date = _date(goal["target_date"]) if goal and goal.get("target_date") else None
    projected = shown(float(goal["projected"])) if goal and goal.get("projected") is not None else None

    if goal_date is not None and goal_date <= pts[-1][0]:
        projected = None  # the goal date has passed: nothing left to project
    drawn = projected is not None and goal_date is not None
    first = pts[0][0]
    last = max([pts[-1][0]] + ([goal_date] if drawn else []))
    # The y-range comes from the sessions and the target; a wild projection is held inside it, not followed.
    runs, (lo, hi) = _line(_broken(pts), chance.small("lift", _usual(pts)), () if target is None else (target,))
    pad = (hi - lo) * 0.1
    ticks = _ticks(max(0.0, lo - pad), hi + pad, LIFT_STEPS)
    labels = _tick_labels(ticks, "estimated_max", formatting.unit_word("weight", units))
    left, right = _margin(labels), LIFT_W - ROOM
    if drawn:
        projected = min(max(projected, ticks[0]), ticks[-1])
    y = _scale(ticks[0], ticks[-1], LIFT_TOP, LIFT_BOTTOM)
    x = _dates(first, last, left + 6, right - 6)

    latest = chart["latest"]
    n = len(pts)
    span = (f"on {formatting.day(raw[0][0], today)}" if n == 1 else
            f"from {formatting.day(raw[0][0], today)} to {formatting.day(raw[-1][0], today)}")
    desc = (f"{_count(n, 'session', 'sessions')} {span}. "
            f"Latest {formatting.show(latest['value'], 'estimated_max', units=units)} on "
            f"{formatting.day(latest['date'], today)}.")
    if goal:
        desc += (f" Goal {_goal_weight(goal['target_kg'], units)} by {formatting.day(goal['target_date'], today)}: "
                 f"{goal['status']}")
        desc += f", projected {formatting.show(goal['projected'], 'estimated_max', units=units)}." if drawn else "."
    out = _svg_open(element_id, f"Estimated max over time: {chart['lift']}", desc, LIFT_W, LIFT_H)
    _paper(out, ticks, y, left, right)
    _grid(out, ticks, labels, y, left, right)
    axis_x = _dates(first, last, left, right)
    _end_dates(out, (first, axis_x(first)), (last, axis_x(last)), LIFT_H - 8, LIFT_W, today)
    # The slider at rest at the latest session, wherever it stands: with a dated goal the plot runs on past it.
    at_x = x(pts[-1][0])
    said = (f"{formatting.show(pts[-1][3], 'estimated_max', units=units)}, "
            f"{formatting.day(pts[-1][2], today)}")
    readout = _readout(said, at_x, left, LIFT_W, LIFT_TOP - 8)
    if target is not None:
        out.append(f'<line class="goal" x1="{_c(left)}" x2="{_c(right)}" y1="{_c(y(target))}" y2="{_c(y(target))}" />')
        _goal_words(out, f"Goal {_goal_weight(stored_target, units)}", y(target), 6, at_x, left, right, readout)
    _rest(out, said, at_x, readout, y(ticks[0]))
    if drawn:
        out.append(f'<line class="projection" x1="{_c(x(pts[-1][0]))}" y1="{_c(y(pts[-1][1]))}" '
                   f'x2="{_c(x(goal_date))}" y2="{_c(y(projected))}" stroke-dasharray="1 6" />')
    _drawn(out, [[(x(p[0]), y(p[1])) for p in run] for run in runs])
    for i, (d, v, real, stored) in enumerate(pts):
        kind, r = ("dot is-latest", 4) if i == n - 1 else ("dot", 3)
        out.append(f'<circle class="{kind}" cx="{_c(x(d))}" cy="{_c(y(v))}" r="{r}"><title>'
                   f'{formatting.day(real, today)}: {formatting.show(stored, "estimated_max", units=units)}'
                   '</title></circle>')
    return _close(out)


# ---------------------------------------------------------------- Progress: body weight

BW_W, BW_H = 360, 214
BW_TOP, BW_BOTTOM = 30, 172


def bodyweight_svg(chart: dict | None, element_id: str = "bodyweight-chart", today: date | None = None,
                   units=None) -> Markup:
    """A red dot per weigh-in, the latest larger, the smoothed trend as a line, labelled grid lines in whole kg (or whole lb),
    the first and last date, and a horizontal goal line at the target. Progress' Body weight card.

    chart: progress.bodyweight_chart: {points [{date, kg, smoothed[, weigh_ins]}], latest {date, kg}, goal {target_kg,
    target_date} | None}, or None. Renders nothing under two weigh-ins. The line joins each point's
    smoothed value; points without one are left out of the line, and a line needs two. A point with weigh_ins is the
    average of that many, and is said as one: the count in the desc is of weigh-ins, never of days.
    """
    if not chart or len(chart.get("points") or []) < (1 if chart.get("daily") else 2):
        return Markup("")
    def shown(v: float) -> float:  # a stored kg in the unit the chart is drawn in
        return formatting.convert(v, "weigh_in", units)

    raw = [(_date(p["date"]), float(p["kg"]), p.get("smoothed")) for p in chart["points"]]
    today = _date(today) if today else max(d for d, _, _ in raw)
    several = {_date(p["date"]): p["weigh_ins"] for p in chart["points"] if p.get("weigh_ins", 1) > 1}

    def figure(kg: float, d: date) -> str:  # a dot's figure in words
        words = formatting.show(kg, "weigh_in", units=units)
        return f"{words}, average of {formatting.show(several[d], 'count')}" if d in several else words

    rows = sorted(((_on(d, today), kg, sm, d) for d, kg, sm in raw), key=lambda r: r[0])
    pts = [(d, shown(kg), real, kg) for d, kg, _, real in rows]
    smooth = [(d, shown(float(sm)), float(sm)) for d, _, sm, _ in rows if sm is not None]
    goal = chart.get("goal") or None
    stored_target = float(goal["target_kg"]) if goal and goal.get("target_kg") is not None else None
    target = shown(stored_target) if stored_target is not None else None
    first, last = pts[0][0], pts[-1][0]
    beside = [v for _, v, _, _ in pts] + ([target] if target is not None else [])
    runs, ends = _line(_broken(smooth), chance.small("weight", _usual(pts)), beside)
    ticks = _ticks(*ends, WHOLE_STEPS)
    labels = _tick_labels(ticks, "bodyweight_derived", formatting.unit_word("weight", units))
    left, right = _margin(labels), BW_W - ROOM
    y = _scale(ticks[0], ticks[-1], BW_TOP, BW_BOTTOM)
    x = _dates(first, last, left + 6, right - 6)

    latest = chart["latest"]
    counted = _count(len(pts) - len(several) + sum(several.values()), "weigh-in", "weigh-ins")
    if several:
        counted += f" on {_count(len(pts), 'day', 'days')}, each day's averaged,"
    desc = (f"{counted} from {formatting.day(raw[0][0], today)} to "
            f"{formatting.day(raw[-1][0], today)}. "
            f"Latest {'weigh-in ' if several else ''}{formatting.show(latest['kg'], 'weigh_in', units=units)} on "
            f"{formatting.day(latest['date'], today)}.")
    if len(smooth) > 1:
        desc += (" The line is the smoothed trend, now "
                 f"{formatting.show(smooth[-1][2], 'bodyweight_derived', units=units)}.")
    if target is not None:
        desc += f" Goal {_goal_weight(stored_target, units)}" + (
            f" by {formatting.day(goal['target_date'], today)}." if goal.get("target_date") else ".")
    out = _svg_open(element_id, "Body weight over time", desc, BW_W, BW_H)
    _paper(out, ticks, y, left, right)
    _grid(out, ticks, labels, y, left, right)
    axis_x = _dates(first, last, left, right)
    _end_dates(out, (first, axis_x(first)), (last, axis_x(last)), BW_H - 8, BW_W, today)
    at_x = x(pts[-1][0])
    said = f"{figure(pts[-1][3], pts[-1][2])}, {formatting.day(pts[-1][2], today)}"
    readout = _readout(said, at_x, left, BW_W, BW_TOP - 8)
    if target is not None:
        out.append(f'<line class="goal" x1="{_c(left)}" x2="{_c(right)}" y1="{_c(y(target))}" y2="{_c(y(target))}" />')
        _goal_words(out, f"Goal {_goal_weight(stored_target, units)}", y(target), 7, at_x, left, right, readout)
    _rest(out, said, at_x, readout, y(ticks[0]))
    for i, (d, v, real, stored) in enumerate(pts):
        kind, r = ("dot weigh-in is-latest", 4) if i == len(pts) - 1 else ("dot weigh-in", 3)
        out.append(f'<circle class="{kind}" cx="{_c(x(d))}" cy="{_c(y(v))}" r="{r}"><title>'
                   f'{formatting.day(real, today)}: {figure(stored, real)}'
                   '</title></circle>')
    _drawn(out, [[(x(p[0]), y(p[1])) for p in run] for run in runs], "series smoothed")
    return _close(out)


# ---------------------------------------------------------------- Today: the smoothed weight, 4 weeks

def _smoothed(series, today: date, units=None) -> list[tuple[date, float, date, float]]:
    """(drawn date, smoothed in the shown unit, real date, smoothed as stored), in drawn order: a point after
    today counts as today."""
    rows = [(_on(_date(p["date"]), today), formatting.convert(float(p["smoothed"]), "bodyweight_derived", units),
             _date(p["date"]), float(p["smoothed"]))
            for p in series or [] if p.get("smoothed") is not None]
    return sorted(rows, key=lambda r: r[0])


def _weight_desc(line, today: date, units=None) -> str:
    (_, _, d1, v1), (_, _, d2, v2) = line[0], line[-1]
    return (f"Smoothed body weight over the last 4 weeks, from "
            f"{formatting.show(v1, 'bodyweight_derived', units=units)} on {formatting.day(d1, today)} to "
            f"{formatting.show(v2, 'bodyweight_derived', units=units)} on {formatting.day(d2, today)}.")


def _weight_line(out: list[str], runs: list, x, y, base: float, r: float) -> None:
    """Today's smoothed weight: each stretch with the area under it, down to base (decorative: the line carries the
    figures), a dot for a stretch of one, and the end dot, of radius r."""
    placed = [[(x(p[0]), y(p[1])) for p in run] for run in runs]
    for run in placed:
        if len(run) > 1:
            under = " ".join(f"L{_c(at)},{_c(up)}" for at, up in run)
            out.append(f'<path class="area" d="M{_c(run[0][0])},{_c(base)} {under} L{_c(run[-1][0])},{_c(base)} Z" />')
        elif run is not placed[-1]:
            out.append(f'<circle class="dot" cx="{_c(run[0][0])}" cy="{_c(run[0][1])}" r="{_c(r / 2)}" />')
    _drawn(out, placed, "series smoothed")
    end = placed[-1][-1]
    out.append(f'<circle class="dot end-dot" cx="{_c(end[0])}" cy="{_c(end[1])}" r="{_c(r)}" />')


SMALL_W, SMALL_WEIGHT_H = 320, 132


def weight_small_svg(series: list | None, today: date, element_id: str = "chart-weight-4w", units=None) -> Markup:
    """The Today chart card "Weight": the smoothed line over the last 28 days, the area under it and
    the end dot. No axis.

    series: get_trends bodyweight.series, [{date, kg, smoothed}], the weigh-ins of the last 28 days,
    oldest first. Empty under two smoothed points: the page says "No weigh-ins in the last 28 days."
    or "One weigh-in in the last 28 days. The chart starts from the second one.", or of several on one day,
    "2 weigh-ins in the last 28 days, all on one day. The chart starts from the second day."
    """
    today = _date(today)
    line = _smoothed(series, today, units)
    if len(line) < 2:
        return Markup("")
    runs, ends = _line(_broken(line), chance.small("weight", _usual(line)))
    y = _scale(*ends, 23, 101)
    x = _dates(line[0][0], line[-1][0], 8, SMALL_W - 8)
    out = _svg_open(element_id, "Weight, last 4 weeks", _weight_desc(line, today, units), SMALL_W, SMALL_WEIGHT_H,
                    small=True)
    _weight_line(out, runs, x, y, SMALL_WEIGHT_H - 4, 7)
    return _close(out)


SHEET_W, SHEET_WEIGHT_H = 360, 176
SHEET_TOP, SHEET_BOTTOM = 16, 146


def weight_sheet_svg(series: list | None, today: date, element_id: str = "chart-weight-sheet",
                     units=None) -> Markup:
    """The Weight sheet's "Smoothed weight": the same line and area, three labelled grid lines, the
    first and last date. series and the empty case as weight_small_svg."""
    today = _date(today)
    line = _smoothed(series, today, units)
    if len(line) < 2:
        return Markup("")
    runs, ends = _line(_broken(line), chance.small("weight", _usual(line)))
    ticks = _three_ticks(*ends, KG_STEPS)
    labels = _tick_labels(ticks, "bodyweight_derived", formatting.unit_word("weight", units))
    left, right = _margin(labels), SHEET_W - ROOM
    y = _scale(ticks[0], ticks[-1], SHEET_TOP, SHEET_BOTTOM)
    x = _dates(line[0][0], line[-1][0], left, right - 4)
    out = _svg_open(element_id, "Weight, last 4 weeks", _weight_desc(line, today, units), SHEET_W, SHEET_WEIGHT_H)
    _grid(out, ticks, labels, y, left, right)
    _end_dates(out, *((day, x(day)) for day in (line[0][0], line[-1][0])), SHEET_WEIGHT_H - 6, SHEET_W, today)
    _weight_line(out, runs, x, y, SHEET_BOTTOM, 4)
    return _close(out)


# ---------------------------------------------------------------- Today: eaten a day, 7 days
# A day has food when its kcal is not null (E2): 0 kcal is food. A bar is drawn only above 0.

def _week(days: list | None) -> list[tuple[date, int | None]]:
    """The last 7 of get_days' days, as (date, kcal or None), oldest first."""
    return [(_date(d["date"]), d.get("kcal")) for d in (days or [])[-7:]]


def _has_food(week) -> bool:
    return any(kcal is not None for _, kcal in week)


def _goal_spans(days: list | None, target: float | None) -> list[tuple[int, int, float | None]]:
    """(first, last, the calorie target) of each stretch of the 7 days with one target, by their places. A day carries
    its own target_kcal once the target changed (trends.get_days); one that does not has today's, target."""
    had = [(day or {}).get("target_kcal", target) for day in (days or [])[-7:]]
    spans: list = []
    for n, kcal in enumerate([target] * (7 - len(had)) + had):
        if spans and spans[-1][2] == kcal:
            spans[-1] = (spans[-1][0], n, kcal)
        else:
            spans.append((n, n, kcal))
    return spans


def _eaten_desc(week: list[tuple[date, int | None]], today: date, target: float | None, spans=()) -> str:
    said = ["Calories eaten each day, last 7 days."]
    for d, kcal in week:
        said.append(f"{formatting.day(d, today)}: " + (formatting.show(kcal, "kcal") if kcal is not None
                                                        else "no food logged") + ".")
    if len(spans) > 1:  # the target changed in these days: each stretch by its last day
        was = [formatting.show(kcal, "kcal") if kcal else "none" for _, _, kcal in spans]
        said.append("Calorie target " + ", then ".join(
            [f"{text} to {formatting.day(week[last][0], today)}" for (_, last, _), text in zip(spans[:-1], was)]
            + [was[-1]]) + ".")
    elif target is not None:
        said.append(f"Calorie target {formatting.show(target, 'kcal')}.")
    return " ".join(said)


def _bars(out: list[str], week, y, slot: float, bar_w: float, base: float, radius: float, today: date) -> list:
    """One rect per day above 0 kcal, today's bright. Returns each day's (centre x, kcal or None)."""
    centres = []
    out.append('<g class="bars">')
    for n, (d, kcal) in enumerate(week):
        centre = slot * n + slot / 2
        centres.append((centre, kcal))
        if kcal is None or kcal <= 0:
            continue  # no bar: no food, or food at 0 kcal
        kind = "bar is-today" if d == today else "bar"
        top = y(kcal)
        out.append(f'<rect class="{kind}" x="{_c(centre - bar_w / 2)}" y="{_c(top)}" width="{_c(bar_w)}" '
                   f'height="{_c(base - top)}" rx="{_c(radius)}" />')
    out.append("</g>")
    return centres


SMALL_EATEN_H = 150


def eaten_small_svg(days: list | None, today: date, target_kcal: float | None = None,
                    element_id: str = "chart-calories-7d") -> Markup:
    """The Today chart card "Eaten a day": one bar per day for 7 days, today's bright, a one-letter day
    under each, and a dotted goal line at the calorie target when one is set, each day at the target it had. A day
    with no food has no bar.

    days: trends.get_days days, [{date, kcal | null, ...}] (28, oldest first): the last 7 are drawn.
    target_kcal: get_trends calories.target_kcal. Empty when every one of the 7 days has kcal null: the
    page says "No food logged in the last 7 days."
    """
    today = _date(today)
    week = _week(days)
    if not _has_food(week):
        return Markup("")
    spans = _goal_spans(days, target_kcal)
    hi = max([kcal or 0 for _, kcal in week] + [kcal for _, _, kcal in spans if kcal]) or 1
    base = 112
    y = _scale(0, hi, 12, base)
    out = _svg_open(element_id, "Calories, last 7 days", _eaten_desc(week, today, target_kcal, spans),
                    SMALL_W, SMALL_EATEN_H, small=True)
    centres = _bars(out, week, y, SMALL_W / 7, 28.3, base, 7, today)
    for (centre, _), (d, _) in zip(centres, week):
        kind = "axis mid is-today" if d == today else "axis mid"
        out.append(f'<text class="{kind}" x="{_c(centre)}" y="{SMALL_EATEN_H - 9}">{formatting.weekday_letter(d)}</text>')
    slot = SMALL_W / 7
    for first, last, kcal in spans:
        if kcal:
            left, right = 4 if first == 0 else _c(slot * first), SMALL_W - 4 if last == 6 else _c(slot * (last + 1))
            out.append(f'<line class="goal" x1="{left}" x2="{right}" y1="{_c(y(kcal))}" y2="{_c(y(kcal))}" />')
    return _close(out)


SHEET_EATEN_H = 196


def eaten_sheet_svg(days: list | None, today: date, element_id: str = "chart-calories-sheet") -> Markup:
    """The Calories sheet's "Each day": seven bars, each with its kcal above it and its weekday under
    it. A day at 0 kcal has its figure and no bar. days and the empty case as eaten_small_svg."""
    today = _date(today)
    week = _week(days)
    if not _has_food(week):
        return Markup("")
    hi = max(kcal or 0 for _, kcal in week) or 1
    base = 168
    y = _scale(0, hi, 32, base)
    out = _svg_open(element_id, "Calories, last 7 days", _eaten_desc(week, today, None), SHEET_W, SHEET_EATEN_H)
    centres = _bars(out, week, y, SHEET_W / 7, 28.8, base, 4, today)
    for (centre, _), (d, _) in zip(centres, week):
        kind = "axis mid is-today" if d == today else "axis mid"
        out.append(f'<text class="{kind}" x="{_c(centre)}" y="{SHEET_EATEN_H - 6}">{formatting.weekday(d)}</text>')
    # Each day's figure over its bar. Figures too wide to sit side by side give way, today's keeping its own.
    figures = [(n, formatting.show(kcal, "kcal", unit=False), centre, kcal)
               for n, (centre, kcal) in enumerate(centres) if kcal is not None]
    boxes = [_box(text, centre, SHEET_W, bold=True) for _, text, centre, _ in figures]
    for i in sorted(_give_way(boxes)):
        _, text, _, kcal = figures[i]
        _label(out, "axis value", text, boxes[i], y(kcal) - 8)
    return _close(out)


# ---------------------------------------------------------------- Goals: a goal's path

GOAL_W, GOAL_H = 360, 204
GOAL_TOP, GOAL_BOTTOM = 36, 168


def goal_quantity(goal: dict) -> str:
    """The quantity a goal's figures are shown at (section C): the service's own, goals.goal_quantity of the goal's
    kind and unit. One the service does not know raises, as get_goals does."""
    return goals.goal_quantity(goal.get("kind"), goal.get("unit"))


def _weighed(goal: dict) -> bool:
    """A goal of a weight: a lift or body weight goal, shown in the person's weight unit (its stored unit is kg)."""
    return goal.get("kind") in goals.ROUNDED


def _goal_unit(goal: dict, units=None) -> str | None:
    """The unit a goal's figure carries after it, or None for a time (m:ss carries no unit)."""
    if goal_quantity(goal) == "goal_time":
        return None
    return formatting.unit_word("weight", units) if _weighed(goal) else goal.get("unit")


def _goal_figure(value, goal: dict, units=None) -> str:
    return formatting.show(value, goal_quantity(goal), units=units)


def _goal_target(goal: dict, units=None) -> str:
    """The target as entered, by the goal unit: "77 kg", "84 cm", a time in m:ss. A weight in the person's unit."""
    if goal_quantity(goal) == "goal_time":
        return formatting.show(goal["target_value"], "goal_time")
    if _weighed(goal):
        return _goal_weight(goal["target_value"], units)
    return _figure(formatting.show(goal["target_value"], "goal_target"), goal.get("unit"))


def _goal_rate(value, goal: dict, units=None) -> str:
    """A pace a week: "-0.25 kg a week", or a time's "-19 seconds a week". A weight in the person's unit."""
    if goal_quantity(goal) == "goal_time":
        return formatting.show(value, "time_pace")
    if _weighed(goal):
        weight = formatting.unit_word("weight", units)
        return f"{_figure(formatting.show(value, 'weight_rate', units=units), weight)} a week"
    return f"{_figure(formatting.show(value, 'rate'), goal.get('unit'))} a week"


def _goal_desc(goal: dict, today: date, units=None) -> str:
    """The start, then the goal's own plan_line as the service wrote it (it carries the close-call
    rules of section D: on the line, widened figures, an ended line), then the target, the paces and when it
    may be reached, the goal's projected_note as written. With no plan_line there is nothing logged, and no now figure
    is given."""
    said = [f"Started {_goal_figure(goal['start_value'], goal, units)} on "
            f"{formatting.day(goal['start_date'], today)}."
            if goal.get("start_value") is not None else f"Started {formatting.day(goal['start_date'], today)}."]
    said.append(goal["plan_line"] if goal.get("plan_line") else "Nothing logged yet.")
    said.append(f"Target {_goal_target(goal, units)} by {formatting.day(goal['target_date'], today)}.")
    if goal.get("needed_per_week") is not None:
        said.append(f"Needed {_goal_rate(goal['needed_per_week'], goal, units)}.")
    if goal.get("actual_per_week") is not None:
        said.append(f"So far {_goal_rate(goal['actual_per_week'], goal, units)}.")
    if goal.get("projected_note"):
        said.append(goal["projected_note"])
    elif goal.get("projected_date"):
        said.append(f"At this pace it is reached on {formatting.day(goal['projected_date'], today)}.")
    return " ".join(said)


def _projection_end(goal: dict, today: date, target_date: date) -> date | None:
    """The future end date before the cap and grid cuts, if there is a line to draw."""
    if goal.get("fit") is None or target_date < today:
        return None
    if "projected_note" in goal and not goal.get("projected_range"):
        return None  # reached, or the sentence gives no day: the chart draws no line to one
    if goal.get("projected_date"):
        end = _date(goal["projected_date"])
    elif (goal.get("projection") or {}).get("projected") is not None:
        end = target_date
    else:
        return None
    return end if end > today else None


def _projection_clip(start: float, end: float, lo: float, hi: float) -> tuple[float, float] | None:
    """The fractions of the segment at which it enters and leaves the grid."""
    change = end - start
    if change == 0:
        return (0.0, 1.0) if lo <= start <= hi else None
    enter, leave = sorted(((lo - start) / change, (hi - start) / change))
    enter, leave = max(0.0, enter), min(1.0, leave)
    return (enter, leave) if enter < leave else None


def goal_svg(goal: dict | None, today: date, element_id: str | None = None, units=None) -> Markup:
    """A goal's path, for its card on Goals: the dashed plan line from start to
    target, the actual line with a dot per point, the now figure ringed at today, the dotted projection
    along the fit from today, the today line with "Today", a target tick with its
    value, labelled grid lines, the start and target dates. One point: the plan line, one ringed dot,
    the today line. No projection without one, and a dot at its end only for the day the goal's words give.

    goal: one of goals.goal_charts' goals, unrounded: {goal_id, label, kind, unit, start_date,
    start_value, target_date, target_value, latest, needed_per_week, actual_per_week, projected_date, projected_note,
    projection {projected} | None, fit {today, per_day} | None, plan_line,
    path {plan [{date, value}], actual [{date, value}]}}.
    "Now" is the goal's latest, at today: path.actual has a point per date that has one, so it can end
    before today. The desc says the goal's plan_line as written; its own figures go through show,
    never widened. A projected date far past the target date is held at half the plan's length beyond
    it, and the grid edges cut the line along its slope. The desc keeps the real figures. units: the person's; a
    weight goal is drawn in its weight unit, a measurement or a time as stored.
    """
    if not goal or not (goal.get("path") or {}).get("plan"):
        return Markup("")
    quantity, today = goal_quantity(goal), _date(today)

    def shown(v: float) -> float:  # a stored value in the unit the chart is drawn in
        return formatting.convert(v, quantity, units)

    plan = [(_date(p["date"]), shown(float(p["value"]))) for p in goal["path"]["plan"]]  # a line, not logged points
    actual = sorted(((_on(_date(p["date"]), today), float(p["value"]), _date(p["date"]))
                     for p in goal["path"].get("actual") or []), key=lambda p: p[0])
    now = float(goal["latest"]) if goal.get("latest") is not None else None
    start, target_date = _on(_date(goal["start_date"]), today), _date(goal["target_date"])
    known = [start, today, target_date] + [d for d, _ in plan] + [d for d, _, _ in actual]
    first = min(known)
    end = _projection_end(goal, today, target_date)
    if end is not None:
        cap = max(target_date + timedelta(days=(target_date - first).days // 2), today + timedelta(days=1))
        end = min(end, cap)
    target = shown(float(goal["target_value"]))
    # The actual line: a point per date. A point at today takes the now figure, so the line meets the ring.
    drawn = [(d, shown(now if d == today and now is not None else v), v, real) for d, v, real in actual]
    beside = [v for _, v in plan] + [target] + ([shown(now)] if now is not None else [])
    runs, ends = _line(_broken(drawn), goals.small(goal["kind"], goal.get("measurement_kind"), target), beside)
    ticks = _ticks(*ends, STEPS[quantity])
    clip = None
    if end is not None:  # the fit from today to the end day, cut where it leaves the grid
        start_value = shown(goal["fit"]["today"])
        end_value = shown(goal["fit"]["today"] + goal["fit"]["per_day"] * (end - today).days)
        clip = _projection_clip(start_value, end_value, ticks[0], ticks[-1])
    if clip is not None:  # only a line that is drawn reaches the dates: a hidden one never stretches them
        known.append(end)
    last = max(known)
    labels = _tick_labels(ticks, quantity, _goal_unit(goal, units))
    target_text = _goal_target(goal, units)
    left = _margin(labels)
    right = GOAL_W - (10 + GAP + text_width(target_text) + ROOM)  # room for the target tick and its label
    y = _scale(ticks[0], ticks[-1], GOAL_TOP, GOAL_BOTTOM)
    x = _dates(first, last, left, right)
    target_y = y(target)
    title = f"{goal.get('label') or 'Goal'} by {formatting.day(target_date, today)}"
    out = _svg_open(element_id or f"chart-goal-{goal.get('goal_id')}", title, _goal_desc(goal, today, units),
                    GOAL_W, GOAL_H)
    _grid(out, ticks, labels, y, left, right)
    _end_dates(out, (_date(goal["start_date"]), x(start)), (target_date, x(target_date)), GOAL_H - 8, GOAL_W, today)
    if len(plan) > 1:
        out.append(f'<line class="plan" x1="{_c(x(plan[0][0]))}" y1="{_c(y(plan[0][1]))}" '
                   f'x2="{_c(x(plan[-1][0]))}" y2="{_c(y(plan[-1][1]))}" />')
    out.append(f'<line class="today-line" x1="{_c(x(today))}" x2="{_c(x(today))}" y1="24" y2="{GOAL_BOTTOM + 10}" />')
    _label(out, "axis today-label", "Today", _box("Today", x(today), GOAL_W, bold=True), 16)
    tick_x = x(target_date)
    out.append(f'<line class="target-tick" x1="{_c(max(tick_x - 10, left))}" x2="{_c(max(tick_x, left + 10))}" '
               f'y1="{_c(target_y)}" y2="{_c(target_y)}" />')
    out.append(f'<text class="goal-label" x="{_c(max(tick_x, left + 10) + GAP)}" y="{_c(target_y + AXIS / 3)}">'
               f'{escape(target_text)}</text>')
    if clip is not None:
        start_x, width = x(today), x(end) - x(today)
        change = end_value - start_value
        (x1, y1), (x2, y2) = [(_c(start_x + width * share), _c(y(start_value + change * share)))
                               for share in clip]
        out.append(f'<line class="projection" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" />')
        if goal.get("projected_date") and end == _date(goal["projected_date"]):  # a dot is a day the words give
            out.append(f'<circle class="dot proj-end" cx="{x2}" cy="{y2}" r="3.5" />')
    _drawn(out, [[(x(p[0]), y(p[1])) for p in run] for run in runs])
    for d, at, v, real in drawn:
        if d == today and now is not None:
            continue  # the ring below stands for it
        out.append(f'<circle class="dot" cx="{_c(x(d))}" cy="{_c(y(at))}" r="2.2"><title>'
                   f'{formatting.day(real, today)}: {escape(formatting.show(v, quantity, units=units))}'
                   '</title></circle>')
    if now is not None:
        out.append(f'<circle class="dot is-latest" cx="{_c(x(today))}" cy="{_c(y(shown(now)))}" r="4"><title>'
                   f'{formatting.day(today, today)}: {escape(formatting.show(now, quantity, units=units))}</title>'
                   '</circle>')
    return _close(out)


# ---------------------------------------------------------------- an activity: pace

PACE_W, PACE_H = 360, 196
PACE_TOP, PACE_BOTTOM = 46, 154


def _give_way(boxes: list[tuple[float, float]]) -> set[int]:
    """Which labels are written: the latest always, then each earlier one whose box ends at least GAP
    before the last box kept."""
    kept, at = set(), None
    for n in range(len(boxes) - 1, -1, -1):
        if at is None or boxes[n][1] + GAP <= at:
            kept.add(n)
            at = boxes[n][0]
    return kept


def pace_svg(sessions: list | None, activity: str, today: date, element_id: str = "chart-pace",
             units=None) -> Markup:
    """An activity's Pace card: a dot per session with its pace above it, joined by a line, the latest
    ringed, grid lines in m:ss, a date under each dot. Lower on the chart is faster. Sessions sit evenly
    spaced, oldest at the left. A label is placed by its width and held inside the canvas; where labels
    would collide, the latest keeps its own and earlier ones give way. The desc states every session's
    pace.

    sessions: cardio.get_cardio(activity) sessions, [{date, pace_min_per_km | null, ...}], newest first.
    Empty under 2 sessions with a distance: the card says why. units: the person's; in miles, a pace per mi.
    """
    today = _date(today)
    paced = [(_date(s["date"]), float(s["pace_min_per_km"])) for s in reversed(sessions or [])
             if s.get("pace_min_per_km") is not None]
    if len(paced) < 2:
        return Markup("")
    per = formatting.unit_word("distance", units)
    drawn = [formatting.convert(v, "pace", units) for _, v in paced]  # each pace in the shown unit
    runs, ends = _line(_broken([(d, v, n) for n, ((d, _), v) in enumerate(zip(paced, drawn))]))
    ticks = _ticks(*ends, SECOND_STEPS, most=4)
    labels = _tick_labels(ticks, "pace", None)
    left, right = _margin(labels), PACE_W - ROOM
    y = _scale(ticks[0], ticks[-1], PACE_TOP, PACE_BOTTOM)
    slot = (right - left) / len(paced)
    xs = [left + slot * (n + 0.5) for n in range(len(paced))]
    said = [f"Pace per {per} for each {activity} session, oldest first."]
    said += [f"{formatting.day(d, today)}: {formatting.show(v, 'pace', units=units)}." for d, v in paced]
    said.append("Lower is faster.")
    out = _svg_open(element_id, f"Pace per {per}: {activity}", " ".join(said), PACE_W, PACE_H)
    _grid(out, ticks, labels, y, left, right)
    days = [formatting.day(d, today) for d, _ in paced]
    paces = [formatting.show(v, "pace", units=units) for _, v in paced]
    day_boxes = [_box(t, x, PACE_W) for t, x in zip(days, xs)]
    pace_boxes = [_box(t, x, PACE_W, bold=True, start=left) for t, x in zip(paces, xs)]
    for n in sorted(_give_way(day_boxes)):
        _label(out, "axis", days[n], day_boxes[n], PACE_H - 8)
    _drawn(out, [[(xs[n], y(v)) for _, v, n in run] for run in runs])
    shown = _give_way(pace_boxes)
    for n, v in enumerate(drawn):
        kind, r = ("dot is-latest", 4.5) if n == len(paced) - 1 else ("dot", 3.5)
        out.append(f'<circle class="{kind}" cx="{_c(xs[n])}" cy="{_c(y(v))}" r="{r}"><title>'
                   f'{days[n]}: {paces[n]} per {per}</title></circle>')
        if n in shown:
            _label(out, "axis value", paces[n], pace_boxes[n], y(v) - 10)
    return _close(out)


# ---------------------------------------------------------------- the page of a link: strips, bars and the body
# These three draw what a pieces.Read holds and read no record. A figure is written as it was handed over, in words
# beside its number, so a drawing never says another figure than the sentence above it:
#
#   a point of a line   (day, number) or (day, number, words such as "84 cm"). A number of None is a gap: the line stops
#                       there and starts again at the next number. A day that is simply not there is no gap.
#                       For what is done on some days, a gap is a time nobody spoke for, and has a hollow mark.
#   a group             a mapping: key (a muscle, a weekday, a food), said (its name as read; else key), its number under
#                       value, average or total (the first that is not None), and words ("83.5 kg"), or unit alone.
#                       days, when given, is how many days an average rests on.
#
# Text is HTML at a fixed size and never scaled. A line and a bar stretch to the width they are given
# (preserveAspectRatio="none") with strokes that keep their thickness, so nothing is wider than its column at any width.

STRIP_W, STRIP_H = 1000, 64  # the width is stretched; the height is px on screen, as style.css sets it
STRIP_IN = 18                # room at each end for a dot, in stretched units: 4 px on a phone
STRIP_TOP, STRIP_BOTTOM = 12, 52
STRIP_NONE = 59              # the height of a hollow mark
SILENT_MOST = 20             # past this many marks a hollow one is smaller, and a stretch of them is one
NOBODY = "Nothing logged or said"
KEY_SIZE, KEY_LINE = 12, 14  # a key's text and the least from one line of it to the next, px on screen
KEY_MAX = 96                 # a key wider than this goes on to a second line
FINE = 30                    # past this many dots they are drawn smaller, so they do not run together


def together(text) -> str:
    """The text with each number held to the word after it, so "84 cm" and "2 Oct" never break at the end of a line."""
    return re.sub(r"(?<=\d) (?=\S)", "\u00a0", str(text))


def _plain(number) -> str:
    """A number alone, to 2 decimals at most."""
    return formatting.show(float(number) if isinstance(number, Fraction) else number, "goal_target")


def _with_unit(number, unit: str | None) -> str:
    """A number that came with no words of its own, and its unit."""
    return _figure(_plain(number), unit)


def _first_up(text: str) -> str:
    return text[:1].upper() + text[1:]


def _in_id(text: str) -> str:
    return re.sub(r"[:~\s]+", "-", text)


def _strip_points(points, first: date, last: date) -> list[tuple[date, float | None, str]]:
    """A line's points inside the dates, oldest first, each with its words."""
    out = []
    for day, number, *more in points:
        if first <= _date(day) <= last:
            out.append((_date(day), None if number is None else float(number),
                        "" if number is None else str(more[0]) if more and more[0] else _plain(number)))
    return sorted(out, key=lambda p: p[0])


def _strip_plan(points, first: date, last: date) -> list[tuple[date, float, str]]:
    """A plan's points with the part outside the dates cut off on its own slope. An end that was cut has no words."""
    pts = sorted(((_date(d), float(v), str(more[0]) if more and more[0] else _plain(v))
                  for d, v, *more in points if v is not None), key=lambda p: p[0])
    out = [p for p in pts if first <= p[0] <= last]
    for (d1, v1, _), (d2, v2, _) in zip(pts, pts[1:]):
        for edge in (first, last):
            if d1 < edge < d2:
                out.append((edge, v1 + (v2 - v1) * (edge - d1).days / (d2 - d1).days, ""))
    return sorted(out, key=lambda p: p[0])



def _silent(points: list) -> list[date]:
    """Where the hollow marks go: at each mark nobody spoke for, or, where they would run together, one for each stretch."""
    stretches: list[list[date]] = [[]]
    for day, number, _ in points:
        if number is None:
            stretches[-1].append(day)
        else:
            stretches.append([])
    if len(points) <= SILENT_MOST:
        return [day for held in stretches for day in held]
    return [held[len(held) // 2] for held in stretches if held]


def _key_lines(words: str) -> list[str]:
    """A key's words on as many lines as they need at KEY_MAX, broken only where a number keeps its unit."""
    out: list[str] = []
    for word in together(words).split(" "):
        if out and text_width(f"{out[-1]} {word}", KEY_SIZE) <= KEY_MAX:
            out[-1] = f"{out[-1]} {word}"
        else:
            out.append(word)
    return out


def _strip_keys(keys: list[tuple[float, list[str]]]) -> list[tuple[float, str]]:
    """(the middle of a line of text, the text) for each key, centred on its own height where there is room, else moved
    just enough for the two to stand apart inside the strip."""
    half = KEY_LINE / 2
    blocks = [[y - half * len(said), said] for y, said in sorted(keys)]
    for at, (_, said) in enumerate(blocks):
        blocks[at][0] = max(blocks[at][0], blocks[at - 1][0] + KEY_LINE * len(blocks[at - 1][1]) if at else 0)
    floor = STRIP_H
    for block in reversed(blocks):
        block[0] = max(0, min(block[0], floor - KEY_LINE * len(block[1])))
        floor = block[0]
    return [(top + KEY_LINE * n + half, text) for top, said in blocks for n, text in enumerate(said)]


def _strip(element_id: str, title: str, row: dict, first: date, last: date, today: date) -> tuple[list, str]:
    """One strip: its keys, not yet set in their column, and its picture."""
    known = [p for p in row["points"] if p[1] is not None]
    drawn = known + [p for plan in row["plans"] for p in plan]
    said = [p for p in drawn if p[2]] or drawn
    high, low = max(said, key=lambda p: p[1]), min(said, key=lambda p: p[1])
    flat = len({p[1] for p in drawn}) == 1 or (len(said) == len(drawn) and len({p[2] for p in drawn}) == 1)  # as shown
    runs, ends = _line(row["points"], row["small"], [p[1] for plan in row["plans"] for p in plan])
    scale = _scale(*ends, STRIP_TOP, STRIP_BOTTOM)

    def y(v: float) -> float:
        return STRIP_H / 2 if flat else scale(v)

    across = _dates(first, last, STRIP_IN, STRIP_W - STRIP_IN)

    def x(d: date) -> float:
        return STRIP_W / 2 if first == last else across(d)

    def path(points) -> str:
        return " ".join(f"{'L' if n else 'M'}{_c(x(d))} {_c(y(v))}" for n, (d, v, _) in enumerate(points))

    desc = []
    if len(known) == 1:
        desc.append(f"1 figure, {known[0][2]} on {formatting.day(known[0][0], today)}.")
    elif known:
        ends = (formatting.day(d, today) for d in (known[0][0], known[-1][0]))
        desc.append(f"{_count(len(known), 'figure', 'figures')} from {' to '.join(ends)}.")
        most, least = max(known, key=lambda p: p[1]), min(known, key=lambda p: p[1])
        if most[2] == least[2]:
            desc.append(f"Always {most[2]}.")
        else:
            desc += [f"{word} {p[2]} on {formatting.day(p[0], today)}."
                     for word, p in (("Highest", most), ("Lowest", least), ("Latest", known[-1]))]
    silent = sum(p[1] is None for p in row["points"]) if row["done"] else 0
    if silent:
        desc.append(f"{NOBODY} at {_count(silent, 'mark', 'marks')}.")
    elif len(runs) > 1:
        desc.append(f"{_count(len(runs) - 1, 'gap', 'gaps')} with no figure.")
    for whole in row["whole"]:
        desc.append(f"The dashed line goes from {whole[0][2]} on {formatting.day(whole[0][0], today)} to {whole[-1][2]} "
                    f"on {formatting.day(whole[-1][0], today)}.")
    eid = escape(element_id)
    out = [f'<svg class="strip-line" id="{eid}" viewBox="0 0 {STRIP_W} {STRIP_H}" preserveAspectRatio="none" role="img" '
           f'aria-labelledby="{eid}-title {eid}-desc" xmlns="{SVG_NS}">',
           f'<title id="{eid}-title">{escape(title)}</title>', f'<desc id="{eid}-desc">{escape(" ".join(desc))}</desc>']
    marked = [high] if flat else [high, low]
    out += [f'<path class="strip-grid" d="M0 {_c(y(v))}H{STRIP_W}" />' for _, v, _ in marked]
    out += [f'<path class="strip-plan" d="{path(plan)}" />' for plan in row["plans"]]
    out += [f'<path class="strip-run" d="{path(run)}" />' for run in runs if len(run) > 1]
    fine = " is-fine" if len(row["points"]) > SILENT_MOST else ""
    for day in _silent(row["points"]) if silent else ():  # under the scale, since it has no value
        at = f"M{_c(x(day))} {STRIP_NONE}h.01"
        out.append(f'<path class="strip-none{fine}" d="{at}" /><path class="strip-hole{fine}" d="{at}" />')
    # Up to MARKS, each figure is a dot. Past it the line alone shows them, with a dot for one that no line reaches.
    alone = [run[0] for run in runs if len(run) == 1]
    dots = known if len(known) <= pieces.MARKS else [*alone, *(known[-1:] if known[-1] not in alone else [])]
    for p in dots:
        kind = " is-latest" if p is known[-1] else " is-fine" if len(dots) > FINE else ""
        out.append(f'<path class="strip-dot{kind}" d="M{_c(x(p[0]))} {_c(y(p[1]))}h.01"><title>'
                   f"{escape(formatting.day(p[0], today))}: {escape(p[2])}</title></path>")
    return [(y(v), _key_lines(words or _plain(v))) for _, v, words in marked], str(_close(out))


def _small(read, points: list):
    """The least change of a line that matters, in the unit it is drawn in."""
    if read.small is not None or all(p[1] is None for p in points):
        return read.small
    return chance.small(pieces.read_name(read), _usual(points))


def _strip_rows(reads: list, first: date, last: date) -> list[dict]:
    """What one strip_of draws: a row for the thing's own line, with a goal's plan on it, and one for each other line,
    such as a grade of climb. A row with no figure in the dates is not there."""
    rows: dict[str, dict] = {}
    for read in reads:
        told = set()  # the labels of the read so far: a line it gives again under one of them goes on after a break
        for label, points in sorted(read.series or (), key=lambda line: line[1][0][0] if line[1] else first):
            plan = bool(label) and read.piece.about == "goal"
            row = rows.setdefault("" if plan else label, {"points": [], "plans": [], "whole": [], "keys": [], "small": None,
                                                          "done": False})
            if not plan:
                held = _strip_points([*points, *((day, None) for day in read.silent)], first, last)
                row["done"] = row["done"] or pieces.done(read.piece)
                row["small"] = _small(read, held) if row["small"] is None else row["small"]
                gap = [(held[0][0], None, "")] if held and label in told else []
                row["points"] = sorted([*row["points"], *gap, *held], key=lambda p: (p[0], p[1] is not None))
                told.add(label)
            elif len(cut := _strip_plan(points, first, last)) > 1:
                row["plans"].append(cut)
                row["whole"].append(_strip_plan(points, date.min, date.max))
                row["keys"].append(label)
    return [{"label": label, **row} for label, row in rows.items()
            if row["plans"] or any(p[1] is not None for p in row["points"])]


def strips_svg(strips, first, last, today=None, words=None) -> Markup:
    """One row of dates, first to last, with a strip over it for each thing: its sentences, else its name with its latest
    figure, then its line. strips: a Drawing's data, the Reads in the page's order; Reads with one pieces.strip_of share a
    strip, so a goal's plan is a dashed line on the strip of its lift. Every strip has a scale of its own, its highest and
    lowest figure written beside it, and the same dates.

    A Read with no line gives its sentences alone. With nothing to draw and nothing to say it is empty. today is for the
    dates' year alone, last when it is left out. words: {strip_of: (over, under)}, the page's own markup for a strip: over
    stands in place of its sentences and its name, under follows its line, and the dates too on the last strip. What is no
    Markup is escaped."""
    first, last = _date(first), _date(last)
    today = _date(today) if today else last
    held: dict[str, list] = {}
    for read in strips:
        held.setdefault(pieces.strip_of(read), []).append(read)
    laid: list = []  # markup, or a strip's keys, set once the widest is known
    for name, reads in held.items():
        over, under = (words or {}).get(name, (None, None))
        says = [s for read in reads for s in read.says]
        laid += [escape(over)] if over else [f'<p class="strip-says">{escape(together(s))}</p>' for s in says]
        told = bool(says or over)
        for row in _strip_rows(reads, first, last):
            label, own = row["label"], reads[0].said
            title = f"{own}, {label}" if label else own
            known = [p for p in row["points"] if p[1] is not None]
            if label or not told:
                latest = f" <b>{escape(together(known[-1][2]))}</b>" if known else ""
                laid.append(f'<p class="strip-name"><span>{escape(label if label and told else title)}</span>{latest}</p>')
            ident = f"strip-{_in_id(name)}" + (f"-{_in_id(label)}" if label else "")
            keys, picture = _strip(ident, f"{title}, {formatting.days(first, last, today)}", row, first, last, today)
            laid += [keys, picture]
            laid += [f'<p class="strip-key"><svg class="plan-key" viewBox="0 0 20 4" aria-hidden="true">'
                     f'<path class="strip-plan" d="M0 2H20" /></svg> {escape(_first_up(label))}</p>'
                     for label in dict.fromkeys(row["keys"])]
            if row["done"] and any(p[1] is None for p in row["points"]):
                laid.append(f'<p class="strip-key"><svg class="none-key" viewBox="0 0 12 12" aria-hidden="true">'
                            f'<circle cx="6" cy="6" r="3.75" /></svg> {NOBODY}</p>')
        if under and name != next(reversed(held)):
            laid.append(escape(under))
    if not laid:
        return Markup("")
    keyed = [_strip_keys(part) for part in laid if isinstance(part, list)]
    if keyed:
        ends = [first] if first == last else [first, last]
        laid.append('<p class="strip-dates">' + " ".join(
            f"<span>{escape(together(formatting.day(d, today)))}</span>" for d in ends) + "</p>")
    laid += [escape(under)] if under else []  # the last strip's
    wide = math.ceil(max((text_width(text, KEY_SIZE) for lines in keyed for _, text in lines), default=0)) + GAP
    column = iter(keyed)
    out = []
    for part in laid:
        if isinstance(part, list):
            texts = "".join(f'<text x="{wide - GAP}" y="{_c(at + KEY_SIZE / 3)}">{escape(text)}</text>'
                            for at, text in next(column))
            part = (f'<svg class="strip-keys" width="{wide}" height="{STRIP_H}" viewBox="0 0 {wide} {STRIP_H}" '
                    f'aria-hidden="true" xmlns="{SVG_NS}">{texts}</svg>')
        out.append(part)
    return Markup('<div class="strips">\n' + "\n".join(out) + "\n</div>")


def _group(item) -> tuple[str, Fraction | None, str]:
    """A group's name, its number and its words."""
    name = str(item.get("said") or _first_up(str(item.get("key") or "")))
    number = next((item[k] for k in ("value", "average", "total") if item.get(k) is not None), None)
    if number is None:
        return name, None, str(item.get("words") or "none")
    number = Fraction(str(number))
    return name, number, str(item.get("words") or _with_unit(number, item.get("unit")))


BAR_W, BAR_H = 1000, 10
DOT_PLACES = 48  # places across a row of dots: 6 px each on a phone
DOT_MOST = 10    # dots on top of one another; past it one dot stands for more days
DOT_STEP = 6     # px from one dot to the next above it
BAR_LEAST = 4  # a figure above nought is never too small to see: about 1 px on a phone


def _dot_rows(groups, title: str, small) -> Markup:
    """Days set side by side: for each group its name, its average and its days, then a dot for each day at its figure, all
    on one scale from the left, and the average as an upright line. Days at one place stand on one another."""
    figures = [(float(number), words) for item in groups for _, number, words in item["points"]]
    low, high = (min(figures), max(figures)) if figures else ((0, ""), (0, ""))
    left, right = _covers(low[0], high[0], small)
    room = STRIP_W - 2 * STRIP_IN

    def along(number) -> float:
        return (float(number) - left) / (right - left) if right > left else .5
    stacks = []
    for item in groups:
        stack: dict[int, int] = {}
        for _, number, _ in item["points"]:
            place = round(along(number) * (DOT_PLACES - 1))
            stack[place] = stack.get(place, 0) + 1
        stacks.append(stack)
    most = max((n for stack in stacks for n in stack.values()), default=0)
    each = max(1, math.ceil(most / DOT_MOST))
    height = DOT_STEP * (math.ceil(most / each) + 1)
    out = [f'<ul class="bar-rows" aria-label="{escape(title)}">']
    for item, stack in zip(groups, stacks):
        name, number, words = _group(item)
        rests = f" <span>{together(_count(item['days'], 'day', 'days'))}</span>" if item.get("days") is not None else ""
        out.append(f'<li><span class="bar-name">{escape(together(name))}</span> <span class="bar-figure">'
                   f"<b>{escape(together(words))}</b>{rests}</span>")
        if stack:
            dots = "".join(f"M{_c(STRIP_IN + place * room / (DOT_PLACES - 1))} {_c(height - DOT_STEP * (n + 1))}h.01"
                           for place, count in sorted(stack.items()) for n in range(math.ceil(count / each)))
            out.append(f'<svg class="bar-dots" height="{height}" viewBox="0 0 {STRIP_W} {height}" preserveAspectRatio="none" '
                       f'aria-hidden="true" xmlns="{SVG_NS}"><title>{escape(name)}: {escape(words)}</title>'
                       f'<path class="bar-dot" d="{dots}" />')
            if number is not None:
                out.append(f'<path class="bar-average" d="M{_c(STRIP_IN + along(number) * room)} 0V{height}" />')
            out.append("</svg>")
        out.append("</li>")
    out.append("</ul>")
    if figures:
        one = "One dot is one day" if each == 1 else f"One dot is up to {each} days"
        ends = f"always {low[1]}" if low[1] == high[1] else f"lowest {low[1]}, highest {high[1]}"
        line = " The upright line is the average." if any(_group(item)[1] is not None for item in groups) else ""
        out.append(f'<p class="bar-note">{escape(together(f"{one}: {ends}.{line}"))}</p>')
    return Markup("\n".join(out))


def bars_svg(groups, title: str = "Figures by group", small=None) -> Markup:
    """A bar for each group, in the order given: the name, the figure with the days it rests on, and a bar from nought, the
    longest across the whole width. A group with no figure says so and has no bar. Groups that hold their days' points are
    days set side by side: a row of dots each, on a scale that covers LEAST_CHANGES of small. title names the list. Empty
    for no group."""
    if any(item.get("points") is not None for item in groups or ()):
        return _dot_rows(groups, title, small)
    rows = [(*_group(item), item.get("days")) for item in groups or ()]
    if not rows:
        return Markup("")
    longest = max((number for _, number, _, _ in rows if number is not None), default=0)
    out = [f'<ul class="bar-rows" aria-label="{escape(title)}">']
    for name, number, words, days in rows:
        rests = f" <span>{together(_count(days, 'day', 'days'))}</span>" if days is not None else ""
        out.append(f'<li><span class="bar-name">{escape(together(name))}</span> <span class="bar-figure">'
                   f"<b>{escape(together(words))}</b>{rests}</span>")
        out.append(f'<svg class="bar-line" viewBox="0 0 {BAR_W} {BAR_H}" preserveAspectRatio="none" aria-hidden="true" '
                   f'xmlns="{SVG_NS}"><title>{escape(name)}: {escape(words)}</title>')
        if number is not None and number > 0:
            out.append(f'<path d="M0 {_c(BAR_H / 2)}H{_c(max(BAR_LEAST, number / longest * BAR_W))}" />')
        out.append("</svg></li>")
    out.append("</ul>")
    return Markup("\n".join(out))


AREA_OF = {muscle: area for area, muscles in exercises.AREAS.items() for muscle in muscles}
SHADES = 3  # the steps above none
FIGURE_STEPS = (Fraction(1, 2), Fraction(1, 10), Fraction(1, 100))  # the least one figure can be over another


def _shades(numbers: list[Fraction], unit: str | None) -> tuple[list[tuple[int, str]], Fraction]:
    """The steps that a figure can fall in, each with its range in words, and the most there is. A step is a third of the
    most. Its range starts one least step of these figures past the one before: 0.5 for sets, which are counted in
    halves."""
    most = max(numbers, default=Fraction(0))
    if most <= 0:
        return [], most
    least = next((s for s in FIGURE_STEPS if all((n / s).denominator == 1 for n in numbers)), FIGURE_STEPS[-1])
    out, at = [], Fraction(0)
    for shade in range(1, SHADES + 1):
        low, high = at + least, math.floor(most * shade / SHADES / least) * least
        if low <= high:
            out.append((shade, ("" if low == high else f"{_plain(low)} to ") + _with_unit(high, unit)))
        at = max(at, high)
    return out, most


def body_figure(groups, title: str) -> dict:
    """What _figure.html draws the body with: {title, desc, muscles: {each of the 17: {said, area, shade}}, ranges:
    [(shade, words)]}. groups: one a muscle, by its key; one that is not there, or has no figure, has none. shade is 0 for
    none, then 1 to 3, a third of the most each, so it compares a person's muscles with each other alone."""
    held = {}
    unit = None
    for item in groups or ():
        if item.get("key") in AREA_OF:
            _, number, words = _group(item)
            unit = unit or item.get("unit")
            number = Fraction(math.floor((number or 0) * 100 + Fraction(1, 2)), 100)  # 2 decimals, as it is shown
            if number > 0:
                held[item["key"]] = (number, words)
    ranges, most = _shades([n for n, _ in held.values()], unit)
    muscles, none = {}, []
    for name in exercises.MUSCLE_NAMES:
        number, words = held.get(name, (0, "none"))
        muscles[name] = {"said": f"{_first_up(name)}: {words}", "area": AREA_OF[name],
                         "shade": math.ceil(number * SHADES / most) if number else 0}
        if not number:
            none.append(name)
    some = sorted((n for n in held), key=lambda n: -held[n][0])
    desc = "The body, front and back." + "".join(f" {muscles[n]['said']}." for n in some)
    if none:
        desc += f" None for {', '.join(none)}."
    return {"title": title, "desc": desc, "muscles": muscles, "ranges": [(0, "none"), *ranges]}
