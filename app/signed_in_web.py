"""What Today, Progress and Goals draw (contract signed-in-look.md): services' figures put in the page's order, each with its
words and its drawing. app/web.py reads and calls these; the templates only place what they give. No figure is worked out
here: a sum, a difference or what is left is app/services/glance.py's."""
import functools
import re
from collections.abc import Mapping
from datetime import date

from app import chance, charts, drawn, formatting, marks
from app.look import STANDARD, Look
from app.services import glance
from app.services import goals as goal_rules, targets
from app.services.food import least, reached
from app.services.lifts import BEST_LABELS, LISTED, best_said, whole_sets

# A day's training, by what it holds, drawn as a block: a lift day whole, any other training half. A climb or a workout said
# with no details is drawn as cardio is, and named for what it holds.
KIND_WORDS = {"lift": "lift session", "cardio": "cardio only", "climb": "climbs only", "both": "cardio and climbs",
              "said": "trained, no details", "none": "no training logged"}
BLOCKS = {"lift": "lift", "none": "none"}  # any other kind is a half block
MACROS = {"protein_g": "Protein", "carbs_g": "Carbs", "fat_g": "Fat"}
DAY_KEYS = {"protein_g": "protein", "carbs_g": "carbs", "fat_g": "fat"}
# The area a goal is of, which is its colour on the page (static/site/signed-in.css).
AREAS = {**dict.fromkeys(("lift", "reps", "times_weight"), "lifts"),
         **dict.fromkeys(("cardio_best", "distance", "climb"), "cardio"),
         **dict.fromkeys(("bodyweight", "measurement"), "body")}
UNIT_SPACE = re.compile(r"(?<=\d) (?=[a-z])")  # between a number and its unit, where a line may not break
PAST = "The date has passed. You did not reach this target."


def show(value, quantity: str, units=None, unit: bool = True, widened: bool = False) -> str:
    return formatting.show(value, quantity, page=True, widened=widened, unit=unit, units=units)


def day_kind(day: Mapping) -> str:
    if day.get("lift_sessions"):
        return "lift"
    if day.get("cardio_entries"):
        return "both" if day.get("climbs") else "cardio"
    return "climb" if day.get("climbs") else "said" if day.get("no_details") else "none"


def day_blocks(days: list, today) -> list[dict]:
    """Each day of the grid as a block that opens it: {date, block, words}."""
    out = []
    for day in days:
        kind = day_kind(day)
        words = f"{formatting.day(day['date'], today)}{', today' if day['date'] == str(today) else ''}: {KIND_WORDS[kind]}"
        out.append({"date": day["date"], "block": BLOCKS.get(kind, "cardio"), "words": words})
    return out


# ---------------------------------------------------------------- the day's food

def eaten(food: Mapping | None, look: Look = STANDARD) -> dict | None:
    """The day's food against its goals: the dial, a row for each macro, and each meal, with what the script says of a meal
    once it is opened. None on a day with no entry. look: which macros have a row, in what order, and whether the day's calories
    stand as a dial or as a bar among them. The calories are always there, last where a card leaves them out."""
    held = glance.meals(food)
    if not held:
        return None
    target, total = food.get("target_kcal"), food["total_kcal"]
    macros = [m for m in (food.get("macros") or {}).values() if isinstance(m, Mapping)]
    label = show(total, "kcal") + (f" of {show(target, 'kcal')}" if target else "")
    rows = {key: functools.partial(macro, food, field, held) for field, key in DAY_KEYS.items() if (food.get("macros") or {}).get(key)}
    if target and look.chart == "bar":
        rows["calories"] = functools.partial(calories, food, held, label)
    return {"dial": drawn.dial(total, target, [m.kcal for m in held], "Eaten", label, not least(food, "food")) if target and look.chart == "dial" else None,
            "reached": reached(food, "food"),
            "macros": [rows[word]() for word in dict.fromkeys((*look.order, "calories")) if word in rows],
            "meals": held, "so_far": any(m.get("entries_without") and m.get("g") is not None for m in macros)}


PANELS = ("food", "taken", "lifts", "cardio", "body")  # of a day, as they stand. taken is of no area


def panels(look: Look) -> tuple[str, ...]:
    """A day's panels, the areas that a look names first. It is the order of the page itself, so it is read out in it too."""
    return tuple(dict.fromkeys((*look.first, *PANELS)))


def calories(food: Mapping, held: list, label: str) -> dict:
    """The day's calories as a row like a macro's."""
    left = food.get("remaining_kcal")
    return {"name": "Calories", "of": f"{show(food['total_kcal'], 'kcal', unit=False)} of {show(food['target_kcal'], 'kcal')}",
            "bar": drawn.bar(food["total_kcal"], food["target_kcal"], [m.kcal for m in held], "Calories", label, not least(food, "food")),
            "number": "" if left is None or reached(food, "food") else show(abs(left), "kcal"),
            "after": "" if left is None else "Reached" if reached(food, "food") else "left" if left >= 0 else "over",
            "picks": [show(m.kcal, "kcal") for m in held]}


def macro(food: Mapping, field: str, held: list) -> dict:
    """One macro's row: its word, its bar when it has a goal, and its figure in two parts, the number and what follows."""
    day, name = food["macros"][DAY_KEYS[field]], MACROS[field]
    grams, target, left = day.get("g"), day.get("target_g"), day.get("left_g")
    of = f"Target {show(target, 'grams')}" if target is not None else ""
    picks = ["none" if m.grams[field] is None else show(m.grams[field], "grams") for m in held]
    if grams is None:
        return {"name": name, "bar": None, "number": "", "after": "Not logged", "picks": picks, "of": of}
    if target is None or left is None:
        return {"name": name, "bar": None, "number": show(grams, "grams"), "after": "", "picks": picks}
    label = f"{show(grams, 'grams')} of {show(target, 'grams')}"
    met = reached(day, DAY_KEYS[field])
    return {"name": name, "of": f"{show(grams, 'grams', unit=False)} of {show(target, 'grams')}", "bar": drawn.bar(grams, target, [m.grams[field] or 0 for m in held], name, label, not least(day, DAY_KEYS[field])),
            "number": "" if met else show(abs(left), "grams"), "after": "Reached" if met else "left" if left >= 0 else "over", "picks": picks}


# ---------------------------------------------------------------- a session's lifts

def block_words(one: Mapping) -> str:
    """What stands in a set's block: its reps, or its time or distance where it has none."""
    for field, quantity in (("reps", "reps"), ("time_s", "seconds"), ("distance_m", "metres")):
        if one.get(field) is not None:
            return show(one[field], quantity)
    return ""


def _set(one: Mapping) -> dict:
    """One of lifts.whole_sets as Today draws it: says, its number and what the whole of it was; text, all of it in a line;
    parts, each {figure: "60 kg × 6", beside: what was said of that part, block: what stands in its block, high: the
    height of the block, in tenths of the set's heaviest part, so that a drop steps down}. A plain set is one part. warm: it was
    a warm-up, which no count of sets takes in."""
    heaviest, parts = max((part["weight_kg"] or 0 for part in one["parts"]), default=0), []
    for part in one["parts"]:
        figure, _, beside = UNIT_SPACE.sub("\u00a0", part["words"]).partition(", ")
        high = 10 if heaviest <= 0 else max(5, round((part["weight_kg"] or 0) / heaviest * 10))
        parts.append({"figure": figure, "beside": beside, "block": block_words(part), "high": high})
    return {"says": one["text"].partition(": ")[0], "text": one["text"], "parts": parts,
            "warm": bool((one["parts"][0].get("details") or {}).get("warm_up"))}


def lifts(session: Mapping, units=None) -> list[dict]:
    bests, whole = session.get("new_bests") or [], whole_sets(session["sets"], units)
    return [{"name": done.exercise, "sets": [_set(one) for one in whole if one["exercise"] == done.exercise],
             "weight": show(done.heaviest, "weight_kg", units) if done.heaviest else "", "even": done.even, "pair": done.pair,
             "bests": [b for b in bests if b["exercise"] == done.exercise]} for done in glance.lifts_done(session["sets"])]


# ---------------------------------------------------------------- body weight and food over time

def latest_weight(trends: Mapping | None, chart: Mapping | None, grid: Mapping | None, units=None) -> str:
    """The latest weigh-in, as it was logged: the chart's, or with none the 28 days', or get_trends' now. "" with no weigh-in."""
    held = (chart or {}).get("latest") or ((grid or {}).get("weight") or {}).get("latest")
    if held:
        return show(held["kg"], "weigh_in", units)
    now = ((trends or {}).get("bodyweight") or {}).get("now")
    return "" if now is None else show(now, "weigh_in", units)


def weight(chart: Mapping | None, name: str, today: date, units=None, **more) -> dict | None:
    """The drawing of progress.bodyweight_chart with the words at its two ends, which are of the first weigh-in and the latest one,
    whatever a point of the line stands for. None with nothing to draw: the page then says why."""
    held = (chart or {}).get("points") or []
    if not held:
        return None
    first, latest = chart["first"], chart["latest"]
    began, ended = (formatting.on_day(p["date"], today) for p in (first, latest))
    return {"svg": drawn.weight(chart, name, today=today, units=units, **more), "moved": glance.moved((first, latest), today, units),
            "weekly": chart["by"] == "week",
            "several": chart["weigh_ins"] > len(held),
            "from": f"{show(first['kg'], 'weigh_in', units)} on {began}",
            "to": "Today" if latest["date"] == str(today) else ended}


def food_days(grid: Mapping, target, today: date) -> dict:
    """The last 7 days as bars, each a link to its day. The last is today, which is not over. target: today's. A day carries its own
    target_kcal once the target changed (trends.get_days), which is the one the day's own page judges it by."""
    week = grid["days"][-7:]
    eaten = [(d["kcal"], formatting.day(d["date"], today), "Nothing logged" if d["kcal"] is None else show(d["kcal"], "kcal")) for d in week]
    aims = [d.get("target_kcal", target) for d in week]
    said = [f"{show(aim, 'kcal')} a day{'' if last == len(week) - 1 else f' to {eaten[last][1]}'}" for _, last, aim in drawn.stretches(aims)]
    bars, aim = drawn.days(eaten, aims, f"Target {show(aims[-1], 'kcal', unit=False)}" if aims[-1] else "",
                           f"The dashed line is your target, {', then '.join(said)}.")
    return {"aim": aim, "bars": [
        {"date": d["date"], "svg": svg, "letter": formatting.weekday(d["date"])[:3], "day": day, "kcal": kcal, "open": d["date"] == str(today)}
        for d, svg, (_, day, kcal) in zip(week, bars, eaten)]}


def week_targets(trends: Mapping, aims: targets.Aims) -> list[dict]:
    """The 2 targets of a week, each with its last 7 days. A figure that is not known is not drawn."""
    out, unknown = [], trends.get("not_known") or []
    for thing, name, area, block, field, aim, quantity in (("workouts", "Lift sessions", "lifts", "sessions", "this_week", "target_per_week", "count"),
                                                           ("cardio", "Cardio", "cardio", "cardio", "minutes_this_week", "target_minutes", "week_minutes")):
        held = trends.get(block) or {}
        target, now = held.get(aim), held.get(field)
        if target is None:
            continue
        if f"{block}.{field}" in unknown:
            out.append({"name": name, "area": area, "bar": None, "of": f"Target {show(target, quantity)}", "number": "", "after": "Not known"})
            continue
        least = aims.least(thing)
        left = glance.to_go(now, target) if least else abs(target - now)
        after = ("left" if left else "Done") if least else "left" if now <= target else "over"
        out.append({"name": name, "area": area, "bar": drawn.bar(now, target, (), f"{name}, last 7 days", f"{show(now, quantity)} of {show(target, quantity)}", not least),
                    "number": show(left, quantity) if left or not least else "", "after": after})
    return out


# ---------------------------------------------------------------- goals

def likely(held: Mapping, today: date) -> str:
    """The days a goal is likely reached on, as goal_charts gives them (projected_range)."""
    days = held.get("projected_range") or {}
    first, last = (days.get(end) and formatting.on_day(days[end], today) for end in ("from", "to"))
    if not first:
        return "Not known yet"
    if not last:
        return f"{first} at the soonest"
    return first if first == last else f"By {last}" if days["from"] <= str(today) else f"{first} to {last}"


def goal(held: Mapping, today: date, units, words: Mapping) -> dict:
    """One open goal's row: its verdict, its way from start to target, and once opened its path and its facts. One with no
    date has no plan: no mark on its way, and its target a level line across its path, where a date's plan comes down to a day.
    words: web.goal_words'. Every figure is goal_charts' own, as its plan_line prints it (widened together)."""
    quantity, wide = goal_rules.goal_quantity(held["kind"], held["unit"]), words["widened"]

    def said(value, widened=False) -> str:
        return charts.together(goal_rules.figure(value, quantity, widened, units))

    def stood(value, widened=False) -> str:
        return charts.together(goal_rules.stands_figure(value, quantity, widened, units))

    def drawn_at(value) -> float:
        return formatting.convert(float(value), quantity, units)

    now, plan, start = held.get("latest"), held.get("should_be_today"), held.get("start_value")
    by = formatting.on_day(held["target_date"], today) if held["target_date"] else None
    out = {"id": held["goal_id"], "area": AREAS[held["kind"]], "label": f"{held['label']}{f' by {by}' if by else ''}", "verdict": glance.verdict(held), "way": "", "path": "",
           "good": held["status"] in glance.GOING_WELL, "facts": [], "small": "", "revision": held.get("revision"),
           "undated": by is None, "when": words["means"]}
    if held.get("line_ended") and held["status"] != "reached":  # a date gone by is said first: no day to come says it
        out["when"] = PAST
    elif held["status"] == "behind":
        out["ask"] = "Ask your AI how to get there."
    def against_the_plan() -> list[tuple[str, str]]:
        """Where today's plan is, the pace the goal needs, the pace so far and the days it is likely reached on, each said when
        it is not known."""
        if by is None:
            return []
        paces = (("Pace needed", held.get("needed_per_week"), "Not worked out yet"), ("Pace so far", held.get("actual_per_week"), "Not enough data yet"))
        on_plan = held.get("line_ended") or held.get("vs_plan") == "on the line"
        return [*([] if on_plan else [("Plan for today", said(plan, wide))]),
                *((term, none if value is None else charts.together(goal_rules.rate_a_week(held, value, units))) for term, value, none in paces),
                *([] if held.get("line_ended") or held["status"] == "reached" else [("Likely date", likely(held, today))])]

    if now is None:
        # Nothing logged since it was set: where it starts is known all the same.
        if start is not None:
            out["facts"] = [("Started at", f"{stood(start)} on {formatting.on_day(held['start_date'], today)}")]
            if plan is not None or by is None:
                out["planned"] = plan is not None and not held.get("line_ended")
                out["way"] = drawn.way(start, start, held["target_value"], None if held.get("line_ended") else plan,
                                       "From its start to its target", f"Nothing logged yet. From {stood(start)} to {charts.together(charts._goal_target(held, units))}.")
                out["facts"] += against_the_plan()
        else:
            out["facts"], out["when"] = [("Set on", formatting.on_day(held["start_date"], today))], held["plan_line"]
        return out
    figure = held["latest_grade"] if held.get("latest_grade") else stood(now, wide)
    left = glance.left(held, units)
    out["small"] = f"Now {figure}.{f' {left}.' if left else ''}"
    if words["now"]:
        out["facts"].append(("Measured by", words["now"].removeprefix("now, ")))
    started = formatting.on_day(held["start_date"], today)
    if start is None or plan is None and by:
        # No way to measure along, such as a climb's grade: no day is ever worked out, so none is spoken of.
        out["facts"].append(("Started on", started))
        out["when"] = out["when"] if held["status"] == "reached" else None
        return out
    aimed = charts.together(charts._goal_target(held, units))
    out["planned"] = plan is not None and not held.get("line_ended")
    out["way"] = drawn.way(start, now, held["target_value"], None if held.get("line_ended") else plan,
                           "From its start to its target", f"Now {figure}. It started at {stood(start)}. The goal is {aimed}.")
    out["facts"] += [("Started at", f"{stood(start)} on {started}"), *against_the_plan()]
    path = held.get("path") or {}
    points = [(p["date"], drawn_at(p["value"])) for p in path.get("actual") or []]
    printed = {drawn_at(p["value"]): stood(p["value"]) for p in path.get("actual") or []}
    if len(points) > 1 and by is None:
        out["path"] = drawn.water(
            points, f"goal-{held['goal_id']}", held["label"], f"From {started} to today. The goal, {aimed}, is a level dashed line, with no date.",
            printed.__getitem__, today=today, height=136, breaks=path.get("breaks") or (), levels=[(drawn_at(held["target_value"]), aimed)],
            small=drawn_at(goal_rules.small(held["kind"], held.get("measurement_kind"), float(held["target_value"]))))
        out["ends"] = (formatting.on_day(points[0][0], today), "Today")
    elif points and path.get("plan"):
        out["path"] = drawn.water(
            points, f"goal-{held['goal_id']}", held["label"], f"From {started} to {by}, with the plan as a dashed line.", printed.__getitem__, today=today,
            height=136, small=drawn_at(goal_rules.small(held["kind"], held.get("measurement_kind"), float(held["target_value"]))),
            breaks=path.get("breaks") or (), plan=[(p["date"], drawn_at(p["value"])) for p in (path["plan"][0], path["plan"][-1])],
            target=aimed)
        out["ends"] = (started, by)
    return out


def limit(held: Mapping, today: date, units, words: Mapping) -> dict:
    """One goal with limits: something to keep. words: web.limit_words'."""
    quantity = goal_rules.goal_quantity(held["kind"], held["unit"])

    def drawn_at(value) -> float:
        return formatting.convert(float(value), quantity, units)

    now = held["latest"]
    if now is None:
        small = "Nothing logged yet."
    elif held["kept"] is None:
        small = f"Nothing logged in the last {goal_rules.SILENT_DAYS} days."
    else:
        small = f"Now {now if isinstance(now, str) else charts.together(goal_rules.stands_figure(now, quantity, held['widened'], units))}."
    out = {"id": held["goal_id"], "area": AREAS[held["kind"]], "label": held["label"], "verdict": words["tag"], "good": held["kept"] is True,
           "small": small, "path": "", "limit": True, "revision": held.get("revision"), "facts": [("Set on", formatting.on_day(held["start_date"], today))]}
    if held.get("since"):
        out["facts"].append((f"{words['tag']} since", formatting.on_day(held["since"], today)))
    if words["now"]:
        out["facts"].append(("Measured by", words["now"].removeprefix("now, ")))
    out["facts"] += [(term, held["ends"][side]) for term, side in (("Least", "low"), ("Most", "high")) if held["ends"].get(side)]
    out["facts"].append(("Until", formatting.on_day(held["target_date"], today) if held.get("target_date") else "You close it"))
    points = held["path"]["actual"]
    if held.get("edges") and points:
        printed = {drawn_at(p["value"]): charts.together(goal_rules.stands_figure(p["value"], quantity, False, units)) for p in points}
        levels = [(drawn_at(edge), held["ends"][side]) for side, edge in held["edges"].items()]
        first_edge = float(next(iter(held["edges"].values())))
        out["path"] = drawn.water(
            [(p["date"], drawn_at(p["value"])) for p in points], f"goal-{held['goal_id']}", held["label"], words["stands"], printed.__getitem__,
            today=today, height=136, small=drawn_at(goal_rules.small(held["kind"], held.get("measurement_kind"), first_edge)),
            breaks=held["path"].get("breaks") or (), levels=levels)
        out["ends"] = (formatting.on_day(points[0]["date"], today), "Today")
    return out


def amounts(held: Mapping[str, float], aims: targets.Aims) -> list[tuple[str, str]]:
    """The amounts of a day that are set, each (its figure, its word). held: targets.now's. An amount whose unit is its word, such
    as steps, has no unit after its figure."""
    rows = [(value, target, aims.other(thing), "kcal" if thing == "food" else target.word.removesuffix(f" {targets.WORD}"))
            for thing, value in held.items() if (target := aims.every[thing]).days == 1]
    return [(" ".join(filter(None, (target.show(value, unit=target.quantity != word.lower(), page=True), other))), word) for value, target, other, word in rows]


# ---------------------------------------------------------------- a lift's page

# A lift of another kind than standard goes by its record: its kind, and what that kind's best is of (lifts.BEST_LABELS).
RECORD_OF = {"help": "least_help", "band": "reps", "hold": "time", "carry": "carry"}


def capital(words: str) -> str:
    return words[:1].upper() + words[1:]


def record(lift: str, held: Mapping, units=None) -> tuple[str, str]:
    """(What a record is of, its figure) for the top of a lift's page: ("Longest hold", "90 s"). held: lifts.records' best set. A
    pair's weight says each."""
    kind, weight = held["kind"], held["weight_kg"]
    if kind == "band":
        said = f"{show(held['reps'], 'reps')}\u00a0{formatting.counted(show(held['reps'], 'reps'), 'reps')}"
    elif kind == "hold":
        said = show(held["time_s"], "seconds")
    elif kind == "help" and not weight:
        said = "No help"
    else:
        said = show(abs(weight or 0), "weight_kg", units)
        said += " each" if lift in LISTED and LISTED[lift].load_type == "per_hand" else ""
    return capital(BEST_LABELS[RECORD_OF[kind]]), said


def gone(change: float, units=None) -> str:
    """How far an estimated max went in 12 weeks: "Up 5.8 kg in 12 weeks"."""
    if formatting.is_zero(change, "estimated_max", units=units):
        return "The same as 12 weeks ago"
    return f"{'Down' if change < 0 else 'Up'} {show(abs(change), 'estimated_max', units)} in 12 weeks"


def lift_line(chart: Mapping | None, today: date, units=None, going_on=(), within: str | None = None) -> dict | None:
    """progress.lift_chart drawn: {svg, from and to (the figure and the day at its 2 ends), marked (every stretch laid over it, in
    words), drawn (how many of them, where it is not all)}. A line takes 2 days: with 1, {alone: why there is none}. within: the time
    asked for, in words, None for all of it. None with no session in it."""
    if not chart:
        return None
    held = [(p["date"], formatting.convert(float(p["value"]), "estimated_max", units), show(p["value"], "estimated_max", units))
            for p in chart["points"]]
    first, last = (date.fromisoformat(day) for day in (held[0][0], held[-1][0]))
    if first == last:
        many = len(held) > 1
        return {"alone": f"{show(len(held), 'count')} session{'s' if many else ''} {f'in {within}' if within else 'so far'}, {'all ' if many else ''}on "
                         f"{formatting.day(first, today)}. The line starts with the second{' day' if many else ''}."}
    goal = chart["goal"]
    level = [(formatting.convert(float(goal["target_kg"]), "estimated_max", units),
              f"Goal {show(goal['target_kg'], 'weight_kg', units)}")] if goal else []
    said = {figure: words for _, figure, words in held}
    ends = [f"{words} on {formatting.on_day(day, today)}" for day, _, words in (held[0], held[-1])]
    desc = f"From {ends[0]} to {ends[1]}. {show(len(held), 'count')} sessions.{f' {level[0][1]}.' if level else ''}"
    marked = marks.over(going_on, first, min(last, today), today, most=None).shown
    return {"svg": drawn.water([(day, figure) for day, figure, _ in held], "lift-line", f"{chart['lift']}, estimated max",
                               desc.replace("\u00a0", " "), said.__getitem__, today=today, height=140,
                               small=chance.small("lift", sum(said) / len(said)), breaks=chart["breaks"], levels=level,
                               spells=going_on, dots=[words for *_, words in held], listed=False),
            "from": ends[0], "to": ends[1],
            "marked": marks.each(marks.Marks(marked, (), first, last, today)),
            "drawn": marks.MOST if len(marked) > marks.MOST else None}


def best_days(bests: list[Mapping], units=None) -> dict | None:
    """Each day with a new best, newest first: {name, days: [{date, figure, more}]}. A day stands by its best of the first kind this
    lift has (BEST_LABELS' order), which name says for all of them; more is the rest of that day's, each by its own name. None with
    no best."""
    if not bests:
        return None
    order = list(BEST_LABELS)
    lead = min((b["kind"] for b in bests), key=order.index)
    held: dict = {}
    for best in reversed(bests):  # newest first, so of 2 of a kind on 1 day the later leads
        held.setdefault(best["date"], []).append(best)
    days = []
    for day, new in sorted(held.items(), reverse=True):
        new.sort(key=lambda b: order.index(b["kind"]))
        (name, figure, _), *rest = (best_said(b, units, page=True) for b in new)
        more = ([] if new[0]["kind"] == lead else [capital(name)]) + [f"{capital(also)} {said}" for also, said, _ in rest]
        days.append({"date": day, "figure": capital(figure), "more": ". ".join(more)})
    return {"name": capital(BEST_LABELS[lead]), "days": days}
