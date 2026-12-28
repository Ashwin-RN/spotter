"""Reading progress back: one lift in full, or a short line for every lift logged.

get_progress(user_id, exercise=None)
    With an exercise: its estimated max per session, the best set, every new best with its date,
    the trend over the last 6 weeks (finish.pace), and its open goals with the pace each needs against the
    goal's own pace so far; how it has moved (moved) and the same 12 weeks' body weight and calories (same_weeks).
    Without: one line per lift the person has logged, and every open goal of every kind.
    A plain word that is not a name, such as squat (contract exercise-list.md R19), never asks: with one of its
    candidates logged, that lift in full; with two or more, the every-lift form with only those lifts and their
    goals; with none, its default, as a lift never logged.
    Every number comes from app.metrics, through lifts.history and goals.load_numbers and
    goals.goal_numbers, the same path get_goals and set_goal take. With nothing logged yet, the note
    says so.

    Results are rounded where section D of stage 6 names them, once, as the result is built: an
    estimated max at 1 dp (a best and the one it beat together, lifts.rounded_best), and the goals
    through goals.rounded_numbers. The numbers worked out from stay unrounded.

    summary (contract units.md R14): progress in a few lines, in the person's units, from the unrounded figures.
    One lift: "Bench Press: estimated max now 262.5 lb. Best set 225 lb × 5 on Sun 15 Nov. 12 sessions.", then
    " Trend +1.2 lb a week over 6 weeks." with a trend. Every lift: each lift's first sentence and its sessions,
    one line a lift. A lift never done above 0: "Pull-up: most reps 12, 8 sessions." A lift of another kind than
    standard (lifts.best_kind: help, band, hold, carry) says its record (lifts.records): "Plank: longest hold 90 s,
    3 sessions.", and in the one-lift view its best set and day. A cardio activity: its sessions, then its latest
    as cardio.summary words it. With nothing logged, the note.
    moved's words (contract plateau-read.md): the one lift, after the sentences above, per moved entry "Best
    estimated max 116.7 kg on Wed 16 Sep, 11 sessions since. Over 12 weeks: +2.5 kg (+2%).", then " Over a year: ..."
    when that end exists ("Most reps with no added weight: 6", "Longest hold with no added weight: 90 s" for the
    others, SUMMARY_BEST_WORDS), then " In the same 12 weeks: body weight -1.1 kg, 1,680 kcal a day on 70 days
    logged." when same_weeks has a figure. same_weeks is null, and so has no sentence, unless a moved entry has a
    change over 12 weeks. Every lift: a line that gives an estimated max or most reps gains ", best on {day}" from
    that measure's moved entry; a record line and a line with no figure gain nothing. No word judges the figures.

lift_chart(lift_history, goal_numbers, lift=None, *, since=None, today=None) and bodyweight_chart(weigh_ins, goals,
today, since=None)
    The data app.charts draws, from the same numbers. Each body weight point carries its smoothed
    value (metrics.ewma over every weigh-in), the line the chart draws, at 1 dp. since: draw only the
    weigh-ins, or the sessions, from that date on, by effective date; the smoothed line is unchanged.
    lift_chart's since and today are keyword-only and go together (since without today is a ValueError);
    a projection to a goal date further from today than the frame is long is left out.
bodyweight_view(user_id, today=None)
    Progress' body weight chart: the weigh-ins and the open goals by id read here, the last
    trends.WINDOW_DAYS days drawn by bodyweight_chart. The web asks this and reads nothing itself.
held_in(weigh_ins, today, since=None)
    What a chart of body weight has to draw from: how many weigh-ins, on how many days. It takes CHART_DAYS days, so this
    is also why there is no chart, which _parts.html's no_weight_chart words for every card.
bodyweight_frame(user_id, today=None, days=None)
    The same card over one time frame (contract time-frames.md): its chart, the count of weigh-ins in the
    frame and of the days they are on (held_in), and their high, latest and low by trends' one rule (each
    weigh-in as entered, in kg). days None is every weigh-in. For a person who keeps weights in lb the chart's
    smoothed values are exact (metrics.ewma's, not rounded to 1 dp), as bodyweight_view gives them. Web only.
"""

import json
from collections.abc import Collection
from contextlib import nullcontext
from datetime import date, timedelta
from typing import NamedTuple

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import selectinload

from app import day_rules, db, finish, formatting, links, metrics, rules, users
from app.fitness_store import ActivitySession as LiftSession, ActivitySet as LiftSet, FoodLog as FoodEntry, PlanGoal as Goal
from app.models import Exercise, User
from app.services import body, cardio, days, lifts, trends
from app.services.common import exercises, no_account, own
from app.services.goals import goal_numbers, load_numbers, rounded_numbers

# HOW's sentences on moved and same_weeks (contract plateau-read.md), held apart so a test reads them alone.
MOVED_HOW = ("moved gives one entry for each measure a lift has: the estimated max, the most reps at 0 kg on a "
             "bodyweight lift, and the longest hold at 0 kg. Its best is the session that first reached the highest, "
             "with the sessions and days since. now, twelve_weeks_ago and a_year_ago are each the best of the "
             f"{metrics.RECENT_BEST_DAYS} days ending then. same_weeks is body weight and calories over the same 12 "
             "weeks. Spotter gives these as facts, not a verdict: say what they mean. ")
HOW = ("estimated max = Epley, from sets of 1 to 10 reps; one point per session (the session's best). "
       f"The current estimated max is the best session in the last {metrics.RECENT_BEST_DAYS} days, or the latest "
       "session's when none is that recent; best_estimated_max_kg is the best ever. A new best "
       "beats every earlier set of that lift: a higher estimated max or a heavier weight; on a band, more reps; on "
       "an assisted lift, less help, then more reps at it. A hold's longer time counts at its weight, and a carry's "
       "heavier load at its distance. Trend = a straight line "
       f"through the last {finish.LEAST_DAYS // 7} weeks, from the sessions since the last long break, needing "
       f"{metrics.PROJECTION_MIN_POINTS} points. needed_per_week is the steady change that reaches the target by "
       "its date. actual_per_week is the goal's own pace: the same line since the goal was set, over "
       f"{finish.LEAST_DAYS // 7} to {finish.MOST_DAYS // 7} weeks, so it can differ from the trend: say the weeks "
       "with each. When the target may be reached is in projected_note: say it as written. " + MOVED_HOW +
       "Quote these numbers; do not work out your own.")
# And where the day ahead comes from, held apart for the same reason.
AHEAD_HOW = (" The trend gives no day ahead: when a lift may reach a figure comes from get_figures, with show squat to 140 kg, "
             "or from projected_note when it is a goal.")


# The most characters an answer to an assistant holds, as compact JSON. Measured on made-up records, trained 3 times a
# week for a year: one lift was 13,300, one activity 34,200, and every lift of a record of 60 lifts 36,200. All three stay
# whole. 700 sessions of one lift was 53,100, and grew without end. A page's read is always whole.
CEILING = 40_000
NOTE_ROOM = 1_000  # of them, for the note that says what was left out
# The lists of an answer that grow with the record: (part, key): (the day an item goes by, None for the goals; the end of
# the list kept where two items have one day: 1 its last, for a list that runs oldest first, and -1 its first).
GROWS = {("lift", "estimated_max_over_time"): ("date", 1), ("lift", "bests"): ("date", 1), ("lift", "goals"): (None, -1),
         ("cardio", "sessions"): ("date", -1), ("", "lifts"): ("last_trained", -1), ("", "goals"): (None, -1)}


CARDIO_HOW = ("Calorie estimates are MET x 3.5 x body weight in kg / 200 x minutes, with MET values from the "
              "2024 Adult Compendium of Physical Activities (estimate.source names the row) and body weight now. "
              "week is the minutes of the 7 days ending today against the weekly cardio target. "
              "Quote these numbers; do not work out your own.")


def _max(value: float | None) -> float | None:
    """An estimated max at 1 dp, for a result."""
    return None if value is None else formatting.rounded(value, "estimated_max")


def _one(name: str, history: dict, numbers: list[dict], today: date, exact: bool = False, units=None) -> dict:
    """One lift. numbers: goals.rounded_numbers. history's own values are never changed. exact: the estimated
    maxes, the bests and the trend unrounded, as the lb summary takes them (get_progress' exact). Each best's text is
    lifts.best_text of the unrounded best in the person's units, the words log_lifts' new best and get_log carry:
    a hold's weight and a carry's distance are in the text alone (exercise-list.md, note of 2026-11-20)."""
    pts = history["points"].get(name, [])
    trend = finish.pace(pts, today)
    goals = [g for g in numbers if g["exercise"] == name]
    most = (lambda v: v) if exact else _max  # noqa: E731
    best = dict if exact else lifts.rounded_best
    return {
        "exercise": name,
        "sessions": history["logged"].get(name, 0),
        "last_trained": history["last"][name].isoformat() if name in history["last"] else None,
        "estimated_max_over_time": [{"date": d.isoformat(), "estimated_max_kg": most(v)} for d, v in pts],
        "current_estimated_max_kg": most(metrics.recent_best(pts, today)),
        "best_set": history["best_set"].get(name),
        "bests": [{**best({k: p[k] for k in ("date", "kind", "value", "previous")}),
                   "text": lifts.best_text({k: p[k] for k in ("exercise", "kind", "value", "previous",
                                                              *lifts.BEST_PLACES) if k in p}, units)}
                  for p in history["bests"].get(name, [])],
        "trend": {"slope_per_week": trend.per_week if exact else round(trend.per_week, 2) + 0.0,
                  "points_used": trend.points} if trend else None,
        "goal": goals[0] if goals else None,
        "goals": goals,
        "moved": _moved(name, history, today, exact),
    }


# The measures of moved (contract plateau-read.md, decisions 3 and 5), in their order: (measure, history's series,
# the quantity it is rounded and shown at, its name in words).
MEASURES = (("estimated_max_kg", "points", "estimated_max", "Best estimated max"),
            ("reps", "rep_points", "reps", "Most reps"),
            ("time_s", "time_points", "seconds", "Longest hold"))
_MOVED_FIGURES = ("now", "twelve_weeks_ago", "change_12_weeks", "a_year_ago", "change_1_year")
# The one-lift summary's words before each measure's best. The reps and the hold name their basis: the summary's
# record sentence beside them can be a weighted set's ("Plank: longest hold 120 s. Best set 120 s at 10 kg ..."). A
# lift's page keeps MEASURES' words (web.MOVED_BEST_WORDS): its heading already says "with no added weight".
SUMMARY_BEST_WORDS = {"estimated_max_kg": "Best estimated max", "reps": "Most reps with no added weight:",
                      "time_s": "Longest hold with no added weight:"}


def _moved(name: str, history: dict, today: date, exact: bool = False) -> list[dict]:
    """One entry per measure the lift has a point of (metrics.how_moved), in MEASURES' order. Rounded once here: an
    estimated max and its change at 1 dp, reps and seconds whole, a percent whole. exact: unrounded."""
    out = []
    for measure, series, quantity, _ in MEASURES:
        pts = history.get(series, {}).get(name)
        if not pts:
            continue
        m = metrics.how_moved(pts, today)
        if not exact:
            figure = (lambda v: formatting.rounded(v, quantity)) if quantity == "estimated_max" else (  # noqa: E731
                lambda v: int(formatting.rounded(v, quantity)))
            m = {**m, "best": {**m["best"], "value": figure(m["best"]["value"])},
                 **{k: None if m[k] is None else figure(m[k]) for k in _MOVED_FIGURES},
                 **{k: None if m[k] is None else int(formatting.rounded(m[k], "percent"))
                    for k in ("change_12_weeks_pct", "change_1_year_pct")}}
        out.append({"measure": measure, **m})
    return out


def same_weeks(s, user_id: int, today: date, units) -> str:
    """Body weight and food over moved's 12 weeks, in the one-lift summary's sentence."""
    held, left = _same_weeks(s, user_id, today)
    return same_weeks_words(held, units, days.without(left))


def _same_weeks(s, user_id: int, today: date) -> tuple[dict, dict]:
    """The same 12 weeks as moved's change (contract plateau-read.md): {days, bodyweight_change_kg, kcal_average,
    kcal_days_logged}, and {day: why} of the days with food that the last two leave out (days.food).
    bodyweight_change_kg: the 7-day average body weight ending today less the one ending 84 days before
    (metrics.bodyweight_average, effective dates), None when either window has no weigh-in; at 2 dp here, as
    metrics._weight_change's is, so an exact half stays a half (+0.05 kg reads +0.1 kg), and get_progress rounds it to
    1 dp, as log_bodyweight's change is (the summary and exact read the 2 dp figure). kcal_average: the
    mean kcal of each day whose food counts in the 84 days ending today, whole, None with none; days summed by effective
    date, as get_trends' calories are. Two reads: the weigh-ins and the food entries from 83 days before today."""
    window = metrics.TWELVE_WEEKS_DAYS
    weighed = [(metrics.on_or_before(b.date, today), b.kg) for b in body.weigh_ins(s, user_id, today)]
    weighed = body.series(weighed, today)
    now = metrics.bodyweight_average(weighed, today)
    then = metrics.bodyweight_average(weighed, today - timedelta(days=window))
    change = None if now is None or then is None else round(now - then, 2) + 0.0
    eaten = s.scalars(select(FoodEntry).where(FoodEntry.user_id == user_id, FoodEntry.deleted_at.is_(None),
                                              FoodEntry.date >= today - timedelta(days=window - 1)))
    logged: dict = {}
    for f in eaten:
        d = metrics.on_or_before(f.date, today)
        logged[d] = logged.get(d, 0) + int(f.kcal)
    food = days.food(s, user_id, today - timedelta(days=window - 1), today, today)
    totals, left = food.split(logged)
    return {"days": window, "bodyweight_change_kg": change,
            "kcal_average": int(round(sum(totals.values()) / len(totals))) if totals else None,
            "kcal_days_logged": len(totals)}, {day: food.left[day] for day in left}


def _signed(value: float, quantity: str, units=None) -> str:
    """A change in words with its sign: '+2.5 kg', '-1.1 kg', '0 kg' when it shows as 0."""
    text = formatting.show(value, quantity, units=units)
    return text if value < 0 or formatting.is_zero(value, quantity, units=units) else "+" + text


def _change_words(change: float, pct: float | None, quantity: str, units=None) -> str:
    """'+2.5 kg (+2%)', '+2 reps (+40%)', '-30 s'."""
    text = _signed(change, quantity, units)
    if quantity == "reps":
        text += " rep" if formatting.show(abs(change), "reps") == "1" else " reps"
    return text + (f" ({_signed(pct, 'percent')})" if pct is not None else "")


class Moves(NamedTuple):
    """How one measure of a lift has moved, in words. measure: its name in moved. best: where its best stands. trend: its pace,
    "" with too little to give one. changes: over 12 weeks and over a year, each where it has both ends."""
    measure: str
    best: str
    trend: str
    changes: tuple[str, ...]


def moves(name: str, history: dict, today: date, units) -> list[Moves]:
    """Each measure of a lift (MEASURES), from the unrounded figures: "Best estimated max 116.7 kg on Wed 16 Sep, 11 sessions
    since.", "Trend +1.2 kg a week over 6 weeks." and "Over 12 weeks: +2.5 kg (+2%).". Reps and seconds the same way."""
    out = []
    for entry in _moved(name, history, today, exact=True):
        series, quantity = next((s, q) for m, s, q, _ in MEASURES if m == entry["measure"])
        best = entry["best"]
        out.append(Moves(entry["measure"], (
            f"{SUMMARY_BEST_WORDS[entry['measure']]} {formatting.show(best['value'], quantity, units=units)} on "
            f"{formatting.day(best['date'], today)}, {_sessions(best['sessions_since'])} since."),
            _trend_words(history[series][name], today, quantity, units), tuple(
                f"Over {span}: {_change_words(entry[key], entry[key + '_pct'], quantity, units)}."
                for span, key in (("12 weeks", "change_12_weeks"), ("a year", "change_1_year")) if entry[key] is not None)))
    return out


def _trend_words(points: list, today: date, quantity: str, units) -> str:
    """"Trend +1.2 kg a week over 6 weeks.", "" with too few points."""
    per_week = _slope_per_week(points, today)
    if per_week is None:
        return ""
    weight = quantity == "estimated_max"
    if not weight or units is None or units.weight != "lb":
        per_week = round(per_week, 2) + 0.0  # the result's own 2 dp figure
    unit = formatting.unit_word("weight", units) if weight else "reps" if quantity == "reps" else "s"
    return (f"Trend {formatting.show(per_week, 'weight_rate' if weight else 'rate', units=units)} {unit} a week over "
            f"{metrics.PROJECTION_DAYS // 7} weeks.")


def _moved_words(name: str, history: dict, today: date, units, same_weeks: dict | None, without: str = "") -> str:
    """The one-lift summary's sentences on moved: per measure its best and its changes (moves), then same_weeks_words."""
    text = "".join(f" {x}" for held in moves(name, history, today, units) for x in (held.best, *held.changes))
    said = same_weeks_words(same_weeks, units, without)
    return f"{text} {said}" if said else text


def same_weeks_words(same_weeks: dict | None, units, without: str = "") -> str:
    """same_weeks in one sentence, "" with no figure in it. without: what it leaves out, in words (days.without)."""
    if same_weeks is not None:
        parts = []
        if same_weeks["bodyweight_change_kg"] is not None:
            parts.append(f"body weight {_signed(same_weeks['bodyweight_change_kg'], 'bodyweight_derived', units)}")
        if same_weeks["kcal_average"] is not None:
            logged = same_weeks["kcal_days_logged"]
            parts.append(f"{formatting.show(same_weeks['kcal_average'], 'kcal')} a day on "
                         f"{formatting.show(logged, 'count')} day{'' if logged == 1 else 's'} logged"
                         + (f", without {without}" if without else ""))
        elif without:
            parts.append(f"no average of food, since that leaves out {without}")
        if parts:
            return f"In the same 12 weeks: {', '.join(parts)}."
    return ""


def _best_on(name: str, history: dict, today: date, measure: str | None) -> str:
    """', best on Wed 16 Sep' for the every-lift line, from the moved entry of the measure the line gives (its
    estimated max or its most reps); '' with no such measure or entry."""
    entry = next((m for m in _moved(name, history, today, exact=True) if m["measure"] == measure), None)
    return f", best on {formatting.day(entry['best']['date'], today)}" if entry else ""


def _sessions(n: int) -> str:
    return f"{formatting.show(n, 'count')} session{'' if n == 1 else 's'}"


def _slope_per_week(points: list, today: date) -> float | None:
    """The trend a week before its 2 dp, so a lb trend is converted once."""
    trend = finish.pace(points, today)
    return None if trend is None else trend.per_week


def _lift_words(name: str, history: dict, today: date, units, whole: bool, records: dict | None = None,
                same_weeks: dict | None = None, without: str = "") -> str:
    """One lift's sentences for the summary. whole: the one-lift view, with the best set and the trend, then how it
    has moved and the same 12 weeks (_moved_words; same_weeks unrounded, without); else its first sentence, its sessions and,
    when that sentence gives an estimated max or most reps, the day of that measure's best, on one line: "Back Squat:
    estimated max now 101.2 kg, 30 sessions, best on Mon 7 Sep.". records: lifts.records. A lift of another kind than
    standard says its record: "Plank: longest hold 90 s. Best set 90 s at 10 kg on Sun 15 Nov. 3 sessions.", or on
    one line "Plank: longest hold 90 s, 3 sessions.", with no day of a best: its record can be a weighted set's."""
    text, measure = _today_words(name, history, today, units, whole, records)
    if whole:
        return text + _moved_words(name, history, today, units, same_weeks, without)
    return text[:-1] + _best_on(name, history, today, measure) + "."


class _Done(NamedTuple):
    """What bests_history reads of a set, by the names lifts.SetRow has."""
    id: int
    weight_kg: float | None
    reps: int | None
    time_s: int | None
    distance_m: float | None
    exercise: lifts.Lift


class _Trained(NamedTuple):
    """And of a session, as lifts.SessionRow."""
    id: int
    date: date
    sets: list[_Done]


def bests_history(s, user_id: int, today: date, names: Collection[str]) -> lifts.History:
    """lifts.history of these lifts for an answer that goes by bests and by days alone: sets of one lift in one session with
    the same figures are read as one, the first of them, so 10 years are a fraction of the rows. A row holds no more than its
    figures."""
    if not names:
        return lifts._worked([], today, frozenset())
    own(s, user_id)  # the person's own lifts, as lifts.history has them
    figures = (LiftSet.weight_kg, LiftSet.reps, LiftSet.time_s, LiftSet.distance_m)
    first, of, held = func.min(LiftSet.id), {name: lifts.Lift(name) for name in names}, {}
    for session_id, on, name, *done in s.execute(
            select(LiftSession.id, LiftSession.date, Exercise.name, first, *figures)
            .join(LiftSet, and_(LiftSet.session_id == LiftSession.id, LiftSet.user_id == LiftSession.user_id))
            .join(Exercise, Exercise.id == LiftSet.exercise_id)
            .where(LiftSession.user_id == user_id, LiftSession.deleted_at.is_(None), Exercise.name.in_(sorted(names)))
            .group_by(LiftSession.id, LiftSession.date, Exercise.name, *figures).order_by(first)):
        if session_id not in held:
            held[session_id] = _Trained(session_id, on, [])
        held[session_id].sets.append(_Done(*done, of[name]))
    return lifts._worked(held.values(), today, frozenset(names))


def lift_lines(user: User, today: date, names: list[str], history: lifts.History) -> dict[str, str]:
    """{lift: the one line get_progress' summary has of it with no lift asked for}, of these, in their order."""
    records = lifts.records(history["sessions"])
    return {name: _lift_words(name, history, today, users.units_for(user), whole=False, records=records) for name in names}


def _today_words(name: str, history: dict, today: date, units, whole: bool,
                 records: dict | None) -> tuple[str, str | None]:
    """_lift_words' sentences before moved's, each ending with a full stop, and the moved measure of the figure the
    first gives: estimated_max_kg, reps, or None for a record or no figure."""
    pts = history["points"].get(name, [])
    sessions = _sessions(history["logged"].get(name, 0))
    rec = (records or {}).get(name)
    if rec is not None:
        figure = lifts.record_figure(rec["kind"], (rec["weight_kg"], rec["reps"], rec["time_s"], rec["distance_m"]),
                                     units)
        if not whole:
            return f"{name}: {figure}, {sessions}.", None
        return (f"{name}: {figure}. Best set {lifts.record_words(name, rec, units)} on "
                f"{formatting.day(rec['date'], today)}. {sessions}."), None
    now = metrics.recent_best(pts, today)
    if now is None:
        most = history["reps_only"].get(name)
        if most is not None:
            return f"{name}: most reps {formatting.show(most['reps'], 'reps')}, {sessions}.", "reps"
        return f"{name}: {sessions}.", None
    first = f"{name}: estimated max now {formatting.show(now, 'estimated_max', units=units)}"
    if not whole:
        return f"{first}, {sessions}.", "estimated_max_kg"
    text = first + "."
    best = history["best_set"].get(name)
    if best is not None:
        text += (f" Best set {formatting.show(best['weight_kg'], 'weight_kg', units=units)} \u00d7 "
                 f"{formatting.show(best['reps'], 'reps')} on {formatting.day(best['date'], today)}.")
    text += f" {sessions}."
    trend = _trend_words(pts, today, "estimated_max", units)
    return f"{text} {trend}" if trend else text, "estimated_max_kg"


def get_progress(user_id: int, exercise: str | None = None, *, exact: bool = False, for_page: bool = False,
                 today: date | None = None, session=None) -> dict:
    """One lift over time, or a summary of every lift logged.

    exact: each lift's estimated maxes, bests and trend unrounded, the figures the summary says in lb. For the
    pages of a person who keeps weights in lb, so a page never reads a step off the summary (contract units.md, the
    U2 review's note). No MCP function passes it; the summary and the goals are the same either way.

    for_page (hardening D6): a lift's result, one or every, also carries best_sets and reps_only, lifts.history's
    best_set and reps_only from the same history, so Progress and a lift's page work the history out once, and
    records (lifts.records) when a lift of another kind than standard is logged. A retired lift's name is read too
    (contract exercise-list.md R2: the pages read a retired lift's history); without for_page it is refused as any
    name not on the list, since every matcher leaves retired rows out. No MCP function passes it either.

    today and session: an answer's own one day and one open session, when several sources make it; the lift history is
    then read once for them all (lifts.once).

    With exercise: {today, lift {exercise, sessions, last_trained, estimated_max_over_time [{date,
    estimated_max_kg}], current_estimated_max_kg, best_set, bests [{date, kind, value, previous, text}], trend
    {slope_per_week, points_used} | None, goal, goals, moved, same_weeks}, how, links[, note]}.
    Without: {today, lifts [{exercise, sessions, last_trained, current_estimated_max_kg,
    best_estimated_max_kg, slope_per_week, goal_status, moved}], goals, how, links[, note]}.
    moved (contract plateau-read.md): [{measure, best {date, value, sessions_since, days_since}, now,
    twelve_weeks_ago, change_12_weeks, change_12_weeks_pct, a_year_ago, change_1_year, change_1_year_pct,
    sessions_last_12_weeks, sessions_12_weeks_before}], one entry per measure with a point (_moved). same_weeks, the
    one lift only: {days, bodyweight_change_kg, kcal_average, kcal_days_logged} (_same_weeks), null unless a moved
    entry has a change_12_weeks.
    A cardio activity: {today, cardio {exercise, sessions [{id, date, minutes, distance_km, pace, estimate,
    machine_kcal}] (newest first, in the one order), week {minutes, target_minutes}}, how, links[, note]}.
    week counts all cardio in the 7 days ending today, as the weekly cardio target does.
    Each also carries summary (see the module notes).
    An answer over CEILING characters leaves out its oldest part, and its note says what and how to get it
    (_bounded); a page's (for_page) never does.
    An exercise not on the list (lifts and cardio) gives unknown_exercise with the closest names.
    """
    with (db.new_session() if session is None else nullcontext(session)) as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        history_of = lifts.history if session is None else lifts.once
        today = today or users.today_for(user)
        units = users.units_for(user)
        only, several = None, None
        if exercise not in (None, ""):
            listed = exercises(s, None, user.id) + (_retired(s, user.id) if for_page else [])
            names = [e.name for e in listed]
            only, word, candidates = rules.find_exercise(exercise, names)
            if only is None and word is None and for_page:  # a lift the person hid keeps its page, as a retired one
                key = rules.name_key(exercise) if isinstance(exercise, str) else None
                only = next((r.name for r in rules.OWN.get().rows.values() if r.hidden and rules.name_key(r.name) == key),
                            None)
            if only is None and word is None:
                return rules.unknown_exercise(exercise, names)
            activity = next((e for e in listed if e.name == only), None)
            if activity is not None and activity.kind == "cardio":
                out = _cardio(s, user, activity, today, units)
                return out if for_page else _bounded(out)
        asked = None if exercise in (None, "") else {only} if only else set(candidates)
        history = history_of(s, user.id, today, names=asked)
        records = lifts.records(history["sessions"])
        if exercise not in (None, "") and only is None:  # a plain word: the candidates the person logged (R19)
            logged = [c for c in candidates if history["logged"].get(c)]
            if len(logged) >= 2:
                several = set(logged)
            else:
                only = logged[0] if logged else candidates[0]
        goals = list(s.scalars(select(Goal).where(Goal.user_id == user.id, Goal.status == "open")
                               .order_by(Goal.id).options(selectinload(Goal.exercise))))
        goals = goals if asked is None else [g for g in goals if g.exercise and g.exercise.name in asked]
        loaded = load_numbers(s, user.id, today, goals, lift_history=history)
        numbers = rounded_numbers(goal_numbers(goals, loaded, today, units=units))

        if only is not None:
            one = _one(only, history, numbers, today, exact, units)
            note = None if one["sessions"] else f"No sets of {only} logged yet."
            # same_weeks only beside a 12-week change, the window it shares: with no moved entry, or none with a
            # change_12_weeks (a carry, a lift first logged under 12 weeks ago), it is null and has no sentence.
            changed = any(m["change_12_weeks"] is not None for m in one["moved"])
            raw, left = _same_weeks(s, user.id, today) if changed else (None, {})  # the summary's figures
            without = days.without(left)
            one["same_weeks"] = None if raw is None else raw if exact else {
                **raw, "bodyweight_change_kg": None if raw["bodyweight_change_kg"] is None
                else formatting.rounded(raw["bodyweight_change_kg"], "bodyweight_derived")}
            out = {"today": today.isoformat(), "lift": one, "how": HOW + AHEAD_HOW + trends.food_how(left),
                   "summary": note or _lift_words(only, history, today, units, whole=True, records=records,
                                                  same_weeks=raw, without=without),
                   "links": {"progress_lift": links.lift_page(only)}}
            if not for_page:
                return _with_note(_bounded(out), note)
            return _with_note({**_for_page(out, history, records, units),
                               **({"food_without": without} if without else {})}, note)

        if several is not None:
            numbers = [g for g in numbers if g.get("exercise") in several]
        rows = []
        for name in sorted(n for n in history["logged"] if several is None or n in several):
            one = _one(name, history, numbers, today, exact, units)
            rows.append({"exercise": name, "sessions": one["sessions"], "last_trained": one["last_trained"],
                         "current_estimated_max_kg": one["current_estimated_max_kg"],
                         "best_estimated_max_kg": (one["best_set"] or {}).get("estimated_max_kg"),
                         "slope_per_week": one["trend"]["slope_per_week"] if one["trend"] else None,
                         "goal_status": one["goal"]["status"] if one["goal"] else None, "moved": one["moved"]})
        note = None if rows else "No lift sessions logged yet."
        out = {"today": today.isoformat(), "lifts": rows, "goals": numbers, "how": HOW + AHEAD_HOW,
               "summary": note or "\n".join(_lift_words(r["exercise"], history, today, units, whole=False,
                                                         records=records) for r in rows),
               "links": {"progress": links.page("progress")}}
        return _with_note(_for_page(out, history, records, units) if for_page else _bounded(out), note)


def drawn_points(s, user_id: int, today: date) -> dict[str, list[float]]:
    """{lift: its estimated max at each session, in order}, for the small line beside its name on Progress: the history
    get_progress worked out on this same session, so the line ends on the figure it stands beside."""
    return {lift: [value for _, value in held] for lift, held in lifts.once(s, user_id, today)["points"].items()}


def _retired(s, user_id: int) -> list[Exercise]:
    """The retired lifts, and the lifts this person hid of their own, for a page's read alone (get_progress'
    for_page). Never another person's."""
    return list(s.scalars(select(Exercise).where(Exercise.retired.is_(True), Exercise.kind == "lift",
                                                 or_(Exercise.user_id.is_(None), Exercise.user_id == user_id))
                          .order_by(Exercise.id)))


def _for_page(out: dict, history: dict, records: dict, units=None) -> dict:
    """The result with the page's extras (get_progress' for_page): best_sets and reps_only, and when any lift of
    another kind than standard is logged, records and best_words: {lift: each of its bests in words for a page, in
    the order of its bests}, naming where each stands (lifts.best_phrase), with a no-break space before each unit and no
    lift name: a result's best text has both the other way. One lift has breaks, when there is one: the last day before each
    in all the days it was done (day_rules.breaks), for its chart."""
    out = {**out, "best_sets": history["best_set"], "reps_only": history["reps_only"]}
    if out.get("lift"):
        broken = [day.isoformat() for day in day_rules.breaks(
            on for on, _, _ in history.sets.get(out["lift"]["exercise"], ()))]
        out["lift"] = {**out["lift"], **({"breaks": broken} if broken else {})}
    if records:
        out["records"] = records
        out["best_words"] = {lift: [lifts.best_phrase(b, units, page=True) for b in history["bests"].get(lift, [])]
                             for lift in records}
    return out


def _bounded(out: dict) -> dict:
    """An answer within CEILING. Over it, the lists that grow with the record share the room left by the rest: a short
    one stays whole and the long ones get the same share each. A list gives up its oldest days first (a lift's sessions
    and new bests, an activity's sessions), the lifts trained longest ago with their lines of the summary, and the open
    goals set last. Of two items of one day, the one nearer the end GROWS names stays. Each keeps its order and at least
    one item. note says how many were left out and what gives them. Every other figure is over the whole history either
    way."""
    if _size(out) <= CEILING:
        return out
    parts = {"lift": out.get("lift") or {}, "cardio": out.get("cardio") or {}, "": out}
    lists = sorted((at for at in GROWS if parts[at[0]].get(at[1])), key=lambda at: _size(parts[at[0]][at[1]]))
    room = CEILING - NOTE_ROOM - _size(out) + sum(_size(parts[name][key]) for name, key in lists)
    summary = out["summary"].split("\n") if "lifts" in out else []  # one line a lift, in the lifts' order
    if summary:
        room += _size(out["summary"])
    cut = {}  # (part, key): the items left out
    for n, (name, key) in enumerate(lists):
        items, (dated, end) = parts[name][key], GROWS[name, key]
        sizes = [_size(item) + 1 for item in items]
        if summary and key == "lifts":  # a lift goes with its line
            sizes = [size + len(line) + 2 for size, line in zip(sizes, summary)]
        newest = sorted(range(len(items)), key=lambda i: (dated and items[i][dated] or "", end * i), reverse=True)
        share, used, kept = room // (len(lists) - n), 0, set()
        for i in newest:
            if kept and used + sizes[i] > share:
                break
            kept.add(i)
            used += sizes[i]
        room -= used
        if len(kept) < len(items):
            parts[name][key] = [item for i, item in enumerate(items) if i in kept]
            cut[name, key] = [item for i, item in enumerate(items) if i not in kept]
            if summary and key == "lifts":
                more = len(items) - len(kept)
                out["summary"] = "\n".join([*(line for i, line in enumerate(summary) if i in kept),
                                            f"And {formatting.show(more, 'count')} more "
                                            f"lift{'' if more == 1 else 's'}, trained longer ago."])
    return _with_note(out, " ".join(_left_out(out, cut)))


def _size(value) -> int:
    """The characters of a value as compact JSON, as get_data counts its own answer's."""
    return len(json.dumps(value, separators=(",", ":"), ensure_ascii=False))


def _left_out(out: dict, cut: dict) -> list[str]:
    """What _bounded left out, a sentence or two a kind, with the call that gives it."""
    says = []

    def some(n: int, one: str, many: str | None = None) -> str:
        return f"{formatting.show(n, 'count')} {one if n == 1 else many or one + 's'}"

    def call(area: str, field: str, name: str, rows: list[dict]) -> str:
        days = sorted(row["date"] for row in rows)
        return (f"get_data gives them, with area {area}, filters {json.dumps({field: name}, ensure_ascii=False)}, "
                f"from_date {days[0]} and to_date {days[-1]}.")
    points, bests = cut.get(("lift", "estimated_max_over_time"), []), cut.get(("lift", "bests"), [])
    if points or bests:
        what = [some(len(points), "older session's estimated max", "older sessions' estimated maxes")] if points else []
        what += [some(len(bests), "older new best")] if bests else []
        says.append(f"Left out to keep this answer short: {' and '.join(what)}. "
                    + call("lift_sets", "exercise", out["lift"]["exercise"], points + bests))
    if sessions := cut.get(("cardio", "sessions")):
        says.append(f"Left out to keep this answer short: {some(len(sessions), 'older session')}. "
                    + call("cardio", "activity", out["cardio"]["exercise"], sessions))
    if rows := cut.get(("", "lifts")):
        says.append(f"Left out to keep this answer short: {some(len(rows), 'lift')}, trained longest ago. "
                    "list_exercises has their names, and get_figures with a lift's name gives one.")
    goals = cut.get(("", "goals"), []) + cut.get(("lift", "goals"), [])
    if goals:
        says.append(f"Left out to keep this answer short: {some(len(goals), 'open goal')}. get_figures, with show goals, gives them.")
    return says


def _with_note(out: dict, note: str | None) -> dict:
    """The result with this note, after the one it has: what an answer left out (_bounded) is said beside whatever else
    is."""
    if note:
        out["note"] = f"{out['note']} {note}" if out.get("note") else note
    return out


def _cardio(s, user, activity, today, units=None) -> dict:
    """One cardio activity: its sessions, newest first in the one order (cardio.sessions_of, the list
    get_cardio gives too), and this week's minutes. The summary: the sessions, then the latest's words."""
    rows = cardio.sessions_of(s, user, activity, today)
    sessions = [{k: d[k] for k in ("id", "date", "minutes", "distance_km", "pace", "estimate", "machine_kcal")}
                for d in (cardio.cardio_dict(c) for c in rows)]
    note = None if sessions else f"No {activity.name} logged yet."
    out = {"today": today.isoformat(),
           "cardio": {"exercise": activity.name, "sessions": sessions, "week": cardio.week_minutes(s, user, today)},
           "how": CARDIO_HOW,
           "summary": note or (f"{activity.name}: {_sessions(len(rows))}. "
                               f"Latest: {cardio.summary(rows[0], today, units)}"),
           "links": {"progress": links.page("progress")}}
    return _with_note(out, note)


# ---------------------------------------------------------------- chart data

def lift_chart(lift_history: dict, numbers: list[dict], lift: str | None = None, *, since: date | None = None,
               today: date | None = None) -> dict | None:
    """Data for chart_svg: estimated max over time for one lift, its goal and projection. None with no points.
    lift_history: lifts.history's points, and the breaks of each lift when they are known (get_progress' for_page): by all
    its days, never by the frame's.

    lift: shown if it has points; else the first goal lift with points; else the lift with the most points.
    since and today (a time frame, contract time-frames.md): only the sessions whose effective date
    (metrics.on_or_before against today) is on or after since are drawn, bodyweight_chart's rule, and None with
    none of them. The frame then runs from since to today, both included: a projection to a goal date further
    from today than that is left out (projected None), so the frame's sessions keep the chart's width. The goal
    line stays. Without since, every session, as before. since and today are keyword-only and go together: since
    without today raises ValueError.
    """
    if since is not None and today is None:
        raise ValueError("since needs today")
    points = lift_history["points"]
    if not points:
        return None
    choices = sorted(points, key=lambda name: (-len(points[name]), name))
    # The one kind whose target is on this line. The chart says the day it is to be reached by, so one with no date is not on it.
    numbers = [g for g in numbers if g["kind"] == "lift" and g["target_date"]]
    goal_lifts = [g["exercise"] for g in numbers if g.get("exercise")]
    if lift not in points:
        lift = next((name for name in goal_lifts if name in points), choices[0])
    goal = next((g for g in numbers if g.get("exercise") == lift), None)
    pts = points[lift]
    if since is not None:
        pts = [(d, v) for d, v in pts if metrics.on_or_before(d, today) >= since]
        if not pts:
            return None
    projected = goal["projection"]["projected"] if goal is not None and goal["projection"] else None
    if since is not None and goal is not None and goal["target_date"] is not None \
            and (date.fromisoformat(str(goal["target_date"])[:10]) - today).days > (today - since).days + 1:
        projected = None
    return {
        "lift": lift,
        "points": [{"date": d.isoformat(), "value": v} for d, v in pts],
        "latest": {"date": pts[-1][0].isoformat(), "value": pts[-1][1]},
        "breaks": lift_history.get("breaks", {}).get(lift, []),
        "goal": None if goal is None else {
            "target_kg": goal["target_value"], "target_date": goal["target_date"], "status": goal["status"],
            "projected": projected, "projected_date": goal["projected_date"], "projected_range": goal["projected_range"]},
    }


def _derived(value: float | None) -> float | None:
    """A smoothed or averaged body weight at 1 dp (D4). A weigh-in's own kg stays as entered."""
    return None if value is None else formatting.rounded(value, "bodyweight_derived")


CHART_DAYS = 2  # the days with a weigh-in that a chart of body weight takes: a line needs two points, and a day is one


def held_in(weigh_ins: list, today: date, since: date | None = None) -> dict:
    """{weigh_ins, days}: how many weigh-ins there are from since on, by effective date, and on how many days. All of them
    without since. Under CHART_DAYS days there is no chart, and these two are the reason."""
    on = [day for day in (metrics.on_or_before(b.date, today) for b in weigh_ins) if since is None or day >= since]
    return {"weigh_ins": len(on), "days": len(set(on))}


def bodyweight_chart(weigh_ins: list, goals: list[Goal], today: date, since: date | None = None,
                     exact: bool = False) -> dict | None:
    """Data for bodyweight_svg: weigh-ins with their smoothed value, and the open bodyweight goal, the first
    of goals as given (bodyweight_view gives them by id). Every weigh-in is drawn, whatever its date, in the
    one order and labelled with its real date (a day that holds entries of two dates, with the day itself); with
    since, only those whose effective date is on or after it.
    smoothed is metrics.ewma over every weigh-in, the window's or not (the line get_trends reports). None with
    fewer than CHART_DAYS days to draw: held_in says why. breaks: the last day before each break in every weigh-in
    (day_rules.breaks). A point is a day's, and one that averages several weigh-ins says how many (weigh_ins). exact: smoothed
    unrounded, as get_trends' exact gives it, for a page in lb."""
    if held_in(weigh_ins, today, since)["days"] < CHART_DAYS:
        return None
    shown = (lambda v: v) if exact else _derived  # noqa: E731
    ordered = metrics.in_order([(b.date, b.kg) for b in weigh_ins], today)
    own = {}  # each day a weigh-in counts on -> the date its entries have, when they share one
    for d, _ in ordered:
        day = metrics.on_or_before(d, today)
        own[day] = d if own.get(day, d) == d else day
    every, counts = body.series(ordered, today), body.counted(ordered, today)
    smoothed = [v for _, v in metrics.ewma(every, today)]
    drawn = [(p, sm) for p, sm in zip(every, smoothed)
             if since is None or metrics.on_or_before(p[0], today) >= since]
    goal = next((g for g in goals if g.kind == "bodyweight" and g.status == "open" and g.target_value is not None),
                None)
    return {
        "points": [{"date": own.get(d, d).isoformat(), "kg": kg, "smoothed": shown(sm),
                    **({"weigh_ins": counts[d]} if counts[d] > 1 else {})} for (d, kg), sm in drawn],
        "latest": {"date": weigh_ins[-1].date.isoformat(), "kg": weigh_ins[-1].kg},
        "breaks": [day.isoformat() for day in day_rules.breaks(own)],
        "daily": True,
        "goal": None if goal is None else {
            "target_kg": goal.target_value, "target_date": goal.target_date.isoformat() if goal.target_date else None},
    }


def bodyweight_view(user_id: int, today: date | None = None) -> dict:
    """Progress' body weight chart, read and drawn: {bodyweight: bodyweight_chart or None}. It reads the
    person's weigh-ins (body.weigh_ins, in the one order) and open goals by id, so of two open body weight
    goals the one set first is drawn, and draws the last trends.WINDOW_DAYS days, today included: the same
    points as get_trends' series. exact for a person who keeps weights in lb. No account: {bodyweight: None}.

    today: the date the page's other reads name (get_trends' today); without it, the person's own date.
    A read: no lock, no write limit."""
    with db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return {"bodyweight": None}
        today = today or users.today_for(user)
        weighed, goals, exact = _weighed(s, user, today)
        since = today - timedelta(days=trends.WINDOW_DAYS - 1)
        return {"bodyweight": bodyweight_chart(weighed, goals, today, since, exact)}


def _weighed(s, user: User, today: date) -> tuple[list, list[Goal], bool]:
    """What Progress' body weight card draws from, read one way for every frame: the person's weigh-ins in the one
    order (body.weigh_ins), their open goals by id, and whether the chart keeps its figures exact (weights in lb)."""
    exact = users.units_for(user).weight == "lb"
    weighed = body.weigh_ins(s, user.id, today)
    goals = list(s.scalars(select(Goal).where(Goal.user_id == user.id, Goal.status == "open").order_by(Goal.id)))
    return weighed, goals, exact


def bodyweight_frame(user_id: int, today: date | None = None, days: int | None = None) -> dict:
    """Progress' body weight card over one time frame (contract time-frames.md): {bodyweight: bodyweight_chart or
    None, weigh_ins and days: how many weigh-ins the frame holds and on how many days (held_in), weight:
    trends._weight's {latest, high, low} of them, or None with none}. The frame is the days ending on today, today included, by effective date
    (metrics.on_or_before), so a weigh-in dated after today counts as today's; days None is every weigh-in. The
    chart is bodyweight_chart's with the frame's first day as since, so its smoothed line is worked out over every
    weigh-in on every frame, and for trends.WINDOW_DAYS days it is bodyweight_view's. The page works out no
    figure: the card's words key on weigh_ins and days, and its High, Latest and Low are weight's.

    today: the date the page's other reads name; without it, the person's own date. No account: the chart and
    weight None, weigh_ins 0. A read: no lock, no write limit."""
    with db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return {"bodyweight": None, "weigh_ins": 0, "weight": None}
        today = today or users.today_for(user)
        weighed, goals, exact = _weighed(s, user, today)
        since = None if days is None else today - timedelta(days=days - 1)
        framed = [b for b in weighed if since is None or metrics.on_or_before(b.date, today) >= since]
        return {"bodyweight": bodyweight_chart(weighed, goals, today, since, exact), **held_in(weighed, today, since),
                "weight": trends._weight(framed)}


# ---------------------------------------------------------------- get_progress over chat: plan, recovery_gap, climbing

CLIMB_WORDS = ("climb", "climbs", "climbing")
CLIMB_DAYS = 28  # a climbing read with no from_date: the 28 days ending to_date, as get_data's default range
CLIMB_HOW = ("Each scale and grade's climbs, attempts, completions and first-try completions in the range, as logged. "
             "No grade is converted to another scale: compare within one scale. Quote these numbers.")
PLATEAU_LIMIT = "These observations do not establish a cause."


def plateau_question(exercise: str, sessions: int, gap=None, has_sleep_data: bool = False, app=None) -> str | None:
    """The one question a plateau review asks, or None: another session to compare when there are under 2, else
    about sleep when the caller named it as the gap and no sleep data is held (app: the sleep app the person named)."""
    if sessions < 2:
        return f"Do you have another {exercise} session to compare?"
    if gap == "sleep" and not has_sleep_data:
        return (f"You said you track sleep in {app}. How much did you sleep on average last week?"
                if app else "How much did you sleep on average last week?")
    return None


def guide_version() -> str | None:
    """The plateau guide's version as guide gives it, sha256:<hex> of the file the plateau review reads; None when
    it cannot be read."""
    from hashlib import sha256
    from app import context_pilot
    try:
        return "sha256:" + sha256(context_pilot.guide_bytes(context_pilot._CONTRACT)).hexdigest()
    except OSError:
        return None


def review(user_id: int, exercise: str | None = None, *, plan: bool = False, recovery_gap=None, from_date=None,
           to_date=None, scale=None) -> dict:
    """get_progress as an assistant asks it. With exercise climbing: the climbs by scale and grade over a range
    (climbing). With plan: one lift as get_progress gives it, plus review: the program's coverage of the lift over the
    same window (context_plan.compare_plan), the plateau guide's version, the one question to ask, and the limit. No
    note rides on it. Otherwise get_progress itself."""
    if isinstance(exercise, str) and " ".join(exercise.casefold().split()) in CLIMB_WORDS:
        if plan or recovery_gap is not None:
            return rules.error("invalid_field", "plan and recovery_gap go with a lift, not with climbing.",
                               "Leave them out for climbing.")
        return climbing(user_id, from_date, to_date, scale)
    if from_date is not None or to_date is not None or scale is not None:
        return rules.error("invalid_field", "from_date, to_date and scale go with exercise climbing.",
                           "Send exercise climbing with them, or leave them out.")
    if recovery_gap is not None and not plan:
        return rules.error("invalid_field", "recovery_gap goes with plan true.", "Send plan true with it.")
    if not plan:
        return get_progress(user_id, exercise)
    from app.services import context_plan, context_queries
    with db.new_session() as s:
        context_queries._snapshot(s)  # the lift and the plan's coverage read at one moment
        out = get_progress(user_id, exercise, session=s)
        if "error" in out:
            return out
        if "lift" not in out:
            return rules.error("invalid_field", "plan reviews one lift.",
                               "Send exercise with one lift, as list_exercises gives it.")
        lift = out["lift"]
        user = s.get(User, user_id)
        coverage = context_plan.compare_plan(s, user, lift["exercise"], users.today_for(user))
    out["review"] = {"plan": coverage, "guide_version": guide_version(),
                     "follow_up": plateau_question(lift["exercise"], lift["sessions"], recovery_gap),
                     "limit": PLATEAU_LIMIT}
    return out


def climbing(user_id: int, from_date=None, to_date=None, scale=None) -> dict:
    """The climbs over a range, by scale and grade (context_activity.climb_history, the climbing review's read):
    {today, climbing {start, end, scale, groups [{scale, grade, climbs, attempts, completed,
    first_attempt_completions}], comparison}, how, summary, links}. to_date defaults to today, from_date to the
    CLIMB_DAYS ending to_date; at most 366 days."""
    from app.services import context_activity, weight
    with db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        today = users.today_for(user)
    errors = []
    days = {}
    for name, sent in (("to_date", to_date), ("from_date", from_date)):
        if sent is None:
            continue
        days[name] = rules.to_date(sent)
        if days[name] is None:
            errors.append(rules.error("invalid_date", f"{name} '{rules.quote(sent)}' is not a date.",
                                      f"Give {name} as YYYY-MM-DD.", field=name))
    if scale is not None and (not isinstance(scale, str) or not scale.strip() or len(scale) > 32):
        errors.append(rules.error("invalid_field", "scale is a grading scale's name, up to 32 characters.",
                                  "Send one scale, such as V, or leave it out.", field="scale"))
    if errors:
        return rules.combine(errors)
    end = days.get("to_date") or today
    start = days.get("from_date") or end - timedelta(days=CLIMB_DAYS - 1)
    if not 0 <= (end - start).days < 366:
        return rules.error("invalid_field", "A climbing read covers 1 to 366 days, from_date first.",
                           "Send a from_date on or before to_date, at most 365 days before it.")
    try:
        found = context_activity.climb_history(user_id, start=start, end=end, scale=scale)
    except ValueError:  # more climbs in the range than one read holds (context_activity._MAX_ROWS)
        return rules.error("invalid_field", "That range holds more climbs than one read gives.",
                           "Send a shorter range, from_date to to_date.")
    if found.get("status") == "not_allowed":
        return weight._refused()
    groups = found["groups"]
    climbs = sum(g["climbs"] for g in groups)
    summary = (f"No climbs logged from {start.isoformat()} to {end.isoformat()}." if not climbs else
               f"{formatting.show(climbs, 'count')} climb{'s' if climbs != 1 else ''} from {start.isoformat()} to "
               f"{end.isoformat()}, in {len(groups)} grade{'s' if len(groups) != 1 else ''}: "
               + ", ".join(f"{g['scale']} {g['grade']} {g['completed']} of {g['climbs']} completed" for g in groups)
               + ".")
    return {"today": today.isoformat(), "climbing": found, "how": CLIMB_HOW, "summary": summary,
            "links": {"progress": links.page("progress")}}
