"""The figures of a question's card (app/services/question_card.py): that they are the answer's own, that a line stops where the
record breaks off, and that a small wobble stays small. Synthetic data through the MCP endpoint; no network; the clock is frozen."""
import json
from datetime import date

import pytest

from app import formatting
from app.services import memory, page_reads, question_card, subjects
from tests.test_cards import ago, chat, food, run, weigh  # noqa: F401 - fixtures
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BENCH = "Bench Press"


def ask(chat, *show, over="12w"):
    chat.said = call(chat.client, chat.token, "get_figures", show=list(show), over=over)
    return question_card.of(chat.uid, chat.said)


def line(card):
    assert [part["kind"] for part in card["parts"]] == ["line"], card
    [one] = card["parts"][0]["lines"]
    return one


@pytest.mark.parametrize("show", ["squat", "weight", "goals"])
def test_with_nothing_to_draw_there_is_no_card(chat, show):
    assert ask(chat, show) == {"nothing": True} and chat.said["summary"]


def test_a_refused_ask_and_one_with_no_link_have_no_card(chat):
    assert ask(chat, "qwertyuiop") == {"nothing": True}
    assert question_card.of(chat.uid, {"error": "invalid_field", "message": "No."}) == {"nothing": True}


def test_a_card_that_fails_is_no_card(chat, monkeypatch):
    chat.send(**chat.lifts(BENCH, 80, n=3))
    chat.send(**chat.lifts(BENCH, 82, n=1))
    assert ask(chat, "bench press")

    def broken(*_):
        raise RuntimeError("no")
    monkeypatch.setattr(page_reads, "shown", broken)
    assert ask(chat, "bench press") is None


def test_a_name_somebody_typed_goes_as_it_is(chat):
    odd = '<b>"Odd" & long</b>'
    chat.send(kind="food", date=ago(1), details={"entries": [{"meal": "dinner", "description": odd, "kcal": 300}]})
    card = ask(chat, "food " + ago(1))
    assert card is None or "&lt;" not in json.dumps(card)
