"""What the 4 signed-in pages print that no read an assistant makes gives: the figures that sum up a list the page draws, so a
page adds nothing up itself. Each takes what another service already read. None opens the database, and none is in an answer.

meals(food) -> [Meal]          one for each meal of a day that holds an entry, with its kcal and its grams
lifts_done(sets) -> [Done]     a session's sets by lift, in the order each lift first came, with the heaviest weight of them
peaks(sessions) -> int         how many lifts of a day have a new best: one for each peak a person can count on the page
verdict(goal) -> str           a goal's one verdict: Reached, Ahead, On track or why there is none, and "" where left says it
left(goal, units)              how far a goal still is from its target, in words, or None
standing(goals, limits)        how all the open goals stand, in one line and what it leaves out, or None with none
to_go(now, target)             what is left of a week's target, and never under 0
moved(points, today, units)    how far the weight went over the days drawn, in words
rate(per_week, units)          body weight's pace in words"""
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import date
from typing import NamedTuple

from app import exercises, formatting, rules
from app.services import goals as goal_rules

EARLY = "too early to say"
REST = {"reached": ("is reached", "are reached"), EARLY: (f"is {EARLY}", f"are {EARLY}"), "with no date": ("has no date", "have no date"),
        "with more to go": ("has more to go", "have more to go")}  # what is said of one goal, and of more
GOING_WELL = ("on track", "reached")  # goal_numbers' statuses that count as on track


class Meal(NamedTuple):
    """grams: {protein_g, carbs_g, fat_g}, each the sum of the entries that hold one, or None where none does."""
    name: str
    kcal: int
    grams: dict[str, float | None]
    entries: list[dict]


class Done(NamedTuple):
    """heaviest: the most weight of its sets, None where none has any. even: whether every set has that weight. pair: whether a
    weight of it is one of two, as with dumbbells, so it is said with "each"."""
    exercise: str
    sets: list[dict]
    heaviest: float | None
    even: bool
    pair: bool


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
        weights, row = [one.get("weight_kg") or 0 for one in held], exercises.BY_NAME.get(exercise)
        out.append(Done(exercise, held, max(weights) or None, len(set(weights)) == 1, row is not None and row.load_type == "per_hand"))
    return out


def peaks(sessions: Iterable[Mapping]) -> int:
    """A lift with 2 kinds of best has one peak: its open row says both."""
    return sum(len({best["exercise"] for best in session.get("new_bests") or ()}) for session in sessions)


def verdict(goal: Mapping) -> str:
    """A goal that is neither reached nor on track has none: how far there is to go is a fact, and no judgment (left)."""
    status = goal["status"]
    if status == "reached":
        return "Reached"
    if goal.get("latest") is None:
        return "Nothing logged yet"
    if status == "on track":
        return "Ahead" if goal.get("vs_plan") == "ahead" else "On track"
    if status == "not enough data":
        return "Too early to say"
    return ""


def left(goal: Mapping, units=None) -> str | None:
    if goal["status"] == "reached" or goal.get("latest") is None:
        return None
    if goal.get("latest_grade") is not None:  # a grade is a place in an order: there is no amount between two
        return "Not there yet"
    quantity, apart = goal_rules.goal_quantity(goal["kind"], goal["unit"]), goal_rules.apart(goal["target_value"], goal["latest"])
    faster = " faster" if quantity == "goal_time" else ""  # a time is beaten: it is no way that is still to go
    return f"{goal_rules.figure(apart, quantity, formatting.is_zero(apart, quantity, units=units), units)}{faster} to go"


def by_day(g: Mapping, today: date) -> str:
    """' by 5 Mar', the day a goal is for on a card, with its year where it is a year away or more. "" for a goal with none."""
    if not g.get("target_date"):
        return ""
    until = date.fromisoformat(str(g["target_date"])[:10])
    return f" by {formatting.days(until, until, until if abs((until - today).days) < 365 else today)}"


class Standing(NamedTuple):
    """said: "2 of 3 on track". rest: what of them said does not speak of, "1 is too early to say. 2 have no date.", or ""."""
    said: str
    rest: str


def standing(goals: Iterable[Mapping], limits: Iterable[Mapping] = ()) -> Standing | None:
    """All the open goals in one line. It counts those that go well, and says "of" how many only where each can be judged: beside
    a goal that is too early to say, or that has no date to be on track for, "1 of 2" would read as one that goes badly."""
    held = Counter([*(_place(goal) for goal in goals), *({True: "on track", False: "with more to go"}.get(limit["kept"], EARLY) for limit in limits)])
    whole, well = sum(held.values()), held["on track"] + held["reached"]
    if not whole:
        return None

    def count(n) -> str:
        return formatting.show(n, "count")
    judged = well + held["with more to go"] == whole
    word = "on track" if held["on track"] else "reached"
    said = f"{count(well)}{f' of {count(whole)}' if judged else ''} {word}" if well else f"{count(whole)} goal{'' if whole == 1 else 's'}"
    left_out = [*(["reached"] if word == "on track" else []), *([] if judged else [EARLY, "with no date", "with more to go"])]
    return Standing(said, " ".join(f"{count(held[name])} {REST[name][held[name] > 1]}." for name in left_out if held[name]))


def _place(goal: Mapping) -> str:
    if goal["status"] in GOING_WELL:
        return goal["status"]
    if goal["status"] == goal_rules.NO_DATE:
        return "with no date"
    return EARLY if goal["status"] == "not enough data" or goal.get("latest") is None else "with more to go"


def to_go(now: float, target: float) -> float:
    return max(target - now, 0)


def moved(points: Iterable[Mapping], today, units=None) -> str | None:
    """How far body weight went from its first day to its last, between the two weigh-ins as they are printed: "Down
    0.7 kg since 1 Dec". points: [{date, kg}] in order. None under 2 days."""
    held = list(points)
    if len(held) < 2:
        return None
    first, last = (formatting.shown_number(p["kg"], "weigh_in", units=units) for p in (held[0], held[-1]))
    on = formatting.on_day(held[0]["date"], today)
    if first == last:
        return f"The same as on {on}"
    apart = formatting.show(abs(last - first), "weigh_in", unit=False)  # both are in the person's unit already
    return f"{'Down' if last < first else 'Up'} {apart}\u00a0{formatting.unit_word('weight', units)} since {on}"


def rate(per_week: float, units=None) -> str:
    """Body weight's pace in words: "Down 0.24 kg a week"."""
    if formatting.is_zero(per_week, "weight_rate", units=units):
        return "Level"
    number = formatting.show(abs(per_week), "weight_rate", units=units).lstrip("+")
    return f"{'Down' if per_week < 0 else 'Up'} {number}\u00a0{formatting.unit_word('weight', units)} a week"
