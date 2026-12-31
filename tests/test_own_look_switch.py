"""What takes a look in a person's own words off without the person: 1 switch for every look (config.own_looks), and rules that are newer than
a look (own_looks.worn). Neither loses anything a person made. Synthetic data; no network."""
import dataclasses
import json

import pytest

from app import cards as card_page
from app import config, db, own_look, own_look_page
from app.services import looks, own_looks, plan_cards, question_card
from tests.conftest import rpc
from tests.test_by_name import site  # noqa: F401 - a fixture, whose app draws cards
from tests.test_cards import call, chat  # noqa: F401 - chat is a fixture
from tests.test_look_pages import send
from tests.test_own_look_kept import GAME, MEAL, PAPER, SMALL, ask, held, ok, on_card, row, spoil
from tests.test_own_look_pages import OURS, page, rows_of, sheet_of
from tests.test_rebirth_memory import switched  # noqa: F401 - fixture
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

OLD = '{"colours": {"ink": "red"}}'  # what newer rules no longer pass
LOST = {"lost": True}


def turn(is_on):
    config.use_settings(dataclasses.replace(config.get_settings(), own_looks=is_on))


# ================================================================ 1 switch for all of them

@pytest.mark.parametrize("given, is_on", [({}, True), ({"OWN_LOOKS": ""}, True), ({"OWN_LOOKS": "1"}, True), ({"OWN_LOOKS": "0"}, False), ({"OWN_LOOKS": " 0 "}, False)])
def test_looks_are_on_unless_the_server_says_0(given, is_on):
    assert config.load_settings(given).own_looks is is_on


def test_off_each_card_has_the_quick_choices_and_on_again_the_look_is_back(chat):  # noqa: F811
    ok(chat.uid, colour="#2ec27e", keep=True)
    ok(chat.uid, own=GAME, keep=True)
    chat.send(**chat.lifts("Bench Press", 80, n=3))
    before = held(chat.uid)
    aims = iter((75, 74, 73))  # another goal each time, or nothing is changed and no card comes

    def drawn():
        meal, began = chat.send(**MEAL), db.utcnow()
        goal = call(chat.client, chat.token, "set_goal", kind="bodyweight", target_value=next(aims), weight_unit="kg")
        bench = call(chat.client, chat.token, "get_figures", show=["bench press"], over="12w")
        return [card["card"]["look"] for card in (meal, plan_cards.of(chat.uid, "set_goal", goal, began), question_card.of(chat.uid, bench))]
    chat.send(**chat.lifts("Bench Press", 82, n=1))
    assert drawn() == [on_card(GAME)] * 3
    turn(False)
    off = drawn()
    assert all("--mine" in look["names"] and "layers" not in look for look in off) and held(chat.uid) == before
    turn(True)
    assert drawn() == [on_card(GAME)] * 3


def test_off_no_page_wears_one_and_no_sheet_is_given(site):  # noqa: F811
    client, _, person, _ = site
    ok(person, own=PAPER, keep=True)
    asked = sheet_of(client)
    turn(False)
    for address in ("/today", "/day/2026-01-05", "/progress", "/goals"):
        assert OURS.findall(page(client, address)) == [], address
    assert client.get(asked).status_code == 404 and OURS.findall(page(client, "/today?look=example")) == []
    turn(True)
    assert sheet_of(client) == asked == own_look_page.AT + own_look_page.page(PAPER).name + ".css"


def test_off_none_is_shown_or_put_on_and_the_quick_choices_still_work(chat):  # noqa: F811
    ok(chat.uid, own=PAPER, keep=True)
    ok(chat.uid, own=GAME, new=True)
    ok(chat.uid, keep=True)
    before = held(chat.uid)
    turn(False)
    for sent in (dict(own=SMALL), dict(own=SMALL, keep=True), dict(keep=True), dict(back=True)):
        out = ask(chat.uid, **sent)
        assert out["error"] == "nothing_to_change" and "switched off for now" in out["message"] and held(chat.uid) == before
    ok(chat.uid, colour="#2ec27e", keep=True)
    assert "in their own words" not in ok(chat.uid, chart="dial", keep=True)["summary"]  # nothing wins over it now
    assert chat.send(**MEAL)["card"]["look"]["chart"] == "dial"


def test_off_settings_says_so_and_theirs_can_still_be_taken_off(site):  # noqa: F811
    client, _, person, _ = site
    ok(person, own=PAPER, keep=True)
    turn(False)
    assert rows_of(client)["Your own look"] == "Off for now" and "Your own look decides this" not in client.get("/settings").text
    assert "saved=look" in send(client, "own-look-off").headers["location"]
    assert "Your own look" not in rows_of(client) and held(person)[1] == PAPER


def test_off_the_download_still_has_it(chat):  # noqa: F811
    ok(chat.uid, own=PAPER, keep=True)
    turn(False)
    with db.new_session() as s:
        assert [(which, json.loads(text)) for which, text in own_looks.kept(s, chat.uid)][0] == ("now", PAPER)


# ================================================================ rules that are newer than a look

def beside(chat, **sent):  # noqa: F811
    """The card beside an answer, as a chat app gets it."""
    answer = rpc(chat.client, "tools/call", {"name": "write_log", "arguments": sent}, token=chat.token).json()["result"]
    return answer["_meta"][card_page.KEY]["card"]


def test_a_look_of_older_rules_is_checked_again_and_told_once(chat, monkeypatch):  # noqa: F811
    """The next card says it, and no card after it. The look stays as it was sent, and is worn again where newer rules pass it."""
    ok(chat.uid, colour="#2ec27e", keep=True)
    ok(chat.uid, own=PAPER, keep=True)
    assert beside(chat, **MEAL)["look"] == on_card(PAPER) and row(chat.uid).rules == own_look.RULES
    real = own_look.checked
    monkeypatch.setattr(own_look, "checked", lambda look: ({}, [{"error": "invalid_field"}]) if look else real(look))
    assert beside(chat, **MEAL)["look"] == LOST
    assert [beside(chat, **MEAL).get("look") for _ in range(2)] == [None, None]  # Spotter's own look, as the pages have it
    assert held(chat.uid)[0] == PAPER
    monkeypatch.setattr(own_look, "checked", real)
    assert beside(chat, **MEAL)["look"] == on_card(PAPER)


def test_a_look_that_is_mended_is_told_of_again_when_it_is_lost_again(chat):  # noqa: F811
    for _ in range(2):
        ok(chat.uid, own=PAPER, new=True, keep=True)
        spoil(chat.uid, look=OLD)
        assert [beside(chat, **MEAL).get("look") for _ in range(2)] == [LOST, None]


def test_working_a_card_out_tells_nothing(chat):  # noqa: F811
    """It is a read, and a read keeps nothing: only the card that goes to the app has said it."""
    ok(chat.uid, own=PAPER, keep=True)
    spoil(chat.uid, look=OLD)
    with db.new_session() as s:
        assert [looks.worn(s, chat.uid).sent() for _ in range(2)] == [LOST, LOST]
    assert row(chat.uid).rules == own_look.RULES


def test_settings_goes_on_saying_it_once_a_card_has(site):  # noqa: F811
    client, _, person, _ = site
    ok(person, own=PAPER, keep=True)
    spoil(person, look=OLD)
    own_looks.was_told(person)
    assert rows_of(client)["Your own look"] == "Cannot be drawn" and OURS.findall(page(client)) == []


def test_that_it_was_told_can_not_be_kept_breaks_no_answer(chat, monkeypatch):  # noqa: F811
    ok(chat.uid, own=PAPER, keep=True)
    spoil(chat.uid, look=OLD)
    monkeypatch.setattr(own_looks, "was_told", lambda user_id: 1 / 0)
    assert beside(chat, **MEAL)["look"] == LOST


def test_only_the_persons_own_row_is_marked(chat, make_user):  # noqa: F811
    other = make_user("somebody-else").id
    for one in (chat.uid, other):
        ok(one, own=PAPER, keep=True)
        spoil(one, look=OLD)
    beside(chat, **MEAL)
    assert (row(chat.uid).rules, row(other).rules) == (None, own_look.RULES)
