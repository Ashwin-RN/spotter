"""One parent: get_figures gives everything get_trends, get_progress and get_goals give, field by field. One person with
something in every feature, all arguments of the three used. Each field of an answer is met by a sentence worked out from its
own value and row (SAID), or stands in LEFT with the reason it is left out. Made-up records, a set clock, no network."""
import json
import re
from datetime import date, datetime, timedelta, timezone

import pytest

from app import agent_text, db, formatting, mcp_server, pieces, services, wants
from app.services import goals, memory, page_reads, progress, review
from tests.test_pieces_areas import ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, choose, ok, person, save  # noqa: F401 - fixtures
from tests.test_review import keep

NOTE, AIM = "Left shoulder pain when pressing overhead.", "Aim: a 120 kg bench by the summer."


@pytest.fixture
def full(diary, monkeypatch):
    """Lifts over more than a year, a lift in reps and a hold, a running program, goals of 5 kinds open, hit and dropped, a
    target of each kind, cardio, climbs on 2 scales, food, weigh-ins, sleep and saved notes."""
    uid = diary.uid

    def at(day):
        monkeypatch.setattr("app.users.today_for", lambda user, *a: day)
        now = datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc)
        monkeypatch.setattr(db, "utcnow", lambda: now)
    for n in range(420, 0, -7):
        done = (420 - n) // 7
        diary.lift(ago(n), ("Bench Press", 60 + done / 2, 5), ("Pull-Up", 0, 4 + done // 10), ("Plank", 0, None, 60 + done, None))
        diary.lift(ago(n - 3), ("Back Squat", 80 + min(done, 48), 5), ("Bench Press", 55, 8))
        diary.weigh(ago(n), 84 - done / 20)
        diary.cardio(ago(n - 1), "Outdoor Run", 32 - done / 20, 5)
    for n in range(27, 0, -1):
        diary.eat(ago(n), 2000 + 10 * (n % 7), protein=120)
        diary.weigh(ago(n), 81 - (27 - n) / 100)
    for n in range(60, 0, -6):
        diary.climb(ago(n), "V4", attempts=2)
        diary.climb(ago(n), "6b", scale="font", completed=n % 12 == 0)
        diary.measure(ago(n), "waist", 88 - (60 - n) / 30)
    diary.save()
    ok(services.update_settings(uid, {"calorie_target_kcal": 2100, "protein_target_g": 130, "target_sessions_per_week": 4,
                                      "target_cardio_minutes_per_week": 120}, "web"))
    at(ago(40))
    ok(services.save_routine(uid, {"name": "Push", "lifts": [{"exercise": "Bench Press", "sets": 1, "reps": 5, "weight_kg": 80}]}, "web"))
    ok(services.save_program(uid, {"name": "Strength", "start_on": ago(40).isoformat(), "blocks": [
        {"weeks": 12, "days": [{"weekday": "tuesday", "routine": "Push"}]}]}, "web"))
    held = {}
    for name, sent in {
            "bench": {"kind": "lift", "exercise": "Bench Press", "target_value": 120},
            "weight": {"kind": "bodyweight", "target_value": 78}, "waist": {"kind": "measurement", "measurement_kind": "waist", "target_value": 82},
            "run": {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5, "target_value": 25},
            "squat": {"kind": "lift", "exercise": "Back Squat", "target_value": 150}, "reps": {"kind": "reps", "exercise": "Pull-Up", "target_value": 15}}.items():
        held[name] = ok(goals.set_goal(uid, {**sent, "target_date": (DAY + timedelta(days=70)).isoformat()}, "web"))["id"]
    at(DAY)
    ok(goals.set_goal(uid, {"kind": "lift", "exercise": "Back Squat", "aim": "hold", "low": 120}, "web"))
    ok(goals.set_goal(uid, {"kind": "climb", "grade": "V6", "scale": "V", "target_date": (DAY + timedelta(days=70)).isoformat()}, "web"))
    ok(goals.set_goal(uid, {"goal_id": held["squat"], "status": "dropped"}, "web"))
    ok(goals.set_goal(uid, {"goal_id": held["waist"], "status": "hit"}, "web"))
    ok(goals.set_goal(uid, {"goal_id": held["bench"], "target_value": 125}, "web"))  # so its revision is no other's
    ok(services.log_food(uid, {"date": ago(1).isoformat(), "entries": [
        {"description": "Thali", "kcal": 500, "estimated": True, "meal": "dinner", "portion": "one plate"}]}, "claude"))
    ok(services.log_food(uid, {"entries": [{"description": "Dal", "kcal": 900, "meal": "lunch"}]}, "claude"))
    ok(services.log_cardio(uid, {"exercise": "Rowing Machine", "minutes": 20, "distance_km": 4, "machine_kcal": 210, "date": ago(1).isoformat()}, "claude"))
    choose(uid, True, True)
    ok(save(uid, NOTE, body_region="shoulders"))
    ok(save(uid, AIM, kind="intention", subject="aims"))
    return uid

# ================================================================ what get_figures says

class Said:
    """What get_figures says to one person. text(show, ...): its sentences, one a line, each asked once."""

    def __init__(self, uid):
        self.uid, self._held, self.shows = uid, {}, set()

    def text(self, show, **when) -> str:
        key = (show, *sorted(when.items()))
        if key not in self._held:
            out = ok(mcp_server.figures_work([show], when.get("over"), self.uid, from_date=when.get("first"), to_date=when.get("last")))
            assert "Not read" not in out.get("note", ""), (show, out["note"])
            self._held[key] = "\n".join(s for r in out["results"] for s in r["says"])
        return self._held[key]

    def line(self, show, starts, **when) -> str:
        """The sentences that begin with this, such as a lift's own among every lift."""
        return "\n".join(line for line in self.text(show, **when).split("\n") if line.startswith(starts))

    def goal(self, g) -> str:
        """What is said of one goal among them all: from its name to the one after it."""
        whole = self.text("goals")
        at = whole.index(f"{g['label']}{':' if 'line' in g else ' by '}")
        return whole[at:whole.index(".", whole.index("revision ", at)) + 1]


def on(day, spelled=True) -> str:
    """A day as it stands in a sentence: with its weekday, or without."""
    text = formatting.day(day, DAY)
    return text if spelled else text.split(" ", 1)[1]


def figure(g, value) -> str:
    return goals.figure(value, goals.goal_quantity(g["kind"], g["unit"]))


UNITS = {measure: quantity for measure, _, quantity, _ in progress.MEASURES}


def shown(measure, value) -> str:
    """A figure of a lift, or by how much it changed, with its unit."""
    text = formatting.show(value, UNITS[measure])
    return f"{text} {formatting.counted(text, 'reps')}" if measure == "reps" else text


# ================================================================ field by field: (path, what says it)
# Each takes (said, value, row), row being the object that holds the field, and what is above it in order; it gives the text
# that has to be there and where. A field in neither of the 2 lists fails the test.

GOAL = {
    "goal_id": lambda a, v, g: (f"goal_id {v},", a.goal(g)),
    "revision": lambda a, v, g: (f"revision {v}.", a.goal(g)),
    "label": lambda a, v, g: (f"{v} by ", a.goal(g)),
    "exercise": lambda a, v, g: (v, a.goal(g).split(" by ")[0]),
    "distance_km": lambda a, v, g: (f"{formatting.show(v, 'km')} in", a.goal(g).split(" by ")[0]),
    "target_value": lambda a, v, g: (g.get("grade") or (goals.figure(v, "goal_time") if g["unit"] == "min" else formatting.show(
        v, "weight_target")), a.goal(g).split(" by ")[0]),
    "grade": lambda a, v, g: (v, a.goal(g).split(" by ")[0]),
    "latest_grade": lambda a, v, g: (f"{v} now, the hardest done", a.goal(g)),
    "target_date": lambda a, v, g: (f" by {on(v)}.", a.goal(g)),
    "start_value": lambda a, v, g: ("It started on " if "grade" in g else f"It started at {figure(g, v)} on ", a.goal(g)),
    "start_date": lambda a, v, g: (f" on {on(v)}.", a.goal(g).partition("It started")[2]),
    "latest": lambda a, v, g: (f"{g['latest_grade']} now" if "grade" in g else f"from {figure(g, v)} now.", a.goal(g)),
    "status": lambda a, v, g: (f"Where it stands: {v},", a.goal(g)),
    "needed_per_week": lambda a, v, g: (f", {goals.rate_a_week(g, v)} needed,", a.goal(g)),
    "actual_per_week": lambda a, v, g: (f", {goals.rate_a_week(g, v)} so far,", a.goal(g)),
    "projected_note": lambda a, v, g: (v, a.goal(g)),
    "projected_range.from": lambda a, v, g: (on(v), a.goal(g)),
    "should_be_today": lambda a, v, g: (f"against {figure(g, v)} on the plan line today", a.goal(g)),
    "days_ahead": lambda a, v, g: (f"{abs(v)} days {'behind' if v < 0 else 'ahead of'} the plan line", a.goal(g)),
    "vs_plan": lambda a, v, g: (v, a.goal(g)),
    "plan_line": lambda a, v, g: (v, a.goal(g)),
}
SAID = {
    "bodyweight.now": lambda a, v, *_: (f"Body weight {formatting.show(v, 'weigh_in')} now", a.text("trends")),
    "bodyweight.smoothed": lambda a, v, *_: (f"smoothed {formatting.show(v, 'weigh_in')}", a.text("trends")),
    "bodyweight.rate_per_week": lambda a, v, *_: (f"{formatting.show(v, 'weight_rate')} kg a week", a.text("trends")),
    "bodyweight.rate_window.from": lambda a, v, w, *_: (
        f"rate is from {formatting.days(date.fromisoformat(v), date.fromisoformat(w['to']), DAY)}", a.text("trends")),
    "bodyweight.rate_window.to": lambda a, v, *_: (f"to {on(v, False)}, with", a.text("trends")),
    "bodyweight.weigh_ins_28d": lambda a, v, *_: (f"with {v} weigh-ins in the last 28 days", a.text("trends")),
    "bodyweight.series[].kg": lambda a, v, row, *_: (f"{v:.2f}", day_mean(a, row["date"])),
    "calories.avg_7d": lambda a, v, *_: (f"Calories {v:,} a day over ", a.text("trends")),
    "calories.days_logged_7d": lambda a, v, *_: (f"over {v} logged days of the last 7", a.text("trends")),
    "calories.avg_28d": lambda a, v, *_: (f", {v:,} over ", a.text("trends")),
    "calories.days_logged_28d": lambda a, v, *_: (f"over {v} of the last 28", a.text("trends")),
    "calories.estimated_share_pct_28d": lambda a, v, *_: (f"{v}% is estimates", a.text("trends")),
    "calories.target_kcal": lambda a, v, *_: (f"Calorie target: {v:,} kcal or less a day.", a.text("trends")),
    "sessions.this_week": lambda a, v, *_: (f"{v} lift session in the last 7 days", a.text("trends")),
    "sessions.target_per_week": lambda a, v, *_: (f"lift session in the last 7 days, target {v}.", a.text("trends")),
    "sessions.per_week_4w": lambda a, v, *_: (f"{v} workouts a week", a.text("workouts", over="4w")),
    "cardio.minutes_this_week": lambda a, v, *_: (f"{round(v)} cardio minutes in the last 7 days", a.text("trends")),
    "cardio.target_minutes": lambda a, v, *_: (f"cardio minutes in the last 7 days, target {v}.", a.text("trends")),
    "cardio.minutes_per_week_4w": lambda a, v, *_: (f"{v:g} min a week", a.text("cardio", over="4w")),
    "maintenance.kcal": lambda a, v, *_: (f"about {formatting.show(v, 'maintenance')} a day", a.text("maintenance")),
    "maintenance.intake_avg_kcal": lambda a, v, *_: (f"{v:,} kcal eaten a day", a.text("maintenance")),
    "maintenance.weight_change_kg": lambda a, v, *_: (f"change over them, {formatting.show(v, 'weight_change')}", a.text("maintenance")),
    "maintenance.days_logged": lambda a, v, *_: (f"on {v} days of the", a.text("maintenance")),
    "maintenance.window_days": lambda a, v, *_: (f"days of the {v} from", a.text("maintenance")),
    "maintenance.from": lambda a, v, m, *_: (
        f"from {formatting.days(date.fromisoformat(v), date.fromisoformat(m['to']), DAY)}", a.text("maintenance")),
    "maintenance.to": lambda a, v, *_: (f"to {on(v, False)}, and", a.text("maintenance")),

    "maintenance.left_out[].why": lambda a, v, *_: (f"Left out: today, {v}.", a.text("maintenance")),

    "limits[].goal_id": lambda a, v, g, *_: (f"goal_id {v},", a.goal(g)),
    "limits[].revision": lambda a, v, g, *_: (f"revision {v}.", a.goal(g)),
    "limits[].label": lambda a, v, g, *_: (v, a.goal(g)),
    "limits[].exercise": lambda a, v, g, *_: (v, a.goal(g)),
    "limits[].low": lambda a, v, g, *_: (f"under {formatting.show(v, 'weight_target')} kg", a.goal(g)),
    "limits[].latest": lambda a, v, g, *_: (f"now {figure(g, v)},", a.goal(g)),
    "limits[].line": lambda a, v, g, *_: (v, a.goal(g)),
    "limits[].start_date": lambda a, v, g, *_: (f"It started on {on(v)}.", a.goal(g)),

    "closed[].goal_id": lambda a, v, g, *_: (f"goal_id {v},", a.line("closed goals", g["label"])),
    "closed[].revision": lambda a, v, g, *_: (f"revision {v}.", a.line("closed goals", g["label"])),
    "closed[].label": lambda a, v, *_: (f"{v} by ", a.text("goals hit or dropped")),
    "closed[].status": lambda a, v, g, *_: (f": {v} on ", a.line("closed goals", g["label"])),
    "closed[].closed_at": lambda a, v, g, *_: (f" on {on(v[:10])}.", a.line("closed goals", g["label"])),
    "closed[].target_value": lambda a, v, g, *_: (f" {v:g} ", a.line("closed goals", g["label"])),
    "closed[].target_date": lambda a, v, g, *_: (f" by {on(v)}: ", a.line("closed goals", g["label"])),

    "lifts[].exercise": lambda a, v, *_: (f"{v}: ", a.line("progress", v)),
    "lifts[].sessions": lambda a, v, x, *_: (f", {v} sessions in all there is.", a.line(x["exercise"], x["exercise"], over="all")),
    "lifts[].last_trained": lambda a, v, x, *_: (f"{x['exercise']}: {(DAY - date.fromisoformat(v)).days} days, last on {on(v, False)}",
                                                a.text("days since each lift")),
    "lifts[].current_estimated_max_kg": lambda a, v, x, *_: (f"to {formatting.show(v, 'estimated_max')}", a.line("progress", x["exercise"])),
    "lifts[].best_estimated_max_kg": lambda a, v, x, *_: (f"Best estimated max {formatting.show(v, 'estimated_max')} on",
                                                         a.line("personal bests", x["exercise"])),
    "lifts[].slope_per_week": lambda a, v, x, *_: (f"Trend {formatting.show(v, 'weight_rate')} kg a week.", a.line("progress", x["exercise"])),
    "lifts[].goal_status": lambda a, v, x, *_: (f"Goal: {v}.", a.line("progress", x["exercise"])),

    "lift.exercise": lambda a, v, *_: (f"{v}: ", a.text(v)),
    "lift.sessions": lambda a, v, x, *_: (f", {v} sessions in all there is.", a.text(x["exercise"], over="all")),
    "lift.last_trained": lambda a, v, x, *_: (f"{on(v)}: ", a.text(x["exercise"])),
    "lift.estimated_max_over_time[].estimated_max_kg": lambda a, v, p, x, *_: (
        f"{on(p['date'], False)} {formatting.show(v, 'estimated_max')}", points(a, x["exercise"], p["date"])),
    "lift.current_estimated_max_kg": lambda a, v, x, *_: (f"to {formatting.show(v, 'estimated_max')}", a.line(x["exercise"], x["exercise"])),
    "lift.best_set.weight_kg": lambda a, v, _, x, *__: (f"reps at {v:g} kg on", a.line(x["exercise"], "Best set ever: ")),
    "lift.best_set.reps": lambda a, v, _, x, *__: (f"Best set ever: {v} reps at", a.text(x["exercise"])),
    "lift.best_set.date": lambda a, v, _, x, *__: (f"on {on(v, False)}.", a.line(x["exercise"], "Best set ever: ")),
    "lift.best_set.estimated_max_kg": lambda a, v, _, x, *__: (f"Best estimated max {formatting.show(v, 'estimated_max')} on",
                                                              a.text(f"best {x['exercise']}")),
    "lift.bests[].text": lambda a, v, b, x, *_: (v.removeprefix(f"{x['exercise']} "), a.line(f"{x['exercise']} records", f"{on(b['date'])}: ")),
    "lift.trend.slope_per_week": lambda a, v, _, x, *__: (f"Trend {formatting.show(v, 'weight_rate')} kg a week over 6 weeks.", a.text(x["exercise"])),
    "lift.same_weeks.bodyweight_change_kg": lambda a, v, _, x, *__: (f"body weight {formatting.show(v, 'weight_change')}", again(a, x)),
    "lift.same_weeks.kcal_average": lambda a, v, _, x, *__: (f"{v:,} kcal a day on", again(a, x)),
    "lift.same_weeks.kcal_days_logged": lambda a, v, _, x, *__: (f"kcal a day on {v} days logged", again(a, x)),
    "lift.same_weeks.days": lambda a, v, _, x, *__: (f"In the same {v // 7} weeks: ", again(a, x)),
    "review.plan.planned": lambda a, v, *_: (f"The program planned it on {v} days", a.text("bench plateau")),
    "review.plan.days_with_lift": lambda a, v, *_: (f"logged on {v} of them.", a.text("bench plateau")),
    "review.plan.start": lambda a, v, p, *_: (
        f"days, {formatting.days(date.fromisoformat(v), date.fromisoformat(p['end']), DAY)}, and", a.text("bench plateau")),
    "review.plan.end": lambda a, v, *_: (f"to {on(v, False)}, and", a.text("bench plateau")),
    "review.plan.basis": lambda a, v, *_: (v, a.text("bench plateau")),
    "review.follow_up": lambda a, v, *_: (f"Ask first: {v}", a.text("bench plateau")),
    "review.limit": lambda a, v, *_: (v, a.text("bench plateau")),

    "cardio.exercise": lambda a, v, *_: (f"{v}: ", a.text(v)),
    "cardio.sessions[].minutes": lambda a, v, c, x, *_: (f" {formatting.show(v, 'session_time')}, ", entry(a, c, x)),
    "cardio.sessions[].distance_km": lambda a, v, c, x, *_: (f", {formatting.show(v, 'km')}, pace", entry(a, c, x)),
    "cardio.sessions[].pace.min_per_km": lambda a, v, _, c, x, *__: (f"pace {v} per km", entry(a, c, x)),
    "cardio.sessions[].estimate.kcal": lambda a, v, _, c, x, *__: (f"about {v} kcal estimated", entry(a, c, x)),
    "cardio.sessions[].machine_kcal": lambda a, v, c, x, *_: (f"the machine said {v} kcal", entry(a, c, x)),
    "cardio.week.minutes": lambda a, v, *_: (f"{round(v)} cardio minutes in the last 7 days", a.text("trends")),
    "cardio.week.target_minutes": lambda a, v, *_: (f"cardio minutes in the last 7 days, target {v}.", a.text("trends")),

    "climbing.start": lambda a, v, *_: (on(v, False), climbs(a)),
    "climbing.end": lambda a, v, *_: (f"to {on(v, False)}", climbs(a)),
    "climbing.scale": lambda a, v, *_: (f"Climbs on the {v} scale: ", a.text("V climbs")),
    "climbing.groups[].scale": lambda a, v, *_: (f"Climbs on the {v} scale: ", a.text("climbs in V")),
    "climbing.groups[].grade": lambda a, v, *_: (f"{v}: ", climbs(a)),
    "climbing.groups[].climbs": lambda a, v, g, *_: (f"{g['grade']}: {g['completed']} of {v} done", climbs(a)),
    "climbing.groups[].completed": lambda a, v, g, *_: (f"{g['grade']}: {v} of ", climbs(a)),
    "climbing.groups[].attempts": lambda a, v, *_: (f"{v} in all", climbs(a)),
    "climbing.groups[].first_attempt_completions": lambda a, v, *_: (f", {v} at the first try", climbs(a)),
}
for where in ("lifts[].", "lift."):  # how a lift moved, the same of each and of one
    def of(says, name="progress"):
        return lambda a, v, m, x, *_: (says(v, m), a.line(name, x["exercise"]))
    SAID |= {f"{where}moved[].{field}": says for field, says in {
        "now": of(lambda v, m: f"to {shown(m['measure'], v)}"),
        "twelve_weeks_ago": of(lambda v, m: f": estimated max {formatting.show(v, 'estimated_max').split()[0]} to " if m["measure"] ==
                               "estimated_max_kg" else f": {shown(m['measure'], v).split()[0]} to "),
        "change_12_weeks": of(lambda v, m: f"Over 12 weeks: +{shown(m['measure'], v)} (+{m['change_12_weeks_pct']}%)."),
        "change_12_weeks_pct": of(lambda v, m: f"Over 12 weeks: +{shown(m['measure'], m['change_12_weeks'])} (+{v}%)."),
        "change_1_year": of(lambda v, m: f"Over a year: +{shown(m['measure'], v)} (+{m['change_1_year_pct']}%)."),
        "change_1_year_pct": of(lambda v, m: f"Over a year: +{shown(m['measure'], m['change_1_year'])} (+{v}%)."),
        "best.value": lambda a, v, b, m, x, *_: (f"{formatting.show(v, UNITS[m['measure']])} on {on(b['date'])}, ", a.line("best", x["exercise"])),
        "best.sessions_since": lambda a, v, b, m, x, *_: (f"on {on(b['date'])}, {v} session", a.line("best", x["exercise"])),
        "sessions_last_12_weeks": of(lambda v, m: f", {v} sessions in these 12 weeks."),
        "sessions_12_weeks_before": lambda a, v, m, x, *_: (f"of the last 12 weeks, and on {v} of the 12 before.",
                                                            a.text(f"{x['exercise']} plateau"))}.items()}
GOALS_AT = ("goals[].", "lift.goal.", "lift.goals[].")
SAID |= {f"{at}{field}": (lambda says: lambda a, v, *rows: says(a, v, next(r for r in rows if "goal_id" in r)))(says)
         for at in GOALS_AT for field, says in GOAL.items()}


def points(a, exercise, day) -> str:
    """The line of 11 weeks with a day in them, each day its own."""
    last = min(date.fromisoformat(day) + timedelta(days=7), DAY)
    return a.text(exercise, first=(last - timedelta(days=77)).isoformat(), last=last.isoformat())


def day_mean(a, day) -> str:
    """The mean of a day's weigh-ins, from each as it is said."""
    said = [float(x) for x in re.findall(r"Weight: ([\d.]+) kg\.", a.text(f"weight {day}"))]
    return f"{sum(said) / len(said) + 1e-9:.2f}"


def again(a, x) -> str:
    return a.text(f"{x['exercise']} plateau")


def entry(a, c, x) -> str:
    return a.text(f"{x['exercise']} {c['date']}")


def climbs(a) -> str:
    return a.text("climbs by grade in V", first=ago(90).isoformat(), last=DAY.isoformat())


# ---------------------------------------------------------------- what is left out on purpose, with the reason

SAME = "the same figure stands beside it, under the field it is a copy of"
WORDS = "a name for a program to sort by: the goal's own words say it, 'Outdoor Run 5 km in 25:00'"
STRAIGHT = ("where a straight line would end on the goal's date: get_figures gives the days it may be reached between, or why none "
            "can be given, and never a figure from the rate")
WORKING = "how a figure is worked out: guide, topic workings"
DAY_OF = "the day of the figure beside it, which is looked for by it"
LEFT = {
    "how": WORKING, "today": "the last day of the period, under to", "summary": "made of the figures here",
    "bodyweight.rate_window.days": "the days between the two that are said", "bodyweight.series[].date": DAY_OF,
    "bodyweight.series[].smoothed": "the line get_figures gives is the 7-day average; the smoothed figure now is said",
    "maintenance_note": "why there is no figure: said in its place when there is none (test_no_maintenance_figure_says_why)",
    "lifts[].moved[].measure": "the unit of the figures says it", "lift.moved[].measure": "the unit of the figures says it",
    "lifts[].moved[].best.date": DAY_OF, "lift.moved[].best.date": DAY_OF,
    "lifts[].moved[].best.days_since": "the day itself is said, and the sessions since", "lift.moved[].best.days_since":
        "the day itself is said, and the sessions since",
    "lifts[].moved[].a_year_ago": "now and the change over a year give it", "lift.moved[].a_year_ago": "now and the change over a year give it",
    "lift.estimated_max_over_time[].date": DAY_OF, "lift.trend.points_used": "how many entries a pace rests on: guide, topic workings",
    "lift.bests[].date": DAY_OF, "lift.bests[].kind": "in its text", "lift.bests[].value": "in its text", "lift.bests[].previous": "in its text",
    "closed[].kind": WORDS, "limits[].kind": WORDS, "limits[].unit": WORDS, "limits[].aim": WORDS, "limits[].kept": "in its line",
    "maintenance.left_out[].days[]": DAY_OF, "review.guide_version": "a fingerprint of the plateau guide's file, for a program",
    "cardio.sessions[].id": "to change an entry, get_log gives its id with its revision", "cardio.sessions[].date": DAY_OF,
    "cardio.sessions[].estimate.met": WORKING, "cardio.sessions[].estimate.source": WORKING, "cardio.sessions[].estimate.weight_kg": WORKING,
    "climbing.comparison": WORKING, "cardio.sessions[].pace.speed_kmh": "the pace is said, and get_data has the speed of an entry",
    **{f"{at}{field}": why for at in GOALS_AT for field, why in {
        "kind": WORDS, "unit": WORDS, "scale": WORDS, "measurement_kind": WORDS, "direction": WORDS, "ahead_by": "in plan_line, which is said",
        "note": "a copy of projected_note", "projected_date": "the middle of projected_range, whose ends are said",
        "projected_range.days_of_history": "in projected_note, where the pace is over more than 6 weeks",
        "projected_range.to": "in projected_note, which is said",
        "at_weight_kg": "in the goal's label, where it has one",
        "projection.projected": STRAIGHT, "projection.points_used": WORKING, "projection.projected_date": SAME, "projection.status": SAME,
        "projection.latest": SAME, "projection.slope_per_week": SAME, "projection.needed_per_week": SAME,
        }.items()},
}
SAID |= {f"{at}projection.weeks_left": lambda a, v, *rows: (
    f", {formatting.show(v, 'count_avg')} weeks left.", a.goal(next(r for r in rows if "goal_id" in r))) for at in GOALS_AT}


def leaves(x, path="", above=()):
    """Each field with a value: (its path, the value, the objects that hold it, the nearest first)."""
    if isinstance(x, dict):
        for name, value in x.items():
            yield from leaves(value, f"{path}.{name}" if path else name, (x, *above))
    elif isinstance(x, list):
        for value in x:
            yield from leaves(value, f"{path}[]", above)
    elif x is not None:
        yield path, x, above


def older(uid) -> dict[str, dict]:
    """Every answer of the three, all their arguments used."""
    of = lambda exercise=None, **more: review.told(uid, progress.review(uid, exercise, **more))  # noqa: E731 - as get_progress has it
    return {"get_trends": review.get_trends(uid), "get_goals": review.told(uid, goals.get_goals(uid, include_closed=True)),
            "every lift": of(), "a lift": of("Bench Press", plan=True, recovery_gap="sleep"), "a lift in reps": of("Pull-Up", plan=True),
            "a hold": of("Plank"), "a cardio activity": of("Outdoor Run"), "one with a machine": of("Rowing Machine"),
            "climbs": of("climbing", scale="V", from_date=ago(90).isoformat(), to_date=DAY.isoformat())}


def test_get_figures_says_every_field_of_the_three(full):
    a, missing, used = Said(full), [], set()
    for name, answer in older(full).items():
        for path, value, above in leaves(ok(answer)):
            if path.startswith("links.") or path in LEFT:
                continue
            used.add(path)
            if path not in SAID:
                missing.append(f"{name}: {path} = {value!r} is in neither list")
                continue
            wanted, text = SAID[path](a, value, *above)
            if wanted not in text:
                missing.append(f"{name}: {path} = {value!r}: {wanted!r} is not in {text[:300]!r}")
    assert not missing, f"{len(missing)}:\n" + "\n".join(dict.fromkeys(missing))
    assert not SAID.keys() - used - {f"{at}{x}" for at in ("lift.goal.", "lift.goals[].") for x in GOAL}, "never looked at"
    assert not SAID.keys() & LEFT.keys()


# ================================================================ the words that reach it, and what they never say

THE_THREE = re.compile(r"get_trends|get_progress|get_goals")
# Every way of asking that was sent away, or that the three answered, as a person says it.
ASKED = {
    "maintenance": "food~maintenance", "tdee": "food~maintenance", "bmr": "food~maintenance", "maintenance calories": "food~maintenance",
    "streak": "workouts~weeks-kept", "weeks in a row": "workouts~weeks-kept", "consistency": "workouts~weeks-kept",
    "how am i doing": "trends", "overview": "trends", "recap": "trends", "on track": "trends", "everything": "trends",
    "plateau": "progress~level", "stalled": "progress~level", "stuck": "progress~level", "which lifts have stalled": "progress~level",
    "bench plateau": "lift:bench-press~level", "is my bench stuck": "lift:bench-press~level", "bench stall": "lift:bench-press~level",
    "personal best": "progress~best-list", "records": "progress~best-list", "pr": "progress~best-list", "best": "progress~best-list",
    "bench pr": "lift:bench-press~best-list", "bench personal best": "lift:bench-press~best-list", "best bench": "lift:bench-press~best-list",
    "pull-up records": "lift:pull-up~best-list", "closed goals": "goals", "goals hit": "goals", "dropped goals": "goals",
    "V climbs": "climbs", "climbs in V": "climbs", "climbs by grade in V": "climbs~grade"}


def answers(uid, show, **more) -> dict:
    return mcp_server.figures_work([show], more.pop("over", None), uid, **more)


def test_the_words_a_person_uses_reach_it(full):
    read = {show: [r["show"] for r in ok(answers(full, show))["results"]] for show in ASKED}
    assert read == {show: [name] for show, name in ASKED.items()}


def words_of(out: dict) -> str:
    return json.dumps({k: v for k, v in out.items() if k != "links"}, ensure_ascii=False)


def test_nothing_get_figures_says_sends_anyone_to_the_three(full):
    """Its description, its inputs, every line it turns a name away with, and its answers: of all of the above, of each thing
    and each answer it has, for a person with a full record, and for one with none."""
    texts = {"description": agent_text.FIGURES_DESCRIPTION, "show": agent_text.SHOW_WORDS, "over": agent_text.OVER_WORDS,
             "from": agent_text.FIGURES_FROM_WORDS, "to": agent_text.FIGURES_TO_WORDS, "context": mcp_server.CONTEXT_WORDS}
    texts |= {f"elsewhere {k}": f"{k} {v}" for k, v in pieces.ELSEWHERE.items()} | {f"not kept {k}": v for k, v in pieces.NOT_KEPT.items()}
    texts |= {f"wish {c.value}": c.wish for q in wants.QUESTIONS for c in q.choices}
    texts |= {show: words_of(answers(full, show)) for show in (
        *ASKED, *pieces.READY, *(p.name.replace("-", " ") for p in pieces.PIECES), "zzgleb", "my forecast", "when will i reach my goal",
        "bench by nothing", "routine", "bench to 120 kg", "today's workout", "area", *(word for words in pieces.ELSEWHERE.values() for word in words))}
    assert not {name: THE_THREE.findall(text) for name, text in texts.items() if THE_THREE.search(text)}


def test_with_nothing_logged_it_says_so_and_names_no_other_function(diary):
    held = {show: answers(diary.uid, show) for show in ASKED}
    assert all(ok(out)["results"][0]["says"] for show, out in held.items() if "error" not in out)
    assert not THE_THREE.search("".join(map(words_of, held.values())))


def test_no_maintenance_figure_says_why(diary):
    diary.eat(ago(2), 2000)
    diary.save()
    gap = review.get_trends(diary.uid)["maintenance_note"]
    assert gap and gap in Said(diary.uid).text("maintenance")


def test_two_goals_with_the_same_news_both_have_it(diary):
    """Each sentence of a goal stands with its goal, whatever another one says."""
    diary.lift(ago(3), ("Bench Press", 100, 5), ("Back Squat", 140, 5))
    diary.save()
    for lift, target in (("Bench Press", 120), ("Back Squat", 180)):
        ok(goals.set_goal(diary.uid, {"kind": "lift", "exercise": lift, "target_value": target, "start_value": target - 40,
                                      "target_date": (DAY + timedelta(days=60)).isoformat()}, "web"))
    diary.lift(ago(1), ("Bench Press", 120, 5), ("Back Squat", 180, 5))
    diary.save()
    assert Said(diary.uid).text("goals").split("\n").count("Reached.") == 2


def test_the_new_answers_open_as_the_link_says(full):
    """A link of each is read back as the ask it was made of, and the page's own reads draw it."""
    for show in ASKED:
        ask, missed = page_reads.asked(full, [show])
        link = pieces.query(ask)
        assert not missed and pieces.query(pieces.read_link(link, DAY)) == link, show
        assert isinstance(page_reads.shown(full, pieces.read_link(link, DAY)), page_reads.Shown), show


def test_context_brings_the_notes_the_older_three_bring(full):
    """The lift's own beside a lift, the aims beside goals, and every note beside the whole."""
    texts = lambda out: [n["text"] for n in out.get("context", ())]  # noqa: E731
    for show, old in {"bench": {"exercise": "Bench Press"}, "goals": {"subject": "aims"}, "trends": {}, "progress": {"subject": "training"},
                      "bench plateau": {"exercise": "Bench Press"}}.items():
        assert "context" not in answers(full, show)
        out = answers(full, show, context=True)
        assert {k: out.get(k) for k in ("context", "context_complete")} == {
            k: memory.fitting(full, **old).get(k) for k in ("context", "context_complete")}, show
    assert NOTE in texts(answers(full, "bench", context=True)) and AIM in texts(answers(full, "goals", context=True))
    choose(full, True, False)
    assert "context" not in answers(full, "bench", context=True)


def test_a_target_the_person_wants_only_when_they_ask_stays_out(full):
    """The calorie target, the goal beside a lift and the review: by the one rule (review.py), as in get_trends."""
    assert "Calorie target" in Said(full).text("trends") and "Goal: behind." in Said(full).text("progress")
    keep(full, missed="when_asked")
    said = Said(full)
    assert "Calorie target" not in said.text("trends") and "Goal: behind." not in said.text("progress")
    assert "Where it stands: behind" in said.text("goals")



def nulls(x, path=""):
    if isinstance(x, dict):
        for name, value in x.items():
            yield from nulls(value, f"{path}.{name}" if path else name)
    elif isinstance(x, list):
        for value in x:
            yield from nulls(value, f"{path}[]")
    elif x is None:
        yield path


def test_no_field_of_the_three_was_looked_at_empty_alone(full):
    """The fields nobody's figures fill here, so that none is taken for one that is said: both of a limit, both in its line."""
    known = SAID.keys() | LEFT.keys()
    empty = {path for answer in older(full).values() for path in nulls(answer)}
    assert {path for path in empty if not any(k == path or k.startswith((f"{path}.", f"{path}["))
                                              for k in known)} == {"limits[].since", "limits[].target_date"}


def test_an_import_still_being_written_is_said_as_in_the_older_reads(full, monkeypatch):
    seen = []
    monkeypatch.setattr("app.services.import_history.span_note", lambda s, uid, today, *span: seen.append(span) or "Still being written.")
    assert answers(full, "food")["note"].endswith("Still being written.") and seen == [(None, DAY)]


# ================================================================ what the review of 27 December 2026 put right

def test_somebody_who_wants_the_takeaway_alone_gets_nothing_after_it(full):
    keep(full, detail="takeaway", missed="when_asked")
    [first, *_] = ok(answers(full, "trends"))["results"]
    assert len(first["says"]) == 1 and "target" not in first["says"][0].split("Left out until asked")[0]
    keep(full, detail="full", missed="briefly")
    assert len(ok(answers(full, "trends"))["results"][0]["says"]) > 1


def test_how_many_weeks_are_not_known_is_said_before_the_weeks_in_a_row(diary):
    for n in (1, 8, 15, 29):
        diary.lift(ago(n), ("Bench Press", 60, 5))
    diary.save()
    says = ok(answers(diary.uid, "streak"))["results"][0]["says"]
    [kept] = [i for i, text in enumerate(says) if "in a row" in text]
    [many] = [i for i, text in enumerate(says) if "not known" in text and "nobody spoke" not in text]
    assert many < kept, says


@pytest.mark.parametrize("asked, name", [("how am i doing", "trends"), ("Am I on track?", "trends"), ("how was today", None)])
def test_a_whole_question_is_read_and_one_near_it_is_not_taken_for_it(full, asked, name):
    out = answers(full, asked)
    assert ("error" in out or out["results"][0]["show"] != "trends") if name is None else ok(out)["results"][0]["show"] == name


def test_the_new_answers_hold_the_asker_s_own_record_alone(full, make_user):
    other = make_user(time_zone="UTC").id
    for show in ("bench new bests", "personal records", "maintenance", "goals", "bench plateau", "streak"):
        out = answers(other, show)
        assert not re.search("[0-9]", " ".join(text for read in out["results"] for text in read["says"])), (show, out)


# ================================================================ two times, and a thing that is read for one of them

MONTHS = "this month vs last month"
NOT_AGAINST = "Not read: {} against 2026-11-01 to 2026-11-30. The answer is without that time: ask for it in a call of its own."
ROWS = {"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum"]}}


def test_each_thing_says_the_second_time_it_was_not_read_for(full):
    """Every answer a person's words reach (ASKED), and a question of get_data's: refused, set against it, or said."""
    for show in (*ASKED, "squat plateau", "food usual range", "squat by sleep", "squat since the break", "food 15 Dec", ROWS):
        ask, missed = page_reads.asked(full, [show], MONTHS)
        if not (ask.wants or ask.questions):
            assert missed and "error" in answers(full, show, over=MONTHS), show
            continue
        note = answers(full, show, over=MONTHS).get("note", "")
        alone = [pieces.link_name(w) for w in ask.wants if w.by != "on:2026-11-01.2026-11-30"] + [str(ROWS)] * len(ask.questions)
        assert re.findall("Not read: (.+?) against 2026-11-01", note) == alone and all(NOT_AGAINST.format(x) in note for x in alone), (show, note)
        assert "The answer is without that time" not in answers(full, show, over="this month").get("note", ""), show


def test_a_second_time_is_told_beside_what_does_take_it(full):
    note = answers(full, "x", over="4w")  # one name alone that is not read stays a refusal
    assert note["error"] == "invalid_field"
    out = ok(mcp_server.figures_work(["food", "bests", "sleep vs October"], MONTHS, full))
    assert [r["show"] for r in out["results"]] == ["food~on:2026-11-01.2026-11-30", "progress~best-list", "sleep~on:2026-10-01.2026-10-31"]
    assert out["note"].count("Not read") == 1 and NOT_AGAINST.format("progress~best-list") in out["note"]
    both = ok(mcp_server.figures_work(["goals and food vs last month"], None, full))["note"]  # said in show, of the last alone
    assert both.count("Not read") == 1 and NOT_AGAINST.format("goals") in both
    before = ok(mcp_server.figures_work(["food usual range"], "4w vs the time before", full))["note"]
    assert "Not read: food~usual-range against the time before." in before


def test_names_with_nothing_to_compare_are_refused_with_two_times_as_before(full):
    for show in ("trends", "goals", "every lift"):
        assert answers(full, show, over=MONTHS)["message"] == f"Not read: {show} against 2026-11-01 to 2026-11-30."
