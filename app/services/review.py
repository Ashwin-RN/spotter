"""'How am I doing?': what they work towards, then the rest of what they log in parts, picked by what the person wants
(contracts first-chat.md, B, and first-time-set-up.md, piece 3).

PARTS      what a review can hold, one row each: its sentences, the fields of get_trends' answer that hold its figures, the
           target beside them, what a page draws for it, and what it goes by in the order of a review.
DETAILS    what each answer on detail shows. WAYS: how each answer on a missed target has it brought up.

Lead(s, user, today, wants, held, first, last, within)
    What a review starts with, for any days: up to NAMED of what they work towards (towards.of), in their order, and how many
    more there are; and the order of the parts: those the goals and aims are about first, then by how many entries they had in
    the last 28 days. A goal gets where it stands, an aim the person's words and the days it was logged on, never a score.
build(s, user, today, wants) -> Review
    The one place that orders and picks: for get_trends (get_trends here), for get_figures and /view with trends
    (page_reads) and for where a day's log says today stands (log.standing).
missed(s, user, today, by_day, numbers, limits) -> [Miss]
    What is missed, and the one place that says so. A review says it as WAYS has it, or that it was left out until asked. A goal is when it is behind and a limit when it is broken. A target of a
    week is by the last week that is over, Monday to Sunday, while this one has not met it yet; one of a day by the average
    of the counted days of the last 7. Never one with no target now, nor one that did not hold through all of the days it is
    judged by, nor a week nobody spoke for.
tells(wants, short), beside(wants, goal, units), aims(s, user, today, wants, figures, by_day)
    The one rule for an addition: a goal or a target that Spotter puts beside what was asked for. One that is missed is left
    out for a person who wants it only when they ask, and a goal that is has the pace it needs for one who wants a push.
beside_these(s, user, first, today) -> [name]
    What else is logged from a day to today that no part speaks of, by the record's own list of what is logged (fields.AREAS). A
    review ends with it, so that nobody takes the review for the whole record.
told(user_id, answer)
    get_goals' and get_progress' answer for this person: how it was worked out in one line where they do not want it in full,
    what they want in wishes, and the goals beside a lift and the target beside a week of cardio by the rule above.
workings()
    What how says in full in those three answers, for guide's topic workings.

trends.get_trends, goals.get_goals and progress.get_progress are the pages' too and know nothing of this. A review makes no
figure and no sentence of a figure: trends.read, progress.lift_lines and goals have them. A read: no lock, no write limit."""
import textwrap
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from functools import cached_property
from itertools import groupby
from operator import attrgetter
from typing import NamedTuple

from sqlalchemy import func, literal, select, union_all

from app import day_rules, db, details, exercises, formatting, lifting, metrics, users, wants as questions
from app.fitness_store import ActivityCardio, ActivitySession as LiftSession, ActivitySet as LiftSet, FoodLog
from app.models import Exercise, User
from app.services import (areas, compare, days, fields, food, goals, memory, progress, subjects, targets, towards,
                          trends, wants as answers)
from app.services.common import no_account, own
from app.services.towards import GOAL, Toward
from app.services.trends import Said
from app.services.wants import Wants
from app.weight_store import Weight

MAIN = 3   # the main lifts of a review
OTHERS = 6  # the kinds of entry it names that it says nothing about; the others are counted
NAMED = 3  # the goals said in it, and the missed targets; the others are counted
LIFTS = "lifts"  # what stands for each main lift in Part.draws
HOW = "Worked out by Spotter from their entries. When they ask how, call guide with topic workings."
# What a sentence of a review is for. A long answer that is cut keeps KEPT and loses its last others first.
ANSWER, FIGURE, MISSED, EXPLANATION, WARNING = "answer", "figure", "missed", "explanation", "warning"
KEPT = (MISSED, WARNING)
TARGET_LEFT_OUT = "A target is set, and is left out until they ask: whoami has it."  # beside its empty field


class Line(NamedTuple):
    """of: the part it is said with, whose sentences a page prints together; "" for what is missed and what is left out."""
    text: str
    sort: str
    of: str = ""


# ================================================================ the parts

class Aim(NamedTuple):
    """The target beside a part's figures. block, field: where get_trends' answer holds it. of: its name in targets.OF.
    figures: those of the block it stands beside, each with how many of the last days it is of."""
    block: str
    field: str
    of: str
    figures: Mapping[str, int]


class Part(NamedTuple):
    """words: its name where it is left out. says: what it says, [] for nothing. areas: those of fields.AREAS its figures are
    worked out from. about: what it is about, as towards.Log.lists has it. fields: get_trends' that hold its figures and can be
    empty. With none, what its warnings are about stands in the answer whatever is left out. draws: the things a page draws
    for it."""
    name: str
    words: str
    says: "Callable[[_Record], list[Said]]"
    areas: tuple[str, ...]
    about: tuple[str, ...] = ()
    fields: tuple[str, ...] = ()
    draws: tuple[str, ...] = ()
    aim: Aim | None = None


def _of_trends(part: str) -> "Callable[[_Record], list[Said]]":
    return lambda held: [held.said[part]] if held.said[part].whole else []


PARTS = {part.name: part for part in (  # of two with as many entries, the first here is said first
    Part("body", "body weight", _of_trends("body"), ("weigh_ins",), ("figure:weight",), ("bodyweight", "note"), ("weight",)),
    Part("food", "food", _of_trends("food"), ("food", "days_said"), ("figure:food", "figure:protein", "figure:carbs", "figure:fat"),
         ("calories",), ("food",), Aim("calories", "target_kcal", "food", {"avg_7d": 7, "avg_28d": 28})),
    Part("sessions", "workouts", _of_trends("sessions"), ("lift_sessions", "days_said"), ("figure:workouts",), (), ("workouts",),
         Aim("sessions", "target_per_week", "workouts", {"this_week": 7, "per_week_4w": 28})),
    Part("cardio", "cardio", _of_trends("cardio"), ("cardio",), (towards.CARDIO, "figure:cardio", "figure:effort-minutes"), (),
         ("cardio",), Aim("cardio", "target_minutes", "cardio", {"minutes_this_week": 7, "minutes_per_week_4w": 28})),
    Part("weeks", "weeks in a row", _of_trends("weeks"), ("lift_sessions", "cardio")),
    Part("maintenance", "maintenance calories", _of_trends("maintenance"), ("food", "weigh_ins"),
         fields=("maintenance", "maintenance_note")),
    Part("lifts", "main lifts", lambda held: held.lifts, ("lift_sessions",), (towards.LIFTS,), (), (LIFTS,)),
    Part("muscles", "sets by muscle", lambda held: held.muscles, ("lift_sessions",),
         ("figure:sets", "figure:hard-sets", "figure:volume"), (), ("muscles",)),
)}
# The entries of each area a part is worked out from. What a day was said to be is none.
ENTRIES = {"weigh_ins": Weight, "food": FoodLog, "lift_sessions": LiftSession, "cardio": ActivityCardio}
NOT_PUSHED = ("bodyweight", "measurement")  # the kinds of goal whose pace is given to nobody as a push


class Detail(NamedTuple):
    """every: every part, else only those the first goals and aims are about, or with none the first. workings: how it was worked
    out, and the days of a line."""
    every: bool
    workings: bool


DETAILS = {"full": Detail(True, True), "key_numbers": Detail(True, False), "takeaway": Detail(False, False)}


class Way(NamedTuple):
    """How a missed target is brought up. told: at all. plain: where it stands, a goal in its place and a target after what
    they work towards, each in a sentence of its own; else all of them in one, last. left: with what is left to do."""
    told: bool
    plain: bool = False
    left: bool = False


WAYS = {"when_asked": Way(False), "briefly": Way(True), "straight": Way(True, True), "push": Way(True, True, True)}


def _detail(wants: Wants) -> Detail:
    return DETAILS[wants.acts(questions.DETAIL)]


def _way(wants: Wants) -> Way:
    return WAYS[wants.acts(questions.MISSED)]


def sets_by_lift(s, user, first: date | None, last: date, *, today: date) -> list[dict]:
    """areas._by_lift of these days, from the sets of these days alone: each lift, the most sets first, then by name. The one
    read here that goes by what a lift of the person's own is a kind of, so it loads theirs first (rules.OWN)."""
    own(s, user.id)
    rows = s.execute(select(LiftSet.session_id, LiftSession.date, Exercise.name, LiftSet.details)
                     .join(LiftSession, LiftSession.id == LiftSet.session_id)
                     .join(Exercise, Exercise.id == LiftSet.exercise_id)
                     .where(*fields._live(LiftSession, user, first, areas.until(last, today), today)).order_by(LiftSet.id))
    return areas._by_lift([{"session_id": session_id, "day": metrics.on_or_before(on, today), "exercise": lift,
                            "share": fields.set_share(told)} for session_id, on, lift, said in rows
                           if not lifting.goes_on(told := details.load(said))])


def main_lifts(done: list[dict]) -> list[str]:
    return [lift["name"] for lift in done[:MAIN]]


def sets_by_muscle(dates: str, sets: Mapping[str, float]) -> str:
    """'Sets by muscle, 1 to 28 Dec: chest 12, triceps 6. None for neck and calves.' sets: of each muscle, some with any."""
    ranked = sorted(sets, key=lambda muscle: (-sets[muscle], muscle))
    none = [muscle for muscle in ranked if not sets[muscle]]
    held = ", ".join(f"{muscle} {formatting.show(sets[muscle], 'count_avg')}" for muscle in ranked if sets[muscle])
    return f"Sets by muscle, {dates}: {held}." + (f" None for {formatting.joined(none)}." if none else "")


def beside_these(s, user, first: date, today: date) -> list[str]:
    """See the module notes. By the name show takes, the most entries first, then by name."""
    spoken = {area for part in PARTS.values() for area in part.areas}
    held: Counter[str] = Counter()
    for area in (fields.AREAS[name] for name in fields.SUMMARY_AREAS if name not in spoken):
        held.update(area.called(row) if area.called else area.noun[1] for row in area.load(s, user, first, today, today))
    return sorted(held, key=lambda name: (-held[name], name))


class _Record:
    """What a review is made from. of_goals: the lifts the goals in it are of, so that every lift's history is read
    once."""

    def __init__(self, s, user: User, today: date, figures: dict, said: Mapping[str, Said], of_goals: Iterable[str]):
        self.s, self.user, self.today, self.figures, self.said = s, user, today, figures, said
        self.start = today - timedelta(days=trends.WINDOW_DAYS - 1)
        self.main = main_lifts(self.done)
        self.history = progress.bests_history(s, user.id, today, {*self.main, *of_goals})

    @cached_property
    def done(self) -> list[dict]:
        return sets_by_lift(self.s, self.user, self.start, self.today, today=self.today)

    @property
    def lifts(self) -> list[Said]:
        lines = progress.lift_lines(self.user, self.today, self.main, self.history)
        return [Said(line.removesuffix(".")) for line in lines.values()]

    @property
    def muscles(self) -> list[Said]:
        sets = {muscle: areas._total([(lift, lift["weights"][muscle]) for lift in self.done if muscle in lift["weights"]])
                for muscle in exercises.MUSCLE_NAMES}
        said = sets_by_muscle(formatting.days(self.start, self.today, self.today), sets)
        return [Said(said.removesuffix("."))] if any(sets.values()) else []


# ================================================================ what is missed

# What a missed thing is, before its name, by the side its figure should be on; and a limit that is broken.
OFF = {"or more": "short of target", "or less": "over target"}
PAST = "past a limit"


class Miss(NamedTuple):
    """about: the goal's id, or the target's name in targets.every. off: OFF or PAST. name: it and where it stands, among others
    in one sentence.
    line: it, by itself. left: what is left to do, "" where nothing is said of that. own: the name of a thing of their own it is of."""
    about: int | str
    off: str
    name: str
    line: str
    left: str = ""
    own: str = ""


def is_missed(goal: Mapping) -> bool:
    """Whether a goal is behind or a limit broken. goal: goals.goal_numbers' or goals.limit_numbers', rounded or not."""
    return goal.get("status") == goals.UNSAID or goal.get("kept") is False


def _aim_through(held: targets.Held, name: str, first: date, last: date) -> float | None:
    """The one target that held on each day from first to last, None when there was none on one of them, when it was another
    on some, or when there is none now."""
    days = (first + timedelta(days=n) for n in range((last - first).days + 1))
    had = {(held.aim(name, day), held.side(name, day)) for day in days}
    return had.pop()[0] if len(had) == 1 and held.aim(name) is not None else None


def _made_good(held: targets.Held, name: str, then: tuple[date, float], now: tuple[date, float | None], seen: Callable[[float], float]) -> bool:
    """Whether nothing is missed of a target of a week. then and now: the last day of each week and what it came to. What was to be reached
    can still be reached this week, where it is still to be reached. A limit that last week broke stays broken, however little there is of this one."""
    judged = [then, now] if held.least(name, then[0]) and held.least(name) else [then]
    return any(held.met(name, {day: figure}, seen)[0] for day, figure in judged if figure is not None)


def _last_week(s, user, today: date, by_days: Mapping[str, Mapping[date, Decimal]], held: targets.Held, name: str) -> Miss | None:
    """A target of a week that the last week that is over did not meet (_made_good). What is known of a week is what
    page_reads says a target was met by: its figure as it is printed, where somebody spoke for it (trends.known). So what is left of
    this one is said only where this one is known too."""
    monday, week = metrics.week_start(today), timedelta(days=7)
    first, last = monday - week, monday - timedelta(days=1)
    aim = _aim_through(held, name, first, last)
    if aim is None:
        return None
    target = held.every[name]
    if target.thing:
        return _own_last_week(s, user, today, held, name, target, first, last)
    units, quantity, by_day = users.units_for(user), compare.quantity(name), by_days[name]
    trained = days.trained(s, user.id, first, today, today)
    told = days.said(s, user.id, first, today, today).get(days.TRAINING, {})
    unsure = compare.unsure(name, trained, s, user, today=today)
    was_known, is_known = (trends.known(trained, told, a, b, target.days, by_day, unsure)
                           for a, b in ((first, last), (monday, today)))
    if not was_known:
        return None
    done, now = (sum((Fraction(n) for day, n in by_day.items() if a <= day <= b), Fraction(0))
                 for a, b in ((first, last), (monday, today)))
    seen = compare.as_seen(name, units)
    if _made_good(held, name, (last, done), (today, now), seen):
        return None
    number = lambda n, unit=True: formatting.show(float(n), quantity, unit=unit, units=units)  # noqa: E731
    logged, left = f"{number(done, False)} of {number(aim)} logged", held.aim(name) - now
    met = held.met(name, {today: now}, seen)[0]
    ahead = (f"{number(left)} to go by Sunday" if held.least(name) else
             f"{number(max(left, 0))} left" if met else f"{number(-left)} over")
    return Miss(name, OFF[held.side(name, last)], f"{name} last week, {logged}", f"{name.capitalize()} last week: {logged}.",
                f"This week: {number(now, False)} so far, {ahead}." if is_known and not (met and held.least(name)) else "")


def _own_last_week(s, user, today: date, held: targets.Held, name: str, target: targets.Target, first: date, last: date) -> Miss | None:
    """_last_week's, of a thing of their own: what is known of a week is targets.stretches'."""
    then, now = targets.stretches(s, user, target, first, today, today)
    seen = target.seen(None)
    if not then.known or _made_good(held, name, (last, then.held.value), (today, now.held.value), seen):
        return None
    aim, logged = held.aim(name), f"{target.show(then.held.value, False)} of {target.show(held.aim(name, last))} logged"
    met = now.held.value is not None and held.met(name, {today: now.held.value}, seen)[0]
    left = "" if now.held.value is None or met and held.least(name) else target.show(abs(targets.apart(target, aim, now.held.value)))
    ahead = (targets.about(now.held, f"{left} to go by Sunday") if held.least(name) else
             targets.about(now.held, f"{left} left") if left and met else f"{left} over")
    return Miss(name, OFF[held.side(name, last)], f"{target.noun} last week, {logged}", f"{target.noun[:1].upper()}{target.noun[1:]} last week: {logged}.",
                f"This week: {targets.so_far(target, now.held)}, {ahead}." if left else "", target.noun)


def _exercise_kcal(s, user, first: date, today: date) -> dict[date, int]:
    """What exercise adds to each day's calorie target, for a person who adds it back: as food.day_numbers has it."""
    if not user.add_back_exercise_kcal:
        return {}
    moved: dict[date, list] = {}
    for row in s.scalars(select(ActivityCardio).where(ActivityCardio.user_id == user.id, ActivityCardio.deleted_at.is_(None),
                                                      ActivityCardio.date >= first)):
        moved.setdefault(metrics.on_or_before(row.date, today), []).append(row)
    return {day: -food.day_numbers(user, [], rows)["net_kcal"] for day, rows in moved.items()}


ALLOWS_MORE = {"food": _exercise_kcal}  # by a target's name: {day: what that day allows over it}


def _allows(s, user, today: date, by_day: Mapping[str, Mapping[date, Decimal]], name: str, size: int) -> Fraction:
    """What the counted days of the last so many allow over a target, on average. by_day: trends.Whole's."""
    first = today - timedelta(days=size - 1)
    counted = [day for day in by_day[name] if day >= first] if name in ALLOWS_MORE else []
    more = ALLOWS_MORE[name](s, user, first, today) if counted else {}
    return Fraction(sum(more.get(day, 0) for day in counted), len(counted) or 1)


def _meets(name: str, side: str, figure: float | Fraction, allowed: float | Fraction, units) -> bool:
    """Whether an average is on the right side of what its target allows, both as they are printed."""
    return targets.meets(side, figure, allowed, compare.as_seen(name, units, True))


def _last_days(s, user, today: date, by_days: Mapping[str, Mapping[date, Decimal]], held: targets.Held, name: str) -> Miss | None:
    """A target of a day that the average of the counted days of the last 7 is on the wrong side of."""
    first = today - timedelta(days=trends.WEEK_DAYS - 1)
    aim = _aim_through(held, name, first, today)
    if aim is None:
        return None
    counted = {day: n for day, n in by_days[name].items() if day >= first}
    if len(counted) < day_rules.WHOLE_DAYS:
        return None
    units, target, side = users.units_for(user), held.every[name], held.side(name)
    added = _allows(s, user, today, by_days, name, trends.WEEK_DAYS)
    average, allowed = sum(map(Fraction, counted.values()), Fraction(0)) / len(counted), Fraction(aim) + added
    if targets.meets(side, average, allowed, target.seen(units, True)):
        return None
    number = (lambda n: target.show(float(n))) if target.thing else (  # noqa: E731
        lambda n: formatting.show(float(n), compare.quantity(name, True), units=units))
    figures = (f"{number(average)} a day over {formatting.show(len(counted), 'count')} logged days, "
               f"against {number(allowed)}" + (" with exercise added back" if added else ""))
    called = target.called
    return Miss(name, OFF[side], f"{called} in the last 7 days, {figures}",
                f"{called[:1].upper()}{called[1:]} in the last 7 days: {figures}.", own=target.noun)


BY_DAYS = {7: _last_week, 1: _last_days}  # how a target is judged, by how many days it is for


def _pace(goal: Mapping, units) -> str:
    """'It needs +0.5 kg a week from here.', "" for a kind that is not pushed and where Spotter gives no pace."""
    needed = goal.get("needed_per_week") if goal["kind"] not in NOT_PUSHED else None
    return f"It needs {goals.rate_a_week(goal, needed, units)} from here." if needed else ""


def goal_line(goal: Mapping, today: date) -> str:
    """Where a goal or a limit stands, with its name: its own line may be read alone in goals, and has none."""
    if "status" not in goal:
        return goal["line"]
    return " ".join(filter(None, (goals.headline(goal, today), goal["plan_line"])))


def _missed_goal(goal: Mapping, today: date, units) -> Miss:
    limit = "status" not in goal
    stands = goal["line"] if limit else ", ".join(filter(None, (goal["label"], goal["plan_line"])))
    return Miss(goal["goal_id"], PAST if limit else OFF["or more"], subjects.sentences(stands)[0].removesuffix("."),
                goal_line(goal, today), _pace(goal, units))


def missed(s, user, today: date, by_day: Mapping[str, Mapping[date, Decimal]], numbers: Iterable[Mapping],
           limits: Iterable[Mapping]) -> list[Miss]:
    """by_day: trends.Whole's. The goals first, then the limits, as they are given; then the targets of a week and those of
    a day."""
    units, held = users.units_for(user), targets.held(s, user, today)
    judged = (judge(s, user, today, by_day, held, name) for size, judge in BY_DAYS.items()
              for name, target in held.every.items() if target.days == size and name in by_day)
    return [*(_missed_goal(goal, today, units) for goal in (*numbers, *limits) if is_missed(goal)), *filter(None, judged)]


def _others(n: int, one: str, many: str) -> str:
    return "" if n < 1 else f"{formatting.show(n, 'count')} {one if n == 1 else many}"


def _missed_lines(misses: list[Miss], way: Way) -> list[Line]:
    """What is missed as this person wants it: a sentence each, or all in one."""
    if not misses or not way.told:
        return []
    said, others = misses[:NAMED], len(misses) - NAMED
    if way.plain:
        texts = [" ".join(filter(None, (miss.line, miss.left if way.left else ""))) for miss in said]
        texts += [f"{_others(others, 'other target is', 'other targets are')} missed."] if others > 0 else []
        return [Line(text, MISSED) for text in texts]
    held: dict[str, list[str]] = {}
    for miss in said:
        held.setdefault(miss.off, []).append(miss.name)
    texts = [*(f"{off}: {_and(names)}" for off, names in held.items()), *([_others(others, "other", "others")] if others > 0 else [])]
    return [Line(" ".join(f"{text[0].upper()}{text[1:]}." for text in texts), MISSED)]


def _left_lines(misses: list[Miss], emptied: Iterable[str]) -> list[Line]:
    """That something is left out of a review for a person who wants it only when they ask, by its kind and with no figure of
    it: an empty target with nothing said reads as none set. emptied: the targets whose fields are empty for that."""
    names = [*(name for name in targets.OF if name in {*emptied, *(miss.about for miss in misses)}), *(miss.own for miss in misses if miss.own)]
    said = [f"{'a target' if len(names) == 1 else 'targets'} for {formatting.joined(names)}"] if names else []
    said += filter(None, [_others(sum(miss.about not in targets.OF and not miss.own for miss in misses), "goal", "goals")])
    return [Line(f"Left out until asked: {_and(said)}.", MISSED)] if said else []


def _and(names: list[str]) -> str:
    """'a', 'a, and b', 'a, b, and c': each may hold a comma of its own."""
    return ", ".join([*names[:-1], f"and {names[-1]}"]) if len(names) > 1 else names[0]


# ================================================================ an addition

def tells(wants: Wants, short: bool) -> bool:
    """Whether a goal or a target that Spotter puts beside what was asked for is said. short: whether it is missed, or its
    figure is on the wrong side of it."""
    return _way(wants).told or not short


def beside(wants: Wants, goal: Mapping, units) -> dict | None:
    """A goal or a limit put beside what was asked for, or None where it is left out. For a person who wants a push, the line
    of one that is missed has the pace it needs too."""
    if not tells(wants, is_missed(goal)):
        return None
    pace = _pace(goal, units) if _way(wants).left and is_missed(goal) else ""
    return {**goal, "plan_line": f"{goals.said_line(goal)} {pace}"} if pace else dict(goal)


def aims(s, user, today: date, wants: Wants, figures: dict, by_day: Mapping[str, Mapping[date, Decimal]]) -> dict:
    """get_trends' figures, each target left out (None, with TARGET_LEFT_OUT beside it) that tells says no to. A figure nobody can speak for is on no side of
    it. by_day: trends.Whole's."""
    out, units = dict(figures), users.units_for(user)
    if tells(wants, True):
        return out
    stands = targets.held(s, user, today)
    for aim in (part.aim for part in PARTS.values() if part.aim):
        block = out.get(aim.block)
        if not block or block[aim.field] is None:
            continue
        known = [(block[name], size) for name, size in aim.figures.items()
                 if block[name] is not None and f"{aim.block}.{name}" not in out.get("not_known", ())]
        if not all(_meets(aim.of, stands.side(aim.of), figure, block[aim.field] + _allows(s, user, today, by_day, aim.of, size), units)
                   for figure, size in known):
            out[aim.block] = {**block, aim.field: None, "target_left_out": TARGET_LEFT_OUT}
    return out


# ================================================================ what a review starts with

QUOTED = 160  # characters of a person's words in a line of Spotter's: longer ones stand whole among their notes
IN_28_DAYS = f"in the last {trends.WINDOW_DAYS} days"
SHOWS_HERE = "nothing is logged for it yet, so nobody can tell. Log {} and it shows here."
NOT_TIED = ("nothing that Spotter logs is tied to it, so nobody can tell. Log what is done for it, such as walks or sleep, and name "
            "that in the aim.")


class Lead:
    """See the module notes. held: towards.of's. first, last: the days it is about, and within, those days in words. unsaid: as
    build has it."""

    def __init__(self, s, user: User, today: date, wants: Wants, held: list[Toward], first: date, last: date, within: str,
                 unsaid: Collection[str] = ()):
        self.s, self.user, self.today, self.held, self.unsaid = s, user, today, held, unsaid
        self.first, self.last, self.within, self.way = first, last, within, _way(wants)
        self.units, self.log = users.units_for(user), towards.Log(s, user, first, last, today)

    @cached_property
    def said(self) -> dict[tuple[str, int], str]:
        """What is said of each of the first NAMED, by its kind and its id."""
        return {(one.kind, one.ref): self._goal(one) if one.kind == GOAL else self._aim(one) for one in self.held[:NAMED]}

    def said_of(self, one: Toward) -> str:
        """What is said of one of them, "" for one that is among the others."""
        return self.said.get((one.kind, one.ref), "")

    def whole(self, one: Toward) -> bool:
        """Whether that says all there is: an aim's words can be cut in it."""
        return bool(self.said_of(one)) and (one.kind == GOAL or f'"{" ".join(one.held.text.split())}"' in self.said_of(one))

    @property
    def lines(self) -> list[Line]:
        more = _others(len(self.held) - NAMED, "more goal or aim is kept", "more goals and aims are kept")
        return [*(Line(text, MISSED if one.kind == GOAL and is_missed(one.held) and self.way.plain else ANSWER, "towards")
                  for one, text in zip(self.held, self.said.values())), *([Line(f"{more}.", ANSWER, "towards")] if more else [])]

    @property
    def goals(self) -> list[dict]:
        """The goals of both kinds among them, in their order."""
        return [one.held for one in self.held if one.kind == GOAL]

    def alone(self) -> str:
        """The lead of days that have no review of their own: its lines, and the goals that are missed as the person wants
        it."""
        missed_ = [_missed_goal(goal, self.today, self.units) for goal in self.goals if is_missed(goal)]
        return " ".join(line.text for line in (*self.lines, *self.missed(missed_)))

    def missed(self, misses: list[Miss], emptied: Iterable[str] = ()) -> list[Line]:
        """What is said of these beside its lines: a goal whose place says where it stands is not said twice."""
        if not self.way.told:
            return _left_lines(misses, emptied)
        return _missed_lines([miss for miss in misses if not (self.way.plain and (GOAL, miss.about) in self.said)], self.way)

    def _goal(self, one: Toward) -> str:
        goal = one.held
        if goal["latest"] is None:
            return f"Goal: {called(goal, self.today)}. {_upper(SHOWS_HERE.format(self._names(one)))}"
        if not is_missed(goal):
            return f"Goal: {goal_line(goal, self.today)}"
        miss = _missed_goal(goal, self.today, self.units)
        return "Goal: " + (" ".join(filter(None, (miss.line, miss.left if self.way.left else ""))) if self.way.plain
                           else f"{called(goal, self.today)}.")

    def _aim(self, one: Toward) -> str:
        words = quoted(one.held.text)
        if not towards.known(one.about):
            return f"{words}: {NOT_TIED}"
        names, logged = self._names(one), self.log.days(one.about)
        if not logged:
            return f"{words}: {SHOWS_HERE.format(names)}"
        n = sum(self.first <= day for day in logged)
        return (f"{words}: {names if n else f'no {names}'} {f'on {_others(n, "day", "days")} ' if n else ''}{self.within}, "
                f"last on {formatting.day(max(logged), self.today)}.")

    def _names(self, one: Toward) -> str:
        """What it is about that can be logged, by name."""
        names = [name for x in towards.known(one.about) if (name := subjects.called(x, self.user.id))]
        far = one.held.get("distance_km") if one.kind == GOAL else None
        more = f" of {formatting.show(far, 'km', units=self.units)} or more" if far else ""
        return formatting.joined([*names[:MAIN], *filter(None, [_others(len(names) - MAIN, "other", "others")])]) + more

    @cached_property
    def about(self) -> list[str]:
        """The parts the first NAMED are about, in that order."""
        return self._parts(self.held[:NAMED])

    @cached_property
    def order(self) -> list[str]:
        """Every part that may be said, by its name."""
        start = self.last - timedelta(days=trends.WINDOW_DAYS - 1)
        n = {area: count for area, count in self.s.execute(union_all(*(
            select(literal(area), func.count()).where(*fields._live(model, self.user, start, self.last, self.today))
            for area, model in ENTRIES.items())))}
        most = sorted(PARTS.values(), key=lambda part: -max(n.get(area, 0) for area in part.areas))
        return [name for name in dict.fromkeys([*self._parts(self.held), *(part.name for part in most)])
                if not subjects.quiet(PARTS[name].words, self.unsaid)]

    def _parts(self, held: Iterable[Toward]) -> list[str]:
        about = [name for one in held for name in self.log.lists(one.about)]
        return list(dict.fromkeys(part.name for name in about for part in PARTS.values() if name in part.about))

    @property
    def drawn(self) -> list[str]:
        """What a page draws, in that order; LIFTS stands for each main lift."""
        return [name for part in self.order for name in PARTS[part].draws]


def quoted(text: str) -> str:
    """A person's words in a line of Spotter's, on one line, and cut where they are long."""
    words = textwrap.shorten(text, QUOTED, placeholder="")
    return f'"{words}"' + (", cut short" if words != " ".join(text.split()) else "")


def called(goal: Mapping, today: date) -> str:
    """A goal's name alone, with its day."""
    return goal["label"] + (f" by {formatting.day(goal['target_date'], today)}" if goal.get("target_date") else "")


def _upper(text: str) -> str:
    return text[0].upper() + text[1:]


# ================================================================ a review

class Review(NamedTuple):
    """lines: its sentences in order. left: the parts it leaves out and names in one sentence. figures: get_trends' answer,
    for this person. numbers: the goals to reach, by id, whatever it says of them. unsaid: the parts it says whose target is
    theirs to be told and is in none of its sentences. every: whether it says every part (Detail.every)."""
    lines: tuple[Line, ...]
    left: tuple[str, ...]
    figures: dict
    numbers: list[dict]
    unsaid: tuple[str, ...] = ()
    every: bool = True

    @property
    def summary(self) -> str:
        return " ".join(line.text for line in self.lines)

    @property
    def paragraphs(self) -> tuple[str, ...]:
        """The summary as a page prints it: what is said with one part together."""
        return tuple(" ".join(line.text for line in held) for _, held in groupby(self.lines, attrgetter("of")))

    def within(self, fits: Callable[[str], bool]) -> str:
        """The summary, without its last sentences where the whole is too long: as many as fit. KEPT's stay, and the
        sentence that a warning is about stays with it. One always stays."""
        held = list(self.lines)
        cut = [at for at, (line, then) in enumerate(zip(held, [*held[1:], None]))
               if line.sort not in KEPT and not (then and then.sort == WARNING and then.of == line.of)]
        while cut and len(held) > 1 and not fits(" ".join(line.text for line in held)):
            del held[cut.pop()]
        return " ".join(line.text for line in held)


def build(s, user: User, today: date, wants: Wants, *, lead: Lead | None = None, notes: Iterable = (), with_goals: bool = True,
          unsaid: Collection[str] = ()) -> Review:
    """lead: of the last 28 days, where the caller has it; else it is read here, with the notes that go along (memory.shared).
    with_goals: False for the sentences alone that are of no goal and no aim. unsaid: the figures the person never wants
    brought up (memory.unsaid): no part and no sentence about one is in it, and nothing says that one was left out."""
    figures, said, by_day = trends.read(user.id, today=today, session=s)
    held = _Record(s, user, today, figures, said, goals.open_lifts(s, user) if lead is None else ())
    if lead is None:
        open_ = [*goals.open_numbers(s, user, today, history=held.history), *goals.open_limits(s, user, today, history=held.history)]
        lead = Lead(s, user, today, wants, towards.of(s, user.id, open_, notes, unsaid), held.start, today, IN_28_DAYS, unsaid)
    detail, way = _detail(wants), _way(wants)
    figures, given = aims(s, user, today, wants, figures, by_day), figures
    emptied = [aim.of for aim in (part.aim for part in PARTS.values() if part.aim)
               if aim.of not in unsaid and given[aim.block] and given[aim.block][aim.field] != figures[aim.block][aim.field]]
    says = {name: PARTS[name].says(held) for name in lead.order}
    something = [name for name in says if any(one.text for one in says[name])]  # what a warning is about can be another part's
    starts = [name for name in something if name in lead.about] or something[:1]
    shown = [name for name in says if says[name] and (detail.every or name in starts)]
    left = tuple(name for name in something if name not in shown)

    # A goal is left out of the answer a review stands in, whether or not the review speaks of goals. That one has no limits.
    judged = lead.goals if with_goals else [] if way.told else [goal for goal in lead.goals if "status" in goal]
    misses = lead.missed([miss for miss in missed(s, user, today, by_day, judged, ()) if miss.about not in unsaid], emptied)
    lines = [*(lead.lines if with_goals else ()), *(misses if way.plain else ())]
    for name in shown:
        aim, sort = PARTS[name].aim, ANSWER if name in starts else FIGURE
        aimed = aim is None or not figures[aim.block] or figures[aim.block][aim.field] is not None
        for one in says[name]:
            lines += [Line(text, kind, name) for text, kind in ((one.figure(aimed), sort), (one.warning, WARNING)) if text]
    for name in (name for name in says if name not in shown):  # what its warnings are about can still be in the answer
        lines += [Line(one.warning, WARNING, name) for one in says[name] if one.warning and not PARTS[name].fields]
    beside_them = [name for name in beside_these(s, user, held.start, today) if not subjects.quiet(name, unsaid)]
    if left or beside_them:
        names = [*(PARTS[name].words for name in left), *beside_them[:OTHERS],
                 _others(len(beside_them) - OTHERS, "other", "others")]
        lines.append(Line(f"There is also {formatting.joined([name for name in names if name])}, when asked.", EXPLANATION))
    lines += () if way.plain else misses
    if unsaid:
        lines = [line._replace(text=text) for line in lines if (text := subjects.without(line.text, unsaid))]
    not_said = tuple(name for name in shown if (aim := PARTS[name].aim) and figures[aim.block]
                   and figures[aim.block][aim.field] is not None and not any(one.aim for one in says[name]))
    numbers = sorted((goal for goal in lead.goals if "status" in goal), key=lambda goal: goal["goal_id"])
    return Review(tuple(lines), left, figures, numbers, not_said, detail.every)


def get_trends(user_id: int) -> dict:
    """trends.get_trends' answer as this person wants it: its summary is the review, what the review leaves out is empty, and
    wishes says what they want."""
    with db.reading() as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        wants = answers.of(s, user.id)
        today = users.today_for(user)
        notes = memory.shared(s, user.id, today)
        unsaid = memory.unsaid_of(notes)
        review = build(s, user, today, wants, notes=notes, unsaid=unsaid)
    out = {**review.figures, "summary": review.summary}
    out |= {name: None for part in (*review.left, *(name for name in PARTS if subjects.quiet(PARTS[name].words, unsaid)))
            for name in PARTS[part].fields if name in out}
    if not _detail(wants).workings and out["bodyweight"]:
        out["bodyweight"] = {**out["bodyweight"], "series": []}
    return _for(wants, out)


def _for(wants: Wants, answer: dict) -> dict:
    out = dict(answer)
    if "how" in out and not _detail(wants).workings:
        out["how"] = HOW
    wishes = answers.wishes(wants)
    return {**out, "wishes": wishes} if wishes else out


def told(user_id: int, answer: dict) -> dict:
    """See the module notes. Of get_progress' answer: goals, a lift's goal and goals, and goal_status are put beside it. An
    error is left as it is."""
    if "error" in answer or "errors" in answer:
        return answer
    out = dict(answer)
    with db.new_session() as s:
        user, wants = s.get(User, user_id), answers.of(s, user_id)
        units = users.units_for(user)
        if "cardio" in out and out["cardio"]["week"]["target_minutes"] is not None and not tells(wants, True):
            today = date.fromisoformat(out["today"])
            figures, _, by_day = trends.read(user_id, today=today, session=s)
            shown = {**figures, "cardio": {**figures["cardio"], "minutes_per_week_4w": None}}  # it stands beside this week's alone
            told = aims(s, user, today, wants, shown, by_day)["cardio"]
            out["cardio"] = {**out["cardio"], "week": {**out["cardio"]["week"], "target_minutes": told["target_minutes"]},
                             **{name: told[name] for name in ("target_left_out",) if name in told}}

    def said(rows: list[dict]) -> list[dict]:
        return [kept for goal in rows if (kept := beside(wants, goal, units)) is not None]
    out = _for(wants, out)
    if "lift" in out:
        held = said(out["lift"]["goals"])
        out["lift"] = {**out["lift"], "goals": held, "goal": held[0] if held else None}
    if "lifts" in out:
        out["goals"] = said(out["goals"])
        first = {goal["exercise"]: goal["status"] for goal in reversed(out["goals"])}  # of each lift, as lift.goal is
        out["lifts"] = [{**row, "goal_status": first.get(row["exercise"])} for row in out["lifts"]]
    return out


def workings() -> str:
    """What how says in full in get_trends, get_progress and get_goals, one after another."""
    return "\n\n".join((f"trends: {trends.TRENDS_HOW}{trends.SAID_HOW}{trends.TODAY_HOW}",
                        f"A lift: {progress.HOW}{progress.AHEAD_HOW}",
                        f"A cardio activity: {progress.CARDIO_HOW}",
                        f"climbs: {progress.CLIMB_HOW}", f"goals: {goals.how()}"))
