"""One parent: get_figures gives everything get_trends, get_progress and get_goals give, field by field. Every field they
publish is in SAID, and met by a sentence worked out from its own value and row, or in LEFT with the reason it is left out. The
people between them have a value in every field of SAID, all arguments of the three used. Made-up records, a set clock, no
network."""
import json
import re
from datetime import date, datetime, timedelta, timezone

import pytest

from app import agent_text, db, formatting, mcp_server, pieces, services, wants
from app.services import day_facts, due, goals, memory, page_reads, progress, review
from tests.test_import_parts_readers import a_batch, a_part, a_run
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import listed
from tests.test_rebirth_memory import DAY, choose, ok, person, save, site  # noqa: F401 - fixtures
from tests.test_review import keep
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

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
    held = {}  # the weight's near enough to have a day given for it: from 80.74 kg, its latest weigh-in, 78 is too far off
    for name, sent in {
            "bench": {"kind": "lift", "exercise": "Bench Press", "target_value": 120},
            "weight": {"kind": "bodyweight", "target_value": 79}, "waist": {"kind": "measurement", "measurement_kind": "waist", "target_value": 82},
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


def importing(uid, first=6, last=2):
    """An import of the person's still being written, for the days from so many ago to so many ago."""
    batch = a_batch(uid)
    a_run(uid, batch, "writing")
    a_part(uid, batch, 25, start=ago(first), end=ago(last))


@pytest.fixture
def held_back(full, make_user):
    """Somebody who misses every target and is told so only when they ask, who wants the next step unasked, with limits of each
    kind, workouts said with no details, and an import still being written."""
    diary = Diary(make_user(time_zone="UTC").id)
    for n in (20, 9, 2):
        diary.lift(ago(n), ("Bench Press", 80, 5), ("Bench Press", 80, 5), ("Back Squat", 100, 5))
        diary.cardio(ago(n), "Outdoor Run", 30, 5)
        diary.measure(ago(n), "waist", 90)
        diary.climb(ago(n), "V3")
        diary.weigh(ago(n), 84 - n / 20)
    diary.climb(ago(9), "V3", attempts=None)  # nobody said how many tries it took
    for n in range(1, 11):
        diary.eat(ago(n), 3000)
    uid = diary.save().uid
    for n in (1, 12):
        ok(day_facts.log_day(uid, {"state": "trained", "date": ago(n).isoformat()}, "claude"))
    ok(services.update_settings(uid, {"calorie_target_kcal": 2100, "target_sessions_per_week": 6, "target_cardio_minutes_per_week": 300}, "web"))
    ok(services.save_routine(uid, {"name": "Push", "lifts": [{"exercise": "Bench Press", "sets": 2, "reps": 5, "weight_kg": 80}]}, "web"))
    for sent in ({"kind": "bodyweight", "aim": "between", "low": 78, "high": 82, "target_date": (DAY + timedelta(days=70)).isoformat()},
                 {"kind": "measurement", "measurement_kind": "waist", "aim": "hold", "high": 85},
                 {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5, "aim": "hold", "high": 28},
                 {"kind": "climb", "scale": "V", "aim": "hold", "low": "V4"},
                 {"kind": "reps", "exercise": "Bench Press", "at_weight": 80, "aim": "hold", "low": 6}):
        ok(goals.set_goal(uid, sent, "web"))
    keep(uid, missed="when_asked", next_step="always")
    importing(uid)
    return uid


@pytest.fixture
def gone_quiet(full, make_user):
    """Somebody with nothing logged of late but one weigh-in, so that no figure of training is known and the weight has no rate."""
    diary = Diary(make_user(time_zone="UTC").id)
    for n in (64, 62, 60):
        diary.lift(ago(n), ("Bench Press", 80, 5))
    diary.weigh(ago(60), 80)
    diary.weigh(ago(1), 84)
    return diary.save().uid


# ================================================================ what get_figures says

class Said:
    """What get_figures says to one person. text(show, ...): its sentences, one a line, each asked once."""

    def __init__(self, uid):
        self.uid, self._held = uid, {}

    def out(self, show, **when) -> dict:
        key = (show, *sorted(when.items()))
        if key not in self._held:
            out = ok(mcp_server.figures_work([show], when.get("over"), self.uid, from_date=when.get("first"), to_date=when.get("last")))
            assert "Not read" not in out.get("note", ""), (show, out["note"])
            self._held[key] = out
        return self._held[key]

    def text(self, show, **when) -> str:
        return "\n".join(s for r in self.out(show, **when)["results"] for s in r["says"])

    def asked_first(self) -> str:
        """The end of the review, which names what it leaves out until they ask."""
        return self.text("trends").partition("Left out until asked: ")[2]

    def line(self, show, starts, **when) -> str:
        """The sentences that begin with this, such as a lift's own among every lift."""
        return "\n".join(line for line in self.text(show, **when).split("\n") if line.startswith(starts))

    def over_all(self, lift) -> str:
        """What a lift's sessions are over: all there is only for one that is as old as the record, else its own time so far."""
        [began] = re.findall(r", from the day given: (\d+ \w+(?: \d{4})?) ", self.line(lift, f"{lift}, from", over="all"))
        return "in all there is" if began == on(self.out("progress", over="all")["from"], False) else "so far"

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


def stands(g, value) -> str:
    """Where they are, or began: a weight as the scale said it, any other as its goal shows it."""
    return formatting.show(value, 'weigh_in') if g["kind"] == "bodyweight" else figure(g, value)


def on_the_line(says):
    """What stands of a goal beside its plan line. One short of it says what is left and by when, and nothing of the line or of
    being behind (the owner's word, 28 December 2026)."""
    return lambda a, v, g: (f" to go by {on(g['target_date'])}.", a.goal(g)) if g["status"] == "behind" else says(a, v, g)


def edge(g, value) -> str:
    """A limit, or where they are beside it: a figure with its unit, or a grade."""
    return value if isinstance(value, str) else figure(g, value)


UNITS = {measure: quantity for measure, _, quantity, _ in progress.MEASURES}


def shown(measure, value) -> str:
    """A figure of a lift, or by how much it changed, with its unit."""
    text = formatting.show(value, UNITS[measure])
    return f"{text} {formatting.counted(text, 'reps')}" if measure == "reps" else text


# ================================================================ field by field: (path, what says it)
# Each takes (said, value, row), row being the object that holds the field, and what is above it in order; it gives the text
# that has to be there and where. A field in neither of the 2 lists fails the test.

TRAINING = "No weekly average for training"
NOT_KNOWN = {"sessions.this_week": "Lift sessions of the last 7 days not known", "sessions.per_week_4w": TRAINING,
             "cardio.minutes_this_week": "Cardio minutes of the last 7 days not known", "cardio.minutes_per_week_4w": TRAINING}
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
    "start_value": lambda a, v, g: ("It started on " if "grade" in g else f"It started at {stands(g, v)} on ", a.goal(g)),
    "start_date": lambda a, v, g: (f" on {on(v)}.", a.goal(g).partition("It started")[2]),
    "latest": lambda a, v, g: (f"{g['latest_grade']} now" if "grade" in g else f"from {stands(g, v)} now.", a.goal(g)),
    "status": on_the_line(lambda a, v, g: (f"Where it stands: {v},", a.goal(g))),
    "needed_per_week": lambda a, v, g: (f"{'Where it stands:' if g['status'] == 'behind' else ','} {goals.rate_a_week(g, v)} needed,", a.goal(g)),
    "actual_per_week": lambda a, v, g: (f", {goals.rate_a_week(g, v)} so far,", a.goal(g)),
    "projected_note": lambda a, v, g: (v, a.goal(g)),
    "projected_range.from": lambda a, v, g: (on(v), a.goal(g)),
    "should_be_today": on_the_line(lambda a, v, g: (f"against {figure(g, v)} on the plan line today", a.goal(g))),
    "days_ahead": on_the_line(lambda a, v, g: (f"{v} days ahead of the plan line", a.goal(g))),
    "vs_plan": on_the_line(lambda a, v, g: (v, a.goal(g))),
    "plan_line": lambda a, v, g: (v, a.goal(g)),
}
SAID = {
    "bodyweight.now": lambda a, v, *_: (f"Body weight {formatting.show(v, 'weigh_in')}, the latest weigh-in", a.text("trends")),
    "bodyweight.now_on": lambda a, v, *_: (f" kg on {on(v, False)}, the latest weigh-in", a.text("weight")),
    "bodyweight.rate_per_week": lambda a, v, *_: (f"{formatting.show(v, 'weight_rate')} kg a week", a.text("trends")),
    "bodyweight.rate_window.from": lambda a, v, w, *_: (
        f"rate is from {formatting.days(date.fromisoformat(v), date.fromisoformat(w['to']), DAY)}", a.text("trends")),
    "bodyweight.rate_window.to": lambda a, v, *_: (f"to {on(v, False)}, with", a.text("trends")),
    "bodyweight.weigh_ins_28d": lambda a, v, *_: (
        f" {v} weigh-in{'' if v == 1 else 's'} in the last 28 days", a.text("trends")),
    "bodyweight.series[].kg": lambda a, v, row, *_: (f"{v:.2f}", day_last(a, row["date"])),
    "calories.avg_7d": lambda a, v, *_: (f"Calories {v:,} a day over ", a.text("trends")),
    "calories.days_logged_7d": lambda a, v, *_: (f"over {v} logged days of the last 7", a.text("trends")),
    "calories.avg_28d": lambda a, v, *_: (f", {v:,} over ", a.text("trends")),
    "calories.days_logged_28d": lambda a, v, *_: (f"over {v} of the last 28", a.text("trends")),
    "calories.estimated_share_pct_28d": lambda a, v, *_: (f"{v}% is estimates", a.text("trends")),
    "calories.target_kcal": lambda a, v, *_: (f"Calorie target: {v:,} kcal or less a day.", a.text("trends")),
    "sessions.this_week": lambda a, v, s, *_: (f"{v - s.get('no_details', 0)} lift session", a.text("trends")),
    "sessions.no_details": lambda a, v, *_: (f"{v} workout with no details in the last 7 days", a.text("trends")),
    "sessions.no_details_4w": lambda a, v, *_: (f"Not counted: {v} workouts with no details.", a.text("trends")),
    "sessions.target_left_out": lambda a, *_: ("workouts", a.asked_first()),
    "calories.target_left_out": lambda a, *_: ("food", a.asked_first()),
    "cardio.target_left_out": lambda a, *_: ("cardio", a.asked_first()),
    "not_known[]": lambda a, v, *_: (NOT_KNOWN[v], a.text("trends")),
    "note": lambda a, v, *_: (v, a.text("trends")),
    "import_note": lambda a, v, *_: (v, a.out("trends")["note"]),
    "next_step": lambda a, v, answer: (v, a.text(answer["lift"]["exercise"])),
    "wishes": lambda a, v, *_: (v, a.out("trends")["wishes"]),
    "sessions.target_per_week": lambda a, v, *_: (f"lift session in the last 7 days, target {v}.", a.text("trends")),
    "sessions.per_week_4w": lambda a, v, *_: (f"{v} workouts a week", a.text("workouts", over="4w")),
    "cardio.minutes_this_week": lambda a, v, *_: (f"{v:g} cardio minutes in the last 7 days", a.text("trends")),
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
    "limits[].low": lambda a, v, g, *_: (f"{'between' if g['aim'] == 'between' else 'under'} {edge(g, v)}", a.goal(g)),
    "limits[].high": lambda a, v, g, *_: (f"{'and' if g['aim'] == 'between' else 'over'} {edge(g, v)}", a.goal(g)),
    "limits[].at_weight_kg": lambda a, v, g, *_: (f"{v:g} kg", a.goal(g).split(":")[0]),
    "limits[].distance_km": lambda a, v, g, *_: (formatting.show(v, "km"), a.goal(g).split(" must ")[0]),
    "limits[].latest": lambda a, v, g, *_: (f"now {edge(g, v)},", a.goal(g)),
    "limits[].since": lambda a, v, g, *_: (f"since {on(v)}", a.goal(g)),
    "limits[].target_date": lambda a, v, g, *_: (  # not there yet: the day it is to be there by
        f"The date is {on(v)}." if " to go to " in g["line"] else f"until {on(v)}.", a.goal(g)),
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
    "lifts[].sessions": lambda a, v, x, *_: (f", {v} sessions {a.over_all(x['exercise'])}.", a.line(x["exercise"], x["exercise"], over="all")),
    "lifts[].last_trained": lambda a, v, x, *_: (f"{x['exercise']}: {(DAY - date.fromisoformat(v)).days} days, last on {on(v, False)}",
                                                a.text("days since each lift")),
    "lifts[].current_estimated_max_kg": lambda a, v, x, *_: (f" {formatting.show(v, 'estimated_max')}, ", a.line("progress", x["exercise"])),
    "lifts[].best_estimated_max_kg": lambda a, v, x, *_: (f"Best estimated max {formatting.show(v, 'estimated_max')} on",
                                                         a.line("personal bests", x["exercise"])),
    "lifts[].slope_per_week": lambda a, v, x, *_: (f"Trend {formatting.show(v, 'weight_rate')} kg a week.", a.line("progress", x["exercise"])),
    "lifts[].goal_status": lambda a, v, x, *_: (  # one short of its line has its words in place of "behind"
        " to go by " if v == "behind" else f"Goal: {v}.", a.line("progress", x["exercise"]).partition("Goal: ")[2] if v == "behind" else
        a.line("progress", x["exercise"])),

    "lift.exercise": lambda a, v, *_: (f"{v}: ", a.text(v)),
    "lift.sessions": lambda a, v, x, *_: (f", {v} sessions in all there is.", a.text(x["exercise"], over="all")),
    "lift.last_trained": lambda a, v, x, *_: (f"{on(v)}: ", a.text(x["exercise"])),
    "lift.estimated_max_over_time[].estimated_max_kg": lambda a, v, p, x, *_: (
        f"{on(p['date'], False)} {formatting.show(v, 'estimated_max')}", points(a, x["exercise"], p["date"])),
    "lift.current_estimated_max_kg": lambda a, v, x, *_: (f" {formatting.show(v, 'estimated_max')}, ", a.line(x["exercise"], x["exercise"])),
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
    "cardio.week.minutes": lambda a, v, *_: (f"{v:g} cardio minutes in the last 7 days", a.text("trends")),
    "cardio.week.target_minutes": lambda a, v, *_: (f"cardio minutes in the last 7 days, target {v}.", a.text("trends")),

    "climbing.start": lambda a, v, *_: (on(v, False), climbs(a)),
    "climbing.end": lambda a, v, *_: (f"to {on(v, False)}", climbs(a)),
    "climbing.scale": lambda a, v, *_: (f"Climbs on the {v} scale: ", a.text("V climbs")),
    "climbing.groups[].scale": lambda a, v, *_: (f"Climbs on the {v} scale: ", a.text("climbs in V")),
    "climbing.groups[].grade": lambda a, v, *_: (f"{v}: ", climbs(a)),
    "climbing.groups[].climbs": lambda a, v, g, *_: (f"{g['grade']}: {g['completed']} of {v} done", climbs(a)),
    "climbing.groups[].completed": lambda a, v, g, *_: (f"{g['grade']}: {v} of ", climbs(a)),
    "climbing.groups[].attempts": lambda a, v, *_: (f"{v} in all", climbs(a)),
    "climbing.groups[].attempts_given_for": lambda a, v, g, *_: (f"tries given for {v} of {g['climbs']}", climbs(a)),  # first-chat.md, C2
    "climbing.groups[].first_attempt_completions": lambda a, v, *_: (f", {v} at the first try", climbs(a)),
}
for where in ("lifts[].", "lift."):  # how a lift moved, the same of each and of one
    def of(says, name="progress"):
        return lambda a, v, m, x, *_: (says(v, m), a.line(name, x["exercise"]))
    SAID |= {f"{where}moved[].{field}": says for field, says in {
        "now": of(lambda v, m: f" {shown(m['measure'], v)}, "),
        "twelve_weeks_ago": of(lambda v, m: f": estimated max from {formatting.show(v, 'estimated_max')} to " if m["measure"] ==
                               "estimated_max_kg" else f": from {shown(m['measure'], v)} to "),
        "change_12_weeks": of(lambda v, m: f"Over 12 weeks: +{shown(m['measure'], v)} (+{m['change_12_weeks_pct']}%)."),
        "change_12_weeks_pct": of(lambda v, m: f"Over 12 weeks: +{shown(m['measure'], m['change_12_weeks'])} (+{v}%)."),
        "change_1_year": of(lambda v, m: f"Over a year: +{shown(m['measure'], v)} (+{m['change_1_year_pct']}%)."),
        "change_1_year_pct": of(lambda v, m: f"Over a year: +{shown(m['measure'], m['change_1_year'])} (+{v}%)."),
        "best.value": lambda a, v, b, m, x, *_: (f"{formatting.show(v, UNITS[m['measure']])} on {on(b['date'])}, ", a.line("best", x["exercise"])),
        "best.sessions_since": lambda a, v, b, m, x, *_: (f"on {on(b['date'])}, {v} session", a.line("best", x["exercise"])),
        # A lift first logged in these 12 weeks has all its sessions in them, and its record is not said to be longer than it is.
        "sessions_last_12_weeks": lambda a, v, m, x, *_: (
            f", {v} sessions {'so far' if v == x['sessions'] else 'in these 12 weeks'}.", a.line("progress", x["exercise"])),
        "sessions_12_weeks_before": lambda a, v, m, x, *_: (f"of the last 12 weeks, and on {v} of the 12 before.",
                                                            a.text(f"{x['exercise']} plateau"))}.items()}
GOALS_AT = ("goals[].", "lift.goal.", "lift.goals[].")
SAID |= {f"{at}{field}": (lambda says: lambda a, v, *rows: says(a, v, next(r for r in rows if "goal_id" in r)))(says)
         for at in GOALS_AT for field, says in GOAL.items()}


def points(a, exercise, day) -> str:
    """The line of 11 weeks with a day in them, each day its own: the last 11, or those to a week after it."""
    on_ = date.fromisoformat(day)
    last = DAY if on_ > DAY - timedelta(days=77) else on_ + timedelta(days=7)
    return a.text(exercise, first=(last - timedelta(days=77)).isoformat(), last=last.isoformat())


def day_last(a, day) -> str:
    """The last of a day's weigh-ins, from each as it is said."""
    said = [float(x) for x in re.findall(r"Weight: ([\d.]+) kg\.", a.text(f"weight {day}"))]
    return f"{said[-1]:.2f}"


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
    "bodyweight.rate_window.weighed": "how many days a pace rests on: guide, topic workings",
    "maintenance_note": "why there is no figure: said in its place when there is none (test_no_maintenance_figure_says_why)",
    "lifts[].moved[].measure": "the unit of the figures says it", "lift.moved[].measure": "the unit of the figures says it",
    "lifts[].moved[].best.date": DAY_OF, "lift.moved[].best.date": DAY_OF,
    "lifts[].moved[].best.days_since": "the day itself is said, and the sessions since", "lift.moved[].best.days_since":
        "the day itself is said, and the sessions since",
    "lifts[].moved[].a_year_ago": "now and the change over a year give it", "lift.moved[].a_year_ago": "now and the change over a year give it",
    "lift.estimated_max_over_time[].date": DAY_OF, "lift.trend.points_used": "how many entries a pace rests on: guide, topic workings",
    "lift.bests[].date": DAY_OF, "lift.bests[].kind": "in its text", "lift.bests[].value": "in its text", "lift.bests[].previous": "in its text",
    "closed[].kind": WORDS, "limits[].kind": WORDS, "limits[].unit": WORDS, "limits[].aim": WORDS, "limits[].kept": "in its line",
    "limits[].measurement_kind": WORDS, "limits[].scale": WORDS,
    "get_progress note": "how much of that one answer had no room in it: get_figures says it of its own (page_reads.CUT)",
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


EVERYTHING = {"a lift": ("Bench Press", {"plan": True, "recovery_gap": "sleep"}), "a lift in reps": ("Pull-Up", {"plan": True}),
              "a hold": ("Plank", {}), "a cardio activity": ("Outdoor Run", {}), "one with a machine": ("Rowing Machine", {}),
              "climbs": ("climbing", {"scale": "V", "from_date": ago(90).isoformat(), "to_date": DAY.isoformat()})}


def older(uid, *names) -> dict[tuple[str, str], dict]:
    """Every answer of the three, by the function and what it is of, all their arguments used. names: of EVERYTHING, for
    somebody who has not logged all of it."""
    def of(exercise=None, more=None):  # as get_progress has it
        out = review.told(uid, progress.review(uid, exercise, **(more or {})))
        return out | (due.beside(uid, due.LIFT, [out["lift"]["exercise"]]) if out.get("lift") else {})
    return {("get_trends", ""): review.get_trends(uid), ("get_goals", ""): review.told(uid, goals.get_goals(uid, include_closed=True)),
            ("get_progress", "every lift"): of(), **{("get_progress", name): of(*EVERYTHING[name]) for name in names or EVERYTHING}}


@pytest.fixture
def everyone(full, held_back, gone_quiet) -> dict[int, dict]:
    return {full: older(full), held_back: older(held_back, "a lift", "a cardio activity", "climbs"), gone_quiet: older(gone_quiet, "a lift")}


KNOWN = SAID.keys() | LEFT.keys()
ITSELF = ("links.", "context")  # get_figures has a link and the notes under the same names


def named(tool, path) -> str:
    """The name a field stands by in the 2 lists: its path, after its function's where that one means something else by it."""
    own = f"{tool} {path}"
    return own if own in KNOWN else path


def published(schema, node=None, path="", inside=()):
    """Each field of a published shape that holds a value: its path as leaves has it, whatever a person has in it."""
    node = schema if node is None else node
    while ref := node.get("$ref"):
        if ref in inside:
            return
        inside, node = (*inside, ref), schema["$defs"][ref.rpartition("/")[2]]
    if either := [part for kind in ("anyOf", "oneOf", "allOf") for part in node.get(kind, ())]:
        for part in either:
            yield from published(schema, part, path, inside)
    elif node.get("properties"):
        for name, part in node["properties"].items():
            yield from published(schema, part, f"{path}.{name}" if path else name, inside)
    elif node.get("items"):
        yield from published(schema, node["items"], f"{path}[]", inside)
    elif node.get("type") != "null":
        yield path


def test_every_field_the_three_publish_is_said_or_left_out_for_a_reason(site):
    """Whatever anybody here has in it: a field added to one of the three fails this until get_figures says it. An object that
    is published with no fields of its own is met by any that the lists have in it."""
    client, token, *_ = site
    shapes = {name: set(published(tool["outputSchema"])) for name, tool in listed(client, token).items()
              if name in ("get_trends", "get_progress", "get_goals", "get_figures")}
    of = {(tool, path) for tool, paths in shapes.items() if tool != "get_figures" for path in paths}
    assert len(shapes) == 4 and len(of) > 200
    itself = {path for _, path in of if path.startswith(ITSELF)}
    assert itself <= shapes["get_figures"]
    unmet = sorted(f"{tool}: {path}" for tool, path in of if path not in itself and named(tool, path) not in KNOWN
                   and not any(known.startswith((f"{path}.", f"{path}[")) for known in KNOWN))
    assert not unmet, "in neither list:\n" + "\n".join(unmet)


def test_get_figures_says_every_field_of_the_three(everyone):
    missing, used = [], set()
    for uid, held in everyone.items():
        a = Said(uid)
        for (tool, name), answer in held.items():
            for path, value, above in leaves(ok(answer)):
                at = named(tool, path)
                if path.startswith(ITSELF) or at in LEFT or path in answer.get("not_known", ()):  # that number stands for none
                    continue
                used.add(at)
                if at not in SAID:
                    missing.append(f"{tool} {name}: {path} = {value!r} is in neither list")
                    continue
                wanted, text = SAID[at](a, value, *above)
                if wanted not in text:
                    missing.append(f"{tool} {name}: {path} = {value!r}: {wanted!r} is not in {text[:300]!r}")
    assert not missing, f"{len(missing)}:\n" + "\n".join(dict.fromkeys(missing))
    assert not SAID.keys() - used - {f"{at}{x}" for at in ("lift.goal.", "lift.goals[].") for x in GOAL}, "never looked at"
    assert not SAID.keys() & LEFT.keys()
    assert not [uid for uid in everyone for show in ("trends", "goals", "progress") if "behind" in Said(uid).text(show)]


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


def test_every_goal_there_may_be_is_said_and_when_they_are_many_what_changes_one_comes_with_it_alone(diary):
    """100 may be open. What an assistant alone is given goes before a goal does, the answer says so, and no page has it."""
    diary.lift(ago(1), ("Bench Press", 80, 5), ("Back Squat", 80, 5))
    diary.save()

    def add(lift, targets):
        return [ok(goals.set_goal(diary.uid, {"kind": "lift", "exercise": lift, "target_value": target,
                                              "target_date": (DAY + timedelta(days=60)).isoformat()}, "claude"))["goal"]["id"]
                for target in targets]
    [squat], few = add("Back Squat", [150]), add("Bench Press", range(101, 110))
    says = ok(answers(diary.uid, "goals"))["results"][0]["says"]
    assert [int(re.search(r"goal_id (\d+)", x)[1]) for x in says if x.startswith("To change it: ")] == [squat, *few]
    assert page_reads.LEFT_OUT not in says
    add("Bench Press", range(110, 200))
    says = ok(answers(diary.uid, "goals"))["results"][0]["says"]
    assert [x for x in says if re.match(r"(Bench Press|Back Squat) \d+ kg by ", x)] == [
        f"{lift} {target} kg by Mon 15 Feb 2027." for lift, targets in (("Back Squat", [150]), ("Bench Press", range(101, 200)))
        for target in targets]
    assert says[-1] == page_reads.LEFT_OUT and not any(x.startswith(("To change it", "It started")) for x in says[:-1])
    alone = ok(answers(diary.uid, "goal squat"))["results"][0]["says"]
    assert f"To change it: goal_id {squat}, revision 1." in alone and page_reads.LEFT_OUT not in alone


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
    stands = "104.4 kg now: 20.6 kg to go by Thu 25 Feb 2027."  # the bench: 89.5 kg x 5, against 125 kg
    assert "Calorie target" in Said(full).text("trends") and f"Goal: {stands}" in Said(full).text("progress")
    keep(full, missed="when_asked")
    said = Said(full)
    assert "Calorie target" not in said.text("trends") and " to go by " not in said.text("progress")
    assert stands in said.text("goals")



def nulls(x, path=""):
    if isinstance(x, dict):
        for name, value in x.items():
            yield from nulls(value, f"{path}.{name}" if path else name)
    elif isinstance(x, list):
        for value in x:
            yield from nulls(value, f"{path}[]")
    elif x is None:
        yield path


def test_no_field_of_the_three_was_looked_at_empty_alone(everyone):
    """No field that is empty for somebody here is in neither list."""
    empty = {(tool, path) for held in everyone.values() for (tool, _), answer in held.items() for path in nulls(answer)}
    assert empty and not {path for tool, path in empty if named(tool, path) not in KNOWN and not any(
        known.startswith((f"{path}.", f"{path}[")) for known in KNOWN)}


def test_an_import_still_being_written_is_said_as_in_the_older_reads(full, monkeypatch):
    seen = []
    monkeypatch.setattr("app.services.import_history.span_note", lambda s, uid, today, *span: seen.append(span) or "Still being written.")
    assert answers(full, "food")["note"].endswith("Still being written.") and seen == [(None, DAY)]


OCTOBER = {"from_date": "2026-10-01", "to_date": "2026-10-31"}
ROWS_OF = {"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum"]}}


@pytest.mark.parametrize("said, show, when", [
    (True, "food", {}), (True, "trends", {}), (True, "bench", {}), (True, "goals", {}), (True, ROWS_OF, {}),
    (True, "food 14 Dec", OCTOBER), (True, "food", {"over": "October vs December"}), (True, "food in October vs December", {}),
    (True, "bench plateau", OCTOBER), (True, ROWS_OF | {"from_date": "2026-12-01", "to_date": "2026-12-12"}, OCTOBER),
    (False, "food", OCTOBER), (False, "bench", OCTOBER), (False, "food 1 Dec", {}), (False, "food", {"over": "October vs November"}),
    (False, ROWS_OF, OCTOBER), (False, ROWS_OF | {"from_date": "2026-11-01", "to_date": "2026-11-30"}, {})])
def test_an_answer_read_to_a_day_of_an_unfinished_import_says_so(full, said, show, when):
    """The days of the import, 11 to 15 December, count wherever they were named: as the period, in show, as the second of two
    times, or in a question; and for what reads the whole record whatever period is said. An answer read to an earlier day alone
    has nothing that may grow."""
    importing(full)
    note = review.get_trends(full)["import_note"]
    assert note == "An import is still being written for 11 to 15 Dec: these totals may grow."
    assert (note in ok(answers(full, show, **when)).get("note", "")) is said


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
        unset = ask.questions or any(w.by != "on:2026-11-01.2026-11-30" for w in ask.wants)
        alone = [{"food 15 Dec": "food 2026-12-15"}.get(str(show), str(show))] if unset else []
        assert re.findall("Not read: (.+?) against 2026-11-01", note) == alone and all(NOT_AGAINST.format(x) in note for x in alone), (show, note)
        assert "The answer is without that time" not in answers(full, show, over="this month").get("note", ""), show


def test_a_second_time_is_told_beside_what_does_take_it(full):
    note = answers(full, "x", over="4w")  # one name alone that is not read stays a refusal
    assert note["error"] == "invalid_field"
    out = ok(mcp_server.figures_work(["food", "bests", "sleep vs October"], MONTHS, full))
    assert [r["show"] for r in out["results"]] == ["food~on:2026-11-01.2026-11-30", "progress~best-list", "sleep~on:2026-10-01.2026-10-31"]
    assert out["note"].count("Not read") == 1 and NOT_AGAINST.format("bests") in out["note"]
    both = ok(mcp_server.figures_work(["goals and food vs last month"], None, full))["note"]  # said in show, of the last alone
    assert both.count("Not read") == 1 and NOT_AGAINST.format("goals") in both
    before = ok(mcp_server.figures_work(["food usual range"], "4w vs the time before", full))["note"]
    assert "Not read: food usual range against the time before." in before


def test_names_with_nothing_to_compare_are_refused_with_two_times_as_before(full):
    for show in ("trends", "goals", "every lift"):
        assert answers(full, show, over=MONTHS)["message"] == f"Not read: {show} against 2026-11-01 to 2026-11-30."
