"""Both cards drawn from `card`, by its places (docs/contracts/card-says.md), in Chromium: the made-up cards of the contract, each in a
frame sealed as a chat app seals one. What is held here is what a person sees: every word that was handed over, each sign as a shape,
and nothing past an edge or on something else."""
import json
import math
from pathlib import Path

import pytest

from app import cards, look
from app.services import by_name
from tests.browser.test_answer_page import CHAT, draw  # noqa: F401 - a chat app that answers when a card asks
from tests.browser.test_card_page import BAD, SEAL
from tests.browser.test_card_theme import colour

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
    f.srcdoc = html; document.body.append(f); setTimeout(ok, room.displayMode === 'fullscreen' ? 700 : 8000); // the full page asks for no height. Elsewhere that is a fault, and no wait without end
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
@pytest.mark.parametrize("page", PAGES)
def test_every_card_says_its_words_in_the_order_of_the_places_and_nothing_runs_over(deck, page, wide):
    some = {name: card for name, card in ALL.items() if page == "log" or not card["lines"]}  # an answer has no other things of a message
    for (name, card), frame in zip(some.items(), deck(some.values(), page, wide), strict=True):
        text = said(frame)
        assert [w for w in words_of(card) if w and w not in text] == [], name
        for thing, p in zip(frame.locator(".places [data-id]").all(), card["parts"], strict=True):
            places = thing.evaluate("e => [...e.querySelectorAll('[data-place]')].map(x => x.dataset.place)")
            if thing.evaluate("e => e.matches('.in-brief')"):
                continue
            assert places == [x for x in ("name", "answer", "compared", "picture", "next") if x in places], name
            assert {"name", "answer"} <= set(places) and ("next" in places) == bool(p["next"]), name
        assert frame.evaluate(FAULTS) == [], name


def test_a_card_says_for_itself_whether_it_draws(deck):
    """An answer can be marked to draw nothing beside a card that has something to draw, and the other way round."""
    shapes = [{"nothing": True, "card": one()}, {"card": {"nothing": True}}, {"tiles": [], "lines": [], "card": {"nothing": True}}, {"nothing": True}]
    for page, drawn in (("log", shapes), ("answer", shapes)):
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
    "8 things followed, 1 of the hidden ones over": ({"goals": 4, "stubs": 4, "over_in_more": 1}, ["and 4 more", "Fibre 24 g, Magnesium 340 mg, Salt 7 g (over), Iron 9 mg"]),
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


def in_words(row, unit, words):
    """The same row of a thing whose unit is `unit`, each of its figures in the words that words(n) gives."""
    return {k: {**v, "unit": unit, "words": words(v["value"])} if isinstance(v, dict) else v for k, v in row.items()}


@pytest.mark.parametrize("unit, words, told", [
    ("steps", "{:,}".format, "6,200 of at least 8,000"), ("kcal", "{:,} kcal".format, "6,200 of at least 8,000 kcal"),
    ("ml", "{:,} ml".format, "6,200 of at least 8,000 ml"), ("h", "{:,} h".format, "6,200 of at least 8,000 h")])
def test_a_sum_loses_only_its_unit_beside_its_target_and_never_a_digit(deck, unit, words, told):
    """The unit is the one that was sent. Steps can be said with none, and 6,200 and 8,000 end in the same digit."""
    given = in_words(row(day=6200, before=1000, target=8000, side="reach"), unit, words)
    held = one(compared=[{"id": "2026-12-16", "name": "16 Dec", "now": given["day"], **{key: given[key] for key in ("target", "side", "stands")}}])
    bar, dial, beside = deck([day_of(given), day_of(given) | {"look": {"chart": "dial"}}, held])
    assert said(bar, ".count .pair-up b") == told and bar.locator(".meter").count() == 1
    assert said(dial, ".round .inside-it") == told and dial.locator(".round svg").count() == 1
    assert said(beside, "[data-place=compared] .pair-up b") == told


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


# ================================================================ a figure that is not sure says so, wherever it stands

GUESS, SOME = {"note": "Estimated"}, {"note": "Estimated, 1 of 3 not known"}


def kcal(words, **more):
    return {"value": int(words.replace(",", "")), "unit": "kcal", "words": f"{words} kcal", "estimated": 0, "without": 0, "of": 1, **more}


@pytest.mark.parametrize("wide", [288, 320, 358])
@pytest.mark.parametrize("line, said_so", [
    ({"figure": kcal("300", **GUESS), "words": "Rice"}, "Rice. Estimated"),
    ({"figure": kcal("300", **GUESS), "words": "Rice", "day": kcal("1,400", **SOME)}, "Rice. Estimated. 1,400 kcal today, estimated, 1 of 3 not known"),
    ({"figure": kcal("300"), "words": "Rice", "day": kcal("1,400", **GUESS)}, "Rice. 1,400 kcal today, estimated"),
    ({"figure": kcal("650"), "was": kcal("700", **GUESS), "left": {"kind": "left", "words": "About 350 kcal left today"}},
     "Was 700 kcal, estimated. About 350 kcal left today"),
    ({"figure": kcal("300"), "words": "Rice", "day": kcal("1,400")}, "Rice. 1,400 kcal today")])
def test_a_line_marks_each_figure_that_is_an_estimate_and_no_other(deck, wide, line, said_so):
    frame = deck([{"parts": [part()], "lines": [{"mark": "new", "name": "Lunch", **line}]}], wide=wide)[0]
    assert said(frame, ".beside li .label") == said_so and said(frame, ".beside li b") == line["figure"]["words"]
    assert frame.evaluate(FAULTS) == []


def test_a_thing_an_answer_is_held_against_marks_what_was_an_estimate(deck):
    held = [{"id": "protein", "name": "Protein", "now": kcal("90"), "was": kcal("70", **GUESS), "when": "12 Dec"},
            {"id": "carbs", "name": "Carbs", "was": kcal("40", **GUESS), "when": "12 Dec"}]
    frame = deck([one(compared=held)], "answer")[0]
    rows = [" ".join(row.inner_text().replace("\u00a0", " ").split()) for row in frame.locator("[data-place=compared] li").all()]
    assert rows == ["Protein 90 kcal Was 70 kcal, estimated, 12 Dec", "Carbs 40 kcal Estimated"]


def test_a_meal_that_is_touched_says_whether_it_is_an_estimate(deck):
    meals = [{"name": "Lunch", "figure": kcal("400", **GUESS), "new": False, "rows": [["Dal", "1 bowl", "400 kcal"]]},
             {"name": "Dinner", "figure": kcal("600"), "new": True, "rows": [["Rice", "", "600 kcal"]]}]
    frame = deck([day_of(row(before=400, entries=meals))])[0]
    bar, told = frame.locator("[role=slider]").first, frame.locator(".told-over").first
    frame.focus("[role=slider]"); deck.tab.keyboard.press("ArrowRight")
    seen = [(bar.get_attribute("aria-valuetext"), told.inner_text())]
    deck.tab.keyboard.press("ArrowRight")
    seen.append((bar.get_attribute("aria-valuetext"), told.inner_text()))
    assert [[" ".join(text.replace("\u00a0", " ").split()) for text in both] for both in seen] == [
        ["Lunch, 400 kcal, estimated. Dal, 1 bowl, 400 kcal", "Lunch 400 kcal Estimated Dal 1 bowl 400 kcal"],
        ["Dinner, 600 kcal. Rice, 600 kcal", "Dinner 600 kcal Rice 600 kcal"]]


# ================================================================ sets

SETS = {"done": ".done:not(.todo)", "todo": ".done.todo", "best": ".lift .peak-of"}
LIFTS = {
    "looks: done, and still to do": ({"done": 2, "todo": 1}, ["80 kg"], []),
    "looks: sets that differ, a drop set, and no weight": ({"done": 9, "todo": 0, "best": 1}, ["85 kg", "15 kg", "New best. Last time 92.5 kg, 23 Dec"], [" 0 kg", "up to 9 reps"]),
    "edges: done beside still to do": ({"done": 2, "todo": 4}, [], []),
    "cards: 5 routine saved": ({"done": 0, "todo": 6}, ["Last time 3 × 5 at 52.5 kg, 28 Dec"], ["Was", "10 reps"]),
    "cards: 11 a drop set still to do": ({"done": 0, "todo": 2}, ["10 kg", "7.5 kg"], []),
    "cards: 2 a workout of 7 lifts": ({"done": 20, "todo": 0}, ["and 3 more", "Lift 5 40 kg, Lift 6 40 kg, Lift 7 40 kg"], []),
}


def done(words="8", weight=80, under="", todo=False, **more):
    return {"words": words, "weight": weight, "under": under, "todo": todo, **more}


def lift(*blocks, id="lift:a", name="Bench Press", figure="80 kg", text="as it was said"):
    return {"id": id, "name": name, "figure": figure, "text": text, "blocks": list(blocks)}


def workout(*lifts, compared=(), **more):
    return one(picture={"kind": "sets", "rows": list(lifts), **more}, compared=list(compared))


DROP = done("8", 80, "80 kg, 60 kg, 20 kg", steps=[["8", 80], ["6", 60], ["10", 20]], says="8 at 80 kg, then 6 at 60 kg, then 10 at 20 kg")


def test_each_set_is_a_block_filled_where_it_is_done_and_an_outline_where_it_is_not(deck):
    for (name, (signs, words, never)), frame in zip(LIFTS.items(), deck([ALL[n] for n in LIFTS]), strict=True):
        text, seen = said(frame), count(frame, SETS)
        assert {k: seen[k] for k in signs} == signs, name
        assert [w for w in words if w not in text] == [] == [w for w in never if w in text], name
        fills = frame.eval_on_selector_all(".done", "all => all.map(e => [e.matches('.todo'), getComputedStyle(e).backgroundColor === 'rgba(0, 0, 0, 0)', parseFloat(getComputedStyle(e).borderTopWidth) > 0])")
        assert all(todo == hollow == edged for todo, hollow, edged in fills), name


@pytest.mark.parametrize("todo", [False, True], ids=["done", "still to do"])
def test_a_drop_set_is_1_joined_block_that_steps_down(deck, todo):
    frame = deck([workout(lift(done(todo=todo), {**DROP, "todo": todo}))])[0]
    boxes = frame.eval_on_selector_all(".stair .done", "all => all.map(e => (r => [r.top, r.bottom, r.left, r.right])(e.getBoundingClientRect()))")
    high = frame.evaluate("document.querySelector('.done').getBoundingClientRect().height")
    assert len({round(b[1], 1) for b in boxes}) == 1 and [round(a[3] - b[2], 1) for a, b in zip(boxes, boxes[1:])] == [0, 0]
    assert [round(b[1] - b[0]) for b in boxes] == [high, round(high * .75), 18]
    assert frame.locator(".held small").all_inner_texts() == ["80\u00a0kg", "60\u00a0kg", "20\u00a0kg"]


def test_a_weight_stands_under_the_step_it_belongs_to(deck):
    """The words are given for the first step and for each change, so a step at the same weight has none. Lifts with less help than
    none at all are drawn the same way."""
    same = {**DROP, "steps": [["8", 80], ["5", 80], ["10", 20]], "under": "80 kg, 20 kg"}
    helped = {**DROP, "steps": [["8", -20], ["6", -40]], "under": "20 kg help, 40 kg help"}
    other = {**DROP, "under": "80 kg down to 20 kg"}
    under = "all => all.map(e => e.querySelector('small')?.textContent.replaceAll('\\u00a0', ' ') ?? '')"
    first, second, third = deck([workout(lift(b)) for b in (same, helped, other)])
    assert first.eval_on_selector_all(".stair .held", under) == ["80 kg", "", "20 kg"]
    assert second.eval_on_selector_all(".stair .held", under) == ["20 kg help", "40 kg help"]
    heights = second.eval_on_selector_all(".stair .done", "all => all.map(e => e.getBoundingClientRect().height)")
    assert heights[0] > heights[1] >= 18
    assert third.eval_on_selector_all(".stair .held", under) == ["", "", ""] and "80 kg down to 20 kg" in said(third)


@pytest.mark.parametrize("wide", [288, 320, 358])
def test_5_sets_stand_in_1_row_beside_their_weight(deck, wide):
    rows = "() => [...document.querySelectorAll('.sets')].map(s => new Set([...s.querySelectorAll('.done')].map(e => e.getBoundingClientRect().top)).size)"
    five, long, twelve = deck([workout(lift(*[done("12")] * 5)), workout(lift(*[done("12")] * 5, figure="up to 102.5 kg"), lift(done("8"))), workout(lift(*[done("12")] * 12))], wide=wide)
    load = "() => [...document.querySelectorAll('.lift')].map(e => e.querySelector('.load').getBoundingClientRect().top < e.querySelector('.sets').getBoundingClientRect().top - 5)"
    assert five.evaluate(rows) == [1] and five.evaluate(load) == [False]
    assert long.evaluate(rows) == [1, 1] and len(set(long.evaluate(load))) == 1  # the weights stand under each other, in every lift alike
    assert twelve.evaluate(rows)[0] in (2, 3) and twelve.evaluate(load) == [True]
    assert all(f.evaluate(FAULTS) == [] for f in (five, long, twelve))


def test_what_stands_of_a_lift_is_told_under_its_sets_and_nowhere_else(deck):
    """By its id, the lifts that are left out too, and what belongs to no lift of the picture stays over it."""
    now = lambda n, best=False: {"id": f"lift:{n}", "name": f"Lift {n}", "now": {"words": "80 kg"}, "was": {"words": "75 kg"}, "when": "23 Dec", "best": best}
    lifts = [lift(done(), id=f"lift:{n}", name=f"Lift {n}") for n in range(7)]
    held = [now(0), now(1, True), {"kind": "training", "words": "3 workouts a week"}, now("x"), {"kind": "more", "count": 3, "rows": [now(5, True), now(6), now("y")]}]
    frame = deck([workout(*lifts[:4], compared=held, more={"count": 3, "rows": lifts[4:]})])[0]
    assert said(frame, "[data-place=compared]") == "3 workouts a week Lift x 80 kg Was 75 kg, 23 Dec and 1 more Lift y 80 kg"
    under = [" ".join(t.replace("\u00a0", " ").split()) for t in frame.locator(".lift .last").all_inner_texts()]
    assert under == ["Last time 75 kg, 23 Dec", "New best. Last time 75 kg, 23 Dec"]
    assert "Lift 4 80 kg, Lift 5 80 kg (new best), Lift 6 80 kg" in said(frame)
    only = deck([workout(lifts[0], compared=[now(0)])])[0]
    assert only.locator("[data-place=compared]").count() == 0


def test_a_lift_that_is_the_card_itself_has_its_name_and_figure_once(deck):
    frame = deck([{"parts": [part(id="lift:a", name="Bench Press", answer={"words": "80 kg"}, picture={"kind": "sets", "rows": [lift(done(), done())]})], "lines": []}])[0]
    assert said(frame) == "Bench Press 80 kg 8 8"


def test_what_more_was_said_of_a_set_is_told_over_it_and_nothing_moves(deck):
    plain, told = done("8"), done("6", says=f"Set 3: 6, {BAD}")
    frame = deck([workout(lift(plain, DROP, told))])[0]
    tall, sets, bubble = deck.tall[0], frame.locator("[role=slider]"), frame.locator(".sets .told-over")
    assert sets.get_attribute("aria-valuetext") == "as it was said" and not bubble.is_visible()
    box = lambda i: frame.locator(".sets > *").nth(i).bounding_box()
    deck.tab.mouse.move(box(1)["x"] + 5, box(1)["y"] + 20)
    assert bubble.is_visible() and bubble.inner_text().replace("\u00a0", " ") == DROP["says"] and frame.locator(".pointed").count() == 1
    assert bubble.bounding_box()["y"] + bubble.bounding_box()["height"] <= box(1)["y"]
    deck.tab.mouse.move(box(0)["x"] + 5, box(0)["y"] + 20)
    assert not bubble.is_visible() and frame.locator(".pointed").count() == 0
    sets.focus(); deck.tab.keyboard.press("End")
    assert BAD in bubble.inner_text() and frame.query_selector("img") is None
    assert frame.evaluate("Math.ceil(document.getElementById('root').getBoundingClientRect().height)") == tall


# ================================================================ a line, and bars from 0

GRAPHS = {"goals": ".level[d*=M]", "ways": ".way[d*=M]"}
STRETCHES = "() => (document.querySelector('.run')?.getAttribute('d')?.match(/M/g) ?? []).length"
COLUMNS = "() => ['.column:not(.now)', '.column.now'].map(c => (document.querySelector(c)?.getAttribute('d')?.match(/M/g) ?? []).length)"
LINES = {
    "looks: 5 periods": (1, [0, 0], ["Goal 77 kg"]), "looks: 1 period: no row": (1, [0, 0], []),
    "looks: a graph with a break": (2, [0, 0], ["Average of each week"]), "looks: a graph that breaks after a day": (2, [0, 0], ["Nothing logged for 2 weeks"]),
    "looks: a small wobble stays small": (1, [0, 0], []), "looks: minutes a day, from 0": (0, [4, 1], ["30 min, 18 Dec", "35 min, 30 Dec"]),
    "looks: a run": (1, [0, 0], ["Goal 27:00", "31:00, 21 Nov"]), "cards: 8 bars with empty days": (0, [5, 1], ["3 days have nothing logged", "1 day may not be complete"]),
    "cards: 8 a goal with its way": (1, [0, 0], ["Goal 77 kg", "The way to 77 kg"]),
}


def dates(days, start="2026-12-"):
    return [[f"{start}{d:02}", n, "No figure" if n is None else f"{n} kg", f"{d} Dec"] for d, n in days]


def graph(points, **more):
    held = [n for _, n in points if n is not None]
    return one(picture={"kind": "line", "lines": [{"points": dates(points), "each": "day", "low": 0 if more.get("adds") else min(held), "high": max(held), "breaks": [], "adds": False, **more}]})


def test_a_line_is_lifted_at_each_break_and_what_adds_up_is_bars(deck):
    for (name, (stretches, columns, words)), frame in zip(LINES.items(), deck([ALL[n] for n in LINES]), strict=True):
        assert (frame.evaluate(STRETCHES), frame.evaluate(COLUMNS)) == (stretches, columns), name
        assert [w for w in words if w not in said(frame)] == [], name
        line = ALL[name]["parts"][0]["picture"]["lines"][0]
        assert count(frame, GRAPHS) == {"goals": int("goal" in line), "ways": int("plans" in line)}, name
        assert frame.locator(".plotted text").count() == 0


def test_the_pen_is_lifted_where_nobody_knows_and_one_day_alone_is_still_seen(deck):
    shapes = [([(1, 80), (2, 81), (3, 82)], {}, 1), ([(1, 80), (2, None), (3, 82)], {}, 2), ([(1, 80), (2, 81), (20, 82), (21, 83), (30, 80)], {"breaks": [{"after": 1, "words": "a"}, {"after": 3, "words": "b"}]}, 3)]
    for (points, more, stretches), frame in zip(shapes, deck([graph(p, **m) for p, m, _ in shapes]), strict=True):
        assert frame.evaluate(STRETCHES) == stretches, points
        assert all("h0" in run for run in frame.get_attribute(".run", "d").split("M")[1:])  # a stretch of 1 day is a dot


def test_the_ground_line_breaks_at_an_empty_day_and_not_at_a_day_that_was_not_handed_over(deck):
    floor = "() => document.querySelector('.floor').getAttribute('d').split('M').slice(1).map(x => x.split(/[ H]/).map(Number)).map(([a, , b]) => [a, b])"
    empty, apart = deck([graph([(1, 80), (2, None), (3, 70), (4, 90)], adds=True), graph([(1, 80), (3, 70), (4, 90), (9, 50)], adds=True)])
    gaps, whole = empty.evaluate(floor), apart.evaluate(floor)
    wide = empty.evaluate("document.querySelector('.plotted').clientWidth")
    assert [[pytest.approx(x, abs=1) for x in g] for g in ([0, wide / 4], [wide / 2, wide])] == gaps and len(whole) == 1


def week(kcal, **more):
    """A week of bars that ends today, with the weekday under each."""
    return graph(list(enumerate(kcal, 1)), adds=True, names=["Fri", "Sat", "Sun", "Mon", "Tue", "Wed", "Today"], **more)


@pytest.mark.parametrize("kcal, more, latest", [
    ((20, 21, 19, 22, 20, 21, 9), {"going": True}, 6), ((20, 21, 19, 22, 20, 9, 21), {"torn": [5]}, 6), ((20, 21, 19, 22, 20, 21, 9), {"torn": [6]}, 5),
    ((20, 21, 19, 22, 20, 9, None), {"torn": [5], "going": True}, 4), ((20, 21, 19, None, 20, 21, None), {"going": True}, 5), ((9, 8, 9, 7, 9, 8, 9), {"torn": [*range(7)]}, 6),
    ((20, 21, 19, 22, 20, 21, 9), {"torn": [6], "going": True}, 6)],
    ids=["today so far", "today is over", "the last in part", "today empty after a day in part", "today empty", "no day whole", "today in part"])
def test_gold_is_the_latest_day_that_counts_and_every_other_bar_is_as_the_days_before(deck, kcal, more, latest):
    frame = deck([week(kcal, **more)])[0]
    wide = frame.evaluate("document.querySelector('.plotted').clientWidth") / 7
    box = frame.evaluate("(b => [b.x, b.width])(document.querySelector('.column.now').getBBox())")
    assert int((box[0] + box[1] / 2) // wide) == latest and frame.evaluate(COLUMNS) == [sum(n is not None for n in kcal) - 1, 1]


def test_a_today_with_nothing_logged_is_an_empty_place_up_to_its_target_on_unbroken_ground(deck):
    """A day that was missed breaks the ground, and has no outline. Today breaks nothing until it is over."""
    days, aimed = (20, 21, 19, None, 20, 21, None), {"targets": [[23, "under"]] * 7, "high": 24}
    aim, no_aim, over = deck([week(days, going=True, **aimed), week(days, going=True), week(days, **aimed)])
    floor = "() => document.querySelector('.floor').getAttribute('d').split('M').slice(1).map(x => x.split(/[ H]/).map(Number)).map(([a, , b]) => [a, b])"
    wide = aim.evaluate("document.querySelector('.plotted').clientWidth")
    for frame, end in ((aim, wide), (no_aim, wide), (over, wide * 6 / 7)):
        assert [[pytest.approx(x, abs=1) for x in run] for run in ([0, wide * 3 / 7], [wide * 4 / 7, end])] == frame.evaluate(floor)
    assert [frame.get_attribute(".to-do", "d") or "" for frame in (no_aim, over)] == ["", ""]
    left, top, across, tall = aim.evaluate("(b => [b.x, b.y, b.width, b.height])(document.querySelector('.to-do').getBBox())")
    ground, line = (aim.evaluate(f"Number(document.querySelector('{of}').getAttribute('d').split(/[ H]/)[1])") for of in (".floor", ".target-line"))
    assert left > wide * 6 / 7 and left + across < wide and top == pytest.approx(line, abs=.2) and top + tall == pytest.approx(ground - 1, abs=.2)


# Of each bar of a graph, from the left: [its left, its right, the height of its 2 corners, its highest point, the lowest of its notches], and
# the line over it: [how high it stands, the dashes that are cut into a bar, the stretches of it between the bars, those over the bars].
DRAWN = """() => {
  const all = c => [...document.querySelectorAll(c)].flatMap(p => (p.getAttribute('d') ?? '').split('M').filter(Boolean)), numbers = d => d.match(/-?[\\d.]+/g).map(Number);
  const bars = all('.plotted .column').map(d => {
    const foot = numbers(d.split('V')[0]), torn = d.includes('L'), tops = torn ? [...d.matchAll(/L(-?[\\d.]+) (-?[\\d.]+)/g)].map(m => [+m[1], +m[2]]) : [];
    const corner = +d.match(/V(-?[\\d.]+)/)[1], ys = tops.map(t => t[1]);
    return [foot[0], torn ? Math.max(...tops.map(t => t[0])) : +d.match(/H(-?[\\d.]+)/)[1], corner, Math.min(corner, ...ys), Math.max(corner, ...ys)]; }).sort((a, b) => a[0] - b[0]);
  const flat = c => all(c).map(d => { const [x, y] = numbers(d), h = d.match(/([hH])(-?[\\d.]+)/); return [x, h[1] === 'h' ? x + +h[2] : +h[2], y]; });
  return { bars, cut: flat('.target-cut'), between: flat('.target-between'), over: flat('.target-line'), wide: document.querySelector('.plotted').clientWidth }; }"""


def against_100(numbers, side="reach", **more):
    """A graph of bars, each with 100 for its target."""
    high = max(104, *numbers)
    return graph(list(enumerate(numbers, 1)), adds=True, **{"high": high, "targets": [[100, side]] * len(numbers), **more})


@pytest.mark.parametrize("days", [7, 31])
def test_a_bar_that_reached_its_number_runs_through_its_line_and_one_that_did_not_stops_short(deck, days):
    """By 0, by a little and by a lot, and not by a little: each whole and torn. A torn one has all of its tear past the line."""
    given = ([100, 101, 150, 99, 100, 101, 99] * 5)[:days]
    held = deck([against_100(given, torn=[4, 5, 6])])[0].evaluate(DRAWN)
    line = held["over"][0][2]
    assert len(held["bars"]) == days
    for n, (sum_, (_, _, corner, top, notch)) in enumerate(zip(given, held["bars"], strict=True)):
        assert corner == top  # the 2 corners of a bar stand at its height, and a tear is cut down from it
        assert (notch > top) is (n in (4, 5, 6))
        assert notch <= line - 3 + .11 if sum_ >= 100 else top > line, (n, sum_)


@pytest.mark.parametrize("days", [7, 14, 28, 31])
@pytest.mark.parametrize("all_of_them", [False, True], ids=["some reached", "every day reached"])
def test_the_line_goes_on_across_the_graph_whatever_was_reached(deck, days, all_of_them):
    """Into a bar it is cut as dashes that fit whole, in its middle. A bar too thin for 1 stands before it. Between 2 such bars it is drawn."""
    given = [110 if all_of_them or n % 3 else 60 for n in range(days)]
    held = deck([against_100(given)])[0].evaluate(DRAWN)
    place, reached = held["wide"] / days, [bar for bar, sum_ in zip(held["bars"], given, strict=True) if sum_ >= 100]
    for left, right, *_ in reached:
        mine = [(a, b) for a, b, _ in held["cut"] if left <= a <= right]
        assert bool(mine) is (right - left >= 10) and all(b - a == pytest.approx(6, abs=.11) for a, b in mine)
        if mine:
            assert mine[0][0] - left == pytest.approx(right - mine[-1][1], abs=.25) and mine[0][0] - left >= 1.8
    drawn = sorted([(a, b) for a, b, _ in [*held["between"], *held["over"]]] + [(left, right) for left, right, *_ in reached])
    assert drawn[0][0] == pytest.approx(0, abs=.2) and max(b for _, b in drawn) == pytest.approx(held["wide"], abs=.2)
    assert all(b[0] - a[1] < .3 for a, b in zip(drawn, drawn[1:]))  # with the bars that stand through it, it has no hole
    assert len(held["between"]) == 2 * len(reached) and all(b - a <= place for a, b, _ in held["between"])


def test_a_tear_has_1_notch_at_the_least_on_a_bar_of_a_few_px_with_its_corners_at_its_height(deck):
    whole, torn = (deck([against_100([60] * 31, **more)])[0].evaluate(DRAWN)["bars"][3] for more in ({}, {"torn": [3]}))
    assert torn[1] - torn[0] < 14 and torn[2] == torn[3] == whole[2] and torn[4] - torn[2] == pytest.approx(6, abs=.11)


@pytest.mark.parametrize("days", [7, 31])
def test_a_bar_just_past_its_limit_has_room_for_its_stripes_and_for_its_tear(deck, days):
    held = deck([against_100(([101, 101, 100, 200] * 8)[:days], "under", torn=[1])])[0].evaluate(DRAWN)
    line, (whole, torn, met, far) = held["over"][0][2], held["bars"][:4]
    assert line - whole[3] == pytest.approx(8, abs=.11) and line - torn[3] == pytest.approx(14, abs=.11) and met[3] == pytest.approx(line, abs=.11) and line - far[3] > 20
    assert held["cut"] == held["between"] == []  # a limit is not a number to reach


def test_bars_stand_from_0_and_the_latest_is_told_apart(deck):
    frame = deck([graph([(1, 100), (2, 50), (3, 0), (4, 75)], adds=True)])[0]
    high = [e["height"] for e in frame.evaluate("() => ['.column:not(.now)', '.column.now'].map(c => (r => ({ height: r.height }))(document.querySelector(c).getBBox()))")]
    assert high[1] / high[0] == pytest.approx(.75, abs=.01) and frame.evaluate(COLUMNS) == [2, 1]  # a true 0 has its ground and no bar
    colours = frame.evaluate("() => ['.column:not(.now)', '.column.now'].map(c => getComputedStyle(document.querySelector(c)).fill)")
    assert len(set(colours)) == 2


@pytest.mark.parametrize("days, dots", [(range(1, 29, 3), True), (range(1, 29), True), (range(1, 32), False)], ids=["every third day", "28 days", "too many"])
def test_each_point_is_a_dot_where_there_is_room(deck, days, dots):
    given = [(d, 80 + d % 3) for d in days]
    if not dots:
        given = [(d, n) for d, n in given for _ in range(2)]  # 2 a day, which share the width of the day
    frame = deck([graph(given)])[0]
    assert len([x for x in (frame.get_attribute(".marks", "d") or "").split("M") if x]) == (len(given) if dots else 0)
    xs = [float(x.split(" ")[0]) for x in frame.get_attribute(".run", "d").replace("L", "M").split("M")[1:]]
    assert xs == sorted(xs) and len(set(xs)) == len(given)


def test_a_small_wobble_stays_small(deck):
    frame = deck([ALL["looks: a small wobble stays small"], graph([(1, 80), (2, 80.4), (3, 80), (4, 80.4)], low=75, high=85)])[1]
    assert frame.evaluate("document.querySelector('.run').getBBox().height") < 8


WAY = {"goal": {"number": 75, "words": "75 kg"}, "plans": [{"label": "The way to 75 kg", "points": [["2026-12-01", 84, "84 kg", "1 Dec"], ["2026-12-31", 75, "75 kg", "31 Dec"]]}], "low": 75, "high": 84}
RECORD = {"all along it": (1, 8, 15, 23, 31), "early": (1, 2, 3, 4, 5), "in the middle": (13, 14, 15, 16, 17), "late": (27, 28, 29, 30, 31), "all on 2 days": (30, 30, 30, 31, 31)}
# Each graph's 2 ends in words: how far the middle of each is from its own mark, how far that is where the card's edge and the other word
# allow no nearer, the room between the 2, and what they say. The first and the last mark are read off the line that is drawn.
ENDS = """() => [...document.querySelectorAll('.two-ends')].filter(e => e.getClientRects().length).map(e => {
  const svg = e.parentElement.querySelector('.plotted > svg').getBoundingClientRect(), row = e.getBoundingClientRect(), [a, b] = [...e.children].map(c => c.getBoundingClientRect());
  const across = [...e.parentElement.querySelector('.run').getAttribute('d').matchAll(/[ML]([\\d.]+)/g)].map(m => svg.left + +m[1]), gap = 14;
  const off = [a.left + a.width / 2 - across[0], b.left + b.width / 2 - across.at(-1)], least = [], beside = Math.abs(a.top - b.top) < 1;
  for (let l = row.left; l <= row.right - a.width - (beside ? gap + b.width : 0) + .01; l += .5) for (let r = beside ? l + a.width + gap : row.left; r <= row.right - b.width + .01; r += .5)
    { const d = Math.hypot(l + a.width / 2 - across[0], r + b.width / 2 - across.at(-1)); if (!(d > least[0])) least[0] = d; }
  return { far: Math.hypot(...off), least: least[0], beside, gap: b.left - a.right, inside: a.left >= row.left - .1 && b.right <= row.right + .1, words: [...e.children].map(c => c.innerText.replace(/\\u00a0/g, ' ')) }; })"""


@pytest.mark.parametrize("wide", [288, 320, 358])
@pytest.mark.parametrize("room", [{}, {"displayMode": "fullscreen"}], ids=["card", "full page"])
@pytest.mark.parametrize("way", [WAY, {}], ids=["with a way", "with none"])
def test_the_2_ends_in_words_stand_as_near_their_own_marks_as_the_edges_and_each_other_let_them(deck, way, room, wide):
    """A way to a goal starts before the record or ends after it, and the words stay with the record's own first and last mark."""
    some = {name: graph([(d, 84 - n) for n, d in enumerate(days)], **way) for name, days in RECORD.items()}
    for (name, days), frame in zip(RECORD.items(), deck(some.values(), "answer", wide, **room), strict=True):
        [ends] = frame.evaluate(ENDS)
        assert ends["words"] == [f"84 kg, {days[0]} Dec", f"80 kg, {days[-1]} Dec"], name
        assert ends["far"] <= ends["least"] + 1.5 and ends["inside"] and ends["beside"] and ends["gap"] >= 13.9, (name, ends)
        assert frame.evaluate(FAULTS) == [], name


def test_2_ends_too_long_for_1_line_stand_each_under_its_own_mark_on_2(deck):
    held = graph([(d, 80) for d in (13, 14, 15, 16, 17)], **WAY)
    for point in held["parts"][0]["picture"]["lines"][0]["points"]:
        point[3] = "28 December to 3 January"
    [ends] = deck([held], "answer", 288)[0].evaluate(ENDS)
    assert not ends["beside"] and ends["inside"] and ends["far"] <= ends["least"] + 1.5


@pytest.mark.parametrize("adds", [False, True], ids=["a line", "bars"])
def test_a_graph_is_read_by_mouse_finger_and_keys_and_the_large_figure_stays(deck, adds):
    frame = deck([graph([(1, 80), (2, None), (3, 85), (12, 90)], adds=adds)])[0]
    on, tall, text = frame.locator("[role=slider]"), deck.tall[0], said(frame)
    at = lambda: on.get_attribute("aria-valuetext").replace("\u00a0", " ")
    rest, box = at(), on.bounding_box()
    assert rest == "A thing: 90 kg, 12 Dec"
    on.focus(); deck.tab.keyboard.press("Home")
    assert at() == "80 kg, 1 Dec" and said(frame, ".told-point") == "80 kg 1 Dec"
    deck.tab.keyboard.press("ArrowRight")
    assert at() == "No figure, 2 Dec" and frame.evaluate(FAULTS) == []
    deck.tab.keyboard.press("Escape")
    assert at() == rest and said(frame) == text
    deck.tab.mouse.move(box["x"] + box["width"] - 4, box["y"] + 20)
    assert at() == "90 kg, 12 Dec" and said(frame, "[data-place=answer]") == "12 kg"
    deck.tab.mouse.move(1, 899)
    assert at() == rest and frame.evaluate("Math.ceil(document.getElementById('root').getBoundingClientRect().height)") == tall


def test_all_graphs_of_a_card_read_the_same_day(deck):
    first, second = graph([(1, 80), (5, 85), (12, 90)]), graph([(2, 60), (6, 61), (12, 62)])
    frame = deck([{"parts": [first["parts"][0], {**second["parts"][0], "id": "y"}], "lines": []}])[0]
    frame.locator("[role=slider]").first.focus(); deck.tab.keyboard.press("Home")
    assert [" ".join(t.replace("\u00a0", " ").split()) for t in frame.locator(".told-point").all_inner_texts()] == ["80 kg 1 Dec", "60 kg 2 Dec"]
    deck.tab.keyboard.press("Escape")
    assert not any(frame.locator(".told-point").nth(i).is_visible() for i in (0, 1))


# ================================================================ a question's card

def asked(*parts, title="", over="12w"):
    """The card of an answer on these things, as it is handed over."""
    return {"parts": [part(**p) for p in parts], "lines": [], **({"title": title} if title else {}), "view": "", "ask": {"show": [p["id"] for p in parts], "over": over}}


def thing(name, points=((1, 80), (3, 81), (5, 82), (8, 83), (12, 84)), **more):
    return {"id": name.lower(), "name": name, "answer": {"words": f"{points[-1][1]} kg"}, "compared": [{"kind": "since", "words": f"{name} is up"}],
            "picture": graph(points)["parts"][0]["picture"], **more}


def test_in_a_chat_1_picture_is_drawn_and_each_thing_after_it_is_a_row(deck):
    card = asked({"id": "a", "name": "In words"}, thing("Weight"), thing("Bench", next=[{"kind": "goal", "words": "5 kg to go"}], note="A new best"), {"id": "p", "name": "Protein"}, title="4 things")
    frame = deck([card], "answer")[0]
    assert frame.locator(".plotted").count() == 1 and frame.locator(".in-brief").count() == 2 and frame.locator("[data-place=answer]").count() == 2
    assert said(frame, "[data-id=bench]") == "Bench 84 kg Bench is up. 5 kg to go. A new best"
    whole = deck([card], "answer", wide=760, displayMode="fullscreen")[0]
    assert whole.locator(".plotted").count() == 2 and whole.locator(".in-brief").count() == 0 and whole.evaluate(FAULTS) == []


@pytest.mark.parametrize("title, over", [("4 things", True), ("Weight", False), ("Weight, with goals", False)])
def test_a_title_stands_over_several_things_where_it_says_more_than_the_first(deck, title, over):
    several, alone = deck([asked(thing("Weight"), thing("Bench"), title=title), asked(thing("Weight"), title=title)], "answer")
    assert several.locator("h2").count() == int(over) and alone.locator("h2").count() == 0


def test_with_very_little_room_the_graph_of_1_thing_gives_way_to_its_figure(deck):
    card = asked(thing("Weight", next=[{"kind": "goal", "words": "5 kg to go"}]))
    roomy, tight = deck([card], "answer")[0], None
    high = deck.tall[0]
    assert roomy.locator(".plotted").count() == 1 and high > 260
    tight = deck([card], "answer", containerDimensions={"maxHeight": 240})[0]
    assert tight.locator(".plotted").count() == 0 and deck.tall[0] <= 240
    assert said(tight).startswith("Weight 84 kg Weight is up 5 kg to go")


def test_the_buttons_stand_beside_the_last_words_where_those_leave_room(deck):
    short, long = deck([asked({"id": "a", "name": "A", "next": [{"kind": "goal", "words": w}]}) for w in ("2 kg to go", "12.5 kg to go by the end of February")], "answer")
    beside = "() => document.querySelector('.foot').getBoundingClientRect().top < document.querySelector('.things').getBoundingClientRect().bottom"
    assert [f.evaluate(beside) for f in (short, long)] == [True, False] and short.evaluate(FAULTS) == long.evaluate(FAULTS) == []


TIMES = [["1w", "1 week"], ["4w", "4 weeks"], ["12w", "12 weeks"], ["1y", "1 year"], ["all", "All"]]


def timed(name, times=TIMES, chosen="12w", points=((1, 80), (3, 81), (5, 82), (8, 83), (12, 84)), **more):
    held = thing(name, points, **more)
    return {**held, "picture": {**held["picture"], "periods": {"list": times, "chosen": chosen}}}


@pytest.mark.parametrize("wide", [288, 320, 358, 760])
def test_the_periods_are_1_row_of_buttons_each_with_room_for_a_finger(deck, wide):
    few = [TIMES[2], TIMES[3]]
    for frame, times, chosen in zip(deck([asked(timed("Weight")), asked(timed("Weight", few, None))], "answer", wide), (TIMES, few), ("12 weeks", None), strict=True):
        buttons = frame.locator(".periods button")
        at = buttons.evaluate_all("all => all.map(e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })")
        assert buttons.evaluate_all("all => all.map(e => e.ariaLabel)") == [name for _, name in times]
        assert len({y for _, y, _, _ in at}) == 1 and all(w >= 44 and h >= 44 for _, _, w, h in at)
        assert all(b[0] - a[0] - a[2] >= 3.9 for a, b in zip(at, at[1:]))
        assert buttons.evaluate_all("all => all.filter(e => e.ariaPressed === 'true').map(e => e.ariaLabel)") == ([chosen] if chosen else [])
        words = [w.strip() for w in buttons.all_inner_texts()]
        assert words in ([name for _, name in times], [name if len(id) == len(name) else id.upper() for id, name in times])  # all in full, or all cut short
        assert frame.evaluate("document.querySelector('.periods').parentElement.dataset.place") == "picture"
        assert frame.evaluate("document.querySelector('.foot').getBoundingClientRect().top - document.querySelector('.periods').getBoundingClientRect().bottom") >= -8
        assert frame.evaluate(FAULTS) == []


def test_the_chosen_period_is_told_by_a_line_and_not_by_its_colour_alone(deck):
    lined = deck([asked(timed("Weight"))], "answer")[0].locator(".periods button").evaluate_all(
        "all => all.map(e => getComputedStyle([...e.children].find(x => x.offsetWidth)).borderBottomColor !== 'rgba(0, 0, 0, 0)')")
    assert lined == [name == "12 weeks" for _, name in TIMES]


def test_1_row_of_periods_stands_under_the_first_graph_and_where_the_graph_had_no_room(deck):
    whole = deck([asked(timed("Weight"), timed("Bench"))], "answer", 760, displayMode="fullscreen")[0]
    assert whole.locator(".periods").count() == 1 and whole.locator("[data-id=weight] .periods").count() == 1
    tight = deck([asked(timed("Weight"))], "answer", containerDimensions={"maxHeight": 260})[0]
    assert tight.locator(".plotted").count() == 0 and tight.locator("[data-place=picture] > .periods button").count() == 5


def test_a_period_is_asked_for_by_the_answer_s_own_names_and_the_hand_stays_on_its_button(draw):  # noqa: F811
    frame, year = draw({"card": asked(timed("Weight"))}), asked(timed("Weight", chosen="1y", points=((1, 60), (12, 84))), over="1y")
    draw.page.evaluate("r => { next = r }", {"structuredContent": {"summary": "Up 24 kg."}, "_meta": {cards.KEY: {"card": year}}})
    frame.focus("[aria-label='1 year']")
    draw.page.keyboard.press("Enter")
    frame.wait_for_selector("[aria-label='1 year'][aria-pressed=true]")
    asks, told = draw.page.evaluate("heard")
    assert asks == {"name": "get_figures", "arguments": {"show": ["weight"], "over": "1y"}} and told.endswith("It now shows: Weight. Up 24 kg.")
    assert "60 kg, 1 Dec" in said(frame, ".two-ends") and frame.evaluate("document.activeElement.ariaLabel") == "1 year"
    draw.page.evaluate("next = null")
    frame.click("[aria-label='1 week']")
    frame.wait_for_selector("[role=status]")
    assert frame.get_attribute("[aria-pressed=true]", "aria-label") == "1 year" and "60 kg, 1 Dec" in said(frame, ".two-ends")


def test_a_graph_glides_to_its_new_figures_and_rests_on_them(chromium):
    tab = chromium.new_page(viewport={"width": 358, "height": 900}, reduced_motion="no-preference")
    tab.evaluate(CHAT, [cards.ANSWER_PAGE, {"content": [], "_meta": {cards.KEY: {"card": asked(timed("Weight"))}}}, {"serverTools": {}}, None])
    then = asked(timed("Weight", chosen="1y", points=((1, 60), (3, 81), (5, 82), (8, 83), (12, 84))))
    tab.evaluate("r => { next = r }", {"_meta": {cards.KEY: {"card": then}}})
    seen, words = tab.frames[-1].evaluate("""async () => {
      const at = () => document.querySelector('.run').getAttribute('d'), all = [at()], words = new Set();
      document.querySelector("[aria-label='1 year']").click();
      for (const end = performance.now() + 1500; performance.now() < end;) {
        await new Promise(requestAnimationFrame);
        if (all.at(-1) !== at()) all.push(at());
        words.add(document.querySelector('[data-place=answer]').innerText);
      }
      return [all, [...words]]; }""")
    assert len(seen) > 5 and len(words) == 1  # the line moves, and no figure is counted up or hidden on the way
    tab.evaluate(CHAT, [cards.ANSWER_PAGE, {"content": [], "_meta": {cards.KEY: {"card": then}}}, {"serverTools": {}}, None])
    assert tab.frames[-1].get_attribute(".run", "d") == seen[-1]
    tab.close()


def test_the_last_sessions_of_a_lift_are_rows_of_blocks_between_its_words_and_its_graph(deck):
    card = {**ALL["cards: 8 one lift"], "ask": {"show": ["lift:bench-press"], "over": "12w"}}
    frame = deck([card], "answer")[0]
    rows, given = frame.locator(".last-time").all(), [c for c in card["parts"][0]["compared"] if c["kind"] == "session"]
    assert len(rows) == len(given) == 3 and frame.locator("[data-place=compared] > li").last.evaluate("e => e.matches('.last-times')")
    for row, c in zip(rows, given, strict=True):
        assert c["words"] not in said(frame) and row.inner_text().replace("\u00a0", " ").startswith(c["when"])
        assert row.locator(".sets").get_attribute("aria-label").replace("\u00a0", " ") == c["text"]
        boxes = row.locator(".done").evaluate_all("all => all.map(e => { const r = e.getBoundingClientRect(); return [r.width, r.height, getComputedStyle(e).backgroundColor]; })")
        assert len(boxes) == sum(len(b.get("steps") or [0]) for b in c["blocks"]) and all(w >= 30 and h <= 28 for w, h, _ in boxes) and len({x for *_, x in boxes}) == 1
    assert len({row.locator(".sets").bounding_box()["x"] for row in rows}) == 1  # under each other, whatever the day and the weight


def logged(id, name):
    return {"id": id, "name": name, "now": {"words": "1 kg"}}


def test_change_offers_the_rows_of_how_you_are_doing_by_their_ids(draw):  # noqa: F811
    doing = asked({"id": "trends", "name": "How you are doing", "compared": [logged("weight", "Weight"), logged("goal:4", "A goal of no thing"), {"kind": "more", "count": 1, "rows": [logged("lift:squat", "Squat")]}]})
    frame = draw({"nothing": False, "card": asked(thing("Weight"))})
    draw.page.evaluate("r => { next = r }", {"_meta": {cards.KEY: {"card": doing}}})
    frame.click("text=Change")
    frame.wait_for_selector(".to-add button")
    assert frame.locator(".to-add button").all_inner_texts() == ["Squat"] and frame.locator(".take-off").count() == 0  # 1 thing alone is not taken off
    draw.page.evaluate("r => { next = r }", {"structuredContent": {"summary": "Both are up."}, "_meta": {cards.KEY: {"card": asked(thing("Weight"), {**thing("Squat"), "id": "lift:squat"})}}})
    frame.click(".to-add button")
    frame.wait_for_selector("[data-id='lift:squat']")
    *asks, told = draw.page.evaluate("heard")
    assert asks == [{"name": "get_figures", "arguments": {"show": ["trends"]}}, {"name": "get_figures", "arguments": {"show": ["weight", "lift:squat"], "over": "12w"}}]
    assert told.endswith("It now shows: Weight, Squat. Both are up.")
    frame.click("[aria-label='Take off Weight']")
    frame.wait_for_selector("[data-id=weight]", state="detached")
    assert frame.locator(".to-add button").all_inner_texts() == ["Weight"] and frame.locator(".plotted").count() == 1  # the next has the picture now
    frame.click(".to-add button")
    frame.wait_for_selector("[data-id=weight]")
    assert len([x for x in draw.page.evaluate("heard") if isinstance(x, dict)]) == 2  # it was there, and is not asked for again


def test_what_does_not_come_leaves_the_card_as_it_was_and_says_so(draw):  # noqa: F811
    frame = draw({"card": asked(thing("Weight"), thing("Bench"))})
    draw.page.evaluate("r => { next = r }", {"_meta": {cards.KEY: {"card": asked({"id": "trends", "name": "x", "compared": [logged("food", "Food")]})}}})
    frame.click("text=Change")
    frame.wait_for_selector(".to-add button")
    draw.page.evaluate("next = null")
    before = said(frame, ".things")
    frame.click(".to-add button")
    frame.wait_for_selector("[role=status]")
    assert said(frame, "[role=status]") == "That did not come through. Ask in the chat" and said(frame, ".things") == before


def test_an_app_that_lets_a_card_ask_nothing_has_no_button_to_change_it(draw):  # noqa: F811
    assert draw({"card": asked(thing("Weight"))}, can={}).query_selector("button") is None
    nothing_to_ask = asked(thing("Weight")) | {"ask": {"show": [], "over": None}}
    assert draw({"card": nothing_to_ask}).query_selector("button") is None


# ================================================================ a way to a goal, groups, entries and the body

@pytest.mark.parametrize("start, now, goal, done", [(80, 78, 77, 2 / 3), (87.5, 87.5, 100, 0), (87.5, 85, 100, 0), (80, 76, 77, 1), (77, 77, 77, 1)],
                         ids=["on the way", "nothing yet", "the other way", "past it", "all in one place"])
def test_the_way_to_a_goal_is_a_bar_filled_as_far_as_it_is_done_with_its_mark_at_the_end(deck, start, now, goal, done):
    frame = deck([one(picture={"kind": "path", "start": start, "now": now, "goal": goal})])[0]
    way = frame.locator(".meter").evaluate("e => ({ wide: e.clientWidth, mark: getComputedStyle(e, '::after').left, parts: [...e.children].map(x => [x.className, x.getBoundingClientRect().width]) })")
    filled = sum(w for name, w in way["parts"] if name == "added")
    assert filled / way["wide"] == pytest.approx(done, abs=.01) and float(way["mark"][:-2]) == pytest.approx(way["wide"], abs=2)
    assert frame.evaluate(FAULTS) == []


def test_groups_are_as_long_as_they_are_of_the_largest_and_one_nobody_knows_has_no_bar(deck):
    rows = [{"name": "Monday", "number": 1500, "words": "1,500 kcal"}, {"name": "Tuesday", "number": None, "words": "too few days to average"}, {"name": "Sunday", "number": 2000, "words": "2,000 kcal"}, {"name": "Friday", "number": 0, "words": "0 kcal"}]
    for frame in deck([asked({"id": "a", "name": "Food by weekday", "picture": {"kind": "amounts", "rows": rows}})] * 2, "answer"):
        items = frame.locator(".amounts > li").all()
        assert [said_of.inner_text().split("\n")[0] for said_of in items] == [r["name"] for r in rows]  # in the answer's order
        long = [item.locator(".as-long").bounding_box()["width"] if item.locator(".as-long").count() else 0 for item in items]
        assert long[0] / long[2] == pytest.approx(.75, abs=.01) and long[1] == long[3] == 0 and all(r["words"] in said(frame) for r in rows)


def test_entries_are_a_line_of_words_each(deck):
    rows = ["12 Dec: left knee, 2 days", BAD]
    frame = deck([one(picture={"kind": "list", "rows": rows})])[0]
    assert [t.replace("\u00a0", " ") for t in frame.locator(".entries > li").all_inner_texts()] == rows and frame.query_selector("img") is None


NAMES = ("chest", "shoulders", "biceps", "triceps", "forearms", "abdominals", "quadriceps", "adductors", "abductors", "glutes", "hamstrings", "calves", "lower back", "lats", "middle back", "traps", "neck")
BODY = {"kind": "body", "muscles": {"biceps": ["Biceps: 16.5 sets", 3], "chest": ["Chest: 9 sets", 2], "calves": ["Calves: 4.5 sets", 1], **{n: [f"{n.capitalize()}: none", 0] for n in NAMES if n not in ("biceps", "chest", "calves")}},
        "shades": [[0, "none"], [1, "0.5 to 5.5 sets"], [2, "6 to 11 sets"], [3, "11.5 to 16.5 sets"]]}


def test_the_body_has_a_shade_for_how_much_and_the_words_of_each_muscle(deck):
    body = {"id": "muscles", "name": "Muscles", "answer": {"words": "Biceps: 16.5 sets"}, "picture": BODY}
    frame, behind = deck([asked(body), asked(thing("Weight"), body)], "answer")
    fill = "n => getComputedStyle(document.querySelector(`[data-m=\"${n}\"] path`)).fill"
    assert len({frame.evaluate(fill, n) for n in ("biceps", "chest", "calves", "neck")}) == 4 and frame.locator(".shades > span").count() == 4
    assert frame.evaluate("document.querySelector('.body').closest('[data-place]').dataset.place") == "picture" and frame.evaluate(FAULTS) == []
    assert said(frame, ".pick") == "Biceps: 16.5 sets"  # at rest the one with the most
    frame.click("[aria-label='Next muscle']")
    assert said(frame, ".pick") == "Triceps: none"
    frame.focus("svg.body"); deck.tab.keyboard.press("Home")
    assert said(frame, ".pick") == "Chest: 9 sets" and frame.get_attribute("svg.body", "aria-valuetext") == "Chest: 9 sets"
    assert behind.locator("svg.body").count() == 0 and said(behind, "[data-id=muscles]") == "Muscles Biceps: 16.5 sets"


# ================================================================ the dial, for who chose one

ROUND = {"look": {"chart": "dial"}}
AT = """share => { // what of the dial is drawn on top at a share of its way, its goal at 5 sixths, in the middle of the band
  const at = (-200 + share * 220) * Math.PI / 180, dial = document.querySelector('.round svg'), p = new DOMPoint(100 + 82 * Math.cos(at), 100 + 82 * Math.sin(at));
  return [...dial.querySelectorAll('.way-round, .earlier, .added')].filter(e => e.isPointInFill(p)).at(-1)?.classList[0]; }"""


def test_a_dial_is_for_the_calories_alone_and_only_where_they_have_a_target(deck):
    rows = [row("Protein", 100, 60, 130, "reach"), row(), row("Water", 500, 0, 2000, "reach")]
    unknown = {**row(), "day": {"value": None, "unit": "kcal", "words": "not known", "estimated": 0, "without": 1, "of": 1}}
    shapes = [day_of(*rows) | ROUND, day_of(*rows), day_of(rows[0], rows[2]) | ROUND, day_of({k: v for k, v in row().items() if k not in ("target", "side")}) | ROUND, day_of(unknown) | ROUND]
    frames = deck(shapes)
    assert [(f.locator(".round svg").count(), f.locator(".meter").count()) for f in frames] == [(1, 2), (0, 3), (0, 2), (0, 0), (0, 0)]
    assert frames[0].eval_on_selector_all(".count", "all => all.map(e => e.matches('.round'))") == [False, True, False]  # it stands where its row stands
    assert said(frames[0], ".round") == "1,000 of at most 2,000 kcal"


def test_a_dial_is_as_long_as_the_day_and_its_mark_stands_at_5_sixths(deck):
    cases = [(row(), {.2: "earlier", .3: "added", .45: "way-round", .9: "way-round"}), (row(day=2200, before=1500), {.6: "earlier", .7: "added", .9: "added", .95: "way-round"}),
             (row(day=9000, before=2100), {.85: "earlier", .95: "added", .999: "added"}), (row(day=0, before=0), {.01: "way-round"})]
    for (given, places_), frame in zip(cases, deck([day_of(c[0]) | ROUND for c in cases]), strict=True):
        assert {share: frame.evaluate(AT, share) for share in places_} == places_, given
        assert frame.evaluate(FAULTS) == []
    mark = "() => { const p = document.querySelector('.target-at'), a = p.getPointAtLength(0); return (Math.atan2(a.y - 100, a.x - 100) * 180 / Math.PI + 200) / 220; }"
    assert deck([day_of(row()) | ROUND])[0].evaluate(mark) == pytest.approx(5 / 6, abs=.002)


def test_past_a_limit_a_dial_has_the_stripes_of_a_bar_and_no_red(deck):
    shapes = [row(), row(day=2300, before=1500), row(day=2300, before=2200), row(day=2300, before=1500, side="reach"), row(day=1500, before=600, without=1)]
    frames = deck([day_of(s) | ROUND for s in shapes])
    assert [f.locator(".round .stripes").count() for f in frames] == [0, 1, 2, 0, 0] and [f.locator(".round .torn").count() for f in frames] == [0, 0, 0, 0, 1]
    for frame in frames:
        assert "229, 73, 45" not in str(frame.eval_on_selector_all(".round path", "all => all.map(e => [getComputedStyle(e).fill, getComputedStyle(e).stroke])"))
    assert frames[1].eval_on_selector(".stripes", "e => getComputedStyle(e).strokeDasharray") != "none"


def test_a_dial_that_is_touched_tells_its_meals_and_nothing_moves(deck):
    frame = deck([ALL["cards: 1 meal"] | ROUND])[0]
    tall, dial, told = deck.tall[0], frame.locator(".round [role=slider]"), frame.locator(".round .told-over")
    assert dial.get_attribute("aria-valuetext").replace("\u00a0", " ") == "Calories: 2,000 kcal of at most 2,300 kcal" and not told.is_visible()
    box = dial.bounding_box()
    deck.tab.mouse.move(box["x"] + 16, box["y"] + box["height"] - 12)  # where the day starts, at the foot on the left
    first = frame.locator(".round .touched-arc").get_attribute("d")
    assert told.inner_text().startswith("Breakfast") and told.bounding_box()["y"] >= frame.locator(".panel").bounding_box()["y"]
    deck.tab.mouse.move(box["x"] + box["width"] - 16, box["y"] + box["height"] - 12)  # and past its end, on the right
    assert told.inner_text().startswith("This dinner") and frame.locator(".round .touched-arc").get_attribute("d") != first
    assert frame.evaluate("Math.ceil(document.getElementById('root').getBoundingClientRect().height)") == tall


# ================================================================ what both cards do, whatever they draw

STANDARD = {"mine": "rgb(255, 199, 56)", "before": "rgb(50, 112, 213)"}
GREEN = {"names": look.names("#2ec27e")}
WORN = """() => ({ mine: getComputedStyle(document.querySelector('.meter > .added')).backgroundColor, before: getComputedStyle(document.querySelector('.meter > .earlier')).backgroundColor })"""


@pytest.mark.parametrize("page", PAGES)
def test_a_card_is_in_1_font_with_no_small_word_and_asks_for_its_own_height(deck, page):
    """What a set's figure is cut to is by the height of its block, and no word."""
    small = """[...document.querySelectorAll('#root *')].filter(e => !e.closest('.done') && e.getClientRects().length && [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim()))
        .map(e => getComputedStyle(e)).filter(s => parseFloat(s.fontSize) < 16 || !s.fontFamily.startsWith('"Bebas Neue"')).length"""
    some = [ALL[n] for n in ("cards: 1 meal", "cards: 8 one lift", "looks: a graph with a break", "looks: 5 periods", "cards: 2 a workout of 7 lifts")]
    for frame, tall in zip(deck(some, page), deck.tall, strict=True):
        assert frame.evaluate("document.fonts.size") == 1 and frame.evaluate(f"document.fonts.check('20px \"{cards.FONT}\"')")
        assert frame.evaluate(small) == 0 and tall == frame.evaluate("Math.ceil(document.getElementById('root').getBoundingClientRect().height)")


@pytest.mark.parametrize("page", PAGES)
def test_what_a_person_typed_stays_inside_on_both_cards(deck, page):
    long = BAD + " " + "long" * 30
    card = {**asked({**thing("Weight"), "name": long, "note": long, "next": [{"kind": "ask", "words": long}]}), "title": long}
    frame = deck([card], page)[0]
    assert said(frame).count(long) == 3 and frame.query_selector("img") is None and frame.title() == "Spotter" and frame.evaluate(FAULTS) == []


@pytest.mark.parametrize("page", PAGES)
def test_a_picked_colour_is_on_both_cards_and_no_choice_leaves_them(deck, page):
    plain, worn = deck([day_of(row()), day_of(row()) | {"look": GREEN}], page)
    assert plain.evaluate(WORN) == STANDARD
    seen = worn.evaluate(WORN)
    assert seen["mine"] == "rgb(46, 194, 126)" and seen["before"] not in (STANDARD["before"], seen["mine"])


def test_a_colour_stays_while_the_card_asks_for_another_time(draw):  # noqa: F811
    colour = "getComputedStyle(document.querySelector('.run')).stroke"
    standard = draw({"card": asked(timed("Weight"))}).evaluate(colour)
    frame = draw({"card": asked(timed("Weight")) | {"look": GREEN}})
    draw.page.evaluate("r => { next = r }", {"_meta": {cards.KEY: {"card": asked(timed("Weight", chosen="1y"), over="1y") | {"look": GREEN}}}})
    before = frame.evaluate(colour)
    frame.click("[aria-label='1 year']")
    frame.wait_for_selector("[aria-label='1 year'][aria-pressed=true]")
    assert before == frame.evaluate(colour) != standard


@pytest.mark.parametrize("off", [{"nothing": True}, {"card": {"nothing": True}}], ids=["outside", "inside"])
def test_a_card_that_is_up_stays_when_cards_were_turned_off_since(draw, off):  # noqa: F811
    frame = draw({"card": asked(timed("Weight"), thing("Bench"))})
    before = said(frame, ".things")
    draw.page.evaluate("r => { next = r }", {"_meta": {cards.KEY: off}})
    frame.click("[aria-label='4 weeks']")
    frame.wait_for_selector("[role=status]")
    assert said(frame, ".things") == before and frame.locator("[data-id]").count() == 2


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("off", [{"nothing": True}, {"card": {"nothing": True}}], ids=["outside", "inside"])
def test_nothing_to_draw_asks_for_1_and_then_for_no_height(chromium, page, off):
    tab, faults = chromium.new_page(viewport={"width": 358, "height": 900}), []
    tab.on("pageerror", lambda e: faults.append(str(e)))
    tab.evaluate(CHAT, [PAGES[page], {"content": [], "structuredContent": {"summary": "Logged."}, "_meta": {cards.KEY: off}}, {}, None])
    first = tab.evaluate("height")
    tab.wait_for_timeout(1700)  # past the wait for the letters, after which a card would be there
    assert (first, tab.evaluate("height")) == (1, 0) and tab.frames[-1].evaluate("document.getElementById('root').childElementCount") == 0 and faults == []
    tab.close()


@pytest.mark.parametrize("page, answer, words", [
    ("log", {"structuredContent": {"summary": "Weigh-in 80 kg on Mon 28 Dec. More."}}, "Logged Weigh-in 80 kg on Mon 28 Dec"),
    ("log", {"structuredContent": {"error": "invalid"}, "isError": True}, "One try did not go in Nothing from that try was saved"), ("log", {}, "Logged"),
    ("log", {"structuredContent": {"summary": "Bench Press, 3 sets. More."}, "_meta": {"spotter/card": {"tiles": [{"name": "Bench Press", "big": "80 kg"}]}}},
     "Logged Bench Press, 3 sets"),
    ("log", {"structuredContent": {"summary": "Thu 17 Dec. Dinner: Salmon, 450 kcal, 2.5 fillets. Day total 700 kcal."}}, "Logged Thu 17 Dec. Dinner: Salmon, 450 kcal, 2.5 fillets"),
    ("answer", {"structuredContent": {"summary": "No food logged yet. More."}}, "No food logged yet"),
    ("answer", {"isError": True}, "Not read. The chat says why"),
    ("answer", {"structuredContent": {"summary": "Up 2 kg since 3 Dec. More."}, "_meta": {"spotter/card": {"title": "Weight", "parts": [{"kind": "line"}]}}},
     "Up 2 kg since 3 Dec")],
    ids=["a log", "a refusal", "nothing at all", "a log in an old chat", "a log that begins with its day", "a question", "a question that was not read", "a question in an old chat"])
def test_an_answer_with_no_card_by_its_places_is_its_first_sentence(chromium, page, answer, words):
    """An app that keeps the figures back, and a card of a chat from before the places."""
    tab = chromium.new_page(viewport={"width": 358, "height": 900}, reduced_motion="reduce")
    tab.evaluate(CHAT, [PAGES[page], {"content": [], **answer}, {}, None])
    assert said(tab.frames[-1]) == words and tab.frames[-1].evaluate(FAULTS) == []
    tab.close()


@pytest.mark.parametrize("steps, same", [([["8", 80], ["3", 80]], True), ([["8", 0], ["4", 0]], True), ([["8", -20], ["4", -25]], False), ([["8", 0], ["4", -20]], False)],
                         ids=["rest-pause", "no weight", "more help", "help after none"])
def test_a_step_is_as_high_as_its_weight(deck, steps, same):
    first, then = deck([workout(lift({**DROP, "under": "", "steps": steps}))])[0].eval_on_selector_all(".stair .done", "all => all.map(e => e.getBoundingClientRect().height)")
    assert (first == then) == same and first >= then >= 18


def test_the_large_figure_is_the_latest_whatever_the_line_is_of(deck):
    """A line of each week's average ends on an average, and the weigh-in stays the answer."""
    weekly = thing("Weight", ((1, 81), (8, 80)), answer={"words": "79.4 kg"})
    weekly["picture"]["lines"][0]["by"] = "Average of each week"
    frame = deck([asked(weekly)], "answer")[0]
    on = frame.locator("[role=slider]")
    assert said(frame, "[data-place=answer]") == "79.4 kg" and "Average of each week" in said(frame)
    on.focus(); deck.tab.keyboard.press("Home")
    assert said(frame, ".told-point") == "81 kg 1 Dec" and said(frame, "[data-place=answer]") == "79.4 kg"


def test_a_lift_with_no_line_yet_has_its_figure_and_sessions_and_no_graph(deck):
    held = ALL["cards: 8 one lift"]["parts"][0]
    frame = deck([{**ALL["cards: 8 one lift"], "ask": {"show": ["lift:bench-press"], "over": "12w"}, "parts": [{k: v for k, v in held.items() if k != "picture"}]}], "answer")[0]
    assert frame.locator(".plotted, [data-place=picture]").count() == 0 and frame.locator(".last-time").count() == 3 and said(frame, "[data-place=answer]") == held["answer"]["words"]


@pytest.mark.parametrize("card, of", [(lambda: graph([(1, 80), (3, 85), (12, 90)]), "a line"), (lambda: graph([(1, 80), (3, 85), (12, 90)], adds=True), "bars"),
                                      (lambda: ALL["cards: 1 meal"], "a day"), (lambda: ALL["cards: 1 meal"] | ROUND, "a dial")], ids=["a line", "bars", "a day", "a dial"])
def test_a_finger_reads_a_graph_and_the_same_tap_again_lets_it_go(chromium, card, of):
    tab = chromium.new_page(viewport={"width": 358, "height": 900}, reduced_motion="reduce", has_touch=True)
    tab.evaluate(CHAT, [cards.PAGE, {"content": [], "_meta": {cards.KEY: {"card": card()}}}, {}, None])
    on = tab.frames[-1].locator("[role=slider]").first
    rest, box, at = on.get_attribute("aria-valuetext"), on.bounding_box(), lambda: on.get_attribute("aria-valuetext")
    spot = box["x"] + 16, box["y"] + box["height"] - 14
    tab.touchscreen.tap(*spot)
    read = at()
    tab.touchscreen.tap(*spot)
    assert read != rest and at() == rest, of
    tab.mouse.click(*spot); tab.mouse.move(1, 1)  # a press keeps what it reads
    assert at() == read
    tab.mouse.click(*spot); tab.mouse.move(1, 1)
    assert at() == rest
    assert set(tab.frames[-1].eval_on_selector_all("[role=slider]", "all => all.map(e => getComputedStyle(e).touchAction)")) == {"pan-y"}
    tab.close()


def test_a_tap_and_a_thing_added_send_a_pass_back_as_it_was(draw):  # noqa: F811
    """A name the card was given goes back letter for letter, with the pass on it (app/services/by_name.py), and is on no card and told to nobody."""
    held = [f"weight{by_name.PASS}weight~{'0f' * 32}"]
    of = lambda over, *more: {"card": asked(timed("Weight", chosen=over), *more, over=over) | {"ask": {"show": [*held, *(m["id"] for m in more)], "over": over}}}
    frame = draw(of("12w"))
    draw.page.evaluate("r => { next = r }", {"structuredContent": {"summary": "Up 1 kg."}, "_meta": {cards.KEY: of("1y")}})
    frame.click("[aria-label='1 year']")
    frame.wait_for_selector("[aria-label='1 year'][aria-pressed=true]")
    draw.page.evaluate("r => { next = r }", {"_meta": {cards.KEY: {"card": asked({"id": "trends", "name": "How", "compared": [logged("food", "Food")]})}}})
    frame.click("text=Change")
    frame.wait_for_selector(".to-add button")
    draw.page.evaluate("r => { next = r }", {"_meta": {cards.KEY: of("1y", thing("Food"))}})
    frame.click(".to-add button")
    frame.wait_for_selector("[data-id=food]")
    heard = draw.page.evaluate("heard")
    assert [one["arguments"] for one in heard if isinstance(one, dict)] == [{"show": held, "over": "1y"}, {"show": ["trends"]}, {"show": [*held, "food"], "over": "1y"}]
    assert not any(by_name.PASS in one for one in heard if isinstance(one, str)) and by_name.PASS.strip() not in frame.text_content("article")


def test_a_goal_among_others_says_what_it_is_and_how_far(deck):
    rows = [{"id": "weight", "name": "Weight", "now": {"value": 79, "unit": "kg", "words": "79 kg"}, "left": {"kind": "goal", "words": "Body weight 75 kg. 4 kg to go"}, "stands": "on track"},
            {"id": "lift:a", "name": "Bench Press", "left": {"kind": "goal", "words": "Bench Press 100 kg. Nothing logged yet"}}]
    said_ = said(deck([{"parts": [{"id": "goals", "name": "Goals", "answer": {"words": "1 on track"}, "compared": rows, "next": []}], "lines": []}])[0])
    assert "Weight 79 kg Body weight 75 kg. 4 kg to go. On track" in said_ and said_.endswith("Bench Press Bench Press 100 kg. Nothing logged yet")


def test_an_answer_goes_a_little_smaller_to_stay_on_1_line_and_no_further(deck):
    lines = "e => { const r = document.createRange(); r.selectNodeContents(e); return [new Set([...r.getClientRects()].map(b => Math.round(b.top))).size, parseFloat(getComputedStyle(e).fontSize)]; }"
    [row_], [longer] = ([f.eval_on_selector("[data-place=answer] > *, [data-place=answer]", lines)] for f in deck([one(answer={"words": w}) for w in ("About 1,800 kcal left", "About 1,800 kcal left of it")]))
    assert row_[0] == 1 and 36 <= row_[1] < 40 and longer[0] == 2


# ================================================================ a new best

@pytest.mark.parametrize("name", ["2 one lift, a new best", "1 meal, and a new best beside it"])
def test_the_peak_stands_once_before_the_words_of_a_new_best(deck, name):
    frame = deck([ALL[f"cards: {name}"]])[0]
    after = frame.locator(".peak-of").evaluate_all("all => all.map(e => e.nextSibling.textContent.replaceAll('\\u00a0', ' ').startsWith('New best'))")
    assert after == [True] * said(frame).lower().count("new best") != [] and frame.evaluate(FAULTS) == []


def test_a_question_s_best_has_its_peak_by_itself_and_in_a_row(deck):
    best = {"note": "Estimated max, a new best", "best": True}
    frame = deck([asked(thing("Bench", **best), thing("Squat", **best), thing("Row", note="Estimated max"), title="3 things")], "answer")[0]
    before = "e => [e.previousSibling?.textContent ?? '', e.nextSibling.textContent]"
    assert frame.locator(".peak-of").evaluate_all(f"all => all.map({before})") == [["", best["note"]], ["Squat is up. ", best["note"]]]


def _held(value, unit="mg", **more):
    return {"value": value, "unit": unit, "words": f"{value:,} {unit}", "estimated": 0, "without": 0, "of": 1, **more}


def test_each_thing_under_and_more_has_its_figure_and_what_goes_with_it(deck):
    rest = [row("Iron", 14), row("Salt", 2500, side="under"), row("Zinc", 6), row("Fibre", 18), {"id": "iodine", "name": "Iodine"}]
    for one, figure, listed in zip(rest, (_held(13.7), _held(2500), _held(6), _held(18, "g"), {**_held(0), "value": None, "words": "not known"}),
                                   ({"words": "about 13.7 mg"}, {"words": "2,500 mg", "note": "900 mg of it estimated"}, {"words": "6 mg", "note": "1 of 3 not known"}, None, None), strict=True):
        one |= {"this": figure, "day": figure, **({"listed": listed} if listed else {})}
    frame = deck([day_of(*(row(f"Thing {n}") for n in range(4)), more={"count": 5, "rows": rest})])[0]
    assert "and 5 more Iron about 13.7 mg, Salt 2,500 mg (over, 900 mg of it estimated), Zinc 6 mg (1 of 3 not known), Fibre 18 g, Iodine not known" in said(frame)


def test_what_an_answer_is_held_against_has_its_figures_under_and_more_too(deck):
    now = lambda n, **k: {"id": f"t{n}", "name": f"Thing {n}", "now": {"words": f"{n} kg"}, "best": False, **k}
    held = [*(now(n) for n in range(1, 5)), {"kind": "more", "count": 4, "rows": [now(5), now(6, listed={"words": "about 6 kg"}), {"kind": "training", "words": "3 workouts a week"}, {"id": "t8", "name": "Thing 8", "was": {"words": "8 kg"}, "when": "23 Dec"}]}]
    assert said(deck([one(compared=held)])[0], "[data-place=compared]").endswith("and 4 more Thing 5 5 kg, Thing 6 about 6 kg, 3 workouts a week, Thing 8 8 kg")


def test_the_words_and_more_never_break_however_many_short_bars_stand_before_them(deck):
    many = lambda n: day_of(*(row(f"Thing {k}") for k in range(4)), more={"count": n, "rows": [row(f"More {k}") for k in range(n)]})
    lines = "e => { const r = document.createRange(); r.selectNodeContents(e.lastChild); return new Set([...r.getClientRects()].map(b => Math.round(b.top))).size; }"
    for frame, n in zip(deck([many(n) for n in (2, 5, 9, 24)]), (2, 5, 9, 24), strict=True):
        assert frame.eval_on_selector(".and-more", lines) == 1 and frame.locator(".stub").count() == n and frame.evaluate(FAULTS) == [], n


def _past(much, limit, unit="kcal"):
    """A thing past its limit, of whose day 1 entry of 3 is not known."""
    of = lambda n, **k: {"value": n, "unit": unit, "words": f"{n:,} {unit}", "estimated": 0, "without": 0, "of": 3, **k}  # noqa: E731
    day = of(much, without=1, note="1 of 3 not known")
    return {"id": "calories", "name": "Calories", "this": day, "day": day, "target": of(limit), "side": "under", "stands": "over"}


@pytest.mark.parametrize("much", [2520, 2800, 4000])
def test_a_bar_past_its_limit_is_whole_where_its_tear_begins_and_striped_before_it(deck, much):
    box = deck([day_of(_past(much, 2300))])[0].locator(".meter > .beyond.torn").bounding_box()
    down = lambda x: {colour(deck.tab, x, box["y"] + box["height"] * share) for share in (.1, .3, .5, .7, .9)}  # noqa: E731
    assert len(down(box["x"] + box["width"] - 10)) == 1  # the foot of the teeth, from top to bottom
    assert len(down(box["x"] + 5)) == 2  # the stripes and the ground between them


@pytest.mark.parametrize("much, torn, share", [(2323, False, .08), (2323, True, .14), (2500, False, .087), (2500, True, .14), (4000, True, .739)])
def test_what_is_past_a_limit_has_room_on_its_bar_and_its_mark_moves_with_it(deck, much, torn, share):
    """Its length past the target is 8% of the target at the least, and 14% where it is torn. A dial stays as true as it was."""
    past = _past(much, 2300)
    if not torn:
        past["day"] = past["this"] = {**past["day"], "without": 0, "note": ""}
    frame, dial = deck([day_of(past), {**day_of(past), "look": {"chart": "dial"}}])
    long, whole = (frame.locator(of).bounding_box()["width"] for of in (".meter > .beyond", ".meter"))
    assert long / whole == pytest.approx(share / (1 + share), abs=.012)
    assert float(frame.eval_on_selector(".meter", "e => e.style.getPropertyValue('--goal-at')")[:-1]) == pytest.approx(100 / (1 + share), abs=.1)
    ends = dial.eval_on_selector(".round .beyond", "e => e.getAttribute('d').match(/-?[\\d.]+/g).map(Number).slice(0, 2)")
    turn = math.radians(2300 / 2760 * 220 - 200)
    assert ends == [pytest.approx(100 + 93 * f(turn), abs=.02) for f in (math.cos, math.sin)]


@pytest.mark.parametrize("before, share", [(2323, 0), (2311.5, .5), (2300, 1), (1000, None)], ids=["it added nothing", "half of what is past", "all that is past", "and more"])
def test_what_is_drawn_longer_past_a_limit_is_shared_as_it_was_eaten(deck, before, share):
    past = _past(2323, 2300)
    of = lambda n: {**past["day"], "value": n, "without": 0}  # noqa: E731
    frame = deck([day_of({**past, "before": of(before), "this": of(2323 - before)})])[0]
    long = lambda c: sum(frame.locator(c).evaluate_all("all => all.map(e => e.getBoundingClientRect().width - parseFloat(getComputedStyle(e).borderLeftWidth))"))  # noqa: E731 - the line where the new part starts is no bar
    new, all_ = long(".meter > .added.beyond"), long(".meter > .beyond")
    assert new / all_ == pytest.approx(1 if share is None else share, abs=.02) and (frame.locator(".meter > .added").count() == 0) is (share == 0)


def test_the_last_meal_of_a_bar_drawn_longer_than_it_is_is_marked_to_its_end(deck):
    past = _past(2323, 2300)
    meal = lambda name, n: {"name": name, "figure": {**past["day"], "value": n, "words": f"{n:,} kcal"}, "new": False, "rows": [["Rice", "", f"{n:,} kcal"]]}  # noqa: E731
    frame = deck([day_of({**past, "entries": [meal("Lunch", 1000), meal("Dinner", 1323)]})])[0]
    way = frame.locator(".meter").bounding_box()
    deck.tab.mouse.move(way["x"] + way["width"] - 3, way["y"] + way["height"] / 2)
    mark = frame.locator(".meter > .touched").bounding_box()
    assert "Dinner" in said(frame, ".told-over") and mark["x"] + mark["width"] == pytest.approx(way["x"] + way["width"], abs=1)
    assert mark["x"] - way["x"] == pytest.approx(way["width"] * 1000 / (2300 * 1.14), abs=1.5)


@pytest.mark.parametrize("much", [2160, 2200, 2300, 2360])
def test_a_dial_past_its_limit_is_whole_where_its_tear_begins(deck, much):
    frame = deck([{**day_of(_past(much, 2000)), "look": {"chart": "dial"}}])[0]
    box = frame.locator(".round svg").bounding_box()

    def at(far, radius=82):  # a point of the dial, whose box is 200 wide, by how far round it is
        turn = math.radians(far * 220 - 200)
        return colour(deck.tab, box["x"] + (100 + radius * math.cos(turn)) * box["width"] / 200, box["y"] + (100 + radius * math.sin(turn)) * box["width"] / 200)
    end = much / 2400
    assert {at(end - 5 / 220, radius) for radius in (76, 82, 88)} == {at(.29)}  # the foot of the teeth is the colour of the dial, between 2 of its tenths


def test_a_day_past_its_limit_is_whole_where_its_tear_begins_and_striped_before_it(deck):
    days = [[f"2026-12-{n}", much, f"{much:,} kcal", f"{n} Dec"] for n, much in ((11, 2100), (12, 3400), (13, 2000), (14, 1900), (15, 2050))]
    line = {"name": "Calories", "points": days, "each": "day", "low": 0, "high": 3500, "breaks": [], "gaps": [], "adds": True, "torn": [1],
            "targets": [[2300, "under"]] * 5, "goal": {"name": "Target", "number": 2300, "words": "at most 2,300 kcal a day"}}
    frame = deck([one(picture={"kind": "line", "lines": [line]})])[0]
    # the day that is over, in px of the tab: its left, its top and its width
    left, top, wide, frame_box = *frame.evaluate("""() => { const p = document.querySelector('.plotted .column'), svg = p.ownerSVGElement.getBoundingClientRect();
        const all = p.getAttribute('d').split('M').filter(Boolean).map(d => d.match(/-?[\\d.]+/g).map(Number)), xs = d => Number(d[0]);
        const torn = p.getAttribute('d').split('M').filter(d => d.includes('L'))[0], n = torn.match(/[ML]?-?[\\d.]+ -?[\\d.]+/g).map(s => s.replace(/[ML]/, '').split(' ').map(Number));
        const x = n.map(a => a[0]), y = n.map(a => a[1]); return [svg.left + Math.min(...x), svg.top + Math.min(...y), Math.max(...x) - Math.min(...x)]; }"""), deck.tab.locator("iframe").bounding_box()
    across = lambda down: {colour(deck.tab, frame_box["x"] + left + wide * share, frame_box["y"] + top + down) for share in (.15, .3, .45, .6, .75, .85)}  # noqa: E731
    assert len(across(7)) == 1  # the foot of the teeth, from side to side
    assert len(across(14)) >= 2  # the stripes and the ground between them
