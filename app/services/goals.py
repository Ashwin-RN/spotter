"""Goals: something to reach, by a date or with none, or to keep inside limits. One table of kinds (KINDS), one shape for every kind.

set_goal(user_id, data, by)
    A new goal of one of the kinds of KINDS. Every kind needs target_value. target_date is optional
    (after today, and at most 5 years on: rules.goal_latest, else date_too_far), as is text, up to 2,000
    characters. No goal is refused because nothing is logged yet or because it has no date. Every range is checked on the value as sent, then kept at its step, halves away from zero.
      lift         exercise (a lift name, of a lift that records reps: a hold, a carry or a sled is refused,
                   contract exercise-list.md R10; a band or an assisted lift too, note (bf)). A plain word, such as
                   bench, takes the lift the person's live sets point to among its candidates that take a lift
                   goal (rules.goal_lift, note (bp)): none logged, the first, the default when it takes one; one,
                   that one; two or more, pick_lift with those, and the person is asked. A name, an alias, a
                   plural and "Name (Equipment)" are exact. target_value: an estimated max in kg, above 0 to
                   LIFT_MAX (the estimated max of the heaviest weight the rules allow at 10 reps).
      bodyweight   target_value: kg, 20 to 400.
      measurement  measurement_kind: waist, hips, chest, arm, thigh or resting_hr. target_value in that
                   kind's unit and range (rules.MEASUREMENTS; resting_hr whole). steps, sleep_hours and
                   water_ml are refused: they are a day's amount, met or missed each day, not a state to
                   reach by a date.
      cardio_best  exercise (a cardio activity) and distance_km (0.1 to 300, 2 dp). target_value: minutes
                   for that distance, 1 to 600, 2 dp, at a speed log_cardio takes (time_limits: 0.1 to
                   60 km/h), start_value too. A session counts when its distance is at or over
                   the goal's; its time for the goal distance is its pace x the goal distance.
      reps         exercise (a lift that records reps) and at_weight, the weight they are at, in weight_unit: left out for a
                   lift done with none added. target_value: the reps of one set, 1 to 100.
      distance     exercise (a cardio activity). The target is distance_km or distance_mi, or target_value in the person's
                   unit: 0.1 to 300 km in one session. Two sessions are never added up.
      climb        scale and grade, one app.grades has the order of. The grade is the target, so it does not change. A grade
                   with no letter, in a scale that has letters, is reached by any of them (grades.reached_from).
      times_weight exercise, as a lift goal's. target_value: the estimated max over body weight, above 0 to 10.
    A weekly sessions or cardio minutes target is a setting (update_settings), not a goal, as is a daily calorie,
    protein, carbs or fat target.

    Units (contract units.md R12). weight_unit (kg or lb, case forgiven; left out, the person's own) is the unit
    of target_value and start_value for a lift or body weight goal: a lb value is kept in kg at 2 dp, and its
    refusal is said in lb with the range moved inward. distance_mi beside distance_km, one of the two, kept in km.
    goal.unit stays kg. label, plan_line, said and the warnings are in the person's units (a refusal in the
    call's); goal_quantity is unchanged and formatting.show converts. A measurement goal's cm never converts.

    When a goal is created, Spotter stores where it starts and which way it points:
      start_value  where the person is now (metrics.goal_now), the same measure the goal's "latest" uses:
                   a lift: the best session estimated max in the last 28 days, else the latest
                     (metrics.recent_best).
                   body weight: the latest weigh-in.
                   a measurement: the latest live value of that kind, in the one order.
                   a cardio best: the best (lowest) qualifying time in the last 28 days, else the latest.
                   reps, a distance: the most in one set, the longest one session, of the last 28 days, else the latest.
                   a climb: the hardest done in the scale, by the same days, as its place in the order (_rank); 0 with none.
                   times_weight: the estimated max now over body weight now, as the two goals of those have them.
                   With nothing logged yet: start_value, in the goal's unit, where it is given; 0 for a climb
                   and for reps at a weight (Kind.empty); and for any other the first entry that counts.
      start_date   today.
      direction    a lift, reps, a distance, a climb and times_weight: up, so the target must be above the start. A cardio
                   best: down, so below it.
                   Body weight and a measurement: down when the target is below the start, up when
                   above, or as sent (direction).
                   A target they are at or past already, by what is logged, is no mistake: the goal is saved, marked as one
                   that starts from its first entry is, and reads as reached. Only a start_value that the target does not lie
                   beyond is refused, as the call then says two things that cannot both be.
      unit         kg, cm or bpm (the measurement's own), min, reps, km, grade or times.
      details      what no column holds: at_weight_kg of a reps goal, scale and grade of a climb (app.details). A name there
                   that this table does not know is left as it is.
    A goal that starts from its first entry is marked so in its details (FIRST), with the way where the person said it (WAY).
    Its columns then hold a 0 and a way that nobody reads: _begun works the start, its day and the way out at each read, from
    what is logged by then, and writes nothing. Until there is an entry, start_value is null, with no plan line and no share.
    A first entry at the target or past it: reached, with no plan line.
    With no target_date the status is "no date" until it is reached; there is no pace, no plan line, no day and no behind, and
    plan_line says how far it has come (progress_line). target_date can be given later, and the word none takes it away.
    saved, on the answer: what was saved and how it counts (_saved), in the words of WORDS.
    The direction is never worked out again. An edit that would point the target the other way is
    refused: drop the goal and set a new one. A second open goal for the same thing (kind, exercise,
    measurement kind, distance) is warned about, not refused. The same goal again (the same thing, target,
    date and text, and the start the first has) within DUPLICATE_MINUTES of the first is not written: the
    first comes back, with a warning that says so, and the call's row notes goal=duplicate and reads
    duplicate.

    With goal_id: one of the person's own goals. status (open, hit, dropped), target_value,
    target_date and text change; kind, exercise, measurement_kind, distance_km, at_weight, scale and grade cannot. Closing a
    goal sets closed_at; reopening clears it.

    Open goals (security part 2, D37): with GOALS_OPEN open already, a new goal and a reopen are refused with
    too_many_goals, and nothing is set. The same goal again within DUPLICATE_MINUTES is not a new goal.

The aims (figures-phase-3, 3h). aim: reach, which is all of the above and what a goal with none is; hold, with one limit;
or between, with two. Any kind takes all three, by its row alone: what tells them apart is in AIMS, SIDES and the functions
beside them, and the aim and its limits (low, high) are names in the goal's details.
    A limit is taken as the kind takes a target: its unit, its range, a climb's grade. hold is held on the side the kind gets
    worse to: low where it points up, high where it points down, either for body weight and a measurement. There is no target,
    a date is optional, and status is open or dropped, never hit. The aim cannot change; a limit can.
    A hold with no limit sets nothing: ask_limit suggests where the person is now, less one small change, to be said yes to.
    A goal with limits is in none of goal_numbers' answers. limit_numbers has them, for get_goals' limits, set_goal's limit
    and the page: kept is true, false, or None with nothing logged in SILENT_DAYS days.
    set_goal by an assistant that marks a goal hit, or changes one whose figure is there, offers a between around it, once.
    A new goal whose figure is there already is saved too: its answer says since when, and offers one further on.

get_goals(user_id, include_closed=False, today=None, session=None)
    A read. Every open goal's numbers (goal_numbers), by id; with include_closed, the closed goals in
    a short form too.

load_numbers(s, user_id, today, goals, lift_history=None, history_of=None) -> dict
    Reads what the kinds among `goals` need, and nothing else: lift history, weigh-ins, measurements
    of the kinds named, cardio sessions of the activities named. set_goal, get_goals and get_progress
    all read through it, so the three never disagree.

goal_numbers(goals, loaded, today, charts=False, units=None, asked=None, names=None)
    For each open goal with a target: where it stands, in one shape for every kind.
    latest is the measure above, and needed_per_week and "reached" read that same value. When the target may be
    reached is worked out once (_ahead, from app.finish): the pace so far (actual_per_week), the range
    (projected_range, null without a first day; its to null without a last), its middle (projected_date, null without a
    last), the sentence (projected_note), the status, the projection and the chart's dashed line are all of that one
    working. A lift or cardio time goal that is reached has the session that reached it and its day in projected_note.
    Every figure is unrounded: the working precision. asked and names are for a look back (as_they_stood).
    The plan line (metrics.goal_path, once per goal), five fields on every goal:
      should_be_today  the straight line from the start to the target, today
      ahead_by         latest against it, positive ahead, whichever way the goal points
      days_ahead       ahead_by in days of the line's change, whole
      vs_plan          "ahead", "on the line" or "behind", the last never said (UNSAID)
      plan_line        one sentence, built here from the unrounded figures through formatting.show
    charts=True adds path {plan, actual, breaks}, now_basis and line_ended, for goal_charts only: no MCP result
    carries them. The actual series (metrics.goal_now_series) is built only then. With charts and units in lb, a
    lift goal's actual_per_week is the pace before its 2 dp, converted once. It is the goal's own pace, since the goal
    was set: get_progress' trend is the last 6 weeks. projected_note says the goal's weeks where they are more than 6,
    and what the last 6 weeks did where that is another story (finish.lately).

rounded_numbers(numbers)
    The copy set_goal, get_goals and get_progress return: a body weight or lift goal's start_value,
    latest and projection.latest at 1 dp (formatting.rounded), on a copy, the projection copied too. A cm,
    bpm or cardio time goal keeps the precision it has. goal_dict rounds a goal row's start_value the
    same way, so every result that carries a goal agrees. should_be_today and ahead_by round at the goal
    unit's shown step (1 dp for kg and cm, whole bpm), ahead_by one step finer in close-call rule 2; a
    cardio time goal's two are minutes at 2 dp, never finer.

goal_charts(user_id, units=None)
    The Goals page's read, web only: {today, goals [goal numbers, unrounded, each with path,
    now_basis and line_ended]}. now_basis names the measure latest is:
    latest_weigh_in, best_28d or latest; null with nothing logged. line_ended is
    metrics.goal_path's ended: the plan figure is the target, so the page says "the target" as
    plan_line does. A goal with no date is under undated, in place of goals: it has no line to draw to. units: the person's, for label and plan_line, as get_goals words them; None is kg and km. In lb,
    a lift goal's actual_per_week is the pace before its 2 dp, converted once.

Every write here locks the user row first (common.lock_user), then checks the write limit
(common.check_write_limit: 120 writes in 10 minutes), before any other read or work.

A write refuses an account without authority (common.not_authorized) right after the write limit. set_goal with
goal_id takes revision in data: sent and not the goal's own, stale_revision, and nothing is written. A change keeps the
goal as it stood (common.keep_version), which moves its revision; a save that changes nothing keeps none. A change of
target_value, target_date or status writes a plan_change row on the person's own date (fitness_store.note_changes); the
text writes none. goal_dict, goal_numbers and get_goals' closed goals carry revision. restore_entry with undo_edit
undoes a goal's last change, as another revision; an undo that would reopen a goal past GOALS_OPEN is too_many_goals.
"""

import json
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping
from contextlib import nullcontext
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from fractions import Fraction
from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app import (calllog, chance, day_rules, db, details, finish, fitness_store, formatting, grades, links, measure_store,
                 metrics, rules, users)
from app.fitness_store import (
    ActivityCardio as CardioEntry, ActivityClimb as Climb, PlanChange, PlanGoal as Goal, Revision, goals_of)
from app.models import GOAL_STATUSES, Exercise, User
from app.services import body, cardio, filing, lifts, measurements, targets
from app.services.common import (
    DUPLICATE_MINUTES, check_by, check_data, check_write_limit, exercises, in_range, keep_version, lock_user,
    no_account, not_authorized, not_found, owned, row_dict, sent, truthy, with_units_note,
)

KIND = "goal"
# The kinds, and the measurements, that name an amount to keep to each day or week and no goal: set_goal files one as that amount
# (services/filing.py).
SETTINGS_KINDS = ("sessions", "cardio_weekly", "calories", "protein", "carbs", "fat")
DAILY_AMOUNTS = tuple(target.measured for target in targets.OF.values() if target.measured)
GOAL_MEASUREMENTS = ("waist", "hips", "chest", "arm", "thigh", "resting_hr")
# The highest estimated max the rules allow: the heaviest weight at the most reps Epley counts.
LIFT_MAX = metrics.epley(rules.HARD_RULES["weight_kg"][1], metrics.EPLEY_MAX_REPS)
DISTANCE_KM = (0.1, 300)  # 10 times body weight, below, is a cap too, over twice the most ever lifted
UNIT = "kg"
PLACES = 2  # what a target and a start are kept at: a time holds its second there
TIME_STEP = 0.01  # a cardio time goal's should_be_today and ahead_by: minutes at 2 dp, as its latest


# ---------------------------------------------------------------- the kinds, one row each

@dataclass(frozen=True)
class Kind:
    """A kind of goal: all that is its own. The rules after the table read it and know no kind by name.

    name: what a message calls it. unit, quantity: what its values are kept in, and how they are shown (app.formatting).
    sent_as: how a value a person sends is shown back. low to high: its range, low itself left out with above; whole: whole
    numbers alone, else kept at PLACES. given, missing: how its target is asked for. direction: which way it points, or ""
    for the way its target lies from its start.

    What it needs: exercise, the list its exercise is on (lift or cardio, "" for none), and measures, what a set of that lift
    has to record; measured, a measurement_kind; distance, what the distance it takes is, "" for none, and far, whether that
    is its target, and not what its time is for. asks: the fields sent for what no column holds. They are checked and turned
    by takes(data, exercise, units) into what is kept in the row's details, whose names are held, and are the same when
    key(details) is. aim(details): the target, where they say it and no target_value does.

    Where its figures come from: reads, what load_numbers has to read; points(g, loaded, today), its own series; now, the way
    of metrics.NOWS it says where the person is; stands(g, loaded, today), that figure where the points alone do not hold it,
    with sessions, the series it is read off, and stood(g, loaded, today, since), how it stood on each day; small, the thing
    whose least change is its own (chance.small), or that change; things: the names of the pieces it is the goal of, when one
    is asked for with no goal; of, the piece it is about, where neither an exercise nor a measurement says it; on_line, whether
    its figures are those of that thing's own line, so that one chart can hold both; none(g, loaded, units), what there is no entry of, when not every entry of its thing counts;
    empty(details), where it starts with nothing logged, when what the goal is of says it: None, and the first entry does. least:
    the lowest its start may be, where that is under any target: 0, for what they can not do yet.

    When it may be reached: food_leads, whether an amount of food a day leads there, so that one is offered (target_offer);
    amount, whether its figures can be added and taken away. Those of a grade are its place in an
    order: they have no plan line, no pace and no day ahead. step: what one entry is logged in whole numbers of: a figure is
    at the target when the person stands within half a step of it. trials(points, today): the entries that say something of
    what the person can do, where not all of them do, and counts, what those are called.

    How it is said: label(g, name, units); since, what its now is, by now_basis; first, the entry it starts from when it was
    set with nothing logged; reached, what the session that reached it holds, "" when it takes more than one; word, what stands after its
    figure when the quantity has no unit; shown(g, loaded, today), its now in words, when no figure says it; tells(g, loaded,
    today, units, then), what its line says beside the plan; how, what get_goals says of it. rounds: its start and its
    now are rounded in a result, to its quantity's step. paced: in another unit than it is kept in, a pace on a page is of the
    figure before its 2 dp, so that it is rounded once. pace: the decimals a pace a week is kept at.

    For a limit (AIMS), which has no target of its own: thing, what it is of, where neither an exercise nor a measurement says
    it, else its name. most(details), as aim: the highest figure still at the target they say, where aim gives the lowest.
    says(details): that target in words.

    readings(g, loaded): each single reading, (day, value), for a kind that is reached the day one of them first shows the target or
    past it, and stays so (_day_there). None for one that is reached while its now is at the target."""
    name: str
    unit: str
    quantity: str
    low: float
    high: float
    reads: tuple[str, ...]
    points: Callable
    now: str
    small: str | float
    label: Callable
    since: dict[str, str]
    first: str
    sent_as: str = "goal_target"
    food_leads: bool = False
    above: bool = False
    whole: bool = False
    given: str = "in {unit}"
    missing: str = ""
    direction: str = ""
    exercise: str = ""
    measures: tuple[str, ...] = ()
    measured: bool = False
    distance: str = ""
    far: bool = False
    things: tuple[str, ...] = ()
    of: str = ""
    on_line: bool = False
    reached: str = ""
    rounds: bool = False
    paced: bool = False
    stands: Callable | None = None
    asks: tuple[str, ...] = ()
    held: tuple[str, ...] = ()
    takes: Callable | None = None
    key: Callable = lambda details: None
    aim: Callable | None = None
    sessions: Callable | None = None
    stood: Callable | None = None
    none: Callable | None = None
    amount: bool = True
    step: float = 0
    trials: Callable | None = None
    counts: str = "entries"
    empty: Callable = lambda details: None
    least: float | None = None
    word: str = ""
    shown: Callable | None = None
    tells: Callable | None = None
    how: str = ""
    pace: int = 2
    thing: str = ""
    most: Callable | None = None
    readings: Callable | None = None
    says: Callable | None = None

    @property
    def over(self) -> bool:
        """Whether its time is for a distance."""
        return bool(self.distance) and not self.far

    @property
    def a(self) -> str:
        return f"a {self.name} goal"

    @property
    def way(self) -> int:
        """The side of its line a best of 28 days stands on (finish.BEST), 0 for one that goes by no best."""
        return finish.BEST.get(self.now, 0)

    @property
    def told(self) -> str:
        """The name in its details that says its target, "" for a kind whose target is a number."""
        return self.held[-1] if self.aim else ""


BEST_DAYS = f"in the last {metrics.RECENT_BEST_DAYS} days"
KINDS: dict[str, Kind] = {
    "lift": Kind(
        "lift", UNIT, "estimated_max", 0, LIFT_MAX, ("lifts",),
        lambda g, loaded, today: loaded["lifts"]["points"].get(g.exercise.name, []),
        "lift", "lift", lambda g, name, units: f"{name} {_weight(g.target_value, units)}",
        {"best_28d": f"the best session {BEST_DAYS}", "latest": "the latest session, on {on}"},
        "session with {exercise}",
        sent_as="weight_target", above=True, direction="up", exercise="lift", measures=("weight", "reps"),
        things=("lift",), on_line=True, reached="an estimated max of {}", rounds=True, paced=True),
    "bodyweight": Kind(
        "bodyweight", UNIT, "bodyweight_derived", *rules.BODYWEIGHT_KG, ("weigh_ins",),
        lambda g, loaded, today: body.by_day(_scale(loaded), today),
        "weigh_in", "weight", lambda g, name, units: f"Body weight {_weight(g.target_value, units)}",
        {"latest_weigh_in": "the latest weigh-in, on {on}"},
        "weigh-in",
        sent_as="weight_target", things=("weight",), of="weight", on_line=True, rounds=True, food_leads=True,
        stands=lambda g, loaded, today: metrics.goal_now("weigh_in", _scale(loaded), today),
        stood=lambda g, loaded, today, since, on=None: metrics.goal_now_series("weigh_in", _scale(loaded), today, since, on),
        readings=lambda g, loaded: _scale(loaded), thing="Body weight"),
    # Its name, unit and range are the measurement's own (row_of).
    "measurement": Kind(
        "measurement", "", "", 0, 0, ("measurements",),
        lambda g, loaded, today: _taped(g, loaded),
        "measurement", "", lambda g, name, units: (f"{measurement_name(g.measurement_kind)} "
                                                   f"{formatting.show(g.target_value, 'goal_target')} {g.unit}"),
        {"latest": "the latest {name}, on {on}"},
        "{name} measurement",
        readings=lambda g, loaded: _taped(g, loaded), measured=True, on_line=True, things=tuple(rules.link_name(kind) for kind in GOAL_MEASUREMENTS)),
    # cardio.cardio_times is the one rule for a time at a distance (bests use it too): date and minutes.
    "cardio_best": Kind(
        "cardio_best", "min", "goal_time", 1, 600, ("cardio",),
        lambda g, loaded, today: [(d, minutes) for d, minutes, _ in cardio.cardio_times(
            loaded["cardio"].get(g.exercise_id, []), g.distance_km)],
        # A time over a distance is a best effort, as an estimated max is, so its least change is a lift's.
        "cardio_best", "lift", lambda g, name, units: (f"{name} {formatting.show(g.distance_km, 'km', units=units)} in "
                                                       f"{formatting.show(g.target_value, 'goal_time')}"),
        {"best_28d": f"the best time {BEST_DAYS}", "latest": "the latest time, on {on}"},
        "{exercise} session of {distance} or more",
        given="as the minutes for the goal's distance", missing="in minutes for the distance", direction="down",
        exercise="cardio", distance="the distance the time is for", things=("activity",), reached="a time of {}"),
    "reps": Kind(
        "reps", "reps", "reps", *rules.HARD_RULES["reps"], ("lifts",),
        lambda g, loaded, today: _most_reps(g, loaded), "lift", 1,  # no less than 1 rep can be logged
        lambda g, name, units: " at ".join([f"{name} {figure(g.target_value, 'reps')}", *_at_weight(g, units)]),
        {"best_28d": f"the most in one set {BEST_DAYS}", "latest": "the most in one set on {on}"},
        "set of {exercise}",
        whole=True, given="as reps in one set", missing="as reps", direction="up", exercise="lift", measures=("reps",),
        asks=("at_weight",), held=("at_weight_kg",), takes=lambda *sent: _weight_of(*sent),
        key=lambda details: details.get("at_weight_kg", 0), step=1, word="reps", reached="a set of {}",
        # A weight nobody has logged a set at is one not lifted yet. With no weight said, the first set says how many they can do.
        empty=lambda details: 0.0 if details.get("at_weight_kg") else None, least=0,
        none=lambda g, loaded, units: " of ".join([f"set of {g.exercise.name}", *(f"{x} or more" for x in _at_weight(g, units))]),
        how="A reps goal: the most reps in one set at its weight or more, the best of 28 days, else the latest session's."),
    "distance": Kind(
        "distance", "km", "km", *DISTANCE_KM, ("cardio",),
        lambda g, loaded, today: [(c.date, c.distance_km) for c in loaded["cardio"].get(g.exercise_id, [])], "lift", "activity",
        lambda g, name, units: f"{name} {formatting.show(g.target_value, 'km', units=units)}",
        {"best_28d": f"the longest session {BEST_DAYS}", "latest": "the latest session, on {on}"},
        "session of {exercise} with a distance",
        sent_as="km", direction="up", exercise="cardio", distance="how far to go in one session", far=True, reached="{}",
        paced=True,
        none=lambda g, loaded, units: f"session of {g.exercise.name} with a distance",
        trials=lambda points, today: _longest(points, today), counts="sessions that were the longest of their 7 days",
        how="A distance goal: the longest one session, the best of 28 days, else the latest. Two sessions are never added up. Its "
            "pace and its days go by the sessions that were the longest of the 7 days they end."),
    # Its figures are places in its scale's order (_rank), for the rules alone. What is said is the grade.
    "climb": Kind(
        "climb", "grade", "goal_target", 0, 0, ("climbs",),
        lambda g, loaded, today: [(c.date, c.rank) for c in _hardest(g, loaded, today)], "lift", 0,
        lambda g, name, units: f"Climb {_grade(_details(g))}",
        {"best_28d": f"the hardest done {BEST_DAYS}", "latest": "the hardest done on {on}"}, "",
        direction="up", asks=("scale", "grade"), held=("scale", "grade"), takes=lambda *sent: _grade_of(*sent),
        key=lambda details: grades.reached_from(details["scale"], details["grade"]),
        aim=lambda details: _rank(grades.reached_from(details["scale"], details["grade"])), amount=False,
        empty=lambda details: 0.0,
        of="climbs", reached="{}", shown=lambda g, loaded, today: _done(g, loaded, today),
        none=lambda g, loaded, units: (f"climb done in {_details(g)['scale']}"
                                       + (" with a grade that has a place in it" if _unread(g, loaded) else "")),
        tells=lambda g, loaded, today, units, then: _climb_line(g, loaded, today, then),
        how="A climb goal: the hardest grade done in its scale (latest_grade), the best of 28 days, else the latest day's. Grades "
            "are an order and no amounts: say the grades, never start_value, latest or target_value. It has no pace and no day.",
        thing="Hardest climb", most=lambda details: _rank(_top(details["scale"], details["grade"])),
        says=lambda details: _grade(details)),
    "times_weight": Kind(
        "times_weight", "times", "goal_target", 0, 10, ("lifts", "weigh_ins"),
        lambda g, loaded, today: _times(g, loaded, today), "lift", "lift",
        lambda g, name, units: f"{name} {figure(g.target_value, 'goal_target')}",
        {"best_28d": f"the best session {BEST_DAYS} over body weight now",
         "latest": "the latest session, on {on}, over body weight now"},
        "session with {exercise} and a weigh-in",
        above=True, given="as times their body weight", direction="up", exercise="lift", measures=("weight", "reps"),
        word="times body weight", rounds=True, pace=3,
        stands=lambda g, loaded, today: _times_now(g, loaded, today)[0],
        sessions=lambda g, loaded: loaded["lifts"]["points"].get(g.exercise.name, []),
        stood=lambda g, loaded, today, since, on=None: _times_stood(g, loaded, today, since, on),
        none=lambda g, loaded, units: "weigh-in" if not loaded["weigh_ins"] else (
            f"set of {g.exercise.name}" + (" since the first weigh-in" if KINDS[g.kind].sessions(g, loaded) else "")),
        tells=lambda g, loaded, today, units, then: _both_parts(g, loaded, today, units),
        how="A times_weight goal: the estimated max, as a lift goal's, over the latest weigh-in. It "
            "moves when either does, so say both parts, as plan_line does."),
}
KINDS_NOW = tuple(KINDS)
TARGETS = {kind: (row.low, row.high) for kind, row in KINDS.items() if not row.measured}
# The kind of goal a thing can have, by the name of its piece: a lift's is of its estimated max, an activity's of a time over
# a distance. A thing that is not here has none.
KIND_OF = {thing: kind for kind, row in KINDS.items() for thing in row.things}
# The quantity a kg goal's start, now and projection are rounded and shown at (section D of stage 6).
ROUNDED = {kind: row.quantity for kind, row in KINDS.items() if row.unit == UNIT}
# A start and a now that are one reading are said as that was logged, 80.25 kg, and not at the step of what is worked out from it.
AS_LOGGED = {row.quantity: "weigh_in" for row in KINDS.values() if row.now == "weigh_in"}

GOALS_HOW = (
    "Where each goal is now (latest), the same measure its start used: a lift, the best session estimated max "
    f"(Epley) in the last {metrics.RECENT_BEST_DAYS} days, else the latest session; body weight, the latest "
    "weigh-in; a measurement, its latest value. Those two are reached the day one first shows the target or past it, whatever "
    "later ones say. A cardio best, the best (lowest) time "
    f"in the last {metrics.RECENT_BEST_DAYS} days, else the latest, from sessions at or over the goal's distance, "
    "each one's pace x the goal distance. needed_per_week is the steady change from latest that reaches the "
    "target by its date; actual_per_week is the pace so far, a straight line through the entries since the goal was "
    f"set, or since the last long break, over {finish.LEAST_DAYS // 7} to {finish.MOST_DAYS // 7} weeks "
    f"({metrics.PROJECTION_MIN_POINTS} points needed); both are in the goal's unit, signed. A lift's trend "
    f"is the last {finish.LEAST_DAYS // 7} weeks only, so the two can differ: say the weeks with each. "
    "projected_note says when "
    "the target may be reached, going by the entries, as a range: say it as written, and never one day alone. A pace that "
    "has changed lately counts in it, so it need not follow actual_per_week. projected_range holds its "
    "first and last day, meant to hold the true day 8 times in 10; to is null when no last day can be given. "
    "projected_date is the middle, null without a last day. Both are null when no day can be given, and projected_note then "
    "says why: entries "
    f"on under {finish.ENTRY_DAYS} days or over under {finish.OVER_DAYS // 7} weeks, a long silence, a pace that is flat or "
    "points away, or a day further off than twice the history. So is a first day "
    "alone that comes too near to tell anything. status: reached; on track (the target can still be "
    f"reached by the date); behind (the chance to reach it by the date is under {finish.BEHIND[0]} in {finish.BEHIND[1]}, going "
    "by the entries and how much they vary; a pace that is flat or points away has no chance); or not "
    f"enough data, which a goal in its first {finish.YOUNG_DAYS // 7} weeks says in place of behind. A goal with no date is "
    "what they are aiming for: status is no date until it is reached, and plan_line says how far it has come. Never call it on "
    "track, and give it no day. The word behind is for you alone: never say it, say plan_line, which has what is left. Quote these "
    "numbers; do not work out your own.")


# ---------------------------------------------------------------- the aims: what any kind of goal can be for

REACH = "reach"  # what a goal with no limit in its details is for: a target, by a date
AIMS = {REACH: 0, "hold": 1, "between": 2}  # how many limits each has


@dataclass(frozen=True)
class Side:
    """One limit of a goal that is kept and never reached, under its name in the details. way: a kind that points this way
    (Kind.direction) can only be held on this side, since the other is no loss. kept, past: where a figure stands from the
    limit. says: how it is said by itself."""
    way: str
    kept: str
    past: str
    says: str


SIDES = {"low": Side("up", "above", "under", "must not go under {}"), "high": Side("down", "under", "over", "must not go over {}")}
FIRST = "start_from"  # in the details of a goal set with nothing logged: its start is worked out at each read, from its first entry
WAY = "way"  # beside it, up or down, where the person said the way and its kind goes both ways
UNSAID = "behind"  # the one status that is never said to a person: they hear what is left, and by when (told, progress_line)
# To an assistant, beside the lines of such a goal: it can work the word out from the figures, and said it (a chat, 2026-12-28).
HOW_SAID = "Never say they are behind, even when asked: say what is left, by when, and where the pace so far leads."
NO_DATE = "no date"  # the status of a goal to reach that has no date and is not reached: what they are aiming for
# The one place that holds what a person is told a goal is: to reach by a date, to reach with none, and to keep inside limits.
WORDS = {"dated": "goal", "undated": "aim", "kept": "limit"}
OFFERED = "offered"  # in the details of a goal to reach: its answer has offered to stay there
SILENT_DAYS = metrics.RECENT_BEST_DAYS  # with nothing logged in as many, nobody knows whether a limit is kept
LIMITS_HOW = (
    "limits: what the person wants to stay so. latest is where they are now, measured as a goal of that kind is. kept: whether it "
    f"is inside the limits, null when nothing was logged in the last {SILENT_DAYS} days. since: the day it has been outside from. "
    "Say line as written, and never that a limit is reached.")


def _limits(held: dict) -> dict:
    """The limits a goal's details hold, by their side, {} for one to reach. An aim with no limit to it is no aim known here."""
    return {side: held[side] for side in SIDES if held.get(side) is not None} if held.get("aim") in AIMS else {}


def aim_of(g) -> str:
    """What a goal is for, one of AIMS: the one place that tells."""
    held = _details(g)
    return held["aim"] if _limits(held) else REACH


def _sides(row: Kind) -> list[str]:
    """The sides a goal of this kind can be held on: the one its figures get worse to, or either where they can go both ways."""
    return [side for side, one in SIDES.items() if row.direction in ("", one.way)]


def _edge(row: Kind, held: dict, side: str) -> float:
    """A limit as a figure of its kind: the number itself, or the end of the target it says that is furthest out."""
    limit = _limits(held)[side]
    if not row.told:
        return float(limit)
    out_from = row.most if row.most and SIDES[side].way == "down" else row.aim
    return out_from({**held, row.told: limit})


def _limit_words(row: Kind, held: dict, side: str, unit: str, units) -> str:
    """A limit as it is said: "95 kg", "25:00", "8 reps", "V5"."""
    limit = _limits(held)[side]
    if row.told:
        return row.says({**held, row.told: limit}) if row.says else str(limit)
    quantity = row.quantity or rules.UNIT_QUANTITIES[unit]
    return figure(limit, quantity, units=units) if row.word or quantity == "goal_time" else said(limit, unit, units)


def _thing(g, units=None, name: str | None = None) -> str:
    """What a goal is of, with no target: "Back Squat", "Outdoor Run 5 km", "Pull-Up at 10 kg", "Body weight". name: the
    exercise's, on another day."""
    row = KINDS[g.kind]
    of = (name or g.exercise.name) if g.exercise else measurement_name(g.measurement_kind) if row.measured else (
        row.thing or _first(row.name))
    of += f" {formatting.show(g.distance_km, 'km', units=units)}" if row.over else ""
    return " at ".join([of, *_at_weight(g, units)])


def _limits_said(row: Kind, held: dict, unit: str, units, coming: bool = False) -> str:
    """"must not go under 95 kg", "must stay between 78 kg and 82 kg", "must stay at V6". coming: a range they have not been in
    yet (_on_the_way) has nothing to stay so: "between 78 kg and 82 kg"."""
    ends = {side: _limit_words(row, held, side, unit, units) for side in _limits(held)}
    if len(ends) == 1:
        return "".join(SIDES[side].says.format(end) for side, end in ends.items())
    low, high = ends["low"], ends["high"]
    return ("" if coming else "must stay ") + (f"at {low}" if low == high else f"between {low} and {high}")


def row_of(kind: str, measurement_kind: str | None = None) -> Kind:
    """A goal's row; a measurement's with its own name, unit, range and least change."""
    row = KINDS[kind]
    if not (row.measured and measurement_kind):
        return row
    unit, low, high, whole = rules.MEASUREMENTS[measurement_kind]
    return replace(row, name=measurement_name(measurement_kind).lower(), unit=unit, low=low, high=high, whole=whole,
                   small=rules.link_name(measurement_kind))


def _row(g) -> Kind:
    return row_of(g.kind, g.measurement_kind)


def _details(g) -> dict:
    return details.load(getattr(g, "details", None))


def _own(g) -> dict:
    """What a goal is of that no column holds, under the names its kind has for it: {} for a kind that has none. A name in the
    details that the table does not know is left where it is. A goal with limits has its aim and them in place of a target."""
    kept = _details(g)
    row, limits = KINDS.get(g.kind), _limits(kept)
    if row is None or not limits:
        return {name: kept.get(name) for name in row.held} if row else {}
    return {**{name: kept.get(name) for name in row.held if name != row.told}, "aim": kept["aim"], **limits}


# ---------------------------------------------------------------- the figures of the kinds that have their own

@dataclass(frozen=True)
class Climbed:
    """A climb that was done, in a scale whose order is known. rank: None for a grade with no place in it."""
    date: date
    scale: str
    grade: str
    rank: float | None


def _rank(place: grades.Place) -> float:
    """A place counted from the foot of its scale, so that it is never under 0: 0 is nothing done yet."""
    return float(place.step - grades.SCALES[place.scale].first)


def _most_reps(g, loaded: dict) -> list[tuple[date, float]]:
    """The most reps in a set at the goal's weight or more, a session: with none said, at 0 kg or more, so every set but one
    done with help. A set that says the weight in the other unit is at it (details.weight_shown)."""
    least = details.weight_shown(_details(g).get("at_weight_kg", 0))
    most = [(on, [x[1] for x in sets if x[0] is not None and x[1] is not None and details.weight_shown(x[0]) >= least])
            for _, on, sets in loaded["lifts"].sets.get(g.exercise.name, ())]
    return [(on, float(max(reps))) for on, reps in most if reps]


def _at_weight(g, units) -> list[str]:
    kg = _details(g).get("at_weight_kg")
    return [] if kg is None else [_weight(kg, units)]


def _longest(points: list[tuple[date, float]], today: date) -> list[tuple[date, float]]:
    """The points with nothing longer in the 7 days they end. A short run says nothing of how far a person can go, as one
    under the distance says nothing of a time over it."""
    most: dict[date, float] = {}
    for d, v in points:
        on = metrics.on_or_before(d, today)
        most[on] = max(v, most.get(on, v))
    days = {on: max(most.get(on - timedelta(days=n), 0) for n in range(7)) for on in most}
    return [(d, v) for d, v in points if v >= days[metrics.on_or_before(d, today)]]


def _hardest(g, loaded: dict, today: date) -> list[Climbed]:
    """The hardest climb done in the goal's scale, one a day, in the one order."""
    scale, held = _details(g)["scale"], {}
    for c in loaded["climbs"]:
        on = metrics.on_or_before(c.date, today)
        if c.scale == scale and c.rank is not None and (on not in held or c.rank > held[on].rank):
            held[on] = c
    return [held[on] for on in sorted(held)]


def _done(g, loaded: dict, today: date) -> str:
    """The grade of now, as it was written: the latest that stands there."""
    now = _current(g, _points(g, loaded, today), loaded, today)
    return next(c.grade for c in reversed(_hardest(g, loaded, today)) if c.rank == now)


def _grade(own: dict) -> str:
    """The grade of a goal's details, with its scale when more scales than one have such a grade: "V6", "6A (Font)"."""
    alone = sum(grades.place(scale, own["grade"]).step is not None for scale in grades.SCALES) == 1
    return own["grade"] if alone else f"{own['grade']} ({own['scale']})"


def _top(scale: str, grade: str) -> grades.Place:
    """The highest place that is still a climb of this grade: its last letter, for a number that is any of its letters
    (grades.reached_from), else its own."""
    at = grades.place(scale, grade)
    if grades.reached_from(scale, grade) == at:
        return at
    return grades.place(scale, f"{grade}{grades.SCALES[at.scale].letters[-1]}+")


def _unread(g, loaded: dict) -> int:
    return sum(c.scale == _details(g)["scale"] and c.rank is None for c in loaded["climbs"])


def _climb_line(g, loaded: dict, today: date, then: str) -> str:
    line = f"{_done(g, loaded, today)} {then}, {_source(g, _points(g, loaded, today), today)}. The goal is {_grade(_details(g))}."
    n = _unread(g, loaded)
    if not n:
        return line
    return (f"{line} {formatting.show(n, 'count')} done with a grade that has no place in {_details(g)['scale']} "
            f"{'is' if n == 1 else 'are'} left out.")


def _scale(loaded: dict) -> list[tuple[date, float]]:
    """What the scale said, each weigh-in by itself, in the one order."""
    return [(b.date, b.kg) for b in loaded["weigh_ins"]]


def _taped(g, loaded: dict) -> list[tuple[date, float]]:
    """Each measurement of a goal's own kind."""
    return [(m.date, m.value) for m in loaded["measurements"].get(g.measurement_kind, [])]


def _times(g, loaded: dict, today: date) -> list[tuple[date, float]]:
    """Each session's estimated max over the body weight of that day, as it stood then: the latest weigh-in by then. A session
    before the first weigh-in has none."""
    lifted = KINDS[g.kind].sessions(g, loaded)
    days = sorted({metrics.on_or_before(d, today) for d, _ in lifted})
    weighed = dict(KINDS["bodyweight"].stood(g, loaded, today, date.min, on=days))
    return [(d, v / weighed[on]) for d, v in lifted if (on := metrics.on_or_before(d, today)) in weighed]


def _times_stood(g, loaded: dict, today: date, since: date, on=None) -> list[tuple[date, float]]:
    """How many times it was on each day with a session or a weigh-in, from since on. on: of these days instead."""
    lifts_, weighs = KINDS[g.kind].sessions(g, loaded), _scale(loaded)
    days = on if on is not None else sorted(
        {day for points in (lifts_, weighs) for d, _ in points if (day := metrics.on_or_before(d, today)) >= since})
    lifted = dict(metrics.goal_now_series("lift", lifts_, today, since, on=days))
    weighed = dict(KINDS["bodyweight"].stood(g, loaded, today, since, on=days))
    return [(day, lifted[day] / weighed[day]) for day in days if day in lifted and day in weighed]


def _times_now(g, loaded: dict, today: date) -> tuple[float | None, float | None, float | None]:
    """(how many times, the estimated max, the body weight), as a lift goal and a body weight goal have the two now."""
    lifted = metrics.goal_now("lift", KINDS[g.kind].sessions(g, loaded), today)
    weighs = KINDS["bodyweight"].stands(g, loaded, today)
    return None if lifted is None or weighs is None else lifted / weighs, lifted, weighs


def _both_parts(g, loaded: dict, today: date, units) -> str:
    _, lifted, weighs = _times_now(g, loaded, today)
    return (f"That is an estimated max of {formatting.show(lifted, 'estimated_max', units=units)} over a body weight of "
            f"{formatting.show(weighs, 'bodyweight_derived', units=units)}.")


def measurement_name(kind: str) -> str:
    """'Waist', 'Resting heart rate': the kind's word, from measurements.KIND_WORDS."""
    return measurements.kind_word(kind)


def goal_quantity(kind: str, unit: str) -> str:
    """The quantity (app.formatting) a goal's start, now, plan figure and gap are shown in:
    bodyweight_derived, estimated_max, cm, bpm or goal_time. Its gap, for a cardio time, is time_gap."""
    row = KINDS.get(kind)
    return row.quantity if row and row.quantity else rules.UNIT_QUANTITIES[unit]


def _weight(value: float, units) -> str:
    """A target weight as its label says it: "100 kg", "315 lb"."""
    return f"{formatting.show(value, 'weight_target', units=units)} {formatting.unit_word('weight', units)}"


SAID_IN = {UNIT: ("weight_target", "weight"), "km": ("km", "distance")}  # the units a person may have another one for


def said(value: float, unit: str, units=None) -> str:
    """A goal value in a message, as Claude sends it back: "79.01 kg", "29.5 min" (formatting.field). A kg or km value
    in lb or miles at that unit's shown step: "175 lb"."""
    if unit in SAID_IN:
        quantity, what = SAID_IN[unit]
        return f"{formatting.field(value, quantity, units=units)} {formatting.unit_word(what, units)}"
    number = formatting.field(value, "goal_target")
    return f"{number} {formatting.counted(number, unit)}"


def figure(value: float, quantity: str, widened: bool = False, units=None) -> str:
    """A figure with its unit: formatting.show, and for a quantity that has none the word of its kind of goal, "8 reps"."""
    text = formatting.show(value, quantity, widened=widened, units=units)
    word = next((row.word for row in KINDS.values() if row.word and row.quantity == quantity), None)
    return f"{text} {formatting.counted(text, word)}" if word else text


def stands_figure(value: float, quantity: str, widened: bool = False, units=None) -> str:
    """Where a person starts or is now, with its unit: as figure, and a reading as it was logged (AS_LOGGED)."""
    return figure(value, quantity if widened else AS_LOGGED.get(quantity, quantity), widened, units)


def apart(target, now) -> Decimal:
    """How far a goal's target is from where the person is, by the two as they are kept: 80.05 to 77 is 3.05, where floats give 3.0499."""
    return abs(Decimal(str(target)) - Decimal(str(now)))


def plotted(value: float, quantity: str, units=None) -> int | float:
    """A goal's figure as a number alone, for a drawing: as it is said, and a time in minutes, which is said as a clock."""
    return value if quantity == "goal_time" else formatting.shown_number(value, quantity, units=units)


def unit_word(unit: str, units=None) -> str:
    """A goal's unit as the person has it: kg in lb and km in miles for one who reads those, any other as it is."""
    return formatting.unit_word(SAID_IN[unit][1], units) if unit in SAID_IN else unit


def rate(value: float, unit: str, units=None) -> str:
    """A pace a week, signed, for a unit whose pace has no quantity of its own: "+0.16 mi", "+0.006 times"."""
    if unit == "km":
        return ("+" if value > 0 else "") + formatting.show(value, "km", units=units)
    fine = any(row.unit == unit and row.pace > 2 for row in KINDS.values())
    return f"{formatting.show(value, 'rate', widened=fine)} {unit}"


def rate_a_week(g: dict, value: float, units=None) -> str:
    """A pace of a goal as goal_numbers gives it, signed: "-0.25 kg a week", "-19 seconds a week", "+1.2 reps a week"."""
    if goal_quantity(g["kind"], g["unit"]) == "goal_time":
        return formatting.show(value, "time_pace")
    if g["unit"] == UNIT:
        return f"{formatting.show(value, 'weight_rate', units=units)} {formatting.unit_word('weight', units)} a week"
    return f"{rate(value, g['unit'], units)} a week"


def _other(row: Kind, units) -> tuple[str, float] | None:
    """(lb, its kg) or (mi, its km) when this goal's values are said in that unit, else None."""
    if units is not None and row.sent_as in formatting.WEIGHT_QUANTITIES and units.weight == "lb":
        return "lb", formatting.LB
    if units is not None and row.sent_as in formatting.DISTANCE_QUANTITIES and units.distance == "mi":
        return "mi", formatting.MI
    return None


def _unit(row: Kind, units) -> str:
    other = _other(row, units)
    return other[0] if other else row.unit


def _weight_unit(value, units) -> tuple[str | None, dict | None]:
    """set_goal's weight_unit: kg or lb, case and outer spaces forgiven; left out, units' weight (set_goal passes
    the person's own on a Claude call, kg on the web's)."""
    if not sent(value):
        return units.weight, None
    key = value.strip().casefold() if isinstance(value, str) else None
    if key in rules.UNITS["weight_unit"]:
        return key, None
    return None, rules.error("invalid_unit", f"weight_unit '{rules.quote(value)}' is not a unit Spotter takes.",
                             rules.UNITS_FIX, field="weight_unit")


def _at(err: dict, field: str) -> dict:
    """A refusal built outside this module, with `field`: the set_goal input it is about, so the Goals
    page places it by that and never by its words."""
    return {**err, "field": field}


def time_limits(distance_km: float | None) -> tuple[float, float]:
    """The minutes a cardio time goal takes for its distance (inputs.md decision 16): the speeds log_cardio takes,
    0.1 to 60 km/h, inside 1 to 600 minutes. From max(1, d) to min(600, 600 x d), the low bound rounded up and
    the high one down to a whole second, as a time is kept (_time_kept). No distance: 1 to 600."""
    row = KINDS["cardio_best"]
    lo, hi = row.low, row.high
    if not distance_km:
        return lo, hi
    speed_lo, speed_hi = rules.NUMBERS["speed_kmh"][:2]
    fastest, slowest = Decimal(repr(distance_km)) * 60 / Decimal(repr(speed_hi)), \
        Decimal(repr(distance_km)) * 60 / Decimal(repr(speed_lo))
    low = (max(Decimal(lo), fastest) * 60).to_integral_value(rounding=ROUND_CEILING) / 60
    high = (min(Decimal(hi), slowest) * 60).to_integral_value(rounding=ROUND_FLOOR) / 60
    return _time_kept(float(low)), _time_kept(float(high))


def _time_kept(minutes: float) -> float:
    """A time as a goal holds it: at its whole second, as a session keeps it, so a run of that very time is at the goal."""
    return rules.keep(rules.kept_minutes(minutes), PLACES)


def _time_words(distance_km: float, units=None) -> tuple[str, str]:
    """(the minutes' range "5 to 600", "for 5 km: a speed from 0.1 to 60 km/h") for a cardio time goal's
    refusal, the distance and the speed in the person's units."""
    lo, hi = time_limits(distance_km)
    distance = formatting.show(distance_km, "km", units=units)
    speeds = rules.NUMBERS["speed_kmh"][:2]
    if units is not None and units.distance == "mi":
        speed = "{} to {} mph".format(*rules.inward(speeds, formatting.MI, "speed"))
    else:
        speed = f"{rules.span(*speeds, 'speed')} km/h"
    return rules.span(lo, hi, "goal_target"), f"for {distance}: a speed from {speed}"


def _value(value, field: str, row: Kind, units=None, distance_km: float | None = None) -> tuple[float | None, dict | None]:
    """target_value or start_value, in the goal's unit and range. A refusal carries `field`. units: the call's;
    a weight in lb is kept in kg and a distance in miles in km, and refused in that unit with the range moved inward. A cardio
    time takes the minutes time_limits gives for distance_km, the goal's distance; with none (its own refusal
    says what to fix), 1 to 600."""
    lo, hi, unit, other = row.low, row.high, _unit(row, units), _other(row, units)
    shown_lo, shown_hi = (formatting.show(x, "goal_target", unit=False) for x in (lo, hi))
    if other:
        shown_lo, shown_hi = rules.inward((lo, hi), other[1], row.sent_as)
    span = f"more than {shown_lo} and at most {shown_hi}" if row.above else f"{shown_lo} to {shown_hi}"
    given = f"Give {field} {row.given.format(unit=unit)}"
    fix = f"{given}, {span}{', a whole number' if row.whole else ''}, for {row.a}."
    timed = row.over and bool(distance_km)
    if timed:
        lo, hi = time_limits(distance_km)
        minutes, tail = _time_words(distance_km, units)
        fix = f"{given}, {minutes} {tail}, as a cardio entry takes."
    time = rules.to_float(value) if row.quantity == "goal_time" else None  # held at its second first: that is what the range is of
    sent = rules.converted(value, other[1]) if other else value if time is None else _time_kept(time)
    number, err = in_range(sent, field, lo, hi, fix,
                           low_open=row.above, places=PLACES)
    if err and other:
        err = rules.call_unit(err, field, value, other[1], (lo, hi), row.sent_as)
        err = {**err, "fix": fix}
    if err and timed and " is outside " in err["message"]:
        err = {**err, "message": f"{field} {rules.as_sent(value)} is outside {minutes} minutes "
                                 f"{tail.split(':')[0]}."}
    if err:
        return None, _at(err, field)
    if row.whole and number != int(number):
        return None, rules.error("invalid_field", f"{field} must be a whole number, not {rules.as_sent(value)}.",
                                 fix, field=field)
    return (float(int(number)) if row.whole else number) + 0.0, None


# ---------------------------------------------------------------- reading what the goals need

NO_LIFTS = {"points": {}, "sessions": []}


@dataclass(frozen=True)
class About:
    """What a goal's figures are of. A goal row says it in the same fields; a thing with no goal is asked for by it."""
    kind: str
    measurement_kind: str | None = None
    exercise: Exercise | None = None
    exercise_id: int | None = None
    distance_km: float | None = None


@dataclass(frozen=True)
class Standing:
    """Where a thing stands. points: its own, in the one order. now: None with none. best: the side of its line a best of 28
    days stands on (Kind.way), 0 for a thing that has none."""
    points: list[tuple[date, float]]
    now: float | None
    best: int


def standing(s, user_id: int, today: date, name: str, *, names=(), km: float | None = None,
             lift_history: dict | None = None) -> Standing:
    """Where a thing stands, by its link name, as a goal of it would read it: the same points and the same now, with a goal
    or without. names: the exercises it is, more than one for an activity with several kinds, all read as one line. km: the
    distance a time is over."""
    kind = KIND_OF[name.partition(":")[0]]
    if KINDS[kind].exercise:
        about = [About(kind, exercise=e, exercise_id=e.id, distance_km=km)
                 for e in exercises(s, None, user_id) if e.name in names]
    else:
        about = [About(kind, next((k for k in GOAL_MEASUREMENTS if rules.link_name(k) == name), None))]
    loaded = load_numbers(s, user_id, today, about, lift_history)
    points = metrics.in_order([p for a in about for p in _points(a, loaded, today)], today)
    return Standing(points, _current(about[0], points, loaded, today) if points else None, KINDS[kind].way)


def _lifts_of(goals: Iterable) -> set[str]:
    """The names of the lifts of these goals: all of the record that a goal of a lift goes by."""
    return {g.exercise.name for g in goals if g.exercise}


def load_numbers(s, user_id: int, today: date, goals: list, lift_history: dict | None = None,
                 history_of: Callable | None = None) -> dict:
    """What the goals' kinds need, read once. goals: Goal rows, unsaved ones (a goal being set), or Abouts.
    lift_history: lifts.history when the caller has it already, so it is not read twice. history_of: lifts.once, where one
    session answers for several sources; None is lifts.history.

    Returns {lifts: lifts.history, weigh_ins: [Weight], measurements: {kind: [measure_store.Day]},
    cardio: {exercise_id: [CardioEntry with a distance]}, climbs: [Climbed]}, every list in the one order. A climb not done, or
    of a scale with no order, is in none."""
    reads: dict[str, list] = {}  # what is to be read: the goals it is for
    for g in goals:
        if g.kind in KINDS:
            for what in KINDS[g.kind].reads:
                reads.setdefault(what, []).append(g)
    if lift_history is None:
        worked_out = lifts.history if history_of is None else history_of
        lift_history = worked_out(s, user_id, today, names=_lifts_of(reads["lifts"])) if "lifts" in reads else NO_LIFTS
    out = {"lifts": lift_history, "weigh_ins": [], "measurements": {}, "cardio": {}, "climbs": []}
    if "weigh_ins" in reads:
        out["weigh_ins"] = body.weigh_ins(s, user_id, today)
    wanted = {g.measurement_kind for g in reads.get("measurements", ()) if g.measurement_kind}
    if wanted:
        rows = measure_store.days(s, user_id, kinds=wanted, today=today)  # one value a kind a day, from the one fold
        for m in sorted(rows, key=lambda m: metrics.order_key(m.date, m.id, today)):
            out["measurements"].setdefault(m.kind, []).append(m)
    activities = {g.exercise_id for g in reads.get("cardio", ()) if g.exercise_id}
    if activities:
        rows = s.scalars(select(CardioEntry).where(
            CardioEntry.user_id == user_id, CardioEntry.deleted_at.is_(None), CardioEntry.exercise_id.in_(activities),
            CardioEntry.distance_km.is_not(None)))
        for c in sorted(rows, key=lambda c: metrics.order_key(c.date, c.id, today)):
            out["cardio"].setdefault(c.exercise_id, []).append(c)
    if "climbs" in reads:
        rows = s.execute(select(Climb.date, Climb.id, Climb.scale, Climb.grade).where(
            Climb.user_id == user_id, Climb.deleted_at.is_(None), Climb.completed.is_(True))).all()
        places = {(c.scale, c.grade): grades.place(c.scale, c.grade) for c in rows}
        out["climbs"] = [Climbed(c.date, at.scale, c.grade, None if at.step is None else _rank(at))
                         for c in sorted(rows, key=lambda c: metrics.order_key(c.date, c.id, today))
                         if (at := places[c.scale, c.grade]).scale]
    return out


def _points(g, loaded: dict, today: date) -> list[tuple[date, float]]:
    """The goal's own series, in the one order."""
    return KINDS[g.kind].points(g, loaded, today)


def _sessions(g, points: list, loaded: dict) -> list:
    """The series its now is read off: its own, but for a kind that says another."""
    row = KINDS[g.kind]
    return row.sessions(g, loaded) if row.sessions else points


def _current(g, points: list, loaded: dict, today: date) -> float | None:
    """Where the person is now on it, unrounded; None with nothing to go by."""
    row = KINDS[g.kind]
    return row.stands(g, loaded, today) if row.stands else metrics.goal_now(row.now, points, today)


# What metrics.goal_now took for latest, by its way: with a point in the days it looks back over, and with none.
BASIS = {"lift": ("best_28d", "latest"), "cardio_best": ("best_28d", "latest"), "weigh_in": ("latest_weigh_in", "latest_weigh_in"),
         "measurement": ("latest", "latest")}


def now_basis(kind: str, points: list, today: date) -> str | None:
    """Which measure metrics.goal_now took for latest: "best_28d" (a lift or cardio time with a point in
    the last 28 days), "latest_weigh_in" (body weight), or
    "latest" (the last point in the one order). None with nothing logged. The one rule, read by
    _source's words too."""
    aged = [metrics.on_or_before(d, today) for d, _ in metrics.in_order(points, today)]
    if not aged:
        return None
    way = KINDS[kind].now
    recent, latest = BASIS[way]
    return recent if any(d >= today - timedelta(days=metrics.NOWS[way][1] - 1) for d in aged) else latest


def _source(g, points: list, today: date) -> str:
    """Which measure metrics.goal_now used, in words, for messages (now_basis). "Latest" is last in the
    one order."""
    row = _row(g)
    on = metrics.in_order(points, today)[-1][0].isoformat()
    return row.since[now_basis(g.kind, points, today)].format(name=row.name, on=on)


# ---------------------------------------------------------------- where a goal starts, when nothing was logged as it was set

def _with(g, **values) -> SimpleNamespace:
    """A goal's row to read, with some of it said another way. Nothing of it is written."""
    return SimpleNamespace(**{column.key: getattr(g, column.key) for column in Goal.__table__.columns} | values, exercise=g.exercise)


def start_unsaid(kind: str, held: dict) -> dict:
    """What a goal's row says of its start, by its columns, when it takes it from its first entry (FIRST): no figure, and the
    way only where it is known. {} for any other, whose columns say it. held: its details."""
    return {"start_value": None, "direction": KINDS[kind].direction or held.get(WAY)} if held.get(FIRST) else {}


def _waiting(g):
    """A goal as its row alone has it."""
    unsaid = start_unsaid(g.kind, _details(g))
    return _with(g, **unsaid) if unsaid else g


def _begun(g, loaded: dict, today: date):
    """The goal with its start: itself when it was set with one. One that takes it from its first entry starts where the
    person stood on the day it was set, if the record knows that by now, else on the first day after with a figure of it. So
    an entry corrected, deleted or added for an earlier day is followed, and with none left it waits again. A kind that goes
    both ways goes from the first figure that is not the target towards it, unless the person said the way: with every figure
    at the target there is none yet."""
    at = _waiting(g)
    if at is g or aim_of(g) != REACH:
        return at
    row, points = KINDS[g.kind], _points(g, loaded, today)
    days = {metrics.on_or_before(d, today) for d, _ in points}
    if row.stood and "weigh_ins" in row.reads:
        days |= {metrics.on_or_before(b.date, today) for b in loaded["weigh_ins"]}
    days = sorted({min(g.start_date, today), today, *(day for day in days if day >= g.start_date)})
    stood = row.stood(g, loaded, today, days[0], on=days) if row.stood \
        else metrics.goal_now_series(row.now, points, today, days[0], on=days)
    if not stood:
        return at
    off = next((value for _, value in stood if rules.keep(value, 2) != rules.keep(g.target_value, 2)), None)
    way = at.direction or (None if off is None else "down" if off > g.target_value else "up")
    return _with(g, start_date=stood[0][0], start_value=stood[0][1], direction=way)


def _ahead_of_it(g) -> bool:
    """Whether the target lies the goal's way from its start, and is not there already: only then has it a line to be on."""
    return None not in (g.start_value, g.direction) and not reached(g.start_value, g.target_value, g.direction == "down")


def _starts_from(g, units=None) -> str:
    """What a goal with no start waits for: "No start yet: it counts from the first weigh-in."."""
    row = _row(g)
    at = row.first.format(exercise=g.exercise and g.exercise.name, name=row.name,
                          distance=g.distance_km and formatting.show(g.distance_km, "km", units=units))
    return f"No start yet: it counts from the first {at}."


# ---------------------------------------------------------------- where a goal stands

def _rounded(value, kind: str):
    """A kg goal's start or now for a result: at 1 dp, and a weigh-in as it was logged (AS_LOGGED); any other kind's as it is.
    None stays None."""
    row = KINDS.get(kind)
    return formatting.rounded(value, AS_LOGGED.get(row.quantity, row.quantity)) if row and row.rounds and value is not None else value


def goal_dict(g: Goal, loaded: dict | None = None, today: date | None = None) -> dict:
    """The row for an answer. What it holds beside its columns stands under the names its kind has for it. loaded and today:
    where the caller has them, for the start of a goal that takes it from its first entry; else that start is not said."""
    at = _waiting(g) if loaded is None else _begun(g, loaded, today)
    out = {name: value for name, value in row_dict(g).items() if name != "details"}
    return {**out, "exercise": g.exercise.name if g.exercise else None, "start_date": at.start_date.isoformat(),
            "start_value": _rounded(at.start_value, g.kind), "direction": at.direction, **_own(g)}


def _rounded_plan(n: dict) -> dict:
    """should_be_today and ahead_by for a result. should_be_today at the unit's shown step, never finer;
    ahead_by at the shown step, one step finer in close-call rule 2 (formatting.widen on the unrounded
    latest and should_be_today). A cardio time goal's two: minutes at 2 dp, never finer."""
    should, ahead = n["should_be_today"], n["ahead_by"]
    if should is None:  # no plan line (Kind.amount)
        return {}
    quantity = goal_quantity(n["kind"], n["unit"])
    if quantity == "goal_time":
        return {"should_be_today": formatting.rounded(should, quantity, step=TIME_STEP),
                "ahead_by": None if ahead is None else formatting.rounded(ahead, quantity, step=TIME_STEP)}
    wide = ahead is not None and formatting.widen([n["latest"], should], quantity)
    return {"should_be_today": formatting.rounded(should, quantity),
            "ahead_by": None if ahead is None else formatting.rounded(ahead, quantity, widened=wide)}


def rounded_numbers(numbers: list[dict]) -> list[dict]:
    """goal_numbers, rounded for a result (see the module notes). A copy: the numbers given, and
    their projections, are not changed."""
    out = []
    for n in numbers:
        p = n["projection"]
        out.append({**n, "start_value": _rounded(n["start_value"], n["kind"]),
                    "latest": _rounded(n["latest"], n["kind"]),
                    "projection": None if p is None else {**p, "latest": _rounded(p["latest"], n["kind"])},
                    **_rounded_plan(n)})
    return out


def plan_line(now: float | None, should: float, ahead: float | None, vs_plan: str | None, quantity: str,
              ended: bool, units=None, past: bool = False) -> str | None:
    """The plan line in one sentence, from the unrounded figures, through formatting.show with a plain
    space. None when there is no ahead_by. For a goal on its line or ahead of it: any other says what is left (progress_line). past: of an earlier day, so "then" and "that day" for now and today.
      ahead            '107.9 kg now against 99.8 kg on the plan line today: 8.1 kg ahead.'
      on the line      'On the plan line today, at 80.1 kg.' Only the now figure (rules 1 and 3).
      rule 2           the first form with the three figures one decimal finer (formatting.widen):
                       '78.96 kg now against 79.01 kg on the plan line today: 0.05 kg ahead.'
      ended            the line has ended (after the target date) or has no length
                       (metrics.goal_path's ended): '73.6 kg now against the target of 75 kg: 1.4 kg
                       ahead.', and on the line '78 kg now, at the target.'
    A cardio time goal's gap is time_gap: '18 seconds'. units: the person's; the three figures, and the close
    call, in the shown unit."""
    if ahead is None or now is None:
        return None
    then, day = ("then", "that day") if past else ("now", "today")
    if vs_plan == "on the line":
        if ended:
            return f"{stands_figure(now, quantity, units=units)} {then}, at the target."
        return f"On the plan line {day}, at {stands_figure(now, quantity, units=units)}."
    wide = formatting.widen([now, should], quantity, units=units)
    gap = "time_gap" if quantity == "goal_time" else quantity
    now_text = stands_figure(now, quantity, wide, units)
    plan_text = figure(should, quantity, wide, units)
    gap_text = figure(abs(ahead), gap, wide, units)
    against = f"the target of {plan_text}" if ended else f"{plan_text} on the plan line {day}"
    return f"{now_text} {then} against {against}: {gap_text} {vs_plan}."


def progress_line(g, now: float | None, quantity: str, units=None, past: bool = False, was: date | None = None,
                  asked: date | None = None, today: date | None = None) -> str:
    """How far a goal that is not on its plan line, or has none, has come, in one sentence, from the unrounded figures: '82 kg now, from 85 kg: 7 kg to
    go.', and at its target '74 kg now, from 85 kg: the target of 75 kg is reached.' g: the goal with its start (_begun). was: the day it was reached, for one that stays so when its now is not
    at the target any more: 'the target of 75 kg was reached on Mon 7 Dec.' today: for one with a date, which is then said:
    '7 kg to go by Tue 12 Jan.', or once it is past '7 kg to go. The date was Tue 12 Jan.' asked: the day it is read on."""
    if g.start_value is None or now is None:
        return _starts_from(g, units) if g.start_value is None else "Nothing logged yet."
    left = apart(g.target_value, now)
    wide = formatting.widen([now, g.target_value], quantity, units=units)
    now_text, start = (stands_figure(x, quantity, wide, units) for x in (now, g.start_value))
    target = figure(g.target_value, quantity, wide, units)
    came = "" if start == now_text else f", from {start}"
    if reached(now, g.target_value, g.direction == "down"):
        rest = f"the target of {target} is reached"
    elif was is not None:
        rest = f"the target of {target} was reached on {formatting.day(was, asked)}"
    elif formatting.is_zero(left, quantity):  # shown as the target, and a hair from it
        rest = "at the target"
    else:
        rest = f"{figure(left, quantity, wide, units)} to go"
        if today is not None and g.target_date is not None:
            day = formatting.day(g.target_date, asked or today)
            rest += f". The date was {day}" if today > g.target_date else f" by {day}"
    return f"{now_text} {'then' if past else 'now'}{came}: {rest}."


def _not_likely(g, to: dict, now: float, quantity: str, units, past: bool) -> str | None:
    """Where the pace of a goal that is not likely reached by its date leads by that day, or that it leads no nearer: a pace is of
    every session, so for a lift, whose now is its best, it can end short of now. None for any other, and where the pace alone would
    reach it."""
    there = to["status"] == UNSAID and to["projection"] and to["projection"]["projected"]
    if not there or reached(there, g.target_value, g.direction == "down"):
        return None
    leads = "comes no nearer by" if reached(now, there, g.direction == "down") else f"would be {figure(there, quantity, units=units)} on"
    return f"At the pace {'up to then' if past else 'so far'} it {leads} that day."


def label(g, units=None, names: dict[int, str] | None = None, coming: bool = False) -> str:
    """'Back Squat 100 kg', 'Body weight 75 kg', 'Waist 80 cm', 'Outdoor Run 5 km in 28:00'. In the person's
    units: 'Back Squat 315 lb', 'Outdoor Run 3.1 mi in 28:00'. A measurement's own unit never converts. names: names_on's, for
    an earlier day. With limits: 'Back Squat must not go under 95 kg'. coming: _limits_said's."""
    held = _details(g)
    if _limits(held) and _whole(g):
        return f"{_thing(g, units, g.exercise and (names or {}).get(g.exercise_id))} {_limits_said(_row(g), held, g.unit, units, coming)}"
    if _whole(g):
        return KINDS[g.kind].label(g, g.exercise and (names or {}).get(g.exercise_id, g.exercise.name), units)
    return f"{g.kind} {formatting.show(g.target_value, 'goal_target')} {g.unit}"


def _named(g, units=None, names: dict[int, str] | None = None) -> str:
    """Its label, or its kind for a goal of before with nothing to say of it."""
    return label(g, units, names) if g.target_value is not None or aim_of(g) != REACH and _whole(g) else g.kind


def _text(g: Goal, units=None) -> str:
    text = _named(g, units)
    text += f" by {g.target_date.isoformat()}" if g.target_date else ""
    return f"{text} ({g.status})"


def _whole(g) -> bool:
    """Whether a goal is of a kind there is now, and holds what its kind needs."""
    row = KINDS.get(g.kind)
    return (row is not None and (not row.exercise or g.exercise is not None) and (not row.over or bool(g.distance_km))
            and (not row.measured or g.measurement_kind in rules.MEASUREMENTS)
            and (row.aim is None or set(row.held) - ({row.told} if aim_of(g) != REACH else set()) <= set(_details(g))))


def _counts(g) -> bool:
    """A goal goal_numbers can work out: open, whole and to be reached, with a target."""
    return g.status == "open" and _whole(g) and aim_of(g) == REACH and g.target_value is not None


def _so_far(g, found, charts: bool, units) -> float | None:
    """actual_per_week: the pace so far at 2 dp, or, for a lift goal drawn on the Goals page in lb, the same pace before
    its 2 dp, converted once. Every MCP result keeps the 2 dp kg figure."""
    row = KINDS[g.kind]
    if found.per_day is None:
        return None
    if charts and _other(row, units) and row.paced:
        return found.per_day * 7
    return round(found.per_day * 7, row.pace) + 0.0


def small(kind: str, measurement_kind: str | None, at: float) -> float:
    """The least change of what a goal is about that matters (chance.small), for a figure of this size, both as
    they are stored. 0: it has none."""
    held = row_of(kind, measurement_kind).small
    return float((chance.small(held, at) if isinstance(held, str) else held) or 0)


def reached(now: float | None, target: float, lower: bool) -> bool:
    """Whether a figure is at a target, both at the 2 dp a target is kept at: a weigh-in in lb is kept to its last figure,
    and 165 lb is at a target of 165 lb."""
    return metrics.reached(None if now is None else rules.keep(now, 2), rules.keep(target, 2), lower)


def _there(value: float | None, target: float, way: str | None) -> bool:
    """Whether a figure is at a target, or past it the way the goal goes. way: None when nobody knows it, and then only a figure
    at the target is there: from any other the way is the one towards the target."""
    if way is None:
        return value is not None and rules.keep(value, 2) == rules.keep(target, 2)
    return reached(value, target, way == "down")


def _there_since(g, loaded: dict, today: date, by: date | None = None) -> date:
    """The first day of the run up to now, or up to the day by, on which its figure has stood at the target or past it. g: with
    its start (_begun)."""
    row = KINDS[g.kind]
    stood = row.stood(g, loaded, today, date.min) if row.stood \
        else metrics.goal_now_series(row.now, _points(g, loaded, today), today, date.min)
    return _run(stood, g, by or today)


def _run(stood: list, g, by: date) -> date:
    """The first day of the run up to by on which each of these figures, (day, value), is at a goal's target or past it."""
    since = by
    for day, value in reversed([one for one in stood if one[0] <= by]):
        if not _there(value, g.target_value, g.direction):
            break
        since = day
    return since


def day_there(g, readings: list, today: date) -> tuple[date, float] | None:
    """(the day, the figure) of the reading that first showed the target or past it since the goal was set, for a kind that is
    reached by one and stays so (Kind.readings): a heavier morning after does not take it back, and a reading that is deleted or
    corrected does. Of the day the goal starts on, the last reading alone counts: the ones before it are not since. One that was
    there as it was set: the first day of that run. None until there is one. The one rule: what is said of a log reads it too.
    g: with its start (_begun). readings: (day, value), in the one order."""
    if g.start_value is None:
        return None
    read = [(metrics.on_or_before(d, today), value) for d, value in readings]
    if _there(g.start_value, g.target_value, g.direction):
        since = _run(list(dict(read).items()), g, g.start_date)
        read = [one for one in read if one[0] >= since]
    else:
        read = [one for one in read if one[0] == g.start_date][-1:] + [one for one in read if one[0] > g.start_date]
    return next((one for one in read if _there(one[1], g.target_value, g.direction)), None)


def _day_there(g, loaded: dict, today: date) -> tuple[date, float] | None:
    """day_there for a goal of a kind that is reached by one reading, None for any other."""
    row = KINDS[g.kind]
    return row.readings and day_there(g, row.readings(g, loaded), today)


def _is_there(g, now: float | None, loaded: dict, today: date) -> bool:
    """Whether a goal is reached: its now is at the target or past it, or it was reached for good (_day_there). g: with its start."""
    return reached(now, g.target_value, g.direction == "down") or _day_there(g, loaded, today) is not None


def _reached_by(g, points: list, now: float, loaded: dict, today: date, units, asked: date) -> str | None:
    """The one session that reached a lift or cardio time goal, and its day: the one latest is taken from. For a goal one reading
    reaches, that reading and its day (_day_there). None for a goal no single one reaches."""
    row = KINDS[g.kind]
    if (first := _day_there(g, loaded, today)) is not None:
        return f"Reached on {formatting.day(first[0], asked)}: {_weight(first[1], units) if g.unit == UNIT else said(first[1], g.unit, units)}."
    if not row.reached:
        return None
    ordered = metrics.in_order(points, today)
    start = today - timedelta(days=metrics.RECENT_BEST_DAYS - 1)
    on = next((d for d, v in ordered if v == now and metrics.on_or_before(d, today) >= start), ordered[-1][0])
    return (f"Reached on {formatting.day(on, asked)}, in one session: "
            f"{row.reached.format(_now_words(g, now, loaded, today, units))}.")


def _now_words(g, now: float, loaded: dict, today: date, units) -> str:
    row = KINDS[g.kind]
    return row.shown(g, loaded, today) if row.shown else stands_figure(now, goal_quantity(g.kind, g.unit), units=units)


def _ahead(g, points: list, now: float | None, should: float | None, loaded: dict, today: date, units, asked: date) -> dict:
    """When a goal with a date may be reached, from one working (finish.ahead), and every figure and word that says so: found (the
    working), status, needed, projected_date, projected_range, projected_note, projection, note and fit. The card's
    sentence, its chart's dashed line, the pace and the status all read this. should: the plan line today. asked: the day it
    is read on. Said of an earlier day, the note begins with that day. projected_date is between two days, so it is given
    where both are."""
    row, lower = _row(g), g.direction == "down"
    aim = g.target_value + row.step / 2 * (1 if lower else -1)  # where the person stands when an entry is at the target
    trials = row.trials(points, today) if row.trials else points
    found = finish.Ahead("order") if points and not row.amount else finish.ahead(
        trials, today, aim, lower, best=row.way, since=g.start_date, places=row.pace, every=[d for d, _ in points])
    needed = metrics.needed_per_week(now, g.target_value, g.target_date, today, lower, row.pace) \
        if row.amount and now is not None else None
    days = (None,) * 3
    projected = finish.stands(found, today, g.target_date, aim, lower)
    there = _is_there(g, now, loaded, today)
    if there:
        needed = needed and 0.0
        status, said = "reached", _reached_by(g, points, now, loaded, today, units, asked)
    else:
        lately = finish.lately(trials, today, found, lower,
                               small(g.kind, g.measurement_kind, g.target_value if should is None else should))
        status = finish.status(found, today, g.target_date, g.start_date,
                               metrics.reached(projected, aim, lower))
        none = f"No {row.none(g, loaded, units)}" if row.none else "Nothing"
        said = " ".join(s for s in (finish.said(found, today, status, asked, none=none, entries=row.counts), lately) if s)
        if asked > today:
            said = f"As of {formatting.day(today, asked)}: {said[0].lower()}{said[1:]}"
        days = (None,) * 3 if finish.tells_nothing(found, today) else (found.first, found.last and found.middle, found.last)
    first, middle, last = (None if d is None else d.isoformat() for d in days)
    projection = None
    if found.per_day is not None:
        projection = {"slope_per_week": round(found.per_day * 7, row.pace) + 0.0,
                      "projected": None if projected is None else round(projected, 2),
                      "projected_date": middle, "status": status, "points_used": found.points, "latest": now,
                      "weeks_left": metrics.weeks_left(g.target_date, today), "needed_per_week": needed}
    return {"found": found, "status": status, "needed": needed, "projected_date": middle, "projected_note": said,
            "projected_range": first and {"from": first, "to": last, "days_of_history": found.history},
            "projection": projection,
            "note": said if status == "not enough data" else None,
            "fit": None if found.per_day is None else {"today": found.now, "per_day": finish.line_to(
                found, today, days[1] or g.target_date, aim, lower)}}


def _aimed(g, points: list, now: float | None, loaded: dict, today: date, units, asked: date) -> dict:
    """What _ahead gives, for a goal with no date: whether it is reached, and by which session. There is no day to be there
    by, so there is no pace needed, no day it may come and nothing to be behind."""
    there = _is_there(g, now, loaded, today)
    return {**dict.fromkeys(("found", "needed", "projected_date", "projected_range", "projection", "note", "fit")),
            "status": "reached" if there else NO_DATE,
            "projected_note": _reached_by(g, points, now, loaded, today, units, asked) if there else None}


NO_LINE = {"plan": [], "should_be_today": None, "ahead_by": None, "days_ahead": None, "vs_plan": None}


def goal_numbers(goals: list, loaded: dict, today: date, charts: bool = False, units=None, *, asked: date | None = None,
                 names: dict[int, str] | None = None) -> list[dict]:
    """Where each open goal stands, one shape for every kind. Its direction says which way is
    better. loaded: load_numbers for these goals. charts: add the path, now_basis, line_ended and fit. A goal with no start
    yet, no date or a start at its target has no plan line: progress_line says how far it has come.
    units: the person's, for label, plan_line and projected_note; every number stays in kg and km.
    asked: the day it is read on, when today is an earlier one; names: names_on's of that day."""
    out, asked = [], asked or today
    for kept in goals:
        if not _counts(kept):
            continue
        g = _begun(kept, loaded, today)
        row, points = KINDS[g.kind], _points(g, loaded, today)
        # One meaning of "where the person is now" for latest, reached, the needed pace and the plan line.
        lower = g.direction == "down"
        now = _current(g, points, loaded, today)
        quantity = goal_quantity(g.kind, g.unit)
        # The series is the chart's actual line alone: built only for goal_charts. now is passed, so the plan
        # line reads nothing else from it.
        series = _stood_at(g, points, loaded, today) if charts and row.amount else []
        lined = row.amount and g.target_date is not None and _ahead_of_it(g)
        path = metrics.goal_path(g.start_date, g.start_value, g.target_date, g.target_value, series, today, lower,
                                 quantity, now=now) if lined else {
            **NO_LINE, "actual": [{"date": d.isoformat(), "value": v} for d, v in series],
            "ended": g.target_date is not None and today > g.target_date}
        to = _aimed(g, points, now, loaded, today, units, asked) if g.target_date is None else \
            _ahead(g, points, now, path["should_be_today"], loaded, today, units, asked)
        # Reached for good, with a now that is not at the target any more: there is nothing left to be ahead of or behind.
        was = _day_there(g, loaded, today) if not reached(now, g.target_value, lower) else None
        if was:
            path = {**path, **{name: None for name in NO_LINE if name != "plan"}}
        on_line = lined and not was and path["vs_plan"] != UNSAID
        line = plan_line(now, path["should_be_today"], path["ahead_by"], path["vs_plan"], quantity, path["ended"], units,
                         asked > today) if on_line else progress_line(
            g, now, quantity, units, asked > today, was and was[0], asked, today if lined else None) if row.amount else None
        line = " ".join(filter(None, (line, _not_likely(g, to, now, quantity, units, asked > today)))) or None
        more = row.tells(g, loaded, today, units, "then" if asked > today else "now") if row.tells and now is not None else None
        numbers = {
            "goal_id": g.id, "label": label(g, units, names), "kind": g.kind,
            "exercise": g.exercise.name if row.exercise else None,
            "measurement_kind": g.measurement_kind if row.measured else None,
            "distance_km": g.distance_km if row.over else None,
            "unit": g.unit,
            "start_value": g.start_value, "start_date": g.start_date.isoformat(), "direction": g.direction,
            "target_value": g.target_value, "target_date": g.target_date and g.target_date.isoformat(),
            "latest": now,
            "status": to["status"],
            "needed_per_week": to["needed"],
            "actual_per_week": to["found"] and _so_far(g, to["found"], charts, units),
            **{key: to[key] for key in ("projected_date", "projected_range", "projected_note", "projection", "note")},
            "should_be_today": path["should_be_today"], "ahead_by": path["ahead_by"],
            "days_ahead": path["days_ahead"], "vs_plan": path["vs_plan"],
            "plan_line": " ".join(text for text in (line, more) if text) or None,
            **_own(g),
        }
        if row.shown:
            numbers["latest_grade"] = None if now is None else row.shown(g, loaded, today)
        if isinstance(kept, Goal):  # one as it stood on an earlier day (_stood) is no row to change
            numbers["revision"] = kept.revision
        if charts:
            numbers["path"] = {"plan": path["plan"], "actual": path["actual"], "breaks": [
                day.isoformat() for day in day_rules.breaks(metrics.on_or_before(d, today) for d, _ in points)]}
            numbers["now_basis"] = now_basis(g.kind, _sessions(g, points, loaded), today)
            numbers["line_ended"] = path["ended"]
            numbers["fit"] = to["fit"]
        out.append(numbers)
    return out


def _stood_at(g, points: list, loaded: dict, today: date) -> list[tuple[date, float]]:
    """How its now stood on each day it has a point, since the goal was set (metrics.goal_now_series). For one that goes by its
    latest reading, the days' own points: of a day with several weigh-ins, the later, as a line of body weight has it (body.by_day)."""
    if not metrics.NOWS[KINDS[g.kind].now][1]:
        return [(on, value) for d, value in points if (on := metrics.on_or_before(d, today)) >= g.start_date]
    if KINDS[g.kind].stood:
        return KINDS[g.kind].stood(g, loaded, today, g.start_date)
    return metrics.goal_now_series(KINDS[g.kind].now, points, today, g.start_date)


# ---------------------------------------------------------------- where a limit stands

def _past(g, held: dict, now: float) -> str:
    """The side a figure is past, "" inside. A figure that shows no gap from its limit, at the step it is shown at, is at it,
    and at it is kept: the rule "on the plan line" has."""
    row, quantity = KINDS[g.kind], goal_quantity(g.kind, g.unit)
    return next((side for side in _limits(held)
                 if (gap := now - _edge(row, held, side)) and (gap < 0) == (SIDES[side].way == "up")
                 and not formatting.is_zero(gap, quantity)), "")


def _stood_past(g, held: dict, points: list, loaded: dict, today: date) -> list[tuple[date, str | None]]:
    """(day, the side its figure was past, "" inside, None when nobody knew), oldest first, for each day since the goal was set on
    which that can have changed: a day with an entry, and those on which one leaves the days its figure looks back over."""
    row, first = KINDS[g.kind], min(g.start_date, today)
    logged = sorted({metrics.on_or_before(d, today) for d, _ in points})
    moves = {*logged, *(metrics.on_or_before(b.date, today) for b in loaded["weigh_ins"] if "weigh_ins" in row.reads)}
    after = {0, SILENT_DAYS, *(days for _, days, _ in metrics.NOWS.values())}
    days = sorted({first, today, *(on for d in moves for n in after if first <= (on := d + timedelta(days=n)) <= today)})
    stood = dict(row.stood(g, loaded, today, first, on=days) if row.stood
                 else metrics.goal_now_series(row.now, points, today, first, on=days))
    out = []
    for day in days:
        last = bisect_right(logged, day)
        silent = not last or (day - logged[last - 1]).days >= SILENT_DAYS
        out.append((day, None if silent or day not in stood else _past(g, held, stood[day])))
    return out


def _since(stood: list[tuple[date, str | None]]) -> date | None:
    """The day it has been past the same side from without a day unknown or inside, or None when it is not past one now."""
    side, first = stood[-1][1], None
    for day, was in reversed(stood):
        if not side or was != side:
            break
        first = day
    return first


def _on_the_way(held: dict, stood: list[tuple[date, str | None]]) -> bool:
    """Whether they are still on the way to a range: it has two ends, and since it was set they have been outside it and never in
    it. It is something to reach until the first day inside, and something to keep from then on. stood: _stood_past's."""
    sides = {side for _, side in stood}
    return AIMS[held["aim"]] == 2 and "" not in sides and sides != {None}


def _limit_line(g, held: dict, now: float | None, past: str | None, since: date | None, coming: bool, points: list, loaded: dict,
                today: date, units, asked: date, names: dict[int, str] | None) -> tuple[str, bool]:
    """(where it stands from its limits, ready to say, whether its figures are shown one place finer to be told apart):
    "Bench Press must not go under 95 kg: now 97.5 kg, 2.5 kg above." The nearest of two limits is the one named. coming
    (_on_the_way): "Body weight between 77.2 kg and 78.2 kg: now 74.2 kg, 3 kg to go to 77.2 kg." asked and names: as
    goal_numbers has them."""
    row, limits, wide, word = _row(g), _limits(held), False, "then" if asked > today else "now"
    line, none = label(g, units, names, coming), f"No {row.none(g, loaded, units)}" if row.none else "Nothing"
    if now is None:
        line = f"{line}. {none} logged {'by then' if asked > today else 'yet'}."
    elif past is None:
        last = metrics.in_order(_sessions(g, points, loaded), today)[-1][0]
        line = (f"{line}. {none} logged in the {'last ' if word == 'now' else ''}{SILENT_DAYS} days"
                f"{'' if word == 'now' else ' before'}: it was {_now_words(g, now, loaded, today, units)} on {formatting.day(last, asked)}.")
    else:
        quantity = goal_quantity(g.kind, g.unit)
        side = past or min(limits, key=lambda one: abs(now - _edge(row, held, one)))
        edge = _edge(row, held, side)
        words = SIDES[side].past if past else SIDES[side].kept
        if row.amount:
            wide = formatting.widen([now, edge], quantity, units=units)
        if formatting.is_zero(now - edge, quantity):
            where = "at the limit"
        elif row.amount:
            gap = figure(abs(now - edge), "time_gap" if quantity == "goal_time" else quantity, wide, units)
            where = f"{gap} {'to go to' if coming else words}"
        elif coming:
            where = "on the way to"
        else:  # an order has no distance from one to the next
            where = words if past or len(limits) == 1 else "inside"
        if len(limits) == 2 and where not in ("inside", "at the limit"):
            where += f" {_limit_words(row, held, side, g.unit, units)}"
        line = f"{line}: {word} {row.shown(g, loaded, today) if row.shown else stands_figure(now, quantity, wide, units)}, {where}."
        if row.tells and not row.told:  # both parts of a figure made of two
            line += f" {row.tells(g, loaded, today, units, word)}"
        if since:
            line += f" {_first(words)} since {formatting.day(since, asked)}"
            line += ", the day it was set." if since == g.start_date else "."
    if g.target_date and coming:
        line += f" The date {'is' if g.target_date >= today else 'was'} {formatting.day(g.target_date, asked)}."
    elif g.target_date:
        line += (f" {'It is to hold until' if g.target_date >= today else 'Its last day was'} "
                 f"{formatting.day(g.target_date, asked)}.")
    return line, wide


def _limited(g) -> bool:
    """A goal limit_numbers can work out: open, whole and with limits to keep."""
    return g.status == "open" and bool(_limits(_details(g))) and _whole(g)


def stands(g) -> bool:
    """Whether a goal is one Spotter says where it stands: to reach, or to keep."""
    return _counts(g) or _limited(g)


def limit_numbers(goals: list, loaded: dict, today: date, charts: bool = False, units=None, *, asked: date | None = None,
                  names: dict[int, str] | None = None) -> list[dict]:
    """Where each open goal with limits stands, by the figure a goal of its kind reads: what it is of, its limits, latest, kept
    (None: nobody knows, or they are still on the way to it, _on_the_way), since (the day it has been past one from) and line, the sentence. It has no target, no pace, no
    status and no day it may be reached. loaded: load_numbers for these goals. latest is unrounded; for a kind whose figures
    are an order it is the grade itself, as its limits are. charts: add how it stands in one word (stands: kept, past, coming or not
    known), the path, now_basis, the limits as figures (edges)
    and in words (ends), and whether latest is shown one place finer (widened). asked and names: as goal_numbers has them."""
    out, asked = [], asked or today
    for g in goals:
        held = _details(g)
        if not _limited(g):
            continue
        row, points = KINDS[g.kind], _points(g, loaded, today)
        now = _current(g, points, loaded, today)
        stood = _stood_past(g, held, points, loaded, today)
        past, coming = stood[-1][1], _on_the_way(held, stood)
        since = None if coming else _since(stood)
        line, wide = _limit_line(g, held, now, past, since, coming, points, loaded, today, units, asked, names)
        numbers = {
            "goal_id": g.id, "label": label(g, units, names, coming), "kind": g.kind,
            **({"exercise": g.exercise.name} if row.exercise else {}),
            **({"measurement_kind": g.measurement_kind} if row.measured else {}),
            **({"distance_km": g.distance_km} if row.over else {}),
            "unit": g.unit, **_own(g), "latest": row.shown(g, loaded, today) if row.shown and now is not None else now,
            "kept": None if coming or past is None else not past, "since": since and since.isoformat(), "line": line,
            "start_date": g.start_date.isoformat(), "target_date": g.target_date and g.target_date.isoformat(),
            "revision": g.revision}
        if charts:
            numbers["stands"] = "coming" if coming else "not known" if past is None else "past" if past else "kept"
            first = min(g.start_date, today - timedelta(days=SILENT_DAYS - 1))  # one set today has a line too
            series = [] if not row.amount else row.stood(g, loaded, today, first) if row.stood \
                else metrics.goal_now_series(row.now, points, today, first)
            numbers |= {"path": {"first": first.isoformat(), "actual": [{"date": d.isoformat(), "value": v} for d, v in series],
                                 "breaks": [day.isoformat() for day in day_rules.breaks(
                                     metrics.on_or_before(d, today) for d, _ in points)]},
                        "now_basis": now_basis(g.kind, _sessions(g, points, loaded), today), "widened": wide,
                        "ends": {side: _limit_words(_row(g), held, side, g.unit, units) for side in _limits(held)},
                        "edges": {side: _edge(row, held, side) for side in _limits(held)} if row.amount else {}}
        out.append(numbers)
    return out


def rounded_limits(numbers: list[dict]) -> list[dict]:
    """limit_numbers for a result: latest rounded as a goal's is (_rounded)."""
    return [{**n, "latest": _rounded(n["latest"], n["kind"])} for n in numbers]


# ---------------------------------------------------------------- a limit is suggested, and only set on a yes

def _to_send(row: Kind, value: float, units) -> str:
    """A figure as Spotter suggests it: at the step it is shown at, inside what the kind takes, in the call's unit."""
    quantity = row.quantity or rules.UNIT_QUANTITIES[row.unit]
    value = min(max(value, row.step or row.low), row.high)
    number = _time_kept(value) if quantity == "goal_time" else formatting.shown_number(value, quantity, units=units)
    return rules.as_sent(number)


def _ask_limit(g, aim: str, loaded: dict, today: date, units) -> dict:
    """The answer to a limit asked for with no number: one is suggested, one small change past where the person is now, and
    nothing is set. A kind that can get worse both ways is asked which."""
    row = _row(g)
    points = _points(g, loaded, today)
    now = _current(g, points, loaded, today)
    if now is None:
        return rules.error("missing_field", f"A {aim} goal needs a limit, and there is no figure to suggest one from.",
                           f"Give {rules.either(_sides(row))}.", field=_sides(row)[0])
    change, asked = small(g.kind, g.measurement_kind, now), []
    for side in _sides(row):
        send = row.shown(g, loaded, today) if row.told else _to_send(
            row, now + (change if SIDES[side].way == "down" else -change), units)
        words = send if row.told else f"{send} {formatting.counted(send, _unit(row, units))}"
        asked.append((f"{SIDES[side].says.format(words)}", f"{side} {send}"))
    says, sends = zip(*asked)
    far = "one small change from where they are" if change else "where they are"
    return rules.error("ask_limit", f"{_thing(g, units)} is at {_now_words(g, now, loaded, today, units)} now "
                       f"({_source(g, _sessions(g, points, loaded), today)}), and no limit was said. Nothing was set.",
                       f"Ask whether it {' or '.join(says)}, {far}. Only on their yes, send {' or '.join(sends)}.",
                       field=_sides(row)[0])


def _offered(s, g, values: dict, loaded: dict, today: date, units) -> str | None:
    """What a change of a goal to reach offers in its answer when the goal is hit or its figure is there: to stay, between one
    small change under it and one over, as far as the person is now. Once: the goal says so in its details (OFFERED), put there
    before its version is kept, so that an undo leaves it. None when they have limits on the same thing. values: the change."""
    target, status = values["target_value"], values.get("status", g.status)
    if _details(g).get(OFFERED) or target is None or not _whole(g) or status == "dropped":
        return None
    row, now = _row(g), _current(g, _points(g, loaded, today), loaded, today)
    if status != "hit" and not _is_there(_begun(_with(g, target_value=target), loaded, today), now, loaded, today):
        return None
    if any(aim_of(other) != REACH and _of(row, _details(other)) == _of(row, _details(g)) for other in _same(s, g)):
        return None
    stands = [(target, row.told and _details(g)[row.told])]
    if now is not None:
        stands.append((now, row.told and row.shown(g, loaded, today)))
    change = small(g.kind, g.measurement_kind, target)
    (low, low_said), (high, high_said) = min(stands), max(stands)
    send = {"low": low_said or _to_send(row, low - change, units), "high": high_said or _to_send(row, high + change, units)}
    ends = {side: x if row.told else f"{x} {formatting.counted(x, _unit(row, units))}" for side, x in send.items()}
    g.details = details.dump({**_details(g), OFFERED: True})
    return (f"Offer once to stay there: {_thing(g, units)} between {ends['low']} and {ends['high']}. Only on their yes, set a new "
            f"goal of the same thing with aim between, low {send['low']} and high {send['high']}.")


def _further(g, loaded: dict, today: date, units) -> str:
    """What a new goal they are at or past already offers in its answer: one further on. The figure is theirs to say. It is the
    one offer of this goal (OFFERED), as _offered's is."""
    g.details = details.dump({**_details(g), OFFERED: True})
    now = _now_words(g, _current(g, _points(g, loaded, today), loaded, today), loaded, today, units)
    return (f"Say that they are there already, and offer once a goal further on than the {now} of now. Ask which: never pick the "
            f"figure. On their yes, set it as a new goal and mark this one hit (goal_id {g.id}, status hit).")


# ---------------------------------------------------------------- checks for set_goal

def _aim(value) -> tuple[str, dict | None]:
    if not sent(value):
        return REACH, None
    aim = value.strip().casefold() if isinstance(value, str) else None
    if aim in AIMS:
        return aim, None
    return REACH, rules.error("invalid_field", f"aim '{rules.quote(value)}' is not {rules.either(AIMS)}.",
                              f"Use one of: {', '.join(AIMS)}.", field="aim")


def _limits_sent(row: Kind, aim: str, had: dict, data: dict, own: dict, exercise, units, distance: float | None
                 ) -> tuple[dict, list[dict]]:
    """({side: limit}, what is wrong) for a goal of this aim: had, those it has, with what the call says of them. Each is taken as
    the kind takes a target. With an aim to reach, a limit is a mistake and is never left out unsaid."""
    out, errors, given = dict(had), [], [side for side in SIDES if sent(data.get(side))]
    if aim == REACH:
        return {}, [rules.error("invalid_field", f"{side} is a limit, and a goal to reach has a target.",
                                "For a limit send aim hold or between.", field=side) for side in given]
    for side in given:
        if row.told:
            limit, wrong = row.takes({**data, **own, row.asks[-1]: data[side]}, exercise, units)
            err, limit = next((e for e in wrong if e["field"] == row.asks[-1]), None), limit.get(row.told)
        else:
            limit, err = _value(data[side], side, row, units, distance)
        errors += [{**err, "field": side}] if err else []
        out[side] = limit
    for field in ("target_value", *(("distance_km", "distance_mi") if row.far else (row.asks[-1],) if row.told else ())):
        if sent(data.get(field)):
            errors.append(rules.error("invalid_field", f"{field} is a target, and a {aim} goal has none.",
                                      f"Send {'low and high' if AIMS[aim] == 2 else rules.either(_sides(row))} in its place.",
                                      field=field))
    if errors:
        return {}, errors
    if AIMS[aim] == 2:
        errors = [rules.error("missing_field", f"A {aim} goal needs {side}.", "Give low and high.", field=side)
                  for side in SIDES if side not in out]
        held = {**own, "aim": aim, **out}
        if not errors and _edge(row, held, "low") > _edge(row, held, "high"):
            errors = [rules.error("invalid_field", "low is over high.", "Give low as the least it may be, high as the most.",
                                  field="low")]
        return out, errors
    wrong = next((side for side in out if side not in _sides(row)), None)
    if wrong or len(out) > 1:
        why = f"{_first(row.a)} gets worse one way, so it is held by {_sides(row)[0]} alone" if wrong else (
            f"A {aim} goal has one limit, not two")
        return {}, [rules.error("invalid_field", f"{why}.", f"Give {rules.either(_sides(row))} alone. To stay inside two "
                                "limits, set a new goal with aim between.", field=wrong or list(out)[-1])]
    return out, []


def _way(value, row: Kind | None, aim: str, warnings: list) -> tuple[str | None, dict | None]:
    """The way the person said a goal goes, for a kind that goes either way. Any other has its own."""
    if not sent(value):
        return None, None
    way = value.strip().casefold() if isinstance(value, str) else None
    if way not in ("up", "down"):
        return None, rules.error("invalid_field", f"direction '{rules.quote(value)}' is not up or down.",
                                 "Use up or down, or leave it out.", field="direction")
    if row and (row.direction or aim != REACH):
        if way != row.direction:
            warnings.append(f"direction '{way}' was ignored: " + (
                f"{row.a} goes {row.direction}." if aim == REACH else f"a {aim} goal has limits and goes no way."))
        return None, None
    return way, None


def _no_date(value) -> bool:
    """Whether target_date says that there is none. A field left out says nothing, so this is a word."""
    return isinstance(value, str) and value.strip().casefold() == "none"


def _future_date(value, today: date) -> tuple[date | None, dict | None]:
    parsed = rules.to_date(value)
    if parsed is None:
        return None, rules.error("invalid_date", f"target_date '{rules.quote(value)}' is not a date.",
                                 "Give the date as YYYY-MM-DD.", field="target_date")
    if parsed <= today:
        return None, rules.error("date_not_in_future", f"target_date {parsed.isoformat()} is not after today "
                                 f"({today.isoformat()}).", f"Give a target date after today. {rules.TODAY_NOTE}",
                                 field="target_date")
    latest = rules.goal_latest(today)
    if parsed > latest:  # inputs.md decision 15: at most 5 calendar years on
        return None, rules.error("date_too_far", f"target_date {parsed.isoformat()} is more than "
                                 f"{rules.GOAL_YEARS} years after today, {today.isoformat()}.",
                                 f"Give a target date after today, at most {rules.GOAL_YEARS} years on: "
                                 f"{latest.isoformat()} at the latest.", field="target_date")
    return parsed, None


def _kind_error(given) -> dict:
    fix = f"Use one of: {', '.join(KINDS)}."
    if given is None:
        return rules.error("missing_field", "kind is missing.", fix, field="kind")
    return rules.error("invalid_field", f"kind '{rules.quote(given)}' is not a kind of goal.", fix, field="kind")


def _measurement_kind(value) -> tuple[str | None, dict | None]:
    """A measurement goal's kind: waist, hips, chest, arm, thigh or resting_hr. A day's amount is refused."""
    fix = f"Use one of: {', '.join(GOAL_MEASUREMENTS)}."
    if value in (None, ""):
        return None, rules.error("missing_field", "A measurement goal needs measurement_kind.", fix,
                                 field="measurement_kind")
    hit, _ = rules.match_kind(value)
    if hit not in GOAL_MEASUREMENTS:
        return None, rules.error("invalid_kind", f"measurement_kind '{rules.quote(value)}' is not a measurement.",
                                 fix, field="measurement_kind")
    return hit, None


# A lift sent for a goal of a cardio activity, and the other way about: what it is, what the goal needs, and what to do.
WRONG_LIST = {
    "lift": ("{hit} is a cardio activity, and {a} needs a lift.", "Use a lift from list_exercises with kind lift. For a time over a "
             "distance in {hit}, set kind cardio_best with distance_km."),
    "cardio": ("{hit} is a lift, and {a} needs a cardio activity.", "Use an activity from list_exercises with kind cardio. For an "
               "estimated max in {hit}, set kind lift.")}


def _wrong_kind(s, name, row: Kind, user_id: int | None = None) -> dict | None:
    """invalid_field when `name` is on the list of exercises this kind of goal is not of. None when it is not."""
    hit, _ = rules.match_exercise(name, [e.name for e in exercises(s, "cardio" if row.exercise == "lift" else "lift", user_id)])
    if hit is None:
        return None
    message, fix = (text.format(hit=hit, a=row.a) for text in WRONG_LIST[row.exercise])
    return rules.error("invalid_field", message, fix, field="exercise")


def _takes(row: Kind, field: str) -> bool:
    """Whether a goal of this kind is of what a field names."""
    return {"exercise": bool(row.exercise), "measurement_kind": row.measured}.get(
        field, field in row.asks or bool(row.distance) and field in ("distance_km", "distance_mi"))


def _only(field: str) -> str:
    """The goals that have it, for one sent to a goal that has none: "a lift or cardio_best goal"."""
    return f"a {rules.either(kind for kind, row in KINDS.items() if _takes(row, field))} goal"


ASKED = tuple(dict.fromkeys(field for row in KINDS.values() for field in row.asks))


def _weight_of(data: dict, exercise, units) -> tuple[dict, list[dict]]:
    """The weight the reps are at, kept in kg. A lift that is done with none added needs none said: every set of it counts."""
    raw, (unit, by) = data.get("at_weight"), ("lb", formatting.LB) if units.weight == "lb" else (UNIT, 1.0)
    if exercise is None:
        return {}, []
    name, (lo, hi) = exercise.name, rules.weight_range(exercise.name)
    if not sent(raw):
        return {}, [] if rules.needs_no_load(name, data.get("exercise")) else [rules.error(
            "missing_field", f"A reps goal of {name} needs at_weight.", f"Give at_weight, the weight the reps are at, in {unit}.",
            field="at_weight")]
    if "weight" not in rules.measures_of(name):
        return {}, [rules.error("invalid_field", f"{name} records reps, not weight.", "Leave at_weight out.", field="at_weight")]
    span = rules.span(lo, hi, "weight_target") if by == 1.0 else " to ".join(rules.inward((lo, hi), by, "weight_target"))
    fix = f"Give at_weight, the weight the reps are at, in {unit}, {span}."
    kg, err = in_range(rules.converted(raw, by), "at_weight", lo, hi, fix)
    if err:
        return {}, [_at({**rules.call_unit(err, "at_weight", raw, by, (lo, hi), "weight_target"), "fix": fix}, "at_weight")]
    return {"at_weight_kg": kg} if kg else {}, []


def _grade_of(data: dict, exercise, units) -> tuple[dict, list[dict]]:
    """The scale and the grade of a climb, one Spotter has the order of: without one, nothing says what is harder."""
    said = {name: " ".join(str(data[name]).split()) for name in ("scale", "grade") if sent(data.get(name))}
    scales, errors = rules.either(grades.SCALES), []
    pick, write = f"Give scale: {scales}.", "Give the grade alone, as its scale writes it."
    for field, fix in (("scale", pick), ("grade", write)):
        if field not in said:
            errors.append(rules.error("missing_field", f"A climb goal needs {field}.", fix, field=field))
    if errors:
        return {}, errors
    at = grades.reached_from(**said)
    if at.unread == "scale":
        return {}, [rules.error("invalid_field", f"scale '{rules.quote(said['scale'])}' is no scale Spotter knows the order "
                                f"of: {scales}.", pick, field="scale")]
    if at.unread == "grade":
        return {"scale": at.scale}, [rules.error(
            "invalid_field", f"grade '{rules.quote(said['grade'])}' is not a grade of {at.scale}.", write, field="grade")]
    return {"scale": at.scale, "grade": said["grade"]}, []


def named(data) -> list[tuple[str, str, str]]:
    """The exercise a new goal names, as sent, with its kind and what its sets record: [(name, kind, records)], for
    exercises_own.keeping."""
    row = KINDS.get(data.get("kind")) if isinstance(data.get("kind"), str) else None
    name = data.get("exercise")
    return [(name, row.exercise, "reps")] if row is not None and row.exercise and isinstance(name, str) else []


def _lift(s, user_id: int, row: Kind, name) -> tuple[Exercise | None, dict | None]:
    """The lift a goal is of. A name, an alias, a plural or "Name (Equipment)" is exact. A plain word takes the lift the
    person's history points to among the candidates a lift goal takes, as log_lifts does (note (bp))."""
    by_name = {e.name: e for e in exercises(s, "lift", user_id)}
    hit, word, candidates = rules.find_exercise(name, list(by_name))
    if word:
        hit, asked = rules.goal_lift(name, candidates, lifts.last_logged(s, user_id, list(candidates)))
        if asked:  # pick_lift: two or more of the word's lifts that take a goal are logged
            return None, asked
    if hit is None:
        return None, _wrong_kind(s, name, row, user_id) or _at(rules.unknown_exercise(name, list(by_name)), "exercise")
    records, fix = rules.measures_of(hit), "Use a lift from list_exercises with kind lift"
    if "reps" not in records:  # a hold, a carry or a sled has no estimated max (R10)
        return None, rules.error("invalid_field", f"{hit} records {rules.records(hit)}: {row.a} needs a lift of "
                                 f"{' and '.join(row.measures)}.", f"{fix}.", field="exercise")
    if "weight" in row.measures and ("weight" not in records or rules.takes_help(hit)):
        # A band lift stores 0 kg and an assisted lift a minus weight: Epley gives no estimated max at 0 or
        # below, so such a goal would never move (exercise-list.md, note of 2026-11-20).
        how = "is logged with help" if rules.takes_help(hit) else "records reps, not weight"
        return None, rules.error("invalid_field", f"{hit} {how}: {row.a} needs a lift of weight and reps.",
                                 f"{fix}, logged with a weight above 0.", field="exercise")
    return by_name[hit], None


def _distance(data: dict, row: Kind) -> tuple[float | None, dict | None]:
    """The distance a time is over, or the one that is the target, in km, sent in km or in miles."""
    fix = f"Give distance_km, {rules.span(*DISTANCE_KM, 'km')}: {row.distance}."
    sent_in, value, err = rules.one_of(data, "distance_km", "distance_mi")
    if err:
        return None, _at(err, "distance_km")
    if sent_in is None:
        return None, rules.error("missing_field", f"{_first(row.a)} needs distance_km.", fix, field="distance_km")
    distance, err = in_range(value, "distance_km", *DISTANCE_KM, fix, quantity="km")
    if err and sent_in == "distance_mi":
        return None, _at(rules.in_unit(err, "distance_mi", data["distance_mi"], DISTANCE_KM, "km",
                                       fix_tail=f": {row.distance}"), "distance_mi")
    return distance, err and _at(err, "distance_km")


def _first(text: str) -> str:
    return text[0].upper() + text[1:]


def _identity(s, user_id: int, kind: str, data: dict, units, errors: list, warnings: list, aim: str = REACH):
    """What a new goal is of: (exercise, measurement_kind, distance_km, what its details hold), each checked; the problems go
    into errors and an ignored field into warnings. user_id's live sets pick a lift for a plain word. units: the call's.
    aim: one with limits has no target, so what says the target is not asked for."""
    row, exercise, measurement_kind, distance, err = KINDS[kind], None, None, None, None
    own: dict = {}
    present = lambda k: data.get(k) not in (None, "")  # noqa: E731
    if not row.exercise:
        if present("exercise"):
            warnings.append(f"exercise '{rules.quote(data['exercise'])}' was ignored: only {_only('exercise')} has an exercise.")
    elif row.exercise == "cardio":
        exercise, err = cardio.match_cardio(s, data.get("exercise"), user_id, plain=True)
        if err and err["error"] == "missing_field":
            err = {**err, "message": f"{_first(row.a)} needs an activity: " + err["message"], "field": "exercise"}
        elif err:
            err = _wrong_kind(s, data["exercise"], row, user_id) or _at(err, "exercise")
    elif present("exercise"):
        exercise, err = _lift(s, user_id, row, data["exercise"])
    else:
        err = rules.error("missing_field", f"{_first(row.a)} needs an exercise.",
                          "Give the exercise name as list_exercises gives it.", field="exercise")
    errors += [err] if err else []
    if row.distance and not (row.far and aim != REACH):
        distance, err = _distance(data, row)
        errors += [err] if err else []
    if row.measured:
        measurement_kind, err = _measurement_kind(data.get("measurement_kind"))
        errors += [err] if err else []
    if row.takes and row.told and aim != REACH:
        own, wrong = row.takes({**data, row.asks[-1]: "?"}, exercise, units)
        errors += [e for e in wrong if e["field"] != row.asks[-1]]
    elif row.takes:
        own, wrong = row.takes(data, exercise, units)
        errors += wrong
    for field in ("measurement_kind", "distance_km", "distance_mi", *ASKED):
        if not _takes(row, field) and present(field):
            warnings.append(f"{field} '{rules.quote(data[field])}' was ignored: only {_only(field)} has one.")
    return exercise, measurement_kind, distance, own


def _changes_identity(goal: Goal, data: dict, units) -> str | None:
    """The first of kind, exercise, measurement_kind, distance_km and what its details hold that an edit names differently:
    the field cannot_change_kind carries. None when the edit names none of them differently."""
    if data.get("kind") not in (None, "", goal.kind):
        return "kind"
    if data.get("exercise") and goal.exercise and rules.match_exercise(data["exercise"], [goal.exercise.name])[0] \
            is None:
        return "exercise"
    if data.get("measurement_kind") not in (None, "") and rules.match_kind(data["measurement_kind"])[0] \
            != goal.measurement_kind:
        return "measurement_kind"
    row = KINDS.get(goal.kind)
    if not (row and row.far):
        if _another_distance(goal, data.get("distance_km"), "km"):
            return "distance_km"
        if _another_distance(goal, data.get("distance_mi"), "mi"):
            return "distance_mi"
    target = row.asks[-1] if row and row.told and aim_of(goal) != REACH else None  # it has none: _limits_sent says so
    return next((field for field in ASKED if sent(data.get(field)) and field != target
                 and not (row and field in row.asks and _still(goal, row, {field: data[field]}, units))), None)


def _still(goal: Goal, row: Kind, said: dict, units) -> bool:
    """Whether what an edit says of what a goal is of is what it is of already."""
    held = _details(goal)
    held |= {row.told: limit for limit in list(_limits(held).values())[:1] if row.told}  # a limit is said as a target is
    own, errors = row.takes({**held, **said}, goal.exercise, units)
    return not errors and row.key(own) == row.key(held)


def _of(row: Kind, held: dict):
    """What the details say a limit is of: the same for two on the same thing, whatever the limits are."""
    return [held.get(name) for name in row.held if name != row.told] if row.told else row.key(held)


def _same(s, g) -> list[Goal]:
    """The person's open goals of the same kind, exercise, measurement and distance, by id. g may be unsaved."""
    rows = select(Goal).where(Goal.user_id == g.user_id, Goal.status == "open", Goal.kind == g.kind)
    for column, value in ((Goal.exercise_id, g.exercise_id), (Goal.measurement_kind, g.measurement_kind),
                          (Goal.distance_km, g.distance_km)):
        rows = rows.where(column == value if value is not None else column.is_(None))
    return list(s.scalars(rows.order_by(Goal.id).options(selectinload(Goal.exercise))))


def _fixed(row: Kind | None) -> str:
    """What of a goal cannot change, in words."""
    words = ["kind", "exercise", "measurement kind", "distance", *(f.removeprefix("at_") for f in (row.asks if row else ()))]
    words = [w for w in words if not (row and row.far and w == "distance")]
    return formatting.joined(words)


def _another_distance(goal: Goal, sent, unit: str) -> bool:
    """Whether a distance, turned and kept as set_goal does it (rules.keep, inputs.md D5), is another than the goal's."""
    if sent in (None, ""):
        return False
    km = rules.to_float(rules.converted(sent, rules.UNITS["distance_unit"][unit]))
    return km is None or goal.distance_km is None or rules.keep(km, 2) != goal.distance_km


def _start(g, loaded: dict, given, today: date, warnings: list,
           units=None) -> tuple[float | None, str | None, dict | None]:
    """Where a new goal starts, and where that number came from: the person's own numbers, or start_value when nothing is
    logged yet. None with neither: it starts from its first entry (_begun). units: the call's, the unit start_value is read
    and said in."""
    points = _points(g, loaded, today)
    current = _current(g, points, loaded, today)
    if current is not None:
        source = _source(g, _sessions(g, points, loaded), today)
        if given not in (None, ""):
            # A kg goal's start is said as its result field prints it (1 dp); any other kind as stored.
            row = KINDS[g.kind]
            logged = (_now_words(g, current, loaded, today, units) if row.rounds or row.shown
                      else said(current, g.unit, units))
            warnings.append(f"start_value was ignored: the goal starts from the logged {logged} ({source}).")
        return current, source, None
    row, empty = _row(g), KINDS[g.kind].empty(_details(g))
    if given not in (None, "") and not row.amount:
        warnings.append(f"start_value was ignored: {row.a} starts from what is logged.")
    elif given not in (None, ""):
        value, err = _value(given, "start_value", row if row.least is None else replace(row, low=row.least), units, g.distance_km)
        return value, "the start_value given", err
    return empty, "nothing logged", None


def _wrong_way(row: Kind, direction: str, start: float, target: float, units=None, distance_km: float | None = None) -> dict | None:
    """None when the target lies the goal's way from the start. Otherwise an error whose fix names
    only targets the rules accept. units: the call's; in lb the bounds are moved inward (rules.inward). A cardio
    time's bounds are those of its distance (time_limits)."""
    if (direction == "up" and target > start) or (direction == "down" and target < start):
        return None
    lo, hi = time_limits(distance_km) if row.over and distance_km else (row.low, row.high)
    unit = row.unit
    side = "above" if direction == "up" else "below"

    def bound(value: float) -> str:
        other = _other(row, units)
        if other is None:
            return said(value, unit)
        inside = rules.inward((lo, hi), other[1], row.sent_as)
        return f"{inside[0] if value == lo else inside[1]} {other[0]}"

    message = (f"target_value {said(target, unit, units)} is not {side} the start of {said(start, unit, units)}, "
               f"and this goal points {direction}.")
    if (direction == "up" and start >= hi) or (direction == "down" and start <= lo):
        return rules.error("wrong_direction", message,
                           f"No target {side} {said(start, unit, units)} can be set: "
                           f"{bound(hi if direction == 'up' else lo)} "
                           f"is the {'most' if direction == 'up' else 'least'} {row.a} takes. "
                           "Mark this goal dropped, or set another goal.", field="target_value")
    shown = formatting.field(start, row.sent_as, units=units)
    span = (f"above {shown} and at most {bound(hi)}" if direction == "up"
            else f"below {shown} and at least {bound(lo)}")
    return rules.error("wrong_direction", message,
                       f"Give a target {span}. To aim the other way, mark this goal dropped and set a new one.",
                       field="target_value")


# ---------------------------------------------------------------- set_goal

def _saved(g, loaded: dict, today: date, units, new: bool) -> str:
    """What was saved and how it counts, for the assistant to say back: "Saved as a goal, with a date: Body weight 75 kg by
    Tue 5 Jan 2027. It starts from 82 kg.", "Now an aim, with no date: ..."."""
    limited, row = aim_of(g) != REACH, KINDS[g.kind]
    coming = limited and _on_the_way(_details(g), _stood_past(g, _details(g), _points(g, loaded, today), loaded, today))
    kept = limited and not coming
    word = WORDS["kept" if kept else "dated" if g.target_date else "undated"]
    a = f"{'an' if word[0] in 'aeiou' else 'a'} {word}"
    how = "" if kept else ", with a date" if g.target_date else ", with no date"
    by = f" by {formatting.day(g.target_date, today)}" if g.target_date and not kept else ""
    said = f"{'Saved as' if new else 'Now'} {a}{how}: {label(g, units, coming=coming)}{by}."
    if limited:
        return f"{said} Once they are there, it is to stay so." if coming else said
    at = _begun(g, loaded, today)
    points = _points(g, loaded, today)
    now = _current(g, points, loaded, today)
    if at.start_value is None:
        said += f" {_starts_from(g, units)}"
    elif not _ahead_of_it(at) and _there(now, g.target_value, at.direction):  # there before it was a goal
        there = _reached_by(at, points, now, loaded, today, units, today) if row.reached else None
        return f"{said} They are there already. " + (there or f"{_first(_now_words(g, now, loaded, today, units))}, and at it "
                                                     f"since {formatting.day(_there_since(at, loaded, today), today)}.")
    elif row.amount:
        said += f" It starts from {stands_figure(at.start_value, goal_quantity(g.kind, g.unit), units=units)}."
    return said if g.target_date else f"{said} It shows how far they have come."


# D37: the most open goals an account keeps. Every open goal is worked out on every read of get_goals and the Goals
# page: at 100, get_goals takes 0.06 s and the page 0.44 s. A cap named before any data; revisited from the count of
# too_many_goals in the call log.
GOALS_OPEN = 100


def too_many_goals() -> dict:
    """D37's refusal of a new goal, or a reopen, with GOALS_OPEN open already."""
    return rules.error("too_many_goals", f"{GOALS_OPEN} goals are open, the most an account keeps. Nothing was set.",
                       "Mark a goal hit or dropped (goal_id and status), then set this one.")


def _open_goals(s, user_id: int) -> int:
    return s.scalar(select(func.count()).select_from(Goal).where(*goals_of(user_id, open_only=True)))


def _far(data: dict, units) -> tuple[dict, formatting.Units]:
    """(the call, its units) for a goal whose target is a distance. The distance is sent in a field of its own unit, and
    start_value is in that one too. Sent as target_value, as the answers give it, it is in the person's."""
    unit = next((unit for field, unit in (("distance_km", "km"), ("distance_mi", "mi")) if sent(data.get(field))), None)
    if unit is None:
        unit = units.distance
        data = {**data, f"distance_{unit}": data.get("target_value"), "target_value": None}
    return data, formatting.Units(units.weight, unit)


def set_goal(user_id: int, data: dict | None, by: str) -> dict:
    """Add a goal, or change one (goal_id). See the module notes.

    Returns {kind, id, goal, progress, warnings, links[, saved][, limit][, offer][, note]} or {error, message, fix}. progress
    is the goal's entry from goal_numbers (status "reached", "on track", "behind", "not enough data" or "no date"), or None
    for a goal that is not open, and for one with limits, whose entry from limit_numbers is limit. saved: _saved's, for an
    open one. offer: _offered's or _further's when they are there, else target_offer's. Every validation failure comes back at once.
    A refusal about one input carries field, that input's name (kind, exercise, measurement_kind,
    distance_km, target_value, target_date, start_value, direction, text or status), so the Goals page places it
    by that. A refusal about the whole request (data, by, the account, the write limit, nothing to
    change) carries none, and so does not_found, which is get_entry's own. rules.combine puts the
    first problem's field at the top.
    """
    data, err = check_data(data)
    err = err or check_by(by)
    if err:
        return err
    thing, err = filing.amount_of(data)
    if err:
        return err
    if thing is None and filing.is_words(data):
        return filing.words(user_id, data, by)
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        limited = check_write_limit(s, user.id) or not_authorized(s, user, by)
        if limited:
            return limited
        if thing is not None and not sent(data.get("goal_id")):
            return filing.amount(s, user, thing, data, by)
        today = users.today_for(user)
        units = users.units_for(user)
        errors, warnings = [], []
        # A bare value from the web is kg: the goal form sends no weight_unit and its labels say kg (until U2).
        weight_unit, err = _weight_unit(data.get("weight_unit"), units if by == "claude" else formatting.KG_KM)
        errors += [err] if err else []
        said_in = formatting.Units(weight_unit or units.weight, units.distance)  # the call's: its values, refusals
        status = data.get("status") or None
        status_ok = status is None or (isinstance(status, str) and status in GOAL_STATUSES)
        if not status_ok:
            errors.append(rules.error("invalid_field",
                                      f"status '{rules.quote(status)}' is not one of {', '.join(GOAL_STATUSES)}.",
                                      "Use hit, dropped or open: hit is the person's own mark that a goal is "
                                      "done.", field="status"))
        text = None
        if data.get("text") is not None:  # left out: an edit keeps the text it has
            text, err = rules.text(data["text"], "text")
            errors += [_at(err, "text")] if err else []

        goal = None
        exercise = measurement_kind = distance = None
        own: dict = {}  # what the goal is of that no column holds
        aim, err = _aim(data.get("aim"))
        errors += [err] if err else []
        renamed = None  # the identity field an edit names differently: kind, exercise, measurement or distance
        if data.get("goal_id") not in (None, ""):
            goal = owned(s, Goal, user.id, data["goal_id"])
            if goal is None:
                return not_found(KIND)  # get_entry's own: an unknown goal and another person's look the same
            stale = fitness_store.stale(goal, data.get("revision"))
            if stale:
                return stale
            if thing is not None and (goal.kind != fitness_store.AMOUNT or not filing.named_by(s, goal, thing, data)):
                return rules.error("cannot_change_kind", f"goal_id names something else than {thing if thing != filing.OWN else rules.quote(data['amount_of'])}.",
                                   "For an amount send amount_of alone, with no goal_id.", field="amount_of")
            if goal.kind == fitness_store.AMOUNT:
                return filing.joined_since(s, user, goal) or filing.amount(s, user, targets.thing_of(goal), data, by, goal)
            kind, measurement_kind, asked, aim = goal.kind, goal.measurement_kind, aim, aim_of(goal)
            if kind in KINDS and KINDS[kind].far and aim == REACH:
                data, said_in = _far(data, said_in)
            renamed = _changes_identity(goal, data, said_in)
            if renamed is None and sent(data.get("aim")) and not err and asked != aim:
                renamed = "aim"
            if renamed:
                errors.append(rules.error("cannot_change_kind",
                                          f"A goal's {'aim' if renamed == 'aim' else _fixed(KINDS.get(kind))} cannot change.",
                                          "Mark this goal dropped (goal_id and status dropped) and set a new one.",
                                          field=renamed))
            if data.get("start_value") not in (None, ""):
                warnings.append("start_value was ignored: " + (
                    "this goal starts from its first entry, so log that." if _details(goal).get(FIRST)
                    else "a goal keeps the start it was set with."))
            if sent(data.get("direction")) and data["direction"] != _waiting(goal).direction:
                warnings.append("direction was ignored: a goal keeps the way it was set with. To aim the other way, mark it "
                                "dropped and set a new one.")
        else:
            given = data.get("kind") or None
            kind = given if isinstance(given, str) and given in KINDS else None
            if kind is None:
                errors.append(_kind_error(given))
            else:
                if KINDS[kind].far and aim == REACH:
                    data, said_in = _far(data, said_in)
                exercise, measurement_kind, distance, own = _identity(s, user.id, kind, data, said_in, errors, warnings, aim)
            if status_ok and status not in (None, "open"):
                errors.append(rules.error("invalid_field", f"A new goal starts open. Status '{status}' needs goal_id.",
                                          "Leave status out to set a goal, or give goal_id to close one.",
                                          field="status"))

        # A value can be checked once its range is known: the kind, and for a measurement, which one.
        row = kind in KINDS and row_of(kind, measurement_kind)
        ranged = bool(row) and (not row.measured or measurement_kind is not None)
        target = target_date = None
        limited, had, limits = aim != REACH, _limits(_details(goal)) if goal is not None else {}, {}
        way, err = _way(data.get("direction"), row or None, aim, warnings) if goal is None else (None, None)
        errors += [err] if err else []
        if ranged and not renamed:
            limits, wrong = _limits_sent(row, aim, had, data, own if goal is None else _details(goal),
                                         exercise if goal is None else goal.exercise, said_in,
                                         distance if goal is None else goal.distance_km)
            errors += wrong
        if limited and goal is not None and status == "hit":
            errors.append(rules.error("invalid_field", f"A {aim} goal is never hit: it stands until the person closes it.",
                                      "To close it, send status dropped.", field="status"))
        told = not limited and row and (row.far or row.aim)  # what it is of says its target too, and has its own refusals
        further = bool(row) and row.far and (sent(data.get("distance_km")) or sent(data.get("distance_mi")))
        if told and sent(data.get("target_value")):
            warnings.append(f"target_value '{rules.quote(data['target_value'])}' was ignored: the target of {row.a} is its "
                            f"{'distance' if row.far else row.asks[-1]}.")
        if told and goal is None:
            target = distance if row.far else row.aim(own) if row.told in own else None
        elif further:
            target, err = _distance(data, row)
            errors += [err] if err else []
        elif not told and not limited and data.get("target_value") not in (None, "") and ranged:
            target, err = _value(data["target_value"], "target_value", row, said_in,
                                 goal.distance_km if goal is not None else distance)
            errors += [err] if err else []
        undated = _no_date(data.get("target_date"))
        if data.get("target_date") not in (None, "") and not undated:
            target_date, err = _future_date(data["target_date"], today)
            errors += [err] if err else []
        if goal is None and row and not limited and not told and target is None and data.get("target_value") in (None, ""):
            how = f" {(row.missing or row.given).format(unit=_unit(row, said_in))}" if ranged else ""
            errors.append(rules.error("missing_field", f"A {kind} goal needs target_value.", f"Give target_value{how}.",
                                      field="target_value"))
        # cannot_change_kind already says what to do; "nothing to change" beside it would contradict it.
        # On what was sent, not on what passed: a refused target_value is its own refusal alone.
        if goal is not None and not renamed and status is None and data.get("target_value") in (None, "") and not further \
                and data.get("target_date") in (None, "") and data.get("text") is None \
                and not any(sent(data.get(side)) for side in SIDES) and not (limited and errors):
            change = "dropped or open), low, high" if limited else "hit, dropped or open), target_value"
            errors.append(rules.error("nothing_to_change", "Nothing to change on this goal.",
                                      f"Give status ({change}, target_date or text."))
        if errors:
            return rules.combine(errors)

        offer = turned = None
        if goal is None:
            own = {**own, "aim": aim, **limits} if limits else own
            goal = Goal(user_id=user.id, kind=kind, exercise_id=exercise.id if exercise else None,
                        measurement_kind=measurement_kind, distance_km=None if row.far else distance,
                        unit=row.unit, start_date=today, target_value=target, details=details.dump(own),
                        target_date=target_date, status="open", text=text or "")
            goal.exercise = exercise
            loaded = load_numbers(s, user.id, today, [goal])
            if limited and not limits:
                return _ask_limit(goal, aim, loaded, today, said_in)
            start, source, err = _start(goal, loaded, data.get("start_value"), today, warnings, said_in)
            if err:
                return err
            there = not limited and _there(_current(goal, _points(goal, loaded, today), loaded, today), target, row.direction or way)
            if there:  # what is logged says where it begins, at each read (_begun): no start is kept that it could not have
                start = None
            if limited:  # for a hold, the way it is not to lose
                direction = SIDES[next(iter(limits))].way if AIMS[aim] == 1 else row.direction or "up"
            elif row.direction or start is None:  # with neither known, the first entry says the way (_begun)
                direction = row.direction or way or "up"
            elif target == start:
                return rules.error("target_is_start", f"target_value {said(target, goal.unit, said_in)} is the "
                                   f"start itself ({source}).",
                                   f"Give a target above or below {said(start, goal.unit, said_in)}.",
                                   field="target_value")
            else:
                direction = way or ("down" if target < start else "up")
            err = None if limited or start is None else _wrong_way(row, direction, start, target, said_in, distance)
            if err:
                return err
            if start is None:  # the columns hold a number and a way: what is read is worked out from this
                start, own = 0.0, {**own, FIRST: "first entry", **({WAY: way} if way else {})}
                goal.details = details.dump(own)
            alike = _of if limited else lambda row, held: row.key(held)
            same = [g for g in _same(s, goal) if (aim_of(g) != REACH) == limited and alike(row, _details(g)) == alike(row, own)]
            since = db.utcnow() - timedelta(minutes=DUPLICATE_MINUTES)
            begins = lambda held: (held.get(FIRST), held.get(WAY))  # noqa: E731
            new = (target, target_date, text or "", start)  # with what it is of, what makes it the same goal
            first = next((g for g in same if g.created_at >= since
                          and (g.target_value, g.target_date, g.text, g.start_value) == new
                          and begins(_details(g)) == begins(own)
                          and (aim_of(g), _limits(_details(g))) == (aim, limits)), None)
            if first is not None:  # the same goal as one set a moment ago: the guard the logs have
                goal = first
                warnings.append(f"This goal was already set in the last {DUPLICATE_MINUTES} minutes, so it was not "
                                "set twice: this is the first one.")
                calllog.note("goal", "duplicate")  # the result has no duplicate field, so the call's row says it
            else:
                if _open_goals(s, user.id) >= GOALS_OPEN:  # D37: a new goal past the cap
                    return too_many_goals()
                goal.start_value, goal.direction = start, direction
                stood = targets.turning(s, user, today, kind)
                s.add(goal)
                s.flush()
                turned = targets.turned(stood, targets.turning(s, user, today, kind))
                offer = _further(goal, loaded, today, units) if there and by == "claude" else None
                for g in same:
                    warnings.append(f"There is already an open goal {_text(g, units)} (id {g.id}). Both are kept. "
                                    f"If the new one replaces it, mark goal {g.id} dropped.")
        else:
            loaded = load_numbers(s, user.id, today, [goal])
            if target is not None:
                at = _begun(goal, loaded, today)
                err = _wrong_way(row, at.direction, at.start_value, target, said_in, goal.distance_km) \
                    if at.direction and at.start_value is not None else None
                if err:
                    return err
            if status == "open" and goal.status != "open" and _open_goals(s, user.id) >= GOALS_OPEN:
                return too_many_goals()  # D37: a reopen past the cap
            if status == "open" and goal.status != "open" and target_date is None and not undated and goal.target_date \
                    and not limited and goal.target_date <= today:
                warnings.append(f"Reopened, but its target date {goal.target_date.isoformat()} has passed: "
                                "give a new target_date, or the projection has nothing to aim at.")
            values = {"target_value": target if target is not None else goal.target_value,
                      "target_date": None if undated else target_date or goal.target_date,
                      "text": text if text is not None else goal.text}
            if status is not None and status != goal.status:
                values.update(closed_at=None if status == "open" else db.utcnow(), status=status)
            if limits != had:
                values["details"] = details.dump({**_details(goal), **limits})
            offer = _offered(s, goal, values, loaded, today, units) if by == "claude" and row and not limited else None
            before = fitness_store.plan_facts(goal)
            if any(getattr(goal, column) != value for column, value in values.items()):
                keep_version(s, goal, by)  # the goal as it stands; a save that changes nothing keeps none
            for column, value in values.items():
                setattr(goal, column, value)
            s.flush()
            fitness_store.note_changes(s, goal, today, before)

        progress = next(iter(rounded_numbers(goal_numbers([goal], loaded, today, units=units))), None)
        out = {"kind": KIND, "shape": filing.STAY if limited else filing.REACH, "id": goal.id,
               "goal": goal_dict(goal, loaded, today), "progress": progress, "warnings": warnings,
               "links": {"goals": links.page("goals")}}
        if stands(goal):
            out["saved"] = _saved(goal, loaded, today, units, data.get("goal_id") in (None, ""))
        for limit in rounded_limits(limit_numbers([goal], loaded, today, units=units)):
            out["limit"] = limit
        # One offer an answer, by where the goal stands. There already: _further's or _offered's, about the goal. Still on the way
        # to one that food leads to: the daily target for it, when the goal is new or its figure or its date was sent.
        aimed = data.get("goal_id") in (None, "") or target is not None or target_date is not None or undated
        if by == "claude" and KINDS[goal.kind].food_leads and aimed and progress and progress["status"] != "reached":
            from app.services import target_offer  # here, not above: it reads the goals
            offer = target_offer.at_goal(s, user, today)
        if turned:  # what they have already comes before what they could set
            from app.services import target_offer
            offer = target_offer.may_say(s, user, today, turned) or offer
        if offer:
            out["offer"] = offer
        if goal.status != "open":
            out["note"] = f"This goal is {goal.status}: it no longer shows in progress."
        elif by == "claude" and progress and (how := how_said([progress])):
            out["note"] = how
        weighed = goal.kind in ROUNDED or "at_weight_kg" in _own(goal)
        lb_sent = weighed and weight_unit == "lb" and sent(data.get("weight_unit"))  # a weight goal's
        return with_units_note(out, user, lb_sent, sent(data.get("distance_mi")))


# ---------------------------------------------------------------- get_goals

def _closed(g: Goal, units=None) -> dict:
    return {"goal_id": g.id, "label": _named(g, units), "kind": g.kind,
            "status": g.status, "closed_at": g.closed_at.isoformat() if g.closed_at else None,
            "target_value": g.target_value, "target_date": g.target_date.isoformat() if g.target_date else None,
            "revision": g.revision}


def _summary(numbers: list[dict], closed: list[dict], today: date, limits: list[dict]) -> str:
    """'2 open goals: Body weight 77 kg by Tue 5 Jan 2027, on track. Back Squat 120 kg by Tue 2 Feb 2027,
    ahead of it. 1 closed.' One sentence a goal, and the line of each with limits."""
    def many(rows: list) -> str:
        return f"{formatting.show(len(rows), 'count')} open {'goal' if len(rows) == 1 else 'goals'}"
    text = "No open goals."
    if numbers:
        text = f"{many(numbers)}: " + " ".join(headline(n, today) for n in numbers)
    if limits:
        kept = f"with limits: {' '.join(n['line'] for n in limits)}"
        text = f"{text} {formatting.show(len(limits), 'count')} {kept}" if numbers else f"{many(limits)} {kept}"
    if closed:
        text += f" {formatting.show(len(closed), 'count')} closed."
    return text


def told(status: str) -> str:
    """A goal's status as a person hears it, "" for the one that is never said (UNSAID): its line says what is left."""
    return "" if status == UNSAID else status


def how_said(numbers: Iterable[Mapping]) -> str | None:
    """HOW_SAID for an answer that gives where these goals stand, None where none of them needs it."""
    return HOW_SAID if any(not told(g["status"]) for g in numbers) else None


def headline(g: dict, today: date) -> str:
    """'Body weight 77 kg by Tue 5 Jan 2027, on track.', 'Body weight 77 kg, no date.', and with nothing to call it 'Body weight
    77 kg by Tue 5 Jan 2027.'"""
    by = f" by {formatting.day(g['target_date'], today)}" if g["target_date"] else ""
    return f"{', '.join(filter(None, (g['label'] + by, told(g['status']))))}."


def _share(g: dict) -> Fraction | None:
    """How much of the way from its start to its target a goal has come, unrounded; None without a figure of each, or
    with nothing between them, as for a goal whose first entry was at its target or past it. The way a goal points is in the
    signs, so one that counts down, or a time, is the same."""
    start, now, target = (None if g[k] is None else Fraction(str(g[k])) for k in ("start_value", "latest", "target_value"))
    row = KINDS.get(g.get("kind"))
    if None in (start, now, target) or target == start or (row and not row.amount):  # a place in an order has no share
        return None
    way = "up" if target > start else "down"
    return (now - start) / (target - start) if g.get("direction") in (None, way) else None


def by_nearness(numbers: list[dict]) -> list[dict]:
    """Open goals, the one nearest to being reached first (K13): the largest share, and on a tie the earlier target
    date, then the lower id; then those with no share; then those reached. numbers: goal_numbers', unrounded. The
    share is for the order alone and is never shown."""
    def place(g):
        share = _share(g)
        return g["status"] == "reached", share is None, -(share or 0), g["target_date"] or "9999", g["goal_id"]
    return sorted(numbers, key=place)


def nearest(numbers: list[dict]) -> dict | None:
    """{goal_id, line} of the open goal nearest to being reached, or None with no goal. line: said_line's."""
    first = next(iter(by_nearness(numbers)), None)
    return None if first is None else {"goal_id": first["goal_id"], "line": said_line(first)}


def said_line(g: dict) -> str:
    """A goal's own line: its plan_line, or with none, its label and status."""
    return g["plan_line"] or f"{': '.join(filter(None, (g['label'], told(g['status']))))}."


def pace_words(g: dict, day: date, units=None) -> str:
    """How an open goal's pace stands on a day, after its status: "9 days ahead of the plan line, +2 kg a week needed, +1.13 kg
    a week so far, 8.6 weeks left", and no days for one that is not ahead. "" for one that is reached or has no date, and each part only where Spotter has it. g:
    goal_numbers'."""
    if g["status"] == "reached" or not g["target_date"]:
        return ""
    needed, so_far = (None if g[name] is None else rate_a_week(g, g[name], units) for name in ("needed_per_week", "actual_per_week"))
    left = metrics.weeks_left(date.fromisoformat(g["target_date"]), day)
    days = g["days_ahead"] or 0
    off = f"{days} {'day' if days == 1 else 'days'} ahead of the plan line" if days > 0 else None
    return ", ".join(filter(None, (off, needed and f"{needed} needed", so_far and f"{so_far} so far",
                                   f"{formatting.show(left, 'count_avg')} {'week' if left == 1 else 'weeks'} left")))


def start_words(g: dict, day: date, units=None) -> str:
    """Where and when a goal began: "It started at 80 kg on Sun 15 Nov." A climb's, and one with limits, has its day
    alone. One with no start yet was set, and has not begun."""
    if g.get("start_value", 0) is None:
        return f"It was set on {formatting.day(g['start_date'], day)}."
    at = f" at {stands_figure(g['start_value'], goal_quantity(g['kind'], g['unit']), units=units)}" if (
        KINDS[g["kind"]].amount and "start_value" in g) else ""
    return f"It started{at} on {formatting.day(g['start_date'], day)}."


def to_change(g: dict) -> str:
    """What set_goal takes to change a goal, for an assistant alone. "" for one as it stood on an earlier day."""
    return f"To change it: goal_id {g['goal_id']}, revision {g['revision']}." if g.get("revision") is not None else ""


def open_lifts(s, user) -> set[str]:
    """The lifts and activities the open goals are of."""
    return set(s.scalars(select(Exercise.name).join(Goal, Goal.exercise_id == Exercise.id).where(
        Goal.user_id == user.id, Goal.status == "open")))


def open_numbers(s, user, today: date, *, charts: bool = False, history: dict | None = None) -> list[dict]:
    """Every open goal's numbers, unrounded, by id, for an answer that several sources make: goal_numbers', with the
    lift history read once for them all (lifts.once), or the caller's own of open_lifts. rounded_numbers of these is
    get_goals' goals."""
    rows, loaded = _open(s, user, today, lambda g: aim_of(g) == REACH, history)
    return goal_numbers(rows, loaded, today, charts, users.units_for(user))


def open_limits(s, user, today: date, *, history: dict | None = None) -> list[dict]:
    """Every open goal with limits, by id, read as open_numbers reads the others: limit_numbers', unrounded."""
    rows, loaded = _open(s, user, today, lambda g: aim_of(g) != REACH, history)
    return limit_numbers(rows, loaded, today, units=users.units_for(user))


def _open(s, user, today: date, wanted: Callable, history: dict | None) -> tuple[list[Goal], dict]:
    """The open goals that are wanted, by id, and what they are worked out from. Nothing is read for the others."""
    rows = [g for g in s.scalars(select(Goal).where(*goals_of(user.id, open_only=True)).order_by(Goal.id)
                                 .options(selectinload(Goal.exercise))) if wanted(g)]
    named = _lifts_of(g for g in rows if g.kind in KINDS and "lifts" in KINDS[g.kind].reads)
    return rows, load_numbers(s, user.id, today, rows, None if not named else
                              lifts.once(s, user.id, today, named) if history is None else history)


# ---------------------------------------------------------------- the goals as they stood on an earlier day

def _then(s, user, day: date) -> list[SimpleNamespace]:
    """Every goal set by day, by id, as it was at the end of it (_stood)."""
    rows = list(s.scalars(select(Goal).where(*goals_of(user.id), Goal.start_date <= day).order_by(Goal.id)
                          .options(selectinload(Goal.exercise))))
    since: dict[int, list] = {}
    for change in s.scalars(select(PlanChange).where(PlanChange.user_id == user.id, PlanChange.kind == "goal")
                            .order_by(PlanChange.id.desc())):
        since.setdefault(change.entry_id, []).append(change)
    return [_stood(g, since.get(g.id, []), day, user) for g in rows]


def _loaded_then(s, user, day: date, today: date, goals: list, history: dict) -> dict:
    """load_numbers of these goals, with no entry dated after day."""
    loaded = load_numbers(s, user.id, today, goals, history)
    for held in ("weigh_ins", "climbs"):
        loaded[held] = [row for row in loaded[held] if row.date <= day]
    for held in (loaded["measurements"], loaded["cardio"]):
        for key in held:
            held[key] = [row for row in held[key] if row.date <= day]
    return loaded


def limits_then(s, user, day: date, *, today: date, history: dict) -> list[dict]:
    """limit_numbers of the goals to keep that were open at the end of day, by the rules of as_they_stood."""
    held = [g for g in _then(s, user, day) if _limited(g)]
    return limit_numbers(held, _loaded_then(s, user, day, today, held, history), day, units=users.units_for(user), asked=today,
                         names=names_on(s, user, day)) if held else []


def as_they_stood(s, user, day: date, *, today: date, history: dict) -> tuple[list[dict], list[dict]]:
    """(open, closed) at the end of day, a day before today: goal_numbers with charts of the goals open then, unrounded,
    by id, and {goal_id, label, status, closed_on} of those closed by then, closed_on None where no change says the day.

    The rows are cut here, once, and every rule after that is the one of today. A goal set after day is in neither. A
    target, a date and a status changed since are put back from plan_change, the newest change first. An own exercise
    renamed since has the name it had, from the versions kept of it (the newest VERSIONS_KEPT of VERSION_DAYS: an older
    name is not known, and its name now stands). history: lifts.history up to day. Every entry dated after day is left
    out; one that was corrected since is read as it is now."""
    stood, names, units = _then(s, user, day), names_on(s, user, day), users.units_for(user)
    open_goals = [g for g in stood if g.status == "open" and aim_of(g) == REACH]
    loaded = _loaded_then(s, user, day, today, open_goals, history)
    return (goal_numbers(open_goals, loaded, day, True, units, asked=today, names=names),
            [{"goal_id": g.id, "label": _named(g, units, names), "status": g.status,
              "closed_on": g.closed_on} for g in stood if g.status != "open"])


def ids(s, user) -> set[str]:
    """The id of every goal of the person's, open or closed, as a link writes it."""
    return {str(n) for n in s.scalars(select(Goal.id).where(*goals_of(user.id)))}


def things(s, user) -> dict[int, dict]:
    """{goal id: its kind, and the exercise or the measurement it is of} of every goal, open or closed."""
    return {id_: {"kind": kind, "exercise": exercise, "measurement_kind": measured} for id_, kind, exercise, measured in s.execute(
        select(Goal.id, Goal.kind, Exercise.name, Goal.measurement_kind).outerjoin(Exercise, Exercise.id == Goal.exercise_id)
        .where(*goals_of(user.id)))}


def _stood(g, changes: list, day: date, user) -> SimpleNamespace:
    """A goal's row as it was at the end of day. changes: its own, the newest first."""
    held = {column.key: getattr(g, column.key) for column in g.__table__.columns}
    for change in changes:
        if change.on_date <= day:
            continue
        if change.field == "status":
            held["status"] = change.old
        elif change.field == "target_value":
            held["target_value"] = None if change.old is None else float(change.old)
        elif change.field == "target_date":
            held["target_date"] = None if change.old is None else date.fromisoformat(change.old)
        elif change.field in SIDES:
            was = change.old if change.old is None or not KINDS[g.kind].amount else float(change.old)
            held["details"] = details.dump({**details.load(held["details"]), change.field: was})
    closed = next((c.on_date for c in changes if c.field == "status" and c.on_date <= day), None)
    if closed is None and held["status"] != "open" and g.status == held["status"] and g.closed_at:
        closed = _day_of(g.closed_at, user)
    return SimpleNamespace(**held, exercise=g.exercise, closed_on=closed if held["status"] != "open" else None)


def turns(s, user, kind: str, today: date) -> list[tuple[date, bool]]:
    """(a day, whether the newest open goal of this kind went up from then on), in order. A limit goes no way (aim_of). A goal's way is
    the one it was set with (_begun), so a weigh-in past its target turns nothing."""
    rows = [g for g in s.scalars(select(Goal).where(*goals_of(user.id), Goal.kind == kind)
                                 .options(selectinload(Goal.exercise)).order_by(Goal.id)) if aim_of(g) == REACH]
    if not rows:
        return []
    loaded = load_numbers(s, user.id, today, rows) if any(_details(g).get(FIRST) for g in rows) else {}
    ways = {g.id: (_begun(g, loaded, today) if loaded else g).direction for g in rows}
    changes: dict[int, list] = {}
    for change in s.scalars(select(fitness_store.PlanChange).where(
            fitness_store.PlanChange.user_id == user.id, fitness_store.PlanChange.kind == fitness_store.kind_of(Goal),
            fitness_store.PlanChange.entry_id.in_(ways)).order_by(fitness_store.PlanChange.id.desc())):
        changes.setdefault(change.entry_id, []).append(change)
    days = {g.start_date for g in rows} | {c.on_date for some in changes.values() for c in some if c.field == "status"} | {
        _day_of(g.closed_at, user) for g in rows if g.closed_at}
    out = []
    for day in sorted(days):
        way = next((ways[g.id] for g in reversed(rows) if g.start_date <= day and ways[g.id]
                    and _open_on(g, changes.get(g.id, []), day, user)), None)
        if not out and way != "up" or out and out[-1][1] == (way == "up"):
            continue
        out.append((metrics.on_or_before(day, today), way == "up"))
    return out


def _open_on(g, changes: list, day: date, user) -> bool:
    stood = _stood(g, changes, day, user)
    return stood.status == "open" or bool(not changes and g.closed_at and day < _day_of(g.closed_at, user))


def names_on(s, user, day: date) -> dict[int, str]:
    """{exercise id: its name on day} for the person's own exercises renamed since."""
    return {kept.entry_id: json.loads(kept.before)["name"] for kept in s.scalars(
        select(Revision).where(Revision.user_id == user.id, Revision.kind == "exercise").order_by(Revision.id.desc()))
        if _day_of(kept.created_at, user) > day}


def _day_of(moment, user) -> date:
    """The person's own day of a stored time."""
    return formatting._moment(moment).astimezone(formatting._zone(user.time_zone)).date()



def how(kinds: Iterable[str] = tuple(KINDS), limits: bool = True) -> str:
    """GOALS_HOW, what a kind says of itself when there is a goal of it, and LIMITS_HOW when one has limits. Left out, all
    there is to say."""
    return " ".join([GOALS_HOW, *(row.how for kind, row in KINDS.items() if kind in kinds and row.how),
                     *([LIMITS_HOW] if limits else [])])


def get_goals(user_id: int, include_closed=False, *, today: date | None = None, session=None) -> dict:
    """Every open goal and where it stands; the closed ones too with include_closed.

    Returns {today, goals [goal numbers, by id], limits [limit_numbers, by id; there only with one],
    closed [{goal_id, label, kind, status, closed_at, target_value, target_date}] (empty unless include_closed), how, summary,
    links {goals}} or {error, message, fix}. A read: no lock, no write limit. today and session: an answer's own one
    day and one open session, when several sources make it."""
    with (db.reading() if session is None else nullcontext(session)) as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        today = today or users.today_for(user)
        units = users.units_for(user)
        wanted = truthy(include_closed)
        query = select(Goal).where(*goals_of(user.id)).order_by(Goal.id).options(selectinload(Goal.exercise))
        rows = list(s.scalars(query if wanted else query.where(Goal.status == "open")))
        open_goals = [g for g in rows if g.status == "open"]
        loaded = load_numbers(s, user.id, today, open_goals, history_of=None if session is None else lifts.once)
        numbers = rounded_numbers(goal_numbers(open_goals, loaded, today, units=units))
        limits = rounded_limits(limit_numbers(open_goals, loaded, today, units=units))
        closed = [_closed(g, units) for g in rows if g.status != "open"] if wanted else []
        return {"today": today.isoformat(), "goals": numbers, **({"limits": limits} if limits else {}), "closed": closed,
                "how": how({n["kind"] for n in (*numbers, *limits)}, bool(limits)), "summary": _summary(numbers, closed, today, limits),
                "links": {"goals": links.page("goals")}}


# ---------------------------------------------------------------- goal_charts, the Goals page's read

def goal_charts(user_id: int, units=None) -> dict:
    """Every open goal's numbers, unrounded, each with path, now_basis and line_ended: the Goals page's
    chart and plan-line statement. Web only: no MCP function returns it, and the series never reach a
    result. units: the person's, for label and plan_line, as get_goals words them; None is kg and km.

    Returns {today, goals [goal numbers + path {plan [{date, value}], actual [{date, value}], breaks [the last day before
    each break in all its points (day_rules.breaks)]},
    now_basis, line_ended], undated [the same of those with no date; there only with one], limits, amounts [targets.amounts',
    there only with one set], closed [get_goals'
    closed goals, as include_closed gives them]} or {error, message, fix}:
    the Goals page's one read (hardening D6), so the page works a lift history out once. Read through
    load_numbers and goal_numbers, as get_goals is, so the two never disagree: rounded_numbers of these
    goals, without path, now_basis and line_ended, is get_goals' goals, but for a lift goal's actual_per_week in
    lb, which is the pace before its 2 dp (goal_numbers). A read: no lock, no write limit."""
    with db.reading() as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        today = users.today_for(user)
        rows = list(s.scalars(select(Goal).where(*goals_of(user.id)).order_by(Goal.id)
                              .options(selectinload(Goal.exercise))))
        open_goals = [g for g in rows if g.status == "open"]
        loaded = load_numbers(s, user.id, today, open_goals)
        numbers, limits = (of(open_goals, loaded, today, charts=True, units=units) for of in (goal_numbers, limit_numbers))
        undated = [n for n in numbers if not n["target_date"]]
        return {"today": today.isoformat(), "goals": [n for n in numbers if n["target_date"]],
                **({"undated": undated} if undated else {}), **({"limits": limits} if limits else {}),
                **targets.amounts(s, user), "closed": [_closed(g, units) for g in rows if g.status != "open"]}
