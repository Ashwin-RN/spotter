"""The drawn chart card as the pages and the stylesheet carry it (contract drawn-chart-card.md, package B): the big
figure, the sticker chip for the time frame, the graph paper under the two framed charts, their colours, the body
weight legend and the three plain figures.

Every test runs on the pinned clock, Tuesday 10 November 2026, never the real date. What a page test expects is read
from the reads and from the drawing; what a stylesheet test expects is the contract's figure, read from the sheet
through the parser of test_css.
"""

import re

import pytest

from app import formatting, services
from app.services import progress as progress_data

from . import signed_in
from .test_charts import SVG, classes, grid_ys, of_class, parsed
from .test_css import CHART_SELECTOR, CSS_PATH, DARK, LAPTOP, NO_PREFERENCE, PLACED, Layout, Sheet, _matches, root
from .test_drawn_chart import NEAR, PAPER_MOST, even, paper_of, plot, slider
from .test_time_frames import (  # noqa: F401 - fixtures
    DAYS, TODAY, chart_card, edges, nav_links, person, svg_of, weigh,
)
from .test_units_pages import KG_OR_KM, LB_MI, set_units
from .test_web import (  # noqa: F401 - fixtures
    NB, client, only_user, pinned, progress_fixed, seam, shape, sign_in, today_of, web_client,
)

FRAMED = ("#bodyweight-chart", "#progress-chart")  # the two charts that take the drawn look (decision 1)
WIDE = "@media (min-width: 370px)"                  # where the chip takes the drawing's padding (decision 3)
CARDS = (".bw-card", ".chart-card")
PICKED = '[aria-current="true"]'
CARD_LESS = 72                                      # a card on a phone holds the screen less this (decision 3)
# Each frame's word and the 1 px border either side of it, as measured on the time-frames build
# (tests/test_time_frames.py, the 320 px test): 1W, 1M, 3M, 1Y, All.
MEASURED = (24, 22, 22, 19, 20)


@pytest.fixture(scope="module")
def css() -> Sheet:
    return Sheet(CSS_PATH.read_text(encoding="utf-8"))


def px(value: str) -> float:
    assert value.endswith("px"), value
    return float(value.removesuffix("px"))


def decls(rule) -> dict[str, str]:
    return {p: v for p, v, _ in rule.decls}


def framed_only(rule) -> bool:
    """Every selector of the rule is keyed on one of the two framed charts."""
    return all(s.startswith(FRAMED) for s in rule.selectors)


# ---------------------------------------------------------------- the big figure

@pytest.fixture
def weighed(person):
    """Weigh-ins whose latest is not today's and has two decimals: 80.25 kg two days back, the 1W frame holding two."""
    for n, kg in ((200, "82.5"), (40, "81"), (5, "80.6"), (2, "80.25")):
        weigh(person, n, kg)
    return person


@pytest.mark.parametrize("units", [None, LB_MI], ids=["kg", "lb"])
@pytest.mark.parametrize("key", list(DAYS))
def test_the_big_figure_the_read_out_and_the_desc_agree(client, weighed, key, units):
    """On every frame the large figure, the line's last read and its Latest in words are one weigh-in: the frame's
    latest, as entered, with its date (decisions 8, 8a and 11; signed-in-look.md, 14). A year and All go through each week's
    average, so there the line's last read is that week's, and the figure and the words stay the weigh-in's."""
    if units:
        set_units(weighed, "lb", "mi")
    page = client.get("/progress" if key == "1m" else f"/progress?weight={key}").text
    latest = progress_data.bodyweight_frame(weighed, TODAY, DAYS[key])["weight"]["latest"]
    assert (latest["kg"], latest["date"]) == (80.25, "2026-11-08")
    card, line = signed_in.panel(page, "Body weight"), signed_in.weight_line(page)
    [big] = card.find_all("p", "big")
    value, when = big.text().strip(), formatting.on_day(latest["date"], TODAY)
    assert when == "8 Nov" and value == formatting.show(latest["kg"], "weigh_in", page=True, units=units)
    said = value.replace(NB, " ")  # text inside an SVG keeps a plain space
    assert said == ("80.25 kg" if units is None else formatting.show(80.25, "weigh_in", units=LB_MI))
    if key in ("1y", "all"):  # each week's average is a point: 80.6 and 80.25 kg in the week of 2 Nov
        week = "80.4 kg" if units is None else "177.3 lb"
        assert [x.replace(NB, " ") for x in line["reads"][-1][2:]] == ["Week of 2 Nov", week, "The average of 2 weigh-ins"]
        assert line["dots"][-1].replace(NB, " ") == f"Week of 2 Nov: {week}, average of 2"
        assert line["name"].replace(NB, " ").endswith(f" Latest weigh-in {said} on {when}.")
    else:
        assert line["reads"][-1][2:] == [when, value]
        assert line["dots"][-1].replace(NB, " ") == f"{when}: {said}"
        assert line["name"].replace(NB, " ").endswith(f" Latest {said} on {when}.")
    assert signed_in.facts(card)["Latest"] == f"{said} on {when}"
    if units:
        assert said.endswith(" lb") and not KG_OR_KM.search(card.text() + line["name"] + str(line["reads"]))


def test_the_big_figure_is_in_the_text_font_with_its_unit_small_beside_it(client, css, edges):
    """Decisions 11 and 12: 44 px on a weight card, 52 px on a lift, weight 600 in the page's one text font, the unit at
    15 px; a date at 13 px in --text-3. A lift's page draws it."""
    for card, size in ((".bw-card .figure .tile-value", "44px"), (".lift-page .chart-card .tile-value", "52px")):
        assert css.value(card, "font-weight") == "600" and css.value(card, "font-size") == size
        unit = decls(css.find(f"{card} .unit")[-1])
        assert unit["font-size"] == "15px"
        assert not [r.selector for part in (card, f"{card} .unit") for r in css.find(part) if r.get("font-family")]
    assert not css.find(".bw-card .figure .tile-value", (LAPTOP,))  # the same at every width
    assert not css.find(".lift-page .chart-card .tile-value", (LAPTOP,))
    when = decls(css.find(".bw-card .figure .when")[-1])
    assert (when["color"], when["font-size"]) == ("var(--text-3)", "13px")
    [figure] = chart_card(client.get("/progress/back-squat").text).find_all("p", "figure")
    assert [shape(e) for e in figure.elements()] == [("span", "tile-value")]
    [value] = figure.find_all("span", "tile-value")
    assert [shape(e) for e in value.elements()] == [("span", "unit")] and value.text() == f"125.4{NB}kg"


# ---------------------------------------------------------------- the chip

def chip(css, card: str, context: tuple = ()) -> tuple[float, float]:
    """The chip's side padding and the gap between chips, in a context."""
    top, side = css.value(f"{card} .segments a", "padding", context).split()
    assert top == "0"
    return px(side), px(css.value(f"{card} .segments", "gap", context))


def row(css, card: str, picked: int, context: tuple = ()) -> float:
    """Five chips in a row with one picked: each its measured word, the drawn border, its padding, never under its
    least width, the picked one with its tick and the gap after it; then the gaps between them."""
    pad, between = chip(css, card, context)
    border = px(css.value(f"{card} .segments a", "border").split()[0])
    least = px(css.value(".segments a", "min-width"))
    assert not css.find(f"{card} .segments a{PICKED}::before", context) or not context  # the tick is one size
    tick = px(css.value(f"{card} .segments a{PICKED}::before", "width")) + px(css.value(f"{card} .segments a", "gap"))
    widths = [max(least, words - 2 + 2 * border + 2 * pad + (tick if i == picked else 0))
              for i, words in enumerate(MEASURED)]
    return sum(widths) + (len(widths) - 1) * between


@pytest.mark.parametrize("card", CARDS)
@pytest.mark.parametrize("picked", range(5), ids=["1W", "1M", "3M", "1Y", "All"])
def test_five_chips_fit_one_row_at_320(css, card, picked):
    """Decision 3: at 320 px a card holds 248 px, and five chips with any one picked take at most 246 px. From
    370 px the wider chips fit the 298 px the card then holds."""
    layout = Layout(css)
    assert 2 * layout.gutter + 2 * layout.pad == CARD_LESS
    assert chip(css, card) == (8, 4) and chip(css, card, (WIDE,)) == (14, 8)
    assert css.value(".segments a", "min-width") == css.value(".segments a", "min-height") == "44px"
    assert css.value(".segments", "flex-wrap") == "wrap"  # so a row that did not fit would show as two
    assert row(css, card, picked) <= 246 <= 320 - CARD_LESS
    assert row(css, card, picked, (WIDE,)) <= 297 < 370 - CARD_LESS
    assert row(css, card, picked, (WIDE,)) > 320 - CARD_LESS  # why the tight step is there at all
    assert max(row(css, card, n, (WIDE,)) for n in range(5)) == row(css, card, 0, (WIDE,)) == 297  # 1W is the widest


def test_the_chip_switches_at_370(css):
    """Decision 3: from 370 px the two controls take 0 14px and an 8 px gap. Nothing else is in that block."""
    block = [(r.selector, r.decls) for r in css.rules if r.context == (WIDE,)]
    assert block == [(".bw-card .segments, .chart-card .segments", [("gap", "8px", False)]),
                     (".bw-card .segments a, .chart-card .segments a", [("padding", "0 14px", False)])]
    assert [r.context for r in css.rules if WIDE in r.context] == [(WIDE,)] * 2
    assert css.text.count("370px") == 1


def test_the_chip_is_the_drawn_sticker(css):
    """Decision 2: a 1.5 px outline with uneven corners on the card's surface; the picked one filled, with a tick
    drawn by two borders and a hard shadow of its own token, clear at night."""
    for card in CARDS:
        link = decls(css.find(f"{card} .segments a")[0])
        assert link == {"justify-content": "center", "gap": "4px", "padding": "0 8px",
                        "border": "1.5px solid var(--line-strong)", "border-radius": "6px 10px 7px 9px",
                        "background": "var(--surface)", "color": "var(--text)"}
        on = decls(css.find(f"{card} .segments a{PICKED}")[0])
        assert on == {"background": "var(--tab-on)", "color": "var(--on-primary)",
                      "box-shadow": "2px 2px 0 var(--chip-shadow)"}
        tick = decls(css.find(f"{card} .segments a{PICKED}::before")[0])
        assert (tick["content"], tick["width"], tick["height"]) == ('""', "9px", "5px")
        assert tick["border-left"] == tick["border-bottom"] == "2px solid" and tick["transform"] == "rotate(-45deg)"
    assert root(css).get("--chip-shadow") == "#14120f"
    assert css.value(":root", "--chip-shadow", (DARK,)) == "#00000000"  # no shadow on the night card
    # Goals' kinds keep the plain pill: the base rules are as they were.
    assert css.value(".segments a", "padding") == "0 16px" and css.value(".segments", "gap") == "8px"
    assert css.value(".segments a", "border") == "1px solid var(--line-strong)"
    drawn = [r.selector for r in css.rules if "--chip-shadow" in " ".join(v for _, v, _ in r.decls)]
    assert drawn == [f".bw-card .segments a{PICKED}, .chart-card .segments a{PICKED}"]


# ---------------------------------------------------------------- the paper

def charts_on(page: str) -> dict:
    """Every chart on a page, by its id."""
    found = re.findall(r'<svg class="chart[^"]*" id="([^"]+)".*?</svg>', page, re.S)
    assert len(found) == len(set(found)) == page.count("<svg ")
    return {name: parsed(svg_of(page, name)) for name in found}


def test_the_paper_is_drawn_by_the_chart(client, css, progress_fixed):
    """Decision 4: a lift's framed chart holds one path.paper before its keys, lined up with them, no square cut at an
    edge; the 4 pages in the site's look draw no chart of this kind. The stylesheet strokes it in --paper, and the two charts
    carry no outline and no background of their own."""
    for path in (f"/day/{TODAY.isoformat()}", "/progress", "/goals", "/settings"):
        page = client.get(path).text
        assert 'class="chart' not in page and 'class="paper' not in page, path
    drawn = charts_on(client.get("/progress/back-squat").text)
    assert set(drawn) == {"progress-chart"}
    for name, chart in drawn.items():
        if f"#{name}" not in FRAMED:
            assert not of_class(chart, "path", "paper"), name
            continue
        kids = list(chart)
        [paper] = of_class(chart, "path", "paper")
        assert kids.index(paper) < min(i for i, el in enumerate(kids) if "grid" in classes(el))
        left, right, top, bottom = plot(chart)
        rows, columns = paper_of(chart)
        row_ys = [r[1] for r in rows]
        for y in grid_ys(chart):
            assert any(abs(y - r) <= NEAR for r in row_ys), (name, y, row_ys)  # every key's y is a row
        assert {(r[0], r[2]) for r in rows} == {(left, right)} and (row_ys[0], row_ys[-1]) == (top, bottom)
        xs = [c[0] for c in columns]
        assert (xs[0], xs[-1]) == (left, right) and even(xs) > 0  # from edge to edge, evenly spaced
        assert {(c[1], c[2]) for c in columns} == {(top, bottom)}
        assert even(row_ys) <= PAPER_MOST + NEAR  # a square is at most 40 units tall
    paper = [r for r in css.rules if ".paper" in r.selector]
    assert [(r.context, r.selector, decls(r)) for r in paper] == [
        ((), "#bodyweight-chart .paper, #progress-chart .paper",
         {"fill": "none", "stroke": "var(--paper)", "stroke-width": "1", "vector-effect": "non-scaling-stroke"})]
    assert root(css).get("--paper") == "#c5d3e6" and css.value(":root", "--paper", (DARK,)) == "#77747038"
    uses = [r.selector for r in css.rules if "var(--paper)" in " ".join(v for _, v, _ in r.decls)]
    assert uses == ["#bodyweight-chart .paper, #progress-chart .paper"]
    # No outline and no background on either chart, by any rule that reaches it.
    boxed = re.compile(r"^(border|outline|background|box-shadow)")
    for place in ("the body weight chart", "the lift chart"):
        path = PLACED[place][0]
        reaching = [r for r in css.rules if any(_matches(s, path) for s in r.selectors)]
        assert {"svg.chart", "img, svg"} <= {r.selector for r in reaching}  # the model does reach the chart
        assert not [(r.selector, p) for r in reaching for p, _, _ in r.decls if boxed.match(p)], place


# ---------------------------------------------------------------- the look, on the two framed charts only

# The shared chart rules, as at 58fd978: every other chart is drawn by these alone.
SHARED = {
    "svg.chart": "width: 100%; max-width: 336px; height: auto; margin-inline: auto; overflow: visible",
    "svg.chart.small": "max-width: 149px",
    "svg.chart text": "font-variant-numeric: tabular-nums",
    "svg.chart .grid": "stroke: var(--line); stroke-width: 1",
    "svg.chart .axis": "fill: var(--text-3); font-size: 15px; font-weight: 400",
    "svg.chart .axis.value": "fill: var(--text-2); font-weight: 600",
    "svg.chart .axis.is-today": "fill: var(--text); font-weight: 700",
    "svg.chart .end": "text-anchor: end",
    "svg.chart .mid": "text-anchor: middle",
    "svg.chart .series": "fill: none; stroke: var(--text); stroke-width: 2.5; stroke-linejoin: round; "
                         "stroke-linecap: round",
    "svg.chart .series.smoothed": "stroke-width: 3",
    "svg.chart .area": "fill: var(--text); fill-opacity: .1; stroke: none",
    "svg.chart .dot": "fill: var(--text)",
    "svg.chart .dot.weigh-in": "fill: var(--surface); stroke: var(--text-2); stroke-width: 1.5",
    "svg.chart .dot.is-latest, svg.chart .dot.end-dot": "fill: var(--text); stroke: var(--surface); stroke-width: 3; "
                                                        "paint-order: stroke",
    "svg.chart .dot.proj-end": "fill: var(--surface); stroke: var(--text-2); stroke-width: 2",
    "svg.chart .goal": "stroke: var(--text-2); stroke-width: 1.5; stroke-dasharray: 2 5; stroke-linecap: round",
    "svg.chart .goal-label": "fill: var(--text); font-size: 15px; font-weight: 600",
    "svg.chart .plan": "fill: none; stroke: var(--line-strong); stroke-width: 2; stroke-dasharray: 8 6",
    "svg.chart .projection": "fill: none; stroke: var(--text-2); stroke-width: 2; stroke-dasharray: 1 6; "
                             "stroke-linecap: round",
    "svg.chart .today-line": "stroke: var(--today); stroke-width: 1.5",
    "svg.chart .today-label": "fill: var(--today); font-weight: 600",
    "svg.chart .target-tick": "stroke: var(--text); stroke-width: 2.5; stroke-linecap: round",
    "svg.chart .bar": "fill: var(--fill)",
    "svg.chart .bar.is-today": "fill: var(--text)",
    "svg.chart.small .axis": "font-size: 30px; font-weight: 600",
    "svg.chart.small .series": "stroke-width: 5",
    "svg.chart.small .dot.end-dot": "stroke-width: 5",
    "svg.chart.small .goal": "stroke-width: 3; stroke-dasharray: 3 8",
}
# The slider's own two rules (decisions 8 and 9): only the framed charts draw a .scrub or a .readout.
SLIDER = {
    "svg.chart .scrub": "stroke: var(--text-3); stroke-width: 1; stroke-dasharray: 2 3",
    "svg.chart .readout": "fill: var(--text); stroke: var(--surface); stroke-width: .3em; paint-order: stroke; "
                          "font-size: 15px; font-weight: 600",
}
# Every other rule that reaches a chart and is not keyed on a framed chart, as at 58fd978: (context, selector).
MOVING = "body:not(.calm) svg.chart"
ELSEWHERE = {
    ((), "img, svg"), ((), ".chart-card svg.chart"),
    ((LAPTOP,), ".sheet svg.chart"), ((LAPTOP,), ".sheet svg.chart .axis, .sheet svg.chart .goal-label"),
    ((LAPTOP,), "li.goal svg.chart"), ((LAPTOP,), "li.goal svg.chart .axis, li.goal svg.chart .goal-label"),
    ((LAPTOP,), "#chart-pace"), ((LAPTOP,), "#chart-pace .axis, #chart-pace .goal-label"),
    ((LAPTOP,), ".glance svg.chart.small"), ((LAPTOP,), ".glance svg.chart.small .axis"),
    ((LAPTOP,), ".glance svg.chart.small .series"),
    ((NO_PREFERENCE,), f"{MOVING} .series"), ((NO_PREFERENCE,), f"{MOVING} .bar"),
    *(((NO_PREFERENCE,), f"{MOVING} .bar:nth-child({n})") for n in range(2, 8)),
    ((NO_PREFERENCE,), f"{MOVING} .area"),
    ((NO_PREFERENCE,), f"{MOVING} .dot.is-latest, {MOVING} .dot.end-dot"),
}
# What the two framed charts take over the shared rules (decisions 4, 6, 7 and 13), at the top level.
DRAWN = {
    "#bodyweight-chart, #progress-chart": "margin-left: 0",
    "#bodyweight-chart .paper, #progress-chart .paper": "fill: none; stroke: var(--paper); stroke-width: 1; "
                                                        "vector-effect: non-scaling-stroke",
    "#bodyweight-chart .grid, #progress-chart .grid": "stroke: var(--text-3); stroke-opacity: .28",
    "#bodyweight-chart line.grid:first-of-type, #progress-chart line.grid:first-of-type":
        "stroke: var(--text); stroke-opacity: 1; stroke-width: 1.2",
    "#bodyweight-chart .series, #progress-chart .series": "stroke: var(--fill)",
    "#bodyweight-chart .dot, #progress-chart .dot": "fill: var(--point); stroke: none",
    "#bodyweight-chart .dot.is-latest, #progress-chart .dot.is-latest": "fill: var(--point); stroke: var(--surface); "
                                                                        "stroke-width: 1.5",
    "#bodyweight-chart .goal, #progress-chart .goal": "stroke: var(--fill); stroke-width: 1.5; stroke-dasharray: 6 5; "
                                                      "stroke-linecap: butt",
    "#bodyweight-chart .goal-label, #progress-chart .goal-label": "fill: var(--today)",
}
# And from 960 px up (decision 13): the body weight chart wider, each chart's text at its own size, the read-out's
# with it.
DRAWN_LAPTOP = {
    "#bodyweight-chart": "max-width: 600px",
    "#bodyweight-chart .axis, #bodyweight-chart .goal-label, #bodyweight-chart .readout": "font-size: 8.4px",
    "#bodyweight-chart .series": "stroke-width: 1.8",
    "#progress-chart": "max-width: 690px",
    "#progress-chart .axis, #progress-chart .goal-label, #progress-chart .readout": "font-size: 7.25px",
    "#progress-chart .series": "stroke-width: 1.5",
}


def written(rules) -> dict[str, str]:
    out = {r.selector: "; ".join(f"{p}: {v}" for p, v, _ in r.decls) for r in rules}
    assert len(out) == len(rules), "a selector written twice"
    return out


def test_only_the_two_framed_charts_take_the_drawn_look(css):
    """Decision 1: every new chart rule names #bodyweight-chart or #progress-chart, or is one of the slider's two;
    the shared svg.chart rules hold the values they held at 58fd978, so every other chart is drawn as before."""
    chart_rules = [r for r in css.rules if any(CHART_SELECTOR.search(s) for s in r.selectors)
                   or re.search(r"\.(scrub|readout|paper)\b", r.selector)]
    shared = [r for r in chart_rules if r.context == () and r.selector.startswith("svg.chart")]
    assert written(shared) == SHARED | SLIDER
    framed = [r for r in chart_rules if any(f in r.selector for f in FRAMED)]
    assert all(framed_only(r) for r in framed), [r.selector for r in framed if not framed_only(r)]
    assert written([r for r in framed if r.context == ()]) == DRAWN
    assert written([r for r in framed if r.context == (LAPTOP,)]) == DRAWN_LAPTOP
    assert {r.context for r in framed} == {(), (LAPTOP,)}
    rest = [r for r in chart_rules if r not in shared and r not in framed]
    assert {(r.context, r.selector) for r in rest} == ELSEWHERE and len(rest) == len(ELSEWHERE)
    # The red point is on the framed charts and the body weight key, nowhere else.
    points = [r.selector for r in css.rules if "var(--point)" in " ".join(v for _, v, _ in r.decls)]
    assert points == [".bw-card .key.dot-key", "#bodyweight-chart .dot, #progress-chart .dot",
                      "#bodyweight-chart .dot.is-latest, #progress-chart .dot.is-latest"]
    assert root(css).get("--point") == "#d92b26" and css.value(":root", "--point", (DARK,)) == "#ff8d83"
    # The read-out is at the axis size wherever the axis is sized.
    assert css.value("svg.chart .readout", "font-size") == css.value("svg.chart .axis", "font-size")


def test_the_framed_charts_draw_what_the_stylesheet_colours(client, progress_fixed):
    """The classes the drawn rules name are on the chart as a lift's page draws it: the keys with the lowest first, the
    dots with one latest, larger, the line, the slider."""
    for name, page in (("progress-chart", client.get("/progress/back-squat").text),):
        chart = parsed(svg_of(page, name))
        keys = of_class(chart, "line", "grid")
        assert [el for el in chart.iter(f"{SVG}line")][0] is keys[0]  # line.grid:first-of-type is a key
        assert float(keys[0].get("y1")) == max(grid_ys(chart))  # and it is the lowest: the ink baseline
        dots = of_class(chart, "circle", "dot")
        assert len(dots) > 1 and [classes(d)[-1] for d in dots].count("is-latest") == 1
        [latest] = of_class(chart, "circle", "is-latest")
        assert latest.get("r") == "4" and {d.get("r") for d in dots if d is not latest} == {"3"}
        assert of_class(chart, "polyline", "series") and slider(chart)


# ---------------------------------------------------------------- the legend

def test_the_body_weight_legend_takes_the_charts_colours_and_goals_keep_theirs(client, css, progress_fixed):
    """Decision 14: on the body weight card the weigh-in key is a red dot, the trend a 3 px blue bar, the goal a
    dashed blue bar, each a fill and no border. Goals' keys are as they were."""
    own = [r for r in css.rules if ".key" in r.selector and ".bw-card" in r.selector]
    assert written(own) == {
        ".bw-card .key.dot-key": "border: 0; background: var(--point)",
        ".bw-card .key.line": "height: 3px; border-top: 0; background: var(--fill)",
        ".bw-card .key.line.goal": "border-top: 0; background: repeating-linear-gradient(90deg, var(--fill) 0 6px, "
                                   "transparent 6px 11px)",
    }
    assert {r.context for r in own} == {()}
    # The shared keys, Goals' among them, as at 58fd978.
    assert css.value(".key.line", "border-top") == "2px solid var(--text)"
    assert css.value(".key.line.plan", "border-top") == "2px dashed var(--line-strong)"
    assert css.value(".key.line.goal", "border-top") == css.value(".key.line.projection", "border-top") \
        == "2px dotted var(--text-2)"
    assert css.value(".key.line.today", "border-left") == "1.5px solid var(--today)"
    assert (css.value(".key.dot-key", "border"), css.value(".key.dot-key", "background")) == \
        ("2px solid var(--text-2)", "transparent")
    assert not [r.selector for r in css.rules if ".key" in r.selector and r not in own
                and re.search(r"--(point|fill)\b", " ".join(v for _, v, _ in r.decls))
                and r.selector != ".key.is-lift"]
    # The pages: neither draws a key. On Progress each dot names its day and figure, and Goals says its plan in words.
    goals = client.get("/goals").text
    assert not re.findall(r'class="(key[^"]*|legend)"', progress_fixed + goals)
    dots = signed_in.weight_line(progress_fixed)["dots"]
    assert len(dots) == 28 and all(re.fullmatch(r"\d{1,2} \w{3}: \d+(\.\d+)?\skg", said) for said in dots)


# ---------------------------------------------------------------- a lift's card

@pytest.mark.parametrize("key", list(DAYS))
def test_the_lift_card_keeps_its_title_and_line(client, css, edges, key):
    """Decision 12: on every frame the card is its title, its line, the estimated max now with its unit, the
    control, then the chart. The figure does not follow the frame; no figures row."""
    page = client.get("/progress/back-squat" if key == "all" else f"/progress/back-squat?range={key}").text
    card = chart_card(page)
    assert [shape(e) for e in card.elements()] == [("h2", "card-label", "tile-max"), ("p", "card-sub"),
                                                   ("p", "figure"), ("nav", "segments"), ("svg", "chart")]
    title, line, figure, _, chart = card.elements()
    assert (title.text(), line.text()) == ("Estimated max", "Worked out from your sets, not a tested max")
    now = services.get_progress(edges, "Back Squat", for_page=True)["lift"]["current_estimated_max_kg"]
    assert figure.text() == formatting.show(now, "estimated_max", page=True) == f"125.4{NB}kg"  # on every frame
    assert chart.attrs["id"] == "progress-chart"
    assert [a[1].get("aria-current") for a in nav_links(card)].count("true") == 1
    assert not card.find_all("dl") and not card.find_all(cls="when")  # no figures row, no date by the figure
    assert css.value(".chart-card .segments", "margin") == "12px 0 14px"  # 12 px under the figure, 14 over the chart


# ---------------------------------------------------------------- the three figures

BOXING = re.compile(r"^(background|border|box-shadow|outline|padding)")


def test_the_three_figures_are_plain(css, progress_fixed):
    """Decision 11: three figures in a row under a chart at every width, weight 600 at 16 px in the page's one text font,
    with no box: no fill, no border, no corner radius, no padding. Progress says Latest, Highest and Lowest, in that
    order, under the line."""
    rules = [r for r in css.rules if "callouts" in r.selector]
    assert rules and not [(r.selector, p) for r in rules for p, _, _ in r.decls if BOXING.match(p)]
    assert not [r.selector for r in css.rules if ".is-key" in r.selector]  # Trend's class carries no look
    assert {r.context for r in rules} == {()}  # one layout at every width
    assert css.value("dl.callouts", "grid-template-columns") == "repeat(3, minmax(0, 1fr))"
    figure = decls(css.find("dl.callouts dd")[-1])
    assert (figure["font-size"], figure["font-weight"]) == ("16px", "600")
    assert figure["white-space"] == "nowrap"
    for part in ("dl.callouts dd .unit", "dl.callouts .when"):
        assert css.find(part) and not [r.selector for r in css.find(part) if r.get("font-family")]
    assert not css.find(".bw-wrap", (LAPTOP,))  # no column beside the chart on a laptop
    card, line = signed_in.panel(progress_fixed, "Body weight"), signed_in.weight_line(progress_fixed)
    said = [(name, figure.split(" on ")[0]) for name, figure in signed_in.facts(card).items()
            if name.startswith(("Latest", "Highest", "Lowest"))]
    figures = [float(read[3].split(NB)[0]) for read in line["reads"]]
    assert said == [("Latest", f"{figures[-1]:g} kg"), ("Highest", f"{max(figures):g} kg"), ("Lowest", f"{min(figures):g} kg")]
