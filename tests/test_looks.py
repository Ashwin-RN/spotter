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


def test_one_person_s_look_is_not_another_s(chat):
    with db.session_scope() as s:
        other = User(provider="workos", subject="user_01ANOTHER", time_zone="UTC", created_at=db.utcnow(), updated_at=db.utcnow(), last_seen_at=db.utcnow())
        s.add(other)
        s.flush()
        uid = other.id
    pick(uid, colour="#ff0000", hide=["protein"], cards="never")
    chat.settings(**GOALS)
    tile = chat.tile(**MEAL)
    assert "look" not in chat.card and names(tile) == ["Calories", "Protein"]


def test_a_look_is_no_answer_to_the_set_up(chat):
    with db.new_session() as s:
        before = follow_up._said(s, s.get(User, chat.uid), DAY)
    pick(chat.uid, colour="#ff0000")
    with db.new_session() as s:
        assert follow_up._said(s, s.get(User, chat.uid), DAY) == before


def test_the_answer_says_what_the_person_would_not_expect(chat):
    assert "too dark" in pick(chat.uid, colour="#004d00")["summary"] and "too dark" not in pick(chat.uid, colour="#2ec27e")["summary"]
    assert "limit note" in pick(chat.uid, hide=["carbs"])["summary"]
    assert "no protein goal" in pick(chat.uid, lead="protein")["summary"]
    chat.settings(**GOALS)
    assert "no protein goal" not in pick(chat.uid, lead="protein")["summary"]


# ================================================================ on the card after a log

def test_no_choice_leaves_the_card_as_it_was(chat):
    chat.settings(**GOALS)
    tile = chat.tile(**MEAL)
    assert set(chat.card) == {"tiles", "lines", "card"} and tile["figure"] == "592 kcal" and names(tile) == ["Calories", "Protein"]


def test_the_colours_and_the_bar_go_with_the_figures(chat):
    chat.settings(**GOALS)
    before = chat.tile(**MEAL)
    pick(chat.uid, colour="#2ec27e", chart="dial")
    chat.send(**{**MEAL, "allow_repeat": True})
    assert chat.card["look"] == {"names": look.names("#2ec27e"), "chart": "dial"} and names(chat.card["tiles"][0]) == names(before)


def test_what_is_left_out_is_on_no_meal_s_card_nor_on_a_correction_s_line(chat):
    chat.settings(**GOALS)
    pick(chat.uid, hide=["calories"])
    tile = chat.tile(**MEAL)
    assert names(tile) == ["Protein"] and tile["figure"] == "37 g protein" and not any("kcal" in text for text in texts(chat.card))
    assert "592 kcal" in chat.said["summary"]  # the words are the assistant's still
    with db.new_session() as s:
        entry = s.scalar(select(FoodLog).where(FoodLog.user_id == chat.uid, FoodLog.description == "Salmon"))
    line = chat.line("edit_entry", kind="food", entry_id=entry.id, revision=entry.revision, details={"kcal": 400, "protein_g": 31})
    assert line["name"] == "Changed: Salmon" and "31 g" in str(line) and not any("kcal" in text for text in texts(line))
    line = chat.line("edit_entry", kind="food", entry_id=entry.id, revision=entry.revision + 1, details={"kcal": 410})
    assert line["name"] == "Changed: Salmon" and not any("kcal" in text or "410" in text for text in texts(line))


def test_a_look_leaves_out_figures_and_never_words(chat):
    pick(chat.uid, hide=["protein", "fat"])
    chat.send(**food(("Bar", 200, {"protein_g": 20})))
    line = chat.line("edit_entry", kind="food", entry_id=chat.said["ids"][0], revision=1, details={"description": "Protein Bar"})
    assert "Protein Bar" in line["words"]
    part = {"movement": "deadlift", "reps": 5, "weight_kg": 100, "setup": "fat grip"}
    tile = chat.tile(kind="lifts", parts=[part] * 3)
    pick(chat.uid, show=["protein", "fat"])
    chat.clock[0] += timedelta(days=1)
    assert tile["sets"]["blocks"] == chat.tile(kind="lifts", parts=[part] * 3)["sets"]["blocks"]


def test_a_large_figure_says_when_a_food_of_it_is_not_known(chat):
    chat.settings(**GOALS)
    pick(chat.uid, lead="protein", size="short")
    tile = chat.tile(**food(("Eggs", 200, {"protein_g": 18, "macros_estimated": False}), ("Curry", 400, {})))
    assert tile["figure"] == "18 g protein" and "Protein not logged for 1 food" in tile["note"]


def test_only_who_chose_so_has_another_figure_large(chat):
    chat.settings(**GOALS)
    ok(memory.save(chat.uid, {"text": "Never bring up calories", "kind": "limit", "about": ["food"], "lasts": "until changed", "unsaid": ["calories"]}, "web"))
    pick(chat.uid, hide=["fat"])
    assert "figure" not in chat.tile(**MEAL)


def test_the_answer_keeps_to_the_person_s_limits(chat):
    ok(memory.save(chat.uid, {"text": "Never bring up protein", "kind": "limit", "about": ["food"], "lasts": "until changed", "unsaid": ["protein"]}, "web"))
    said = pick(chat.uid, lead="protein")["summary"]
    assert "limit note" in said and "calories first" in said and "protein goal" not in said


def test_what_a_call_says_of_an_example_is_so(chat):
    assert "dry_run" in ok(looks.set_look(chat.uid, {"cards": "never", "keep": False}, "claude")) and rows(chat.uid) == {}
    said, card = show(chat, show=["protein"])
    assert said["summary"].startswith("An example") and card["tiles"]


def test_a_food_entry_still_has_a_card_with_its_calories_left_out(chat):
    pick(chat.uid, hide=["calories"])
    card = chat.send(**food(("Rice", 400, {})))
    assert card and not any("kcal" in text for text in texts(card))


def test_a_limit_wins_over_what_leads(chat):
    chat.settings(**GOALS)
    pick(chat.uid, lead="protein")
    ok(memory.save(chat.uid, {"text": "Never bring up protein", "kind": "limit", "about": ["food"], "lasts": "until changed", "unsaid": ["protein"]}, "web"))
    tile = chat.tile(**MEAL)
    assert names(tile) == ["Calories"] and not any("protein" in text.lower() for text in texts(chat.card))


def test_what_leads_is_the_large_figure_and_the_first_dial(chat):
    chat.settings(**GOALS, carbs_target_g=200)
    pick(chat.uid, lead="protein")
    tile = chat.tile(**MEAL)
    assert names(tile) == ["Protein", "Calories", "Carbs"] and tile["figure"] == "37 g protein"
    guessed = chat.tile(**food(("Eggs", 200, {"protein_g": 18, "macros_estimated": True}), meal="breakfast"))
    assert guessed["figure"] == "18 g protein" and guessed["note"].endswith("Estimated")
    unknown = chat.tile(**food(("Pie", 300, {}), meal="snack"))
    assert "figure" not in unknown and names(unknown)[0] == "Protein"


def test_a_figure_marked_as_a_guess_says_so_wherever_it_came_from(chat):
    """The entry's own mark decides, and not who sent it: a food logged from a saved guess is one too."""
    chat.send(**MEAL)
    with db.session_scope() as s:
        entries = s.scalars(select(FoodLog).where(FoodLog.user_id == chat.uid)).all()
        assert not any(e.estimated for e in entries)
        user = s.get(User, chat.uid)
        card = cards._Card(s, user, "log", {}, db.utcnow())
        tile = lambda: card._day_of_food(card.today, {e.id for e in entries})  # noqa: E731
        assert "Estimated" not in tile()["note"]
        entries[0].estimated = True
        assert tile()["note"].endswith("Estimated.") and [row[1] for row in tile()["foods"][0]].count("") <= 1
        assert sum("estimated" in row[1] for row in tile()["foods"][0]) == 1
        s.rollback()


def test_a_stated_figure_beside_guessed_calories_is_not_called_a_guess(chat):
    chat.settings(**GOALS)
    stated = {"protein_g": 18, "macros_estimated": False, "estimated": True, "portion": "a bowl"}
    marked = lambda tile: ("Estimated" in tile["note"], "estimated" in tile["foods"][-1][0][1])  # noqa: E731
    pick(chat.uid, lead="protein")
    assert marked(chat.tile(**food(("Dal", 200, stated)))) == (False, True)  # its calories are on the card, and are one
    pick(chat.uid, hide=["calories"])
    assert marked(chat.tile(**food(("Dal", 200, stated), meal="lunch"))) == (False, False)
    assert marked(chat.tile(**food(("Dal", 200, {**stated, "macros_estimated": True}), meal="snack"))) == (True, True)


def test_a_figure_that_is_not_tracked_can_not_lead(chat):
    pick(chat.uid, lead="fat")
    assert names(chat.tile(**MEAL))[0] == "Calories"


def test_a_short_card_has_no_graph_and_says_what_is_left_of_what_leads(chat):
    chat.settings(**GOALS)
    pick(chat.uid, size="short", lead="protein")
    tile = chat.tile(**MEAL)
    assert not {"dials", "foods", "trail"} & set(tile) and tile["note"].endswith("Left today: 83 g protein")
    for n in (14, 7):
        chat.send(**chat.lifts("squat", 100 - n, n=n))
    lift = chat.tile(**chat.lifts("squat", 100))
    assert "trail" not in lift and lift["best"] and lift["figure"] == "100 kg"
    assert "trail" not in chat.tile(**run(5, 30))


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

def test_an_example_is_a_meal_and_a_lift_that_say_what_they_are(chat):
    chat.settings(**GOALS)
    said, card = show(chat, colour="#2ec27e", chart="dial")
    meal, lift = card["tiles"]
    assert card["apart"] and card["look"] == {"names": look.names("#2ec27e"), "chart": "dial"}
    assert all(tile["name"].startswith("Example: ") for tile in card["tiles"]) and names(meal) == ["Calories", "Protein"]
    assert meal["figure"] == "592 kcal" and lift["trail"]["passed"] and rows(chat.uid) == {}


def test_an_example_is_of_the_person_s_own_goals_units_and_limits(chat):
    chat.settings(protein_target_g=90, weight_unit="lb")
    ok(memory.save(chat.uid, {"text": "Never bring up calories", "kind": "limit", "about": ["food"], "lasts": "until changed", "unsaid": ["calories"]}, "web"))
    _, card = show(chat, lead="protein")
    meal, lift = card["tiles"]
    assert names(meal) == ["Protein"] and meal["figure"] == "37 g protein" and lift["figure"] == "175 lb"
    assert not any("kcal" in text for text in texts(card))


def test_an_example_is_drawn_by_the_code_that_draws_a_real_meal(chat):
    chat.settings(**GOALS)
    _, card = show(chat, size="short")
    pick(chat.uid, size="short")
    real = chat.tile(**MEAL)
    assert set(card["tiles"][0]) == set(real) and "trail" not in card["tiles"][1]


def test_a_call_with_nothing_to_show_draws_nothing(chat):
    assert show(chat, cards="questions")[1] == cards.NOTHING
    refused = looks.set_look(chat.uid, {"chart": "pie"}, "claude")
    assert cards.example(chat.uid, "set_look", refused, db.utcnow()) == cards.NOTHING


def test_an_example_is_read_and_leaves_no_entry(chat):
    show(chat, colour="#ff0000")
    with db.new_session() as s:
        assert s.scalar(select(FoodLog.id).where(FoodLog.user_id == chat.uid)) is None
