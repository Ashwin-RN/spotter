"""Inline SVG charts for the web pages. Pure functions: a service's figures in, markup out, and a goal's quantity
asked of the service that sets it (goals.goal_quantity).

  chart_svg(chart)                    a lift's estimated max over time, its goal line and projection
  bodyweight_svg(chart)               Progress: weigh-ins, the smoothed trend, the goal line
  weight_small_svg(series, today)     Today's chart card: the smoothed weight over 4 weeks, no axis
  weight_sheet_svg(series, today)     the Weight sheet: the same line, three labelled grid lines
  eaten_small_svg(days, today)        Today's chart card: a bar a day for 7 days, the calorie target
  eaten_sheet_svg(days, today)        the Calories sheet: seven bars, each with its kcal and weekday
  goal_svg(goal, today)               Goals: the plan line, the actual line, the projection, today
  limit_svg(limit, today)             Goals: the actual line against one limit, or the band between two
  pace_svg(sessions, activity, today) an activity's page: a dot per session with its pace

and, for the page a link opens, three that take what app/pieces.py's Reads hold (see "the page of a link" below):

  strips_svg(strips, first, last)     one row of dates, a strip over it for each thing
  bars_svg(groups)                    a comparison, in the one of FORMS that its groups have the figures for: before, during and
                                      after on one line of days, 2 or 3 lines by week, a usual range with its days, a row
                                      of dots for each side, else a bar for each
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

What was going on then (app/marks.py) is under the data of every framed chart and strip that is handed spells, with its
words over the plot and after the drawing.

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
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from fractions import Fraction

from markupsafe import Markup, escape

from app import around, chance, day_rules, exercises, formatting, inside, marks, pieces
from app.services import fields, goals

SVG_NS = "http://www.w3.org/2000/svg"

# Text size in chart units: the stylesheet's svg.chart .axis and svg.chart.small .axis on a phone, the
# largest any chart text is drawn at. tests/test_css.py holds the stylesheet to these.
AXIS = 15
SMALL_AXIS = 30
# The room a label is given is what it takes in DM Sans, and at least this for a character of each kind, in ems, so none is
# crowded. Text set at 600 and up is a little wider.
EMS = {"digit": 0.6, "narrow": 0.4, "upper": 0.71, "lower": 0.58, "wide": 0.94}
# Each character's own width in hundredths of an em, rounded up: DM Sans 400 as measured in Chromium 2026-12-28. Its figures
# are not of one width (1 is 0.31, 0 is 0.69): a kind taken at its widest made a label that fits one that does not. By code point: the minus sign and the en dash.
OWN = {ch: hundredths / 100 for hundredths, held in {
    16: "'", 19: ",", 20: ".·", 21: ":", 23: ";l", 24: "Ii", 25: "j", 27: " \u00a0", 32: "1", 34: "f", 37: "r", 38: "()", 40: "/t",
    46: "z", 50: "x", 51: "Jks", 53: "Lv", 54: "7F", 55: "+-Za×" + chr(0x2212), 56: "gy", 57: "ETe", 58: "2PSYchnu", 59: "K", 60: "3Ro",
    61: "458BX", 63: "69bdpq", 66: "U", 67: "AV" + chr(0x2013), 69: "0DH", 70: "N", 72: "C", 76: "G", 77: "w", 78: "OQ", 79: "%", 85: "M",
    90: "m", 97: "W",
}.items() for ch in held}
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
         "goal_time": SECOND_STEPS, "pace": SECOND_STEPS, "reps": WHOLE_STEPS, "km": KG_STEPS,
         "goal_target": (0.01, 0.02, 0.05, *KG_STEPS)}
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


def _least(ch: str) -> float:
    if ch.isdigit():
        return EMS["digit"]
    if ch in " ,.:;'-":
        return EMS["narrow"]
    if ch in WIDE:
        return EMS["wide"]
    return EMS["upper"] if ch.isupper() else EMS["lower"]


def _em(ch: str) -> float:
    return max(_least(ch), OWN.get(ch, 0))


def text_width(text: str, size: float = AXIS, bold: bool = False) -> float:
    """The room a label is given, in chart units: what its characters take together, and never under the least."""
    return max(sum(map(_least, text)), sum(OWN.get(ch) or _least(ch) for ch in text)) * size * (BOLDER if bold else 1)


def _count(n: int, one: str, many: str) -> str:
    return f"{formatting.show(n, 'count')} {one if n == 1 else many}"


# What a figure counts, many to one. A unit is one of two things. A thing counted has a word for one of it: get_data's
# areas name theirs, and the rest are here. Any other unit is a symbol (kg, s, ms, bpm, m/s): it is the same after every
# number. A new counted thing goes here; until it does, it is written as it was handed over, and no symbol is ever cut.
COUNTED = {many.split(" ")[-1]: one.split(" ")[-1] for one, many in (area.noun for area in fields.AREAS.values())} | {
    **formatting.ONE_OF, "climbs": "climb", "workouts": "workout", "lifts": "lift", "exercises": "exercise",
    "bests": "best", "goals": "goal", "servings": "serving", "values": "value", "times": "time", "floors": "floor",
    "rounds": "round", "attempts": "attempt", "watts": "watt", "minutes": "minute", "hours": "hour", "weeks": "week"}


def _figure(shown: str, unit: str | None) -> str:
    """A number as it is shown, and its unit: "0.5 sets", "1 set", "1 entry", "1 set a week", "1 s", "41%". The one place
    here that joins the two when formatting.show has not. It goes by the number as written, so 1.004 is "1 set"."""
    if not unit:
        return shown
    if unit == "%":
        return f"{shown}%"
    return f"{shown} {formatting.counted(shown, unit, COUNTED)}"


def _svg_open(element_id: str, title: str, desc: str, width: int, height: int, small: bool = False,
              over: int = 0) -> list[str]:
    """The opening tag, title and description. Every piece of text, the element id included, is escaped. over: room over the
    drawing's own top, for the words of what was going on."""
    eid = escape(element_id)
    tid, did = f"{eid}-title", f"{eid}-desc"
    kind = "chart small" if small else "chart"
    return [f'<svg class="{kind}" id="{eid}" viewBox="0 {-over} {width} {height + over}" role="img" '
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


def _line(points, small=None, beside=(), breaks=()) -> tuple[list[list], tuple]:
    """What every line over time is drawn by: the stretches between its gaps, and the two ends of its height (_covers).
    points: (day, figure, ...) in order, a figure of None a gap. beside: the figures drawn with it, a goal's or a plan's.
    breaks: the last day before each break in its record, as the services hand them on (day_rules.breaks): the days drawn
    here cannot say it, since they may be a few of the record's."""
    runs: list[list] = [[]]
    for p in points:
        if p[1] is None:
            runs.append([])
        else:
            runs[-1].append(p)
    figures = [p[1] for run in runs for p in run] + list(beside)
    ends = [_date(day) for day in breaks]
    return [part for run in runs for part in day_rules.parted(run, ends)], _covers(min(figures), max(figures), small)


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


def _framed(element_id: str, title: str, desc: str, size: tuple[int, int, int], ticks: list, labels: list[str], x, y,
            left: float, right: float, then: "marks.Marks") -> list[str]:
    """A framed drawing of a line over dates, opened: its paper, what was going on then, and the grid with its keys, all of
    it under the data. size: its width, its height and the foot of its plot. then: marks.over's, which _shut says in words."""
    width, height, bottom = size
    plot = marks.Plot(x, left, right, width)
    heads, high = marks.heads(then, plot, width, AXIS)
    out = _svg_open(element_id, title, desc, width, height, over=high)
    _paper(out, ticks, y, left, right)
    out += [*heads, *marks.under(then, plot, 0, bottom)]
    _grid(out, ticks, labels, y, left, right)
    return out


def _shut(out: list[str], then: "marks.Marks") -> Markup:
    """A framed drawing closed, with what was going on then in words after it."""
    return _close(out) + marks.words(then)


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
                readout: tuple, then: "marks.Marks") -> None:
    """The goal line's words, ending READOUT_GAP short of the slider's line at the latest point. Where they would
    pass the plot's left edge, they start READOUT_GAP past the line instead, or, with no room there either, end at
    the plot's right edge. Above the goal line, or under it where they would meet the read-out (a goal on the top
    key). On a chart with marks they are on-mark: a paper edge, as the read-out's, stops a mark's line at them."""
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
    cls = "goal-label" + " end" * (anchor == "end") + " on-mark" * bool(then.shown)
    out.append(f'<text class="{cls}" x="{_c(x)}" y="{_c(y)}">{escape(words)}</text>')


def _goal_weight(value, units=None) -> str:
    """A goal's target weight, as entered, in the person's unit: "100 kg", "220.45 lb"."""
    return _figure(formatting.show(value, "weight_target", units=units), formatting.unit_word("weight", units))


# ---------------------------------------------------------------- a lift: estimated max over time

LIFT_W, LIFT_H = 360, 200
LIFT_TOP, LIFT_BOTTOM = 30, 166


def chart_svg(chart: dict | None, element_id: str = "progress-chart", today: date | None = None,
              units=None, spells=()) -> Markup:
    """Estimated max per session for one lift, a horizontal goal line at the target, and the
    projection as a dotted line from the latest point to the projected value at the goal date. A lift
    page's chart card. units: the person's; the chart is drawn in its weight unit. spells: services/spells.py's of the
    person, what was going on then.

    chart: {lift, points [{date, value}], latest {date, value}, breaks [date], goal {target_kg, target_date, status,
    projected, projected_date, projected_range} | None}, or None (renders nothing). It draws a projection where the goal's
    card does (_projection_end), and with none the desc names none. A projection far outside the data is held inside the plot instead of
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

    # A line only where the goal's own card draws one, and only with a day of it past the latest session.
    drawn = projected is not None and goal_date is not None and goal_date > pts[-1][0] \
        and _projection_end(goal, today, goal_date) is not None
    first = pts[0][0]
    last = max([pts[-1][0]] + ([goal_date] if drawn else []))
    # The y-range comes from the sessions and the target; a wild projection is held inside it, not followed.
    runs, (lo, hi) = _line(pts, chance.small("lift", _usual(pts)), () if target is None else (target,),
                           chart.get("breaks") or ())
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
    then = marks.over(spells, first, last, today)
    out = _framed(element_id, f"Estimated max over time: {chart['lift']}", desc, (LIFT_W, LIFT_H, LIFT_BOTTOM), ticks, labels,
                  x, y, left, right, then)
    axis_x = _dates(first, last, left, right)
    _end_dates(out, (first, axis_x(first)), (last, axis_x(last)), LIFT_H - 8, LIFT_W, today)
    # The slider at rest at the latest session, wherever it stands: with a dated goal the plot runs on past it.
    at_x = x(pts[-1][0])
    said = (f"{formatting.show(pts[-1][3], 'estimated_max', units=units)}, "
            f"{formatting.day(pts[-1][2], today)}")
    readout = _readout(said, at_x, left, LIFT_W, LIFT_TOP - 8)
    if target is not None:
        out.append(f'<line class="goal" x1="{_c(left)}" x2="{_c(right)}" y1="{_c(y(target))}" y2="{_c(y(target))}" />')
        _goal_words(out, f"Goal {_goal_weight(stored_target, units)}", y(target), 6, at_x, left, right, readout, then)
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
    return _shut(out, then)


# ---------------------------------------------------------------- Progress: body weight

BW_W, BW_H = 360, 214
BW_TOP, BW_BOTTOM = 30, 172


def weighed(chart: Mapping, today: date, units=None, on=formatting.day) -> tuple[str, list[str]]:
    """A body weight chart's weigh-ins in words (chart: progress.bodyweight_chart's): how many there are, from which day to which,
    and the latest, in 2 sentences, each day said by on; then each point's own figure, one that averages a week's said as one."""
    points, latest, weekly = chart["points"], chart["latest"], chart.get("by") == "week"
    held = [p.get("weigh_ins", 1) for p in points]
    counted, several = _count(chart.get("weigh_ins", sum(held)), "weigh-in", "weigh-ins"), weekly or chart.get("weigh_ins", 0) > len(points)
    if several:
        counted += (f" in {_count(len(points), 'week', 'weeks')}, each week's averaged," if weekly else
                    f" on {_count(len(points), 'day', 'days')}, the later one of a day drawn,")
    first, last = (chart["first"], latest) if weekly else (points[0], points[-1])
    said = (f"{counted} from {on(first['date'], today)} to {on(last['date'], today)}. "
            f"Latest {'weigh-in ' if several else ''}{formatting.show(latest['kg'], 'weigh_in', units=units)} on "
            f"{on(latest['date'], today)}.")
    return said, [formatting.show(p["kg"], "bodyweight_derived" if weekly else "weigh_in", units=units)
                  + (f", average of {formatting.show(n, 'count')}" if n > 1 else "") for p, n in zip(points, held)]


def bodyweight_svg(chart: dict | None, element_id: str = "bodyweight-chart", today: date | None = None,
                   units=None, spells=()) -> Markup:
    """A red dot per weigh-in, the latest larger, the smoothed trend as a line, labelled grid lines in whole kg (or whole lb),
    the first and last date, and a horizontal goal line at the target. Progress' Body weight card.

    chart: progress.bodyweight_chart: {points [{date, kg, smoothed[, weigh_ins]}], latest {date, kg}, breaks [date], goal
    {target_kg, target_date} | None}, or None. Renders nothing under two weigh-ins. The line joins each point's
    smoothed value; points without one are left out of the line, and a line needs two. A point with weigh_ins is the
    average of that many, and is said as one: the count in the desc is of weigh-ins, never of days. spells: as chart_svg's.
    """
    if not chart or len(chart.get("points") or []) < (1 if chart.get("daily") else 2):
        return Markup("")
    def shown(v: float) -> float:  # a stored kg in the unit the chart is drawn in
        return formatting.convert(v, "weigh_in", units)

    raw = [(_date(p["date"]), float(p["kg"]), p.get("smoothed")) for p in chart["points"]]
    today = _date(today) if today else max(d for d, _, _ in raw)
    desc, figures = weighed(chart, today, units)
    rows = sorted(((_on(d, today), kg, sm, d, words) for (d, kg, sm), words in zip(raw, figures)), key=lambda r: r[0])
    pts = [(d, shown(kg), real, words) for d, kg, _, real, words in rows]
    smooth = [(d, shown(float(sm)), float(sm)) for d, _, sm, _, _ in rows if sm is not None]
    goal = chart.get("goal") or None
    stored_target = float(goal["target_kg"]) if goal and goal.get("target_kg") is not None else None
    target = shown(stored_target) if stored_target is not None else None
    first, last = pts[0][0], pts[-1][0]
    beside = [v for _, v, _, _ in pts] + ([target] if target is not None else [])
    runs, ends = _line(smooth, chance.small("weight", _usual(pts)), beside, chart.get("breaks") or ())
    ticks = _ticks(*ends, WHOLE_STEPS)
    labels = _tick_labels(ticks, "bodyweight_derived", formatting.unit_word("weight", units))
    left, right = _margin(labels), BW_W - ROOM
    y = _scale(ticks[0], ticks[-1], BW_TOP, BW_BOTTOM)
    x = _dates(first, last, left + 6, right - 6)

    if len(smooth) > 1:
        desc += (" The line is the smoothed trend, now "
                 f"{formatting.show(smooth[-1][2], 'bodyweight_derived', units=units)}.")
    if target is not None:
        desc += f" Goal {_goal_weight(stored_target, units)}" + (
            f" by {formatting.day(goal['target_date'], today)}." if goal.get("target_date") else ".")
    then = marks.over(spells, first, last, today)
    out = _framed(element_id, "Body weight over time", desc, (BW_W, BW_H, BW_BOTTOM), ticks, labels, x, y, left, right, then)
    axis_x = _dates(first, last, left, right)
    _end_dates(out, (first, axis_x(first)), (last, axis_x(last)), BW_H - 8, BW_W, today)
    at_x = x(pts[-1][0])
    said = f"{pts[-1][3]}, {formatting.day(pts[-1][2], today)}"
    readout = _readout(said, at_x, left, BW_W, BW_TOP - 8)
    if target is not None:
        out.append(f'<line class="goal" x1="{_c(left)}" x2="{_c(right)}" y1="{_c(y(target))}" y2="{_c(y(target))}" />')
        _goal_words(out, f"Goal {_goal_weight(stored_target, units)}", y(target), 7, at_x, left, right, readout, then)
    _rest(out, said, at_x, readout, y(ticks[0]))
    for i, (d, v, real, words) in enumerate(pts):
        kind, r = ("dot weigh-in is-latest", 4) if i == len(pts) - 1 else ("dot weigh-in", 3)
        out.append(f'<circle class="{kind}" cx="{_c(x(d))}" cy="{_c(y(v))}" r="{r}"><title>'
                   f'{formatting.day(real, today)}: {words}'
                   '</title></circle>')
    _drawn(out, [[(x(p[0]), y(p[1])) for p in run] for run in runs], "series smoothed")
    return _shut(out, then)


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


def weight_small_svg(series: list | None, today: date, element_id: str = "chart-weight-4w", units=None,
                     breaks=()) -> Markup:
    """The Today chart card "Weight": the smoothed line over the last 28 days, the area under it and
    the end dot. No axis.

    series: get_trends bodyweight.series, [{date, kg, smoothed}], the weigh-ins of the last 28 days,
    oldest first. Empty under two smoothed points: the page says "No weigh-ins in the last 28 days."
    or "One weigh-in in the last 28 days. The chart starts from the second one.", or of several on one day,
    "2 weigh-ins in the last 28 days, all on one day. The chart starts from the second day."
    breaks: get_days' weight_breaks.
    """
    today = _date(today)
    line = _smoothed(series, today, units)
    if len(line) < 2:
        return Markup("")
    runs, ends = _line(line, chance.small("weight", _usual(line)), breaks=breaks)
    y = _scale(*ends, 23, 101)
    x = _dates(line[0][0], line[-1][0], 8, SMALL_W - 8)
    out = _svg_open(element_id, "Weight, last 4 weeks", _weight_desc(line, today, units), SMALL_W, SMALL_WEIGHT_H,
                    small=True)
    _weight_line(out, runs, x, y, SMALL_WEIGHT_H - 4, 7)
    return _close(out)


SHEET_W, SHEET_WEIGHT_H = 360, 176
SHEET_TOP, SHEET_BOTTOM = 16, 146


def weight_sheet_svg(series: list | None, today: date, element_id: str = "chart-weight-sheet",
                     units=None, breaks=()) -> Markup:
    """The Weight sheet's "Smoothed weight": the same line and area, three labelled grid lines, the
    first and last date. series, breaks and the empty case as weight_small_svg."""
    today = _date(today)
    line = _smoothed(series, today, units)
    if len(line) < 2:
        return Markup("")
    runs, ends = _line(line, chance.small("weight", _usual(line)), breaks=breaks)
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
    return goals.unit_word(goal.get("unit"), units)


def _goal_figure(value, goal: dict, units=None) -> str:
    return formatting.show(value, goal_quantity(goal), units=units)


def _goal_target(goal: dict, units=None) -> str:
    """The target as entered, by the goal unit: "77 kg", "84 cm", a time in m:ss. A weight in the person's unit."""
    if goal_quantity(goal) == "goal_time":
        return formatting.show(goal["target_value"], "goal_time")
    if _weighed(goal):
        return _goal_weight(goal["target_value"], units)
    if goal_quantity(goal) in formatting.DISTANCE_QUANTITIES:
        return _goal_figure(goal["target_value"], goal, units)
    number = formatting.show(goal["target_value"], "goal_target")
    return f"{number} {formatting.counted(number, goal.get('unit'))}"


def _goal_rate(value, goal: dict, units=None) -> str:
    """A pace a week: "-0.25 kg a week", or a time's "-19 seconds a week". A weight in the person's unit."""
    if goal_quantity(goal) == "goal_time":
        return formatting.show(value, "time_pace")
    if _weighed(goal):
        weight = formatting.unit_word("weight", units)
        return f"{_figure(formatting.show(value, 'weight_rate', units=units), weight)} a week"
    return f"{goals.rate(value, goal.get('unit'), units)} a week"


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
    return " ".join(said)


def _projection_end(goal: dict, today: date, target_date: date) -> date | None:
    """The future end date before the cap and grid cuts, if there is a line to draw: the middle of the goal's range of
    days, or its own date where that range has no last day. With no range, once reached or when no day can be given, there
    is no line."""
    if not goal.get("projected_range") or target_date < today:
        return None
    end = _date(goal["projected_date"]) if goal.get("projected_date") else target_date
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
    start_value, target_date, target_value, latest, needed_per_week, actual_per_week, projected_date, projected_range,
    projected_note, fit {today, per_day} | None, plan_line,
    path {plan [{date, value}], actual [{date, value}], breaks [date]}}.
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
    runs, ends = _line(drawn, shown(goals.small(goal["kind"], goal.get("measurement_kind"), float(goal["target_value"]))), beside,
                       goal["path"].get("breaks") or ())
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


def limit_svg(limit: dict | None, today: date, element_id: str | None = None, units=None) -> Markup:
    """What a goal with limits has been, for its card on Goals: the actual line with a dot per point and the now figure ringed
    at today, against a line for its one limit, or a band between its two with a line at each end, each limit with its value.

    limit: one of goals.goal_charts' limits, unrounded: {goal_id, label, kind, unit, latest, line, edges {low, high}, path
    {first, actual [{date, value}], breaks [date]}}. Nothing is drawn with no entry, or for a kind whose figures are an order: it
    has no edges. The ring is joined to the line only by an entry of today, so a silence is no line. The desc says the limit's own line as the service wrote it. units: the person's, as goal_svg takes them."""
    if not limit or not limit.get("edges") or limit.get("latest") is None:
        return Markup("")
    quantity, today = goal_quantity(limit), _date(today)

    def shown(v: float) -> float:
        return formatting.convert(v, quantity, units)

    now, first = float(limit["latest"]), min(_date(limit["path"]["first"]), today)
    edges = sorted(((shown(v), _goal_target({**limit, "target_value": v}, units)) for v in limit["edges"].values()), reverse=True)
    drawn = [(d, shown(v), v) for d, v in ((_on(_date(p["date"]), today), float(p["value"])) for p in limit["path"]["actual"])]
    breaks = limit["path"].get("breaks") or ()
    runs, ends = _line(drawn, shown(goals.small(limit["kind"], limit.get("measurement_kind"), next(iter(limit["edges"].values())))),
                       [*(v for v, _ in edges), shown(now)], breaks)
    ticks = _ticks(*ends, STEPS[quantity])
    labels = _tick_labels(ticks, quantity, _goal_unit(limit, units))
    left = _margin(labels)
    right = GOAL_W - (GAP + max(text_width(words, bold=True) for _, words in edges) + ROOM)
    y, x = _scale(ticks[0], ticks[-1], GOAL_TOP, GOAL_BOTTOM), _dates(first, today, left, right)
    out = _svg_open(element_id or f"chart-limit-{limit.get('goal_id')}", limit["label"], limit["line"], GOAL_W, GOAL_H)
    if len(edges) == 2:
        out.append(f'<rect class="plot-band" x="{_c(left)}" y="{_c(y(edges[0][0]))}" width="{_c(right - left)}" '
                   f'height="{_c(y(edges[1][0]) - y(edges[0][0]))}" />')
    _grid(out, ticks, labels, y, left, right)
    _end_dates(out, (first, x(first)), (today, x(today)), GOAL_H - 8, GOAL_W, today)
    places = _spaced([(y(v), 1) for v, _ in edges], GOAL_H)
    for (v, words), at in zip(edges, places):
        out.append(f'<line class="goal" x1="{_c(left)}" x2="{_c(right)}" y1="{_c(y(v))}" y2="{_c(y(v))}" />')
        out.append(f'<text class="goal-label" x="{_c(right + GAP)}" y="{_c(at + KEY_LINE / 2 + AXIS / 3)}">{escape(words)}</text>')
    _drawn(out, [[(x(p[0]), y(p[1])) for p in run] for run in runs])
    for d, at, v in [*(p for p in drawn if p[0] != today), (today, shown(now), now)]:
        ring = d == today
        out.append(f'<circle class="dot{" is-latest" if ring else ""}" cx="{_c(x(d))}" cy="{_c(y(at))}" r="{4 if ring else 2.2}">'
                   f'<title>{formatting.day(d, today)}: {escape(formatting.show(v, quantity, units=units))}</title></circle>')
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
             units=None, breaks=()) -> Markup:
    """An activity's Pace card: a dot per session with its pace above it, joined by a line, the latest
    ringed, grid lines in m:ss, a date under each dot. Lower on the chart is faster. Sessions sit evenly
    spaced, oldest at the left. A label is placed by its width and held inside the canvas; where labels
    would collide, the latest keeps its own and earlier ones give way. The desc states every session's
    pace.

    sessions: cardio.get_cardio(activity) sessions, [{date, pace_min_per_km | null, ...}], newest first.
    Empty under 2 sessions with a distance: the card says why. units: the person's; in miles, a pace per mi. breaks: as
    _line takes them.
    """
    today = _date(today)
    paced = [(_date(s["date"]), float(s["pace_min_per_km"])) for s in reversed(sessions or [])
             if s.get("pace_min_per_km") is not None]
    if len(paced) < 2:
        return Markup("")
    per = formatting.unit_word("distance", units)
    drawn = [formatting.convert(v, "pace", units) for _, v in paced]  # each pace in the shown unit
    runs, ends = _line([(d, v, n) for n, ((d, _), v) in enumerate(zip(paced, drawn))], breaks=breaks)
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
#   a mark of a line    (day, number) or (day, number, words such as "84 cm"). A number of None is a gap, and what stands
#                       after it is why (pieces.NOT_KNOWN, pieces.NO_FIGURE): the line stops there and starts again at the
#                       next number, and a time nobody spoke for has a hollow mark. A day that is simply not there is no gap.
#   a group             a mapping: key (a muscle, a weekday, a food), said (its name as read; else key), its number under
#                       value, average or total (the first that is not None), and words ("83.5 kg"), or unit alone.
#                       days, when given, is how many days an average rests on. What else it holds says which of FORMS
#                       it is drawn as.
#
# Text is HTML at a fixed size and never scaled. A line and a bar stretch to the width they are given
# (preserveAspectRatio="none") with strokes that keep their thickness, so nothing is wider than its column at any width.

STRIP_W, STRIP_H = 1000, 64  # the width is stretched; the height is px on screen, as style.css sets it
STRIP_IN = 18                # room at each end for a dot, in stretched units: 4 px on a phone
STRIP_TOP, STRIP_BOTTOM = 12, 52
STRIP_NONE = 59              # the height of a hollow mark
SILENT_MOST = 20             # past this many marks a hollow one is smaller, and a stretch of them is one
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
    """A line's marks inside the dates, oldest first, each with its words, or with why it has no figure."""
    out = []
    for day, number, *more in points:
        if first <= _date(day) <= last:
            words = str(more[0]) if more and more[0] else pieces.NO_FIGURE if number is None else _plain(number)
            out.append((_date(day), None if number is None else float(number), words))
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
    for day, _, words in points:
        if words == pieces.NOT_KNOWN:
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


def _spaced(blocks: list[tuple[float, int]], height: float) -> list[float]:
    """The top of each block of text, (its middle, how many lines): centred on its own height where there is room, else moved
    just enough for the blocks to stand apart inside the drawing."""
    order = sorted(range(len(blocks)), key=blocks.__getitem__)
    tops, floor = [0.0] * len(blocks), 0.0
    for n in order:
        middle, lines = blocks[n]
        tops[n] = max(middle - KEY_LINE / 2 * lines, floor)
        floor = tops[n] + KEY_LINE * lines
    floor = height
    for n in reversed(order):
        floor = tops[n] = max(0, min(tops[n], floor - KEY_LINE * blocks[n][1]))
    return tops


def _strip_keys(keys: list[tuple[float, list[str]]], height: float = STRIP_H) -> list[tuple[float, str]]:
    """(the middle of a line of text, the text) for each key, spaced."""
    tops = _spaced([(y, len(said)) for y, said in keys], height)
    return [(top + KEY_LINE * (n + .5), text) for top, (_, said) in sorted(zip(tops, keys))
            for n, text in enumerate(said)]


def _keys_wide(keyed) -> int:
    """How wide the column of keys is, for the widest of every drawing in it."""
    return math.ceil(max((text_width(text, KEY_SIZE) for lines in keyed for _, text in lines), default=0)) + GAP


def _keys_svg(lines: list[tuple[float, str]], wide: int, height: float = STRIP_H) -> str:
    texts = "".join(f'<text x="{wide - GAP}" y="{_c(at + KEY_SIZE / 3)}">{escape(text)}</text>' for at, text in lines)
    return (f'<svg class="strip-keys" width="{wide}" height="{height}" viewBox="0 0 {wide} {height}" aria-hidden="true" '
            f'xmlns="{SVG_NS}">{texts}</svg>')


def _strip_x(first: date, last: date):
    """date -> x on every strip of one row of dates."""
    return _dates(first, last, STRIP_IN, STRIP_W - STRIP_IN) if first != last else lambda d: STRIP_W / 2


def _strip(element_id: str, title: str, row: dict, first: date, last: date, today: date, then) -> tuple[list, str]:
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

    x = _strip_x(first, last)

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
    silent = sum(p[2] == pieces.NOT_KNOWN for p in row["points"])
    if silent:
        desc.append(f"{pieces.NOT_KNOWN} at {_count(silent, 'mark', 'marks')}.")
    elif len(runs) > 1:
        desc.append(f"{_count(len(runs) - 1, 'gap', 'gaps')} with no figure.")
    for whole in row["whole"]:
        desc.append(f"The dashed line goes from {whole[0][2]} on {formatting.day(whole[0][0], today)} to {whole[-1][2]} "
                    f"on {formatting.day(whole[-1][0], today)}.")
    eid = escape(element_id)
    out = [f'<svg class="strip-line" id="{eid}" viewBox="0 0 {STRIP_W} {STRIP_H}" preserveAspectRatio="none" role="img" '
           f'aria-labelledby="{eid}-title {eid}-desc" xmlns="{SVG_NS}">',
           f'<title id="{eid}-title">{escape(title)}</title>', f'<desc id="{eid}-desc">{escape(" ".join(desc))}</desc>']
    out += marks.under(then, marks.Plot(x, 0, STRIP_W, STRIP_W), 0, STRIP_H)
    marked = [high] if flat else [high, low]
    out += [f'<path class="strip-grid" d="M0 {_c(y(v))}H{STRIP_W}" />' for _, v, _ in marked]
    out += [f'<path class="strip-plan" d="{path(plan)}" />' for plan in row["plans"]]
    out += [f'<path class="strip-run" d="{path(run)}" />' for run in runs if len(run) > 1]
    fine = " is-fine" if len(row["points"]) > SILENT_MOST else ""
    for day in _silent(row["points"]):  # under the scale, since it has no value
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
    return chance.small(pieces.read_name(read), _usual(points), read.figure)


def _strip_rows(reads: list, first: date, last: date) -> list[dict]:
    """What one strip_of draws: a row for the thing's own line, with a goal's plan on it, and one for each other line,
    such as a grade of climb. A row with no figure in the dates is not there."""
    rows: dict[str, dict] = {}
    for read in reads:
        for label, points in read.series or ():
            plan = bool(label) and read.piece.about == "goal"
            row = rows.setdefault("" if plan else label, {"points": [], "plans": [], "whole": [], "keys": [], "small": None})
            if not plan:
                held = _strip_points(points, first, last)
                row["small"] = _small(read, held) if row["small"] is None else row["small"]
                row["points"] = sorted([*row["points"], *held], key=lambda p: (p[0], p[1] is not None))
            elif len(cut := _strip_plan(points, first, last)) > 1:
                row["plans"].append(cut)
                row["whole"].append(_strip_plan(points, date.min, date.max))
                row["keys"].append(label)
    return [{"label": label, **row} for label, row in rows.items()
            if row["plans"] or any(p[1] is not None for p in row["points"])]


def strips_svg(strips, first, last, today=None, words=None, spells=()) -> Markup:
    """One row of dates, first to last, with a strip over it for each thing: its sentences, else its name with its latest
    figure, then its line. strips: a Drawing's data, the Reads in the page's order; Reads with one pieces.strip_of share a
    strip, so a goal's plan is a dashed line on the strip of its lift. Every strip has a scale of its own, its highest and
    lowest figure written beside it, and the same dates.

    A Read with no line gives its sentences alone. With nothing to draw and nothing to say it is empty. today is for the
    dates' year alone, last when it is left out. words: {strip_of: (over, under)}, the page's own markup for a strip: over
    stands in place of its sentences and its name, under follows its line, and the dates too on the last strip. What is no
    Markup is escaped. spells: services/spells.py's, marked through every strip, with their words over the first one and
    under the dates."""
    first, last = _date(first), _date(last)
    today = _date(today) if today else last
    then = marks.over(spells, first, last, today)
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
            keys, picture = _strip(ident, f"{title}, {formatting.days(first, last, today)}", row, first, last, today,
                                   then)
            laid += [keys, picture]
            laid += [f'<p class="strip-key"><svg class="plan-key" viewBox="0 0 20 4" aria-hidden="true">'
                     f'<path class="strip-plan" d="M0 2H20" /></svg> {escape(_first_up(label))}</p>'
                     for label in dict.fromkeys(row["keys"])]
            if any(p[2] == pieces.NOT_KNOWN for p in row["points"]):
                laid.append(f'<p class="strip-key"><svg class="none-key" viewBox="0 0 12 12" aria-hidden="true">'
                            f'<circle cx="6" cy="6" r="3.75" /></svg> {pieces.NOT_KNOWN}</p>')
        if under and name != next(reversed(held)):
            laid.append(escape(under))
    if not laid:
        return Markup("")
    keyed = [_strip_keys(part) for part in laid if isinstance(part, list)]
    if keyed:
        ends = [first] if first == last else [first, last]
        laid.append('<p class="strip-dates">' + " ".join(
            f"<span>{escape(together(formatting.day(d, today)))}</span>" for d in ends) + "</p>")
        laid.append(marks.words(then))
    laid += [escape(under)] if under else []  # the last strip's
    wide = _keys_wide(keyed)
    column = iter(keyed)
    heads = iter([marks.strip_heads(then, marks.Plot(_strip_x(first, last), 0, STRIP_W, STRIP_W), wide)])
    out = []
    for part in laid:
        if isinstance(part, list):
            out += heads  # over the first line alone: it is used up there
            part = _keys_svg(next(column), wide)
        out.append(part)
    return Markup('<div class="strips">\n' + "\n".join(filter(None, out)) + "\n</div>")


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


def _row_head(item, before: str = "") -> str:
    """A group in words, over what is drawn of it: its name, its figure and the days that rests on."""
    name, _, words = _group(item)
    rests = f" <span>{together(_count(item['days'], 'day', 'days'))}</span>" if item.get("days") is not None else ""
    return (f'<span class="bar-name">{before}{escape(together(name))}</span> <span class="bar-figure">'
            f"<b>{escape(together(words))}</b>{rests}</span>\n")


def _rows(items: list[str], title: str, kind: str = "bar-rows") -> str:
    return "\n".join([f'<ul class="{kind}" aria-label="{escape(title)}">', *(f"<li>{item}</li>" for item in items), "</ul>"])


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
    rows = []
    for item, stack in zip(groups, stacks):
        name, number, words = _group(item)
        out = [_row_head(item)]
        if stack:
            dots = "".join(f"M{_c(STRIP_IN + place * room / (DOT_PLACES - 1))} {_c(height - DOT_STEP * (n + 1))}h.01"
                           for place, count in sorted(stack.items()) for n in range(math.ceil(count / each)))
            out.append(f'<svg class="bar-dots" height="{height}" viewBox="0 0 {STRIP_W} {height}" preserveAspectRatio="none" '
                       f'aria-hidden="true" xmlns="{SVG_NS}"><title>{escape(name)}: {escape(words)}</title>'
                       f'<path class="bar-dot" d="{dots}" />')
            if number is not None:
                out.append(f'<path class="bar-average" d="M{_c(STRIP_IN + along(number) * room)} 0V{height}" />')
            out.append("</svg>")
        rows.append("".join(out))
    out = [_rows(rows, title)]
    if figures:
        one = "One dot is one day" if each == 1 else f"One dot is up to {each} days"
        ends = f"always {low[1]}" if low[1] == high[1] else f"lowest {low[1]}, highest {high[1]}"
        line = " The upright line is the average." if any(_group(item)[1] is not None for item in groups) else ""
        out.append(f'<p class="bar-note">{escape(together(f"{one}: {ends}.{line}"))}</p>')
    return Markup("\n".join(out))


# ------------------------------------------------ the forms of a comparison that share one scale
# Each is a grid as the strips are: the keys, the picture, stretched, and under it what stands along it. Every figure is
# in the words of the rows over it.

PLOT_H = 132            # their height, px on screen, as style.css sets it
PLOT_TOP, PLOT_BOTTOM = 10, 122
EVENT_MOST = Fraction(2, 5)  # of the width: a spell longer than its share is drawn closer, and its days are said under it
DAY_DOT = "h.01"        # a dot is a stroke with round ends and no length: it stays round when its picture is stretched


def _from_nought(numbers: list[float], small) -> list[float]:
    """The numbers of a scale, with nought where nothing says how small a change is small, so that none looks large."""
    return numbers if small else [0.0, *numbers]


def _upright(numbers: list[float], small) -> Callable[[float], float]:
    """number -> y on one scale for all of them, as every line has it (_covers): at half its height where all are one."""
    low, high = _covers(min(numbers), max(numbers), small)
    return _scale(low, high, PLOT_TOP, PLOT_BOTTOM) if high > low else lambda _: PLOT_H / 2


def _path(kind: str, d: str) -> str:
    return f'<path class="{kind}" d="{d}" />' if d else ""


def _spots(places) -> str:
    return "".join(f"M{_c(x)} {_c(y)}{DAY_DOT}" for x, y in places)


def _through(places) -> str:
    return "".join(f"{'L' if n else 'M'}{_c(x)} {_c(y)}" for n, (x, y) in enumerate(places))


def _near(points: list[tuple], most: int | None) -> list[list[tuple]]:
    """Points by their place on a line of days or weeks, cut where the next is over so many places on. None: never cut."""
    runs: list[list[tuple]] = []
    for point in points:
        if runs and (most is None or point[0] - runs[-1][-1][0] <= most):
            runs[-1].append(point)
        else:
            runs.append([point])
    return runs


def _plotted(title: str, desc: str, keys: list[tuple[float, str]], shapes: list[str], under: list[str], over: str = "",
             ends: str = "") -> str:
    """The grid: over it what stands over the picture alone, then the keys, the picture and the names at its end."""
    lines = _strip_keys([(y, _key_lines(words)) for y, words in keys], PLOT_H)
    foot = " ".join(f"<span>{escape(together(text))}</span>" for text in under)
    return "\n".join(filter(None, (
        f'<div class="strips{" has-ends" if ends else ""}">', over, _keys_svg(lines, _keys_wide([lines]), PLOT_H),
        f'<svg class="strip-line plot" viewBox="0 0 {STRIP_W} {PLOT_H}" preserveAspectRatio="none" role="img" '
        f'aria-label="{escape(f"{title}. {desc}")}" xmlns="{SVG_NS}">{"".join(shapes)}</svg>', ends,
        f'<p class="strip-dates">{foot}</p>', "</div>")))


def _ends_of(marks_: list[tuple[float, str]], y, small) -> list[tuple[float, str]]:
    """The keys of a scale: its highest mark and its lowest, or the nought it starts from (_from_nought), or the one there is."""
    high, low = max(marks_, key=lambda m: m[0]), min(marks_, key=lambda m: m[0]) if small else (0, "0")
    return [(y(m[0]), m[1]) for m in ([high] if high[0] == low[0] or high[1] == low[1] else [high, low])]


def _first_down(text: str) -> str:
    return text[:1].lower() + text[1:]


def _note(*says: str) -> str:
    return f'<p class="bar-note">{escape(together(" ".join(filter(None, says))))}</p>'


def _stretches(groups) -> list[Callable[[float], float]]:
    """For each stretch of days its own n -> x, a day as wide as the next, all of them in a row across the picture. The
    spell itself is never over EVENT_MOST of it, so that there is room to read what is on either side."""
    long = [item["span"][1] - item["span"][0] + 1 for item in groups]
    whole = sum(long)
    shares = [min(Fraction(n, whole), EVENT_MOST) if item["key"] == around.DURING else None for item, n in zip(groups, long)]
    left = (1 - sum(s for s in shares if s is not None)) / sum(n for n, s in zip(long, shares) if s is None)
    out, at = [], Fraction(0)
    for item, n, share in zip(groups, long, shares):
        wide = share or n * left
        out.append(lambda day, at=at, first=item["span"][0], each=wide / n: float(
            (at + (Fraction(day) - first) * each) * STRIP_W))
        at += wide
    return out


def _around(groups, title: str, small) -> Markup:
    """Before, during and after on one line of days counted from what happened, which is shaded, with each stretch's average
    as a level line and in words over it. One time has a dot for each mark. Several have a thin line each, and their middle
    as the one strong line. What is in no average is hollow, and the level line stops before it."""
    several = any(len(item["lines"]) > 1 for item in groups)
    over = _rows([_row_head(item) for item in groups], title, "bar-rows around-heads")
    held = [(number, words) for item in groups for _, line in item["lines"] for _, number, words, _ in line]
    if not held:
        return Markup(over)
    levels = [_group(item)[1] for item in groups]
    numbers = [number for number, _ in held] + [float(level) for level in levels if level is not None]
    y = _upright(_from_nought(numbers, small), small)
    bands, edges, thin, spots, dots, hollow, strong, level_lines = [], [], [], [], [], [], [], []
    for item, across, level in zip(groups, _stretches(groups), levels):
        first, last = item["span"]
        left, right, counted = across(first), across(last + 1), last - item["late"]

        def place(n, number, across=across) -> tuple[float, float]:
            return across(n + Fraction(1, 2)), y(number)
        if item["key"] == around.DURING:
            bands.append(f'<rect x="{_c(left)}" y="0" width="{_c(right - left)}" height="{PLOT_H}" />')
        edges.append(left)
        for _, line in item["lines"]:
            if several:
                runs = _near(line, item["near"])
                thin += [_through(place(n, number) for n, number, *_ in run) for run in runs if len(run) > 1]
                spots += [place(run[0][0], run[0][1]) for run in runs if len(run) == 1]
            else:
                for n, number, _, counts in line:
                    (dots if counts else hollow).append(place(n, number))
        for run in _near([m for m in item["middle"] if m[0] <= counted], item["near"] or 1):
            (strong if len(run) > 1 else dots).append(_through(place(*m) for m in run) if len(run) > 1 else place(*run[0]))
        hollow += [place(*m) for m in item["middle"] if m[0] > counted]
        if level is not None:
            level_lines.append(f"M{_c(left)} {_c(y(float(level)))}H{_c(across(counted + 1))}")
    shapes = [f'<g class="mark-bands">{"".join(bands)}</g>' if bands else "",
              *(_path("mark-edge", f"M{_c(x)} 0V{PLOT_H}") for x in edges[1:]),
              _path("plot-thin", "".join(thin)), _path("plot-spot", _spots(spots)), _path("plot-strong", "".join(strong)),
              _path("plot-level", "".join(level_lines)), _path("plot-dot", _spots(dots)),
              _path("plot-ring", _spots(hollow)), _path("plot-hole", _spots(hollow))]
    under = []
    for item in groups:
        n = item["span"][1] - item["span"][0] + 1
        long = _count(n, "day", "days")
        under.append((f"up to {long}" if several and n > 1 else long) if item["key"] == around.DURING else f"{long} {item['key']}")
    size = groups[0]["near"] or 1
    one = f"{formatting.show(size, 'count')} days together" if size > 1 else "one day"
    points = f", with a point for {one}" if size > 1 else ""
    note = _note(f"A thin line is one time{points}." if several else f"One dot is {one}.",
                 "What is thick is their middle." if several and (strong or dots) else "",
                 "A level line is an average." if level_lines else "",
                 "What is hollow is in no average." if hollow else "")
    desc = " ".join(f"{name}: {words}." for name, _, words in map(_group, groups))
    return Markup(f"{_plotted(title, desc, _ends_of(held, y, small), shapes, under, over)}\n{note}")


KEY_W = 20  # px of a line's piece in the key, beside its name


def _key_line(n: int) -> str:
    """A short piece of the n-th line, as it is drawn."""
    dot = _spots([(KEY_W / 2, 5)])
    return _path(f"line-{n}", f"M1 5H{KEY_W - 1}") + _path(f"line-dot-{n}", dot) + _path(f"line-hole-{n}", dot)


def _beside(groups, title: str, small) -> Markup:
    """2 or 3 lines by week over one another, each with its own stroke and its own mark, a piece of both beside its name,
    and named at its end."""
    drawn = [[mark for _, line in item["lines"] for mark in line] for item in groups]
    held = [(number, words) for line in drawn for _, number, words, _ in line]
    weeks = [n for line in drawn for n, *_ in line]
    y, first, last = _upright(_from_nought([number for number, _ in held], small), small), min(weeks), max(weeks)

    def place(n, number, *_) -> tuple[float, float]:
        return STRIP_IN + (n - first) / ((last - first) or 1) * (STRIP_W - 2 * STRIP_IN), y(number)
    shapes, names, heads = [], [], []
    for at, (item, line) in reversed([*enumerate(zip(groups, drawn), 1)]):  # the first is over the others
        dots = _spots(place(*mark) for mark in line)
        runs = [run for run in _near(line, 1) if len(run) > 1]
        shapes += [_path(f"line-{at}", "".join(_through(place(*mark) for mark in run) for run in runs)),
                   _path(f"line-dot-{at}", dots), _path(f"line-hole-{at}", dots)]
        said, when = item["end"]
        head, *more = _key_lines(said)  # on 2 lines at most, cut where the second ends: the row over it has all of it
        names.append((y(line[-1][1]), [marks._fitted(text, KEY_MAX, KEY_SIZE) for text in filter(None, (head, " ".join(more)))]
                      + [together(when)], at))
        piece = f'<svg class="line-key" viewBox="0 0 {KEY_W} 10" aria-hidden="true">{_key_line(at)}</svg> '
        heads.insert(0, _row_head(item, piece))
    wide = math.ceil(KEY_W + GAP + max(marks._wide(text, KEY_SIZE) for _, said, _ in names for text in said))
    ends = []
    for top, (_, said, at) in zip(_spaced([(y_, len(said)) for y_, said, _ in names], PLOT_H), names):
        ends.append(f'<g transform="translate(0 {_c(top + KEY_LINE / 2 - 5)})">{_key_line(at)}</g>')
        ends += [f'<text x="{KEY_W + GAP}" y="{_c(top + KEY_LINE * (n + .5) + KEY_SIZE / 3)}">{escape(text)}</text>'
                 for n, text in enumerate(said)]
    ends = (f'<svg class="strip-ends" width="{wide}" height="{PLOT_H}" viewBox="0 0 {wide} {PLOT_H}" aria-hidden="true" '
            f'xmlns="{SVG_NS}">{"".join(ends)}</svg>')

    def week(n: int) -> str:
        return f"week {n}" if n > 0 else f"{_count(-n, 'week', 'weeks')} before"
    desc = " ".join(f"{name}: {words}." for name, _, words in map(_group, groups))
    return Markup("\n".join((_rows(heads, title), _plotted(title, desc, _ends_of(held, y, small), shapes, [week(first), week(last)],
                                                             ends=ends))))


def _band(groups, title: str, small) -> Markup:
    """A usual range: the band between its low and its high end, a dot for each of its days, and the day it is held against
    as the large one."""
    [usual], others = [g for g in groups if g.get("low") is not None], [g for g in groups if g.get("low") is None]
    low, high = usual["low"], usual["high"]
    now = [(day, number, words) for item in others for day, number, words in item["points"]]
    held = [*usual["points"], *now]
    y = _upright([float(number) for _, number, _ in held], small)
    first, last = min(day for day, *_ in held), max(day for day, *_ in held)
    x = _strip_x(first, last)
    top, bottom = y(high), y(low)
    shapes = [f'<rect class="plot-band" x="0" y="{_c(top)}" width="{STRIP_W}" height="{_c(bottom - top)}" />',
              _path("strip-grid", f"M0 {_c(top)}H{STRIP_W}M0 {_c(bottom)}H{STRIP_W}"),
              _path("plot-dot", _spots((x(day), y(number)) for day, number, _ in usual["points"])),
              _path("strip-dot is-latest", _spots((x(day), y(number)) for day, number, _ in now))]
    words = {number: said for _, number, said in usual["points"]}
    keys = [(y(end), words[end]) for end in dict.fromkeys((high, low))]
    least, most = min(held, key=lambda p: p[1])[2], max(held, key=lambda p: p[1])[2]
    range_ = f"always {least}" if least == most else f"lowest {least}, highest {most}"
    note = _note(f"One dot is one day: {range_}.",
                 "The band is the usual range.", *(
                     f"The large dot is {_first_down(_group(item)[0])}." for item in others))
    desc = " ".join(f"{name}: {said}." for name, _, said in map(_group, groups))
    return Markup("\n".join((_rows([_row_head(item) for item in groups], title), _plotted(
        title, desc, keys, shapes, [formatting.day(day, last) for day in dict.fromkeys((first, last))]), note)))


def _bar_rows(groups, title: str, small) -> Markup:
    """A bar for each group from nought, the longest across the whole width. A group with no figure says so and has none."""
    rows = [_group(item) for item in groups]
    longest = max((number for _, number, _ in rows if number is not None), default=0)
    out = []
    for item, (name, number, words) in zip(groups, rows):
        bar = "" if number is None or number <= 0 else (
            f'<path d="M0 {_c(BAR_H / 2)}H{_c(max(BAR_LEAST, number / longest * BAR_W))}" />')
        out.append(f'{_row_head(item)}<svg class="bar-line" viewBox="0 0 {BAR_W} {BAR_H}" preserveAspectRatio="none" '
                   f'aria-hidden="true" xmlns="{SVG_NS}"><title>{escape(name)}: {escape(words)}</title>{bar}</svg>')
    return Markup(_rows(out, title))


# What a group holds, and the form that draws it, the first that any of them has. With none of these it has bars.
#   span     its stretch of a line of days, with lines, middle, near and late (services/reads_around.py)
#   lines    its marks by week, with end, its name in two parts
#   low      the low end of a usual range, with high and points
#   points   (day, number, words) of each of its days
# app/inside.py stands on this module, so it is asked for when it is drawn.
FORMS = {"under": lambda *drawn: inside.svg(*drawn), "span": _around, "lines": _beside, "low": _band, "points": _dot_rows}


def bars_svg(groups, title: str = "Figures by group", small=None) -> Markup:
    """A comparison's groups, in the order given, each with its name, its figure and the days it rests on, drawn in the form
    that they have the figures for. Its scale covers LEAST_CHANGES of small, but for the bars, which start at nought. title
    names the list. Empty for no group."""
    groups = list(groups or ())
    form = next((draw for field, draw in FORMS.items() if any(item.get(field) is not None for item in groups)), _bar_rows)
    return form(groups, title, small) if groups else Markup("")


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
