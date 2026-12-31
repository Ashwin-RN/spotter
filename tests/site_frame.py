"""What the frame of a public page holds (app/templates/site), as check functions. Every page a visitor meets is drawn in it:
Home, Set up, First day, Questions, Why Spotter, What it can do, Food photos, sign-in, the choices, the policies and every message. The signed-in pages keep base.html,
whose rules are in test_page_rules.py.

Each check takes a page as test_page_rules.Seen (its markup, its elements, who sees it) and returns a list of findings: an
empty one means clean. Every expectation is written here, never read from the app."""

from __future__ import annotations

import re

STATIC = "/static/site/"
VERSION = re.compile(r"\?v=[0-9a-f]{12}")
HOME, WORDS, FORMS, BOARD = "home", "words", "forms", "board"
# The pages with an address of their own, and which kind of page each is. Any other page in this frame is one of FORMS.
KINDS = {"/": HOME, "/setup": WORDS, "/hi": WORDS, "/faq": WORDS, "/why": WORDS, "/what-it-can-do": WORDS, "/food-photos": WORDS}
SHEETS = {HOME: ["base.css", "home.css"], WORDS: ["base.css", "pages.css"],
          FORMS: ["base.css", "pages.css", "app-pages.css"], BOARD: ["signed-in.css"]}
SCRIPTS = {HOME: ["story.js", "page.js"], WORDS: ["page.js"], FORMS: [], BOARD: ["page.js", "tabs.js"]}
NO_SCRIPT = ("/settings/delete",)  # it takes an account away, so nothing runs on it but the line for a missing time zone
TIME_ZONE = "/static/time-zone.js"
METAS = [("viewport", "width=device-width, initial-scale=1, viewport-fit=cover"), ("referrer", "no-referrer"),
         ("color-scheme", "dark"), ("theme-color", "#07080b")]
ICONS = [{"rel": "icon", "href": "/static/favicon.svg", "type": "image/svg+xml"},
         {"rel": "icon", "href": "/static/favicon.ico", "sizes": "32x32"},
         {"rel": "apple-touch-icon", "href": "/static/apple-touch-icon.png"}]
FONTS = [{"rel": "preload", "href": f"{STATIC}fonts/{name}.woff2", "as": "font", "type": "font/woff2", "crossorigin": ""}
         for name in ("bebas-neue", "dm-sans")]
# What a search engine and a shared link read, on the 7 pages with an address. The last ones need the site's own address.
SEARCH = ["description", "og:site_name", "og:type", "og:title", "og:description"]
SHARED = ["og:url", "og:image", "og:image:width", "og:image:height", "og:image:alt", "twitter:card"]
TABS = [("today", "/today", "Today"), ("progress", "/progress", "Progress"), ("goals", "/goals", "Goals"),
        ("settings", "/settings", "Settings")]


def drawn(s) -> bool:
    """True for a page in the public pages' frame."""
    return f'href="{STATIC}base.css?v=' in s.markup


def board(s) -> bool:
    """True for one of the 4 pages behind the tabs, which share the site's black, type and page.js (signed-in-look.md)."""
    return f'href="{STATIC}signed-in.css?v=' in s.markup


def kind_of(s) -> str:
    return BOARD if board(s) else FORMS if s.message else KINDS.get(s.address.split("?")[0], FORMS)


def _files(addresses: list[str]) -> tuple[list[str], list[str]]:
    """The names of these addresses, and a finding for each that is not a file of the site's with its version."""
    names, out = [], []
    for address in addresses:
        name, version = address.partition("?")[0], address[len(address.partition("?")[0]):]
        if not name.startswith(STATIC) or not VERSION.fullmatch(version):
            out.append(f"not a file of the site's with its version: {address!r}")
        names.append(name.removeprefix(STATIC))
    return names, out


def head_findings(s) -> list[str]:
    """One title, the metas, the icons, the fonts (the 4 signed-in pages have one, the others 2) and the kind's own style sheets. A page with an address of its own also says what a
    search engine and a shared link show of it, each once; no other page does."""
    heads = s.dom.find_all("head")
    if len(heads) != 1:
        return [f"{len(heads)} heads"]
    [head], kind, out = heads, kind_of(s), []
    if len(head.find_all("title")) != 1:
        out.append(f"{len(head.find_all('title'))} titles")
    metas = [(m.attrs.get("name") or m.attrs.get("property") or "charset", m.attrs.get("content", m.attrs.get("charset")))
             for m in head.find_all("meta")]
    links = [n.attrs for n in head.find_all("link")]
    sheets, wrong = _files([a["href"] for a in links if a.get("rel") == "stylesheet"])
    out += wrong + ([] if sheets == SHEETS[kind] else [f"the style sheets are {sheets}, not {SHEETS[kind]}"])
    canonical = [a["href"] for a in links if a.get("rel") == "canonical"]
    rest = [a for a in links if a.get("rel") not in ("stylesheet", "canonical")]
    if rest != ICONS + (FONTS[:1] if kind == BOARD else FONTS):
        out.append(f"the other links are {rest}")
    said = dict(metas)
    want = ["charset", *(name for name, _ in METAS)] + ([] if kind in (FORMS, BOARD) else SEARCH + (SHARED if canonical else []))
    if sorted(name for name, _ in metas) != sorted(want):
        out.append(f"the metas are {sorted(name for name, _ in metas)}, not {sorted(want)}")
    out += [f"{name} says {said.get(name)!r}" for name, value in METAS if said.get(name) != value]
    if kind in (FORMS, BOARD):
        return out + (["a canonical address on a page with none"] if canonical else [])
    [title] = head.find_all("title")
    if said.get("og:title") != title.text() or said.get("og:description") != said.get("description"):
        out.append("the shared words are not the page's title and description")
    if canonical:
        site = canonical[0][:-len(s.address.split("?")[0])]
        if len(canonical) != 1 or not re.fullmatch(r"https?://[^/\s]+", site) or said.get("og:url") != canonical[0]:
            out.append(f"the page's own address is {canonical} and {said.get('og:url')!r}")
        if said.get("og:image") != f"{site}{STATIC}img/share.jpg":
            out.append(f"the shared picture is {said.get('og:image')!r}")
    return out


def script_findings(s) -> list[str]:
    """The kind's own scripts, each an empty file of the site's, and time-zone.js last, only for a person with no time zone, on
    a page that is no message: that one has no form for it."""
    scripts = s.dom.find_all("script")
    out = ["a script with code inside"] if any(n.text() for n in scripts) else []
    out += [f"a script tag says {sorted(n.attrs)}" for n in scripts if set(n.attrs) - {"src", "type", "defer"}]
    addresses = [n.attrs.get("src", "") for n in scripts]
    if s.signed_in and s.zone_missing and not s.message:
        if addresses[-1:] != [TIME_ZONE]:
            return out + ["no time-zone.js for a person with no time zone"]
        addresses.pop()
    names, wrong = _files(addresses)
    want = [] if s.address.split("?")[0] in NO_SCRIPT else SCRIPTS[kind_of(s)]
    return out + wrong + ([] if names == want else [f"the scripts are {names}, not {want}"])


def nav_findings(s) -> list[str]:
    """Signed out: the name, the menu (4 parts of Home, Why Spotter, What it can do, First day, Questions), Sign in while web sign-in is set up, and Add
    Spotter. Signed in: the name, the 4 tabs and Sign out. Home keeps its own bar in both: the menu's 4 parts are its own, and
    the way in is Today or Sign in. The Menu button opens the menu, and the one button that stops the motion is in the story."""
    bars = s.dom.find_all("header")
    if len(bars) != 1:
        return [f"{len(bars)} headers"]
    [bar], out = bars, []
    links = [(a.attrs.get("href"), a.text()) for a in bar.find_all("a")]
    way_in = [("/today", "Today")] if s.signed_in else [("/sign-in", "Sign in")] if s.web_ready else []
    posts = [(f.attrs.get("method"), f.attrs.get("action")) for f in bar.find_all("form")]
    home = kind_of(s) == HOME
    menu = [(("" if home else "/") + f"#{part}", words) for part, words in (("your-day", "Your day"), ("switch-ai", "Switch AI"),
            ("progress", "Progress"), ("price", "Price"))] + [("/why", "Why Spotter"), ("/what-it-can-do", "What it can do"),
            ("/hi", "First day"), ("/faq", "Questions")]
    if home or not s.signed_in:
        if [(b.text(), b.attrs.get("popovertarget")) for b in bar.find_all("button")] != [("Menu", "menu")] or \
                [n.attrs.get("id") for n in bar.find_all("nav")] != ["menu"]:
            out.append("the bar's menu has no button that opens it")
    if home:
        if links != menu + way_in + [("#set-it-up", "Add Spotter")] or posts:
            out.append(f"Home's bar holds {links} and {posts}")
        if [b.attrs.get("aria-label") for b in s.dom.find_all("button", cls="hold")] != ["Hold the picture still"]:
            out.append("Home has no one button that stops its motion")
        return out
    if not s.signed_in:
        if links != [("/", "Spotter")] + menu + way_in + [("/setup", "Add Spotter")] or posts or bar.find_all(cls="tab"):
            out.append(f"the signed-out bar holds {links}")
        return out
    tab, _ = s.expected()
    if links != [("/", "Spotter")] + [(address, label) for _, address, label in TABS]:
        out.append(f"the signed-in bar holds {links}")
    if [a.attrs.get("href") for a in bar.find_all("a") if "aria-current" in a.attrs] != \
            [address for name, address, _ in TABS if name == tab]:
        out.append(f"the current tab is not {tab}")
    tokens = [i.attrs.get("value") for i in bar.find_all("input") if i.attrs.get("name") == "csrf_token"]
    if posts != [("post", "/sign-out")] or len(tokens) != 1 or not tokens[0]:
        out.append("no Sign out form with its token")
    return out


def section_findings(s) -> list[str]:
    """Every section in main is named by a heading of its own, and every id on the page is there once."""
    [main] = s.dom.find_all("main")
    ids = [n.attrs["id"] for n in s.dom.iter() if "id" in n.attrs]
    out = [f"the id {i!r} is on the page {ids.count(i)} times" for i in sorted(set(ids)) if ids.count(i) > 1]
    for section in main.find_all("section"):
        named = [n for n in section.iter() if n.attrs.get("id") == section.attrs.get("aria-labelledby")]
        if [n.tag for n in named] not in (["h1"], ["h2"]):
            out.append(f"a section with no heading of its own: {section.attrs}")
    return out
