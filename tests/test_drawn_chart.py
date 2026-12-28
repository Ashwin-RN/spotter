"""The drawn look of the two framed charts, as app/charts.py draws it (contract drawn-chart-card.md, package A): the
graph paper under the plot, the slider at rest with its read-out, the goal's words by the slider's line, and the
larger latest weigh-in.

Every test runs on the pinned day, Tuesday 10 November 2026, never the real date. What a test expects is read from
the drawing itself (the keys, the dots, the slider's line) and from the contract's figures, never from the helpers
that place it.
"""

import re
import xml.etree.ElementTree as ET
from datetime import timedelta

import pytest

from app import charts, formatting, services
from app.charts import bodyweight_svg, chart_svg

from . import signed_in
from .test_charts import DAYS, SERIES, SESSIONS, SVG, TODAY, classes, extent, goal_like, grid_ys, of_class, parsed
from .test_units_pages import KG_OR_KM, LB_MI, set_units
from .test_web import (  # noqa: F401 - fixtures
    client, only_user, pinned, seam, sign_in, today_of, web_client,
)

W = 360                    # both framed charts' canvas, in chart units
TOP = 30                   # both plots' top (decision 8)
HELD_RIGHT = W - 8         # where the read-out's words end when the canvas' right edge holds them
SHORT = 8                  # the goal's words end this far short of the slider's line (decision 10)
PAPER_MOST = 40            # a paper square is at most this tall (decision 4)
NEAR = 0.011               # a coordinate is written to 2 places


def ago(n: int) -> str:
    return (TODAY - timedelta(days=n)).isoformat()


def ahead(n: int) -> str:
    return (TODAY + timedelta(days=n)).isoformat()


def lift(values, days_back, goal=None) -> dict:
    """A lift's chart data: an estimated max on each of the days back from the pinned day."""
    points = [{"date": ago(d), "value": float(v)} for d, v in zip(days_back, values)]
    return {"lift": "Back Squat", "points": points, "latest": max(points, key=lambda p: p["date"]), "goal": goal}


def weighed(kgs, days_back, goal=None) -> dict:
    """The body weight chart's data: a weigh-in on each of the days back, its smoothed value the weigh-in."""
    points = [{"date": ago(d), "kg": float(kg), "smoothed": float(kg)} for d, kg in zip(days_back, kgs)]
    latest = max(points, key=lambda p: p["date"])
    return {"points": points, "latest": {"date": latest["date"], "kg": latest["kg"]}, "goal": goal}


def dated(target, days_ahead, projected) -> dict:
    return {"target_kg": target, "target_date": ahead(days_ahead), "status": "behind", "projected": projected,
            "projected_date": None, "projected_range": {"from": ahead(1), "to": None, "days_of_history": 42}}


PAST = {"target_kg": 120, "target_date": ago(40), "status": "behind", "projected": None}  # its date has gone by
THREE = ([100, 105, 110], [20, 10, 0])
# The read-out's three places on a lift's chart: the latest session at the plot's right end (no projection), mid
# plot (a goal 20 days out) and by the left edge (a goal 300 days out).
LIFT_RIGHT = lift(*THREE, goal=PAST)
LIFT_MID = lift(*THREE, goal=dated(120, 20, 115.0))
LIFT_LEFT = lift(*THREE, goal=dated(140, 300, 120.0))
BODY = weighed([80.4, 80.3, 80.2], [20, 10, 0], goal={"target_kg": 77, "target_date": "2027-01-05"})


def one(root, tag, name) -> ET.Element:
    [el] = of_class(root, tag, name)
    return el


def x_of(el, name="x") -> float:
    return float(el.get(name))


def plot(root) -> tuple[float, float, float, float]:
    """The plot's left, right, top and bottom, read from its keys."""
    keys = of_class(root, "line", "grid")
    assert len({(k.get("x1"), k.get("x2")) for k in keys}) == 1
    ys = grid_ys(root)
    return x_of(keys[0], "x1"), x_of(keys[0], "x2"), min(ys), max(ys)


def latest_dot(root) -> ET.Element:
    return one(root, "circle", "is-latest")


def slider(root) -> tuple[ET.Element, ET.Element]:
    """The slider's one line and its one read-out."""
    assert len(of_class(root, "line", "scrub")) == 1 and len(of_class(root, "text", "readout")) == 1
    return one(root, "line", "scrub"), one(root, "text", "readout")


def apart(a, b) -> bool:
    return a[1] <= b[0] or b[1] <= a[0] or a[3] <= b[2] or b[3] <= a[2]


def said_width(text: str) -> float:
    """The room the chart gives the read-out's words: its own estimate, at the axis size, bold."""
    return charts.text_width(text, charts.AXIS, bold=True)


# ---------------------------------------------------------------- the slider at rest

@pytest.mark.parametrize("draw, chart, said", [
    (chart_svg, LIFT_RIGHT, "110 kg, Tue 10 Nov"),
    (chart_svg, LIFT_MID, "110 kg, Tue 10 Nov"),
    (chart_svg, lift([100], [3]), "100 kg, Sat 7 Nov"),
    (chart_svg, lift([112.5, 100, 105], [0, 20, 10]), "112.5 kg, Tue 10 Nov"),  # the latest by date, not by order
    (bodyweight_svg, BODY, "80.2 kg, Tue 10 Nov"),
    (bodyweight_svg, weighed([80.25, 81, 80.4], [2, 30, 9]), "80.25 kg, Sun 8 Nov"),
], ids=["lift", "lift mid plot", "one session", "lift out of order", "body weight", "body weight out of order"])
def test_the_read_out_names_the_latest_point(draw, chart, said):
    root = parsed(draw(chart, today=TODAY))
    line, words = slider(root)
    latest = chart["latest"]
    value, quantity = (latest["kg"], "weigh_in") if draw is bodyweight_svg else (latest["value"], "estimated_max")
    assert words.text == said == f"{formatting.show(value, quantity)}, {formatting.day(latest['date'], TODAY)}"
    dot = latest_dot(root)
    assert dot.find(f"{SVG}title").text == f"{formatting.day(latest['date'], TODAY)}: {formatting.show(value, quantity)}"
    assert line.get("x1") == line.get("x2") == dot.get("cx")  # a thin upright line at the latest point
    _, _, top, bottom = plot(root)
    assert top == TOP and x_of(line, "y2") == bottom  # down to the lowest key
    box = extent(words, small=False)
    assert x_of(words, "y") == TOP - 8  # the band above the plot
    assert box[3] <= x_of(line, "y1") <= top  # the line starts just under the words


def test_the_read_out_stays_at_the_latest_session_with_a_dated_goal():
    """A goal 300 days out: the plot runs on to the goal's date, the latest session stands near the left edge, and
    the slider stays with it."""
    root = parsed(chart_svg(LIFT_LEFT, today=TODAY))
    line, words = slider(root)
    left, right, _, _ = plot(root)
    dot = latest_dot(root)
    assert line.get("x1") == dot.get("cx") and x_of(line, "x1") < left + (right - left) / 4
    assert words.text == "110 kg, Tue 10 Nov"
    assert classes(words) == ["readout"] and x_of(words) == left  # from the plot's left edge on
    box = extent(words, small=False)
    assert left <= box[0] and box[1] <= W
    goal_words = one(root, "text", "goal-label")
    assert goal_words.text == "Goal 140 kg" and classes(goal_words) == ["goal-label"]
    assert x_of(goal_words) == pytest.approx(x_of(line, "x1") + SHORT, abs=NEAR)  # no room before the line
    assert x_of(goal_words, "y") < x_of(one(root, "line", "goal"), "y1")
    assert one(root, "line", "projection").get("x1") == dot.get("cx")


@pytest.mark.parametrize("draw, chart, top_key", [
    (bodyweight_svg, weighed([80.4, 80.2, 80.2], [20, 10, 0], goal={"target_kg": 82, "target_date": None}), "82 kg"),
    # A lift's chart keeps headroom over its goal, so the goal is not on the top key itself: here it is 2.5 kg under it.
    (chart_svg, lift(*THREE, goal={**PAST, "target_kg": 117.5}), "120 kg"),
    (chart_svg, lift(*THREE, goal=dated(117.5, 20, 112.5)), "120 kg"),
], ids=["body weight", "lift", "lift mid plot"])
def test_a_goal_on_the_top_key_goes_under_its_line(draw, chart, top_key):
    root = parsed(draw(chart, today=TODAY))
    _, words = slider(root)
    goal_line, goal_words = one(root, "line", "goal"), one(root, "text", "goal-label")
    assert [t.text for t in of_class(root, "text", "axis") if t.text.endswith(" kg")] == [top_key]
    _, _, top, _ = plot(root)
    assert x_of(goal_line, "y1") - top < 12  # on the top key, or just under it
    box = extent(goal_words, small=False)
    assert box[2] >= x_of(goal_line, "y1")  # the words are under the goal line
    assert apart(box, extent(words, small=False))
    # Above the line they would have met the read-out: that is why they moved.
    base = x_of(goal_line, "y1") - 6
    above = (box[0], box[1], base - 0.75 * charts.AXIS, base + 0.25 * charts.AXIS)
    assert not apart(above, extent(words, small=False))


@pytest.mark.parametrize("draw, chart, text, above", [
    (chart_svg, LIFT_MID, "Goal 120 kg", 6), (chart_svg, LIFT_RIGHT, "Goal 120 kg", 6),
    (bodyweight_svg, BODY, "Goal 77 kg", 7),
], ids=["lift mid plot", "lift", "body weight"])
def test_the_goal_words_end_eight_short_of_the_line(draw, chart, text, above):
    root = parsed(draw(chart, today=TODAY))
    line, _ = slider(root)
    goal_line, goal_words = one(root, "line", "goal"), one(root, "text", "goal-label")
    assert goal_words.text == text and classes(goal_words) == ["goal-label", "end"]
    assert x_of(goal_words) == pytest.approx(x_of(line, "x1") - SHORT, abs=NEAR)
    assert x_of(goal_words, "y") == pytest.approx(x_of(goal_line, "y1") - above, abs=NEAR)  # above the goal line
    left, right, _, _ = plot(root)
    assert (x_of(goal_line, "x1"), x_of(goal_line, "x2")) == (left, right)  # the line itself still spans the plot


def test_the_goal_words_end_at_the_plots_right_edge_with_no_room_on_either_side():
    """Decision 10's last fallback: a long goal with the latest session mid plot, so the words fit neither before the
    slider's line nor after it."""
    chart = lift([940.25, 950.25, 960.25], [20, 10, 0], goal=dated(1000.25, 20, 980.25))
    root = parsed(chart_svg(chart, today=TODAY))
    line, _ = slider(root)
    left, right, _, _ = plot(root)
    goal_words = one(root, "text", "goal-label")
    width = said_width(goal_words.text)
    assert goal_words.text == "Goal 1,000.25 kg"
    assert x_of(line, "x1") - SHORT - width < left and x_of(line, "x1") + SHORT + width > right
    assert classes(goal_words) == ["goal-label", "end"] and x_of(goal_words) == right


@pytest.mark.parametrize("draw, chart, held", [
    (chart_svg, LIFT_MID, "mid"), (chart_svg, LIFT_RIGHT, "end"), (chart_svg, LIFT_LEFT, "left"),
    (chart_svg, lift([100], [0]), "left"), (bodyweight_svg, BODY, "end"),
    (bodyweight_svg, weighed([80, 81], [1, 0]), "end"),
], ids=["lift mid plot", "lift", "lift by the left edge", "one session", "body weight", "two weigh-ins"])
def test_the_read_out_is_anchored_where_its_words_were_held(draw, chart, held):
    """Decision 8: centred on the line where the words fit (`readout mid`), ending at the held right edge
    (`readout end`), or starting at the plot's left edge (plain `readout`), so smaller text stays by the line."""
    root = parsed(draw(chart, today=TODAY))
    line, words = slider(root)
    at, half = x_of(line, "x1"), said_width(words.text) / 2
    left, _, _, _ = plot(root)
    if held == "mid":
        assert left <= at - half and at + half <= HELD_RIGHT
        assert classes(words) == ["readout", "mid"] and words.get("x") == line.get("x1")
    elif held == "end":
        assert at + half > HELD_RIGHT
        assert classes(words) == ["readout", "end"] and x_of(words) == HELD_RIGHT
    else:
        assert at - half < left
        assert classes(words) == ["readout"] and x_of(words) == left
    assert x_of(words, "y") == TOP - 8


# ---------------------------------------------------------------- the dots

def test_the_latest_weigh_in_is_the_larger_dot():
    for chart in (BODY, weighed([80.25, 81, 80.4, 79.9], [2, 30, 9, 16])):
        root = parsed(bodyweight_svg(chart, today=TODAY))
        dots = list(root.iter(f"{SVG}circle"))
        assert len(dots) == len(chart["points"])
        assert [(classes(c), c.get("r")) for c in dots[:-1]] == [(["dot", "weigh-in"], "3")] * (len(dots) - 1)
        assert (classes(dots[-1]), dots[-1].get("r")) == (["dot", "weigh-in", "is-latest"], "4")
        by_date = sorted(chart["points"], key=lambda p: p["date"])
        assert [c.find(f"{SVG}title").text for c in dots] == [
            f"{formatting.day(p['date'], TODAY)}: {formatting.show(p['kg'], 'weigh_in')}" for p in by_date]
    lift_dots = list(parsed(chart_svg(LIFT_MID, today=TODAY)).iter(f"{SVG}circle"))
    assert [(classes(c), c.get("r")) for c in lift_dots] == [(["dot"], "3"), (["dot"], "3"), (["dot", "is-latest"], "4")]
    assert all(c.find(f"{SVG}title").text for c in lift_dots)


@pytest.mark.parametrize("n", [365, 1095])
def test_365_and_1095_points_stay_inside_and_keep_one_read_out(n):
    """No cap on points (decision 17), and no size bound here: a year and three years of daily weigh-ins draw."""
    chart = weighed([round(80 + (i % 17) * 0.1 - i * 0.004, 2) for i in range(n)], range(n - 1, -1, -1),
                    goal={"target_kg": 75, "target_date": None})
    root = parsed(bodyweight_svg(chart, today=TODAY))  # every label inside the canvas, no two meeting
    _, _, width, height = (float(v) for v in root.get("viewBox").split())
    dots = list(root.iter(f"{SVG}circle"))
    assert len(dots) == n and all(c.find(f"{SVG}title").text for c in dots)
    left, right, top, bottom = plot(root)
    for c in dots:
        assert left <= x_of(c, "cx") <= right and top - NEAR <= x_of(c, "cy") <= bottom + NEAR
    assert 0 <= left and right <= width and bottom <= height
    line, words = slider(root)
    assert line.get("x1") == dots[-1].get("cx") and classes(dots[-1]) == ["dot", "weigh-in", "is-latest"]
    assert words.text == f"{formatting.show(chart['latest']['kg'], 'weigh_in')}, Tue 10 Nov"
    assert len(of_class(root, "circle", "is-latest")) == 1 and len(of_class(root, "path", "paper")) == 1
    [series] = of_class(root, "polyline", "series")
    assert len(series.get("points").split()) == n


# ---------------------------------------------------------------- lb

def svg_of(page: str, element_id: str) -> str:
    return re.search(rf'<svg[^>]*\bid="{element_id}".*?</svg>', page, re.S).group(0)


@pytest.fixture
def person(client, pinned):
    """A signed-in person on the fixed day, with nothing logged."""
    sign_in(client)
    assert today_of(only_user()) == TODAY
    return only_user().id


def test_in_lb_the_read_out_is_in_lb(client, person):
    """An lb account's weight line and a lift's framed chart: the last read is the latest point in lb, at the weigh-in's
    own places (decision 8a), and no kg is left anywhere in either."""
    for n, kg in ((20, "80.4"), (10, "80.2"), (0, "80.31")):
        assert "error" not in services.log_bodyweight(person, {"kg": kg, "date": ago(n)}, "claude")
    for n, kg in ((20, 100), (10, 105), (0, 110)):
        assert "error" not in services.log_lifts(person, {"date": ago(n), "sets": [
            {"exercise": "Back Squat", "weight_kg": kg, "reps": 5}]}, "claude")
    assert signed_in.weight_line(client.get("/progress").text)["reads"][-1][2:] == ["Tue 10 Nov", "80.31\u00a0kg"]
    set_units(person, "lb", "mi")
    session = services.get_progress(person, "Back Squat", for_page=True)["lift"]["estimated_max_over_time"][-1]
    weight = signed_in.weight_line(client.get("/progress").text)
    assert weight["reads"][-1][2:] == ["Tue 10 Nov", "177.05\u00a0lb"]
    assert weight["reads"][-1][3] == formatting.show(80.31, "weigh_in", page=True, units=LB_MI)
    assert not KG_OR_KM.search(" ".join([weight["name"], *weight["dots"], *(read[3] for read in weight["reads"])]))
    expected = {
        "progress-chart": ("/progress/back-squat", "282.9 lb, Tue 10 Nov",
                           f"{formatting.show(session['estimated_max_kg'], 'estimated_max', units=LB_MI)}, Tue 10 Nov"),
    }
    for element_id, (address, said, from_the_read) in expected.items():
        svg = svg_of(client.get(address).text, element_id)
        assert not KG_OR_KM.search(svg), KG_OR_KM.findall(svg)
        root = parsed(svg)
        line, words = slider(root)
        assert words.text == said == from_the_read
        assert line.get("x1") == latest_dot(root).get("cx")
    # The same from the chart functions, a goal's words among the labels.
    for svg in (str(bodyweight_svg(BODY, today=TODAY, units=LB_MI)), str(chart_svg(LIFT_MID, today=TODAY, units=LB_MI))):
        assert not KG_OR_KM.search(svg)
        root = parsed(svg)
        assert slider(root)[1].text.split(", ") == [root.find(f"{SVG}desc").text.split("Latest ")[1].split(" on ")[0],
                                                    "Tue 10 Nov"]
        assert one(root, "text", "goal-label").text.endswith(" lb")


# ---------------------------------------------------------------- the paper

ROW = re.compile(r"M([\d.]+) ([\d.]+)H([\d.]+)")
COLUMN = re.compile(r"M([\d.]+) ([\d.]+)V([\d.]+)")


def paper_of(root) -> tuple[list, list]:
    """The paper's row lines (left, y, right) and column lines (x, top, bottom), in drawn order: every command
    of its one path is one or the other."""
    path = one(root, "path", "paper")
    assert set(path.attrib) == {"class", "d"} and classes(path) == ["paper"]
    d = path.get("d")
    rows = [tuple(float(v) for v in m) for m in ROW.findall(d)]
    columns = [tuple(float(v) for v in m) for m in COLUMN.findall(d)]
    assert len(rows) + len(columns) == d.count("M") and "".join(
        m.group(0) for m in re.finditer(r"M[\d.]+ [\d.]+[HV][\d.]+", d)) == d
    return rows, columns


def even(values: list[float]) -> float:
    """The one step between values in rising order; a failure when they are not evenly spaced."""
    steps = [b - a for a, b in zip(values, values[1:])]
    assert steps and min(steps) > 0 and max(steps) - min(steps) <= 2 * NEAR, steps
    return (values[-1] - values[0]) / len(steps)


PAPERED = {
    "body weight, a small change": (bodyweight_svg, weighed([80, 80.3], [5, 0]), 3),  # charts.LEAST_CHANGES holds it small
    "body weight, 3 keys": (bodyweight_svg, weighed([80, 82], [5, 0]), 3),
    "body weight, 4 keys": (bodyweight_svg, weighed([80, 82.5], [5, 0]), 4),
    "body weight, 5 keys": (bodyweight_svg, weighed([80, 83.5], [5, 0]), 5),
    "body weight, a goal": (bodyweight_svg, BODY, 5),
    "body weight, wide keys": (bodyweight_svg, weighed([80, 130], [5, 0]), 4),
    "lift, 4 keys": (chart_svg, lift([100, 106], [5, 0]), 4),
    "lift, 5 keys": (chart_svg, lift([100, 120], [5, 0]), 5),
    "lift, one session": (chart_svg, lift([100], [0]), 5),
    "lift, a dated goal": (chart_svg, LIFT_LEFT, 5),
}


@pytest.mark.parametrize("name", PAPERED)
@pytest.mark.parametrize("units", [None, LB_MI], ids=["kg", "lb"])
def test_the_paper_is_drawn_under_the_plot_and_lines_up_with_the_keys(name, units):
    """Decision 4: one path.paper before the keys; a row on every key and evenly between; columns from the plot's
    left edge to its right, evenly spaced, of the nearest width to a row; a square at most 40 units tall."""
    draw, chart, keys = PAPERED[name]
    root = parsed(draw(chart, today=TODAY, units=units))
    kids = list(root)
    paper = one(root, "path", "paper")
    first_key = next(i for i, el in enumerate(kids) if "grid" in classes(el))
    assert [el.tag for el in kids[:3]] == [f"{SVG}title", f"{SVG}desc", f"{SVG}path"] and kids[2] is paper
    assert kids.index(paper) < first_key and len(list(root.iter(f"{SVG}path"))) == 1
    left, right, top, bottom = plot(root)
    key_ys = sorted(grid_ys(root))
    if units is None:
        assert len(key_ys) == keys
    rows, columns = paper_of(root)
    assert {(r[0], r[2]) for r in rows} == {(left, right)}  # every row spans the plot, no further
    assert {(c[1], c[2]) for c in columns} == {(top, bottom)}  # every column runs from the top key to the lowest
    row_ys = [r[1] for r in rows]
    assert row_ys[0] == top and row_ys[-1] == bottom
    for y in key_ys:
        assert any(abs(y - r) <= NEAR for r in row_ys), (y, row_ys)  # every key's y is a row
    pitch = even(row_ys)
    gap = even(key_ys)
    between = round(gap / pitch)
    assert between in (1, 2, 4) and abs(gap / between - pitch) <= NEAR  # the gap between keys, halved until it fits
    assert pitch <= PAPER_MOST + NEAR  # a square is at most 40 units tall
    assert between == 1 or 2 * pitch > PAPER_MOST  # and no finer than that takes
    xs = [c[0] for c in columns]
    assert xs[0] == left and xs[-1] == right  # no square cut at either edge
    step = even(xs)
    assert len(xs) - 1 == round((right - left) / pitch)  # the nearest width to a row's height that fills the plot
    assert abs(step - pitch) <= pitch / (len(xs) - 1)
    assert len(rows) == round((bottom - top) / pitch) + 1


def test_no_other_chart_draws_the_paper():
    others = {
        "weight, small": charts.weight_small_svg(SERIES, TODAY),
        "weight, sheet": charts.weight_sheet_svg(SERIES, TODAY),
        "eaten, small": charts.eaten_small_svg(DAYS, TODAY, target_kcal=2400),
        "eaten, sheet": charts.eaten_sheet_svg(DAYS, TODAY),
        "goal": charts.goal_svg(goal_like(), TODAY),
        "pace": charts.pace_svg(SESSIONS, "Outdoor Run", TODAY),
    }
    for name, svg in others.items():
        root = parsed(svg)
        assert not of_class(root, "path", "paper"), name
        assert not of_class(root, "line", "scrub") and not of_class(root, "text", "readout"), name  # nor the slider
    for svg in (chart_svg(LIFT_MID, today=TODAY), bodyweight_svg(BODY, today=TODAY)):
        root = parsed(svg)
        assert len(of_class(root, "path", "paper")) == 1 and slider(root)
