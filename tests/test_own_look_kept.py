"""A look in a person's own words as it is shown, kept, changed and left (app/services/own_looks.py), through looks.set_look. Synthetic
data; no network."""
import csv
import io
import json
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, update

from app import db, own_look, own_look_card, services, web
from app.look_store import PersonLook
from app.services import account, cards, export, looks, plan_cards, question_card
from tests.test_cards import call, chat, food  # noqa: F401 - chat is a fixture
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

LOOKS = json.loads((Path(__file__).parent / "fixtures" / "own_looks.json").read_text(encoding="utf-8"))
PAPER, GAME = LOOKS["paper"], LOOKS["eight-bit"]
SMALL = {"colours": {"goal": "#f0e0c0"}, "style": {"card": {"corners": 4}, "answer": {"size": 60}}}


@pytest.fixture
def person(make_user):
    return make_user().id


def ask(person, **sent):
    return looks.set_look(person, sent, "claude")


def ok(person, **sent):
    out = ask(person, **sent)
    assert "error" not in out, out
    return out


def row(person) -> PersonLook | None:
    with db.new_session() as s:
        return s.scalar(select(PersonLook).where(PersonLook.user_id == person))


def read(text: str | None):
    try:
        return text if text is None else json.loads(text)
    except ValueError:
        return text  # one that was spoiled


def held(person) -> tuple:
    """(the look now, the one before, the example)."""
    found = row(person)
    return read(found.look), read(found.before), read(found.shown)


def spoil(person, **values) -> None:
    with db.session_scope() as s:
        s.execute(update(PersonLook).where(PersonLook.user_id == person).values(**values))


# ---------------------------------------------------------------- shown, then kept

def test_an_example_keeps_nothing_but_the_example(person):
    out = ok(person, own=PAPER)
    assert out["dry_run"] is True and out["own"] == PAPER and out["changed"] == ["own"] and "nothing is kept" in out["summary"]
    assert held(person) == (None, None, PAPER) and row(person).rules is None


def test_keep_alone_keeps_the_example_last_shown(person):
    ok(person, own=GAME)
    ok(person, own=PAPER)
    out = ok(person, keep=True)
    assert "dry_run" not in out and out["own"] == PAPER and held(person) == (PAPER, {}, PAPER)
    assert row(person).rules == own_look.RULES


def test_the_same_yes_twice_changes_nothing(person):
    ok(person, own=PAPER)
    ok(person, keep=True)
    before = held(person), row(person).at
    out = ok(person, keep=True)
    assert out["changed"] == [] and "Nothing changed" in out["summary"] and (held(person), row(person).at) == before


def test_a_look_kept_with_no_example_first_is_the_last_shown(person):
    ok(person, own=GAME)
    ok(person, own=PAPER, keep=True)
    assert held(person) == (PAPER, {}, PAPER)  # keep alone never puts on what was shown before it


def test_there_is_nothing_to_keep_before_an_example(person):
    out = ask(person, keep=True)
    assert out["error"] == "nothing_to_change" and out["fix"] and row(person) is None


def test_a_look_with_a_fault_is_neither_shown_nor_kept_and_each_fault_comes_back(person):
    for keep in (False, True):
        out = ask(person, own={"colours": {"ink": "red"}, "style": {"answer": {"size": 900}}}, keep=keep)
        assert {fault["field"] for fault in out["errors"]} == {"colours.ink", "style.answer.size"} and row(person) is None


def test_a_look_of_no_choices_is_spotters_own_and_leaves_no_row(person):
    out = ok(person, own={}, new=True, keep=True)
    assert out["changed"] == [] and row(person) is None


# ---------------------------------------------------------------- a part of a look

def test_a_part_sent_goes_over_the_look_they_have_and_the_rest_stays(person):
    ok(person, own=SMALL, keep=True)
    out = ok(person, own={"style": {"answer": {"size": 70}}}, keep=True)
    assert out["own"] == {"colours": {"goal": "#f0e0c0"}, "style": {"card": {"corners": 4}, "answer": {"size": 70}}} == held(person)[0]
    assert out["stays"] == ["colours", "style.card"] and "colours, style.card" in out["summary"]
    assert held(person)[1] == SMALL


def test_standard_gives_a_part_back_at_any_depth(person):
    ok(person, own=SMALL, keep=True)
    out = ok(person, own={"colours": "standard", "style": {"card": {"corners": "standard"}}}, keep=True)
    assert out["own"] == {"style": {"card": {}, "answer": {"size": 60}}}


def test_new_starts_afresh(person):
    ok(person, own=SMALL, keep=True)
    out = ok(person, own={"colours": {"goal": "#f0e0c1"}, "letters": "standard"}, new=True, keep=True)
    assert out["own"] == {"colours": {"goal": "#f0e0c1"}} == held(person)[0] and out["stays"] == []


def test_a_list_is_taken_whole(person):
    ok(person, own=PAPER, keep=True)
    assert ok(person, own={"drawings": []})["own"]["drawings"] == []


def test_a_picture_no_drawing_uses_any_more_goes(person):
    ok(person, own=GAME, keep=True)
    runner = [one for one in GAME["drawings"] if one["place"] == "runner"]
    assert [*GAME["art"]] == ["runner", "heart"] and [*ok(person, own={"drawings": runner}, keep=True)["own"]["art"]] == ["runner"]
    assert "art" not in ok(person, own={"drawings": "standard"})["own"]


def test_what_was_sent_is_left_as_it_was(person):
    sent = {"own": json.loads(json.dumps(PAPER)), "keep": True}
    looks.set_look(person, sent, "claude")
    assert sent == {"own": PAPER, "keep": True}


@pytest.mark.parametrize("own", [None, "paper", 7, [], ["colours"], {"style": 3}, {"style": {"card": []}}, {"sheet": "* {}"}, {"art": 3, "drawings": {}},
                                 {"drawings": [{"art": []}], "art": {"a": 1}}])
def test_what_is_no_look_is_refused_whatever_they_have(person, own):
    ok(person, own=PAPER, keep=True)
    before = held(person)
    out = ask(person, own=own, keep=True)
    assert out["error"] and out["fix"] and held(person) == before


def test_boxes_in_boxes_without_end_are_refused(person):
    deep: dict = {}
    for _ in range(3000):
        deep = {"a": deep}
    assert ask(person, own=deep)["error"] and row(person) is None


# ---------------------------------------------------------------- back

def test_the_look_before_comes_back_once(person):
    ok(person, own=PAPER, keep=True)
    ok(person, own=GAME, new=True, keep=True)
    assert "dry_run" not in ok(person, back=True) and held(person) == (PAPER, None, GAME)
    out = ask(person, back=True)  # sent again, since its answer was lost
    assert out["error"] == "nothing_to_change" and held(person) == (PAPER, None, GAME)
    ok(person, keep=True)  # and what they left is there still
    assert held(person) == (GAME, PAPER, GAME)


def test_before_the_first_look_is_spotters_own(person):
    ok(person, own=PAPER, keep=True)
    out = ok(person, back=True)
    assert out["own"] == {} and held(person) == (None, None, PAPER) and row(person).rules is None


def test_standard_takes_their_look_off_with_every_other_choice_and_back_puts_it_on(person):
    ok(person, own=PAPER, keep=True)
    ok(person, colour="#2ec27e", keep=True)
    assert ok(person, standard=True, keep=False)["dry_run"] is True and held(person)[0] == PAPER
    assert ok(person, standard=True)["changed"] == ["colour", "own"] and held(person) == (None, PAPER, {})
    assert ok(person, standard=True)["changed"] == [] and held(person)[1] == PAPER  # twice does not lose the step back
    ok(person, back=True)
    assert held(person)[0] == PAPER


def test_back_with_keep_false_only_shows_it(person):
    ok(person, own=PAPER, keep=True)
    ok(person, own=GAME, new=True, keep=True)
    assert ok(person, back=True, keep=False)["own"] == PAPER and held(person) == (GAME, PAPER, PAPER)


def test_with_no_look_before_nothing_goes_back(person):
    ok(person, own=PAPER)
    assert ask(person, back=True)["error"] == "nothing_to_change" and held(person) == (None, None, PAPER)


@pytest.mark.parametrize("text", ["{", '"paper"', "[]", "", '{"sheet": 1}'])
def test_the_way_back_works_when_the_look_cannot_be_read(person, text):
    for way, then in ((dict(standard=True), None), (dict(back=True), PAPER), (dict(own=GAME, new=True, keep=True), GAME)):
        ok(person, own=PAPER, new=True, keep=True)
        spoil(person, look=text, before=json.dumps(PAPER))
        assert ok(person, **way)["changed"] == ["own"] and held(person)[0] == then


def test_a_part_goes_over_a_look_that_cannot_be_read_as_over_none(person):
    ok(person, own=PAPER, keep=True)
    spoil(person, look="{")
    assert ok(person, own=SMALL, keep=True)["own"] == SMALL


def test_a_part_of_theirs_that_no_longer_passes_is_named_and_standard_gives_it_back(person):
    ok(person, own=SMALL, keep=True)
    spoil(person, look=json.dumps({**SMALL, "sheet": 1}))
    size = {"style": {"answer": {"size": 70}}}
    assert "sheet" in ask(person, own=size)["message"]
    assert ok(person, own={**size, "sheet": "standard"})["own"] == {**SMALL, "style": {**SMALL["style"], "answer": {"size": 70}}}


# ---------------------------------------------------------------- checked again when it is put on

@pytest.mark.parametrize("way, at", [(dict(keep=True), "shown"), (dict(back=True), "before")])
def test_what_no_longer_passes_is_not_put_on(person, way, at):
    ok(person, own=GAME, keep=True)
    for text in ('{"colours": {"ink": "red"}}', "{", "null"):
        spoil(person, **{at: text})
        out = ask(person, **way)
        assert out["error"] and out["fix"] and held(person)[0] == GAME


# ---------------------------------------------------------------- beside the other choices, and other people

@pytest.mark.parametrize("sent", [dict(own=SMALL, chart="dial"), dict(own=SMALL, standard=True), dict(own=SMALL, back=True), dict(back=True, new=True),
                                  dict(back=True, standard=True), dict(back=True, chart="dial"), dict(new=True), dict(new=True, chart="dial"),
                                  dict(own=SMALL, new="yes"), dict(back="yes"), dict(standard=True, new=True)])
def test_what_does_not_go_together_is_refused_and_keeps_nothing(person, sent):
    out = ask(person, **sent, keep=True)
    assert out["error"] == "invalid_field" and out["fix"] and row(person) is None


def test_the_quick_choices_leave_their_look_alone(person):
    ok(person, own=PAPER, keep=True)
    before = held(person)
    ok(person, colour="#2ec27e", keep=True)
    assert held(person) == before
    assert ok(person, own={"style": {"answer": {"size": 70}}})["look"]["colour"] == "#2ec27e"  # and their look leaves those


def test_one_persons_look_is_not_anothers(person, make_user):
    other = make_user().id
    ok(person, own=PAPER, keep=True)
    assert ask(other, keep=True)["error"] and ask(other, back=True)["error"]
    ok(other, own=GAME, keep=True)
    ok(other, standard=True)
    assert held(person) == (PAPER, {}, PAPER)


def test_an_example_counts_as_a_write(person, monkeypatch):
    from app.services import common
    monkeypatch.setattr(common, "WRITE_LIMIT", -1)
    assert ask(person, own=PAPER)["error"] == "too_many_writes" and row(person) is None


# ---------------------------------------------------------------- given back, and erased

def lines(files) -> list[list[str]]:
    return list(csv.reader(io.StringIO(files[export.OWN_LOOK_FILE_NAME].removeprefix("\ufeff"))))


def test_the_download_has_each_look_as_it_was_sent_and_only_when_there_is_one(person, make_user):
    before = services.export_data(person)["files"]
    assert export.OWN_LOOK_FILE_NAME not in before and export.OWN_LOOK_FILE_NAME not in before["README.txt"]
    sent = {**PAPER, "art": {"leaf": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><circle r="4"/></svg>'}}
    ok(person, own=sent, keep=True)
    ok(person, own=GAME, new=True, keep=True)
    ok(person, own=SMALL, new=True)
    out = services.export_data(person)
    head, *rows = lines(out["files"])
    assert head == ["which", "look"] and [(which, json.loads(look)) for which, look in rows] == [("now", GAME), ("before", sent), ("example", SMALL)]
    assert export.OWN_LOOK_FILE in out["files"]["README.txt"] and out["rows"][export.OWN_LOOK_FILE_NAME] == 3
    assert export.OWN_LOOK_FILE_NAME not in services.export_data(make_user().id)["files"]


def test_the_download_gives_what_there_is_and_a_look_that_cannot_be_read_too(person):
    ok(person, own=PAPER)
    assert [which for which, _ in lines(services.export_data(person)["files"])[1:]] == ["example"]
    ok(person, keep=True)
    spoil(person, look="{")
    assert lines(services.export_data(person)["files"])[1:3] == [["now", "{"], ["before", "{}"]]


def opened(person, **query) -> list[list]:
    out = services.get_data(person, {"area": "looks", "fields": ["which", "look"], **query})
    assert "error" not in out, out
    return out["rows"]


def test_the_open_read_gives_the_kept_look_as_it_was_sent(person, make_user):
    assert opened(person) == []
    ok(person, own=PAPER, keep=True)
    ok(person, own=GAME, new=True, keep=True)
    ok(person, own=SMALL, new=True)
    assert [(which, json.loads(look)) for which, look in opened(person)] == [("now", GAME), ("before", PAPER), ("example", SMALL)]
    assert [json.loads(look) for _, look in opened(person, filters={"which": "before"})] == [PAPER]
    assert opened(make_user().id) == []


def test_the_open_read_gives_a_look_that_cannot_be_read_and_one_of_long_ago(person):
    ok(person, own=PAPER, keep=True)
    spoil(person, look="{", at=db.utcnow() - timedelta(days=400))
    assert opened(person)[0] == ["now", "{"]


def test_what_is_logged_says_whether_they_have_a_look_and_counts_it_as_no_entry(person):
    def said():
        out = services.what_is_logged(person)
        return next(area["entries"] for area in out["areas"] if area["area"] == "looks"), out["summary"]
    none, words = said()
    ok(person, own=PAPER, keep=True)
    assert (none, *said()) == (0, 3, words)


def test_the_delete_and_the_erase_take_every_look_and_leave_anothers(person, make_user):
    erased, other = make_user().id, make_user().id
    for who in (person, erased, other):
        ok(who, own=PAPER, keep=True)
        ok(who, own=GAME, new=True)
    assert account.purge(erased)["rows"]["person_look"] == 1 and services.delete_account(person)["deleted"] is True
    assert row(person) is None and row(erased) is None and held(other) == (PAPER, {}, GAME)


def test_a_look_is_no_health_data(person):
    ok(person, own=PAPER, keep=True)
    assert web.holds_health_data(person) is False


# ---------------------------------------------------------------- worn by a card

MEAL = food(("Rice", 700, {"protein_g": 30}))


def on_card(look: dict) -> dict:
    return own_look_card.card(own_look.checked(look)[0])


def test_a_card_after_a_log_wears_the_kept_look_to_the_letter(chat):  # noqa: F811
    """No example is worn, and no rule or value of a look is taken for words of the card."""
    ok(chat.uid, own=PAPER)
    assert "look" not in chat.send(**MEAL)["card"]
    ok(chat.uid, keep=True)
    ok(chat.uid, own=GAME, new=True)
    rules = "".join(rules for _, _, rules in on_card(PAPER)["layers"])
    assert chat.send(**MEAL)["card"]["look"] == on_card(PAPER) and "; " in rules  # what a card's words are cut at
    ok(chat.uid, standard=True)
    assert "look" not in chat.send(**MEAL)["card"]


def test_a_plans_card_wears_it_too(chat):  # noqa: F811
    ok(chat.uid, own=GAME, keep=True)
    began = db.utcnow()
    goal = call(chat.client, chat.token, "set_goal", kind="bodyweight", target_value=75, weight_unit="kg")
    assert plan_cards.of(chat.uid, "set_goal", goal, began)["card"]["look"] == on_card(GAME)


def test_the_card_of_an_answer_wears_it_too(chat):  # noqa: F811
    chat.send(**chat.lifts("Bench Press", 80, n=3))
    chat.send(**chat.lifts("Bench Press", 82, n=1))
    drawn = lambda: question_card.of(chat.uid, call(chat.client, chat.token, "get_figures", show=["bench press"], over="12w"))["card"]  # noqa: E731
    ok(chat.uid, own=GAME)
    assert "look" not in drawn()  # an example is not worn
    ok(chat.uid, keep=True)
    assert drawn()["look"] == on_card(GAME)


def test_a_look_of_their_own_wins_over_the_quick_colour_chart_and_size_and_the_rest_holds(chat):  # noqa: F811
    quick = dict(colour="#2ec27e", chart="dial", size="short", hide=["protein"], lead="fat")
    for name, value in quick.items():
        ok(chat.uid, **{name: value}, keep=True)
    ok(chat.uid, own=SMALL, keep=True)
    with db.new_session() as s:
        worn, held = looks.worn(s, chat.uid), looks.of(s, chat.uid)
    assert worn.sent() == on_card(SMALL) and (worn.colour, worn.chart, worn.size) == (None, "bar", "full")
    assert (worn.hide, worn.lead, worn.cards) == (held.hide, held.lead, held.cards) == (("protein",), "fat", "always")
    assert (held.colour, held.chart, held.size) == ("#2ec27e", "dial", "short")  # they are kept, for when the look comes off
    ok(chat.uid, own={"forms": {"food": "dial"}}, new=True, keep=True)
    assert chat.send(**MEAL)["card"]["look"] == {"chart": "dial"}


@pytest.mark.parametrize("text", ['{"colours": {"ink": "red"}}', "{", '{"sheet": 1}'])
def test_a_kept_look_that_no_longer_passes_is_not_worn_and_stays_kept(chat, text):  # noqa: F811
    ok(chat.uid, colour="#2ec27e", keep=True)
    ok(chat.uid, own=PAPER, keep=True)
    spoil(chat.uid, look=text)
    assert chat.send(**MEAL)["card"]["look"] == {"lost": True} and row(chat.uid).look == text


def test_a_card_wears_nobody_elses_look(chat, make_user):  # noqa: F811
    ok(make_user().id, own=PAPER, keep=True)
    assert "look" not in chat.send(**MEAL)["card"]


def test_the_look_of_a_card_is_left_as_it_is_by_what_mends_its_words():
    held = {"look": {"layers": [["colours", {}, "a: b; c: d."]]}, "parts": [{"note": "one; two."}]}
    assert cards.worded(held) == {"look": held["look"], "parts": [{"note": "one. Two"}]}
