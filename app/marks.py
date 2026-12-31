"""What was going on then, laid over a chart (contract figures-phase-3.md, 3g, "Marks on a chart"). Pure: spells and a
chart's measures in, markup out. Nothing is read, counted or compared here.

  over(spells, first, last, today)    the marks of a chart's dates: at most MOST, the longest first, and how many more
  each(marks)                         each of them in words, one by one, for a page that says them in a row of its own
  under(marks, plot, top, bottom)     the shapes, for a drawing to put in before its data
  heads(marks, plot, width, size)     each mark's word over the plot, with a thin line down to it, and the room they take
  numbered(marks)                     the same marks from the left, for a drawing that has a number over each line in place of its word
  strip_heads(marks, plot, wide)      those numbers, as a drawing of its own over the row of strips
  words(marks, in_order)              every mark in words, for beside the chart. in_order: with the numbers that strip_heads gives

A spell is read by attribute: said (the person's own words, or the source's), first, and last, None where no last day was
said. One day is a thin line. A stretch is a shaded band, from the start of its first day to the end of its last, cut at
the chart's edges, with a thin line where it starts and where it ends: an end the chart cuts off, or nobody has said, has
no line. With no last day said it runs to today, and the words say so.

All of it takes over()'s answer, so the picture and the words can not name different marks. With no spell in the dates
every one of them gives nothing.

Colours, sizes of text and strokes are the stylesheet's, through the class names, as in app/charts.py. A place across is a
share of the drawing's width and a distance from it in the text's own units, so words that stand apart at the narrowest
width stand further apart at any other.
"""

import math
import unicodedata
from collections.abc import Callable, Iterable
from datetime import date
from typing import NamedTuple

from markupsafe import Markup, escape

from app import charts, formatting
from app.around import MOST

GAP = 4             # the least between a word and another word, or another mark's line
LINE = 1.25         # from one row of words to the next, in text sizes
CUT = "-"           # after a word broken off where the room ends, as in print: words() has all of it
NARROWEST = 280     # px of a page's column on the narrowest phone, 320 px wide
# A character's width in ems where charts.text_width has not measured it, at least what a system font draws: a wide one
# (Chinese, Japanese, an emoji), one that is written on the letter before it, and any other.
WIDEST, ON_ANOTHER, OTHER = 1.4, 0.0, 1.0


class Mark(NamedTuple):
    said: str
    first: date  # as said, inside the chart or not
    last: date   # as said, or today
    ended: bool  # whether a last day was said


class Marks(NamedTuple):
    shown: tuple[Mark, ...]  # the longest first
    rest: tuple[Mark, ...]   # the others that touch the chart, which are said and not drawn
    first: date              # the chart's own
    last: date
    today: date

    @property
    def more(self) -> int:
        return len(self.rest)


class Plot(NamedTuple):
    """Where a chart's days stand, in the units it is drawn in."""
    x: Callable[[date], float]
    left: float    # the plot's two edges
    right: float
    across: float  # the whole drawing's width


def over(spells: Iterable, first: date, last: date, today: date, most: int | None = MOST) -> Marks:
    """The marks of a chart from first to last. Longest is by the days the chart shows, then the later one. most: None for every
    one of them, for a list that a person opens."""
    held = [Mark(str(s.said), s.first, max(s.first, today) if s.last is None else s.last, s.last is not None)
            for s in spells]
    held = [m for m in held if m.first <= last and m.last >= first]
    held.sort(key=lambda m: (min(m.last, last) - max(m.first, first), m.first), reverse=True)
    shown = tuple(held[:most])
    return Marks(shown, tuple(held[len(shown):]), first, last, today)


def numbered(marks: Marks) -> Marks:
    """The marks from the left, as a drawing with a number over each line counts them: the first is 1."""
    return marks._replace(shown=tuple(sorted(marks.shown, key=lambda m: (max(m.first, marks.first), m.last))))


# ---------------------------------------------------------------- the shapes

def _is_line(mark: Mark) -> bool:
    return mark.ended and mark.first == mark.last


def _ends(marks: Marks, mark: Mark, plot: Plot) -> tuple[float, float]:
    """The two sides of a mark in the plot: both on its day for a line, half a day out from its first and last for a band."""
    if _is_line(mark):
        return plot.x(mark.first), plot.x(mark.first)
    days = (marks.last - marks.first).days
    half = ((plot.x(marks.last) - plot.x(marks.first)) / days if days else plot.right - plot.left) / 2
    left = plot.left if mark.first < marks.first else max(plot.x(mark.first) - half, plot.left)
    right = plot.right if mark.last > marks.last else min(plot.x(mark.last) + half, plot.right)
    return left, right


def under(marks: Marks, plot: Plot, top: float, bottom: float) -> list[str]:
    """The bands, in one group so that two over each other are no darker than one, then the thin lines."""
    bands, lines, edges = [], [], []
    for mark in marks.shown:
        left, right = _ends(marks, mark, plot)
        if _is_line(mark):
            lines.append(left)
            continue
        bands.append(f'<rect x="{charts._c(left)}" y="{charts._c(top)}" width="{charts._c(right - left)}" '
                     f'height="{charts._c(bottom - top)}" />')
        edges += [left] * (mark.first >= marks.first) + [right] * (mark.ended and mark.last <= marks.last)
    out = [f'<g class="mark-bands">{"".join(bands)}</g>'] if bands else []
    for kind, places in (("mark-edge", edges), ("mark-line", lines)):
        out += [f'<path class="{kind}" d="M{charts._c(x)} {charts._c(top)}V{charts._c(bottom)}" />'
                for x in dict.fromkeys(places)]
    return out


# ---------------------------------------------------------------- the words over the plot

def _em(ch: str) -> float:
    if ch.isascii() and (ch.isalnum() or ch in " ,.:;'-"):
        return charts._em(ch)
    if unicodedata.category(ch)[0] == "M":
        return ON_ANOTHER
    return WIDEST if unicodedata.east_asian_width(ch) in "WF" else OTHER


def _wide(text: str, size: float) -> float:
    return sum(map(_em, text)) * size


def _fitted(text: str, room: float, size: float) -> str:
    """The text, or as much of its start as there is room for."""
    if _wide(text, size) <= room:
        return text
    return next((held for n in range(len(text) - 1, 0, -1)
                 if _wide(held := text[:n].rstrip() + CUT, size) <= room), "")


class _Word(NamedTuple):
    text: str
    at: float     # its line, a share of the width
    left: float   # its two sides at the narrowest width
    right: float
    row: int      # from the plot up


def _placed(said: list[tuple[str, float]], width: float, size: float) -> list[_Word]:
    """Each word in a row over its own line, from the plot up. A line rises from the plot to its word, so a word stands
    between the lines on either side of its own that are still to rise past it. Next is one that has room for all of it,
    the furthest right first, else the one with the most room. It starts at its line, or as near to it as its room lets
    it, and its row is over that of every word it would touch.

    So no word is on another, on another's line, or outside the drawing. A word that is cut has had at least a quarter of
    the width, less the gaps, however six lines stand. All of that holds at any greater width, since a word keeps its
    distance from its own line."""
    out: list[_Word] = []
    rest = sorted(said, key=lambda s: s[1])
    while rest:
        walls = [0.0, *(at * width for _, at in rest), width]
        rooms = [(a + GAP * (n > 0), b - GAP * (n < len(rest) - 1))
                 for n, (a, b) in enumerate(zip(walls, walls[2:]))]
        space = [math.inf if _wide(text, size) <= high - low else high - low
                 for (text, _), (low, high) in zip(rest, rooms)]
        n = max(range(len(rest)), key=lambda n: (space[n], n))
        (text, at), (low, high) = rest.pop(n), rooms[n]
        text = _fitted(text, high - low, size)
        left = max(low, min(at * width, high - _wide(text, size)))
        right = left + _wide(text, size)
        row = max((w.row + 1 for w in out if left < w.right + GAP and w.left < right + GAP), default=0)
        out.append(_Word(text, at, left, right, row))
    return out


def heads(marks: Marks, plot: Plot, width: float, size: float) -> tuple[list[str], int]:
    """The words of the marks over a plot whose top is 0, going up from it, and the height they take. width: the drawing's
    narrowest, in the units of its text, which is size at its largest. They are one group, so that the first line of a
    chart's own is still its lowest key, which the stylesheet draws in ink."""
    said = [(m.said, _ends(marks, m, plot)[0] / plot.across) for m in marks.shown]
    out, row = [], size * LINE
    placed = _placed(said, width, size)
    for word in placed:
        at, foot = f"{charts._c(100 * word.at)}%", -row * word.row
        out.append(f'<line class="mark-edge" x1="{at}" x2="{at}" y1="{charts._c(foot - 1)}" y2="0" />')
        # Held by its start, its middle or its end, by which third of it its line is in: narrower text, as on a laptop, is
        # still over its line.
        line, wide = word.at * width, word.right - word.left
        third = max(0, min(2, int(3 * (line - word.left) / (wide or 1))))
        out.append(f'<text class="axis mark-word{("", " mid", " end")[third]}" x="{at}" '
                   f'dx="{charts._c(word.left + wide * third / 2 - line)}" '
                   f'y="{charts._c(foot - row / 4)}">{escape(word.text)}</text>')
    return ["<g>", *out, "</g>"] if out else [], math.ceil(row * max((w.row + 1 for w in placed), default=0))


def strip_heads(marks: Marks, plot: Plot, wide: float) -> Markup:
    """A number over the line of each mark of numbered(), as wide as a strip: what each is stands under the strips, in words with the
    same number. A strip is stretched and text is not, so they are a drawing of their own. wide: px the column of keys takes beside it."""
    counted = marks._replace(shown=tuple(m._replace(said=str(n)) for n, m in enumerate(marks.shown, 1)))
    out, high = heads(counted, plot, NARROWEST - wide, charts.KEY_SIZE)
    return Markup(f'<svg class="strip-marks" width="100%" height="{high}" aria-hidden="true" xmlns="{charts.SVG_NS}">'
                  f'<g transform="translate(0 {high})">{"".join(out)}</g></svg>') if out else Markup("")


# ---------------------------------------------------------------- beside the chart

def _when(mark: Mark, today: date) -> str:
    if mark.ended:
        return formatting.days(mark.first, mark.last, today)
    until = " to today" if mark.first < today else ""
    return f"from {formatting.days(mark.first, mark.first, today)}{until}, no last day said"


def each(marks: Marks, held: Iterable[Mark] | None = None) -> list[str]:
    """Every mark by its own whole word and its own dates, the cut ones too. held: some of them, else the ones drawn."""
    return [f"{mark.said}: {charts.together(_when(mark, marks.today))}" for mark in (marks.shown if held is None else held)]


def words(marks: Marks, in_order: bool = False) -> Markup:
    """each, then how many are not drawn, which opens to the same of each. in_order: a counted list, whose numbers are
    strip_heads'."""
    def said(held) -> str:
        return "".join(f"<li>{escape(line)}</li>" for line in each(marks, held))

    if not marks.shown:
        return Markup("")
    kind = "ol" if in_order else "ul"
    more = (f'<li><details><summary>{formatting.show(marks.more, "count")} more</summary><ul>{said(marks.rest)}</ul></details></li>'
            if marks.rest else "")
    return Markup(f'<{kind} class="mark-says">{said(marks.shown)}{more}</{kind}>')
