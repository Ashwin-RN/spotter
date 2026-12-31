"""The first chat (contract first-chat.md, part A): what whoami's setup asks, what is kept of the answers and in what order, and
that nothing is asked twice, by any AI. Through the app's own MCP endpoint, on made-up data; no network."""
import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import agent_text, db, services, users, wants, web
from app.memory_store import MemoryNote, PersonOrder
from app.models import User
from app.services import account, consent, memory
from app.want_store import PersonWant
from tests.conftest import claims, sign
from tests.test_calls_first_log import FIRST, no_zone
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, choose, ok, person, save, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

PICKS = tuple(question.name for question in wants.QUESTIONS)
OPEN = [
    "What are you working towards? Say it your way, as many things as you like, the most important first. Getting better at a "
    "sport, a first 10k, a stronger squat, a lighter body, more energy, keeping up with the kids, or only keeping a record: "
    "anything goes.",
    "Is there anything I should always keep in mind? The time you have, what you train with, a coach's plan, or something you "
    "would rather I never bring up.",
    "If you like, what does your usual week look like?"]
NEXT_YEAR = (DAY + timedelta(days=200)).isoformat()
WEIGHT = {"kind": "bodyweight", "start_value": 80, "target_value": 75, "target_date": NEXT_YEAR}
BENCH = {"kind": "lift", "exercise": "Bench Press", "start_value": 60, "target_value": 80, "target_date": NEXT_YEAR}


def noted(kind: str, text: str, *about: str) -> dict:
    return {"kind": "context", "details": {"text": text, "kind": kind, "about": list(about), "lasts": "until changed"}}


KIDS = noted("aim", "Keep up with the kids by summer, maybe", "energy")
SURF = noted("aim", "Get better at surfing", "surfing")
TIME = noted("limit", "Never more than 45 minutes", "workouts")


@pytest.fixture
def chat(site):  # noqa: F811
    """A new person whose notes are kept and shared: (call one function, their id)."""
    client, token, uid, _ = site
    choose(uid, True, True)
    return (lambda function, **sent: call(client, token, function, **sent)), uid


def kept(ask, *notes) -> list[int]:
    """The ids of some notes, saved in one call."""
    return [row["id"] for row in ok(ask("log", items=list(notes)))["results"]]


def goal(ask, sent=WEIGHT) -> int:
    return ok(ask("set_goal", **sent))["goal"]["id"]


def order(uid) -> list[str]:
    with db.new_session() as s:
        rows = list(s.scalars(select(PersonOrder).where(PersonOrder.user_id == uid).order_by(PersonOrder.place)))
    assert [row.place for row in rows] == list(range(1, len(rows) + 1))
    return [f"{row.kind}:{row.ref_id}" for row in rows]


def answers(uid) -> dict:
    with db.new_session() as s:
        return {row.name: row.answer for row in s.scalars(select(PersonWant).where(PersonWant.user_id == uid))}


# ---------------------------------------------------------------- the whole of it

def test_the_first_chat_from_the_first_line_to_a_second_ai_that_has_nothing_to_ask(site, chat):  # noqa: F811
    ask, uid = chat
    client, _token, _, _ = site
    me = ok(ask("whoami"))
    setup = me["setup"]
    assert list(setup) == ["missing", "how", "first", "questions"]
    assert setup["first"] == OPEN and setup["missing"] == ["towards", *PICKS]
    assert setup["questions"] == [
        {"name": q.name, "asks": q.asks, "choices": [{"value": c.value, "words": c.words} for c in q.choices]} for q in wants.QUESTIONS]
    assert "setup" not in me["new_account_note"] and "your_ai" not in json.dumps(me)

    ten_k = goal(ask, {"kind": "distance", "exercise": "Outdoor Run", "start_value": 4, "target_value": 10, "target_date": NEXT_YEAR})
    kids, limit, week = kept(ask, KIDS, TIME, noted("fact", "Monday and Thursday gym, Sunday a run", "workouts"))
    done = ok(ask("update_settings", details={"towards": [f"note:{kids}", f"goal:{ten_k}"]}))
    assert done["changed"] == ["towards"] and "offer" not in done
    assert done["summary"].startswith("What you work towards: your order is kept.")
    assert order(uid) == [f"note:{kids}", f"goal:{ten_k}"]
    with db.new_session() as s:
        assert {n.id: (n.kind, n.text) for n in s.scalars(select(MemoryNote).where(MemoryNote.user_id == uid))} == {
            kids: ("aim", KIDS["details"]["text"]), limit: ("limit", TIME["details"]["text"]),
            week: ("fact", "Monday and Thursday gym, Sunday a run")}

    setup = ok(ask("whoami"))["setup"]
    assert "first" not in setup and setup["missing"] == list(PICKS)
    ok(ask("update_settings", details={q.name: q.choices[0].value for q in wants.QUESTIONS}))
    with db.new_session() as s:
        subject = s.get(User, uid).subject
    other = sign(claims(sub=subject, client_id="another_app"), seed=False)
    assert "setup" not in ok(call(client, other, "whoami"))
    first = ok(call(client, other, "log", items=[FIRST["bodyweight"][0]]))["first_log"]
    assert first == f"{agent_text.FIRST_LOG} {agent_text.FIRST_LOG_IMPORT}"  # asked already, and a goal is open


def test_a_skip_of_everything_is_kept_and_nothing_is_asked_again(site, chat):  # noqa: F811
    ask, uid = chat
    done = ok(ask("update_settings", details=dict.fromkeys(("towards", *PICKS))))
    assert set(done["changed"]) == {"towards", *PICKS} and "What you work towards: skipped." in done["summary"]
    assert answers(uid) == dict.fromkeys(("towards", *PICKS)) and order(uid) == []
    assert "setup" not in ok(ask("whoami"))
    assert ok(ask("update_settings", towards=None))["changed"] == []
    assert agent_text.FIRST_LOG_QUESTIONS not in ok(ask("log", items=[FIRST["food"][0]]))["first_log"]


# ---------------------------------------------------------------- asked or not, and when it is offered

def test_the_open_questions_and_the_picks_are_each_missing_by_themselves(chat):
    ask, uid = chat
    ok(ask("update_settings", towards=[]))  # nothing to name is a skip
    setup = ok(ask("whoami"))["setup"]
    assert setup["missing"] == list(PICKS) and account.SETUP_FIRST not in setup["how"] and account.SETUP_ASK in setup["how"]
    with db.session_scope() as s:
        for row in s.scalars(select(PersonWant).where(PersonWant.user_id == uid)):
            s.delete(row)
    ok(ask("update_settings", **dict.fromkeys(PICKS)))  # a skip of each pick skips none of the open ones
    setup = ok(ask("whoami"))["setup"]
    assert setup["missing"] == ["towards"] and "questions" not in setup
    assert account.SETUP_FIRST in setup["how"] and account.SETUP_ASK not in setup["how"]


def test_how_says_when_to_ask_and_in_what_order_and_what_is_never_asked(site, chat):  # noqa: F811
    ask, uid = chat
    no_zone(uid)
    how = ok(ask("whoami"))["setup"]["how"]
    said = [how.index(words) for words in (
        "time_zone_note", "greets Spotter", "first: ask these in one message", "each can be skipped", "with set_goal, with its number", "else as text",
        "kind limit", "kind fact", '"By summer" stays "by summer"', "with towards", "what was kept, line by line",
        "one follow-up that fits", "never forced", "Never ask about an injury, a medicine, age or sex",
        "today's weight only for a weight goal", "questions: picks with choices")]
    assert said == sorted(said)
    assert "new_account_note" not in how and len(how) < 1500  # every new person's AI reads it in one go


def test_the_set_up_is_offered_with_the_first_entry_while_anything_is_not_asked(chat):
    ask, _ = chat
    ok(ask("update_settings", **dict.fromkeys(PICKS)))
    said = ok(ask("log", items=[FIRST["bodyweight"][0]]))["first_log"]
    assert said == f"{agent_text.FIRST_LOG} {agent_text.FIRST_LOG_QUESTIONS} {agent_text.FIRST_LOG_IMPORT}"
    assert "first_log" not in ok(ask("log", items=[FIRST["food"][0]]))


def test_a_first_goal_is_offered_by_the_call_that_settles_the_last_question_of_either_sort(chat):
    ask, _ = chat
    assert "offer" not in ok(ask("update_settings", **dict.fromkeys(PICKS)))
    assert "offer" in ok(ask("update_settings", towards=None))
    assert "offer" not in ok(ask("update_settings", towards=None))


# ---------------------------------------------------------------- the order

def test_the_names_sent_go_first_and_the_rest_keep_their_order(chat):
    ask, uid = chat
    weight, bench = goal(ask), goal(ask, BENCH)
    kids, surf = kept(ask, KIDS, SURF)
    a, b, c, d = f"goal:{weight}", f"goal:{bench}", f"note:{kids}", f"note:{surf}"
    ok(ask("update_settings", towards=[a, c, b]))
    assert order(uid) == [a, c, b]  # the one not named has no place
    assert ok(ask("update_settings", towards=[b]))["changed"] == ["towards"] and order(uid) == [b, a, c]
    ok(ask("update_settings", towards=[d, c]))
    assert order(uid) == [d, c, b, a]
    assert ok(ask("update_settings", towards=[d, c]))["changed"] == []
    assert ok(ask("update_settings", towards=None))["changed"] == [] and order(uid) == [d, c, b, a]  # a skip takes nothing back


def test_a_new_note_takes_no_place_until_it_is_given_one(chat):
    ask, uid = chat
    kids, surf = kept(ask, KIDS, SURF)
    ok(ask("update_settings", towards=[f"note:{surf}", f"note:{kids}"]))
    new, = kept(ask, {**SURF, "details": {**SURF["details"], "text": "Ride a green wave"}})
    ok(ask("edit_entry", kind="context", entry_id=surf, revision=1, state="done"))
    assert f"note:{new}" not in order(uid)
    ok(ask("update_settings", towards=[f"note:{new}", f"note:{kids}"]))
    assert order(uid)[:2] == [f"note:{new}", f"note:{kids}"]


def test_one_that_is_closed_keeps_its_place_for_when_it_is_opened_again(chat):
    ask, uid = chat
    weight, bench = goal(ask), goal(ask, BENCH)
    a, b = f"goal:{weight}", f"goal:{bench}"
    ok(ask("update_settings", towards=[a, b]))
    ok(ask("set_goal", goal_id=weight, status="dropped", revision=1))
    assert ok(ask("update_settings", towards=[b]))["changed"] == ["towards"] and order(uid) == [b, a]
    assert ask("update_settings", towards=[a])["error"] == "invalid_field" and order(uid) == [b, a]


@pytest.mark.parametrize("sent", ["goal:{0}, note:{1}", '["goal:{0}", "note:{1}"]', ["Goal: {0}", "context:{1}", "goal:{0}"]])
def test_the_ways_an_ai_writes_the_list_are_read_as_one(chat, sent):
    ask, uid = chat
    ids = goal(ask), *kept(ask, KIDS)
    sent = [one.format(*ids) for one in sent] if isinstance(sent, list) else sent.replace("{0}", str(ids[0])).replace("{1}", str(ids[1]))
    ok(ask("update_settings", towards=sent))
    assert order(uid) == [f"goal:{ids[0]}", f"note:{ids[1]}"]


def test_what_is_not_theirs_is_closed_or_is_no_aim_is_refused_by_name_and_nothing_is_written(chat, person):  # noqa: F811
    ask, uid = chat
    mine, closed = goal(ask), goal(ask, BENCH)
    ok(ask("set_goal", goal_id=closed, status="dropped", revision=1))
    theirs = ok(services.set_goal(person, dict(WEIGHT), "web"))["goal"]["id"]
    choose(person, True, True)
    their_aim = save(person, "Get better at surfing", kind="aim")["id"]
    limit, over, dropped = kept(ask, TIME, KIDS, SURF)
    ok(ask("edit_entry", kind="context", entry_id=over, revision=1, state="done"))
    ok(ask("delete_entry", kind="context", entry_id=dropped, revision=1))
    for name in (f"goal:{theirs}", f"goal:{closed}", f"note:{limit}", f"note:{over}", f"note:{dropped}", f"note:{their_aim}",
                 "goal:999999999999999999"):
        said = ask("update_settings", towards=[f"goal:{mine}", name], weight_unit="lb")
        assert said["error"] == "invalid_field" and said["field"] == "towards", said
        assert said["message"].endswith(f"these are not among them: {name}."), said
    for name in ("bench", "goal", "7", "aim of mine:3", "goal:-1"):
        said = ask("update_settings", towards=[f"goal:{mine}", name], weight_unit="lb")
        assert said["error"] == "invalid_field" and f"'{name}'" in said["message"] and "goal:3 or note:12" in said["fix"], said
    assert order(uid) == [] and answers(uid) == {}
    assert ok(ask("whoami"))["units"]["weight"] == "kg"


@pytest.mark.parametrize("keep", [False, True], ids=["off", "private"])
def test_with_notes_off_or_private_goals_alone_are_taken_and_no_answer_says_what_is_stored(chat, keep):
    ask, uid = chat
    mine, [aim] = goal(ask), kept(ask, KIDS)
    choose(uid, keep, False)
    said = [ask("update_settings", towards=[f"note:{n}"]) for n in (aim, aim + 1)]
    assert said[0]["message"].replace(str(aim), "?") == said[1]["message"].replace(str(aim + 1), "?")
    assert "it takes goals alone" in said[0]["message"] and answers(uid) == {}
    ok(ask("update_settings", towards=[f"goal:{mine}"]))
    assert order(uid) == [f"goal:{mine}"]
    if not keep:  # the save says it, and the goals stay
        assert "notes are off" in ok(ask("log", items=[FIRST["bodyweight"][0], SURF]))["summary"]


# ---------------------------------------------------------------- the words

def test_the_rule_to_paste_and_the_one_line_that_starts_it():
    assert agent_text.PASTE_RULE == (
        "My own fitness record is in Spotter. When I tell you about my own training, food, body weight, sleep or a goal, log it "
        "there in the same reply, and say it is saved only once Spotter says so. What other people did is not mine to log. When I "
        "ask about any of these, look in Spotter before you answer, and quote its numbers instead of working out your own. What I "
        "say about myself that matters for my training, food or body goes in Spotter as a note too; if notes are off there, tell "
        "me. General questions need no look-up.")
    assert agent_text.SETUP_MESSAGE == "Set up Spotter with me, and use it for my diet and exercise in all our chats."


def test_the_page_of_update_settings_says_what_towards_takes(chat):
    ask, _ = chat
    page = json.dumps(ok(ask("guide", topic="update_settings")))
    assert "what matters most now, send towards" in page and "goal:3" in page and "note:12" in page

# ---------------------------------------------------------------- notes from the day they join (A10)

@pytest.fixture
def joiner(site):  # noqa: F811
    """Someone who has ticked no box yet, by id."""
    return users.create_user("user_who_joins", "joins@example.com", None).id


def said(uid) -> tuple[bool, bool, int]:
    with db.new_session() as s:
        held = memory.choices(s, uid)
    return held["keep"], held["share"], held["revision"]


@pytest.mark.parametrize("boxes, keep, share", [
    (["terms"], False, False), (["terms", "health"], True, False), (["terms", "health", "assistant"], True, True)])
def test_notes_are_as_the_boxes_they_ticked_until_they_choose(joiner, boxes, keep, share):
    assert said(joiner) == (False, False, 0)
    consent.agree(joiner, boxes)
    assert said(joiner) == (keep, share, 0)


def test_a_yes_to_the_older_words_turns_no_notes_on(joiner, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(consent, "POLICY_DATE", consent.NOTES_SINCE - timedelta(days=1))
        consent.agree(joiner, consent.BOXES)
    with db.new_session() as s:
        assert consent.can_share(joiner, s)  # the yes itself still stands
    assert said(joiner) == (False, False, 0)


def test_what_they_choose_on_settings_stands_over_the_boxes(joiner):
    consent.agree(joiner, consent.BOXES)
    assert memory.set_choices(joiner, keep=False, share=False, revision=0)["revision"] == 1
    assert said(joiner) == (False, False, 1)
    consent.take_back(joiner, "assistant")
    consent.agree(joiner, ["assistant"])
    assert said(joiner) == (False, False, 1)


def test_a_box_taken_back_takes_its_notes_with_it(joiner):
    consent.agree(joiner, consent.BOXES)
    consent.take_back(joiner, "assistant")
    assert said(joiner) == (True, False, 0)
    consent.take_back(joiner, "health")
    assert said(joiner) == (False, False, 0)


def test_the_boxes_name_what_they_turn_on():
    words = {box["name"]: "".join(text for text, _ in box["line"]) for box in web.CONSENT_BOXES}
    assert "and what I tell it about myself: aims and notes" in words["health"] and "notes" in words["assistant"]
