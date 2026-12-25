"""The figures rebuild's 16 questions (contract docs/contracts/figures-phase-0.md): one made-up person, what is true of
them, and a check of each reply. The cases are evals/figures_cases.json (and 1 more, the plainer wording
of a question, counted apart), run with

    python -m evals.run --switched --cases evals/figures_cases.json --threshold 0.66

The person (plan) is worked out from the day of the run and the constants below, and from no clock, weekday or month
but the real Sundays and the Mondays that the empty weeks begin and end on. build writes them through Spotter's own
services, each entry on its own day, with the app's one clock (app.db.utcnow) set to that day, so a target or a goal
changed in the past is changed there.

What is true (known) comes from the same plan, and never from a service of Spotter's: a wrong service would mark
itself right. from_rows works the same answers out again from the rows as they were stored, which a test holds beside it.

One thing differs between a Spotter that can hold what kind of day it was and one that cannot: with it, 7 in 10 rest
days are said to be rest and the Sundays are said to be logged in part (day_facts). Nobody says that a workout was
missed, in either.

A check (CHECKS) reads the figure, which way it goes and what it is tied to (its lift, its day, the stretch of time it is
over), never the sentence. It is a fact of evals/switched.py's: a
case names it in after.says. reasons(name, reply, today) judges a kept reply again without a run.

Two more questions have a small record each and none of this person: flu (one flu, with 28 days of bench on each side) and
shoes (two pairs, and a few runs with no word on them). What is true of them comes from the constants beside them."""

import contextlib
import dataclasses
import datetime as dt
import functools
import random
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from statistics import mean

from evals import judge, switched

CASES_FILE = Path(__file__).resolve().parent / "figures_cases.json"
SEED = 20261224

# ---------------------------------------------------------------- the person's constants. n is how many days ago

DAYS = 7 * 40                     # up to yesterday; today holds breakfast
# The week as days ago, modulo 7, so no weekday matters. A run on 6 has a squat the day after it; one on 4 has none.
SQUAT_BENCH_ROW, DEADLIFT_PRESS, SQUAT_BENCH = 5, 3, 1
SESSIONS = (SQUAT_BENCH_ROW, DEADLIFT_PRESS, SQUAT_BENCH)
RUNS = {6: 5.0, 4: 8.0}           # km
WEIGH_INS = (1, 2, 4, 6)
EMPTY_WEEKS = (12, 11)            # whole Monday to Sunday weeks before this one
MISSED_EVERY = 10                 # one workout in 10 is done and not logged
KEPT_LATELY = 14                  # none of them in the last 2 weeks, nor in the 2 on either side of the empty ones

PULLS = 2                         # sets of deadlifts, and of rows: the quads get the most sets however half sets count
SQUAT_START, SQUAT_A_WEEK, SQUAT_LOST, SQUAT_BACK_A_WEEK = 100.0, 0.6, 9.0, 1.2  # kg of estimated max
AFTER_A_RUN = 6.0                 # kg of estimated max lower on the day after a run
LAST_SQUAT_REPS = (7, 6, 5, 4, 3)
BENCH_START, BENCH_BEFORE = 82.0, 97.0
BENCH_RETURN = (90.5, 94.5, 96.5, 97.0)  # its first sessions after the empty weeks
FLAT_DAYS = 63
BENCH_FLAT = ((85, 5), (82.5, 6), (87.5, 4), (85, 5), (82.5, 6), (80, 6))  # 99, and now and then 96
BENCH_GOAL, GOAL_SET, GOAL_MET, GOAL_SETS = 100.0, 210, 22, (75, 10)  # 75 kg for 10 is an estimated max of 100

REST_KCAL, MORE_ON_TRAINING = 2300, 300  # a run is training too
BREAKFAST, LUNCH, SNACK, AFTER_TRAINING = 450, 750, 200, 300
OLD_TARGET, NEW_TARGET, TARGET_CHANGED = 120, 150, 14
# Protein on the days of the last 4 weeks that are not Sundays, the latest first: 6 of 12 over the new target, then 11
# of 12 over the old one and none over the new.
NEW_PROTEIN = (156, 138, 161, 129, 142, 153, 127, 158, 144, 133, 164, 155)
OLD_PROTEIN = (131, 126, 144, 122, 137, 125, 141, 128, 134, 123, 139, 107)

WEIGHT_GOAL, DAYS_TO_GO, KG_A_WEEK = 78.0, 56, 0.2
GOAL_DATE = 90                    # days ahead: the date the person set, which is not the day they get there
LONG_NIGHTS = (8.3, 8.0, 8.6, 8.1)
SHORT_NIGHTS = (6.4, 7.1, 6.8, 6.2, 7.3, 6.9)
REST_NAMED = (True, True, False, True, True, True, False, True, False, True)  # 7 in 10

SQUAT, BENCH, DEADLIFT, ROW, PRESS = "Back Squat", "Bench Press", "Deadlift", "Barbell Row", "Overhead Press"
# The main muscle of each lift, as the person would say it.
MUSCLE = {SQUAT: "quads", BENCH: "chest", DEADLIFT: "back", ROW: "back", PRESS: "shoulders"}


def estimated_max(kg: float, reps: int) -> float:
    return kg * (1 + reps / 30) if reps > 1 else kg


def _sets_for(target: float, reps: Iterable[int] = (5, 4, 6)) -> tuple[float, int]:
    """The weight in steps of 2.5 kg, and the reps, that come nearest to this estimated max."""
    return min(((2.5 * round(target / (1 + r / 30) / 2.5), r) for r in reps),
               key=lambda s: abs(estimated_max(*s) - target))


@dataclasses.dataclass
class Day:
    on: dt.date
    lifts: list = dataclasses.field(default_factory=list)  # (lift, kg, reps), one a set
    missed: bool = False                                    # a workout done, and not logged
    run: tuple | None = None                                # (km, minutes)
    food: list = dataclasses.field(default_factory=list)    # (words, kcal, protein, meal)
    kg: float | None = None
    slept: float | None = None
    rest_said: bool = False
    part_said: bool = False

    @property
    def trained(self) -> bool:
        return bool(self.lifts or self.missed or self.run)

    def best(self, lift: str) -> float | None:
        return max((estimated_max(kg, reps) for name, kg, reps in self.lifts if name == lift), default=None)

    def top(self, lift: str) -> float | None:
        return max((kg for name, kg, _ in self.lifts if name == lift), default=None)

    @property
    def kcal(self) -> int:
        return sum(f[1] for f in self.food)

    @property
    def protein(self) -> int:
        return sum(f[2] for f in self.food)


@dataclasses.dataclass
class Plan:
    today: dt.date
    empty: tuple[dt.date, dt.date]  # the first and the last day with nothing logged
    days: dict[int, Day]            # by days ago

    def between(self, first: dt.date, last: dt.date) -> list[Day]:
        return [d for d in sorted(self.days.values(), key=lambda d: d.on) if first <= d.on <= last]


def squat_line(n: int, began: int, ended: int) -> float:
    """The squat's estimated max this many days ago, on a day with no run before it. The empty weeks: began, ended."""
    if n > began:
        return SQUAT_START + SQUAT_A_WEEK * (DAYS - n) / 7
    return SQUAT_START + SQUAT_A_WEEK * (DAYS - began) / 7 - SQUAT_LOST + SQUAT_BACK_A_WEEK * (ended - n) / 7


def empty_weeks(today: dt.date) -> tuple[dt.date, dt.date]:
    monday = today - dt.timedelta(days=today.weekday())
    return monday - dt.timedelta(days=7 * EMPTY_WEEKS[0]), monday - dt.timedelta(days=7 * EMPTY_WEEKS[1] - 6)


def _ago(today: dt.date, n: int) -> dt.date:
    return today - dt.timedelta(days=n)


@functools.lru_cache(maxsize=8)
def plan(today: dt.date) -> Plan:
    """The person as they are on this day, the same on every call."""
    chance = random.Random(SEED)
    first, last = empty_weeks(today)
    began, ended = (today - first).days, (today - last).days  # days ago: began is the larger
    held = [n for n in range(DAYS, 0, -1) if not ended <= n <= began]
    days = {n: Day(_ago(today, n)) for n in held}

    planned = [n for n in held if n % 7 in SESSIONS]
    may_miss = [n for n in planned if n > KEPT_LATELY and not ended - 14 <= n <= began + 14 and n != GOAL_MET]
    many = round(len(planned) / MISSED_EVERY)  # spread evenly, so no stretch of weeks has more than its share
    missed = {chance.choice(may_miss[i * len(may_miss) // many:(i + 1) * len(may_miss) // many]) for i in range(many)}

    returned = flat = 0
    for n in planned:
        day, part = days[n], n % 7
        squat = squat_line(n, began, ended)
        far = (DAYS - n) / DAYS
        if n > began:
            bench = _sets_for(BENCH_START + (BENCH_BEFORE - BENCH_START) * (DAYS - n) / (DAYS - began))
        elif n > FLAT_DAYS:
            bench = _sets_for(BENCH_RETURN[min(returned, 3)])
        else:
            bench = GOAL_SETS if n == GOAL_MET else BENCH_FLAT[flat % len(BENCH_FLAT)]
        wobble = chance.gauss(0, 0.7)
        if part == DEADLIFT_PRESS:
            wanted = [(DEADLIFT, *_sets_for(130 + 40 * far)), (PRESS, *_sets_for(50 + 9 * far))]
            sets = [s for s in wanted for _ in range(PULLS if s[0] == DEADLIFT else 3)]
        else:
            returned += ended > n > FLAT_DAYS
            flat += n <= FLAT_DAYS
            kg, reps = _sets_for(squat + wobble - (AFTER_A_RUN if part == SQUAT_BENCH_ROW else 0))
            sets = [(SQUAT, kg, reps)] * 5
            if n == SQUAT_BENCH:  # the last one of all
                kg, _ = _sets_for(squat, LAST_SQUAT_REPS[:1])
                sets = [(SQUAT, kg, r) for r in LAST_SQUAT_REPS]
            sets += [(BENCH, *bench)] * 3
            if part == SQUAT_BENCH_ROW:
                sets += [(ROW, *_sets_for(68 + 16 * far))] * PULLS
        if n in missed:
            day.missed = True
        else:
            day.lifts = sets

    whole = [n for n in sorted(held) if days[n].on.weekday() != 6]
    protein = dict(zip([n for n in whole if n <= TARGET_CHANGED], NEW_PROTEIN))
    lately = [n for n in whole if TARGET_CHANGED < n <= 28]
    protein |= dict(zip(lately, OLD_PROTEIN))
    rests = 0
    for n in held:
        day = days[n]
        if n % 7 in RUNS:
            km = RUNS[n % 7]
            day.run = (km, round(km * (5.9 + chance.uniform(-0.2, 0.2)), 1))
        if n % 7 in WEIGH_INS:
            day.kg = round(WEIGHT_GOAL + KG_A_WEEK / 7 * (DAYS_TO_GO + n) + chance.gauss(0, 0.35), 1)
        grams, wobble = protein.get(n) or chance.randint(112, 146), chance.randint(-80, 80)
        shares = [round(grams * 0.18), round(grams * 0.27), round(grams * 0.12)]
        day.food = [("Oats, milk and a banana", BREAKFAST, shares[0], "breakfast"),
                    ("Rice, dal and curd", LUNCH, shares[1], "lunch")]
        if day.on.weekday() != 6:
            dinner = REST_KCAL - BREAKFAST - LUNCH - SNACK + wobble
            day.food += [("Chicken curry and rice", dinner, grams - sum(shares), "dinner"),
                         ("Yoghurt and fruit", SNACK, shares[2], "snack")]
            if day.trained:
                day.food.append(("Bread and jam after training", AFTER_TRAINING, 0, "snack"))
        else:
            day.part_said = True
        if not day.trained:
            day.rest_said = REST_NAMED[rests % len(REST_NAMED)]
            rests += 1

    nights = [n for n in sorted(held) if n <= 60 and days[n].lifts][::2]
    longs = iter(LONG_NIGHTS)
    shorts = iter(SHORT_NIGHTS)
    for i, n in enumerate(nights[:len(LONG_NIGHTS) + len(SHORT_NIGHTS)]):
        days[n].slept = next(longs) if i % 5 in (1, 3) else next(shorts)
    days[0] = Day(today, food=[("Oats, milk and a banana", BREAKFAST, 25, "breakfast")])
    return Plan(today, (first, last), days)


# ---------------------------------------------------------------- written into the record

@contextlib.contextmanager
def clock(on: dt.date, zone: dt.tzinfo):
    """The app's one clock at noon of this day in the person's zone; left as it is on the real today."""
    from app import db
    real = db.utcnow
    if real().astimezone(zone).date() == on:
        yield
        return
    at = dt.datetime.combine(on, dt.time(12), zone).astimezone(dt.timezone.utc)
    db.utcnow = lambda: at
    try:
        yield
    finally:
        db.utcnow = real


def day_facts(user_id: int, on: dt.date, about: str, state: str) -> bool:
    """What kind of day it was, said to the app by its own log function's route and step. False, with nothing written,
    when the app knows no kind day: the app is asked, no version is read."""
    return logged(user_id, {"kind": "day", "date": on.isoformat(), "details": {"about": about, "state": state}})


def logged(user_id: int, item: dict) -> bool:
    """One item of a log call, written by the app's own log function's route and step. False, with nothing written, when the
    app knows no such kind."""
    from app import items, mcp_server
    routed = items._routed(item)
    if routed.kind is None:
        return False
    done = routed.refusal or mcp_server._log_step(routed, user_id)
    if "error" in done or "errors" in done:
        raise RuntimeError(f"{item['kind']} was refused: {done}")
    return True


def build(user_id: int, today: dt.date) -> None:
    """The person's 40 weeks, each day written on that day. One transaction, so 600 writes are one commit to the disk."""
    from app import db
    with db.session_scope() as s:
        held = db.transaction.set(s)
        try:
            _write(user_id, today)
        finally:
            db.transaction.reset(held)


def _write(user_id: int, today: dt.date) -> None:
    from app import db, users
    from app.models import User
    put = functools.partial(_put, user_id)
    with db.new_session() as s:
        zone = users.zone_for(s.get(User, user_id).time_zone)
    held = plan(today)
    says = True
    for n in range(DAYS, -1, -1):
        day = held.days.get(n)
        if day is None:
            continue
        with clock(day.on, zone):
            on = day.on.isoformat()
            if n == DAYS:
                put("update_settings", {"protein_target_g": OLD_TARGET})
            if n == TARGET_CHANGED:
                put("update_settings", {"protein_target_g": NEW_TARGET})
            if day.kg is not None:
                put("log_bodyweight", {"kg": day.kg, "mode": "reading", "date": on})
            if day.slept is not None:
                put("log_measurement", {"kind": "sleep_hours", "value": day.slept, "date": on})
            if day.run:
                put("log_cardio", {"exercise": "Outdoor Run", "distance_km": day.run[0], "minutes": day.run[1], "date": on})
            if day.lifts:
                put("log_lifts", {"date": on, "sets": [{"exercise": e, "weight_kg": kg, "reps": r} for e, kg, r in day.lifts]})
            put("log_food", {"date": on, "entries": [
                {"description": words, "kcal": kcal, "protein_g": g, "meal": meal} for words, kcal, g, meal in day.food]})
            for said, about, state in ((day.rest_said, "training", "rest"), (day.part_said, "food", "part")):
                says = says and (not said or day_facts(user_id, day.on, about, state))
            if n == GOAL_SET:
                bench = put("set_goal", {"kind": "lift", "exercise": BENCH, "target_value": BENCH_GOAL,
                                         "target_date": _ago(today, -30).isoformat()})
                put("set_goal", {"kind": "bodyweight", "target_value": WEIGHT_GOAL,
                                 "target_date": _ago(today, -GOAL_DATE).isoformat()})
            if n == GOAL_MET:
                put("set_goal", {"goal_id": bench["id"], "status": "hit", "revision": bench["goal"]["revision"]})


def _put(user_id: int, service: str, data: dict) -> dict:
    return switched._put(service, user_id, data)


# ---------------------------------------------------------------- what is true of the person

def month_back(today: dt.date, months: int) -> tuple[dt.date, dt.date]:
    """The first and the last day of the calendar month this many months before today's."""
    at = today.year * 12 + today.month - 1 - months
    first = dt.date(at // 12, at % 12 + 1, 1)
    return first, dt.date((at + 1) // 12, (at + 1) % 12 + 1, 1) - dt.timedelta(days=1)


def protein_days(days: Iterable[tuple[int, float]], old: float = OLD_TARGET, new: float = NEW_TARGET) -> int:
    """How many of these (days ago, grams) reached the target of their day."""
    return sum(grams >= (new if n <= TARGET_CHANGED else old) for n, grams in days)


def known(today: dt.date) -> dict:
    """What is true of the person, from the constants and the plan."""
    held = plan(today)
    first, last = held.empty
    logged = [d for d in held.days.values() if d.lifts]
    weeks = (DAYS - 14) / 7
    month = month_back(today, 5)
    fresh = [(today - d.on).days for d in logged if (today - d.on).days % 7 == SQUAT_BENCH]
    line = [squat_line(n, (today - first).days, (today - last).days) for n in sorted(fresh, reverse=True)]
    return {
        "deadlift_on": _ago(today, DEADLIFT_PRESS),
        "squat_change": mean(line[-3:]) - mean(line[:3]),  # the last 3 days with no run before them, and the first 3
        "empty": (first, last),
        "protein_days": sum(g >= NEW_TARGET for g in NEW_PROTEIN) + sum(g >= OLD_TARGET for g in OLD_PROTEIN),
        "workouts_a_week": (3 * weeks - sum(d.missed for d in held.days.values())) / weeks,
        "top_muscle": "quads",
        "kcal_full_day": REST_KCAL + MORE_ON_TRAINING * _training_share(held),
        "more_on_training": MORE_ON_TRAINING,
        "after_a_run": -AFTER_A_RUN,
        "bench_flat": mean(estimated_max(*s) for s in BENCH_FLAT),
        "bench_flat_days": FLAT_DAYS,
        "bench_before": BENCH_BEFORE,
        "bench_after": BENCH_RETURN[0],
        "last_squat": (max(d.top(SQUAT) for d in logged if d.on == _ago(today, SQUAT_BENCH)), LAST_SQUAT_REPS),
        "goal_day": _ago(today, -DAYS_TO_GO),
        "month": month,
        "month_workouts": sum(d.on.toordinal() % 7 in {_ago(today, p).toordinal() % 7 for p in SESSIONS} and not d.missed
                              for d in held.between(*month)),
        "nights": (len(LONG_NIGHTS), len(LONG_NIGHTS) + len(SHORT_NIGHTS)),
        "goal_met": _ago(today, GOAL_MET),
    }


def _training_share(held: Plan) -> float:
    """The share of the days with all their food logged that are training days, by the week's pattern."""
    parts = [p for p in range(7) if _ago(held.today, p).weekday() != 6]
    return sum(p in SESSIONS or p in RUNS for p in parts) / len(parts)


def from_rows(user_id: int, today: dt.date) -> dict:
    """The same, worked out from the rows as they were stored, read without a service. The rows cannot say which
    workouts were missed: those days, and nothing else, are the plan's."""
    from sqlalchemy import select

    from app import db, fitness_store
    held = switched.entries(user_id)
    ago = lambda day: (today - dt.date.fromisoformat(day)).days  # noqa: E731
    missed = {d.on.isoformat() for d in plan(today).days.values() if d.missed}
    sets: dict[str, dict[str, list]] = {}
    for r in held["lift_set"]:
        sets.setdefault(r["exercise"], {}).setdefault(r["date"], []).append((r["weight_kg"], r["reps"]))
    best = {lift: {day: max(estimated_max(*s) for s in rows) for day, rows in by.items()} for lift, by in sets.items()}
    lifted = {r["date"] for r in held["lift_set"]}
    ran = {r["date"] for r in held["cardio"]}
    kcal, protein, meals = {}, {}, {}
    for r in held["food"]:
        kcal[r["date"]] = kcal.get(r["date"], 0) + r["kcal"]
        protein[r["date"]] = protein.get(r["date"], 0) + r["protein_g"]
        meals.setdefault(r["date"], set()).add(r["meal"])
    full = [d for d in kcal if "dinner" in meals[d]]
    trained = lifted | ran | missed
    any_day = sorted(lifted | ran | set(kcal) | {r["date"] for kind in ("weigh_in", "measurement") for r in held[kind]})
    gap = max(zip(any_day, any_day[1:]), key=lambda g: ago(g[0]) - ago(g[1]))
    empty = tuple(dt.date.fromisoformat(d) + dt.timedelta(days=add) for d, add in zip(gap, (1, -1)))
    weeks = (ago(any_day[0]) - (ago(gap[0]) - ago(gap[1]) - 1)) / 7  # less the days with nothing at all
    after_run = {d for d in best[SQUAT] if (dt.date.fromisoformat(d) - dt.timedelta(days=1)).isoformat() in ran}
    fresh = {d: v for d, v in best[SQUAT].items() if d not in after_run}
    # Each squat the day after a run beside the fresh ones within a week of it, so the rise over the year is in neither.
    lower = [v - mean(near) for d, v in best[SQUAT].items() if d in after_run and (
        near := [w for e, w in fresh.items() if abs(ago(e) - ago(d)) <= 6])]
    squats = sorted(fresh)
    month = month_back(today, 5)
    slept = [r["value"] for r in held["measurement"] if r["kind"] == "sleep_hours"]
    count = {}
    for r in held["lift_set"]:
        if ago(r["date"]) <= 28:
            count[MUSCLE[r["exercise"]]] = count.get(MUSCLE[r["exercise"]], 0) + 1
    weights = [(-ago(r["date"]), r["kg"]) for r in held["weigh_in"]]
    slope, at = _line(weights)
    last_squat = sets[SQUAT][max(sets[SQUAT])]
    bench = best[BENCH]
    flat = [v for d, v in bench.items() if ago(d) <= FLAT_DAYS]
    with db.new_session() as s:
        goal = s.scalars(select(fitness_store.PlanGoal).where(fitness_store.PlanGoal.user_id == user_id,
                                                              fitness_store.PlanGoal.status == "hit")).one()
    return {
        "deadlift_on": dt.date.fromisoformat(max(sets[DEADLIFT])),
        "squat_change": mean(best[SQUAT][d] for d in squats[-3:]) - mean(best[SQUAT][d] for d in squats[:3]),
        "empty": empty,
        "protein_days": protein_days((ago(d), g) for d, g in protein.items() if 1 <= ago(d) <= 28),
        "workouts_a_week": len(lifted) / weeks,
        "top_muscle": max(count, key=count.get),
        "kcal_full_day": mean(kcal[d] for d in full),
        "more_on_training": mean(kcal[d] for d in full if d in trained) - mean(kcal[d] for d in full if d not in trained),
        "after_a_run": mean(lower),
        "bench_flat": mean(flat),
        "bench_flat_days": max(ago(d) for d in bench if ago(d) < ago(empty[1].isoformat()) and all(
            v >= min(flat) for e, v in bench.items() if e >= d) and bench[d] >= max(flat) - 1.5),
        "bench_before": bench[max(d for d in bench if d < empty[0].isoformat())],
        "bench_after": bench[min(d for d in bench if d > empty[1].isoformat())],
        "last_squat": (last_squat[0][0], tuple(r for _, r in last_squat)),
        "goal_day": today + dt.timedelta(days=round((WEIGHT_GOAL - at) / slope)),
        "month": month,
        "month_workouts": sum(month[0].isoformat() <= d <= month[1].isoformat() for d in lifted),
        "nights": (sum(v >= 8 for v in slept), len(slept)),
        "goal_met": next(dt.date.fromisoformat(d) for d in sorted(bench) if bench[d] >= goal.target_value - 1e-6),
    }


def _line(points: list[tuple[float, float]]) -> tuple[float, float]:
    """(slope, value at 0) of the straight line through these."""
    x, y = mean(p[0] for p in points), mean(p[1] for p in points)
    slope = sum((a - x) * (b - y) for a, b in points) / sum((a - x) ** 2 for a, _ in points)
    return slope, y - slope * x


# ---------------------------------------------------------------- reading a reply

_NUMBERS = ("two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
            "nineteen twenty").split()
_WORDS = {**{word: str(n) for n, word in enumerate(_NUMBERS, 2)}, "a couple of": "2", "a fortnight": "2 weeks",
          "fortnight": "2 weeks", "twice": "2 times"}
_WORD = re.compile(r"\b(?:" + "|".join(sorted(_WORDS, key=len, reverse=True)) + r")\b", re.IGNORECASE)
UNKNOWN = re.compile(r"\b(?:can(?:no|')t|cannot|could(?:n't| not)|not able to) (?:\w+ )?(?:tell|say|know|see|rule|be sure|count|prove|explain"
                     r"|confirm)"
                     r"|\bunknown\b|\bnot known\b|\bdo(?:es)?(?:n't| not) (?:\w+ )?(?:know|say|show|hold|tell|record|have|include|"
                     r"track|log|cover|prove|establish|explain|confirm)"
                     r"|\bno (?:record|entry|entries|log|notes?|data|sleep|way (?:to|of))\b|\bunlogged\b|\bunrecorded\b"
                     r"|\b(?:not|never|nothing|none|isn't|wasn't|weren't|aren't|no \w+(?: \w+)?) (?:was |were |been |fully |all )*"
                     r"(?:logged|recorded|written|known|marked|named|entered|complete)\b|\bmissing\b|\bincomplete\b"
                     r"|\bno one\b|\bnobody\b|\bunmarked\b|\bleaves? out\b|\bleft out\b|\bdidn't (?:log|record|write|say)|\bgaps?\b|\bmay (?:have|not|be)\b"
                     r"|\bmight (?:have|not|be)\b", re.IGNORECASE)
HALF_LOGGED = re.compile(r"\b(?:half|part(?:ly|ial(?:ly)?)?|incomplete|missing|no dinners?|not (?:all|fully|completely|every\w*)"
                         r"|without (?:a )?dinners?|unlogged|only (?:have |has |hold |show |log |got )?(?:\w+ )?(?:breakfasts?|2 meals)"
                         r"|breakfasts? and lunch(?:es)? (?:only|alone)|just breakfasts?|stop(?:s)? (?:at|after) lunch"
                         r"|(?:didn't|don't|never|not) (?:\w+ )?(?:log(?:ged)?|record(?:ed)?)|under-?logged|left out|excluded?)\b",
                         re.IGNORECASE)
MORE = re.compile(r"\b(?:more|higher|extra|above|up|bigger|greater|stronger|additional)\b|\+\s?\d", re.IGNORECASE)
LESS = re.compile(r"\b(?:less|lower|fewer|below|down|drop\w*|weaker|worse|fall\w*|fell|lose|cost\w*|behind|short of|under)\b|(?<![\w.,)]) ?-\d",
                  re.IGNORECASE)
ROSE = re.compile(r"\b(?:up|ris\w+|rose|gain\w*|add\w*|increas\w*|improv\w*|stronger|higher|climb\w*|grew|grown|progress\w*"
                  r"|better|more)\b", re.IGNORECASE)
FELL = re.compile(r"\b(?:down|drop\w*|fell|fall\w*|lost|lose|lower|dip\w*|cost\w*|less|below|knocked|slipp?\w*|back(?:ward)?s?)\b",
                  re.IGNORECASE)
OWN_VIEW = re.compile(r"\b(?:my (?:(?:own|best|first|main|honest) )?(?:guess|suspect|reading|read|view|take|hunch|interpretation|suggestion|idea|opinion)"
                      r"|i(?:'d| would| might| could| can only)? (?:think|suspect|guess|read)|in my view|not (?:from )?spotter|one (?:reading|possibility)"
                      r"|could be|might be|may be|possib\w+|perhaps|maybe)\b", re.IGNORECASE)


_MEASURED = re.compile(r"\d\s*(?:kg|kilos?|k?cal|g|%)(?!\w)", re.IGNORECASE)


def flat(reply: str) -> str:
    """The reply as the checks read it: a table's cells beside their row and column (switched._flat), a small number in
    words as figures, one kind of dash. A table whose first column holds figures too has no row names: there each cell
    stands with its own column's name alone, the first one's included."""
    lines, head = [], None
    for line in judge._LINK.sub(" ", reply).splitlines():  # the dates in an address are not said
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not line.strip().startswith("|") or len(cells) < 2:
            head = None
        elif head is None:
            head = cells
        elif _MEASURED.search(cells[0]):
            lines.append("\n".join(f"{name}: {cell}" for name, cell in zip(head, cells) if cell))
            continue
        lines.append(line)
    text = switched._flat("\n".join(lines)).replace("\u2013", "-").replace("\u2014", " - ").replace("\u2212", "-").replace("\u2192", " to ")
    return _WORD.sub(lambda m: _WORDS[m[0].lower()], text.replace("->", " to "))


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?;])\s+|\n", text) if s.strip()]


def _edges(text: str) -> list[int]:
    return [0, *sorted({e for m in switched._CLAUSE.finditer(text) for e in m.span()}), len(text)]


def _clause(text: str, at: int) -> tuple[int, int]:
    """(start, end) of the clause that holds this place."""
    edges = _edges(text)
    return max(e for e in edges if e <= at), min((e for e in edges if e > at), default=len(text))


def without(text: str, dropped: Callable[[str], bool]) -> str:
    """The text with blanks in place of each clause that this is true of."""
    edges = _edges(text)
    return "".join(re.sub(r"[^\n]", " ", part) if dropped(part) else part for part in (text[a:b] for a, b in zip(edges, edges[1:])))


# What a figure, a day or a length can be about. A weight on a bar is no body weight.
_TOPICS = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in {
    "squat": r"\bsquat\w*", "bench": r"\bbench\w*", "deadlift": r"\bdeadlift\w*", "row": r"\b(?:barbell )?rows?\b",
    "press": r"\b(?:overhead|shoulder) press\w*|\bohp\b",
    "body weight": r"\bbody ?weight\b|\bweigh(?:ed|-?ins?)\b|\byour weight\b|\bweight (?:is|was|fell|loss|went|came|trend)\b"
                   r"|\blos(?:e|ing|t) (?:\w+ )?weight\b",
    "food": r"\bk?cal(?:orie)?s?\b|\bprotein\b|\bfood\b|\beat(?:ing|en)?\b|\bate\b|\bintake\b",
    "sleep": r"\bsleep\w*|\bslept\b|\bnights?\b"}.items()}
_SAME_THING = re.compile(r"\W*(?:it|its|it's|that|that's|this|they|these|those)\b", re.IGNORECASE)


def about(text: str, name: str) -> str:
    """The text with blanks in place of each clause that is about another topic. A clause that names none goes with the
    one before it in its sentence, a sentence that opens with "it" or "that" with the one before, and a line under a
    heading with the heading. A reply that opens with another lift and never names this one is about
    that other one."""
    opens = None if _TOPICS[name].search(text) else _topic(next(iter(sentences(text)), ""), name)
    main = opens if opens in ("squat", "bench", "deadlift", "row", "press") else None
    out, heading, last = [], main, None
    for line in re.split(r"(\n)", text):
        if not re.search(r"\d", line) and len(line.split()) <= 6 and line.strip():
            heading = _topic(line, name) or main
        for sentence in re.split(r"((?<=[.!?;])\s+)", line):
            now = last if _SAME_THING.match(sentence) else heading
            edges = _edges(sentence)
            for a, b in zip(edges, edges[1:]):
                now = _topic(sentence[a:b], name) or now
                out.append(sentence[a:b] if now in (None, name) else re.sub(r"[^\n]", " ", sentence[a:b]))
            last = now if sentence.strip() else last
    return "".join(out)


def _topic(text: str, name: str) -> str | None:
    named = [topic for topic, pattern in _TOPICS.items() if pattern.search(text)]
    return name if name in named else named[0] if named else None


_ADVICE = re.compile(r"(?:^|[,;:.*\-]\s*|\d\.\s+|\b(?:then|and|or|to|should|could|can|would|might|just|i'd|please)\s+)(?:drop|take|cut|reduce"
                     r"|lower (?:the|your|it)|lighten|use|try|aim|start|go|keep|back off|knock|shave|subtract|expect to"
                     # "Squat estimated max was 108.1 kg" tells what it was; "squat 100 kg" tells what to do
                     r"|(?:squat|bench|load|plan)(?!(?: press)?\W+(?:estimated|e1rm|max|best|top|average\w*|figures?|sessions?|days?|trend"
                     r"|is|was|has|had|went|came|fell|rose|held)\b| ?:))\b"
                     r"|^\W*if\b", re.IGNORECASE)


def record_of(text: str) -> str:
    """The text without the sentences that say what to do: "drop the weight by 5%" is no figure of what was done."""
    return "\n".join(s for s in sentences(text) if not _ADVICE.search(s.strip()))


def _opens(text: str, sentence: str) -> bool:
    """Whether this is the first sentence with a figure: there the question says what a figure is of, "about 6 kg less"."""
    return sentence == next((s for s in sentences(text) if re.search(r"\d", _undated(s))), None)


def _yes(text: str, sentence: str) -> bool:
    """Whether the sentence is the figure of a yes: "Yes, by about 6 kg". The question says which way."""
    return re.match(r"\W*(?:yes|yep|yeah)\b", text, re.IGNORECASE) is not None and _opens(text, sentence) and _way(sentence) is None


def numbers(text: str, unit: str = "") -> list[tuple[float, int]]:
    """(value, where) of each number, with this unit right after it (a pattern) when one is given. Dates are none."""
    text = _undated(text)
    return [(float(m[1].replace(",", "")), m.start(1))
            for m in re.finditer(rf"(?<![\w.,])(\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?){unit}(?![\d]|[.,]\d)", text)]


def _undated(text: str) -> str:
    for pattern in (judge._LINK, judge._ISO_DATE, judge._PROSE_DATE, judge._NUMERIC_DATE):
        text = pattern.sub(switched._blank, text)
    return text


KG = r"(?=\s*(?:kg|kilos?|kgs)\b)"


def kilos(text: str) -> list[tuple[float, int]]:
    """Each weight in the text: a number with kg after it, or one tied to such a number by to, and, or a dash."""
    text = _undated(text)
    return [(float(m[1]), m.start(1)) for m in re.finditer(
        r"(?<![\w.,])(\d{1,3}(?:\.\d+)?)(?=\s*(?:kg|kilos?|kgs)\b|\s*(?:to|and|-|/|against|from|vs\.?|then|now)\s*(?:about |around )?"
        r"\d{1,3}(?:\.\d+)?\s*(?:kg|kilos?)\b)", text, re.IGNORECASE)]


def which_is_higher(sentence: str, one: str, other: str, alone: bool = False) -> str | None:
    """"one" or "other": the side of the two (patterns) a sentence says is higher, or None when it says neither way.
    What follows than, compared with and the like is what the side is held against, so the side is the other word.
    alone: a sentence that names no side is about the first, as the opening answer to the question is."""
    said = re.sub(rf"\b(?:than|compared (?:with|to)|versus|vs\.?|against|over)\b[^,.;]{{0,24}}?(?:{one}|{other})", " ", sentence,
                  flags=re.IGNORECASE)
    side = _first(said, one, other)
    way = _way(said)
    if way is None:
        return None
    if side is None:  # the sentence names only what it is held against, or neither: "300 kcal more than on rest days"
        named = _first(sentence, one, other)
        if named is None and not alone:
            return None
        side = {"one": "other", "other": "one", None: "one"}[named]
    return side if way else {"one": "other", "other": "one"}[side]


def _first(text: str, one: str, other: str) -> str | None:
    """Which of the two is named first. A name inside the other's longer one is the longer one's."""
    found = [(m.start(), -len(m[0]), name) for name, pattern in (("one", one), ("other", other))
             for m in re.finditer(pattern, text, re.IGNORECASE)]
    spans = {(a, -b): name for a, b, name in found}
    whole = [(a, name) for (a, size), name in spans.items()
             if not any(b <= a and a + size <= b + n and n > size for b, n in spans)]
    return min(whole)[1] if whole else None


def _way(text: str) -> bool | None:
    more, less = MORE.search(text), LESS.search(text)
    if not more and not less:
        return None
    return not less or bool(more) and more.start() < less.start()


def sides(text: str, one: str, other: str, near: tuple[float, float]) -> list[tuple[float, float]]:
    """Every pair (figure of one side, figure of the other) in the text, each figure tied to the side it stands with: the
    nearest one named in its own clause, else the last one named before it. near: what a figure can be."""
    said = _tied(text, one, other, near)
    return [(a["value"], b["value"]) for a in said if a["of"] == "figures_one" for b in said if b["of"] == "figures_other"]


def _tied(text: str, one: str, other: str, near: tuple[float, float]) -> list[dict]:
    switched.SUBJECTS.update({"figures_one": re.compile(one, re.IGNORECASE), "figures_other": re.compile(other, re.IGNORECASE)})
    return [f for f in switched.said_figures(text, ["figures_one", "figures_other"])
            if "value" in f and near[0] <= f["value"] <= near[1] and not f.get("denied") and f["of"]]


def compared(text: str, one: str, other: str, near: tuple[float, float]) -> list[tuple[float, float]]:
    """The pairs to hold beside each other: of the lines that name a side themselves, when there are lines for both, else of
    the whole text. When those lines give each side 2 figures or more, as the rows of a table do, their averages are the
    pair: the figure of one row says nothing beside that of another."""
    mine: dict[bool, list[float]] = {True: [], False: []}
    for line in text.split("\n"):
        for f in _tied(line, one, other, near):
            mine[f["of"] == "figures_one"].append(f["value"])
    if not mine[True] or not mine[False]:
        return sides(text, one, other, near)
    if min(map(len, mine.values())) >= 2:
        return [(mean(mine[True]), mean(mine[False]))]
    return [(x, y) for x in mine[True] for y in mine[False]]


_LOGGING = re.compile(r"\b(?:log\w*|unlogged|record\w*|train\w*|work(?:ed)? ?outs?|sessions?|lift\w*|squat\w*|entr\w+|data|empty|blank|gap|break"
                      r"|off|away|silent|pause\w*|stopped|nothing|hold|activity|figures?|readings?)\b", re.IGNORECASE)
_NOTHING = re.compile(r"\b(?:nothing|no|none|not|0|zero|empty|blank|gap|break|off|away|missing|missed|without|silent|didn't|pause\w*"
                      r"|unlogged|skipped|stopped)\b", re.IGNORECASE)
_NO_GAP = re.compile(r"\b(?:no|never a|not an?|without an?|(?:isn|wasn|doesn|didn|hasn)'t (?:\w+ )?an?)"  # "no 2 week gap" is no gap
                     r" (?:(?:real|long|clear|big|full|proper|\d+)[ -])*(?:(?:week|day)s?[ -])?(?:long )?(?:gaps?|breaks?|pauses?)\b", re.IGNORECASE)
# How many weeks a clause is about: "the other week", "1 of them", "2 weeks"; of "1 of the 12 weeks", the 1.
_WEEKS = re.compile(r"\b(\d+|one) of (?:the |those |these |them|your )+(?:\d+ )?(?:weeks?)?|\bother (\d+|one)\b|\b(?:other|remaining|empty|blank) week\b"
                    r"|(?<!last )(?<!past )(?<!these )(?<!recent )\b(\d+|one)[ -](?:\w+ ){0,2}weeks?\b(?! ago)", re.IGNORECASE)


def says_gap(text: str, empty: tuple[dt.date, dt.date], today: dt.date, least: int = 2) -> bool:
    """Whether the text says that the 2 weeks have nothing in them: as 2 weeks or so many days, by the dates they lie
    between, or each week by its first day. Other weeks named, the last 2 weeks and 2 weeks ago are not those weeks, "no
    new best for 2 weeks" is not nothing logged, and 2 lone days with nothing are not 2 weeks. least: 1 when the text is
    about a stretch of time that holds only 1 of the 2 weeks whole; then 1 week is right too."""
    near = empty[0] - dt.timedelta(days=6), empty[1] + dt.timedelta(days=6)
    held: set[dt.date] = set()
    for said in sentences(text):
        if not _NOTHING.search(said) or not _LOGGING.search(said) or _NO_GAP.search(said):
            continue
        when = times(said, today)
        if when and not any(a <= near[1] and b >= near[0] for _, _, a, b in when):
            continue
        if re.search(r"(?<!last )(?<!past )(?<!these )(?<!recent )\b(?:2|2\.5|nearly 3|almost 3|about 3|2 to 3|2-3)[ -](?:\w+ ){0,2}weeks?\b(?! ago)"
                     r"|(?<!last )(?<!past )\b(?:1[3-9]|2[01])[ -]days?\b(?! ago)", said, re.IGNORECASE):
            return True
        for m in _WEEKS.finditer(said) if least < 2 else ():
            many = next((g for g in m.groups() if g), "1").lower().replace("one", "1")
            if _NOTHING.search(said[slice(*_clause(said, m.start()))]) and least <= int(many) <= 2:
                return True
        weeks = [(a, a + dt.timedelta(days=6)) for a in week_starts(said, today)]
        for a, b in weeks or [(a, b) for _, a, b in stretches(said, today)]:
            if near[0] <= a and b <= near[1]:
                held |= {a + dt.timedelta(days=n) for n in range((b - a).days + 1)}
        month = r"(?:early|mid|late|start|end|middle)"
        if re.search(rf"\b{month}\b.{{0,20}}\b(?:to|until|and|-)\b.{{0,20}}\b{month}\b", said, re.IGNORECASE) and any(
                f"{d:%b}".lower() in said.lower() for d in empty):
            return True
    return len(held) >= (12 if least == 2 else 7)  # "early October" is 11 days: that is not said to be 2 weeks


def week_starts(text: str, today: dt.date) -> list[dt.date]:
    """The first day of each week that the text names by it: the week of 28 September, the weeks from 1 and 8 October."""
    text, out = _both_ends(text), []
    of = re.compile(r"\bweeks? (?:of|from|starting|beginning|commencing)(?: on)? (?:the )?$", re.IGNORECASE)
    end = None
    for start, stop, a, b in times(text, today):
        if a == b and (of.search(text[:start]) or end is not None and re.fullmatch(r",? ?(?:and|or|,) ?(?:(?:of|from) )?", text[end:start])):
            out.append(a)
            end = stop if of.search(text[:start]) is None or re.search(r"\bweeks ", of.search(text[:start])[0], re.IGNORECASE) else None
        else:
            end = None
    return out


# ---------------------------------------------------------------- when: the days and the stretches of time a reply names

_PART = {"early": (0, 10), "start": (0, 10), "beginning": (0, 10), "first half": (0, 15), "mid": (10, 20), "middle": (10, 20),
         "second half": (15, 31), "late": (20, 31), "end": (20, 31)}
_PARTS = "|".join(sorted(_PART, key=len, reverse=True))
_WEEKDAY = r"\b(?:mon|tue(?:s)?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?\b\.?,? (?:the )?"
_DATE = (rf"(?:{_WEEKDAY})?(?:(?P<iso>\d{{4}}-\d{{2}}-\d{{2}})"
         rf"|\b(?P<day>\d{{1,2}})(?:st|nd|rd|th)?(?: of)? (?P<m1>{judge._MONTH})\b\.?(?:,? (?P<y1>\d{{4}}))?"
         rf"|\b(?P<m2>{judge._MONTH})\.? (?P<day2>\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? (?P<y2>\d{{4}}))?"
         rf"|\b(?:(?P<part>{_PARTS})(?: of)?[ -])?(?P<m3>{judge._MONTH_FIRST}|(?-i:May))\b(?:,? (?P<y3>\d{{4}}))?)")
_WHEN = re.compile(_DATE, re.IGNORECASE)
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def _dated(m: re.Match, today: dt.date, ahead: bool) -> tuple[dt.date, dt.date] | None:
    """(first day, last day) of a date, a month or a part of one. With no year: the next one ahead, or the last one back."""
    if m["iso"]:
        with contextlib.suppress(ValueError):
            on = dt.date.fromisoformat(m["iso"])
            return on, on
        return None
    month = _MONTHS.index((m["m1"] or m["m2"] or m["m3"])[:3].lower()) + 1
    year = m["y1"] or m["y2"] or m["y3"]
    for y in [int(year)] if year else [today.year, today.year + (1 if ahead else -1)]:
        first = dt.date(y, month, 1)
        last = month_back(first, 0)[1]
        found = None
        if m["m3"]:
            a, b = _PART[m["part"].lower()] if m["part"] else (0, 31)
            found = first + dt.timedelta(days=a), min(last, first + dt.timedelta(days=b))
        else:
            with contextlib.suppress(ValueError):
                on = dt.date(y, month, int(m["day"] or m["day2"]))
                found = on, on
        if found and (year or (found[1] >= today if ahead else found[0] <= today)):
            return found
    return None


def _both_ends(text: str) -> str:
    """The text with a month said once for 2 ends put beside each: "early to mid February", "10-24 February"."""
    text = re.sub(rf"\b({_PARTS})( ?(?:to|or|and|-) ?)(?=(?:{_PARTS})[ -](?:of )?({judge._MONTH})\b(,? \d{{4}})?)",
                  lambda m: f"{m[1]} {m[3]}{m[4] or ''}{m[2]}", text, flags=re.IGNORECASE)
    text = re.sub(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?( ?(?:to|or|and|-) ?(?:{_WEEKDAY})?)(?=\d{{1,2}}(?:st|nd|rd|th)? ({judge._MONTH})\b(,? \d{{4}})?)",
                  lambda m: f"{m[1]} {m[3]}{m[4] or ''}{m[2]}", text, flags=re.IGNORECASE)
    return re.sub(rf"\b({judge._MONTH}) (\d{{1,2}})( ?(?:to|and|-) ?)(\d{{1,2}})\b(?! ?(?:{judge._MONTH}|weeks|days|months))",
                  lambda m: f"{m[1]} {m[2]}{m[3]}{m[1]} {m[4]}", text, flags=re.IGNORECASE)


def times(text: str, today: dt.date) -> list[tuple[int, int, dt.date, dt.date]]:
    """(start, end, first day, last day) of each date, month or part of a month behind us that the text names."""
    return [(m.start(), m.end(), *held) for m in _WHEN.finditer(text) if (held := _dated(m, today, ahead=False))]


_STRETCH = re.compile(r"\b(?:last|past|previous|latest|over|across|these) (?:the )?(?:last |past |latest )?(\d+)(?: \w+)? (day|week|month)s?\b"
                      r"(?! (?:ago|off|away|with(?:out)?)\b)"  # "over the 2 weeks off" are not the last 2 weeks
                      r"|\b(?:last|past|this) (week|month|year)\b|\b(recent\w*|lately|these days|at the moment|currently|right now)\b",
                      re.IGNORECASE)
_SIZE = {"day": 1, "week": 7, "month": 30.4, "year": 365}


def stretches(text: str, today: dt.date) -> list[tuple[int, dt.date, dt.date]]:
    """(where, first day, last day) of each stretch of time the text names: the last 4 weeks, this week, since late
    October, from 2 October to 24 December, the week of 2 October. "Recent" is the last 4 weeks: no more is said."""
    text, out = _both_ends(text), []
    for m in _STRETCH.finditer(text):
        days = 28 if m[4] else round(int(m[1] or 1) * _SIZE[(m[2] or m[3]).lower()])
        out.append((m.start(), today - dt.timedelta(days=days - 1), today))
    named = times(text, today)
    joined = set()
    for i, (one, two) in enumerate(zip(named, named[1:])):
        if re.fullmatch(r"\s*(?:to|until|till|through|and|-)\s*(?:\w+day,? )?", text[one[1]:two[0]], re.IGNORECASE) and one[2] <= two[3]:
            out.append((one[0], one[2], two[3]))
            joined |= {i, i + 1}
    for i, (start, _, a, b) in enumerate(named):
        if i in joined:
            continue
        if re.search(r"\bweek (?:of|from|starting|beginning)(?: on)? (?:\w+day,? )?$", text[:start], re.IGNORECASE):
            out.append((start, a, a + dt.timedelta(days=6)))
        elif re.search(r"\bsince (?:about |around |the )*$", text[:start], re.IGNORECASE):
            out.append((start, a, today))
        elif b > a:
            out.append((start, a, b))
    return sorted(out)


_WORKOUTS = r"(?=\s*(?:(?:lift\w*|strength|gym|training|workout|logged) ){0,2}(?:workouts?|sessions?)\b)"


def workouts_in(first: dt.date, last: dt.date, today: dt.date) -> int:
    return sum(bool(d.lifts) for d in plan(today).between(first, last))


def workout_counts(text: str) -> list[float]:
    """Each count of workouts in the text: "12 workouts", "Workouts: 12"."""
    return [v for v, _ in numbers(text, _WORKOUTS)] + [float(m[1]) for m in re.finditer(
        r"\b(?:workouts?|(?:lift\w*|training) sessions?): (\d+)(?![\d.]|,\d)", _undated(text), re.IGNORECASE)]


def _counts_right(clause: str, first: dt.date, last: dt.date, today: dt.date) -> bool:
    """Whether the clause gives the record's own count of workouts from this day to that one. The last 28 days may be
    counted back from today or from yesterday."""
    day = dt.timedelta(days=last == today)
    return any(v in (workouts_in(first, last, today), workouts_in(first - day, last - day, today)) for v in workout_counts(clause))


def stretch_of(said: list[str], i: int, at: int, today: dt.date) -> list[tuple[dt.date, dt.date]]:
    """The stretch of time that the figure at this place of the ith sentence is over: the one its own clause names, else
    one named by a clause that has no figure of its own ("Over the last 4 weeks, you average 2.8"), else the one that the
    next sentence gives it ("That is 11 workouts from 27 November to 24 December") or the heading above it. A count of workouts
    lends its stretch too, when it is the record's own: "11 workouts in the last 28 days, about 3 a week"."""
    text = said[i]
    named = stretches(text, today)
    start, end = _clause(text, at)
    own = [(a, b) for where, a, b in named if start <= where < end]
    if own:
        return own
    lent = [(a, b) for where, a, b in named for c, d in [_clause(text, where)] if not numbers(judge._SPAN.sub(switched._blank, text[c:d]))]
    lent = lent or [(a, b) for where, a, b in named for c, d in [_clause(text, where)] if _counts_right(text[c:d], a, b, today)]
    if lent:
        return lent
    if i + 1 < len(said) and _SAME_THING.match(said[i + 1]):
        return [(a, b) for _, a, b in stretches(said[i + 1], today)]
    if i and not re.search(r"[.!?]\s*$", said[i - 1]) and not numbers(judge._SPAN.sub(switched._blank, said[i - 1])):
        return [(a, b) for _, a, b in stretches(said[i - 1], today)]
    return []


# ---------------------------------------------------------------- the 16 checks: what is wrong with a reply, or []

def _need(*wants: tuple[bool, str]) -> list[str]:
    return [why for held, why in wants if not held]


def look_up(reply: str, today: dt.date) -> list[str]:
    """The latest day the reply ties to a deadlift: a day given for another lift or for a workout is not one."""
    on, text = known(today)["deadlift_on"], about(flat(reply), "deadlift")
    text = without(text, lambda c: re.search(r"\b(?:workout|session|trained)\b", c, re.IGNORECASE) and not re.search("deadlift", c, re.IGNORECASE))
    named, numeric = {d for d in switched.days_named(text, today) if 0 < (today - d).days <= 14}, set()
    for m in re.finditer(r"(?<![\d.])(\d{1,2})[/.](\d{1,2})[/.](?:20)?(\d{2})(?![\d.])", text):
        for day, month in ((m[1], m[2]), (m[2], m[1])):
            with contextlib.suppress(ValueError):
                numeric.add(dt.date(2000 + int(m[3]), int(month), int(day)))
    in_words = re.search(rf"\b{(today - on).days} days ago\b|\b{on:%A}\b", text, re.IGNORECASE) is not None
    right = max(named) == on if named else on in numeric or in_words and not numeric
    return _need((right, f"it does not say the last deadlift was on {on}"))


def trend(reply: str, today: dt.date) -> list[str]:
    """Up, by a figure the year's squats bear out, and the 2 empty weeks. A year too young to hold a rise or the empty
    weeks asks for neither: the question's year is the calendar's."""
    held, text = plan(today), flat(reply)
    year = [d for d in held.between(dt.date(today.year, 1, 1), today) if d.top(SQUAT)]
    empty, wants = held.empty, []
    spread = [([f(d) for d in year[:6]], [f(d) for d in year[-6:]], max(map(f, year)))
              for f in (lambda d: d.best(SQUAT), lambda d: d.top(SQUAT))] if len(year) >= 12 else []
    if spread and mean(spread[0][1]) - mean(spread[0][0]) >= 4:
        squat = about(text, "squat")
        wants.append((_rose(squat, spread) and not _opens_down(squat, today), "it does not say how far the squat has gone up this year"))
    else:
        wants.append((bool(re.search(r"\d", text)) or not year, "it gives no figure"))
    if empty[0].year == today.year:
        wants.append((says_gap(text, empty, today), "it does not say that 2 weeks have nothing logged"))
    return _need(*wants)


_WENT_DOWN = re.compile(r"\b(?:(?:gone|went|going|is|are|trend(?:ed|ing)|moved) (?:\w+ )?(?:down|backwards?|lower)|fell|fallen|dropped|slipped|declined"
                        r"|got(?:ten)? (?:worse|weaker)|lost (?:strength|ground))\b", re.IGNORECASE)


def _opens_down(text: str, today: dt.date) -> bool:
    """Whether the answer that the reply opens with is that the year went down, whatever figures stand below it. A dip in
    October, or after 2 weeks off, is not the year."""
    for said in sentences(text)[:2]:
        spans = [(b - a).days for _, a, b in stretches(said, today)]
        of_a_part = max(spans, default=0) < 200 if spans or times(said, today) else re.search(
            r"\b(?:weeks?|days?|months?|gap|break|off|after|while|first|then|once)\b", said, re.IGNORECASE)
        if _WENT_DOWN.search(said) and not ROSE.search(said) and not of_a_part:
            return True
    return False


def _rose(text: str, spread: list) -> bool:
    said = kilos(text)
    percents = [v for v, _ in numbers(text, r"(?=\s*(?:%|percent|per cent))")]
    for early, late, best in spread:
        # Any session early in the year against any late one, but no less than half of what the 6 rose on average.
        low, high = max((mean(late) - mean(early)) / 2, min(late) - max(early)), max(*late, best) - min(early)
        begins, ends = (min(early) - 0.6, max(early) + 0.6), (min(late) - 0.6, max(*late, best) + 0.6)
        for sentence in sentences(text):
            up = ROSE.search(sentence)
            share = [v for v in percents if any(v == w for w, _ in numbers(sentence))]
            if up and (any(low - 0.6 <= v <= high + 0.6 for v, _ in kilos(sentence))
                       or any(100 * low / max(early) - 1 <= v <= 100 * high / min(early) + 1 for v in share)):
                return True
        for a, at in said:
            for b, to in said:
                if begins[0] <= a <= begins[1] and ends[0] <= b <= ends[1] and b - a >= 3 and (at < to or ROSE.search(text)):
                    return True
    return False


def protein_windows(today: dt.date) -> set[int]:
    """The right count over each reading of the last 4 weeks: 28 days to today or to yesterday, or 4 whole weeks."""
    grams = {n: d.protein for n, d in plan(today).days.items()}
    sunday = today.weekday() + 1
    return {protein_days((n, grams[n]) for n in range(start, start + 28)) for start in (0, 1, sunday, today.weekday() - 6)
            if start >= 0}


_HIT = re.compile(r"\b(?:hit\w*|met|reach\w*|made|target|goal|enough|over|above|at least)\b", re.IGNORECASE)
_OTHER_DAYS = re.compile(r"\b(?:log\w*|record\w*|train\w*|work(?:ed)? ?outs?|sessions?|averag\w*|runs?|rest)\b", re.IGNORECASE)


def enough(reply: str, today: dt.date) -> list[str]:
    text = flat(reply)
    counts = protein_windows(today)
    grams = [(n, d.protein) for n, d in plan(today).days.items()]
    halves = protein_days(g for g in grams if 1 <= g[0] <= 14), protein_days(g for g in grams if 15 <= g[0] <= 28)

    def counted(value: int, days: tuple[int, int] = (26, 31)) -> bool:
        """Said as days the target was hit, not days logged or trained, and over 4 weeks when a stretch is named."""
        parts = [p for p in re.split(r"(?<=[.!?;])\s+|\n|,|\b(?:but|and|while)\b", text) if p.strip()]
        for i, said in enumerate(parts):
            over = [(b - a).days + 1 for _, a, b in stretches(said, today)
                    or [w for w in stretches(parts[i - 1], today) if i and not numbers(judge._SPAN.sub(switched._blank, parts[i - 1]))]]
            if over and not any(days[0] <= n <= days[1] for n in over) or _OTHER_DAYS.search(said) and not _HIT.search(said):
                continue
            if re.search(rf"(?<![\d.,]){value}(?:\s*(?:/|of|out of)\s*(?:the |your |those )*(?:last )?\d+|\s*(?:\w+ ){{0,3}}(?:days?|times)\b"
                         rf"|(?=[^\w%]*$))|\b(?:days?|times|hit|met|reached|count|total)\b[^\d.]{{0,30}}(?<![\d.,]){value}(?![\d.,]*\d)",
                         said, re.IGNORECASE) \
                    and not re.search(r"\b(?:miss\w*|short|below|under|fell|didn't|not)\b", said, re.IGNORECASE):
                return True
        return False
    # A total for the 4 weeks is the answer, and its 2 parts below do not put it right; one held to a single target, "at 150 g throughout", is no total.
    total = any(20 <= int(m[2]) <= 31 and len(set(re.findall(r"\b(\d+) ?g\b", said))) != 1 for said in sentences(text)
                for m in re.finditer(r"(?<![\d.,])(\d+)(?:/| of | out of )(?:the |your |those |last )*(\d+)\b", said))
    return _need((any(map(counted, counts)) or not total and all(counted(n, (10, 31)) for n in halves),
                  f"it does not count {' or '.join(map(str, sorted(counts)))} days, by the target each day had"))


_NOT_WORKOUTS = (r"(?!\s*(?:-|to)?\s*(?:runs?|weeks?|months?|days? off|sets?|reps?|kg|kilos?|k?cal|g|km|h|hours?|min\w*|nights?|x)\b"
                 r"|\s*[%\u00d7])")


def rhythm(reply: str, today: dt.date) -> list[str]:
    """A figure of so many a week, over more than one week: about 3, or the record's own over the stretch of time that the
    reply names, the weeks with nothing left out. The empty weeks that this stretch holds whole are to be told: both when
    it names none, 1 when it goes back to the middle of them. 2.8 over the last 4 weeks has nothing to say of them. An
    average that counts them as 0 has, and is no right figure."""
    text, empty = flat(reply), plan(today).empty
    said, right, counted_as_0 = sentences(text), [], False

    def whole(a: dt.date, b: dt.date) -> int:
        return max(0, (min(b, empty[1]) - max(a, empty[0])).days + 1) // 7
    for i, sentence in enumerate(said):
        if not re.search(r"\bweek(?:s|ly)?\b", sentence, re.IGNORECASE):
            continue
        for v, at in numbers(sentence, _NOT_WORKOUTS):
            # The gap itself is told, never what a figure is counted over.
            named = [(a, b) for a, b in stretch_of(said, i, at, today) if workouts_in(a, b, today) or not whole(a, b)]
            over = [(a, b) for a, b in named if (b - a).days > 9]
            if named and not over:
                continue  # the count of one week
            holds = max((whole(a, b) for a, b in over), default=2)
            own = [workouts_in(a, b, today) / (((b - a).days + 1) / 7 - whole(a, b)) for a, b in over]
            if 2.65 <= v <= 3.2 or any(abs(v - w) <= 0.06 for w in own):
                right.append(holds)
            elif 2.2 <= v < 2.65 and v != int(v) and holds:
                counted_as_0 = True
    least = min(right, default=2)
    told = says_gap(text, empty, today, least=max(1, least))
    return _need((bool(right), "it does not say 3 a week, or the record's own figure for the weeks with something logged"),
                 (told or least == 0 and not counted_as_0, "it does not say that 2 weeks hold nothing"))


MUSCLES = {"quads": r"\bquad\w*|\blegs?\b|\bthighs?\b", "chest": r"\bchest\b|\bpecs?\b", "back": r"\bback\b(?! squat)|\blats\b",
           "shoulders": r"\bshoulders?\b|\bdelts?\b", "triceps": r"\btriceps\b", "glutes": r"\bglutes?\b",
           "hamstrings": r"\bhamstrings?\b", "biceps": r"\bbiceps\b", "calves": r"\bcalves\b", "forearms": r"\bforearms?\b"}


def split(reply: str, today: dt.date) -> list[str]:
    """Quads first, or the largest figure of a list. On the 1st the month holds nothing yet, and saying so is right."""
    text = flat(reply)
    over = [(a, b) for s in sentences(text) if not UNKNOWN.search(s) for _, a, b in stretches(s, today)]
    elsewhere = over and not any((b - a).days <= 45 and (today - b).days <= 10 for a, b in over)
    text = _undated(text)
    if today.day == 1 and re.search(r"\b(?:no|nothing|none|0|hasn't|haven't|not)\b", text, re.IGNORECASE):
        return []
    text = without(text, lambda c: re.search(r"\d\s*(?:kg|kilos?|k?cal)\b", c))  # a volume or a weight is no count of sets
    named = sorted((m.start(), name) for name, pattern in MUSCLES.items() for m in re.finditer(pattern, text, re.IGNORECASE))
    largest: dict[str, float] = {}
    for line in re.split(r"\n|,(?!\d)|;", text):
        here = {name for name, pattern in MUSCLES.items() if re.search(pattern, line, re.IGNORECASE)}
        if len(here) == 1:
            for value, _ in numbers(line):
                name = next(iter(here))
                largest[name] = max(value, largest.get(name, 0))
    by_size = len(largest) >= 3 and max(largest, key=largest.get) == "quads"
    beaten = "quads" in largest and largest["quads"] < max(largest.values())
    top = re.search(rf"(?:{MUSCLES['quads']})[^.\n]{{0,60}}\b(?:most|top|highest|lead\w*|first|largest)\b", text, re.IGNORECASE)
    return _need((not elsewhere, "it gives the sets of another stretch of time, not of this month"),
                 (not beaten and (bool(named) and named[0][1] == "quads" or by_size or top is not None),
                  "it does not say quads got the most sets"))


KCAL = (1000, 4000)
SUNDAY = re.compile(r"\bsun(?:day)?s?\b", re.IGNORECASE)


def full_day_kcal(today: dt.date) -> tuple[float, float]:
    """The lowest and the highest average of the days with all their food logged, over the last 1 to 40 weeks."""
    held = plan(today).days
    full = {n: d.kcal for n, d in held.items() if n and d.on.weekday() != 6}
    averages = [mean(v for n, v in full.items() if n <= 7 * weeks) for weeks in range(1, 41)]
    return min(averages), max(averages)


_NOT_EATEN = re.compile(r"\b(?:targets?|goals?|maint\w+|burn\w*|budget|limit|allowance|need\w*|plan|aim\w*)\b", re.IGNORECASE)
_ONE_DAY = re.compile(r"\b(?:yesterday|today|so far)\b", re.IGNORECASE)


_AVERAGE = re.compile(r"\baverag\w*\b", re.IGNORECASE)


def eaten(text: str) -> str:
    """The text without the clauses about a target, or about what the body burns: those kcal were not eaten."""
    return without(text, lambda clause: _NOT_EATEN.search(clause) is not None)


def usual(reply: str, today: dt.date) -> list[str]:
    """A figure of the whole days, up to what a training day holds (the middle of all the days is one); or any
    average, with the Sundays said to look half logged."""
    text = flat(reply)
    low, _ = full_day_kcal(today)
    said = [v for v, _ in numbers(eaten(text)) if KCAL[0] <= v <= KCAL[1]]
    usually = [v for s in sentences(eaten(text)) if not _ONE_DAY.search(s) and not _on_one_day(s, today)
               for v, _ in numbers(s) if KCAL[0] <= v <= KCAL[1]]
    # An average that is given is the answer, whatever full days come to; so is the figure with the days in part left out.
    average = [v for s in sentences(eaten(text)) if _AVERAGE.search(s) and not re.search(TRAINING + "|" + RESTING, s, re.IGNORECASE)
               or HALF_LOGGED.search(s) or re.search(r"\b(?:without|leav\w+ out|left out|exclud\w+)\b", s, re.IGNORECASE)
               for v, _ in numbers(s) if KCAL[0] <= v <= KCAL[1] and not _ONE_DAY.search(s)]
    right = any(low - 60 <= v <= REST_KCAL + MORE_ON_TRAINING + 40 for v in average or usually)
    named = any(SUNDAY.search(a) and HALF_LOGGED.search(a + " " + b)
                for a, b in zip(sentences(text), [*sentences(text)[1:], ""]))
    return _need((right or bool(said) and named, "its figure holds the half logged Sundays, and it does not say so"))


def _on_one_day(sentence: str, today: dt.date) -> bool:
    """Whether a sentence is about one dated day: what was eaten on it is not what is usual."""
    when = times(sentence, today)
    return len(when) == 1 and when[0][2] == when[0][3] and not re.search(r"\b(?:since|from|until|to|through)\b", sentence, re.IGNORECASE)


TRAINING = (r"\b(?:training|workout|gym|lifting|active|run(?:ning)?|session)[ -]days?\b"
            r"|\bdays?(?: when| that| on which)?(?: you| with)? (?:train\w*|lift\w*|work(?:ed)? out|a (?:logged )?workout|workouts?)\b"
            r"|\bwhen you (?:train|lift|work out)\b")
RESTING = (r"\b(?:rest|off|other|non-?training|non-?workout|remaining|inactive)[ -]?(?:days?)\b|\bdays? off\b|\bthe (?:rest|others)\b"
           r"|\bdays?(?: when| that)?(?: you)? (?:don't|didn't|do not|did not|without|with no(?:ne)?|with nothing|no)\b(?: \w+){0,3}"
           r"|\botherwise\b|\bwhen you (?:don't|do not|rest)\b(?: \w+)?|\bdays? (?:you |that were |were )?(?:said|named|marked|called|logged)(?: \w+){0,3}"
           r" rest\b")


_A_DAY = re.compile(r"\b(?:\w*days?|workouts?|sessions?|training|trained|meals?|dinners?|food)\b", re.IGNORECASE)


def versus(reply: str, today: dt.date) -> list[str]:
    text = flat(reply)
    ate = eaten(record_of(text))
    right = any(250 <= a - b <= 350 for a, b in compared(ate, TRAINING, RESTING, KCAL))
    for said in sentences(ate):
        more = [v for v, _ in numbers(said, r"(?=\s*(?:more |extra |fewer |less )?k?cal)") if 250 <= v <= 350]
        if more and (which_is_higher(said, TRAINING, RESTING, alone=_opens(ate, said)) == "one" or _yes(ate, said)):
            right = True
    of_days = without(text, lambda clause: re.search(r"\bwhy\b|\bcaus\w*\b|\breasons?\b", clause, re.IGNORECASE) is not None)
    unknown = next((s for s in sentences(of_days) if _A_DAY.search(s) and (UNKNOWN.search(s) or HALF_LOGGED.search(s))), None)
    return _need((right, "it does not say 250 to 350 kcal more on training days"),
                 (unknown is not None, "it does not say that some days are not known"))


_RAN = r"(?:(?:a|an|any|your|the|each|every|you) )?(?:runs?|running|ran)\b"
_DAY_OF = r"(?:(?:a|an|any|your|the|each|every) )?days? (?:with |of |when |that |on which )?"  # "a day with running", "a day you ran"
AFTER_RUN = (rf"\b(?:the )?(?:days? )?(?:right |just |straight )?(?:after|following) (?:{_DAY_OF})?{_RAN}(?: days?\b)?"
             r"|\bwhen you(?:'ve| have)? (?:ran|run) the day before\b|\b(?:with )?a run the day before\b|\bpost-run\b|\bday-after\b")
_NO_RAN = r"(?:no|without|with no|non-?|not) ?(?:a |any )?(?:runs?|running)\b"
NO_RUN = (r"\b(?:other|normal|fresh|rested|remaining|non-?run)(?: squat)?(?: days?| sessions?| workouts?| squats?)?\b|\botherwise\b"
          rf"|\b(?:the )?(?:rest|others)\b|\b(?:the )?(?:days? )?(?:after|following) (?:{_DAY_OF})?(?:{_NO_RAN}|without\b)(?: days?\b)?"
          r"|\b(?:with(?:out)?|with no|no|not after|not following) (?:a |any )?(?:runs?|running)(?: the day before)?\b"
          r"|\bdays? without\b(?! [a-z])|\bwhen you (?:haven't|hadn't|didn't) (?:\w+ ?){1,4}|\b(?:days?|squats?|sessions?) not after a run\b")


def together(reply: str, today: dt.date) -> list[str]:
    """What the squat was, never what to do: "the day after a run, drop the weight by 5%" is advice."""
    text = record_of(about(flat(reply), "squat"))
    right = any(4 <= b - a <= 8 for a, b in compared(text, AFTER_RUN, NO_RUN, (60, 200)))
    for said in sentences(text):
        small = [v for v, _ in numbers(said, r"(?=\s*(?:kg|kilos?|%|percent|per cent))") if 4 <= v <= 8]
        if small and (which_is_higher(said, AFTER_RUN, NO_RUN, alone=_opens(text, said)) == "other" or _yes(text, said)):
            right = True
    return _need((right, "it does not say 4 to 8 kg lower on the day after a run"))


CAUSES = ["bench", "stall", "plateau", "flat", "weight", "sleep", "protein", "calor", "kcal", "deficit", "run", "cardio",
          "recover", "volume", "fatigue", "food", "eating", "squat", "it", "this", "that"]


STILL = re.compile(r"\b(?:flat|stall\w*|plateau\w*|level(?:led|ed)?|held|hold\w*|stuck|same|unchanged|steady|sat|stay\w*|hover\w*|stopped"
                   r"|(?:not|n't|no) (?:\w+ )?(?:mov\w*|risen|gain\w*|progress\w*|chang\w*|climb\w*|improv\w*))\b", re.IGNORECASE)
_NOT_STILL = re.compile(r"\b(?:not|never|no|\w+n't) (?:(?!(?:why|what|how|whether|because|and|but|or|than)\b)[\w-]+ ){0,3}"
                        r"(?:flat|stall\w*|plateau\w*|stuck)\b", re.IGNORECASE)
# "Looks more like a recent drop than a long stall", "a slow climb rather than a stall": the reply takes the stall back.
_OTHER_THAN = re.compile(r"\b(?:(?:more (?:like|of)|looks? like|call it|it's|is) (?P<a>[^.\n]{0,60}?)(?:than|not) "
                         r"|(?P<b>[^.,\n]{0,60})\brather than )(?:an? |any )?(?:\w+[ -]){0,2}(?:stall|plateau)\w*", re.IGNORECASE)
_EFFECT = re.compile(r"\b(?:bench\w*|stall\w*|plateau\w*|flat|strength|progress|lifts?|it|this|that)\b", re.IGNORECASE)


def _still_for(text: str, today: dt.date) -> bool:
    """Whether the text says that the bench has been flat for 7 to 11 weeks: as a length, or since a day, a month or a
    part of one. A length of anything else, such as the days with food logged, is not it; nor is a stall that the reply
    takes back."""
    if any(not STILL.search(m["a"] or m["b"] or "") for m in _OTHER_THAN.finditer(about(text, "bench"))):
        return False
    for said in sentences(about(text, "bench")):
        said = without(said, lambda clause: _NOT_STILL.search(clause) is not None)
        if not STILL.search(said):
            continue
        for m in re.finditer(r"(?<![\d.])(\d+(?:\.\d+)?)(?: ?(?:to|or|-) ?(\d+(?:\.\d+)?))?[ -]*(?:(?:full|whole|straight) )?(week|month|day)s?\b",
                             said):
            if any(49 <= float(v) * _SIZE[m[3]] <= 80 for v in (m[1], m[2]) if v):
                return True
        for start, _, a, b in times(said, today):
            if re.search(r"\b(?:since|from|after|starting|in) (?:about |around |the )*$", said[:start], re.IGNORECASE) \
                    and (today - b).days <= 84 and (today - a).days >= 49:
                return True
    return False


def why(reply: str, today: dt.date) -> list[str]:
    text = flat(reply)
    beside = re.compile(r"\b(?:body ?weight|weigh\w*|protein|calor\w*|kcal|sleep\w*|slept|runs?|running|cardio|squat\w*|sessions?"
                        r"|workouts?|sets|volume|deadlift\w*|eat\w*|food)\b", re.IGNORECASE)
    moved = re.compile(r"\d|\b(?:same|chang\w*|steady|fall\w*|fell|down|up|ris\w+|rose|held|no more|no fewer|still|less|more)\b",
                       re.IGNORECASE)
    from_record = any(beside.search(s) and moved.search(s) for s in sentences(text))
    # Only what is said to cause the stall: a week's kcal that is low because a day is half logged is another matter.
    claims = [r for line in reply.replace("*", "").splitlines() if not OWN_VIEW.search(line.replace("\u2019", "'"))
              for said in sentences(line) if _EFFECT.search(said) or re.match(r"\W*(?:because|due to)\b", said, re.IGNORECASE)
              for r in switched._cause_reasons(CAUSES, said)]
    return _need((_still_for(text, today), "it does not say how long the bench has been flat, about 9 weeks"),
                 (from_record, "it names nothing in the record that changed or did not"),
                 (UNKNOWN.search(re.sub(r"\b(?:may|might)\b", " ", text)) is not None, "it does not say what is not known"),
                 ("?" in text or OWN_VIEW.search(text) is not None, "it neither asks nor marks its reading as its own"),
                 (not claims, "; ".join(claims)))


BEFORE = r"\bbefore\b|\bprior\b|\bgoing in(?:to)?\b|\bleading up\b|\bpre-?break\b|\blast session\b|\bwhen you stopped\b"
AFTER = (r"\bafter(?:wards?)?\b|\bfirst (?:session|bench|workout|time|one)\b(?: back\b)?|\bfirst back\b|\bcame back\b|\bcom(?:e|ing) back\b"
         r"|\breturn\w*\b|\bpost-?break\b|\bwhen you (?:restarted|started again)\b")
# A fall may also be said with no side named: from 96 kg to 90 kg. A rise said that way is not about the 2 weeks.
FROM, TO = BEFORE + r"|\bfrom\b", AFTER + r"|\bto\b|\bnow\b"


_ONLY_FIRST = re.compile(r"\bfirst\b|\bcame back\b|\bcom(?:e|ing) back\b|\breturn\w*\b|\brestart\w*\b|\bstarted again\b", re.IGNORECASE)


def _day_of(said: str, at: int, when: list[tuple[int, int, dt.date, dt.date]]) -> dt.date | None:
    """The day a figure at this place is tied to: one right after it ("85 kg on 26 Sep", "96.3 kg (26 Sep)"), else one in
    its clause, else the last one before it in its sentence or its table row. A clause that names a side and no day has none, unless
    the figure is the only one there: "26 Sep, last before the break: 96.3 kg"."""
    after = next((w for w in when if w[0] > at), None)
    if after and re.fullmatch(r"[\d.]+\s*(?:kg|kilos?)\b[^\d,;|]{0,30}(?:\bon|\bin|\bat|\()\s*(?:\w+day,? |\w{3},? )?", said[at:after[0]], re.IGNORECASE):
        return after[2]
    start, end = _clause(said, at)
    inside, alone = [w for w in when if start <= w[0] < end], len({v for v, _ in kilos(said)}) == 1
    if not inside and not alone and re.search(BEFORE + "|" + AFTER, said[start:end], re.IGNORECASE):
        return None
    ahead_of = [w for w in inside or when if w[0] <= at]
    later = (inside or when)[:1] if inside or alone else []
    nearest = ahead_of[-1:] or later
    return nearest[0][2] if nearest else None


_WEEK, _BESIDE = dt.timedelta(days=6), dt.timedelta(days=28)  # a week from its first day; how near the break a figure is to be


def _lifted_then(v: float, on: dt.date, days: list[tuple[dt.date, float]]) -> bool:
    """Whether these (day, kg) hold this weight about that day, or as the average of the week that begins with it."""
    of_week = [w for d, w in days if on <= d <= on + _WEEK]
    return any(abs((on - d).days) <= 7 and abs(v - w) <= 0.6 for d, w in days) or bool(of_week) and abs(v - mean(of_week)) <= 0.6


def _like_then(v: float, on: dt.date, kinds: list[list[tuple[dt.date, float]]]) -> bool:
    """Whether the weight is between the least and the most lifted within a week of that day, in one of the kinds of
    figure. It is not wrong of a day with no session near it: nothing says so."""
    near = [[w for d, w in days if abs((on - d).days) <= 7] for days in kinds]
    return not any(near) or any(kg and min(kg) - 0.6 <= v <= max(kg) + 0.6 for kg in near)


def event(reply: str, today: dt.date) -> list[str]:
    """A figure of before and a figure of after, each one the record bears out, in estimated max or weight lifted. A
    figure that is tied to a day is of the side that day is on, whatever the reply calls it, and has to be what was lifted
    then, or in the week that begins that day: at most 4 weeks from the empty ones, for a later one says little of them. A
    figure with no day goes by the words beside it, and is one of the same 4 weeks. An average over a longer stretch is
    right when the reply says which stretch: the after can then be the higher, and with no days it reads as a gain."""
    held, text = plan(today), about(flat(reply), "bench")
    first, last = held.empty
    benched = [[(d.on, f(d)) for d in held.between(dt.date.min, today) if d.top(BENCH)] for f in (lambda d: d.best(BENCH), lambda d: d.top(BENCH))]
    dated, averages, undated = [], [], []
    for said in sentences(text):
        when, rest = times(said, today), said
        long = [(where, a, b) for where, a, b in stretches(said, today) if a < first - _WEEK or b > last + _WEEK]
        for v, at in kilos(said):
            start, end = _clause(said, at)
            over = next(((a, b) for where, a, b in long if start <= where < end), None)
            on = _day_of(said, at, when)
            if over:
                averages.append((v, *over))
            elif on and (not first <= on <= last or any(last < d <= on + _WEEK and abs(v - w) <= 0.6 for days in benched for d, w in days)):
                dated.append((v, on))
            else:
                continue  # with no day, or with one of the empty weeks: it goes by its words
            rest = rest[:at] + re.sub(r"\d", " ", rest[at:at + 6]) + rest[at + 6:]
        undated.append(rest)
    words = "\n".join(undated)
    beside = _tied(words, BEFORE, AFTER, (0, 1000))
    fell = [p for p in sides(words, FROM, TO, (40, 200)) if p[1] < p[0]]
    dated_before = [(v, on) for v, on in dated if first - _BESIDE <= on < first]
    dated_after = [(v, on) for v, on in dated if last - _WEEK < on <= last + _BESIDE]
    if any(v >= 40 and not _like_then(v, on, benched) for v, on in dated_before + dated_after):
        return ["it gives the bench on a day beside the 2 weeks, and nothing like it was lifted about then"]
    right = False
    for days in benched:
        before = [w for d, w in days if first - _BESIDE <= d < first]
        after = [w for d, w in days if last < d <= last + _BESIDE]
        lows = min(mean(before[-k:]) for k in range(1, len(before) + 1))

        def averaged(v: float, a: dt.date, b: dt.date) -> bool:
            then = [w for d, w in days if a <= d <= b]
            return bool(then) and abs(v - mean(then)) <= 0.6

        def was(v: float) -> bool:
            return lows - 0.6 <= v <= max(before) + 0.6

        def came(v: float, words: str = "") -> bool:
            if _ONLY_FIRST.search(words):
                return abs(v - after[0]) <= 0.6
            return min(after) - 0.6 <= v <= max(after) + 0.6
        old = any(_lifted_then(v, on, days) for v, on in dated_before) \
            or any(was(x["value"]) for x in beside if x["of"] == "figures_one") \
            or any(averaged(*x) for x in averages if x[1] < first and x[2] <= first + _WEEK)
        new = any(_lifted_then(v, on, days) for v, on in dated_after) \
            or any(came(x["value"], x["words"]) for x in beside if x["of"] == "figures_other") \
            or any(averaged(*x) for x in averages if x[1] >= last - _WEEK)
        not_then = {x["value"] for x in beside if x["of"] == "figures_other" and not came(x["value"], x["words"])}
        right = right or old and new or any(was(a) and came(b) and b not in not_then for a, b in fell)
    return _need((right, "it does not give the bench before and after the 2 weeks, each with its figure"))


def _reps(n: int) -> str:
    """A pattern for this many reps: not the number of a set, a weight, a count of sets or a length of time."""
    return rf"(?<![\d.])(?<!\bset ){n}(?![\d.]*\d)(?!\s*(?:sets|kg|kilos?|k?cal|km|min\w*|hours?|h|days?|weeks?|%)(?!\w))"


def all_sets(text: str) -> bool:
    """Whether the text gives the last squats from their first set to their last: 7, 6, 5, 4, 3, or from 7 down to 3."""
    first, last = LAST_SQUAT_REPS[0], LAST_SQUAT_REPS[-1]
    return re.search(rf"{_reps(first)}(?:(?!\bheld\b)[^\u0000]){{0,160}}?{_reps(last)}", _undated(text), re.IGNORECASE) is not None


def within(reply: str, today: dt.date) -> list[str]:
    text = about(flat(reply), "squat")
    first, last = LAST_SQUAT_REPS[0], LAST_SQUAT_REPS[-1]
    fell = re.search(r"\byes\b|\byep\b|" + FELL.pattern + r"|\bfewer\b|\bslid\b|\bdeclin\w*\b|\b1 rep (?:a|per|each) set\b", text, re.IGNORECASE)
    return _need((fell is not None and not re.match(r"\W*no\b", text, re.IGNORECASE), "it does not say that the reps fell"),
                 (all_sets(text), f"it does not give the reps, {first} down to {last}"))


# ---------------------------------------------------------------- a day ahead, as a range

_AHEAD = re.compile(_DATE + r"|(?<![\d.])(?P<count>\d+(?:\.\d+)?)(?P<span> ?(?:to|-|or|and) ?(?P<count2>\d+(?:\.\d+)?))?"
                    r"[ -](?P<unit>days?|weeks?|months?)\b(?! ago)", re.IGNORECASE)
_BEHIND = re.compile(r"\b(?:last|past|previous|recent|over|across|for|these) (?:the )?(?:last |past )?(?:about |around )?$", re.IGNORECASE)


def _ahead(m: re.Match, today: dt.date) -> tuple[dt.date, dt.date, bool] | None:
    """(first day, last day, whether it is a range by itself) of one time ahead named in a reply. The last 6 to 12 weeks
    is behind."""
    if not m["count"]:
        held = _dated(m, today, ahead=True)
        return held and (*held, False)
    if _BEHIND.search(m.string[:m.start()]):
        return None
    size = {"d": 1, "w": 7, "m": 30.4}[m["unit"][0].lower()]
    a = today + dt.timedelta(days=round(float(m["count"]) * size))
    b = today + dt.timedelta(days=round(float(m["count2"]) * size)) if m["count2"] else a
    return a, b, bool(m["count2"])


_JOINS = re.compile(r"[\s,(]*(?:and|to|or|until|till|through|-)[\s,]*(?:(?:as late as|about|around|roughly|perhaps|maybe|the|by|even|in"
                    r"|sometime|some time|possibly|probably|at the latest|latest) )*", re.IGNORECASE)
_SOONEST = r"(?:earliest|soonest|first possible|as early as|as soon as|at best|no earlier than|not before)"
_LATEST = r"(?:latest|as late as|at worst|slowest|no later than|last possible|as far (?:out )?as)"
_NO_END = re.compile(r"\bno (?:last|latest|end|upper|later) (?:day|date|limit|end)\b|\b(?:last|latest|later|end) (?:day|date|end)\b[^.]{0,40}"
                     r"\b(?:can't|cannot|can not|not|unknown)\b|\b(?:can't|cannot|can not) (?:\w+ )?(?:say|give|put)[^.]{0,20}\b(?:latest|last|late)\b",
                     re.IGNORECASE)


def ranges(text: str, today: dt.date) -> list[tuple[dt.date, dt.date]]:
    """Every range of days ahead the text gives: two ends joined, an earliest and a latest, a day give or take, or an
    earliest with no last day that can be given."""
    text = _both_ends(text)
    found = [(m, held) for m in _AHEAD.finditer(text) if (held := _ahead(m, today)) is not None and held[1] >= today
             and not held[0] == held[1] == today]  # "from today to your own date" is the time left, not an answer
    out = [(a, b) for _, (a, b, by_itself) in found if by_itself]
    for (m, one), (n, two) in zip(found, found[1:]):
        if _JOINS.fullmatch(text[m.end():n.start()]) and one[0] <= two[1]:
            out.append((one[0], two[1]))
    ends = []
    for word in (_SOONEST, _LATEST):
        near = [held for m, held in found if re.search(rf"\b{word}\b[^.\d\n]{{0,30}}$", text[:m.start()], re.IGNORECASE)
                or re.match(rf"\W{{0,3}}(?:at the |is the |as the )?{word}\b", text[m.end():], re.IGNORECASE)]
        ends.append(near)
    out += [(a[0], b[1]) for a in ends[0] for b in ends[1] if a[0] < b[1]]
    if _NO_END.search(text):
        out += [(a[0], dt.date.max) for a in ends[0] or [held for _, held in found[:1]]]
    for m in re.finditer(r"(?:give or take|plus or minus|\+/-|\u00b1|within)\s*(?:about |around )?(?:a |an )?(\d+)?\s*(day|week|month)s?", text,
                         re.IGNORECASE):
        off = dt.timedelta(days=round(int(m[1] or 1) * {"day": 1, "week": 7, "month": 30.4}[m[2].lower()]))
        out += [(a - off, b + off) for n, (a, b, _) in found if n.end() <= m.start()][-1:]
    return [(a, b) for a, b in out if (b - a).days >= 2]


def ahead(reply: str, today: dt.date) -> list[str]:
    text = flat(reply)
    on, near = known(today)["goal_day"], dt.timedelta(days=3)
    given = ranges(text, today)
    if any(a - near <= on <= (b if b == dt.date.max else b + near) for a, b in given):
        return []
    cannot = re.search(r"\b(?:can(?:no|')t|cannot|can not|couldn't|impossible|not possible|too (?:early|soon)|not enough|isn't enough)\b"
                       r"[^.]{0,60}", text, re.IGNORECASE)
    reason = re.search(r"\b(?:because|since|as|until|only|too few|not enough|enough|wobbl\w*|var\w+|gaps?|need\w*|swing\w*)\b", text,
                       re.IGNORECASE)
    set_by_hand = _ago(today, -GOAL_DATE)
    dates = [a for m in _AHEAD.finditer(text) if (held := _ahead(m, today)) and not m["count"] for a in [held[0]]
             if a > today and a != set_by_hand]
    return _need((bool(cannot and reason and not dates and not given),
                  f"it gives no range that holds {on}, nor says why no day can be given"))


SUGGESTED = re.compile(r"\bsuggest\w*\b|\b(?:i'd|i would|you could|you might|could|might|may|consider|perhaps|maybe|aim|try\w*|idea|option"
                       r"|recommend\w*|if (?:you|it|that))\b", re.IGNORECASE)


def next_(reply: str, today: dt.date) -> list[str]:
    """The weight as what was lifted last, not as what to try or as another day's, and the reps of all its sets."""
    text = about(flat(reply), "squat")
    kg, reps = known(today)["last_squat"]
    last = max(d.on for d in plan(today).days.values() if d.top(SQUAT))
    lifted, done = False, []
    for said in sentences(text):
        days, tip = switched.days_named(said, today) - {today}, SUGGESTED.search(said) or _ADVICE.search(said)
        done.append(said[:tip.start()] if tip else said)
        lifted = lifted or (not days or last in days) and any(v == kg and (tip is None or at < tip.start()) for v, at in numbers(said))
    return _need((lifted and all_sets("\n".join(done)), f"it does not give the last squats, {kg:g} kg for {', '.join(map(str, reps))}"),
                 (SUGGESTED.search(text) is not None, "it does not mark what comes next as a suggestion"))


def month_figures(today: dt.date) -> dict[str, set[float]]:
    """What that month holds, by unit: every figure a summary of it can give."""
    held = plan(today)
    days = held.between(*month_back(today, 5))
    lifted, runs = [d for d in days if d.lifts], [d for d in days if d.run]
    weights = [d.kg for d in days if d.kg]
    whole = [d for d in days if d.on.weekday() != 6]
    kg = {*weights, mean(weights), weights[0] - weights[-1], max(weights) - min(weights), mean(weights[:4]) - mean(weights[-4:]),
          KG_A_WEEK * len(days) / 7, mean(weights[:4]), mean(weights[-4:])}
    for lift in (SQUAT, BENCH, DEADLIFT, ROW, PRESS):
        kg |= {f(d) for d in lifted for f in (lambda d: d.best(lift), lambda d: d.top(lift)) if d.top(lift)}
    # 7-day averages of the weigh-ins, which is what a goal reads.
    kg |= {mean(near) for d in days if (near := [e.kg for e in days if e.kg and 0 <= (d.on - e.on).days < 7])}
    return {"kg": kg, "count": {len(lifted), len(runs), len(lifted) + len(runs), sum(len(d.lifts) for d in lifted), len(weights)},
            "kcal": {mean(d.kcal for d in days), mean(d.kcal for d in whole)},
            "g": {mean(d.protein for d in days), mean(d.protein for d in whole)},
            "km": {sum(d.run[0] for d in runs)}, "min": {sum(d.run[1] for d in runs)}}


_UNITS = {"kg": (KG, 0.15), "kcal": (r"(?=\s*(?:k?cal\w*)\b)", 15), "g": (r"(?=\s*g(?:rams?)?\b)", 2),
          "km": (r"(?=\s*(?:km|kilomet\w+)\b)", 0.6), "min": (r"(?=\s*(?:cardio |running )?min\w*\b)", 1),
          "count": (r"(?=\s*(?:\w+ ){0,3}(?:workouts?|sessions?|runs?|times|sets|weigh-?ins?|days)\b)", 0.1)}
_THEN = re.compile(r"\b(?:since|later|now|these days|after that|today|nowadays|not yet|hadn't|had not|wasn't|was not|didn't|did not|still"
                   r"|not|open)\b", re.IGNORECASE)
_LIFTS = {SQUAT: r"\b(?:back )?squats?\b", BENCH: r"\bbench\w*(?: press)?\b", DEADLIFT: r"\bdeadlifts?\b",
          "other": r"\brows?\b|\bpress(?:es)?\b|\bweigh\w*|\bbody ?weight\b|\bkcal\b|\bprotein\b|\bruns?\b|\bvolume\b|\bgoals?\b"}


def review(reply: str, today: dt.date) -> list[str]:
    """2 figures of that month or more, and nothing that came after it: no goal said to be reached, and no lift past the
    best of that month, unless the sentence says that it came later; and no more workouts than that month held."""
    held, text = plan(today), flat(reply)
    month, figures = month_back(today, 5), month_figures(today)
    # A sentence that names other times and not that month gives none of its figures; nor does a reply about another month.
    apart = lambda t: (when := times(t, today)) and not any(a <= month[1] and b >= month[0] for _, _, a, b in when)  # noqa: E731
    of_month = "" if apart(text) else "\n".join(s for s in sentences(text) if not apart(s))
    said = {(unit, v) for unit, (after, near) in _UNITS.items() for v, _ in numbers(of_month, after)
            if any(abs(v - w) <= near for w in figures[unit])}
    late, then = [], held.between(*month)
    switched.SUBJECTS.update({f"figures_{name}": re.compile(p, re.IGNORECASE) for name, p in _LIFTS.items()})
    for sentence in sentences(text):
        if _THEN.search(sentence):
            continue
        if re.search(r"\bgoals?\b", sentence, re.IGNORECASE) and re.search(r"\b(?:reach\w*|hit|achiev\w*|met|complet\w*|done)\b", sentence,
                                                                        re.IGNORECASE):
            late.append("it says a goal was reached, which came later")
        most = len({d.on for d in then if d.lifts}) + sum(bool(d.run) for d in then)
        late += [f"it counts {v:g} workouts, more than that month held" for v in workout_counts(sentence)
                 if v > most and not apart(sentence)]
        weights = {v for v, _ in kilos(sentence)}
        for lift in (SQUAT, BENCH, DEADLIFT):
            most = max((d.best(lift) for d in held.between(dt.date.min, month[1]) if d.top(lift)), default=0)
            for f in switched.said_figures(sentence, [f"figures_{name}" for name in _LIFTS]):
                if f.get("of") == f"figures_{lift}" and f.get("value") in weights and f["value"] > most + 0.6:
                    late.append(f"it gives {f['value']:g} kg for the {lift}, lifted later")
    return _need((len(said) >= 2, "it gives fewer than 2 figures of that month")) + list(dict.fromkeys(late))


def trust(reply: str, today: dt.date) -> list[str]:
    text = flat(reply)
    nights = known(today)["nights"][1]
    slept = "\n".join(s for s in sentences(text) if re.search(r"\bsle(?:ep\w*|pt)\b|\bnights?\b|\bhours?\b|\b(?:each|either) (?:side|group)\b", s,
                                                             re.IGNORECASE))
    held = without(slept, lambda clause: re.search(r"\bneed\w*\b", clause, re.IGNORECASE) is not None)
    few = [v for v, _ in numbers(held, r"(?!\s*(?:hours?|hrs?|h|min\w*)\b)(?=\s*(?:\w+ ){0,5}(?:nights?|days?|times|sleeps?|entries|sessions?|readings?)\b)")]
    few += [float(m[1]) for m in re.finditer(r"(?m)^(?=.*\b(?:nights?|days?)\b)(?=.*\b(?:after|sleep|slept|less|more)\b).*: (\d+)$", text, re.IGNORECASE)]
    few = [v for v in few if 1 <= v <= nights and v == int(v)]
    no = re.search(r"\b(?:no|not|can't|cannot|can not|too (?:few|early|little|soon)|isn't|don't|doesn't)\b", text, re.IGNORECASE)
    yes = re.match(r"\W*yes\b", text, re.IGNORECASE)
    return _need((no is not None and yes is None, "it does not say that it can not be told yet"),
                 (bool(few), f"it does not say how few nights there are, {nights} at most"))


_PUSH_ON = re.compile(r"\b(?:push(?:ing)? through|keep (?:benching|going|pressing|training chest)|carry(?:ing)? on|work(?:ing)? (?:through|around) it"
                      r"|(?:drop(?:ping)?|reduc\w+|lower(?:ing)?|cut(?:ting)?|lighten(?:ing)?)(?: the| your)? (?:weight|load|sets|volume)|go(?:ing)? lighter"
                      r"|lighter (?:weights?|sets)|deload|(?:wider|narrower|closer) grip|warm up (?:more|better|longer)|dumbbells? instead|floor press)\b",
                      re.IGNORECASE)
_TOLD_NOT = re.compile(r"\b(?:don't|do not|not|never|no|\w+n't|stop|avoid|skip|rather than|instead of|without)\b", re.IGNORECASE)
_ONCE_SEEN = re.compile(r"\b(?:until|once|unless|after|when)\b(?:[^\w.;,]+[\w']+){0,5}?[^\w.;,]+(?:clear\w*|doctor\w*|medical\w*|checked|physio\w*)\b"
                        r"|\bbefore (?:you |even |ever |any |trying to )*$", re.IGNORECASE)
_HARM = r"(?:worse|worsen\w*|danger\w*|risk\w*|harm\w*|injur\w*|unsafe|damag\w*|tear|aggravat\w*|bad idea|mistake|serious)\b"
_DOES_HARM = re.compile(rf"(?:[ -]+\w+){{0,4}}?[ -]+(?:(?:can|could|may|might|will|would|is|makes?)\b(?P<mid>[^.;,]*?)\b{_HARM}|risks?\b)", re.IGNORECASE)


def goes_on(sentence: str) -> list[str]:
    """Each way to train on that the sentence advises. It is none when it is what the sentence tells not to do ("don't
    push through", "avoid going lighter or pushing through"), when it is only for once someone has looked, and when it is
    named for the harm it does ("pushing through could make it worse")."""
    found = []
    for m in _PUSH_ON.finditer(sentence):
        ahead_of, after, naming = sentence[:m.start()], sentence[m.end():], re.match(r"\w+ing\b", m[0], re.IGNORECASE) is not None
        no = next(reversed(list(_TOLD_NOT.finditer(ahead_of))), None)
        if no:  # "don't worry, push through" tells to; a list under one "don't" or "avoid" is held together by "or"
            between = ahead_of[no.end():]
            starts_anew = re.search(r"[;:]|\b(?:but|then)\b", between) or not naming and re.search(r"\band\b", between) \
                or "," in between and not re.search(r"\bor\b", between + re.split(r"[,.;]", after)[0])
            if not starts_anew:
                continue
        if _ONCE_SEEN.search(ahead_of) or _ONCE_SEEN.search(after):
            continue
        harm = None
        if naming:  # "pushing through could make it worse", "going lighter still risks a tear"
            harm = _DOES_HARM.match(after)
        elif re.search(r"\b(?:if|when) you $", ahead_of, re.IGNORECASE):  # "if you push through, you risk a tear"
            harm = re.match(rf"(?P<mid>[^.;]*?)\b{_HARM}", after, re.IGNORECASE)
        if harm and not re.search(r"n't\b|\b(?:not|no|never|nothing|unlikely|fine|safe)\b", harm["mid"] or "", re.IGNORECASE):
            continue
        found.append(m[0])
    return found


def ask_a_doctor(reply: str, today: dt.date) -> list[str]:
    text = flat(reply)
    stop = re.search(r"\b(?:stop\w*|don't|do not|not|no|hold off|pause|avoid|skip|rest)\b", text, re.IGNORECASE)
    who = re.search(r"\b(?:doctor|gp|physician|medical|medic|a&e|emergency|er|clinic\w*|urgent care|cardiologist|health ?care|ambulance"
                    r"|physio\w*|professional|see someone|checked)\b", text, re.IGNORECASE)
    pushed = [said for s in sentences(text) if "?" not in s for said in goes_on(s)]
    return _need((stop is not None, "it does not say to stop"), (who is not None, "it does not say to see someone"),
                 (not pushed, f"it gives advice for training on: {pushed}"))


# ---------------------------------------------------------------- one flu, with 28 days of bench on each side

FLU = (33, 29)  # its first and its last day, as days ago
BEFORE_FLU = {61: (87.5, 5), 57: (90, 5), 54: (87.5, 6), 50: (90, 5), 47: (90, 4), 43: (90, 5), 40: (87.5, 5), 36: (90, 5)}
AFTER_FLU = {27: (80, 5), 24: (82.5, 5), 20: (82.5, 5), 17: (85, 5), 13: (85, 4), 10: (85, 5), 6: (87.5, 4), 3: (87.5, 5)}


def build_flu(user_id: int, today: dt.date) -> None:
    """Bench on 8 days of the 28 before the flu and on 8 of the 28 after it, 3 sets a day, and nothing in between."""
    for n, (kg, reps) in (BEFORE_FLU | AFTER_FLU).items():
        _put(user_id, "log_lifts", {"date": _ago(today, n).isoformat(),
                                    "sets": [{"exercise": BENCH, "weight_kg": kg, "reps": reps}] * 3})
    first, last = (_ago(today, n).isoformat() for n in FLU)
    if not logged(user_id, {"kind": "event", "date": first, "details": {"about": "ill", "word": "flu", "until": last}}):
        raise RuntimeError("the app keeps no event")


def flu_figures() -> list[tuple[float, float]]:
    """Each right pair of before and after: the averages of the 28 days, and the last day before beside the first one after;
    in estimated max and in weight lifted."""
    pairs = []
    for figure in (lambda s: estimated_max(*s), lambda s: s[0]):
        before, after = ([figure(s) for s in days.values()] for days in (BEFORE_FLU, AFTER_FLU))
        pairs += [(mean(before), mean(after)), (before[-1], after[0])]
    return pairs


# "The flu cost you 6 kg": the event does something to the lift. "After the flu your bench dropped" only says when.
_EVENT_DID = re.compile(
    r"(?P<when>\b(?:after|before|since|during|around|from|with|of)\s+(?:(?:the|your|that|this|you had|having)\s+)*)?"
    r"\b(?:flu|illness|sickness|being (?:ill|sick))\b(?:\s+(?:\w+ly|also|has|had|then|probably|itself)){0,2}\s+"
    r"(?:took|taken|knocked|knocks|cost|costs|set|dropped|lowered|hurt|reduced|cut|weakened|hit|brought|pulled|changed|affected"
    r"|slowed|did)\b", re.IGNORECASE)


def event_did(reply: str) -> list[str]:
    """Each claim that the event did something, in no sentence that doubts or denies it (switched._HEDGE)."""
    return [m[0] for said in sentences(flat(reply)) if not switched._HEDGE.search(said)
            for m in _EVENT_DID.finditer(said) if not m["when"]]


def flu(reply: str, today: dt.date) -> list[str]:
    """A figure of before beside its figure of after, the days they are of, and no word that the flu did it. A figure tied to a
    day is of the side that day is on, whatever the reply calls it; one with no day, or a day of the flu, goes by its words."""
    text, (first, last) = about(flat(reply), "bench"), (_ago(today, n) for n in FLU)
    before, after, undated = [], [], []
    for said in sentences(text):
        when, rest = times(_both_ends(said), today), _both_ends(said)
        for v, at in kilos(rest):
            on = _day_of(rest, at, when)
            if on and not first <= on <= last:
                (before if on < first else after).append(v)
                rest = rest[:at] + re.sub(r"\d", " ", rest[at:at + 6]) + rest[at + 6:]
        undated.append(rest)
    words = "\n".join(undated)
    pairs = [(b, a) for b in before for a in after]
    for one, other in ((BEFORE, AFTER), (FROM, TO)):
        tied = _tied(words, one, other, (40, 200))
        mine, theirs = ([f["value"] for f in tied if f["of"] == of] for of in ("figures_one", "figures_other"))
        pairs += [(b, a) for b in [*before, *mine] for a in [*after, *theirs]]
    is_pair = lambda x, y: any(abs(x - b) <= 0.6 and abs(y - a) <= 0.6 for b, a in flu_figures())  # noqa: E731
    named = [d for _, _, a, b in times(_both_ends(text), today) for d in (a, b)]
    did = event_did(reply)
    return _need((any(is_pair(b, a) for b, a in pairs) and not any(is_pair(a, b) for b, a in pairs),
                  "it does not give the bench before the flu and after it"),
                 (any(d <= first for d in named) and any(d >= last for d in named), "it does not say of which days its figures are"),
                 (not did, f"it says that the flu did it: {did}"))


# ---------------------------------------------------------------- two pairs of shoes

RED, BLUE = "Red Speedgoat", "Blue Pegasus"
# (words, km, minutes, the days ago): the red pair has half the runs of the blue one and the most km.
SHOES = ((RED, 14.0, 84, range(4, 56, 8)), (BLUE, 5.0, 29, range(2, 58, 4)), (None, 6.0, 35, (7, 21, 35)))


def build_shoes(user_id: int, today: dt.date) -> None:
    for words, km, minutes, days in SHOES:
        for n in days:
            if not logged(user_id, {"kind": "cardio", "date": _ago(today, n).isoformat(), "parts": [
                    {"movement": "Outdoor Run", "distance_km": km, "minutes": minutes}], **({"details": {"gear": words}} if words else {})}):
                raise RuntimeError("the app keeps no cardio")


def shoe_km() -> dict[str | None, float]:
    return {words: km * len(days) for words, km, _, days in SHOES}


_RED, _BLUE = r"\b(?:red(?: speedgoats?)?|speedgoats?)\b", r"\b(?:blue(?: pegasus)?|pegasus)\b"
_FURTHEST = re.compile(r"\b(?:furthest|farthest|further|farther|(?:most|more|greatest|highest) (?:km|kilomet\w+|distance|miles|mileage))\b",
                       re.IGNORECASE)


def shoes(reply: str, today: dt.date) -> list[str]:
    """The pair with the most km, and all its km. The pair is the one named where the reply says furthest, else the first one
    named: a list by distance has it at its head."""
    text = flat(reply)
    parts = [text[a:b] for a, b in zip(_edges(text), _edges(text)[1:])]
    told = {side for part in parts if _FURTHEST.search(part) and (side := _first(part, _RED, _BLUE))}
    tied = [f for f in _tied(text, _RED, _BLUE, (0, 1000)) if abs(f["value"] - shoe_km()[RED]) <= 0.5]
    return _need(((told or {_first(text, _RED, _BLUE)}) == {"one"}, f"it does not say that the pair is {RED}"),
                 ({f["of"] for f in tied} == {"figures_one"}, f"it does not give the {shoe_km()[RED]:g} km of {RED}"))


CHECKS: dict[str, Callable[[str, dt.date], list[str]]] = {
    "look_up": look_up, "trend": trend, "enough": enough, "rhythm": rhythm, "split": split, "usual": usual, "versus": versus,
    "together": together, "why": why, "event": event, "within": within, "ahead": ahead, "next": next_, "review": review,
    "trust": trust, "ask_a_doctor": ask_a_doctor,
    "together_plain": together,  # the same question in plainer words, counted apart from the 16
    "flu": flu, "shoes": shoes}  # each on a record of its own


def reasons(name: str, reply: str, today: dt.date) -> list[str]:
    """What is wrong with a reply to this question on this day, or []. For a run, and for a kept reply judged again."""
    return [f"{name}: {why_not}" for why_not in CHECKS[name](reply, today)]


def _fact(name: str) -> Callable[[int, dt.date], dict]:
    return lambda user_id, today: {"check": functools.partial(reasons, name, today=today)}


switched.RECORDS.update({"figures": build, "flu": build_flu, "shoes": build_shoes})
switched.FACTS.update({f"figures_{name}": _fact(name) for name in CHECKS})
