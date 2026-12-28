"""T5, the markup part (stage 6, step 4): the rules every rendered page's markup keeps, on every GET page
in web.PAGES on the three accounts tests/test_pages_text.py uses, and / signed in and out.

Two tiers.
- The frame rules hold on every page now: no style= and no <style>, no data: URL, no outside resource (the
  SVG namespace attribute names none, so it is exempt), no inline event handler; the only script is
  time-zone.js, under its rule; the head carries the dark-only metas and one stylesheet link; the tabs and
  the header follow section L's Navigation table; main.page carries its page and width classes; the body
  is calm exactly when the page is marked. The icon and favicon files exist, are clean and answer 200.
- The page rules hold on the routes in test_pages_text.BUILT, which each step 4 pass extends when it
  rebuilds its page. A rule that already holds on every page today (EVERYWHERE) runs on every page.

Every expectation here is written from the contract, never read from web.py, so a wrong table in the app
turns a test red.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import event

from app import db, formatting, services, web
from tests.live import Bodyweight, SavedFood
from evals.four_weeks import four_weeks

from . import signed_in, site_frame
from . import text_rules as tr
from .test_pages_text import (ACCOUNTS, BUILT, CLAUDE_SKIPS, ENTRY_MODELS, ERROR_PAGES, FAVICON_LINKS, Node, _ids,
                              _no_break_units, as_drawn, entered_notes, entered_text, estimate_findings, fixed_day_goals,
                              get_paths, names_of, page_findings, parse, render_error_page, route_of, step_4_findings,
                              structure_findings)
from .test_web import FIXED_NOW, client, only_user, post, seam, sign_in, today_of, web_client  # noqa: F401 - fixtures
from .test_web import NO_WEB, landing_in

STATIC = Path(web.HERE) / "static"


# ---------------------------------------------------------------- what section L says, by route

# Navigation: the four tabs in order, (variant, address, label).
TABS = [("today", "/today", "Today"), ("progress", "/progress", "Progress"), ("goals", "/goals", "Goals"),
        ("settings", "/settings", "Settings")]
# Navigation's current-tab table and the Hooks table's page and width classes: route -> (tab, classes).
FRAME = {
    "/": (None, {"landing"}),
    "/hi": (None, {"privacy-page"}),
    "/day/{date}": ("today", {"today"}),
    "/entries/{kind}/{entry_id}/edit": ("today", {"form-page"}),
    "/progress": ("progress", {"progress"}),
    "/progress/{lift}": ("progress", {"lift-page"}),
    "/goals": ("goals", {"goals-page"}),
    "/foods": ("settings", {"foods-page"}),
    "/foods/{food_id}/edit": ("settings", {"form-page"}),
    "/routines": ("settings", {"foods-page"}),  # contract routines.md, R15: the frame class of Foods
    "/settings": ("settings", {"settings-page"}),
    "/settings/delete": ("settings", {"notice-page"}),
    "/settings/stop-health": ("settings", {"notice-page"}),  # consent-and-policy.md, K4: as Delete my account
    "/entries/{kind}/{entry_id}/delete": ("today", {"notice-page"}),  # 2026-12-15, delete by link: an entry's
}
# The delete page of a saved food, a routine or the program sits under Settings, as Foods and Routines do.
SETTINGS_DELETES = ("saved_food", "routine", "program")
MESSAGE = (None, {"notice-page"})  # 404, 500 and every message page
# The calm page: the address marks of a page after a write.
MARKS = ("saved", "deleted", "restored", "notes", "kind", "add")


@dataclass
class Seen:
    """One response and what the frame rules expect of it."""
    address: str
    markup: str
    signed_in: bool
    web_ready: bool = True
    zone_missing: bool = False
    message: bool = False       # a message or error page: no tab, notice-page
    calm: bool | None = None    # None: worked out from the address
    today: str = ""
    posted_to: str = ""         # a form sent back with its error: the route whose page it is
    dom: Node = field(init=False)

    def __post_init__(self):
        self.dom = parse(self.markup)

    @property
    def route(self) -> str:
        return self.posted_to or route_of(self.address)

    def expected(self) -> tuple[str | None, set[str]]:
        tab, classes = MESSAGE if self.message else FRAME[self.route]
        if (self.route == "/entries/{kind}/{entry_id}/delete" and not self.message
                and self.address.split("?")[0].split("/")[2] in SETTINGS_DELETES):
            tab = "settings"
        classes = {"page"} | classes
        if self.route == "/day/{date}" and not self.message and self.address.split("?")[0].split("/")[2] != self.today:
            classes.add("past")
        if not self.signed_in:
            classes.add("out")
        return (tab if self.signed_in else None), classes

    def expected_calm(self) -> bool:
        if self.calm is not None:
            return self.calm
        return bool(set(parse_qs(urlsplit(self.address).query, keep_blank_values=True)) & set(MARKS))


# ---------------------------------------------------------------- the frame rules

# Attributes that load something: each must name a Spotter address.
LOADS = {("script", "src"), ("link", "href"), ("img", "src"), ("img", "srcset"), ("iframe", "src"),
         ("frame", "src"), ("source", "src"), ("source", "srcset"), ("video", "src"), ("video", "poster"),
         ("audio", "src"), ("track", "src"), ("object", "data"), ("embed", "src"), ("input", "src"),
         ("image", "href"), ("use", "href"), ("form", "action"), ("button", "formaction")}
_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:", re.I)


def outside(value: str, srcset: bool = False) -> bool:
    """True when an address names another site (a scheme, or //host). A srcset is a comma-separated list of
    candidates, each an address and a size: every candidate is read."""
    candidates = [c.split()[0] for c in value.split(",") if c.strip()] if srcset else [value.strip()]
    return any(_SCHEME.match(c) or c.startswith("//") for c in candidates)


def resource_findings(s: Seen) -> list[str]:
    out = []
    if re.search(r"<style\b", s.markup, re.I):
        out.append("a <style> element")
    for node in s.dom.iter():
        for name, value in node.attrs.items():
            if name == "style":
                out.append(f"style= on <{node.tag}>")
            if name.startswith("on"):
                out.append(f"an inline handler {name}= on <{node.tag}>")
            if re.match(r"\s*data:", value, re.I) or re.search(r"url\(\s*['\"]?\s*data:", value, re.I):
                out.append(f"a data: URL in {name}= on <{node.tag}>")
            if node.attrs.get("rel") == "canonical":
                continue  # the page's own address, for a search engine: it loads nothing
            if ((node.tag, name) in LOADS or name.endswith(":href")) and outside(value, name == "srcset"):
                out.append(f"an outside resource {name}={value!r} on <{node.tag}>")
    return out


def script_findings(s: Seen) -> list[str]:
    """The one script is time-zone.js, empty, only on a page for a person with no time zone saved."""
    if site_frame.drawn(s) or site_frame.board(s):  # the site's look, public or signed in: its frame has rules of its own
        return site_frame.script_findings(s)
    scripts = s.dom.find_all("script")
    want = 1 if s.signed_in and s.zone_missing else 0
    out = [] if len(scripts) == want else [f"{len(scripts)} scripts, not {want}"]
    for script in scripts:
        if script.attrs != {"src": "/static/time-zone.js"} or script.text():
            out.append(f"a script that is not time-zone.js: {script.attrs}")
    return out


# The head, element for element: the charset, viewport and referrer metas, the two dark-only metas (line
# 984), the title, the three favicon links (lines 1938 to 1940) and the one stylesheet link (section H), and
# nothing else. The landing's link-preview tags join it on the landing only (LANDING_HEAD).
HEAD = sorted([("meta", (("charset", "utf-8"),)),
               ("meta", (("content", "width=device-width, initial-scale=1, viewport-fit=cover"), ("name", "viewport"))),
               ("meta", (("content", "no-referrer"), ("name", "referrer"))),
               ("meta", (("content", "light dark"), ("name", "color-scheme"))),
               ("meta", (("content", "#fff3dc"), ("media", "(prefers-color-scheme: light)"), ("name", "theme-color"))),
               ("meta", (("content", "#101010"), ("media", "(prefers-color-scheme: dark)"), ("name", "theme-color"))),
               ("title", ()),
               ("link", (("href", "STYLESHEET"), ("rel", "stylesheet"))),
               *(("link", tuple(sorted(link.items()))) for link in FAVICON_LINKS)])
_STYLESHEET = re.compile(r"/static/style\.css(\?v=[0-9a-f]{12})?")
# Section L, Head furniture, this page only: on the landing, HEAD and the description with the one line and the
# second line, og:title, og:description, og:type (website) and og:url (the site's address). No og:image and no
# og:image:alt (ruled for pass B17: no platform documents an SVG as a link-preview picture).
LANDING_WORDS = ("A fitness log you keep by talking to your assistant. Tell your assistant what you lifted, ate or "
                 "weighed. Spotter stores it and works out your bests, trends and goal pace in code, and your "
                 "assistant quotes those numbers.")
LANDING_HEAD = sorted(HEAD + [("meta", (("content", LANDING_WORDS), ("name", "description"))),
                              ("meta", (("content", "Spotter"), ("property", "og:title"))),
                              ("meta", (("content", LANDING_WORDS), ("property", "og:description"))),
                              ("meta", (("content", "website"), ("property", "og:type"))),
                              ("meta", (("content", "SITE"), ("property", "og:url")))])
_SITE = re.compile(r"https?://[^/\s]+/")


def head_findings(s: Seen) -> list[str]:
    """The head holds exactly HEAD: dark only, the favicon set, and the one stylesheet linked once with its
    version query (section H). The landing's holds LANDING_HEAD: HEAD and its own description and link-preview
    tags, og:url naming a site's address."""
    if site_frame.drawn(s) or site_frame.board(s):  # the site's look, public or signed in: its frame has rules of its own
        return site_frame.head_findings(s)
    heads = s.dom.find_all("head")
    if len(heads) != 1:
        return [f"{len(heads)} heads"]
    got = []
    for n in heads[0].elements():
        attrs = dict(n.attrs)
        if n.tag == "link" and attrs.get("rel") == "stylesheet" and _STYLESHEET.fullmatch(attrs.get("href", "")):
            attrs["href"] = "STYLESHEET"
        if n.tag == "meta" and attrs.get("property") == "og:url" and _SITE.fullmatch(attrs.get("content", "")):
            attrs["content"] = "SITE"
        got.append((n.tag, tuple(sorted(attrs.items()))))
    want = LANDING_HEAD if s.route == "/" and not s.message else HEAD
    return [] if sorted(got) == want else [f"the head holds {sorted(got)}, not {want}"]


def _tab_shape(node: Node) -> tuple:
    return (node.tag, node.classes, node.attrs.get("href"), node.text())


def nav_findings(s: Seen) -> list[str]:
    """Section L, Navigation: signed in, header.top with the brand, the four tabs in order with
    aria-current on the one the table names, and the Sign out form. Signed out, header.top-out with the
    brand and Sign in when web sign-in is set up, and no tabs."""
    if site_frame.drawn(s):  # a public page, since 2026-12-27: its frame has rules of its own
        return site_frame.nav_findings(s)
    out = []
    want_tab, _ = s.expected()
    tops, outs = s.dom.find_all("header", "top"), s.dom.find_all("header", "top-out")
    tabs = [n for n in s.dom.iter() if "tab" in n.classes]
    if not s.signed_in:
        if tops or tabs or s.dom.find_all(cls="tabs") or s.dom.find_all("form", "sign-out"):
            out.append("a signed-out page carries the tab bar")
        if len(outs) != 1:
            return out + [f"{len(outs)} header.top-out"]
        got = [_element(n) for n in outs[0].elements()]
        want = [BRAND] + ([("a", {"class": "plain-link", "href": "/sign-in"}, "Sign in")] if s.web_ready else [])
        if got != want:
            out.append(f"the signed-out header holds {got}, not {want}")
        return out
    if outs or len(tops) != 1:
        return out + [f"{len(tops)} header.top and {len(outs)} header.top-out on a signed-in page"]
    top = tops[0]
    # The top bar, child for child: the brand, the tab bar (named, never hidden) and the Sign out form.
    children = [(n.tag, n.attrs) for n in top.elements()]
    if children[:1] != [BRAND[:2]] or (top.elements() and top.elements()[0].text() != BRAND[2]) or \
            children[1:] != [("nav", NAV), ("form", SIGN_OUT)]:
        out.append(f"the top bar holds {[_element(n) for n in top.elements()]}")
    navs = top.find_all("nav", "tabs")
    if len(navs) != 1:
        return out + [f"{len(navs)} nav.tabs in the top bar"]
    got = [_tab_shape(a) for a in navs[0].elements()]
    want = [("a", ["tab", f"tab-{name}"], href, label) for name, href, label in TABS]
    if got != want:
        out.append(f"the tabs are {got}")
    current = [a.attrs.get("href") for a in tabs if "aria-current" in a.attrs]
    if current != [href for name, href, _ in TABS if name == want_tab]:
        out.append(f"aria-current is on {current}, not on the {want_tab} tab")
    if any(a.attrs.get("aria-current") not in (None, "page") for a in tabs):
        out.append("a tab's aria-current is not page")
    forms = top.find_all("form", "sign-out")
    if len(forms) != 1 or forms[0].attrs.get("method") != "post" or forms[0].attrs.get("action") != "/sign-out":
        return out + ["the top bar has no Sign out form posting to /sign-out"]
    inside = forms[0].elements()
    if [(n.tag, n.attrs.get("type"), n.attrs.get("name")) for n in inside] != \
            [("input", "hidden", "csrf_token"), ("button", None, None)] or not inside[0].attrs.get("value"):
        out.append("the Sign out form is not its CSRF field and its button")
    if [b.text() for b in forms[0].find_all("button")] != ["Sign out"]:
        out.append("the Sign out form has no Sign out button")
    return out


BRAND = ("a", {"class": "brand", "href": "/"}, "Spotter")
NAV = {"class": "tabs", "aria-label": "Main"}
SIGN_OUT = {"class": "sign-out", "method": "post", "action": "/sign-out"}


def _element(n: Node) -> tuple:
    return (n.tag, n.attrs, n.text())


def main_findings(s: Seen) -> list[str]:
    mains = s.dom.find_all("main")
    _, want = s.expected()
    if len(mains) != 1:
        return [f"{len(mains)} main elements"]
    got = mains[0].classes
    return [] if got[:1] == ["page"] and set(got) == want and len(got) == len(want) else \
        [f"main carries {got}, not {sorted(want)}"]


def calm_findings(s: Seen) -> list[str]:
    bodies = s.dom.find_all("body")
    calm = [n.tag for n in s.dom.iter() if "calm" in n.classes]
    want = ["body"] if s.expected_calm() else []
    return [] if len(bodies) == 1 and calm == want else [f"calm on {calm}, not on {want}"]


FRAME_RULES = (resource_findings, script_findings, head_findings, nav_findings, main_findings, calm_findings)


def frame_findings(s: Seen) -> list[str]:
    return [f"{s.address}: {f}" for rule in FRAME_RULES for f in rule(s)]


# ---------------------------------------------------------------- the page rules

def svg_findings(s: Seen) -> list[str]:
    """Every svg has a role, and a title and a desc of its own."""
    out = []
    for svg in s.dom.find_all("svg"):
        if site_frame.drawn(s) and svg.attrs.get("aria-hidden") == "true":
            continue  # a mark beside its own name, or a drawing whose words the page says
        own = [e.tag for e in svg.elements()]
        if "role" not in svg.attrs or "title" not in own or "desc" not in own:
            out.append(f"an svg without role, title and desc: {svg.attrs.get('id') or svg.attrs}")
    return out


def _by_id(s: Seen) -> dict[str, Node]:
    return {n.attrs["id"]: n for n in s.dom.iter() if n.attrs.get("id")}


def popover_findings(s: Seen) -> list[str]:
    """Every popovertarget names a popover on the page, and every popover names its title."""
    ids, out = _by_id(s), []
    for node in s.dom.iter():
        target = node.attrs.get("popovertarget")
        if target is not None and (target not in ids or "popover" not in ids[target].attrs):
            out.append(f"popovertarget={target!r} names no popover")
        if "popover" in node.attrs:
            labels = (node.attrs.get("aria-labelledby") or "").split()
            if not labels or any(label not in ids for label in labels):
                out.append(f"a popover's aria-labelledby {labels} names no element")
    return out


def labelledby_findings(s: Seen) -> list[str]:
    """Every aria-labelledby, on any element, names one or more ids, each on the page. A card named by an id
    that is gone is named by nothing."""
    ids, out = _by_id(s), []
    for node in s.dom.iter():
        if "aria-labelledby" not in node.attrs:
            continue
        labels = node.attrs["aria-labelledby"].split()
        missing = [label for label in labels if label not in ids]
        if not labels or missing:
            out.append(f"<{node.tag} class={node.attrs.get('class', '')!r}> aria-labelledby names no element: "
                       f"{missing or labels!r}")
    return out


def twin_findings(s: Seen) -> list[str]:
    """Every tile button with a sheet has a twin a.tile-link with the same words."""
    twins = {a.text() for a in s.dom.find_all("a", "tile-link")}
    return [f"the tile {b.text()!r} has no twin link" for b in s.dom.find_all("button", "tile")
            if "popovertarget" in b.attrs and b.text() not in twins]


ERROR_MARKS = ("has-error", "error")


def _has_error(node: Node) -> bool:
    return any(set(n.classes) & set(ERROR_MARKS) or n.attrs.get("aria-invalid") == "true" for n in node.iter())


def foldout_findings(s: Seen) -> list[str]:
    """Section L's fold-out rule: closed by default; open when its form has an error, when the address
    carries its mark (?add=food opens #add-food), or on Foods with no saved foods. Sent open after an error."""
    add = parse_qs(urlsplit(s.address).query, keep_blank_values=True).get("add", [])
    out = []
    for details in s.dom.find_all("details", "add"):
        error = _has_error(details)
        allowed = error or (details.attrs.get("id") in {f"add-{a}" for a in add}) or \
            (s.route == "/foods" and not s.dom.find_all("table"))
        if "open" in details.attrs and not allowed:
            out.append(f"the fold-out {details.attrs.get('id') or details.text()[:30]!r} is open")
        if error and "open" not in details.attrs:
            out.append(f"the fold-out {details.attrs.get('id') or details.text()[:30]!r} holds an error, closed")
    return out


def goal_li_findings(s: Seen) -> list[str]:
    return [f"an li inside li.goal {g.attrs.get('id')}" for g in s.dom.find_all("li", "goal") if g.find_all("li")]


def token_findings(s: Seen) -> list[str]:
    """Every form that posts holds its CSRF token: a hidden input named csrf_token with a value. Without it
    the server answers Form expired (403), and nothing the person pressed is saved."""
    out = []
    for form in s.dom.find_all("form"):
        if (form.attrs.get("method") or "").casefold() != "post":
            continue
        if not any(i.attrs.get("type") == "hidden" and i.attrs.get("name") == "csrf_token" and i.attrs.get("value")
                   for i in form.find_all("input")):
            out.append(f"the form posting to {form.attrs.get('action')!r} holds no csrf_token")
    return out


def table_wrap_findings(s: Seen) -> list[str]:
    return [f"a table outside div.table-wrap: {t.text()[:40]!r}" for t in s.dom.find_all("table")
            if not (t.parent.tag == "div" and "table-wrap" in t.parent.classes)]


# The inputs that take a number, by name, and any type=number: the day forms, the edit pages, Foods, the
# targets, the goal form. Written out here, not read from web.py.
NUMBER_NAMES = {"kg", "value", "kcal", "minutes", "distance_km", "incline_pct", "speed_kmh", "avg_hr", "machine_kcal",
                "kcal_per_serving", "grams_per_serving", "calorie_target_kcal", "target_sessions_per_week",
                "target_cardio_minutes_per_week", "target_value", "start_value", "servings", "grams"}


def inputmode_findings(s: Seen) -> list[str]:
    return [f"the number input {i.attrs.get('name')!r} has no inputmode" for i in s.dom.find_all("input")
            if (i.attrs.get("type") == "number" or i.attrs.get("name") in NUMBER_NAMES)
            and i.attrs.get("type") != "hidden" and not i.attrs.get("inputmode")]


CONTROLS = ("input", "select", "textarea")


def describedby_findings(s: Seen) -> list[str]:
    """Every field error (p.error) is tied to its input: an id the input's aria-describedby names, with
    aria-invalid="true". A form error not tied to one field is a div.error."""
    out = []
    controls = [n for n in s.dom.iter() if n.tag in CONTROLS]
    described = {d: c for c in controls for d in (c.attrs.get("aria-describedby") or "").split()}
    for error in s.dom.find_all("p", "error"):
        if error.inside("div", "error"):
            continue
        control = described.get(error.attrs.get("id", ""))
        if control is None or control.attrs.get("aria-invalid") != "true":
            out.append(f"the error {error.text()[:50]!r} is tied to no input")
    errors = {e.attrs.get("id") for e in s.dom.find_all("p", "error")}
    for control in controls:
        if control.attrs.get("aria-invalid") == "true" and not set(described) & errors & \
                set((control.attrs.get("aria-describedby") or "").split()):
            out.append(f"the input {control.attrs.get('name')!r} is invalid with no error named")
    return out


PAGE_RULES = (svg_findings, popover_findings, twin_findings, foldout_findings, goal_li_findings,
              labelledby_findings, token_findings, table_wrap_findings, inputmode_findings, describedby_findings)
# The page rules that already hold on every page today, so they run on every page. The other three (a table
# outside div.table-wrap, a number input with no inputmode, an error tied to no input) fail on today's
# pages, so they run on the routes in BUILT only.
EVERYWHERE = (svg_findings, popover_findings, twin_findings, foldout_findings, goal_li_findings,
              labelledby_findings, token_findings)


def page_rule_findings(s: Seen) -> list[str]:
    rules = PAGE_RULES if s.route in BUILT else EVERYWHERE
    return [f"{s.address}: {f}" for rule in rules for f in rule(s)]


# ---------------------------------------------------------------- the form errors each page sends back

def goal_error_posts(today: str) -> list[tuple[str, dict]]:
    """The Goals form sent back with its errors on any account, one kind at a time: Body weight with a start typed
    and a two-line note, Lift with two problems, Cardio time's distance, Measurement's sleep, and a post with no kind
    (its line at the top of the form). The target date is 60 days after the person's today."""
    by = (date.fromisoformat(today) + timedelta(days=60)).isoformat()
    return [("/goals", {"kind": "bodyweight", "target_value": "abc", "target_date": by, "start_value": "eighty",
                        "text": "two\r\nlines"}),
            ("/goals", {"kind": "lift", "exercise": "", "target_value": "lots", "target_date": by}),
            ("/goals", {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": "900", "target_value": "27",
                        "target_date": by}),
            ("/goals", {"kind": "measurement", "measurement_kind": "sleep_hours", "target_value": "8",
                        "target_date": by}),
            ("/goals", {"target_value": "75", "target_date": by})]


def error_posts(today: str, user_id: int) -> dict[str, list[tuple[str, dict]]]:
    """By route: the POSTs that send the page back with a form error, status 400."""
    foods = [f["id"] for f in services.list_saved_foods(user_id)["foods"]]
    out = {
        "/day/{date}": [(f"/day/{today}/weigh-in", {"kg": "abc"}),
                        (f"/day/{today}/food", {"description": "Rice", "kcal": "abc"}),
                        (f"/day/{today}/food", {"description": "", "kcal": "100"}),
                        (f"/day/{today}/food", {"description": "Rice", "kcal": "100", "meal": "brunch"}),
                        (f"/day/{today}/cardio", {"exercise": "Outdoor Run", "minutes": "0"}),
                        (f"/day/{today}/cardio", {"exercise": "Back Squat", "minutes": "30"}),
                        (f"/day/{today}/measurement", {"kind": "waist", "value": "abc"}),
                        (f"/day/{today}/measurement", {"kind": "wrist", "value": "17"})],
        # The Save a food fold-out: two problems, then one under each of the other two fields with what was typed.
        "/foods": [("/foods", {"name": "", "serving_label": "1 bowl", "kcal_per_serving": "abc"}),
                   ("/foods", {"name": "Idli", "serving_label": "", "kcal_per_serving": "58",
                               "grams_per_serving": "0"})],
        "/settings": [("/settings", {"time_zone": "Not/AZone"}),
                      ("/settings/claude-can", {"claude_can": "admin"})],
        "/goals": [*goal_error_posts(today), ("/settings/targets", {"calorie_target_kcal": "abc"})],  # the amounts are on Goals
    }
    if foods:
        out["/foods/{food_id}/edit"] = [(f"/foods/{foods[0]}/edit",
                                         {"serving_label": "1 bowl", "kcal_per_serving": "abc"}),
                                        (f"/foods/{foods[0]}/edit",
                                         {"serving_label": "", "kcal_per_serving": "58", "grams_per_serving": "some"})]
    # Each kind's edit page sent back with its error, on the first entry of each kind the account holds: an
    # input's error, a typed 0, a select's, a textarea's and a date's.
    edits = {"bodyweight": [{"kg": "abc"}, {"kg": "0"}],
             "measurement": [{"value": "abc"}],
             "lift_session": [{"notes": "x" * 2001, "date": "2099-01-01"}],
             "food_entry": [{"description": "Rice", "kcal": "abc", "meal": "lunch"},
                            {"description": "Rice", "kcal": "100", "meal": "brunch"}],
             "cardio_entry": [{"exercise": "Outdoor Run", "minutes": "0"}, {"exercise": "Back Squat", "minutes": "30"},
                              {"exercise": "Outdoor Run", "minutes": "30", "notes": "x" * 2001}]}
    posts = []
    for kind, model in ENTRY_MODELS:
        first = next(iter(_ids(model, user_id)), None)
        if first is not None:
            posts += [(f"/entries/{kind}/{first}/edit", data) for data in edits[kind]]
    if posts:
        out["/entries/{kind}/{entry_id}/edit"] = posts
    return {route: [(address, {**as_drawn(address), **data}) for address, data in sent] for route, sent in out.items()}


# ---------------------------------------------------------------- the sweep

def sweep(client, account: str) -> list[Seen]:
    """Every page the rules read, on one account: / signed out, every GET page signed in, two 404 pages,
    and each page sent back with its form error."""
    seen = [Seen(address, client.get(address).text, signed_in=False) for address in ("/", "/hi")]
    expired = client.post("/sign-out")  # no token: Form expired, signed out
    assert expired.status_code == 403
    seen.append(Seen("/sign-out", expired.text, False, message=True))
    sign_in(client)
    user = only_user()
    ACCOUNTS[account](user.id)
    zone_missing = not only_user().time_zone
    today = today_of(user).isoformat()
    for template, addresses in get_paths(user.id).items():
        for address in ["/", "/hi"] + addresses if template == "/settings" else addresses:
            r = client.get(address)
            if template == "/today":
                assert r.status_code == 303, address
                continue
            assert r.status_code == 200, (address, r.status_code)
            seen.append(Seen(address, r.text, True, zone_missing=zone_missing, today=today))
    for address in ("/day/abc", "/progress/not-a-lift"):
        r = client.get(address)
        assert r.status_code == 404, address
        seen.append(Seen(address, r.text, True, zone_missing=zone_missing, message=True, today=today))
    expired = client.post(f"/day/{today}/weigh-in", data={"kg": "80"})  # no token: Form expired, signed in
    assert expired.status_code == 403
    seen.append(Seen(f"/day/{today}/weigh-in", expired.text, True, zone_missing=zone_missing, message=True,
                     today=today))
    for route, posts in error_posts(today, user.id).items():
        for address, data in posts:
            r = post(client, address, **data)
            assert r.status_code == 400, (address, r.status_code, r.text[:300])
            seen.append(Seen(address, r.text, True, zone_missing=not only_user().time_zone, calm=True,
                             today=today, posted_to=route))
    return seen


# The error renders whose page still prints a service's own words, held by route until that page's pass. None
# is held now: Goals' form says its own words since pass B14. A route held here again fails once its page passes.
TEXT_HELD: dict[str, str] = {}


@pytest.mark.parametrize("account", sorted(ACCOUNTS))
def test_every_page_keeps_the_frame_and_page_rules(client, account, monkeypatch):
    monkeypatch.setattr(web, "PAGE_LIMIT", 10_000)  # one sweep loads every page: more than the page limit allows
    seen = sweep(client, account)
    assert len(seen) >= 20
    findings = [f for s in seen for f in frame_findings(s) + page_rule_findings(s)]
    # T3's title and Claude checks on what only this sweep reaches: the 404s, the 403s and each form sent
    # back with its error.
    names, notes = names_of(only_user().id), entered_notes(only_user().id)
    for s in seen:
        if s.message or s.posted_to:
            findings += step_4_findings(s.address, s.markup, names, notes, message=s.message,
                                        route=s.posted_to or None)
    # T1's text rules on each form sent back with its error, which the text sweep's GETs never reach. One
    # route is held, by name, until its own pass (TEXT_HELD): the hold fails once the page passes.
    entered = entered_text(only_user().id)
    held = {route: [] for route in TEXT_HELD}
    for s in seen:
        if s.posted_to:
            found = page_findings(s.address, s.markup, entered, only_user().id, route=s.posted_to)
            if s.posted_to in TEXT_HELD:
                held[s.posted_to] += found
            else:
                findings += found
    findings += [f"{route}: its error render passes the text rules now, delete its TEXT_HELD line"
                 for route, found in held.items() if not found]
    assert not findings, "\n".join(findings)


def test_the_signed_out_header_without_web_sign_in(web_client):
    client = web_client(workos_client_id=None, workos_api_key=None)
    r = client.get("/")
    assert r.status_code == 200
    s = Seen("/", r.text, signed_in=False, web_ready=False)
    assert frame_findings(s) == []
    assert "/sign-in" not in r.text


# ---------------------------------------------------------------- the calm page

def test_calm_appears_exactly_when_the_page_is_marked(client):
    sign_in(client)
    user = only_user()
    services.update_settings(user.id, {"time_zone": "Asia/Kolkata"}, "web")
    today = today_of(user).isoformat()
    day = f"/day/{today}"

    def body_classes(r) -> list[str]:
        return next(iter(parse(r.text).find_all("body"))).classes

    for address in (day, "/settings", "/goals", "/foods", "/progress", day + "?saving=1", day + "?add_more=1",
                    day + "?Saved=1", "/goals?kinds=lift", day + "?next=/x?saved=1"):
        assert "calm" not in body_classes(client.get(address)), address
    for mark in MARKS:
        for address in (f"{day}?{mark}=x", f"{day}?{mark}=", f"/goals?{mark}=lift", f"/settings?x=1&{mark}=1"):
            assert body_classes(client.get(address)) == ["calm"], address
    # A form sent back with its error is calm; a POST that answers anything else is not.
    refused = post(client, f"{day}/weigh-in", kg="abc")
    assert refused.status_code == 400 and body_classes(refused) == ["calm"]
    missing = post(client, "/entries/bodyweight/99999/delete")
    assert missing.status_code == 404 and "calm" not in body_classes(missing)
    expired = client.post(f"{day}/weigh-in", data={"kg": "80"})
    assert expired.status_code == 403 and "calm" not in body_classes(expired)


def test_a_failed_sign_in_is_not_calm(client, seam):
    seam.fail = True
    r = client.get("/sign-in/go")
    state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
    failed = client.get("/auth/callback", params={"code": "x", "state": state})
    assert failed.status_code == 400 and "calm" not in next(iter(parse(failed.text).find_all("body"))).classes


# ---------------------------------------------------------------- the files the frame links

FAVICONS = {"favicon.svg": "image/svg+xml", "favicon.ico": "image/", "apple-touch-icon.png": "image/png"}
ICONS = sorted(p.name for p in (STATIC / "icons").iterdir())
SVG_NS = "http://www.w3.org/2000/svg"


def svg_clean(text: str) -> list[str]:
    """A clean SVG: well formed, no script, no style, no data:, no handler, nothing loaded from outside.
    The SVG namespace names no resource, so it is exempt."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        return [f"not well formed: {exc}"]
    out = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag in ("script", "style", "foreignObject", "image", "use"):
            out.append(f"a <{tag}> element")
        for name, value in el.attrib.items():
            local = name.split("}")[-1]
            if local == "style" or local.startswith("on"):
                out.append(f"{local}= on <{tag}>")
            if "data:" in value or "url(" in value or (local == "href" and not value.startswith("#")):
                out.append(f"{local}={value!r} on <{tag}>")
    rest = text.replace(SVG_NS, "")
    if re.search(r"https?:|data:|<!ENTITY|<!DOCTYPE", rest, re.I):
        out.append("an outside address, data: or a DTD")
    return out


@pytest.mark.parametrize("name", sorted(FAVICONS))
def test_each_favicon_exists_and_answers_200(client, name):
    assert (STATIC / name).is_file()
    r = client.get(f"/static/{name}")
    assert r.status_code == 200 and r.content == (STATIC / name).read_bytes()
    assert r.headers["content-type"].startswith(FAVICONS[name]), r.headers["content-type"]
    assert r.headers["x-content-type-options"] == "nosniff"


def statements_during(fn) -> tuple[object, int]:
    """fn's result and how many database statements ran while it did."""
    seen = []
    engine = db.get_engine()
    count = lambda *a: seen.append(1)  # noqa: E731
    event.listen(engine, "before_cursor_execute", count)
    try:
        return fn(), len(seen)
    finally:
        event.remove(engine, "before_cursor_execute", count)


def test_the_root_favicon_is_the_static_one_signed_out(client):
    """icon-addresses.md: /favicon.ico answers 200 with the file's bytes, and the content type, cache line and fixed
    headers /static/favicon.ico gets. No cookie, and no database statement."""
    static = client.get("/static/favicon.ico")
    root, statements = statements_during(lambda: client.get("/favicon.ico"))
    assert root.status_code == 200 and root.content == (STATIC / "favicon.ico").read_bytes()
    assert statements == 0 and "set-cookie" not in root.headers
    assert root.headers["content-type"] == static.headers["content-type"]
    assert root.headers["cache-control"] == static.headers["cache-control"] == web.STATIC_CACHE
    for name in ("x-content-type-options", "x-frame-options", "referrer-policy", "content-security-policy",
                 "strict-transport-security"):
        assert root.headers[name] == static.headers[name], name
    assert root.headers["x-content-type-options"] == "nosniff"
    head = client.head("/favicon.ico")
    assert head.status_code == 200 and head.content == b"" and head.headers["content-type"] == static.headers[
        "content-type"]


def test_the_root_favicon_is_behind_no_page_limit(client, monkeypatch):
    monkeypatch.setattr(web, "PAGE_LIMIT", 2)
    sign_in(client)
    assert [client.get("/favicon.ico").status_code for _ in range(5)] == [200] * 5
    assert [client.get("/progress").status_code for _ in range(3)] == [200, 200, 429]  # the limit is on


@pytest.mark.parametrize("overrides", [NO_WEB, {"authkit_domain": None, "mcp_resource_url": None}],
                         ids=["no web sign-in", "no server address"])
def test_the_root_favicon_answers_on_the_off_site(web_client, overrides):
    off = web_client(**overrides)
    r = off.get("/favicon.ico")
    assert r.status_code == 200 and r.content == (STATIC / "favicon.ico").read_bytes()
    assert r.headers["cache-control"] == web.STATIC_CACHE and r.headers["x-content-type-options"] == "nosniff"
    assert off.get("/sign-in").status_code == 503  # the off site it is: sign-in is not set up


def test_the_favicons_are_clean():
    assert svg_clean((STATIC / "favicon.svg").read_text(encoding="utf-8")) == []
    assert (STATIC / "favicon.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"  # an icon file's header
    assert (STATIC / "apple-touch-icon.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize("name", ICONS)
def test_each_icon_is_clean_and_answers_200(client, name):
    assert svg_clean((STATIC / "icons" / name).read_text(encoding="utf-8")) == []
    r = client.get(f"/static/icons/{name}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")


def test_a_dirty_svg_is_caught():
    good = f'<svg xmlns="{SVG_NS}" viewBox="0 0 24 24"><path d="M0 0h24"/></svg>'
    assert svg_clean(good) == []
    for bad in (good.replace("<path", "<script>x</script><path"), good.replace("<path", '<path style="x"'),
                good.replace("<path", '<path onload="x"'),
                good.replace("<path", '<image href="https://x/y.png"/><path'),
                good.replace('d="M0 0h24"', 'fill="url(data:x)"'), good.replace("</svg>", ""),
                good.replace("<path", '<a href="http://x"><path').replace("</svg>", "</a></svg>")):
        assert svg_clean(bad), bad


# ---------------------------------------------------------------- the rules themselves, on snippets

HEAD_HTML = ('<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, '
             'viewport-fit=cover"><meta name="referrer" content="no-referrer">'
             '<meta name="color-scheme" content="light dark">'
             '<meta name="theme-color" content="#fff3dc" media="(prefers-color-scheme: light)">'
             '<meta name="theme-color" content="#101010" media="(prefers-color-scheme: dark)"><title>Goals · Spotter</title>'
             '<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">'
             '<link rel="icon" href="/static/favicon.ico" sizes="32x32">'
             '<link rel="apple-touch-icon" href="/static/apple-touch-icon.png">'
             '<link rel="stylesheet" href="/static/style.css?v=0123456789ab">')
LANDING_HEAD_HTML = (f'<meta name="description" content="{LANDING_WORDS}"><meta property="og:title" content="Spotter">'
                     f'<meta property="og:description" content="{LANDING_WORDS}">'
                     '<meta property="og:type" content="website"><meta property="og:url" content="https://x.example/">')
PAGE = ('<!doctype html><html><head>' + HEAD_HTML + '</head><body>'
        '<header class="top"><a class="brand" href="/">Spotter</a><nav class="tabs" aria-label="Main">'
        '<a class="tab tab-today" href="/today">Today</a><a class="tab tab-progress" href="/progress">Progress</a>'
        '<a class="tab tab-goals" href="/goals" aria-current="page">Goals</a>'
        '<a class="tab tab-settings" href="/settings">Settings</a></nav>'
        '<form class="sign-out" method="post" action="/sign-out"><input type="hidden" name="csrf_token" value="t">'
        '<button class="link">Sign out</button></form></header>'
        '<main class="page goals-page">{body}</main></body></html>')


def seen(body: str = "", address: str = "/goals", **kw) -> Seen:
    return Seen(address, PAGE.replace("{body}", body), True, **kw)


def test_the_frame_rules_pass_a_good_page():
    assert frame_findings(seen()) == []
    assert frame_findings(seen('<svg xmlns="http://www.w3.org/2000/svg" role="img"><title>x</title><desc>y</desc></svg>'
                               '<a href="https://github.com/x">Source code</a>')) == []


@pytest.mark.parametrize("body", [
    '<p style="color: red">x</p>', "<style>p {}</style>", '<img src="data:image/png;base64,AA">',
    '<img src="https://example.com/x.png">', '<link rel="stylesheet" href="//cdn.example/x.css">',
    '<script src="/static/time-zone.js"></script>', "<script>alert(1)</script>", '<button onclick="x()">x</button>',
    '<form action="https://example.com/x" method="post"></form>', '<div class="calm">x</div>',
    '<a class="tab tab-goals" href="/goals" aria-current="page">Goals</a>',
])
def test_each_frame_rule_finds_its_break(body):
    assert frame_findings(seen(body))


def test_the_nav_rules_find_a_wrong_tab_bar():
    current = 'href="/goals" aria-current="page"'
    assert frame_findings(Seen("/progress", PAGE.replace("goals-page", "progress").replace("{body}", ""), True))
    assert frame_findings(Seen("/goals", PAGE.replace(current, 'href="/goals"').replace("{body}", ""), True))
    both = PAGE.replace('href="/today"', 'href="/today" aria-current="page"').replace("{body}", "")
    assert frame_findings(Seen("/goals", both, True))
    swapped = PAGE.replace("tab tab-today", "tab tab-x").replace("{body}", "")
    assert frame_findings(Seen("/goals", swapped, True))
    no_out = PAGE.replace('<form class="sign-out"', '<form class="inline"').replace("{body}", "")
    assert frame_findings(Seen("/goals", no_out, True))
    assert frame_findings(Seen("/goals", PAGE.replace("goals-page", "goals").replace("{body}", ""), True))
    out = ('<html><head>' + HEAD_HTML + LANDING_HEAD_HTML + '</head><body><header class="top-out">'
           '<a class="brand" href="/">Spotter</a><a class="plain-link" href="/sign-in">Sign in</a></header>'
           '<main class="page out landing"></main></body></html>')
    assert frame_findings(Seen("/", out, False)) == []
    assert frame_findings(Seen("/", out, False, web_ready=False))
    assert frame_findings(Seen("/", out.replace(' class="plain-link" href="/sign-in">Sign in</a>', ""), False))
    assert frame_findings(Seen("/", out.replace("</header>", '<nav class="tabs"></nav></header>'), False))
    home = out.replace('class="brand" href="/">Spotter', 'class="brand" href="/">Home')
    assert frame_findings(Seen("/", home, False))


@pytest.mark.parametrize("old, new", [
    ('<nav class="tabs" aria-label="Main">', '<nav class="tabs">'),
    ('<nav class="tabs" aria-label="Main">', '<nav class="tabs" aria-label="Main" hidden>'),
    ('<a class="brand" href="/">Spotter</a>', '<a class="brand" href="/">Home</a>'),
    ('</nav>', '</nav><a class="plain-link" href="/sign-in">Sign in</a>'),
    ('<button class="link">Sign out</button>', '<button class="link">Sign out</button><input name="x">'),
    ('<meta charset="utf-8">', ''), ('<meta name="referrer" content="no-referrer">', ''),
    (', viewport-fit=cover', ''),
    ('<meta name="theme-color" content="#fff3dc" media="(prefers-color-scheme: light)">', ''),
    ('<meta name="theme-color" content="#101010" media="(prefers-color-scheme: dark)">', ''),
    ('<link rel="icon" href="/static/favicon.ico" sizes="32x32">',
     '<link rel="icon" href="/static/favicon.ico" sizes="32x32">' * 2),
    ('</head>', '<link rel="manifest" href="/static/x.webmanifest"></head>'),
    ('<link rel="stylesheet" href="/static/style.css?v=0123456789ab">', '<link rel="stylesheet" href="/static/x.css">'),
])
def test_the_head_and_the_top_bar_are_exact(old, new):
    assert frame_findings(seen()) == []
    assert PAGE.count(old) == 1, old
    assert frame_findings(Seen("/goals", PAGE.replace(old, new).replace("{body}", ""), True))


def test_the_head_rule_holds_the_landings_tags_to_the_landing():
    """Pass B17: the landing's description and link-preview tags, on / only, each exactly once, og:url a site's
    address, and no og:image."""
    landing = ('<html><head>' + HEAD_HTML + LANDING_HEAD_HTML + '</head><body><header class="top-out">'
               '<a class="brand" href="/">Spotter</a><a class="plain-link" href="/sign-in">Sign in</a></header>'
               '<main class="page out landing"></main></body></html>')
    assert head_findings(Seen("/", landing, False)) == []
    assert head_findings(Seen("/", landing.replace(LANDING_HEAD_HTML, ""), False))  # the landing without its tags
    for tag in re.findall(r"<meta [^>]*>", LANDING_HEAD_HTML):
        assert head_findings(Seen("/", landing.replace(tag, ""), False)), tag  # each one missing
        assert head_findings(Seen("/", landing.replace(tag, tag * 2), False)), tag  # or twice
    assert head_findings(Seen("/", landing.replace('content="Spotter"', 'content="Claude"'), False))
    assert head_findings(Seen("/", landing.replace("https://x.example/", "/"), False))
    image = '<meta property="og:image" content="https://x.example/static/landing-goals.svg">'
    assert head_findings(Seen("/", landing.replace("</head>", image + "</head>"), False))
    on_goals = PAGE.replace("</head>", LANDING_HEAD_HTML + "</head>").replace("{body}", "")
    assert head_findings(Seen("/goals", on_goals, True))  # another page with the landing's tags
    message = landing.replace("page out landing", "page notice-page")
    assert head_findings(Seen("/", message, False, message=True))  # an error page drawn at /


def test_every_srcset_candidate_is_read():
    assert not outside("/static/a.png 1x, /static/b.png 2x", srcset=True)
    assert outside("/static/a.png 1x, https://example.com/b.png 2x", srcset=True)
    assert outside("//example.com/a.png 1x", srcset=True)
    assert frame_findings(seen('<img src="/static/a.png" srcset="/static/a.png 1x, https://example.com/b.png 2x">'))
    assert not outside("/day/2026-11-09?a=1,2")  # a comma inside one address is not a list


def test_calm_follows_the_address_and_the_post():
    calm = PAGE.replace("<body>", '<body class="calm">').replace("{body}", "")
    assert frame_findings(Seen("/goals?saved=goal", calm, True)) == []
    assert frame_findings(Seen("/goals?saved=", calm, True)) == []
    assert frame_findings(Seen("/goals", calm, True))
    assert frame_findings(Seen("/goals?saved=goal", PAGE.replace("{body}", ""), True))
    assert frame_findings(Seen("/goals", calm, True, calm=True)) == []


@pytest.mark.parametrize("rule, good, bad", [
    (svg_findings, '<svg role="img"><title>x</title><desc>y</desc></svg>', '<svg role="img"><title>x</title></svg>'),
    (popover_findings,
     '<button popovertarget="s">x</button><div id="s" popover aria-labelledby="t"><h2 id="t">x</h2></div>',
     '<button popovertarget="s">x</button><div id="s"></div>'),
    (popover_findings, '<div id="s" popover aria-labelledby="t"><h2 id="t">x</h2></div>',
     '<div id="s" popover aria-labelledby="nope"></div>'),
    (twin_findings,
     '<button class="tile" popovertarget="s">80 kg Weight</button><a class="tile-link" href="#">80 kg Weight</a>',
     '<button class="tile" popovertarget="s">80 kg Weight</button><a class="tile-link" href="#">80 kg</a>'),
    (foldout_findings, '<details class="add"><summary>Add weigh-in</summary></details>',
     '<details class="add" open><summary>Add weigh-in</summary></details>'),
    (foldout_findings, '<details class="add" open><summary>Add</summary><p class="error" id="e">x</p></details>',
     '<details class="add"><summary>Add</summary><div class="field has-error"></div></details>'),
    (labelledby_findings, '<section class="card hero" aria-labelledby="l"><p id="l">Eaten</p></section>',
     '<section class="card hero" aria-labelledby="l"><p>Eaten</p></section>'),
    (labelledby_findings, '<section aria-labelledby="a b"><h2 id="a">x</h2><p id="b">y</p></section>',
     '<section aria-labelledby="a b"><h2 id="a">x</h2></section>'),
    (labelledby_findings, '<ul aria-label="Logged"><li>x</li></ul>', '<section aria-labelledby=""><h2>x</h2></section>'),
    (goal_li_findings, '<ul class="goals"><li class="goal"><p class="legend"><span>Plan</span></p></li></ul>',
     '<ul class="goals"><li class="goal"><ul class="legend"><li>Plan</li></ul></li></ul>'),
    (table_wrap_findings, '<div class="table-wrap"><table><tr><td>x</td></tr></table></div>',
     '<div class="card"><table><tr><td>x</td></tr></table></div>'),
    (inputmode_findings, '<input name="kg" inputmode="decimal"><input type="number" name="x" inputmode="numeric">',
     '<input name="kcal">'),
    (describedby_findings,
     '<input name="kg" aria-invalid="true" aria-describedby="kg-error"><p class="error" id="kg-error">x</p>',
     '<input name="kg" aria-invalid="true"><p class="error" id="kg-error">x</p>'),
    (describedby_findings, '<div class="error"><p class="error">Not saved.</p></div>',
     '<input name="kg" aria-describedby="kg-error"><p class="error" id="kg-error">x</p>'),
])
def test_each_page_rule_passes_its_good_markup_and_finds_its_bad(rule, good, bad):
    assert rule(seen(good)) == []
    assert rule(seen(bad))


def test_an_open_fold_out_is_allowed_by_its_mark_and_on_foods_with_none_saved():
    food = '<details class="add" id="add-food" open><summary>Add food</summary></details>'
    assert foldout_findings(seen(food, address="/day/2026-11-11?add=food")) == []
    assert foldout_findings(seen(food, address="/day/2026-11-11?add=weigh-in"))
    assert foldout_findings(seen(food, address="/day/2026-11-11"))
    save = '<details class="add" id="save-food" open><summary>Save a food</summary></details>'
    assert foldout_findings(seen(save, address="/foods")) == []
    assert foldout_findings(seen(save + '<div class="table-wrap"><table></table></div>', address="/foods"))


def _request(method: str = "GET", query: str = ""):
    from starlette.requests import Request
    return Request({"type": "http", "method": method, "path": "/x", "query_string": query.encode(), "headers": []})


def test_a_view_can_override_its_frame_row():
    """web.frame() reads FRAMES by template name; a view passing page_class, width_class, current_tab or
    calm overrides that row, and the keys never reach the template's own context."""
    context = {"page_class": "cardio-page", "width_class": "form-page", "current_tab": "goals", "calm": True}
    shown = web.frame(_request(), "progress.html", 200, True, context)
    assert shown["main_class"] == "page cardio-page form-page" and shown["current_tab"] == "goals"
    assert shown["calm"] is True and context == {}
    plain = web.frame(_request(), "progress.html", 200, True, {})
    assert plain["main_class"] == "page progress" and plain["current_tab"] == "progress" and plain["calm"] is False
    assert web.frame(_request(), "progress.html", 200, False, {})["current_tab"] is None  # no tab signed out
    assert web.frame(_request(), "unlisted.html", 200, True, {})["main_class"] == "page"
    assert web.frame(_request("POST"), "goals.html", 400, True, {})["calm"] is True
    assert web.frame(_request(query="add="), "goals.html", 200, True, {"calm": False})["calm"] is False
    # past needs both dates: a day page with no today in its context is not a past day.
    on, today = date(2026, 11, 9), date(2026, 11, 11)
    assert web.frame(_request(), "day.html", 200, True, {"on": on})["main_class"] == "page today"
    assert web.frame(_request(), "day.html", 200, True, {"on": on, "today": today})["main_class"] == "page today past"
    assert web.frame(_request(), "day.html", 200, True, {"on": today, "today": today})["main_class"] == "page today"


# ---------------------------------------------------------------- the 404 and 500 pages, every message

@pytest.mark.parametrize("case", sorted(ERROR_PAGES))
def test_each_error_and_message_page_keeps_the_frame(case, web_client, seam, monkeypatch):
    """Section L's message frame on the 404 and 500 pages and on each message status: no tab, notice-page,
    the signed-out frame for an unrouted path and a crash, calm only on a POST answered 400."""
    page = render_error_page(case, web_client, seam, monkeypatch)
    assert page.response.status_code == ERROR_PAGES[case][0], case
    s = Seen(page.address, page.response.text, page.signed_in, web_ready=page.web_ready, message=True,
             calm=page.calm)
    findings = frame_findings(s) + page_rule_findings(s)
    assert not findings, "\n".join(findings)


# ---------------------------------------------------------------- the page after each write is calm

def follow(client, r) -> tuple[str, str]:
    """Follow a write's redirects (through /today) to the page a person lands on: (its address, its markup)."""
    for _ in range(3):
        assert r.status_code == 303, (r.status_code, r.text[:200])
        parts = urlsplit(r.headers["location"])
        address = parts.path + (f"?{parts.query}" if parts.query else "")
        r = client.get(address)
        if r.status_code == 200:
            return address, r.text
    raise AssertionError(f"no page after {address}")


def test_the_page_after_every_write_is_calm(client):
    """Every web write's redirect carries a mark (section L, The calm page), so the page it lands on is calm.
    A write that changed nothing lands calm too, with no strip."""
    sign_in(client)
    user = only_user()
    today = today_of(user).isoformat()
    # (the write, its page's address, its markup, whether the person had no zone yet, their today then)
    landed = []

    def write(label: str, path: str, **data):
        address, markup = follow(client, post(client, path, **as_drawn(path), **data))
        landed.append((label, address, markup, not only_user().time_zone, today_of(only_user()).isoformat()))
        return address

    assert write("the automatic zone save", "/settings", time_zone="Asia/Kolkata", next="/progress") == \
        "/progress?saved=time_zone"
    # The person's today is read again now the zone is saved: before it, it was UTC's date, a day behind
    # Asia/Kolkata from 18:30 to 24:00 UTC, so the writes below would land on a past day.
    today = today_of(only_user()).isoformat()
    # It lands on the person's today, read fresh: without the read above it is their yesterday in the window.
    assert write("a weigh-in", f"/day/{today}/weigh-in", kg="80").startswith(
        f"/day/{today_of(only_user()).isoformat()}?")
    assert write("the same weigh-in again", f"/day/{today}/weigh-in", kg="80").endswith("?saved=unchanged")
    write("a measurement", f"/day/{today}/measurement", kind="waist", value="84")
    write("a food entry", f"/day/{today}/food", description="Poha", kcal="250")
    write("a cardio session", f"/day/{today}/cardio", exercise="Outdoor Walk", minutes="30")
    weigh_in = _ids(Bodyweight, user.id)[0]
    write("an edit", f"/entries/bodyweight/{weigh_in}/edit", kg="79", date=today)
    assert write("an unchanged edit", f"/entries/bodyweight/{weigh_in}/edit", kg="79", date=today) \
        .endswith("?saved=unchanged")
    estimate = services.log_food(user.id, {"entries": [{"description": "Dal", "kcal": 180, "estimated": True, "portion": "1"}]},
                                 "claude")["ids"][0]
    write("confirm", f"/entries/food_entry/{estimate}/confirm")
    assert write("confirm a number already yours", f"/entries/food_entry/{estimate}/confirm") \
        .endswith("?saved=unchanged")
    write("delete", f"/entries/bodyweight/{weigh_in}/delete")
    assert write("undo", f"/entries/bodyweight/{weigh_in}/restore").endswith("?restored=bodyweight")
    write("a saved food", "/foods", name="Idli", serving_label="1 idli", kcal_per_serving="40")
    assert write("the same saved food again", "/foods", name="Idli", serving_label="1 idli",
                 kcal_per_serving="40") == "/foods?saved=unchanged"
    food = _ids(SavedFood, user.id)[0]
    assert write("an unchanged saved food", f"/foods/{food}/edit", serving_label="1 idli",
                 kcal_per_serving="40") == "/foods?saved=unchanged"
    write("delete a saved food", f"/foods/{food}/delete")
    write("restore a saved food", f"/foods/{food}/restore")
    write("the targets", "/settings/targets", calorie_target_kcal="2000")
    assert write("unchanged targets", "/settings/targets", calorie_target_kcal="2000") == "/goals?saved=unchanged"
    write("the switch", "/settings/claude-can", claude_can="log")  # switch decision 1: was read
    write("the zone", "/settings", time_zone="Asia/Kolkata")
    later = (today_of(only_user()) + timedelta(days=365)).isoformat()  # inputs.md D15: 5 years at most. Was 2099
    write("a goal", "/goals", kind="bodyweight", target_value="70", target_date=later)
    goal = services.get_goals(user.id)["goals"][0]["goal_id"]
    write("drop a goal", f"/goals/{goal}/status", status="dropped")

    findings = []
    for name, address, markup, zone_missing, then in landed:
        s = Seen(address, markup, True, zone_missing=zone_missing, today=then)
        if not s.expected_calm():
            findings.append(f"{name}: {address} carries no mark")
        findings += [f"{name}: {f}" for f in frame_findings(s)]
        if address.endswith("saved=unchanged") and (s.dom.find_all("p", "ok") or s.dom.find_all("div", "ok")):
            findings.append(f"{name}: {address} shows a strip though nothing changed")
    assert len(landed) == 23
    assert not findings, "\n".join(findings)


@pytest.mark.parametrize("address", ["/day/{today}?saved=bodyweight", "/day/{today}?saved=confirmed",
                                     "/day/{today}?restored=cardio_entry", "/day/{today}?saved=time_zone",
                                     "/day/{today}?saved=unchanged", "/foods?saved=unchanged",
                                     "/settings?saved=unchanged", "/goals?saved=unchanged",
                                     "/progress?saved=time_zone"])
def test_each_new_mark_makes_its_page_calm_with_no_strip(client, address):
    """The marks pass B2 adds: each page is calm. The two that must never have words show no strip."""
    sign_in(client)
    services.update_settings(only_user().id, {"time_zone": "Asia/Kolkata"}, "web")
    today = today_of(only_user()).isoformat()
    address = address.format(today=today)
    r = client.get(address)
    assert r.status_code == 200
    s = Seen(address, r.text, True, today=today)
    assert s.expected_calm() and frame_findings(s) == []
    if address.endswith(("saved=unchanged", "saved=time_zone")):
        assert not s.dom.find_all("p", "ok") and not s.dom.find_all("div", "ok")


# ---------------------------------------------------------------- the Food card under the page rules (pass B4)

# The page rules, run on the day's food alone: its panel, and the fold-out that adds food by hand, which stands in the
# row More. With T3's estimate check and what each food's line says of an estimate. They hold whether or not BUILT names
# the day page.
CARD_RULES = (table_wrap_findings, inputmode_findings, describedby_findings, foldout_findings)


def food_panels(s: Seen) -> list[Node]:
    return [p for p in s.dom.find_all("section", "panel") if p.attrs.get("aria-labelledby") == "food-title"]


def add_food(s: Seen) -> Node:
    """The fold-out that adds food by hand: always one on a day, in the row More."""
    [fold] = [d for d in s.dom.find_all("details", "add") if d.attrs.get("id") == "add-food"]
    assert any(up.attrs.get("id") == "more" for up in fold.ancestors())
    return fold


def food_line_findings(panel: Node) -> list[str]:
    """Each food's figure is its kcal and nothing else, and the small line under it says an estimate as a sentence of its
    own: "Estimate." or "Estimate: protein 5 g", never in brackets."""
    out = []
    for li in (one for held in panel.find_all("ul", "inside") for one in held.elements()):
        _, figure, *_ = li.elements()
        if not re.fullmatch(r"[\d,]+\xa0kcal", figure.text()):
            out.append(f"a food's figure is more than its kcal: {figure.text()!r}")
        [small] = [e for e in li.elements() if e.tag == "small"]
        said = re.findall(r"(?:^|\. )Estimate(?=[.:])", small.text())
        if len(said) != len(re.findall("estimate", small.text(), re.I)):
            out.append(f"an estimate is not a sentence of its own: {small.text()!r}")
    return out


def card_findings(s: Seen) -> list[str]:
    whole, out = s.dom, []
    for part in [*food_panels(s), add_food(s).parent]:  # the fold-outs by hand are read together, as they stand
        s.dom = part
        out += [f for rule in CARD_RULES for f in rule(s)] + estimate_findings(part)
        out += food_line_findings(part) if part.tag == "section" else []
        s.dom = whole
    return [f"{s.address}: {f}" for f in out]


@pytest.mark.parametrize("account", sorted(ACCOUNTS))
def test_the_food_card_keeps_the_page_rules_on_every_day_and_every_error(client, account):
    """The day's food panel, drawn on every day but a new account's first, and the fold-out that adds food by hand. A
    fold-out sent open stands in a row More that is open too, or nobody would see it."""
    sign_in(client)
    user = only_user()
    ACCOUNTS[account](user.id)
    today = today_of(user).isoformat()
    findings, opened, drawn = [], 0, 0

    def read(s: Seen) -> bool:
        nonlocal findings, drawn
        findings += card_findings(s)
        new = account == "empty" and s.address.split("?")[0].split("/")[2] == today
        assert len(food_panels(s)) == (not new), s.address
        drawn += not new
        [more] = [d for d in s.dom.find_all("details") if d.attrs.get("id") == "more"]
        assert ("open" in more.attrs) == any("open" in d.attrs for d in more.find_all("details", "add")), s.address
        return "open" in add_food(s).attrs

    for address in get_paths(user.id)["/day/{date}"]:
        r = client.get(address)
        assert r.status_code == 200, address
        opened += read(Seen(address, r.text, True, today=today))
    for address, data in error_posts(today, user.id)["/day/{date}"]:
        r = post(client, address, **data)
        assert r.status_code == 400, address
        s = Seen(address, r.text, True, today=today, posted_to="/day/{date}")
        is_open = read(s)
        if address.endswith("/food"):
            assert is_open and add_food(s).find_all("p", "error"), data
    assert opened == 2  # the two ?add=food addresses, and no other
    assert drawn >= 2
    assert not findings, "\n".join(findings)


SIDE_FOLDOUTS = ("add-cardio", "add-weigh-in", "add-measurement")


def test_the_sweeps_open_each_side_fold_out_by_its_mark_and_by_its_error(client):
    """The day page is in BUILT, so every rule runs on it. The sweeps' own addresses must reach each side
    fold-out open by its mark (?add=cardio, ?add=weigh-in, ?add=measurement) and by its form's error, or the
    rules never read an open one."""
    from .test_pages_text import CLAUDE_SKIPS  # noqa: PLC0415

    assert "/day/{date}" in BUILT and "/day/{date}" not in CLAUDE_SKIPS
    sign_in(client)
    user = only_user()
    today = today_of(user).isoformat()
    by_mark, by_error = set(), {}
    for address in get_paths(user.id)["/day/{date}"]:
        r = client.get(address)
        assert r.status_code == 200, address
        by_mark |= {d.attrs["id"] for d in Seen(address, r.text, True, today=today).dom.find_all("details", "add")
                    if "open" in d.attrs}
    for address, data in error_posts(today, user.id)["/day/{date}"]:
        r = post(client, address, **data)
        assert r.status_code == 400, address
        for d in Seen(address, r.text, True, today=today, posted_to="/day/{date}").dom.find_all("details", "add"):
            if "open" in d.attrs:
                by_error.setdefault(d.attrs["id"], []).append(
                    [c.tag for c in d.iter() if c.attrs.get("aria-invalid") == "true"])
    assert set(SIDE_FOLDOUTS) <= by_mark
    for fold in SIDE_FOLDOUTS:
        assert fold in by_error, fold
    # A select's error as well as an input's, on the two fold-outs that have a select.
    for fold in ("add-cardio", "add-measurement"):
        assert ["select"] in by_error[fold] and ["input"] in by_error[fold], (fold, by_error[fold])


def test_the_card_rules_catch_each_break_on_the_real_card(client):
    """Each rule, on the day's real food: a fold-out sent open with no mark and no error, one with an error sent closed,
    an error tied to nothing, a number input with no inputmode, an estimate in brackets or in the figure, the words "of
    which", and a table outside its wrap."""
    sign_in(client)
    services.log_food(only_user().id, {"entries": [{"description": "Dal", "kcal": 180, "estimated": True, "portion": "1"}]}, "claude")
    today = today_of(only_user()).isoformat()
    day = f"/day/{today}"
    page = client.get(day).text
    error = post(client, f"{day}/food", description="Rice", kcal="abc").text
    assert card_findings(Seen(day, page, True, today=today)) == []
    assert card_findings(Seen(f"{day}/food", error, True, today=today, posted_to="/day/{date}")) == []

    def broken(markup: str, old: str, new: str, address: str = day) -> list[str]:
        assert markup.count(old) == 1, old
        return card_findings(Seen(address, markup.replace(old, new), True, today=today, posted_to="/day/{date}"))

    closed, opened = '<details class="add" id="add-food">', '<details class="add" id="add-food" open>'
    assert any("is open" in f for f in broken(page, closed, opened))
    assert any("holds an error, closed" in f for f in broken(error, opened, closed, f"{day}/food"))
    assert any("tied to no input" in f for f in broken(error, ' aria-describedby="food-kcal-error"', "", f"{day}/food"))
    assert any("invalid with no error" in f for f in broken(error, ' id="food-kcal-error"', "", f"{day}/food"))
    assert any("no inputmode" in f for f in broken(page, ' name="kcal" inputmode="numeric"', ' name="kcal"'))
    line, figure = "<small>1. Estimate.</small>", '<span class="entry-name">Dal</span> <span>180\xa0kcal</span>'
    assert any("not a sentence of its own" in f for f in broken(page, line, "<small>1 (estimate).</small>"))
    assert any("more than its kcal" in f for f in broken(page, figure, figure.replace("kcal", "kcal estimate")))
    assert any('"of which"' in f for f in broken(page, line, "<small>1, of which 180 is an estimate.</small>"))
    assert any("table outside" in f for f in broken(page, '<div class="list meals">', '<table><tr><td>x</td></tr></table>'
                                                    '<div class="list meals">'))


# ---------------------------------------------------------------- every form that posts holds its token

@pytest.mark.parametrize("bad", [
    '<form method="post" action="/x"><button>Go</button></form>',
    '<form method="POST" action="/x"><input type="hidden" name="csrf_token" value=""></form>',
    '<form method="post" action="/x"><input type="text" name="csrf_token" value="t"></form>',
    '<form method="post" action="/x"><input type="hidden" name="token" value="t"></form>',
    '<form method="post" action="/x"><input type="hidden" name="csrf_token"></form>',
])
def test_the_token_rule_finds_a_form_that_posts_without_its_token(bad):
    good = ('<form method="post" action="/x" class="inline"><input type="hidden" name="csrf_token" value="t">'
            '<button class="link">Go</button></form><form method="get" action="/y"><button>Find</button></form>')
    assert token_findings(seen(good)) == []
    assert token_findings(seen(good + bad))
    assert token_findings in EVERYWHERE and token_findings in PAGE_RULES


def test_the_token_rule_reads_every_form_on_a_full_day_page(client):
    sign_in(client)
    services.update_settings(only_user().id, {"time_zone": "Asia/Kolkata"}, "web")
    four_weeks(only_user().id)
    today = today_of(only_user()).isoformat()
    page = client.get(f"/day/{today}").text
    s = Seen(f"/day/{today}", page, True, today=today)
    posting = [f for f in s.dom.find_all("form") if f.attrs.get("method") == "post"]
    assert len(posting) >= 15 and token_findings(s) == []  # sign-out, each Confirm and Delete, each fold-out
    one = re.search(r'(<form method="post" action="/entries/food_entry/\d+/delete" class="inline">\s*)'
                    r'<input type="hidden" name="csrf_token" value="[^"]+">', page)
    broken = page.replace(one.group(0), one.group(1), 1)
    assert [f for f in token_findings(Seen(f"/day/{today}", broken, True, today=today)) if "food_entry" in f]


EDIT_ROUTE = "/entries/{kind}/{entry_id}/edit"


def test_the_sweeps_reach_each_kinds_edit_page_and_its_errors(client):
    """The edit pages are in BUILT, so every rule runs on them. The sweeps' own addresses must reach each kind's
    edit page, and each kind's page sent back with an error, on an input, a select and a textarea, or the rules
    never read them."""
    from .test_pages_text import CLAUDE_SKIPS  # noqa: PLC0415

    assert EDIT_ROUTE in BUILT and EDIT_ROUTE not in CLAUDE_SKIPS
    sign_in(client)
    user = only_user()
    ACCOUNTS["four weeks"](user.id)
    today = today_of(user).isoformat()
    kinds = {kind for kind, _ in ENTRY_MODELS}
    assert {a.split("/")[2] for a in get_paths(user.id)[EDIT_ROUTE]} == kinds
    invalid: dict[str, set[str]] = {}
    for address, data in error_posts(today, user.id)[EDIT_ROUTE]:
        r = post(client, address, **data)
        assert r.status_code == 400, address
        invalid.setdefault(address.split("/")[2], set()).update(
            n.tag for n in parse(r.text).iter() if n.attrs.get("aria-invalid") == "true")
    assert set(invalid) == kinds and all(invalid.values()), invalid
    assert set().union(*invalid.values()) == {"input", "select", "textarea"}


# ---------------------------------------------------------------- Today's drawings and names, and the one popover

def today_page(client, account: str = "four weeks") -> tuple[str, str]:
    """Today's page on an account, with its week: (address, markup)."""
    sign_in(client)
    ACCOUNTS[account](only_user().id)
    address = f"/day/{today_of(only_user()).isoformat()}"
    r = client.get(address)
    assert r.status_code == 200 and '<nav class="week" aria-label="The last 7 days">' in r.text
    return address, r.text


def test_the_name_and_popover_rules_catch_each_break_on_the_real_pages(client):
    """Each rule passes the real page, and finds each break in it. On Today: a drawing with no desc, one with no role, a
    panel whose name is gone. Today opens its rows in place: it has no tile and no popover. On Home, the one page with a
    popover: a button that names none, a menu that is no popover, and a menu whose name is gone."""
    address, page = today_page(client)
    home = client.get("/").text
    today = address.split("/")[2]
    rules = (popover_findings, twin_findings, svg_findings, labelledby_findings)

    def found(markup: str, where: str) -> list[str]:
        return [f for rule in rules for f in rule(Seen(where, markup, True, today=today))]

    assert found(page, address) == found(home, "/") == []
    s = Seen(address, page, True, today=today)
    assert len(s.dom.find_all("section", "panel")) >= 4
    assert "popover" not in page and not s.dom.find_all(cls="tile") and home.count('popovertarget="menu"') == 1

    def broken(old: str, new: str, markup: str, where: str) -> list[str]:
        assert len(re.findall(old, markup, re.S)) == 1, old
        return found(re.sub(old, new, markup, count=1, flags=re.S), where)

    drawing = r'(<svg class="water" height="104") role="img"(><title>Body weight</title>)<desc>.*?</desc>'
    assert any("without role, title and desc" in f for f in broken(drawing, r'\1 role="img"\2', page, address))
    role = r'(<svg class="water" height="104") role="img"'
    assert any("without role, title and desc" in f for f in broken(role, r"\1", page, address))
    assert any("aria-labelledby" in f for f in broken('<h2 id="weight-title"', "<h2", page, address))
    assert any("names no popover" in f for f in broken('popovertarget="menu"', 'popovertarget="nope"', home, "/"))
    assert any("names no popover" in f for f in broken('<nav id="menu" popover ', '<nav id="menu" ', home, "/"))
    assert any("names no element" in f for f in broken('id="menu-name" ', "", home, "/"))


def _one_weigh_in(user_id: int, today) -> None:
    services.log_bodyweight(user_id, {"kg": "80"}, "claude")


def _none_in_28_days(user_id: int, today) -> None:
    for n in (40, 45):
        services.log_bodyweight(user_id, {"kg": "80", "date": (today - timedelta(days=n)).isoformat()}, "claude")


def _two_recent_no_rate(user_id: int, today) -> None:
    services.log_bodyweight(user_id, {"kg": "80.4", "date": (today - timedelta(days=3)).isoformat()}, "claude")
    services.log_bodyweight(user_id, {"kg": "80"}, "claude")


def _food_in_28_not_7(user_id: int, today) -> None:
    services.log_food(user_id, {"date": (today - timedelta(days=10)).isoformat(),
                                "entries": [{"description": "Dal", "kcal": 400}]}, "claude")


def _targets_and_a_zero_rate(user_id: int, today) -> None:
    services.update_settings(user_id, {"calorie_target_kcal": 2000, "target_sessions_per_week": 0,
                                       "target_cardio_minutes_per_week": 150}, "web")
    for n in (21, 14, 7, 0):
        services.log_bodyweight(user_id, {"kg": "80", "date": (today - timedelta(days=n)).isoformat()}, "claude")
    services.log_food(user_id, {"date": (today - timedelta(days=1)).isoformat(),  # a day that is over: it is in the average
                                "entries": [{"description": "Thali", "kcal": 1000}]}, "claude")


def _a_day_at_0_kcal(user_id: int, today) -> None:
    services.log_food(user_id, {"date": (today - timedelta(days=1)).isoformat(),  # a day that is over: it is in the average
                                "entries": [{"description": "Black coffee", "kcal": 0}]}, "claude")


def _one_lift_session_and_cardio_today(user_id: int, today) -> None:
    services.log_lifts(user_id, {"sets": [{"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude")
    services.log_cardio(user_id, {"exercise": "Outdoor Walk", "minutes": 30}, "claude")


NO_TARGET = "No food yet No calorie target set. Set one"
WEIGH_IN_TOO = "Food, lifts, cardio, a weigh-in and measurements."

# Each state on Today: every panel it draws, and what that panel says there: proof the page reached it. {ago}
# is a day of its own, by GLANCE_DAYS. 2 states differ in food of days gone by alone, which Today does not say:
# PROGRESS_SAYS tells them apart.
GLANCE_STATES = {
    _one_weigh_in: {"Eaten today": NO_TARGET, "More": "Food, lifts, cardio and measurements.",
                    "Body weight": "80 kg One weigh-in in the last 28 days. The chart starts from the second one."},
    _none_in_28_days: {"Eaten today": NO_TARGET, "More": WEIGH_IN_TOO,
                       "Body weight": "80 kg No weigh-ins in the last 28 days."},
    _a_day_at_0_kcal: {"Eaten today": NO_TARGET, "More": WEIGH_IN_TOO},
    _two_recent_no_rate: {"Eaten today": NO_TARGET, "Body weight": "Down 0.4 kg since {ago} 80 kg {ago}, 80.4 Today",
                          "More": "Food, lifts, cardio and measurements."},
    _food_in_28_not_7: {"Eaten today": NO_TARGET, "More": WEIGH_IN_TOO},
    _one_lift_session_and_cardio_today: {"Eaten today": NO_TARGET, "Lifts": "Back Squat Sets of 5 60 kg",
                                         "Cardio": "Outdoor Walk 30:00", "More": "Food, a weigh-in and measurements."},
    _targets_and_a_zero_rate: {"Eaten today": "No food yet 2,000 kcal is the target",
                               "Body weight": "The same as {ago} 80 kg {ago}, 80 Today",
                               "More": "Food, lifts, cardio and measurements."},
}
GLANCE_DAYS = {_two_recent_no_rate: 3, _targets_and_a_zero_rate: 21}


def unsaid(page: str, held: dict, state, today) -> list[str]:
    """What a page does not say of a state: a panel drawn or not drawn, or a panel's words that are missing."""
    ago = formatting.day((today - timedelta(days=GLANCE_DAYS.get(state, 0))).isoformat(), today.isoformat())
    if set(signed_in.panels(page)) != set(held):
        return [f"the panels are {signed_in.panels(page)}, not {sorted(held)}"]
    said = {name: signed_in.text(signed_in.panel(page, name)) for name in held}
    return [f"{name} says {said[name]!r}" for name, words in held.items() if words.format(ago=ago) not in said[name]]


@pytest.mark.parametrize("state", list(GLANCE_STATES), ids=lambda f: f.__name__.strip("_"))
def test_the_glance_states_the_sweeps_never_reach_keep_every_rule(client, state):
    """The sweeps' accounts never show one weigh-in in 28 days, weigh-ins but none in 28 days, 2 weigh-ins alone, food in
    28 days but none in 7, or a weight that stands still. Each such page, and the page sent back with an error, keeps
    the frame rules, the page rules, T1's text rules and T3's step 4 checks."""
    sign_in(client)
    user = only_user()
    today = today_of(user)
    state(user.id, today)
    address = f"/day/{today.isoformat()}"
    names, notes, entered = names_of(user.id), entered_notes(user.id), entered_text(user.id)
    r = client.get(address)
    error = post(client, f"{address}/weigh-in", kg="abc")
    assert r.status_code == 200 and error.status_code == 400
    findings = []
    zone_missing = not only_user().time_zone
    for s in (Seen(address, r.text, True, zone_missing=zone_missing, today=today.isoformat()),
              Seen(f"{address}/weigh-in", error.text, True, zone_missing=zone_missing, today=today.isoformat(),
                   calm=True, posted_to="/day/{date}")):
        assert len(s.dom.find_all("nav", "week")) == 1
        assert unsaid(s.markup, GLANCE_STATES[state], state, today) == [], state.__name__
        findings += frame_findings(s) + page_rule_findings(s)
        findings += page_findings(s.address, s.markup, entered, user.id, route=s.posted_to or None)
        findings += step_4_findings(s.address, s.markup, names, notes, route=s.posted_to or None)
    assert not findings, "\n".join(findings)


@pytest.mark.parametrize("account", sorted(ACCOUNTS))
def test_the_sweeps_reach_todays_week_and_past_days_without_it(client, account):
    """Both sweeps render every address of get_paths: today's page on each account carries the last 7 days, a new
    account's the way to start in their place, and every other day, a day after today among them, carries neither."""
    sign_in(client)
    user = only_user()
    ACCOUNTS[account](user.id)
    today = today_of(only_user()).isoformat()
    on_today, other = 0, 0
    for address in get_paths(user.id)["/day/{date}"]:
        r = client.get(address)
        assert r.status_code == 200, address
        has = ('<nav class="week" aria-label="The last 7 days">' in r.text, '<section class="hello" ' in r.text)
        assert "popover" not in r.text, address
        if address.split("?")[0].split("/")[2] == today:
            assert has == ((False, True) if account == "empty" else (True, False)), address
            on_today += 1
        else:
            assert has == (False, False), address
            other += 1
    assert on_today >= 10 and other >= 2


# ---------------------------------------------------------------- titled cards and panels, and the day blocks

def _home(node: Node, goals: bool = False):
    """The nearest card or sheet holding a node, or, on a route of GOAL_ROUTES (goals=True), the open goal
    (li.goal) holding it, or None. Off those routes an li.goal is no one's home."""
    return next((a for a in node.ancestors()
                 if a.is_(cls="card") or a.is_(cls="sheet") or (goals and a.is_("li", "goal"))), None)


# The contract's one titled aside.card, by route: Goals' Set a goal, aside.card.set-goal with id="set-goal".
TITLED_ASIDES = {"/goals": "set-goal"}
# The routes whose page holds open goals, each li.goal its own card-like home: Goals alone.
GOAL_ROUTES = {"/goals"}


def panel_findings(s: Seen) -> list[str]:
    """The card rule on the 4 pages behind the tabs. Every section in main is a panel, or the greeting of a page with nothing
    on it yet (section.hello), and a panel is a section, or on the route TITLED_ASIDES names the aside of that class
    and id. Each stands on the board, in no other panel and in no goal,
    and is named by its own h2, its only one and the first words in it. Every h2 in main is a panel's or the greeting's.
    An open goal is found only on a route of GOAL_ROUTES: a details.goal alone in its li in the list Open goals of the
    panel Your goals, in no other goal, with one name in its own row and no heading."""
    [main], out = s.dom.find_all("main"), []
    out += [f"a <section> in main is not a panel: {n.attrs}" for n in main.find_all("section")
            if not {"panel", "hello"} & set(n.classes)]
    out += [f"the h2 {h.text()!r} sits in no panel" for h in main.find_all("h2")
            if not h.inside(cls="panel") and not h.inside("section", "hello")]
    aside = TITLED_ASIDES.get(s.route)
    for panel in main.find_all(cls="panel"):
        heads, named = panel.find_all("h2"), panel.attrs.get("aria-labelledby")
        title = heads[0].text() if heads else panel.attrs
        if panel.inside(cls="panel") or panel.inside(cls="goal"):
            out.append(f"the {title!r} panel sits inside a panel or a goal")
        elif not panel.parent.is_("div", "board"):
            out.append(f"the {title!r} panel is not on the board")
        if panel.tag != "section" and not (panel.tag == "aside" and aside and aside in panel.classes
                                           and panel.attrs.get("id") == aside):
            out.append(f"the {title!r} panel is a <{panel.tag}>")
        if len(heads) != 1:
            out.append(f"the {title!r} panel holds {len(heads)} h2s")
        elif not named or named != heads[0].attrs.get("id"):
            out.append(f"the {title!r} panel is named by {named!r}, not by its own h2")
        elif not panel.text().startswith(title):
            out.append(f"the {title!r} panel does not start with its name")
    for goal in (n for n in s.dom.iter() if "goal" in n.classes and not n.inside("svg")):
        where, item = goal.attrs.get("id"), goal.parent
        if s.route not in GOAL_ROUTES:
            out.append(f"the goal {where!r} is on {s.route}, a page with no open goals")
            continue
        if goal.inside(cls="goal"):
            out.append(f"the goal {where!r} sits inside a goal")
        if goal.tag != "details" or item.tag != "li" or item.elements() != [goal] or not item.parent.is_("ul", "list") \
                or item.parent.attrs.get("aria-label") != "Open goals":
            out.append(f"the goal {where!r} is not alone in its li of the list Open goals")
        if [a.attrs.get("aria-labelledby") for a in goal.ancestors() if a.is_(cls="panel")] != ["goals-title"]:
            out.append(f"the goal {where!r} is not in the panel Your goals")
        names = goal.find_all("strong")
        if len(names) != 1:
            out.append(f"the goal {where!r} holds {len(names)} names")
        elif names[0].parent.tag != "summary" or names[0].parent is not goal.elements()[0]:
            out.append(f"the goal {where!r} has its name outside its own row")
        if goal.find_all("h2"):
            out.append(f"the goal {where!r} holds a heading")
    return out


def titled_card_findings(s: Seen) -> list[str]:
    """The card rule on one page. Behind the tabs: panel_findings. On a page of the older look, section L's:
    a card with an h2 is a section.card named by aria-labelledby, each but the Today card by its own h2, which is
    its only one and sits as its child or in its own div.card-head. Where the contract names one
    (TITLED_ASIDES), a titled card is an aside.card of that class and id, named the same way. A card with no title is
    a bare div.card named by nothing. No card sits in a card or in an open goal.
    An open goal, li.goal in ul.goals, is found only on a route of GOAL_ROUTES. There it sits in no card, no sheet
    and no other goal, holds no sheet, and is the home of its own one h2, which sits in its own div.goal-head.
    Every section in main is a card, and every h2 in main sits in a card, a sheet or, on those routes, an open
    goal. No id repeats."""
    if site_frame.drawn(s) or site_frame.board(s):  # the site's look, public or signed in: its frame has rules of its own
        return site_frame.section_findings(s) + (panel_findings(s) if site_frame.board(s) else [])
    out = []
    goals = s.route in GOAL_ROUTES
    for main in s.dom.find_all("main"):
        out += [f"a <section> in main is not a card: {n.attrs}" for n in main.find_all("section") if "card" not in n.classes]
        out += [f"the h2 {h.text()!r} sits in no card or sheet" for h in main.find_all("h2") if _home(h, goals) is None]
    for goal in s.dom.find_all("li", "goal"):
        where = goal.attrs.get("id")
        if not goals:
            out.append(f"the goal {where!r} is on {s.route}, a page with no open goals")
            continue
        heads = [h for h in goal.find_all("h2") if _home(h, goals) is goal]
        if len(heads) != 1:
            out.append(f"the goal {where!r} holds {len(heads)} h2s, not its own one")
        for h in heads:
            head = next((a for a in h.ancestors() if a.is_("div", "goal-head")), None)
            if head is None or head.parent is not goal:
                out.append(f"the goal {where!r} has its h2 {h.text()!r} outside its own div.goal-head")
        if not goal.parent.is_("ul", "goals"):
            out.append(f"the goal {where!r} is not in ul.goals")
        if any(a.is_(cls="card") or a.is_("li", "goal") for a in goal.ancestors()):
            out.append(f"the goal {where!r} sits inside a card")
        if any(a.is_(cls="sheet") for a in goal.ancestors()):
            out.append(f"the goal {where!r} sits inside a sheet")
        out += [f"a sheet sits inside the goal {where!r}" for _ in goal.find_all(cls="sheet")]
    aside = TITLED_ASIDES.get(s.route)
    for card in s.dom.find_all(cls="card"):
        named = card.attrs.get("aria-labelledby", "")
        if any(a.is_(cls="card") or a.is_("li", "goal") for a in card.ancestors()):
            out.append(f"a card sits inside a card: {card.attrs}")
        heads = [h for h in card.find_all("h2") if _home(h, goals) is card]  # its own, not a nested card's
        if "hero" in card.classes:
            if card.tag != "section" or named not in {n.attrs.get("id") for n in card.iter()}:
                out.append("the Today card is not a section named by an element inside it")
            continue
        if not heads:
            if card.tag != "div" or named:
                out.append(f"a card with no title is a <{card.tag}> named by {named!r}")
            continue
        title = heads[0].text()
        titled = card.tag == "section" or (card.tag == "aside" and aside is not None and aside in card.classes
                                            and card.attrs.get("id") == aside)
        if not titled or not named or named != heads[0].attrs.get("id"):
            out.append(f"the {title!r} card is a <{card.tag}> named by {named!r}, not by its own h2")
        if len(heads) > 1:
            out.append(f"the {title!r} card holds {len(heads)} h2s")
        head = [k for k in card.elements() if k.is_("div", "card-head")]
        parent = heads[0].parent
        if not (parent is card and not head or head and parent is head[0]):
            out.append(f"the {title!r} card's h2 is not its own child or in its own card-head")
    ids = [n.attrs["id"] for n in s.dom.iter() if n.attrs.get("id")]
    out += [f"the id {i!r} is on the page {ids.count(i)} times" for i in sorted(set(ids)) if ids.count(i) > 1]
    return out


# What a day of get_days is, and the block and the words that say so: a whole block, half a one, or an empty one.
DAY_WORDS = {"lift": ("lift", "lift session"), "both": ("cardio", "cardio and climbs"), "cardio": ("cardio", "cardio only"),
             "climb": ("cardio", "climbs only"), "said": ("cardio", "trained, no details"),
             "none": ("none", "no training logged")}


def day_state(day: dict) -> str:
    """The state a get_days day calls for: a lift session, else cardio, climbs or both, else training with no details,
    else none."""
    if day["lift_sessions"]:
        return "lift"
    if day["cardio_entries"]:
        return "both" if day.get("climbs") else "cardio"
    return "climb" if day.get("climbs") else "said" if day.get("no_details") else "none"


def day_words(day: dict, today: str) -> str:
    """A block's hidden words: the day as formatting.day writes it, ", today" on today, then what was trained."""
    return f"{formatting.day(day['date'], today)}{', today' if day['date'] == today else ''}: {DAY_WORDS[day_state(day)][1]}."


def block_findings(blocks: Node, days: list[dict], today: str, week: bool) -> list[str]:
    """One list of day blocks against get_days: one li a day, oldest first, each one link to its day, the last the
    current one. A month's link is the block; a week's holds the block and the day's name, hidden from a screen reader.
    Besides these a link holds its hidden words, and nothing more."""
    out, items = [], blocks.elements()
    if len(items) != len(days):
        out.append(f"{len(items)} blocks for {len(days)} days")
    for n, (li, day) in enumerate(zip(items, days)):
        links = li.elements()
        if li.tag != "li" or [k.tag for k in links] != ["a"]:
            out.append(f"{day['date']}: not one link in its li")
            continue
        [a], last, state = links, n == len(items) - 1, DAY_WORDS[day_state(day)][0]
        if a.attrs.get("href") != f"/day/{day['date']}":
            out.append(f"{day['date']}: links to {a.attrs.get('href')!r}")
        if a.attrs.get("aria-current") != ("date" if last else None):
            out.append(f"{day['date']}: aria-current is {a.attrs.get('aria-current')!r}")
        shown = [k.classes for k in a.find_all("i")] if week else [a.classes]
        if shown != [[state]]:
            out.append(f"{day['date']}: the block is {shown}, not {[[state]]}")
        name, words = formatting.day(day["date"], today)[:3], day_words(day, today)
        said = [k.text() for k in a.find_all("span", "sr")]
        if said != [words]:
            out.append(f"{day['date']}: the hidden words say {said}, not {[words]}")
        want = [("i", None, ""), ("span", "true", name)] if week else []
        if [(k.tag, k.attrs.get("aria-hidden"), k.text()) for k in a.elements() if "sr" not in k.classes] != want \
                or tr.squash(a.text()) != tr.squash(" ".join([name] * week + said)):
            out.append(f"{day['date']}: the block holds more than its day and its hidden words")
    return out


def week_findings(s: Seen, grid: dict) -> list[str]:
    """The last 7 days in Today's head, named, against get_days."""
    weeks = s.dom.find_all("nav", "week")
    if len(weeks) != 1 or weeks[0].attrs.get("aria-label") != "The last 7 days" or [k.tag for k in weeks[0].elements()] != ["ul"]:
        return [f"{len(weeks)} weeks, not one list named The last 7 days"]
    return block_findings(weeks[0].elements()[0], grid["days"][-7:], grid["today"], week=True)


def month_findings(s: Seen, grid: dict) -> list[str]:
    """The last 28 days on Progress against get_days: a weekday row, hidden, of 7 letters from the first day shown, then
    the blocks."""
    months = s.dom.find_all("div", "month")
    if len(months) != 1 or [k.tag for k in months[0].elements()] != ["p", "ul"]:
        return [f"{len(months)} months, not one of a weekday row and a list"]
    row, blocks = months[0].elements()
    letters = [formatting.weekday_letter(d["date"]) for d in grid["days"][:7]]
    wrong = row.attrs.get("aria-hidden") != "true" or [k.text() for k in row.elements()] != letters
    return [f"the weekday row is not one hidden row of {letters}"] * wrong + \
        block_findings(blocks, grid["days"], grid["today"], week=False)


@pytest.mark.parametrize("account", sorted(ACCOUNTS))
def test_every_day_page_names_its_panels_and_today_and_progress_draw_each_day(client, account):
    """On each account, every day address the sweeps render and every day page sent back with its error: the card rule and
    no repeated id. The day blocks against get_days: the last 7 on today's page, but on a new account's, and the last 28
    on Progress once training is logged. Neither stands anywhere else."""
    sign_in(client)
    user = only_user()
    ACCOUNTS[account](user.id)
    today = today_of(only_user()).isoformat()
    grid = services.get_days(user.id)
    assert len(grid["days"]) == 28
    trained = any(day_state(d) != "none" for d in grid["days"])
    assert trained == (account in ("four weeks", "edge"))
    pages = [(address, client.get(address)) for address in get_paths(user.id)["/day/{date}"]]
    pages += [(address, post(client, address, **data)) for address, data in error_posts(today, user.id)["/day/{date}"]]
    findings, on_today = [], 0
    for address, r in pages:
        assert r.status_code in (200, 400), address
        s = Seen(address, r.text, True, today=today, posted_to="" if r.status_code == 200 else "/day/{date}")
        findings += [f"{address}: {f}" for f in titled_card_findings(s)]
        if address.split("?")[0].split("/")[2] == today and account != "empty":
            findings += [f"{address}: {f}" for f in week_findings(s, grid)]
        elif s.dom.find_all("nav", "week"):
            findings.append(f"{address}: a week off today, or on a new account")
        on_today += address.split("?")[0].split("/")[2] == today
        findings += [f"{address}: a month on a day" for _ in s.dom.find_all("div", "month")]
    for address in get_paths(user.id)["/progress"]:
        r = client.get(address)
        assert r.status_code == 200, address
        s = Seen(address, r.text, True, today=today)
        findings += [f"{address}: {f}" for f in titled_card_findings(s) + (month_findings(s, grid) if trained else [])]
        findings += [f"{address}: a month with no training" for _ in s.dom.find_all("div", "month") if not trained]
    assert on_today >= 10 and len(pages) > on_today
    assert not findings, "\n".join(findings)


def test_the_panel_and_day_checks_catch_each_break_on_the_real_page(client, monkeypatch):
    """The checks pass the real Today and the real Progress, and find each break in them. The clock is the fixed day's, so
    each day's state is known, and each block's markup is built from its day's own state."""
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    address, page = today_page(client)
    today = address.split("/")[2]
    grid = services.get_days(only_user().id)
    assert today == grid["today"] == "2026-11-10"
    pages = {"day": (address, page, week_findings), "progress": ("/progress", client.get("/progress").text, month_findings)}

    def found(where: str, markup: str) -> list[str]:
        at, _, days = pages[where]
        s = Seen(at, markup, True, today=today)
        return titled_card_findings(s) + days(s, grid)

    assert found("day", page) == found("progress", pages["progress"][1]) == []

    def broken(where: str, old: str, new: str) -> list[str]:
        assert pages[where][1].count(old) == 1, old
        return found(where, pages[where][1].replace(old, new))

    # A repeated id, every panel still named by its own h2: only the id check finds it.
    more = '<h2 class="sr" id="more-title">Goals and more</h2>'
    assert broken("day", more, more + '<span id="food-title"></span>') == ["the id 'food-title' is on the page 2 times"]
    weight = '<section class="panel of-body" aria-labelledby="weight-title">'
    lifts = '<section class="panel of-lifts" aria-labelledby="lifts-title">'
    head, second, tail = grid["days"][0], grid["days"][1], grid["days"][-1]
    words = day_words(tail, today)
    assert words == "Tue 10 Nov, today: cardio only."
    first = f'<a href="/day/{head["date"]}" class="{DAY_WORDS[day_state(head)][0]}">'
    last = f'<a href="/day/{today}" aria-current="date" class="cardio">'
    link, hidden = f'<a href="/day/{today}" aria-current="date"><i class="cardio"></i>', f'<span class="sr">{words}</span>'
    day_name = '<span aria-hidden="true">Tue</span> ' + hidden
    # (the page, the edit, the finding it must give): each case is caught by its own clause, not only by a neighbour's.
    cases = {
        "a titled panel as a bare div": ("progress", lifts, '<div class="panel">', "panel is a <div>"),
        "a panel named by another's h2": ("day", weight, weight.replace("weight-title", "food-title"),
                                          "named by 'food-title', not by its own h2"),
        "a panel named by nothing": ("day", weight, '<section class="panel of-body">', "a section with no heading of its own"),
        "a repeated id": ("day", 'id="more-title"', 'id="food-title"', "on the page 2 times"),
        "two h2s": ("day", more, more + '<h2 id="more-extra">More still</h2>', "panel holds 2 h2s"),
        "a titled section that is no panel": ("progress", lifts, '<section aria-labelledby="lifts-title">', "is not a panel"),
        "a titled div that is no panel": ("progress", lifts, "<div>", "sits in no panel"),
        "a nested untitled panel": ("progress", lifts, lifts + '<div class="panel"><p>x</p></div>', "sits inside a panel"),
        "a nested titled panel": ("progress", lifts, lifts + '<section class="panel" aria-labelledby="n-t"><h2 id="n-t">N</h2>'
                                  "</section>", "sits inside a panel"),
        "a panel off the board": ("progress", '<div class="board">', '<div class="side">', "is not on the board"),
        "words before the name": ("day", more, "<p>First</p>" + more, "does not start with its name"),
        "the week with no name": ("day", ' aria-label="The last 7 days"', "", "not one list named"),
        "a week's day not the current one": ("day", link, link.replace(' aria-current="date"', ""), ": aria-current is None"),
        "a week's wrong block": ("day", link, link.replace('"cardio"', '"lift"'), ": the block is"),
        "a week's block of two states": ("day", link, link.replace('"cardio"', '"cardio lift"'), ": the block is"),
        "a week's wrong day": ("day", link, link.replace(today, grid["days"][-2]["date"]), ": links to"),
        "a week's day name read out": ("day", day_name, day_name.replace(' aria-hidden="true"', ""), "holds more than"),
        "a week's wrong day name": ("day", day_name, day_name.replace(">Tue<", ">Mon<"), "holds more than"),
        "a week's words of another state": ("day", hidden, hidden.replace("cardio only", "lift session"), "the hidden words say"),
        "today on the first": ("progress", first, first.replace(" class", ' aria-current="date" class'),
                               ": aria-current is 'date'"),
        "the first one's day": ("progress", first, first.replace(head["date"], second["date"]), ": links to"),
        "no today": ("progress", last, last.replace(' aria-current="date"', ""), ": aria-current is None"),
        "two states": ("progress", last, last.replace('"cardio"', '"lift cardio"'), ": the block is"),
        "the words no longer hidden": ("progress", hidden, hidden.replace(' class="sr"', ""), "the hidden words say []"),
        "an empty span beside the words": ("progress", hidden, hidden + '<span class="x"></span>', "holds more than"),
        "loose words beside the words": ("progress", hidden, hidden + "10", "holds more than"),
        "the wrong state's words": ("progress", words, words.replace("cardio only", "lift session"), "the hidden words say"),
        "no ', today'": ("progress", words, words.replace(", today", ""), "the hidden words say"),
        "the wrong day": ("progress", words, words.replace("Tue 10 Nov", "Mon 9 Nov"), "the hidden words say"),
        "a day left out": ("progress", f"<li>{last}{hidden}</a></li>", "", "27 blocks for 28 days"),
        "the weekday row unhidden": ("progress", '<div class="month"><p aria-hidden="true">', '<div class="month"><p>',
                                     "the weekday row"),
    }
    missed = {name: broken(*edit) for name, (*edit, said) in cases.items() if not any(said in f for f in broken(*edit))}
    assert not missed, missed
    assert broken("progress", words, words.replace(", today", "")) == [
        f"{today}: the hidden words say ['Tue 10 Nov: cardio only.'], not {[words]}"]


# ---------------------------------------------------------------- Progress (passes B8 and B9)

# The titled cards on Progress, in markup order: (classes, id, its h2's id, its h2's words). Section L's order.
# What each account's Progress draws, in order: a panel for what was logged and none for what was not.
PROGRESS_PANELS = {"empty": [], "macros": ["Eaten a day"],
                   **dict.fromkeys(("four weeks", "edge"), ["Body weight", "Eaten a day", "Lifts", "Last 28 days",
                                                            "Cardio, last 28 days"])}


def built_findings(s: Seen, user_id: int) -> list[str]:
    """Every rule a route in BUILT keeps that a route outside it skips: the page rules and T3's structure checks,
    run whether or not BUILT names the route."""
    return ([f"{s.address}: {f}" for rule in PAGE_RULES for f in rule(s)]
            + structure_findings(s.address, s.markup, entered_notes(user_id), s.dom))


def progress_panels(s: Seen) -> list[str]:
    """The name of each panel in Progress' main, in order."""
    [main] = s.dom.find_all("main")
    return [next(iter(panel.find_all("h2"))).text() for panel in main.find_all("section", "panel")]


@pytest.mark.parametrize("account", sorted(ACCOUNTS))
def test_progress_keeps_the_card_rule_on_the_whole_page(client, account):
    """On each account: every section is named by its own heading and no id repeats, with nothing left over. The panels
    run as PROGRESS_PANELS (signed-in-look.md, decision 3)."""
    sign_in(client)
    ACCOUNTS[account](only_user().id)
    r = client.get("/progress")
    assert r.status_code == 200
    s = Seen("/progress", r.text, True, today=today_of(only_user()).isoformat())
    assert titled_card_findings(s) == []
    assert progress_panels(s) == PROGRESS_PANELS[account]
    assert "/progress" in BUILT and "/progress" not in CLAUDE_SKIPS
    assert built_findings(s, only_user().id) == []


# Each glance state on Progress, as GLANCE_STATES holds Today: every panel, and what it says there.
PROGRESS_SAYS = {
    _one_weigh_in: {"Body weight": "80 kg One weigh-in in the last 28 days. The chart starts from the second one."},
    _none_in_28_days: {"Body weight": "80 kg No weigh-ins in the last 28 days."},
    _a_day_at_0_kcal: {"Eaten a day": "Average, last 7 days Open the day 0 kcal"},
    _two_recent_no_rate: {"Body weight": "Down 0.4 kg since {ago} 80 kg {ago}, 80.4 Today"},
    _food_in_28_not_7: {"Eaten a day": "No average No food logged in the last 7 days."},
    _one_lift_session_and_cardio_today: {"Lifts": "Estimated max Back Squat 70 kg", "Last 28 days": "1 lift session",
                                         "Cardio, last 28 days": "30 min a week Outdoor Walk 30 min"},
    _targets_and_a_zero_rate: {"Body weight": "The same as {ago} 80 kg {ago}, 80 Today",
                               "Eaten a day": "1,000 kcal Goal 2,000"},
}
# The last 7 days' bars where food was logged in the last 28 days, today last: each one's words.
NO_FOOD = "Nothing logged"
PROGRESS_BARS = {_a_day_at_0_kcal: [NO_FOOD] * 5 + ["0\xa0kcal", NO_FOOD], _food_in_28_not_7: [NO_FOOD] * 7,
                 _targets_and_a_zero_rate: [NO_FOOD] * 5 + ["1,000\xa0kcal", NO_FOOD]}


def food_bars(s: Seen, today) -> list[str]:
    """What each bar of the last 7 days says, today last. Each is named by its day and links to it, and a day with food,
    0 kcal too, has a bar to see where a day with none has not."""
    bars = [a for week in s.dom.find_all("div", "days7") for a in week.find_all("a")]
    for ago, a in zip(range(6, -1, -1), bars):
        day = (today - timedelta(days=ago)).isoformat()
        assert (a.attrs["href"], a.attrs["data-day"]) == (f"/day/{day}", formatting.day(day, today.isoformat()))
        assert a.attrs["aria-label"] == f"{a.attrs['data-day']}: {a.attrs['data-kcal']}"
        assert (float(a.find_all("rect")[0].attrs["height"]) > 0) == (a.attrs["data-kcal"] != NO_FOOD), a.attrs
    return [a.attrs["data-kcal"] for a in bars]


@pytest.mark.parametrize("state", list(GLANCE_STATES), ids=lambda f: f.__name__.strip("_"))
def test_progress_in_the_states_the_sweeps_never_reach_keeps_every_rule_it_holds(client, state):
    """The glance states on Progress, where Body weight shows one weigh-in, none in 28 days or 2 alone, and a day at 0
    kcal has a bar: the frame rules, the page rules every page keeps, T1's text rules and T3's step 4 checks hold, and
    the card rule finds nothing. Each state's own words show. So on Goals, which says a target of 0 sessions."""
    sign_in(client)
    user = only_user()
    today = today_of(user)
    state(user.id, today)
    r = client.get("/progress")
    goals = client.get("/goals")
    assert r.status_code == goals.status_code == 200
    assert set(PROGRESS_SAYS) == set(GLANCE_STATES)
    assert unsaid(r.text, PROGRESS_SAYS[state], state, today) == [], state.__name__
    amounts = signed_in.panel(goals.text, "Last 7 days")
    assert (amounts is not None) == (state is _targets_and_a_zero_rate)
    assert amounts is None or "Lift sessions 0 goal" in signed_in.text(amounts)
    for address, page in (("/progress", r.text), ("/goals", goals.text)):
        s = Seen(address, page, True, zone_missing=not only_user().time_zone, today=today.isoformat())
        assert food_bars(s, today) == (PROGRESS_BARS.get(state, []) if address == "/progress" else [])
        findings = frame_findings(s) + page_rule_findings(s)
        findings += page_findings(address, page, entered_text(user.id), user.id)
        findings += step_4_findings(address, page, names_of(user.id), entered_notes(user.id))
        assert not findings, "\n".join(findings)
        assert titled_card_findings(s) == []
        assert built_findings(s, user.id) == []


# ---------------------------------------------------------------- a lift's page (pass B10)

# The cards in a lift page's main, in markup order: (classes less is-empty, the id its aria-labelledby names, its
# h2's words). How it has moved first (plateau-read.md, P2), but on a lift with no moved entry (LIFT_CARDS_UNMOVED).
# With nothing logged, one card with no title.
LIFT_CARDS = [(["card", "moved-card"], "moved-title", "How it has moved"),
              (["card", "chart-card"], "max-title", "Estimated max"), (["card", "bests-card"], "bests-title", "Bests"),
              (["card"], "sessions-title", "Sessions")]
LIFT_CARDS_UNMOVED = LIFT_CARDS[1:]
LIFT_NOTHING = [(["card"], None, None)]


def lift_cards(s: Seen) -> list[tuple]:
    """Each card in a lift page's main, in order, as LIFT_CARDS reads it."""
    [main] = s.dom.find_all("main")
    return [([c for c in card.classes if c != "is-empty"], card.attrs.get("aria-labelledby"),
             next((h.text() for h in card.find_all("h2")), None)) for card in main.elements() if card.is_(cls="card")]


@pytest.mark.parametrize("account", sorted(ACCOUNTS))
def test_each_lift_page_keeps_the_card_rule_and_every_built_rule(client, account):
    """On each account, every lift page the sweeps render: the card rule (a titled card is a section named by its own
    h2, a card with no title a bare div, no card in a card, every h2 in a card) and no id repeats, with every rule a
    route in BUILT keeps. The cards run Estimated max, Bests, Sessions, or one card with nothing logged."""
    sign_in(client)
    ACCOUNTS[account](only_user().id)
    uid, today = only_user().id, today_of(only_user()).isoformat()
    assert "/progress/{lift}" in BUILT and "/progress/{lift}" not in CLAUDE_SKIPS
    findings, kinds = [], set()
    for address in get_paths(uid)["/progress/{lift}"]:
        r = client.get(address)
        assert r.status_code == 200, address
        s = Seen(address, r.text, True, today=today)
        findings += [f"{address}: {f}" for f in titled_card_findings(s)] + built_findings(s, uid)
        cards = lift_cards(s)
        assert cards in (LIFT_CARDS, LIFT_CARDS_UNMOVED, LIFT_NOTHING), (address, cards)
        kinds.add(cards != LIFT_NOTHING)
    assert kinds == ({False} if account in ("empty", "macros") else {True})  # neither logs a lift
    assert not findings, "\n".join(findings)


@pytest.mark.parametrize("state", ["weighted, with bests", "no added weight", "no set of 1 to 10 reps",
                                   "one session only", "no bests beyond the first", "nothing logged"])
def test_the_lift_page_in_the_states_the_sweeps_never_reach_keeps_every_rule(client, monkeypatch, state):
    """Each lift page state on the fixed day: the frame rules, the page rules, T1's text rules, T3's step 4 checks and
    the card rule find nothing."""
    from .test_web import lift_page_state  # noqa: PLC0415

    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    sign_in(client)
    lift_page_state(state)
    user = only_user()
    slug = {"no added weight": "pull-up", "no set of 1 to 10 reps": "bench-press", "one session only": "deadlift"}.get(
        state, "back-squat")
    address = f"/progress/{slug}"
    r = client.get(address)
    assert r.status_code == 200
    s = Seen(address, r.text, True, zone_missing=not user.time_zone, today="2026-11-10")
    findings = frame_findings(s) + page_rule_findings(s) + titled_card_findings(s) + built_findings(s, user.id)
    findings += page_findings(address, r.text, entered_text(user.id), user.id)
    findings += step_4_findings(address, r.text, names_of(user.id), entered_notes(user.id))
    assert not findings, "\n".join(findings)
    assert lift_cards(s) == (LIFT_NOTHING if state == "nothing logged" else LIFT_CARDS_UNMOVED
                             if state == "no set of 1 to 10 reps" else LIFT_CARDS)


# ---------------------------------------------------------------- Goals (passes B12, B13 and B14)

# The Set a goal form's four kinds, in the segments' order (contract line 1666).
GOAL_FORM_KINDS = ("bodyweight", "lift", "cardio_best", "measurement")


def goals_renders(client, today: str, nothing_logged: bool) -> list[Seen]:
    """Every Goals render of one state: the page, each kind's form by its segment's address, and the form sent back
    with its errors (the sweep's posts, then, with nothing logged, each kind's refusal of a start that is no
    number, which draws Where you are now with its line)."""
    zone = not only_user().time_zone
    out = []
    for address in ["/goals"] + [f"/goals?kind={kind}" for kind in GOAL_FORM_KINDS]:
        r = client.get(address)
        assert r.status_code == 200, address
        out.append(Seen(address, r.text, True, zone_missing=zone, today=today))
    starts = [{"kind": "bodyweight", "target_value": "75"},
              {"kind": "lift", "exercise": "Back Squat", "target_value": "140"},
              {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": "5", "target_value": "27"},
              {"kind": "measurement", "measurement_kind": "waist", "target_value": "80"}]
    posts = goal_error_posts(today) + ([("/goals", {**data, "start_value": "eighty"}) for data in starts] if nothing_logged
                                       else [])
    for n, (address, data) in enumerate(posts):
        r = post(client, address, **data)
        assert r.status_code == 400, (data, r.status_code)
        assert ('id="goal-start-error"' in r.text) == (nothing_logged and n >= len(posts) - len(starts)), data
        out.append(Seen(address, r.text, True, zone_missing=not only_user().time_zone, calm=True, today=today,
                        posted_to="/goals"))
    return out


@pytest.mark.parametrize("state", ["four weeks", "edge", "nothing logged", "line ended", "no goals"])
def test_goals_in_each_state_keeps_every_rule_a_built_route_keeps(client, monkeypatch, state):
    """/goals is in BUILT (pass B14). Each Goals state on the fixed day, with each kind's form and each form sent back
    with its errors: the frame rules, the page rules, T1's text rules, T3's step 4 checks, the card rule and every rule
    a route in BUILT keeps find nothing."""
    from .test_web_goals import goals_page_state  # noqa: PLC0415

    assert "/goals" in BUILT and "/goals" not in CLAUDE_SKIPS and "/goals" not in TEXT_HELD
    sign_in(client)
    uid = goals_page_state(state, monkeypatch)
    today = services.goal_charts(uid)["today"]
    seen = goals_renders(client, today, nothing_logged=state in ("nothing logged", "no goals"))
    assert ('<details class="goal ' in seen[0].markup) == (state != "no goals")
    assert len(seen) == (14 if state in ("nothing logged", "no goals") else 10)
    findings = []
    for s in seen:
        findings += frame_findings(s) + page_rule_findings(s) + titled_card_findings(s) + built_findings(s, uid)
        findings += page_findings(s.address, s.markup, entered_text(uid), uid, route=s.posted_to or None)
        findings += step_4_findings(s.address, s.markup, names_of(uid), entered_notes(uid),
                                    route=s.posted_to or None)
    assert not findings, "\n".join(findings)


def _faked_goals(state: str) -> list[dict]:
    """The goal_charts goals of each faked Goals state Goals B builds: every kind with its chart, a projection far
    past the target, a projection with no projected date, a reached goal, a behind goal with its line."""
    from .test_web_goals import FOUR, PATH, numbers  # noqa: PLC0415

    return {"every kind with charts": [{**g, "path": PATH} for g in FOUR],
            "far projection": [numbers(1, path=PATH, projected_date="2029-06-01", status="behind",
                                       fit={"today": 84.5, "per_day": 0.05})],
            "projection to the date": [numbers(1, path=PATH, projected_date=None, projection={"projected": 95.0},
                                               status="behind", fit={"today": 84.5, "per_day": 0.125})],
            "reached": [numbers(1, path=PATH, status="reached", needed_per_week=0.0)]}[state]


@pytest.mark.parametrize("state", ["every kind with charts", "far projection", "projection to the date", "reached"])
def test_goals_in_each_faked_state_keeps_every_rule(client, monkeypatch, state):
    """The faked Goals states (pass B13), with the two closed goals: the frame rules, the page rules, T1's text rules
    and T3's step 4 checks find nothing, and so do the card rule and every rule a route in BUILT keeps."""
    from .test_web_goals import CLOSED, charts_result  # noqa: PLC0415

    goals = _faked_goals(state)
    # goal_charts carries the closed goals too: the Goals page's one read (hardening D6)
    monkeypatch.setattr(services, "goal_charts", lambda *a: charts_result(goals, CLOSED))
    sign_in(client)
    uid = only_user().id
    r = client.get("/goals")
    assert r.status_code == 200 and r.text.count('<details class="goal ') == len(goals)
    # Each goal has its way from start to target. One with entries has the drawing of its days too, with its plan.
    drawn = [signed_in.goal(r.text, g["goal_id"]) for g in goals]
    assert all(one["way"] for one in drawn)
    assert [bool(one["path"]) for one in drawn] == [g["latest"] is not None for g in goals]
    assert all(one["path"]["plan"] and len(one["path"]["reads"]) == len(g["path"]["actual"])
               for one, g in zip(drawn, goals) if one["path"])
    assert signed_in.rows(signed_in.panel(r.text, "Your goals"))["Closed goals"] == str(len(CLOSED))
    s = Seen("/goals", r.text, True, zone_missing=not only_user().time_zone, today="2026-11-10")
    findings = frame_findings(s) + page_rule_findings(s)
    findings += page_findings("/goals", r.text, entered_text(uid), uid)
    findings += step_4_findings("/goals", r.text, names_of(uid), entered_notes(uid))
    assert not findings, "\n".join(findings)
    assert titled_card_findings(s) + built_findings(s, uid) == []


@pytest.mark.parametrize("account", sorted(ACCOUNTS))
def test_goals_keeps_the_card_rule_on_every_address_the_sweeps_render(client, account):
    """On each account, every /goals address of get_paths (each kind's form and the marks among them): the card rule
    and every rule a route in BUILT keeps find nothing."""
    sign_in(client)
    ACCOUNTS[account](only_user().id)
    uid, today = only_user().id, today_of(only_user()).isoformat()
    findings = []
    for address in get_paths(uid)["/goals"]:
        r = client.get(address)
        assert r.status_code == 200, address
        s = Seen(address, r.text, True, today=today)
        findings += [f"{address}: {f}" for f in titled_card_findings(s)] + built_findings(s, uid)
    assert findings == []


def test_the_card_rule_learns_the_two_goals_shapes_and_nothing_looser(client, monkeypatch):
    """The real Goals page on the fixed day, with the form that sets a goal by hand, gives no finding. Each wrong shape
    around the two Goals shapes (an open goal as a row of its own with one name, Set a goal as a titled aside) gives its
    own."""
    from .test_web_goals import goals_page_state  # noqa: PLC0415

    sign_in(client)
    uid = goals_page_state("edge", monkeypatch)
    page = client.get("/goals?kind=bodyweight").text
    first = services.goal_charts(uid)["goals"][0]
    goal, label = first["goal_id"], first["label"]

    def found(markup: str, address: str = "/goals") -> list[str]:
        return titled_card_findings(Seen(address, markup, True, today="2026-11-10"))

    assert found(page) == found(client.get("/goals").text) == []

    def broken(old: str, new: str, address: str = "/goals") -> list[str]:
        assert page.count(old) == 1, old
        return found(page.replace(old, new), address)

    aside = '<aside class="panel whole set-goal" id="set-goal" aria-labelledby="set-goal-title">'
    [row] = re.findall(rf'<details class="goal of-\w+" id="goal-{goal}">', page)
    item, name = f"<li>{row}", f"<strong>{label}</strong>"
    [named] = re.findall(re.escape(f"{row}<summary>") + r"<strong>.*?</strong>", page)
    panel = '<section class="panel whole" aria-labelledby="goals-title">'
    ul, board = '<ul class="list" aria-label="Open goals">', '<div class="board">'
    loose = '<details class="goal of-body" id="goal-x"><summary><strong>Loose goal</strong></summary></details>'
    listed, beside = f"{ul}<li>{loose}</li></ul>", '<h2 id="set-goal-title">Set a goal</h2>'
    cases = {
        "the aside on another route": (aside, aside, "/progress", "panel is a <aside>"),
        "an aside without its class": (aside, aside.replace(" set-goal", "", 1), "/goals", "panel is a <aside>"),
        "an aside without its id": (aside, aside.replace(' id="set-goal"', ""), "/goals", "panel is a <aside>"),
        "the aside named by another h2": (aside, aside.replace("set-goal-title", "goals-title"), "/goals", "not by its own h2"),
        "the aside named by nothing": (aside, aside.replace(' aria-labelledby="set-goal-title"', ""), "/goals",
                                       "not by its own h2"),
        "a titled div": (aside, aside.replace("<aside", "<div"), "/goals", "panel is a <div>"),
        "the goals panel as a div": (panel, panel.replace("<section", "<div"), "/goals", "panel is a <div>"),
        "a goal with a second name": (named, f"{named}<strong>More</strong>", "/goals", "holds 2 names"),
        "a goal with no name": (named, named.replace("strong>", "b>"), "/goals", "holds 0 names"),
        "a goal's name outside its row": (named, f"{row}<p>{name}</p><summary>", "/goals", "has its name outside its own row"),
        "a goal's name one level down": (named, f"{row}<summary><span>{name}</span>", "/goals", "outside its own row"),
        "a goal with a heading": (named, f"{named}<h2>More</h2>", "/goals", "holds a heading"),
        "goals outside their list": (ul, '<ul class="list" aria-label="Other goals">', "/goals", "of the list Open goals"),
        "goals in a list of another look": (ul, '<ul aria-label="Open goals">', "/goals", "of the list Open goals"),
        "two goals in one li": (item, f"<li>{loose}{row}", "/goals", "'goal-x' is not alone in its li"),
        "a goal that does not open": (item, '<li><div class="goal" id="goal-y"></div></li>' + item, "/goals",
                                      "'goal-y' is not alone in its li"),
        "a second panel around the goals": (ul, f'<div class="panel">{ul}', "/goals", "sits inside a panel"),
        "a panel inside a goal": (named, f'{named}<div class="panel"><p>x</p></div>', "/goals", "sits inside a panel or a goal"),
        "a goal inside a goal": (named, f"{named}{listed}", "/goals", "'goal-x' sits inside a goal"),
        "goals in no panel": (board, f"{board}{listed}", "/goals", "'goal-x' is not in the panel Your goals"),
        "goals in the panel beside": (beside, f"{beside}{listed}", "/goals", "'goal-x' is not in the panel Your goals"),
        "an h2 outside any panel": (board, f"{board}<h2>Loose</h2>", "/goals", "the h2 'Loose' sits in no panel"),
    }
    missed = {name: broken(old, new, address) for name, (old, new, address, said) in cases.items()
              if not any(said in f for f in broken(old, new, address))}
    assert not missed, missed
    # An open goal dropped into Today and into Progress: a finding on each, though each page alone gives none.
    for address, route in (("/day/2026-11-10", "/day/{date}"), ("/progress", "/progress")):
        other = client.get(address).text
        assert found(other, address) == [] and other.count(board) == 1
        said = found(other.replace(board, f"{board}{listed}<h2>Loose name</h2>"), address)
        assert said == ["the h2 'Loose name' sits in no panel",
                        f"the goal 'goal-x' is on {route}, a page with no open goals"], (address, said)


# ---------------------------------------------------------------- the Progress batch

def _progress_states() -> list[tuple[str, str]]:
    """(helper, state) for every Progress state test_web.py builds: the tiles' and Trends' states, the Cardio card's
    and the Lifts card's (the flat trend and the mixed lift among them)."""
    from .test_web import MIXED, PROGRESS_STATES  # noqa: PLC0415

    cardio = ("no distance beside a distance", "no distance anywhere", "only older than 28 days")
    lift = ("no added weight", "no set of 1 to 10 reps", "one session, no trend", MIXED, "a flat trend", "all three")
    return ([("progress_state", s) for s in PROGRESS_STATES] + [("cardio_state", s) for s in cardio]
            + [("lift_state", s) for s in lift])


@pytest.mark.parametrize("helper, state", _progress_states(), ids=lambda v: v)
def test_progress_in_its_trends_cardio_and_lifts_states_keeps_every_built_rule(client, monkeypatch, helper, state):
    """T1 (rev_b9): built_findings, which the sweeps run on three accounts only, on every state the Trends, Cardio
    and Lifts tests build, at the fixed day. With the frame rules, the page rules, T1's text rules (the true zeros
    among them), T3's step 4 checks and the card rule: nothing."""
    from . import test_web  # noqa: PLC0415

    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    sign_in(client)
    getattr(test_web, helper)(state)
    user = only_user()
    r = client.get("/progress")
    assert r.status_code == 200
    s = Seen("/progress", r.text, True, zone_missing=not user.time_zone, today="2026-11-10")
    findings = built_findings(s, user.id) + titled_card_findings(s) + frame_findings(s) + page_rule_findings(s)
    findings += page_findings("/progress", r.text, entered_text(user.id), user.id)
    findings += step_4_findings("/progress", r.text, names_of(user.id), entered_notes(user.id))
    assert not findings, "\n".join(findings)


def test_the_day_checks_hold_each_days_year_and_the_weekday_letters(client, monkeypatch):
    """Two clauses of the day checks no sweep proves. On Sat 2 Jan 2027 the week and the 28 days start in December 2026,
    so their first blocks name their year: the real pages pass, and the same words with the year dropped fail. A wrong
    letter in the weekday row fails."""
    from datetime import datetime, timezone  # noqa: PLC0415

    monkeypatch.setattr(db, "utcnow", lambda: datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc))
    address, page = today_page(client)
    month = client.get("/progress").text
    grid = services.get_days(only_user().id)
    today = grid["today"]
    assert today == "2027-01-02" and address == f"/day/{today}" and grid["days"][-7]["date"].startswith("2026-12")
    for where, markup, check, head in ((address, page, week_findings, grid["days"][-7]),
                                       ("/progress", month, month_findings, grid["days"][0])):
        assert check(Seen(where, markup, True, today=today), grid) == []
        words = day_words(head, today)
        assert " 2026: " in words, words
        shown = f'<span class="sr">{words}</span>'
        assert markup.count(shown) == 1
        no_year = markup.replace(shown, shown.replace(" 2026:", ":"))
        assert any(f"{head['date']}: the hidden words say" in f for f in check(Seen(where, no_year, True, today=today), grid))
    letters = [formatting.weekday_letter(d["date"]) for d in grid["days"][:7]]
    row = re.search(r'<div class="month"><p aria-hidden="true">.*?</p>', month, re.S).group(0)
    wrong = "W" if letters[0] != "W" else "T"
    bad_row = row.replace(f"<span>{letters[0]}</span>", f"<span>{wrong}</span>", 1)
    assert bad_row != row
    assert any("the weekday row" in f for f in
               month_findings(Seen("/progress", month.replace(row, bad_row), True, today=today), grid))


# ---------------------------------------------------------------- Foods and a saved food's edit page (pass B15)

def _own_foods(user_id: int) -> None:
    """The person's own foods: one with grams and logged, one without, one at 0 kcal never
    logged."""
    roti = services.save_food(user_id, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120,
                                        "grams_per_serving": 40}, "web")
    services.save_food(user_id, {"name": "Dal", "serving_label": "1 bowl", "kcal_per_serving": 180.5}, "web")
    services.save_food(user_id, {"name": "Black coffee", "serving_label": "1 cup", "kcal_per_serving": 0}, "web")
    assert "error" not in services.log_food(user_id, {"entries": [{"saved_food_id": roti["id"], "servings": 2}]},
                                            "claude")


FOOD_STATES = {"no saved foods": ACCOUNTS["empty"], "four weeks": ACCOUNTS["four weeks"], "edge": ACCOUNTS["edge"],
               "own, with and without grams": _own_foods}
FOOD_CARDS = [("section", ["card", "saved-foods"]), ("div", ["card", "save-food"])]
NO_FOOD_CARDS = [("div", ["card", "saved-foods", "is-empty"]), ("div", ["card", "save-food"])]


def food_cards(s: Seen) -> list[tuple[str, list[str]]]:
    [main] = s.dom.find_all("main")
    return [(card.tag, card.classes) for card in main.elements() if card.is_(cls="card")]


def foods_renders(client, monkeypatch, uid: int, today: str) -> list[Seen]:
    """Every Foods and edit page render of one state: each address get_paths gives the two routes (each strip and
    mark, each food's edit page), each form sent back with its errors (the sweep's posts, then a refusal tied to no
    field of each form, as save_food really gives it), then a real save, the same save again, a delete and its Undo,
    each followed to the page it lands on."""
    zone = not only_user().time_zone
    paths = get_paths(uid)
    out = []
    for address in paths["/foods"] + paths["/foods/{food_id}/edit"]:
        r = client.get(address)
        assert r.status_code == 200, address
        out.append(Seen(address, r.text, True, zone_missing=zone, today=today))
    posts = error_posts(today, uid)
    sent = [(route, address, data) for route in ("/foods", "/foods/{food_id}/edit") for address, data in
            posts.get(route, [])]
    foods = _ids(SavedFood, uid)
    with monkeypatch.context() as m:  # a field the forms never send: save_food's refusal has no field of the form's
        real_form = web.food_form
        m.setattr(web, "food_form", lambda form: {**real_form(form), "colour": "red"})
        for route, address, data in [("/foods", "/foods", {"name": "Upma", "serving_label": "1 bowl",
                                                           "kcal_per_serving": "250"})] + \
                [("/foods/{food_id}/edit", f"/foods/{i}/edit", {"serving_label": "2 cups", "kcal_per_serving": "99"})
                 for i in foods[:1]]:
            r = post(client, address, **as_drawn(address), **data)
            assert r.status_code == 400 and '<div class="error"><p>' + web.FOOD_ERROR_GENERAL in r.text, address
            out.append(Seen(address, r.text, True, zone_missing=zone, calm=True, today=today, posted_to=route))
    for route, address, data in sent:
        r = post(client, address, **data)
        assert r.status_code == 400, (address, data)
        out.append(Seen(address, r.text, True, zone_missing=zone, calm=True, today=today, posted_to=route))
    upma = {"name": "Upma", "serving_label": "1 bowl", "kcal_per_serving": "250"}
    landed = [follow(client, post(client, "/foods", **upma)), follow(client, post(client, "/foods", **upma))]
    made = max(_ids(SavedFood, uid))
    for address in (f"/foods/{made}/delete", f"/foods/{made}/restore"):
        landed.append(follow(client, post(client, address, **as_drawn(address))))
    assert [address for address, _ in landed] == ["/foods?saved=saved_food", "/foods?saved=unchanged",
                                                  f"/foods?deleted=saved_food:{made}:2", "/foods?restored=saved_food"]
    out += [Seen(address, markup, True, zone_missing=zone, today=today) for address, markup in landed]
    return out


@pytest.mark.parametrize("state", sorted(FOOD_STATES))
def test_foods_and_the_edit_page_in_each_state_keep_every_rule_a_built_route_keeps(client, monkeypatch, state):
    """/foods and /foods/{food_id}/edit are in BUILT (pass B15). In each state, every render: the frame rules, the
    page rules, T1's text rules, T3's step 4 checks, the card rule and every rule a route in BUILT keeps find
    nothing. Foods' cards are Saved foods then Save a food, Saved foods the dashed one with no food."""
    assert {"/foods", "/foods/{food_id}/edit"} <= BUILT and not {"/foods", "/foods/{food_id}/edit"} & set(CLAUDE_SKIPS)
    sign_in(client)
    uid = only_user().id
    FOOD_STATES[state](uid)
    had_foods = bool(_ids(SavedFood, uid))
    today = today_of(only_user()).isoformat()
    seen = foods_renders(client, monkeypatch, uid, today)
    entered, names, notes = entered_text(uid), names_of(uid), entered_notes(uid)
    findings = []
    for s in seen:
        findings += frame_findings(s) + page_rule_findings(s) + titled_card_findings(s) + built_findings(s, uid)
        findings += page_findings(s.address, s.markup, entered, uid, route=s.posted_to or None)
        findings += step_4_findings(s.address, s.markup, names, notes, route=s.posted_to or None)
    assert not findings, "\n".join(findings)
    first = seen[0]
    assert first.address == "/foods" and food_cards(first) == (FOOD_CARDS if had_foods else NO_FOOD_CARDS)
    edits = [s for s in seen if s.route == "/foods/{food_id}/edit"]
    assert all(food_cards(s) == [("div", ["card"])] for s in edits) and (bool(edits) == had_foods)
    assert len(seen) == (15 + len(_ids(SavedFood, uid)) if had_foods else 12)


def test_the_save_a_food_fold_out_keeps_its_rule_on_the_real_page(client):
    """Open with no saved foods; closed once there is one, on every address; open after its error. Forced open with
    a food and no error, or closed over its error, the rule finds it."""
    sign_in(client)
    uid = only_user().id
    opening, closed_tag = '<details class="add" id="save-food" open>', '<details class="add" id="save-food">'
    empty = client.get("/foods").text
    assert opening in empty and foldout_findings(Seen("/foods", empty, True)) == []
    services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "web")
    for address in ("/foods", "/foods?saved=saved_food", "/foods?add=food", "/foods?add=save-food"):
        page = client.get(address).text
        assert closed_tag in page and foldout_findings(Seen(address, page, True)) == [], address
    page = client.get("/foods").text
    assert foldout_findings(Seen("/foods", page.replace(closed_tag, opening), True))
    refused = post(client, "/foods", name="Idli", serving_label="1 idli", kcal_per_serving="lots")
    assert refused.status_code == 400 and opening in refused.text
    assert foldout_findings(Seen("/foods", refused.text, True, posted_to="/foods")) == []
    assert foldout_findings(Seen("/foods", refused.text.replace(opening, closed_tag), True, posted_to="/foods"))


# ---------------------------------------------------------------- Settings and Delete my account (pass B16)

SETTINGS_STATES = {"no zone, nothing logged": ACCOUNTS["empty"], "four weeks": ACCOUNTS["four weeks"],
                   "edge": ACCOUNTS["edge"]}
SETTINGS_PANELS = [f"{name}-title" for name in ("assistant", "record", "data", "units", "choices", "account")]


AMOUNTS_ON = {"/settings/targets": "/goals"}  # signed-in-look.md: the daily and weekly amounts are on Goals


def settings_card_shapes(s: Seen) -> list[tuple]:
    [main] = s.dom.find_all("main")
    return [(card.tag, card.classes, card.attrs.get("id"), card.attrs.get("aria-labelledby"))
            for card in main.elements() if card.is_(cls="card")]


def settings_renders(client, monkeypatch, uid: int, today: str) -> list[Seen]:
    """Every Settings and Delete my account render of one state: each address get_paths gives the two routes (each
    saved line and the unchanged mark), every refusal row tests/test_web_account.py drives (each zone, each target,
    each switch value), each card's general line from a real refusal with a code the card has no line for, then a
    save and a post that changes nothing through each of the three forms, each followed to the page it lands on."""
    from .test_web_account import SWITCH_ROWS, TARGET_ROWS, ZONE_ROWS

    zone = lambda: not only_user().time_zone  # noqa: E731
    paths = get_paths(uid)
    out = []
    for address in paths["/settings"] + paths["/settings/delete"]:
        r = client.get(address)
        assert r.status_code == 200, address
        out.append(Seen(address, r.text, True, zone_missing=zone(), today=today))
    posts = [("/settings", data) for _, data, _ in ZONE_ROWS] + \
        [("/settings/targets", data) for _, data, _ in TARGET_ROWS] + \
        [("/settings/claude-can", data) for _, data in SWITCH_ROWS]
    for address, data in posts:
        r = post(client, address, **data)
        assert r.status_code == 400, (address, data, r.status_code)
        out.append(Seen(address, r.text, True, zone_missing=zone(), calm=True, today=today, posted_to=AMOUNTS_ON.get(address, "/settings")))
    general = []
    with monkeypatch.context() as m:  # update_settings refuses claude_can sent with the zone: not_allowed
        real = services.update_settings
        m.setattr(services, "update_settings", lambda u, data, by: real(u, {**data, "claude_can": "read"}, by))
        general.append(("/settings", post(client, "/settings", time_zone="Asia/Kolkata"), web.ZONE_ERROR_GENERAL))
    with monkeypatch.context() as m:  # a field the form never sends: update_settings refuses it, tied to no field
        real_form = web.targets_from_form
        m.setattr(web, "targets_from_form", lambda form, user: {**real_form(form, user), "colour": "red"})
        general.append(("/settings/targets", post(client, "/settings/targets", target_sessions_per_week="5"),
                        web.TARGETS_ERROR_GENERAL))
    with monkeypatch.context() as m:  # set_claude_can for an account that is not there: no_account
        refused = services.set_claude_can(uid + 10**6, "log")
        m.setattr(services, "set_claude_can", lambda u, value: refused)
        general.append(("/settings/claude-can", post(client, "/settings/claude-can", claude_can="log"),  # switch 1
                        web.SWITCH_ERROR_GENERAL))
    for address, r, line in general:
        assert r.status_code == 400 and line in r.text, address
        out.append(Seen(address, r.text, True, zone_missing=zone(), calm=True, today=today, posted_to=AMOUNTS_ON.get(address, "/settings")))
    other = "Europe/London" if only_user().time_zone != "Europe/London" else "Asia/Kolkata"
    switch = "log" if only_user().claude_can != "log" else "log_delete"  # switch decision 1: was read
    landed = [follow(client, post(client, "/settings", time_zone=other)),
              follow(client, post(client, "/settings", time_zone=other)),
              follow(client, post(client, "/settings/targets", target_sessions_per_week="6")),
              follow(client, post(client, "/settings/targets", target_sessions_per_week="6")),
              follow(client, post(client, "/settings/claude-can", claude_can=switch)),
              follow(client, post(client, "/settings/claude-can", claude_can=switch))]
    assert [address for address, _ in landed] == ["/settings?saved=time_zone", "/settings?saved=unchanged",
                                                  "/goals?saved=targets", "/goals?saved=unchanged",
                                                  "/settings?saved=claude_can", "/settings?saved=unchanged"]
    out += [Seen(address, markup, True, zone_missing=zone(), today=today_of(only_user()).isoformat())
            for address, markup in landed]
    return out


@pytest.mark.parametrize("state", sorted(SETTINGS_STATES))
def test_settings_and_delete_my_account_in_each_state_keep_every_rule_a_built_route_keeps(client, monkeypatch, state):
    """/settings and /settings/delete are in BUILT (pass B16). In each state, every render, every refusal's among them:
    the frame rules, the page rules, T1's text rules, T3's step 4 checks, the card rule and every rule a route in BUILT
    keeps find nothing. Settings' cards are its six titled sections in order, Delete my account's its one bare card."""
    assert {"/settings", "/settings/delete"} <= BUILT and not {"/settings", "/settings/delete"} & set(CLAUDE_SKIPS)
    sign_in(client)
    uid = only_user().id
    SETTINGS_STATES[state](uid)
    today = today_of(only_user()).isoformat()
    before = entered_text(uid)  # the zone the renders show before the last ones change it
    seen = settings_renders(client, monkeypatch, uid, today)
    entered, names, notes = before + entered_text(uid), names_of(uid), entered_notes(uid)
    findings = []
    for s in seen:
        findings += frame_findings(s) + page_rule_findings(s) + titled_card_findings(s) + built_findings(s, uid)
        findings += page_findings(s.address, s.markup, entered, uid, route=s.posted_to or None)
        findings += step_4_findings(s.address, s.markup, names, notes, route=s.posted_to or None)
        if s.route == "/settings":
            panels = [p.attrs.get("aria-labelledby") for p in s.dom.find_all("section", "panel")]
            if panels != SETTINGS_PANELS:
                findings.append(f"{s.address}: the panels are {panels}")
            if " required" in s.markup or "autofocus" in s.markup:
                findings.append(f"{s.address}: a required or autofocus attribute")
        elif s.route == "/settings/delete" and settings_card_shapes(s) != [("div", ["card"], None, None)]:
            findings.append(f"{s.address}: the cards are {settings_card_shapes(s)}")
    assert not findings, "\n".join(findings)
    errors = [s for s in seen if s.posted_to]
    assert len(errors) == 32 and all(s.dom.find_all(cls="error") for s in errors)  # two "2,000" target rows
    assert len(seen) == 44


# Every |safe in a template, by template and the count it holds: none. A new one needs a ruling and a line here.
SAFE_ALLOWED: dict[str, int] = {}


def test_no_template_marks_text_safe_outside_its_allowlist():
    """rev_b10 R8: autoescape is on, and no template turns it off for a value with |safe (or a Markup call), but for
    the ones SAFE_ALLOWED names. Every template, not one page's. Charts reach the page as Markup from charts.py."""
    found = {}
    for path in sorted((Path(web.__file__).parent / "templates").glob("*.html")):
        text = path.read_text(encoding="utf-8")
        hits = len(re.findall(r"\|\s*safe\b", text)) + len(re.findall(r"\bMarkup\s*\(", text))
        hits += len(re.findall(r"{%-?\s*autoescape\s+false", text))
        if hits:
            found[path.name] = hits
    assert found == SAFE_ALLOWED
    assert len(list((Path(web.__file__).parent / "templates").glob("*.html"))) >= 14


# ---------------------------------------------------------------- the landing (passes B17 and B18)

class _Closing(HTMLParser):
    """Every element opened is closed, in order: a void element is never closed or self-closed."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.open: list[str] = []
        self.found: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in tr.VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag not in tr.VOID:
            self.found.append(f"<{tag} /> is not a void element")

    def handle_endtag(self, tag):
        if tag in tr.VOID or not self.open or self.open[-1] != tag:
            self.found.append(f"</{tag}> closes {self.open[-1] if self.open else 'nothing'}")
        else:
            self.open.pop()


def unclosed_findings(markup: str) -> list[str]:
    parser = _Closing()
    parser.feed(markup)
    parser.close()
    return parser.found + [f"<{tag}> is never closed" for tag in parser.open]


LANDING_STATES = {"signed out": ("signed out", {}), "signed in": ("signed in", {}),
                  "no web sign-in": ("no web sign-in", {}),
                  "no server address": ("signed out", {"authkit_domain": None, "mcp_resource_url": None}),
                  "closed to new accounts": ("signed out", {"signups_per_day": 0}),
                  "a cap set": ("signed out", {"signups_per_day": 1000})}  # no cap by default draws no cap line
@pytest.mark.parametrize("state", sorted(LANDING_STATES))
def test_the_landing_keeps_every_rule_a_built_route_keeps(web_client, state):
    """/ is in BUILT (pass B18). In each state the sweeps never reach, the whole page: the frame rules, the page rules,
    the card rule, every element in main closed, T1's text rules and T3's step 4 checks, its structure checks among
    them. One h1, no form in main, no required and no autofocus, and no card."""
    how, overrides = LANDING_STATES[state]
    page = landing_in(web_client, how, **overrides)
    signed_in = how == "signed in"
    s = Seen("/", page, signed_in, web_ready=how != "no web sign-in" and "mcp_resource_url" not in overrides,
             zone_missing=signed_in and not only_user().time_zone)
    assert "/" in BUILT and "/" not in CLAUDE_SKIPS
    main = page[page.index("<main"):page.index("</main>") + len("</main>")]
    # Without the site's address the landing leaves og:url out, which the head rule's LANDING_HEAD never meets in a
    # sweep: test_web.py's test_without_the_site_address_the_landing_leaves_og_url_out holds that head.
    frame = [rule for rule in FRAME_RULES if rule is not head_findings or "mcp_resource_url" not in overrides]
    findings = [f for rule in frame for f in rule(s)] + page_rule_findings(s) + titled_card_findings(s)
    findings += unclosed_findings(main)
    lines = [code.text() for code in s.dom.find_all("code")]  # the lines to copy are code, not words
    findings += page_findings("/", page, lines, None) + step_4_findings("/", page, None, [])
    assert not findings, "\n".join(findings)
    [node] = s.dom.find_all("main")
    assert len(s.dom.find_all("h1")) == 1 and not node.find_all("form")
    assert " required" not in main and "autofocus" not in main
    assert not s.dom.find_all(cls="card")


def test_the_closing_check_finds_what_it_names():
    assert unclosed_findings("<main><div><p>x</p></div></main>") == []
    assert unclosed_findings("<main><div><p>x</div></main>")
    assert unclosed_findings("<main><div><p>x</p></main>")
    assert unclosed_findings("<main><img src='/x'></img></main>")
    assert unclosed_findings("<main><span/></main>")
    assert unclosed_findings('<main><img src="/x"><br></main>') == []


# The picture of What it looks like: one SVG file, served from /static, built once by a script: the body weight goal's
# Goals card on the fixed day.
PICTURE = STATIC / "landing-goals.svg"


def picture_root() -> ET.Element:
    return ET.fromstring(PICTURE.read_text(encoding="utf-8"))


def _texts(node: ET.Element) -> list[str]:
    return ["".join(t.itertext()) for t in node.iter(f"{{{SVG_NS}}}text")]


def test_the_landing_picture_is_served_as_an_image_the_page_draws_at_its_own_size(client):
    picture = web.LANDING_PICTURE
    assert picture["src"] == "/static/" + PICTURE.name
    r = client.get(picture["src"])
    assert r.status_code == 200 and r.headers["content-type"].split(";")[0] == "image/svg+xml"
    assert r.content == PICTURE.read_bytes()
    root = picture_root()
    width, height = root.get("width"), root.get("height")
    assert root.get("viewBox") == f"0 0 {width} {height}"
    assert (str(picture["width"]), str(picture["height"])) == (width, height)
    assert 0 < len(picture["alt"]) <= 100 and not re.search(r"\d", picture["alt"])
    assert svg_clean(PICTURE.read_text(encoding="utf-8")) == []  # no script and nothing from outside


def test_the_landing_picture_is_the_body_weight_goals_card_on_the_fixed_day(client, make_user, monkeypatch):
    """The card's words, read from the file in order: the label, the status tag, the date, then the rows, each label
    with its own value as the Goals page prints it: the now figure and Plan line today from goal_charts, the figures
    the reply's plan_line says, then Soonest it is reached, the first day of its range. The only date under the chart is the goal's own."""
    listed, read = fixed_day_goals(make_user, monkeypatch)
    goal, page_goal, today = listed["goals"][0], read["goals"][0], listed["today"]
    assert goal["kind"] == page_goal["kind"] == "bodyweight"
    by = formatting.day(goal["target_date"], today)
    q, widened, now = web.goal_quantity(page_goal), web.now_widened(page_goal), web.now_words(page_goal)
    rows = [now[0].upper() + now[1:], web.show_filter(page_goal["latest"], q, widened),
            "Plan line today", web.show_filter(page_goal["should_be_today"], q, widened),
            "Soonest it is reached", formatting.day(goal["projected_range"]["from"], today)]
    root = picture_root()
    [chart] = root.findall(f"{{{SVG_NS}}}svg")
    shown, charted = _texts(root), _texts(chart)
    assert shown[:3] == [_no_break_units(goal["label"]), web.STATUS_TAGS[goal["status"]], f"by {by}"]
    assert shown[3 + len(charted):] == rows
    assert f"{rows[1]} now against {rows[3]} on the plan line today:".replace(tr.NBSP, " ") in goal["plan_line"]
    assert [t for t in charted if re.fullmatch(r"\w{3} \d{1,2} \w{3}(?: \d{4})?", t)] == [by]


# ---------------------------------------------------------------- the food pages at 320 and 375 px (macros P4)
# Contract macros-and-asking.md, P4's exit check, with no browser: the worst-case sample (test_pages_text's macros
# account) rendered, and the stylesheet read as tests/test_css.py reads it. A word too long for the narrowest card
# must sit in an element a rule lets break (overflow-wrap: anywhere); a figure a rule keeps on one line must fit.
# CHAR_EM bounds a digit's and a lower case letter's width, in em. Plex Sans as measured 2026-12-02: digits 0.6, lower
# case at most 0.58, capitals up to 0.71.
PHONE_WIDTHS = (320, 375)
CHAR_EM = 0.62


def _compound(part: str) -> tuple[str, set[str]]:
    """A simple selector's tag and classes: "td.lead" is ("td", {"lead"}); pseudo-classes and attributes are left
    out, so the match is looser than a browser's, never stricter."""
    part = re.split(r"[:\[]", part, maxsplit=1)[0]
    tag, *classes = part.split(".")
    return tag, set(classes)


def _matches(node: Node, selector: str) -> bool:
    """Whether the element matches a descendant selector ("table.rows td.lead"), each part read by _compound."""
    parts = [_compound(p) for p in selector.replace(">", " ").split()]
    if not parts:
        return False

    def fits(n, part):
        tag, classes = part
        return (not tag or tag == "*" or n.tag == tag) and classes <= set(n.classes)
    if not fits(node, parts[-1]):
        return False
    rest = parts[:-1]
    for up in node.ancestors():
        if rest and fits(up, rest[-1]):
            rest.pop()
    return not rest


def _set_on(css, node: Node, prop: str, value: str, contexts) -> bool:
    """Whether a rule in one of these contexts sets prop to value on the element itself."""
    return any(r.get(prop) == value and any(_matches(node, s) for s in r.selectors)
               for r in css.rules if r.context in contexts)


def _at(css, width: int) -> list[tuple[str, ...]]:
    """The at-rules around the sheet's rules that hold at this width: none, or widths alone, each true of it."""
    def holds(rule: str) -> bool:
        found = re.fullmatch(r"@media \((max|min)-width: ([\d.]+)px\)", rule)
        return bool(found) and (width <= float(found[2]) if found[1] == "max" else width >= float(found[2]))
    return [c for c in dict.fromkeys(r.context for r in css.rules) if all(map(holds, c))]


def _px(size: str, parent: float, width: int) -> float:
    """A font size in px: its own unit's, or the smaller of the 2 a min() names."""
    if size.startswith("min("):
        return min(_px(one.strip(), parent, width) for one in size[4:-1].split(","))
    unit = {"rem": 16.0, "em": parent, "px": 1.0, "vw": width / 100}
    number, name = re.fullmatch(r"([\d.]+)(rem|em|px|vw)", size).groups()
    return float(number) * unit[name]


def _font_px(css, node: Node | None, contexts, width: int) -> float:
    """The element's font size: the last a matching rule sets, by font-size or inside font, else its parent's, else 16."""
    if node is None:
        return 16.0
    parent = _font_px(css, node.parent, contexts, width)
    sizes = []
    for r in css.rules:
        if r.context in contexts and any(_matches(node, s) for s in r.selectors):
            sizes += [value for prop, value, _ in r.decls if prop == "font-size" and value != "inherit"]
            sizes += [m[1] for prop, value, _ in r.decls
                      if prop == "font" and (m := re.search(r"([\d.]+(?:rem|em|px))(?:/| )", value))]
    return _px(sizes[-1], parent, width) if sizes else parent


def _wraps(css, node: Node, contexts) -> bool:
    """Whether a word too long for its line breaks. overflow-wrap: anywhere, on the element or around it, always does.
    break-word does where no box around it keeps the word's own width: min-width is 0 on each one, by a rule, and none of
    them is a table, whose columns take the width of their longest word."""
    around = [node, *(n for n in node.ancestors() if n.tag)]
    if any(_set_on(css, n, "overflow-wrap", "anywhere", contexts) for n in around):
        return True
    keeps = any(_set_on(css, n, "min-width", kept, contexts) for n in around for kept in ("min-content", "max-content", "auto"))
    return any(_set_on(css, n, "overflow-wrap", "break-word", contexts) for n in around) and not keeps \
        and not node.inside("table") and all(_set_on(css, n, "min-width", "0", contexts) for n in around)


def _clipped(css, node: Node, contexts) -> bool:
    """Whether the words are for a screen reader alone: out of the flow in a box of 1 px that cuts them off, by a rule."""
    return any(all(_set_on(css, n, prop, value, contexts) for prop, value in
                   (("position", "absolute"), ("width", "1px"), ("overflow", "hidden"))) for n in (node, *node.ancestors()))


def _inside_px(css) -> float:
    """What a sheet leaves at both sides of a card's or a panel's inside, off the width of a phone."""
    root = {p: v for r in css.find(":root") for p, v, _ in r.decls}
    side = root["--gutter"] if "--gutter" in root else css.value(".board", "padding").split()[1]
    return 2 * float(side.removesuffix("px")) + 2 * float(root["--pad"].removesuffix("px"))


def test_the_food_pages_fit_320_and_375_px_with_the_worst_case_sample(client):
    """Each page is measured with the style sheet it loads: a day, Settings and Goals with the 4 pages' own, Foods and the
    edit pages with the older one."""
    from .test_css import CSS_PATH, Sheet  # noqa: PLC0415
    from .test_pages_text import LONGEST, macros_account  # noqa: PLC0415

    sign_in(client)
    uid = only_user().id
    macros_account(uid)
    today = today_of(only_user()).isoformat()
    older, board = (Sheet(path.read_text(encoding="utf-8")) for path in (CSS_PATH, STATIC / "site" / "signed-in.css"))
    entry = services.get_log(uid, today, 1)["days"][0]["food"]["meals"]["lunch"][0]
    plain = next(f for f in services.list_saved_foods(uid)["foods"] if f["name"] == LONGEST["name"])
    day = f"/day/{today}?add=food"
    pages = {address: client.get(address) for address in
             (day, "/foods", f"/entries/food_entry/{entry['id']}/edit", f"/foods/{plain['id']}/edit", "/settings", "/goals")}
    assert all(r.status_code == 200 for r in pages.values()), {a: r.status_code for a, r in pages.items()}
    # The sample reaches every limit it was built to: the longest portion and description on the day, the meal's 30
    # foods on Foods, each macro at its cap.
    assert LONGEST["portion"] in pages[day].text and LONGEST["description"] in pages[day].text
    assert pages["/foods"].text.count('<li>' + LONGEST["description"][:-2]) == web.rules.MEAL_ITEMS[1]
    looks = {address: site_frame.board(Seen(address, r.text, True, today=today)) for address, r in pages.items()}
    assert [address for address, new in looks.items() if new] == [day, "/settings", "/goals"]
    checked, long_on_the_day = 0, 0
    for width in PHONE_WIDTHS:
        for address, r in pages.items():
            css = board if looks[address] else older
            phone, card = _at(css, width), width - _inside_px(css)  # a card's inside at this width
            [scope] = parse(r.text).find_all("main")
            for node in scope.iter():
                if node.tag in ("script", "style", "option", "select", "head", "title", "desc"):
                    continue
                own = "".join(c for c in node.children if isinstance(c, str))
                if not own.strip() or _clipped(css, node, phone):
                    continue
                size = _font_px(css, node, phone, width)
                for word in own.split():
                    if len(word) * size * CHAR_EM <= card:
                        continue
                    checked += 1
                    long_on_the_day += address == day
                    assert _wraps(css, node, phone), (width, address, node.tag, node.classes, word[:20])
                # A figure kept on one line: the day's totals, an entry's tag, a stacked table's number.
                if any(_set_on(css, n, "white-space", "nowrap", phone) for n in (node, *node.ancestors())):
                    room = (card - 16) / 2 if node.inside("table", "rows") else card
                    text = tr.squash(node.text())
                    checked += 1
                    assert len(text) * size * CHAR_EM <= room, (width, address, node.tag, node.classes, text)
    assert long_on_the_day >= 2 * len(PHONE_WIDTHS)  # the longest name and the longest portion, at each width
    assert checked > 50  # the walk read the long words and the kept lines, not nothing
