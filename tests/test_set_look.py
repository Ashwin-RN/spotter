"""set_look as an assistant calls it, and what a kept look is to the list of functions, the export and the health question. Through
the MCP endpoint; synthetic data; no network."""
import csv
import io

import pytest
from sqlalchemy import update

from app import cards as page
from app import db, services, web
from app.services import consent, looks
from app.weight_store import Receipt
from tests.test_card_hook import SQUAT, ask  # noqa: F401 - fixtures
from tests.test_looks import rows
from tests.test_rebirth_memory import ok, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, web_client  # noqa: F401 - fixtures


@pytest.fixture
def send(ask):
    return ask(cards=True)


def said(send, **choices):
    answer = send("tools/call", name="set_look", arguments=choices)
    return answer["structuredContent"], (answer.get("_meta") or {}).get(page.KEY)


def with_a_card(send):
    return {tool["name"] for tool in send("tools/list")["tools"] if "ui" in (tool.get("_meta") or {})}


def test_an_example_first_and_kept_on_their_yes(send):
    out, card = said(send, colour="#2ec27e", hide=["fat"])
    assert out["dry_run"] is True and rows(only_user().id) == {}
    assert len(card["card"]["parts"]) == 2 and all(part["name"].startswith("Example: ") for part in card["card"]["parts"])
    out, _ = said(send, colour="#2ec27e", hide=["fat"], keep=True)
    assert out["look"]["colour"] == "#2ec27e" and out["look"]["hide"] == ["fat"] and out["changed"] == ["colour", "hide"]
    assert rows(only_user().id) == {"look_colour": "#2ec27e", "look_hide:fat": "yes"}
    assert "look" in send("tools/call", name="write_log", arguments=SQUAT)["_meta"][page.KEY]["card"]


def test_a_choice_that_is_none_is_refused_in_words(send):
    out, card = said(send, chart="pie")
    assert "dial" in out["fix"] and "bar" in out["fix"] and card == {"nothing": True}


@pytest.mark.parametrize("cards, left", [("always", {"write_log", "edit_entry", "get_figures", "set_look", "read_log", "set_goal", "save_routine"}),
                                         ("questions", {"get_figures", "read_log", "set_look"}), ("never", {"set_look"})])
def test_a_person_who_wants_no_card_of_a_sort_is_given_the_list_without_it(send, cards, left):
    said(send, cards=cards)
    assert with_a_card(send) == left


def test_a_look_that_cannot_be_read_leaves_the_list_as_it_is(send, monkeypatch):
    whole = send("tools/list")["tools"]

    def broken(*args):
        raise RuntimeError
    monkeypatch.setattr(looks.users, "find_user", broken)
    assert send("tools/list")["tools"] == whole


def test_the_same_key_twice_keeps_it_once_and_answers_the_same(send):
    sent = {"colour": "#2ec27e", "keep": True, "key": "the-same-look-1"}
    first = send("tools/call", name="set_look", arguments=sent)
    assert send("tools/call", name="set_look", arguments=sent)["structuredContent"] == first["structuredContent"]


def test_a_choice_whose_answer_was_lost_says_to_send_it_again(send):
    sent = {"colour": "#2ec27e", "keep": True, "key": "the-same-look-2"}
    send("tools/call", name="set_look", arguments=sent)
    with db.session_scope() as s:
        s.execute(update(Receipt).values(answer=None))
    out = send("tools/call", name="set_look", arguments=sent)["structuredContent"]
    assert out["error"] == "already_done" and out["fix"] == "Send it again with a new key. The same choices twice change nothing."
    again = send("tools/call", name="set_look", arguments={**sent, "key": "the-same-look-3"})["structuredContent"]
    assert again["look"]["colour"] == "#2ec27e" and rows(only_user().id) == {"look_colour": "#2ec27e"}


def test_its_page_gives_every_input(send):
    how = str(send("tools/call", name="guide", arguments={"topic": "set_look"})["structuredContent"])
    assert all(name in how for name in ("colour", "hide", "show", "lead", "chart", "size", "cards", "standard", "keep"))


def test_the_export_says_a_look_in_words_and_it_is_no_health_data(send):
    person = only_user().id
    said(send, colour="#2ec27e", chart="dial", keep=True)
    said(send, chart="bar", keep=True)
    assert web.holds_health_data(person) is False
    kept = list(csv.reader(io.StringIO(services.export_data(person)["files"]["your_answers.csv"])))
    assert [row[:2] for row in kept[1:]] == [["Your look: Colour", "#2ec27e"], ["Your look: The day so far", "Standard"]]
    ok(services.update_settings(person, {"towards": []}, "web"))
    assert web.holds_health_data(person) is True


def test_who_took_back_the_yes_to_sharing_is_given_the_list_as_anybody_is(send):
    whole = send("tools/list")["tools"]
    said(send, cards="never")
    consent.take_back(only_user().id, "assistant")
    assert send("tools/list")["tools"] == whole


def test_the_list_is_made_from_one_read_of_the_look(send, monkeypatch):
    said(send, cards="never")
    read, held = looks.of, []
    monkeypatch.setattr(looks, "of", lambda *a: held.append(1) or read(*a))
    assert with_a_card(send) == {"set_look"} and held == [1]


def test_standard_false_is_no_way_round_the_example(send):
    out, _ = said(send, colour="#2ec27e", standard=False)
    assert out["dry_run"] is True and rows(only_user().id) == {}
