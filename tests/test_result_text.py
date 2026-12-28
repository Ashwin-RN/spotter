"""T2: every summary, note, message and fix the services return, held to the text rules.

Three accounts on a fixed day (2026-11-10): an empty one, one with four weeks of everything
(evals/four_weeks.py), and an edge-case one
(a zero weight rate, a day over its calorie target and over 1,000 kcal, a cardio time goal, every
measurement kind, a new best that widens with the one it beat). On each, every read and write runs,
and a battery of refused calls gives the messages and fixes.

Surfaces, from the contract's T2 row:
  summary   summary and note, and the other service-built words Claude reads beside them: a new
            best's text, a goal's label and plan_line, maintenance_note and usda_note; and the pace
            strings a page shows (a session's pace, get_cardio's fastest_pace), m:ss from the formatter
  message   message and fix (an error's errors[] too), and the text for Claude beside them: warnings
            and time_zone_note
Text the person entered (descriptions, notes, names, the goal's own text, a refused value echoed
back) is masked with text_rules.mask_entered first. A widened figure is allowed its trailing zero
only in the one result that carries a widened pair, and in a plan_line of close-call rule 2: that
sentence alone, never the other texts of its result.
"""

import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import db, formatting, services, weight_store
from tests.live import Bodyweight, CardioEntry, FoodEntry, LiftSession, Measurement, SavedFood, brought_in
from app.services import goals as goal_service
from app.services import lifts
from evals import four_weeks as seed
from evals.four_weeks import four_weeks

from . import text_rules as tr

NOW = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)   # a Tuesday
TODAY = NOW.date()
SUMMARY_KEYS = ("summary", "note", "text", "label", "plan_line", "maintenance_note", "usda_note",
                "pace", "fastest_pace", "min_per_km")
MESSAGE_KEYS = ("message", "fix", "warnings", "time_zone_note", "new_account_note")
KINDS = ("waist", "hips", "chest", "arm", "thigh", "steps", "sleep_hours", "resting_hr", "water_ml")
CODE_VALUES = re.compile(r"\b(?:None|True|False|null)\b")
VALUES = {"waist": 84.5, "hips": 98, "chest": 101.25, "arm": 35.5, "thigh": 58, "steps": 12345,
          "sleep_hours": 7.5, "resting_hr": 58, "water_ml": 2500}


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: NOW)


def ago(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


def texts(result, where: str = "result"):
    """(surface, where, text) for every text key in a result, at any depth."""
    if isinstance(result, dict):
        for key, value in result.items():
            here = f"{where}.{key}"
            if key in SUMMARY_KEYS and isinstance(value, str):
                yield tr.SUMMARY, here, value
            elif key in MESSAGE_KEYS and isinstance(value, str):
                yield tr.MESSAGE, here, value
            elif key in MESSAGE_KEYS and isinstance(value, list) and all(isinstance(v, str) for v in value):
                for n, v in enumerate(value):
                    yield tr.MESSAGE, f"{here}[{n}]", v
            else:
                yield from texts(value, here)
    elif isinstance(result, list):
        for n, value in enumerate(result):
            yield from texts(value, f"{where}[{n}]")


class Seen:
    """Every text met, by surface, each with the values the person entered in the call that returned it.
    Only that call's values are masked in its texts, so a refusal's inputs never hide a figure elsewhere."""

    def __init__(self):
        self.items: list[tuple[str, str, str, bool, frozenset]] = []

    def add(self, name: str, result, *entered, widened: bool | frozenset = False):
        """widened: True for every text of the result, or a set of the exact texts that carry a widened
        figure (a rule 2 plan_line), so the other texts beside them are still held to the rule."""
        mine = frozenset(str(e) for e in entered if e is not None)
        wide = (lambda t: t in widened) if isinstance(widened, (set, frozenset)) else (lambda t: widened)
        self.items += [(surface, f"{name}: {where}", text, wide(text), mine) for surface, where, text in texts(result)]
        return result

    def keys(self) -> set[str]:
        return {where.rsplit(".", 1)[-1].split("[")[0] for _, where, _, _, _ in self.items}

    def texts(self) -> set[str]:
        return {text for _, _, text, _, _ in self.items}

    def findings(self) -> list[str]:
        out = []
        for surface, where, text, widened, entered in self.items:
            masked = tr.mask_entered(text, entered)
            found = tr.check(masked, surface, widened=widened)
            if surface == tr.SUMMARY:  # a Python or JSON value word standing for a figure or a word
                found += [tr.Finding("code_value", m.group(0), masked) for m in CODE_VALUES.finditer(masked)]
            for f in found:
                out.append(f"{where} [{surface}] {f}\n    {text!r}")
        return out

    def assert_clean(self):
        found = self.findings()
        assert not found, f"{len(found)} findings:\n" + "\n".join(found)


def refusals(seen: Seen, user_id: int):
    """A battery of refused calls, one or more for every write and read that can refuse."""
    bad = [
        ("log_lifts", lambda: services.log_lifts(user_id, {"date": "2999-01-01", "sets": [
            {"exercise": "Bak Squat", "weight_kg": 501, "reps": 31}, {"exercise": "", "weight_kg": "x", "reps": 2.5},
            {"exercise": "Back Squat", "weight_kg": 500.555, "reps": 0}]}, "claude"), ("Bak Squat", "x")),
        ("log_lifts date", lambda: services.log_lifts(user_id, {"date": "soon", "sets": []}, "claude"), ("soon",)),
        ("log_lifts old", lambda: services.log_lifts(user_id, {"date": "2020-01-01", "sets": [
            {"exercise": "Deadlift", "weight_kg": 100, "reps": 5}]}, "claude"), ()),
        ("log_bodyweight", lambda: services.log_bodyweight(user_id, {"kg": 1234.5}, "claude"), (1234.5,)),
        ("log_bodyweight text", lambda: services.log_bodyweight(user_id, {"kg": "heavy"}, "claude"), ("heavy",)),
        ("log_measurement steps", lambda: services.log_measurement(
            user_id, {"kind": "steps", "value": 8000.5}, "claude"), (8000.5,)),
        ("log_measurement water", lambda: services.log_measurement(
            user_id, {"kind": "water_ml", "value": 25000}, "claude"), (25000,)),
        ("log_measurement waist", lambda: services.log_measurement(
            user_id, {"kind": "waist", "value": 12.25}, "claude"), (12.25,)),
        ("log_measurement kind", lambda: services.log_measurement(
            user_id, {"kind": "wasit", "value": 80}, "claude"), ("wasit",)),
        ("log_food", lambda: services.log_food(user_id, {"entries": [
            {"description": "feast", "kcal": 5000.6}, {"description": "", "kcal": "lots"},
            {"description": "x", "meal": "brunch", "kcal": 1}, {"saved_food_id": 999999},
            {"usda_fdc_id": "abc", "grams": 10}, {"description": "y", "kcal": 1, "saved_food_id": 1},
            {"description": "z", "kcal": 1, "colour": "red"}]}, "claude"),
         ("feast", "lots", "brunch", "abc", "colour", "x", "y", "z", 5000.6)),
        ("log_food none", lambda: services.log_food(user_id, {"entries": []}, "claude"), ()),
        ("save_food", lambda: services.save_food(user_id, {"name": "", "serving_label": "x" * 65,
                                                           "kcal_per_serving": 5000.5, "grams_per_serving": 0.5,
                                                           "shape": 1}, "claude"), ("shape", 5000.5, 0.5)),
        # A routine's every check at once, and a sets total past 60 (routines.md R5).
        ("save_routine", lambda: services.save_routine(user_id, {"name": "x" * 65, "shape": 1, "lifts": [
            {"exercise": "Zorbinator", "sets": 11, "reps": 31, "weight_kg": 500.5, "tempo": 1}, {"sets": "three"},
            {"exercise": "Dip", "sets": 2.5, "reps": 0, "weight_kg": "heavy"}]}, "claude"),
         ("shape", "tempo", "Zorbinator", 500.5, "three", "heavy")),
        ("save_routine sets", lambda: services.save_routine(user_id, {"name": "Push day", "lifts": [
            {"exercise": "Dip", "sets": 10, "reps": 10}] * 7}, "claude"), ("Push day",)),
        ("save_routine lifts", lambda: services.save_routine(user_id, {"name": "Push day", "lifts": []}, "claude"),
         ()),
        ("log_cardio speed", lambda: services.log_cardio(user_id, {"exercise": "Outdoor Run", "minutes": 30,
                                                                   "distance_km": 5, "speed_kmh": 30}, "claude"), ()),
        ("log_cardio worked", lambda: services.log_cardio(user_id, {"exercise": "Outdoor Run", "minutes": 1,
                                                                    "distance_km": 300}, "claude"), ()),
        ("log_cardio ranges", lambda: services.log_cardio(user_id, {"exercise": "Back Squat", "minutes": 601,
                                                                    "avg_hr": 120.5, "machine_kcal": 10_000,
                                                                    "incline_pct": 41, "notes": "a\x00b"},
                                                          "claude"), ("Back Squat", 601, 120.5, 10_000, 41)),
        ("set_goal kind", lambda: services.set_goal(user_id, {"kind": "marathon", "target_value": 2000}, "claude"),
         ("marathon",)),
        ("set_goal amount", lambda: services.set_goal(user_id, {"kind": "calories", "target_value": 200}, "claude"),
         (200,)),  # an amount a day is a goal too (28 December 2026), refused out of its range
        ("set_goal nothing", lambda: services.set_goal(user_id, {"kind": "bodyweight"}, "claude"), ()),
        ("set_goal ranges", lambda: services.set_goal(user_id, {"kind": "bodyweight", "target_value": 1000.5,
                                                                "target_date": "2020-01-01", "status": "won"},
                                                      "claude"), (1000.5, "won")),
        ("set_goal lift", lambda: services.set_goal(user_id, {"kind": "lift", "exercise": "Treadmill Run",
                                                              "target_value": 900, "target_date": "2027-01-01"},
                                                    "claude"), (900,)),
        ("set_goal cardio", lambda: services.set_goal(user_id, {"kind": "cardio_best", "exercise": "Back Squat",
                                                                "distance_km": 301, "target_value": 0.5,
                                                                "target_date": "2027-01-01"}, "claude"), (301, 0.5)),
        ("set_goal measurement", lambda: services.set_goal(user_id, {"kind": "measurement", "measurement_kind": "steps",
                                                                     "target_value": 250_000,
                                                                     "target_date": "2027-01-01"}, "claude"), (250_000,)),
        ("set_goal resting", lambda: services.set_goal(user_id, {"kind": "measurement",
                                                                 "measurement_kind": "resting_hr",
                                                                 "target_value": 55.5, "target_date": "2027-01-01"},
                                                       "claude"), (55.5,)),
        ("set_goal missing", lambda: services.set_goal(user_id, {"goal_id": 999999, "status": "hit"}, "claude"), ()),
        ("update_settings", lambda: services.update_settings(user_id, {"time_zone": "EST", "calorie_target_kcal": 799,
                                                                       "target_sessions_per_week": 2.5,
                                                                       "claude_can": "log", "colour": 1}, "claude"),
         ("EST", 799, 2.5, "colour")),
        ("update_settings none", lambda: services.update_settings(user_id, {}, "claude"), ()),
        ("edit_entry kind", lambda: services.edit_entry(user_id, "goal", 1, {"x": 1}, "claude"), ()),
        ("edit_entry fields", lambda: services.edit_entry(user_id, "bodyweight", 1, {"minutes": 30}, "claude"),
         ("minutes",)),  # was notes: every kind takes them now (docs/rebirth.md, Stage 10, notes)
        ("edit_entry missing", lambda: services.edit_entry(user_id, "bodyweight", 999999, {"kg": 80}, "claude"), ()),
        ("delete_entry", lambda: services.delete_entry(user_id, "goal", 1), ()),
        ("restore_entry", lambda: services.restore_entry(user_id, "food_entry", 999999), ()),
        ("get_log", lambda: services.get_log(user_id, date="2999-01-01", days=15), ()),
        ("get_log days", lambda: services.get_log(user_id, days=15), (15,)),
        ("get_progress", lambda: services.get_progress(user_id, "Bak Squat"), ("Bak Squat",)),
        ("get_cardio lift", lambda: services.get_cardio(user_id, "Back Squat"), ("Back Squat",)),
        ("get_cardio unknown", lambda: services.get_cardio(user_id, "treadmil rnu"), ("treadmil rnu",)),
        ("find_food", lambda: services.find_food(user_id, "", limit=30), ()),
        ("find_food limit", lambda: services.find_food(user_id, "dal", limit=30), (30,)),
        ("list_exercises", lambda: services.list_exercises(user_id, "dance"), ("dance",)),
        ("by", lambda: services.log_bodyweight(user_id, {"kg": 80}, "robot"), ()),
    ]
    for name, call, entered in bad:
        r = seen.add(name, call(), *entered)
        assert "error" in r, (name, r)


def widened_lines(user_id: int) -> frozenset:
    """The plan_line of every open goal in close-call rule 2 (formatting.widen on the unrounded now and what its
    sentence stands it against, from goal_charts): the sentences that carry one more decimal. One on its line or ahead stands
    against the plan, any other against its target."""
    return frozenset(n["plan_line"] for n in services.goal_charts(user_id)["goals"]
                     if n["plan_line"] and n["vs_plan"] != "on the line"
                     and formatting.widen([n["latest"], n["target_value" if n["vs_plan"] == "behind" else "should_be_today"]],
                                          goal_service.goal_quantity(n["kind"], n["unit"])))


PLAN_FIGURES = re.compile(r"^(?P<now>.+?) now(?: against (?:the target of )?|, from )(?P<plan>.+?)(?: on the plan line today)?: ")


def assert_plan_lines_part_their_figures(seen: Seen) -> int:
    """No plan_line shows two equal figures beside a gap: where a sentence has a now figure and a plan
    figure, or the figure it came from, the two read differently (close-call rule 2 widens them apart). Returns how many it read."""
    lines = {text for _, where, text, _, _ in seen.items if where.endswith(".plan_line")}
    pairs = [m for m in (PLAN_FIGURES.match(line) for line in lines) if m]
    same = [m.string for m in pairs if m["now"] == m["plan"]]
    assert not same, same
    return len(pairs)


def every_read(seen: Seen, user_id: int, widened: bool = False):
    """Every read. widened: the log carries a widened pair (a new best's text). A rule 2 plan_line is
    widened on its own, wherever a goal carries it."""
    lines = widened_lines(user_id)
    seen.add("whoami", services.whoami(user_id))
    seen.add("get_trends", services.get_trends(user_id))
    seen.add("get_goals", services.get_goals(user_id, include_closed=True), widened=lines)
    seen.add("get_progress", services.get_progress(user_id), widened=lines)
    for name in ("Back Squat", "Deadlift", "Outdoor Run", "Treadmill Walk"):
        read = services.get_progress(user_id, name)
        # A best's text is log_lifts' words (exercise-list.md, note of 2026-11-20): a widened pair there too.
        said = frozenset(b["text"] for b in (read.get("lift") or {}).get("bests", [])) if widened else frozenset()
        seen.add(f"get_progress {name}", read, widened=lines | said)
    seen.add("get_log", services.get_log(user_id, days=14), widened=widened)
    seen.add("get_days", services.get_days(user_id))
    seen.add("get_cardio", services.get_cardio(user_id))
    for name in ("Outdoor Run", "Treadmill Walk", "Hiking"):
        seen.add(f"get_cardio {name}", services.get_cardio(user_id, name))
    seen.add("list_saved_foods", services.list_saved_foods(user_id))
    seen.add("get_routines", services.get_routines(user_id))  # routines.md decision 7
    seen.add("find_food", services.find_food(user_id, "roti"), "roti")
    seen.add("export_data", services.export_data(user_id))
    seen.add("account_empty", services.account_empty(user_id))


# ---------------------------------------------------------------- the three accounts

def test_an_empty_account(make_user):
    user = make_user(time_zone=None)
    seen = Seen()
    every_read(seen, user.id)
    refusals(seen, user.id)
    assert {"summary", "note", "message", "fix", "time_zone_note", "new_account_note"} <= seen.keys()
    seen.assert_clean()


def seeded_entered() -> set[str]:
    names = {name for name, _, _ in seed.SAVED_FOODS} | {label for _, label, _ in seed.SAVED_FOODS}
    names |= {item[0] for _, items in seed.MEALS for item in items} | {seed.SNACK}
    return names


def test_a_four_week_account(make_user):
    user = make_user(time_zone="Europe/London")
    seen = Seen()
    names = seeded_entered()   # the seed's own foods and descriptions: masked only where a call shows them
    assert "error" not in four_weeks(user.id)
    every_read(seen, user.id)
    with db.new_session() as s:
        roti = s.scalar(select(SavedFood.id).where(SavedFood.user_id == user.id, SavedFood.name == "Roti"))
        walk = s.scalar(select(CardioEntry.id).where(CardioEntry.user_id == user.id).order_by(CardioEntry.id))
        session = s.scalar(select(LiftSession.id).where(LiftSession.user_id == user.id).order_by(LiftSession.id))
        weigh_in = s.scalar(select(Bodyweight.id).where(Bodyweight.user_id == user.id).order_by(Bodyweight.id))
        waist = s.scalar(select(Measurement.id).where(Measurement.user_id == user.id, Measurement.kind == "waist")
                         .order_by(Measurement.id))
        food = s.scalar(select(FoodEntry.id).where(FoodEntry.user_id == user.id).order_by(FoodEntry.id))
    seen.add("log_lifts", services.log_lifts(user.id, {"notes": "felt strong", "sets": [
        {"exercise": "Back Squat", "weight_kg": 120, "reps": 5}] * 3 + [
        {"exercise": "Bench Press", "weight_kg": 90, "reps": 5}, {"exercise": "Bench Press", "weight_kg": 85, "reps": 6}]},
        "claude"), "felt strong")
    seen.add("log_bodyweight", services.log_bodyweight(user.id, {"kg": 78.6}, "claude"))
    seen.add("log_measurement", services.log_measurement(user.id, {"kind": "waist", "value": 86.25}, "claude"))
    seen.add("log_food", services.log_food(user.id, {"entries": [
        {"saved_food_id": roti, "servings": 3}, {"description": "Paneer tikka", "kcal": 420, "estimated": True, "portion": "1"}]},
        "claude"), "Paneer tikka", *names)
    seen.add("log_cardio", services.log_cardio(user.id, {"exercise": "Treadmill Walk", "minutes": 42.5,
                                                         "date": ago(1)}, "claude"))
    seen.add("edit cardio", services.edit_entry(user.id, "cardio_entry", walk, {"minutes": 35.5,
                                                                                "notes": "hilly"}, "web"), "hilly")
    # An edit summary quotes the set lists (rules.quote, cut at 80 characters): text T2 treats as entered.
    before = services.get_entry(user.id, "lift_session", session)["entry"]["sets"]
    quoted = lifts.sets_text([(x["exercise"], x["weight_kg"], x["reps"]) for x in before])
    seen.add("edit session", services.edit_entry(user.id, "lift_session", session, {"sets": [
        {"exercise": "Back Squat", "weight_kg": 82.5, "reps": 5}]}, "web"), quoted)
    seen.add("edit weigh-in", services.edit_entry(user.id, "bodyweight", weigh_in, {"kg": 80.25}, "web"))
    seen.add("edit measurement", services.edit_entry(user.id, "measurement", waist, {"value": 88.25}, "web"))
    seen.add("edit food", services.edit_entry(user.id, "food_entry", food, {"kcal": 310, "meal": "lunch"}, "web"))
    seen.add("delete", services.delete_entry(user.id, "food_entry", food))
    seen.add("restore", services.restore_entry(user.id, "food_entry", food))
    seen.add("set_goal", services.set_goal(user.id, {"kind": "lift", "exercise": "Deadlift", "target_value": 160,
                                                     "target_date": "2027-03-31", "text": "by spring"}, "claude"),
             "by spring")
    for g in services.get_goals(user.id)["goals"]:
        seen.add("close goal", services.set_goal(user.id, {"goal_id": g["goal_id"], "status": "hit"}, "web"))
    every_read(seen, user.id)
    refusals(seen, user.id)
    assert {"summary", "note", "text", "label", "message", "fix"} <= seen.keys()
    # The web-only reads are walked too: their notes (get_days has none), and every pace string (stage 6, E2 and E3).
    assert {"pace", "fastest_pace", "min_per_km"} <= seen.keys()
    assert {"5:54", "No Hiking logged yet."} <= seen.texts()
    assert not any(where.startswith("get_days: ") and where.endswith(".note") for _, where, *_ in seen.items)
    assert assert_plan_lines_part_their_figures(seen) >= 3   # the seed's three goals
    assert not [t for t in seen.texts() if "sample" in t.casefold()]   # decision 3
    seen.assert_clean()


def test_an_edge_case_account(make_user):
    user = make_user(time_zone="UTC", calorie_target_kcal=2000, target_sessions_per_week=3,
                     target_cardio_minutes_per_week=150, add_back_exercise_kcal=True)
    seen = Seen()
    # A zero rate: the same weight on the 4 days a rate needs, so the line through them is flat.
    for days in (30, 20, 10, 0):
        seen.add("log_bodyweight", services.log_bodyweight(user.id, {"kg": 80, "date": ago(days)}, "claude"))
    trends = seen.add("get_trends", services.get_trends(user.id))
    assert trends["bodyweight"]["rate_per_week"] == 0 and ", 0 kg a week" in trends["summary"]
    assert "+0" not in trends["summary"]
    # A day over its target and over 1,000 kcal.
    day = seen.add("log_food", services.log_food(user.id, {"entries": [
        {"description": "Biryani", "kcal": 1450}, {"description": "Kulfi", "kcal": 980, "estimated": True, "portion": "1"}]},
        "claude"), "Biryani", "Kulfi")
    assert day["day"]["remaining_kcal"] == -430 and "430 kcal over" in day["summary"] and "2,430" in day["summary"]
    # Every measurement kind, each logged twice on one day so the second replaces the first. Water and steps are kept as
    # events in a day, a total setting the day's running value (docs/rebirth.md, "What a switched entry has").
    for kind in KINDS:
        seen.add(f"log_measurement {kind}", services.log_measurement(user.id, {"kind": kind, "value": VALUES[kind]},
                                                                     "claude"))
        seen.add(f"log_measurement {kind} again", services.log_measurement(
            user.id, {"kind": kind, "value": VALUES[kind] + 1}, "claude"))
    # The kind's word from measurements.KIND_WORDS: it never repeats the unit beside the figure.
    assert {"Water 2,501 ml on Tue 10 Nov: the day's total was 2,500 ml and is now 2,501 ml.",
            "Resting heart rate 59 bpm on Tue 10 Nov. Replaced 58 bpm.",
            "Sleep 8.5 h on Tue 10 Nov. Replaced 7.5 h.",
            "Steps 12,346 on Tue 10 Nov: the day's total was 12,345 and is now 12,346."} <= seen.texts()
    assert not [t for t in seen.texts() if re.search(r"Water ml|Resting hr|Sleep hours|water ml|resting hr", t)]
    # A cardio time goal, and goals in cm and bpm.
    for minutes, days in ((31.25, 20), (30.5, 13), (29.75, 6), (29.5, 1)):
        seen.add("log_cardio", services.log_cardio(user.id, {"exercise": "Outdoor Run", "minutes": minutes,
                                                             "distance_km": 5, "date": ago(days)}, "claude"))
    seen.add("set_goal run", services.set_goal(user.id, {"kind": "cardio_best", "exercise": "Outdoor Run",
                                                         "distance_km": 5, "target_value": 27.5,
                                                         "target_date": "2027-01-31", "start_value": 32},
                                               "claude"))
    seen.add("set_goal waist", services.set_goal(user.id, {"kind": "measurement", "measurement_kind": "waist",
                                                           "target_value": 80.5, "target_date": "2027-01-31"}, "claude"))
    seen.add("set_goal resting", services.set_goal(user.id, {"kind": "measurement", "measurement_kind": "resting_hr",
                                                             "target_value": 52, "target_date": "2027-01-31"}, "claude"))
    seen.add("set_goal weight", services.set_goal(user.id, {"kind": "bodyweight", "target_value": 75.25,
                                                            "target_date": "2027-01-31"}, "claude"))
    seen.add("set_goal again", services.set_goal(user.id, {"kind": "bodyweight", "target_value": 76,
                                                           "target_date": "2027-02-28"}, "claude"))
    # A new best that prints the same as the one it beat at 1 dp: the pair widens together.
    seen.add("log_lifts first", services.log_lifts(user.id, {"date": ago(2), "sets": [
        {"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]}, "claude"))
    widened = seen.add("log_lifts widened", services.log_lifts(user.id, {"sets": [
        {"exercise": "Back Squat", "weight_kg": 100.03, "reps": 5}]}, "claude"), widened=True)
    best = next(b for b in widened["new_bests"] if b["kind"] == "estimated_max")
    assert (best["value"], best["previous"]) == (116.7, 116.67)   # 116.7016 and 116.6667, at 2 dp
    assert "116.70 kg, up from 116.67 kg" in best["text"]
    seen.add("log_cardio long", services.log_cardio(user.id, {"exercise": "Treadmill Walk", "minutes": 75.5,
                                                              "machine_kcal": 1234}, "claude"))
    seen.add("update_settings", services.update_settings(user.id, {"calorie_target_kcal": 2500,
                                                                   "target_cardio_minutes_per_week": 1500,
                                                                   "add_back_exercise_kcal": False}, "claude"))
    every_read(seen, user.id, widened=True)
    refusals(seen, user.id)
    assert {"summary", "note", "text", "label", "message", "fix", "warnings"} <= seen.keys()
    assert_plan_lines_part_their_figures(seen)
    seen.assert_clean()


def other_paths(make_user) -> Seen:
    """The branches the three accounts do not reach: replacing, duplicates, no-op edits, every kind of edit
    part, a saved food, no weigh-in, first sessions, the rate gaps, a settings no-op, a restore swap. Each sentence
    both sides give alike is held here; the ones told in other words, in the two tests after it."""
    user = make_user()
    seen = Seen()
    say = lambda name, result, *entered, **kw: seen.add(name, result, *entered, **kw)  # noqa: E731
    # No weigh-in: the cardio notes give METs; the rate-gap notes; first sessions; no new bests.
    say("cardio no weigh-in", services.log_cardio(user.id, {"exercise": "Treadmill Walk", "minutes": 30}, "claude"))
    say("cardio no weigh-in, several", services.log_cardio(user.id, {"exercise": "Outdoor Walk", "minutes": 30,
                                                                       "distance_km": 3}, "claude"))
    say("cardio duplicate", services.log_cardio(user.id, {"exercise": "Outdoor Walk", "minutes": 30,
                                                          "distance_km": 3}, "claude"))
    say("trends, one end", services.get_trends(user.id))
    say("weigh-in", services.log_bodyweight(user.id, {"kg": 80.5, "date": ago(2)}, "claude"))
    say("weigh-in replaced", services.log_bodyweight(user.id, {"kg": 81.25, "date": ago(2)}, "claude"))
    say("weigh-in duplicate", services.log_bodyweight(user.id, {"kg": 81.25, "date": ago(2)}, "claude"))
    say("trends, no latest", services.get_trends(user.id))
    first = say("first sessions", services.log_lifts(user.id, {"date": ago(1), "sets": [
        {"exercise": "Back Squat", "weight_kg": 60, "reps": 12}, {"exercise": "Pull-Up", "weight_kg": 0, "reps": 12}]},
        "claude"))
    assert "First Back Squat session: 60 kg is the mark to beat. First Pull-Up session." in first["summary"]
    same = say("no new bests", services.log_lifts(user.id, {"date": ago(1), "sets": [
        {"exercise": "Back Squat", "weight_kg": 60, "reps": 12}], "new_session": True}, "claude"))
    assert same["summary"].endswith(" No new bests.")
    added = say("lifts add", services.log_lifts(user.id, {"date": ago(1), "notes": "Felt fine", "sets": [
        {"exercise": "Back Squat", "weight_kg": 60, "reps": 12}]}, "claude"), "Felt fine")
    assert added["summary"].startswith("Added Back Squat 1 × 12 at 60 kg to the session on Mon 9 Nov. It now has 2 "
                                       "sets.")
    # An add's two refusals (gym-logging.md "Errors"), alone and at once.
    many = [{"exercise": "Back Squat", "weight_kg": 60, "reps": 12}] * 59
    say("lifts add, too many sets", services.log_lifts(user.id, {"date": ago(1), "sets": many}, "claude"))
    say("lifts add, notes too long", services.log_lifts(user.id, {"date": ago(1), "notes": "n" * 2000, "sets": [
        {"exercise": "Back Squat", "weight_kg": 60, "reps": 12}]}, "claude"))
    say("lifts add, both", services.log_lifts(user.id, {"date": ago(1), "notes": "n" * 2000, "sets": many}, "claude"))
    # Food: a saved food, its duplicate, a USDA-off search, saved foods with one deleted.
    roti = say("save_food", services.save_food(user.id, {"name": "Roti", "serving_label": "1 roti (big)",
                                                         "kcal_per_serving": 120.5, "grams_per_serving": 40},
                                               "web"), "Roti", "1 roti (big)")
    say("save_food again", services.save_food(user.id, {"name": "roti", "serving_label": "1 roti (big)",
                                                        "kcal_per_serving": 1250}, "web"), "roti", "1 roti (big)")
    dal = say("save_food dal", services.save_food(user.id, {"name": "Dal; tadka", "serving_label": "1 bowl",
                                                            "kcal_per_serving": 180}, "web"), "Dal; tadka", "1 bowl")
    say("delete saved food", services.delete_entry(user.id, "saved_food", dal["id"]))
    say("list_saved_foods", services.list_saved_foods(user.id))
    meal = {"entries": [{"saved_food_id": roti["id"], "servings": 1.5}, {"description": "dal (home)", "kcal": 180}]}
    eaten = say("log_food", services.log_food(user.id, meal, "claude"), "Roti", "dal (home)")
    say("log_food duplicate", services.log_food(user.id, meal, "claude"), "Roti", "dal (home)")
    # Every kind of edit part: a date, a cleared value, a worked-out speed, kcal confirmed, a description, an
    # activity, a no-op.
    weigh_in = services.get_log(user.id, date=ago(2))["days"][0]["weigh_in"]["id"]
    say("edit date", services.edit_entry(user.id, "bodyweight", weigh_in, {"date": ago(3)}, "web"))
    say("edit no-op", services.edit_entry(user.id, "bodyweight", weigh_in, {"kg": 81.25}, "web"))
    walk = services.get_log(user.id)["days"][0]["cardio"][-1]["id"]
    say("edit worked out", services.edit_entry(user.id, "cardio_entry", walk, {"minutes": 45.5}, "web"))
    say("edit cleared", services.edit_entry(user.id, "cardio_entry", walk, {"distance_km": None}, "web"))
    say("edit filled", services.edit_entry(user.id, "cardio_entry", walk, {"distance_km": 4, "avg_hr": 118}, "web"))
    waist = services.log_measurement(user.id, {"kind": "waist", "value": 84.25}, "claude")["id"]
    say("edit same print", services.edit_entry(user.id, "measurement", waist, {"value": 84.34}, "web"))
    say("replace same print", services.log_measurement(user.id, {"kind": "waist", "value": 84.26}, "claude"))
    say("edit activity", services.edit_entry(user.id, "cardio_entry", walk, {"exercise": "Hiking",
                                                                             "machine_kcal": 1500}, "web"))
    guess = services.log_food(user.id, {"entries": [{"description": "poha", "kcal": 250, "estimated": True, "portion": "1"}]},
                              "claude")["ids"][0]
    say("edit confirmed", services.edit_entry(user.id, "food_entry", guess, {"kcal": 250}, "web"))
    say("edit description", services.edit_entry(user.id, "food_entry", guess, {"description": "poha (2 cups)"},
                                                 "web"), "poha", "poha (2 cups)")
    # A restore that swaps two weigh-ins of one day; a settings no-op.
    say("weigh-in today", services.log_bodyweight(user.id, {"kg": 80}, "claude"))
    replaced = say("weigh-in today again", services.log_bodyweight(user.id, {"kg": 79.75}, "claude"))
    say("restore swap", services.restore_entry(user.id, "bodyweight", replaced["replaced"]["id"]))
    say("settings no-op", services.update_settings(user.id, {"time_zone": "UTC"}, "claude"))
    say("settings no-op again", services.update_settings(user.id, {"time_zone": "UTC"}, "claude"))
    # A routine (routines.md): saved, replaced, the same again, deleted and brought back, the cap, and the three
    # refusals by id. Its name is the person's own text.
    push = [{"exercise": "Bench Press", "sets": 3, "reps": 8, "weight_kg": 62.5}, {"exercise": "Dip", "sets": 3,
                                                                                    "reps": 10, "weight_kg": 0}]
    routine = say("save_routine", services.save_routine(user.id, {"name": "Push day", "lifts": push}, "claude"),
                  "Push day")
    say("save_routine replaced", services.save_routine(user.id, {"name": "Push day", "lifts": push[:1]}, "claude"),
        "Push day")
    say("save_routine same", services.save_routine(user.id, {"name": "Push day", "lifts": push[:1]}, "claude"),
        "Push day")
    say("delete routine", services.delete_entry(user.id, "routine", routine["id"]))
    say("save_routine back", services.save_routine(user.id, {"name": "Push day", "lifts": push}, "claude"),
        "Push day")
    say("routine undo", services.restore_entry(user.id, "routine", routine["id"], "claude", undo_edit=True))
    say("routine edit", services.edit_entry(user.id, "routine", routine["id"], {"name": "x"}, "claude"))
    say("routine live", services.restore_entry(user.id, "routine", routine["id"], "claude"))
    for n in range(19):
        services.save_routine(user.id, {"name": f"Day {n}", "lifts": push[1:]}, "claude")
    say("routine cap", services.save_routine(user.id, {"name": "One more", "lifts": push}, "claude"), "One more")
    # The program (routines-and-programs.md C5c): saved, replaced over two blocks, the same again, its delete's preview,
    # deleted and brought back, the three refusals by id, and a save refused on every check. Its name is the person's
    # own text, and get_routines below reads it.
    ppl = {"name": "PPL", "blocks": [{"weeks": 8, "days": [{"weekday": "monday", "routine": "Push day"}]}]}
    plan = say("save_program", services.save_program(user.id, ppl, "claude"), "PPL")
    split = {**ppl, "blocks": [{"weeks": 4, "days": ppl["blocks"][0]["days"]},
                               {"weeks": 1, "days": [{"weekday": "friday", "routine": "Day 1"}]}]}
    say("save_program replaced", services.save_program(user.id, split, "claude"), "PPL", "Day 1")
    say("save_program same", services.save_program(user.id, split, "claude"), "PPL")
    say("program preview", services.delete_entry(user.id, "program", plan["id"], "claude"), "PPL", "Day 1")
    say("delete program", services.delete_entry(user.id, "program", plan["id"]), "PPL", "Day 1")
    say("save_program back", services.save_program(user.id, ppl, "claude"), "PPL")
    say("program undo", services.restore_entry(user.id, "program", plan["id"], "claude", undo_edit=True))
    say("program edit", services.edit_entry(user.id, "program", plan["id"], {"name": "x"}, "claude"))
    say("program live", services.restore_entry(user.id, "program", plan["id"], "claude"))
    say("save_program refused", services.save_program(user.id, {
        "name": "PPL", "start_on": "2099-01-05", "blocks": [{"weeks": 60, "days": [
            {"weekday": "weds", "routine": "pul day"}, {"weekday": "monday", "routine": "pul day"},
            {"weekday": "Monday", "routine": "Push day"}]}]}, "claude"), "pul day", "weds", 60)
    every_read(seen, user.id)
    texts_seen = seen.texts()
    assert any(t.startswith("Added Back Squat 1 × 12 at 60 kg to the session on ") for t in texts_seen)
    assert "The session on Mon 9 Nov has 2 sets. 59 more would make 61, and a session holds at most 60." in texts_seen
    assert "The session's notes would be 2,010 characters, and the most is 2,000." in texts_seen
    assert "Roti" in str(roti["summary"]) and ", 40 g a serving." in roti["summary"]
    assert "1 saved food, 1 deleted." in texts_seen
    assert ("Cardio entry changed: distance set to 4 km. heart rate set to 118 bpm. speed set to 5.3 km/h, worked out from "
            "distance and minutes.") in texts_seen   # filled where it was empty: never Python's None
    assert "Brought back and replaced Push day: Bench Press 3 × 8 at 62.5 kg and Dip 3 × 10 at 0 kg." in texts_seen
    assert "This account holds 20 routines, the most it keeps." in texts_seen
    assert any(t.startswith("Waist 84.26 cm on ") and t.endswith(" Replaced 84.34 cm.") for t in texts_seen)
    assert {"summary", "note", "maintenance_note"} <= seen.keys()
    seen.assert_clean()
    return seen


def test_the_other_paths(make_user):
    """An edit says the same sentences for a weigh-in and a measurement as for every other kind (entries._edit)."""
    texts_seen = other_paths(make_user).texts()
    # The program's last save is undone there (docs/rebirth.md, "What a switched entry has"): back to 4 weeks and 1.
    assert any(t.startswith("PPL, week 1 of 5. Today is a rest day. Next: Push day on Mon 16 Nov.") for t in texts_seen)
    assert "Weigh-in: nothing changed. Every value given is already stored." in texts_seen
    assert "Measurement changed: value from 84.25 cm to 84.34 cm." in texts_seen
    # As /mcp and the day page send it, a weigh-in is a reading: it takes no other's place (docs/rebirth.md, "What a
    # switched entry has"), so there is no sentence of one replaced.
    user = make_user()
    for kg in (80.5, 81.25):
        out = services.log_bodyweight(user.id, {"kg": kg, "date": ago(2), "mode": "reading"}, "claude")
        assert (out["replaced"], out["summary"]) == (None, f"Weigh-in {kg} kg on Sun 8 Nov.")
    assert [r["kg"] for r in services.get_log(user.id, date=ago(2))["days"][0]["readings"]] == [80.5, 81.25]


def test_the_walk_finds_nested_texts():
    result = {"summary": "a", "goals": [{"note": "b", "label": "c", "plan_line": "h"}],
              "errors": [{"message": "d", "fix": "e"}], "warnings": ["f", "g"], "how": "not read"}
    assert sorted((surface, text) for surface, _, text in texts(result)) == [
        (tr.MESSAGE, "d"), (tr.MESSAGE, "e"), (tr.MESSAGE, "f"), (tr.MESSAGE, "g"),
        (tr.SUMMARY, "a"), (tr.SUMMARY, "b"), (tr.SUMMARY, "c"), (tr.SUMMARY, "h")]


def test_a_widened_set_widens_only_its_own_texts():
    seen = Seen()
    seen.add("goals", {"summary": "Down 0.10 kg.", "goals": [{"plan_line": "80.10 kg now."}]},
             widened=frozenset({"80.10 kg now."}))
    assert [line.split(" [")[0] for line in seen.findings()] == ["goals: result.summary"]


def test_every_plan_line_form(make_user, monkeypatch):
    """Each plan_line template of section E1, from real goals on the fixed day: ahead, on the line, short of it
    (what is left and by when, the owner's word, 28 December 2026), close-call rule 2 (widened, that sentence alone), after the target date (off the line and at the target), and a
    cardio time in both forms.
    Each goal is set on its start day, so its plan line today is its start; a second entry then moves now."""
    user = make_user(time_zone="UTC")
    seen = Seen()
    say = lambda name, result, *entered, **kw: seen.add(name, result, *entered, **kw)  # noqa: E731
    early = NOW - timedelta(days=10)
    monkeypatch.setattr(db, "utcnow", lambda: early)       # a waist goal whose date passes before the fixed day
    say("waist", services.log_measurement(user.id, {"kind": "waist", "value": 90}, "claude"))
    say("waist goal", services.set_goal(user.id, {"kind": "measurement", "measurement_kind": "waist",
                                                  "target_value": 85, "target_date": ago(5)}, "claude"))
    say("hips", services.log_measurement(user.id, {"kind": "hips", "value": 95}, "claude"))
    say("hips goal", services.set_goal(user.id, {"kind": "measurement", "measurement_kind": "hips",
                                                 "target_value": 90, "target_date": ago(5)}, "claude"))
    monkeypatch.setattr(db, "utcnow", lambda: NOW)
    say("waist now", services.log_measurement(user.id, {"kind": "waist", "value": 88}, "claude"))
    say("hips now", services.log_measurement(user.id, {"kind": "hips", "value": 90.02}, "claude"))  # at the target
    # Body weight: 80.14 now against a start of 80.08, both 80.1 kg at 1 dp, said as weighed. 5.14 kg to 75.
    say("weigh-in", services.log_bodyweight(user.id, {"kg": 80.08}, "claude"))
    say("weight goal", services.set_goal(user.id, {"kind": "bodyweight", "target_value": 75,
                                                   "target_date": "2027-01-31"}, "claude"))
    say("weigh-in again", services.log_bodyweight(user.id, {"kg": 80.14}, "claude"))
    # A lift on the line: its start day, nothing since.
    say("squat", services.log_lifts(user.id, {"sets": [{"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]},
                                    "claude"))
    say("squat goal", services.set_goal(user.id, {"kind": "lift", "exercise": "Back Squat", "target_value": 130,
                                                  "target_date": "2027-01-31"}, "claude"))
    # Resting heart rate, behind: 66 now against a start of 64.
    say("resting", services.log_measurement(user.id, {"kind": "resting_hr", "value": 64}, "claude"))
    say("resting goal", services.set_goal(user.id, {"kind": "measurement", "measurement_kind": "resting_hr",
                                                    "target_value": 58, "target_date": "2027-01-31"}, "claude"))
    say("resting again", services.log_measurement(user.id, {"kind": "resting_hr", "value": 66}, "claude"))
    # Two cardio times. Treadmill Run: 30:00 at the start, 29:42 now. Outdoor Run, rule 2: 10.01 km in 60.1 min
    # is 30.02 min for 5 km (30:01.2), then 15.01 km in 90.1 min is 30.01 (30:00.6): both 30:01 at whole seconds.
    say("treadmill", services.log_cardio(user.id, {"exercise": "Treadmill Run", "minutes": 30, "distance_km": 5},
                                         "claude"))
    say("treadmill goal", services.set_goal(user.id, {"kind": "cardio_best", "exercise": "Treadmill Run",
                                                      "distance_km": 5, "target_value": 27,
                                                      "target_date": "2027-01-31"}, "claude"))
    say("treadmill again", services.log_cardio(user.id, {"exercise": "Treadmill Run", "minutes": 29.7,
                                                         "distance_km": 5}, "claude"))
    say("run", services.log_cardio(user.id, {"exercise": "Outdoor Run", "minutes": 60.1, "distance_km": 10.01},
                                   "claude"))
    say("run goal", services.set_goal(user.id, {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5,
                                                "target_value": 27, "target_date": "2027-01-31"}, "claude"))
    say("run again", services.log_cardio(user.id, {"exercise": "Outdoor Run", "minutes": 90.1, "distance_km": 15.01},
                                         "claude"))
    every_read(seen, user.id)
    lines = [g["plan_line"] for g in services.get_goals(user.id)["goals"]]
    assert lines == [
        "88 cm now, from 90 cm: 3 cm to go. The date was Thu 5 Nov.",
        "90 cm now, at the target.",
        "80.14 kg now, from 80.08 kg: 5.1 kg to go by Sun 31 Jan 2027.",
        "On the plan line today, at 116.7 kg.",
        "66 bpm now, from 64 bpm: 8 bpm to go by Sun 31 Jan 2027.",
        "29:42 now against 30:00 on the plan line today: 18 seconds ahead.",
        "30:00.6 now against 30:01.2 on the plan line today: 0.6 seconds ahead."]
    assert widened_lines(user.id) == {lines[6]}   # only the rule 2 sentence is widened
    assert set(lines) <= seen.texts()
    assert assert_plan_lines_part_their_figures(seen) == 5
    seen.assert_clean()


def test_a_bpm_rule_2_sentence_is_widened_alone(make_user, monkeypatch):
    """Resting heart rate 61 against a plan line of 60.5, on the way up: both print 61 bpm, the gap is real, so the sentence says
    "61.0 bpm". Its trailing zero passes only because that sentence alone is widened. One short of its line stands against its
    target alone, 64 against 62, and is not widened."""
    user, up = make_user(time_zone="UTC"), make_user(time_zone="UTC")
    seen = Seen()
    monkeypatch.setattr(db, "utcnow", lambda: NOW - timedelta(days=10))
    seen.add("resting", services.log_measurement(user.id, {"kind": "resting_hr", "value": 64}, "claude"))
    seen.add("resting goal", services.set_goal(user.id, {"kind": "measurement", "measurement_kind": "resting_hr",
                                                         "target_value": 62, "target_date": ago(-30)}, "claude"))
    seen.add("resting up", services.log_measurement(up.id, {"kind": "resting_hr", "value": 60}, "claude"))
    seen.add("resting goal up", services.set_goal(up.id, {"kind": "measurement", "measurement_kind": "resting_hr",
                                                          "target_value": 62, "target_date": ago(-30)}, "claude"))
    monkeypatch.setattr(db, "utcnow", lambda: NOW)
    seen.add("resting up now", services.log_measurement(up.id, {"kind": "resting_hr", "value": 61}, "claude"))
    every_read(seen, user.id)
    assert widened_lines(user.id) == set() and "64 bpm now: 2 bpm to go by Thu 10 Dec." in seen.texts()
    every_read(seen, up.id)
    line = "61.0 bpm now against 60.5 bpm on the plan line today: 0.5 bpm ahead."  # 2 bpm over 40 days, 10 of them gone
    assert widened_lines(up.id) == {line} and line in seen.texts()
    assert [f.rule for f in tr.check(line, tr.SUMMARY)] == [tr.TRAILING_ZERO]   # unwidened, "61.0" is caught
    seen.assert_clean()


def test_a_dirty_text_is_caught():
    """The checks are live: a summary of today's kind fails them."""
    seen = Seen()
    seen.add("old", {"summary": "2026-11-10: Back Squat 3 × 5 @ 80 kg; New bests: 81.67 kg (was 70 kg).",
                     "note": "Replaced the weigh-in (id 12)."})
    rules = {line.split(" [")[1].split("] ")[1].split(":")[0] for line in seen.findings()}
    assert {"iso_date", "at_or_ampersand", "semicolon", "brackets", "id"} <= rules


def test_the_import(make_user):
    """import_entries: the preview, written and run-again summaries, every note, every whole-call refusal and
    a battery of refused rows, through the same two surfaces."""
    from sqlalchemy import insert

    from app.models import IMPORTED
    from app.services import imports

    user = make_user(time_zone="UTC")
    seen = Seen()
    # kg, km and cm unless a call names its units: the defaults the service had before the fix round on 7e95ee9.
    # A write is of rows shown: its preview first, then the preview's token (docs/rebirth.md, Stage 9, package P1).
    def imp(rows, dry=False, **units):
        sent = {"rows": rows, "weight_unit": "kg", "distance_unit": "km", "length_unit": "cm", **units}
        return services.import_entries(user.id, {**sent, "dry_run": True}, "claude") if dry else brought_in(user.id, sent)
    services.log_bodyweight(user.id, {"kg": 79, "date": ago(5)}, "web")
    rows = [{"kind": "bodyweight", "date": ago(400), "weight": 176.8}, {"kind": "bodyweight", "date": ago(5), "weight": 180},
            {"kind": "bodyweight", "date": ago(1), "weight": 179.5},
            {"kind": "measurement", "date": ago(1), "measurement_kind": "waist", "value": 33.5},
            {"kind": "measurement", "date": ago(1), "measurement_kind": "steps", "value": 12345},
            {"kind": "lift_session", "date": ago(1), "sets": [{"exercise": "Deadlift", "weight": 315, "reps": 5,
                                                              "times": 3}]},
            {"kind": "food_entry", "date": ago(1), "entries": [{"description": "Breakfast from the old app", "kcal": 1250,
                                                                "meal": "breakfast"}]},
            {"kind": "cardio_entry", "date": ago(1), "exercise": "Outdoor Run", "minutes": 30.5, "distance": 3.1}]
    units = {"weight_unit": "lb", "distance_unit": "mi", "length_unit": "in"}
    entered = ("Breakfast from the old app",)
    preview = seen.add("import preview", imp(rows, True, **units), *entered)
    assert "Every body size is 85.1 cm." in preview["summary"] and "longest distance" in preview["summary"]
    written = seen.add("import", imp(rows, **units), *entered)
    assert written["summary"].startswith("Imported 7 of 8 rows")
    seen.add("import again", imp(rows, **units), *entered)
    seen.add("import one again", imp(rows[2:3], **units))
    seen.add("import no weigh-in", services.import_entries(
        make_user(time_zone="UTC").id, {"rows": rows[7:], "distance_unit": "km"}, "claude"))
    # The fix round on 7e95ee9: a unit is never assumed. Every unit missing, then one.
    for name, data in (("import missing units", {"rows": rows}),
                       ("import missing a unit", {"rows": rows, "weight_unit": "lb", "length_unit": "in"})):
        missing = seen.add(name, services.import_entries(user.id, data, "claude"))
        assert missing["error"] == "missing_unit", missing
    bad = [{"kind": "lift_session", "date": ago(n % 600 + 2), "sets": [
        {"exercise": "Squat (Barbell)", "weight": 1000, "reps": 31, "times": 25}, {"exercise": "", "weight": "x"},
        {"exercise": "Deadlift", "weight_kg": 100, "reps": 2.5}]} for n in range(60)]
    bad += [{"kind": "weight", "date": ago(1)}, "not a row", {"kind": "bodyweight", "weight": 80},
            {"kind": "bodyweight", "date": "2026-03-01T07:12", "weight": 80},
            {"kind": "bodyweight", "date": "2999-01-01", "weight": 1234.5, "kg": 80},
            {"kind": "bodyweight", "date": "2020-01-01", "weight": "heavy"},
            {"kind": "bodyweight", "date": "soon"},
            {"kind": "measurement", "date": ago(1), "measurement_kind": "wasit", "value": 80},
            {"kind": "measurement", "date": ago(1), "measurement_kind": "steps", "value": 8000.5},
            {"kind": "food_entry", "date": ago(1), "entries": []},
            {"kind": "food_entry", "date": ago(1), "entries": [{"description": "feast", "kcal": 5000.6, "meal": "brunch"},
                                                               {"description": "y", "kcal": 1}, "z",
                                                               {"description": "w", "kcal": 1, "meal": "snack",
                                                                "saved_food_id": 1}]},
            {"kind": "cardio_entry", "date": ago(1), "exercise": "Treadmil Rnu", "minutes": 601, "avg_hr": 120.5},
            {"kind": "cardio_entry", "date": ago(1), "exercise": "Outdoor Run", "minutes": 30, "distance": 5,
             "speed": 30},   # was "speed_kmh": 30: the import's field is speed now
            {"kind": "cardio_entry", "date": ago(1), "exercise": "Outdoor Run", "minutes": 1, "distance": 300}]
    seen.add("import refused rows", imp(bad, True), "Squat (Barbell)", "x", "weight", "not a row", "2026-03-01T07:12",
             "kg", "heavy", "soon", "wasit", 8000.5, "feast", 5000.6, "brunch", "weight_kg", "Treadmil Rnu", 120.5,
             "saved_food_id", 1234.5, 2.5)
    for n in range(1, 61):
        services.log_measurement(user.id, {"kind": "resting_hr", "value": 60, "date": ago(n + 10)}, "web")
    # The fix round: refusals in the call's units, more than 60 set items, a year-1 timestamp, repeated rows,
    # a partly matched food row.
    seen.add("import units refused", imp([
        {"kind": "bodyweight", "date": ago(1), "weight": 1000},
        {"kind": "lift_session", "date": ago(1), "sets": [{"exercise": "Back Squat", "weight": 1200, "reps": 5}]},
        {"kind": "cardio_entry", "date": ago(1), "exercise": "Outdoor Run", "minutes": 600, "distance": 400},
        {"kind": "cardio_entry", "date": ago(2), "exercise": "Outdoor Run", "minutes": 30, "distance": 3, "speed": 12},
        {"kind": "cardio_entry", "date": ago(3), "exercise": "Outdoor Run", "minutes": 1, "distance": 100},
        {"kind": "cardio_entry", "date": ago(4), "exercise": "Outdoor Run", "minutes": 30, "speed": 40},
        {"kind": "measurement", "date": ago(1), "measurement_kind": "waist", "value": 200},
        {"kind": "lift_session", "date": ago(1), "sets": [{"exercise": "Deadlift", "weight": 100, "reps": 5}] * 61},
        {"kind": "bodyweight", "date": "0001-01-01T00:00:00Z", "weight": 80}], True,
        weight_unit="lb", distance_unit="mi", length_unit="in"), 1000, 1200, 400, 200, 12, 40, 100)
    twice = [{"kind": "lift_session", "date": ago(20), "sets": [{"exercise": "Deadlift", "weight": 100, "reps": 5}]}] * 2
    seen.add("import repeats preview", imp(twice, True))
    seen.add("import repeats", imp(twice))
    seen.add("import repeats again", imp(twice))
    part = [{"kind": "food_entry", "date": ago(21), "entries": [
        {"description": "Oats", "kcal": 350, "meal": "breakfast"}, {"description": "Dal", "kcal": 500, "meal": "lunch"}]}]
    imp([{"kind": "food_entry", "date": ago(21), "entries": [part[0]["entries"][0]]}])
    with db.session_scope() as s:
        for e in s.scalars(select(FoodEntry).where(FoodEntry.user_id == user.id, FoodEntry.date == TODAY - timedelta(21))):
            e.deleted_at = NOW
    seen.add("import part preview", imp(part, True), "Oats", "Dal")
    seen.add("import part", imp(part), "Oats", "Dal")
    # Fix round 2: fixes in the call's unit, bounds moved inward, a speed with its unit on a km call, rows already
    # there named beside the food entries' sentence, and a partly matched food row on a held day.
    seen.add("import units fixes", imp([
        {"kind": "bodyweight", "date": ago(1), "weight": "heavy"},
        {"kind": "bodyweight", "date": ago(2), "weight": 44.09},
        {"kind": "measurement", "date": ago(1), "measurement_kind": "waist", "value": "big"},
        {"kind": "cardio_entry", "date": ago(1), "exercise": "Outdoor Run", "minutes": 30, "distance": "far"},
        {"kind": "cardio_entry", "date": ago(2), "exercise": "Outdoor Run", "minutes": 30, "speed": "fast"},
        {"kind": "cardio_entry", "date": ago(3), "exercise": "Outdoor Run", "minutes": 30, "speed": 37.3}], True,
        weight_unit="lb", distance_unit="mi", length_unit="in"), "heavy", 44.09, "big", "far", "fast", 37.3)
    imp([{"kind": "food_entry", "date": ago(22), "entries": [part[0]["entries"][0]]},
         {"kind": "bodyweight", "date": ago(22), "weight": 80}])
    with db.session_scope() as s:
        for e in s.scalars(select(FoodEntry).where(FoodEntry.user_id == user.id, FoodEntry.date == TODAY - timedelta(22))):
            e.deleted_at = NOW
    beside = [{**part[0], "date": ago(22)}, {"kind": "bodyweight", "date": ago(22), "weight": 80}]
    assert "1 row was already there." in seen.add("import beside", imp(beside), "Oats", "Dal", 80)["summary"]
    services.log_food(user.id, {"date": ago(23), "entries": [part[0]["entries"][0]]}, "web")
    held = [{**part[0], "date": ago(23)}]
    seen.add("import held part preview", imp(held, True), "Oats", "Dal")
    seen.add("import held part", imp(held), "Oats", "Dal")
    # Import pass B: a speed out of range on a km call carries its unit, and refused rows are named rows beside the
    # food entries' sentence.
    km = seen.add("import km speed", imp([{"kind": "cardio_entry", "date": ago(1), "exercise": "Outdoor Run",
                                           "minutes": 30, "speed": 70}], True), 70)
    assert km["failed"][0]["message"] == "Row 1: speed 70 km/h is outside 0.1 to 60 km/h."
    imp([{"kind": "food_entry", "date": ago(24), "entries": [part[0]["entries"][0]]}])
    with db.session_scope() as s:
        for e in s.scalars(select(FoodEntry).where(FoodEntry.user_id == user.id, FoodEntry.date == TODAY - timedelta(24))):
            e.deleted_at = NOW
    refused = [{**part[0], "date": ago(24)}, {"kind": "bodyweight", "date": ago(24), "weight": 1000}]
    assert "1 row was refused." in seen.add("import beside refused", imp(refused), "Oats", "Dal", 1000)["summary"]
    seen.add("import held days", imp([{"kind": "measurement", "date": ago(n + 10), "measurement_kind": "resting_hr",
                                       "value": 61} for n in range(1, 61)], True))
    for data, *values in (
            ({"rows": rows * 26}, ), ({"rows": []}, ),
            ({"rows": [{"kind": "lift_session", "date": ago(1), "sets": [{}] * 60}] * 17}, ),
            ({"rows": rows, "weight_unit": "stone"}, "stone"), ({"rows": rows, "weight_units": "lb"}, "weight_units"),
            ({"rows": rows, "dry_run": "maybe"}, "maybe")):
        r = seen.add("import refused", services.import_entries(user.id, data, "claude"), *values)
        assert "error" in r, r
    seen.add("import by", services.import_entries(user.id, {"rows": rows}, "robot"))
    seen.add("import no zone", services.import_entries(make_user().id, {"rows": rows}, "claude"))
    full_user = make_user(time_zone="UTC")
    assert "error" not in four_weeks(full_user.id)
    seen.add("import beside four weeks", services.import_entries(full_user.id, {"rows": rows}, "claude"))
    with db.session_scope() as s:
        s.execute(insert(FoodEntry), [
            {"id": new_id, "revision": 1, "zone": "UTC", "user_id": user.id, "date": TODAY, "meal": "snack",
             "description": "x", "kcal": 1, "source": "you_said", "estimated": False, "logged_by": IMPORTED,
             "dedupe_key": "k", "created_at": NOW - timedelta(hours=2), "updated_at": NOW}
            for new_id in weight_store.allocate_many(s, "food_entry", imports.IMPORT_LIMIT)])
    # 50,000 rows in 24 hours, and a yes past it is accepted and written later (docs/rebirth.md, Stage 9, P6 package C).
    over = seen.add("import over the limit, preview", imp(rows[:1], True))
    assert "on a yes, Spotter writes what fits now and the rest by itself later" in over["note"]
    limited = seen.add("import over the limit", imp(rows[:1]))
    assert limited["accepted"] is True and "error" not in limited
    seen.assert_clean()
