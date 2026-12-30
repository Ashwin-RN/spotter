"""A card's figures come by its places alone (docs/contracts/card-says.md): `spotter/card` holds `card` or a bare `nothing`, and neither page
makes markup out of a word."""
import re
from pathlib import Path

import pytest
from sqlalchemy import select

from app import cards as pages
from app import db
from app.fitness_store import FoodLog
from app.models import User
from app.services import cards, plan_cards, question_card
from tests.test_cards import call, chat, food, weigh  # noqa: F401 - chat is a fixture
from tests.test_looks import MEAL, show
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

SOURCE = Path(__file__).resolve().parent.parent / "tools" / "question_card" / "src"
MAKES_MARKUP = re.compile(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|createContextualFragment|DOMParser|\beval\(|new Function")


@pytest.mark.parametrize("script", [pages.HERE / "look.js", pages.HERE / "log.js", *sorted(SOURCE.glob("*.ts*"))], ids=lambda path: path.name)
def test_no_script_of_a_card_makes_markup_out_of_words(script):
    assert not MAKES_MARKUP.search(script.read_text(encoding="utf-8"))


@pytest.mark.parametrize("bad", ["x.innerHTML = name", "eval(name)", "x.insertAdjacentHTML('beforeend', name)"])
def test_the_check_above_sees_markup(bad):
    assert MAKES_MARKUP.search(bad)


def test_what_a_page_is_handed_is_the_card_by_its_places_and_nothing_beside_it(chat):  # noqa: F811
    assert chat.send(items=[food(("Rice", 200, {})), chat.lifts("Back Squat", 90)]).keys() == {"card"}
    asked = question_card.of(chat.uid, call(chat.client, chat.token, "get_figures", show=["weight", "food"]))
    assert asked.keys() == {"card"} and show(chat, colour="#2ec27e")[1].keys() == {"card"}
    began = db.utcnow()
    goal = call(chat.client, chat.token, "set_goal", kind="bodyweight", target_value=75, weight_unit="kg")
    assert plan_cards.of(chat.uid, "set_goal", goal, began).keys() == {"card"}


def test_an_answer_with_no_card_is_a_bare_nothing(chat):  # noqa: F811
    chat.send(**weigh(80))
    assert chat.send("delete_entry", kind="bodyweight", entry_id=chat.said["id"], revision=1) == cards.NOTHING == {"nothing": True}


def test_a_food_marked_as_a_guess_is_one_wherever_it_came_from(chat):  # noqa: F811
    """The entry's own mark decides, and not who sent it: a food logged from a saved guess is one too."""
    chat.send(**MEAL)
    with db.session_scope() as s:
        entries = s.scalars(select(FoodLog).where(FoodLog.user_id == chat.uid)).all()
        card = cards._Card(s, s.get(User, chat.uid), "log", {}, db.utcnow())
        calories = lambda: card._food_part(entries[0], entries)[0]["answer"]  # noqa: E731
        assert calories()["estimated"] == 0
        entries[0].estimated = True
        assert calories()["estimated"] == entries[0].kcal
        s.rollback()
