"""The switch for the questions (contract figures-phase-1, 1n): on for everyone, turned off and on by the person on
Settings or through their assistant, what it stops, what it never stops, and where it is read. Through the app's own MCP
endpoint and pages with every store switched. Synthetic data only; no network."""
import csv
import io
import re
import threading

import pytest
from sqlalchemy import event, func, select

from app import agent_text, calllog, db, services, shape_store, web
from app.models import User
from app.services import asks, export
from tests import signed_in
from tests.test_asks import FOOD, asked, clock, eat, towards_said, trained_before, weigh  # noqa: F401 - fixtures
from tests.test_day_facts import ago, send  # noqa: F401 - fixture
from tests.test_rebirth_activity_surfaces import listed
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

FIELD = "suggest_questions"
LABEL = "Let Spotter suggest a question"
LINE = "Your assistant may ask after you log, at most 1 a day."


def turn(send, on: bool) -> dict:
    return ok(send("update_settings", **{FIELD: on}))


def held(uid) -> bool:
    with db.new_session() as s:
        return asks.choice(s, uid)[0]


def kept(uid) -> list:
    """The person's rows of question_choice: (suggest, said_at) of each."""
    with db.new_session() as s:
        return [(row.suggest, row.said_at) for row in s.scalars(select(shape_store.QuestionChoice).where(
            shape_store.QuestionChoice.user_id == uid))]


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


def test_off_costs_one_read_of_the_choice_and_nothing_more(send, clock):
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
        assert "FROM question_choice" in seen[0] and (len(seen) > 1) is on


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


# ---------------------------------------------------------------- where it is kept: one row a person at most

def test_no_row_is_on_and_each_time_it_is_said_the_one_row_holds_it_and_when(send, clock):
    assert kept(send.uid) == [] and held(send.uid) is True
    for minute, on in enumerate((True, False, False, True, True)):
        clock(hour=12, minute=minute)
        turn(send, on)
        assert kept(send.uid) == [(on, db.utcnow())]


def test_said_many_times_at_once_leaves_one_row_and_no_error(send):
    start, out = threading.Barrier(6), []

    def say(on):
        start.wait(30)
        out.append(services.update_settings(send.uid, {FIELD: on}, "web"))

    threads = [threading.Thread(target=say, args=(n % 2 == 0,)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert len(out) == 6 and not any("error" in one for one in out), out
    assert len(kept(send.uid)) == 1


def test_the_clean_up_leaves_it_and_the_account_s_delete_takes_it_and_no_one_elses(send, clock, make_user, monkeypatch):
    other = make_user(time_zone="UTC").id
    turn(send, False)
    services.update_settings(other, {FIELD: False}, "web")
    clock(asks.KEPT_DAYS * 2)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    calllog.sweep()
    assert calllog._swept_keys is not None and len(kept(send.uid)) == len(kept(other)) == 1
    assert services.delete_account(send.uid)["deleted"] is True
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(shape_store.QuestionChoice)) == 1 and held(other) is False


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
        assert s.get(User, send.uid).calorie_target_kcal is None
    assert held(send.uid) is True and kept(send.uid) == []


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

def switch(page: str) -> dict:
    """The row of the questions as Settings draws it: what it is set to, whether it is open, the box and whether it is
    ticked, the words beside it, what the form sends unseen, and the line of a refusal or None."""
    panel = signed_in.panel(page, "Your assistant")
    row = signed_in.row(panel, "Ask me questions")
    [form], [box] = row.find_all("form"), [i for i in row.find_all("input") if i.attrs.get("type") == "checkbox"]
    said = [signed_in.text(p) for p in row.find_all("p", "error")]
    return {"set_to": signed_in.rows(panel)["Ask me questions"], "open": "open" in row.attrs,
            "box": (box.attrs["name"], box.attrs["value"]), "ticked": "checked" in box.attrs,
            "invalid": "aria-invalid" in box.attrs,
            "words": signed_in.text(row.find_all("label")[0]), "sent": signed_in.sends(form), "error": said[0] if said else None}


def test_settings_draws_the_box_as_it_is_with_one_line_and_saves_both_ways(send):
    page = send.client.get("/settings").text
    drawn = switch(page)
    assert re.fullmatch(r"[\w-]{22}", drawn["sent"].pop("key")) and drawn["sent"].pop("csrf_token")
    assert drawn == {"set_to": "Yes", "open": False, "box": (FIELD, "on"), "ticked": True, "invalid": False,
                     "words": f"{LABEL} {LINE}", "error": None,
                     "sent": {"button": "Save", "to": "post /settings#questions", "card": "questions"}}
    for sent, now, ticked in (({}, False, False), ({"suggest_questions": "on"}, True, True)):
        r = post(send.client, "/settings", card="questions", **sent)
        assert r.status_code == 303 and r.headers["location"].endswith("/settings?saved=questions#questions")
        page = send.client.get(r.headers["location"]).text
        assert held(send.uid) is now and (switch(page)["ticked"], switch(page)["set_to"]) == (ticked, "Yes" if now else "No")
        # The saved line stands right over the list the address leads to.
        assert re.search(rf'<p class="ok">{web.SETTINGS_SAVED["questions"]}</p>\s*<div class="list on" id="questions">', page)
        again = post(send.client, "/settings", card="questions", **sent)
        assert "saved=unchanged" in again.headers["location"]


def test_the_card_of_what_an_assistant_may_do_says_it_can_change_settings(send):
    """2026-12-28, the owner asked for far fewer words: turning the questions off is one of the settings it can change."""
    now = web.CLAUDE_CAN_LINES["log_delete"]
    assert now == ("Your assistant can add, change and delete what is in your record, and change settings such as "
                   "your time zone, units and targets. Most deletes need your yes first. Undo brings a deleted entry back.")
    assert now.replace("'", "&#39;") in send.client.get("/settings").text


@pytest.mark.parametrize("value", ["banana", "2", "None", "o\u0000n", "on off"])
def test_a_bad_value_is_refused_in_its_row_with_nothing_changed(send, value):
    turn(send, False)
    r = post(send.client, "/settings", card="questions", suggest_questions=value)
    shown = switch(r.text)
    assert r.status_code == 400 and (shown["error"], shown["open"], shown["invalid"]) == (web.QUESTIONS_ERROR, True, True)
    assert (shown["ticked"], shown["set_to"]) == (False, "No") and r.text.count(web.QUESTIONS_ERROR) == 1
    assert held(send.uid) is False


def test_the_form_sent_twice_saves_once_and_without_its_token_not_at_all(send):
    r = send.client.post("/settings", data={"card": "questions"})
    assert r.status_code == 403 and held(send.uid) is True
    key = switch(send.client.get("/settings").text)["sent"]["key"]
    assert post(send.client, "/settings", card="questions", key=key).status_code == 303
    turn(send, True)
    post(send.client, "/settings", card="questions", key=key)
    assert held(send.uid) is True


def test_with_two_tabs_the_last_one_saved_is_what_holds_and_no_other_row_touches_it(send):
    keys = [switch(send.client.get("/settings").text)["sent"]["key"] for _ in range(2)]
    assert keys[0] != keys[1]
    post(send.client, "/settings", card="questions", key=keys[0])
    post(send.client, "/settings/targets", calorie_target_kcal="2000")
    post(send.client, "/settings", card="units", weight_unit="lb", distance_unit="mi")
    assert held(send.uid) is False
    post(send.client, "/settings", card="questions", key=keys[1], suggest_questions="on")
    assert held(send.uid) is True


# ---------------------------------------------------------------- the export, the erase and the privacy page

def files(uid, **more) -> dict:
    return services.export_data(uid, **more)["files"]


def test_the_export_names_it_on_or_off_and_says_what_each_means(send):
    before = files(send.uid)
    turn(send, False)
    off = files(send.uid)
    for held_then, said_then in ((before, "true"), (off, "false")):
        [row] = csv.DictReader(io.StringIO(held_then["account.csv"].lstrip("\ufeff")))
        assert row[FIELD] == said_then and tuple(row) == (*export.ACCOUNT_COLUMNS, FIELD)
        said = " ".join(held_then["README.txt"].split())
        assert f"{FIELD} is true while Spotter may suggest a question to ask you, and false once you turn that off" in said
    turn(send, True)
    after = files(send.uid)
    assert (after["account.csv"], after["README.txt"]) == (before["account.csv"], before["README.txt"])


def test_stop_keeping_my_health_data_leaves_it_as_it_is(send, clock):
    clock(hour=21)
    eat(send)
    turn(send, False)
    before = kept(send.uid)
    web.stop_health(send.uid)
    assert asked(send.uid) == [] and held(send.uid) is False and kept(send.uid) == before


def test_the_privacy_page_names_it(web_client):
    page = web_client(contact_email="help@example.com", operator_name="Test Person", operator_city="Testcity",
                      operator_state="Teststate").get("/privacy")
    assert page.status_code == 200 and "whether Spotter may suggest a question" in " ".join(page.text.split())
