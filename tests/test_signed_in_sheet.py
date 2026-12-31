"""app/static/site/signed-in.css, read by sheet.py: contrast from its own colours, the size of what a person
taps, the ring on what has the focus, no movement for a person who asked for none, no word broken and nothing hidden, and no class
without a rule. The font and the smallest letter are test_one_font.py's."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import web
from tests.sheet import HEX, NO_PREFERENCE, Sheet, ratio

PATH = Path(web.HERE) / "static" / "site" / "signed-in.css"
CSS = Sheet(PATH.read_text(encoding="utf-8").replace("}", ";}"))  # the sheet leaves out the last semicolon of a rule
TOKENS = {p: v for r in CSS.find(":root") for p, v, _ in r.decls if p.startswith("--") and HEX.fullmatch(v)}
SURFACES = ("--page", "--panel", "--press")  # what words stand on: the page, a panel, a button or a box
NAMED_ON = ("--page", "--panel")  # an area's own colour names a panel, never a button or a box
AREAS = ("--food", "--lifts", "--cardio", "--body")
TOKEN = re.compile(r"var\((--[a-z0-9-]+)")


def test_the_sheet_is_read_whole():
    assert CSS.blocks == CSS.text.count("{") and len(CSS.rules) > 250 and {*SURFACES, *AREAS, "--ink", "--ink-2", "--danger"} <= set(TOKENS)


@pytest.mark.parametrize("bad", ["a { color: red }", "a { color: red; ", "a { color: red; } }", "/* open", "b"])
def test_the_parser_refuses_what_it_cannot_read(bad):
    with pytest.raises(AssertionError):
        Sheet(bad)


def test_every_var_names_a_token_that_exists():
    named = {p for r in CSS.rules for p, _, _ in r.decls if p.startswith("--")}
    assert set(TOKEN.findall(CSS.text)) <= named


def test_figures_line_up():
    assert CSS.value("body", "font-variant-numeric") == "tabular-nums"


def test_every_colour_of_words_can_be_read_on_everything_words_stand_on():
    """A rule that gives its words the page's own black paints what is under them itself: that pair is held instead."""
    seen = set()
    for rule in CSS.rules:
        said = rule.get("color")
        if said is None or said in ("inherit", "currentColor"):
            continue
        names = AREAS if TOKEN.findall(said)[:1] == ["--hue"] else tuple(TOKEN.findall(said))
        assert names and set(names) <= set(TOKENS), (rule.selector, said)
        under = TOKEN.findall(rule.get("background") or "") if names == ("--page",) else NAMED_ON if names == AREAS else SURFACES
        for ground in [g for u in under for g in (AREAS if u == "--hue" else (u,))]:
            for name in names:
                seen.add(name)
                assert ratio(TOKENS[name], TOKENS[ground]) >= 4.5, (rule.selector, name, ground)
        assert under, rule.selector
    assert {"--ink", "--ink-2", "--mine", "--danger", "--page"} <= seen


@pytest.mark.parametrize("selector, prop", [(".field select", "box-shadow"), (".choice input", "border"), ("button.danger", "box-shadow")])
def test_the_edge_of_what_is_filled_in_or_takes_things_away_is_seen(selector, prop):
    value = CSS.value(selector, prop)
    [colour] = HEX.findall(value) or [TOKENS[name] for name in TOKEN.findall(value)]
    assert all(ratio(colour, TOKENS[ground]) >= 3 for ground in ("--panel", "--press"))


def px(value: str) -> float:
    number = float(re.match(r"[\d.]+", value)[0])
    return number * 16 if value.endswith("rem") else number


@pytest.mark.parametrize("selector", [
    ".tab", "summary", ".go", ".action", ".link", ".entry-actions a", ".primary", ".secondary", "button.danger", ".field input", ".field select",
    ".field textarea", ".choice", ".segments a", ".week a", ".day-nav a", ".copy button", ".site-foot a", ".first"])
def test_what_a_person_taps_is_44_px_high_or_more(selector):
    assert px(CSS.value(selector, "min-height")) >= 44


def test_5_times_stand_in_1_row_at_320_px():
    """5 columns, as wide as each other. A name is 3 letters at most, and no letter is wider than its size."""
    assert CSS.value(".segments", "grid-template-columns") == "repeat(5, 1fr)"
    _, board = CSS.value(".board", "padding").split()[:2]
    assert CSS.value(".panel", "padding").split()[1] == "var(--pad)"
    held = 320 - 2 * px(board) - 2 * px(CSS.value(":root", "--pad"))
    each = (held - 4 * px(CSS.value(".segments", "gap"))) / 5
    assert each == pytest.approx(52.8) and px(CSS.value(".segments a", "font-size")) * 3 <= each
    assert [len(frame["label"]) for frame in web.TIME_FRAMES] == [2, 2, 2, 2, 3]


def test_what_has_the_focus_has_a_ring_and_only_the_page_itself_goes_without():
    [ring] = CSS.find(":focus-visible")
    assert ring.get("outline") == "2px solid var(--ink)" and px(ring.get("outline-offset")) == 2
    assert [r.selector for r in CSS.rules if r.get("outline") in ("none", "0")] == ["main:focus"]


def test_nothing_moves_for_a_person_who_asked_for_less():
    moving = [r for r in CSS.rules for p, v, _ in r.decls if p.startswith(("animation", "transition")) and v != "none"]
    assert moving and all(NO_PREFERENCE in r.context for r in moving)


def test_no_word_is_broken_and_only_these_cut_what_runs_past_them():
    """What runs off the side is a fault to be seen: tools/ui_capture.py measures it on the drawn page."""
    said = [(p, v) for r in CSS.rules for p, v, _ in r.decls]
    assert not [one for one in said if one[0] == "word-break" or one[0] == "hyphens" or one == ("text-overflow", "ellipsis")]
    cut = {s for r in CSS.rules for p, v, _ in r.decls if p.startswith("overflow") and p not in ("overflow-wrap",) and v in ("hidden", "clip")
           for s in r.selectors}
    assert cut == {"body", ".panel", ".sr"}


# Classes a page that is not behind a tab may say with no rule for them: hooks of web.page, and the word estimate, which the text rules find
# by its class (test_pages_text.ESTIMATE_TAGS).
HOOKS = {"page", "out", "sign-out", "top", "tabs", "tag-estimate"}
HOOKS |= {"import-preview", "import-own", "import-lifts", "flagged"}  # places the browser tests of the import find by name


def test_every_class_of_a_page_not_behind_a_tab_has_a_rule():
    from tests.test_one_look import MOVED, OWNERS  # noqa: PLC0415
    ruled = set(re.findall(r"\.([a-zA-Z][\w-]*)", " ".join(r.selector for r in CSS.rules)))
    for name in [*MOVED, *OWNERS]:
        text = re.sub(r"{{.*?}}|{%.*?%}", "@", (Path(web.HERE) / "templates" / name).read_text(encoding="utf-8"), flags=re.S)
        said = {c for value in re.findall(r'class="([^"]*)"', text) for c in value.replace("@", " @ ").split() if c != "@" and c[-1] != "-"}
        assert said <= ruled | HOOKS, (name, sorted(said - ruled - HOOKS))
