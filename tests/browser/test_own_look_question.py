"""A look in a person's own words on the card of a question's answer, drawn in Chromium. That card has what no other has: several things,
their rows, a body, and ways to change it. It is looked at each time it is drawn, as the other card is. Synthetic looks and figures; no network."""
import random

import pytest

from app import cards
from app.own_look_card import card as made
from tests.browser.test_card_look import ALL, BODY, FAULTS, PAGES, asked, deck, draw, said, thing, timed  # noqa: F401 - deck and draw are fixtures
from tests.browser.test_own_look import FINE, LOOK_AGAIN, LOOKS, LOST, NAMED, by_chance, checked, left_off, layers, worn

THREE = ("paper", "eight-bit", "sunrise")
MUSCLES = {"id": "muscles", "name": "Muscles", "answer": {"words": "Biceps: 16.5 sets"}, "picture": BODY}
WORDS = {"id": "a", "name": "Protein", "answer": {"words": "104 g"}, "next": [{"kind": "goal", "words": "26 g to go"}]}
SHAPES = {"1 graph with its periods": asked(timed("Weight", next=[{"kind": "goal", "words": "5 kg to go"}])), "the body": asked(MUSCLES),
          "4 things": asked(WORDS, timed("Weight"), thing("Bench Press", note="A new best"), MUSCLES, title="4 things")}
DRAWN = {**ALL, **SHAPES}
FULL = {"displayMode": "fullscreen"}
NO_GRAPH = ".places .plotted { display: none; }"


@pytest.mark.parametrize("wide", [288, 320, 375, 760])
@pytest.mark.parametrize("name", THREE)
def test_each_card_of_an_answer_is_whole_in_the_3_looks(deck, name, wide):  # noqa: F811
    frames = deck(worn(DRAWN.values(), LOOKS[name]), "answer", wide)
    assert {card: found for card, frame in zip(DRAWN, frames, strict=True) if (found := frame.evaluate(FAULTS))} == {}
    assert {card: out for card, frame in zip(DRAWN, frames, strict=True) if (out := left_off(frame))} == {}
    assert not any(LOST in said(frame) for frame in frames)


@pytest.mark.parametrize("name", THREE)
def test_the_full_page_is_whole_in_the_3_looks(deck, name):  # noqa: F811
    frames = deck(worn(SHAPES.values(), LOOKS[name]), "answer", 760, **FULL)
    assert [(frame.evaluate(FAULTS), left_off(frame)) for frame in frames] == [([], [])] * len(SHAPES)
    assert frames[-1].locator(".in-brief").count() == 0  # all 4 drawn in full


def test_a_look_that_hides_a_word_or_a_graph_is_taken_off_as_the_card_is_drawn(deck):  # noqa: F811
    """Nobody asks for it: the card looks at itself before it is seen."""
    name = '.places [data-place="name"] { display: none; }'
    graph, word, whole = deck([{**SHAPES["1 graph with its periods"], **layers(**{at: rule})} for at, rule in (("drawings", NO_GRAPH), ("drawings", name), ("colours", name))], "answer")
    assert graph.locator(".plotted").is_visible() and LOST not in said(graph) and graph.evaluate(NAMED % "'--mine'") == FINE["--mine"]
    assert word.locator("[data-place=name]").first.is_visible() and LOST not in said(word)
    assert said(whole).endswith(LOST) and whole.evaluate("document.documentElement.style.getPropertyValue('--mine')") == ""


def test_a_look_that_the_server_no_longer_passes_is_said_once(deck):  # noqa: F811
    [frame] = deck([{**SHAPES["4 things"], "look": {"lost": True}}], "answer")
    assert said(frame).count(LOST) == 1
    frame.get_by_role("button", name="Change").click()
    assert said(frame).count(LOST) == 1


@pytest.mark.parametrize("name", THREE)
def test_a_card_that_is_changed_stays_whole(draw, name):  # noqa: F811
    """Each thing taken off and put back, and the row that offers more."""
    frame = drawn(draw, worn([SHAPES["4 things"]], LOOKS[name])[0])
    frame.get_by_role("button", name="Change").click()
    draw.page.wait_for_timeout(100)
    assert frame.locator(".take-off").count() == 4 and frame.evaluate(FAULTS) == [] and left_off(frame) == []
    frame.get_by_role("button", name="Take off Weight").click()
    draw.page.wait_for_timeout(100)
    assert frame.locator(".take-off").count() == 3 and frame.evaluate(FAULTS) == [] and left_off(frame) == []


def drawn(draw, card):  # noqa: F811
    return draw({"card": card})


def later(look, **more):
    """The answer to a tap on 1 year: other figures, of another width."""
    [card] = worn([asked(timed("Weight", chosen="1y", points=((1, 100), (4, 112.5), (9, 101), (12, 108.25)), **more), over="1y")], look)
    return {"content": [], "structuredContent": {"summary": "Weight is up."}, "_meta": {cards.KEY: {"card": card}}}


@pytest.mark.parametrize("name", THREE)
def test_a_graph_that_glides_to_another_time_ends_whole(draw, name):  # noqa: F811
    frame = drawn(draw, worn([SHAPES["1 graph with its periods"]], LOOKS[name])[0])
    draw.page.emulate_media(reduced_motion="no-preference")
    draw.page.evaluate("a => { window.next = a; }", later(LOOKS[name]))
    frame.get_by_role("button", name="1 year").click()
    draw.page.wait_for_timeout(1200)
    assert "108.25 kg" in said(frame) and frame.evaluate(FAULTS) == [] and left_off(frame) == []


def test_each_new_answer_is_looked_at_and_the_assistant_hears_both_things_at_once(draw):  # noqa: F811
    """An app keeps the last word of a card alone, so what was changed and what of the look went are 1 word."""
    look = layers(drawings=".places .aside { display: none; }")["look"]
    frame = drawn(draw, {**SHAPES["1 graph with its periods"], "look": look})
    heard = "() => window.heard.filter(x => typeof x === 'string')"
    assert draw.page.evaluate(heard) == []
    answer = later(LOOKS["paper"], note="A new best")
    answer["_meta"][cards.KEY]["card"]["look"] = look
    draw.page.evaluate("a => { window.next = a; }", answer)
    frame.get_by_role("button", name="1 year").click()
    draw.page.wait_for_timeout(200)
    last = draw.page.evaluate(heard)[-1]
    assert "A new best" in said(frame) and "It now shows: Weight." in last and "Left off: drawings. Why: \"A new best\" is not drawn." in last


def test_a_look_drawn_whole_and_a_card_with_none_say_nothing_to_the_assistant(draw):  # noqa: F811
    for card in (*worn([SHAPES["4 things"]], LOOKS["paper"]), SHAPES["4 things"], {**SHAPES["4 things"], "look": {"names": FINE}}):
        drawn(draw, card)
        assert draw.page.evaluate("window.heard") == []


def test_with_very_little_room_the_graph_still_gives_way(deck):  # noqa: F811
    [frame] = deck(worn([SHAPES["1 graph with its periods"]], LOOKS["paper"]), "answer", containerDimensions={"maxHeight": 260})
    assert frame.locator(".plotted").count() == 0 and deck.tall[0] <= 260 and left_off(frame) == []


@pytest.mark.parametrize("way", ["pop", "slide"])
def test_a_card_of_an_answer_that_moves_ends_as_the_one_that_does_not(deck, way, monkeypatch):  # noqa: F811
    """Each start of a movement is counted by the page itself, so a slow computer that comes after the end still hears of it."""
    counts = "<head><script>window.moved = 0; addEventListener('animationstart', () => { window.moved++; }, true);</script>"
    monkeypatch.setitem(PAGES, "answer", PAGES["answer"].replace("<head>", counts, 1))
    look = {**LOOKS["paper"], "movement": {"answer": way, "picture": "draw", "pace": "slow"}}
    stands = """() => [...document.querySelectorAll('.places *')].filter(e => e.checkVisibility()).map(e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(Math.round).join(' '); })"""
    deck.tab.set_viewport_size({"width": 1440, "height": 3000})
    still = [frame.evaluate(stands) for frame in deck(worn(SHAPES.values(), look), "answer")]
    deck.tab.emulate_media(reduced_motion="no-preference")
    frames = deck(worn(SHAPES.values(), look), "answer")
    moved = [frame.evaluate("window.moved") for frame in frames]
    assert all(moved), moved
    deck.tab.wait_for_timeout(1500)
    assert [frame.evaluate(stands) for frame in frames] == still


def test_what_is_waited_for_is_seen_in_a_card_at_rest(draw):  # noqa: F811
    frame = drawn(draw, worn([SHAPES["1 graph with its periods"]], LOOKS["paper"])[0])
    draw.page.emulate_media(reduced_motion="no-preference")
    waits = "() => { const e = document.querySelector('.periods button'), at = document.querySelector('.places'); at.classList.add('at-rest'); e.dataset.busy = 'true'; const n = getComputedStyle(e).animationName; delete e.dataset.busy; return n; }"
    assert frame.evaluate(waits) == "busy"


def test_random_looks_leave_every_figure_of_an_answer_whole(deck):  # noqa: F811
    """The looks of the other card's test, each on 3 cards of this one."""
    rng, whole, gave = random.Random(11), 0, 0
    looks = [look for look in (by_chance(rng) for _ in range(120)) if look]
    some = [(name, look) for look in looks for name in (*rng.sample([*SHAPES], 2), rng.choice([*ALL]))]
    for start in range(0, len(some), 90):
        these = some[start:start + 90]
        frames = deck([{**DRAWN[name], "look": made(look)} for name, look in these], "answer", rng.choice([288, 320, 358]))
        for (name, look), frame in zip(these, frames, strict=True):
            assert frame.evaluate(FAULTS) == [], (name, look)
            left = (frame.evaluate(LOOK_AGAIN) or {"left": []})["left"]
            whole, gave = whole + (not left), gave + bool(left)
    assert len(looks) > 80 and whole > 180, (whole, gave)
    print("whole", whole, "gave", gave)
