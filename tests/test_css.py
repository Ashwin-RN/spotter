"""T5, the stylesheet part: app/static/style.css, read with a small parser from the standard library.

What it holds (stage 6, section L): the colour tokens and nothing coloured outside them; contrast worked
out from the token values against an allowed-pairs table, with the two banned pairs; value cells that
never break and line up; a minimum tap size on each control; no reordering; every icon url() naming a
file that exists, and the icon files clean; the one breakpoint and the row-table stacking below 720 px;
motion only as section L's Motion section lists it.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from app import web

from .test_web import seam, web_client  # noqa: F401 - fixtures

STATIC = Path(web.HERE) / "static"
CSS_PATH = STATIC / "style.css"

NO_PREFERENCE = "@media (prefers-reduced-motion: no-preference)"
REDUCE = "@media (prefers-reduced-motion: reduce)"
LAPTOP = "@media (min-width: 960px)"
STACKED = "@media (max-width: 719.98px)"


# ---------------------------------------------------------------- the parser

@dataclass
class Rule:
    selector: str
    context: tuple[str, ...]          # the at-rules around it, outermost first
    decls: list[tuple[str, str, bool]] = field(default_factory=list)  # (property, value, important)

    @property
    def selectors(self) -> list[str]:
        return [s.strip() for s in _split_top(self.selector, ",")]

    def get(self, prop: str) -> str | None:
        found = [v for p, v, _ in self.decls if p == prop]
        return found[-1] if found else None


def _split_top(text: str, sep: str) -> list[str]:
    """Split on sep outside brackets and quotes."""
    out, depth, quote, start = [], 0, None, 0
    for n, ch in enumerate(text):
        if quote:
            quote = None if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == sep and depth == 0:
            out.append(text[start:n])
            start = n + 1
    out.append(text[start:])
    return out


def strip_comments(text: str) -> str:
    out, n, quote = [], 0, None
    while n < len(text):
        ch = text[n]
        if quote:
            out.append(ch)
            quote = None if ch == quote else quote
        elif ch in "\"'":
            quote = ch
            out.append(ch)
        elif text.startswith("/*", n):
            end = text.find("*/", n + 2)
            assert end != -1, "an unclosed comment"
            n = end + 2
            continue
        else:
            out.append(ch)
        n += 1
    return "".join(out)


class Sheet:
    """Every style rule with its at-rule context. Raises on unbalanced braces. Counts each block and
    each declaration it read, so a check can never pass on rules the parser dropped."""

    def __init__(self, text: str):
        self.text = strip_comments(text)
        self.rules: list[Rule] = []
        self.blocks = 0
        self.declarations = 0
        end = self._block(0, (), None)
        assert end == len(self.text), "text after the last block"

    def _block(self, n: int, context: tuple[str, ...], rule: Rule | None) -> int:
        text = self.text
        buf, quote, depth = [], None, 0
        while n < len(text):
            ch = text[n]
            if quote:
                buf.append(ch)
                quote = None if ch == quote else quote
            elif ch in "\"'":
                quote = ch
                buf.append(ch)
            elif ch == "(":
                depth += 1
                buf.append(ch)
            elif ch == ")":
                depth -= 1
                buf.append(ch)
            elif ch == ";" and depth == 0:
                self._declaration("".join(buf), context, rule)
                buf = []
            elif ch == "{":
                self.blocks += 1
                prelude = " ".join("".join(buf).split())
                buf = []
                if prelude.startswith("@") and not prelude.startswith(("@view-transition", "@font-face")):
                    n = self._block(n + 1, context + (prelude,), None)
                else:
                    inner = Rule(prelude, context)
                    self.rules.append(inner)
                    n = self._block(n + 1, context, inner)
                continue
            elif ch == "}":
                assert not "".join(buf).strip(), f"a declaration with no semicolon: {''.join(buf)!r}"
                assert rule is not None or context, "a closing brace with nothing open"
                return n + 1
            else:
                buf.append(ch)
            n += 1
        assert not "".join(buf).strip() and rule is None and not context, "an unclosed block"
        return n

    def _declaration(self, text: str, context, rule: Rule | None) -> None:
        text = text.strip()
        if not text:
            return
        assert rule is not None, f"a declaration outside a rule: {text!r}"
        prop, _, value = text.partition(":")
        assert value, f"not a declaration: {text!r}"
        value = " ".join(value.split())
        important = value.endswith("!important")
        value = value.removesuffix("!important").strip()
        rule.decls.append((prop.strip().lower(), value, important))
        self.declarations += 1

    def find(self, selector: str, context: tuple[str, ...] = ()) -> list[Rule]:
        """The rules whose selector list holds this exact selector, in exactly this context."""
        return [r for r in self.rules if selector in r.selectors and r.context == context]

    def value(self, selector: str, prop: str, context: tuple[str, ...] = ()) -> str:
        values = [r.get(prop) for r in self.find(selector, context) if r.get(prop) is not None]
        assert values, f"{selector} sets no {prop} in {context or 'the top level'}"
        return values[-1]


@pytest.fixture(scope="module")
def css() -> Sheet:
    return Sheet(CSS_PATH.read_text(encoding="utf-8"))


def test_the_parser_reads_every_block_and_every_declaration(css):
    assert css.blocks == css.text.count("{") and css.declarations == css.text.count(";")
    assert len(css.rules) > 300 and css.declarations > 1000
    contexts = {c for r in css.rules for c in r.context}
    assert {LAPTOP, STACKED, NO_PREFERENCE, REDUCE, "@supports selector(:popover-open)"} <= contexts


@pytest.mark.parametrize("bad", ["a { color: red }", "a { color: red; ", "a { color: red; } }", "/* open", "b"])
def test_the_parser_refuses_what_it_cannot_read(bad):
    with pytest.raises(AssertionError):
        Sheet(bad)


# ---------------------------------------------------------------- tokens and colours

# The new look's colour tokens (new-look-slice-1.md, section 4), in full: the day column in :root, the night
# column in the one prefers-color-scheme: dark :root.
TOKENS = {
    "--bg": "#fff3dc", "--surface": "#fffaf0", "--surface-hover": "#f8eedb", "--raised": "#ffffff",
    "--raised-2": "#f3e8d2", "--sheet": "#fffaf0", "--bar": "#fffaf0", "--line": "#ddd0b8",
    "--line-strong": "#14120f", "--text": "#14120f", "--text-2": "#4a463f", "--text-3": "#5c574e",
    "--on-primary": "#14120f", "--up": "#1f3fa8", "--today": "#315de2", "--warn": "#b4201c", "--err": "#b4201c",
    "--primary": "#ffc400", "--primary-hover": "#ffd23f", "--tab-on": "#ffc400", "--on-err": "#ffffff",
    "--link": "#1f3fa8", "--fill": "#315de2", "--dot": "#e8dbc1", "--shadow": "#14120f",
    "--point": "#d92b26", "--paper": "#c5d3e6", "--chip-shadow": "#14120f",
}
DARK = "@media (prefers-color-scheme: dark)"
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
COLOUR_FUNCTION = re.compile(r"\b(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(", re.I)
NAMED = re.compile(r"\b(black|white|red|green|blue|yellow|orange|purple|gr[ae]y|silver|maroon|navy|teal|olive|"
                   r"lime|aqua|fuchsia|pink|brown|gold|indigo|violet|cyan|magenta|beige|tan|coral|crimson|"
                   r"salmon|khaki|ivory|lavender|plum|orchid|turquoise|wheat|canvas|canvastext)\b", re.I)
COLOUR_PROPS = re.compile(r"^(-webkit-)?(color|background.*|border.*|outline.*|fill|stroke|box-shadow|"
                          r"text-decoration.*|caret-color|accent-color|scrollbar-color|column-rule.*|mask.*)$")


def root(css) -> Rule:
    [rule] = css.find(":root")
    return rule


def tokens(css) -> dict[str, str]:
    return {p: v.lower() for p, v, _ in root(css).decls if p.startswith("--") and HEX.fullmatch(v)}


def night_root(css) -> Rule:
    [rule] = css.find(":root", (DARK,))
    return rule


def night_tokens(css) -> dict[str, str]:
    return {p: v.lower() for p, v, _ in night_root(css).decls if p.startswith("--") and HEX.fullmatch(v)}


def _a_token_block(rule: Rule) -> bool:
    return rule.selector == ":root" and rule.context in ((), (DARK,))


# The literal colours allowed: black with an alpha, only in a shadow and the sheet's backdrop (62%).
# transparent and currentColor are words, not colours.
BLACK_ALPHA = re.compile(r"rgb\(0 0 0 / (\.\d+)\)")


def test_colours_only_through_tokens(css):
    seen = set()
    for rule in css.rules:
        if _a_token_block(rule):
            continue
        for prop, value, _ in rule.decls:
            if prop.startswith("--") and "url(" in value:
                continue
            bare = BLACK_ALPHA.sub("", value)
            for alpha in BLACK_ALPHA.findall(value):
                if prop == "box-shadow":
                    seen.add("shadow")
                elif prop == "background" and rule.selector.endswith("::backdrop") and alpha == ".62":
                    seen.add("backdrop")
                else:
                    pytest.fail(f"black at {alpha} in {rule.selector} {prop}")
            assert not HEX.search(bare), (rule.selector, prop, value)
            assert not COLOUR_FUNCTION.search(bare), (rule.selector, prop, value)
            if COLOUR_PROPS.match(prop):
                words = NAMED.findall(re.sub(r"url\([^)]*\)", "", bare))
                assert not words, (rule.selector, prop, value)
    assert seen == {"shadow", "backdrop"}
    # The laptop top bar is the bar colour at 82%, through its token.
    assert css.value(".top", "background", (LAPTOP,)) == "color-mix(in srgb, var(--bar) 82%, transparent)"


# ---------------------------------------------------------------- contrast, worked out from the tokens

def luminance(hex_colour: str) -> float:
    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def ratio(fg: str, bg: str) -> float:
    a, b = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def over(top: str, alpha: float, under: str) -> str:
    """top drawn at alpha over under, as a hex colour."""
    mixed = [round(int(top[i:i + 2], 16) * alpha + int(under[i:i + 2], 16) * (1 - alpha)) for i in (1, 3, 5)]
    return "#" + "".join(hex(c)[2:].rjust(2, "0") for c in mixed)


TEXT, BORDER = 4.5, 3.0
BACKGROUNDS = ("--bg", "--surface", "--raised", "--sheet", "--raised-2")
# The contract's contrast tables (new-look-slice-1.md, section 4), one a scheme: foreground -> its ratio on each
# background, in BACKGROUNDS order. None is a banned pair. "--line" is decorative: a divider, never the only mark of
# anything.
DAY_TABLE = {
    "--text": ((17.01, 17.97, 18.70, 17.97, 15.39), TEXT),
    "--text-2": ((8.53, 9.01, 9.38, 9.01, 7.72), TEXT),
    "--text-3": ((6.52, 6.89, 7.17, 6.89, None), TEXT),
    "--up": ((8.18, 8.65, 8.99, 8.65, 7.40), TEXT),
    "--today": ((5.04, 5.32, 5.53, 5.32, 4.56), TEXT),
    "--warn": ((6.04, 6.38, 6.64, 6.38, 5.46), TEXT),
    "--err": ((6.04, 6.38, 6.64, 6.38, 5.46), TEXT),
    "--link": ((8.18, 8.65, 8.99, 8.65, 7.40), TEXT),
    "--line-strong": ((17.01, 17.97, 18.70, 17.97, None), BORDER),
}
DAY_BANNED = {("--text-3", "--raised-2"): 5.90, ("--line-strong", "--raised-2"): 15.39}
DAY_OTHER_PAIRS = {("--on-primary", "--primary"): (11.71, TEXT), ("--on-primary", "--primary-hover"): (12.95, TEXT),
                   ("--on-primary", "--tab-on"): (11.71, TEXT), ("--on-err", "--err"): (6.64, TEXT),
                   ("--text-2", "--surface-hover"): (8.15, TEXT), ("--text-3", "--surface-hover"): (6.23, TEXT)}
DAY_TAB_BAR = 7.34  # --text-2 under --bar at 90% over --text

NIGHT_TABLE = {
    "--text": ((13.44, 12.27, 10.50, 10.50, 9.15), TEXT),
    "--text-2": ((7.62, 6.96, 5.96, 5.96, 5.19), TEXT),
    "--text-3": ((6.59, 6.02, 5.15, 5.15, None), TEXT),
    "--up": ((9.15, 8.35, 7.15, 7.15, 6.23), TEXT),
    "--today": ((9.15, 8.35, 7.15, 7.15, 6.23), TEXT),
    "--warn": ((8.51, 7.77, 6.65, 6.65, 5.79), TEXT),
    "--err": ((8.51, 7.77, 6.65, 6.65, 5.79), TEXT),
    "--link": ((9.15, 8.35, 7.15, 7.15, 6.23), TEXT),
    "--line-strong": ((4.09, 3.74, 3.20, 3.20, None), BORDER),
}
NIGHT_BANNED = {("--text-3", "--raised-2"): 4.48, ("--line-strong", "--raised-2"): 2.79}
NIGHT_OTHER_PAIRS = {("--on-primary", "--primary"): (11.82, TEXT), ("--on-primary", "--primary-hover"): (13.92, TEXT),
                     ("--on-primary", "--tab-on"): (8.55, TEXT), ("--on-err", "--err"): (9.39, TEXT),
                     ("--text-2", "--surface-hover"): (6.44, TEXT), ("--text-3", "--surface-hover"): (5.56, TEXT)}
NIGHT_TAB_BAR = 5.51  # --text-2 under --bar at 90% over --text

# Each scheme: how its tokens are read, its table, its banned pairs, its other pairs and its tab bar figure.
SCHEMES = {"day": (tokens, DAY_TABLE, DAY_BANNED, DAY_OTHER_PAIRS, DAY_TAB_BAR),
           "night": (night_tokens, NIGHT_TABLE, NIGHT_BANNED, NIGHT_OTHER_PAIRS, NIGHT_TAB_BAR)}


def _scheme_pairs(table, other) -> dict[tuple[str, str], float]:
    out = {}
    for fg, (ratios, need) in table.items():
        for bg, figure in zip(BACKGROUNDS, ratios):
            if figure is not None:
                out[(fg, bg)] = need
    for pair, (_, need) in other.items():
        out[pair] = need
    return out


def allowed_pairs() -> dict[tuple[str, str], float]:
    """(foreground, background) -> the ratio it needs: a pair is allowed only where both schemes allow it, at
    the same need."""
    day, night = (_scheme_pairs(table, other) for _, table, _, other, _ in SCHEMES.values())
    return {pair: need for pair, need in day.items() if night.get(pair) == need}


def _token(value: str | None) -> str | None:
    found = re.findall(r"var\((--[a-z0-9-]+)\)", value or "")
    colours = [f for f in found if f in TOKENS]
    return colours[-1] if colours else None


BORDER_PROPS = ("border", "border-top", "border-bottom", "border-left", "border-right", "border-color",
                "outline", "outline-color")


def test_every_pair_one_rule_paints_is_an_allowed_pair(css):
    allowed = allowed_pairs()
    checked = 0
    for rule in css.rules:
        bg = _token(rule.get("background") or rule.get("background-color"))
        if bg is None:
            continue
        fg = _token(rule.get("color"))
        if fg is not None:
            assert allowed.get((fg, bg)) == TEXT, (rule.selector, fg, bg)
            checked += 1
        for prop in BORDER_PROPS:
            line = _token(rule.get(prop))
            if line is None or line in (bg, "--line"):  # the fill's own edge, or a divider
                continue
            assert (line, bg) in allowed, (rule.selector, prop, line, bg)
            checked += 1
    assert checked >= 15


# ---------------------------------------------------------------- numbers, words and sizes

# The two font files under /static/site/fonts/, by name: (the family, the weights its @font-face declares), and the one of
# them this stylesheet sets text in. Bebas Neue is the headings' of the pages in the site's look. Each ships with its OFL file.
FONTS_DIR = STATIC / "site" / "fonts"
FONTS = {"dm-sans": ("DM Sans", "100 1000"), "bebas-neue": ("Bebas Neue", "400")}
OFL_FILES = ("OFL-bebas-neue.txt", "OFL-dm-sans.txt")
SYSTEM_MONO = 'ui-monospace, "SF Mono", Menlo, Consolas, monospace'


# ---------------------------------------------------------------- order on screen

def test_no_reordering(css):
    props = {p: v for r in css.rules for p, v, _ in r.decls}
    for p, v in ((p, v) for r in css.rules for p, v, _ in r.decls):
        assert p != "order", "order"
        assert not (p == "grid-auto-flow" and "dense" in v), v
        assert "-reverse" not in v, (p, v)
        assert p not in ("grid-area", "grid-template-areas"), p
        if p in ("grid-row", "grid-row-start", "grid-row-end"):
            assert re.fullmatch(r"span \d+|auto", v), (p, v)
    assert "grid-row" in props  # a row span is used, and allowed


# ---------------------------------------------------------------- one breakpoint, and tables

def test_row_tables_stack_below_720(css):
    assert css.value("div.table-wrap", "overflow-x") == "auto"
    stacked = (STACKED,)
    assert css.value("table.rows tr", "display", stacked) == "grid"
    assert css.value("table.rows td", "display", stacked) == "block"
    assert css.value("table.rows td.lead", "grid-column", stacked) == "1 / -1"
    assert css.value("table.rows td[data-label]::before", "content", stacked) == "attr(data-label)"
    assert css.value("table.rows td:empty", "display", stacked) == "none"
    assert css.value("table.rows thead", "position", stacked) == "absolute"
    assert not css.find("table.rows td[data-label]::before")  # labels show only when stacked


# ---------------------------------------------------------------- chart text on screen: 11 to 14 px

def _px(value: str) -> float:
    match = re.fullmatch(r"(-?\d+(?:\.\d+)?)px", value.strip())
    assert match, value
    return float(match.group(1))


# ---------------------------------------------------------------- which cap a chart gets, by the cascade

COSMETIC = {"padding-bottom", "border", "border-color", "background", "background-color"}


def test_has_is_only_ever_cosmetic(css):
    """A browser without :has() keeps every layout: a past day is the class past on main.page.today."""
    for rule in css.rules:
        if ":has(" in rule.selector:
            assert {p for p, _, _ in rule.decls} <= COSMETIC, rule.selector
    assert css.value(".page.today.past > .hero", "float", (LAPTOP,)) == "none"


def test_a_wide_cell_spans_its_stacked_row_below_720_px_only(css):
    """rev_pbatch P1: a lift's reason sits in td.wide-cell, and below 720 px, where a row table's row is a grid of two
    columns, that cell spans the row, so it never runs over Last trained. Above it the cell is an ordinary cell."""
    assert css.value("table.rows tr", "display", (STACKED,)) == "grid"
    assert css.value("table.rows tr", "grid-template-columns", (STACKED,)) == "repeat(2, minmax(0, 1fr))"
    assert css.value("table.rows td.wide-cell", "grid-column", (STACKED,)) == "1 / -1"
    assert [r.context for r in css.rules if "table.rows td.wide-cell" in r.selectors] == [(STACKED,)]


# ---------------------------------------------------------------- the new look (new-look-slice-1.md)

# Each edge drawn as an inset ring, so no box changes size: selector -> (the ring's token, the background the same
# rule sets). Each pair is one the tables allow in both schemes. The dashed edges draw none.
RINGS = {
    ".card": ("--line-strong", "--surface"),
    ".tile": ("--line-strong", "--surface"),
    "button.tile:hover": ("--text-2", "--surface-hover"),
    ".card button.tile:not(.is-empty):hover": ("--text-2", "--raised-2"),
    ".chip": ("--line-strong", "--raised"),
    ".secondary": ("--line-strong", "--raised"),
    '.secondary:not(:disabled, [aria-disabled="true"]):hover': ("--text-2", "--raised-2"),
    ".primary": ("--on-primary", "--primary"),
    '.tab[aria-current="page"]': ("--on-primary", "--tab-on"),
}
RING = re.compile(r"inset 0 0 0 1\.5px var\((--[a-z0-9-]+)\)")
NO_RING = (".card.is-empty", ".tile.is-empty", ".chip.is-missing", "button:disabled")


def test_each_edge_is_an_inset_ring_on_an_allowed_pair(css):
    allowed = allowed_pairs()
    for selector, (ring, bg) in RINGS.items():
        shadow = css.value(selector, "box-shadow")
        found = RING.match(shadow)
        assert found and found.group(1) == ring, (selector, shadow)
        assert css.value(selector, "background") == f"var({bg})", selector
        assert (ring, bg) in allowed, (selector, ring, bg)
    # A tile on a card keeps the tile's ring, on the raised colour.
    assert css.value(".card .tile:not(.is-empty)", "background") == "var(--raised)"
    assert ("--line-strong", "--raised") in allowed
    for selector in NO_RING:
        assert css.value(selector, "box-shadow") == "none", selector
    # No border on a ringed thing: the boxes the chart text test models keep their size.
    bordered = [r.selector for r in css.rules if set(r.selectors) & set(RINGS) and r.get("border") not in (None, "0")]
    assert not bordered


# ---------------------------------------------------------------- every edge on the fill under it

EDGE_KIND = {"border": re.compile(r"^border(-(top|right|bottom|left))?(-color)?$"),
             "outline": re.compile(r"^outline(-color)?$")}
FILL_PROPS = ("background", "background-color")
TOKEN = re.compile(r"var\((--[a-z0-9-]+)\)")
_STATE = re.compile(r":(?:not|has)\((?:[^()]|\([^()]*\))*\)|:(?:hover|focus-visible|active)\b")
_PSEUDO = re.compile(r"::(before|after)$")
SURFACES = ("--bg", "--surface", "--raised", "--sheet")


def _key(selector: str) -> tuple[str, str, str]:
    """(the selector with its states and pseudo-element taken off, its last compound so, the pseudo-element or "")."""
    parts = [p.strip() for p in _split_top(selector, " ") if p.strip() and p.strip() != ">"]
    pseudo = _PSEUDO.search(parts[-1])
    plain = [_STATE.sub("", _PSEUDO.sub("", p)) for p in parts]
    return " ".join(plain), plain[-1], pseudo.group(1) if pseudo else ""


def _same_element(a: str, b: str) -> bool:
    """One selector names the same element as the other, or the same one in a narrower place: .back and .card .back."""
    return a == b or a.endswith(" " + b) or b.endswith(" " + a)


def _layers(value: str) -> list[tuple[bool, str]]:
    """A box-shadow's layers that name a token: (is it a ring, the token). A ring has no offset and no blur."""
    out = []
    for layer in _split_top(value, ","):
        found = TOKEN.findall(layer)
        if not found:
            continue
        lengths = re.sub(r"var\([^)]*\)", "", layer).replace("inset", "").split()
        out.append((len(lengths) == 4 and lengths[:3] == ["0", "0", "0"], found[-1]))
    return out


def edges_of(rule: Rule) -> dict[str, set[str]]:
    """Every edge colour the rule sets, by kind: border, outline and ring (a box-shadow with no offset or blur). A
    kind set with no token (border: 0) is there with no colour."""
    out: dict[str, set[str]] = {}
    for prop, value, _ in rule.decls:
        for kind, pattern in EDGE_KIND.items():
            if pattern.match(prop):
                out.setdefault(kind, set()).update(TOKEN.findall(value))
        if prop == "box-shadow":
            out.setdefault("ring", set()).update(t for ring, t in _layers(value) if ring)
    return out


def fill_of(rule: Rule) -> str | None:
    """The rule's own fill token, "none" for a transparent one, or None when it sets no fill."""
    values = [v for p, v, _ in rule.decls if p in FILL_PROPS]
    if not values:
        return None
    found = TOKEN.findall(values[-1])
    return found[-1] if found else "none"


def edge_pairs(css: Sheet) -> list[tuple[str, str, str, str]]:
    """Every (edge, fill) pair the sheet can paint: (the rule's selector, the edge's kind, the edge, the fill).

    An edge and the fill under it are often set by different rules for one element: a rule's own declaration
    wins, and each kind it does not set comes from the rules naming the same element (the same last compound,
    states taken off, in the same place or a narrower one). An edge with no fill anywhere for its element, or on
    a transparent one, is checked on each of the four ordinary surfaces: what holds the element is not modelled."""
    entries = []
    for rule in css.rules:
        if not (rule.context and rule.context[-1].startswith("@keyframes")):
            entries += [(rule, _key(selector)) for selector in rule.selectors]
    pairs = []
    for rule, (where, element, pseudo) in entries:
        own_fill, own_edges = fill_of(rule), edges_of(rule)
        if own_fill is None and not own_edges:
            continue
        same = [r for r, (w, e, p) in entries
                if r is not rule and e == element and p == pseudo and _same_element(w, where)]
        if own_fill not in (None, "none"):
            edges = {kind: set(tokens) for kind, tokens in own_edges.items()}
            for other in same:
                for kind, tokens in edges_of(other).items():
                    if kind not in own_edges:
                        edges.setdefault(kind, set()).update(tokens)
            fills = {own_fill}
        else:
            edges = own_edges
            if own_fill == "none":
                fills = set(SURFACES)
            else:
                fills = {fill_of(r) for r in same if not set(edges_of(r)) & set(own_edges)} - {None, "none"}
                if not fills and pseudo:
                    held = [r for r, (w, e, p) in entries if e == element and not p and _same_element(w, where)]
                    fills = {fill_of(r) for r in held} - {None, "none"}
                fills = fills or set(SURFACES)
        pairs += [(rule.selector, kind, edge, fill) for kind, tokens in edges.items() for edge in tokens
                  for fill in fills]
    return pairs


def wrong_edges(css: Sheet) -> list[tuple[str, str, str, str]]:
    """The pairs that are neither allowed in both schemes, nor the fill's own edge, nor --line as a divider."""
    allowed = allowed_pairs()
    return sorted({p for p in edge_pairs(css) if not (p[2] == p[3] or p[2] == "--line" or (p[2], p[3]) in allowed)})


def test_every_edge_sits_on_its_fill_as_an_allowed_pair(css):
    """Every border, outline and box-shadow ring on every rule, on the fill under it, in both schemes."""
    assert wrong_edges(css) == []
    pairs = edge_pairs(css)
    assert {kind for _, kind, _, _ in pairs} == {"border", "outline", "ring"}
    assert len(pairs) >= 150 and len([p for p in pairs if p[1] == "ring"]) >= 12


EDGE_PROBES = {
    "a border in the danger button's own rule": (
        "button.danger, .button.danger { background: var(--err); color: var(--on-err); }",
        "button.danger, .button.danger { background: var(--err); color: var(--on-err); "
        "border: 1px solid var(--line-strong); }"),
    "a border colour in a fill-less danger rule": (
        "button.danger, .button.danger {", "button.danger:active { border-color: var(--text-2); }\n"
                                           "button.danger, .button.danger {"),
    "a ring in the card back link's own rule": (
        ".card .back { background: var(--raised); }",
        ".card .back { background: var(--raised); box-shadow: inset 0 0 0 1.5px var(--primary); }"),
    "a ring on the back link, under the card's fill": (
        ".back:hover { color: var(--text); }",
        ".back:hover { color: var(--text); }\n.card .back:hover { box-shadow: inset 0 0 0 2px var(--primary); }"),
    "a side's colour on the back link": (
        ".back:hover { color: var(--text); }", ".back:hover { color: var(--text); border-left-color: var(--fill); }"),
}


@pytest.mark.parametrize("probe", sorted(EDGE_PROBES))
def test_the_edge_rule_finds_a_wrong_edge_wherever_it_is_set(probe):
    old, new = EDGE_PROBES[probe]
    text = CSS_PATH.read_text(encoding="utf-8")
    assert text.count(old) == 1, probe
    assert wrong_edges(Sheet(text.replace(old, new))), probe
