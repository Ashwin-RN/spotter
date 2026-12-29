"""The drawings of the 4 signed-in pages: Today, Progress, Goals and Settings (contract signed-in-look.md). Services'
figures in, SVG out. Pure: nothing is read, and no figure a person reads is worked out here. What is here is geometry.

  dial(food, meals)            the day's kcal round a dial, its goal at 5/6 of the way
  bar(now, target, parts)      the same thing flat: protein, carbs and fat, and a week's targets
  water(points, ...)           a line over days on its water, edge to edge: a goal's path, a limit
  weight(chart, ...)           the same for body weight: a line through the weigh-ins, each a dot on it
  days(rows, target)           what was eaten on each of 7 days
  spark(values, widest)        a lift's estimated max, beside its name
  way(goal)                    from a goal's start to its target: where it is, and where today's plan is

The pages' policy refuses a style attribute, so every place is an SVG attribute, and a length across is a share of the
width. Colours, strokes and motion are app/static/site/signed-in.css's, through the class names. A line keeps its thickness
and a dot its roundness however wide the page is: the line is drawn in a box that stretches, the dots and words outside it.

A thing the script picks out (static/site/tabs.js) is drawn hidden, with data-pick; what a finger reads along a line is
in data-points, each [across in %, down, its day, its figure, what else is said of it], written by the server."""
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import date

from markupsafe import Markup, escape

from app import chance, charts, formatting, marks, metrics

_c, _day = charts._c, charts._date

# ---------------------------------------------------------------- the day against its goal

ROOM = 1.2                       # a dial and a bar run to 1.2 times the goal, so there is room to be over it
AIM = 100 / ROOM                 # where the goal stands, in % of the way
FROM, TURN, RADIUS = -200, 220, 82  # the dial: its start and its sweep in degrees, its radius in a 200 wide box
BLOCKS = 10                      # seams a goal: each tenth of it is a block


def _svg(title: str, desc: str, size: str, *shapes: str) -> str:
    """A drawing with its name and what it shows in words. size: its other attributes."""
    return f'<svg {size} role="img"><title>{escape(title)}</title><desc>{escape(desc)}</desc>{"".join(shapes)}</svg>'


def _stretch(name: str, wide: int, height: int, shapes: Iterable[str]) -> str:
    """Shapes in a box that stretches to the width of the drawing it stands in. Each is styled by a class of its own: a rule
    that names the drawing around the box (.spark path) does not reach into it."""
    return (f'<symbol id="{name}" viewBox="0 0 {wide} {height}" preserveAspectRatio="none">{"".join(shapes)}</symbol>'
            f'<use href="#{name}" width="100%" height="{height}"/>')


def _far(value: float, target: float) -> float:
    """How far along a dial or a bar a figure stands, from 0 to 1, held at its end."""
    return min(max(value / (target * ROOM), 0), 1) if target > 0 else 0


def _at(far: float, radius: float) -> str:
    turn = math.radians(FROM + far * TURN)
    return f"{_c(100 + radius * math.cos(turn))} {_c(100 + radius * math.sin(turn))}"


def _arc(kind: str, start: float, end: float, more: str = "") -> str:
    if end <= start:
        return ""
    return (f'<path class="arc {kind}"{more} d="M{_at(start, RADIUS)}A{RADIUS} {RADIUS} 0 '
            f'{int((end - start) * TURN > 180)} 1 {_at(end, RADIUS)}"/>')


def _stretches(parts: Sequence[float], target: float) -> list[tuple[float, float]]:
    """Where each part of a whole stands along it, one after the other."""
    out, so_far = [], 0.0
    for part in parts:
        out.append((_far(so_far, target), _far(so_far + part, target)))
        so_far += part
    return out


def dial(total: float, target: float, parts: Sequence[float], title: str, desc: str) -> Markup:
    """parts: each meal's share of total, in the page's order. title and desc: the drawing in words, as every one here has."""
    if target <= 0:
        return Markup("")
    now, aim = _far(total, target), 1 / ROOM
    out = [_arc("track", 0, 1), _arc("eaten", 0, min(now, aim)),
           *(_arc("picked", start, end, f' data-pick="{i}" hidden') for i, (start, end) in enumerate(_stretches(parts, target))),
           _arc("over", aim, now)]
    seams = "".join(f"M{_at(n / BLOCKS / ROOM, 70)}L{_at(n / BLOCKS / ROOM, 94)}"
                    for n in range(1, int(BLOCKS * ROOM)) if n != BLOCKS)
    turned = _c(FROM + now * TURN + 90)
    out.append(f'<path class="seams" d="{seams}"/><path class="under" d="M{_at(aim, 70)}L{_at(aim, 94)}"/>'
               f'<path class="mark" d="M{_at(aim, 66)}L{_at(aim, 99)}"/>'
               f'<g transform="rotate({turned} 100 100)"><path class="needle" d="M95.8 37L100 2L104.2 37Z"/></g>')
    return Markup(_svg(title, desc, 'viewBox="0 0 200 136"', *out))


def _rect(kind: str, start: float, end: float, more: str = "") -> str:
    return "" if end <= start else (f'<rect class="{kind}"{more} x="{_c(start * 100)}%" width="{_c((end - start) * 100)}%" '
                                    'y="5" height="22"/>')


def _dashed(across: float, top: float, bottom: float) -> str:
    """The goal's mark over a bar, on a gap cut out of it, so it shows on a bar of any colour."""
    place = f'x1="{_c(across)}%" x2="{_c(across)}%" y1="{_c(top)}" y2="{_c(bottom)}"'
    return f'<line class="under" {place}/><line class="mark" {place}/>'


def _over(start: float, end: float) -> str:
    """What is past a goal to stay under, drawn last, over a picked meal too: stripes, so it is seen in any colour a person picks."""
    return "" if end <= start else f'<line class="over" x1="{_c(start * 100)}%" x2="{_c(end * 100)}%" y1="16" y2="16"/>'


def bar(now: float, target: float, parts: Sequence[float], title: str, desc: str, limit: bool = True) -> Markup:
    """32 px high, the width of its place. parts: as dial's. limit: the goal is one to stay under, so what is past it stands apart.
    Past a goal to reach the bar runs on."""
    if target <= 0:
        return Markup("")
    far, aim = _far(now, target), 1 / ROOM
    out = [_rect("track", 0, 1), _rect("eaten", 0, min(far, aim) if limit else far)]
    out += [_rect("picked", start, end, f' data-pick="{i}" hidden') for i, (start, end) in enumerate(_stretches(parts, target))]
    out += [_over(aim, far)] if limit else []
    return Markup(_svg(title, desc, 'class="bar" height="32"', *out, _dashed(AIM, 0, 32)))


# ---------------------------------------------------------------- a line over days, on its water

WIDE = 300                       # the box that stretches
LINE = 8, 280                    # where its first and last day stand, so their dots are whole
WATER = (("w1", 0), ("w2", 13), ("w3", 30))  # the 3 flat blocks, each the line's own shape lower down
HEAD, FOOT = 14, 50              # kept free over the line and under it, in px
DOT, APART = 3, .4                # a dot on its line, and the most of the way to the next one it fills, so a year is no string of beads


def _stretched(runs: list[list[tuple[float, float]]], name: str, height: int, reach: tuple[float, float] | None) -> tuple[list[str], list[str]]:
    """(the water, the line on it). reach: how far the water goes before the first point and past the last, or None."""
    out, lines = [], []
    for n, run in enumerate(runs):
        line = "L".join(f"{_c(x)} {_c(y)}" for x, y in run)
        first = reach[0] if reach and n == 0 else run[0][0]
        last = reach[1] if reach and n == len(runs) - 1 else run[-1][0]
        level = f"{_c(first)} {_c(run[0][1])}L{line}L{_c(last)} {_c(run[-1][1])}"
        shape = f"{name}-{n}"
        out.append(f'<clipPath id="{shape}c"><path id="{shape}" d="M{level}V{height + 60}H{_c(first)}Z"/></clipPath>'
                   f'<g clip-path="url(#{shape}c)">'
                   + "".join(f'<use href="#{shape}" y="{down}" class="{kind}"/>' for kind, down in WATER) + "</g>")
        lines.append(f'<path class="ln" d="M{line}{"h.01" if len(run) == 1 else ""}"/>')
    return out, lines


def water(points: Iterable[tuple], name: str, title: str, desc: str, words, *, today: date, height: int = 104, small=None, breaks=(),
          levels: Sequence[tuple[float, str]] = (), plan: Sequence[tuple] = (), until: date | None = None,
          target: str = "", spells: Iterable = (), dots: Sequence[str] = (), notes: Sequence[str] = (), names: Sequence[str] = ()) -> Markup:
    """points: (day, figure) in order, the figures in the unit they are shown in. name: the drawing's own, for its ids.
    words(figure) says one. small: the least change that matters, so a wobble is never drawn as a wave. levels: (figure,
    its words), each a dashed line across. plan: a goal's two ends, drawn dashed, with target's words at its last.
    until: the last day of the drawing, where that is after the last point's. spells: what was going on, as marks.over
    takes them. dots: each point in words, where each is drawn: on the line, or by themselves where they are too few for one.
    notes: what a finger reads beside each figure, "" for nothing. names: what each point is of, where that is no day.
    Nothing with no point."""
    held = [(charts._on(_day(day), today), float(figure), _day(day)) for day, figure in points]
    if not held:
        return Markup("")
    names = names or [formatting.on_day(real, today) for _, _, real in held]
    plan = [(_day(day), float(figure)) for day, figure in plan]
    beside = [figure for figure, _ in levels] + [figure for _, figure in plan]
    runs, ends = charts._line(held, small, beside, breaks)
    first, last = min([held[0][0], *(d for d, _ in plan)]), max([held[-1][0], until or held[-1][0], *(d for d, _ in plan)])
    start, edge = (0, WIDE) if plan else LINE
    x, y = charts._dates(first, last, start, edge), charts._scale(*ends, HEAD, height - FOOT)
    across = 100 / WIDE
    then = marks.over(spells, first, min(last, today), today)
    under, over = (_stretched([[(x(d), y(v)) for d, v, _ in run] for run in runs], name, height, None if plan else (0, WIDE)))
    out = [_stretch(f"{name}-water", WIDE, height, [*under, *marks.under(then, marks.Plot(x, 0, edge, WIDE), 0, height)])]
    if len(plan) > 1:
        over = [*over, f'<path class="plan" d="M{_c(x(plan[0][0]))} {_c(y(plan[0][1]))}L{_c(x(plan[-1][0]))} {_c(y(plan[-1][1]))}"/>']
    out.append(_stretch(f"{name}-line", WIDE, height, over))
    beside = min((x(after[0]) - x(before[0]) for before, after in zip(held, held[1:])), default=WIDE)
    dot = f'weighed" r="{_c(min(DOT, max(beside * APART, 1)))}"'
    out += [f'<circle class="{dot} cx="{_c(x(d) * across)}%" cy="{_c(y(figure))}">'
            f'<title>{named}: {escape(said)}</title></circle>' for (d, figure, _), named, said in zip(held, names, dots)]
    for figure, said in levels:
        at = _c(y(figure))
        under = y(figure) + 19 < height - 26 or y(figure) < 26  # its words stand under it, or over it near the foot
        out.append(f'<line class="goal" x1="0" x2="100%" y1="{at}" y2="{at}"/><text class="goal-words" x="20" '
                   f'y="{_c(y(figure) + (19 if under else -8))}">{escape(said)}</text>')
    if plan:
        down = y(plan[-1][1])
        rises = down < y(plan[0][1])
        out.append(f'<circle class="dot" cx="100%" cy="{_c(down)}" r="6" transform="translate(-9 0)"/><text class="goal-words end" x="100%" '
                   f'y="{_c(down + (26 if rises else -14))}">{escape(target)}</text>')
    out.append(f'<circle class="sun" cx="{_c(x(held[-1][0]) * across)}%" cy="{_c(y(held[-1][1]))}" r="9"/>')
    read = [[round(x(d) * across, 2), round(y(v), 1), names[n], words(v), *filter(None, notes[n:n + 1])]
            for n, (d, v, _) in enumerate(held)]
    return Markup(f'<div class="trail" data-points="{escape(json.dumps(read, ensure_ascii=False, separators=(",", ":")))}">'
                  + _svg(title, desc, f'class="water" height="{height}"', *out) + "</div>") + marks.words(then)


# ---------------------------------------------------------------- 7 days, a lift, and the way to a goal

DAYS_HIGH, ABOVE = 106, 1.25  # px, and the room over the tallest, where the goal's words stand


def days(eaten: Sequence[tuple], target: float | None, target_words: str = "", target_desc: str = "") -> tuple[list[Markup], Markup]:
    """(a bar for each day, the goal's line across them all). eaten: each day's (kcal or None, its day, its figure in words). The
    same scale for each: the tallest, or the goal. A day of 0 kcal keeps a hair of a bar, so it is not taken for one with nothing
    logged, which has none."""
    top = max([k for k, _, _ in eaten if k] + [target or 0, 1]) * ABOVE
    tall = [0 if k is None else max(DAYS_HIGH * k / top, 2) for k, _, _ in eaten]
    bars = [Markup(_svg(day, said, f'height="{DAYS_HIGH}"', f'<rect y="{_c(DAYS_HIGH - high)}" width="100%" height="{_c(high)}" '
                                                            f'rx="{_c(min(3, high / 2))}"/>'))
            for high, (_, day, said) in zip(tall, eaten)]
    if not target:
        return bars, Markup("")
    at = DAYS_HIGH * (1 - target / top)
    return bars, Markup(_svg("Your target", target_desc, f'class="aim" height="{DAYS_HIGH}"',
                             f'<line class="goal" x1="0" x2="100%" y1="{_c(at)}" y2="{_c(at)}"/>',
                             f'<text class="goal-words end" x="100%" y="{_c(max(at - 6, 13))}">{escape(target_words)}</text>'))


def reach(lines: Iterable[Sequence[float]]) -> float:
    """The widest any of these lines goes, as a share of its own lowest: what the lines beside each other are all drawn to."""
    return max((max(line) / min(line) - 1 for line in lines if line and min(line) > 0), default=0)


def spark(values: Sequence[float], widest: float, name: str, title: str, words) -> Markup:
    """The shape of a lift alone, its figure beside it. widest: reach() of every lift drawn with it, so a lift that rose twice as
    much is drawn twice as steep. name: the drawing's own, for its id. words(value) says one. The line's box stretches, its last
    session's dot does not. Nothing under 2."""
    if len(values) < 2:
        return Markup("")
    low, high = min(values), max(values)
    step, tall = 58 / (len(values) - 1), max(high - low, widest * low) or 1
    at = [(n * step, 23 - (v - low) / tall * 20) for n, v in enumerate(values)]
    line = "L".join(f"{_c(x)} {_c(y)}" for x, y in at)
    return Markup(_svg(title, f"{formatting.show(len(values), 'count')} sessions, from {words(values[0])} to {words(values[-1])}.",
                       'class="spark" height="26"', _stretch(name, 58, 26, [f'<path class="ln thin" d="M{line}"/>']),
                       f'<circle cx="100%" cy="{_c(at[-1][1])}" r="3"/>'))


def way(start: float, now: float, target: float, plan: float | None, title: str, desc: str) -> Markup:
    """From a goal's start, at the left, to its target, at the right. A goal that went the wrong way stands at its start. Where
    today's plan is, a dashed mark, named under the bar."""
    whole = target - start
    if not whole:
        return Markup("")
    far = [min(max((v - start) / whole, 0), 1) for v in (now, start if plan is None else plan)]
    at, mark = far[1] * 100, ""
    if plan is not None:
        side = "" if at < 6 else " end" if at > 94 else " mid"  # its name stays inside the bar's width
        mark = _dashed(min(max(at, .6), 99.4), 0, 26) + f'<text class="goal-words{side}" x="{_c(at)}%" y="42">Plan</text>'
    return Markup(_svg(title, desc, f'class="way" height="{44 if mark else 26}"', '<rect class="track" y="4" width="100%" height="18"/>',
                       f'<rect class="eaten" y="4" width="{_c(far[0] * 100)}%" height="18"/>', mark))


def weight(chart: Mapping, name: str, *, today: date, units=None, height: int = 104, spells: Iterable = ()) -> Markup:
    """Body weight: a line through the weigh-ins as they were logged, the later one of a day, or over a long time through the
    average of each week, and the goal's line where there is one. What is read out of it as a whole goes from the
    first weigh-in to the latest one. chart: progress.bodyweight_chart's."""
    def shown(kg):
        return formatting.convert(float(kg), "weigh_in", units)

    goal, held = chart["goal"], [(p["date"], float(p["kg"])) for p in chart["points"]]
    counted, weighed = charts.weighed(chart, today, units, formatting.on_day)
    weekly = chart["by"] == "week"
    said = {shown(kg): formatting.show(kg, "bodyweight_derived" if weekly else "weigh_in", page=True, units=units) for _, kg in held}
    usual = sum(shown(kg) for _, kg in held) / len(held)
    line = [(shown(goal["target_kg"]), f"Goal {charts._goal_weight(float(goal['target_kg']), units)}")] if goal else []
    first, last = (f"{formatting.show(chart[end]['kg'], 'weigh_in', units=units)} on {formatting.on_day(chart[end]['date'], today)}"
                   for end in ("first", "latest"))  # read out, so with plain spaces
    desc = f"From {first} to {last}{f'. {line[0][1]}' if line else ''}. {counted}"

    def noted(weigh_ins: int) -> str:
        return "1 weigh-in" if weigh_ins == 1 else f"The average of {formatting.show(weigh_ins, 'count')} weigh-ins"
    return water([(d, shown(kg)) for d, kg in held], name, "Body weight", desc, said.__getitem__, today=today, height=height,
                 small=chance.small("weight", usual), breaks=chart["breaks"], levels=line, spells=spells,
                 dots=weighed, notes=[noted(p.get("weigh_ins", 1)) for p in chart["points"]] if weekly else (),
                 names=[f"Week of {formatting.on_day(metrics.week_start(_day(d)), today)}" for d, _ in held] if weekly else ())
