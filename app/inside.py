"""One workout, set by set, as a drawing (contract figures-phase-2, 2h): the sets of one lift in their order, each at the
height of its number, with that number and its unit over it and short lines of text under it. A thin line goes down from each, and none
from one to the next, which would run through the numbers.

Pure: a Read's groups in, markup out. The scale, the marks, the text sizes and the classes are those of app/charts.py, so it
has the stylesheet's colours by day and by night and nothing of its own.

  svg(groups, title, small)    groups: one for each set, in order: {said, value, words, under}. value: its height, None for a
                               set that has none. under: its short lines, the same number of them for every set, "" where
                               nobody said. small: the least change that matters, which the height holds 4 of.

The sets stand in as many rows as they need for no two texts to touch, all on one scale, so 60 sets are read as 3 are, on a
phone too. A line that no set has a word for is left out."""
import re

from markupsafe import Markup

from app import charts

WIDTH = 360          # chart units, as the other charts
PLOT = 44            # the height the sets rise over
ROW_GAP = 14         # between one row and the next
OVER = 9             # from a dot up to the foot of its number
LINE = 18            # from one line of text to the next: charts.AXIS and a little


def svg(groups, title: str = "Sets", small=None) -> Markup:
    known = [item["value"] for item in groups if item["value"] is not None]
    if not known:
        return Markup("")
    lines = [[item["said"] for item in groups], *(
        [item["under"][n] for item in groups] for n in range(max(len(item["under"]) for item in groups)))]
    lines = [line for line in lines if any(line)]
    over = ["" if item["value"] is None else item["words"] for item in groups]
    widest = max(charts.text_width(text, bold=line is over) for line in (over, *lines) for text in line)
    across = max(1, min(len(groups), int(WIDTH // (widest + charts.GAP))))
    step = WIDTH / across
    top = charts.AXIS + OVER
    height = top + PLOT + OVER + LINE * len(lines)
    rows = [range(at, min(at + across, len(groups))) for at in range(0, len(groups), across)]
    ends = charts._covers(min(known), max(known), small)
    flat = ends[0] == ends[1]

    def x(n: int) -> float:
        return step * (n % across + .5)

    def y(n: int, value) -> float:
        start = (n // across) * (height + ROW_GAP) + top
        return start + PLOT / 2 if flat else charts._scale(*ends, start, start + PLOT)(value)

    desc = "; ".join(", ".join(filter(None, (f"{item['said']}: {item['words']}", *item["under"]))) for item in groups)
    out = charts._svg_open("inside-" + re.sub(r"\W+", "-", title.casefold()), title, f"{desc}.", WIDTH,
                           round(len(rows) * (height + ROW_GAP) - ROW_GAP + charts.AXIS / 3))
    for at, row in enumerate(rows):
        foot = at * (height + ROW_GAP) + top + PLOT + OVER
        out.append(f'<line class="grid" x1="0" x2="{WIDTH}" y1="{charts._c(foot)}" y2="{charts._c(foot)}" />')
        for n in row:
            value = groups[n]["value"]
            if value is not None:
                place = y(n, value)
                out.append(f'<line class="grid" x1="{charts._c(x(n))}" x2="{charts._c(x(n))}" y1="{charts._c(place)}" '
                           f'y2="{charts._c(foot)}" />')
                out.append(f'<circle class="dot" cx="{charts._c(x(n))}" cy="{charts._c(place)}" r="4" />')
                _text(out, "axis value", over[n], x(n), place - OVER)
            for down, line in enumerate(lines, 1):
                _text(out, "axis", line[n], x(n), foot + LINE * down - 1)
    return charts._close(out)


def _text(out: list[str], cls: str, text: str, centre: float, y: float) -> None:
    if text:
        charts._label(out, f"{cls} mid", text, (centre, centre), y)
