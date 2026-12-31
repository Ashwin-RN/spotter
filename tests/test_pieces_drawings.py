"""T13 (stage 10, the page): the three drawings, app/charts.py's strips_svg, bars_svg and body_figure through their
partials _says.html, _bars.html and _figure.html. Data in, markup out: nothing here opens a database or the network, and
every date is written out."""

import itertools
import random
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from decimal import Decimal

import pytest
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app import charts, exercises, formatting, pieces, rules, web
from app.pieces import Drawing, Read
from app.services import fields

from . import text_rules as tr
from .test_css import _px, ratio
from .test_signed_in_sheet import CSS, TOKENS, px

SVG = "{http://www.w3.org/2000/svg}"
FIRST, LAST = date(2026, 9, 30), date(2026, 12, 22)
FIGURE_X, FIGURE_W, FIGURE_H = -2, 644, 664  # _figure.html's viewBox
HREFS = {area: f"/view?show=area:{area}" for area in exercises.AREAS}


@pytest.fixture(scope="module")
def css():
    return CSS


@pytest.fixture(scope="module")
def draw():
    """A partial's one macro, called as the page calls it. An undefined name fails."""
    env = Environment(loader=FileSystemLoader(str(web.HERE / "templates")), autoescape=True, undefined=StrictUndefined)
    env.globals.update(strips_svg=charts.strips_svg, bars_svg=charts.bars_svg, body_figure=charts.body_figure)
    env.filters["together"] = charts.together

    def call(name, *args, **more):
        if name == "strips":  # as view.html lays them: what the whole drawing says, then its strips
            held, first, last = args
            return parsed("".join(f"<p>{charts.together(said)}</p>" for said in held.says) + str(charts.strips_svg(held.data, first, last, **more)))
        partial = {"areas": "_figure.html"}.get(name, f"_{name}.html")
        return parsed(str(getattr(env.get_template(partial).module, name)(*args, **more)))

    return call


def parsed(markup: str) -> ET.Element:
    """The markup as one tree: well formed, or this raises."""
    return ET.fromstring(f"<main>{markup.replace('&nbsp;', '&#160;')}</main>")


def by_class(root, *names):
    return [el for el in root.iter() if set(names) <= set((el.get("class") or "").split())]


def words_of(el) -> str:
    return " ".join("".join(el.itertext()).replace("\u00a0", " ").split())


def points(values, start=FIRST, step=1, unit=" kg"):
    return tuple((start + timedelta(days=step * n), v, None if v is None else f"{v:,}{unit}") for n, v in enumerate(values))


def read(name="weight", series=None, groups=None, says=(), said=None, of=None, label=""):
    piece, which = pieces.piece_of(name)
    series = ((label, series),) if series is not None else None
    return Read(piece, which, says, series, groups, None, "ready", said or name.partition(":")[2].capitalize()
                or name.capitalize(), of)


def drawing(*reads, picture="strips", says=()):
    return Drawing("time-line", None, says, picture, reads, "ready")


def strips(*reads, first=FIRST, last=LAST, **more):
    return parsed(str(charts.strips_svg(reads, first, last, **more)))


def lines(root):
    return by_class(root, "strip-line")


def paths(svg, name):
    return [el for el in by_class(svg, name)]


def xy(d: str) -> list[tuple[float, float]]:
    """The absolute points of a path of M and L."""
    return [(float(a), float(b)) for a, b in re.findall(r"[ML]([\d.-]+) ([\d.-]+)", d)]


def dots(svg):
    return [(xy(el.get("d"))[0], words_of(el)) for el in paths(svg, "strip-dot")]


# ================================================================ one row of dates

def test_nothing_draws_nothing():
    assert str(charts.strips_svg((), FIRST, LAST)) == "" == str(charts.strips_svg((read(series=()),), FIRST, LAST))
    assert str(charts.strips_svg((read(series=((FIRST, None),)),), FIRST, LAST)) == ""  # gaps alone
    assert str(charts.bars_svg(())) == ""


def test_a_sentence_with_no_line_is_still_said():
    root = strips(read(says=("No sleep logged yet.",)))
    assert words_of(root) == "No sleep logged yet." and not lines(root) and not by_class(root, "strip-dates")


def test_one_point_is_a_dot_and_no_line():
    [svg] = lines(root := strips(read(series=points([80.4], date(2026, 10, 2)))))
    assert [w for _, w in dots(svg)] == ["Fri 2 Oct: 80.4 kg"] and not paths(svg, "strip-run")
    assert "1 figure, 80.4 kg on Fri 2 Oct." == svg.find(f"{SVG}desc").text
    assert len(by_class(root, "strip-dates")) == 1


def test_every_strip_is_over_the_same_dates_and_the_dates_are_written_once():
    long, short = points([80, 81, 82], FIRST, 20), points([84, 83], date(2026, 11, 1), 10, " cm")
    root = strips(read(series=long), read("waist", short))
    first, second = lines(root)
    at = {day: x for svg, pts in ((first, long), (second, short)) for (day, *_), ((x, _), _) in zip(pts, dots(svg))}
    per_day = (charts.STRIP_W - 2 * charts.STRIP_IN) / (LAST - FIRST).days  # one scale of days across both
    assert all(x == pytest.approx(charts.STRIP_IN + (d - FIRST).days * per_day, abs=0.01) for d, x in at.items()), at
    assert at[FIRST] == min(at.values()) and at[date(2026, 11, 1)] > at[FIRST]
    [row] = by_class(root, "strip-dates")
    assert [words_of(el) for el in row] == ["Wed 30 Sep", "Tue 22 Dec"]
    assert list(root[0])[-1] is row  # under the last strip


def test_a_year_is_said_where_the_two_ends_need_it():
    root = strips(read(series=points([80, 81], date(2025, 12, 23), 300)), first=date(2025, 12, 23))
    assert words_of(by_class(root, "strip-dates")[0]) == "Tue 23 Dec 2025 Tue 22 Dec"
    root = strips(read(series=points([80, 81])), today=date(2027, 3, 1))
    assert words_of(by_class(root, "strip-dates")[0]) == "Wed 30 Sep 2026 Tue 22 Dec 2026"


def test_a_range_of_one_day_puts_its_point_in_the_middle():
    [svg] = lines(strips(read(series=points([80])), first=FIRST, last=FIRST))
    assert dots(svg)[0][0][0] == charts.STRIP_W / 2


@pytest.mark.parametrize("count", [2, 30, 31, 60, 61, 400])
def test_every_mark_is_in_the_line_whatever_their_number(count):
    values = [80 + n % 7 for n in range(count)]
    [svg] = lines(strips(read(series=points(values)), last=FIRST + timedelta(days=count - 1)))
    [run] = paths(svg, "strip-run")
    drawn = xy(run.get("d"))
    assert len(drawn) == count and drawn == sorted(drawn, key=lambda p: p[0])
    assert all(0 < x < charts.STRIP_W and 0 < y < charts.STRIP_H for x, y in drawn)
    assert len(dots(svg)) == (count if count <= pieces.MARKS else 1)
    latest = [el for el in paths(svg, "strip-dot") if "is-latest" in el.get("class").split()]
    assert len(latest) == 1 and xy(latest[0].get("d"))[0] == drawn[-1]
    assert svg.find(f"{SVG}desc").text.startswith(f"{count} figures")


def test_a_gap_is_left_open():
    values = [80, 81, None, None, 82, 83, 84, None, 85]
    [svg] = lines(strips(read(series=points(values, step=7))))
    runs = [xy(el.get("d")) for el in paths(svg, "strip-run")]
    assert [len(r) for r in runs] == [2, 3]  # and the last, on its own, is its dot
    assert len(dots(svg)) == 6
    assert all(a[-1][0] < b[0][0] for a, b in itertools.pairwise(runs))
    assert "2 gaps with no figure." in svg.find(f"{SVG}desc").text


def test_a_lone_mark_between_gaps_is_a_dot_past_60_marks_too():
    values = [80] * 40 + [None, 90, None] + [80] * 40
    [svg] = lines(strips(read(series=points(values)), last=FIRST + timedelta(days=90)))
    assert [w for _, w in dots(svg)] == ["Tue 10 Nov: 90 kg", "Mon 21 Dec: 80 kg"]


@pytest.mark.parametrize("values, written", [([84, 84, 84], None), ([84.01, 84.04, 84.02], "84 cm")])
def test_a_value_that_does_not_change_as_shown_is_flat(values, written):
    pts = [(d, v, written or w) for d, v, w in points(values, step=30, unit=" cm")]
    root = strips(read("waist", pts))
    [svg] = lines(root)
    assert {y for _, y in xy(paths(svg, "strip-run")[0].get("d"))} == {charts.STRIP_H / 2}
    assert [words_of(t) for t in by_class(root, "strip-keys")[0].iter(f"{SVG}text")] == ["84 cm"]
    assert "Always 84 cm." in svg.find(f"{SVG}desc").text


def test_two_strips_of_which_one_holds_one_point():
    root = strips(read(series=points([80, 79, 81], step=9)), read("sleep", points([7], unit=" h")))
    many, one = lines(root)
    assert paths(many, "strip-run") and not paths(one, "strip-run") and len(dots(one)) == 1


@pytest.mark.parametrize("low, high", [(0.5, 200_000), (0.5, 1), (0, 0.5)])
def test_the_highest_and_lowest_are_written_at_their_own_height(low, high):
    root = strips(read(series=points([low, high, (low + high) / 2], step=9)))
    [keys], [svg] = by_class(root, "strip-keys"), lines(root)
    said = {words_of(t): float(t.get("y")) for t in keys.iter(f"{SVG}text")}
    assert set(said) == {f"{high:,} kg", f"{low:,} kg"}
    assert said[f"{high:,} kg"] < said[f"{low:,} kg"]
    ys = [y for _, y in xy(paths(svg, "strip-run")[0].get("d"))]
    assert min(ys) == ys[1] and max(ys) == ys[0] and min(ys) < ys[2] < max(ys)


def test_a_figure_with_no_words_of_its_own_is_written_as_a_number():
    [svg] = lines(strips(read(series=((FIRST, Decimal("1234.50")), (LAST, 1300)))))
    assert [w for _, w in dots(svg)] == ["Wed 30 Sep: 1,234.5", "Tue 22 Dec: 1,300"]


def test_what_is_outside_the_dates_is_not_drawn():
    pts = points([10, 80, 81, 999], date(2026, 9, 1), 40)
    [svg] = lines(root := strips(read(series=pts)))
    assert [w.split(": ")[1] for _, w in dots(svg)] == ["80 kg", "81 kg"] and "999" not in words_of(root)


def test_a_goals_plan_is_a_dashed_line_on_the_strip_of_its_lift():
    lift = read("lift:bench-press", points([88, 90, 92], step=30), said="Bench Press")
    goal = read("goal:7", ((date(2026, 9, 10), 80, "80 kg"), (date(2027, 1, 31), 120, "120 kg")), said="Bench Press",
                of="lift:bench-press", label="plan", says=("28 kg to go.",))
    root = strips(lift, goal)
    [svg] = lines(root)
    [plan], [run] = paths(svg, "strip-plan"), paths(svg, "strip-run")
    ends = xy(plan.get("d"))
    assert len(xy(run.get("d"))) == 3 and len(dots(svg)) == 3  # the plan has no dots: nothing was logged on it
    # Cut at the page's dates on its own slope, and inside the strip.
    assert ends[0][0] == charts.STRIP_IN and ends[1][0] == charts.STRIP_W - charts.STRIP_IN
    assert all(0 < y < charts.STRIP_H for _, y in ends) and ends[0][1] > ends[1][1]
    assert words_of(by_class(root, "strip-key")[0]) == "Plan" and "120 kg" in svg.find(f"{SVG}desc").text


def test_a_plan_wholly_outside_the_dates_is_not_drawn():
    old = read("goal:7", points([80, 90], date(2025, 1, 1), 30), label="plan", said="Bench Press")
    assert str(charts.strips_svg((old,), FIRST, LAST)) == ""


def test_each_grade_has_a_row_of_its_own_and_its_name():
    piece, which = pieces.piece_of("climbs")
    climbs = Read(piece, which, ("40 climbs.",), tuple((g, points([n, n + 2], step=7, unit=" climbs")) for n, g in
                                                       enumerate(("6a", "6a+", "V 4"), 1)), None, None, "ready", "Climbs")
    root = strips(climbs)
    assert len(lines(root)) == 3 and len({el.get("id") for el in lines(root)}) == 3
    assert [words_of(el) for el in by_class(root, "strip-name")] == ["6a 3 climbs", "6a+ 4 climbs", "V 4 5 climbs"]


def test_a_strip_says_its_sentence_above_it_and_its_name_when_it_has_none(draw):
    pts = points([80, 81])
    root = draw("strips", drawing(read(series=pts, says=("Weight 81 kg.", "Up 1 kg.")), read("waist", pts),
                                  says=("In these 12 weeks.",)), FIRST, LAST)
    order = [(el.get("class"), words_of(el)) for el in root.iter("p")]
    assert order == [(None, "In these 12 weeks."), ("strip-says", "Weight 81 kg."), ("strip-says", "Up 1 kg."),
                     ("strip-name", "Waist 81 kg"), ("strip-dates", "Wed 30 Sep Tue 22 Dec")]


def test_ids_do_not_depend_on_the_order():
    a, b = read(series=points([1, 2])), read("lift:own:41", points([1, 2]), said="Sandbag <Walk>")
    ids = lambda root: {el.get("id") for el in lines(root)}  # noqa: E731
    assert ids(strips(a, b)) == ids(strips(b, a)) == {"strip-weight", "strip-lift-own-41"}


def test_ten_strips_and_a_name_of_64_characters_with_markup_in_it():
    name = ('<b>"&\'' + "Sandbag" * 10)[:64]
    names = ["weight", "waist", "hips", "chest", "arm", "thigh", "sleep", "steps", "water", "lift:own:41"]
    root = strips(*(read(n, points([1, 2]), said=name) for n in names))
    assert len(lines(root)) == 10 and all(words_of(el).startswith(name) for el in by_class(root, "strip-name"))


# ================================================================ the body, front and back

def groups(**sets):
    return tuple({"key": k.replace("_", " "), "value": v, "unit": "sets", "words": f"{v:g} set" + "s" * (v != 1)}
                 for k, v in sets.items())


EVERY = {m.replace(" ", "_"): n / 2 for n, m in enumerate(exercises.MUSCLE_NAMES, 1)}


def figure(draw, made, **more):
    return draw("figure", drawing(read("muscles", groups=made, said="Muscles"), picture="figure"), HREFS, **more)


def zones(root) -> dict[str, list]:
    out = {}
    for el in by_class(root, "muscle"):
        out.setdefault(el.find(f"{SVG}title").text.partition(":")[0].lower(), []).append(el)
    return out


@pytest.mark.parametrize("sets", [EVERY, {"chest": 96}, {}, {"chest": 0}], ids=["all 17", "one", "none", "a nought"])
def test_every_muscle_is_in_the_figure_with_its_words_and_its_areas_link(draw, sets):
    root = figure(draw, groups(**sets) or ({"key": "chest", "value": None},))
    found = zones(root)
    assert set(found) == set(exercises.MUSCLE_NAMES) and len(found) == 17
    area_of = {m: a for a, muscles in exercises.AREAS.items() for m in muscles}
    for muscle, shapes in found.items():
        held = sets.get(muscle.replace(" ", "_"))
        for el in shapes:
            assert el.get("href") == HREFS[area_of[muscle]] and list(el.iter(f"{SVG}path"))
            assert ("shade-0" in el.get("class").split()) == (not held)
            assert words_of(el).endswith(f": {held:g} set" + "s" * (held != 1) if held else ": none")
    desc = next(root.iter(f"{SVG}desc")).text
    assert all(m in desc.lower() for m in exercises.MUSCLE_NAMES)


def test_no_part_of_the_body_is_cut_off_at_the_edge(draw):
    [svg] = by_class(figure(draw, groups(**EVERY)), "body-figure")
    assert svg.get("viewBox") == f"{FIGURE_X} 0 {FIGURE_W} {FIGURE_H}"
    for half in svg.findall(f"{SVG}g"):
        aside = float((re.search(r"translate\((\d+)", half.get("transform") or "") or [0, 0])[1])
        for path in half.iter(f"{SVG}path"):
            numbers = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", path.get("d"))]
            assert min(numbers[::2]) + aside > FIGURE_X and max(numbers[::2]) + aside < FIGURE_X + FIGURE_W
            assert min(numbers[1::2]) > 0 and max(numbers[1::2]) < FIGURE_H


def ranges(root):
    return [words_of(li) for li in by_class(root, "shades")[0]]


def test_the_ranges_are_printed_as_the_contract_has_them(draw):
    root = figure(draw, groups(chest=96, triceps=48.5, lats=32, traps=32.5, biceps=64, glutes=64.5, neck=0.5))
    assert ranges(root) == ["none", "0.5 to 32 sets", "32.5 to 64 sets", "64.5 to 96 sets"]
    shade = {m: re.search(r"shade-(\d)", els[0].get("class")).group(1) for m, els in zones(root).items()}
    assert [shade[m] for m in ("calves", "neck", "lats", "traps", "triceps", "biceps", "glutes", "chest")] == \
        ["0", "1", "1", "2", "2", "2", "3", "3"]


@pytest.mark.parametrize("sets, said", [
    ({"chest": 0.5}, ["none", "0.5 sets"]), ({"chest": 1}, ["none", "0.5 sets", "1 set"]),
    ({"chest": 10, "neck": 1}, ["none", "0.5 to 3 sets", "3.5 to 6.5 sets", "7 to 10 sets"]), ({}, ["none"])])
def test_a_step_no_figure_can_fall_in_is_not_printed(draw, sets, said):
    assert ranges(figure(draw, groups(**sets) or ({"key": "neck", "value": 0},))) == said


def test_the_ranges_hold_every_figure_once_whatever_its_size():
    """Each muscle's shade is the one printed range its figure is in, for sets and for kilograms."""
    picks = random.Random(13)
    for _ in range(300):
        size, step = picks.choice([(20, 0.5), (400, 0.5), (200_000, 0.1), (3, 0.01), (200_000, 1)])
        made = {m: round(picks.randint(0, round(size / step)) * step, 2) for m in exercises.MUSCLE_NAMES}
        body = charts.body_figure([{"key": m, "value": v, "unit": "kg"} for m, v in made.items()], "Muscles")
        limits = {}
        for shade, text in body["ranges"][1:]:
            ends = [float(n.replace(",", "")) for n in re.findall(r"[\d,.]+", text)]
            limits[shade] = (ends[0], ends[-1])
        for muscle, v in made.items():
            inside = [s for s, (lo, hi) in limits.items() if lo <= v <= hi]
            assert inside == ([body["muscles"][muscle]["shade"]] if v else []), (muscle, v, limits)


def test_the_area_the_page_is_about_is_outlined_and_the_rest_is_as_before(draw):
    plain, picked = (figure(draw, groups(**EVERY), **more) for more in ({}, {"area": "thighs"}))
    lit = {m for m, els in zones(picked).items() if all("is-picked" in el.get("class").split() for el in els)}
    assert lit == set(exercises.AREAS["thighs"]) and not by_class(plain, "is-picked")
    assert ranges(plain) == ranges(picked)
    assert {m: els[0].get("class").split()[1] for m, els in zones(plain).items()} == \
        {m: els[0].get("class").split()[1] for m, els in zones(picked).items()}


def test_the_figures_shapes_are_not_stops_for_the_keyboard_and_the_list_under_it_is(draw, css):
    root = figure(draw, groups(**EVERY))
    assert all(el.get("tabindex") == "-1" for el in by_class(root, "muscle"))
    rows = draw("areas", [("area-chest", "Chest", HREFS["chest"], ("96 sets.", "102 cm."))])
    [link] = rows.iter("a")
    assert link.get("href") == HREFS["chest"] and words_of(link) == "Chest" and words_of(rows) == "Chest 96 sets. 102 cm."
    assert _px(css.value(".view :is(h2, h3, .strip-says, .strip-name, .areas) a", "min-height")) >= 44


# ================================================================ bars

def bars(*made, **more):
    return parsed(str(charts.bars_svg(made, **more)))


def lengths(root):
    return [float(re.fullmatch(r"M0 [\d.]+H([\d.]+)", p.get("d")).group(1)) if (p := el.find(f"{SVG}path")) is not None
            else 0 for el in by_class(root, "bar-line")]


def test_two_sides_with_their_days():
    root = bars({"key": "upper", "said": "7 hours or more", "average": 83.5, "words": "83.5 kg", "days": 14, "total": None},
                {"key": "lower", "said": "Less", "average": 82, "words": "82 kg", "days": 1, "total": None}, title="Bench")
    assert [words_of(li) for li in root.iter("li")] == ["7 hours or more 83.5 kg 14 days 7 hours or more: 83.5 kg",
                                                       "Less 82 kg 1 day Less: 82 kg"]
    assert lengths(root) == [1000, pytest.approx(1000 * 82 / 83.5, abs=0.01)]


@pytest.mark.parametrize("count", [1, 2, 30])
def test_a_bar_for_each_group_from_nought(count):
    root = bars(*({"key": f"food {n}", "total": n, "unit": "kcal", "average": None} for n in range(count, 0, -1)))
    assert lengths(root) == [pytest.approx(1000 * n / count, abs=0.01) for n in range(count, 0, -1)]
    assert words_of(by_class(root, "bar-figure")[0]) == f"{count} kcal" and words_of(by_class(root, "bar-name")[0]) == \
        f"Food {count}"


def test_the_smallest_bar_is_still_seen_and_none_is_not_drawn():
    root = bars({"key": "a", "value": 200_000, "unit": "kg"}, {"key": "b", "value": 0.5, "unit": "kg"},
                {"key": "c", "value": 0, "unit": "kg"}, {"key": "d", "value": None})
    long, small, nought, none = lengths(root)
    assert long == 1000 and small >= 3 and nought == none == 0
    assert [words_of(el) for el in by_class(root, "bar-figure")] == ["200,000 kg", "0.5 kg", "0 kg", "none"]


def test_a_bars_name_of_64_characters_is_whole_and_escaped():
    name = ("<i>" + "Peanut&" * 12)[:64]
    assert words_of(by_class(bars({"said": name, "value": 1}), "bar-name")[0]) == name


# ================================================================ what all three keep to

SYMBOLS = {row[1] for table in (formatting._TABLE, *formatting._SHOWN_IN.values()) for row in table.values()} | {
    unit for unit, *_ in rules.MEASUREMENTS.values()} | {unit for table in rules.UNITS.values() for unit in table} | {
    f.unit for area in fields.AREAS.values() for f in area.fields if f.unit not in ("weight", "distance", "speed", "pace")
} | {"ms", "m/s"}  # the last two are kept nowhere yet: a symbol no table knows is left whole too
SYMBOLS -= {None, "steps", "reps"}  # words for a thing counted: COUNTS holds them


@pytest.mark.parametrize("unit", sorted(SYMBOLS))
def test_a_units_symbol_is_the_same_after_every_number(unit):
    space = "" if unit == "%" else " "
    assert [charts._with_unit(n, unit) for n in (0, 0.5, 1, 2)] == [f"{n}{space}{unit}" for n in ("0", "0.5", "1", "2")]


# Every word for a thing counted that a table of the app holds, with the word for one of it.
COUNTS = {**{many: one for one, many in (area.noun for area in fields.AREAS.values())},
          "steps": "step", "reps": "rep", "climbs": "climb", "workouts": "workout", "servings": "serving",
          "floors": "floor", "rounds": "round", "watts": "watt", "values": "value", "foods": "food", "lift sets": "lift set",
          "lift sessions": "lift session", "cardio entries": "cardio entry", "food entries": "food entry",
          "sets a week": "set a week", "new bests": "new best"}


@pytest.mark.parametrize("many, one", COUNTS.items())
def test_a_counted_things_word_is_for_one_at_one_alone(many, one):
    assert [charts._with_unit(n, many) for n in (0, 0.5, 1, 2)] == [f"0 {many}", f"0.5 {many}", f"1 {one}", f"2 {many}"]
    assert charts._with_unit(1.004, many) == f"1 {one}"  # it goes by the number as it is written


def test_no_count_the_app_keeps_is_without_its_word_for_one():
    """A new one in a table of the app is red here until charts.COUNTED has it."""
    kept = {f.name.replace("_", " ") for area in fields.AREAS.values() for f in area.fields
            if f.unit is None and (f.quantity in ("count", "reps", "steps", "servings") or f.name.endswith("s") and (
                f.quantity == "count_avg"))} - {"set number", "times logged"}
    kept |= {p.name for p in pieces.PIECES if p.along == "time" and p.daily == "happens"}
    kept |= {unit for unit, *_ in rules.MEASUREMENTS.values() if unit in rules.MEASUREMENTS}  # steps are their own unit
    kept |= {m for m in exercises.MEASURES if m.endswith("s")}
    assert {"sets", "sessions", "reps", "steps", "climbs", "workouts", "weigh ins"} <= kept
    for many in kept - {"weigh ins"} | {"weigh-ins"}:
        assert charts._with_unit(1, many) != f"1 {many}", many


def test_a_unit_is_written_by_one_rule_in_a_bar_on_the_body_and_in_the_ranges():
    root = bars({"key": "plank", "value": 1, "unit": "s"}, {"key": "bench", "value": 1, "unit": "entries"})
    assert [words_of(el) for el in by_class(root, "bar-figure")] == ["1 s", "1 entry"]
    for unit, one in (("s", "1 s"), ("sets", "1 set")):
        body = charts.body_figure([{"key": "chest", "value": 1, "unit": unit}], "Muscles")
        assert body["muscles"]["chest"]["said"] == f"Chest: {one}" and body["ranges"][-1][1].endswith(one)


def test_every_drawing_has_a_title_and_its_sentence(draw):
    line = draw("strips", drawing(read(series=points([80, 81]), says=("Weight 81 kg.",)), read("waist", points([1, 2]))),
                FIRST, LAST)
    body = figure(draw, groups(**EVERY))
    for svg in [*lines(line), *by_class(body, "body-figure")]:
        title, desc = svg.find(f"{SVG}title"), svg.find(f"{SVG}desc")
        assert title.text.strip() and desc.text.strip().endswith(".") and svg.get("role") == "img"
        assert svg.get("aria-labelledby").split() == [title.get("id"), desc.get("id")]
    assert [svg.find(f"{SVG}title").text for svg in lines(line)] == ["Weight, 30 Sep to 22 Dec", "Waist, 30 Sep to 22 Dec"]
    drawn = draw("bars", drawing(read("food~weekday", groups=({"key": "monday", "value": 2100, "unit": "kcal"},),
                                      says=("Most on Mondays.",), said="Food by weekday"), picture="bars"))
    [rows] = drawn.iter("ul")
    assert rows.get("aria-label") == "Food by weekday" and "Most on Mondays." in words_of(drawn)
    assert next(drawn.iter(f"{SVG}title")).text == "Monday: 2,100 kcal"
    assert parsed(str(charts.bars_svg([{"key": "a", "value": 1}]))).find("ul").get("aria-label")


def everything(draw):
    pts = points([80, None, 81.5, 82, 200_000], step=9)
    return (draw("strips", drawing(read(series=pts), read("goal:7", pts, label="plan", said="Bench"),
                                   read("waist", points([84.5], unit=" cm"), says=("Waist 84.5 cm on 2 Oct.",))), FIRST, LAST),
            figure(draw, groups(**EVERY), area="arms"), draw("areas", [("area-neck", "Neck", "/x", ("6 sets.",))]),
            draw("bars", drawing(read("food~weekday", groups=({"key": "monday", "value": 2100, "unit": "kcal", "days": 3},),
                                      said="Food by weekday"), picture="bars")))


def test_no_inline_style_or_script_no_reference_outside_and_ids_once(draw):
    for root in everything(draw):
        held = [el.get("id") for el in root.iter() if el.get("id")]
        assert len(held) == len(set(held))
        for el in root.iter():
            assert el.tag.split("}")[-1] not in ("style", "script", "section", "article", "fieldset", "h1", "h2")
            assert not [k for k in el.attrib if k == "style" or k.startswith("on")]
            assert not {"card", "chart-card", "tile", "panel"} & set((el.get("class") or "").split())


def test_a_number_and_its_unit_never_part(draw):
    for root in everything(draw):
        for el in root.iter():
            if el.tag.startswith(SVG):
                continue  # a title or a key's own line of text
            for text in (el.text, *(child.tail for child in el)):
                assert not re.search(r"\d (kg|cm|sets?|kcal|days?|Oct|Sep|Dec)\b", text or ""), text
    assert charts.together("12 st 4 lb of help on 2 Oct") == "12\u00a0st 4\u00a0lb of help on 2\u00a0Oct"


def test_a_key_too_wide_for_its_place_goes_on_two_lines_and_keeps_its_units():
    root = strips(read(series=((FIRST, 32, "32 kg a hand over 40 m"), (LAST, 36, "36 kg a hand over 40 m"))))
    [keys] = by_class(root, "strip-keys")
    texts = ["".join(t.itertext()) for t in keys.iter(f"{SVG}text")]
    assert len(texts) == 4 and float(keys.get("width")) <= charts.KEY_MAX + 2 * charts.GAP
    assert not [t for t in texts if re.search(r"\d$", t)]
    ys = sorted(float(t.get("y")) for t in keys.iter(f"{SVG}text"))
    assert all(b - a >= 12 for a, b in itertools.pairwise(ys)) and ys[-1] <= charts.STRIP_H


def test_what_the_drawings_say_keeps_the_text_rules(draw):
    for root in everything(draw):
        for el in root.iter():
            text = " ".join((el.text or "").split())
            if text:
                assert not tr.check(text, tr.PAGE), text


# ---------------------------------------------------------------- the stylesheet's part

def test_nothing_is_wider_than_280_px_at_320(css):
    """A strip and a bar are drawn at the width they are given: the drawing's own columns hold its keys and its plot, and
    no width is set. The figure is held to its column, and its two halves fit it."""
    assert css.value(".strips", "grid-template-columns") == "max-content minmax(0, 1fr)"
    assert css.value(".strip-line", "width") == css.value(".bar-line", "width") == "100%"
    widest = strips(read(series=points([200_000, 100_000], unit=" steps")))
    assert float(by_class(widest, "strip-keys")[0].get("width")) <= 280 - 160  # the plot keeps more than half
    assert css.value(".body-figure", "width") == "100%" and px(css.value(".body-figure", "max-width")) == 416
    assert css.value(".view", "overflow-wrap") == "anywhere"  # the page a link opens, and all that stands on it


def test_a_dot_at_the_end_of_a_narrow_strip_is_whole(css):
    """The dot's size is px on screen and the room at the end of a strip is a share of its width."""
    assert css.value(".strip-line", "overflow") == "visible"
    column = 280 - charts.KEY_MAX - charts.GAP
    over = float(css.value(".strip-dot.is-latest", "stroke-width")) / 2 - charts.STRIP_IN / 1000 * column
    assert over < 20  # and what passes the edge stays inside the page's own 20 px


def mixed(one: str, share: float, other: str) -> str:
    """color-mix(in oklab, one share, other), as a browser works it out (CSS Color 4, section 9.2, its 2 matrices)."""
    def lab(colour):
        r, g, b = (c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in (int(colour[n:n + 2], 16) / 255 for n in (1, 3, 5)))
        long, mid, short = ((x * r + y * g + z * b) ** (1 / 3) for x, y, z in (
            (.4122214708, .5363325363, .0514459929), (.2119034982, .6806995451, .1073969566), (.0883024619, .2817188376, .6299787005)))
        return (.2104542553 * long + .793617785 * mid - .0040720468 * short, 1.9779984951 * long - 2.428592205 * mid + .4505937099 * short,
                .0259040371 * long + .7827717662 * mid - .808675766 * short)
    light, a, b = (share * x + (1 - share) * y for x, y in zip(lab(one), lab(other)))
    long, mid, short = (light + .3963377774 * a + .2158037573 * b) ** 3, (light - .1055613458 * a - .0638541728 * b) ** 3, \
        (light - .0894841775 * a - 1.291485548 * b) ** 3
    out = (4.0767416621 * long - 3.3077115913 * mid + .2309699292 * short, -1.2684380046 * long + 2.6097574011 * mid - .3413193965 * short,
           -.0041960863 * long - .7034186147 * mid + 1.707614701 * short)
    return "#" + "".join(f"{round(255 * min(1, max(0, 12.92 * c if c <= .0031308 else 1.055 * c ** (1 / 2.4) - .055))):02x}" for c in out)


def test_the_four_shades_can_be_told_apart_by_lightness_alone(css):
    assert [css.value(f".shade-{n}", "fill") for n in range(4)] == [
        "var(--track)", "color-mix(in oklab, var(--lifts) 42%, var(--track))", "var(--lifts)", "var(--mine)"]
    none, some, most = (TOKENS[name] for name in ("--track", "--lifts", "--mine"))
    steps = [ratio(a, b) for a, b in itertools.pairwise([none, mixed(some, .42, none), some, most])]
    assert all(s >= 1.45 for s in steps), steps
    assert css.value(".body-figure :is(.outline, .detail)", "fill") == "var(--page)" and ratio(most, TOKENS["--page"]) >= 3


def test_no_drawing_has_a_box_a_shade_or_a_shadow_of_its_own(css):
    mine = re.compile(r"\.(strip|bar-|body-figure|shade|muscle|figure-)(?!.*::after$)")  # a chevron after a link is no box
    for rule in css.rules:
        if any(mine.search(s) and "." in s for s in rule.selectors):
            assert not [p for p, _, _ in rule.decls if p.startswith(("background", "border", "box-shadow", "outline"))], \
                rule.selector
