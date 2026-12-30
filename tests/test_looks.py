"""A person's own look (app/services/looks.py) as it is kept, and as both cards, their quiet answers and the example take it.
Synthetic data through the MCP endpoint; no network; the clock is frozen."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import cards as page
from app import db, look, services
from app.services import cards, common, follow_up, looks, memory
from app.fitness_store import FoodLog
from app.models import User
from app.want_store import PersonWant
from tests.test_card_hook import SQUAT, ask  # noqa: F401 - fixtures
from tests.test_cards import chat, food, run, texts, weigh  # noqa: F401 - fixtures
from tests.test_question_card import ask as question
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, web_client  # noqa: F401 - fixtures

GOALS = {"calorie_target_kcal": 2000, "protein_target_g": 120}
MEAL = food(("Salmon", 312, {"protein_g": 30}), ("Potatoes", 280, {"protein_g": 7}))


def pick(uid, **choices):
    return ok(looks.set_look(uid, {"keep": True, **choices}, "claude"))


def show(chat, **choices):
    said = ok(looks.set_look(chat.uid, choices, "claude"))
    return said, cards.example(chat.uid, "set_look", said, db.utcnow())


def rows(uid):
    with db.new_session() as s:
        return dict(s.execute(select(PersonWant.name, PersonWant.answer).where(PersonWant.user_id == uid)).all())


def names(tile):
    return [dial["name"] for dial in tile.get("dials", ())]


# ================================================================ kept

def test_an_example_keeps_nothing_and_a_yes_keeps_only_what_was_named(chat):
    said = ok(looks.set_look(chat.uid, {"colour": "#2ec27e"}, "claude"))
    assert said["dry_run"] is True and said["look"]["colour"] == "#2ec27e" and rows(chat.uid) == {}
    assert "dry_run" not in pick(chat.uid, colour="#2ec27e") and pick(chat.uid, chart="dial")["changed"] == ["chart"]
    assert rows(chat.uid) == {"look_colour": "#2ec27e", "look_chart": "dial"}
    with db.new_session() as s:
        assert looks.of(s, chat.uid) == look.Look(colour="#2ec27e", chart="dial")


def test_what_was_sent_is_left_as_it_was(chat):
    sent = {"chart": "bar", "keep": True}
    ok(looks.set_look(chat.uid, sent, "claude"))
    assert sent == {"chart": "bar", "keep": True}


def test_the_way_back_is_1_call_and_needs_no_example(chat):
    pick(chat.uid, colour="#2ec27e", hide=["protein"], size="short", cards="never")
    said = ok(looks.set_look(chat.uid, {"standard": True}, "claude"))
    assert "dry_run" not in said and set(said["changed"]) == {"colour", "hide", "size", "cards"} and set(rows(chat.uid).values()) == {None}
    with db.new_session() as s:
        assert looks.of(s, chat.uid).standard


def test_turning_cards_off_is_kept_at_once(chat):
    assert "dry_run" not in ok(looks.set_look(chat.uid, {"cards": "never"}, "claude")) and rows(chat.uid) == {"look_cards": "never"}


@pytest.mark.parametrize("sent, code", [({}, "nothing_to_change"), ({"keep": True}, "nothing_to_change"), ({"keep": "yes", "chart": "bar"}, "invalid_field"),
                                        ({"standard": True, "chart": "bar"}, "invalid_field"), ({"chart": "bar", "colour": "teal", "keep": True}, "invalid_field")])
def test_a_refusal_keeps_nothing(chat, sent, code):
    refused = looks.set_look(chat.uid, sent, "claude")
    assert refused["error"] == code and refused["fix"] and rows(chat.uid) == {}


def test_a_look_is_no_answer_to_the_set_up(chat):
    with db.new_session() as s:
        before = follow_up._said(s, s.get(User, chat.uid), DAY)
    pick(chat.uid, colour="#ff0000")
    with db.new_session() as s:
        assert follow_up._said(s, s.get(User, chat.uid), DAY) == before


def test_the_answer_says_what_the_person_would_not_expect(chat):
    assert "too dark" in pick(chat.uid, colour="#004d00")["summary"] and "too dark" not in pick(chat.uid, colour="#2ec27e")["summary"]
    assert "limit note" in pick(chat.uid, hide=["carbs"])["summary"]
    assert "no protein target" in pick(chat.uid, lead="protein")["summary"]
    chat.settings(**GOALS)
    assert "no protein target" not in pick(chat.uid, lead="protein")["summary"]


# ================================================================ on the card after a log

def test_the_answer_keeps_to_the_person_s_limits(chat):
    ok(memory.save(chat.uid, {"text": "Never bring up protein", "kind": "limit", "about": ["food"], "lasts": "until changed", "unsaid": ["protein"]}, "web"))
    said = pick(chat.uid, lead="protein")["summary"]
    assert "limit note" in said and "calories first" in said and "protein target" not in said


def test_a_food_entry_still_has_a_card_with_its_calories_left_out(chat):
    pick(chat.uid, hide=["calories"])
    card = chat.send(**food(("Rice", 400, {})))
    assert card and not any("kcal" in text for text in texts(card))


# ================================================================ no card

@pytest.mark.parametrize("choice, log, asked", [("questions", True, False), ("never", True, True)])
def test_a_person_with_no_cards_is_sent_nothing_to_draw(chat, choice, log, asked):
    for n in (21, 14, 7):
        chat.send(**chat.lifts("Bench Press", 80, n=n))
    pick(chat.uid, cards=choice)
    assert (chat.send(**weigh(80)) == cards.NOTHING) is log
    assert (question(chat, "bench press") == cards.NOTHING) is asked


def test_every_answer_of_a_function_with_a_card_says_draw_nothing(ask, monkeypatch):
    send = ask(cards=True)
    uid = only_user().id
    drawn = lambda answer: (answer.get("_meta") or {}).get(page.KEY)  # noqa: E731
    log = lambda **sent: send("tools/call", name="write_log", arguments=sent)  # noqa: E731
    pick(uid, cards="never")
    answers = [log(**SQUAT, key="the-same-call-1"), log(**SQUAT, key="the-same-call-1"), log(kind="lifts", parts=[{"movement": "squat", "reps": -1}]),
               send("tools/call", name="get_figures", arguments={"show": ["squat"]}), send("tools/call", name="get_figures", arguments={"show": ["???"]})]
    assert [drawn(answer) for answer in answers] == [cards.NOTHING] * len(answers)
    assert drawn(send("tools/call", name="read_log", arguments={})) is None
    monkeypatch.setattr(common, "WRITE_LIMIT", 0)
    over = log(**SQUAT)
    assert over["structuredContent"]["error"] == "too_many_writes" and drawn(over) == cards.NOTHING


def test_a_crash_before_the_work_draws_nothing_too(ask, monkeypatch):
    from app.mcp_server import Wrapper
    send = ask(cards=True)

    async def broken(*_):
        raise RuntimeError
    monkeypatch.setattr(Wrapper, "_account", broken)
    log = lambda: send("tools/call", name="write_log", arguments=SQUAT)  # noqa: E731
    assert page.KEY not in (log().get("_meta") or {})
    pick(only_user().id, cards="never")
    crashed = log()
    assert crashed["structuredContent"]["error"] == "internal_error" and crashed["_meta"][page.KEY] == cards.NOTHING


def test_a_look_that_can_not_be_read_is_the_standard_one(chat, monkeypatch):
    monkeypatch.setattr(looks, "of", lambda *a: 1 / 0)
    assert looks.off(chat.uid, "log") is False


# ================================================================ the example

def test_a_call_with_nothing_to_show_draws_nothing(chat):
    assert show(chat, cards="questions")[1] == cards.NOTHING
    refused = looks.set_look(chat.uid, {"chart": "pie"}, "claude")
    assert cards.example(chat.uid, "set_look", refused, db.utcnow()) == cards.NOTHING


def test_an_example_is_read_and_leaves_no_entry(chat):
    show(chat, colour="#ff0000")
    with db.new_session() as s:
        assert s.scalar(select(FoodLog.id).where(FoodLog.user_id == chat.uid)) is None
