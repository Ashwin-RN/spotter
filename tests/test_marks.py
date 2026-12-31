"""R3 (figures-phase-3.md, 3g, "Marks on a chart"): app/marks.py, data in and markup out. Nothing here opens a database or
the network, and every date is written out. What a test expects is read from the drawing and from the contract's words."""

import random
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple

import pytest

from app import charts, marks

from . import text_rules as tr

SVG = "{http://www.w3.org/2000/svg}"
FIRST, LAST = date(2026, 10, 2), date(2026, 12, 25)  # 84 days apart
TODAY = LAST
W = 1000                                             # a plot of the test's own: 84 days over 840, 80 in from each side
PLOT = marks.Plot(lambda d: 80 + 10 * (d - FIRST).days, 60, 940, W)
PHONE = 230                                          # px a strip has on a phone 360 wide: 328 less the widest keys
SIZE = 12
ROOMS = (186, PHONE, 360, 700)                       # the narrowest strip, a phone's, a framed chart's units, a laptop's
LONG = "Pneumonoultramicroscopicsilicovolcanoconiosis and then a week off"[:64]


class Spell(NamedTuple):
    said: str
    first: date
    last: date | None
    source: str = "event"
    id: int = 1


def on(n: int) -> date:
    return FIRST + timedelta(days=n)


def spell(said: str, first: int, last: int | None) -> Spell:
    return Spell(said, on(first), None if last is None else on(last))


def laid(*spells, first=FIRST, last=LAST, today=TODAY) -> marks.Marks:
    return marks.over(spells, first, last, today)


def tree(parts) -> ET.Element:
    """The markup as one tree: well formed, or this raises."""
    return ET.fromstring(f'<svg xmlns="{SVG[1:-1]}">{"".join(parts)}</svg>')


def shapes(held: marks.Marks, plot=PLOT):
    """(the bands' sides, the places of their end lines, the places of the one-day lines)."""
    root = tree(marks.under(held, plot, 0, 64))
    bands = [(float(r.get("x")), float(r.get("x")) + float(r.get("width"))) for r in root.iter(f"{SVG}rect")]

    def places(kind):
        return [float(re.fullmatch(r"M([\d.]+) 0V64", p.get("d")).group(1)) for p in root.iter(f"{SVG}path")
                if p.get("class") == kind]

    return bands, places("mark-edge"), places("mark-line")


def said_beside(held: marks.Marks) -> list[str]:
    markup = str(marks.words(held))
    return [" ".join(li.itertext()).replace("\u00a0", " ") for li in ET.fromstring(markup)] if markup else []


class Head(NamedTuple):
    text: str
    line: float   # where its line stands, px at the width asked for
    left: float
    right: float
    y: float
    top: float    # where its line ends


def heads(held: marks.Marks, at: float, laid_for: float | None = None, scale: float = 1, plot=PLOT) -> list[Head]:
    """The words as a browser places them on a drawing `at` px wide that was laid out for laid_for px, its text scale times
    the width it was allowed."""
    root = tree(marks.heads(held, plot, laid_for or at, SIZE)[0])
    out = []
    for line, text in zip(root.iter(f"{SVG}line"), root.iter(f"{SVG}text")):
        assert line.get("x1") == line.get("x2") == text.get("x") and line.get("y2") == "0"
        x = float(text.get("x").removesuffix("%")) / 100 * at
        anchor, wide = x + float(text.get("dx")), marks._wide(text.text or "", SIZE) * scale
        kind = set(text.get("class").split())
        left = anchor - wide * (1 if "end" in kind else .5 if "mid" in kind else 0)
        out.append(Head(text.text or "", x, left, left + wide, float(text.get("y")), float(line.get("y1"))))
    return out


def stand_clear(words: list[Head], width: float) -> None:
    """No word leaves the drawing, is on another, or is on the line of another; and each is on its own line."""
    near = marks.GAP + .05  # a place is written to 2 decimals
    for a in words:
        assert -.05 <= a.left and a.right <= width + .05, a
        assert a.left - near <= a.line <= a.right + near, a
        for b in words:
            if a is b:
                continue
            assert a.y != b.y or a.right <= b.left + .05 or b.right <= a.left + .05, (a, b)
            crossed = b.top < a.y and a.left + .05 < b.line < a.right - .05
            assert not crossed, (a, b)


# ================================================================ which marks

def test_with_no_spell_nothing_is_drawn_and_nothing_is_said():
    for held in (laid(), laid(spell("Before", -9, -1), spell("After", 85, 90), spell("Ahead", 100, None))):
        assert held.shown == () and held.more == 0
        assert marks.under(held, PLOT, 0, 64) == [] and marks.heads(held, PLOT, PHONE, SIZE) == ([], 0)
        assert marks.strip_heads(held, PLOT, 60) == "" == marks.words(held)


@pytest.mark.parametrize("many, drawn, last", [(1, 1, None), (6, 6, None), (7, 6, "1 more"), (40, 6, "34 more")])
def test_at_most_six_the_longest_first_and_how_many_more(many, drawn, last):
    spells = [spell(f"Trip {n}", 2 * n, 2 * n + n) for n in range(many)]  # longer and longer, the later ones cut at the end
    random.Random(3).shuffle(spells)
    held = laid(*spells)
    beside = said_beside(held)
    assert len(held.shown) == drawn == len(heads(held, PHONE)) and len(beside) == drawn + bool(last)
    assert not last or beside[-1].startswith(f"{last} ")
    seen = [min((m.last - FIRST).days, 84) - (m.first - FIRST).days for m in held.shown]
    assert seen == sorted(seen, reverse=True)
    left_out = {s.said for s in spells} - {m.said for m in held.shown}
    assert [m.said for m in held.rest if f"{m.said}: " not in beside[-1]] == [] and {m.said for m in held.rest} == left_out  # it opens to each
    assert all(min((s.last - FIRST).days, 84) - (s.first - FIRST).days <= seen[-1] for s in spells if s.said in left_out)


def test_longest_is_by_the_days_the_chart_shows_and_the_order_handed_in_does_not_matter():
    spells = [spell("Years ago", -900, 2), spell("Flu", 10, 20), spell("One", 50, 50), spell("Two", 60, 60)]
    for order in (spells, spells[::-1]):
        assert [m.said for m in laid(*order).shown] == ["Flu", "Years ago", "Two", "One"]


# ================================================================ the shapes

def test_one_day_is_a_thin_line_and_a_stretch_a_band_from_its_first_day_to_its_last():
    assert shapes(laid(spell("Marathon", 40, 40))) == ([], [], [480])
    assert shapes(laid(spell("Flu", 40, 43))) == ([(475, 515)], [475, 515], [])  # 4 days wide, each day's half on either side


def test_a_band_is_cut_at_the_charts_edges_and_a_cut_end_has_no_line():
    assert shapes(laid(spell("Cut", -30, 9))) == ([(60, 175)], [175], [])
    assert shapes(laid(spell("Trip", 80, 95))) == ([(875, 940)], [875], [])
    assert shapes(laid(spell("Program", -30, 95))) == ([(60, 940)], [], [])
    assert shapes(laid(spell("To the last day", 80, 84))) == ([(875, 925)], [875, 925], [])
    assert shapes(laid(spell("Flu", -3, 0))) == ([(60, 85)], [85], [])
    # On a chart of 8 days half a day is wider than the room beside the first and the last.
    week = marks.Plot(lambda d: 20 + 100 * (d - FIRST).days, 0, 740, 740)
    assert shapes(laid(spell("Flu", 0, 1), spell("Trip", 6, 7), last=on(7)), week) == (
        [(570, 740), (0, 170)], [570, 740, 0, 170], [])


def test_with_no_last_day_said_it_runs_to_today_open_and_the_words_say_so():
    assert shapes(laid(spell("Nights", 70, None))) == ([(775, 925)], [775], [])
    assert said_beside(laid(spell("Nights", 70, None))) == ["Nights: from 11 Dec to today, no last day said"]
    ahead = laid(spell("Nights", 70, None), today=on(75))  # a goal's chart goes on past today
    assert shapes(ahead) == ([(775, 835)], [775], [])
    later = laid(spell("Nights", 70, None), last=on(75), today=on(500))  # a chart of an older time
    assert shapes(later, PLOT._replace(right=840))[0] == [(775, 840)]
    assert said_beside(laid(spell("Nights", 84, None))) == ["Nights: from 25 Dec, no last day said"]
    assert said_beside(laid(spell("Nights", 80, None), today=on(75))) == ["Nights: from 21 Dec, no last day said"]


def test_a_charts_own_lines_are_still_the_first_of_their_kind_in_it():
    """style.css draws a framed chart's lowest key in ink as its first line element (line.grid:first-of-type)."""
    held = laid(spell("Marathon", 12, 12), spell("Lisbon", 10, 40))
    root = tree([*marks.heads(held, PLOT, 360, 15)[0], *marks.under(held, PLOT, 0, 166)])
    assert {el.tag for el in root} == {f"{SVG}g", f"{SVG}path"}


def test_two_that_touch_share_one_line_and_two_over_each_other_are_one_shade():
    bands, edges, _ = shapes(laid(spell("Lisbon", 10, 19), spell("Deload", 20, 29)))
    assert sorted(bands) == [(175, 275), (275, 375)] and sorted(edges) == [175, 275, 375]
    out = marks.under(laid(spell("Lisbon", 10, 40), spell("Flu", 20, 25)), PLOT, 0, 64)
    [group] = [g for g in tree(out) if g.tag == f"{SVG}g"]
    assert len(group) == 2 and group.get("class") == "mark-bands"  # faded as one


def test_the_bands_are_drawn_before_the_lines_and_in_the_height_asked_for():
    out = marks.under(laid(spell("Marathon", 12, 12), spell("Lisbon", 10, 40)), PLOT, 30, 166)
    assert out[0].startswith("<g ") and 'y="30"' in out[0] and 'height="136"' in out[0]
    assert all(re.search(r'd="M[\d.]+ 30V166"', line) for line in out[1:]) and 'class="mark-line"' in out[-1]


@pytest.mark.parametrize("s, bands", [(("Flu", -5, 9), 1), (("Flu", 0, 9), 1), (("Marathon", 0, 0), 0), (("Nights", 0, None), 1)])
def test_a_chart_of_one_day_shows_what_was_going_on_that_day(s, bands):
    one = marks.Plot(lambda d: 500, 0, W, W)
    held = laid(spell(*s), last=FIRST)
    got, edges, lines = shapes(held, one)
    assert got == [(0, W)] * bands and (lines == [500]) == (not bands)
    stand_clear(heads(held, PHONE, plot=one), PHONE)


# ================================================================ the words

def test_a_word_is_shown_as_written_and_escaped():
    word = '<b>PB</b> & "cake"'
    held = laid(spell(word, 40, 44))
    assert [w.text for w in heads(held, 360)] == [word] and said_beside(held) == [f"{word}: 11 to 15 Nov"]
    for markup in ("".join(marks.heads(held, PLOT, 360, SIZE)[0]), str(marks.words(held))):
        assert "<b>" not in markup and "&lt;b&gt;" in markup
    assert "PB" not in str(marks.strip_heads(held, PLOT, 60))  # over a strip is its number alone
    # A word is a person's: a number and a space in it are left as they are, and only the dates are held together.
    assert "10 km run: " in str(marks.words(laid(spell("10 km run", 40, 40))))


def test_a_long_word_is_cut_over_the_plot_and_whole_beside_it():
    assert len(LONG) == 64
    held = laid(spell(LONG, 60, 70), spell("Flu", 62, 64))
    for width in ROOMS:
        words = heads(held, width)
        stand_clear(words, width)
        [cut] = [w.text for w in words if w.text != "Flu"]
        assert cut == LONG or cut.endswith(marks.CUT) and LONG.startswith(cut.removesuffix(marks.CUT))
    assert said_beside(held)[0] == f"{LONG}: 1 to 11 Dec"


def test_the_dates_beside_are_the_spells_own_also_where_the_chart_cuts_it():
    assert said_beside(laid(spell("Cut", -30, 9), spell("Marathon", 40, 40), spell("Program", -400, 100))) == [
        "Program: 28 Aug 2025 to 10 Jan 2027", "Cut: 2 Sep to 11 Oct", "Marathon: 11 Nov"]


def test_two_on_one_day_stand_over_one_line():
    held = laid(spell("Marathon", 81, 81), spell("Birthday", 81, 81))
    words = heads(held, PHONE)
    assert shapes(held)[2] == [890] and len({w.line for w in words}) == 1 and len({w.y for w in words}) == 2
    stand_clear(words, PHONE)


def many_records():
    """Made-up records of 1 to 9 spells: anywhere, all on one day, all in one week, or all begun before the chart."""
    dice = random.Random(20261225)
    letters = "abcdefghijklmnop MWmw,.' <&@0123456789\u00e9\u0416\u0905\u65e5\U0001f3c3"
    for n in range(600):
        low, high = ((-20, 84), (n % 85, n % 85), (n % 78, n % 78 + 6), (-9, 0))[n % 4]
        spells = []
        for _ in range(dice.randint(1, 9)):
            first = dice.randint(low, high)
            last = dice.choice((first, first + dice.randint(0, 30), None))
            word = "".join(dice.choices(letters, k=dice.choice((1, 3, 8, 20, 64)))).strip() or "x"
            spells.append(spell(word, first, last))
        yield laid(*spells)


def test_no_word_is_on_another_or_on_anothers_line_or_outside_the_chart_whatever_the_record():
    for held in many_records():
        for width in ROOMS:
            words = heads(held, width)
            assert len(words) == len(held.shown)
            stand_clear(words, width)
            for word in words:  # one that is cut had a quarter of the width, less a gap at each side and a letter
                if word.text.endswith(marks.CUT):
                    assert word.right - word.left >= width / 4 - 2 * marks.GAP - marks.WIDEST * SIZE - marks._em(" ") * SIZE


def test_words_laid_out_for_a_phone_stand_clear_on_every_wider_screen_and_in_smaller_text():
    for held in many_records():
        for at in (328, 700, 1200):
            stand_clear(heads(held, at, laid_for=PHONE), at)
        # A framed chart's text on a laptop is about half as large in the chart's own units, and a letter may be narrower
        # than it was taken for: down to a third, each word is still inside, clear of the rest, and over its own line.
        for scale in (.48, .34):
            stand_clear(heads(held, 360, scale=scale), 360)


def test_the_room_the_words_take_is_the_rows_they_stand_in():
    assert marks.heads(laid(spell("Flu", 40, 44)), PLOT, PHONE, SIZE)[1] == 15
    held = laid(*(spell("Lisbon with all the family", 30 + n, 50 + n) for n in range(6)))
    out, high = marks.heads(held, PLOT, PHONE, SIZE)
    assert high == 90 and min(w.y for w in heads(held, PHONE)) - .75 * SIZE >= -high


def test_a_word_of_any_script_has_room():
    """What has not been measured counts as wide as a system font draws it, and a mark written on a letter as nothing."""
    assert marks._wide("Flu 12", SIZE) == pytest.approx(charts.text_width("Flu 12", SIZE))
    assert marks._wide("\u65e5\u672c", 1) >= 2 and marks._wide("\U0001f3c3", 1) >= 1.37 and marks._wide("@", 1) >= .94
    assert marks._wide("e\u0301", 1) == marks._wide("e", 1)


def test_over_a_row_of_strips_the_numbers_are_a_drawing_as_wide_as_a_strip():
    held = laid(spell("Flu", 40, 44), spell("Marathon", 42, 42))
    root = ET.fromstring(str(marks.strip_heads(held, PLOT, 58)))
    assert root.get("width") == "100%" and root.get("viewBox") is None and root.get("aria-hidden") == "true"
    high = marks.heads(held, PLOT, marks.NARROWEST - 58, charts.KEY_SIZE)[1]
    assert root.get("height") == str(high) and root[0].get("transform") == f"translate(0 {high})"
    assert {t.text: t.get("x") for t in root.iter(f"{SVG}text")} == {str(n): f"{charts._c(marks._ends(held, m, PLOT)[0] / 10)}%" for n, m in enumerate(marks.numbered(held).shown, 1)}


# ================================================================ the rules of every page

def test_markup_has_no_style_of_its_own_and_spotters_words_keep_the_text_rules():
    held = laid(*(spell("Flu", n, None if n == 9 else n + 9 * (n % 2)) for n in range(1, 10)))
    markup = "".join(marks.under(held, PLOT, 0, 64)) + str(marks.strip_heads(held, PLOT, 60)) + str(marks.words(held))
    assert not re.search(r"style=|fill=|stroke=|href=|<script", markup)
    classes = {c for group in re.findall(r'class="([^"]*)"', markup) for c in group.split()}
    assert classes == {"mark-bands", "mark-edge", "mark-line", "strip-marks", "mark-word", "axis", "mark-says"} | (classes & {"mid", "end"})
    for line in said_beside(held):
        assert tr.check(line, tr.PAGE) == [], line
        assert not re.search(r"because|caused|cost|helped|hurt|due to|effect|thanks to|worked", line)  # rule A4


@pytest.mark.parametrize("first", ["app.marks", "app.charts"])
def test_marks_and_charts_load_in_either_order(first):
    """marks takes its measures from charts, which calls it: neither may need the other while it is read."""
    subprocess.run([sys.executable, "-B", "-c", f"import {first}, app.charts, app.marks"], check=True, timeout=60,
                   cwd=Path(__file__).resolve().parent.parent)
