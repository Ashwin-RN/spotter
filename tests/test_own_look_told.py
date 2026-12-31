"""A look in a person's own words as their assistant meets it: the inputs, guide's page, the example, the answer and the yes. Through the
MCP endpoint; synthetic data; no network."""
import json
import re
from pathlib import Path

import pytest

from app import cards as page
from app import own_look, own_look_card, own_look_told
from app.own_look import CRITERIA, NAMES, Choice, Drawings, Group, Number
from app.services import memory, own_looks
from tests import text_rules as tr
from tests.test_card_hook import SQUAT, ask  # noqa: F401 - fixtures
from tests.test_rebirth_memory import switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, web_client  # noqa: F401 - fixtures

LOOKS = json.loads((Path(__file__).parent / "fixtures" / "own_looks.json").read_text(encoding="utf-8"))
PAPER, GAME = LOOKS["paper"], LOOKS["eight-bit"]


@pytest.fixture
def send(ask):  # noqa: F811
    return ask(cards=True)


def said(send, **choices):
    """(the answer, the card beside it)."""
    answer = send("tools/call", name="set_look", arguments=choices)
    return answer["structuredContent"], (answer.get("_meta") or {}).get(page.KEY)


def ok(send, **choices):
    out, card = said(send, **choices)
    assert "error" not in out, out
    return out, card["card"]


def on_card(look: dict) -> dict:
    return own_look_card.card(own_look.checked(look)[0])


def choices(kind=NAMES):
    """(name, what it takes) of every choice there is, those in a drawing too."""
    held = kind.parts if isinstance(kind, Group) else kind.places if isinstance(kind, Drawings) else {}
    for name, inside in held.items():
        yield name, inside
        yield from choices(inside)


# ---------------------------------------------------------------- what there is to choose

def told(text: str, name: str) -> bool:
    return re.search(rf"\b{name}\b", text) is not None


def test_the_inputs_name_every_choice(send):
    [short] = [tool for tool in send("tools/list")["tools"] if tool["name"] == "set_look"]
    how = send("tools/call", name="guide", arguments={"topic": "set_look"})["structuredContent"]["how"]
    for text in (json.dumps(short["inputSchema"]["properties"]["own"]), how):
        assert [name for name, kind in choices() if not told(text, name)] == []
        assert [word for _, kind in choices() if isinstance(kind, Choice) for word in kind.words if isinstance(word, str) and not told(text, word)] == []
    assert {"own", "keep", "back", "new"} <= set(short["inputSchema"]["properties"])


def test_the_page_in_guide_names_every_choice_and_every_criterion(send):
    out = send("tools/call", name="guide", arguments={"topic": "own look"})["structuredContent"]
    assert out["topic"] == "own_look" and not [found for line in out["how"].splitlines() for found in tr.check(line.removeprefix("- "), tr.CLAUDE)]
    for name, kind in choices():
        if isinstance(kind, Number):
            assert f"{name} ({kind.least:g} to {kind.most:g})" in out["how"], name
        assert told(out["how"], name), name
    for name, asks in CRITERIA.items():
        assert f"- {name}: {asks}" in out["how"]
    example = json.loads(out["how"].rsplit("as here: ", 1)[1])
    assert own_look.checked(example)[1] == []


def test_each_part_on_the_page_has_every_choice_of_its_own():
    lines = {line[2:].split(" {")[0]: line for line in own_look_told.page().splitlines() if line.startswith("- ") and " {" in line}
    for part, group in (*NAMES.parts["style"].parts.items(), *NAMES.parts["drawings"].places.items()):
        lost = [name for name in group.parts if name != "place" and not told(lines[part], name)]
        assert {*lost} <= ({*own_look.WORDS} if "*}" in lines[part] else set()), part


def test_a_new_name_is_told_by_itself(monkeypatch):
    """The list the check reads is the one an assistant is told of: nothing else is to be kept in step."""
    monkeypatch.setitem(NAMES.parts["style"].parts["card"].parts, "zigzag", Number(2, 7))
    assert "zigzag (2 to 7)" in own_look_told.page()


# ---------------------------------------------------------------- shown, then kept

def test_an_example_is_drawn_in_the_look_and_nothing_is_kept(send):
    out, card = ok(send, own=PAPER)
    assert out["dry_run"] is True and out["own"] == PAPER and card["look"] == on_card(PAPER)
    assert [part["name"].split(":")[0] for part in card["parts"]] == ["Example", "Example"]
    assert "look" not in send("tools/call", name="write_log", arguments=SQUAT)["_meta"][page.KEY]["card"]


def test_keep_alone_keeps_the_example_and_the_cards_wear_it(send):
    ok(send, own=PAPER)
    out, card = ok(send, keep=True)
    assert "dry_run" not in out and out["changed"] == ["own"] and card["look"] == on_card(PAPER)
    assert send("tools/call", name="write_log", arguments=SQUAT)["_meta"][page.KEY]["card"]["look"] == on_card(PAPER)


def test_a_part_goes_over_the_look_they_have_and_the_answer_says_what_stays(send):
    ok(send, own={"colours": PAPER["colours"], "letters": "serif"}, keep=True)
    out, card = ok(send, own={"letters": "mono"})
    assert out["own"] == {"colours": PAPER["colours"], "letters": "mono"} and out["stays"] == ["colours"]
    out, _ = ok(send, own={"letters": "mono"}, new=True)
    assert out["own"] == {"letters": "mono"} and out["stays"] == []


def test_a_keep_draws_its_card_for_a_person_who_wants_no_cards(send):
    ok_cards, _ = said(send, cards="never")
    assert ok_cards["look"]["cards"] == "never"
    ok(send, own=GAME)
    _, card = ok(send, keep=True)
    assert card["parts"] and card["look"] == on_card(GAME)


def test_back_and_standard_are_kept_at_once_and_drawn(send):
    for look in (PAPER, GAME):
        ok(send, own=look, new=True, keep=True)
    assert ok(send, back=True)[1]["look"] == on_card(PAPER)
    out, card = ok(send, standard=True, keep=False)
    assert out["dry_run"] is True and "look" not in card  # Spotter's own is what they are shown
    out, card = ok(send, standard=True)
    assert out["changed"] == ["own"] and "look" not in card
    assert ok(send, back=True)[1]["look"] == on_card(PAPER)


def test_a_quick_choice_is_shown_as_their_cards_will_be_and_says_what_wins(send):
    ok(send, own=PAPER, keep=True)
    out, card = ok(send, colour="#2ec27e", chart="dial")
    assert card["look"] == on_card(PAPER) and "colour and chart goes by that one" in out["summary"]
    out, card = ok(send, hide=["fat"])
    assert card["look"] == on_card(PAPER) and "goes by that one" not in out["summary"]
    ok(send, standard=True)
    assert "goes by that one" not in ok(send, colour="#2ec27e")[0]["summary"]


# ---------------------------------------------------------------- what comes back

@pytest.mark.parametrize("own, part", [
    ({"colours": {"ink": "red"}}, "colours.ink"), ({"style": {"answer": {"size": 400}}}, "style.answer.size"), ({"letters": 4}, "letters"),
    ({"sheet": "body{}"}, "own"), ({"style": "bold"}, "style"), ({"drawings": {"place": "band"}}, "drawings"), ({"colours": []}, "colours")])
def test_a_wrong_value_comes_back_as_our_fault_and_not_the_frames(send, own, part):
    out, card = said(send, own=own)
    assert out["error"] in CRITERIA and out["field"] == part and out["fix"] and card == {"nothing": True}


def test_every_fault_comes_back_at_once(send):
    out, _ = said(send, own={"letters": "gothic", "style": {"answer": {"size": 400}}})
    assert [one["field"] for one in out["errors"]] == ["letters", "style.answer.size"]


def test_what_a_look_came_to_is_said_in_sentences(send):
    out, _ = ok(send, own=PAPER)
    look, ground, answer = out["came_to"], "A light look.", "answer 46"
    assert ground in look[0] and answer in look[2] and "Letters: serif." in look[2] and "Drawings: margin." in look[3]
    assert "What was logged now stands 3.3 from what was there before." in look[1]  # 3.39, #1f3a8a beside #7f93bd: never said to be more than it is
    assert ok(send, own={"colours": {"ground": "#000000", "panel": "#000000"}}, new=True)[0]["came_to"][0].startswith("A dark look.")
    assert all(tr.check(line, tr.SUMMARY) == [] for line in look)


def test_the_look_they_have_is_read_and_changed_in_a_new_chat(send):
    ok(send, own=PAPER, keep=True)
    out = send("tools/call", name="get_data", arguments={"area": "looks", "filters": {"which": "now"}})["structuredContent"]
    assert json.loads(out["rows"][0][out["columns"].index("look")]) == PAPER
    assert set(own_looks.WHICH.values()) == {"now", "before", "example"}


# ---------------------------------------------------------------- the other cards of an example

def test_an_example_can_be_seen_on_each_kind_of_card(send):
    _, card = ok(send, own=PAPER)
    assert [one["name"] for one in card["steps"]] == ["Meal and lift", "Past a limit", "Weight"] and card["steps"][0]["parts"] == card["parts"]
    [over], [weight] = card["steps"][1]["parts"], card["steps"][2]["parts"]
    assert "over" in json.dumps(over) and weight["picture"]["kind"] == "line"
    assert all(part["name"].startswith("Example: ") for one in card["steps"] for part in one["parts"])
    assert "steps" not in ok(send, standard=True, keep=False)[1] and "steps" not in ok(send, chart="dial")[1]
    assert "steps" not in send("tools/call", name="write_log", arguments=SQUAT)["_meta"][page.KEY]["card"]


@pytest.mark.parametrize("about, left", [("weight", ["Meal and lift", "Past a limit"]), ("calories", ["Meal and lift", "Weight"])])
def test_an_example_shows_no_figure_that_they_never_want_brought_up(send, about, left):
    note = {"text": f"Never bring up my {about}", "kind": "limit", "lasts": "until changed", "unsaid": [about]}
    assert "error" not in memory.save(only_user().id, note, "web")
    assert [one["name"] for one in ok(send, own=PAPER)[1]["steps"]] == left
