"""The workout streak (contract workout-streak.md, package P1): metrics.workout_weeks on made-up weeks, get_trends'
sentence, the sentence a log ends with when it is the week's first workout, the sixteen-week seed's run and share, and
the published words. Every test runs on a fixed clock: Thursday 19 November 2026, noon UTC, the same date in
Asia/Kolkata, unless it sets its own."""

import hashlib
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from app import db, metrics, services
from tests.live import LiftSession, brought_in
from app.services import trends
from evals.sixteen_weeks import sixteen_weeks

from . import text_rules as tr
from .test_feedback import compact
from .test_gym_logging import count_queries
from .test_mcp import call, registered_tools
from .conftest import claims, sign

TODAY = date(2026, 11, 19)   # a Thursday
MONDAY = date(2026, 11, 16)  # its week's Monday
ZONE = "Asia/Kolkata"
# S8: no word of a run's end with blame, in any text this item adds.
BLAME = re.compile(r"\b(broke\w*|break\w*|lost|los[et]\w*|behind)\b", re.IGNORECASE)
SENTENCE = "Weeks with a workout, Monday to Sunday:"
FIRST = "First workout since Monday"


def set_clock(monkeypatch, on: date) -> None:
    now = datetime(on.year, on.month, on.day, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(db, "utcnow", lambda: now)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    set_clock(monkeypatch, TODAY)


@pytest.fixture
def uid(make_user):
    return make_user(time_zone=ZONE).id


def week(n: int, day: int = 0) -> date:
    """The day (0 Monday to 6 Sunday) of the week n weeks before the current one."""
    return MONDAY - timedelta(days=7 * n) + timedelta(days=day)


def weeks(*ns: int) -> list[date]:
    return [week(n) for n in ns]


def lift(uid: int, on: date, new_session: bool = True, kg: float = 60) -> dict:
    r = services.log_lifts(uid, {"date": on.isoformat(), "sets": [{"exercise": "Bench Press", "weight_kg": kg,
                                                                   "reps": 5}], "new_session": new_session}, "claude")
    assert "error" not in r, r
    return r


def cardio(uid: int, on: date, minutes: float = 30) -> dict:
    r = services.log_cardio(uid, {"exercise": "Elliptical", "minutes": minutes, "date": on.isoformat()}, "claude")
    assert "error" not in r, r
    return r


def summary(uid: int) -> str:
    return services.get_trends(uid)["summary"]


def weeks_sentence(uid: int) -> str | None:
    found = re.search(re.escape(SENTENCE) + r"[^.]*\.", summary(uid))
    return found.group(0) if found else None


# ---------------------------------------------------------------- the pure count

def count(dates: list[date], today: date = TODAY) -> dict:
    return metrics.workout_weeks(dates, today)


def test_a_run_of_trained_weeks():
    assert count(weeks(0, 1, 2, 3, 4, 5)) == {"run": 6, "since": week(5), "trained": 6, "of": 6}
    # Any day of a week trains it, and two workouts in one week count once.
    assert count([week(0, 3), week(0, 1), week(1, 6), week(2, 0)]) == {"run": 3, "since": week(2), "trained": 3,
                                                                       "of": 3}


def test_a_single_empty_week_is_forgiven_and_neither_counts_nor_ends_the_run():
    assert count(weeks(0, 1, 3, 4)) == {"run": 4, "since": week(4), "trained": 4, "of": 5}
    assert count(weeks(0, 2, 4, 6)) == {"run": 4, "since": week(6), "trained": 4, "of": 7}


def test_two_empty_weeks_in_a_row_end_the_run():
    assert count(weeks(0, 1, 4, 5)) == {"run": 2, "since": week(1), "trained": 4, "of": 6}
    assert count(weeks(0, 3)) == {"run": 1, "since": week(0), "trained": 2, "of": 4}


def test_every_other_week_is_one_run_and_the_share_says_how_often():
    every_other = weeks(*range(0, 24, 2))  # 12 trained weeks over 23
    assert count(every_other) == {"run": 12, "since": week(22), "trained": 6, "of": 12}


def test_an_open_empty_current_week_is_skipped():
    # The run walks from last week, and the share's 12 weeks are the closed ones before this week.
    assert count(weeks(1, 2, 3)) == {"run": 3, "since": week(3), "trained": 3, "of": 3}
    assert count(weeks(*range(1, 21))) == {"run": 20, "since": week(20), "trained": 12, "of": 12}
    assert count(weeks(*range(0, 20))) == {"run": 20, "since": week(19), "trained": 12, "of": 12}


def test_an_open_empty_current_week_after_one_empty_week_is_still_one_run():
    assert count(weeks(2, 3)) == {"run": 2, "since": week(3), "trained": 2, "of": 3}
    # The open week never uses the grace: an empty week, then a trained one, then an empty one, then trained.
    assert count(weeks(2, 4)) == {"run": 2, "since": week(4), "trained": 2, "of": 4}
    # Two closed empty weeks before the open one: no run, and the share stays.
    assert count(weeks(3, 4)) == {"run": 0, "since": None, "trained": 2, "of": 4}


def test_with_less_than_12_weeks_the_share_runs_from_the_first_workout_s_week():
    assert count([TODAY]) == {"run": 1, "since": MONDAY, "trained": 1, "of": 1}
    assert count(weeks(0, 5)) == {"run": 1, "since": week(0), "trained": 2, "of": 6}
    assert count(weeks(0, 11)) == {"run": 1, "since": week(0), "trained": 2, "of": 12}
    assert count(weeks(0, 12)) == {"run": 1, "since": week(0), "trained": 1, "of": 12}  # week 12 is outside


def test_a_date_after_today_counts_as_today():
    later = TODAY + timedelta(days=5)  # Tuesday of next week: this week's, as today
    assert count([later]) == {"run": 1, "since": MONDAY, "trained": 1, "of": 1}
    assert count([later, week(1)]) == {"run": 2, "since": week(1), "trained": 2, "of": 2}


def test_no_workouts():
    assert count([]) == {"run": 0, "since": None, "trained": 0, "of": 0}
    assert count([None]) == {"run": 0, "since": None, "trained": 0, "of": 0}


def test_the_week_starts_on_monday_and_the_grace_is_a_named_cap():
    assert [metrics.week_start(week(0, n)) for n in range(7)] == [MONDAY] * 7
    assert metrics.week_start(week(0, 7)) == week(-1)
    assert metrics.STREAK_GRACE_WEEKS == 1 and metrics.STREAK_SHARE_WEEKS == 12


# ---------------------------------------------------------------- get_trends

def test_the_summary_sentence_with_a_run_and_the_last_12_weeks(uid):
    for n in (0, 1, 2, 3, 4, 7, 8, 9, 10, 11, 12, 13):  # weeks 5 and 6 empty: the run is the last 5
        lift(uid, week(n, 2))
    assert weeks_sentence(uid) == f"{SENTENCE} 5 in a row since Mon 19 Oct, 10 of the last 12."
    said = summary(uid)
    assert said.index("cardio minutes in the last 7 days") < said.index(SENTENCE) < said.index("Maintenance")


def test_a_run_of_0_or_1_says_the_share_alone(uid):
    lift(uid, TODAY)
    assert weeks_sentence(uid) == f"{SENTENCE} 1 of 1 week since the first workout."
    lift(uid, week(3))
    assert weeks_sentence(uid) == f"{SENTENCE} 2 of 4 weeks since the first workout."


def test_a_run_with_less_history_names_its_first_monday_and_the_weeks_since_the_first_workout(uid):
    for n in (0, 1, 2):
        lift(uid, week(n, 2))
    assert weeks_sentence(uid) == f"{SENTENCE} 3 in a row since Mon 2 Nov, 3 of 3 weeks since the first workout."


def test_no_workout_says_nothing_of_the_weeks(uid):
    assert SENTENCE not in summary(uid)


@pytest.mark.parametrize("kinds", [("lift", "lift"), ("cardio", "cardio"), ("lift", "cardio")])
def test_lifts_only_cardio_only_and_both(uid, kinds):
    for n, kind in zip((1, 2), kinds):
        (lift if kind == "lift" else cardio)(uid, week(n, 1))
    assert weeks_sentence(uid) == f"{SENTENCE} 2 in a row since Mon 2 Nov, 2 of 2 weeks since the first workout."


def test_a_deleted_session_is_not_counted_and_a_restored_one_counts_again(uid):
    lift(uid, week(2))
    gone = lift(uid, week(1))["id"]
    cardio_id = cardio(uid, week(0))["id"]
    assert weeks_sentence(uid).startswith(f"{SENTENCE} 3 in a row")
    assert services.delete_entry(uid, "lift_session", gone)["deleted"] is True
    assert services.delete_entry(uid, "cardio_entry", cardio_id)["deleted"] is True
    # This week open and empty, last week empty and forgiven: a run of 1, so the share alone.
    assert weeks_sentence(uid) == f"{SENTENCE} 1 of 2 weeks since the first workout."
    assert services.restore_entry(uid, "lift_session", gone)["restored"] is True
    assert weeks_sentence(uid) == f"{SENTENCE} 2 in a row since Mon 2 Nov, 2 of 2 weeks since the first workout."


def test_an_imported_session_counts_by_its_own_date(uid):
    lift(uid, TODAY)
    row = {"kind": "lift_session", "date": week(1, 3).isoformat(),
           "sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5}]}
    done = brought_in(uid, {"rows": [row], "weight_unit": "kg"})
    assert done["row_outcomes"]["written"] == 1, done
    with db.new_session() as s:
        assert s.scalars(select(LiftSession.logged_by).where(LiftSession.user_id == uid)).all().count("import") == 1
    assert weeks_sentence(uid) == f"{SENTENCE} 2 in a row since Mon 9 Nov, 2 of 2 weeks since the first workout."


def test_food_weigh_ins_and_measurements_never_count(uid):
    for n in range(3):
        on = week(n, 2).isoformat()
        assert "error" not in services.log_bodyweight(uid, {"kg": 80, "date": on}, "web")
        assert "error" not in services.log_measurement(uid, {"kind": "waist", "value": 84, "date": on}, "web")
        assert "error" not in services.log_measurement(uid, {"kind": "steps", "value": 9000, "date": on}, "web")
        assert "error" not in services.log_food(uid, {"date": on, "entries": [
            {"description": "dal", "kcal": 400, "estimated": False}]}, "web")
    assert SENTENCE not in summary(uid)
    lift(uid, week(1))
    assert weeks_sentence(uid) == f"{SENTENCE} 1 of 1 week since the first workout."


def test_the_streak_adds_no_field_to_get_trends(uid):
    lift(uid, TODAY)
    assert set(services.get_trends(uid)) == {"today", "bodyweight", "calories", "sessions", "cardio", "maintenance",
                                             "maintenance_note", "how", "summary", "links"}


# ---------------------------------------------------------------- the log's sentence

def test_the_week_s_first_lift_log_says_it_with_the_run(uid):
    lift(uid, week(2))
    lift(uid, week(1))
    r = lift(uid, TODAY)
    assert r["summary"].endswith(" First workout since Monday: 3 weeks in a row with a workout.")
    assert r["summary"].startswith("Bench Press 1 × 5 at 60 kg on Thu 19 Nov. ")


def test_a_run_of_1_says_the_first_workout_alone(uid):
    assert lift(uid, TODAY)["summary"].endswith(" First workout since Monday.")
    other = services.log_lifts(uid, {"sets": [{"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]}, "claude")
    assert FIRST not in other["summary"]  # an add to today's session: it already counted


def test_a_second_workout_that_week_says_nothing(uid):
    lift(uid, week(0, 0))
    assert FIRST not in lift(uid, TODAY)["summary"]
    assert FIRST not in cardio(uid, TODAY)["summary"]


def test_a_cardio_log_as_the_first_says_it(uid):
    lift(uid, week(1))
    r = cardio(uid, TODAY)
    assert r["summary"].endswith(". First workout since Monday: 2 weeks in a row with a workout.")
    assert FIRST not in lift(uid, TODAY)["summary"]


def test_a_back_dated_log_in_an_earlier_week_says_nothing_and_one_in_this_week_says_it(uid):
    lift(uid, week(2))
    assert FIRST not in lift(uid, week(1, 6))["summary"]   # Sunday last week: it mends the run, silently
    assert FIRST not in cardio(uid, week(1, 5))["summary"]
    r = cardio(uid, MONDAY)                                 # back-dated to this week's Monday, the week empty
    assert r["summary"].endswith(" First workout since Monday: 3 weeks in a row with a workout.")


def test_sets_added_to_the_same_session_say_nothing(uid):
    first = lift(uid, TODAY, new_session=False)
    assert FIRST in first["summary"]
    added = lift(uid, TODAY, new_session=False, kg=70)
    assert added["id"] == first["id"] and added["summary"].startswith("Added ") and FIRST not in added["summary"]


def test_a_cardio_duplicate_says_nothing(uid):
    first = cardio(uid, TODAY)
    again = cardio(uid, TODAY)
    assert FIRST in first["summary"]
    assert again["duplicate"] is True and again["summary"].startswith("Already logged: ")
    assert FIRST not in again["summary"]


def test_a_deleted_workout_leaves_the_week_empty(uid):
    gone = lift(uid, MONDAY)["id"]
    assert services.delete_entry(uid, "lift_session", gone)["deleted"] is True
    assert lift(uid, TODAY)["summary"].endswith(" First workout since Monday.")


def test_food_and_a_weigh_in_this_week_leave_it_empty(uid):
    assert "error" not in services.log_bodyweight(uid, {"kg": 80, "date": MONDAY.isoformat()}, "web")
    assert "error" not in services.log_food(uid, {"date": MONDAY.isoformat(), "entries": [
        {"description": "dal", "kcal": 400, "estimated": False}]}, "web")
    assert lift(uid, TODAY)["summary"].endswith(" First workout since Monday.")


def test_a_row_dated_after_today_already_holds_the_week(uid, monkeypatch):
    later = TODAY + timedelta(days=5)  # Tuesday next week, logged while the clock read it
    set_clock(monkeypatch, later)
    lift(uid, later)
    set_clock(monkeypatch, TODAY)       # the zone moved back: that row counts as today's
    assert FIRST not in lift(uid, TODAY)["summary"]
    assert FIRST not in cardio(uid, TODAY)["summary"]


def test_the_log_function_says_it_for_lifts_and_cardio(http):
    token = sign(claims(sub="user_01STREAK1", email="streak1@example.com", name="Streak One"))
    assert call(http, token, "update_settings", {"time_zone": ZONE})["isError"] is False
    first = call(http, token, "log", {"kind": "lifts", "date": week(1).isoformat(),
                                      "parts": [{"movement": "Bench Press", "weight_kg": 60, "reps": 5}]})
    assert first["isError"] is False and FIRST not in first["structuredContent"]["summary"]
    r = call(http, token, "log", {"kind": "cardio", "parts": [{"movement": "Elliptical", "minutes": 30}]})
    assert r["isError"] is False, r
    assert r["structuredContent"]["summary"].endswith(" First workout since Monday: 2 weeks in a row with a workout.")
    again = call(http, token, "log", {"kind": "lifts", "parts": [{"movement": "Bench Press", "weight_kg": 60,
                                                                  "reps": 5}]})
    assert again["isError"] is False and FIRST not in again["structuredContent"]["summary"]


def test_the_check_and_the_line_are_trends_own_and_read_dates_alone(uid):
    with db.new_session() as s:
        assert trends.week_had_workout(s, uid, TODAY) is False
        assert trends.first_workout_line(s, uid, week(1), TODAY) == ""
    lift(uid, week(1))
    with db.new_session() as s:
        assert trends.week_had_workout(s, uid, TODAY) is False
        assert trends.workout_dates(s, uid) == [week(1)]
        assert trends.first_workout_line(s, uid, TODAY, TODAY) == " First workout since Monday."
    lift(uid, TODAY)
    with db.new_session() as s:
        assert trends.week_had_workout(s, uid, TODAY) is True
        assert trends.first_workout_line(s, uid, TODAY, TODAY) == (
            " First workout since Monday: 2 weeks in a row with a workout.")
    source = Path(trends.__file__).read_text(encoding="utf-8")  # the one home imports neither lifts nor cardio
    assert not re.search(r"^\s*(from|import) app\.services(\.| import ).*\b(lifts|cardio)\b", source, re.M)


def reads(statements) -> tuple[int, int]:
    """The streak's two reads among a call's statements: the week's check, and the dates read."""
    flat = [" ".join(x.split()) for x in statements]
    return (sum(x.startswith("SELECT (EXISTS (SELECT * FROM activity_session") for x in flat),
            sum(" UNION ALL " in x for x in flat))


def test_the_dates_are_read_only_when_the_week_was_empty_each_read_one_statement(uid):
    """The check is one statement on every new session and cardio entry dated in the current week; the dates read, one
    more, only on the week's first workout."""
    lift(uid, week(1))
    first, said = count_queries(lambda: lift(uid, TODAY))
    second, again = count_queries(lambda: lift(uid, TODAY))
    assert FIRST in first["summary"] and FIRST not in second["summary"]
    # With the dates go the days the person said they trained (figures-phase-1.md, 1a), read twice.
    of_days = lambda ran: sum(" FROM day_fact " in " ".join(x.split()) for x in ran)  # noqa: E731
    assert reads(said) == (1, 1) and reads(again) == (1, 0) and of_days(said) == of_days(again) + 2
    assert len(said) == len(again) + 3
    moved, said = count_queries(lambda: cardio(uid, TODAY, minutes=20))
    assert FIRST not in moved["summary"] and reads(said) == (1, 0)
    added, said = count_queries(lambda: lift(uid, TODAY, new_session=False))
    assert added["summary"].startswith("Added ") and reads(said) == (0, 0)  # an add reads neither


def test_a_log_dated_in_an_earlier_week_reads_neither(uid):
    """The current week is empty, so a log dated in it would read both; one dated in an earlier week reads neither, a
    lift session or a cardio entry, new or the earlier week's first."""
    lift(uid, week(3))
    for log in (lambda: lift(uid, week(1, 6)), lambda: cardio(uid, week(1, 5)), lambda: lift(uid, week(2)),
                lambda: cardio(uid, week(2, 3), minutes=25)):
        r, said = count_queries(log)
        assert FIRST not in r["summary"] and reads(said) == (0, 0), r["summary"]
    r, said = count_queries(lambda: cardio(uid, MONDAY))  # the week still empty: this one reads both
    assert r["summary"].endswith(" First workout since Monday: 4 weeks in a row with a workout.")
    assert reads(said) == (1, 1)


# ---------------------------------------------------------------- the sixteen-week seed

# Lifts Mon, Wed, Fri for the 112 days ending today, cardio Tue and Thu from 21 days back: the current week always
# holds Monday's session. The oldest of the days, today less 111, is the day after today's weekday 16 weeks back, so
# the seed spans 17 Monday-to-Sunday weeks, 16 on a Sunday. Its oldest week holds a workout unless it is only
# Saturday and Sunday (today a Friday) or Sunday alone (a Saturday). So the run is 17 from Monday to Thursday and 16
# from Friday to Sunday, since the Monday of its oldest trained week, and the share is 12 of the last 12 every day.
SEED = {date(2026, 11, 16): (17, date(2026, 7, 27)), date(2026, 11, 17): (17, date(2026, 7, 27)),
        date(2026, 11, 18): (17, date(2026, 7, 27)), date(2026, 11, 19): (17, date(2026, 7, 27)),
        date(2026, 11, 20): (16, date(2026, 8, 3)), date(2026, 11, 21): (16, date(2026, 8, 3)),
        date(2026, 11, 22): (16, date(2026, 8, 3))}


@pytest.mark.parametrize("today", list(SEED), ids=[d.strftime("%a") for d in SEED])
def test_the_sixteen_week_seed(make_user, monkeypatch, today):
    set_clock(monkeypatch, today)
    uid = make_user(time_zone=ZONE).id
    assert "error" not in sixteen_weeks(uid)
    run, since = SEED[today]
    with db.new_session() as s:
        assert metrics.workout_weeks(trends.workout_dates(s, uid), today) == {"run": run, "since": since,
                                                                               "trained": 12, "of": 12}
    day = f"{since.strftime('%a')} {since.day} {since.strftime('%b')}"
    assert weeks_sentence(uid) == f"{SENTENCE} {run} in a row since {day}, 12 of the last 12."


# ---------------------------------------------------------------- the words

# get_trends' outputSchema as published, printed from the server: app/mcp_schemas.py is not touched by this item, so
# it is the one the plateau read's head, 5a239cb, published, printed there too (decision 10: no field, no schema moves).
OUTPUT_SCHEMA = "6f43e6dd7a656872dd45ade99a50f878ff568f69b0fe2cc18571738a82bdb9dd"


def test_the_published_function_says_the_weeks(make_client):
    assert ("the Monday-to-Sunday weeks in a row with a workout and how many of the last 12 had one"
            in registered_tools(make_client())["get_trends"]["description"])


@pytest.mark.old_side  # the live schema has more; test_rebirth_agent_surface.py pins the live list whole
def test_the_published_function_says_the_weeks_and_its_output_schema_is_unmoved(make_client):
    tool = registered_tools(make_client())["get_trends"]
    assert ("the Monday-to-Sunday weeks in a row with a workout and how many of the last 12 had one"
            in tool["description"])
    assert hashlib.sha256(compact(tool["outputSchema"]).encode()).hexdigest() == OUTPUT_SCHEMA


def test_how_says_what_a_workout_is_the_week_the_grace_and_the_share():
    for words in ("A workout is a lift session, a cardio entry, a climb or a day said to be trained, never food, a weigh-in or a "
                  "measurement",
                  "weeks run Monday to Sunday", "the run counts the weeks in a row with a workout",
                  "a single empty week neither counts nor ends it", "2 empty weeks in a row end it",
                  "the current week is left out while it has none", "the weeks with a workout of the last 12"):
        assert words in trends.TRENDS_HOW, words


def test_every_new_text_passes_the_text_rules_and_has_no_word_of_blame(uid, make_client):
    for n in (0, 1, 2, 3, 4, 7, 8, 9, 10, 11, 12, 13):
        lift(uid, week(n, 2))
    how = trends.TRENDS_HOW[trends.TRENDS_HOW.index("A workout is"):trends.TRENDS_HOW.index(" Quote these")]
    texts = {"trends": weeks_sentence(uid), "how": how,
             "description": registered_tools(make_client())["get_trends"]["description"]}
    with db.new_session() as s:
        texts["line 1"] = trends.first_workout_line(s, uid, TODAY, TODAY)
    texts["share alone"] = trends._weeks_text({"run": 0, "since": None, "trained": 1, "of": 1}, TODAY)
    texts["short"] = trends._weeks_text({"run": 3, "since": week(2), "trained": 3, "of": 3}, TODAY)
    texts["line 2"] = " First workout since Monday."
    found = {where: tr.check(text.strip(), tr.SUMMARY) for where, text in texts.items()}
    assert {where: f for where, f in found.items() if f} == {}
    assert all(not BLAME.search(t) for t in texts.values()), texts
    assert all("—" not in t and "–" not in t for t in texts.values())
