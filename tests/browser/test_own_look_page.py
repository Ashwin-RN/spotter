"""A look in a person's own words on the pages of their record, drawn in Chromium. A page is not looked at once it is drawn, as a card is, so
these tests are what holds it: no word past the edge, cut, on another or too faint, in the 3 looks, in the others that AIs wrote and in 200 by
chance. Synthetic data and looks; no network."""
import random
from datetime import timedelta

import pytest

from app import db, own_look_page, services
from app.services import looks, taken
from evals.four_weeks import four_weeks
from tests.browser.test_own_look import LOOKS, by_chance
from tests.test_own_look import DOT
from tests.test_rebirth_memory import ok
from tests.test_spells import happened
from tools.ui_capture import CHECKS_JS

PAGES = ("/today", "/progress", "/progress?weight=all", "/goals")
WHOLE = """() => {
  const seen = e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && !e.closest('.sr, .skip'), words = [], out = [];
  const clip = e => { for (let a = e; a; a = a.parentElement) if (a.matches('.panel, .head, .foot')) return a.getBoundingClientRect(); return document.documentElement.getBoundingClientRect(); };
  const walk = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { const n = walk.currentNode, e = n.parentElement, of = document.createRange(); if (!n.data.trim() || !seen(e)) continue; of.selectNodeContents(n);
    const box = clip(e);
    for (const r of of.getClientRects()) { if (r.width < 2) continue; const air = r.height * .24, said = n.data.trim().slice(0, 30);
      if (r.left < box.left - 1 || r.right > box.right + 1 || r.right > innerWidth + 1) out.push(`cut at the side: ${said}`);
      words.push([r.left, r.top + air, r.right, r.bottom - air, said, e]); } }
  words.forEach((a, i) => words.slice(i + 1).forEach(b => { if (Math.min(a[2], b[2]) - Math.max(a[0], b[0]) > 1 && Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > 1) out.push(`on each other: ${a[4]} / ${b[4]}`); }));
  document.querySelectorAll('.big').forEach(e => { if (parseFloat(getComputedStyle(e).fontSize) < 24) out.push(`under 24 px: ${e.textContent.trim()}`); });
  return out; }"""
OPEN = "() => document.querySelectorAll('main details').forEach(d => { d.open = true; })"


def full_day(user_id):
    """What the 4 weeks leave out of today: targets, 1 of them passed, lifts with a long name and a warm-up, and pills."""
    ok(services.update_settings(user_id, {"calorie_target_kcal": 1800, "protein_target_g": 140}, "web"))
    ok(services.log_lifts(user_id, {"sets": [{"exercise": "Bulgarian Split Squat", "weight_kg": kg, "reps": reps, **more} for kg, reps, more in (
        (10, 12, {"is_warmup": True}), (102.5, 12, {}), (102.5, 10, {}), (102.5, 8, {}))]
        + [{"exercise": "Deadlift", "weight_kg": 140, "reps": 5}]}, "web"))
    for name, count in (("Zorb pill", 12.5), ("Yorb powder", 2)):
        ok(taken.log(user_id, {"name": name, "count": count, "holds": [{"name": "Zorbium", "amount": 1000, "unit": "mg", "from": "label"}]}, "web"))
    today = db.utcnow().date()
    happened(user_id, "Goa", "trip", today - timedelta(days=9), today - timedelta(days=6))


@pytest.fixture
def site(chromium, served):
    """site(address, wide) -> a tab on that page of a person with 4 weeks of everything. Fails on any error or request outside."""
    ok(four_weeks(served.user_id))
    full_day(served.user_id)
    context, faults = chromium.new_context(reduced_motion="reduce"), []
    context.add_cookies([{"name": "spotter_session", "value": served.cookie, "url": served.base_url}])
    tab = context.new_page()
    tab.on("pageerror", lambda e: faults.append(str(e)))
    tab.on("console", lambda m: faults.append(m.text) if m.type == "error" else None)
    tab.on("request", lambda r: faults.append(r.url) if not r.url.startswith(served.base_url) else None)

    def go(address, wide=320):
        tab.set_viewport_size({"width": wide, "height": 800})
        assert tab.goto(served.base_url + address).status == 200
        return tab
    go.person, go.context = served.user_id, context
    yield go
    context.close()
    assert faults == []


def faults_of(tab) -> list:
    held = tab.evaluate(CHECKS_JS)
    return [*tab.evaluate(WHOLE), *held["overflow"], *held["contrast"], *([held["sideways"]] if held["sideways"] else [])]


@pytest.mark.parametrize("wide", [320, 375, 1280])
@pytest.mark.parametrize("name", [None, *LOOKS])
def test_each_page_of_the_record_is_whole_in_a_look(site, name, wide):
    if name:
        ok(looks.set_look(site.person, {"own": LOOKS[name], "keep": True}, "claude"))
    for address in PAGES:
        tab = site(address, wide)
        assert tab.evaluate("document.fonts.ready.then(() => document.styleSheets.length)") == (2 if name else 1)
        assert faults_of(tab) == [], (address, "as it comes")
        tab.evaluate(OPEN)
        assert faults_of(tab) == [], (address, "all open")


def test_random_looks_that_pass_leave_a_page_whole(site):
    """200 looks, the same each day. The sheet of a look by chance is laid on in place of the one the page asked for."""
    ok(looks.set_look(site.person, {"own": LOOKS["paper"], "keep": True}, "claude"))
    rng, now, seen = random.Random(11), {}, 0
    site.context.route("**/settings/look/own/*.css", lambda route: route.fulfill(body=now["sheet"], content_type="text/css"))
    site.context.route("**/settings/look/own/*.svg", lambda route: route.fulfill(body=DOT, content_type="image/svg+xml"))
    held = [page for page in map(own_look_page.page, filter(None, (by_chance(rng) for _ in range(200)))) if page]
    now["sheet"] = held[0].sheet
    for address in PAGES:
        for wide in (320, 1280):
            tab = site(address, wide)
            tab.evaluate(OPEN)
            for page in held:
                now["sheet"] = page.sheet
                tab.evaluate("""name => new Promise(done => { const old = document.querySelector('link[href*="/look/own/"]'), link = old.cloneNode();
                    link.href = `/settings/look/own/${name}.css`; link.onload = () => { old.remove(); done(); }; old.after(link); })""", page.name)
                assert faults_of(tab) == [], (address, wide, page.sheet[:page.sheet.index("}") + 1])
                seen += 1
    assert seen > 250 * len(PAGES)


def test_a_lift_has_a_line_for_its_name_in_wider_letters(site):
    for name in ("paper", "eight-bit", "sunrise"):
        ok(looks.set_look(site.person, {"own": LOOKS[name], "new": True, "keep": True}, "claude"))
        rows = site("/today").evaluate("""() => [...document.querySelectorAll('summary.lift')].map(row => { const [name, sets] = row.children, at = document.createRange(); at.selectNodeContents(name);
            return [at.getClientRects().length, sets.getBoundingClientRect().top >= name.getBoundingClientRect().bottom - 1]; })""")
        assert rows == [[1, True]] * 2, name


@pytest.mark.parametrize("wide", [320, 360, 375, 430, 768, 1280])
def test_a_bar_of_today_has_room_in_wider_letters(site, wide):
    """What is eaten against a target is read from the bar. Letters that are wider than Spotter's own took its room."""
    for name in (None, "paper", "eight-bit"):
        if name:
            ok(looks.set_look(site.person, {"own": LOOKS[name], "new": True, "keep": True}, "claude"))
        widths = site("/today", wide).evaluate("document.fonts.ready.then(() => [...document.querySelectorAll('.bars .bar')].map(bar => bar.getBoundingClientRect().width))")
        assert widths and min(widths) >= 100, (name, widths)


def test_words_made_larger_in_the_browser_are_larger_in_a_look_too(site):
    ok(looks.set_look(site.person, {"own": LOOKS["paper"], "keep": True}, "claude"))
    tab = site("/today", 1280)
    size = lambda: tab.evaluate("['.panel h2', '.panel .big'].map(e => parseFloat(getComputedStyle(document.querySelector(e)).fontSize))")
    before = size()
    tab.evaluate("document.documentElement.style.fontSize = '20px'")
    assert all(now > was for now, was in zip(size(), before, strict=True))


def test_a_choice_of_numbers_draws_no_graph_and_loses_no_figure(site):
    """Each day a bar stood for is a row that opens it, with the figure the bar gave when it was pressed."""
    shown = """() => { const seen = e => e.checkVisibility(), all = q => [...document.querySelectorAll(q)];
        return { graphs: all('.trail, .spark, .days7 svg, .of-food .bar').filter(seen).length, dots: /each dot/i.test(document.querySelector('main').innerText),
                 days: all('.days7 a').map(a => ['::before', '::after'].map(at => getComputedStyle(a, at).content).join(' ')), said: all('.days7 a').map(a => `"${a.dataset.day}" "${a.dataset.kcal}"`),
                 aim: getComputedStyle(document.querySelector('.days7'), '::before').content, lifts: all('.drawn-rows b').filter(seen).length }; }"""
    ok(services.log_bodyweight(site.person, {"kg": 79.4, "mode": "reading"}, "web"))  # a day with 2 of them has words about its dot
    was = {address: (tab := site(address), tab.evaluate(OPEN), tab.evaluate(shown))[2] for address in ("/progress", "/progress?weight=all")}
    ok(looks.set_look(site.person, {"own": {"forms": {"food": "number", "line": "number"}}, "keep": True}, "claude"))
    for address, before in was.items():
        tab = site(address)
        tab.evaluate(OPEN)
        now = tab.evaluate(shown)
        assert before["graphs"] > 10 and before["dots"] and (now["graphs"], now["dots"]) == (0, False), address
        assert len(now["days"]) == 7 and now["days"] == now["said"] and now["aim"].replace("\u00a0", " ") == '"Target 1,800 kcal"'
        assert now["lifts"] == before["lifts"] > 5 and faults_of(tab) == []


def test_the_tabs_go_the_usual_way_to_a_page_in_another_sheet(site):
    """Settings wears no look, so it is never put in the place of a page that does, nor the other way round."""
    ok(looks.set_look(site.person, {"own": LOOKS["paper"], "keep": True}, "claude"))
    tab = site("/today", 375)
    paper = tab.evaluate("getComputedStyle(document.body).backgroundColor")
    tab.wait_for_timeout(1500)  # the other tabs were asked for ahead by now
    for name, ground in (("Settings", "rgb(7, 8, 11)"), ("Today", paper)):
        tab.click(f".tab:has-text('{name}')")
        tab.wait_for_function("name => document.title.startsWith(name)", arg=name)
        assert tab.evaluate("getComputedStyle(document.body).backgroundColor") == ground, name


def test_a_band_is_drawn_and_a_margin_leaves_the_words_free(site):
    ok(looks.set_look(site.person, {"own": LOOKS["sunrise"], "keep": True}, "claude"))
    tab = site("/today", 375)
    with tab.expect_response("**/settings/look/own/*.svg") as picture:
        tab.reload()
    assert picture.value.status == 200
    assert tab.evaluate("getComputedStyle(document.querySelector('.board'), '::before').height") == f"{LOOKS['sunrise']['drawings'][0]['height']}px"
    ok(looks.set_look(site.person, {"own": LOOKS["paper"], "new": True, "keep": True}, "claude"))
    tab = site("/today", 375)
    assert tab.evaluate("""() => [...document.querySelectorAll('.panel')].every(p => { const at = p.getBoundingClientRect().left + 10, of = document.createRange(); of.selectNodeContents(p);
        return [...of.getClientRects()].every(r => r.width < 2 || r.width > p.clientWidth - 40 || r.left > at); })""")
