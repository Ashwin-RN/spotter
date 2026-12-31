"""What a picture is drawn from: the figures, the stretches and the heights, and no picture. Pure functions, asked by the pages'
charts (app/charts.py) and by the card in a chat (app/services/question_card.py), so that both draw one thing one way.

A line over time is made by one function, _line, for every drawing: it breaks where the record does, and its height holds at
least LEAST_CHANGES of the least change that matters, so a small wobble looks small.
"""

import json
import math
from datetime import date
from fractions import Fraction
from pathlib import Path

from app import chance, day_rules, exercises, formatting, pieces
from app.services import fields

# What a figure counts, many to one. A unit is one of two things. A thing counted has a word for one of it: get_data's
# areas name theirs, and the rest are here. Any other unit is a symbol (kg, s, ms, bpm, m/s): it is the same after every
# number. A new counted thing goes here; until it does, it is written as it was handed over, and no symbol is ever cut.
COUNTED = {many.split(" ")[-1]: one.split(" ")[-1] for one, many in (area.noun for area in fields.AREAS.values())} | {
    **formatting.ONE_OF, "climbs": "climb", "workouts": "workout", "lifts": "lift", "exercises": "exercise",
    "bests": "best", "goals": "goal", "servings": "serving", "values": "value", "times": "time", "floors": "floor",
    "rounds": "round", "attempts": "attempt", "watts": "watt", "minutes": "minute", "hours": "hour", "weeks": "week"}


def _figure(shown: str, unit: str | None) -> str:
    """A number as it is shown, and its unit: "0.5 sets", "1 set", "1 entry", "1 set a week", "1 s", "41%". The one place
    here that joins the two when formatting.show has not. It goes by the number as written, so 1.004 is "1 set"."""
    if not unit:
        return shown
    if unit == "%":
        return f"{shown}%"
    return f"{shown} {formatting.counted(shown, unit, COUNTED)}"


def _date(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


LEAST_CHANGES = 4  # a line's height holds this many of its thing's least changes that matter


def _covers(low, high, small) -> tuple:
    """The two ends of a scale that holds at least LEAST_CHANGES of the least change that matters, with the figures in its
    middle, so that a small wobble is never drawn as a large one."""
    short = LEAST_CHANGES * float(small or 0) - float(high - low)
    return (float(low) - short / 2, float(high) + short / 2) if short > 0 else (low, high)


def _line(points, small=None, beside=(), breaks=()) -> tuple[list[list], tuple]:
    """What every line over time is drawn by: the stretches between its gaps, and the two ends of its height (_covers).
    points: (day, figure, ...) in order, a figure of None a gap. beside: the figures drawn with it, a goal's or a plan's.
    breaks: the last day before each break in its record, as the services hand them on (day_rules.breaks): the days drawn
    here cannot say it, since they may be a few of the record's."""
    runs: list[list] = [[]]
    for p in points:
        if p[1] is None:
            runs.append([])
        else:
            runs[-1].append(p)
    figures = [p[1] for run in runs for p in run] + list(beside)
    ends = [_date(day) for day in breaks]
    return [part for run in runs for part in day_rules.parted(run, ends)], _covers(min(figures), max(figures), small)


def _usual(points: list) -> Fraction:
    """The usual figure of a line, which a least change that matters may be a part of (chance.small)."""
    held = [Fraction(p[1]) for p in points if p[1] is not None]
    return sum(held) / len(held)


def _plain(number) -> str:
    """A number alone, to 2 decimals at most."""
    return formatting.show(float(number) if isinstance(number, Fraction) else number, "goal_target")


def _with_unit(number, unit: str | None) -> str:
    """A number that came with no words of its own, and its unit."""
    return _figure(_plain(number), unit)


def _first_up(text: str) -> str:
    return text[:1].upper() + text[1:]


def _strip_points(points, first: date, last: date) -> list[tuple[date, float | None, str]]:
    """A line's marks inside the dates, oldest first, each with its words, or with why it has no figure."""
    out = []
    for day, number, *more in points:
        if first <= _date(day) <= last:
            words = str(more[0]) if more and more[0] else pieces.NO_FIGURE if number is None else _plain(number)
            out.append((_date(day), None if number is None else float(number), words))
    return sorted(out, key=lambda p: p[0])


def _strip_plan(points, first: date, last: date) -> list[tuple[date, float, str]]:
    """A plan's points with the part outside the dates cut off on its own slope. An end that was cut has no words."""
    pts = sorted(((_date(d), float(v), str(more[0]) if more and more[0] else _plain(v))
                  for d, v, *more in points if v is not None), key=lambda p: p[0])
    out = [p for p in pts if first <= p[0] <= last]
    for (d1, v1, _), (d2, v2, _) in zip(pts, pts[1:]):
        for edge in (first, last):
            if d1 < edge < d2:
                out.append((edge, v1 + (v2 - v1) * (edge - d1).days / (d2 - d1).days, ""))
    return sorted(out, key=lambda p: p[0])


def _small(read, points: list):
    """The least change of a line that matters, in the unit it is drawn in."""
    if read.small is not None or all(p[1] is None for p in points):
        return read.small
    return chance.small(pieces.read_name(read), _usual(points), read.figure)


def _strip_rows(reads: list, first: date, last: date) -> list[dict]:
    """What one strip_of draws: a row for the thing's own line, with a goal's plan on it, and one for each other line,
    such as a grade of climb. A row with no figure in the dates is not there."""
    rows: dict[str, dict] = {}
    for read in reads:
        for label, points in read.series or ():
            plan = bool(label) and read.piece.about == "goal"
            row = rows.setdefault("" if plan else label, {"points": [], "plans": [], "whole": [], "keys": [], "small": None})
            if not plan:
                held = _strip_points(points, first, last)
                row["small"] = _small(read, held) if row["small"] is None else row["small"]
                row["points"] = sorted([*row["points"], *held], key=lambda p: (p[0], p[1] is not None))
            elif len(cut := _strip_plan(points, first, last)) > 1:
                row["plans"].append(cut)
                row["whole"].append(_strip_plan(points, date.min, date.max))
                row["keys"].append(label)
    return [{"label": label, **row} for label, row in rows.items()
            if row["plans"] or any(p[1] is not None for p in row["points"])]


def _group(item) -> tuple[str, Fraction | None, str]:
    """A group's name, its number and its words."""
    name = str(item.get("said") or _first_up(str(item.get("key") or "")))
    number = next((item[k] for k in ("value", "average", "total") if item.get(k) is not None), None)
    if number is None:
        return name, None, str(item.get("words") or "none")
    number = Fraction(str(number))
    return name, number, str(item.get("words") or _with_unit(number, item.get("unit")))


AREA_OF = {muscle: area for area, muscles in exercises.AREAS.items() for muscle in muscles}
# The body's shapes, front and back: the 1 place they are, for the page and for the cards in a chat. What the file holds and what a
# change of it must keep: docs/pages.md, "The body".
BODY = json.loads((Path(__file__).parent / "body.json").read_text(encoding="utf-8"))["views"]
SHADES = 3  # the steps above none
FIGURE_STEPS = (Fraction(1, 2), Fraction(1, 10), Fraction(1, 100))  # the least one figure can be over another


def _shades(numbers: list[Fraction], unit: str | None) -> tuple[list[tuple[int, str]], Fraction]:
    """The steps that a figure can fall in, each with its range in words, and the most there is. A step is a third of the
    most. Its range starts one least step of these figures past the one before: 0.5 for sets, which are counted in
    halves."""
    most = max(numbers, default=Fraction(0))
    if most <= 0:
        return [], most
    least = next((s for s in FIGURE_STEPS if all((n / s).denominator == 1 for n in numbers)), FIGURE_STEPS[-1])
    out, at = [], Fraction(0)
    for shade in range(1, SHADES + 1):
        low, high = at + least, math.floor(most * shade / SHADES / least) * least
        if low <= high:
            out.append((shade, ("" if low == high else f"{_plain(low)} to ") + _with_unit(high, unit)))
        at = max(at, high)
    return out, most


def body_figure(groups, title: str) -> dict:
    """What _figure.html draws the body with: {title, desc, muscles: {each of the 17: {said, area, shade}}, ranges:
    [(shade, words)], views: BODY}. groups: one a muscle, by its key; one that is not there, or has no figure, has none. shade is 0 for
    none, then 1 to 3, a third of the most each, so it compares a person's muscles with each other alone."""
    held = {}
    unit = None
    for item in groups or ():
        if item.get("key") in AREA_OF:
            _, number, words = _group(item)
            unit = unit or item.get("unit")
            number = Fraction(math.floor((number or 0) * 100 + Fraction(1, 2)), 100)  # 2 decimals, as it is shown
            if number > 0:
                held[item["key"]] = (number, words)
    ranges, most = _shades([n for n, _ in held.values()], unit)
    muscles, none = {}, []
    for name in exercises.MUSCLE_NAMES:
        number, words = held.get(name, (0, "none"))
        muscles[name] = {"said": f"{_first_up(name)}: {words}", "area": AREA_OF[name],
                         "shade": math.ceil(number * SHADES / most) if number else 0}
        if not number:
            none.append(name)
    some = sorted((n for n in held), key=lambda n: -held[n][0])
    desc = "The body, front and back." + "".join(f" {muscles[n]['said']}." for n in some)
    if none:
        desc += f" None for {', '.join(none)}."
    return {"title": title, "desc": desc, "muscles": muscles, "ranges": [(0, "none"), *ranges], "views": BODY}
