"""A look in a person's own words (app/own_look.py) on a card, drawn in Chromium: the card puts on what app/own_look_card.py makes of it,
looks at what was drawn, and takes off what it broke. Synthetic looks and figures; no network."""
import json
import random
from pathlib import Path

import pytest

from app import cards, own_look
from app.own_look_card import card as made
from tests.browser import test_card_look
from tests.browser.test_card_look import ALL, FAULTS, deck, one, part, said  # noqa: F401 - deck is a fixture
from tests.browser.test_card_theme import CARD, CHAT, GROUND, colour
from tests.test_own_look import DOT, mended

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
    assert frame.evaluate(air) >= (2 if letters == "standard" else 4) and frame.evaluate(FAULTS) == []
    assert "Wed Today" in said(frame)


# ================================================================ looked at once it is drawn

LOST = "Your look could not be drawn here. This is Spotter's own look."
LOOK_AGAIN = "() => wears.fit(document.getElementById('root'))"
HIGH = "() => document.querySelector('.places').getBoundingClientRect().height"
WORDS = "() => document.querySelector('.places').textContent"
MEAL, LIFT = ALL["cards: 1 meal"], ALL["cards: 8 one lift"]
FINE = {"--mine": "#ff8f5a"}  # a colour that is seen, so what is left when the rest goes


def layers(**some):
    """What a card is handed, made by hand: the sheet of a slip of ours, which no look can ask for. some: a layer's rules, or its values."""
    look = {name: ({}, "") for name in ("colours", "letters", "sizes", "drawings")} | {"colours": (FINE, "")}
    look |= {name: (one_, "") if isinstance(one_, dict) else (look[name][0], one_) for name, one_ in some.items()}
    return {"look": {"layers": [[name, *held] for name, held in look.items()]}}


def left_off(frame):
    return frame.evaluate(LOOK_AGAIN)["left"]


@pytest.mark.parametrize("wide", [320, 375, 760])
@pytest.mark.parametrize("name", ["paper", "eight-bit", "sunrise"])
def test_each_card_is_whole_in_the_3_looks(deck, name, wide):  # noqa: F811
    frames = deck(worn(ALL.values(), LOOKS[name]), wide=wide)
    assert {card: out for card, frame in zip(ALL, frames, strict=True) if (out := left_off(frame))} == {}
    assert not any(LOST in said(frame) for frame in frames)


HIDES = {"display: none": "is not drawn", "visibility: hidden": "is faded or hidden", "opacity: .3": "is faded or hidden", "color: transparent": "is faded or hidden", "-webkit-text-fill-color: transparent": "is faded or hidden",
         "font-size: 12px": "is 12 px, too small to read", "position: relative; left: -400px": "runs off the card", "color: var(--ground)": "stands 1.0 apart", "clip-path: inset(0 100% 0 0)": "is covered or cut",
         "background: url(data:,x)": "stands on a picture", "direction: rtl": "is turned round", "position: relative; top: 34px": "stand on each other"}


@pytest.mark.parametrize("how", HIDES)
def test_a_look_that_hides_a_word_is_taken_off_and_said(deck, how):  # noqa: F811
    """In its last layer that layer goes, and in its first the whole look goes, with a line that says so."""
    hides = f'.places [data-place="name"] {{ {how}; }}'
    last, first, plain = deck([{**MEAL, **layers(drawings=hides)}, {**MEAL, **layers(colours=hides)}, MEAL])
    assert HIDES[how] in " ".join(last.evaluate(LOOK_AGAIN)["why"])
    assert left_off(last) == ["drawings"] and LOST not in said(last) and last.evaluate(NAMED % "'--mine'") == FINE["--mine"]
    assert left_off(first) == ["colours"] and said(first) == f"{said(plain)} {LOST}"
    assert first.evaluate("document.documentElement.style.length") == 0 and first.evaluate("document.head.lastElementChild.textContent") == ""


@pytest.mark.parametrize("rule", ['[data-place="name"] { width: 20px; overflow: hidden; white-space: nowrap; }', '[data-place="name"] { white-space: nowrap; letter-spacing: 80px; }',
                                  ".panel { overflow: hidden; height: 60px; }"])
def test_a_word_cut_at_one_end_is_a_fault(deck, rule):  # noqa: F811
    assert left_off(deck([{**MEAL, **layers(sizes=f".places {rule}")}])[0]) == ["sizes"]


OVER = ".places .panel { position: relative; } .places .panel::before { content: ''; position: absolute; z-index: 1; inset: %s; background: red; }"
GRAPHS = {".places .meter { display: none; }": "a graph is not drawn", ".places .meter { height: 6px !important; }": "a graph is not drawn", ".places .meter { width: 30px; }": "a graph is not drawn",
          ".places .meter::before { content: ''; position: absolute; z-index: 1; inset: 0; }": "a graph is covered by the look's own drawing",
          ".places .meter::before { content: ''; position: absolute; z-index: 1; top: 0; bottom: 0; right: 0; width: 24px; }": "the look's own drawing stands on a sign",
          OVER % "0 0 auto 0; height: 40px": "shares its place with the look's own drawing"}


@pytest.mark.parametrize("rule", GRAPHS)
def test_a_graph_or_a_sign_that_is_hidden_or_drawn_on_is_a_fault(deck, rule):  # noqa: F811
    out = deck([{**ALL["looks: past its limit with this meal"], **layers(drawings=rule)}])[0].evaluate(LOOK_AGAIN)
    assert out["left"] == ["drawings"] and GRAPHS[rule] in " ".join(out["why"])


def test_a_small_word_under_4_5_is_a_fault_and_a_large_one_under_3(deck):  # noqa: F811
    """On the card's own ground: #6f6f6f stands 4.0 out, #808080 5.1, #505050 2.4."""
    word = lambda place, ink: {**MEAL, **layers(sizes=f'.places [data-place="{place}"], .places [data-place="{place}"] * {{ color: {ink}; }}')}
    small, small_seen, large, large_seen = deck([word("compared", "#6f6f6f"), word("compared", "#808080"), word("answer", "#505050"), word("answer", "#6f6f6f")])
    assert left_off(small) == ["sizes"] and left_off(small_seen) == [] and left_off(large) == ["sizes"] and left_off(large_seen) == []
    assert "stands 4.0 apart from what is behind it, and needs 4.5" in " ".join(small.evaluate(LOOK_AGAIN)["why"])


@pytest.mark.parametrize("form", ["bar", "dial"])
def test_a_card_in_a_look_is_at_most_half_as_tall_again(deck, form):  # noqa: F811
    """As Spotter's own card in the same forms, and a card of up to 400 px is never too tall."""
    taller = lambda card, by: {**card, "look": {**layers(drawings=f".places .panel {{ padding-bottom: calc(14px + {by}px); }}")["look"], "chart": form}}
    long, low = ALL["looks: a figure that is not whole"], one()
    was = {name: deck([{**card, "look": {"chart": form}}])[0].evaluate(HIGH) for name, card in (("long", long), ("short", low))}
    assert was["long"] > 300 and was["short"] < 260, was
    half = was["long"] / 2
    fits, too_tall, small, small_too = deck([taller(long, int(half) - 2), taller(long, int(half) + 3), taller(low, int(398 - was["short"])), taller(low, int(max(400, was["short"] * 1.5) - was["short"]) + 4)])
    assert [left_off(f) for f in (fits, too_tall, small, small_too)] == [[], ["drawings"], [], ["drawings"]]
    assert small.evaluate(HIGH) > was["short"] * 1.5 and too_tall.evaluate(HIGH) == pytest.approx(was["long"], abs=1)


def test_a_card_gives_way_in_one_order_and_keeps_its_colours(deck):  # noqa: F811
    """The drawings, then the sizes, then the letters, whichever of them it was. The colours are the last to go."""
    bad = '.places [data-place="name"] { display: none; }'
    given = {"drawings": ["drawings"], "sizes": ["sizes", "drawings"], "letters": ["letters", "sizes", "drawings"], "colours": ["colours", "letters", "sizes", "drawings"]}
    other = {"letters": {"--letters": "serif"}, "sizes": {"--name-size": "22px"}, "drawings": {"--runner-frames": "1"}}
    frames = deck([{**MEAL, **layers(**{**{n: v for n, v in other.items() if n != at}, at: bad})} for at in given])
    for (at, left), frame in zip(given.items(), frames, strict=True):
        assert left_off(frame) == left and (LOST in said(frame)) == (at == "colours")
        kept = {name for name, value in (("colours", "--mine"), ("letters", "--letters"), ("sizes", "--name-size"), ("drawings", "--runner-frames")) if frame.evaluate(NAMED % json.dumps(value))}
        assert kept == {"colours", *other} - {*left}


def test_a_look_answers_only_for_what_it_broke(deck):  # noqa: F811
    """What is wrong on Spotter's own card too takes nothing of a look off."""
    [frame] = deck([{**MEAL, **layers(drawings='.places [data-place="answer"] { font-size: 6px !important; }')}])
    frame.add_style_tag(content='.places [data-place="name"] { opacity: .3; }')
    out = frame.evaluate(LOOK_AGAIN)
    assert out["left"] == ["drawings"] and len(out["why"]) == 1 and "6 px, too small to read" in out["why"][0]
    [frame] = deck(worn([MEAL], LOOKS["paper"]))
    frame.add_style_tag(content='.places [data-place="name"] { opacity: .3; }')
    assert left_off(frame) == []


def test_a_check_that_breaks_is_a_look_that_is_not_worn(deck):  # noqa: F811
    """Also when it breaks on Spotter's own card, before the look is on."""
    own, frame, late = deck([MEAL, *worn([MEAL, MEAL], LOOKS["paper"])])
    deck.tab.evaluate("document.querySelectorAll('iframe').forEach(f => f.style.height = '40px')")  # so that the card is moved up to be asked
    frame.evaluate("() => { Element.prototype.checkVisibility = () => { throw new Error('x'); }; }")
    late.evaluate("() => { let n = 0; const real = document.elementFromPoint.bind(document); Document.prototype.elementFromPoint = (x, y) => { if (getComputedStyle(document.documentElement).getPropertyValue('--ground') !== '#07080b' && n++ > 40) throw new Error('x'); return real(x, y); }; }")
    for broken in (frame, late):
        out = broken.evaluate(LOOK_AGAIN)
        assert out == {"left": ["colours", "letters", "sizes", "drawings"], "why": ["the check of it broke"]}
        assert said(broken) == f"{said(own)} {LOST}" and broken.evaluate("document.documentElement.style.length") == 0
        assert broken.evaluate("document.getElementById('root').getAttribute('style') || ''") == ""


@pytest.mark.parametrize("rule", ["html { background: #204020; }", "body { background: #204020; }", "#root { background: linear-gradient(red, blue); }", ".places { background: #204020; }", ":root { color-scheme: only light !important; }"])
def test_a_look_that_paints_the_page_behind_the_card_is_taken_off(chromium, rule):
    page = app(chromium, "dark", {**MEAL, **layers(drawings=rule)})
    assert left_off(page.frames[-1]) == ["drawings"] and colour(page, 0, 0) == GROUND["dark"] and colour(page, 30, 4) == CARD
    page.close()


def app(chromium, is_, card, moves="reduce", device="light"):
    """The card in a stand-in chat app that is light or dark."""
    page = chromium.new_page(viewport={"width": 358, "height": 900}, reduced_motion=moves, color_scheme=device)
    page.evaluate(CHAT, [cards.PAGE, {"content": [], "_meta": {cards.KEY: {"card": card}}}, is_, is_, ",".join(map(str, GROUND[is_]))])
    page.wait_for_timeout(100)
    return page


@pytest.mark.parametrize("is_", GROUND)
@pytest.mark.parametrize("device", GROUND)
def test_round_a_cards_corners_is_the_apps_own_ground_in_any_look(chromium, is_, device):
    white = {"colours": {"ground": "#ffffff", "panel": "#ffffff", "ink": "#101010", "soft": "#404040", "goal": "#403000", "mine": "#7a2e00", "before": "#7f93bd", "track": "#e4e4e4"}, "style": {"card": {"corners": 32}}}
    white = mended(white, own_look.checked(white)[1])
    for name, look in {**LOOKS, "white": white}.items():
        page = app(chromium, is_, worn([MEAL], look)[0], device=device)
        assert [colour(page, x, 0) for x in (0, 357)] == [GROUND[is_]] * 2 or not made(checked(look))["layers"][0][1].get("--card-corners", "9px").strip("0px"), name
        page.close()


# ================================================================ looks by chance

def by_chance(rng) -> dict:
    """A look of right values in many of its places, with the mends of its faults put in."""
    def of(kind, share=.45):
        if isinstance(kind, own_look.Group):
            return {name: of(kind.parts[name]) for name in kind.parts if name in kind.must or rng.random() < share}
        if isinstance(kind, own_look.Number):
            return round(rng.uniform(kind.least, kind.most), 0 if kind.most > 5 else 2)
        if isinstance(kind, own_look.Choice):
            return rng.choice(kind.words)
        return "#%06x" % rng.randrange(1 << 24)
    parts = own_look.NAMES.parts
    look = {name: of(parts[name]) for name in ("colours", "letters", "forms", "style", "movement") if rng.random() < .7}
    places = [place for place in ("band", "corner", "runner") if rng.random() < .4]
    if places:
        look |= {"art": {"x": DOT}, "drawings": [{"place": place, "art": "x", **({"height": rng.randrange(40, 121)} if place == "band" else {})} for place in places]}
    for _ in range(4):
        kept, faults = own_look.checked(look)
        if not faults:
            return kept
        look = mended(look, faults)
    return {}


def test_random_looks_that_pass_leave_every_figure_whole(deck):  # noqa: F811
    """200 looks, the same each day, each on 5 of the cards. Measured here again, and not by the card."""
    rng, names, whole, gave = random.Random(7), [*ALL], 0, 0
    looks = [look for look in (by_chance(rng) for _ in range(200)) if look]
    some = [(name, look) for look in looks for name in rng.sample(names, 5)]
    assert len(looks) > 150
    for start in range(0, len(some), 100):
        these = some[start:start + 100]
        frames = deck([{**ALL[name], "look": made(look)} for name, look in these], wide=rng.choice([288, 320, 358]))
        for (name, look), frame in zip(these, frames, strict=True):
            assert frame.evaluate(FAULTS) == [], (name, look)
            left = (frame.evaluate(LOOK_AGAIN) or {"left": []})["left"]
            whole, gave = whole + (not left), gave + bool(left)
    assert whole > 600 and gave > 5, (whole, gave)


# ================================================================ movement

MOVES = {way: {**LOOKS["paper"], "movement": {"answer": way, "picture": picture, "pace": "slow"}} for way, picture in (("pop", "draw"), ("slide", "rise"))}
MOVING = "() => document.getAnimations().filter(a => a.playState === 'running').length"
STANDS = """() => [...document.querySelectorAll('.places *')].filter(e => e.checkVisibility()).map(e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(v => Math.round(v * 10) / 10).join(' ') + ' ' + getComputedStyle(e).fontSize; })"""


@pytest.mark.parametrize("way", MOVES)
def test_a_card_that_moves_is_measured_at_rest(deck, way, monkeypatch):  # noqa: F811
    """Each card alone in its frame, with movement on: it loses nothing, and it ends as the one that never moved. The page itself counts
    each start of a movement, so a slow computer that looks after the end still hears of it."""
    counts = "<head><script>window.moved = 0; addEventListener('animationstart', () => { window.moved++; }, true);</script>"
    monkeypatch.setitem(test_card_look.PAGES, "log", test_card_look.PAGES["log"].replace("<head>", counts, 1))
    deck.tab.set_viewport_size({"width": 1440, "height": 16000})  # a frame that is off the screen stands still until it is seen
    still = [frame.evaluate(STANDS) for frame in deck(worn(ALL.values(), MOVES[way]))]
    deck.tab.emulate_media(reduced_motion="no-preference")
    frames = deck(worn(ALL.values(), MOVES[way]))
    assert sum(frame.evaluate("window.moved") for frame in frames) > 20  # else it says nothing
    deck.tab.wait_for_timeout(1500)
    assert [frame.evaluate(MOVING) for frame in frames] == [0] * len(frames)
    assert {name for name, frame, was in zip(ALL, frames, still, strict=True) if frame.evaluate(STANDS) != was} == set()
    assert {name for name, frame in zip(ALL, frames, strict=True) if left_off(frame)} == set()


@pytest.mark.parametrize("way", MOVES)
def test_a_phone_turned_while_the_card_moves_shows_it_at_rest(deck, way):  # noqa: F811
    turned = [frame.evaluate(STANDS) for frame in deck(worn([MEAL, LIFT], MOVES[way]), wide=500)]
    deck.tab.emulate_media(reduced_motion="no-preference")
    frames = deck(worn([MEAL, LIFT], MOVES[way]), wide=320)
    assert all(frame.evaluate(MOVING) for frame in frames)
    deck.tab.evaluate("document.body.style.gridTemplateColumns = '500px 500px'")
    deck.tab.wait_for_timeout(100)
    assert [frame.evaluate(MOVING) for frame in frames] == [0, 0] and [frame.evaluate(STANDS) for frame in frames] == turned


def test_nothing_at_all_moves_in_a_card_at_rest(deck):  # noqa: F811
    deck.tab.emulate_media(reduced_motion="no-preference")
    frames = deck(worn([MEAL, LIFT], {**LOOKS["eight-bit"], "movement": {"answer": "pop", "picture": "rise", "pace": "slow"}}))
    counts = [frame.evaluate("() => { const some = () => document.getAnimations().length, before = some(); document.querySelector('.places').classList.add('at-rest'); return [before, some()]; }") for frame in frames]
    assert all(before > 1 and after == 0 for before, after in counts), counts


def test_nothing_moves_for_who_asked_for_less(deck):  # noqa: F811
    loud = {**LOOKS["eight-bit"], "movement": {"answer": "pop", "picture": "rise", "pace": "slow"}}
    assert [frame.evaluate("document.getAnimations().length") for frame in deck(worn(ALL.values(), loud))] == [0] * len(ALL)


# ================================================================ a bar keeps what it says, and the assistant hears what went

def test_a_bars_frame_never_hides_what_the_bar_says(deck):  # noqa: F811
    inside = "() => [...document.querySelectorAll('.places .meter')].map(e => [...e.children].filter(x => x.checkVisibility()).map(x => Math.round(x.getBoundingClientRect().height)))"
    own, framed = deck([MEAL, *worn([MEAL], {"style": {"bar": {"border": {"width": 4, "colour": "#f3f5f9"}}}})])
    assert own.evaluate(inside) == framed.evaluate(inside) != []


def test_the_assistant_hears_what_went_and_why_once(deck, monkeypatch):  # noqa: F811
    """Where the app takes such a word, and never of a look that was drawn whole."""
    hidden = {**MEAL, **layers(drawings='.places [data-place="name"] { display: none; }')}
    heard = test_card_look.DECK.replace("else if (method === 'ui/notifications/size-changed')", "else if (method === 'ui/update-model-context') (window.told ??= []).push(params.content[0].text); else if (method === 'ui/notifications/size-changed')")
    assert heard != test_card_look.DECK
    monkeypatch.setattr(test_card_look, "DECK", heard)
    deck([hidden])
    assert deck.tab.evaluate("window.told") is None  # this app never said that it takes one
    monkeypatch.setattr(test_card_look, "DECK", heard.replace("serverTools: {}", "serverTools: {}, updateModelContext: {}"))
    deck([hidden, *worn([MEAL], LOOKS["paper"]), MEAL])
    deck.tab.evaluate("document.body.style.gridTemplateColumns = 'repeat(4, 340px)'")
    deck.tab.wait_for_timeout(200)
    name = MEAL["parts"][0]["name"]
    assert deck.tab.evaluate("window.told") == [f"The person's own look was not drawn whole on this card. Left off: drawings. Why: \"{name}\" is not drawn."]


def test_a_look_that_the_server_no_longer_passes_is_said_by_the_card_itself(deck):  # noqa: F811
    own, lost = deck([MEAL, {**MEAL, "look": {"lost": True}}])
    assert said(lost) == f"{said(own)} {LOST}" and lost.evaluate("document.documentElement.style.length") == 0
    ink = lost.eval_on_selector(".under-it", "e => { const s = getComputedStyle(e), box = e.getBoundingClientRect(); return [s.color, s.backgroundColor, Math.round(box.width)] }")
    assert ink == ["rgb(243, 245, 249)", "rgb(7, 8, 11)", 320]


# ---------------------------------------------------------------- the other cards of an example

def example(look):
    """An example of a look as it is handed over, on 3 kinds of card."""
    kinds = {"Meal and lift": MEAL, "Past a limit": ALL["cards: 2 one lift, a new best"], "Weight": ALL["cards: 3 weigh-in"]}
    return {**MEAL, "look": look, "steps": [{"name": name, "parts": card["parts"]} for name, card in kinds.items()]}


@pytest.mark.parametrize("wide", [288, 320])
@pytest.mark.parametrize("name", LOOKS)
def test_the_names_under_an_example_draw_the_other_cards_in_the_same_look(deck, name, wide):  # noqa: F811
    look = made(checked(LOOKS[name]))
    [frame] = deck([example(look)], wide=wide)
    row = frame.locator(".steps > button")
    assert row.all_inner_texts() == ["Meal and lift", "Past a limit", "Weight"]
    values = frame.evaluate("document.documentElement.getAttribute('style')")
    assert frame.evaluate("new Set([...document.querySelectorAll('.steps > button')].map(b => b.getBoundingClientRect().top)).size") == 1
    assert frame.evaluate("getComputedStyle(document.querySelector('.steps')).backgroundColor") == "rgb(7, 8, 11)"  # Spotter's, in any look
    for i, step in enumerate(example(look)["steps"]):
        row.nth(i).click()
        deck.tab.wait_for_timeout(120)
        assert said(frame, ".places [data-place='answer']").lower() == step["parts"][0]["answer"]["words"].lower()
        assert [b.get_attribute("aria-pressed") for b in row.all()] == [str(i == n).lower() for n in range(3)]
        assert frame.evaluate("[wears.fit(document.getElementById('root')).left, document.documentElement.getAttribute('style')]") == [[], values]
        inside = "[...document.querySelectorAll('.steps > button')].every(b => { const r = b.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.height >= 44; })"
        assert frame.evaluate(inside) and frame.evaluate("document.activeElement.textContent") == step["name"]
        assert frame.evaluate("Math.ceil(document.getElementById('root').getBoundingClientRect().height)") == deck.tab.evaluate(
            "parseInt(document.querySelector('iframe').style.height)")


def test_each_card_of_an_example_is_looked_at_as_it_is_opened(deck):  # noqa: F811
    """A look can be whole on the first card and hide the graph of another, and is whole again back on the first."""
    [frame] = deck([example(layers(drawings=".places .plotted { display: none; } .places [data-place='name'] { margin-left: 5px; }")["look"])])
    aside = "getComputedStyle(document.querySelector('.places [data-place=name]')).marginLeft"
    seen = [frame.evaluate(aside)]
    for name in ("Weight", "Meal and lift"):
        frame.get_by_text(name).click()
        deck.tab.wait_for_timeout(120)
        seen.append(frame.evaluate(aside))
        assert name != "Weight" or frame.locator(".places .plotted").first.is_visible()
    assert seen == ["5px", "0px", "5px"]


def test_only_an_example_with_other_cards_has_names_under_it(deck):  # noqa: F811
    assert [frame.locator(".steps").count() for frame in deck([MEAL, *worn([MEAL], LOOKS["paper"])])] == [0, 0]
