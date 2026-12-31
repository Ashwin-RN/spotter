"""A look in a person's own words (app/own_look.py) on a card, drawn in Chromium: the card puts on what app/own_look_card.py makes of it.
Synthetic looks and figures; no network."""
import json
from pathlib import Path

import pytest

from app import cards, own_look
from app.own_look_card import card as made
from tests.browser.test_card_look import ALL, FAULTS, deck, one, said  # noqa: F401 - deck is a fixture

LOOKS = json.loads((Path(__file__).parents[1] / "fixtures" / "own_looks.json").read_text(encoding="utf-8"))
LOOKS.pop("first-game")  # it is there to be refused (tests/test_own_look.py)
WEEK = next(name for name in ALL if name.startswith("days: week 2"))
NAMED = "document.documentElement.style.getPropertyValue(%s)"


def checked(look):
    kept, faults = own_look.checked(look)
    assert faults == []
    return kept


def worn(some, look):
    """The cards as an answer hands them over to somebody with this look."""
    return [{**card, "look": made(checked(look))} for card in some]


def again(deck, card):  # noqa: F811
    """The next answer in the first frame of a deck."""
    deck.tab.evaluate("([key, card]) => document.querySelector('iframe').contentWindow.postMessage({ jsonrpc: '2.0', "
                      "method: 'ui/notifications/tool-result', params: { content: [], _meta: { [key]: { card } } } }, '*')", [cards.KEY, card])
    deck.tab.wait_for_timeout(200)


@pytest.mark.parametrize("name", LOOKS)
def test_a_card_puts_on_every_value_and_rule_of_a_look(deck, name):  # noqa: F811
    look = made(checked(LOOKS[name]))
    [frame] = deck([{**one(), "look": look}])
    said_, rules = {n: v for _, values, _ in look["layers"] for n, v in values.items()}, "\n".join(r for _, _, r in look["layers"])
    assert said_ and {n: frame.evaluate(NAMED % json.dumps(n)) for n in said_} == said_
    assert frame.evaluate("document.head.lastElementChild.textContent").split() == (look.get("hides", "") + "\n" + rules).split()


def test_the_next_card_wears_only_its_own_look(deck):  # noqa: F811
    [frame] = deck(worn([one()], LOOKS["eight-bit"]))
    assert frame.evaluate(NAMED % "'--ground'")
    again(deck, {**one(), "look": {"names": {"--mine": "#2ec27e"}}})
    assert frame.evaluate("document.documentElement.style.cssText").strip() == "--mine: #2ec27e;"
    assert frame.evaluate("document.head.lastElementChild.textContent") == ""
    again(deck, one())
    assert frame.evaluate("document.documentElement.style.length") == 0


@pytest.mark.parametrize("wide", [288, 320, 760])
@pytest.mark.parametrize("name", LOOKS)
def test_nothing_runs_over_or_stands_on_other_words_in_a_look(deck, name, wide):  # noqa: F811
    frames = deck(worn(ALL.values(), LOOKS[name]), wide=wide)
    assert {card: found for card, frame in zip(ALL, frames, strict=True) if (found := frame.evaluate(FAULTS))} == {}


def test_words_under_a_graph_find_their_place_again_when_the_letters_change(deck):  # noqa: F811
    """The 2 ends of a graph stand under its 2 end marks, by how wide they are, and other letters are of another width."""
    ends = "[...document.querySelectorAll('.two-ends > span')].map(e => [e.style.transform, Math.round(e.getBoundingClientRect().left)])"
    graphs = [card for card in ALL.values() if any((p.get("picture") or {}).get("kind") == "line" for p in card["parts"])]
    changed = [f.evaluate(f"(() => {{ wears.put(0); places.fit(document.getElementById('root')); return {ends}; }})()") for f in deck(worn(graphs, LOOKS["first-notebook"]))]
    assert sum(map(len, changed)) > 10 and changed == [f.evaluate(ends) for f in deck(graphs)]


def test_a_bar_says_how_much_of_it_is_filled(deck):  # noqa: F811
    share = """() => [...document.querySelectorAll('.places .meter')].map(e => { const i = [...e.children].filter(x => !x.matches('.empty, .touched')).at(-1), at = e.getBoundingClientRect();
      return [+e.style.getPropertyValue('--share'), i ? i.getBoundingClientRect().right - at.left : 0, e.clientWidth]; })"""
    bars = [bar for frame in deck(ALL.values()) for bar in frame.evaluate(share)]
    assert len(bars) > 20 and all(0 <= s <= 1 and abs(s * w - end) <= 4 for s, end, w in bars), bars


def test_a_graph_drawn_as_its_number_says_each_days_figure_in_words(deck):  # noqa: F811
    points = ALL[WEEK]["parts"][0]["picture"]["lines"][0]
    drawn, bare = deck([ALL[WEEK], *worn([ALL[WEEK]], {"forms": {"line": "number"}})])
    assert drawn.locator(".by-mark").is_hidden() and drawn.locator(".plotted").first.is_visible()
    assert bare.locator(".plotted").first.is_hidden() and bare.locator(".mark-names").is_hidden()
    assert [" ".join(row.split()) for row in bare.locator(".by-mark > li").all_inner_texts()] == [f"{n} {p[2]}" for n, p in zip(points["names"], points["points"])]


@pytest.mark.parametrize("letters", ["standard", "serif", "mono", "sans"])
def test_the_names_of_days_stand_apart_in_every_kind_of_letters(deck, letters):  # noqa: F811
    """On a narrow phone too, with the words under a graph a good deal larger than Spotter's own."""
    air = "() => { const at = [...document.querySelectorAll('.mark-names > span')].map(e => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect(); }); return Math.min(...at.slice(1).map((r, i) => r.left - at[i].right)); }"
    look = {} if letters == "standard" else {"look": made(checked({"letters": letters, "style": {"label": {"size": 18}}}))}
    [frame] = deck([{**ALL[WEEK], **look}], wide=288)
    assert frame.evaluate(air) >= 2 and frame.evaluate(FAULTS) == []
    assert "Wed Today" in said(frame)
