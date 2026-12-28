"""What a log means for the person: the one or two sentences worth saying after it, beside what was logged (its summary).

The one home of these words and their figures: the answer to a log quotes them, and a card draws the same points.

points(s, user, rows, today) -> [Point]
    Everything there is to say of some entries just written, the best first. rows: an answer's own rows of them, each with
    its kind and its id or ids. Each kind has its reader in READERS, and a new kind is a new row there:
        a workout       a new best with the day of the one it beat, else how close it is to the best, else up on last time
        food            what is left of today's targets, or how far over them
        a weigh-in      the first one at or past the target of a goal; else the pace of the smoothed weight, when there is a
                        weigh-in to measure it from
        a measurement   what it did since the one before, or that it is outside the usual range
        cardio          the longest or the fastest so far, and what is left of the week's target
        a climb         the hardest done so far
    and for each of them an open goal of the same thing: what is left to it (_goals).
beside(user_id, out) -> {worth_saying: [text]} or {}
    The first MOST of them for an answer that is made somewhere else, one of each kind of entry before a second of any, in a
    read of its own, which never fails the answer. Nothing for a thing that was there already or that waits, and nothing
    of a figure the person never wants brought up.

What every sentence keeps to:
    - It is compared with an entry of another day that is there, and names that day. With none before it, nothing is said.
    - What is said of a workout that was added to, or of an entry that was changed, is about what this call moved up (_raised),
      so the next set does not hear the same again.
    - With nothing worth saying there is no field, and the reply needs no more than what was logged.
"""
import json
import logging
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select

from app import calllog, fitness_store, formatting, grades, measure_store, metrics, users, usual, weight_store
from app.fitness_store import ActivityCardio as CardioEntry, ActivitySession as LiftSession
from app.models import User
from app.services import (body, cardio, common, food, goals, lifts, measure, measurements, memory, page_reads, subjects, targets,
                          weight)

MOST = 2          # sentences said beside one answer
NEAR_PCT = 5      # a figure this close to the best, in % of the best, is said to be close to it
WORTH_SAYING = "worth_saying"

# In what order they are said, the first the most worth it.
REACHED, SCALE_THERE, BEST, LEFT, NEAR, TO_GO, UP, PACE = range(8)

# How each of a lift's measures (lifts.MOVES) is said: its quantity (app.formatting), its words after the figure, and
# the gap that is close whatever the best is: 1 rep.
SAID = {"estimated_max": ("estimated_max", "", 0), "heaviest_weight": ("weight_kg", "", 0),
        "most_reps": ("reps", " in one set", 1), "least_help": ("weight_kg", " of help", 0),
        "longest_hold": ("seconds", "", 0), "heaviest_load": ("weight_kg", "", 0), "longest_distance": ("metres", "", 0)}

log_ = logging.getLogger(__name__)


@dataclass(frozen=True)
class Point:
    """One thing worth saying. of: the kind of the entry it is about. about: the thing itself, Back Squat, calories. text:
    the sentence, in the person's units. rank: its place in the order. figures: the numbers in it, unrounded and in the
    units they are kept in, for a card."""
    of: str
    about: str
    text: str
    rank: int
    figures: Mapping = field(default_factory=dict)


@dataclass(frozen=True)
class _Saved:
    """What is read of a call's entries of one kind: rows, the entries themselves; unsaid, the figures never brought up."""
    s: object
    user: User
    today: date
    units: object
    rows: list
    writes: Mapping[int, int]
    unsaid: Collection[str]

    def on(self, day: date) -> str:
        return formatting.day(day, self.today)

    def show(self, value, quantity: str) -> str:
        text = formatting.show(value, quantity, units=self.units)
        return f"{text} {formatting.counted(text, quantity)}" if quantity == "reps" else text

    def told(self, text: str) -> bool:
        return not subjects.quiet(text, self.unsaid)


# ================================================================ a workout

def _top(name: str, sets: Iterable[tuple]) -> dict | None:
    return lifts._top(lifts.best_kind(name), [tuple(x) for x in sets])


def _held_before(now: _Saved, session: LiftSession) -> dict[int, list]:
    """{exercise id: its sets} of a session as it was before this call, empty for one the call began. Each write of the call
    but the one that began it left a version of the session (common.keep_version), under the call's own id."""
    kept = fitness_store.Revision
    versions = list(now.s.scalars(select(kept.before).where(
        kept.user_id == now.user.id, kept.kind == lifts.KIND, kept.entry_id == session.id,
        kept.request_id == calllog.REQUEST_ID.get()).order_by(kept.id)))
    out: dict[int, list] = {}
    if versions and len(versions) >= now.writes[session.id]:
        for x in common.version_sets(json.loads(versions[0])["sets"]):
            out.setdefault(x[0], []).append(x[2:6])
    return out


def _raised(now: _Saved, session: LiftSession) -> list[str]:
    """The lifts of a session this call put a better figure in, in the order they were done."""
    before, sets = _held_before(now, session), {}
    for x in sorted(session.sets, key=lambda x: x.id):
        sets.setdefault((x.exercise_id, x.exercise.name), []).append((x.weight_kg, x.reps, x.time_s, x.distance_m))
    out = []
    for (exercise, name), held in sets.items():
        was, top = _top(name, before.get(exercise, ())), _top(name, held)
        up = top and (was is None or was["measure"] != top["measure"] or (
            top["value"] < was["value"] if lifts.MOVES[top["measure"]][1] == "down" else top["value"] > was["value"]))
        out += [name] if up else []
    return out


def _beaten_on(history, name: str, best: dict) -> date | None:
    """The day of the figure a best beat, the first day it was done. None for a best that goes by more than its figure: a
    hold at a weight, a load over a distance."""
    of = {"estimated_max": lambda x: metrics.epley(x[0], x[1]), "weight": lambda x: metrics.max_weight([x])}.get(best["kind"])
    if of is None:
        return None
    return next((day for _, day, sets in history.sets.get(name, ())
                        if any(value is not None and abs(value - best["previous"]) < 0.005 for value in map(of, sets))), None)


def _bests(now: _Saved, history, session: LiftSession, raised: Collection[str]) -> list[Point]:
    """The session's new bests in one sentence: one a lift, the first 2 lifts by name and the rest by their count. One a later
    workout has beaten since, as for a workout logged late, is no best now."""
    newest = {(name, *lifts.best_key(best)): best for name in raised for best in history["bests"].get(name, ())}
    of_lift = {best["exercise"]: best for best in reversed([*newest.values()]) if best["session_id"] == session.id}
    held = [of_lift[name] for name in raised if name in of_lift]
    if not held:
        return []
    def said(best: dict) -> str:
        day = _beaten_on(history, best["exercise"], best)
        return lifts.shown_best(best, now.units)["text"] + (f" on {now.on(day)}" if day else "")
    more = len(held) - 2
    more = f", and {formatting.show(more, 'count')} more {'lift' if more == 1 else 'lifts'}" if more > 0 else ""
    text = f"New best{'' if len(held) == 1 else 's'}: {'; '.join(map(said, held[:2]))}{more}."
    return [Point(lifts.KIND, held[0]["exercise"], text, BEST, {"bests": [
        {name: best[name] for name in ("exercise", "kind", "value", "previous")} for best in held]})]


def _against(now: _Saved, history, name: str, on: date) -> Point | None:
    """A lift of one day against its other days: better than them all, close to the best of them, or up on the last one before
    it. A best that history keeps none of, as the reps of a lift with no weight, is said here alone."""
    held = lifts.by_day(history, name, None, now.today)
    days, down = held["days"], held["better"] == "down"
    others = {day: value for day, value in days.items() if day != on}
    if on not in days or not others:
        return None
    value, best = days[on], (min if down else max)(others.values())
    quantity, words, step = SAID[held["measure"]]
    day, short = next(d for d, v in others.items() if v == best), (value - best if down else best - value)
    figures = {"exercise": name, "measure": held["measure"], "value": value, "best": best, "best_on": day}
    lift = f"{name}, by estimated max," if held["estimated"] else name
    at = f"{now.show(best, quantity)}{words} on {now.on(day)}"
    if short < 0:
        way = "down" if down else "up"
        return Point(lifts.KIND, name, f"New best: {name} {now.show(value, quantity)}{words}, {way} from "
                     f"{now.show(best, quantity)} on {now.on(day)}.", BEST, figures)
    if now.show(short, quantity) == now.show(0, quantity):
        return Point(lifts.KIND, name, f"{lift} is level with your best, {at}.", NEAR, figures)
    if short <= max(best * NEAR_PCT / 100, step):
        return Point(lifts.KIND, name, f"{lift} is {now.show(short, quantity)} short of your best, {at}.", NEAR, figures)
    last = max((d for d in others if d < on), default=None)
    up = last and (others[last] - value if down else value - others[last])
    if not last or up <= 0 or now.show(up, quantity) == now.show(0, quantity):
        return None
    return Point(lifts.KIND, name, f"{lift} is {now.show(up, quantity)} better than last time, "
                 f"{now.show(others[last], quantity)}{words} on {now.on(last)}.", UP,
                 {**figures, "last": others[last], "last_on": last})


def _workout(now: _Saved) -> list[Point]:
    out = []
    for session in now.rows:
        raised = _raised(now, session)
        if not raised:
            continue
        history = lifts.history(now.s, now.user.id, now.today, names=raised)
        on = metrics.on_or_before(session.date, now.today)
        bests = _bests(now, history, session, raised)
        out += bests
        if not bests:  # of several lifts, the one nearest to its best
            near = [point for name in raised if (point := _against(now, history, name, on))]
            out += sorted(near, key=lambda p: (p.rank, abs(p.figures["best"] - p.figures["value"]) / (p.figures["best"] or 1)))[:1]
        out += _goals(now, lifts.KIND, lambda g: g["exercise"] in raised)
    return out


# ================================================================ food

def _food(now: _Saved) -> list[Point]:
    """What today's targets have left, calories and protein in one sentence. With neither set, carbs and fat. Never of another
    day, whose end nobody waits for, and nothing with no target."""
    if not any(metrics.on_or_before(row.date, now.today) == now.today for row in now.rows):
        return []
    day = food.day_numbers(now.user, *food._day_rows(now.s, now.user.id, now.today),
                           targets.held(now.s, now.user, now.today).on(now.today))
    macros = {name: held for name, held in (day.get("macros") or {}).items() if held.get("left_g") is not None}
    of = [("calories", day["remaining_kcal"], day["target_kcal"], "kcal", "", 0)] if day["remaining_kcal"] is not None else []
    of += [(name, held["left_g"], held["target_g"], "grams", f" of {name}", held["entries_without"])
           for name, held in macros.items() if name == "protein" or not (of or "protein" in macros)]
    of = [row for row in of if now.told(f"{row[0]} target")]
    left, past = [], []
    for name, n, target, quantity, word, unknown in of:
        whole = f"{formatting.show(target, quantity)}{word}"
        if n > 0 or n == 0 and name != "protein":
            left.append(f"{'at most ' if unknown else ''}{formatting.show(n, quantity)}{word}")
        else:  # protein is a floor: more of it is no overrun
            past.append(f"your {whole} is done" if name == "protein" else f"{formatting.show(-n, quantity)} over your {whole}")
    parts = [f"{' and '.join(left)} left"] if left else []
    text = f"{', and '.join([*parts, *past])} today."
    return [Point(food.KIND, "today's targets", text[0].upper() + text[1:], LEFT, {
        "left": [{"of": name, "left": n, "target": target, "at_most": bool(unknown)}
                 for name, n, target, _, _, unknown in of]})] if of else []


# ================================================================ body weight and measurements

def _held_kg(now: _Saved) -> list[tuple[date, float]]:
    """(day, kg) of each weigh-in this call corrected, or replaced with a later one of its day, as it stood before."""
    kept = weight_store.history.c
    return [(date.fromisoformat(held["date"]), held["kg"]) for held in map(json.loads, now.s.scalars(select(kept.snapshot).where(
        kept.user_id == now.user.id, kept.request_id == calllog.REQUEST_ID.get())))]


def _scale_there(now: _Saved, g: dict, held: list, basis: str) -> Point | None:
    """The first weigh-in at or past a goal's target since the goal was chosen, when this call wrote it: a goal goes by its own
    figure (basis), which gets there days later, so the day itself is said. Read off the weigh-ins as they stand, so one that is
    deleted or corrected counts no more. At the target is by the figure the scale shows, in the person's unit."""
    if g["direction"] is None or g["status"] == "reached":
        return None
    since, target, lower = date.fromisoformat(g["start_date"]), g["target_value"], g["direction"] == "down"
    level = lambda kg: formatting.is_zero(kg - target, "weigh_in", units=now.units)  # noqa: E731
    there = lambda day, kg: metrics.on_or_before(day, now.today) >= since and (  # noqa: E731
        level(kg) or metrics.reached(kg, target, lower))
    mine = {row.id for row in now.rows}
    first = next((row for row in held if row.id in mine and there(row.date, row.kg)), None)
    if first is None or any(there(row.date, row.kg) for row in held if row.id not in mine) or any(
            there(*was) for was in _held_kg(now)):
        return None
    day = metrics.on_or_before(first.date, now.today)
    shows = f"The scale shows {now.show(first.kg, 'weigh_in')}" if day == now.today else \
        f"On {now.on(day)} the scale showed {now.show(first.kg, 'weigh_in')}"
    goal = "your goal weight" if level(first.kg) else f"past your goal weight of {now.show(target, 'weigh_in')}"
    return Point(weight.KIND, g["label"], f"{shows}, {goal}, for the first time since you chose it. Your {basis} is "
                 f"{_latest(now, g)}, and the goal counts as reached once that gets there.", SCALE_THERE,
                 {**_figures(g), "scale": first.kg, "scale_on": day})


def _weigh_in(now: _Saved) -> list[Point]:
    """An open goal of body weight has the word. With none, the pace of the smoothed weight."""
    held = body.weigh_ins(now.s, now.user.id, now.today)
    points = body.series([(row.date, row.kg) for row in held], now.today)
    to_go = [_scale_there(now, g, held, basis) or _to_go(now, weight.KIND, g, basis)
             for g in _open(now, lambda g: g["kind"] == "bodyweight") for basis in [_basis(g, points, now.today)]]
    pace = metrics.trend_rate(metrics.ewma(points, now.today), now.today)
    if to_go or pace is None:
        return to_go
    zero = formatting.is_zero(pace["per_week"], "weight_rate", units=now.units)
    a_week = f"{formatting.show(pace['per_week'], 'weight_change', units=now.units)} a week"
    return [Point(weight.KIND, "body weight", f"Your weight is {'steady' if zero else f'moving {a_week}'}, smoothed over the last "
                  f"{formatting.show(pace['days'], 'count')} days.", PACE, dict(pace))]


def _measured(now: _Saved) -> list[Point]:
    """A figure of every day, as sleep is, against its usual range. A tape measure against the one before."""
    out = []
    for kind in dict.fromkeys(row.kind for row in now.rows):
        out += _goals(now, measure.KIND, lambda g, kind=kind: g["measurement_kind"] == kind)
        days = {day.date: day.value for day in measure_store.days(now.s, now.user.id, kinds=(kind,), today=now.today)}
        on = max(metrics.on_or_before(row.date, now.today) for row in now.rows if row.kind == kind)
        word, usually = measurements.kind_word(kind), usual.usual(days, on, so_far=kind in measure.ADDING and on == now.today)
        if isinstance(usually, usual.Usual):
            if usually.side:
                out.append(Point(measure.KIND, word, f"{word} is {'above' if usually.side > 0 else 'below'} your usual "
                                 f"{measurements.shown(kind, usually.low)} to {measurements.shown(kind, usually.high)}, "
                                 f"by the last {formatting.show(usually.days, 'count')} days you logged.", UP,
                                 {"value": days[on], "low": usually.low, "high": usually.high, "days": usually.days}))
            continue
        last = max((day for day in days if day < on), default=None)
        if last is None or kind in EVERY_DAY:
            continue
        change = days[on] - days[last]
        was, is_now = measurements.shown_pair(kind, days[last], days[on])
        out.append(Point(measure.KIND, word, f"{word} is the same as on {now.on(last)}." if was == is_now else
                         f"{word} is {'up' if change > 0 else 'down'} {measurements.shown(kind, abs(change))} since "
                         f"{now.on(last)}, when it was {was}.", UP, {"value": days[on], "last": days[last], "last_on": last}))
    return out


EVERY_DAY = (*measure.ADDING, "sleep_hours", "resting_hr")  # one day against the one before says nothing of these


# ================================================================ cardio and climbs

def _cardio(now: _Saved) -> list[Point]:
    out = []
    for activity in dict.fromkeys(row.exercise for row in now.rows):
        mine = {row.id for row in now.rows if row.exercise_id == activity.id}
        done = cardio.sessions_of(now.s, now.user, activity, now.today)
        out += _furthest(now, activity, [c for c in done if c.id in mine], [c for c in done if c.id not in mine])
        out += _goals(now, cardio.KIND, lambda g, name=activity.name: g["exercise"] == name)
    week = cardio.week_minutes(now.s, now.user, now.today)
    target, minutes = week["target_minutes"], week["minutes"]
    done = target and minutes >= target
    if target and any(metrics.on_or_before(row.date, now.today) > now.today - timedelta(days=7) for row in now.rows):
        show = lambda n: formatting.show(n, "week_minutes")  # noqa: E731
        out.append(Point(cardio.KIND, "cardio this week", (
            f"{show(minutes)} of cardio in the last 7 days, {show(target - minutes)} short of your {show(target)}."
            if not done else f"Your {show(target)} of cardio for 7 days is done: {show(minutes)}."), LEFT if done else UP,
            dict(week)))
    return out


def _furthest(now: _Saved, activity, mine: list[CardioEntry], others: list[CardioEntry]) -> list[Point]:
    """The longest so far by its distance, or by its minutes where none has one, else the fastest over as long a distance."""
    far = any(c.distance_km for c in (*mine, *others))
    name, quantity = ("distance_km", "km") if far else ("minutes", "minutes")
    of = lambda c: getattr(c, name) or 0  # noqa: E731
    top, was = (max(rows, key=of, default=None) for rows in (mine, others))
    if was and of(was) and of(top) > of(was):
        return [Point(cardio.KIND, activity.name, f"Your longest {activity.name} so far, {now.show(of(top), quantity)}, up from "
                      f"{now.show(of(was), quantity)} on {now.on(was.date)}.", BEST,
                      {"measure": name, "value": of(top), "previous": of(was), "previous_on": was.date})]
    for run in (c for c in mine if c.distance_km):
        as_far = [c for c in others if c.distance_km and c.distance_km >= run.distance_km]
        was = min(as_far, key=cardio.exact_pace, default=None)
        if was and cardio.exact_pace(run) < cardio.exact_pace(was):
            pace = lambda c: (f"{now.show(c.minutes / c.distance_km, 'pace')} per "  # noqa: E731
                              f"{formatting.unit_word('distance', now.units)}")
            return [Point(cardio.KIND, activity.name, f"Your fastest {activity.name} of {now.show(run.distance_km, 'km')} or more "
                          f"so far, {pace(run)}. The fastest before was {pace(was)}, on {now.on(was.date)}.", BEST,
                          {"measure": "pace", "distance_km": run.distance_km, "minutes": run.minutes, "previous_on": was.date})]
    return []


def _climb(now: _Saved) -> list[Point]:
    """The hardest done so far, against the climbs done in the same scale."""
    Climb, out = fitness_store.ActivityClimb, []
    done = [(grades.place(c.scale, c.grade), c) for c in now.s.scalars(select(Climb).where(
        Climb.user_id == now.user.id, Climb.deleted_at.is_(None), Climb.completed.is_(True)))]
    mine = {row.id for row in now.rows}
    for scale in dict.fromkeys(at.scale for at, c in done if c.id in mine and at.step is not None):
        here = [(at, c) for at, c in done if at.scale == scale and at.step is not None]
        top, was = (max((x for x in here if (x[1].id in mine) is new), key=lambda x: x[0], default=None) for new in (True, False))
        if top and was and top[0] > was[0]:
            out.append(Point("climb", scale, f"{top[1].grade} is the hardest you have climbed so far, up from {was[1].grade}.",
                             BEST, {"scale": scale, "grade": top[1].grade, "previous": was[1].grade}))
    return out


# ================================================================ goals

def _open(now: _Saved, meant: Callable[[dict], bool]) -> list[dict]:
    """The open goals these entries are of, each with where the person is on it."""
    return [g for g in goals.open_numbers(now.s, now.user, now.today) if meant(g) and g["latest"] is not None]


def _goals(now: _Saved, of: str, meant: Callable[[dict], bool]) -> list[Point]:
    """What is left to each open goal these entries are of."""
    return [point for g in _open(now, meant) if (point := _to_go(now, of, g))]


def _to_go(now: _Saved, of: str, g: dict, basis: str = "") -> Point | None:
    """What is left to a goal. One of a grade has no amount left: its line says where it is. basis: the name of the figure it
    goes by, where that is not the entry just logged."""
    if g["status"] == "reached":
        return Point(of, g["label"], f"You have reached your goal, {g['label']}.", REACHED, _figures(g))
    if not goals.KINDS[g["kind"]].amount:
        return None
    by = f" by {now.on(date.fromisoformat(g['target_date']))}" if g["target_date"] else ""
    quantity = goals.goal_quantity(g["kind"], g["unit"])
    gap = goals.figure(abs(g["target_value"] - g["latest"]), "time_gap" if quantity == "goal_time" else quantity,
                       _close(now, g), now.units)
    read = f", from your {basis} of {_latest(now, g)}" if basis else ""
    return Point(of, g["label"], f"{gap} to go to your goal, {g['label']}{by}{read}.", TO_GO, _figures(g))


def _figures(g: dict) -> dict:
    return {name: g[name] for name in ("goal_id", "latest", "target_value", "target_date", "status", "vs_plan")}


def _close(now: _Saved, g: dict) -> bool:
    """Whether what is left would show as 0: then a goal's figures are shown one step finer, as 0 left is a goal reached."""
    return formatting.is_zero(g["target_value"] - g["latest"], goals.goal_quantity(g["kind"], g["unit"]), units=now.units)


def _latest(now: _Saved, g: dict) -> str:
    return goals.figure(g["latest"], goals.goal_quantity(g["kind"], g["unit"]), _close(now, g), now.units)


def _basis(g: dict, points: list, today: date) -> str:
    """The name of the figure a goal goes by, as the goals have it: smoothed trend."""
    since = goals.KINDS[g["kind"]].since[goals.now_basis(g["kind"], points, today)]
    return since.partition(",")[0].removeprefix("the ")


# ================================================================ the answer

READERS: Mapping[str, tuple[type, Callable[[_Saved], list[Point]]]] = {
    lifts.KIND: (LiftSession, _workout),
    food.KIND: (food.FoodEntry, _food),
    weight.KIND: (body.Weight, _weigh_in),
    measure.KIND: (measure_store.Event, _measured),
    cardio.KIND: (CardioEntry, _cardio),
    "climb": (fitness_store.ActivityClimb, _climb),
}


def _written(rows: Iterable[dict]) -> dict[str, dict[int, int]]:
    """{kind: {entry id: how many of the rows wrote it}} of an answer's rows, without what was there already, what waits and
    what an edit left as it was."""
    out: dict[str, dict[int, int]] = {}
    for row in rows:
        if (row.get("kind") not in READERS or row.get("duplicate") or row.get("waiting") or "error" in row
                or row.get("changed") in (False, [])):
            continue
        held = out.setdefault(row["kind"], {})
        for entry in filter(None, row.get("ids") or [row.get("id")]):
            held[entry] = held.get(entry, 0) + 1
    return out


def points(s, user: User, rows: Iterable[dict], today: date) -> list[Point]:
    unsaid, out = memory.unsaid(s, user.id, today), []
    for kind, writes in _written(rows).items():
        model, read = READERS[kind]
        entries = list(s.scalars(select(model).where(model.user_id == user.id, model.id.in_(writes), model.deleted_at.is_(None))
                                 .order_by(model.id)))
        if entries:
            out += read(_Saved(s, user, today, users.units_for(user), entries, writes, unsaid))
    return sorted((p for p in out if not subjects.quiet(p.text, unsaid)), key=lambda p: p.rank)


def said(found: Iterable[Point]) -> list[str]:
    """The sentences to say of these points: the best of each kind of entry first, then the next best of any, MOST in all, in
    the order of their rank."""
    found = list(found)
    first = {p.of: p for p in reversed(found)}
    picked = [p for p in found if first[p.of] is p] + [p for p in found if first[p.of] is not p]
    return [p.text for p in sorted(picked[:MOST], key=lambda p: p.rank)]


def beside(user_id: int, out: dict) -> dict:
    rows = out.get("results") or [out]
    if "error" in out or not _written(rows):
        return {}
    try:
        told = page_reads._open(user_id, lambda s, user, today: said(points(s, user, rows, today)))
    except Exception as error:  # noqa: BLE001 - what was logged is logged, and its answer is whole without this
        log_.error("What a log means could not be read: %s.", type(error).__name__)
        return {}
    return {WORTH_SAYING: told} if isinstance(told, list) and told else {}
