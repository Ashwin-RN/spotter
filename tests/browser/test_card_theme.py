"""Both cards in a dark and in a light chat app, in Chromium: what shows round a card's corners is the app's own ground, never a
ground of the page's. The page is light or dark as the app says it is (app/cards/theme.js)."""
import json
import zlib
from pathlib import Path

import pytest

from app import cards
from tests.browser.test_answer_page import ALL, BENCH, WEIGHT, card
from tests.browser.test_card_page import LIFT, SEAL

GROUND = {"dark": (38, 38, 36), "light": (250, 249, 245)}  # an app's ground by night and by day
CARD = (7, 8, 11)  # --ground in both sheets
# A stand-in chat app that is light or dark by itself, whatever the device is, and says so when the card says hello.
CHAT = """([html, params, said, is, ground]) => new Promise(ok => {
  document.documentElement.style.colorScheme = is; document.body.style.cssText = `margin:0;background:rgb(${ground})`;
  const f = document.createElement('iframe'); f.sandbox = 'allow-scripts'; f.style.cssText = 'display:block;width:100%;height:20px;border:0';
  window.tell = m => f.contentWindow.postMessage({ jsonrpc: '2.0', ...m }, '*');
  addEventListener('message', ({ source, data: { id, method, params: p } }) => {
    if (source !== f.contentWindow) return;
    if (method === 'ui/initialize') tell({ id, result: { hostCapabilities: { serverTools: {}, updateModelContext: {} }, hostContext: said ? { theme: said } : {} } });
    else if (method === 'ui/notifications/initialized') tell({ method: 'ui/notifications/tool-result', params });
    else if (method === 'ui/notifications/size-changed') { f.style.height = p.height + 'px'; ok(); }
  });
  f.srcdoc = html; document.body.replaceChildren(f);
})"""
PAGES = {"log": (cards.PAGE, {"tiles": [LIFT], "lines": []}), "answer": (cards.ANSWER_PAGE, card(BENCH, WEIGHT))}


def colour(page, x, y):
    """The colour of one point of what the browser drew: a picture of that 1 point, read from its parts."""
    png, at, drawn = page.screenshot(clip={"x": x, "y": y, "width": 1, "height": 1}), 8, b""
    while at < len(png):
        size = int.from_bytes(png[at:at + 4], "big")
        if png[at + 4:at + 8] == b"IDAT":
            drawn += png[at + 8:at + 8 + size]
        at += 12 + size
    return tuple(zlib.decompress(drawn)[1:4])  # after the mark of its one row


@pytest.fixture()
def shown(chromium):
    """shown(which, app, device, said) -> the page with that card drawn in an app that is light or dark, on a device that is."""
    pages = []

    def put(which, app, device, said=True):
        page = chromium.new_page(viewport={"width": 358, "height": 700}, reduced_motion="reduce", color_scheme=device)
        pages.append(page)
        own, figures = PAGES[which]
        sealed = own.replace("<head>", f'<head><meta http-equiv="Content-Security-Policy" content="{SEAL}">', 1)
        page.evaluate(CHAT, [sealed, {"content": [], "_meta": {cards.KEY: figures}}, app if said is True else said, app, ",".join(map(str, GROUND[app]))])
        return page
    yield put
    for page in pages:
        page.close()


@pytest.mark.parametrize("which", list(PAGES))
@pytest.mark.parametrize("app", list(GROUND))
@pytest.mark.parametrize("device", list(GROUND))
def test_round_a_cards_corners_is_the_apps_own_ground(shown, which, app, device):
    """In a dark app on a light phone too, and in a light app on a dark one."""
    page = shown(which, app, device)
    assert colour(page, 0, 0) == GROUND[app] and colour(page, 357, 0) == GROUND[app]
    assert colour(page, 30, 4) == CARD  # the card itself is drawn, in its own ground


@pytest.mark.parametrize("which", list(PAGES))
def test_a_card_follows_when_the_app_changes_from_dark_to_light(shown, which):
    page = shown(which, "dark", "dark")
    page.evaluate("""ground => { document.documentElement.style.colorScheme = 'light'; document.body.style.background = `rgb(${ground})`;
        tell({ method: 'ui/notifications/host-context-changed', params: { theme: 'light' } }); }""", ",".join(map(str, GROUND["light"])))
    page.frames[-1].wait_for_function("document.documentElement.style.colorScheme === 'light'")
    assert colour(page, 0, 0) == GROUND["light"] and colour(page, 30, 4) == CARD


@pytest.mark.parametrize("which", list(PAGES))
@pytest.mark.parametrize("device", list(GROUND))
def test_before_the_app_has_said_which_the_page_is_as_the_device_is(shown, which, device):
    """An app that never says is as its device is, and so is the page: only a word that is light or dark is taken."""
    for said in (None, "sepia"):
        page = shown(which, device, device, said)
        assert colour(page, 0, 0) == GROUND[device]
        assert page.frames[-1].evaluate("document.documentElement.style.colorScheme") == ""


# ================================================================ the cards of days, by their own examples

DAYS = json.loads((Path(__file__).parents[1] / "fixtures" / "card_says" / "days.json").read_text(encoding="utf-8"))
NEW = {name: (cards.PAGE, held) for name, held in DAYS.items() if name.startswith(("day 1", "day 3", "week 2", "14 days"))}


@pytest.mark.parametrize("app", list(GROUND))
@pytest.mark.parametrize("device", list(GROUND))
@pytest.mark.parametrize("name", list(NEW))
def test_round_all_4_corners_of_a_card_of_days_is_the_apps_own_ground(shown, monkeypatch, name, app, device):
    page_, one = NEW[name]
    monkeypatch.setitem(PAGES, name, (page_, {"card": one}))
    page = shown(name, app, device)
    page.set_viewport_size({"width": 358, "height": 1600})
    tall = page.evaluate("document.querySelector('iframe').getBoundingClientRect().height")
    assert [colour(page, x, y) for x in (0, 357) for y in (0, int(tall) - 1)] == [GROUND[app]] * 4
    assert colour(page, 30, 4) == CARD
