"""The drawings of the 4 signed-in pages: Today, Progress, Goals and Settings (contract signed-in-look.md). Services'
figures in, SVG out. Pure: nothing is read, and no figure a person reads is worked out here. What is here is geometry.

  dial(food, meals)            the day's kcal round a dial, its goal at 5/6 of the way
  bar(now, target, parts)      the same thing flat: protein, carbs and fat, and a week's targets
  water(points, ...)           a line over days, edge to edge: a goal's path, a limit
  weight(chart, ...)           the same for body weight: a line through the weigh-ins, each a dot on it
  days(rows, aims)             what was eaten on each of 7 days, by the target each day had
  spark(values, widest)        a lift's estimated max, beside its name
  strip(days, ...)             the last 7 days of a thing they track, small, beside its name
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
from itertools import groupby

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


def dial(total: float, target: float, parts: Sequence[float], title: str, desc: str, limit: bool = True) -> Markup:
    """parts: each meal's share of total, in the page's order. title and desc: the drawing in words, as every one here has."""
    if target <= 0:
        return Markup("")
    now, aim = _far(total, target), 1 / ROOM
    out = [_arc("track", 0, 1), _arc("eaten", 0, now),
           *(_arc("picked", start, end, f' data-pick="{i}" hidden') for i, (start, end) in enumerate(_stretches(parts, target))),
           _arc("over", aim, now) if limit else ""]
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
    """What is past a goal to stay under: stripes cut out of it, drawn last, so each part keeps its own colour, a picked meal too."""
    return "" if end <= start else f'<line class="over" x1="{_c(start * 100)}%" x2="{_c(end * 100)}%" y1="16" y2="16"/>'


def bar(now: float, target: float, parts: Sequence[float], title: str, desc: str, limit: bool = True) -> Markup:
    """32 px high, the width of its place. parts: as dial's. limit: the goal is one to stay under, so what is past it is striped.
    Past a goal to reach the bar runs on."""
    if target <= 0:
        return Markup("")
    far, aim = _far(now, target), 1 / ROOM
    out = [_rect("track", 0, 1), _rect("eaten", 0, far)]
    out += [_rect("picked", start, end, f' data-pick="{i}" hidden') for i, (start, end) in enumerate(_stretches(parts, target))]
    out += [_over(aim, far)] if limit else []
    return Markup(_svg(title, desc, 'class="bar" height="32"', *out, _dashed(AIM, 0, 32)))


# ---------------------------------------------------------------- a line over days

WIDE = 300                       # the box that stretches
LINE = 8, 280                    # where its first and last day stand, so their dots are whole
HEAD, FOOT = 14, 50              # kept free over the line and under it, in px
DOT, APART = 3, .4                # a dot on its line, and the most of the way to the next one it fills, so a year is no string of beads


def _lines(runs: list[list[tuple[float, float]]]) -> list[str]:
    """The line of each stretch. A stretch of 1 day is a point."""
    return [f'<path class="ln" d="M{"L".join(f"{_c(x)} {_c(y)}" for x, y in run)}{"h.01" if len(run) == 1 else ""}"/>' for run in runs]


def water(points: Iterable[tuple], name: str, title: str, desc: str, words, *, today: date, height: int = 104, small=None, breaks=(),
          levels: Sequence[tuple[float, str]] = (), plan: Sequence[tuple] = (), until: date | None = None,
          target: str = "", spells: Iterable = (), dots: Sequence[str] = (), notes: Sequence[str] = (), names: Sequence[str] = (),
          listed: bool = True) -> Markup:
    """points: (day, figure) in order, the figures in the unit they are shown in. name: the drawing's own, for its ids.
    words(figure) says one. small: the least change that matters, so a wobble is never drawn as a wave. levels: (figure,
    its words), each a dashed line across. plan: a goal's two ends, drawn dashed, with target's words at its last.
    until: the last day of the drawing, where that is after the last point's. spells: what was going on, as marks.over
    takes them. dots: each point in words, where each is drawn: on the line, or by themselves where they are too few for one.
    notes: what a finger reads beside each figure, "" for nothing. names: what each point is of, where that is no day.
    listed: whether what was going on is said under the drawing; the page says it elsewhere where not. Nothing with no point."""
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
    under, over = marks.under(then, marks.Plot(x, 0, edge, WIDE), 0, height), _lines([[(x(d), y(v)) for d, v, _ in run] for run in runs])
    out = [_stretch(f"{name}-under", WIDE, height, under)] if under else []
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
                  + _svg(title, desc, f'class="water" height="{height}"', *out) + "</div>") + (marks.words(then) if listed else "")


# ---------------------------------------------------------------- 7 days, a lift, and the way to a goal

DAYS_HIGH, ABOVE = 106, 1.25  # px, and the room over the tallest, where the goal's words stand
UNDER_WORDS = 3  # how many of the last days those words reach over, on a phone 320 px wide


def stretches(aims: Sequence[float | None]) -> list[tuple[int, int, float]]:
    """(its first day's place, its last one's, the target) of each run of days that had the same target. A day with none is in no run."""
    out = []
    for aim, held in groupby(enumerate(aims), key=lambda one: one[1]):
        places = [n for n, _ in held]
        out += [(places[0], places[-1], aim)] if aim else []
    return out


def days(eaten: Sequence[tuple], aims: Sequence[float | None] | None, target_words: str = "", target_desc: str = "") -> tuple[list[Markup], Markup]:
    """(a bar for each day, the goal's line across them all). eaten: each day's (kcal or None, its day, its figure in words). aims: the
    target each of those days had, so where it moved the line steps, 1 joined line as a stair is, and a day that had none has no line.
    target_words: today's. The same scale for each: the tallest, or the highest target. A day of 0 kcal keeps a hair of a bar, so it
    is not taken for one with nothing logged, which has none."""
    runs = stretches(aims or ())
    top = max([k for k, _, _ in eaten if k] + [aim for _, _, aim in runs] + [1]) * ABOVE
    tall = [0 if k is None else max(DAYS_HIGH * k / top, 2) for k, _, _ in eaten]
    bars = [Markup(_svg(day, said, f'height="{DAYS_HIGH}"', f'<rect y="{_c(DAYS_HIGH - high)}" width="100%" height="{_c(high)}" '
                                                            f'rx="{_c(min(3, high / 2))}"/>'))
            for high, (_, day, said) in zip(tall, eaten)]
    if not runs:
        return bars, Markup("")
    line, before = [], None
    for first, last, aim in runs:  # a step stands in the gap between 2 bars
        at, start, end = DAYS_HIGH * (1 - aim / top), 100 * first / len(eaten), 100 * (last + 1) / len(eaten)
        if before and before[0] == first - 1:
            line.append(f'<line class="goal" x1="{_c(start)}%" x2="{_c(start)}%" y1="{_c(before[1])}" y2="{_c(at)}"/>')
        line.append(f'<line class="goal" x1="{_c(start)}%" x2="{_c(end)}%" y1="{_c(at)}" y2="{_c(at)}"/>')
        before = last, at
    if target_words:  # over every line they reach, so none runs through them
        over = min(DAYS_HIGH * (1 - aim / top) for _, last, aim in runs if last >= len(eaten) - UNDER_WORDS)
        line.append(f'<text class="goal-words end" x="100%" y="{_c(max(over - 6, 13))}">{escape(target_words)}</text>')
    return bars, Markup(_svg("Your target", target_desc, f'class="aim" height="{DAYS_HIGH}"', *line))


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


PLACE, STEP, WIDTH = 14, 18, 122  # of a strip, in px: a day's block, from one to the next, and all 7
FOOT, TALL, LEAST, SEEN, LOW = 34, 31, 3, 7, 9  # its floor, its tallest block and its lowest, the least of what is past a limit, and a block of a figure nobody knows


def _torn(x: float, y: float, wide: float, foot: float) -> str:
    """A block with a torn end: not all of it is known. Its teeth take no more than a third of it."""
    deep = min(4, (foot - y) / 3)
    return "".join((f"M{_c(x)} {_c(foot)}V{_c(y)}", *(f"L{_c(x + wide * n / 4)} {_c(y + (deep if n % 2 else 0))}" for n in range(1, 5)), f"V{_c(foot)}Z"))


def _cuts(left: float, top: float, right: float, bottom: float, apart: int = 5) -> str:
    """Stripes at a slant over a box: what is past a limit."""
    lines = ((max(left, k + top), min(right, k + bottom), k) for k in range(math.ceil((left - bottom) / apart) * apart, math.ceil(right - top), apart))
    return "".join(f"M{_c(a)} {_c(a - k)}L{_c(b)} {_c(b - k)}" for a, b, k in lines if b > a)


def _week_bar(done: float, aim: float, part: bool) -> str:
    """A week against its target, over the days of it. part: not all of it is known, so its end is torn."""
    past, across = done > aim, WIDTH - 1
    end = min(across * aim / done, WIDTH - 10) if past else across if aim else 0
    full = across if past else across * done / aim if aim else 0
    tooth = min(4, full / 3) if part else 0
    shapes = [f'<path class="full" d="M0 0H{_c(full)}{"".join(f"L{_c(full - (tooth if n % 2 else 0))} {n * 3}" for n in range(1, 5))}H0Z"/>'] if full else []
    if not past and full < end:
        shapes.append(f'<path class="to-go" d="M{_c(full)} 1H{across}V11H{_c(full)}"/>')
    if past:
        shapes.append(f'<path class="past" d="{_cuts(end, 0, across, 12)}"/>')
    return "".join((*shapes, f'<path class="aim" d="M{_c(max(end, 1))} -3V15"/>'))


def strip(days: Iterable[tuple[int, float | None, bool, bool]], title: str, desc: str, *, reading: bool = False, aim: float | None = None,
          limit: bool = False, week: tuple[float, float, bool] | None = None) -> Markup:
    """7 places, the last one today. days: (its place from 0 to 6, its figure or None, whether anything is logged, whether some of it is
    not known). A block is a day's sum, and a mark at a height a reading, which does not add up. A flat line is a day with nothing
    logged, and a low torn block one whose figure nobody knows. aim: the target of a day, dashed, with what is left of today as an
    outline up to it, and stripes past it where it is a limit. week: (the sum, the target, whether some is not known) of one for a week."""
    days = list(days)
    known = [value for _, value, _, _ in days if value is not None]
    top, low = max([*known, aim or 0], default=0) or 1, min(known, default=0)
    past = limit and aim is not None and any(value > aim for value in known)
    level = None if aim is None else max(LEAST, min(TALL * aim / top, TALL - SEEN if past else TALL)) if aim else 0

    def height(value: float) -> float:
        if level is None or value <= aim:
            return max(LEAST, value / aim * level if aim else TALL * value / top)
        return level + max(SEEN if limit else 0, (value - aim) / (top - aim) * (TALL - level))

    out, cuts = [], []
    for place, value, logged, torn in days:
        x, y = place * STEP, FOOT
        if not logged:
            out.append(f'<path class="empty" d="M{x} {FOOT + 1}h{PLACE}"/>')
        elif reading:
            at = 6 + (top - value) / (top - low) * (FOOT - 12) if top > low else FOOT / 2
            out.append(f'<path class="full" d="M{x} {_c(at - 3)}h{PLACE}v6h-{PLACE}z"/>')
        else:
            y = FOOT - (LOW if value is None else height(value))
            if value is not None and past and value > aim:
                cuts.append(_cuts(x, y, x + PLACE, FOOT - level))
            out.append(f'<path class="full" d="{_torn(x, y, PLACE, FOOT) if torn else f"M{x} {FOOT}V{_c(y)}h{PLACE}V{FOOT}Z"}"/>')
        if place == 6 and level is not None and y - (FOOT - level) > 2:
            out.append(f'<path class="to-go" d="M{x + 1} {_c(y)}V{_c(FOOT - level)}h{PLACE - 2}V{_c(y)}"/>')
    if cuts:
        out.append(f'<path class="past" d="{"".join(cuts)}"/>')
    if level is not None:
        out.append(f'<path class="aim" d="M0 {_c(FOOT - level)}H{WIDTH}"/>')
    down = 22 if week else 0
    high = FOOT + 6 + down
    return Markup(_svg(title, desc, f'class="strip" viewBox="0 -4 {WIDTH} {high}" width="{WIDTH}" height="{high}"',
                       _week_bar(*week) if week else "", f'<g transform="translate(0 {down})">{"".join(out)}</g>'))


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
