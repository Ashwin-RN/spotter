"""One question at a time (contract figures-phase-1, 1j): when Spotter offers one, in what words, what answers it, when it stops
and what is kept of it, through the app's own MCP endpoint with every store switched. Synthetic data only; no network."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import calllog, db, services, shape_store, users, web
from app.models import User
from app.services import asks, wants
from tests.test_day_facts import ago, send  # noqa: F401 - fixture
from tests.test_rebirth_memory import DAY, ok, person, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

FOOD = "Is that everything you ate today?"


@pytest.fixture
def clock(send, monkeypatch):
    """The person's clock, set by the day from DAY and the hour in their own zone (UTC)."""
    def at(n=0, hour=21, minute=0):
        now = datetime(DAY.year, DAY.month, DAY.day, hour, minute, tzinfo=timezone.utc) + timedelta(days=n)
        monkeypatch.setattr(db, "utcnow", lambda: now)
        return now.date().isoformat()
    ok(send("log", kind="bodyweight", details={"kg": 80}))  # the first entry has an offer of its own
    return at


@pytest.fixture(autouse=True)
def towards_said(request):
    """On the days of the clock, what they work towards is said, else that is the question of a later day (test_replies_later.py)."""
    if "clock" in request.fixturenames:
        request.getfixturevalue("clock")
        with db.session_scope() as s:
            wants.keep(s, request.getfixturevalue("send").uid, {"towards": "said"})


def eat(send, **more):
    return ok(send("log", kind="food", allow_repeat=True, details={"entries": [{"description": "rice", "kcal": 300}]}, **more))


def train(send, date=None):
    return ok(send("log", kind="lifts", parts=[{"movement": "squat", "weight": 60, "reps": 5}], **({"date": date} if date else {})))


def weigh(send, kg=80.1):
    return ok(send("log", kind="bodyweight", details={"kg": kg}))


def asked(uid):
    Asked = shape_store.QuestionAsked
    with db.new_session() as s:
        return [(r.name, r.about_date.isoformat(), r.answered) for r in s.scalars(
            select(Asked).where(Asked.user_id == uid).order_by(Asked.id))]


def trained_before(send, weekday_of, weeks=6):
    """Workouts on the weekday `weekday_of` days before DAY, in each of the weeks before that day."""
    for n in range(1, weeks + 1):
        train(send, ago(weekday_of + 7 * n))


# ---------------------------------------------------------------- the two questions

def test_everything_you_ate_is_offered_late_in_the_day_with_the_call_for_each_answer(send, clock):
    today = clock(hour=21)
    ask = eat(send)["ask"]
    assert (ask["question"], ask["date"]) == (FOOD, today) and "not a step" in ask["how"]
    assert [a["log"]["details"]["state"] for a in ask["answers"]] == ["all", "part"]
    assert asked(send.uid) == [("food", today, None)]
    ok(send("log", **ask["answers"][0]["log"]))
    assert asked(send.uid) == [("food", today, True)] and send.day()["kind_of_day"][0]["state"] == "all"


def test_the_hour_is_the_persons_own(send, clock):
    clock(hour=19, minute=59)
    assert "ask" not in eat(send)
    ok(send("update_settings", time_zone="Asia/Kolkata"))  # there it is 1:29 in the morning of the next day
    assert "ask" not in eat(send)
    clock(hour=15)  # 20:30 there
    assert eat(send)["ask"]["question"] == FOOD


def test_no_food_today_or_something_said_of_it_asks_nothing(send, clock):
    clock()
    assert "ask" not in weigh(send)
    eat(send, date=ago(1))
    ok(send("log", kind="day", details={"state": "part"}))
    assert "ask" not in eat(send) and asked(send.uid) == []


def test_a_usual_training_day_with_nothing_logged_is_asked_about_by_its_name(send, clock):
    clock(hour=9)
    trained_before(send, 2)
    ask = weigh(send)["ask"]  # DAY is a Thursday
    assert (ask["question"], ask["date"]) == ("Was Tuesday rest, or missed?", ago(2))
    assert [a["log"]["details"]["state"] for a in ask["answers"]] == ["rest", "missed", "trained"]
    ok(send("log", **ask["answers"][1]["log"]))
    assert asked(send.uid) == [("training", ago(2), True)] and send.day(2)["kind_of_day"][0]["state"] == "missed"


@pytest.mark.parametrize("change", ["trained", "said", "too few weeks", "not usual", "today"])
def test_no_usual_day_missed_no_question(send, clock, change):
    clock(hour=9)
    trained_before(send, 0 if change == "today" else 2, 3 if change == "too few weeks" else 6)
    if change == "trained":
        train(send, ago(2))
    elif change == "said":
        ok(send("log", kind="day", date=ago(2), details={"state": "rest"}))
    elif change == "not usual":
        for n in (2, 3, 4):  # half of 6 weeks and 8: under the share that makes a day usual
            services.delete_entry(send.uid, "lift_session", send.day(2 + 7 * n)["sessions"][0]["id"], "web")
    assert "ask" not in weigh(send) and asked(send.uid) == []


def test_one_missed_day_is_asked_about_once_however_long_it_stays_open(send, clock):
    clock(hour=9)
    trained_before(send, 2)
    assert weigh(send)["ask"]["date"] == ago(2)
    for n in (1, 2, 3):
        clock(n, hour=9)
        assert "ask" not in weigh(send, 80.2 + n / 10)
    assert asked(send.uid) == [("training", ago(2), None)]


# ---------------------------------------------------------------- one a day, and never beside another

def test_one_a_day_in_all_and_the_one_asked_longest_ago_goes_first(send, clock):
    clock(hour=21)
    trained_before(send, 2)
    trained_before(send, 1)
    first = eat(send)["ask"]
    assert first["question"] == "No workout is logged on Tuesday or Wednesday. Were they rest days, or missed?"
    assert "ask" not in eat(send) and "ask" not in weigh(send, 80.2)
    clock(1)
    assert eat(send)["ask"]["question"] == FOOD


def test_a_midnight_and_a_new_time_zone_bring_no_second(send, clock):
    clock(hour=23)
    trained_before(send, 1)
    trained_before(send, 0)
    assert "ask" in weigh(send)
    clock(1, hour=0, minute=30)
    assert "ask" not in weigh(send, 80.2)
    ok(send("update_settings", time_zone="Pacific/Kiritimati"))
    assert "ask" not in weigh(send, 80.3)
    ok(send("update_settings", time_zone="Pacific/Pago_Pago"))
    clock(1, hour=9)
    assert "ask" not in weigh(send, 80.4)
    assert len(asked(send.uid)) == 1


def test_never_beside_an_answer_that_asks_something_and_never_for_a_yes(send, clock):
    clock(hour=9)
    train(send, ago(1))
    clock()
    eat_first = send("log", items=[{"kind": "food", "details": {"entries": [{"description": "rice", "kcal": 300}]}},
                                   {"kind": "bodyweight", "details": {"kg": 99}}])
    assert ok(eat_first)["proposal"] and "ask" not in eat_first
    held = ok(send("log", kind="lifts", parts=[{"movement": "squat", "weight": kg, "reps": 5} for kg in (60, 171)]))
    assert held["held"] and "ask" not in held
    assert "ask" not in ok(send("log", **held["held"][0]["log_if_yes"]))
    assert "ask" not in ok(send("log", kind="day", date=ago(3), details={"state": "rest"}))
    assert asked(send.uid) == []
    assert "ask" in weigh(send)


def test_the_first_entry_and_a_refused_log_ask_nothing(send, monkeypatch):
    late = datetime(DAY.year, DAY.month, DAY.day, 21, tzinfo=timezone.utc)
    monkeypatch.setattr(db, "utcnow", lambda: late)
    first = eat(send)
    assert "first_log" in first and "ask" not in first
    assert "error" in send("log", kind="food", details={"entries": [{"description": "rice"}]})
    assert asked(send.uid) == []


def test_two_logs_at_once_and_a_key_sent_again_ask_once(send, clock):
    clock()
    one = eat(send, key="the-same-log")
    assert "ask" in one and eat(send, key="the-same-log") == {k: v for k, v in one.items() if k != "ask"}
    assert "ask" not in eat(send) and len(asked(send.uid)) == 1


def test_logs_sent_in_the_same_moment_by_several_assistants_ask_once(send, clock):
    clock()
    with ThreadPoolExecutor(4) as pool:
        out = [ok(one) for one in pool.map(lambda n: send("log", kind="food", details={"entries": [
            {"description": f"rice {n}", "kcal": 300 + n}]}), range(4))]
    assert sum("ask" in one for one in out) == 1 and asked(send.uid) == [("food", DAY.isoformat(), None)]


def test_an_account_with_no_zone_and_the_old_stores_ask_nothing(send, clock):
    clock()
    eat(send)
    with db.session_scope() as s:
        user = s.get(User, send.uid)
        user.time_zone = None
        assert asks.offer(s, user) is None


# ---------------------------------------------------------------- skips

def skip_two(send, clock):
    for n in (0, 1):
        clock(n)
        assert eat(send)["ask"]["question"] == FOOD


def test_two_skips_in_a_row_stop_it_and_saying_it_unasked_starts_it_again(send, clock):
    skip_two(send, clock)
    clock(2)
    assert "ask" not in eat(send)
    assert [answered for *_, answered in asked(send.uid)] == [False, False]
    clock(30)
    assert "ask" not in eat(send) and len(asked(send.uid)) == 2
    ok(send("log", kind="day", details={"state": "all"}))
    clock(31)
    assert eat(send)["ask"]["question"] == FOOD


def test_one_answer_between_two_skips_keeps_it(send, clock):
    clock(0), eat(send)
    clock(1), eat(send), ok(send("log", kind="day", details={"state": "part"}))
    clock(2), eat(send)
    clock(3)
    assert "ask" in eat(send)
    assert [answered for *_, answered in asked(send.uid)] == [False, True, False, None]


def test_the_two_are_skipped_apart_and_a_workout_logged_late_is_an_answer(send, clock):
    clock(hour=9)
    trained_before(send, 2)
    assert weigh(send)["ask"]["date"] == ago(2)
    train(send, ago(2))
    clock(7, hour=9)  # the next Tuesday passed with nothing
    assert weigh(send, 80.2)["ask"]["question"] == "Was Tuesday rest, or missed?"
    assert [answered for *_, answered in asked(send.uid)] == [True, None]


# ---------------------------------------------------------------- what is kept

def test_the_clean_up_takes_old_rows_and_a_stopped_question_stays_stopped(send, clock):
    Asked = shape_store.QuestionAsked
    skip_two(send, clock)
    clock(2), eat(send)
    with db.session_scope() as s:
        for n in range(5):
            s.add(Asked(user_id=send.uid, name="training", about_date=DAY, asked_on=DAY, answered=True, created_at=db.utcnow()))
    clock(asks.KEPT_DAYS - 1)
    calllog._delete_expired(db.utcnow())
    assert len(asked(send.uid)) == 7
    clock(asks.KEPT_DAYS + 3)
    calllog._delete_expired(db.utcnow())
    assert [name for name, *_ in asked(send.uid)] == ["food", "food", "training", "training"]
    assert "ask" not in eat(send)


def test_what_was_asked_and_answered_is_in_the_export_and_goes_with_the_health_data(send, clock):
    clock()
    ok(send("log", **eat(send)["ask"]["answers"][0]["log"]))
    held = services.export_data(send.uid)["files"]["questions_asked.csv"]
    assert "food" in held and DAY.isoformat() in held and "true" in held.lower()
    web.stop_health(send.uid)
    assert asked(send.uid) == []


def test_another_person_is_asked_on_their_own_count(send, clock, make_user):
    clock()
    eat(send)
    other = make_user(time_zone="UTC")
    with db.session_scope() as s:
        assert asks.offer(s, s.get(User, other.id)) is None  # nothing eaten there, and no question of another's
    assert users.today_for(other) == DAY and asked(other.id) == []


def test_a_log_of_an_earlier_day_asks_nothing_since_the_day_may_come_next(send, clock):
    clock(hour=9)
    trained_before(send, 2)
    assert "ask" not in train(send, ago(3)) and asked(send.uid) == []
    several = send("log", items=[{"kind": "bodyweight", "date": ago(n), "details": {"kg": 81 + n}} for n in (0, 1)])
    assert "ask" not in ok(several)
    several = send("log", items=[{"kind": "bodyweight", "details": {"kg": 81.1 + n / 10}} for n in (0, 1)])
    assert ok(several)["ask"]["date"] == ago(2)
