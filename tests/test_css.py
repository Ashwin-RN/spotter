"""T5, the stylesheet part: app/static/style.css, read with a small parser from the standard library.

What it holds (stage 6, section L): the colour tokens and nothing coloured outside them; contrast worked
out from the token values against an allowed-pairs table, with the two banned pairs; value cells that
never break and line up; a minimum tap size on each control; no reordering; every icon url() naming a
file that exists, and the icon files clean; the one breakpoint and the row-table stacking below 720 px;
motion only as section L's Motion section lists it.
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from app import charts, web

from .test_web import client, seam, web_client  # noqa: F401 - fixtures

STATIC = Path(web.HERE) / "static"
CSS_PATH = STATIC / "style.css"
ICONS = STATIC / "icons"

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
NIGHT_TOKENS = {
    "--bg": "#101010", "--surface": "#1b1a19", "--surface-hover": "#222120", "--raised": "#292726",
    "--raised-2": "#33312f", "--sheet": "#292726", "--bar": "#1b1a19", "--line": "#3a3836",
    "--line-strong": "#777470", "--text": "#ddd8d2", "--text-2": "#a9a39d", "--text-3": "#9d9791",
    "--on-primary": "#000000", "--up": "#91b3ff", "--today": "#91b3ff", "--warn": "#ff8d83", "--err": "#ff8d83",
    "--primary": "#c4c2bf", "--primary-hover": "#d4d2cf", "--tab-on": "#a7a5a2", "--on-err": "#000000",
    "--link": "#91b3ff", "--fill": "#4169e1", "--dot": "#252322", "--shadow": "#101010",
    "--point": "#ff8d83", "--paper": "#77747038", "--chip-shadow": "#00000000",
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


def test_the_colour_tokens_are_section_ls_table(css):
    assert tokens(css) == TOKENS
    assert night_tokens(css) == NIGHT_TOKENS
    assert root(css).get("color-scheme") == "light dark"
    elsewhere = [(r.selector, p) for r in css.rules if not _a_token_block(r)
                 for p, v, _ in r.decls if p.startswith("--") and (HEX.search(v) or COLOUR_FUNCTION.search(v))]
    assert not elsewhere


def test_day_and_night(css):
    assert css.text.count("prefers-color-scheme") == css.text.count(DARK) == 1
    night = [r for r in css.rules if any("prefers-color-scheme" in c for c in r.context)]
    assert [(r.selector, r.context) for r in night] == [(":root", (DARK,))]
    assert night[0].decls and all(p.startswith("--") and HEX.fullmatch(v) and not important
                                  for p, v, important in night[0].decls)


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


def test_every_var_names_a_token_that_exists(css):
    defined = {p for r in css.rules for p, _, _ in r.decls if p.startswith("--")}
    used = set(re.findall(r"var\((--[a-z0-9-]+)", css.text))
    assert used <= defined and set(TOKENS) <= used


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


def test_contrast_from_the_token_values_matches_section_ls_table(css):
    for read, table, banned, other, tab_bar in SCHEMES.values():
        t = read(css)
        for fg, (ratios, need) in table.items():
            for bg, figure in zip(BACKGROUNDS, ratios):
                worked = ratio(t[fg], t[bg])
                if figure is None:
                    assert round(worked, 2) == banned[(fg, bg)], (fg, bg, worked)
                else:
                    assert round(worked, 2) == figure and worked >= need, (fg, bg, worked)
        for (fg, bg), (figure, need) in other.items():
            assert round(ratio(t[fg], t[bg]), 2) == figure >= need
        # The lightest thing that can pass under the phone tab bar: --text, under --bar at 90%.
        assert round(ratio(t["--text-2"], over(t["--bar"], 0.9, t["--text"])), 2) == tab_bar
    # The two banned pairs: under the need at night, and banned by role in both schemes.
    night = night_tokens(css)
    assert set(DAY_BANNED) == set(NIGHT_BANNED)
    for fg, bg in NIGHT_BANNED:
        assert ratio(night[fg], night[bg]) < NIGHT_TABLE[fg][1], (fg, bg)
        assert (fg, bg) not in allowed_pairs()
        assert DAY_TABLE[fg][0][BACKGROUNDS.index(bg)] is None and NIGHT_TABLE[fg][0][BACKGROUNDS.index(bg)] is None
    assert set(_scheme_pairs(DAY_TABLE, DAY_OTHER_PAIRS)) == set(allowed_pairs())
    assert "color-mix(in srgb, var(--bar) 90%, transparent)" in css.value("nav.tabs", "background")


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


def _raised_2_rules(css) -> list[Rule]:
    return [r for r in css.rules if _token(r.get("background") or r.get("background-color")) == "--raised-2"]


# What sits inside each thing drawn on --raised-2 and is --text-3 elsewhere: each needs its own override.
INSIDE_RAISED_2 = {".card button.tile:not(.is-empty):hover": ((" .tile-note", "color"), ("::before", "background")),
                   ".said.you": ((" .who", "color"),)}


def test_text_3_and_line_strong_never_sit_on_raised_2(css):
    banned = {"--text-3", "--line-strong"}
    surfaces = _raised_2_rules(css)
    assert {s for r in surfaces for s in r.selectors} >= set(INSIDE_RAISED_2)
    for surface in surfaces:
        assert not {_token(v) for _, v, _ in surface.decls} & banned, surface.selector
        for selector in surface.selectors:
            inside = [r for r in css.rules for s in r.selectors
                      if s != selector and s.startswith(selector) and s[len(selector)] in " :"]
            for rule in inside:
                assert not {_token(v) for _, v, _ in rule.decls} & banned, rule.selector
            for suffix, prop in INSIDE_RAISED_2.get(selector, ()):
                override = _token(css.value(selector + suffix, prop))
                assert override not in banned and (override, "--raised-2") in allowed_pairs(), (selector, suffix)
            if selector.startswith((".secondary", ".primary", "button.link")):
                assert ":not(:disabled" in selector  # a disabled button keeps its dashed --line-strong edge


# ---------------------------------------------------------------- numbers, words and sizes

def test_no_word_breaks_mid_word(css):
    assert "break-all" not in css.text and "word-break" not in css.text


def test_value_cells_never_break_and_line_up(css):
    assert css.value("body", "font-variant-numeric") == "tabular-nums"
    for selector in ("th.num", "td.num"):
        assert css.value(selector, "white-space") == "nowrap"
        assert css.value(selector, "font-variant-numeric") == "tabular-nums"
        assert css.value(selector, "text-align") == "right"
    assert css.value(".nowrap", "white-space") == "nowrap"
    for selector in (".tile-value", ".big", ".sheet .giant", "dl.figures dd", "dl.totals dd", ".tag"):
        assert css.value(selector, "white-space") == "nowrap", selector
    assert css.value("table.rows td.num", "white-space", (STACKED,)) == "nowrap"


# The two font files under /static/site/fonts/, by name: (the family, the weights its @font-face declares), and the one of
# them this stylesheet sets text in. Bebas Neue is the headings' of the pages in the site's look. Each ships with its OFL file.
FONTS_DIR = STATIC / "site" / "fonts"
FONTS = {"dm-sans": ("DM Sans", "100 1000"), "bebas-neue": ("Bebas Neue", "400")}
TEXT_FONT = {"dm-sans": FONTS["dm-sans"]}
OFL_FILES = ("OFL-bebas-neue.txt", "OFL-dm-sans.txt")
SYSTEM_SANS = 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", sans-serif'
SYSTEM_MONO = 'ui-monospace, "SF Mono", Menlo, Consolas, monospace'


def test_the_one_text_font_from_static_with_the_system_fonts_behind(css):
    assert root(css).get("--font") == f'"DM Sans", {SYSTEM_SANS}'
    assert css.value("body", "font") == "400 16px/1.5 var(--font)"
    assert css.value("code", "font") == "inherit"
    faces = [r for r in css.rules if r.selector == "@font-face"]
    assert len(faces) == css.text.count("@font-face") == 1 and all(r.context == () for r in faces)
    declared = {}
    for face in faces:
        src = re.fullmatch(r'url\(/static/site/fonts/([a-z0-9-]+)\.woff2\) format\("woff2"\)', face.get("src") or "")
        assert src, face.get("src")
        assert face.get("font-display") == "swap" and face.get("font-style") == "normal", src.group(1)
        declared[src.group(1)] = (face.get("font-family").strip('"'), face.get("font-weight"))
    assert declared == TEXT_FONT
    # No other font is named anywhere, so a second text font cannot come back unseen.
    assert not [r.selector for r in css.rules if r not in faces and r.get("font-family") not in (None, "var(--font)")]
    assert sorted(p.name for p in FONTS_DIR.iterdir()) == sorted([f"{n}.woff2" for n in FONTS] + list(OFL_FILES))
    assert all((FONTS_DIR / name).is_file() for name in OFL_FILES)
    assert not re.search(r"\.(woff|ttf|otf)\b", css.text)


def test_text_sizes_in_px_and_inputs_at_16(css):
    sizes = [(r.selector, v) for r in css.rules for p, v, _ in r.decls if p == "font-size"]
    assert len(sizes) > 80
    assert all(re.fullmatch(r"\d+(\.\d+)?px", v) for _, v in sizes), [s for s in sizes if not s[1].endswith("px")]
    for selector in ('input[type="text"]', "input:not([type])", "select", "textarea"):
        assert css.value(selector, "font-size") == "16px"


def px(value: str | None) -> float:
    match = re.fullmatch(r"(\d+(?:\.\d+)?)px", value or "")
    return float(match.group(1)) if match else 0.0


# Each control class, with the height and width it must reach. A link inside a sentence is exempt.
CONTROLS = {
    ".button": (48, 48), "button.primary": (48, 48), "button.secondary": (48, 48), "button.danger": (48, 48),
    "button.link": (44, 44), "a.action": (44, 44), ".tab": (52, 76), "a.pill": (44, 44),
    ".segments a": (44, 44), ".sheet .close": (44, 44), "details.add > summary": (56, None),
    "a.aside": (44, None), ".back": (44, None), ".plain-link": (44, None), ".site-foot a": (44, None),
    "table.rows td a": (44, None), "label.choice": (44, None), ".brand": (44, None), ".tile": (132, None),
    'input[type="text"]': (48, None), "select": (48, None), "dl.facts dt a": (44, None),
}


def _size(css, selector, context, *props) -> float:
    rules = css.find(selector, context)
    return max([px(r.get(p)) for r in rules for p in props] + [0.0])


@pytest.mark.parametrize("selector", sorted(CONTROLS))
def test_each_control_is_at_least_44_px(css, selector):
    height, width = CONTROLS[selector]
    assert _size(css, selector, (), "min-height", "height") >= height >= 44
    if width:
        assert _size(css, selector, (), "min-width", "width") >= width >= 44


def test_a_tab_on_a_laptop_and_a_day_pill_keep_their_size(css):
    assert _size(css, ".tab", (LAPTOP,), "min-height") >= 44 and _size(css, ".tab", (LAPTOP,), "min-width") >= 44
    # The day grid runs 12 px into the card's padding with no gap: 7 columns of 44 px from 360 px up.
    assert css.value("ol.days", "margin-inline") == "-12px" and css.value("ol.days", "column-gap") == "0"
    assert (360 - 2 * 16 - 2 * 20 + 2 * 12) / 7 >= 44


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


# ---------------------------------------------------------------- the icons

ICON_NAMES = {"today", "progress", "goals", "settings", "weight", "food", "training", "maintenance", "run",
              "plus", "close"}


def test_every_icon_url_names_a_file_that_exists(css):
    urls = re.findall(r"url\(\s*['\"]?([^'\")]*)['\"]?\s*\)", css.text)
    assert len(urls) == css.text.count("url(") and urls
    icons, fonts = [], []
    for url in urls:
        if url.startswith("/static/site/fonts/"):
            assert re.fullmatch(r"/static/site/fonts/[a-z0-9-]+\.woff2", url), url
            fonts.append(url)
        else:
            assert re.fullmatch(r"/static/icons/[a-z-]+\.svg", url), url
            icons.append(url)
        assert (STATIC / url.removeprefix("/static/")).is_file(), url
    assert {Path(u).stem for u in icons} == ICON_NAMES
    assert sorted(Path(u).stem for u in fonts) == sorted(TEXT_FONT)
    assert not re.search(r"data:|https?:", re.sub(r"\"[^\"]*\"", "", css.text))


SVG = "{http://www.w3.org/2000/svg}"


def test_the_icon_files_are_the_eleven_and_clean():
    assert {p.stem for p in ICONS.iterdir()} == ICON_NAMES and all(p.suffix == ".svg" for p in ICONS.iterdir())
    for path in ICONS.iterdir():
        text = path.read_text(encoding="utf-8")
        root_el = ET.fromstring(text)
        assert root_el.tag == f"{SVG}svg" and root_el.get("viewBox") == "0 0 24 24", path.name
        assert root_el.get("stroke-width") == "2" and root_el.get("stroke-linecap") == "round", path.name
        for el in root_el.iter():
            assert el.tag.removeprefix(SVG) in {"svg", "path", "circle", "rect", "line", "polyline"}, (path.name, el.tag)
            for name, value in el.attrib.items():
                assert "href" not in name and name != "style" and not name.startswith("on"), (path.name, name)
                assert "url(" not in value and "data:" not in value, (path.name, value)
        assert "<script" not in text and "<style" not in text and "http" not in text.replace(SVG[1:-1], "")


@pytest.mark.parametrize("name", sorted(ICON_NAMES))
def test_each_icon_answers_from_static(client, name):
    r = client.get(f"/static/icons/{name}.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "public, max-age=3600"


# ---------------------------------------------------------------- one breakpoint, and tables

def test_one_breakpoint_at_960_and_tables_stack_below_720(css):
    widths = set(re.findall(r"@media[^{]*?\((?:min|max)-width:[^)]*\)", css.text))
    assert widths == {"@media (min-width: 960px)", "@media (max-width: 719.98px)", "@media (min-width: 370px)"}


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


# ---------------------------------------------------------------- focus

def test_focus_draws_a_ring_and_nothing_removes_it(css):
    assert css.value(":focus-visible", "outline") == "2px solid var(--text)"
    assert css.value(":focus-visible", "outline-offset") == "2px"
    assert css.value("input:focus-visible", "outline-offset") == "0"
    assert css.value("input:focus-visible", "border-color") == "var(--text)"
    for rule in css.rules:
        for prop, value, _ in rule.decls:
            if prop.startswith("outline") and prop != "outline-offset":
                assert value not in ("none", "0", "0px"), rule.selector


# ---------------------------------------------------------------- motion

def _animated(css) -> list[Rule]:
    """Every rule that starts, delays or names an animation, outside the keyframes themselves."""
    return [r for r in css.rules if not (r.context and r.context[-1].startswith("@keyframes"))
            and any(p.startswith("animation") and v != "none" for p, v, _ in r.decls)]


def test_on_load_motion_only_with_no_preference_and_not_calm(css):
    animated = _animated(css)
    assert len(animated) >= 5
    for rule in animated:
        assert rule.context == (NO_PREFERENCE,), rule.selector
        assert all(s.startswith("body:not(.calm) ") for s in rule.selectors), rule.selector
    names = {r.get("animation").split()[0] for r in animated if r.get("animation")}
    keyframes = {c.removeprefix("@keyframes ") for r in css.rules for c in r.context if c.startswith("@keyframes")}
    assert names == keyframes == {"draw", "grow", "fade", "roll"}
    drawn = {s for r in animated for s in r.selectors}
    for selector in ("body:not(.calm) svg.chart .series", "body:not(.calm) svg.chart .bar",
                     "body:not(.calm) svg.chart .area", "body:not(.calm) svg.chart .dot.end-dot"):
        assert selector in drawn, selector
    # The line draws from start to end over pathLength="1"; with no motion it is whole.
    assert css.value("body:not(.calm) svg.chart .series", "stroke-dasharray", (NO_PREFERENCE,)) == "1"
    assert not [r for r in css.rules if r.get("stroke-dashoffset")
                and not (r.context and r.context[0].startswith("@keyframes"))]


def test_the_cross_fade_is_opt_in_and_reduced_motion_turns_everything_off(css):
    fades = [(r.context, r.get("navigation")) for r in css.rules if r.selector == "@view-transition"]
    assert sorted(fades) == [((NO_PREFERENCE,), "auto"), ((REDUCE,), "none")]
    [off] = css.find("*", (REDUCE,))
    assert off.selectors == ["*", "*::before", "*::after"]
    assert ("transition", "none", True) in off.decls and ("animation", "none", True) in off.decls
    [backdrop] = css.find("::backdrop", (REDUCE,))
    assert ("transition", "none", True) in backdrop.decls
    assert {p for r in css.rules if r.context == (REDUCE,) for p, _, _ in r.decls} <= {"transition", "animation",
                                                                                       "navigation"}


TRANSITIONS = {"scale", "translate", "opacity", "overlay", "display"}


def test_only_the_sheet_and_press_feedback_transition(css):
    seen = set()
    for rule in css.rules:
        value = rule.get("transition")
        if value is None or rule.context == (REDUCE,):
            continue
        for part in _split_top(value, ","):
            prop, length = part.split()[:2]
            assert prop in TRANSITIONS, (rule.selector, part)
            assert length == (".08s" if prop == "scale" else ".34s"), (rule.selector, part)
            seen.add(prop)
            if prop != "scale":
                assert rule.selector.startswith(".sheet[popover]"), rule.selector
    assert seen == TRANSITIONS


PRESSED = {"button.tile:active": ".97", ".button:active": ".98", "button.primary:active": ".98",
           ".tab:active": ".96", "a.pill:active::before": ".92"}


def test_press_feedback_scales(css):
    for selector, scale in PRESSED.items():
        assert css.value(selector, "scale") == scale, selector


def test_the_sheet_slides_from_a_starting_style(css):
    assert css.value(".sheet[popover]:popover-open", "translate", ("@starting-style",)) == "0 100%"
    assert css.value(".sheet[popover]:popover-open", "translate", (LAPTOP, "@starting-style")) == "0 32px"
    assert css.value(".sheet[popover]::backdrop", "background") == "rgb(0 0 0 / .62)"
    assert "allow-discrete" in css.value(".sheet[popover]", "transition")


def test_the_rolling_number_shows_only_on_the_today_card_with_motion(css):
    assert css.value(".roll[hidden]", "display") == "none"
    shown = [r for r in css.rules if r.get("display") == "flex" and any(".roll[hidden]" in s for s in r.selectors)]
    assert shown and all(r.context == (NO_PREFERENCE,) for r in shown)
    assert all(s.startswith("body:not(.calm) .hero .big ") for r in shown for s in r.selectors)
    assert css.value("body:not(.calm) .hero .big .rolling-text", "color", (NO_PREFERENCE,)) == "transparent"
    assert {f".roll .d{n} .strip" for n in range(10)} <= {s for r in css.rules for s in r.selectors}


def test_words_in_the_today_cards_number_slot_wrap_at_the_titles_size(css):
    """"No food yet" in the 64 px nowrap slot would run off a 360 px phone. Words there (p.big.words) take
    h2.hero-title's type and wrap. The plain .big keeps nowrap for a number."""
    for prop in ("font-size", "line-height", "font-weight", "letter-spacing"):
        assert css.value(".hero .big.words", prop) == css.value(".hero h2.hero-title", prop), prop
    assert css.value(".hero .big.words", "white-space") == "normal"
    assert css.value(".big", "white-space") == "nowrap"



def test_two_lift_sessions_sit_apart_as_two_meals_do(css):
    """Two sessions on the Lifts card are spaced as two meals on the Food card: the same gap, one rule each."""
    assert css.value(".session + .session", "margin-top") == css.value(".meal + .meal", "margin-top") == "18px"
    [rule] = css.find(".session + .session")
    assert rule.decls == [("margin-top", "18px", False)]


# ---------------------------------------------------------------- tiles and sheets without popovers

def test_a_tile_twin_shows_where_popovers_do_not(css):
    supports = ("@supports selector(:popover-open)",)
    assert css.value("a.tile-link", "display") == "flex"
    assert css.value("button.tile[popovertarget]", "display") == "none"
    assert css.value("a.tile-link", "display", supports) == "none"
    assert css.value("button.tile[popovertarget]", "display", supports) == "flex"
    assert css.value("[popover]", "display", ("@supports not selector(:popover-open)",)) == "none"


# ---------------------------------------------------------------- every class section L names is carried

NAMED_CLASSES = """
card card-head is-empty tiles four tile tile-weight tile-calories tile-training tile-maintenance tile-pace tile-run
tile-time tile-max tile-best tile-sessions tile-value tile-label tile-note tile-link sr nowrap chips chip chip-weight
chip-lifts chip-cardio chip-food chip-label is-missing primary secondary danger link action wide button tag
tag-you_said tag-saved_food tag-usda tag-claude_estimate tag-estimate tag-status tag-good tag-behind
tag-nodata tag-closed top brand tabs tab tab-today tab-progress tab-goals tab-settings top-out ok undo notice
goal-note error add field field-row hint has-error segments sheet sheet-head grab sheet-bar close period
giant noun sentence panel panel-title sheet-link table-wrap num remark group rows lead figure big unit figure-label
days pill is-lift is-cardio is-none is-today legend key line plan projection goal today dot-key link-box muted inline
steps entry-line attribution meal empty chart trends facts entries totals goals calm roll glance col-main col-side
goals-main set-goal grid axis value series smoothed area dot weigh-in is-latest end-dot proj-end goal-label today-line
today-label target-tick bar small
""".split()


def test_every_class_section_l_names_has_a_rule(css):
    classes = set(re.findall(r"\.([a-zA-Z_][\w-]*)", " ".join(r.selector for r in css.rules)))
    assert not [c for c in NAMED_CLASSES if c not in classes]


# ---------------------------------------------------------------- chart text on screen: 11 to 14 px

VIEWPORTS = (360, 390, 720, 959, 960, 1280)


def _px(value: str) -> float:
    match = re.fullmatch(r"(-?\d+(?:\.\d+)?)px", value.strip())
    assert match, value
    return float(match.group(1))


class Layout:
    """The stylesheet's own numbers for the boxes a chart sits in, and the width each is drawn at."""

    def __init__(self, css: Sheet):
        self.css = css
        r = root(css)
        self.gutter, self.pad = _px(r.get("--gutter")), _px(r.get("--pad"))
        self.content = _px(r.get("--content"))
        self.gutter_l = _px(css.value(":root", "--gutter", (LAPTOP,)))
        self.gap_l = _px(css.value(":root", "--gap", (LAPTOP,)))
        self.card_pad = self._var(css.value(".chart-card", "padding"))
        self.pair_gap = self._var(css.value(".pair", "gap"))
        self.pair_gap_l = self._var(css.value(".pair", "gap"), laptop=True)
        # The figures sit under the body weight chart at every width (drawn-chart-card.md): no column beside it.
        assert not [r for r in css.find(".bw-wrap", (LAPTOP,)) if r.get("grid-template-columns")]
        self.goal_pad = _px(css.value("li.goal", "padding", (LAPTOP,)))
        self.goal_col_gap = _px(css.value("li.goal", "column-gap", (LAPTOP,)))
        frs = [float(f) for f in re.findall(r"([\d.]+)fr", css.value("li.goal", "grid-template-columns", (LAPTOP,)))]
        self.goal_share = frs[0] / sum(frs)
        self.spans = {sel: self._span(css.value(sel, "grid-column", (LAPTOP,)))
                      for sel in (".progress .bw-card", ".lift-page .chart-card", ".goals-main",
                                  ".cardio-page .pace-card")}
        glance = re.fullmatch(r"calc\(100% \* (\d+) / 12 - ([\d.]+)px\)",
                              css.value(".today > .glance", "width", (LAPTOP,)))
        self.glance = (int(glance.group(1)), float(glance.group(2)))
        self.sheet_max = _px(css.value(".sheet[popover]", "max-width"))
        self.sheet_pad = _px(css.value(".sheet[popover]", "padding").split()[1])
        self.sheet_border = _px(css.value(".sheet[popover]", "border").split()[0])
        self.panel_pad = _px(css.value(".sheet .panel", "padding"))

    def _var(self, value: str, laptop: bool = False) -> float:
        name = re.fullmatch(r"var\((--[\w-]+)\)", value)
        if not name:
            return _px(value)
        if laptop and css_has(self.css, name.group(1)):
            return _px(self.css.value(":root", name.group(1), (LAPTOP,)))
        return _px(root(self.css).get(name.group(1)))

    @staticmethod
    def _span(value: str) -> int:
        start, end = (v.strip() for v in value.split("/"))
        if end.startswith("span"):
            return int(end.removeprefix("span "))
        return (13 if end == "-1" else int(end)) - int(start)

    def span(self, n: int, viewport: float) -> float:
        inner = min(viewport - 2 * self.gutter_l, self.content)
        col = (inner - 11 * self.gap_l) / 12
        return n * col + (n - 1) * self.gap_l

    def width(self, chart: str, v: float) -> float:
        """The box a chart is drawn in, before its own cap, at viewport width v."""
        sheet = min(v, self.sheet_max) - 2 * self.sheet_border - 2 * self.sheet_pad - 2 * self.panel_pad
        if chart == "sheet":
            return sheet
        if v < 960:
            if chart == "small":
                return (v - 2 * self.gutter - self.pair_gap) / 2 - 2 * self.card_pad
            return v - 2 * self.gutter - 2 * self.pad
        if chart == "body weight":
            return self.span(self.spans[".progress .bw-card"], v) - 2 * self.pad
        if chart == "lift":
            return self.span(self.spans[".lift-page .chart-card"], v) - 2 * self.card_pad
        if chart == "goal":
            card = self.span(self.spans[".goals-main"], v) - 2 * self.goal_pad
            return (card - self.goal_col_gap) * self.goal_share
        if chart == "pace":
            return self.span(self.spans[".cardio-page .pace-card"], v) - 2 * self.card_pad
        n, less = self.glance
        glance = min(v - 2 * self.gutter_l, self.content) * n / 12 - less
        return (glance - self.pair_gap_l) / 2 - 2 * self.card_pad


def css_has(css: Sheet, token: str) -> bool:
    return any(r.get(token) for r in css.find(":root", (LAPTOP,)))


# chart -> (its viewBox width, (the selector that sizes its text, the one that caps its width) below 960
# px, the same from 960 px up)
CHART_TEXT = {
    "body weight": (charts.BW_W, ("svg.chart", "svg.chart"), ("#bodyweight-chart", "#bodyweight-chart")),
    "lift": (charts.LIFT_W, ("svg.chart", "svg.chart"), ("#progress-chart", "#progress-chart")),
    "goal": (charts.GOAL_W, ("svg.chart", "svg.chart"), ("li.goal svg.chart", "li.goal svg.chart")),
    "pace": (charts.PACE_W, ("svg.chart", "svg.chart"), ("#chart-pace", "#chart-pace")),
    "sheet": (charts.SHEET_W, ("svg.chart", "svg.chart"), (".sheet svg.chart", ".sheet svg.chart")),
    "small": (charts.SMALL_W, ("svg.chart.small", "svg.chart.small"),
              (".glance svg.chart.small", ".glance svg.chart.small")),
}


def _units(css: Sheet, selector: str, context) -> float:
    axis = _px(css.value(f"{selector} .axis", "font-size", context))
    if not selector.endswith(".small"):
        assert _px(css.value(f"{selector} .goal-label", "font-size", context)) == axis, selector
    return axis


def _cap(css: Sheet, selector: str, context) -> float:
    value = css.value(selector, "max-width", context)
    return float("inf") if value == "none" else _px(value)


def on_screen(css: Sheet, layout: Layout, chart: str, v: float) -> float:
    """The chart's text size in CSS px at viewport width v: units x drawn width / viewBox width."""
    box, phone, laptop = CHART_TEXT[chart]
    size_sel, cap_sel = phone if v < 960 else laptop
    context = () if v < 960 else (LAPTOP,)
    return _units(css, size_sel, context) * min(layout.width(chart, v), _cap(css, cap_sel, context)) / box


@pytest.mark.parametrize("chart", sorted(CHART_TEXT))
def test_chart_text_shows_at_11_to_14_px_at_every_width(css, chart):
    layout = Layout(css)
    sizes = {v: round(on_screen(css, layout, chart, v), 2) for v in (*VIEWPORTS, *range(360, 1601, 13))}
    assert all(11 <= s <= 14 for s in sizes.values()), {v: s for v, s in sizes.items() if not 11 <= s <= 14}


PHONE_CAPS = {"svg": "100%", "svg.chart": "336px", "svg.chart.small": "149px"}  # with the reset img, svg
# The six named contexts: each sets its own cap from 960 px up (the sheet's is none: 560 px at most).
NAMED_CAPS = {"#bodyweight-chart": "600px", "#progress-chart": "690px", "li.goal svg.chart": "373px",
              "#chart-pace": "403px", ".glance svg.chart.small": "261px", ".sheet svg.chart": "none"}


# A selector that can size a chart: one naming svg, the class chart (not chart-card), or a chart's id.
CHART_SELECTOR = re.compile(r"\bsvg\b|\.chart(?![\w-])|#[\w-]*chart\b")


def _caps(css: Sheet, context) -> dict[str, str]:
    """Every max-width a chart selector sets in this context. None of them may be !important."""
    out = {}
    for r in css.rules:
        if r.context != context:
            continue
        for prop, value, important in r.decls:
            if prop != "max-width" or not any(CHART_SELECTOR.search(s) for s in r.selectors):
                continue
            assert not important, f"{r.selector} sets an !important max-width"
            out.update({s: value for s in r.selectors if CHART_SELECTOR.search(s)})
    return out


def test_a_chart_outside_the_named_contexts_keeps_the_phone_cap_on_a_laptop(css):
    """From 960 px up only the six named contexts change a chart's cap, so a chart placed anywhere else
    keeps the base rule's phone cap: drawn as at 959 px, where the chart text test holds it."""
    assert _caps(css, ()) == PHONE_CAPS
    laptop = _caps(css, (LAPTOP,))
    assert laptop == NAMED_CAPS, laptop


# ---------------------------------------------------------------- which cap a chart gets, by the cascade

_COMPOUND = re.compile(r"([a-z][\w-]*)?((?:[.#][\w-]+)*)")


def _compound(text: str):
    """(tag, ids, classes) for a simple compound such as svg.chart.small. A pseudo-class, an attribute or a
    combinator is not modelled: such a selector never matches here."""
    m = _COMPOUND.fullmatch(text)
    if not m or not text:
        return None
    parts = re.findall(r"([.#])([\w-]+)", m.group(2))
    return m.group(1), {v for k, v in parts if k == "#"}, {v for k, v in parts if k == "."}


def _fits(compound, element) -> bool:
    tag, ids, classes = compound
    return (not tag or tag == element[0]) and ids <= element[1] and classes <= element[2]


def _matches(selector: str, path: list) -> bool:
    """Does a descendant selector match the last element of `path` (root first)?"""
    compounds = [_compound(c) for c in selector.split()]
    if not compounds or None in compounds or not _fits(compounds[-1], path[-1]):
        return False
    n = len(path) - 2
    for compound in reversed(compounds[:-1]):
        while n >= 0 and not _fits(compound, path[n]):
            n -= 1
        if n < 0:
            return False
        n -= 1
    return True


def _specificity(selector: str) -> tuple[int, int, int]:
    compounds = [_compound(c) for c in selector.split()]
    return (sum(len(c[1]) for c in compounds), sum(len(c[2]) for c in compounds),
            sum(1 for c in compounds if c[0]))


def cap_of(css: Sheet, path: list, laptop: bool) -> str:
    """The max-width the cascade gives the last element of `path`: the most specific matching rule, the
    later one on a tie, from the top level and, from 960 px up, the laptop block."""
    contexts = [(), (LAPTOP,)] if laptop else [()]
    best = None
    for order, rule in enumerate(css.rules):
        if rule.context not in contexts or rule.get("max-width") is None:
            continue
        for selector in rule.selectors:
            if _matches(selector, path):
                key = (_specificity(selector), order)
                if best is None or key > best[0]:
                    best = (key, rule.get("max-width"))
    return best[1] if best else "none"


def _el(tag: str, *classes: str, id_: str = "") -> tuple:
    return (tag, {id_} if id_ else set(), set(classes))


# (where the chart sits, root first) -> (its cap below 960 px, its cap from 960 px up)
PLACED = {
    "a chart in a plain card": ([_el("div", "card"), _el("svg", "chart")], ("336px", "336px")),
    "a small chart in a plain card": ([_el("div", "card"), _el("svg", "chart", "small")], ("149px", "149px")),
    "a chart in a sheet": ([_el("div", "sheet"), _el("svg", "chart")], ("336px", "none")),
    "a small chart in a sheet": ([_el("div", "sheet"), _el("svg", "chart", "small")], ("149px", "none")),
    "a Today sheet's chart": ([_el("div", "glance"), _el("div", "sheet"), _el("div", "panel"), _el("svg", "chart")],
                              ("336px", "none")),
    "the Today pair": ([_el("div", "glance"), _el("svg", "chart", "small")], ("149px", "261px")),
    "the Today pair in its chart card": ([_el("div", "glance"), _el("div", "pair"),
                                          _el("section", "card", "chart-card"), _el("svg", "chart", "small")],
                                         ("149px", "261px")),
    "a goal chart": ([_el("li", "goal"), _el("svg", "chart")], ("336px", "373px")),
    "the body weight chart": ([_el("main", "page", "progress"), _el("section", "card", "bw-card", id_="body-weight"),
                               _el("div", "bw-wrap"), _el("svg", "chart", id_="bodyweight-chart")],
                              ("336px", "600px")),
    "a Progress sheet's chart": ([_el("main", "page", "progress"), _el("div", "glance"), _el("div", "sheet"),
                                  _el("div", "panel"), _el("svg", "chart")], ("336px", "none")),
    "the lift chart": ([_el("div", "chart-card"), _el("svg", "chart", id_="progress-chart")], ("336px", "690px")),
    "the pace chart": ([_el("div", "pace-card"), _el("svg", "chart", id_="chart-pace")], ("336px", "403px")),
}


@pytest.mark.parametrize("place", sorted(PLACED))
def test_each_chart_gets_its_cap_by_the_cascade(css, place):
    """The tie included: .sheet svg.chart and svg.chart.small are both (0,2,1), and the laptop rule comes
    later, so a small chart in a sheet has no cap from 960 px up, as before."""
    path, (phone, laptop) = PLACED[place]
    assert (cap_of(css, path, False), cap_of(css, path, True)) == (phone, laptop)


def test_the_cascade_model_reads_selectors_as_a_browser_would():
    assert _matches("li.goal svg.chart", [_el("ul"), _el("li", "goal"), _el("div"), _el("svg", "chart")])
    assert not _matches("li.goal svg.chart", [_el("li"), _el("svg", "chart")])
    assert not _matches(".sheet svg.chart:not(.small)", [_el("div", "sheet"), _el("svg", "chart")])
    assert _specificity("#x svg.chart") == (1, 1, 1) and _specificity(".glance svg.chart.small") == (0, 3, 1)


def test_charts_size_their_margins_for_the_stylesheets_phone_text(css):
    assert _px(css.value("svg.chart .axis", "font-size")) == charts.AXIS
    assert _px(css.value("svg.chart .goal-label", "font-size")) == charts.AXIS
    assert _px(css.value("svg.chart.small .axis", "font-size")) == charts.SMALL_AXIS
    laptop = [(_px(v), r.selector) for r in css.rules if r.context == (LAPTOP,)
              and any(".axis" in s for s in r.selectors) for p, v, _ in r.decls if p == "font-size"]
    big = [(size, sel) for size, sel in laptop if size > (charts.SMALL_AXIS if ".small" in sel else charts.AXIS)]
    assert laptop and not big  # no chart's text is bigger in its own units than on a phone


def test_no_page_wide_clip_hides_sideways_overflow(css):
    for selector in ("html", "body"):
        for rule in css.find(selector):
            assert rule.get("overflow-x") is None and rule.get("overflow") is None, selector


COSMETIC = {"padding-bottom", "border", "border-color", "background", "background-color"}


def test_has_is_only_ever_cosmetic(css):
    """A browser without :has() keeps every layout: a past day is the class past on main.page.today."""
    for rule in css.rules:
        if ":has(" in rule.selector:
            assert {p for p, _, _ in rule.decls} <= COSMETIC, rule.selector
    assert css.value(".page.today.past > .hero", "float", (LAPTOP,)) == "none"


def test_chart_cards_take_the_card_gap_and_padding(css):
    """Section L, Spacing: cards 12 px apart on a phone and 16 px on a laptop, card padding 20 px."""
    assert css.value(".pair", "gap") == "var(--gap)" and css.value(".chart-card", "padding") == "var(--pad)"
    assert not css.find(".pair", (LAPTOP,)) and not css.find(".chart-card", (LAPTOP,))
    assert (root(css).get("--gap"), root(css).get("--pad"), css.value(":root", "--gap", (LAPTOP,))) ==         ("12px", "20px", "16px")


def test_the_behind_line_reads_as_muted_words_and_sits_under_the_facts_on_a_laptop(css):
    """Goals B: the behind line, p.goal-ask, looks as p.muted does on a phone. On a laptop it takes the facts' column,
    under them, and spans the row the actions take, so the actions stay under the chart (no row number: the grid's
    own placement keeps the markup order). Its rules are the only ones it has."""
    for prop in ("color", "font-size"):
        assert css.value("p.goal-ask", prop) == css.value(".muted", prop), prop
    assert css.value("li.goal > p.goal-ask", "grid-column", (LAPTOP,)) == css.value(
        "li.goal > dl.goal-facts", "grid-column", (LAPTOP,)) == "2"
    assert css.value("li.goal > p.goal-ask", "grid-row", (LAPTOP,)) == "span 2"
    assert css.value("li.goal > .goal-actions", "grid-column", (LAPTOP,)) == "1"
    assert [r.selector for r in css.rules if "goal-ask" in r.selector] == ["p.goal-ask", "li.goal > p.goal-ask"]


def test_the_set_a_goal_forms_parts_each_have_their_rule(css):
    """Goals C: the segments a row of 44 px pills, the current one filled white; the form a grid of stacked fields;
    the hint and the grey line in --text-3; an error under its field in --err, its input bordered in --err. Each
    part the form draws is already styled, so pass B14 adds no rule."""
    assert css.value(".segments", "display") == "flex"
    assert css.value(".segments a", "min-height") == "44px"
    assert css.value('.segments a[aria-current="true"]', "background") == "var(--tab-on)"
    assert css.value('.segments a[aria-current="true"]', "color") == "var(--on-primary)"
    assert css.value("form.goal-form", "display") == css.value(".field", "display") == "grid"
    assert css.value("p.hint", "color") == css.value(".small", "color") == "var(--text-3)"
    assert css.value("p.error", "margin-top") == "6px" and css.value(".error", "color") == "var(--err)"
    assert css.value('[aria-invalid="true"]', "border") == "1.5px solid var(--err)"
    assert css.value("div.error", "border") == "1.5px solid var(--err)"


def test_a_wide_cell_spans_its_stacked_row_below_720_px_only(css):
    """rev_pbatch P1: a lift's reason sits in td.wide-cell, and below 720 px, where a row table's row is a grid of two
    columns, that cell spans the row, so it never runs over Last trained. Above it the cell is an ordinary cell."""
    assert css.value("table.rows tr", "display", (STACKED,)) == "grid"
    assert css.value("table.rows tr", "grid-template-columns", (STACKED,)) == "repeat(2, minmax(0, 1fr))"
    assert css.value("table.rows td.wide-cell", "grid-column", (STACKED,)) == "1 / -1"
    assert [r.context for r in css.rules if "table.rows td.wide-cell" in r.selectors] == [(STACKED,)]


def test_the_foods_pages_parts_each_have_their_rule(css):
    """Foods (pass B15): on a laptop Saved foods takes columns 1 to 8 and Save a food 9 to 12, under the page head,
    the banner and the strip, which span both; the grey line under the h1 in --text-2; the table in its sideways
    scrolling wrap; the empty card dashed; the fold-out's plus turns when open; the strips and the edit page's back
    link and form are the edit pages' own. Each part the two pages draw is already styled, so pass B15 adds no rule."""
    assert css.value(".foods-page .saved-foods", "grid-column", (LAPTOP,)) == "1 / span 8"
    assert css.value(".foods-page .save-food", "grid-column", (LAPTOP,)) == "9 / -1"
    assert css.value(".page > *", "grid-column", (LAPTOP,)) == "1 / -1"
    assert css.value(".page-head .lede", "color") == "var(--text-2)"
    assert css.value(".page-head .lede", "flex-basis") == "100%"
    assert css.value("div.table-wrap", "overflow-x") == "auto"
    assert css.value(".card.is-empty", "border") == "1.5px dashed var(--line-strong)"
    assert css.value("p.empty-line", "color") == "var(--text-2)"
    assert css.value("details.add[open] > summary::before", "rotate") == "45deg"
    assert css.value("div.ok.undo form", "margin-left") == "auto" and css.value("p.ok", "display") == "flex"
    assert css.value(".back", "min-height") == "44px" and css.value(".form-page > *", "max-width") == "640px"
    assert css.value("form.stack", "display") == css.value("details.add > form", "display") == "grid"
    assert css.value(".field .hint", "color") == "var(--text-3)"


def test_the_settings_pages_parts_each_have_their_rule(css):
    """Settings and Delete my account (pass B16): on a laptop the six cards take 6 columns each, placed row by row,
    under the head and the banner, which span both. The card's Sign out shows on a phone only and the top bar's on a
    laptop only. The radio cards and the add-back row at least 44 px, the chosen one outlined. The delete link in --err,
    the secondary and danger buttons. Delete my account's card at most 480 px, centred on a laptop. Each part the two
    pages draw is already styled, so pass B16 adds no rule."""
    assert css.value(".settings-page > .card", "grid-column", (LAPTOP,)) == "span 6"
    assert css.value(".page > *", "grid-column", (LAPTOP,)) == "1 / -1"
    assert css.value(".card .sign-out", "display") == "block" and css.value(".top .sign-out", "display") == "none"
    assert css.value(".card .sign-out", "display", (LAPTOP,)) == "none"
    assert css.value(".top .sign-out", "display", (LAPTOP,)) == "block"
    assert css.value("label.choice", "min-height") == "44px"
    assert css.value("fieldset.choices label.choice", "border") == "1px solid var(--line-strong)"
    assert css.value("fieldset.choices label.choice:has(input:checked)", "border-color") == "var(--text)"
    assert css.value("label.choice strong", "display") == "block"
    assert css.value("a.is-danger", "color") == "var(--err)" and css.value("a.action", "min-height") == "44px"
    assert css.value(".secondary", "background") == "var(--raised)"
    assert css.value("button.danger", "background") == "var(--err)"
    assert css.value(".notice-page > *", "max-width") == "480px"
    assert css.value(".notice-page > *", "justify-self", (LAPTOP,)) == "center"
    assert css.value("dl.facts dt", "color") == "var(--text-2)" and css.value("div.error", "border") ==         "1.5px solid var(--err)"


def test_the_landings_parts_each_have_their_rule(css):
    """The landing (passes B17 and B18): on a laptop the first screen takes columns 1 to 5 and What it looks like 6 to
    12, Before you start 1 to 5, How to start 6 to 12 over three rows, Things to say first and Your pages 1 to 5,
    Your data 1 to 6 and How it is built 7 to 12. The h1, the one line and the grey second line, the button row, the
    plain link 44 px tall, the picture the card's width, the exchange's two bubbles (yours at the right on
    --raised-2, your assistant's outlined at the left), the caption and the plain list, the steps,
    the sentences to say, the facts list and the site footer. Each part the page draws but the list of assistants is
    already styled, so neither pass adds a rule."""
    assert css.value(".landing .landing-hero", "grid-column", (LAPTOP,)) == "1 / span 5"
    assert css.value(".landing .showcase", "grid-column", (LAPTOP,)) == "6 / -1"
    assert css.value(".landing .before", "grid-column", (LAPTOP,)) == "1 / span 5"
    assert css.value(".landing-hero h1", "font-size") == "44px"
    assert css.value(".landing .landing-hero h1", "font-size", (LAPTOP,)) == "64px"
    assert css.value(".landing-hero .one-line", "font-weight") == "600"
    assert css.value(".landing-hero .second", "color") == "var(--text-2)"
    assert css.value(".landing-hero .cta", "display") == "flex" and css.value(".landing-hero .cta", "flex-wrap") == "wrap"
    assert css.value(".plain-link", "min-height") == "44px"
    assert css.value(".primary", "background") == "var(--primary)" and css.value(".primary", "color") == "var(--on-primary)"
    assert css.value(".showcase img", "width") == "100%" and css.value(".showcase img", "height") == "auto"
    assert css.value(".exchange", "display") == "flex" and css.value(".exchange", "flex-direction") == "column"
    assert css.value(".said.you", "align-self") == "flex-end" and css.value(".said.you", "background") == "var(--raised-2)"
    assert css.value(".said.claude", "align-self") == "flex-start"
    assert css.value(".said.claude", "border") == "1px solid var(--line)"
    assert css.value(".said .who", "display") == "block"
    assert css.value(".caption", "color") == "var(--text-3)"
    assert css.value("ul.plain-list li", "color") == "var(--text-2)"
    assert css.value(".card-head", "display") == "flex"
    assert css.value("p.notice", "padding") == "12px 16px"  # the line in the button's place without web sign-in
    assert css.value(".landing .start", "grid-column", (LAPTOP,)) == "6 / -1"
    assert css.value(".landing .start", "grid-row", (LAPTOP,)) == "span 3"
    assert css.value(".landing .say-first", "grid-column", (LAPTOP,)) == "1 / span 5"
    assert css.value(".landing .web-pages", "grid-column", (LAPTOP,)) == "1 / span 5"
    assert css.value(".landing .your-data", "grid-column", (LAPTOP,)) == "1 / span 6"
    assert css.value(".landing .built", "grid-column", (LAPTOP,)) == "7 / -1"
    assert css.value("ol.steps", "display") == "grid" and css.value("ol.steps .step-title", "font-weight") == "600"
    assert css.value("ul.say", "display") == "grid" and css.value("ul.say .does", "display") == "block"
    assert css.value(".list-label", "color") == "var(--text-3)" and css.value("dl.facts-list", "display") == "grid"
    assert css.value(".site-foot", "display") == "flex" and css.value(".site-foot .by", "flex-basis") == "100%"


# ---------------------------------------------------------------- the new look (new-look-slice-1.md)

def test_the_night_block_holds_every_colour_token_at_its_value(css):
    """Section 7: the night :root holds every colour token the day one does, each at its night value, and comes
    after the day :root, so the night values win when the phone is set to dark."""
    assert set(NIGHT_TOKENS) == set(TOKENS)
    assert night_tokens(css) == NIGHT_TOKENS
    assert len(night_root(css).decls) == len(NIGHT_TOKENS)
    assert css.rules.index(root(css)) < css.rules.index(night_root(css))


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


def test_the_card_is_a_sticker_with_a_rough_cut(css):
    assert css.value(".card", "box-shadow") == "inset 0 0 0 1.5px var(--line-strong), 3px 3px 0 var(--shadow)"
    assert css.value("li.goal", "box-shadow") == css.value(".card", "box-shadow")
    assert css.value(".card", "border-radius") == "var(--r-card)"
    assert root(css).get("--r-card") == "7px 13px 9px 12px / 12px 8px 13px 7px"
    assert not any(p == "clip-path" for r in css.rules if ".card" in r.selectors for p, _, _ in r.decls)
    # Only a card carries the offset shadow: it sits on the page, where at night --shadow is the page colour.
    shadowed = [r.selectors for r in css.rules if any("var(--shadow)" in v for _, v, _ in r.decls)]
    assert shadowed == [[".card", "li.goal"]]
    assert NIGHT_TOKENS["--shadow"] == NIGHT_TOKENS["--bg"]


def test_the_paper_is_a_dot_grid_drawn_by_a_gradient(css):
    assert css.value("body", "background") == "var(--bg)"
    assert css.value("body", "background-image") == "radial-gradient(var(--dot) 1px, transparent 1.4px)"
    assert css.value("body", "background-size") == "18px 18px"


def test_the_lit_tab_carries_a_tick_drawn_in_css(css):
    """No character and no picture: two borders of a small box, turned, out of the flow so the tab keeps its size."""
    tick = '.tab[aria-current="page"]::after'
    assert css.value(tick, "content") == '""'
    assert css.value(tick, "position") == "absolute" and css.value(".tab", "position") == "relative"
    assert css.value(tick, "border") == "solid var(--on-primary)"
    assert css.value(tick, "border-width") == "0 2px 2px 0"
    assert css.value(tick, "rotate") == "45deg"
    assert css.value(tick, "top", (LAPTOP,)) == "6px" and css.value(tick, "right", (LAPTOP,)) == "11px"
    assert not any("url(" in v for r in css.rules if tick in r.selectors for _, v, _ in r.decls)


# Section 4, Rules that change colour role: selector -> (property, value).
ROLES = {
    '.tab[aria-current="page"]': ("background", "var(--tab-on)"),
    '.segments a[aria-current="true"]': ("background", "var(--tab-on)"),
    ".primary": ("background", "var(--primary)"),
    '.primary:not(:disabled, [aria-disabled="true"]):hover': ("background", "var(--primary-hover)"),
    "button.danger": ("color", "var(--on-err)"),
    "svg.chart .bar": ("fill", "var(--fill)"),
    "a.pill.is-lift::before": ("background", "var(--fill)"),
    ".key.is-lift": ("background", "var(--fill)"),
    "a.aside": ("color", "var(--link)"),
    ".plain-link": ("color", "var(--link)"),
    "div.ok.undo button.link": ("color", "var(--link)"),
}


@pytest.mark.parametrize("selector", sorted(ROLES))
def test_each_rule_that_changes_colour_role(css, selector):
    prop, value = ROLES[selector]
    assert css.value(selector, prop) == value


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


def test_a_shadow_that_is_not_a_ring_is_only_the_cards(css):
    offsets = [(r.selector, t) for r in css.rules for p, v, _ in r.decls if p == "box-shadow"
               for ring, t in _layers(v) if not ring]
    assert offsets == [(".card, li.goal", "--shadow"), ('.bw-card .segments a[aria-current="true"], '
                                                        '.chart-card .segments a[aria-current="true"]', "--chip-shadow")]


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


# ---------------------------------------------------------------- the fix round's other parts

def test_a_chosen_choice_card_shows_by_day(css):
    """By day the chosen card's outline (--text) is the same ink as the others' (--line-strong), and a :has() rule
    may only change cosmetic properties: the chosen card takes the --raised-2 fill as well."""
    chosen = "fieldset.choices label.choice:has(input:checked)"
    assert css.value(chosen, "background") == "var(--raised-2)" and css.value(chosen, "border-color") == "var(--text)"
    assert TOKENS["--text"] == TOKENS["--line-strong"]  # why the outline alone does not show it by day
    assert round(ratio(TOKENS["--raised-2"], TOKENS["--surface"]), 2) == 1.17
    assert round(ratio(NIGHT_TOKENS["--raised-2"], NIGHT_TOKENS["--surface"]), 2) == 1.34
    allowed = allowed_pairs()
    assert {("--text", "--raised-2"), ("--text-2", "--raised-2")} <= set(allowed)
    assert css.value("fieldset.choices label.choice", "color") == "var(--text-2)"


def _specificity_of(selector: str) -> tuple[int, int, int]:
    """(ids, classes, attributes and pseudo-classes, types) for a selector with no :not() or :is()."""
    plain = re.sub(r"::[\w-]+", "", selector)
    ids = len(re.findall(r"#[\w-]+", plain))
    classes = len(re.findall(r"\.[\w-]+", plain)) + len(re.findall(r"\[[^\]]*\]", plain))
    classes += len(re.findall(r"(?<!:):[\w-]+", plain))
    types = len(re.findall(r"(?:^|[\s>+~])([a-z][\w-]*)", plain))
    return ids, classes, types


# The lit tab and the current segment: (its rule, the element's own selector).
LIT = {'.tab[aria-current="page"]': ".tab", '.segments a[aria-current="true"]': ".segments a"}


@pytest.mark.parametrize("lit", sorted(LIT))
def test_a_lit_tab_or_segment_keeps_its_colours_under_the_pointer(css, lit):
    """The lit rule ties a hover, press or focus rule of the same element on specificity, so it must come later:
    at night a hover's --text on the grey --tab-on would be 1.73."""
    assert _specificity_of('.tab[aria-current="page"]') == _specificity_of(".tab:hover") == (0, 2, 0)
    assert _specificity_of(".segments a:hover") == (0, 2, 1)
    [rule] = css.find(lit)
    painted = {p for p, _, _ in rule.decls}
    rivals = [r for r in css.rules if r.context in ((), (LAPTOP,))
              for state in (":hover", ":active", ":focus-visible") if LIT[lit] + state in r.selectors
              and {p for p, _, _ in r.decls} & painted]
    assert rivals
    for rival in rivals:
        assert ((_specificity_of(LIT[lit] + ":hover"), css.rules.index(rival))
                < (_specificity_of(lit), css.rules.index(rule))), rival.selector
    night = night_tokens(css)
    assert _token(rule.get("color")) == "--on-primary" and _token(rule.get("background")) == "--tab-on"
    assert ratio(night["--on-primary"], night["--tab-on"]) >= TEXT
    assert round(ratio(night["--text"], night["--tab-on"]), 2) == 1.73


def test_only_the_page_paints_the_paper_colour_so_the_dots_show(css):
    painters = [r.selector for r in css.rules
                if any(p in FILL_PROPS and "var(--bg)" in v for p, v, _ in r.decls)]
    assert painters == ["html", "body"]
    for footer in (".attribution", ".site-foot"):
        assert not [p for r in css.find(footer) for p, _, _ in r.decls if p.startswith("background")], footer


def test_every_weight_is_one_the_text_font_draws(css):
    """DM Sans is declared for 100 to 1000, so none is faked. The look uses 400 to 700 of them."""
    weights = [(r.selector, v) for r in css.rules if r.selector != "@font-face"
               for p, v, _ in r.decls if p == "font-weight"]
    weights += [(r.selector, v.split()[0]) for r in css.rules for p, v, _ in r.decls
                if p == "font" and v.split()[0].isdigit()]
    assert len(weights) > 50
    assert not [(s, v) for s, v in weights if not 400 <= int(v) <= 700]
    assert dict(FONTS.values())["DM Sans"] == "100 1000"


def test_the_back_link_has_the_secondary_buttons_edge(css):
    """Previous day and the other back links: on the cream page the --surface fill alone shows almost no edge."""
    ring = "inset 0 0 0 1.5px var(--line-strong)"
    assert css.value(".back", "box-shadow") == css.value(".secondary", "box-shadow") == ring
    assert css.value(".back", "background") == "var(--surface)" and css.value(".card .back", "background") == \
        "var(--raised)"
    assert {("--line-strong", "--surface"), ("--line-strong", "--raised")} <= set(allowed_pairs())
