"""The 2 cards a chat app draws: PAGE for what was just logged, ANSWER_PAGE for a question's answer. Each is one page of its own,
with its script, its sheet and its letters in it.

ADDRESS and ANSWER_ADDRESS are their ui:// addresses, which hold a digest of the page: a chat app that keeps pages by their address
cannot show an old one for a new one. A page loads nothing and holds nobody's data. What it draws comes to it beside the answer,
under KEY in _meta, from app.services.cards and app.services.question_card.

log.js and log.css are written by hand, and so are places.css, look.js and theme.js, which stand in both pages. places.css comes before a
card's own sheet: the names of the look and the signs. look.js comes before a card's own script: it takes the person's colours
(app/look.py) and an answer that draws nothing. theme.js comes after it. answer.js and answer.css
are built from tools/question_card, on a PC and never on the server, and LICENCES.txt holds the licences of the packages inside them.

The body's shapes stand in both pages as data, under the id body, as the letters do: app/body.json, which /view draws from too.

The letters: Bebas Neue for every word and every figure (the owner's word, 28 December 2026), cut to what a card uses, with its
licence (OFL) beside it in fonts/. It has capitals alone and one weight, so the sheets put things in order by size and shade. A letter
it does not have is the system's own."""
import base64
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEY = "spotter/card"
# Any build's address: an old chat's cards go on drawing, on today's page.
OLDER, ANSWER_OLDER = "ui://spotter/logged-{build}.html", "ui://spotter/answer-{build}.html"
FONT, FILE = "Bebas Neue", "bebas-neue.woff2"
BODY = HERE.parent / "body.json"
THEME = "theme.js"  # in both pages, after the card's own script: the page is light or dark as the chat app is


def page(name: str = "log") -> str:
    """The whole page of a card, log or answer."""
    fonts = [{"name": FONT, "weight": "400", "data": base64.b64encode((HERE / "fonts" / FILE).read_bytes()).decode()}]
    places, sheet, look, script, theme = ((HERE / file).read_text(encoding="utf-8")
                                          for file in ("places.css", f"{name}.css", "look.js", f"{name}.js", THEME))
    shapes = json.dumps(json.loads(BODY.read_text(encoding="utf-8")), separators=(",", ":"))
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width">\n'
            '<meta name="color-scheme" content="light dark">\n'
            f"<title>Spotter</title>\n<style>\n{places}{sheet}</style>\n</head>\n<body>\n"
            f'<div id="root"></div>\n<script type="application/json" id="fonts">{json.dumps(fonts)}</script>\n'
            f'<script type="application/json" id="body">{shapes}</script>\n'
            f"<script>\n{look}{script}\n{theme}</script>\n</body>\n</html>\n")


def address(of: str, older: str = OLDER) -> str:
    return older.format(build=hashlib.sha256(of.encode()).hexdigest()[:10])


PAGE = page()
ADDRESS = address(PAGE)
ANSWER_PAGE = page("answer")
ANSWER_ADDRESS = address(ANSWER_PAGE, ANSWER_OLDER)
