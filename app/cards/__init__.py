"""The card a chat app draws for what was just logged: one page of its own, with its script, its sheet and its letters in it.

PAGE is that page and ADDRESS its ui:// address, which holds a digest of the page: a chat app that keeps pages by their address
cannot show an old one for a new one. The page loads nothing and holds nobody's data. What it draws comes to it beside the answer,
under KEY in _meta, from app.services.cards.

The letters: DM Sans for words and Bebas Neue for tall figures, cut to what a card uses, each with its licence (OFL) beside it in
fonts/. TALL picks the letters of the tall figures: one word here changes them on every card."""
import base64
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEY = "spotter/card"
OLDER = "ui://spotter/logged-{build}.html"  # any build's address: an old chat's cards go on drawing, on today's page
TALL = "Bebas Neue"  # or "DM Sans", the letters of everything else

# How each is set as a tall figure: its size against the size a figure is given, its weight and its gap.
TALL_LETTERS = {
    "Bebas Neue": '--tall: "Bebas Neue", "Arial Narrow", sans-serif; --tall-size: 1; --tall-weight: 400; --tall-gap: .01em;',
    "DM Sans": "--tall: var(--text); --tall-size: .66; --tall-weight: 600; --tall-gap: -.035em;"}
FONTS = {"DM Sans": ("dm-sans.woff2", "100 1000"), "Bebas Neue": ("bebas-neue.woff2", "400")}


def page(tall: str = TALL) -> str:
    """The whole page, with these letters for the tall figures."""
    fonts = [{"name": name, "weight": weight, "data": base64.b64encode((HERE / "fonts" / file).read_bytes()).decode()}
             for name, (file, weight) in FONTS.items() if name in ("DM Sans", tall)]
    sheet, script = ((HERE / name).read_text(encoding="utf-8") for name in ("log.css", "log.js"))
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width">\n'
            f"<title>Spotter</title>\n<style>\n{sheet}:root {{ {TALL_LETTERS[tall]} }}\n</style>\n</head>\n<body>\n"
            f'<div id="root"></div>\n<script type="application/json" id="fonts">{json.dumps(fonts)}</script>\n'
            f"<script>\n{script}</script>\n</body>\n</html>\n")


def address(of: str) -> str:
    return OLDER.format(build=hashlib.sha256(of.encode()).hexdigest()[:10])


PAGE = page()
ADDRESS = address(PAGE)
