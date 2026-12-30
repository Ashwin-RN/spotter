"""Both cards drawn from `card`, by its places (docs/contracts/card-says.md), in Chromium: the made-up cards of the contract, each in a
frame sealed as a chat app seals one. What is held here is what a person sees: every word that was handed over, each sign as a shape,
and nothing past an edge or on something else."""
import json
from pathlib import Path

import pytest

from app import cards
from tests.browser.test_card_page import BAD, SEAL

FILES = sorted((Path(__file__).parents[1] / "fixtures" / "card_says").glob("*.json"))
ALL = {f"{file.stem}: {name}": card for file in FILES for name, card in json.loads(file.read_text(encoding="utf-8")).items() if not card.get("nothing")}
PAGES = {"log": cards.PAGE, "answer": cards.ANSWER_PAGE}
# Every card of `all` in a frame of its own, side by side. Gives how tall each asked to be, in their order.
DECK = """async ([html, all, wide, key, room]) => {
  document.body.style.cssText = `margin:0;display:grid;grid-template-columns:repeat(${Math.floor(innerWidth / wide)},${wide}px);align-items:start`;
  const tall = [];
  await Promise.all(all.map((card, i) => new Promise(ok => {
    const f = document.createElement('iframe'); f.sandbox = 'allow-scripts'; f.style.cssText = 'width:100%;height:20px;border:0';
    const send = m => f.contentWindow.postMessage({ jsonrpc: '2.0', ...m }, '*');
    addEventListener('message', ({ source, data: { id, method, params } }) => {
      if (source !== f.contentWindow) return;
      if (method === 'ui/initialize') send({ id, result: { hostCapabilities: { serverTools: {} }, hostContext: { availableDisplayModes: ['inline', 'fullscreen'], ...room } } });
      else if (method === 'ui/notifications/initialized') send({ method: 'ui/notifications/tool-result', params: { content: [], structuredContent: { summary: 'Only the sentence.' }, _meta: { [key]: card } } });
      else if (method === 'ui/notifications/size-changed') { f.style.height = params.height + 'px'; tall[i] = params.height; clearTimeout(f.still); f.still = setTimeout(ok, 120); }
    });
    f.srcdoc = html; document.body.append(f); setTimeout(ok, 8000); // one that never asks for a height is a fault, and no wait without end
  })));
  return tall; }"""
# What lies past the card's edge, and which words lie on other words.
FAULTS = """() => {
  const seen = e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden', root = document.getElementById('root'), words = [], out = [];
  for (const e of root.querySelectorAll('*')) { const r = e.getBoundingClientRect(); if (seen(e) && r.width && (r.right > innerWidth + 1 || r.left < -1)) out.push(`past the edge: ${e.className} ${e.textContent.slice(0, 30)}`); }
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { const n = walk.currentNode, of = document.createRange(); if (!n.data.trim() || !seen(n.parentElement)) continue; of.selectNodeContents(n);
    for (const r of of.getClientRects()) { const air = r.height * .22; words.push([r.left, r.top + air, r.right, r.bottom - air, n.data.slice(0, 30)]); } }
  words.forEach((a, i) => words.slice(i + 1).forEach(b => { if (Math.min(a[2], b[2]) - Math.max(a[0], b[0]) > 1 && Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > 1) out.push(`on each other: ${a[4]} / ${b[4]}`); }));
  return out; }"""


@pytest.fixture()
def deck(chromium):
    """deck(cards, page, wide) -> a frame for each. Fails when a page throws, says a fault, or asks for anything."""
    tab, faults = chromium.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce"), []
    tab.on("pageerror", lambda e: faults.append(str(e)))
    tab.on("console", lambda m: faults.append(m.text) if m.type == "error" else None)
    tab.on("request", lambda r: faults.append(r.url) if not r.url.startswith(("about:", "data:")) else None)

    def put(some, page="log", wide=320, bare=False, **room):
        tab.goto("about:blank")
        sealed = PAGES[page].replace("<head>", f'<head><meta http-equiv="Content-Security-Policy" content="{SEAL}">', 1)
        put.tall = tab.evaluate(DECK, [sealed, [c if bare else {"card": c} for c in some], wide, cards.KEY, room])
        return tab.frames[1:]
    put.tab = tab
    yield put
    tab.close()
    assert faults == []


def said(frame, of="#root"):
    return " ".join(frame.inner_text(of).replace("\u00a0", " ").split())


def part(**more):
    return {"id": "x", "name": "A thing", "answer": {"words": "12 kg"}, "compared": [], "next": [], **more}


def one(**more):
    return {"parts": [part(**more)], "lines": []}


def words_of(card):
    """The words of a card's places that stand in text on every card, whatever its picture."""
    for p in card["parts"]:
        yield from (p["name"], p["answer"]["words"], p.get("note"), p["answer"].get("note"), *(n["words"] for n in p["next"]))
        yield from (c["words"] for c in p["compared"] if "words" in c and c["kind"] != "session")
    for line in card["lines"]:
        yield from (line.get("name"), line.get("words"), (line.get("figure") or {}).get("words"), (line.get("was") or {}).get("words"))


@pytest.mark.parametrize("wide", [288, 320, 358, 760])
def test_every_card_says_its_words_in_the_order_of_the_places_and_nothing_runs_over(deck, wide):
    for (name, card), frame in zip(ALL.items(), deck(ALL.values(), wide=wide), strict=True):
        text = said(frame)
        assert [w for w in words_of(card) if w and w not in text] == [], name
        for thing, p in zip(frame.locator(".places [data-id]").all(), card["parts"], strict=True):
            places = thing.evaluate("e => [...e.querySelectorAll('[data-place]')].map(x => x.dataset.place)")
            assert places == [x for x in ("name", "answer", "compared", "picture", "next") if x in places], name
            assert {"name", "answer"} <= set(places) and ("next" in places) == bool(p["next"]), name
        assert frame.evaluate(FAULTS) == [], name


def test_a_card_says_for_itself_whether_it_draws(deck):
    """An answer can be marked to draw nothing beside a card that has something to draw, and the other way round."""
    shapes = [{"nothing": True, "card": one()}, {"card": {"nothing": True}}, {"tiles": [], "lines": [], "card": {"nothing": True}}, {"nothing": True}]
    for page, drawn in (("log", shapes), ("answer", shapes[1:])):
        frames = deck(drawn, page, bare=True)
        assert [h > 1 for h in deck.tall] == [bool(said(f)) for f in frames] == [s is shapes[0] for s in drawn], page
    assert said(deck(shapes[:1], bare=True)[0]) == "A thing 12 kg"


def test_what_a_person_typed_is_shown_as_typed(deck):
    line = {"mark": "corrected", "name": BAD, "words": BAD, "figure": {"words": BAD}, "was": {"words": BAD}, "left": {"kind": "left", "words": BAD}}
    row = {"id": "y", "name": BAD, "now": {"words": BAD}, "was": {"words": BAD}, "when": BAD, "best": False}
    card = {"parts": [part(name=BAD, answer={"words": BAD}, note=BAD, compared=[{"kind": "now", "words": BAD}, row], next=[{"kind": "ask", "words": BAD}])], "lines": [line]}
    frame = deck([card])[0]
    assert said(frame).count(BAD) == 14 and frame.query_selector("img") is None and frame.title() == "Spotter"


def test_an_answer_is_as_large_as_its_line_lets_it_be_and_never_loses_a_word(deck):
    size = "e => [parseFloat(getComputedStyle(e).fontSize), e.firstChild.getClientRects().length]"
    long = ("80 kg", "77 kg by 24 Feb", "About 1,300 kcal under", "5 new bests, the most in one workout this year")
    sizes = [f.eval_on_selector("[data-place=answer]", size) for f in deck([one(answer={"words": w}) for w in long])]
    assert sizes[0] == [60, 1] and 40 <= sizes[1][0] < 60 and sizes[1][1] == 1
    assert sizes[2][1] == 2 and sizes[3][1] <= 3 and all(26 <= s <= 40 for s, _ in sizes[2:])


def test_a_number_never_stands_at_the_end_of_a_line_without_its_word(deck):
    frame = deck([one(next=[{"kind": "goal", "words": "2.5 months, 12 pills, 3 workouts"}])])[0]
    assert "2.5\u00a0months, 12\u00a0pills, 3\u00a0workouts" in frame.evaluate("document.getElementById('root').textContent")


def test_an_example_is_a_card_for_each_part_and_a_log_is_1_card(deck):
    two = {"parts": [part(id="a"), part(id="b", name="Another")], "lines": [{"mark": "new", "name": "Steps", "figure": {"words": "8,400 steps"}}]}
    frames = deck([two, ALL["cards: 1 a pill beside a dinner"]])
    boxes = [f.locator(".places .panel").evaluate_all("all => all.map(e => Math.round(e.getBoundingClientRect().width))") for f in frames]
    assert boxes == [[320, 320], [320]]
    assert "Steps 8,400 steps" in said(frames[0], ".panel:last-child") and "Steps" not in said(frames[0], ".panel:first-child")


# ================================================================ bars: what adds up over the day

COUNT = {"goals": ".meter", "over": ".meter > .beyond", "torn": ".meter > .torn", "stubs": ".stub", "over_in_more": ".stub.beyond", "earlier": ".meter > .earlier", "added": ".meter > .added"}
# What stands on a card, by the made-up cards of the look: how many of each sign, and the words that go with it.
BARS = {
    "past its limit with this meal": ({"over": 1, "goals": 1, "torn": 0}, ["1,995 of at most 1,800 kcal", "550 kcal of it estimated", "About 195 kcal over today"]),
    "past its limit before this meal": ({"over": 2, "goals": 1}, ["2,845 of at most 1,800 kcal", "About 1,045 kcal over today"]),
    "past a number to reach": ({"over": 0, "goals": 2}, ["152 of at least 130 g"]),
    "a figure that is not whole": ({"torn": 1, "goals": 1}, ["120 mg of it estimated, 1 of 5 not known"]),
    "no figure at all": ({"goals": 0}, ["Magnesium: not known"]),
    "5 things followed": ({"goals": 5, "stubs": 0, "added": 5, "earlier": 5}, []),
    "8 things followed, 1 of the hidden ones over": ({"goals": 4, "stubs": 4, "over_in_more": 1}, ["and 4 more", "Fibre, Magnesium, Salt (over), Iron"]),
    "a thing followed with no target": ({"goals": 0}, ["Calories 1,700 kcal", "Carbs 208 g"]),
    "long names": ({"goals": 2}, []),
}


def count(frame, of):
    return {name: frame.locator(css).count() for name, css in of.items()}


def row(name="Calories", day=1000, before=600, target=2000, side="under", **more):
    of = lambda n, **k: {"value": n, "unit": "kcal", "words": f"{n:,} kcal", "estimated": 0, "without": 0, "of": 1, **k}
    return {"id": name.lower(), "name": name, "before": of(before), "this": of(day - before), "day": of(day, without=more.pop("without", 0)), "target": of(target), "side": side,
            "stands": "over" if side == "under" and day > target else "left", **more}


def day_of(*rows, **more):
    return one(picture={"kind": "bars", "rows": list(rows), **more})


def test_each_sign_of_a_bar_is_drawn_as_often_as_it_is_true(deck):
    for (name, (signs, words)), frame in zip(BARS.items(), deck([ALL[f"looks: {name}"] for name in BARS]), strict=True):
        seen, text = count(frame, COUNT), said(frame)
        assert {k: seen[k] for k in signs} == signs, name
        assert [w for w in words if w not in text] == [] and ("more" in text) == bool(seen["stubs"]), name


def test_a_bar_is_as_long_as_the_day_and_its_mark_stands_at_the_target(deck):
    """By where each edge lies, as a share of the bar. Within 1 pixel."""
    ends = """() => { const bar = document.querySelector('.meter'), of = bar.getBoundingClientRect(), mark = getComputedStyle(bar, '::after');
      return [[...bar.querySelectorAll('.earlier, .added')].map(e => (e.getBoundingClientRect().right - of.left) / of.width), (parseFloat(mark.left) + parseFloat(mark.borderLeftWidth) / 2) / of.width]; }"""
    cases = [(row(), [.3, .5], 1), (row(day=2500, before=1500), [.6, .8, 1], .8), (row(day=2500, before=2200), [.8, .88, 1], .8),
             (row(day=2500, before=1500, side="reach"), [.6, 1], .8), (row(day=1000, before=0), [.5], 1), (row(day=1000, before=1000), [.5], 1)]
    for (given, parts, mark), frame in zip(cases, deck([day_of(c[0]) for c in cases]), strict=True):
        assert frame.evaluate(ends) == [pytest.approx(parts, abs=.008), pytest.approx(mark, abs=.008)], given


def test_past_a_limit_is_stripes_in_every_colour_and_no_card_has_red(deck):
    """Past a number to reach nothing marks it, since that is no fault."""
    cards_ = [day_of(row(day=2500, before=1500, side=side)) | worn for side in ("under", "reach") for worn in ({}, {"look": {"names": {"--mine": "#66ff66", "--field": "#1f7a1f"}}})]
    for card, frame in zip(cards_, deck(cards_), strict=True):
        fills = frame.eval_on_selector_all(".meter > i", "all => all.map(e => getComputedStyle(e).backgroundImage + getComputedStyle(e).backgroundColor)")
        assert sum("repeating-linear-gradient" in f for f in fills) == (card["parts"][0]["picture"]["rows"][0]["side"] == "under")
        assert not any("229, 73, 45" in f for f in fills)
    assert "--past" not in (cards.HERE / "places.css").read_text(encoding="utf-8")


def test_a_sum_that_is_not_whole_has_a_torn_end_and_an_estimate_alone_has_none(deck):
    shapes = [row(without=1), row(day=2500, before=1500, without=1), row(day=6, before=2, without=1), row(before=1000, without=1), row(note="Estimated")]
    for given, frame in zip(shapes, deck([day_of(s) for s in shapes]), strict=True):
        torn = frame.eval_on_selector_all(".torn", "all => all.map(e => [getComputedStyle(e).clipPath.startsWith('polygon'), e.getBoundingClientRect().width >= 4, !e.nextElementSibling || e.nextElementSibling.matches('.empty')])")
        assert torn == ([[True, True, True]] if given["day"]["without"] else []), given


def test_a_figure_has_a_line_of_its_own_where_a_long_name_leaves_no_room(deck):
    place = "() => [...document.querySelectorAll('.count .pair-up')].map(p => [...p.children].map(e => e.getBoundingClientRect())).map(([a, b]) => [b.top >= a.bottom - 1, b.right])"
    frame = deck([day_of(row(), row("Omega 3 from the blue fish oil bottle by the sink"))])[0]
    (beside, edge), (under, same) = frame.evaluate(place)
    assert (beside, under) == (False, True) and edge == same


def test_a_bar_that_is_touched_tells_its_meals_and_nothing_moves(deck):
    frame = deck([ALL["cards: 1 meal"]])[0]
    tall, bar, told = deck.tall[0], frame.locator("[role=slider]").first, frame.locator(".told-over").first
    rest = bar.get_attribute("aria-valuetext")
    assert rest.replace("\u00a0", " ") == "Calories: 2,000 kcal of at most 2,300 kcal" and not told.is_visible()
    bar.focus()
    deck.tab.keyboard.press("ArrowRight"); deck.tab.keyboard.press("ArrowRight")
    assert bar.get_attribute("aria-valuetext").replace("\u00a0", " ") == "Lunch, 810 kcal. Chicken wrap, 1, 620 kcal. Yoghurt, 150 g, 190 kcal"
    assert " ".join(told.inner_text().replace("\u00a0", " ").split()) == "Lunch 810 kcal Chicken wrap 1 620 kcal Yoghurt 150 g 190 kcal"
    assert frame.evaluate("Math.ceil(document.getElementById('root').getBoundingClientRect().height)") == tall
    box, way = told.bounding_box(), bar.bounding_box()
    assert box["y"] + box["height"] <= way["y"] and box["y"] >= frame.locator(".panel").bounding_box()["y"]
    deck.tab.keyboard.press("Escape")
    assert bar.get_attribute("aria-valuetext") == rest and not told.is_visible()
    deck.tab.mouse.move(way["x"] + way["width"] * .3, way["y"] + way["height"] / 2)
    assert told.is_visible() and told.inner_text().startswith("Lunch")
    deck.tab.mouse.move(1, 899)
    assert not told.is_visible()


def test_a_meal_of_many_foods_stays_on_the_card_and_counts_what_has_no_room(deck):
    figure = {"value": 1000, "unit": "kcal", "words": "1,000 kcal", "estimated": 0, "without": 0, "of": 1}
    meal = {"name": "Dinner", "figure": figure, "new": True, "rows": [[f"{BAD} {n}", "1 bowl", "100 kcal"] for n in range(12)]}
    frame = deck([day_of(row(before=0, entries=[meal]))])[0]
    frame.focus("[role=slider]"); deck.tab.keyboard.press("ArrowRight")
    told, card = frame.locator(".told-over").bounding_box(), frame.locator(".panel").bounding_box()
    left = frame.locator(".told-over li").count()
    assert told["y"] >= card["y"] and 0 < left < 12 and f"and {12 - left} more" in said(frame, ".told-over") and BAD in said(frame, ".told-over") and frame.query_selector("img") is None
