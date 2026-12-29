"""The public pages: Home, Set up, First day and Questions, and the frame they share with sign-in, the choices, the policies
and every message (app/site.py, app/site_apps.py, templates/site, static/site).

Held here: the frame's rules in every state (site_frame.py); every file a page asks for is there and is the site's own; every
link on a page answers and every place inside a page exists; each page says this server's own address; the words Home's
script plays are the words the page holds; the rule to paste is the app's own; and what is counted is counted."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path

import pytest

from app import agent_text, site, site_apps, web
from app.services import account

from . import site_frame, text_rules as tr
from .conftest import started
from .test_pages_text import ERROR_PAGES, Node, page_findings, parse, render_error_page
from .test_web import CSP, NO_WEB, PRIVACY_LINE, SITE, client, only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

STATIC = Path(web.HERE) / "static"
FOLDER = STATIC / "site"
TEMPLATES = Path(web.HERE) / "templates"
ADDRESS = f"{SITE}/mcp"
ELSEWHERE = "https://log.example.net"
PAGES = ("/", "/setup", "/hi", "/faq", "/why", "/what-it-can-do", "/food-photos")
FILLED = {"operator_name": "Asha Example", "operator_city": "Testpur", "operator_state": "Teststate",
          "contact_email": "help@spotter.example.app"}
OTHERS = ("/sign-in", "/privacy", "/health-data", "/terms")
NO_ADDRESS = {"authkit_domain": None, "mcp_resource_url": None}
STATES = {"signed out": {}, "signed in": {}, "no time zone yet": {}, "no web sign-in": NO_WEB, "no address": NO_ADDRESS,
          "capped": {"signups_per_day": 7}, "closed": {"signups_per_day": 0}}
FRAME = (site_frame.head_findings, site_frame.script_findings, site_frame.nav_findings, site_frame.section_findings)


@dataclass
class Page:
    """A page as the frame's checks read it."""
    address: str
    markup: str
    signed_in: bool = False
    web_ready: bool = True
    zone_missing: bool = False
    message: bool = False
    dom: Node = field(init=False)

    def __post_init__(self):
        self.dom = parse(self.markup)

    def expected(self) -> tuple[None, set[str]]:
        return None, set()  # no tab is the current one on a page anyone may read


def in_state(web_client, state: str, path: str) -> Page:
    made = web_client(**{**FILLED, **STATES[state]})
    signed_in = state in ("signed in", "no time zone yet")
    if signed_in:
        sign_in(made, zone="UTC" if state == "signed in" else None)
    r = made.get(path)
    assert r.status_code == 200, (state, path)
    return Page(path, r.text, signed_in, web_ready=state not in ("no web sign-in", "no address"),
                zone_missing=state == "no time zone yet")


def words(markup: str) -> str:
    return tr.squash(html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", markup, flags=re.S))))


# ---------------------------------------------------------------- the frame, in every state

@pytest.mark.parametrize("state", sorted(STATES))
@pytest.mark.parametrize("path", PAGES)
def test_each_page_keeps_the_frame_in_each_state(web_client, path, state):
    page = in_state(web_client, state, path)
    assert site_frame.drawn(page) and "/static/style.css" not in page.markup
    assert [f for rule in FRAME for f in rule(page)] == []
    assert len(page.dom.find_all("h1")) == 1
    assert ('id="auto-time-zone"' in page.markup) == page.zone_missing
    assert ('data-time-zone="missing"' in page.markup) == page.zone_missing


@pytest.mark.parametrize("path", OTHERS)
def test_sign_in_and_the_policies_keep_the_frame(web_client, path):
    page = Page(path, web_client(**FILLED).get(path).text)
    assert site_frame.drawn(page) and [f for rule in FRAME for f in rule(page)] == []


@pytest.mark.parametrize("case", sorted(ERROR_PAGES))
def test_every_message_keeps_the_frame(case, web_client, seam, monkeypatch):
    shown = render_error_page(case, web_client, seam, monkeypatch)
    page = Page(shown.address, shown.response.text, shown.signed_in, web_ready=shown.web_ready, message=True)
    assert site_frame.drawn(page) and [f for rule in FRAME for f in rule(page)] == []


def test_the_signed_in_pages_keep_their_own_frame(client):
    sign_in(client)
    for path in ("/settings", "/progress", "/goals"):
        page = client.get(path).text
        assert "/static/site/signed-in.css" in page and "/static/site/base.css" not in page and "/static/style.css" not in page, path


@pytest.mark.parametrize("old, new", [
    ('<meta name="referrer" content="no-referrer">', ""), ('content="dark"', 'content="light dark"'),
    ("base.css?v=", "base.css?w="), ('<link rel="canonical"', '<link rel="canonical" href="https://a.example/x"><link rel="canonical"'),
    ("/static/site/img/share.jpg", "/static/site/img/other.jpg"), ("</head>", '<script src="https://a.example/x.js"></script></head>'),
    ("</head>", "<script>alert(1)</script></head>"), ('<a class="brand" href="/">', '<a class="brand" href="/hi">'),
    ('<h2 id="before">', '<h2 id="title">'),
])
def test_the_frames_checks_find_each_break(client, old, new):
    good = client.get("/faq").text
    assert good.count(old) >= 1, old
    assert [f for rule in FRAME for f in rule(Page("/faq", good.replace(old, new, 1)))]


# ---------------------------------------------------------------- every file is the site's own, and there

def asked_for(page: Page) -> set[str]:
    """Every address the page loads by itself."""
    out = set()
    for n in page.dom.iter():
        if n.tag in ("img", "script", "source") or (n.tag == "link" and n.attrs.get("rel") != "canonical"):
            out |= {n.attrs[name] for name in ("src", "href", "srcset") if name in n.attrs}
    return out


@pytest.mark.parametrize("path", PAGES + OTHERS)
def test_every_file_a_page_asks_for_is_this_sites_own_and_is_there(web_client, path):
    made = web_client(**FILLED)
    r = made.get(path)
    assert r.headers["content-security-policy"] == CSP
    page = Page(path, r.text)
    assert not re.search(r"<style\b|\sstyle=|\son[a-z]+=|[\"'(]\s*data:", page.markup)  # the policy refuses each
    for address in asked_for(page):
        assert address.startswith("/static/") and made.get(address).status_code == 200, address


def test_every_file_a_style_sheet_names_is_there():
    for sheet in FOLDER.glob("*.css"):
        for named in re.findall(r"url\(\s*[\"']?([^\"')]+)", sheet.read_text(encoding="utf-8")):
            assert not re.match(r"[a-z]+:|/", named) and (sheet.parent / named).is_file(), (sheet.name, named)


def test_a_sheet_or_script_carries_the_version_of_its_own_bytes(client):
    assert set(site.FILES) == {p.name for p in FOLDER.iterdir() if p.suffix in (".css", ".js")}
    for name, address in site.FILES.items():
        body = (FOLDER / name).read_bytes()
        assert address == f"/static/site/{name}?v={sha256(body).hexdigest()[:12]}"
        assert client.get(address).content == body


def test_the_sites_fonts_are_the_two_it_names_each_with_its_licence():
    assert sorted(p.name for p in (FOLDER / "fonts").iterdir() if p.suffix == ".woff2") == ["bebas-neue.woff2", "dm-sans.woff2"]
    assert len(list((FOLDER / "fonts").glob("*.txt"))) == 2


def test_no_picture_is_there_that_no_page_shows(client):
    shown = {address.partition("?")[0].rpartition("/static/site/")[2] for path in PAGES + ("/no-such-page", "/sign-in")
             for address in asked_for(Page(path, client.get(path).text))}
    kept = {p.relative_to(FOLDER).as_posix() for p in (FOLDER / "img").rglob("*") if p.is_file()}
    assert kept - shown <= {"img/share.jpg", "img/paint/air.webp", "img/paint/air-tall.webp",
                            "img/paint/snack.webp", "img/paint/snack-tall.webp"}


# ---------------------------------------------------------------- every link and every place

@pytest.mark.parametrize("state", ["signed out", "signed in"])
@pytest.mark.parametrize("path", PAGES)
def test_every_link_on_a_page_answers_and_every_place_in_it_exists(web_client, path, state):
    made = web_client(**FILLED)
    if state == "signed in":
        sign_in(made)
    page = Page(path, made.get(path).text, state == "signed in")
    ids = {n.attrs["id"] for n in page.dom.iter() if "id" in n.attrs}
    for n in page.dom.iter():
        assert set((n.attrs.get("aria-labelledby") or "").split()) <= ids, n.attrs
        assert n.attrs.get("data-copy-for", next(iter(ids))) in ids, n.attrs
    for a in page.dom.find_all("a"):
        address = a.attrs["href"]
        if address.startswith("#"):
            assert address[1:] in ids, address
        elif address.startswith("/"):
            bare, _, place = address.partition("#")
            r = made.get(bare)
            assert r.status_code == 200 or (r.status_code == 303 and bare in ("/today", "/sign-in")), address
            assert not place or f'id="{place}"' in r.text, address
        else:
            assert re.match(r"https://|mailto:", address), address
            assert a.attrs.get("target") != "_blank" or "noreferrer" in a.attrs.get("rel", ""), address


def test_signed_out_no_page_links_to_a_signed_in_one(client):
    for path in PAGES:
        for a in Page(path, client.get(path).text).dom.find_all("a"):
            assert not a.attrs["href"].startswith(("/today", "/day", "/progress", "/goals", "/foods", "/settings")), path


def test_a_copy_button_waits_for_its_script(client):
    for path in PAGES:
        buttons = [b for b in Page(path, client.get(path).text).dom.find_all("button") if "data-copy-for" in b.attrs]
        assert all("hidden" in b.attrs and b.attrs["type"] == "button" for b in buttons), path


def test_every_drawing_is_hidden_from_a_reader_or_says_what_it_is(client):
    for path in PAGES:
        for svg in Page(path, client.get(path).text).dom.find_all("svg"):
            assert svg.attrs.get("aria-hidden") == "true" or {"title", "desc"} <= {e.tag for e in svg.elements()}, path


def test_every_closed_door_is_a_public_page_in_the_sitemap():
    assert set(PAGES) <= set(web.PUBLIC_PAGES)
    assert [address for address, _ in site.PAGES] == list(PAGES)


# ---------------------------------------------------------------- this server's own address

def test_the_pages_say_this_servers_own_address_and_never_another(web_client):
    made = web_client(base_url=ELSEWHERE, mcp_resource_url=f"{ELSEWHERE}/mcp")
    for path in PAGES:
        page = made.get(path).text
        assert "spottermcp" not in page.casefold() and SITE not in page, path
        if path in ("/", "/setup"):
            assert f"{ELSEWHERE}/mcp" in page, path
    assert f'data-address="{ELSEWHERE}/mcp"' in made.get("/").text


def test_no_file_of_the_site_types_an_address_of_spotters():
    files = [*FOLDER.glob("*.*"), *(TEMPLATES / "site").iterdir(), *(TEMPLATES / f"{n}.html" for n in (
        "home", "setup", "hi", "faq", "why", "what_it_can_do", "food_photos")),
             Path(site.__file__), Path(site_apps.__file__)]
    for path in files:
        assert "spottermcp" not in path.read_text(encoding="utf-8").casefold(), path.name


def test_with_no_address_the_pages_say_so_and_stand_a_made_up_one_in_its_place(web_client):
    made = web_client(**NO_ADDRESS)
    for path in ("/", "/setup"):
        page = made.get(path).text
        assert "This server's address is not set up yet, so it cannot be connected." in words(page), path
        assert SITE not in page and set(re.findall(r"https?://[^\s/\"'<&]+/mcp\b", page)) == {site.NO_ADDRESS}, path
    assert 'id="address"' not in made.get("/setup").text


def test_every_apps_steps_are_filled_in(client):
    for path in ("/", "/setup"):
        page = client.get(path).text
        assert "{address" not in page and "{{" not in page, path
    shown = Page("/setup", client.get("/setup").text)
    for app in site.apps(ADDRESS)["apps"]:
        assert shown.dom.find_all("section") and f'id="how-{app["key"]}"' in shown.markup, app["key"]
        if app.get("code"):
            assert ADDRESS in app["code"], app["key"]


@pytest.mark.parametrize("cap, line", [
    (None, None), (7, "New accounts are capped at 7 a day."), (1000, "New accounts are capped at 1,000 a day."),
    (0, "Spotter is not taking new accounts right now.")])
def test_the_pages_say_the_cap_to_a_visitor_from_the_setting(web_client, cap, line):
    made = web_client(signups_per_day=cap)
    for path in ("/", "/setup"):
        said = words(made.get(path).text)
        assert (line in said) if line else ("capped" not in said and "not taking new accounts" not in said), path
    assert ("You cannot make an account today." in words(made.get("/hi").text)) == bool(cap)
    if cap != 0:
        sign_in(made)
        assert "New accounts are capped" not in words(made.get("/").text)


# ---------------------------------------------------------------- the words

@pytest.mark.parametrize("path", PAGES)
def test_every_page_keeps_the_text_rules(client, path):
    """The rules of every page here, with the lines to copy left out: they are code, or the rule the app gives word for word."""
    given = [html.escape(app["code"]) for app in site.apps(ADDRESS)["apps"] if app.get("code")]
    lines = [code.text() for code in parse(client.get(path).text).find_all("code")]
    assert page_findings(path, client.get(path).text, [agent_text.PASTE_RULE, *given, *lines], None) == []


def test_the_pages_say_your_ai_one_name_for_one_thing(client):
    for path in PAGES:
        said = words(client.get(path).text[client.get(path).text.index("<main"):])
        assert not re.search(r"\bassistants?\b", said, re.I), path


def test_no_long_dash_and_no_curly_quote_in_a_file_the_site_writes():
    for path in [*FOLDER.glob("*.css"), FOLDER / "page.js", *(TEMPLATES / "site").iterdir()]:
        assert not re.search("[\u2014\u2018\u2019\u201c\u201d]", path.read_text(encoding="utf-8")), path.name


def test_the_words_the_script_plays_are_the_words_the_page_holds():
    """story.js draws Home's story again over story.html: a word in one and not in the other would jump as the page loads."""
    story, script = (TEMPLATES / "site" / "story.html").read_text(encoding="utf-8"), (FOLDER / "story.js").read_text(encoding="utf-8")
    script = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), script).replace("\\", "")
    said = [tr.squash(html.unescape(t)) for t in re.findall(r"<(?:h1|h2|p)\b[^>]*>([^<{]+)</(?:h1|h2|p)>", story)]
    assert len(said) >= 8
    assert [s for s in said if s not in script] == []
    assert "{{ address }}" in story and "data-address" in (TEMPLATES / "home.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("state", sorted(STATES))
def test_nothing_stands_between_the_storys_place_and_its_first_tag(web_client, state):
    """The script takes the story over as it finds it: a line break there and it throws the page's story away and draws its own."""
    markup = in_state(web_client, state, "/").markup
    assert re.search(r'<div class="story" id="story" data-address="[^"]*"><div class="stage">', markup)


@pytest.mark.parametrize("state", sorted(STATES))
def test_home_says_privacy_only_in_its_foot_and_its_one_line_and_whoami_nowhere(web_client, state):
    """consent-and-policy.md, K4: "privacy" is said in the foot's links, and in the one privacy line, which stands there
    signed out with web sign-in on, and nowhere else on the page."""
    page = in_state(web_client, state, "/")
    [foot] = re.findall(r'<footer class="site-foot">.*?</footer>', page.markup, re.S)
    assert [(h, w) for h, w in re.findall(r'<a href="([^"]*)">([^<]*)</a>', foot) if "privacy" in (h + w).casefold()] \
        == [("/privacy", "Privacy"), ("/health-data", "Consumer health data privacy policy"),
            ("/privacy#nevada", "Nevada health data")]
    assert "privacy" not in re.sub(r'<a href="[^"]*">[^<]*</a>', "", foot).casefold()
    outside = page.markup.replace(foot, "")
    lines = [p for p in re.findall(r"<p>.*?</p>", outside, re.S) if "privacy" in p.casefold()]
    said = PRIVACY_LINE.replace("the assistant you connect", "the AI you connect")
    assert [tr.squash(html.unescape(re.sub(r"<[^>]+>", "", p))) for p in lines] \
        == ([said] if page.web_ready and not page.signed_in else [])
    assert all('<a class="in-line" href="/privacy">Privacy policy</a>' in p for p in lines)
    for line in lines:
        outside = outside.replace(line, "", 1)
    assert "privacy" not in outside.casefold() and "whoami" not in page.markup.casefold()


def test_the_line_to_say_first_is_one_line_on_both_pages(client):
    for path in ("/setup", "/hi"):
        assert web.SETUP_SAY in words(client.get(path).text), path


def test_set_up_holds_the_rule_to_paste_whole_and_where_it_goes(client):
    page = Page("/setup", client.get("/setup").text)
    [rule] = [n for n in page.dom.iter() if n.attrs.get("id") == "paste-rule"]
    assert rule.tag == "code" and rule.text() == agent_text.PASTE_RULE
    [button] = [b for b in page.dom.find_all("button") if b.attrs.get("data-copy-for") == "paste-rule"]
    assert button.text() == "Copy"
    [section] = [n for n in page.dom.find_all("section") if n.attrs.get("id") == "rule"]
    shown = [li.text() for li in section.find_all("li")]
    assert shown == [tr.squash(f"{app}. {site.yours(way)}") for app, way in web.rule_places()] and len(shown) == len(web.RULE_PLACES)


def test_the_rule_is_one_closed_line_and_its_address_points_inside_it(client):
    """The rule is a backup, so nothing of it shows until it is asked for. /setup#forgets opens it: a browser opens a fold by
    itself for an address inside it, and not for one on the fold's own line."""
    page = Page("/setup", client.get("/setup").text)
    [section] = [n for n in page.dom.find_all("section") if n.attrs.get("id") == "rule"]
    [fold] = section.find_all("details")
    [line] = fold.find_all("summary")
    assert "open" not in fold.attrs and section.text() == fold.text() and line.text() == "Does your AI forget to use Spotter?"
    [first] = [n for n in fold.iter() if n.attrs.get("id") == "forgets"]
    assert first.tag == "p" and "forgets" not in [n.attrs.get("id") for n in line.iter()]


def test_what_is_counted_is_counted(client):
    rows = Page("/faq", client.get("/faq").text).dom.find_all("dl", "rows")
    drawn = sum(len(dl.find_all("dt")) for dl in rows)
    assert drawn == site.ANSWERS and f"{drawn} short answers" in words(client.get("/faq").text)
    assert f"{drawn} short answers" in words(client.get("/hi").text)


def test_every_set_up_step_of_first_day_is_shown_or_folded_once(client):
    page = Page("/hi", client.get("/hi").text)
    [part] = [n for n in page.dom.find_all("section") if n.attrs.get("aria-labelledby") == "head-start"]
    first = [title for title, _ in site.HEAD_START]
    assert [dt.text() for dt in part.find_all("dt")] == first
    folded = [li.find_all("b")[0].text() for li in part.find_all("li")]
    titles = [item["title"] for item in web.FIRST_DAY]
    assert sorted(folded + [title for _, title in site.HEAD_START]) == sorted(titles)
    steps = [step for item in web.FIRST_DAY for step in item["steps"]]
    assert set(steps) | {"time_zone"} == set(account.SETUP_STEPS)


def test_a_visitor_reads_no_database(client):
    from .test_page_rules import statements_during  # noqa: PLC0415
    started(client)  # the app's own start-up read ends first, so it is not counted as the visitor's
    for path in PAGES:
        client.cookies.clear()
        r, statements = statements_during(lambda p=path: client.get(p))
        assert (r.status_code, statements) == (200, 0) and "set-cookie" not in r.headers, path


def test_every_page_answers_head_and_refuses_a_post(client):
    for path in PAGES:
        head = client.head(path)
        assert head.status_code == 200 and head.content == b"", path
        assert client.post(path).status_code in (403, 404, 405), path


def test_the_menu_names_places_that_are_there_and_the_story_cuts_to_each(client):
    home = client.get("/").text
    for address, _ in site.MENU:
        path, _, place = address.partition("#")
        assert client.get(path).status_code == 200 and (not place or f'id="{place}"' in home), address
    script = (web.HERE / "static/site/story.js").read_text(encoding="utf-8")
    for address, _ in site.MENU:
        assert "#" not in address or address.partition("#")[2] in script, address


def test_home_opens_as_plain_words_until_its_script_is_here(client):
    """The story holds its room, 15 screens of scroll, only once .on is there, which its script puts on. Without that a slow
    first load is a page that does not answer a scroll."""
    home = client.get("/").text
    assert re.search(r'<div class="story" id="story"', home) and 'src="/static/site/img/paint/lifter-first.webp"' in home
    sheet = (web.HERE / "static/site/base.css").read_text(encoding="utf-8")
    assert re.search(r"(?m)^\.on \{ height: \d+svh; \}", sheet) and not re.search(r"(?m)^\.story \{", sheet)
    for name in ("lifter-first", "lifter-first-tall"):
        assert (web.HERE / f"static/site/img/paint/{name}.webp").stat().st_size < 30_000, name
