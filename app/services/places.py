"""A card by its places: what a thing is called, its answer, what it is held against, its picture, and what is next. Both cards
have it under the key card, and docs/contracts/card-says.md says what stands where.

followed(s, user, on, new, look, undrawn[, read, today])
    [Followed], what a person follows over one day: the one function that says which things those are, and in what order. new: the
    entries just logged. row: what was there before them, what they add, the day, and where its target stands. next: the same target in
    words, what is left of it or how a day that is over closed, None with no target. A thing that nothing in new counts for is not
    there, and neither is what the person leaves out. read: the entries of a day that was read, none of them just logged: with all of
    today's food said, today is over for it. today: that of the whole card. A day said to be logged in part is so on every card: its rows
    are torn, and what is left of it, or over, is about
follows(s, user)
    {id: name} of everything a person follows over a day, food first: what a look can put first or leave out
tracked(day, eaten, look, undrawn)
    what of a day's food a person follows, by its column
signs(line, held, thing, torn, going)
    a line of what adds up by the day with its targets, its days that are not whole, today and the weekdays: the one place that puts them on
part(...), bars(rows), sets(rows), line(...)
    the shapes, each with the most it may hold. A line with fewer than POINTS points is None
aims(some, units, today, large, named)
    where some goals stand, as entries of next
with_name(words, name, unit)
    the words of a figure that stands with no name beside it: with what it is of, unless its unit says that
cut(text), short(text), listed(names)
    words that fit: a name is cut at a word, a sentence of Spotter's never

Every number is worked out by the service that has it (food.day_sums, food.day_numbers, measure.day_of), app/whole.py says how much of
one is known, and every word of one is app.formatting's."""
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, timedelta
from itertools import groupby
from typing import NamedTuple

from app import day_rules, formatting, links, measure_store, pieces, plots, rules, users, whole
from app.look import FOOD, STANDARD, Look, figure_of
from app.services import amounts, days, food, glance, goals, measure, measurements, subjects, targets, things

NAME, WORDS = 64, 110  # the most letters of a name, and of any other words
CUT = "…"  # the end of a name or of a person's words that were cut
ROWS, FIRST = 5, 4  # the most rows of a picture, and how many stand there when there are more
BLOCKS = 12  # the most sets in a row
NEXT = 3  # the most entries of next
THAT_DAY = "that day"  # how the words of a target name a day that is past
POINTS = 5  # the fewest points of a line, on both cards: 2, 3 or 4 of a figure that only wobbles go straight up or down too often by chance
COLUMN_OF = {"calories": "kcal", **{name: column for column, name in food.MACRO_NAMES.items()}}  # what a meal counts (app/look.py), by its column
WORD_OF = {column: word for word, column in COLUMN_OF.items()}


# ---------------------------------------------------------------- words that fit

def cut(text: str, most: int = NAME) -> str:
    """A name, or what a person typed, cut at a word where it is too long. The chat has the whole."""
    if len(text) <= most:
        return text
    return f"{(text[:most].rpartition(' ')[0] or text[:most - 1]).rstrip(' ,.')}{CUT}"


def short(text: str, most: int = WORDS) -> str:
    """The first sentences of a text of Spotter's, as many as fit, and "" where the first does not."""
    out = ""
    for sentence in subjects.sentences(text):
        longer = f"{out} {sentence}".strip()
        if len(longer) > most:
            break
        out = longer
    return out


def listed(names: Sequence[str], most: int = WORDS) -> str:
    """The first of some names and how many more there are, as many as fit."""
    names = [cut(name) for name in names]
    for shown in range(len(names), 0, -1):
        rest = len(names) - shown
        said = ", ".join([*names[:shown], *([f"and {formatting.show(rest, 'count')} more"] if rest else [])])
        if len(said) <= most:
            return said
    return ""


def gap(first: date, last: date, today: date) -> str:
    """What stands where a line breaks off."""
    return f"No figure {'on' if first == last else 'from'} {formatting.days(first, last, today)}"


# ---------------------------------------------------------------- the shapes

def done(value: float, unit: str, words: str) -> dict:
    """The figure of what a person did or read off, which is never an estimate."""
    return whole.figure(whole.Sum(value, 0, 0, 1), unit, lambda _: words)


def exercise(row) -> str:
    """The name get_figures has for a lift or an activity: a person can rename one of their own."""
    sort = "activity" if row.kind == "cardio" else "lift"
    return f"{sort}:own:{row.id}" if row.user_id is not None else pieces.exercise(row.name) or f"{sort}:{links.slug(row.name)}"


def part(id_: str, name: str, answer: dict, compared: Iterable[dict] = (), next_: Iterable[dict] = (), picture: dict | None = None,
         note: str = "", best: bool = False) -> dict:
    return {"id": id_, "name": cut(name), "answer": answer, "compared": _few(list(compared)), "next": list(next_)[:NEXT],
            **({"picture": picture} if picture else {}), **({"note": note} if note else {}), **({"best": True} if best and note else {})}


def _few(rows: list[dict]) -> list[dict]:
    """The rows of compared: from 6 on the first 4, and the others under the last."""
    return rows if len(rows) <= ROWS else [*rows[:FIRST], {"kind": "more", **_more(rows)}]


def _more(rows: list[dict]) -> dict:
    return {"count": len(rows) - FIRST, "rows": [_in_a_list(row) for row in rows[FIRST:]]}


def _in_a_list(row: dict) -> dict:
    """A row that stands by its name and figure alone. listed: that figure, where it is not whole."""
    figure = row.get("day") or row.get("now") or row.get("was") or {}
    return row | {"listed": whole.listed(figure)} if "note" in figure else row


def _picture(kind: str, rows: list[dict]) -> dict | None:
    if not rows:
        return None
    return {"kind": kind, "rows": rows} if len(rows) <= ROWS else {"kind": kind, "rows": rows[:FIRST], "more": _more(rows)}


def bars(rows: list[dict]) -> dict | None:
    return _picture("bars", rows)


def sets(rows: list[dict]) -> dict | None:
    return _picture("sets", [{**row, "blocks": blocks(row["blocks"])} for row in rows])


def blocks(given: list[dict]) -> list[dict]:
    """The blocks of one lift: past the most of them, the last stands for the rest, as high as the highest of those."""
    if len(given) <= BLOCKS:
        return given
    rest = given[BLOCKS - 1:]
    return [*given[:BLOCKS - 1], {"words": f"+{len(rest)}", "weight": max(block["weight"] for block in rest), "under": "", "todo": rest[0]["todo"]}]


def line(points: list[list], small, breaks: Iterable[dict] = (), goal: dict | None = None, name: str = "", adds: bool = False,
         by: str | None = None, plans: Sequence[dict] = (), each: str = "day", gaps: Sequence[str] = ()) -> dict | None:
    """One line, or None where it has too few points. points: [day, how high it stands or None, its words, its day in words]. small: the
    least change that matters, so that a small wobble stays small. goal: {number, words}. by: what each point is an average of. plans: a
    goal's way, {label, points} each. each: what 1 point is of, day, week or month. gaps: empty's words."""
    if sum(point[1] is not None for point in points) < POINTS:
        return None
    low, high = plots._line(points, small, [*([goal["number"]] if goal else []), *(point[1] for plan in plans for point in plan["points"])])[1]
    return {**({"name": cut(name)} if name else {}), "points": points, "low": 0.0 if adds else float(low), "high": float(high), "adds": adds,
            "each": each, "breaks": list(breaks), **({"gaps": list(gaps)} if gaps else {}), **({"by": by} if by else {}), **({"goal": goal} if goal else {}), **({"plans": list(plans)} if plans else {})}


NAMED = 7  # marks that have room for their weekday under them
SIDE_WORDS = {"under": "at most", "reach": "at least"}


def signs(one: dict, held, thing: str, torn: Sequence[int] = (), going: bool = False) -> dict:
    """A line of what adds up by the day, with what each day had for a target, and the weekday under each mark of a week. held: targets.held's. thing:
    by its name in targets.every. torn: the places of the marks that are not all of their day. going: whether the last mark is of today, and can
    still grow or have its first entry."""
    marks = [date.fromisoformat(point[0]) for point in one["points"]]
    names = ["Today" if day == held.today else formatting.weekday(day) for day in marks] if len(marks) <= NAMED else []
    one = {**one, **({"torn": list(torn)} if torn else {}), **({"going": True} if going else {}), **({"names": names} if names else {})}
    aims = [(held.aim(thing, day, 1), "reach" if held.least(thing, day) else "under") for day in marks] if (
        thing in held.every and "goal" not in one) else []
    if not any(aim is not None for aim, _ in aims):
        return one
    most = max(aim for aim, _ in aims if aim is not None)
    return {**one, "high": max(one["high"], most * 1.04), "targets": [None if aim is None else [aim, side] for aim, side in aims],
            "goal": _aimed_at(aims, marks, held.every[thing], held.today)}


def _aimed_at(aims: list[tuple], marks: list[date], target: targets.Target, today: date) -> dict:
    """The last target some days had, in words, with the one before it, or the last day it held where it was taken away."""
    runs = [(aim, side, [day for _, day in some][-1]) for (aim, side), some in groupby(zip(aims, marks), key=lambda at: at[0]) if aim is not None]
    say, on = target.show, lambda day: formatting.days(day, day, today)  # noqa: E731
    aim, side, until = runs[-1]
    words = f"{SIDE_WORDS[side]} {say(aim)} a day"
    if until != marks[-1]:
        words += f" to {on(until)}"
    elif len(runs) > 1:
        before, way, ended = runs[-2]
        words += f", {f'{SIDE_WORDS[way]} ' if way != side else ''}{say(before)} to {on(ended)}"
    return {"name": _capital(targets.WORD), "number": aim, "words": words}


def every_day(held: dict[date, tuple], first: date, last: date) -> list[tuple]:
    """A mark for each day from first to last: (day, its number, its words), with none for a day that has no figure."""
    return [held.get(day, (day, None, pieces.NO_FIGURE)) for day in (first + timedelta(days=n) for n in range((last - first).days + 1))]


def empty(marks: Mapping[date, bool], each: str, going: date | None = None) -> list[str]:
    """The words for the marks of a line that have no whole figure: how many have nothing logged, and how many have an entry that may not be
    all of it. marks: {the day of each: whether it has an entry}. each: what 1 mark is of. going: today while it is not over, which
    with nothing logged is no day missed, and is not counted."""
    held, none = sum(marks.values()), sum(not entry for day, entry in marks.items() if day != going)
    return [*([f"{none} {each} has nothing logged" if none == 1 else f"{none} {each}s have nothing logged"] if none else ()),
            *([f"{held} {each}{'' if held == 1 else 's'} may not be complete"] if held else ())]


# ---------------------------------------------------------------- where goals stand

MEASURES = {"lift": "estimated_max", "reps": "most_reps"}  # what the goals of a lift measure, by their kind: any other kind is its own
MEASURE_WORDS = {"estimated_max": "estimated max", "most_reps": "most reps", "cardio_best": "best time", "times_weight": "times your body weight"}


def aims(some: Iterable[dict], units, today: date, large: str = "", named: bool = False) -> list[dict]:
    """See the module notes. some: goals.goal_numbers'. large: what the large figure beside it measures (MEASURES): a goal on anything
    else says what it measures, and to where. named: with what each is about."""
    some, out = list(some), []
    for g in some:
        if g["status"] == "reached":
            out.append({"kind": "stands", "words": f"Goal reached: {g['label']}"})
        elif left := glance.left(g, units):
            measures = MEASURES.get(g["kind"], g["kind"])
            other = measures != large
            to = f" to {goals.figure(g['target_value'], goals.goal_quantity(g['kind'], g['unit']), units=units)}" if other and left.endswith("to go") else ""
            before = _capital(", ".join(filter(None, (g["exercise"] if named else "", MEASURE_WORDS.get(measures, measures) if other else ""))))
            out.append({"kind": "goal", "words": f"{before}{': ' if before else ''}{left}{to}{glance.by_day(g, today)}"})
            if len(some) == 1 and g["status"] in glance.GOING_WELL:
                out.append({"kind": "stands", "words": _capital(g["status"])})
    return out


# ---------------------------------------------------------------- what a person follows

class Followed(NamedTuple):
    """See the module notes."""
    row: dict
    next: dict | None


def tracked(day: dict, eaten: list, look: Look, undrawn: frozenset[str]) -> dict[str, tuple]:
    """What of a day's food the person follows, by its column: (name, unit, an entry's value, its words, the day's total, the goal,
    whether it is one to stay under, what is left, the foods with none). Calories, which every food has. Protein, carbs and fat with a
    goal for the day, and without one when the grams of a food of that day are the person's own: an assistant sends its estimate of
    them for everybody, and a USDA food has all 3."""
    out = {}
    if "food" not in undrawn:
        out["kcal"] = ("Calories", "kcal", lambda e: int(e.kcal), lambda v: formatting.show(v, "kcal"), day["total_kcal"],
                       day["target_kcal"], not food.least(day, "food"), day["remaining_kcal"], 0)
    for column, key in food.MACRO_NAMES.items():
        held = (day.get("macros") or {}).get(key)
        if held is None or key in undrawn or held["target_g"] is None and not any(
                getattr(e, column) is not None and e.source != "usda" and not e.macros_estimated for e in eaten):
            continue
        out[column] = (food.MACRO_WORDS[column], "g", lambda e, column=column: getattr(e, column),
                       lambda v: "not logged" if v is None else formatting.show(v, "grams"), held["g"] or 0, held["target_g"],
                       not food.least(held, key), held["left_g"], held["entries_without"])
    return {column: out[column] for column in map(COLUMN_OF.get, look.order) if column in out}


def follows(s, user) -> dict[str, str]:
    """See the module notes. What adds up over a day beside food is followed with a target for it, as followed has it, and what a food or
    a pill holds where they track it."""
    goals = targets.now(s, user)
    held = {rules.link_name(kind): measurements.kind_word(kind) for kind in rules.MEASUREMENTS if kind in measure.ADDING}
    return FOOD | {id_: name for id_, name in held.items() if id_ in goals} | {things.id_of(thing): _capital(thing.name) for thing in things.tracked(s, user.id)}


def followed(s, user, on: date, new: list, look: Look, undrawn: frozenset[str], read: tuple[date, date] | None = None,
             today: date | None = None) -> list[Followed]:
    """See the module notes."""
    today = today or users.today_for(user)
    aimed = targets.held(s, user, today)
    goals, over = aimed.on(on), THAT_DAY if on < today else ""
    together = read or (on, on)
    said = days.said(s, user.id, *together, today).get(days.FOOD, {})
    all_eaten = THAT_DAY if over else "today" if read and not day_rules.not_over(today, said) else ""
    eaten, moved = food._day_rows(s, user.id, on, today, together)
    mine = {e.id for e in new if isinstance(e, food.FoodEntry)}
    rows = of_food([e for e in eaten if e.id not in mine], [e for e in eaten if e.id in mine],
                   food.day_numbers(user, eaten, moved, goals), look, undrawn, all_eaten, read is not None, said.get(on) == day_rules.PART)
    for kind in dict.fromkeys(e.kind for e in new if isinstance(e, measure_store.Event) and e.kind in measure.ADDING):
        id_ = rules.link_name(kind)
        goal = goals.get(goals.every[id_].column) if id_ in goals.every else None
        if goal is None or id_ in undrawn:  # nobody follows it
            continue
        was, now = adds_up(s, user, kind, [e for e in new if getattr(e, "kind", None) == kind], together)
        rows.append(_row(id_, measurements.kind_word(kind), rules.MEASUREMENTS[kind][0], lambda v, kind=kind: measurements.shown(kind, v),
                         was, now, goal, not goals.least(id_), over))
    for thing in things.tracked(s, user.id):
        was, now = amounts.added(s, user, thing, on, new, today, together)
        id_ = things.id_of(thing)
        if now.of and id_ not in undrawn:
            goal = aimed.aim(id_, on, 1) if id_ in aimed.every else None
            rows.append(_row(id_, _capital(thing.name), thing.unit, lambda v, unit=thing.unit: formatting.amount(v, unit), was, now, goal,
                             goal is not None and not aimed.least(id_, on), over,
                             part=amounts.in_food_on(s, user, thing, today)(on) and said.get(on) == day_rules.PART,
                             target=aimed.every.get(id_)))
    return _in_order(rows, look)


def adds_up(s, user, kind: str, new: list, together: tuple[date, date] | None = None) -> tuple[whole.Sum, whole.Sum]:
    """(what a day held before some entries of a kind that adds up, what they add). A total that was said takes the place of all that
    was there, so nothing stands before it. together: as measure.counted has it."""
    held, ids = measure.counted(s, user.id, kind, new[0].date, together), {e.id for e in new}
    before = [] if any(e.mode == "total" for e in new) else [e for e in held if e.id not in ids]
    was, now = measure_store.fold(before) or 0, measure_store.fold(held)
    return (whole.Sum(was, 0, 0, len(before)) if before else whole.Sum(),
            whole.Sum(whole.added([(now, False), (-was, False)]).value, 0, 0, len(held) - len(before)))


def of_food(before: list, mine: list, day: dict, look: Look, undrawn: frozenset[str], over: str, read: bool = False,
            part: bool = False) -> list[Followed]:
    """What is followed of a day's food: before and mine are its foods, those that were there and those just logged. day: food.day_numbers' of
    them all. over: as _row has it. read: whether they were read, so that none of them is the meal just logged. part: as _row has it."""
    if not mine:
        return []
    was, now = food.day_sums(before), food.day_sums(mine)
    meals = [(cut(meal.capitalize()) if part is before or read else f"This {meal}", part is mine, rows)
             for part in (before, mine) for meal in rules.MEALS if (rows := [e for e in part if e.meal == meal])]
    out = []
    for column, (name, unit, value, said, _, goal, less, *_) in tracked(day, [*before, *mine], look, undrawn).items():
        made = [{"name": meal, "figure": whole.figure(food.day_sums(rows)[column], unit, said), "new": new,
                 "rows": [[cut(e.description), cut(much(e), WORDS), said(value(e))] for e in rows]} for meal, new, rows in meals]
        out.append(_row(WORD_OF[column], name, unit, said, was[column] if before else whole.Sum(), now[column], goal, less, over,
                        made if len(before) + len(mine) > 1 else (), part))
    return _in_order(out, look)


def much(e) -> str:
    """How much of a food was eaten, as it was said."""
    label = e.saved_food.serving_label if e.saved_food_id is not None and e.saved_food else "serving"
    return e.portion or (formatting.show(e.grams, "grams") if e.grams else
                         f"{formatting.show(e.servings, 'servings')} × {label}" if e.servings else "amount not logged")


def _in_order(rows: list[Followed], look: Look) -> list[Followed]:
    """What the person put first, then what has a target, then the rest, each as it stood."""
    first = look.lead if look.lead != STANDARD.lead else None
    return sorted(rows, key=lambda held: (held.row["id"] != first, "target" not in held.row))


def _row(id_: str, name: str, unit: str, say: Callable[[float], str], was: whole.Sum, now: whole.Sum, goal, less: bool, over: str,
         entries: Sequence[dict] = (), part: bool = False, target: targets.Target | None = None) -> Followed:
    """One thing over a day. A sum with nothing before it has no before. over: "" while the day goes on. One that is over has nothing left of
    it, and over is then how its words name it. part: whether the person said that not all of it is logged. target: of a thing of their own, else the one its id has."""
    day = whole.together(was, now)
    row = {"id": id_, "name": name, **({"before": whole.figure(was, unit, say)} if was.of else {}), "this": whole.figure(now, unit, say),
           "day": whole.figure(day, unit, say), **({"entries": list(entries)} if entries else {}), **({"torn": True} if part else {})}
    if goal is None:
        return Followed(row, None)
    row |= {"target": done(goal, unit, say(goal)), "side": "under" if less else "reach"}
    if day.value is None:
        return Followed(row, None)
    gap = targets.apart(target or targets.OF[figure_of(id_)], day.value, goal)
    past, there = gap > 0, gap >= 0
    row["stands"] = ("over" if past else "reached" if over else "left") if less else "reached" if there else "left"
    apart = 0 if there and not less else abs(gap)
    left = done(apart, unit, say(apart))
    left = left if day.whole and not part or not apart else whole.about(left)
    if not over:
        row["left"] = left
    said = with_name(left["words"], name, unit)
    if there and not less:
        return Followed(row, {"kind": "stands", "words": f"{name} {targets.WORD} reached"})
    if not apart:  # nothing under it, nothing over it and nothing left
        return Followed(row, {"kind": "stands" if over else "left", "words": _capital(f"{with_name('', name, unit)} on the {targets.WORD} {over or 'today'}".strip())})
    if past:
        return Followed(row, {"kind": "over", "words": _capital(f"{said} over {f'the {targets.WORD} {over}' if over == THAT_DAY else 'today'}")})
    return Followed(row, {"kind": "stands", "words": _capital(f"{said} under the {targets.WORD} {over}")} if over else
                    {"kind": "left", "words": _capital(f"{said} left today")})


def with_name(words: str, name: str, unit: str) -> str:
    """A figure with what it is of. The first letter goes down, but in a word that has a capital or a number of its own: B12."""
    return words if unit == "kcal" else f"{words} {name[:1].lower() + name[1:] if name.split(' ')[0][1:].islower() else name}"


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]
