"""What is asked and said on a later day: what a person who skipped the set-up works towards, a gap of silent days in one
question, and the words of a change and of a doubtful weight, as a person reads them."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import db, services, shape_store
from app.services import asks, day_facts, follow_up, memory, wants
from app.want_store import PersonWant
from tests.test_asks import asked, clock, eat, train, trained_before, weigh  # noqa: F401
from tests.test_day_facts import ago, send  # noqa: F401 - fixture
from tests.test_rebirth_memory import DAY, ok, person, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

QUESTION = follow_up.ASKS


def told(uid, answered=False):
    """What account.py does when an assistant sends update_settings with towards."""
    with db.session_scope() as s:
        wants.keep(s, uid, {wants.TOWARDS: wants.SAID if answered else None})
        if answered:
            asks.said(s, uid, wants.TOWARDS)


def question(out):
    return out.get("ask", {}).get("question")


# ---------------------------------------------------------------- what they work towards

def test_a_person_who_only_logs_is_asked_on_a_later_day_and_never_on_the_first(send, clock):  # noqa: F811
    clock(0, hour=9)
    assert question(weigh(send)) is None  # the day of their first entry
    clock(1, hour=9)
    out = weigh(send, 80.2)
    assert question(out) == QUESTION and out["ask"]["answers"] == [] and "towards null" not in out["ask"]["how"]
    assert question(weigh(send, 80.3)) is None  # one a day


def test_one_passed_over_is_a_skip_and_the_second_ends_it(send, clock):  # noqa: F811
    seen = []
    for n in range(1, 40):
        clock(n, hour=9)
        if question(weigh(send, 80 + n / 50)) == QUESTION:
            seen.append(n)
            told(send.uid)
    assert seen == [1, 1 + asks.TOWARDS_AGAIN]


def test_one_nobody_told_of_is_a_skip_too_and_offered_twice_at_most(send, clock):  # noqa: F811
    seen = []
    for n in range(1, 60):
        clock(n, hour=9)
        if question(weigh(send, 80 + n / 100)) == QUESTION:
            seen.append(n)
            assert [row for row in asked(send.uid) if row[2] is False] == [row for row in asked(send.uid)][:-1]
    assert seen == [1, 4]


@pytest.mark.parametrize("said", ["an answer", "a pick", "a goal", "an aim", "a private aim", "stop"])
def test_one_who_has_said_it_or_wants_no_questions_is_never_asked(send, clock, said):  # noqa: F811
    clock(0, hour=9)
    if said == "an answer":
        told(send.uid, answered=True)
    elif said == "a pick":
        ok(send("update_settings", detail="takeaway"))
    elif said == "a goal":
        ok(send("set_goal", kind="bodyweight", target_value=75, target_date=(DAY + timedelta(days=90)).isoformat()))
    elif "aim" in said:
        ok(send("log", kind="context", details={"text": "I want to keep up with my kids", "kind": "aim", "about": ["family"], "lasts": "until changed"}))
        if said == "a private aim":
            ok(memory.set_choices(send.uid, keep=True, share=False, revision=0))
    else:
        ok(send("update_settings", suggest_questions=False))
    for n in (1, 2, 9):
        clock(n, hour=9)
        assert question(weigh(send, 80 + n / 50)) != QUESTION


def test_a_skip_of_the_set_up_is_asked_about_from_the_next_day(send, clock):  # noqa: F811
    clock(3, hour=9)
    ok(send("update_settings", towards=None))
    assert question(weigh(send)) is None
    clock(4, hour=9)
    assert question(weigh(send, 80.2)) == QUESTION


def test_an_answer_to_the_question_ends_it(send, clock):  # noqa: F811
    clock(1, hour=9)
    assert question(weigh(send)) == QUESTION
    told(send.uid)
    told(send.uid, answered=True)
    with db.new_session() as s:
        assert [r.answer for r in s.scalars(select(PersonWant).where(PersonWant.user_id == send.uid))] == [wants.SAID]
    assert [row[2] for row in asked(send.uid)] == [True]
    clock(20, hour=9)
    assert question(weigh(send, 80.4)) is None


# ---------------------------------------------------------------- a gap in one question

def test_a_gap_of_two_usual_days_is_one_question_and_one_call_answers_it(send, clock):  # noqa: F811
    clock(0, hour=9)
    trained_before(send, 1)
    trained_before(send, 2)
    ask = train(send)["ask"]
    assert ask["question"] == "No workout is logged on Tuesday or Wednesday. Were they rest days, or missed?"
    rest = ask["answers"][0]["log"]
    assert [item["date"] for item in rest["items"]] == [ago(2), ago(1)]
    ok(send("log", **rest))
    assert [send.day(n)["kind_of_day"][0]["state"] for n in (2, 1)] == ["rest", "rest"]
    assert asked(send.uid) == [("training", ago(1), True)]


def test_a_gap_ends_at_a_workout_or_a_day_spoken_of_and_starts_and_ends_on_usual_days(send, clock):  # noqa: F811
    clock(0, hour=9)
    for weekday in (1, 3, 5):
        trained_before(send, weekday)
    ok(send("log", kind="day", date=ago(4), details={"state": "rest"}))
    ask = weigh(send)["ask"]
    assert ask["question"] == "No workout is logged from Monday to Wednesday. Were they rest days, or missed?"
    assert [item["date"] for item in ask["answers"][0]["log"]["items"]] == [ago(3), ago(2), ago(1)]


def test_days_inside_an_illness_they_told_of_are_not_asked_about(send, clock):  # noqa: F811
    clock(0, hour=9)
    for weekday in (1, 2, 3):
        trained_before(send, weekday)
    ok(send("log", kind="event", date=ago(3), details={"about": "ill", "word": "flu", "until": ago(2)}))
    assert question(weigh(send)) == "Was Wednesday rest, or missed?"


def test_a_day_nobody_spoke_of_is_never_rest_and_never_missed(send, clock):  # noqa: F811
    clock(0, hour=9)
    trained_before(send, 1)
    trained_before(send, 2)
    assert question(weigh(send))
    with db.new_session() as s:
        assert day_facts.said(s, send.uid)["training"] == {}
        assert s.scalar(select(shape_store.DayFact.id).where(shape_store.DayFact.user_id == send.uid)) is None


def test_a_workout_logged_since_for_one_day_of_the_gap_answers_it(send, clock):  # noqa: F811
    clock(0, hour=9)
    trained_before(send, 1)
    trained_before(send, 2)
    assert question(weigh(send))
    clock(0, hour=11)
    train(send, ago(2))
    ok(send("update_settings", detail="takeaway"))  # no question on the set-up between
    clock(7, hour=9)
    assert question(weigh(send, 80.5))
    assert asked(send.uid)[0] == ("training", ago(1), True)


# ---------------------------------------------------------------- a change and a doubt, in a person's words

def test_a_changed_food_says_what_it_was(send, clock):  # noqa: F811
    clock(0, hour=9)
    one = eat(send)["ids"][0]
    out = services.edit_entry(send.uid, "food_entry", one, {"kcal": 250, "revision": 1}, "claude")
    assert out["summary"].startswith("Food entry changed: calories from 300 kcal to 250 kcal."), out["summary"]


def test_a_new_amount_says_what_it_was_and_what_it_makes(send, clock):  # noqa: F811
    clock(0, hour=9)
    saved = ok(services.save_food(send.uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120,
                                             "protein_g_per_serving": 3.5}, "claude"))
    one = ok(services.log_food(send.uid, {"entries": [{"saved_food_id": saved["id"], "servings": 1}]}, "claude"))["ids"][0]
    out = services.edit_entry(send.uid, "food_entry", one, {"servings": 3, "revision": 1}, "claude")
    assert " changed: It was 1 serving and 120 kcal. 3 servings makes it 360 kcal and 10.5 g of protein. Day total" in out["summary"]


def test_a_weight_far_above_the_rest_says_so_in_one_plain_line(send, clock):  # noqa: F811
    clock(0, hour=9)
    train(send, ago(3))
    out = send("log", kind="lifts", parts=[{"movement": "squat", "weight": 180, "reps": 5}])
    assert out["held"][0]["why"] == "180 kg for 5 is far above your heaviest Back Squat in the last year, 60 kg."
    ok(send("update_settings", weight_unit="lb"))
    out = send("log", kind="lifts", parts=[{"movement": "squat", "weight_kg": 200, "reps": 3}])
    assert " lb for 3 is far above your heaviest Back Squat in the last year, 132.3 lb." in out["held"][0]["why"]


def test_a_doubtful_weigh_in_among_others_says_why_and_gives_no_order(send, clock):  # noqa: F811
    clock(0, hour=9)
    out = ok(send("log", items=[{"kind": "bodyweight", "details": {"kg": 90}}, {"kind": "food", "details": {"entries": [
        {"description": "rice", "kcal": 300}]}}]))
    waits = next(row for row in out["results"] if row.get("waiting"))
    assert waits["summary"].endswith(": more than 3% from your recent daily average.") and out["proposal"]
