"""The page a link opens in the look of the signed-in pages: what its drawings write can be read on the narrowest phone, a number
over a line is the number of the list under it, each drawing has the colour of its own area, and every class the page and its
drawings write has a rule in the one sheet. Data in, markup out: no database and no network."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import charts, web
from tests.test_css import over, ratio
from tests.test_marks import spell
from tests.test_pieces_drawings import FIRST, LAST, SVG, by_class, points, read, strips, words_of
from tests.test_signed_in_sheet import CSS, TOKENS, px

TEMPLATES = Path(web.HERE) / "templates"
NARROW = 280  # the page's column on a phone 320 wide
SPELLS = [spell(f"Trip {n}", 80 - 9 * n, 80 - 9 * n + n) for n in range(9)]  # the later they are, the shorter


def test_a_number_over_a_line_is_the_number_of_the_list_under_it():
    root = strips(read(series=points([80, 81, 82])), spells=SPELLS)
    [heads], [says] = by_class(root, "strip-marks"), by_class(root, "mark-says")
    counted = [t.text for t in sorted(heads.iter(f"{SVG}text"), key=lambda t: float(t.get("x").rstrip("%")))]
    assert says.tag == "ol" and counted == ["1", "2", "3", "4", "5", "6"]
    *shown, more = list(says)
    assert [words_of(li).split(":")[0] for li in shown] == [f"Trip {n}" for n in range(8, 2, -1)]  # from the left, as the lines stand
    [fold] = more.iter("details")
    assert words_of(fold.find("summary")) == "3 more" and len(fold.findall("ul/li")) == 3
    assert all(re.fullmatch(r"Trip [012]: .*\d.*", words_of(li)) for li in fold.findall("ul/li"))


def test_no_word_of_a_drawing_is_under_16_px_on_the_narrowest_phone():
    for selector in (".strip-keys text", ".mark-word", ".strip-ends text"):  # these are never stretched or shrunk
        assert px(CSS.value(selector, "font-size")) == charts.KEY_SIZE == 16, selector
    figure = int(re.search(r'viewBox="-2 0 (\d+) ', (TEMPLATES / "_figure.html").read_text(encoding="utf-8")).group(1))
    assert px(CSS.value(".body-figure text", "font-size")) * NARROW / figure >= 16
    assert px(CSS.value(".chart text", "font-size")) * NARROW / 360 >= 16


def test_a_strip_and_a_picture_are_as_high_as_they_were_drawn():
    assert px(CSS.value(".strip-line", "height")) == charts.STRIP_H and px(CSS.value(".strip-line.plot", "height")) == charts.PLOT_H


@pytest.mark.parametrize("name, area", [("food", "of-food"), ("protein", "of-food"), ("weight", "of-body"), ("waist", "of-body"),
                                        ("sleep", "of-body"), ("lift:back-squat", "of-lifts"), ("activity:run", "of-cardio")])
def test_a_drawing_has_the_colour_of_its_own_area(name, area):
    [line] = by_class(strips(read(name, points([1, 2]))), "strip-line")
    assert area in line.get("class").split() and CSS.value(f".{area}", "--hue") == f"var(--{area.removeprefix('of-')})"


def test_what_both_keys_say_after_their_figure_is_said_once_and_the_keys_never_meet():
    rest = ", the average of its week"
    root = strips(read(series=((FIRST, 84, f"84 kg{rest}"), (LAST, 79, f"79 kg{rest}"))))
    texts = list(by_class(root, "strip-keys")[0].iter(f"{SVG}text"))
    assert words_of(texts[0]) == "84 kg" and " ".join(map(words_of, texts[1:])) == f"79 kg{rest}"
    heights = [float(t.get("y")) for t in texts]
    assert all(b - a >= charts.KEY_LINE for a, b in zip(heights, heights[1:])) and heights[-1] <= charts.STRIP_H


def test_every_class_of_the_page_and_its_drawings_has_a_rule():
    ruled = set(re.findall(r"\.([a-zA-Z][\w-]*)", " ".join(r.selector for r in CSS.rules)))
    held = " ".join((TEMPLATES / name).read_text(encoding="utf-8") for name in (
        "view.html", "_says.html", "_figure.html", "_bars.html", "_day_entries.html"))
    held += str(charts.strips_svg([read(series=points([80, None, 82])), read("goal:7", points([80, 81]), label="plan", said="Bench")],
                                  FIRST, LAST, spells=SPELLS))
    said = {c for value in re.findall(r'class="([^"]*)"', held) for c in re.sub(r"{[{%].*?[%}]}", " ", value).split()}
    assert {f"shade-{n}" for n in range(4)} <= ruled
    # A muscle's step is put in where the page is drawn. The other 2 have a look already: they name the row for the tests.
    assert said - ruled <= {"shade-", "moves", "periods"}, sorted(said - ruled)


@pytest.mark.parametrize("line", ["--food", "--lifts", "--cardio", "--body", "--ink", "--mine", "--goal"])
def test_every_line_is_seen_on_the_page_and_on_a_marked_stretch(line):
    band = over(TOKENS[CSS.value(".mark-bands rect", "fill").removeprefix("var(").rstrip(")")],
                float(CSS.value(".mark-bands", "opacity")), TOKENS["--page"])
    assert ratio(TOKENS[line], TOKENS["--page"]) >= 3 and ratio(TOKENS[line], band) >= 3


@pytest.mark.parametrize("ground", ["--page", "--panel"])  # a strip stands on the page, a weight line in a panel
def test_a_mark_has_no_datas_colour_and_words_and_its_edge_show_on_it(ground):
    marks = {name: rule.get(prop) for name, prop in (("bands", "fill"), ("edge", "stroke"), ("line", "stroke"))
             for rule in CSS.rules for s in rule.selectors if s == (".mark-bands rect" if name == "bands" else f".mark-{name}")}
    assert marks == {"bands": "var(--ink)", "edge": "var(--ink-2)", "line": "var(--ink-2)"}
    band = over(TOKENS["--ink"], float(CSS.value(".mark-bands", "opacity")), TOKENS[ground])
    assert ratio(TOKENS["--ink-2"], TOKENS[ground]) >= 3
    assert all(ratio(TOKENS[word], band) >= 4.5 for word in ("--ink", "--ink-2", "--goal"))
    assert all(ratio(TOKENS[line], band) >= 3 for line in ("--food", "--lifts", "--cardio", "--body", "--mine"))
