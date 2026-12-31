"""The forms of a comparison that share one scale (contract figures-phase-3, 3g): before, during and after on one line of
days, 2 or 3 lines by week, the usual range with its days; and what was going on, marked on the lines of a page. A drawing is
read from its markup, made of rows written by hand or of a made-up record. No network, no clock but the test's."""
import re
import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest

from app import charts, pieces, view_web
from tests.test_css import CSS_PATH, NIGHT_TOKENS, TOKENS, Sheet, over, ratio
from tests.test_drawn_chart import BODY, LIFT_MID
from tests.test_pieces_areas import ago, diary, switched  # noqa: F401 - fixtures
from tests.test_reads_around import daily, reads
from tests.test_reads_worked import pulse, read as worked_read
from tests.test_rebirth_memory import DAY, choose, person  # noqa: F401 - a fixture among them
from tests.test_spells import happened, note

SVG = "{http://www.w3.org/2000/svg}"
W, H = charts.STRIP_W, charts.PLOT_H


@pytest.fixture(scope="module")
def css() -> Sheet:
    return Sheet(CSS_PATH.read_text(encoding="utf-8"))


def parsed(markup) -> ET.Element:
    return ET.fromstring(f"<main>{markup}</main>".replace("\u00a0", " "))


def drawn(groups, small=None) -> ET.Element:
    return parsed(charts.bars_svg(groups, "A thing", small))


def classed(root, name):
    return [el for el in root.iter() if name in (el.get("class") or "").split()]


def words(el) -> str:
    return " ".join("".join(el.itertext()).split())


def spots(root, kind) -> list[tuple[float, float]]:
    """The places of the dots of a kind."""
    return [(float(x), float(y)) for el in classed(root, kind) for x, y in re.findall(r"M([\d.]+) ([\d.]+)h", el.get("d"))]


def paths(root, kind) -> list[list[tuple[float, float]]]:
    """Each stroke of a kind, as its points."""
    return [[(float(x), float(y)) for x, y in re.findall(r"([\d.]+) ([\d.]+)", part)]
            for el in classed(root, kind) for part in el.get("d").split("M") if part]


def levels(root) -> list[tuple[float, float, float]]:
    """(from, to, its height) of each level line."""
    return [tuple(map(float, m)) for el in classed(root, "plot-level")
            for m in ((a, b, y) for a, y, b in re.findall(r"M([\d.]+) ([\d.]+)H([\d.]+)", el.get("d")))]


def stretch(key, span, *lines, value=None, late=0, near=None, middle=(), figure=None) -> dict:
    """A stretch as services/reads_around.py gives it. lines: each {n: number}."""
    first, last = span
    return {"key": key, "said": key.capitalize(), "value": value, "words": figure or ("none" if value is None else f"{value} kg on average"),
            "days": None, "share": None, "text": "", "points": None, "span": span, "late": late, "near": near,
            "middle": list(middle), "lines": [(f"time {n}", [(at, v, f"{v} kg", key != "before" or at <= last - late)
                                                          for at, v in line.items()]) for n, line in enumerate(lines)]}


def flat(first, last, number) -> dict:
    return dict.fromkeys(range(first, last + 1), number)


def once(during=(0, 4), late=0) -> list[dict]:
    return [stretch("before", (-28, -1), flat(-28, -1, 80), value=80, late=late),
            stretch("during", during, flat(*during, 84), value=84), stretch("after", (1, 28), flat(1, 28, 82), value=82)]


# ================================================================ before, during and after

def test_one_time_is_a_dot_a_day_on_one_line_of_days_with_what_happened_shaded():
    root = drawn(once(), .4)
    [band], dots = list(root.iter(f"{SVG}rect")), spots(root, "plot-dot")
    left, right = float(band.get("x")), float(band.get("x")) + float(band.get("width"))
    assert (left, right) == pytest.approx((W * 28 / 61, W * 33 / 61), abs=.02)
    assert len(dots) == 61 and [sum(a < x < b for x, _ in dots) for a, b in ((0, left), (left, right), (right, W))] == [28, 5, 28]
    apart = [b[0] - a[0] for a, b in zip(dots, dots[1:])]
    assert max(apart) - min(apart) < .05  # every day is as wide as the next
    assert not classed(root, "plot-thin") and not classed(root, "plot-strong") and not classed(root, "plot-ring")


def test_each_average_is_a_level_line_over_its_own_days_at_its_own_height_and_its_figure_stands_over_it():
    root = drawn(once(), .4)
    lines, dots = levels(root), spots(root, "plot-dot")
    assert [x for a, b, _ in lines for x in (a, b)] == pytest.approx([0, 459.02, 459.02, 540.98, 540.98, W], abs=.02)
    assert [y for *_, y in lines] == [dots[0][1], dots[30][1], dots[-1][1]]  # all of a stretch's days are its average here
    assert lines[1][2] < lines[2][2] < lines[0][2]
    assert [words(li) for li in root.iter("li")] == [
        "Before 80 kg on average", "During 84 kg on average", "After 82 kg on average"]
    assert words(classed(root, "strip-dates")[0]) == "28 days before 5 days 28 days after"
    assert words(classed(root, "bar-note")[0]) == "One dot is one day. A level line is an average."


@pytest.mark.parametrize("during, share", [((0, 0), 1 / 57), ((0, 6), 7 / 63), ((0, 199), .4), ((0, 1500), .4)])
def test_a_spell_of_any_length_leaves_room_for_both_sides_and_says_its_days(during, share):
    root = drawn(once(during), .4)
    [band] = root.iter(f"{SVG}rect")
    assert float(band.get("width")) == pytest.approx(W * share, abs=.02)
    before, _, after = levels(root)
    assert before[1] - before[0] == pytest.approx(after[1] - after[0], abs=.02)
    n = during[1] + 1
    assert words(classed(root, "strip-dates")[0]).split(" before ")[1].startswith("1 day " if n == 1 else f"{n:,} days ")


def test_what_goes_on_has_a_line_at_its_start_and_no_shade():
    root = drawn([stretch("before", (-10, -1), flat(-10, -1, 80), value=80), stretch("since", (0, 9), flat(0, 9, 81), value=81)], .4)
    assert not list(root.iter(f"{SVG}rect")) and [el.get("d") for el in classed(root, "mark-edge")] == [f"M500 0V{H}"]
    assert words(classed(root, "strip-dates")[0]) == "10 days before 10 days since"


def test_a_day_in_no_average_is_hollow_and_the_level_line_stops_before_it():
    root = drawn(once(late=7), .4)
    rings = spots(root, "plot-ring")
    assert len(rings) == 7 and rings == spots(root, "plot-hole") and len(spots(root, "plot-dot")) == 54
    assert levels(root)[0][1] < min(x for x, _ in rings)
    assert "What is hollow is in no average." in words(classed(root, "bar-note")[0])


@pytest.mark.parametrize("times", [2, 4, 40])
def test_several_times_are_thin_lines_and_their_middle_is_the_one_strong_line(times):
    rows = [stretch(key, span, *(flat(*span, 80 + n) for n in range(times)), value=82, near=1, late=late,
                    middle=[(n, 81) for n in range(span[0], span[1] + 1)])
            for key, span, late in (("before", (-28, -1), 7), ("during", (0, 4), 0), ("after", (1, 28), 0))]
    root = drawn(rows, .4)
    assert len(paths(root, "plot-thin")) == 3 * times and [len(p) for p in paths(root, "plot-strong")] == [21, 5, 28]
    assert len(spots(root, "plot-ring")) == 7 and not classed(root, "plot-dot")
    assert "up to 5 days" in words(classed(root, "strip-dates")[0])
    assert words(classed(root, "bar-note")[0]) == ("A thin line is one time. What is thick is their middle. A level line is an average. "
                                                   "What is hollow is in no average.")


def test_a_day_nobody_spoke_for_stops_a_line_of_amounts_and_none_is_drawn_as_nought():
    line = {n: 2000 for n in range(1, 15) if n not in (5, 6, 9)}
    for near, runs in ((1, [4, 2, 5]), (None, [11])):
        root = drawn([stretch("before", (-14, -1), flat(-14, -1, 2000), flat(-14, -1, 2000), near=near),
                      stretch("after", (1, 14), line, line, near=near)], 100)
        assert [len(p) for p in paths(root, "plot-thin")][2:] == runs * 2
        assert len({y for p in paths(root, "plot-thin") for _, y in p}) == 1


def test_where_no_least_change_is_known_the_scale_starts_from_nought():
    rows = [stretch("before", (-7, -1), {-4: 38}, value=38, near=7), stretch("after", (1, 7), {4: 39}, value=39, near=7)]
    tall = [y for *_, y in levels(drawn(rows))]
    assert [t.text for t in classed(drawn(rows), "strip-keys")[0]] == ["39 kg", "0"]  # and says so
    assert tall[0] - tall[1] < 4 and [round(tall[0] - tall[1])] != [0]          # 1 set of 39 is a small step
    assert levels(drawn(rows, .1))[0][2] - levels(drawn(rows, .1))[1][2] > 90  # and a large one where .1 is


def test_several_spells_of_one_day_are_not_said_to_be_up_to_one():
    rows = [stretch("before", (-9, -1), flat(-9, -1, 80), flat(-9, -1, 81)), stretch("during", (0, 0), {0: 80}, {0: 81}),
            stretch("after", (1, 9), flat(1, 9, 80), flat(1, 9, 81))]
    assert words(classed(drawn(rows, .4), "strip-dates")[0]) == "9 days before 1 day 9 days after"


def test_with_no_figure_at_all_there_are_words_and_no_picture():
    root = drawn([stretch("before", (-7, -1), {}), stretch("since", (0, 6), {})])
    assert len(list(root.iter("li"))) == 2 and not list(root.iter(f"{SVG}svg"))


def test_what_is_done_is_drawn_by_7_days_together_and_a_week_nobody_spoke_for_is_not_there(diary):
    """3 workouts a week, but none and no word in the week of Monday 12 October. The flu starts on Saturday 7 November: of the 4
    times 7 days before it, 2 have a day of that week and 2 have none. A mark and an average are both a week's."""
    flu = 40
    for n in range(0, 200):
        if ago(n).weekday() in (0, 2, 4) and not 60 <= n <= 66:
            diary.lift(ago(n), ("Bench Press", 80, 5))
    diary.save()
    event = happened(diary.uid, "ill", "flu", ago(flu), ago(flu - 2))
    [read] = reads(diary.uid, "workouts", f"around:event-{event}")
    before, during, after = read.groups
    assert after["lines"][0][1] == [(n, 3, "3 workouts", True) for n in (4, 11, 18, 25)] and after["value"] == 3
    assert [m[:2] for m in before["lines"][0][1]] == [(-11, 3), (-4, 3)] and during["lines"][0][1] == []
    assert all(row["near"] == 7 for row in read.groups)
    assert "One dot is 7 days together." in words(drawn(read.groups, read.small))


def test_the_middle_goes_where_over_half_of_the_lines_do(diary):
    """A weigh-in every 4th day, on days that differ from one flu to the next: no day has over half of them, every line has."""
    starts = (60, 131, 202, 273)
    daily(diary, "weight", {n: 80 for n in range(0, 330, 4)})
    ids = [happened(diary.uid, "ill", "flu", ago(n), ago(n - 2)) for n in starts]
    [read] = reads(diary.uid, "weight", f"each:event-{ids[0]}")
    before, _, after = read.groups
    for row in (before, after):
        at = [n for n, _ in row["middle"]]
        assert at == list(range(at[0], at[-1] + 1)) and len(at) >= 20 and {v for _, v in row["middle"]} == {80}
    assert (before["late"], after["late"], before["span"], after["span"]) == (7, 0, (-35, -1), (1, 28))
    assert paths(drawn(read.groups, read.small), "plot-strong")


# ================================================================ side by side

def line(name, when, marks_, value=80) -> dict:
    return {"key": 1, "said": f"{name}, {when}", "value": value, "words": f"{value} kg on average", "days": 35, "share": None,
            "text": "", "points": [], "middle": [], "end": (name, when),
            "lines": [(name, [(n, v, f"{v} kg", True) for n, v in marks_.items()])]}


THREE = (line("Block: cut", "from 26 Oct", {1: 80, 2: 79, 3: 78}), line("Block: cut", "from 8 Jun", {1: 82, 2: 82, 3: 81}),
         line("Block: a lean bulk with a name of 40 letters", "from 8 Feb", {1: 84, 2: 84.5, 3: 85}))


@pytest.mark.parametrize("many", [2, 3])
def test_each_line_has_a_stroke_and_a_mark_of_its_own_and_its_name_at_its_end(many, css):
    root = drawn(THREE[:many], .4)
    [plot], [ends] = classed(root, "plot"), classed(root, "strip-ends")
    for n in range(1, many + 1):
        assert len(spots(plot, f"line-dot-{n}")) == 3 and len(paths(plot, f"line-{n}")) == 1
        assert classed(ends, f"line-{n}") and classed(root, "line-key")[n - 1].find("path").get("class") == f"line-{n}"
    said = [t.text for t in ends.iter(f"{SVG}text")]
    assert all(when in said for when in [row["end"][1] for row in THREE[:many]])
    assert [words(li).startswith(row["said"]) for li, row in zip(root.iter("li"), THREE)] == [True] * many  # whole, in words
    heights = sorted(float(t.get("y")) for t in ends.iter(f"{SVG}text"))
    assert all(b - a >= charts.KEY_LINE - .01 for a, b in zip(heights, heights[1:])) and heights[0] > 0 and heights[-1] < H
    looks = {(css.value(f".line-{n}", "stroke-width"), css.value(f".line-dot-{n}", "stroke-linecap")) for n in range(1, many + 1)}
    assert len(looks) == many  # told apart with no colour at all


def test_three_lines_that_end_together_keep_their_names_apart():
    same = [line("Block: a name that takes 2 lines", f"from {n} Oct 2025", {1: 80, 2: 80, 3: 80}) for n in range(10, 13)]
    root = drawn(same, .4)
    heights = sorted(float(t.get("y")) for t in classed(root, "strip-ends")[0].iter(f"{SVG}text"))
    assert len(heights) == 9 and all(b - a >= charts.KEY_LINE - .01 for a, b in zip(heights, heights[1:])) and heights[-1] < H


def test_a_week_with_no_figure_is_a_gap_and_the_weeks_before_a_day_are_said_so():
    root = drawn([line("Race: York", "on 28 Oct", {-6: 60, -5: 60, -2: 61, -1: 62}), line("Race: Leeds", "on 20 Jul", flat(-6, -1, 60))], 3)
    [plot] = classed(root, "plot")
    assert [len(p) for p in paths(plot, "line-1")] == [2, 2] and [len(p) for p in paths(plot, "line-2")] == [6]
    assert words(classed(root, "strip-dates")[0]) == "6 weeks before 1 week before"


# ================================================================ the usual range

def test_the_usual_range_is_a_band_with_its_days_and_today_the_large_dot(diary):
    pulse(diary)
    diary.measure(DAY, "resting_hr", 61)
    found = worked_read(diary.save().uid, "resting-heart-rate~usual-range")
    root = drawn(found.groups, found.small)
    [band], dots, [today] = classed(root, "plot-band"), spots(root, "plot-dot"), spots(root, "is-latest")
    top, foot = float(band.get("y")), float(band.get("y")) + float(band.get("height"))
    assert len(dots) == 28 and sum(top - .01 <= y <= foot + .01 for _, y in dots) == 24  # as the sentence says
    assert today[1] < top and today[0] == max(x for x, _ in dots + [today])
    assert [t.text for t in classed(root, "strip-keys")[0]] == ["58 bpm", "52 bpm"]
    assert "The band is the usual range. The large dot is today." in words(classed(root, "bar-note")[0])
    assert words(classed(root, "strip-dates")[0]) == "Thu 19 Nov Thu 17 Dec"


def test_a_range_of_one_figure_and_no_figure_today():
    root = drawn([{"key": "usual", "said": "The days before today", "value": None, "words": "55 bpm", "days": 20, "share": None,
                   "text": "", "low": 55, "high": 55, "points": [(ago(n), 55, "55 bpm") for n in range(20, 0, -1)]}])
    assert len(spots(root, "plot-dot")) == 20 and not classed(root, "is-latest")
    assert [t.text for t in classed(root, "strip-keys")[0]] == ["55 bpm"]


# ================================================================ all of them

def test_the_form_goes_by_what_the_rows_hold():
    assert classed(drawn(once()), "plot-level") and classed(drawn(THREE), "strip-ends")
    dots = [{"key": "a", "said": "A", "value": 1, "words": "1", "days": 1, "points": [(DAY, 1, "1")]}]
    assert classed(drawn(dots), "bar-dots") and classed(drawn([{**dots[0], "points": None}]), "bar-line")


@pytest.mark.parametrize("groups", [once(), once((0, 0), 7), once((0, 400)), THREE, THREE[:2]])
def test_nothing_is_drawn_outside_and_every_picture_has_its_words(groups):
    root = drawn(groups, .4)
    [plot] = classed(root, "plot")
    for x, y in (p for el in plot.iter(f"{SVG}path") for p in re.findall(r"[ML]([\d.]+) ([\d.]+)", el.get("d"))):
        assert 0 <= float(x) <= W and 0 <= float(y) <= H
    assert plot.get("role") == "img" and all(row["words"] in plot.get("aria-label") for row in groups)
    assert not re.search(r" style=|<script", ET.tostring(root, "unicode"))


def test_the_stylesheet_has_the_height_the_drawing_has():
    css = Sheet((CSS_PATH.parent / "site" / "signed-in.css").read_text(encoding="utf-8"))  # the link's page loads this one
    assert css.value(".strip-line.plot", "height") == f"{H}px"


@pytest.mark.parametrize("tokens", [TOKENS, NIGHT_TOKENS], ids=["day", "night"])
def test_every_mark_shows_on_what_it_is_drawn_on(css, tokens):
    def of(selector, what="stroke"):
        return tokens[css.value(selector, what).removeprefix("var(").removesuffix(")")]
    page = tokens["--bg"]
    shade = over(tokens["--text-3"], float(css.value(".mark-bands", "opacity")), page)
    band = over(of(".plot-band", "fill"), float(css.value(".plot-band", "fill-opacity")), page)
    for under in (page, shade, band):
        for kind in (".plot .plot-dot", ".plot .plot-ring", ".plot .plot-strong", ".plot .plot-level", ".plot .plot-spot"):
            assert ratio(of(kind), under) >= 3, (kind, under)
    assert ratio(of(".line-2"), page) >= 3 and ratio(of(".strip-ends text", "fill"), page) >= 4.5


# ================================================================ what was going on, on the lines of a page

def test_a_page_marks_what_was_going_on_through_every_line_and_says_it(diary):
    for n in range(0, 80, 4):
        diary.weigh(ago(n), 80 + n % 3), diary.measure(ago(n), "waist", 84)
    diary.save()
    happened(diary.uid, "ill", "flu", ago(30), ago(25)), happened(diary.uid, "ill", "flu", ago(300), ago(290))
    choose(diary.uid, True, False)
    note(diary.uid, "knee was sore", ago(20), for_date=ago(20))
    page = view_web.view(diary.uid, pieces.read_link("show=weight,waist", DAY))
    assert [x.said for x in page["spells"]] == ["Ill: flu", "knee was sore"]  # the person's own page, their own note
    [part] = [p for p in page["parts_shown"] if p.get("drawing") and p["drawing"].picture == "strips"]
    root = parsed(charts.strips_svg(part["drawing"].data, page["first"], page["last"], page["today"], part["strips"], page["spells"]))
    assert len(classed(root, "strip-line")) == 2 == len(classed(root, "mark-bands")) == len(classed(root, "mark-line"))
    assert [words(li) for li in classed(root, "mark-says")[0]] == [
        "Ill: flu: 17 to 22 Nov", "knee was sore: 27 Nov"]
    assert len(classed(root, "strip-marks")) == 1  # the words stand over the first alone


def test_a_page_with_no_line_reads_no_marks(diary, monkeypatch):
    diary.weigh(ago(2), 80)
    diary.save()
    monkeypatch.setattr(view_web.spells, "of", lambda *args, **more: pytest.fail("read for nothing"))
    assert view_web.view(diary.uid, pieces.read_link("show=weight", DAY))["spells"] == []


def test_the_goals_words_on_a_framed_chart_have_an_edge_that_stops_a_line_behind_them(css):
    """A mark's line is under the words, and the edge round them is the card's own colour, as the read-out's is."""
    spell = SimpleNamespace(said="Flu", first=charts._date("2026-11-05"), last=charts._date("2026-11-05"))
    for draw, chart in ((charts.chart_svg, LIFT_MID), (charts.bodyweight_svg, BODY)):
        markup = str(draw(chart, today=charts._date("2026-11-10"), spells=[spell]))
        root = parsed(markup)
        kinds = [el.get("class") or "" for el in root.iter()]
        [words_] = [kind for kind in kinds if "goal-label" in kind]
        assert "on-mark" in words_.split() and kinds.index("mark-line") < kinds.index(words_) and classed(root, "mark-says")
        for what in ("stroke", "stroke-width", "paint-order"):
            assert css.value(".on-mark", what) == css.value("svg.chart .readout", what), what
        bare = str(draw(chart, today=charts._date("2026-11-10")))
        assert "mark" not in bare and "goal-label" in bare  # and with none the words are as they were
