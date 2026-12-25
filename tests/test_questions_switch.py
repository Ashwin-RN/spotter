"""The switch for the questions (contract figures-phase-1, 1n): on for everyone, turned off and on by the person on
Settings or through their assistant, what it stops, what it never stops, and where it is read. Through the app's own MCP
endpoint and pages with every store switched. Synthetic data only; no network."""
import csv
import io
import re

import pytest
from sqlalchemy import event

from app import agent_text, db, services, web
from app.models import User
from app.services import asks, export
from tests.conftest import claims, sign
from tests.test_asks import FOOD, asked, clock, eat, trained_before, weigh  # noqa: F401 - fixtures
from tests.test_day_facts import ago, send  # noqa: F401 - fixture
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, post, seam, sign_in, web_client  # noqa: F401 - fixtures

FIELD = "suggest_questions"
LABEL = "Let Spotter suggest a question"
LINE = ("Now and then, after you log something, your assistant may ask one short question, such as whether that was all "
        "your food today. At most one a day.")


def turn(send, on: bool) -> dict:
    return ok(send("update_settings", **{FIELD: on}))


def held(uid) -> bool:
    with db.new_session() as s:
        return s.get(User, uid).suggest_questions


def answers(uid) -> list:
    return [answered for *_, answered in asked(uid)]


# ---------------------------------------------------------------- off

def test_it_is_on_until_the_person_turns_it_off_and_then_nothing_is_offered_or_written(send, clock):
    clock(hour=21)
    assert held(send.uid) is True
    out = turn(send, False)
    assert out["changed"] == [FIELD] and out["summary"].startswith("Spotter will not suggest questions. Today is")
    trained_before(send, 2)
    assert "ask" not in eat(send) and "ask" not in weigh(send) and asked(send.uid) == []
    out = turn(send, True)
    assert out["changed"] == [FIELD] and out["summary"].startswith("Spotter may suggest a question now and then. Today is")
    assert "ask" in eat(send)


def test_off_costs_no_query_beyond_the_account_s_row(send, clock):
    clock(hour=21)
    eat(send, date=ago(1))
    seen = []
    engine = db.get_engine()
    count = lambda conn, cursor, statement, *_: seen.append(statement)  # noqa: E731
    for on in (True, False):
        turn(send, on)
        with db.new_session() as s:
            user = s.get(User, send.uid)
            seen.clear()
            event.listen(engine, "before_cursor_execute", count)
            try:
                assert asks.offer(s, user) is None  # nothing eaten today, so on too there is none to offer
            finally:
                event.remove(engine, "before_cursor_execute", count)
        assert bool(seen) is on


def test_off_keeps_what_the_person_says_of_a_day_and_an_answer_to_the_question_that_waits(send, clock):
    clock(hour=21)
    ask = eat(send)["ask"]
    turn(send, False)
    assert answers(send.uid) == [None]
    ok(send("log", **ask["answers"][0]["log"]))
    assert answers(send.uid) == [True] and send.day()["kind_of_day"][0]["state"] == "all"
    ok(send("log", kind="day", date=ago(1), details={"state": "rest"}))
    assert send.day(1)["kind_of_day"][0]["state"] == "rest" and len(asked(send.uid)) == 1


# ---------------------------------------------------------------- on again, and skips

def test_a_question_that_waits_when_it_is_turned_off_is_no_skip(send, clock):
    clock(0), eat(send)
    clock(1), eat(send)  # the first is a skip, the second waits
    turn(send, False)
    clock(5)
    assert "ask" not in eat(send)
    turn(send, True)
    clock(6)
    assert eat(send)["ask"]["question"] == FOOD
    assert answers(send.uid) == [False, None, None]


@pytest.mark.parametrize("was_off", [True, False], ids=["from off", "said while it is on"])
def test_two_skips_stop_a_question_a_yes_brings_it_back_and_two_more_stop_it_again(send, clock, was_off):
    for n in (0, 1):
        clock(n), eat(send)
    clock(2)
    assert "ask" not in eat(send) and answers(send.uid) == [False, False]
    if was_off:
        turn(send, False)
        clock(3)
        assert "ask" not in eat(send)
    assert (turn(send, True)["changed"] == [FIELD]) is was_off
    for n in (4, 5):
        clock(n)
        assert eat(send)["ask"]["question"] == FOOD, n
    clock(6)
    assert "ask" not in eat(send)
    clock(40)
    assert "ask" not in eat(send) and answers(send.uid) == [False] * 4


def test_off_and_on_in_a_day_brings_no_second_question_that_day(send, clock):
    clock(hour=21)
    eat(send)
    turn(send, False)
    clock(hour=21, minute=5)
    turn(send, True)
    assert "ask" not in eat(send)
    clock(1, hour=0, minute=30)
    assert "ask" not in eat(send) and len(asked(send.uid)) == 1


def test_a_missed_day_asked_about_before_is_not_asked_about_again(send, clock):
    clock(hour=9)
    trained_before(send, 2)
    assert weigh(send)["ask"]["date"] == ago(2)
    turn(send, False)
    clock(1, hour=9)
    turn(send, True)
    clock(2, hour=9)
    assert "ask" not in weigh(send, 80.2)


# ---------------------------------------------------------------- what an assistant sends and reads

def test_whoami_says_it_and_the_function_says_to_send_it_only_when_the_person_does(send):
    assert ok(send("whoami"))[FIELD] is True
    turn(send, False)
    assert ok(send("whoami"))[FIELD] is False
    tool = listed(send.client, send.token)["update_settings"]
    assert "only when the person says so" in tool["description"]
    assert tool["inputSchema"]["properties"][FIELD]["description"] == agent_text.SUGGEST_QUESTIONS_WORDS


def test_the_offer_says_how_to_stop_it(send, clock):
    clock(hour=21)
    assert f"update_settings with {FIELD} false" in eat(send)["ask"]["how"]


@pytest.mark.parametrize("name", ["suggest_question", "suggested_questions", "suggestQuestions"])
def test_a_near_name_is_answered_with_the_field(send, name):
    out = send("update_settings", **{name: False})
    assert out["error"] == "invalid_field" and out["fix"].endswith(f"The nearest field is {FIELD}.")
    out = send("update_settings", **{name: False, "weight_unit": "lb"})  # never left out in silence
    assert out["error"] == "invalid_field" and ok(send("whoami"))["units"]["weight"] == "kg"
    assert held(send.uid) is True


@pytest.mark.parametrize("value", ["off", "false", 0, [False], {}])
def test_a_value_that_is_not_true_or_false_is_refused_and_changes_nothing(send, value):
    out = send("update_settings", **{FIELD: value, "calorie_target_kcal": 2000})
    assert out["error"] == "invalid_field" and FIELD in out["message"]
    with db.new_session() as s:
        user = s.get(User, send.uid)
        assert (user.suggest_questions, user.calorie_target_kcal) == (True, None)


def test_null_is_not_sent(send):
    turn(send, False)
    assert send("update_settings", **{FIELD: None})["error"] == "nothing_to_change"
    assert ok(send("update_settings", **{FIELD: None}, time_zone="Asia/Kolkata"))["changed"] == ["time_zone"]
    assert held(send.uid) is False


def test_an_account_that_lets_its_assistant_only_read_and_log_can_still_turn_it_off(send):
    services.set_claude_can(send.uid, "log")
    turn(send, False)
    assert held(send.uid) is False


def test_an_account_with_no_time_zone_can_turn_it_off_by_its_assistant_and_on_settings(send):
    with db.session_scope() as s:
        s.get(User, send.uid).time_zone = None
    turn(send, False)
    assert held(send.uid) is False
    assert post(send.client, "/settings", card="questions", suggest_questions="on").status_code == 303
    assert held(send.uid) is True


def test_one_person_s_switch_is_no_other_one_s(send, make_user):
    other = make_user(time_zone="UTC")
    turn(send, False)
    assert held(other.id) is True


# ---------------------------------------------------------------- Settings

def card(page: str) -> str:
    [found] = re.findall(r'<section class="card" id="questions".*?</section>', page, re.S)
    return found


def test_settings_draws_the_box_as_it_is_with_one_line_and_saves_both_ways(send):
    drawn = card(send.client.get("/settings").text)
    assert LABEL in drawn and LINE in " ".join(drawn.split())
    assert re.search(r'<input type="checkbox" name="suggest_questions" value="on" checked', drawn)
    assert re.search(r'<input type="hidden" name="key" value="[\w-]{22}">\s*</form>', drawn) and "<script" not in drawn
    for sent, now, ticked in (({}, False, False), ({"suggest_questions": "on"}, True, True)):
        r = post(send.client, "/settings", card="questions", **sent)
        assert r.status_code == 303 and r.headers["location"].endswith("/settings?saved=questions#questions")
        page = card(send.client.get(r.headers["location"]).text)
        assert held(send.uid) is now and ("checked" in page) is ticked
        assert f'<p class="ok">{web.SETTINGS_SAVED["questions"]}</p>' in page
        again = post(send.client, "/settings", card="questions", **sent)
        assert "saved=unchanged" in again.headers["location"]


def test_the_card_of_what_an_assistant_may_do_says_it_can_turn_them_off_and_all_it_said_before(send):
    old, now = web.CLAUDE_CAN_LINES["log_delete"], web.claude_can_lines()["log_delete"]
    assert now.replace(", turn Spotter's questions off or on,", ",") == old and now != old
    assert now.replace("'", "&#39;") in send.client.get("/settings").text


@pytest.mark.parametrize("value", ["banana", "2", "None", "o\u0000n", "on off"])
def test_a_bad_value_is_refused_on_the_card_with_nothing_changed(send, value):
    turn(send, False)
    r = post(send.client, "/settings", card="questions", suggest_questions=value)
    assert r.status_code == 400 and web.QUESTIONS_ERROR in card(r.text) and "checked" not in card(r.text)
    assert held(send.uid) is False


def test_the_form_sent_twice_saves_once_and_without_its_token_not_at_all(send):
    r = send.client.post("/settings", data={"card": "questions"})
    assert r.status_code == 403 and held(send.uid) is True
    key = re.search(r'name="key" value="([^"]+)"', card(send.client.get("/settings").text)).group(1)
    assert post(send.client, "/settings", card="questions", key=key).status_code == 303
    turn(send, True)
    post(send.client, "/settings", card="questions", key=key)
    assert held(send.uid) is True


def test_with_two_tabs_the_last_one_saved_is_what_holds_and_no_other_card_touches_it(send):
    first, second = (card(send.client.get("/settings").text) for _ in range(2))
    keys = [re.search(r'name="key" value="([^"]+)"', page).group(1) for page in (first, second)]
    post(send.client, "/settings", card="questions", key=keys[0])
    post(send.client, "/settings/targets", calorie_target_kcal="2000")
    post(send.client, "/settings", card="units", weight_unit="lb", distance_unit="mi")
    assert held(send.uid) is False
    post(send.client, "/settings", card="questions", key=keys[1], suggest_questions="on")
    assert held(send.uid) is True


# ---------------------------------------------------------------- the export, the erase and the privacy page

def files(uid, **more) -> dict:
    return services.export_data(uid, **more)["files"]


def test_the_export_names_it_only_while_it_is_off_and_says_what_its_absence_means(send):
    before = files(send.uid)
    turn(send, False)
    off = files(send.uid)
    [row] = csv.DictReader(io.StringIO(off["account.csv"].lstrip("\ufeff")))
    assert row[FIELD] == "false" and tuple(row) == (*export.ACCOUNT_COLUMNS, FIELD)
    said = " ".join(off["README.txt"].split())
    assert f"{FIELD} is false because you turned it off" in said and "no such column" in said
    assert files(send.uid, legacy=True)["README.txt"] == export.README
    turn(send, True)
    after = files(send.uid)
    assert (after["account.csv"], after["README.txt"]) == (before["account.csv"], before["README.txt"])
    assert FIELD not in before["account.csv"] and FIELD not in before["README.txt"]


def test_stop_keeping_my_health_data_leaves_it_as_it_is(send, clock):
    clock(hour=21)
    eat(send)
    turn(send, False)
    web.stop_health(send.uid)
    assert asked(send.uid) == [] and held(send.uid) is False


def test_the_privacy_page_names_it(web_client):
    page = web_client(contact_email="help@example.com", operator_name="Test Person", operator_city="Testcity",
                      operator_state="Teststate").get("/privacy")
    assert page.status_code == 200 and "whether Spotter may suggest a question" in " ".join(page.text.split())


# ---------------------------------------------------------------- a store not switched

def test_with_a_store_not_switched_there_is_no_such_setting(web_client):
    client = web_client()
    sign_in(client)
    user = only_user()
    token = sign(claims(sub=user.subject), seed=False)
    assert FIELD not in call(client, token, "whoami")
    assert FIELD not in listed(client, token)["update_settings"]["inputSchema"]["properties"]
    refused = call(client, token, "update_settings", suggest_questions=False)
    assert refused["error"] == "invalid_field" and FIELD not in refused["fix"]
    out = services.update_settings(user.id, {FIELD: False}, "web")
    assert out["error"] == "invalid_field" and FIELD not in out["fix"]
    assert 'id="questions"' not in client.get("/settings").text
    assert post(client, "/settings", card="questions").status_code == 400  # as any other card's name: a zone, and none sent
    assert held(user.id) is True and FIELD not in files(user.id)["account.csv"]
