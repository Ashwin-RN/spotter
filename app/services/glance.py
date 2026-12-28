"""What the 4 signed-in pages print that no read an assistant makes gives: the figures that sum up a list the page draws, so a
page adds nothing up itself. Each takes what another service already read. None opens the database, and none is in an answer.

meals(food) -> [Meal]          one for each meal of a day that holds an entry, with its kcal and its grams
lifts_done(sets) -> [Done]     a session's sets by lift, in the order each lift first came, with the heaviest weight of them
verdict(goal, units) -> str    a goal's one verdict: Reached, Ahead, On track, what is left of it, or why there is none
on_track(goals, limits)        (how many open goals are reached, on track or kept, how many there are)
to_go(now, target)             what is left of a week's target, and never under 0
moved(points, today, units)    how far the weight went over the days drawn, in words
rate(per_week, units)          body weight's pace in words"""
from collections.abc import Iterable, Mapping
from typing import NamedTuple

from app import formatting, rules
from app.services import goals as goal_rules

GOING_WELL = ("on track", "reached")  # goal_numbers' statuses that count as on track


class Meal(NamedTuple):
    """grams: {protein_g, carbs_g, fat_g}, each the sum of the entries that hold one, or None where none does."""
    name: str
    kcal: int
    grams: dict[str, float | None]
    entries: list[dict]


class Done(NamedTuple):
    """heaviest: the most weight of its sets, None where none has any. even: whether every set has that weight."""
    exercise: str
    sets: list[dict]
    heaviest: float | None
    even: bool


def meals(food: Mapping | None) -> list[Meal]:
    held = (food or {}).get("meals") or {}
    out = []
    for name in rules.MEALS:
        if entries := held.get(name):
            grams = {macro: [e[macro] for e in entries if e.get(macro) is not None] for macro in rules.MACROS}
            out.append(Meal(name, sum(int(e["kcal"]) for e in entries),
                            {macro: sum(found) if found else None for macro, found in grams.items()}, entries))
    return out


def lifts_done(sets: Iterable[Mapping]) -> list[Done]:
    by_lift: dict[str, list] = {}
    for one in sets:
        by_lift.setdefault(one["exercise"], []).append(one)
    out = []
    for exercise, held in by_lift.items():
        weights = [one.get("weight_kg") or 0 for one in held]
        out.append(Done(exercise, held, max(weights) or None, len(set(weights)) == 1))
    return out


def verdict(goal: Mapping, units=None) -> str:
    """A goal that is neither reached nor on track says how far there is to go, which is a fact, and no judgment."""
    status = goal["status"]
    if status == "reached":
        return "Reached"
    if goal.get("latest") is None:
        return "Nothing logged yet"
    if status == "on track":
        return "Ahead" if goal.get("vs_plan") == "ahead" else "On track"
    if status == "not enough data":
        return "Too early to say"
    if goal.get("latest_grade") is not None:  # a grade is a place in an order: there is no amount between two
        return "Not there yet"
    quantity, left = goal_rules.goal_quantity(goal["kind"], goal["unit"]), abs(goal["target_value"] - goal["latest"])
    return f"{goal_rules.figure(left, quantity, formatting.is_zero(left, quantity, units=units), units)} to go"


def on_track(goals: Iterable[Mapping], limits: Iterable[Mapping] = ()) -> tuple[int, int]:
    """A goal with no date is on no line, so it is not counted until it is reached."""
    going = [*(goal["status"] in GOING_WELL for goal in goals if goal["status"] != goal_rules.NO_DATE), *(limit["kept"] is True for limit in limits)]
    return sum(going), len(going)


def to_go(now: float, target: float) -> float:
    return max(target - now, 0)


def moved(points: Iterable[Mapping], today, units=None) -> str | None:
    """How far body weight went from its first day to its last, between the two weigh-ins as they are printed: "Down
    0.7 kg since Tue 1 Dec". points: [{date, kg}] in order. None under 2 days."""
    held = list(points)
    if len(held) < 2:
        return None
    first, last = (formatting.shown_number(p["kg"], "weigh_in", units=units) for p in (held[0], held[-1]))
    since = f"since {formatting.day(held[0]['date'], today)}"
    if first == last:
        return f"The same as {formatting.day(held[0]['date'], today)}"
    apart = formatting.show(abs(last - first), "weigh_in", unit=False)  # both are in the person's unit already
    return f"{'Down' if last < first else 'Up'} {apart}\u00a0{formatting.unit_word('weight', units)} {since}"


def rate(per_week: float, units=None) -> str:
    """Body weight's pace in words: "Down 0.24 kg a week"."""
    if formatting.is_zero(per_week, "weight_rate", units=units):
        return "Level"
    number = formatting.show(abs(per_week), "weight_rate", units=units).lstrip("+")
    return f"{'Down' if per_week < 0 else 'Up'} {number}\u00a0{formatting.unit_word('weight', units)} a week"
