"""app/inside.py: one workout, set by set, as a drawing (contract figures-phase-2, 2h). Every number a person must read is text,
no two texts touch, 3 sets to 60, and the classes are the stylesheet's own. No database, no clock."""
import re
import xml.etree.ElementTree as ET
from itertools import combinations
from pathlib import Path

import pytest

from app import charts, inside

CSS = (Path(__file__).parents[1] / "app" / "static" / "site" / "signed-in.css").read_text(encoding="utf-8")
NS = "{http://www.w3.org/2000/svg}"


def workout(*sets, unit="kg"):
    """(height, a line under it, ...) of each set."""
    return [{"key": str(n), "said": f"Set {n}", "value": value, "words": f"{value} {unit}" if value is not None else "none", "days": None,
             "share": None, "text": "", "under": under} for n, (value, *under) in enumerate(sets, 1)]


def read(groups, title="Bench Press, set by set", small=2.5):
    svg = str(charts.bars_svg(groups, title, small))
    return ET.fromstring(svg), svg


def texts(root):
    return [(t.text, float(t.get("x")), float(t.get("y")), t.get("class")) for t in root.iter(f"{NS}text")]


def boxes(root):
    """Each text as it lies, by the widths every chart reckons with."""
    out = []
    for text, x, y, cls in texts(root):
        wide = charts.text_width(text, bold="value" in cls)
        out.append((text, x - wide / 2, x + wide / 2, y - .75 * charts.AXIS, y + .25 * charts.AXIS))
    return out


FIVE = workout((60, "10 reps", "", ""), (100, "5 reps", "2 left", ""), (100, "5 reps", "", "3 min rest"), (95, "4 reps", "0 left", "100 s rest"),
               (95, "3 reps", "", ""))


def test_the_sets_are_in_order_each_at_the_height_of_its_number_with_its_words_as_text():
    root, _ = read(FIVE)
    dots = [(float(c.get("cx")), float(c.get("cy"))) for c in root.iter(f"{NS}circle")]
    assert [x for x, _ in dots] == [60, 180, 300, 60, 180]  # 3 in a row by the widest text, then the next row
    heights = [y for _, y in dots]
    assert heights[1] == heights[2] < heights[0] < heights[3] == heights[4]  # the heavier the higher
    said = [text for text, *_ in texts(root)]
    assert said == ["60 kg", "Set 1", "10 reps", "100 kg", "Set 2", "5 reps", "2 left", "100 kg", "Set 3", "5 reps", "3 min rest",
                    "95 kg", "Set 4", "4 reps", "0 left", "100 s rest", "95 kg", "Set 5", "3 reps"]
    assert root.find(f"{NS}desc").text == (
        "Set 1: 60 kg, 10 reps; Set 2: 100 kg, 5 reps, 2 left; Set 3: 100 kg, 5 reps, 3 min rest; Set 4: 95 kg, 4 reps, 0 left, 100 s "
        "rest; "
        "Set 5: 95 kg, 3 reps.")


def test_a_line_nobody_spoke_of_is_not_there_and_the_drawing_is_lower_for_it():
    root, _ = read(workout((8, "", ""), (7, "", ""), (5, "", "")))
    assert [text for text, *_ in texts(root)] == ["8 kg", "Set 1", "7 kg", "Set 2", "5 kg", "Set 3"]
    assert float(root.get("viewBox").split()[3]) < float(read(FIVE)[0].get("viewBox").split()[3])


WIDEST = ("100 reps", "9.5 left", "3,599 s rest", "1,000.25 m")


def apart(a: tuple, b: tuple) -> bool:
    return a[1] <= b[0] or b[1] <= a[0] or a[3] <= b[2] or b[3] <= a[2]


@pytest.mark.parametrize("n", [3, 5, 6, 7, 12, 31, 60])
@pytest.mark.parametrize("under", [("12 reps", "2 left", "3 min rest"), WIDEST])
def test_from_3_sets_to_60_no_two_texts_touch_and_none_leaves_the_canvas(n, under):
    sets = workout(*((226.35 - 5 * (k % 4), *under) for k in range(n)))
    root, _ = read(sets)
    width, height = map(float, root.get("viewBox").split()[2:])
    held = boxes(root)
    assert len(held) == n * (2 + len(under)) and len(list(root.iter(f"{NS}circle"))) == n
    assert all(0 <= left and right <= width and 0 <= top and bottom <= height for _, left, right, top, bottom in held)
    for a, b in combinations(held, 2):
        assert apart(a[1:], b[1:]), (a, b)


def test_nothing_that_is_drawn_runs_through_a_number(n=60):
    root, _ = read(workout(*((100 - 10 * (k % 3), "5 reps") for k in range(n))))
    held = boxes(root)
    marks = [(float(c.get("cx")) - 4, float(c.get("cx")) + 4, float(c.get("cy")) - 4, float(c.get("cy")) + 4)
             for c in root.iter(f"{NS}circle")]
    marks += [tuple(float(line.get(k)) for k in ("x1", "x2", "y1", "y2")) for line in root.iter(f"{NS}line")]
    assert len(marks) > 2 * n
    for text, *box in held:
        assert all(apart(tuple(box), mark) for mark in marks), text


def test_a_small_wobble_is_small_and_sets_that_are_all_alike_stand_in_the_middle():
    def rise(groups, small):
        heights = [float(c.get("cy")) for c in read(groups, small=small)[0].iter(f"{NS}circle")]
        return max(heights) - min(heights)
    assert rise(workout((100,), (102.5,), (100,)), 2.5) == pytest.approx(inside.PLOT / 4, abs=.02)  # 4 steps are its height
    assert rise(workout((100,), (140,), (100,)), 2.5) == inside.PLOT
    assert rise(workout((5,), (5,), (5,)), 0) == 0


def test_a_set_with_no_number_has_no_mark_and_keeps_its_place():
    root, _ = read(workout((60, "a"), (60, "b"), (None, "c"), (45, "d")))
    assert len(list(root.iter(f"{NS}circle"))) == 3
    assert "c" in [text for text, *_ in texts(root)] and "Set 3: none, c" in root.find(f"{NS}desc").text
    assert str(inside.svg(workout((None,), (None,), (None,)))) == ""


def test_it_has_the_stylesheets_classes_and_no_colour_style_or_script_of_its_own():
    root, svg = read(FIVE)
    assert root.get("class") == "chart" and root.get("role") == "img"
    for name in {name for e in root.iter() for name in (e.get("class") or "").split()} - {"chart", "mid"}:
        assert re.search(rf"\.chart (?:\.\w+)?\.{name} ", CSS), name
    assert re.search(r"\.chart text \{[^}]*text-anchor: middle", CSS)  # so every word stands in the middle, and mid needs no rule
    assert not re.search(r"style=|fill=|stroke=|#[0-9a-f]{3}|<script|href", svg)
    assert inside.LINE > charts.AXIS  # two lines of text stand apart


def test_a_name_of_the_persons_own_is_escaped_and_makes_no_broken_id():
    root, svg = read(FIVE, title='<b>"My" lift</b>, set by set')
    assert "<b>" not in svg and root.find(f"{NS}title").text == '<b>"My" lift</b>, set by set'
    assert re.fullmatch(r"[\w-]+", root.get("id")) and root.get("aria-labelledby") == f"{root.get('id')}-title {root.get('id')}-desc"


def test_groups_with_no_lines_under_them_are_bars_and_dots_as_before():
    bars = [{**g, "under": None} for g in FIVE]
    assert "bar-rows" in str(charts.bars_svg(bars, "x")) and "<circle" not in str(charts.bars_svg(bars, "x"))
