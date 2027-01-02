"""Which days count, and what is said of them: one source of the days of food, and one of the days trained, for every answer
and page (contract figures-phase-1, 1p, "Days" and "Comparisons"). Made-up records in the switched stores, most of them read
through the app's own MCP endpoint and pages. No network, no clock but the test's."""
import re
from datetime import date, datetime, timezone

import pytest

from app import agent_text, day_rules, db, mcp_schemas, shape_store
from app.models import User
from app.services import days, page_reads, trends, wants
from tests import signed_in
from tests.test_day_page import words
from tests.test_day_people import PEOPLE, crosses_zones, never_says, one_entry, steady
from tests.test_day_people import nothing as says_nothing
from tests.test_figures_compared import counts, says
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BENCH, SQUAT, RUN = "Bench Press", "Back Squat", "Outdoor Run"


@pytest.fixture
def send(site):
    """An assistant's calls through the app's own MCP endpoint, with the pages, the person's record and the clock."""
    client, token, uid, clock = site

    def sent(function, **arguments):
        return ok(call(client, token, function, **arguments))
    sent.uid, sent.clock, sent.record = uid, clock, Diary(uid)
    sent.page = lambda path: words(client.get(path))
    sent.markup = lambda path: client.get(path).text
    sent.said = lambda *show, **more: [" ".join(r["says"]) for r in sent("get_figures", show=list(show), **more)["results"]]
    return sent


def said_on(send, back, *show):
    """What an answer says of one day."""
    return " ".join(send.said(*show, from_date=ago(back).isoformat(), to_date=ago(back).isoformat()))


def told(send, state, *back, about="training"):
    for n in back:
        send("log", kind="day", date=ago(n).isoformat(), details={"about": about, "state": state})


# ================================================================ food: one source of the days of every average

# {days back: kcal}, {days back: what was said}, and the average of the last 7 days with the days it is over.
FED = {n: 2000 for n in range(1, 7)}
NOT_3 = {n: kcal for n, kcal in FED.items() if n != 3}
STORIES = {
    "all of them": (FED, {}, (2000, 6)),
    "only part of one": ({**FED, 3: 400}, {3: "part"}, (2000, 5)),
    "food on a day of nothing eaten": ({**FED, 3: 400}, {3: "nothing"}, (2000, 5)),
    "nothing eaten on one": (NOT_3, {3: "nothing"}, (1667, 6)),
    "one said to be all, with none logged": (NOT_3, {3: "all"}, (2000, 5)),
    "a week with 5 days said to be whole": ({**FED, 4: 3500, 5: 3500, **{n: 2000 for n in range(7, 11)}},
                                           {n: "all" for n in range(6, 11)}, (2000, 4)),
    "today said to be of nothing": (FED, {0: "nothing"}, (1714, 7)),
    "nothing eaten, and no more than that": ({}, {3: "nothing"}, (0, 1)),
}
LEFT_OUT = {"only part of one": 1, "food on a day of nothing eaten": 1, "a week with 5 days said to be whole": 2}


@pytest.mark.parametrize("story", STORIES)
def test_every_reader_averages_the_same_days_of_food(send, story):
    eaten, said, want = STORIES[story]
    for n, kcal in eaten.items():
        send.record.eat(ago(n), kcal)
    for n in (8, 40, 90, 100):
        send.record.lift(ago(n), (BENCH, 60, 5))
    send.record.save()
    for n, state in said.items():
        told(send, state, n, about="food")
    average, over = want
    calories = send("get_trends")["calories"]
    assert (calories["avg_7d"], calories["days_logged_7d"]) == want
    week = {"from_date": ago(6).isoformat(), "to_date": DAY.isoformat()}
    for area, total, column in (("food", "per_day", "kcal_per_day"), ("days", "avg", "kcal_avg")):
        out = send("get_data", area=area, totals={"kcal": [total]}, **week)
        assert (dict(zip(out["totals"]["columns"], out["totals"]["values"]))[column], out["days_logged"]) == want, area
        assert ("of food that may not be whole." in out.get("note", "")) is (story in LEFT_OUT), area
    line = send.said("food", over="1w")[0]
    assert (f"{average:,} kcal a day on average, over {over} logged days" if over > 1 else f"{average} kcal on") in line
    food = signed_in.panel(send.markup("/progress"), "Eaten a day")
    assert signed_in.text(food).startswith("Eaten a day 7-day average ")
    assert signed_in.text(food.find_all("p", "big")[0]) == f"{average:,} kcal"
    month = signed_in.row(food, "4-week average")
    assert signed_in.facts(month)["Logged in 7 days"] == f"{over} {'day' if over == 1 else 'days'}"
    says = signed_in.facts(month).get("Left out", "")
    assert ("that may not be whole" in says) is (story in LEFT_OUT)
    if n := LEFT_OUT.get(story):
        named = f"{n} {'day' if n == 1 else 'days'}"
        assert f"leaves out {named} of food that may not be whole." in line
        assert f"without {named} that may not be whole" in send("get_trends")["summary"]
        assert says == f"{named} that may not be whole"
    same = send("get_progress", exercise=BENCH)["lift"]["same_weeks"]
    if story != "a week with 5 days said to be whole":  # whose 12 weeks hold 4 days more
        assert (same["kcal_average"], same["kcal_days_logged"]) == want


def test_a_day_of_nothing_with_food_on_it_is_left_out_and_named_and_never_counted():
    logged, said = {ago(3), ago(2), DAY}, {ago(3): "nothing", ago(5): "all", ago(1): "nothing"}
    assert day_rules.food_days(logged, said, DAY) == {ago(2), ago(1)}
    assert day_rules.left_out(logged, said, DAY) == {
        ago(5): "nothing logged", ago(3): "food logged on a day said to be of nothing eaten", DAY: "not over yet"}
    assert day_rules.not_over(DAY, {DAY: "nothing"}) == day_rules.not_over(DAY, {DAY: "all"}) == set()


def test_maintenance_names_the_day_of_nothing_that_holds_food(send):
    for n in range(1, 21):
        send.record.eat(ago(n), 2000 if n != 3 else 400)
    steady(send.record)
    told(send, "nothing", 3, about="food")
    held = send("get_trends")["maintenance"]
    assert (held["kcal"], held["days_logged"]) == (2000, 19)
    assert held["left_out"] == [{"why": "food logged on a day said to be of nothing eaten", "days": [ago(3).isoformat()]}]


def test_all_the_food_with_none_logged_is_not_known_on_the_page_and_in_the_answer(send):
    now, send.clock[0] = send.clock[0], datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    send("update_settings", calorie_target_kcal=2000, protein_target_g=120)
    send.clock[0] = now
    send.record.eat(ago(2), 500)
    send.record.save()
    told(send, "all", 1, 2, about="food")
    unknown, eaten = (send("get_log", date=ago(n).isoformat())["days"][0]["food"] for n in (1, 2))
    assert unknown["not_known"] == ["total_kcal"] and unknown["total_kcal"] == 0
    assert "remaining_kcal" not in unknown and "net_kcal" not in unknown
    assert [unknown["macros"]["protein"].get(key) for key in ("target_g", "left_g")] == [120, None]
    assert "not_known" not in eaten and eaten["remaining_kcal"] == 1500
    page = send.markup(f"/day/{ago(1)}")
    assert signed_in.text(signed_in.panel(page, "Eaten")) == "Eaten Not known Target 2,000 kcal"
    said = signed_in.panel(page, "Also logged")
    assert signed_in.rows(said) == {"Food": "all food logged"}
    assert "No food is logged that day, so its calories are not known." in [signed_in.text(p) for p in said.find_all("p")]
    assert "kcal left" not in signed_in.text(signed_in.main(page)) and signed_in.panel(page, "Body weight") is None
    assert "a weigh-in" in signed_in.text(signed_in.row(page, "More"))  # named as not logged
    assert "all of it was said to be logged and none is" in said_on(send, 1, "food")
    assert send("get_trends")["calories"]["days_logged_7d"] == 1


def test_nothing_eaten_is_a_figure_of_0_that_was_said(send):
    told(send, "nothing", 1, about="food")
    assert send.said("food", over="4w") == ["Food: 0 kcal on 16 Dec, the one day logged in these 4 weeks."]
    assert said_on(send, 1, "food") == "Food: 0 kcal, as nothing was eaten."
    assert "Eaten Nothing eaten" in send.page(f"/day/{ago(1)}")
    assert "No food" not in send("get_trends")["summary"]
    rows = send("get_data", area="days", fields=["date", "kcal"], from_date=ago(2).isoformat(), to_date=ago(1).isoformat())
    assert [ago(1).isoformat(), 0] in rows["rows"]


def test_none_logged_is_said_only_where_none_was(send):
    for month in (11, 12):
        send.record.eat(date(2026, month, 15), 900)
    send.record.save()
    for day in ("2026-11-15", "2026-12-15"):
        send("log", kind="day", date=day, details={"about": "food", "state": "part"})
    for line in send.said("food this month vs last month", "food"):
        assert "none logged" not in line and "No food logged" not in line
    assert "leaves out 2 days of food that may not be whole." in send.said("food this month vs last month")[0]
    food = signed_in.panel(send.markup("/progress"), "Eaten a day")
    assert signed_in.text(food.find_all("p", "big")[0]) == "No average"
    assert "Food only on 1 day that may not be whole." in [signed_in.text(p) for p in food.find_all("p", "note")]
    assert "No food logged" not in signed_in.text(food)
    assert "Food: logged on 1 day of the last 28, and no average of it" in send("get_trends")["summary"]


# ================================================================ training: one source of the days trained

def test_trained_is_a_workout_of_no_known_kind_in_every_answer(send):
    told(send, "trained", 1, 3)
    out = send("get_trends")
    assert out["sessions"] == {"this_week": 2, "target_per_week": None, "per_week_4w": 2.0, "no_details": 2,
                               "no_details_4w": 2}
    assert out["not_known"] == ["cardio.minutes_per_week_4w", "cardio.minutes_this_week"]
    assert "2 workouts with no details in the last 7 days." in out["summary"] and "lift session" not in out["summary"]
    assert "Cardio minutes of the last 7 days not known, as a workout has no details." in out["summary"]
    assert "Weeks with a workout, Monday to Sunday: 1 of 1 week since the first workout." in out["summary"]
    assert send.said("workouts", over="1w")[0].startswith("Workouts: 2 workouts, on 2 days")
    assert said_on(send, 1, "workouts") == "Workouts: 1 with no details on Wed 16 Dec."
    training = signed_in.panel(send.markup("/progress"), "Last 28 days")
    assert signed_in.rows(training) == {"Workouts a week": "2", "Cardio in 7 days": "Not known"}
    assert signed_in.facts(training) == {"In the last 7 days": "2 workouts", "Of these, with no details": "2", "No details in 4 weeks": "2"}
    assert signed_in.text(training.find_all("span", "note")[0]) == "2 workouts"
    assert signed_in.text(training.find_all("li")[-4]) == "17 Dec 2 workouts Cardio not known"
    assert "A workout has no details, so your cardio is not known." in signed_in.text(training)
    for page in (send.page("/progress"), send.page(f"/day/{DAY}")):
        assert "Wed 16 Dec: trained, no details." in page and "Mon 14 Dec: trained, no details." in page
        assert re.search(r"\b0 min\b|2 [Ll]ift sessions", page) is None
    day = send.markup(f"/day/{ago(1)}")
    assert signed_in.text(signed_in.panel(day, "Lifts")) == "Lifts You trained. No sets are logged."
    assert signed_in.rows(signed_in.panel(day, "Also logged")) == {"Training": "trained, no details"}


def test_a_count_of_workouts_says_how_many_have_no_details_over_its_own_days(send):
    for n in (1, 4, 8, 11, 15, 18, 22, 25):
        send.record.lift(ago(n), (SQUAT, 60, 5))
    send.record.cardio(ago(10), RUN, 30)
    send.record.save()
    told(send, "trained", 9)  # beside cardio in its 7 days, so no week is left out and nothing else tells of it
    for out in (send("get_trends"), send("get_log")["standing"]):
        assert "not_known" not in out
        assert {"target_per_week": None, **out["sessions"]} == {"this_week": 2, "target_per_week": None, "per_week_4w": 2.3, "no_details_4w": 1}
    told(send, "trained", 2)
    sessions = send("get_trends")["sessions"]
    assert (sessions["this_week"], sessions["no_details"], sessions["no_details_4w"]) == (3, 1, 2)


def test_the_words_of_get_data_say_which_days_a_total_leaves_out(send):
    send.record.eat(ago(1), 2000)
    send.record.eat(DAY, 500)
    send.record.save()
    told(send, "nothing", 2, about="food")
    out = send("get_data", area="days", totals={"kcal": ["avg"]})
    assert out["days_logged"] == 2 and "leave it out" in out["note"]  # yesterday and the day of nothing eaten, not today
    words = mcp_schemas.with_earlier_targets(mcp_schemas.GetDataResult, "x").model_fields
    for name in ("days_logged", "note"):
        assert "today" in words[name].description and "may not be whole" in words[name].description
    assert "nothing eaten" in words["days_logged"].description and "earlier targets" in words["note"].description


def test_the_words_for_sessions_say_what_is_counted():
    counted = mcp_schemas.SwitchedSessionsTrends.model_fields
    trends_out = mcp_schemas.with_left_out(mcp_schemas.GetTrendsResult, "x").model_fields
    for said in (counted["this_week"], trends_out["sessions"], mcp_schemas.Standing.model_fields["sessions"]):
        assert "workouts" in said.description.lower() and "no details" in said.description
    assert "4 weeks" in counted["per_week_4w"].description and "per_week_4w" in counted["no_details_4w"].description
    guide = " ".join(agent_text.CAN_AND_CANT.read_text(encoding="utf-8").split())
    assert "never a lift session" not in guide and "says how many of them have no details" in guide
    assert "workouts and cardio minutes this week" in agent_text.DESCRIPTIONS["get_trends"]


def test_one_climb_and_one_day_said_trained_hold_the_same_weeks_as_a_lift(send):
    send.record.lift(ago(18), (SQUAT, 60, 5))   # Sun 29 Nov
    send.record.climb(ago(11), "V3")            # Sun 6 Dec
    send.record.save()
    told(send, "trained", 4)                    # Sun 13 Dec
    assert "Weeks with a workout, Monday to Sunday: 3 in a row since Mon 23 Nov, 3 of 3 weeks" in send("get_trends")["summary"]
    logged = send("log", kind="lifts", parts=[{"movement": "squat", "weight": 60, "reps": 5}])
    assert "First workout this week: 4 weeks in a row with a workout." in logged["summary"]     # the first workout of this week
    told(send, "trained", 0)
    assert send("get_trends")["sessions"]["this_week"] == 2 and "no_details" in send("get_trends")["sessions"]


def test_a_day_said_trained_with_something_logged_is_one_workout(diary):
    diary.lift(ago(2), (SQUAT, 60, 5))
    diary.climb(ago(3), "V3")
    diary.save()
    with db.session_scope() as s:
        for n in (1, 2, 3):
            s.add(shape_store.DayFact(user_id=diary.uid, shape="day", name="training", on_date=ago(n), word="trained", notes="",
                                      logged_by="claude", dedupe_key="made up", zone="UTC", revision=1,
                                      created_at=datetime(2026, 12, 17, tzinfo=timezone.utc),
                                      updated_at=datetime(2026, 12, 17, tzinfo=timezone.utc)))
    with db.new_session() as s:
        found = days.trained(s, diary.uid)
    assert found == {ago(3): {"climb"}, ago(2): {"lift"}, ago(1): set()} and days.unsure(found) == {ago(1)}
    assert trends.get_trends(diary.uid)["sessions"]["this_week"] == 2  # the lift, and the one with no details


@pytest.mark.parametrize("thing", ["running", "cardio"])
def test_a_week_of_training_with_no_details_is_never_0_of_what_is_narrower(send, thing):
    for week in range(4, 12):
        send.record.cardio(ago(7 * week + 2), RUN, 60)
    send.record.save()
    silent = send.said(thing, over="12w")[0]
    told(send, "trained", *(7 * week + n for week in range(4) for n in (2, 4)))
    line = send.said(thing, over="12w")[0]
    assert "60 min a week over 8 of 12 weeks, with nothing logged or said of training in the other 4" in silent
    assert "60 min a week over 8 of 12 weeks, with training said with no details in the other 4" in line
    held = send("get_trends")
    assert held["cardio"]["minutes_per_week_4w"] == 0 and "cardio.minutes_per_week_4w" in held["not_known"]
    assert "sessions.per_week_4w" not in held["not_known"] and held["sessions"]["per_week_4w"] == 2


def test_an_average_nobody_can_speak_for_is_named_and_no_page_draws_its_0(send):
    send.record.weigh(ago(2), 80)
    send.record.save()
    out = send("get_trends")
    assert out["not_known"] == ["sessions.per_week_4w", "cardio.minutes_per_week_4w", "sessions.this_week",
                                "cardio.minutes_this_week"]
    assert "0 cardio minutes" not in out["summary"] and (
        "Cardio minutes of the last 7 days not known, as no training is logged, or said for all 7 days.") in out["summary"]
    for page in (send.page("/progress"), send.page(f"/day/{DAY}")):  # training never logged is not drawn (signed-in-look.md, 3)
        assert not re.search(r"[Ll]ift session|Cardio, last", page)
        assert "0 a week" not in page and re.search(r"\b0 min\b", page) is None
    send.record.lift(ago(2), (SQUAT, 60, 5))
    send.record.save()
    assert "not_known" not in send("get_trends")


# ================================================================ a person who moved, and what was said twice

def test_a_day_ahead_of_a_person_who_moved_west_is_one_day_in_every_reader(send):
    send("update_settings", time_zone="Asia/Kolkata")
    send.clock[0] = datetime(2026, 12, 17, 20, 30, tzinfo=timezone.utc)  # 2 am on the 18th there
    send("log", kind="day", details={"about": "training", "state": "rest"})
    send("log", kind="day", details={"about": "food", "state": "nothing"})
    send("update_settings", time_zone="America/Los_Angeles")             # and 12:30 on the 17th here
    out = send("get_trends")
    assert out["today"] == DAY.isoformat() and out["calories"]["days_logged_7d"] == 1
    send.clock[0] = datetime(2026, 12, 17, 20, 40, tzinfo=timezone.utc)
    send("log", kind="day", details={"about": "training", "state": "trained"})  # the last word said of the one day
    assert send("get_trends")["sessions"]["this_week"] == 1
    assert send.said("workouts", over="1w")[0].startswith("Workouts: 1 workout, on 1 day")
    with db.new_session() as s:
        assert days.said(s, send.uid, ago(6), DAY) == {"training": {DAY: "trained"}, "food": {DAY: "nothing"}}
    line = send.said("kind of day", over="1w")[0]
    assert "Training, 11 to 17 Dec: trained, no details on 1 day. Nothing said of the other 6 days." in line


def moved_west(send, state, about="training"):
    """What was said of the 18th in Kolkata, by a person whose day is the 17th again in Los Angeles. Its entry."""
    send("update_settings", time_zone="Asia/Kolkata")
    send.clock[0] = datetime(2026, 12, 17, 20, 30, tzinfo=timezone.utc)
    out = send("log", kind="day", details={"about": about, "state": state})
    send("update_settings", time_zone="America/Los_Angeles")
    assert out["entry"]["date"] == "2026-12-18" and send("whoami")["today"] == DAY.isoformat()
    return out


def held_of(send, entry):
    """The entry as get_log gives it, and what get_figures says of it."""
    [row] = [row for day in send("get_log", days=2)["days"] for row in day.get("kind_of_day", ()) if row["id"] == entry["id"]]
    return row, send.said("kind of day", over="1w")[0]


def test_rest_said_of_a_day_ahead_and_a_workout_of_today_are_of_one_day(send):
    entry = moved_west(send, "rest")
    done = send("log", kind="lifts", parts=[{"movement": "squat", "weight": 60, "reps": 5}])
    assert "Thu 17 Dec was marked rest day. Training is logged that day" in done["summary"]
    row, line = held_of(send, entry)
    assert "counts as a training day" in row["note"] and "counts as a training day" in line


def test_a_workout_dated_ahead_and_rest_said_of_today_are_of_one_day(send):
    send("update_settings", time_zone="Asia/Kolkata")
    send.clock[0] = datetime(2026, 12, 17, 20, 30, tzinfo=timezone.utc)
    send("log", kind="lifts", parts=[{"movement": "squat", "weight": 60, "reps": 5}])
    send("update_settings", time_zone="America/Los_Angeles")
    assert "Training is logged that day" in send("log", kind="day", details={"state": "rest"})["summary"]


def test_a_yes_to_a_set_dated_ahead_says_what_today_was_marked(send):
    send.record.lift(ago(5), (SQUAT, 60, 5))
    send.record.save()
    send("update_settings", time_zone="Asia/Kolkata")
    send.clock[0] = datetime(2026, 12, 17, 20, 30, tzinfo=timezone.utc)
    [held] = send("log", items=[{"kind": "lifts", "parts": [{"movement": "squat", "weight": 160, "reps": 5}]}])["held"]
    send("update_settings", time_zone="America/Los_Angeles")
    send("log", kind="day", details={"state": "rest"})
    assert "Thu 17 Dec was marked rest day. Training is logged that day" in send("log", **held["log_if_yes"])["summary"]


def test_an_entry_dated_ahead_is_changed_and_answers_with_the_days_clash(send):
    entry = moved_west(send, "all", "food")
    changed = send("edit_entry", kind="day", entry_id=entry["id"], revision=entry["entry"]["revision"], state="nothing")
    assert "Food is logged" not in changed["summary"]
    send("log", kind="food", details={"entries": [{"description": "rice", "kcal": 300}]})
    row, line = held_of(send, entry)
    assert "Food is logged that day" in row["note"] and "Food is logged that day" in line


def test_one_answer_folds_what_was_said_by_its_own_today_whatever_the_clock_says_since(send):
    """An answer worked out over midnight: every source of it goes by the day it began on."""
    moved_west(send, "trained")
    send.clock[0] = datetime(2026, 12, 18, 20, 30, tzinfo=timezone.utc)  # the 18th there too, once the clock is asked again
    assert trends.get_trends(send.uid, today=DAY)["sessions"]["this_week"] == 1
    with db.new_session() as s:
        assert days.said(s, send.uid, ago(6), DAY, DAY) == {"training": {DAY: "trained"}}


def test_a_target_set_with_a_zone_is_dated_by_the_day_there(send):
    send("update_settings", time_zone="Asia/Kolkata", calorie_target_kcal=2000)
    send.clock[0] = datetime(2026, 12, 19, 20, 30, tzinfo=timezone.utc)  # the 20th there, the 19th in Los Angeles
    send("update_settings", time_zone="America/Los_Angeles", calorie_target_kcal=2200)
    with db.new_session() as s:
        rows = [(r.value, r.from_date) for r in s.query(shape_store.TargetChange).filter_by(user_id=send.uid)
                if r.name == "calorie_target_kcal" and r.value]
    assert rows == [(2000, DAY), (2200, date(2026, 12, 19))]


def test_a_yes_that_brings_a_question_back_says_so(send):
    def ate():
        return send("log", kind="food", allow_repeat=True, details={"entries": [{"description": "Dal", "kcal": 500}]})
    ate()  # the first entry has an offer of its own
    with db.session_scope() as s:  # what they work towards is said, else that is the question of a later day
        wants.keep(s, send.uid, {"towards": "said"})
    for day in (17, 18):
        send.clock[0] = datetime(2026, 12, day, 21, tzinfo=timezone.utc)
        assert "ask" in ate()
    send.clock[0] = datetime(2026, 12, 19, 21, tzinfo=timezone.utc)
    assert "ask" not in ate()  # left without an answer 2 times
    out = send("update_settings", suggest_questions=True)
    assert out["changed"] == [] and out["summary"].startswith("Spotter may ask again what was not answered. Today is")
    assert "ask" in ate()
    assert send("update_settings", suggest_questions=True)["summary"].startswith("Nothing changed")


# ================================================================ comparisons

@pytest.mark.parametrize("word", ["rest", "missed"])
def test_a_day_said_to_be_rest_with_training_logged_is_one_of_other_training(send, word):
    for n in range(20):
        send.record.lift(ago(n), (BENCH if n % 2 else SQUAT, 80, 5))
        send.record.eat(ago(n), 2000)
    send.record.cardio(ago(25), RUN, 30)
    send.record.save()
    told(send, word, *range(2, 20, 2), 25)
    held = counts(send.uid, "food", "lift:bench-press", ago(27))
    assert held["with"][0] == 10 and held["without"][0] == 0 and held["other"][0] == 11
    held = counts(send.uid, "food", "workouts", ago(27))
    assert held["with"][0] == 20 and held["without"][0] == 0 and held["other"][0] == 1


def test_training_with_no_details_is_no_day_without_a_narrower_thing_and_one_with_a_workout(send):
    for n in range(1, 11):
        send.record.eat(ago(n), 2000)
    send.record.cardio(ago(4), RUN, 30)
    send.record.save()
    told(send, "trained", 2)
    told(send, "rest", 3)
    line = send.said("food by running", over="4w")[0]
    assert "1 with it, 1 known to be without" in line and "1 with training said with no details" in line
    assert counts(send.uid, "food", "workouts", ago(27))["with"][0] == 1


def test_the_next_session_is_known_by_the_days_between_and_the_first_has_none_before(send):
    for n in range(0, 21, 2):
        send.record.lift(ago(n), (BENCH, 60, 5))
        send.record.lift(ago(n), (BENCH, 70, 3))  # two sessions of a day are one day
    send.record.cardio(ago(7), RUN, 30)
    send.record.cardio(ago(60), RUN, 30)          # long before the first of all
    send.record.save()
    told(send, "rest", *(n for n in range(1, 20, 2) if n not in (7, 11)))
    line = send.said("bench at the next session after running", over="8w")[0]
    assert "of 11 days: 1 with it, 8 known to be without, 1 nobody spoke for, 1 with none before it" in line
    assert " sessions:" not in line


def test_with_a_session_every_day_each_is_known(send):
    for n in range(12):
        send.record.lift(ago(n), (BENCH, 60, 5))
    send.record.cardio(ago(4), RUN, 30)
    send.record.save()
    line = send.said("bench at the next session after running", over="4w")[0]
    assert "of 12 days: 1 with it, 10 known to be without, 1 with none before it" in line


@pytest.mark.parametrize("between", [None, (75, 3)], ids=["nothing between", "a heavier triple between"])
def test_two_periods_are_compared_by_a_measure_both_hold(send, between):
    for n in range(1, 6):
        send.record.lift(date(2026, 6, n), (BENCH, 60, 12))
        send.record.lift(date(2026, 8, n), (BENCH, 65, 12))
    if between:
        send.record.lift(date(2026, 7, 10), (BENCH, *between))
    send.record.save()
    line = send.said("bench June 2026 vs August 2026")[0]
    assert "heaviest set: 60 kg on 5 days from 1 to 30 Jun, 65 kg on 5 days from 1 to 31 Aug." in line


# ================================================================ the made-up people

@pytest.mark.parametrize("who", PEOPLE, ids=lambda who: who.__name__)
def test_no_reader_errs_on_a_person_or_gives_a_0_nobody_said(site, who):
    client, token, uid, clock = site
    record = Diary(uid)
    who(record)
    steady(record) if who is not says_nothing else None
    if who is crosses_zones:  # the hour their day is not DAY yet
        clock[0] = datetime(DAY.year, DAY.month, DAY.day, 5, tzinfo=timezone.utc)
    out = ok(trends.get_trends(uid))
    unknown, calories = out.get("not_known", []), out["calories"]
    for name, value in (("sessions.per_week_4w", out["sessions"]["per_week_4w"]),
                        ("cardio.minutes_per_week_4w", out["cardio"]["minutes_per_week_4w"]),
                        ("cardio.minutes_this_week", out["cardio"]["minutes_this_week"])):
        assert not (name in unknown and value), name
    if who in (never_says, one_entry, says_nothing):  # no training logged or said of
        assert unknown == ["sessions.per_week_4w", "cardio.minutes_per_week_4w", "sessions.this_week",
                           "cardio.minutes_this_week"]
    held = ok(call(client, token, "get_data", area="food", totals={"kcal": ["per_day"]}))
    average = held["totals"]["values"][0] if held.get("totals") else None
    assert average == (calories or {}).get("avg_28d")
    asked, missed = page_reads.asked(uid, ["food", "workouts", "cardio", "food by workouts"], "4w", None)
    said = " ".join(line for result in page_reads.answer(uid, asked)["results"] for line in result["says"])
    assert not missed and "None" not in said
    if calories:
        assert f"{calories['avg_28d']:,} kcal" in said
    for path in ("/progress", f"/day/{out['today']}"):
        page = client.get(path)
        assert page.status_code == 200 and "None" not in words(page)
        assert ("0 min a week" in words(page)) is False or "cardio.minutes_per_week_4w" not in unknown
