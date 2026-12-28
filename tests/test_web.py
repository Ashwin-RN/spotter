"""The web pages and web sign-in, with the provider seam replaced so nothing touches the network.

Clients use the site's https address so the Secure session cookie is sent back, and never follow
redirects (a redirect to the provider would otherwise be fed back into this app).
"""

import asyncio
import base64
import dataclasses
import hashlib
import html
import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

import itsdangerous
import jwt
import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import InterfaceError, OperationalError
from starlette.testclient import TestClient

from app import config, db, formatting, links, rules, services, short_list, users, web, web_auth
from app.config import Settings
from app.main import create_app
from app.models import CallLog, User
from tests.live import Bodyweight, CardioEntry, FoodEntry, LiftSession, Measurement, SavedFood, brought_in, revision_of
from evals.four_weeks import four_weeks

from . import text_rules as tr
from .conftest import RESOURCE, TEST_DIR, rpc, settings

SITE = "https://spotter.example.app"
API_KEY = "sk_test_web_only_value_7f3a9c"
CLIENT = "client_web_test_01"
SESSION_SECRET = "session-secret-for-tests-only-4b1d-9e7c-long"
# With the secret: a public site refuses the key derived from the API key (security-edge.md, decisions 1 and 6).
WEB = {"workos_client_id": CLIENT, "workos_api_key": API_KEY, "session_secret": SESSION_SECRET}
PROVIDER = "https://provider.example/authorize"
CODE = "code-one-time-5e2c"
METADATA_PATH = "/.well-known/oauth-protected-resource/mcp"
# The functions the landing counts: every function, what a new chat lists (log-and-guide.md, N7; owner-pages.md).
OFFERED = len(short_list.NAMES)  # the functions an app is given (first-time-set-up.md, the note of 2026-12-27: 20)


class FakeSeam:
    """Stands in for web_auth's three provider functions."""

    def __init__(self) -> None:
        self.identity = web_auth.Identity("user_01WEB", "asha@example.com", "Asha Web", "session_01ABC")
        self.states: list[str] = []
        self.codes: list[str] = []
        self.fail = False

    def sign_in_url(self, state: str) -> str:
        self.states.append(state)
        return f"{PROVIDER}?state={state}"

    async def exchange(self, code: str) -> web_auth.Identity:
        self.codes.append(code)
        if self.fail:
            raise web_auth.SignInFailed("BadRequestError")
        return self.identity

    def sign_out_url(self, session_id: str) -> str:
        return f"https://provider.example/logout?session_id={session_id}"


@pytest.fixture
def seam(monkeypatch) -> FakeSeam:
    fake = FakeSeam()
    monkeypatch.setattr(web_auth, "sign_in_url", fake.sign_in_url)
    monkeypatch.setattr(web_auth, "exchange", fake.exchange)
    monkeypatch.setattr(web_auth, "sign_out_url", fake.sign_out_url)
    return fake


@pytest.fixture
def web_client(provider, seam):
    """web_client(**overrides): a running app with web sign-in on (unless overridden). One per test:
    create_app makes its settings the process-wide ones."""
    opened: list[TestClient] = []

    def make(base_url: str = SITE, raise_server_exceptions: bool = True, **overrides: Any) -> TestClient:
        client = TestClient(create_app(settings(**{**WEB, **overrides}), fetch=provider.fetch),
                            base_url=base_url, follow_redirects=False,
                            raise_server_exceptions=raise_server_exceptions)
        client.__enter__()
        opened.append(client)
        return client

    yield make
    for client in opened:
        client.__exit__(None, None, None)


@pytest.fixture
def client(web_client) -> TestClient:
    return web_client()


def user_count() -> int:
    with db.session_scope() as session:
        return session.scalar(select(func.count()).select_from(User))


def only_user() -> User:
    with db.session_scope() as session:
        rows = session.scalars(select(User)).all()
    assert len(rows) == 1
    return rows[0]


def session_of(client: TestClient) -> dict:
    """The decoded session cookie, after checking its signature."""
    value = client.cookies.get(web.SESSION_COOKIE)
    if value is None:
        return {}
    key = settings(**WEB).session_key
    data = itsdangerous.TimestampSigner(key).unsign(value.encode())
    return json.loads(base64.b64decode(data))


def plant_session(client: TestClient, data: dict) -> None:
    """Give the client a validly signed session cookie holding exactly `data`."""
    key = settings(**WEB).session_key
    value = itsdangerous.TimestampSigner(key).sign(base64.b64encode(json.dumps(data).encode())).decode()
    client.cookies.clear()
    client.cookies.set(web.SESSION_COOKIE, value, domain=client.base_url.host)


def raw_session(client: TestClient) -> str:
    value = client.cookies.get(web.SESSION_COOKIE) or ""
    data = value.rsplit(".", 2)[0]
    return base64.b64decode(data).decode() if data else ""


def start(client: TestClient, keep: bool = False) -> str:
    page = client.get("/sign-in")
    assert page.status_code == 200 and "set-cookie" not in page.headers
    r = client.get("/sign-in/go", params={"keep": "on"} if keep else None)
    assert r.status_code == 303
    location = r.headers["location"]
    assert location.startswith(PROVIDER)
    return parse_qs(urlparse(location).query)["state"][0]


def sign_in(client: TestClient, code: str = CODE, agree: bool = True, keep: bool = False, zone: str | None = "UTC"):
    """Sign a person in, with the three boxes ticked. One whose account this makes has a time zone too, as one who has
    been to Settings has: without it the stores take no entry. zone None leaves the account as the sign-in made it."""
    held = _accounts()
    answer = _signed_in(client, code, agree, keep)
    if zone is not None:
        with db.session_scope() as session:
            session.execute(update(User).where(User.id.in_(_accounts() - held)).values(time_zone=zone))
    return answer


def _accounts() -> set[int]:
    with db.session_scope() as session:
        return set(session.scalars(select(User.id)))


def _signed_in(client: TestClient, code: str, agree: bool, keep: bool):
    state = start(client, keep)
    r = client.get("/auth/callback", params={"code": code, "state": state})
    if not agree or r.status_code != 303 or urlparse(r.headers["location"]).path != "/consent":
        return r
    boxes = client.get(r.headers["location"])
    data = {"csrf_token": re.search(r'name="csrf_token" value="([^"]+)"', boxes.text).group(1),
            "terms": "yes", "health": "yes", "assistant": "yes"}
    kept = re.search(r'<input type="hidden" name="keep" value="([^"]*)">', boxes.text)
    if kept:
        data["keep"] = kept.group(1)
    before = config.get_settings()
    if before.policy_problem is not None:
        config.use_settings(dataclasses.replace(
            before, operator_name=before.operator_name or "Asha Example",
            operator_city=before.operator_city or "Testpur",
            operator_state=before.operator_state or "Teststate",
            contact_email=before.contact_email or CONTACT))
        try:
            return client.post("/consent", data=data)
        finally:
            config.use_settings(before)
    return client.post("/consent", data=data)


def csrf_of(client: TestClient) -> str:
    r = client.get("/settings")
    assert r.status_code == 200, r.text
    return re.search(r'name="csrf_token" value="([^"]+)"', r.text).group(1)


# ---------------------------------------------------------------- signed out

def test_settings_signed_out_redirects_to_sign_in(client):
    r = client.get("/settings")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"


def test_home_shows_the_mcp_address_and_how_to_connect(client):
    r = client.get("/")
    assert r.status_code == 200
    assert RESOURCE in r.text and "custom connector" in r.text
    assert 'href="/sign-in"' in r.text and 'href="/settings"' not in r.text
    assert "set-cookie" not in r.headers  # rendering the home page signed out keeps no session


def test_home_signed_in_links_to_today(client):
    sign_in(client)
    r = client.get("/")
    assert '<a href="/today">Today</a>' in r.text and RESOURCE in r.text  # the 4 tabs are a click on


COMMAND = f'<code class="link-box" id="claude-code-command">claude mcp add --transport http --scope user spotter {RESOURCE}</code>'


def test_home_shows_no_address_and_no_command_when_the_address_is_unset(provider, seam):
    unconfigured = Settings(None, None, database_url=settings().database_url, **WEB)
    with TestClient(create_app(unconfigured, fetch=provider.fetch), base_url=SITE, follow_redirects=False) as client:
        page = client.get("/").text
    assert "address is not set up" in page
    assert RESOURCE not in page and "https://your-server/mcp" in page  # a made-up address stands in each line to copy


# ---------------------------------------------------------------- the landing (passes B17 and B18)

NO_BREAK = " "
# Before you start's second line, and the line under the list of assistants (tidy item 1).
BEFORE_LIMITS = ("Some assistants need a paid plan or have other limits. Each one's limits are under its name below, "
                 "from the README's table.")
FROM_ITS_DOCS = ("\"From its docs\" means the steps follow that assistant's own docs and have not been tried with "
                 "Spotter yet.")
# The landing's main and the footer after it, as plain words, in markup order (section L, Landing page). Each {name} marks
# what differs by state or is read from its source.
LANDING_WORDS = (
    "Spotter",
    "A fitness log you keep by talking to your assistant.",
    "Tell your assistant what you lifted, ate or weighed. Spotter stores it and works out your bests, trends and goal "
    "pace in code, and your assistant quotes those numbers.",
    "{privacy_line}",
    "{button}",
    "Source code on GitHub",
    "What it looks like",
    "You", "Am I on track for my goals?",
    "Your assistant", "{answer}",
    "An example. The assistant asked Spotter for the goals and quoted them. The Goals page shows the same numbers.",
    "Before you start",
    "You need an AI assistant that can add a remote MCP server with sign-in.",
    BEFORE_LIMITS,
    "How to start",
    "Sign in.", "{step_1}",
    "Add Spotter to your assistant.",
    "Add Spotter to your assistant as a remote MCP server. Some call it a custom connector. Its address:", RESOURCE,
    "There is no key to paste: your assistant opens the sign-in page. Sign in with the same account you use here.",
    "Say what you did.", "Start a new chat and say what you did, or one of the sentences below.",
    "The first time, your assistant may ask you to allow each call. Allow it.",
    "How to add Spotter in each assistant",
    "Claude apps", web.ASSISTANT_NOTES["Claude apps"],
    "Claude Code", web.ASSISTANT_NOTES["Claude Code"], "Run this once, then type /mcp and pick spotter to sign in.",
    f"claude mcp add --transport http --scope user spotter {RESOURCE}",
    *(words for name in web.ASSISTANTS[2:] for words in (name, web.ASSISTANT_NOTES[name])),
    FROM_ITS_DOCS,
    "Any other MCP client that supports remote servers with sign-in is added the same way.",
    "Things to say first",
    "Am I on track for my goals?", "Each goal against its plan line, and when you could reach it.",
    "How am I doing?", "Your weight trend, calories a day, lift sessions, cardio and maintenance.",
    "Lunch was two rotis and dal.",
    "Asks how much dal, then logs the meal. Each number is tagged: you said, saved food, USDA or estimate.",
    "Everyday logging",
    f"Back squat, 3 sets of 5 at 60{NO_BREAK}kg", f"I weighed 72.5{NO_BREAK}kg this morning",
    f"30{NO_BREAK}minutes on the treadmill",
    "{your_pages}",
    "Your data",
    'You decide what your assistant may do. A switch on Settings has two settings: "Read, log and delete" and '
    '"Read and log". It starts at "Read, log and delete".',  # switch decision 19
    "Export. Settings gives you everything you have logged, as a zip of CSV files. "
    "Private notes go in when you tick their box.",
    "Undo. Right after a delete, Undo brings the entry back. Your assistant can restore an entry it deleted.",
    "Delete your account. On Settings. It removes every entry and your sign-in, and it cannot be undone.",
    "How it is built",
    "{functions} functions your assistant can call, over MCP.",
    "{cases} eval cases. Each checks the calls the server received, not what the assistant says it did.",
    "Read the README",
    "Source code", "Privacy", "Consumer health data privacy policy", "Nevada health data", "Terms", "Contact",
    "Spotter is an open project, run by one person.",
)
# Appendix D's homepage line, above Sign in to start: signed out only, where that button shows.
PRIVACY_LINE = ("Spotter uses your Google name, email and sign-in id to make and protect your account. It shows them to "
                "you and to the assistant you connect. Privacy policy.")
YOUR_PAGES = ("Your pages", "Today", "Everything you logged, by day.", "Progress",
              "Your bests, the weight trend, and how you are doing against your targets.", "Goals",
              "Each goal with the pace it needs and the pace so far.", "Foods", "Your saved foods.", "Routines",
              "Your saved routines.", "Settings", "Your targets, what your assistant may do, export and delete.")
# The sections in markup order: the opening tag of each at column 0 of main. Your pages, signed in only.
LANDING_SECTIONS = ['<div class="landing-hero">', '<section class="card showcase" aria-labelledby="looks-title">',
                    '<section class="card before" aria-labelledby="before-title">',
                    '<section class="card start" aria-labelledby="start-title">',
                    '<section class="card say-first" aria-labelledby="say-title">',
                    '<section class="card web-pages" aria-labelledby="pages-title">',
                    '<section class="card your-data" aria-labelledby="data-title">',
                    '<section class="card built" aria-labelledby="built-title">']
# The white button by state (section L, Landing page): its words and address, or the line in its place.
BUTTONS = {"signed out": ("Sign in to start", "/sign-in"), "signed in": ("Open Today", "/today"),
           "no web sign-in": ("Sign-in on the web is not set up on this server yet.", None)}
STEP_1 = {"signed out": "Your account is made when you first sign in here and agree to the Terms. Sign in",
          "signed in": "You are signed in.",
          "no web sign-in": "Your account is made when you first sign in here and agree to the Terms."}
NO_WEB = {"workos_client_id": None, "workos_api_key": None}


def plain_words(markup: str) -> str:
    """The text of some markup, tags taken out, entities decoded, ASCII whitespace squashed. A no-break space stays."""
    inline = re.sub(r"</?(?:a|span|strong|b|em|code|q)\b[^>]*>", "", markup)
    return re.sub(r"[ \t\r\n]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", inline))).strip()


def landing_in(web_client, state: str, **overrides) -> str:
    client = web_client(**({**NO_WEB, **overrides} if state == "no web sign-in" else overrides))
    if state == "signed in":
        sign_in(client)
    r = client.get("/")
    assert r.status_code == 200
    return r.text


CONTACT = "hello@example.com"  # a made-up address: the real one lives only in the host's CONTACT_EMAIL


@pytest.mark.parametrize("contact", [None, CONTACT])
def test_every_repository_link_is_built_from_the_one_constant(web_client, contact):
    assert re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+", links.REPOSITORY)
    for state in sorted(BUTTONS):
        page = landing_in(web_client, state, contact_email=contact)
        hrefs = re.findall(r'\bhref="([^"]*)"', page)
        repo = [h for h in hrefs if "github" in h.casefold()]
        assert repo == [links.REPOSITORY] + ([] if contact else [links.REPOSITORY + "/issues"]), state
        assert hrefs[-1] == (f"mailto:{contact}" if contact else links.REPOSITORY + "/issues"), state
        assert web.README_TABLE == links.REPOSITORY + "#your-assistant"
    # No template and no other app file types the address: links.py holds it once.
    app_dir = web.HERE
    typed = [p.relative_to(app_dir).as_posix() for p in sorted(app_dir.rglob("*"))
             if p.suffix in (".py", ".html", ".js", ".css") and "github.com" in p.read_text(encoding="utf-8")]
    assert typed == ["links.py"]
    assert (app_dir / "links.py").read_text(encoding="utf-8").count("github.com") == 1


@pytest.mark.parametrize("contact", [None, CONTACT])
def test_the_footer_contact_is_the_set_address_or_else_the_issues_page(web_client, contact):
    client = web_client(contact_email=contact)
    want = f"mailto:{contact}" if contact else links.REPOSITORY + "/issues"
    pages = [client.get("/").text, client.get("/hi").text]
    sign_in(client)
    pages.append(client.get("/settings").text)  # a signed-in page
    for page in pages:
        foot = re.search(r'<footer class="site-foot">(.*?)</footer>', page, re.S).group(1)
        assert re.findall(r'<a href="([^"]*)">([^<]*)</a>', foot) == [
            (links.REPOSITORY, "Source code"), ("/privacy", "Privacy"),
            ("/health-data", "Consumer health data privacy policy"), ("/privacy#nevada", "Nevada health data"),
            ("/terms", "Terms"), (want, "Contact")]


# An address's shape: a name before an at sign, a dot in the name after it. It finds none in config.py's own pattern
# for CONTACT_EMAIL, whose at sign comes before an opening bracket.
ADDRESS_SHAPE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def test_no_app_file_types_an_address():
    assert ADDRESS_SHAPE.search(f"write to {CONTACT}.") and not ADDRESS_SHAPE.search("@dataclass")
    app_dir = web.HERE
    typed = [p.relative_to(app_dir).as_posix() for p in sorted(app_dir.rglob("*"))
             if p.suffix in (".py", ".html", ".js", ".css", ".md", ".txt", ".json")
             and ADDRESS_SHAPE.search(p.read_text(encoding="utf-8"))]
    assert typed == []
    assert config._EMAIL.pattern in (app_dir / "config.py").read_text(encoding="utf-8")  # the pattern is not one
    assert not ADDRESS_SHAPE.search(config._EMAIL.pattern)


# Appendix A of the contract: the /privacy text, word for word. The live address it gives is drawn from CONTACT_EMAIL.
CONTRACT = config.ROOT / "docs" / "contracts" / "consent-and-policy.md"
LIVE_ADDRESS = re.compile(r"\badmin@\S+?\.com\b")


def privacy_lines_with_the_address() -> list[str]:
    """Each line of appendix A that gives the address, as plain words: no list mark, no bold mark."""
    text = CONTRACT.read_text(encoding="utf-8")
    appendix = text[text.index("## Appendix A."):text.index("## Appendix B.")]
    return [re.sub(r"^- ", "", line).replace("**", "") for line in appendix.splitlines() if LIVE_ADDRESS.search(line)]


@pytest.mark.parametrize("contact", [CONTACT, None])
def test_the_privacy_page_gives_the_contact_address_from_its_setting(web_client, contact):
    filled = {"operator_name": "Test Person", "operator_city": "Testcity", "operator_state": "Teststate"}
    r = web_client(contact_email=contact, **filled).get("/privacy")
    if contact is None:
        assert r.status_code == 503 and "CONTACT_EMAIL" in r.text and CONTACT not in r.text
        return
    assert r.status_code == 200
    words = plain_words(r.text[r.text.index("<main"):r.text.index("</main>")])
    lines = privacy_lines_with_the_address()
    assert len(lines) == 11
    for line in lines:
        assert LIVE_ADDRESS.sub(contact, line) in words, line
    mailtos = re.findall(r'<a class="plain-link" href="mailto:([^"]*)">([^<]*)</a>', r.text)
    assert len(mailtos) == len(lines) and set(mailtos) == {(contact, contact)}


CLOSED_LINE = "Spotter is not taking new accounts right now."


def test_the_cap_is_read_at_each_render(client):
    page = client.get("/").text  # no cap set: no line
    assert "capped" not in page and CLOSED_LINE not in page
    config.use_settings(dataclasses.replace(config.get_settings(), signups_per_day=3))
    assert "New accounts are capped at 3 a day." in client.get("/").text
    config.use_settings(dataclasses.replace(config.get_settings(), signups_per_day=0))
    page = client.get("/").text
    assert CLOSED_LINE in page and "capped" not in page
    config.use_settings(dataclasses.replace(config.get_settings(), signups_per_day=None))
    page = client.get("/").text
    assert "capped" not in page and CLOSED_LINE not in page


CASES = web.HERE.parent / "evals" / "cases.json"


def handed_to_home(client, monkeypatch) -> dict:
    """What the landing's view hands its template, on one GET."""
    handed, real = {}, web.page
    monkeypatch.setattr(web, "page", lambda request, name, **kw: handed.update(kw) or real(request, name, **kw))
    assert client.get("/").status_code == 200
    return handed


def test_the_two_start_time_counts_equal_their_sources(client, monkeypatch):
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    assert isinstance(cases, list) and cases
    assert web.function_count() == OFFERED == 20
    assert web.EVAL_CASES == len(cases) == web.eval_case_count()
    # Read once at start: a render reads neither again.
    def read_again(*args):
        raise AssertionError("the cases file was read at a render")

    monkeypatch.setattr(web, "eval_case_count", read_again)
    assert handed_to_home(client, monkeypatch)["signups_per_day"] is None  # no cap set


@pytest.mark.parametrize("content", [None, b"", b"not json", b"{}", b'{"cases": [{"id": "a"}]}', b"[]", b"[1, 2]",
                                     b'[{"id": "a"}, "b"]', b"\xff\xfe[]"],
                         ids=["missing", "empty", "not json", "an object", "an object of cases", "no cases",
                              "not objects", "one not an object", "not utf-8"])
def test_a_cases_file_that_cannot_be_read_gives_no_count(tmp_path, content, logs):
    path = tmp_path / "cases.json"
    if content is not None:
        path.write_bytes(content)
    assert web.eval_case_count(path) is None
    assert "the landing leaves its line out" in logs.text


def test_a_cases_file_of_cases_gives_their_number(tmp_path):
    path = tmp_path / "cases.json"
    path.write_text(json.dumps([{"id": "a"}, {"id": "b"}, {"id": "c"}]), encoding="utf-8")
    assert web.eval_case_count(path) == 3


def test_no_count_is_typed_into_the_landing_template():
    source = (web.HERE / "templates" / "home.html").read_text(encoding="utf-8")
    for n in {OFFERED, len(json.loads(CASES.read_text(encoding="utf-8")))}:
        assert not re.search(rf"(?<![\d.,]){n}(?![\d.,])", source), n
    assert "capped at" not in source  # the cap is drawn from the setting, never typed


LANDING_DESCRIPTION = ("A fitness log you keep by talking to your assistant. Tell your assistant what you lifted, ate "
                       "or weighed. Spotter stores it and works out your bests, trends and goal pace in code, and your "
                       "assistant quotes those numbers.")
LANDING_HEAD_TAGS = [f'<meta name="description" content="{LANDING_DESCRIPTION}">',
                     '<meta property="og:title" content="Spotter">',
                     f'<meta property="og:description" content="{LANDING_DESCRIPTION}">',
                     '<meta property="og:type" content="website">',
                     f'<meta property="og:url" content="{SITE}/">']
_HEAD_TAG = re.compile(r'<meta (?:name="description"|property="og:[^"]*")[^>]*>')


def head_tags(page: str) -> list[str]:
    return _HEAD_TAG.findall(page[:page.index("</head>")])


def test_the_landing_carries_its_head_tags_and_no_other_page_does(client):
    pages = {"/ signed out": client.get("/").text, "a 404": client.get("/no-such-page").text,
             "Form expired": client.post("/sign-out").text}
    sign_in(client)
    today = today_of(only_user()).isoformat()
    pages["/ signed in"] = client.get("/").text
    for path in (f"/day/{today}", "/progress", "/progress/back-squat", "/goals", "/foods", "/settings",
                 "/settings/delete", "/day/abc"):
        pages[path] = client.get(path).text
    for name, page in pages.items():
        if name.startswith("/ "):
            assert page.count('property="og:title"') == page.count('property="og:image"') == 1, name
        else:
            assert head_tags(page) == [] and 'property="og:' not in page and '<meta name="description"' not in page, name


def test_without_the_site_address_the_landing_leaves_og_url_out(provider, seam):
    unconfigured = Settings(None, None, database_url=settings().database_url, **WEB)
    with TestClient(create_app(unconfigured, fetch=provider.fetch), base_url=SITE, follow_redirects=False) as client:
        page = client.get("/").text
    assert "og:title" in page and "og:url" not in page and "og:image" not in page and "canonical" not in page


def test_the_list_of_assistants_is_the_readmes_table():
    readme = (web.HERE.parent / "README.md").read_text(encoding="utf-8")
    table = readme[readme.index("\n## Your assistant\n"):]
    table = table[:table.index("\n## ", 1)]
    assert web.ASSISTANTS == tuple(re.findall(r"^\| \[([^\]]+)\]\(", table, re.M))


def test_each_assistant_s_line_is_its_readme_status_cell():
    readme = (web.HERE.parent / "README.md").read_text(encoding="utf-8")
    table = readme[readme.index("\n## Your assistant\n"):]
    table = table[:table.index("\n## ", 1)]
    rows = [line.strip().strip("|").split("|") for line in table.splitlines() if line.startswith("| [")]
    cells = {re.match(r"\s*\[([^\]]+)\]", row[0]).group(1): row[-1].strip() for row in rows}
    assert cells == web.ASSISTANT_NOTES and tuple(web.ASSISTANT_NOTES) == web.ASSISTANTS


def test_your_data_says_the_switchs_settings_from_its_one_table(client, monkeypatch):
    for value in web.CLAUDE_CAN:
        monkeypatch.setitem(web.CLAUDE_CAN_LABELS, value, f"Setting {len(value)}")
    data = client.get("/hi").text
    assert 'A switch on Settings has two settings: "Setting 10" and "Setting 3". It starts at ' \
           '"Setting 10".' in plain_words(data)  # switch decision 19: two settings, the default first


# ---------------------------------------------------------------- sign-in

def test_sign_in_redirects_to_the_provider_and_stores_the_state(client, seam):
    state = start(client)
    assert seam.states == [state] and len(state) >= 32
    assert session_of(client) == {web.STATE: state}


def test_callback_creates_the_user_then_a_second_sign_in_finds_it(client, seam):
    r = sign_in(client)
    assert r.status_code == 303 and r.headers["location"] == SITE + "/setup"  # decision 1: sign-in lands on Today
    first = only_user()
    assert (first.subject, first.email, first.name) == ("user_01WEB", "asha@example.com", "Asha Web")
    assert session_of(client)[web.USER] == first.id

    page = client.get("/settings").text
    assert "user_01WEB" in page and f"<code>{first.id}</code>" in page and "asha@example.com" in page

    client.post("/sign-out", data={"csrf_token": session_of(client)["csrf"]})
    sign_in(client)
    assert user_count() == 1 and only_user().id == first.id
    assert seam.codes == [CODE, CODE]


def test_signed_in_sign_in_goes_to_today(client, seam):
    sign_in(client)
    r = client.get("/sign-in")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/today"
    assert len(seam.states) == 1


@pytest.mark.parametrize("params", [
    {"code": CODE, "state": "not-the-state"},
    {"code": CODE},
    {"code": CODE, "state": ""},
    {"code": CODE, "state": "é-not-ascii"},
    {"state": "<right>"},
    {"error": "access_denied", "state": "<right>"},
    {"error": "access_denied", "code": CODE, "state": "<right>"},
], ids=["wrong state", "missing state", "empty state", "non-ascii state", "missing code", "provider error",
        "provider error with code"])
def test_a_bad_callback_creates_nothing(client, seam, params):
    state = start(client)
    params = {k: (state if v == "<right>" else v) for k, v in params.items()}
    r = client.get("/auth/callback", params=params)
    assert r.status_code == 400 and "Sign-in failed" in r.text
    assert user_count() == 0 and seam.codes == []
    assert web.STATE not in session_of(client)  # the state is used up either way


def test_a_reused_state_creates_nothing(client, seam):
    state = start(client)
    assert client.get("/auth/callback", params={"code": CODE, "state": state}).status_code == 303
    client.cookies.clear()
    r = client.get("/auth/callback", params={"code": "code-two", "state": state})
    assert r.status_code == 400 and seam.codes == [CODE]


def test_a_replayed_callback_in_the_same_session_is_refused(client, seam):
    state = start(client)
    client.get("/auth/callback", params={"code": CODE, "state": state})
    r = client.get("/auth/callback", params={"code": CODE, "state": state})
    assert r.status_code == 400 and seam.codes == [CODE]


def test_a_callback_with_no_sign_in_started_creates_nothing(client, seam):
    r = client.get("/auth/callback", params={"code": CODE, "state": "anything"})
    assert r.status_code == 400 and user_count() == 0 and seam.codes == []


def test_a_provider_failure_shows_sign_in_failed(client, seam):
    seam.fail = True
    r = sign_in(client)
    assert r.status_code == 400 and "Try again" in r.text and user_count() == 0
    assert web.USER not in session_of(client)


def test_signups_closed_shows_its_message_and_fix(web_client):
    client = web_client(signups_per_day=0)
    r = sign_in(client)
    assert r.status_code == 403
    assert "not taking new accounts" in r.text and "Try again after midnight UTC." in r.text
    assert user_count() == 0


def test_a_session_naming_a_deleted_user_is_cleared(client):
    sign_in(client)
    with db.session_scope() as session:
        session.delete(session.get(User, only_user().id))
    r = client.get("/settings")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"
    assert session_of(client) == {}


SESSION_KEYS = {web.USER, "csrf", web.PROVIDER_SESSION, web.SIGNED_IN_AT}


def test_sign_in_starts_a_fresh_session(client, make_user):
    make_user(subject="user_01WEB")
    plant_session(client, {web.STATE: "earlier-state", web.USER: 999, "csrf": "stale-token", "other": "left over"})
    r = client.get("/auth/callback", params={"code": CODE, "state": "earlier-state"})
    assert r.status_code == 303
    after = session_of(client)
    assert set(after) == SESSION_KEYS
    assert after[web.USER] == only_user().id and after["csrf"] != "stale-token"


# ---------------------------------------------------------------- how long a session lasts

DAY = 24 * 3600


@pytest.mark.parametrize("age, signed_in", [
    (60, True),
    (400 * DAY - 60, True),
    (400 * DAY + 60, False),
    (800 * DAY, False),
], ids=["a minute", "a minute short of 400 days", "400 days and a minute", "over two years"])
def test_a_session_lasts_400_days_from_the_last_visit(client, make_user, age, signed_in):
    user = make_user()
    plant_session(client, {web.USER: user.id, "csrf": "t", web.SIGNED_IN_AT: int(time.time()) - age})
    r = client.get("/settings")
    if signed_in:
        assert r.status_code == 200 and user.subject in r.text
    else:
        assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"
        assert session_of(client) == {}


@pytest.mark.parametrize("signed_in_at", [None, "yesterday", 1.5, True, [], 10**12],
                         ids=["missing", "text", "float", "bool", "list", "far future"])
def test_a_session_without_a_usable_sign_in_time_is_signed_out(client, make_user, signed_in_at):
    user = make_user()
    data = {web.USER: user.id, "csrf": "t"}
    if signed_in_at is not None:
        data[web.SIGNED_IN_AT] = signed_in_at
    plant_session(client, data)
    r = client.get("/settings")
    assert r.status_code == 303 and session_of(client) == {}


def test_a_kept_sign_in_lasts_400_days(client):
    header = set_cookie(sign_in(client, keep=True))
    assert f"max-age={400 * DAY};" in header


def test_a_visit_renews_the_session_for_another_400_days(client, make_user, monkeypatch):
    """Stay signed in (2026-12-15): judged from the last visit, not the sign-in. A session signed in 800 days ago and
    last seen 399 days ago is good; the visit moves the last visit to now and leaves the sign-in time alone (D31 reads
    it); 399 days on it is still good, and 400 days and a minute on it is signed out."""
    user = make_user()
    now = int(time.time())
    plant_session(client, {web.USER: user.id, "csrf": "t", web.SIGNED_IN_AT: now - 800 * DAY,
                           web.LAST_VISIT: now - 399 * DAY})
    r = client.get("/settings")
    assert r.status_code == 200 and "set-cookie" in r.headers
    after = session_of(client)
    assert abs(after[web.LAST_VISIT] - time.time()) < 5 and after[web.SIGNED_IN_AT] == now - 800 * DAY
    renewed = after[web.LAST_VISIT]
    monkeypatch.setattr(time, "time", lambda: renewed + 399 * DAY)
    assert client.get("/settings").status_code == 200
    monkeypatch.setattr(time, "time", lambda: renewed + 400 * DAY + 60)
    plant_session(client, after)  # signed at the patched time, so only the last visit can sign it out
    r = client.get("/settings")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in" and session_of(client) == {}


@pytest.mark.parametrize("keep", [True, False], ids=["kept", "unticked"])
def test_a_renewal_sets_the_cookie_again_with_max_age_only_when_kept(client, keep):
    sign_in(client, keep=keep)
    session = session_of(client)
    assert (session.get(web.KEPT) is True) is keep
    plant_session(client, {**session, web.LAST_VISIT: int(time.time()) - DAY})
    header = set_cookie(client.get("/settings"))
    if keep:
        assert f"max-age={400 * DAY};" in header
    else:
        assert "max-age" not in header and "expires" not in header
    assert abs(session_of(client)[web.LAST_VISIT] - time.time()) < 5


def test_a_visit_within_a_day_of_the_last_renewal_writes_no_cookie(client):
    sign_in(client, keep=True)
    plant_session(client, {**session_of(client), web.LAST_VISIT: int(time.time()) - DAY + 60})
    r = client.get("/settings")
    assert r.status_code == 200 and "set-cookie" not in r.headers


@pytest.mark.parametrize("days, renewed", [(5, False), (15, True)], ids=["5 days", "15 days"])
def test_a_cookie_from_before_the_mark_is_renewed_only_after_14_days(client, make_user, days, renewed):
    """A session with only the four keys may be a kept sign-in from before 2026-12-15, whose cookie has a Max-Age of 14
    days: it is not renewed inside them, so that Max-Age stands. Past them it is renewed as unticked, with no Max-Age."""
    user = make_user()
    plant_session(client, {web.USER: user.id, "csrf": "t", web.PROVIDER_SESSION: "session_01ABC",
                           web.SIGNED_IN_AT: int(time.time()) - days * DAY})
    r = client.get("/settings")
    assert r.status_code == 200
    if renewed:
        assert "max-age" not in set_cookie(r) and web.LAST_VISIT in session_of(client)
    else:
        assert "set-cookie" not in r.headers


@pytest.mark.parametrize("last", ["yesterday", 1.5, True, [], 10**12],
                         ids=["text", "float", "bool", "list", "far future"])
def test_a_session_with_an_unusable_last_visit_is_signed_out(client, make_user, last):
    user = make_user()
    plant_session(client, {web.USER: user.id, "csrf": "t", web.SIGNED_IN_AT: int(time.time()), web.LAST_VISIT: last})
    r = client.get("/settings")
    assert r.status_code == 303 and session_of(client) == {}


# ---------------------------------------------------------------- the cookie

def set_cookie(response) -> str:
    [header] = [v for k, v in response.headers.multi_items() if k.lower() == "set-cookie"]
    return header.lower()


def test_the_cookie_is_httponly_lax_and_secure_on_https(client):
    header = set_cookie(sign_in(client))
    assert header.startswith(web.SESSION_COOKIE.lower() + "=")
    assert "httponly" in header and "samesite=lax" in header and "secure" in header


def test_the_cookie_is_not_secure_on_a_plain_http_site(web_client):
    client = web_client(base_url="http://localhost:8000", mcp_resource_url="http://localhost:8000/mcp")
    header = set_cookie(sign_in(client))
    assert "httponly" in header and "samesite=lax" in header and "secure" not in header


def test_the_cookie_holds_only_the_four_session_values(client, seam):
    sign_in(client)
    session = session_of(client)
    assert set(session) == SESSION_KEYS
    assert session[web.PROVIDER_SESSION] == "session_01ABC"
    assert abs(session[web.SIGNED_IN_AT] - time.time()) < 60
    raw = raw_session(client)
    for value in (CODE, "asha@example.com", "Asha Web", "user_01WEB", API_KEY):
        assert value not in raw and value not in client.cookies.get(web.SESSION_COOKIE)


def test_a_tampered_cookie_is_ignored(client):
    sign_in(client)
    value = client.cookies.get(web.SESSION_COOKIE)
    client.cookies.clear()
    client.cookies.set(web.SESSION_COOKIE, value, domain=client.base_url.host)
    assert client.get("/settings").status_code == 200  # the untouched cookie is still good
    data = {**session_of(client), web.USER: only_user().id + 1}
    forged = base64.b64encode(json.dumps(data).encode()).decode()
    client.cookies.clear()
    client.cookies.set(web.SESSION_COOKIE, forged + "." + value.rsplit(".", 2)[1] + "." + value.rsplit(".", 1)[1],
                       domain=client.base_url.host)
    assert client.get("/settings").status_code == 303


def test_mcp_and_the_metadata_never_read_or_set_the_cookie(client):
    sign_in(client)
    for r in (rpc(client, "initialize"), client.get(METADATA_PATH), client.get("/health")):
        assert "set-cookie" not in r.headers
        assert "cookie" not in r.headers.get("vary", "").lower()
    assert rpc(client, "initialize").status_code == 401  # the cookie is no sign-in for MCP


# ---------------------------------------------------------------- CSRF

@pytest.mark.parametrize("path, data", [("/sign-out", {}), ("/settings", {"time_zone": "Asia/Kolkata"})])
@pytest.mark.parametrize("token", [None, "", "wrong-token", "é"], ids=["missing", "empty", "wrong", "non-ascii"])
def test_a_post_without_the_right_csrf_token_is_403(client, path, data, token):
    sign_in(client, zone=None)
    if token is not None:
        data = {**data, "csrf_token": token}
    r = client.post(path, data=data)
    assert r.status_code == 403 and "nothing was changed" in r.text
    assert session_of(client).get(web.USER) == only_user().id  # still signed in
    assert only_user().time_zone is None


def test_a_signed_out_post_is_403(client):
    assert client.post("/sign-out").status_code == 403
    assert client.post("/settings", data={"time_zone": "UTC", "csrf_token": "x"}).status_code == 403


def test_another_sessions_token_is_refused(web_client):
    first, second = web_client(), web_client()
    sign_in(first)
    sign_in(second)
    r = second.post("/settings", data={"time_zone": "UTC", "csrf_token": session_of(first)["csrf"]})
    assert r.status_code == 403


def test_form_expired_keeps_the_signed_in_frame_and_a_database_outage_there_is_not_a_500(client, monkeypatch):
    """The refusal looks the person up first, inside the database guard: signed in, the four tabs, none
    current; signed out, the signed-out header; the database down, the not-set-up page."""
    out = client.post("/settings", data={"time_zone": "UTC"})
    assert out.status_code == 403 and 'class="top-out"' in out.text and 'class="tabs"' not in out.text
    sign_in(client)
    r = client.post("/settings", data={"time_zone": "UTC"})
    assert r.status_code == 403 and "Form expired" in r.text
    assert '<nav class="tabs"' in r.text and 'class="top-out"' not in r.text and 'aria-current' not in r.text

    def down(user_id):
        raise OperationalError("SELECT 1", {}, Exception("unable to open database file"))

    monkeypatch.setattr(web, "_load_user", down)
    r = client.post("/settings", data={"time_zone": "UTC"})
    assert r.status_code == 503 and "cannot reach its database" in r.text


def test_every_non_get_web_route_checks_the_token(client):
    sign_in(client)
    posting = [r for r in web.routes(settings(**WEB)) if getattr(r, "methods", None) and "POST" in r.methods]
    assert {r.path for r in posting} == {
        "/sign-out", "/settings", "/settings/claude-can", "/settings/delete-confirm",  # 2026-12-15, delete by link
        "/day/{date}/weigh-in", "/day/{date}/measurement",
        "/entries/{kind}/{entry_id}/edit", "/entries/{kind}/{entry_id}/delete", "/entries/{kind}/{entry_id}/restore",
        "/day/{date}/food", "/day/{date}/cardio", "/foods", "/foods/{food_id}/edit", "/foods/{food_id}/delete",
        "/foods/{food_id}/restore", "/settings/targets", "/entries/food_entry/{entry_id}/confirm",
        "/goals", "/goals/{goal_id}/status", "/settings/export",
        "/settings/delete", "/routines/{routine_id}/delete", "/routines/{routine_id}/restore",  # routines.md R15
        "/routines/program/{program_id}/delete", "/routines/program/{program_id}/restore",  # C5c, decision 19
        "/owner/accounts/status",  # owner-accounts.md, decision 2
        "/owner/feedback/delete",  # owner-pages.md
        "/consent", "/settings/stop-assistant", "/settings/stop-health",  # consent-and-policy.md
        "/settings/context", "/settings/climbing", "/settings/import", "/settings/exercises",  # docs/rebirth.md
        "/settings/weigh-in-confirm",
        "/day/{date}/sets"}  # figures-phase-1.md 1i
    filled = {"{date}": "2026-11-09", "{kind}": "bodyweight", "{entry_id}": "1", "{food_id}": "1", "{goal_id}": "1",
              "{routine_id}": "1", "{program_id}": "1"}
    for route in posting:
        path = route.path
        for marker, value in filled.items():
            path = path.replace(marker, value)
        for data in ({}, {"csrf_token": "wrong"}):
            assert client.post(route.path, data=data).status_code == 403, route.path
            assert client.post(path, data=data).status_code == 403, path


# ---------------------------------------------------------------- sign-out

def test_sign_out_clears_the_session_and_ends_the_provider_session(client):
    sign_in(client)
    r = client.post("/sign-out", data={"csrf_token": csrf_of(client)})
    assert r.status_code == 303
    assert r.headers["location"] == "https://provider.example/logout?session_id=session_01ABC"
    assert session_of(client) == {}
    assert client.get("/settings").status_code == 303


def test_sign_out_without_a_provider_session_goes_home(client, seam):
    seam.identity = web_auth.Identity("user_01WEB", None, None, None)
    sign_in(client)
    r = client.post("/sign-out", data={"csrf_token": csrf_of(client)})
    assert r.status_code == 303 and r.headers["location"] == SITE + "/"
    assert client.get("/settings").headers["location"] == SITE + "/sign-in"


# ---------------------------------------------------------------- time zone

def test_the_time_zone_form_sets_a_valid_zone(client):
    sign_in(client)
    r = client.post("/settings", data={"time_zone": "Asia/Kolkata", "card": "zone", "csrf_token": csrf_of(client)})
    assert r.status_code == 303 and r.headers["location"] == SITE + "/settings?saved=time_zone#zone"
    assert only_user().time_zone == "Asia/Kolkata"
    page = client.get(r.headers["location"]).text
    assert "Time zone saved." in page and "Asia/Kolkata" in page


def test_the_time_zone_form_refuses_a_bad_zone_in_its_own_words(client):
    sign_in(client, zone=None)
    r = client.post("/settings", data={"time_zone": "Mars/Olympus<b>", "csrf_token": csrf_of(client)})
    assert r.status_code == 400
    assert "That time zone was not recognised, so nothing was changed." in r.text
    assert "Choose your time zone from the list." in r.text
    assert "IANA" not in r.text and "worked out from the city" not in r.text  # the service's text is for Claude
    assert "Olympus" not in r.text  # what was sent is not repeated
    assert only_user().time_zone is None


@pytest.mark.parametrize("sent", ["Kolkata", "EST", "", "x" * 100, "Asia/Kolkata\u0000"])
def test_every_refusal_reads_the_same_on_the_page(client, sent):
    sign_in(client)
    r = set_zone(client, sent)
    # Nothing chosen has its own line (rev_b16 section 4): the person chose no zone that could go unrecognised.
    line = web.ZONE_ERROR_EMPTY if sent == "" else "That time zone was not recognised"
    assert r.status_code == 400 and line in r.text
    assert sent != "" or "That time zone was not recognised" not in r.text
    assert "Closest zone" not in r.text and "Shorten" not in r.text


def test_the_web_stores_a_zone_through_the_one_write_path(client, monkeypatch):
    sign_in(client)
    token = csrf_of(client)
    calls = []
    real = services.update_settings
    monkeypatch.setattr(services, "update_settings", lambda *args: calls.append(args) or real(*args))
    client.post("/settings", data={"time_zone": "Asia/Calcutta", "csrf_token": token})
    assert calls == [(only_user().id, {"time_zone": "Asia/Calcutta"}, "web")]
    assert only_user().time_zone == "Asia/Kolkata"


def test_the_same_zone_again_is_a_success(client):
    sign_in(client)
    set_zone(client, "Europe/London")
    r = set_zone(client, "europe/london")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/settings?saved=unchanged#zone"
    assert only_user().time_zone == "Europe/London"
    assert 'class="ok' not in client.get(r.headers["location"]).text  # nothing changed, so nothing says saved


# ---------------------------------------------------------------- failing closed

def test_without_the_provider_values_the_web_says_not_set_up_and_mcp_still_works(provider, seam):
    with TestClient(create_app(settings(), fetch=provider.fetch), base_url=SITE, follow_redirects=False) as client:
        home = client.get("/")
        assert home.status_code == 200 and "not set up" in home.text and RESOURCE in home.text
        for method, path in (("GET", "/sign-in"), ("GET", "/auth/callback"), ("GET", "/settings")):
            r = client.request(method, path, params={"code": CODE, "state": "x"})
            assert r.status_code == 503 and "not set up" in r.text and "WORKOS_API_KEY" in r.text
            assert "set-cookie" not in r.headers
        assert client.post("/sign-out").status_code == 403
        assert seam.states == [] and seam.codes == []
        r = rpc(client, "initialize")
        assert r.status_code == 401 and "resource_metadata=" in r.headers["www-authenticate"]


@pytest.mark.parametrize("overrides", [{"workos_api_key": None}, {"workos_client_id": None}])
def test_half_the_provider_values_is_not_set_up(web_client, overrides):
    client = web_client(**overrides)
    assert client.get("/sign-in").status_code == 503


def test_a_short_session_secret_keeps_web_sign_in_off(web_client, logs):
    weak = "short-secret-under-32"
    client = web_client(session_secret=weak)
    r = client.get("/sign-in")
    assert r.status_code == 503 and "SESSION_SECRET is too short" in r.text
    assert "SESSION_SECRET is too short" in logs.text
    assert weak not in r.text and weak not in logs.text
    assert web.problem(settings(**{**WEB, "session_secret": "s" * 32})) is None


def test_no_session_key_keeps_web_sign_in_off(monkeypatch):
    monkeypatch.setattr(Settings, "session_key", property(lambda self: None))
    assert web.problem(settings(**WEB)) == "There is no key to sign the session cookie with."


def test_without_the_mcp_settings_the_web_says_so_too(provider, seam):
    unconfigured = Settings(None, None, database_url=settings().database_url, **WEB)
    with TestClient(create_app(unconfigured, fetch=provider.fetch), base_url=SITE, follow_redirects=False) as client:
        home = client.get("/")
        assert home.status_code == 200 and "address is not set up" in home.text
        assert client.get("/sign-in").status_code == 503
        assert client.get("/health").text == "OK"
        assert client.post("/mcp").status_code == 503


def test_health_and_signed_out_pages_never_touch_the_database(provider, seam):
    missing = TEST_DIR / "absent" / "none.db"
    app = create_app(settings(**WEB), fetch=provider.fetch)
    try:
        with TestClient(app, base_url=SITE, follow_redirects=False) as client:
            # The start itself asks the database whether its stores fit; from here on there is none to ask.
            config.use_settings(dataclasses.replace(config.get_settings(), database_url=f"sqlite:///{missing.as_posix()}"))
            assert client.get("/health").text == "OK"
            assert client.get("/").status_code == 200
            assert client.get("/settings").status_code == 303
            assert client.get("/sign-in").status_code == 200
    finally:
        db.dispose()
    assert not missing.parent.exists()


@pytest.mark.parametrize("error", [
    OperationalError("SELECT 1", {}, Exception("unable to open database file")),
    InterfaceError("SELECT 1", {}, Exception("connection closed")),
    db.DatabaseNotConfigured("DATABASE_URL is not set."),
], ids=["operational", "interface", "not configured"])
def test_a_missing_database_shows_the_not_set_up_page(client, monkeypatch, logs, error):
    def down(*args, **kwargs):
        raise error

    monkeypatch.setattr(users, "find_user", down)
    r = sign_in(client)
    assert r.status_code == 503 and "cannot reach its database" in r.text
    assert "unable to open" not in r.text and "connection closed" not in r.text
    # Logged with its type and frames, never its message (security-edge.md, decision 2).
    assert type(error).__name__ in logs.text and re.search(r"^  .+:\d+ in \w+$", logs.text, re.M)
    assert "unable to open" not in logs.text and "connection closed" not in logs.text
    assert "DATABASE_URL is not set" not in logs.text and "Traceback" not in logs.text


def test_any_other_error_is_a_500_not_the_database_page(web_client, monkeypatch):
    client = web_client(raise_server_exceptions=False)
    sign_in(client)

    def bug(*args, **kwargs):
        raise AttributeError("a real bug")

    monkeypatch.setattr(services, "update_settings", bug)
    r = client.post("/settings", data={"time_zone": "UTC", "csrf_token": csrf_of(client)})
    assert r.status_code == 500 and "cannot reach its database" not in r.text


def test_a_failing_statement_never_shows_its_bound_values():
    with pytest.raises(OperationalError) as caught:
        with db.get_engine().connect() as connection:
            connection.execute(text("SELECT * FROM no_such_table WHERE email = :email"),
                               {"email": "marker-person@example.com"})
    assert "no_such_table" in str(caught.value)
    assert "marker-person@example.com" not in str(caught.value)


# ---------------------------------------------------------------- what pages show and send

def test_no_page_renders_a_secret(web_client, seam):
    client = web_client(session_secret=SESSION_SECRET)
    derived = dataclasses.replace(settings(**WEB), session_secret=None).session_key  # the key a site without one has
    keys = (API_KEY, SESSION_SECRET, settings(**WEB).session_key, derived)
    texts = [client.get("/").text, client.get("/sign-in/go").headers["location"]]
    sign_in(client)
    texts += [client.get("/").text, client.get("/settings").text,
              client.post("/settings", data={"time_zone": "Nowhere", "csrf_token": csrf_of(client)}).text,
              client.post("/settings", data={"time_zone": "UTC"}).text]
    client.cookies.clear()
    seam.fail = True
    texts.append(sign_in(client).text)
    for text in texts:
        for key in keys:
            assert key not in text


def test_https_pages_send_hsts(client):
    for r in (client.get("/"), client.get("/settings"), client.get("/static/style.css")):
        assert r.headers["strict-transport-security"] == "max-age=31536000"


def test_plain_http_pages_do_not_send_hsts(web_client):
    client = web_client(base_url="http://localhost:8000", mcp_resource_url="http://localhost:8000/mcp")
    for r in (client.get("/"), client.get("/settings"), client.get("/static/style.css")):
        assert "strict-transport-security" not in r.headers


def test_pages_carry_security_headers_and_no_store(client):
    responses = [client.get("/"), client.get("/settings"), client.get("/sign-in")]
    sign_in(client)
    responses += [client.get("/settings"), client.post("/sign-out")]
    for r in responses:
        assert r.headers["x-frame-options"] == "DENY"
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
        assert r.headers["cache-control"] == "no-store"


def test_the_stylesheet_is_served(client):
    r = client.get("/static/style.css")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/css")
    assert r.headers["x-content-type-options"] == "nosniff"


def test_static_files_are_cached_for_an_hour_and_pages_never(client):
    """Stage 6, section H: /static gains one cache line; pages keep no-store; nothing else changes."""
    static = [client.get(path) for path in ("/static/style.css", "/static/time-zone.js", "/static/icons/today.svg")]
    pages = [client.get("/"), client.get("/sign-in")]
    sign_in(client)
    pages += [client.get("/settings"), client.get("/today")]
    for r in static:
        assert r.status_code == 200 and r.headers["cache-control"] == "public, max-age=3600"
    for r in pages:
        assert r.headers["cache-control"] == "no-store"
    for r in static + pages:
        assert r.headers["content-security-policy"] == (TABS_CSP if r is pages[2] else web.PAGE_HEADERS["Content-Security-Policy"])
        assert (r.headers["x-frame-options"], r.headers["x-content-type-options"], r.headers["referrer-policy"]) == \
            ("DENY", "nosniff", "no-referrer")


def test_the_stylesheet_link_carries_the_files_content_version(client):
    sign_in(client)
    looks = {"static/site/signed-in.css": ("/settings", "/progress"), "static/style.css": ("/foods",)}
    for sheet, paths in looks.items():  # a public page's own: test_site.py
        version = hashlib.sha256((web.HERE / sheet).read_bytes()).hexdigest()[:12]
        for path in paths:
            page = client.get(path).text
            assert re.findall(r'<link rel="stylesheet" href="([^"]*)">', page) == [f"/{sheet}?v={version}"], path
        r = client.get(f"/{sheet}?v={version}")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/css")


def test_the_stylesheet_version_follows_its_bytes(tmp_path):
    one, two = tmp_path / "one.css", tmp_path / "two.css"
    one.write_bytes(b"a { color: var(--text); }\n")
    two.write_bytes(b"a { color: var(--text-2); }\n")
    assert web.style_version(one) != web.style_version(two)
    assert web.style_version(one) == hashlib.sha256(one.read_bytes()).hexdigest()[:12]
    assert re.fullmatch(r"[0-9a-f]{12}", web.style_version())


def test_a_missing_stylesheet_stops_nothing(tmp_path, monkeypatch):
    """Without the file the link goes plain, with no query, and the app still builds its pages."""
    missing = tmp_path / "gone.css"
    assert web.style_version(missing) is None and web.style_href(missing) == "/static/style.css"
    assert web.style_href() == f"/static/style.css?v={web.style_version()}"
    monkeypatch.setattr(web, "STYLESHEET", missing)
    monkeypatch.setattr(web.style_href, "__defaults__", (missing,))
    assert web._environment().globals["style_href"] == "/static/style.css"


def test_names_from_the_provider_are_escaped(client, seam):
    seam.identity = web_auth.Identity("user_01WEB", "a@example.com", "<script>alert(1)</script>", None)
    sign_in(client)
    page = client.get("/settings").text
    assert "<script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page


# ---------------------------------------------------------------- the real seam, offline

def test_the_sign_in_address_carries_state_client_id_and_the_callback(app_settings):
    from app import config

    config.use_settings(settings(**WEB))
    url = urlparse(web_auth.sign_in_url("state-123"))
    query = parse_qs(url.query)
    assert (url.scheme, url.netloc, url.path) == ("https", "api.workos.com", "/user_management/authorize")
    assert query == {"provider": ["authkit"], "state": ["state-123"], "redirect_uri": [SITE + "/auth/callback"],
                     "response_type": ["code"], "client_id": [CLIENT]}
    assert API_KEY not in web_auth.sign_in_url("x")


def test_the_sign_out_address_returns_home(app_settings):
    from app import config

    config.use_settings(settings(**WEB))
    url = urlparse(web_auth.sign_out_url("session_01"))
    assert url.path == "/user_management/sessions/logout"
    assert parse_qs(url.query) == {"session_id": ["session_01"], "return_to": [SITE + "/"]}


class FakeUser:
    id = "user_01REAL"
    email = "r@example.com"
    name = None
    first_name = "Ravi"
    last_name = "Real"


class FakeWorkOS:
    """Stands in for the provider's async client: records what it was built with and the code."""
    built: list[dict] = []
    codes: list[str] = []
    closed = 0

    def __init__(self, **values):
        FakeWorkOS.built.append(values)
        self.user_management = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        FakeWorkOS.closed += 1

    async def authenticate_with_code(self, *, code):
        FakeWorkOS.codes.append(code)

        class Result:
            user = FakeUser()
            access_token = jwt.encode({"sid": "session_01REAL", "sub": "user_01REAL"},
                                      "a-test-signing-key-of-thirty-two-bytes", algorithm="HS256")
            refresh_token = "refresh-never-kept"

        return Result()


def test_exchange_returns_the_identity_and_drops_the_tokens(monkeypatch, app_settings):
    from app import config

    config.use_settings(settings(**WEB))
    FakeWorkOS.built, FakeWorkOS.codes, FakeWorkOS.closed = [], [], 0
    monkeypatch.setattr(web_auth, "AsyncWorkOSClient", FakeWorkOS)
    identity = asyncio.run(web_auth.exchange("code-real"))
    assert identity == web_auth.Identity("user_01REAL", "r@example.com", "Ravi Real", "session_01REAL")
    assert FakeWorkOS.codes == ["code-real"] and FakeWorkOS.closed == 1
    [values] = FakeWorkOS.built
    assert values["api_key"] == API_KEY and values["client_id"] == CLIENT
    assert values["request_timeout"] == 10 and values["max_retries"] == 0


def test_exchange_failure_is_logged_by_type_only(monkeypatch, logs):
    async def broken(code):
        raise ValueError(f"provider said no to {code}")

    monkeypatch.setattr(web_auth, "_authenticate", broken)
    with pytest.raises(web_auth.SignInFailed):
        asyncio.run(web_auth.exchange("code-secret-9"))
    assert "ValueError" in logs.text and "code-secret-9" not in logs.text


def test_exchange_has_a_time_limit(monkeypatch, logs):
    async def slow(code):
        await asyncio.sleep(5)

    monkeypatch.setattr(web_auth, "_authenticate", slow)
    monkeypatch.setattr(web_auth, "EXCHANGE_SECONDS", 0.05)
    with pytest.raises(web_auth.SignInFailed):
        asyncio.run(web_auth.exchange("code"))
    assert "TimeoutError" in logs.text


def test_the_access_log_never_shows_a_query_string(client, logs):
    import logging

    access = logging.getLogger("uvicorn.access")
    access.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", f"/auth/callback?code={CODE}&state=s1",
                "1.1", 400)
    access.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", "/settings", "1.1", 303)
    assert CODE not in logs.text and "state=s1" not in logs.text
    assert '"GET /auth/callback HTTP/1.1" 400' in logs.text and '"GET /settings HTTP/1.1" 303' in logs.text


# ---------------------------------------------------------------- no link is a dead end

SAMPLE_PARAMS = {"day": {"date": "2026-11-09"}, "progress_lift": {"lift": "Back Squat"}}


def addresses() -> dict[str, str]:
    """Every page links.py can name, as a path. A name with parameters and no sample here fails."""
    return {name: urlparse(links.page(name, **SAMPLE_PARAMS.get(name, {}))).path for name in links.NAMES}


def test_every_link_spotter_hands_out_has_a_page(web_client):
    from .test_policy_pages import FILLED
    client = web_client(**FILLED)
    paths = addresses()
    assert set(paths) == set(links.NAMES)
    for name, path in paths.items():  # signed out
        r = client.get(path)
        if name in ("home", "hi_there", "setup", "sign_in", "privacy", "health_data", "terms"):
            assert r.status_code == 200, name
        else:  # consent too: with no one held and no one signed in, it signs in first
            assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in", name
    sign_in(client)
    for name, path in paths.items():  # signed in
        r = client.get(path)
        if name == "sign_in":
            assert r.status_code == 303, name
        elif name == "today":  # Today is the day page for today
            assert r.status_code == 303 and r.headers["location"].startswith(SITE + "/day/"), name
            assert client.get(r.headers["location"]).status_code == 200
        else:
            assert r.status_code == 200, name


def test_placeholder_pages_say_not_built_yet_and_never_echo_the_address(client):
    sign_in(client)
    for name in web.PLACEHOLDERS:
        r = client.get(addresses()[name])
        assert "not built yet" in r.text and "ask your assistant to read your numbers back" in r.text
        assert "2026-11-09" not in r.text and "back-squat" not in r.text.lower()
    r = client.get("/day/<script>x</script>")
    assert "<script>x" not in r.text


def test_the_placeholder_list_names_only_pages_links_knows(client):
    assert set(web.PLACEHOLDERS) <= set(links.NAMES)


# ---------------------------------------------------------------- the time zone finds itself

AUTO_FORM = 'id="auto-time-zone"'
SCRIPT_TAG = '<script src="/static/time-zone.js"></script>'
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
       "base-uri 'none'; frame-ancestors 'none'")
TABS_CSP = f"{CSP}; connect-src 'self'"  # Today, Progress, Goals and Settings, which ask for one another (signed-in-look.md, 22)


def options(page: str) -> list[tuple[str, bool]]:
    """(value, selected) for every <option> in the page."""
    return [(value, bool(selected)) for value, selected in
            re.findall(r'<option value="([^"]*)"( selected)?>', page)]


def set_zone(client: TestClient, zone: str):
    """The Time zone card's form, posted with its own field."""
    return client.post("/settings", data={"time_zone": zone, "card": "zone", "csrf_token": csrf_of(client)})


def test_a_person_with_no_zone_gets_the_hidden_form_and_the_script_on_every_page(client):
    sign_in(client, zone=None)
    token = session_of(client)["csrf"]
    for path in ("/", "/settings", "/goals", "/day/2026-11-09"):
        page = client.get(path).text
        assert 'data-time-zone="missing"' in page and AUTO_FORM in page and SCRIPT_TAG in page, path
        form = re.search(r'<form id="auto-time-zone" method="post" action="/settings" hidden>(.*?)</form>',
                         page, re.S).group(1)
        assert f'name="csrf_token" value="{token}"' in form
        assert '<input type="hidden" name="time_zone" value="">' in form
        assert f'<input type="hidden" name="next" value="{path}">' in form  # the page to come back to


def test_a_person_with_a_zone_gets_neither(client):
    sign_in(client)
    set_zone(client, "Asia/Kolkata")
    for path in ("/", "/settings", "/goals"):
        page = client.get(path).text
        assert "data-time-zone" not in page and AUTO_FORM not in page and "time-zone.js" not in page, path


def test_signed_out_pages_carry_no_script(client):
    for page in (client.get("/").text, client.get("/sign-in").text):
        assert "time-zone.js" not in page and AUTO_FORM not in page
    assert "<script" not in page  # the sign-in page has none at all


def test_the_script_is_served_as_javascript_with_the_usual_headers(client):
    r = client.get("/static/time-zone.js")
    assert r.status_code == 200
    assert r.headers["content-type"].split(";")[0] in ("text/javascript", "application/javascript")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["strict-transport-security"] == "max-age=31536000"
    assert "Intl.DateTimeFormat().resolvedOptions().timeZone" in r.text
    assert "sessionStorage" in r.text and "form.submit()" in r.text


def test_no_page_has_an_inline_script(client):
    pages = [client.get("/").text]
    sign_in(client)
    pages += [client.get(p).text for p in ("/", "/settings", "/goals")]
    pages.append(set_zone(client, "Not/AZone").text)
    for page in pages:
        for attributes, body in re.findall(r"<script([^>]*)>(.*?)</script>", page, re.S):
            assert re.fullmatch(r'(?: type="module")? src="/static/(?:time-zone\.js"|site/[a-z]+\.js\?v=[0-9a-f]{12}"(?: defer)?)', attributes) and body == ""
        assert re.search(r"<[^>]+\son[a-z]+\s*=", page, re.I) is None  # no inline event handlers


def test_the_content_security_policy_is_exact(client):
    responses = [client.get("/"), client.get("/sign-in")]
    sign_in(client)
    responses += [client.get("/settings"), client.get("/goals")]
    for r in responses:
        assert r.headers["content-security-policy"] == (TABS_CSP if any(r is one for one in responses[2:]) else CSP)


def board():
    """tests/signed_in.py, which reads the 4 signed-in pages: a panel by its name, a row by its own. Read late, since it
    imports test_pages_text, which imports this file."""
    from . import signed_in  # noqa: PLC0415

    return signed_in


def zone_row(page: str) -> tuple[str, list[tuple[str, str]]]:
    """Settings' Time zone row: what it says while closed, and each label in it as (the field it is for, its words)."""
    row = board().row(page, "Time zone")
    return board().rows(page)["Time zone"], [(n.attrs["for"], board().text(n)) for n in row.find_all("label")]


@pytest.mark.parametrize("browser_zone, stored, city", [
    ("Asia/Kolkata", "Asia/Kolkata", "Kolkata"),
    ("Asia/Calcutta", "Asia/Kolkata", "Kolkata"),  # what some browsers still report for India: stored as its current name
    ("Europe/Kiev", "Europe/Kyiv", "Kyiv"),
    ("Europe/Oslo", "Europe/Oslo", "Oslo"),  # a country's own zone is never rewritten to another city
    ("America/Argentina/Buenos_Aires", "America/Argentina/Buenos_Aires", "Buenos Aires"),
])
def test_the_browsers_zone_is_saved_like_any_other(client, browser_zone, stored, city):
    sign_in(client)
    r = set_zone(client, browser_zone)
    assert r.status_code == 303 and r.headers["location"] == SITE + "/settings?saved=time_zone#zone"
    assert only_user().time_zone == stored
    page = client.get(r.headers["location"]).text
    assert [value for value, selected in options(page) if selected] == [stored]
    assert zone_row(page) == (city, [("time-zone", "Your time zone")])
    assert "from your browser or from Claude" not in page


@pytest.mark.parametrize("junk", ["", "Mars/Olympus", "EST", "GMT", "Etc/GMT+5", "Kolkata", "<b>x</b>"])
def test_a_junk_zone_is_not_saved_and_the_list_is_shown(client, junk):
    sign_in(client, zone=None)
    r = set_zone(client, junk)
    assert r.status_code == 400 and only_user().time_zone is None
    assert 'class="error"' in r.text and "<b>x</b>" not in r.text
    assert '<select id="time-zone" name="time_zone" aria-invalid="true" aria-describedby="time-zone-error">' in r.text
    assert options(r.text)[0] == ("", True) and len(options(r.text)) > 400


def test_a_refused_browser_value_is_not_retried_by_the_server(client):
    sign_in(client, zone=None)
    set_zone(client, "Not/AZone")
    assert only_user().time_zone is None  # the page still offers the script; its flag stops a second try


def test_settings_offers_a_list_with_the_current_zone_selected_and_no_typing(client):
    sign_in(client)
    set_zone(client, "Europe/London")
    page = client.get("/settings").text
    assert '<select id="time-zone" name="time_zone">' in page
    assert re.search(r'<input[^>]*name="time_zone"', page) is None  # no free-text field, no hidden one
    assert "list=" not in page and "datalist" not in page and "as a name such as" not in page
    assert [value for value, selected in options(page) if selected] == ["Europe/London"]
    assert ("", False) not in options(page)
    assert zone_row(page) == ("London", [("time-zone", "Your time zone")])


def test_with_no_zone_settings_says_utc_and_asks_for_a_choice(client):
    sign_in(client, zone=None)
    page = client.get("/settings").text
    assert zone_row(page) == ("Not chosen yet", [("time-zone", "None yet, so today is counted in UTC")])
    assert '<option value="" selected>Choose your time zone</option>' in page
    assert options(page)[0] == ("", True) and sum(selected for _, selected in options(page)) == 1


def test_every_option_is_a_zone_the_server_accepts(client):
    sign_in(client)
    values = [value for value, _ in options(client.get("/settings").text) if value]
    assert len(values) == len(set(values)) > 400
    assert set(values) <= users._zone_names()  # every one is a name the zone database holds
    assert {"Asia/Kolkata", "Europe/Oslo", "America/New_York", "UTC"} <= set(values)
    assert "Asia/Calcutta" not in values and "US/Eastern" not in values  # obsolete aliases left out
    for zone in (values[0], values[-1], "UTC"):
        assert set_zone(client, zone).status_code == 303 and only_user().time_zone == zone


def test_the_list_is_grouped_by_region_then_city(client):
    sign_in(client)
    page = client.get("/settings").text
    regions = re.findall(r'<optgroup label="([^"]+)">', page)
    assert regions[:2] == ["Africa", "America"] and regions[-1] == "Other"
    assert regions[:-1] == sorted(regions[:-1])
    europe = re.search(r'<optgroup label="Europe">(.*?)</optgroup>', page, re.S).group(1)
    labels = re.findall(r">([^<]+)</option>", europe)
    assert labels == sorted(labels) and "London" in labels


def test_every_option_survives_the_one_zone_check_unchanged(client):
    sign_in(client)
    values = [value for value, _ in options(client.get("/settings").text) if value]
    assert len(values) > 400 and all(users.canonical_zone(value) == value for value in values)


def test_the_form_is_forgiven_on_the_web_too(client):
    sign_in(client)
    assert set_zone(client, "  america/new york ").status_code == 303
    assert only_user().time_zone == "America/New_York"


def test_without_the_zone_table_every_accepted_name_is_offered(monkeypatch):
    monkeypatch.setattr(users, "_tz_file", lambda name: None)
    users._zone_tables.cache_clear()
    web.zone_groups.cache_clear()
    try:
        names = web.zone_names()
        assert len(names) > 500 and "Asia/Calcutta" in names and "EST" not in names
        assert all(users.canonical_zone(name) == name for name in names)
    finally:
        users._zone_tables.cache_clear()
        web.zone_groups.cache_clear()


def test_a_saved_name_the_list_lacks_is_still_shown_selected():
    groups, selected = web.zone_choices("Etc/GMT+5")
    assert selected == "Etc/GMT+5" and groups[0][0] == "Saved"


def test_an_old_name_already_stored_selects_its_current_entry():
    groups, selected = web.zone_choices("Asia/Calcutta")
    assert selected == "Asia/Kolkata" and groups[0][0] != "Saved"


# ---------------------------------------------------------------- the script's guards, held by reading it

def script_source() -> str:
    """time-zone.js without its comments, so a guard named in a comment does not count."""
    text = (web.HERE / "static" / "time-zone.js").read_text(encoding="utf-8")
    return "\n".join(line.split("//", 1)[0] for line in text.splitlines())


def test_the_script_keeps_its_guards():
    js = script_source()
    send = js.index("form.submit()")
    # exactly one way out to the server, and no other request of any kind
    assert js.count("submit(") == 1 and js.count(".submit") == 1
    for other in ("fetch", "XMLHttpRequest", "sendBeacon", "location", "requestSubmit", "setTimeout", "reload"):
        assert other not in js, other
    # it acts only on a page that says the zone is missing
    marker = re.search(r'if \(!form \|\| document\.body\.getAttribute\("data-time-zone"\) !== "missing"\) return;', js)
    assert marker and marker.start() < send
    # no zone from the browser: nothing sent
    no_zone = re.search(r'if \(typeof zone !== "string" \|\| zone === ""\) return;', js)
    assert no_zone and no_zone.start() < send
    # once per browser session: the flag is read, and returns, before anything is sent ...
    tried = re.search(r'if \(window\.sessionStorage\.getItem\("spotter-time-zone-tried"\)\) return;', js)
    assert tried and tried.start() < send
    # ... and is set before the form is sent
    flag = js.index('window.sessionStorage.setItem("spotter-time-zone-tried", "1");')
    assert tried.start() < flag < send
    # a storage call that fails returns without sending
    guarded = re.search(r"try \{([^{}]*)\} catch \(e\) \{ return; \}", js[tried.start() - 20:send])
    assert guarded and "getItem" in guarded.group(1) and "setItem" in guarded.group(1)


def test_the_offered_list_has_no_old_names(client):
    sign_in(client)
    values = [value for value, _ in options(client.get("/settings").text) if value]
    assert all(users.canonical_zone(value) == value for value in values)
    assert not {"US/Eastern", "Asia/Calcutta", "Europe/Kiev", "Pacific/Truk"} & set(values)
    assert "UTC" in values


def test_with_no_zone_data_settings_still_offers_utc(client, monkeypatch):
    sign_in(client, zone=None)
    monkeypatch.setattr(users, "_zone_names", lambda: frozenset())
    monkeypatch.setattr(users, "_tz_file", lambda name: None)
    users._zone_tables.cache_clear()
    web.zone_groups.cache_clear()
    try:
        page = client.get("/settings").text
        assert [value for value, _ in options(page)] == ["", "UTC"]
        assert set_zone(client, "UTC").status_code == 303 and only_user().time_zone == "UTC"
    finally:
        users._zone_tables.cache_clear()
        web.zone_groups.cache_clear()


# ================================================================ stage 3: the pages a person uses

def me() -> User:
    return only_user() if user_count() == 1 else None


def today_of(user: User):
    with db.session_scope() as session:
        return users.today_for(session.get(User, user.id))


def stock(user: User) -> dict:
    """One of each, through the services Claude uses: two Back Squat sessions (the second sets new bests),
    two weigh-ins (yesterday's and today's), three measurements today."""
    today = today_of(user)
    yesterday = (today - timedelta(days=1)).isoformat()
    squat = lambda kg: [{"exercise": "Back Squat", "weight_kg": kg, "reps": 5}] * 3  # noqa: E731
    first = services.log_lifts(user.id, {"date": yesterday, "sets": squat(60)}, "claude")
    second = services.log_lifts(user.id, {"sets": squat(65), "notes": "felt strong"}, "claude")
    old_weight = services.log_bodyweight(user.id, {"kg": "78.9", "date": yesterday}, "claude")
    weight = services.log_bodyweight(user.id, {"kg": "78.4"}, "claude")
    measured = [services.log_measurement(user.id, {"kind": kind, "value": value}, "claude")
                for kind, value in (("waist", "84.5"), ("steps", "9500"), ("sleep_hours", "7.25"))]
    for result in (first, second, old_weight, weight, *measured):
        assert "error" not in result, result
    return {"today": today, "yesterday": yesterday, "session": second["id"], "old_session": first["id"],
            "weigh_in": weight["id"], "old_weigh_in": old_weight["id"],
            "measurements": [m["id"] for m in measured]}


@pytest.fixture
def stocked(client):
    sign_in(client)
    return stock(only_user())


def day_of(client, on) -> str:
    r = client.get(f"/day/{on}")
    assert r.status_code == 200, r.text
    return r.text


def h1_text(page: str) -> tuple[str, str | None]:
    """The head of a day's page as it is read: its h1, and the date beside it when the h1 is not the date."""
    head = board().main(page).elements()[0]
    beside = [board().text(n) for n in head.find_all("em")]
    return board().text(head.find_all("h1")[0]), beside[0] if beside else None


def rows(model, user_id: int) -> list:
    with db.session_scope() as session:
        return list(session.scalars(select(model).where(model.user_id == user_id).order_by(model.id)))


def calls(user_id: int) -> list[tuple[str, bool, str | None]]:
    with db.session_scope() as session:
        return [(c.function, c.ok, c.error_code) for c in
                session.scalars(select(CallLog).where(CallLog.user_id == user_id).order_by(CallLog.id))]


def post(client, path: str, **data):
    return client.post(path, data={**data, "csrf_token": session_of(client)["csrf"]})


# The kind a page's address changes, where the address does not say it.
def hidden_fields(form: str) -> dict[str, str]:
    """What a form drawn on a page sends with no field of its own to fill in: its hidden inputs."""
    return dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)">', form))


CHANGED_KINDS = {"foods": "saved_food", "routines": "routine", "routines/program": "program"}


def post_as_drawn(client, path: str, **data):
    """post, for the form of an entry's page or strip just drawn: it sends the entry's revision as it stands, which the
    page puts in every form that changes one (rebirth.md: a switched entry). An address with no entry sends none."""
    named = re.fullmatch(r"/(.+)/(\d+)/[a-z]+", path)
    if named is None:
        return post(client, path, **data)
    kind = CHANGED_KINDS.get(named[1]) or named[1].removeprefix("entries/")
    return post(client, path, **{"revision": revision_of(kind, int(named[2])), **data})


# ---------------------------------------------------------------- Today, and a person with no entries

@pytest.mark.parametrize("utc, local_day", [
    (datetime(2026, 11, 9, 18, 29, 59, tzinfo=timezone.utc), "2026-11-09"),  # 23:59:59 in Kolkata
    (datetime(2026, 11, 9, 18, 30, 0, tzinfo=timezone.utc), "2026-11-10"),   # midnight in Kolkata
])
def test_today_goes_to_the_day_in_the_persons_own_zone(client, monkeypatch, utc, local_day):
    sign_in(client)
    services.update_settings(only_user().id, {"time_zone": "Asia/Kolkata"}, "web")
    monkeypatch.setattr(db, "utcnow", lambda: utc)
    r = client.get("/today")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/day/" + local_day


def test_signed_out_every_new_page_goes_to_sign_in(client):
    for path in ("/today", "/day/2026-11-09", "/progress", "/progress/back-squat",
                 "/entries/bodyweight/1/edit"):
        r = client.get(path)
        assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in", path


def not_logged(page: str) -> tuple[str, str] | None:
    """What the row More says is not logged: its heading and its line. None when it names nothing."""
    more = board().row(page, "More")
    head = board().text(more.find_all("h3")[0])
    return None if head == "Add by hand" else (head, board().text(more.find_all("p", "note")[0]))


def eaten_of(page: str) -> dict:
    """A day's food as it is read: the panel's name, its figure, the lines under it, what the dial says is left, each
    macro's row, and the lines below them. A new account's page has no such panel."""
    [food] = [s for s in board().main(page).find_all("section", "panel") if s.attrs.get("aria-labelledby") == "food-title"]
    [head] = food.find_all("div", "eaten")
    [note] = head.find_all("p", "note")
    under = [""]
    for child in note.children:  # a br starts a line
        if isinstance(child, str):
            under[-1] += child
        elif child.is_("br"):
            under.append("")
        else:
            under[-1] += child.text()
    return {"name": board().text(head.find_all("h2")[0]), "figure": board().text(head.find_all("p", "big")[0]),
            "under": [tr.squash(line.replace("\u00a0", " ")) for line in under],
            "left": next((board().text(p) for p in head.find_all("p", "left")), None),
            "macros": {board().text(r.elements()[0]): board().text(r.find_all("span", "said")[0])
                       for r in food.find_all("div", "row")},
            "below": [board().text(p) for p in head.parent.elements() if p.is_("p", "note")]}


def eaten_lines(page: str) -> list[tuple[str, str, str, str]]:
    """Each food of the day, in order: its meal, its name, its kcal, and the small line that says how much and from where."""
    return [(f["meal"], f["name"], f["kcal"], f["small"]) for f in board().foods(page)]


def actions_of(node) -> list[tuple[str, str]]:
    """What can be done to the entries of a row, in order: each link's or button's word and the address it goes to."""
    return [(board().text(one.find_all("button")[0] if one.tag == "form" else one), one.attrs.get("action") or one.attrs["href"])
            for slot_ in node.find_all("span", "entry-actions") for one in slot_.elements()]


def notes_of(node) -> list[str]:
    return [board().text(p) for p in node.find_all("p", "entry-note")]


def test_every_page_renders_for_a_person_with_no_entries(client):
    sign_in(client)
    today = today_of(only_user()).isoformat()
    page = day_of(client, today)
    assert h1_text(page) == ("Today", formatting.day(today, today)) and "Your record starts here" in page
    assert board().panels(page) == ["More"] and not_logged(page) is None  # what was never logged is not drawn
    assert f'action="/day/{today}/weigh-in#add-weigh-in"' in page and f'action="/day/{today}/measurement#add-measurement"' in page
    kinds = re.search(r'<select id="measurement-kind" name="kind" required>(.*?)</select>', page, re.S).group(1)
    assert re.findall(r'<option value="([a-z_]+)">', kinds) == list(web.MEASUREMENT_KINDS)
    assert 'rel="next"' not in page  # nothing after today
    progress = client.get("/progress")
    assert progress.status_code == 200 and board().panels(progress.text) == [] and "The first line starts it" in progress.text
    lift = client.get("/progress/back-squat")
    assert lift.status_code == 200 and "No sets of Back Squat logged yet" in lift.text
    settings_page = client.get("/settings")
    assert settings_page.status_code == 200 and 'name="claude_can" value="log_delete" checked' in \
        settings_page.text  # switch decision 2: a new account's


@pytest.mark.parametrize("on, heading", [("2026-11-10", ("Today", "Tue 10 Nov")),
                                         ("2026-11-09", ("Yesterday", "Mon 9 Nov")),
                                         ("2026-11-01", ("Sunday 1 November", None)),
                                         ("2025-11-10", ("Monday 10 November 2025", None))])
def test_the_day_heading_names_the_day(client, monkeypatch, on, heading):
    sign_in(client)
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc))
    page = day_of(client, on)
    assert h1_text(page) == heading


def test_the_measurement_kinds_carry_the_services_units(client):
    sign_in(client)
    page = day_of(client, today_of(only_user()).isoformat())
    for kind, (unit, _, _, _) in rules.MEASUREMENTS.items():
        if kind == "steps":  # its unit is its own word: named once, the unit is the word
            assert '<option value="steps">Steps</option>' in page
            continue
        assert re.search(rf'<option value="{kind}">[^<]+\({re.escape(unit)}\)</option>', page), kind


# ---------------------------------------------------------------- a day with one of each

def test_the_day_shows_sessions_sets_bests_weigh_in_and_measurements(client, stocked):
    page = day_of(client, stocked["today"].isoformat())
    lifts, weight, also = (board().panel(page, name) for name in ("Lifts", "Body weight", "Also logged"))
    assert board().rows(lifts) == {"Back Squat": "Sets of 5 5 5 65 kg", "The whole session": ""}
    squat = board().row(lifts, "Back Squat")
    assert board().facts(squat) == {"Set 1": "65 kg × 5", "Set 2": "65 kg × 5", "Set 3": "65 kg × 5"}
    assert notes_of(board().row(lifts, "The whole session")) == ["Notes felt strong"]
    assert "New best: Back Squat estimated max" in page and "up from 70 kg" in page  # the service's own text
    assert board().rows(weight) == {"Weigh-in today": "78.4 kg"} and "78.4\u00a0kg" in page
    assert board().rows(also) == {"Waist": "84.5 cm", "Steps": "9,500 steps", "Sleep": "7.25 h"}
    assert "84.5\u00a0cm" in page and "7.25\u00a0h" in page  # a unit never leaves its figure at a line's end
    assert [board().text(p) for p in board().row(also, "Steps").find_all("p")] == \
        ["The day's total.", "Set the day's total 9,500 steps"]
    entries = [("lift_session", stocked["session"]), ("bodyweight", stocked["weigh_in"])] + \
              [("measurement", i) for i in stocked["measurements"]]
    for kind, entry_id in entries:
        assert f'href="/entries/{kind}/{entry_id}/edit"' in page, (kind, entry_id)
        assert f'action="/entries/{kind}/{entry_id}/delete"' in page, (kind, entry_id)
    assert page.count('action="/entries/') == 5
    assert f'href="/day/{stocked["yesterday"]}" rel="prev"' in page


def test_yesterday_links_on_to_today(client, stocked):
    page = day_of(client, stocked["yesterday"])
    assert f'href="/day/{stocked["today"].isoformat()}" rel="next"' in page
    assert board().facts(board().row(page, "Back Squat")) == {f"Set {n}": "60 kg × 5" for n in (1, 2, 3)}
    assert "78.9\u00a0kg" in page and "New best" not in page and "new best" not in page


def test_the_edit_page_renders_for_each_kind(client, stocked):
    weigh_in = client.get(f"/entries/bodyweight/{stocked['weigh_in']}/edit")
    assert weigh_in.status_code == 200 and 'name="kg" value="78.4"' in weigh_in.text
    measured = client.get(f"/entries/measurement/{stocked['measurements'][0]}/edit")
    assert measured.status_code == 200 and 'name="value" value="84.5"' in measured.text and "(cm)" in measured.text
    session = client.get(f"/entries/lift_session/{stocked['session']}/edit")
    assert session.status_code == 200 and ">felt strong</textarea>" in session.text
    assert "Sets are changed through your assistant for now: tell it what to fix." in session.text
    assert session.text.count("<td>Back Squat</td>") == 3
    for r in (weigh_in, measured, session):
        assert f'name="date" type="date" value="{stocked["today"].isoformat()}"' in r.text


def reader():
    """tests/signed_in.py, which reads a panel of Today, Progress, Goals or Settings by its name, and a row by its own."""
    from . import signed_in  # noqa: PLC0415 - it reads test_pages_text, which imports this file

    return signed_in


def panel_read(page: str, name: str) -> dict | None:
    """One panel as a person reads it, None where it is not drawn: its large figure, the words beside its name, the lines
    under them, and each row by its name, as (its figure, its facts, its lines)."""
    s = reader()
    node = s.panel(page, name)
    if node is None:
        return None
    big, beside = node.find_all("p", "big"), [n for row in node.find_all("div", "hrow")[:1] for n in row.find_all("span", "note")]
    lines = [p for p in node.find_all("p", "note") if not p.inside("details") and not {"ends", "keys"} & set(p.classes)]
    return {"figure": s.text(big[0]) if big else None, "beside": s.text(beside[0]) if beside else None,
            "lines": [s.text(p) for p in lines],
            "rows": {row: (figure, s.facts(s.row(node, row)), [s.text(p) for p in s.row(node, row).find_all("p", "note")])
                     for row, figure in s.rows(node).items()}}


def weight_drawn(page: str) -> dict | None:
    """The weight drawing (signed_in.weight_line), None where the panel stands with no drawing."""
    s = reader()
    node = s.panel(page, "Body weight")
    return s.weight_line(node) if node.find_all("div", "trail") else None


def plain(value, quantity: str) -> str:
    """A figure as a page prints it, its no-break space read as a space."""
    return " ".join(formatting.show(value, quantity, page=True).split())


def rate_said(per_week: float) -> str:
    """A lift's pace a week in the pages' words: which way it goes, then how far."""
    number = plain(abs(per_week), "rate").lstrip("+")
    return "Level" if number == "0" else f"{'Down' if per_week < 0 else 'Up'} {number} kg a week"


def expected_weigh_ins(user_id: int) -> tuple[str, dict]:
    """Progress' Weigh-ins row, from the reads: how many, then get_days' latest, highest and lowest of the 28 days, each as
    entered with its day. No pace is among them. With none in the 28 days, the last one before them."""
    trends, grid = services.get_trends(user_id), services.get_days(user_id)
    bw, weight, today = trends["bodyweight"], grid["weight"], grid["today"]
    facts = {f"{term}, {formatting.day(weight[side]['date'], today)}": plain(weight[side]["kg"], "weigh_in")
             for term, side in (("Latest", "latest"), ("Highest", "high"), ("Lowest", "low"))} if weight else \
        {"Latest, before these days": plain(bw["now"], "weigh_in")}
    return plain(bw["weigh_ins_28d"], "count"), facts


def expected_dots(user_id: int) -> list[str]:
    """A dot for each day of the last 28 with a weigh-in: the day, and what was weighed, the later one where it holds several."""
    today, by_day = today_of(only_user()), {}
    for row in sorted(rows(Bodyweight, user_id), key=lambda row: (row.date, row.id)):
        if row.deleted_at is None and row.date > today - timedelta(days=28):
            by_day[row.date] = float(row.kg)
    return [f"{formatting.day(on, today)}: {plain(kg, 'weigh_in')}" for on, kg in by_day.items()]


DOTS = "Of the last 28 days. Dots are weigh-ins."


def test_progress_shows_each_lift_and_the_body_weight_trend(client, stocked):
    page = client.get("/progress").text
    [lift] = services.get_progress(only_user().id)["lifts"]
    figure, facts, lines = panel_read(page, "Lifts")["rows"]["Back Squat"]
    today = formatting.day(stocked["today"], stocked["today"])
    trend = {} if lift["slope_per_week"] is None else {"Trend": rate_said(lift["slope_per_week"])}
    assert (figure, facts, lines) == (plain(lift["current_estimated_max_kg"], "estimated_max"),
                                      {"Best set": "65 kg × 5", **trend, "Last trained": today}, [])
    s = reader()
    links_in = [(s.text(a), a.attrs["href"]) for a in s.row(s.panel(page, "Lifts"), "Back Squat").find_all("a")]
    assert links_in == [(today, f"/day/{stocked['today'].isoformat()}"), ("Open its page", "/progress/back-squat")]
    weigh_ins, held, _ = panel_read(page, "Body weight")["rows"]["Weigh-ins"]
    assert (weigh_ins, held) == expected_weigh_ins(only_user().id) and held[f"Latest, {today}"] == "78.4 kg"
    drawn = weight_drawn(page)
    assert drawn["dots"] == expected_dots(only_user().id) and len(drawn["dots"]) == 2
    assert drawn["name"].startswith("Body weight. From ")


BODY_WEIGHT_WORDS = ("No weigh-ins yet.", "No weigh-ins in the last 28 days.",
                     "One weigh-in in the last 28 days. The chart starts from the second one.")


def weigh_card(client, *weigh_ins: tuple[int, str]) -> str:
    """Log each (days back, kg) through the service Claude uses, then return Progress' Body weight card."""
    sign_in(client)
    user = only_user()
    today = today_of(user)
    for back, kg in weigh_ins:
        result = services.log_bodyweight(user.id, {"kg": kg, "date": (today - timedelta(days=back)).isoformat()},
                                         "claude")
        assert "error" not in result, result
    return body_weight_card(client.get("/progress").text)


# The next card on a page, or the end of main: where a card read by its title stops.
_NEXT_CARD = re.compile(r'<(?:div|section) class="card[ "]|</main>')


def body_weight_card(page: str) -> str:
    """Progress' Body weight card: its markup from its h2, with or without an id, up to the next card or the
    end of main. It reads a card whatever its tag and whatever divs it holds."""
    start = re.search(r"<h2(?: [^>]*)?>Body weight</h2>", page)
    assert start, "no Body weight card"
    end = _NEXT_CARD.search(page, start.end())
    return page[start.end():end.start() if end else len(page)]


def callouts_of(card: str) -> list[tuple]:
    """Each callout in the card's dl.callouts, in order: (its classes, its label, its figure, the words under it)."""
    from .test_pages_text import parse  # noqa: PLC0415 - test_pages_text imports this file

    out = []
    for dl in parse(card).find_all("dl", "callouts"):
        for box in dl.elements():
            dt, dd = box.elements()
            when = slot(dd, "when")
            out.append((box.classes, dt.text(), dd.text()[:-len(when)].strip() if when else dd.text(), when))
    return out


def figure_of(card: str) -> tuple | None:
    """The card's big figure, the latest weigh-in: (its figure, the date beside it), or None with no figure."""
    from .test_pages_text import parse  # noqa: PLC0415 - test_pages_text imports this file

    found = parse(card).find_all("p", "figure")
    if not found:
        return None
    [p] = found
    when = slot(p, "when")
    return (p.text()[:-len(when)].strip() if when else p.text()), when


def weighed_page(client, *weigh_ins: tuple[int, str]) -> str:
    """Log each (days back, kg) through the service an assistant uses, then return Progress."""
    sign_in(client)
    user = only_user()
    for back, kg in weigh_ins:
        result = services.log_bodyweight(user.id, {"kg": kg, "date": (today_of(user) - timedelta(days=back)).isoformat()},
                                         "claude")
        assert "error" not in result, result
    return client.get("/progress").text


def test_body_weight_with_every_weigh_in_older_than_28_days_says_so(client):
    page = weighed_page(client, (60, "81.2"), (50, "80.9"), (40, "80.6"))
    held = panel_read(page, "Body weight")
    # The last weigh-in of all, said to be older: none of the 28 days to call the highest or the lowest.
    assert (held["figure"], held["beside"], held["lines"]) == ("80.6 kg", None, ["No weigh-ins in the last 28 days."])
    assert held["rows"]["Weigh-ins"][:2] == expected_weigh_ins(only_user().id) == ("0", {"Latest, before these days": "80.6 kg"})
    assert held["rows"]["Weigh-ins"][2] == ["Of the last 28 days."]
    assert weight_drawn(page) is None and "7-day average" not in page


@pytest.mark.parametrize("weigh_ins", [
    # day 28 back is outside the 28 days, day 27 inside
    ((60, "81.2"), (28, "80.9"), (27, "80.6")),
    ((50, "81.2"), (40, "80.9"), (0, "80.2")),
])
def test_body_weight_with_one_weigh_in_in_the_28_days_waits_for_the_second(client, weigh_ins):
    page = weighed_page(client, *weigh_ins)
    held = panel_read(page, "Body weight")
    assert held["lines"] == ["One weigh-in in the last 28 days. The chart starts from the second one."]
    assert weight_drawn(page) is None
    # The figures all show: the one weigh-in is the latest, the highest and the lowest.
    count, facts, lines = held["rows"]["Weigh-ins"]
    assert (count, facts) == expected_weigh_ins(only_user().id) and count == "1"
    today = today_of(only_user())
    on = formatting.day(today - timedelta(days=weigh_ins[-1][0]), today)
    assert facts == {f"{term}, {on}": f"{weigh_ins[-1][1]} kg" for term in ("Latest", "Highest", "Lowest")}
    # The figure is that weigh-in, whatever the older ones were, and with one there is no change to say.
    assert (held["figure"], held["beside"]) == (f"{weigh_ins[-1][1]} kg", None)
    assert lines == ["Of the last 28 days."] and "7-day average" not in page


@pytest.mark.parametrize("weigh_ins, figure, moved", [
    (((3, "81.0"), (0, "80.0")), "80 kg", "Down 1 kg"),
    # drawn, but none in the last 7 days: the change is from the first of the 28 days, not from the one before them
    (((60, "82.0"), (20, "81.0"), (10, "80.4")), "80.4 kg", "Down 0.6 kg"),
])
def test_body_weight_with_two_in_the_28_days_draws_the_chart(client, weigh_ins, figure, moved):
    page = weighed_page(client, *weigh_ins)
    held, today = panel_read(page, "Body weight"), today_of(only_user())
    assert weight_drawn(page)["dots"] == expected_dots(only_user().id) == [
        f"{formatting.day(today - timedelta(days=back), today)}: {plain(float(kg), 'weigh_in')}" for back, kg in weigh_ins[-2:]]
    assert weight_drawn(page)["lined"]  # from the 2nd day on
    first = formatting.day(today - timedelta(days=weigh_ins[-2][0]), today)
    assert (held["figure"], held["beside"]) == (figure, f"{moved} since {first}")
    assert held["lines"] == [] and not [words for words in BODY_WEIGHT_WORDS if words in page]
    count, facts, lines = held["rows"]["Weigh-ins"]
    assert (count, facts) == expected_weigh_ins(only_user().id) and count == "2"
    assert lines == [DOTS] and "7-day average" not in page


def test_body_weight_with_no_weigh_in_points_to_today(client):
    sign_in(client)
    page = client.get("/progress").text
    [hello] = board().main(page).find_all("section", "hello")
    assert [board().text(e) for e in hello.elements()] == [
        "The first line starts it", "Your weight, your lifts, your food and your cardio each get a graph here, from the first "
        "time you log one.", "Start on Today"]
    assert [(a.attrs["href"], a.text()) for a in hello.find_all("a")] == [("/today", "Start on Today")]
    assert not re.search(r"\d", board().text(board().main(page)))  # no figure, and no 0
    # With something else logged, the page still draws no weight and says nothing of one.
    assert "error" not in services.log_food(only_user().id, {"entries": [{"description": "Poha", "kcal": 250}]}, "claude")
    page = client.get("/progress").text
    assert board().panels(page) == ["Eaten a day"] and "Weigh-ins" not in page and 'class="trail"' not in page
    assert not [words for words in BODY_WEIGHT_WORDS if words in page]


def test_one_lifts_progress_shows_its_chart_bests_and_sessions(client, stocked):
    r = client.get("/progress/back-squat")
    assert r.status_code == 200
    assert '<svg class="chart" id="progress-chart"' in r.text and "Estimated max over time: Back Squat" in r.text
    best = [t for t in lift_tiles(r.text) if t[1] == ["tile", "tile-best"]]
    assert [t[3:5] for t in best] == [("65", "kg × 5, best set")]
    assert "estimated max" in r.text and ", up from 70\u00a0kg" in r.text and "(was" not in r.text
    assert r.text.count("estimated max 70\u00a0kg") == 1 and "estimated max 75.8\u00a0kg" in r.text


def test_a_best_and_the_one_it_beat_widen_together_only_when_they_print_the_same(client, monkeypatch):
    """D5 on the lift page: an estimated max pair that prints the same at 1 dp shows both at 2 dp, together.
    A pair that prints apart stays at 1 dp, and a heaviest weight is as entered."""
    sign_in(client)
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    bests = [{"date": "2026-11-09", "kind": "estimated_max", "value": 80.04, "previous": 80.01},
             {"date": "2026-11-09", "kind": "weight", "value": 80.25, "previous": 80.2},
             {"date": "2026-11-02", "kind": "estimated_max", "value": 81.7, "previous": 80.0}]
    lift = {"exercise": "Back Squat", "sessions": 2, "current_estimated_max_kg": 80.04, "last_trained": "2026-11-09",
            "best_set": {"date": "2026-11-09", "weight_kg": 70.0, "reps": 4, "estimated_max_kg": 80.04},
            "estimated_max_over_time": [{"date": "2026-11-02", "estimated_max_kg": 80.01},
                                        {"date": "2026-11-09", "estimated_max_kg": 80.04}],
            "bests": bests, "goals": []}
    monkeypatch.setattr(services, "get_progress", lambda *args, **kw: {"today": "2026-11-10", "lift": lift})
    page = client.get("/progress/back-squat").text
    shown = re.search(r'<h2 id="bests-title">Bests</h2>(.*?)</section>', page, re.S).group(1)
    assert "estimated max 80.04\u00a0kg, up from 80.01\u00a0kg" in shown
    assert "heaviest weight 80.25\u00a0kg, up from 80.2\u00a0kg" in shown
    assert "estimated max 81.7\u00a0kg, up from 80\u00a0kg" in shown
    assert [web.best_widened(b) for b in bests] == [True, False, False]


def test_an_unknown_lift_a_bad_date_and_an_unknown_kind_are_404_pages(client, stocked):
    for path in ("/progress/not-a-lift", "/progress/back-squat-x", "/day/2026-02-30", "/day/20261109",
                 "/day/abc", "/day/2026-11-9", "/entries/goal/1/edit", "/entries/bodyweight/abc/edit",
                 "/entries/bodyweight/99999/edit", "/entries/call_log/1/edit"):
        r = client.get(path)
        assert r.status_code == 404 and "There is nothing here." in r.text, path
        assert "not-a-lift" not in r.text and "abc" not in re.split(r"<main\b[^>]*>", r.text)[1], path
    for path in ("/entries/goal/1/delete", "/entries/bodyweight/99999/delete", "/entries/bodyweight/1x/restore"):
        assert post(client, path).status_code == 404, path


def test_someone_elses_entry_is_a_404_that_leaks_nothing(client, stocked, make_user):
    other = make_user()
    theirs = services.log_bodyweight(other.id, {"kg": "123.45"}, "claude")
    their_measure = services.log_measurement(other.id, {"kind": "chest", "value": "111.11"}, "claude")
    for kind, entry_id in (("bodyweight", theirs["id"]), ("measurement", their_measure["id"])):
        for r in (client.get(f"/entries/{kind}/{entry_id}/edit"),
                  post(client, f"/entries/{kind}/{entry_id}/edit", date="2026-01-01"),
                  post(client, f"/entries/{kind}/{entry_id}/delete"),
                  post(client, f"/entries/{kind}/{entry_id}/restore")):
            assert r.status_code == 404 and "There is nothing here." in r.text
            assert "123.45" not in r.text and "111.11" not in r.text
    assert [b.deleted_at for b in rows(Bodyweight, other.id)] == [None]
    assert [(m.value, m.deleted_at) for m in rows(Measurement, other.id)] == [(111.11, None)]
    assert "123.45" not in day_of(client, stocked["today"].isoformat())


# ---------------------------------------------------------------- logging from the day page

def test_the_weigh_in_form_logs_for_that_day(client, stocked):
    on = stocked["yesterday"]
    r = post(client, f"/day/{on}/weigh-in", kg="79.2")
    assert r.status_code == 303 and r.headers["location"] == SITE + f"/day/{on}?saved=bodyweight#top"
    live = [b for b in rows(Bodyweight, only_user().id) if b.deleted_at is None and b.date.isoformat() == on]
    assert [(b.kg, b.logged_by) for b in live] == [(79.2, "web")]
    assert "79.2\u00a0kg" in day_of(client, on)


def test_the_measurement_form_logs_for_that_day(client):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    r = post(client, f"/day/{on}/measurement", kind="resting_hr", value="58")
    assert r.status_code == 303
    [m] = rows(Measurement, only_user().id)
    assert (m.kind, m.value, m.unit, m.logged_by) == ("resting_hr", 58, "bpm", "web")
    assert board().rows(board().panel(day_of(client, on), "Also logged")) == {"Resting heart rate": "58 bpm"}


@pytest.mark.parametrize("data, near, says", [
    ({"kind": "waist", "value": "500"}, "measurement", "give waist in cm, from 30 to 300."),
    ({"kind": "steps", "value": "12.5"}, "measurement", "give steps, from 0 to 200,000, as a whole number."),
    ({"kind": "wrist", "value": "17"}, "measurement", "Choose a kind from the list."),
    ({"kind": "waist", "value": "abc"}, "measurement", "That value was not saved"),
])
def test_a_refused_measurement_shows_the_pages_own_words(client, data, near, says):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    r = post(client, f"/day/{on}/measurement", **data)
    assert r.status_code == 400 and says in r.text
    assert "is outside" not in r.text and "Give " not in r.text  # the service's text is for Claude
    assert rows(Measurement, only_user().id) == []


@pytest.mark.parametrize("kg", ["500", "abc", "", "19.99"])
def test_a_refused_weigh_in_shows_the_pages_own_words(client, kg):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    r = post(client, f"/day/{on}/weigh-in", kg=kg)
    assert r.status_code == 400 and "That weight was not saved: give it in kg, from 20 to 400." in r.text
    assert rows(Bodyweight, only_user().id) == []


def test_a_weigh_in_after_today_is_refused_by_date(client):
    sign_in(client)
    tomorrow = (today_of(only_user()) + timedelta(days=1)).isoformat()
    r = post(client, f"/day/{tomorrow}/weigh-in", kg="80")
    assert r.status_code == 400 and "That date cannot be used" in r.text
    assert rows(Bodyweight, only_user().id) == []


# ---------------------------------------------------------------- edit, delete, undo through the pages

def test_editing_a_weigh_in_moves_it_and_returns_to_its_new_day(client, stocked):
    two_days_ago = (stocked["today"] - timedelta(days=2)).isoformat()
    r = post_as_drawn(client, f"/entries/bodyweight/{stocked['weigh_in']}/edit", kg="77.95", date=two_days_ago)
    assert r.status_code == 303 and r.headers["location"] == SITE + (
        f"/day/{two_days_ago}?saved=bodyweight:{stocked['weigh_in']}:2")
    row = next(b for b in rows(Bodyweight, only_user().id) if b.id == stocked["weigh_in"])
    assert (row.kg, row.date.isoformat(), row.deleted_at) == (77.95, two_days_ago, None)
    # Today's glance block shows the 7-day average of 77.95 and 78.9, 78.4 kg, so the moved weigh-in's old figure
    # is looked for in the rest of the page.
    assert "77.95\u00a0kg" in day_of(client, two_days_ago)
    assert "78.4" not in without_glance(day_of(client, stocked["today"].isoformat()))


def test_editing_a_measurement_changes_its_value(client, stocked):
    waist = stocked["measurements"][0]
    r = post_as_drawn(client, f"/entries/measurement/{waist}/edit", value="83", date=stocked["today"].isoformat())
    assert r.status_code == 303
    assert next(m.value for m in rows(Measurement, only_user().id) if m.id == waist) == 83
    also = board().panel(day_of(client, stocked["today"].isoformat()), "Also logged")
    assert board().rows(also) == {"Waist": "83 cm", "Steps": "9,500 steps", "Sleep": "7.25 h"}


def test_editing_a_session_changes_its_notes_and_date_and_keeps_its_sets(client, stocked):
    two_days_ago = (stocked["today"] - timedelta(days=2)).isoformat()
    r = post_as_drawn(client, f"/entries/lift_session/{stocked['session']}/edit", notes="heavy day", date=two_days_ago)
    assert r.status_code == 303 and r.headers["location"] == SITE + (
        f"/day/{two_days_ago}?saved=lift_session:{stocked['session']}:2")
    lifts = board().panel(day_of(client, two_days_ago), "Lifts")
    assert notes_of(lifts) == ["Notes heavy day"]
    assert board().facts(board().row(lifts, "Back Squat")) == {f"Set {n}": "65 kg × 5" for n in (1, 2, 3)}


def test_an_edit_with_nothing_changed_writes_nothing(client, stocked):
    before = calls(only_user().id)
    r = post_as_drawn(client, f"/entries/bodyweight/{stocked['weigh_in']}/edit", kg="78.40",
             date=stocked["today"].isoformat())
    assert r.status_code == 303 and calls(only_user().id) == before


def test_a_refused_edit_says_why_beside_the_field(client, stocked):
    r = post_as_drawn(client, f"/entries/bodyweight/{stocked['weigh_in']}/edit", kg="900", date=stocked["today"].isoformat())
    assert r.status_code == 400 and "That weight was not saved" in r.text and 'value="900"' in r.text
    assert next(b.kg for b in rows(Bodyweight, only_user().id) if b.id == stocked["weigh_in"]) == 78.4


def test_a_weigh_in_moved_to_a_day_that_has_one_joins_it_there(client, stocked):
    """Every weigh-in of a day stays (stage-3.md, the note of 2026-12-24): the day a weigh-in is moved to keeps its own."""
    on = stocked["yesterday"]
    r = post_as_drawn(client, f"/entries/bodyweight/{stocked['weigh_in']}/edit", kg="78.4", date=on)
    assert location(r) == SITE + f"/day/{on}?saved=bodyweight:{stocked['weigh_in']}:2"
    assert sorted(b.kg for b in rows(Bodyweight, only_user().id) if b.date.isoformat() == on and b.deleted_at is None) \
        == [78.4, 78.9]
    weighed = board().row(day_of(client, on), "Weigh-in")
    assert board().text(weighed.elements()[0]) == "Weigh-in 78.4 kg"  # the later of the two is the day's
    assert [board().text(p) for p in weighed.find_all("p")] == ["The last of 2.", "78.9 kg", "78.4 kg"]


@pytest.mark.parametrize("which", ["lift_session", "bodyweight", "measurement"])
def test_delete_then_undo_through_the_pages(client, stocked, which):
    entry_id = {"lift_session": stocked["session"], "bodyweight": stocked["weigh_in"],
                "measurement": stocked["measurements"][0]}[which]
    on = stocked["today"].isoformat()
    r = post_as_drawn(client, f"/entries/{which}/{entry_id}/delete")
    assert r.status_code == 303 and r.headers["location"] == SITE + f"/day/{on}?deleted={which}:{entry_id}:2"
    page = client.get(r.headers["location"]).text
    assert f"{web.PAGE_WORDS[which]} deleted." in page and f'action="/entries/{which}/{entry_id}/restore"' in page
    assert f'href="/entries/{which}/{entry_id}/edit"' not in page
    model = {"lift_session": LiftSession, "bodyweight": Bodyweight, "measurement": Measurement}[which]
    assert next(e.deleted_at for e in rows(model, only_user().id) if e.id == entry_id) is not None

    undo_form = re.search(rf'<form method="post" action="/entries/{which}/{entry_id}/restore" class="inline">(.*?)</form>',
                          page, re.S).group(1)
    back = client.post(f"/entries/{which}/{entry_id}/restore", data=hidden_fields(undo_form))
    assert back.status_code == 303 and back.headers["location"] == SITE + f"/day/{on}?restored={which}"
    assert f'href="/entries/{which}/{entry_id}/edit"' in day_of(client, on)
    assert next(e.deleted_at for e in rows(model, only_user().id) if e.id == entry_id) is None


def test_undo_twice_says_there_is_nothing_to_undo(client, stocked):
    post_as_drawn(client, f"/entries/bodyweight/{stocked['weigh_in']}/delete")
    post_as_drawn(client, f"/entries/bodyweight/{stocked['weigh_in']}/restore")
    r = post_as_drawn(client, f"/entries/bodyweight/{stocked['weigh_in']}/restore")
    assert r.status_code == 409 and "nothing to undo" in r.text


@pytest.mark.parametrize("query", ["goal:1", "bodyweight:abc", "bodyweight", "<b>:1", "bodyweight:1;x",
                                   # digits to str.isdigit that are no id, and no id at all
                                   "bodyweight:²", "bodyweight:١٢", "bodyweight:５",
                                   "bodyweight:0", "bodyweight:007", "bodyweight:"])
def test_a_forged_undo_link_shows_no_undo(client, stocked, query):
    page = client.get(f"/day/{stocked['today'].isoformat()}", params={"deleted": query}).text
    assert '<div class="ok undo">' not in page and "/restore" not in page
    assert 'class="ok' not in page  # no strip of any kind


def test_the_kinds_that_can_be_edited_are_the_kinds_with_words():
    """day_strip names a deleted entry by PAGE_WORDS[kind] for any kind undo_target lets through."""
    assert web.EDIT_FIELDS.keys() <= web.PAGE_WORDS.keys()


def test_a_day_after_today_left_by_a_zone_change_still_has_a_page(client):
    sign_in(client)
    user = only_user()
    services.update_settings(user.id, {"time_zone": "Pacific/Kiritimati"}, "web")  # UTC+14
    services.log_bodyweight(user.id, {"kg": "70"}, "claude")
    later = today_of(user).isoformat()
    services.update_settings(user.id, {"time_zone": "Pacific/Pago_Pago"}, "web")  # UTC-11: a day or two behind
    today = today_of(user).isoformat()
    assert later > today
    page = day_of(client, later)
    assert "70\u00a0kg" in page
    assert f'href="/day/{later}" rel="next"' in day_of(client, today)
    assert client.get("/day/" + (date.fromisoformat(later) + timedelta(days=1)).isoformat()).status_code == 404


# ---------------------------------------------------------------- the switch

@pytest.mark.parametrize("value", ["log_delete", "log"])  # switch decision 1: read went
def test_the_switch_changes_claude_can_and_nothing_else(client, value):
    sign_in(client)
    services.update_settings(only_user().id, {"time_zone": "Asia/Kolkata"}, "web")
    services.set_claude_can(only_user().id, "log" if value != "log" else "log_delete")  # so the post changes it
    before = {c.name: getattr(only_user(), c.key) for c in User.__table__.columns}
    r = post(client, "/settings/claude-can", claude_can=value)
    assert r.status_code == 303 and r.headers["location"] == SITE + "/settings?saved=claude_can#assistant"
    after = {c.name: getattr(only_user(), c.key) for c in User.__table__.columns}
    assert after["claude_can"] == value
    differ = {k for k in after if after[k] != before[k]}
    assert differ <= {"claude_can", "updated_at"}
    page = client.get(r.headers["location"]).text
    assert f'name="claude_can" value="{value}" checked' in page
    assert '<p class="ok">Your assistant&#39;s access saved.</p>' in page


@pytest.mark.parametrize("value", [None, "", "LOG", "admin", "log_delete ", "everything", "delete", "read"])
def test_every_other_switch_value_is_refused(client, value):  # switch decision 6: read too
    sign_in(client)
    data = {} if value is None else {"claude_can": value}
    r = post(client, "/settings/claude-can", **data)
    assert r.status_code == 400 and "Choose one of the two settings below." in r.text
    assert only_user().claude_can == "log_delete"


def test_settings_says_what_each_setting_allows_and_that_claude_never_gets_the_switch(client):
    sign_in(client)
    page = client.get("/settings").text
    assert "Only you can change this, not your assistant." in page  # 2026-12-28, the owner asked for far fewer words
    for value in ("log_delete", "log"):  # switch decision 1: two settings
        assert f'value="{value}"' in page and web.CLAUDE_CAN_LINES[value] in html.unescape(page)
    assert page.count('type="radio" name="claude_can"') == 2


# ---------------------------------------------------------------- the zone save comes back to `next`

def test_the_zone_save_returns_to_the_page_it_came_from(client):
    sign_in(client)
    r = post(client, "/settings", time_zone="Asia/Kolkata", next="/day/2026-11-09")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/day/2026-11-09?saved=time_zone"
    assert only_user().time_zone == "Asia/Kolkata"


@pytest.mark.parametrize("next_", ["//evil.example", "https://evil.example", "///evil.example", "//evil.example/day",
                                   "https://evil.example/", "http:/evil", "/\\evil.example",
                                   "javascript:alert(1)", "evil", "", "/day/\r\nSet-Cookie:x", "/" + "a" * 600])
def test_a_next_that_is_not_a_local_path_returns_to_settings(client, next_):
    sign_in(client)
    r = post(client, "/settings", time_zone="Asia/Kolkata", next=next_)
    assert r.status_code == 303 and r.headers["location"] == SITE + "/settings?saved=time_zone"


def test_a_next_of_settings_shows_the_saved_line(client):
    sign_in(client)
    r = post(client, "/settings", time_zone="Asia/Kolkata", next="/settings")
    assert r.headers["location"] == SITE + "/settings?saved=time_zone"


# ---------------------------------------------------------------- every web write leaves a call-log row

def test_every_web_write_leaves_a_call_log_row_under_the_mcp_name(client, stocked):
    uid = only_user().id
    start = len(calls(uid))
    on = stocked["today"].isoformat()
    post(client, f"/day/{stocked['yesterday']}/weigh-in", kg="79")
    post(client, f"/day/{on}/measurement", kind="hips", value="99")
    post_as_drawn(client, f"/entries/measurement/{stocked['measurements'][0]}/edit", value="84", date=on)
    post_as_drawn(client, f"/entries/bodyweight/{stocked['weigh_in']}/delete")
    post_as_drawn(client, f"/entries/bodyweight/{stocked['weigh_in']}/restore")
    post(client, "/settings", time_zone="Europe/London")
    post(client, "/settings/claude-can", claude_can="log")  # switch decision 1: was read
    post(client, f"/day/{on}/weigh-in", kg="999")  # refused: still a row
    assert calls(uid)[start:] == [
        ("log_bodyweight", True, None), ("log_measurement", True, None), ("edit_entry", True, None),
        ("delete_entry", True, None), ("restore_entry", True, None), ("update_settings", True, None),
        ("set_claude_can", True, None), ("log_bodyweight", False, "invalid_field")]
    assert {name for name, _, _ in calls(uid)[start:]} - {"set_claude_can"} <= set(services.WRITE_FUNCTIONS)


def test_a_crashing_write_still_leaves_a_row(web_client, monkeypatch):
    client = web_client(raise_server_exceptions=False)
    sign_in(client)

    def boom(*args):
        raise RuntimeError("bug")

    monkeypatch.setattr(services, "log_bodyweight", boom)
    assert post(client, f"/day/{today_of(only_user()).isoformat()}/weigh-in", kg="80").status_code == 500
    assert calls(only_user().id) == [("log_bodyweight", False, "internal_error")]


# ---------------------------------------------------------------- the write limit

TOO_MANY = {"error": "too_many_writes", "message": "120 writes in the last 10 minutes; the most is 120.",
            "fix": "Wait 3 minutes, then send it again.", "wait_minutes": 3}


@pytest.mark.parametrize("name, path, data", [
    ("log_bodyweight", "/day/{today}/weigh-in", {"kg": "80"}),
    ("log_measurement", "/day/{today}/measurement", {"kind": "waist", "value": "80"}),
    ("edit_entry", "/entries/bodyweight/{weigh_in}/edit", {"kg": "70", "date": "{today}"}),
    ("delete_entry", "/entries/bodyweight/{weigh_in}/delete", {}),
    ("restore_entry", "/entries/bodyweight/{weigh_in}/restore", {}),
    ("update_settings", "/settings", {"time_zone": "Asia/Kolkata"}),
    ("set_claude_can", "/settings/claude-can", {"claude_can": "log"}),  # switch decision 1: was read
    ("log_food", "/day/{today}/food", {"description": "Apple", "kcal": "80"}),
    ("log_cardio", "/day/{today}/cardio", {"exercise": "Outdoor Walk", "minutes": "20"}),
    ("save_food", "/foods", {"name": "Dosa", "serving_label": "1 dosa", "kcal_per_serving": "170"}),
    ("save_food", "/foods/{food}/edit", {"serving_label": "2 rotis", "kcal_per_serving": "240"}),
    ("delete_entry", "/foods/{food}/delete", {}),
    ("restore_entry", "/foods/{food}/restore", {}),
    ("update_settings", "/settings/targets", {"calorie_target_kcal": "2100"}),
    ("edit_entry", "/entries/food_entry/{estimate}/confirm", {}),
], ids=["weigh-in", "measurement", "edit", "delete", "restore", "zone", "switch", "food", "cardio", "save food",
        "edit food", "delete food", "restore food", "targets", "confirm"])
def test_a_limit_refusal_is_a_429_with_the_wait(client, stocked, monkeypatch, name, path, data):
    uid = only_user().id
    food = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    estimate = services.log_food(uid, {"entries": [{"description": "Dal", "kcal": 180, "estimated": True, "portion": "1"}]}, "claude")
    monkeypatch.setattr(services, name, lambda *args: dict(TOO_MANY))
    fill = {"today": stocked["today"].isoformat(), "weigh_in": stocked["weigh_in"], "food": food["id"],
            "estimate": estimate["ids"][0]}
    r = post_as_drawn(client, path.format(**fill), **{k: v.format(**fill) for k, v in data.items()})
    assert r.status_code == 429 and "Try again in 3 minutes." in r.text and "nothing was saved" in r.text
    assert calls(only_user().id)[-1] == (name, False, "too_many_writes")


def test_the_real_limit_reaches_the_page(client, stocked):
    uid = only_user().id
    now = db.utcnow()
    with db.session_scope() as session:
        session.add_all(CallLog(function="log_bodyweight", started_at=now, ms=1, ok=True, error_code=None,
                                result_bytes=1, user_id=uid) for _ in range(services.WRITE_LIMIT))
    r = post(client, f"/day/{stocked['today'].isoformat()}/weigh-in", kg="80")
    assert r.status_code == 429 and re.search(r"Try again in \d+ minutes?\.", r.text)
    assert [b.kg for b in rows(Bodyweight, uid) if b.deleted_at is None and b.date == stocked["today"]] == [78.4]


# ---------------------------------------------------------------- review fixes

def test_the_first_day_there_is_has_no_page_and_the_next_one_no_prev_link(client):
    sign_in(client)
    assert client.get("/day/0001-01-01").status_code == 404
    page = day_of(client, "0001-01-02")
    assert 'rel="prev"' not in page and "/day/0001-01-01" not in page


def test_a_later_days_prev_link_goes_to_a_day_that_has_a_page(client, monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2026, 11, 10, 10, 45, tzinfo=timezone.utc))
    sign_in(client)
    user = only_user()
    services.update_settings(user.id, {"time_zone": "Pacific/Kiritimati"}, "web")  # today 2026-11-11
    assert "error" not in services.log_bodyweight(user.id, {"kg": "70"}, "claude")
    services.update_settings(user.id, {"time_zone": "Pacific/Pago_Pago"}, "web")   # today 2026-11-09
    assert today_of(user).isoformat() == "2026-11-09"
    today = day_of(client, "2026-11-09")
    assert 'href="/day/2026-11-11" rel="next"' in today
    later = day_of(client, "2026-11-11")
    assert "70\u00a0kg" in later and 'href="/day/2026-11-09" rel="prev"' in later and 'rel="next"' not in later
    assert client.get("/day/2026-11-10").status_code == 404  # after today and empty: no page, and no link to it


HOSTILE_NOTES = '<script>alert(1)</script><img src=x onerror=alert(2)>'


def test_notes_are_shown_escaped_everywhere(client):
    sign_in(client)
    user = only_user()
    on = today_of(user).isoformat()
    made = services.log_lifts(user.id, {"sets": [{"exercise": "Back Squat", "weight_kg": 60, "reps": 5}],
                                        "notes": HOSTILE_NOTES}, "claude")
    refused = post_as_drawn(client, f"/entries/lift_session/{made['id']}/edit", notes=HOSTILE_NOTES + "!", date="2099-01-01")
    assert refused.status_code == 400
    pages = [day_of(client, on), client.get(f"/entries/lift_session/{made['id']}/edit").text, refused.text]
    for page in pages:
        assert "<script>alert(1)" not in page and "<img src=x" not in page
        assert "&lt;script&gt;alert(1)&lt;/script&gt;&lt;img src=x onerror=alert(2)&gt;" in page


# ---------------------------------------------------------------- the call-log row comes first

def test_the_call_log_row_exists_while_the_write_runs_and_is_completed_after(client, monkeypatch):
    sign_in(client)
    uid = only_user().id
    seen = []

    def stand_in(user_id, data, by):
        seen.append(calls(uid))
        return {"kind": "bodyweight", "id": 1, "duplicate": False}

    monkeypatch.setattr(services, "log_bodyweight", stand_in)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/weigh-in", kg="80")
    assert r.status_code == 303
    assert seen == [[("log_bodyweight", False, "in_progress")]]  # stored before the service ran
    assert calls(uid) == [("log_bodyweight", True, None)]  # the same row, completed


def test_a_refused_write_completes_its_row_with_the_code(client, monkeypatch):
    sign_in(client)
    uid = only_user().id
    seen = []

    def stand_in(user_id, value):
        seen.append(calls(uid))
        return {"error": "invalid_field", "message": "no", "fix": "no"}

    monkeypatch.setattr(services, "set_claude_can", stand_in)
    assert post(client, "/settings/claude-can", claude_can="read").status_code == 400
    assert seen == [[("set_claude_can", False, "in_progress")]]
    assert calls(uid) == [("set_claude_can", False, "invalid_field")]


def test_a_crash_completes_the_row_as_internal_error(web_client, monkeypatch):
    client = web_client(raise_server_exceptions=False)
    sign_in(client)
    uid = only_user().id
    weigh_in = services.log_bodyweight(uid, {"kg": "80"}, "claude")["id"]
    seen = []

    def boom(*args):
        seen.append(calls(uid))
        raise RuntimeError("bug")

    monkeypatch.setattr(services, "delete_entry", boom)
    assert post_as_drawn(client, f"/entries/bodyweight/{weigh_in}/delete").status_code == 500
    assert seen == [[("delete_entry", False, "in_progress")]]
    assert calls(uid) == [("delete_entry", False, "internal_error")]
    with db.session_scope() as session:
        row = session.scalar(select(CallLog).where(CallLog.user_id == uid))
        assert row.result_bytes == 0 and row.ms >= 0


def test_a_lost_call_log_never_costs_the_write(client, monkeypatch):
    sign_in(client)

    def down(*args):
        raise OperationalError("INSERT", {}, Exception("log table gone"))

    monkeypatch.setattr(web.calllog, "start", down)
    monkeypatch.setattr(web.calllog, "finish", down)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/weigh-in", kg="80.5")
    assert r.status_code == 303 and [b.kg for b in rows(Bodyweight, only_user().id)] == [80.5]


# ================================================================ stage 4: food and cardio

ATTRIBUTION = ("Calorie estimates use MET values from the 2024 Adult Compendium of Physical Activities "
               "(CC BY-NC-ND 4.0).")


def stock_food(user: User, weigh_in: bool = True) -> dict:
    """One of each, the way Claude logs them: a saved food logged by id, an estimate, a stated number, and
    a treadmill run with a distance and the machine's number (with an estimate when there is a weigh-in)."""
    today = today_of(user).isoformat()
    roti = services.save_food(user.id, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    if weigh_in:
        assert "error" not in services.log_bodyweight(user.id, {"kg": "80"}, "claude")
    food = services.log_food(user.id, {"entries": [
        {"description": "Roti", "saved_food_id": roti["id"], "servings": 2, "meal": "lunch"},
        {"description": "Dal", "kcal": 180, "estimated": True, "portion": "1", "meal": "lunch"},
        {"description": "Tea", "kcal": 40, "meal": "breakfast"}]}, "claude")
    run = services.log_cardio(user.id, {"exercise": "Treadmill Run", "minutes": 30, "distance_km": 5,
                                        "machine_kcal": 300}, "claude")
    for result in (roti, food, run):
        assert "error" not in result, result
    return {"today": today, "roti": roti["id"], "food": food["ids"], "run": run["id"],
            "estimate": run["estimate"]}


@pytest.fixture
def fed(client):
    sign_in(client)
    return stock_food(only_user())


# One Food entry as the card draws it: line one the name, line two the figures, a grey line for a differing
# description, then the tags' slot and the actions' slot.
def side_card(page: str, title: str):
    """One of div.col-side's cards, read as a tree: the section.card directly inside it whose first child is
    the h2 with that title."""
    from .test_pages_text import parse  # noqa: PLC0415 - test_pages_text imports this file

    [side] = parse(page).find_all("div", "col-side")
    [card] = [c for c in side.elements() if c.is_("section", "card") and c.elements()
              and c.elements()[0].is_("h2") and c.elements()[0].text() == title]
    return card


def entries_of(card) -> list[dict]:
    """Each entry-line of a side card, as read: its name, its line two, its large figure, its labelled figures
    as (label, figure), its Notes lines, its tags as (class, words) with the slot they sit in, its Edit links
    and Delete forms."""
    out = []
    for line in card.find_all(cls="entry-line"):
        [main] = line.find_all("div", "entry-main")

        def first(cls, node=main):
            found = node.find_all(cls=cls)
            return found[0].text() if found else None
        figures = main.find_all("dl", "figures")
        out.append({
            "name": first("entry-name"), "figures": first("entry-figures"), "big": first("entry-big"),
            "labelled": [(d.find_all("dt")[0].text(), d.find_all("dd")[0].text()) for d in figures[0].elements()]
            if figures else [],
            "notes": [p.text() for p in line.find_all("p", "entry-note")],
            "tags": [(t.classes[1], t.text()) for t in line.find_all(cls="tag")],
            "tag_slots": [tuple(t.parent.classes) for t in line.find_all(cls="tag")],
            "edit": [a.attrs["href"] for a in line.find_all("a", "action")],
            "delete": [f.attrs["action"] for f in line.find_all("form") if f.attrs["action"].endswith("/delete")],
        })
    return out


# ---------------------------------------------------------------- the day page

def test_a_day_with_no_food_or_cardio(client):
    sign_in(client)
    page = day_of(client, today_of(only_user()) - timedelta(days=1))
    # No food at all: the panel says so, with no meal, no dial and no macro; no cardio panel; More names both.
    assert eaten_of(page) == {"name": "Eaten", "figure": "No food logged", "under": ["No calorie target set"], "left": None,
                              "macros": {}, "below": []}
    assert board().foods(page) == [] and board().panels(page) == ["Eaten", "More"]
    assert not_logged(page) == ("Not logged on this day",
                                "Food, lifts, cardio, a weigh-in and measurements. Tell your AI and it shows here.")
    activities = re.search(r'<select id="cardio-exercise" name="exercise" required>(.*?)</select>', page, re.S).group(1)
    names = [e["name"] for e in services.all_exercises("cardio")["exercises"]]
    assert re.findall(r'<option value="([^"]+)">', activities) == names and len(names) >= 15
    assert ATTRIBUTION not in page and '<footer class="attribution"' not in page


def test_the_day_shows_food_by_meal_with_each_source_and_the_numbers(client, fed):
    page = day_of(client, fed["today"])
    # decision 14: the saved food's name, then its kcal and the serving in its own words; the description ("Roti", the name)
    # is not shown twice. macros-and-asking.md: the estimate's portion, "1", in the person's words.
    assert eaten_lines(page) == [("Breakfast", "Tea", "40 kcal", "You said."),
                                 ("Lunch", "Roti", "240 kcal", "2 rotis. Saved food."),
                                 ("Lunch", "Dal", "180 kcal", "1. Estimate.")]
    assert [notes_of(f["row"]) for f in board().foods(page)] == [[], [], []]
    # A meal with nothing in it is not drawn.
    assert board().rows(board().panel(page, "Eaten today so far")) == {"Breakfast": "40 kcal", "Lunch": "420 kcal"}
    numbers = services.get_log(only_user().id, fed["today"], 1)["days"][0]["food"]
    assert numbers["total_kcal"] == 460 and numbers["estimated_kcal"] == 180
    share = formatting.show(numbers["estimated_share_pct"], "percent")
    # No target, and add-back off.
    assert eaten_of(page) == {"name": "Eaten today so far", "figure": "460 kcal", "left": None, "macros": {}, "below": [],
                              "under": ["No calorie target set. Set one", f"180 kcal estimated, {share}"]}
    assert "460\u00a0kcal" in page and "2\u00a0rotis" in page  # a unit never leaves its figure at a line's end
    for entry_id in fed["food"]:
        assert f'href="/entries/food_entry/{entry_id}/edit"' in page
        assert f'action="/entries/food_entry/{entry_id}/delete"' in page


def test_a_target_shows_target_and_remaining_and_add_back_shows_net(client, fed):
    uid = only_user().id
    services.update_settings(uid, {"calorie_target_kcal": 2200}, "web")
    food = eaten_of(day_of(client, fed["today"]))
    assert food["under"][0] == "of 2,200 kcal" and food["below"] == []
    assert food["left"] == "1,740 kcal left"
    services.update_settings(uid, {"add_back_exercise_kcal": True}, "web")
    net = services.get_log(uid, fed["today"], 1)["days"][0]["food"]["net_kcal"]
    assert net == 460 - fed["estimate"]["kcal"]
    assert eaten_of(day_of(client, fed["today"]))["below"] == [f"{net} kcal net, food minus cardio."]


def test_the_day_shows_cardio_with_pace_estimate_and_machine_number_and_names_the_compendium(client, fed):
    page = day_of(client, fed["today"])
    cardio = board().panel(page, "Cardio")
    assert board().rows(cardio) == {"Treadmill Run": "30:00"}
    assert board().facts(cardio) == {"Time (m:ss)": "30:00", "Distance": "5 km", "Pace per km": "6:00",
                                     "Calories, estimated": f"{fed['estimate']['kcal']} kcal", "Machine said": "300 kcal"}
    assert actions_of(cardio) == [("Edit", f"/entries/cardio_entry/{fed['run']}/edit"),
                                  ("Delete", f"/entries/cardio_entry/{fed['run']}/delete")]
    assert page.count(ATTRIBUTION) == 1 and '<footer class="attribution">' in page
    assert "no weigh-in when it was logged" not in page


NO_ESTIMATE_NOTE = "There was no weigh-in when it was logged. Log a weigh-in and new cardio gets an estimate."


def test_cardio_with_no_weigh_in_has_no_estimate_a_note_and_no_attribution(client):
    sign_in(client)
    stock_food(only_user(), weigh_in=False)
    page = day_of(client, today_of(only_user()).isoformat())
    run = board().row(page, "Treadmill Run")
    assert board().facts(run) == {"Time (m:ss)": "30:00", "Distance": "5 km", "Pace per km": "6:00", "Calories": "No estimate",
                                  "Machine said": "300 kcal"}
    assert [board().text(p) for p in run.find_all("p", "note")] == [NO_ESTIMATE_NOTE]
    assert ATTRIBUTION not in page


def test_the_undo_line_and_the_edit_page_name_a_kind_the_same_way(client, fed):
    uid = only_user().id
    session = services.log_lifts(uid, {"sets": [{"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude")
    waist = services.log_measurement(uid, {"kind": "waist", "value": "84"}, "claude")
    ids = {"bodyweight": rows(Bodyweight, uid)[0].id, "measurement": waist["id"], "lift_session": session["id"],
           "food_entry": fed["food"][0], "cardio_entry": fed["run"]}
    named = {}
    for kind, entry_id in ids.items():
        edit = client.get(f"/entries/{kind}/{entry_id}/edit").text
        on_edit = re.search(r"<h1>Edit (.+?)</h1>", edit).group(1)
        day = day_of(client, f"{fed['today']}?deleted={kind}:{entry_id}")
        on_undo = re.search(r'<div class="ok undo">\s*(.+?) deleted\.', day).group(1)
        assert on_undo.casefold() == on_edit, (kind, on_undo, on_edit)
        named[kind] = on_edit
    assert named == {"bodyweight": "weigh-in", "measurement": "measurement", "lift_session": "lift session",
                     "food_entry": "food entry", "cardio_entry": "cardio session"}


def test_a_session_logged_before_the_days_weigh_in_still_says_no_estimate_truly(client):
    """The estimate is stored when the session is logged. A weigh-in later the same day does not give it
    one, so the row and its note must stay true beside the day's weigh-in."""
    sign_in(client)
    stock_food(only_user(), weigh_in=False)
    assert "error" not in services.log_bodyweight(only_user().id, {"kg": "81.25"}, "claude")
    page = day_of(client, today_of(only_user()).isoformat())
    run = board().row(page, "Treadmill Run")
    assert board().facts(run)["Calories"] == "No estimate" and "No weigh-in" not in run.text()
    assert board().rows(page)["Weigh-in today"] == "81.25 kg"
    assert [board().text(p) for p in run.find_all("p", "note")] == [NO_ESTIMATE_NOTE] and "there is no weigh-in" not in page


def test_a_day_with_thirty_food_entries(client):
    sign_in(client)
    uid = only_user().id
    entries = [{"description": f"Item {n}", "kcal": 10 + n, "meal": ("breakfast", "lunch", "dinner", "snack")[n % 4]}
               for n in range(30)]
    assert "error" not in services.log_food(uid, {"entries": entries}, "claude")
    page = day_of(client, today_of(only_user()).isoformat())
    assert sorted(eaten_lines(page)) == sorted((e["meal"].capitalize(), e["description"], f"{e['kcal']} kcal", "You said.")
                                               for e in entries)
    assert page.count('href="/entries/food_entry/') == 30
    assert eaten_of(page)["figure"] == f"{sum(10 + n for n in range(30))} kcal"


def test_the_attribution_is_nowhere_else(client, fed):
    for path in ("/settings", "/foods", "/progress", f"/entries/food_entry/{fed['food'][0]}/edit", "/"):
        assert ATTRIBUTION not in client.get(path).text, path
    assert client.get(f"/entries/cardio_entry/{fed['run']}/edit").text.count(ATTRIBUTION) == 1


# ---------------------------------------------------------------- the two day-page forms

def test_the_food_form_logs_one_you_said_entry_and_leaves_the_meal_to_the_clock(client, monkeypatch):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    sent = []
    real = services.log_food
    monkeypatch.setattr(services, "log_food", lambda *args: sent.append(args) or real(*args))
    r = post(client, f"/day/{on}/food", description="Poha", kcal="250", meal="")
    assert r.status_code == 303 and r.headers["location"] == SITE + f"/day/{on}?saved=food_entry#top"
    assert sent == [(only_user().id, {"entries": [{"description": "Poha", "kcal": "250"}], "date": on}, "web")]
    [entry] = rows(FoodEntry, only_user().id)
    assert (entry.description, entry.kcal, entry.source, entry.estimated, entry.logged_by) == \
        ("Poha", 250, "you_said", False, "web")
    assert entry.meal in web.MEALS


def test_the_food_form_sends_a_chosen_meal(client):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    post(client, f"/day/{on}/food", description="Rice", kcal="300", meal="dinner")
    assert [(e.meal, e.source) for e in rows(FoodEntry, only_user().id)] == [("dinner", "you_said")]


@pytest.mark.parametrize("data, says", [
    ({"description": "Rice", "kcal": "6000"}, "That kcal was not saved: give a number from 0 to 5,000. It is kept as a whole number."),
    ({"description": "Rice", "kcal": "abc"}, "That kcal was not saved"),
    ({"description": "", "kcal": "100"}, "Give a description, up to 200 characters."),
    ({"description": "Rice", "kcal": "100", "meal": "brunch"}, "Choose breakfast, lunch, dinner or snack."),
])
def test_a_refused_food_entry_says_why_in_the_pages_words(client, data, says):
    sign_in(client)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/food", **data)
    assert r.status_code == 400 and says in r.text and "Entry 1" not in r.text
    assert rows(FoodEntry, only_user().id) == []


def test_the_cardio_form_logs_activity_minutes_and_distance(client, monkeypatch):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    sent = []
    real = services.log_cardio
    monkeypatch.setattr(services, "log_cardio", lambda *args: sent.append(args) or real(*args))
    assert post(client, f"/day/{on}/cardio", exercise="Outdoor Walk", minutes="45", distance_km="").status_code == 303
    assert post(client, f"/day/{on}/cardio", exercise="Outdoor Run", minutes="25", distance_km="5").status_code == 303
    assert [a[1] for a in sent] == [{"exercise": "Outdoor Walk", "minutes": "45", "date": on},
                                    {"exercise": "Outdoor Run", "minutes": "25", "distance_km": "5", "date": on}]
    assert [(c.minutes, c.distance_km, c.logged_by) for c in rows(CardioEntry, only_user().id)] == \
        [(45, None, "web"), (25, 5, "web")]


@pytest.mark.parametrize("data, says", [
    ({"exercise": "Treadmill Run", "minutes": "0"}, "Give the minutes, from 1 to 600."),
    ({"exercise": "Treadmill Run", "minutes": "30", "distance_km": "900"}, "Give the distance in km"),
    ({"exercise": "Back Squat", "minutes": "30"}, "Choose an activity from the list."),
])
def test_a_refused_cardio_entry_says_why_in_the_pages_words(client, data, says):
    sign_in(client)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/cardio", **data)
    assert r.status_code == 400 and says in r.text and "is outside" not in r.text
    assert rows(CardioEntry, only_user().id) == []


# ---------------------------------------------------------------- the two edit pages

def test_the_food_edit_page_says_a_new_kcal_is_a_number_you_said(client, fed):
    dal = fed["food"][1]
    page = client.get(f"/entries/food_entry/{dal}/edit").text
    assert '<span class="tag tag-claude_estimate">estimate</span>' in page
    assert "If you change the kcal, it becomes a number you said." in page
    assert 'name="description" value="Dal"' in page and 'name="kcal" value="180"' in page
    assert '<option value="lunch" selected>' in page


def test_editing_a_foods_kcal_makes_it_you_said(client, fed):
    dal = fed["food"][1]
    r = post_as_drawn(client, f"/entries/food_entry/{dal}/edit", description="Dal", kcal="150", meal="lunch", date=fed["today"])
    assert r.status_code == 303 and r.headers["location"] == SITE + f"/day/{fed['today']}?saved=food_entry:{dal}:2"
    row = next(e for e in rows(FoodEntry, only_user().id) if e.id == dal)
    assert (row.kcal, row.source, row.estimated) == (150, "you_said", False)
    assert eaten_lines(day_of(client, fed["today"]))[-1] == ("Lunch", "Dal", "150 kcal", "1. You said.")  # its portion


def test_editing_a_foods_description_or_meal_keeps_its_tag(client, fed):
    dal = fed["food"][1]
    post_as_drawn(client, f"/entries/food_entry/{dal}/edit", description="Dal tadka", kcal="180", meal="dinner",
         date=fed["today"])
    row = next(e for e in rows(FoodEntry, only_user().id) if e.id == dal)
    assert (row.description, row.meal, row.source) == ("Dal tadka", "dinner", "claude_estimate")


def test_the_cardio_edit_page_and_a_re_estimate(client, fed):
    page = client.get(f"/entries/cardio_entry/{fed['run']}/edit").text
    assert '<option value="Treadmill Run" selected>' in page and 'name="minutes" value="30"' in page
    assert 'name="distance_km" value="5"' in page and 'name="machine_kcal" value="300"' in page
    assert f"Calorie estimate now: {fed['estimate']['kcal']}\u00a0kcal" in page
    r = post_as_drawn(client, f"/entries/cardio_entry/{fed['run']}/edit", exercise="Treadmill Run", minutes="60",
             distance_km="5", incline_pct="", speed_kmh="", avg_hr="", machine_kcal="", notes="", date=fed["today"])
    assert r.status_code == 303
    row = next(c for c in rows(CardioEntry, only_user().id) if c.id == fed["run"])
    assert row.minutes == 60 and row.machine_kcal is None
    assert abs(row.estimated_kcal - 2 * fed["estimate"]["kcal"]) <= 1  # worked out again for twice the minutes


def test_a_refused_cardio_edit_says_why_beside_the_field(client, fed):
    r = post_as_drawn(client, f"/entries/cardio_entry/{fed['run']}/edit", exercise="Treadmill Run", minutes="700",
             distance_km="5", machine_kcal="300", date=fed["today"])
    assert r.status_code == 400 and "Give the minutes, from 1 to 600." in r.text and 'value="700"' in r.text
    assert next(c.minutes for c in rows(CardioEntry, only_user().id) if c.id == fed["run"]) == 30


@pytest.mark.parametrize("which", ["food_entry", "cardio_entry"])
def test_delete_then_undo_food_and_cardio(client, fed, which):
    entry_id = fed["food"][0] if which == "food_entry" else fed["run"]
    r = post_as_drawn(client, f"/entries/{which}/{entry_id}/delete")
    assert r.headers["location"] == SITE + f"/day/{fed['today']}?deleted={which}:{entry_id}:2"
    page = client.get(r.headers["location"]).text
    assert f'href="/entries/{which}/{entry_id}/edit"' not in page
    undo = re.search(rf'action="/entries/{which}/{entry_id}/restore" class="inline">(.*?)</form>', page, re.S).group(1)
    assert client.post(f"/entries/{which}/{entry_id}/restore", data=hidden_fields(undo)).status_code == 303
    assert f'href="/entries/{which}/{entry_id}/edit"' in day_of(client, fed["today"])


# ---------------------------------------------------------------- Foods

def test_foods_with_none_saved(client):
    sign_in(client)
    page = client.get("/foods").text
    assert "No saved foods yet." in page and 'action="/foods#save-food"' in page


def test_foods_lists_name_serving_kcal_and_times_logged(client, fed):
    page = client.get("/foods").text
    row = re.search(r'<tr>\s*<td class="lead">Roti</td>(.*?)</tr>', page, re.S).group(1)
    assert re.findall(r'<td(?: class="num")? data-label="([^"]+)">(.*?)</td>', row, re.S)[:3] == [
        ("Serving", "1 roti"), ("kcal", "120"), ("Times logged", "1")]
    assert f'href="/foods/{fed["roti"]}/edit"' in row and f'action="/foods/{fed["roti"]}/delete"' in row


def test_adding_a_food_from_the_page(client):
    sign_in(client)
    r = post(client, "/foods", name="Idli", serving_label="1 idli", kcal_per_serving="58", grams_per_serving="")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/foods?saved=saved_food#top"
    [food] = rows(SavedFood, only_user().id)
    assert (food.name, food.serving_label, food.kcal_per_serving, food.grams_per_serving) == ("Idli", "1 idli", 58, None)
    assert '<p class="ok">Saved food saved.</p>' in client.get(r.headers["location"]).text


@pytest.mark.parametrize("data, field_says", [
    ({"name": "", "serving_label": "1", "kcal_per_serving": "10"}, "Give the food a name"),
    ({"name": "Idli", "serving_label": "", "kcal_per_serving": "10"}, "Say what one serving is"),
    ({"name": "Idli", "serving_label": "1 idli", "kcal_per_serving": "9999"}, "Give the kcal in one serving"),
])
def test_a_refused_food_says_why_beside_the_field(client, data, field_says):
    sign_in(client, zone=None)  # an empty value is drawn by the hidden time zone form alone
    r = post(client, "/foods", **data)
    assert r.status_code == 400 and field_says in r.text and rows(SavedFood, only_user().id) == []
    assert f'value="{data["name"]}"' in r.text


def test_editing_a_food_updates_it_and_keeps_what_was_logged(client, fed):
    page = client.get(f"/foods/{fed['roti']}/edit").text
    assert 'name="kcal_per_serving" value="120"' in page and 'name="name"' not in page
    r = post_as_drawn(client, f"/foods/{fed['roti']}/edit", serving_label="1 roti", kcal_per_serving="110", grams_per_serving="40")
    assert r.status_code == 303 and r.headers["location"] == SITE + f"/foods?saved=saved_food:{fed['roti']}:2"
    [food] = rows(SavedFood, only_user().id)
    assert (food.kcal_per_serving, food.grams_per_serving) == (110, 40)
    assert next(e.kcal for e in rows(FoodEntry, only_user().id) if e.id == fed["food"][0]) == 240  # history kept


def test_deleting_a_food_then_undo(client, fed):
    r = post_as_drawn(client, f"/foods/{fed['roti']}/delete")
    assert r.status_code == 303 and r.headers["location"] == SITE + f"/foods?deleted=saved_food:{fed['roti']}:2"
    page = client.get(r.headers["location"]).text
    assert "Saved food deleted." in page and '<td class="lead">Roti</td>' not in page
    undo = re.search(rf'action="/foods/{fed["roti"]}/restore" class="inline">(.*?)</form>', page, re.S).group(1)
    back = client.post(f"/foods/{fed['roti']}/restore", data=hidden_fields(undo))
    assert back.status_code == 303 and back.headers["location"] == SITE + "/foods?restored=saved_food"
    assert '<td class="lead">Roti</td>' in client.get("/foods").text
    assert post_as_drawn(client, f"/foods/{fed['roti']}/restore").status_code == 409


def test_someone_elses_food_is_a_404(client, fed, make_user):
    other = make_user()
    theirs = services.save_food(other.id, {"name": "Secret stew", "serving_label": "1 bowl", "kcal_per_serving": 321},
                                "claude")
    for r in (client.get(f"/foods/{theirs['id']}/edit"),
              post(client, f"/foods/{theirs['id']}/edit", serving_label="x", kcal_per_serving="1"),
              post(client, f"/foods/{theirs['id']}/delete"), post(client, f"/foods/{theirs['id']}/restore"),
              client.get("/foods/abc/edit")):
        assert r.status_code == 404 and "Secret stew" not in r.text and "321" not in r.text
    assert "Secret stew" not in client.get("/foods").text
    assert [f.deleted_at for f in rows(SavedFood, other.id)] == [None]


# ---------------------------------------------------------------- targets on Settings

def test_settings_sets_the_targets_and_add_back(client):
    sign_in(client)
    r = post(client, "/settings/targets", calorie_target_kcal="2200", target_sessions_per_week="4",
             target_cardio_minutes_per_week="150", add_back_exercise_kcal="on")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/goals?saved=targets#top"
    user = only_user()
    assert (user.calorie_target_kcal, user.target_sessions_per_week, user.target_cardio_minutes_per_week,
            user.add_back_exercise_kcal) == (2200, 4, 150, True)
    page = client.get(r.headers["location"]).text
    assert "Targets saved." in page and 'name="calorie_target_kcal" value="2200"' in page
    assert 'name="add_back_exercise_kcal" checked' in page


def test_settings_clears_a_target_and_turns_add_back_off(client):
    sign_in(client)
    services.update_settings(only_user().id, {"calorie_target_kcal": 2000, "add_back_exercise_kcal": True}, "web")
    post(client, "/settings/targets", calorie_target_kcal="", target_sessions_per_week="",
         target_cardio_minutes_per_week="")
    user = only_user()
    assert user.calorie_target_kcal is None and user.add_back_exercise_kcal is False


@pytest.mark.parametrize("field, value, says", [
    ("calorie_target_kcal", "100", "Give the calories as a whole number with no comma, from 800 to 10,000 kcal"),
    ("target_sessions_per_week", "30", "Give lift sessions a week as a whole number from 0 to 14"),
    ("target_cardio_minutes_per_week", "abc", "Give cardio minutes a week as a plain whole number, such as 150, from 0 to "
                                              "3,000"),
])
def test_a_refused_target_says_why_beside_the_field(client, field, value, says):
    sign_in(client)
    r = post(client, "/settings/targets", **{field: value})
    assert r.status_code == 400 and says in r.text and f'name="{field}" value="{value}"' in r.text
    assert getattr(only_user(), field) is None


def test_unchanged_targets_write_nothing(client):
    sign_in(client)
    before = calls(only_user().id)
    assert post(client, "/settings/targets", calorie_target_kcal="").status_code == 303
    assert calls(only_user().id) == before


# ---------------------------------------------------------------- call-log rows and escaping

def test_every_food_and_cardio_write_leaves_a_row_under_the_mcp_name(client, fed):
    uid = only_user().id
    start = len(calls(uid))
    on = fed["today"]
    post(client, f"/day/{on}/food", description="Apple", kcal="80")
    post(client, f"/day/{on}/cardio", exercise="Outdoor Walk", minutes="20")
    post(client, "/foods", name="Dosa", serving_label="1 dosa", kcal_per_serving="170")
    post_as_drawn(client, f"/entries/food_entry/{fed['food'][2]}/edit", description="Tea", kcal="45", meal="breakfast", date=on)
    post_as_drawn(client, f"/foods/{fed['roti']}/delete")
    post_as_drawn(client, f"/foods/{fed['roti']}/restore")
    post(client, "/settings/targets", calorie_target_kcal="2100")
    assert calls(uid)[start:] == [("log_food", True, None), ("log_cardio", True, None), ("save_food", True, None),
                                  ("edit_entry", True, None), ("delete_entry", True, None),
                                  ("restore_entry", True, None), ("update_settings", True, None)]
    assert {name for name, _, _ in calls(uid)[start:]} <= set(services.WRITE_FUNCTIONS)


HTML = '<script>alert(1)</script><img src=x onerror=alert(2)>'
ESCAPED = "&lt;script&gt;alert(1)&lt;/script&gt;&lt;img src=x onerror=alert(2)&gt;"


def test_html_in_descriptions_and_food_names_is_escaped(client):
    sign_in(client)
    uid = only_user().id
    on = today_of(only_user()).isoformat()
    saved = services.save_food(uid, {"name": HTML, "serving_label": HTML[:60], "kcal_per_serving": 100}, "claude")
    logged = services.log_food(uid, {"entries": [{"description": HTML, "kcal": 100}]}, "claude")
    refused = post_as_drawn(client, f"/entries/food_entry/{logged['ids'][0]}/edit", description=HTML, kcal="99999", date=on)
    pages = [day_of(client, on), client.get(f"/entries/food_entry/{logged['ids'][0]}/edit").text, refused.text,
             client.get("/foods").text, client.get(f"/foods/{saved['id']}/edit").text]
    for page in pages:
        assert "<script>alert(1)" not in page and "<img src=x" not in page
        assert ESCAPED in page or ESCAPED[:40] in page


@pytest.mark.parametrize("path, data", [
    ("/day/{today}/food", {"description": "Apple", "kcal": "80"}),
    ("/day/{today}/cardio", {"exercise": "Outdoor Walk", "minutes": "20"}),
    ("/foods", {"name": "Dosa", "serving_label": "1 dosa", "kcal_per_serving": "170"}),
    ("/settings/targets", {"calorie_target_kcal": "2100"}),
])
def test_the_new_forms_refuse_a_missing_csrf_token(client, path, data):
    sign_in(client)
    path = path.format(today=today_of(only_user()).isoformat())
    for token in (None, "wrong"):
        sent = data if token is None else {**data, "csrf_token": token}
        assert client.post(path, data=sent).status_code == 403
    assert rows(FoodEntry, only_user().id) == [] and rows(CardioEntry, only_user().id) == []
    assert rows(SavedFood, only_user().id) == [] and only_user().calorie_target_kcal is None


# ---------------------------------------------------------------- review: Foods edits and the food form

def test_an_unchanged_food_edit_writes_nothing(client, fed):
    before = calls(only_user().id)
    r = post_as_drawn(client, f"/foods/{fed['roti']}/edit", serving_label="1 roti", kcal_per_serving="120", grams_per_serving="")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/foods?saved=unchanged"
    assert calls(only_user().id) == before


def test_times_logged_counts_live_entries_only(client, fed):
    uid = only_user().id
    second = services.log_food(uid, {"entries": [{"description": "Roti", "saved_food_id": fed["roti"], "servings": 3,
                                                  "meal": "dinner"}]}, "claude")
    times = lambda: re.findall(r'<td class="num" data-label="Times logged">(.*?)</td>',  # noqa: E731
                               re.search(r'<tr>\s*<td class="lead">Roti</td>(.*?)</tr>', client.get("/foods").text,
                                         re.S).group(1), re.S)[0]
    assert times() == "2"
    services.delete_entry(uid, "food_entry", second["ids"][0])
    assert times() == "1"


def test_a_food_edit_never_rewrites_another_food_by_name(client, fed):
    uid = only_user().id
    other = services.save_food(uid, {"name": "Other", "serving_label": "1 cup", "kcal_per_serving": 50}, "claude")
    r = post_as_drawn(client, f"/foods/{fed['roti']}/edit", name="Other", serving_label="1 roti", kcal_per_serving="999")
    assert r.status_code == 303
    foods = {f.id: (f.name, f.kcal_per_serving) for f in rows(SavedFood, uid)}
    assert foods[other["id"]] == ("Other", 50) and foods[fed["roti"]] == ("Roti", 999)


def test_a_crafted_food_form_cannot_name_an_id_or_a_tag(client, fed, monkeypatch):
    on = fed["today"]
    sent = []
    real = services.log_food
    monkeypatch.setattr(services, "log_food", lambda *args: sent.append(args) or real(*args))
    r = post(client, f"/day/{on}/food", description="Ghee", kcal="90", meal="snack", saved_food_id=str(fed["roti"]),
             usda_fdc_id="171", source="usda", estimated="true", grams="10", servings="2")
    assert r.status_code == 303
    assert sent[0][1] == {"entries": [{"description": "Ghee", "kcal": "90", "meal": "snack"}], "date": on}
    [entry] = [e for e in rows(FoodEntry, only_user().id) if e.description == "Ghee"]
    assert (entry.source, entry.estimated, entry.saved_food_id, entry.usda_fdc_id, entry.servings, entry.grams) == \
        ("you_said", False, None, None, None, None)


# ---------------------------------------------------------------- review: confirming an estimate

def test_confirm_makes_an_estimate_the_persons_number(client, fed):
    dal = fed["food"][1]
    start = len(calls(only_user().id))
    r = post_as_drawn(client, f"/entries/food_entry/{dal}/confirm")
    assert r.status_code == 303 and r.headers["location"] == SITE + f"/day/{fed['today']}?saved=confirmed"
    row = next(e for e in rows(FoodEntry, only_user().id) if e.id == dal)
    assert (row.kcal, row.source, row.estimated) == (180, "you_said", False)
    assert calls(only_user().id)[start:] == [("edit_entry", True, None)]
    page = day_of(client, fed["today"])
    assert eaten_lines(page)[-1] == ("Lunch", "Dal", "180 kcal", "1. You said.")  # its portion
    assert actions_of(board().foods(page)[-1]["row"]) == [("Edit", f"/entries/food_entry/{dal}/edit"),
                                                          ("Delete", f"/entries/food_entry/{dal}/delete")]
    assert "/confirm" not in page


def test_confirm_is_offered_on_estimates_only(client, fed):
    page = day_of(client, fed["today"])
    roti, dal, tea = fed["food"]
    assert f'action="/entries/food_entry/{dal}/confirm"' in page
    assert f'action="/entries/food_entry/{roti}/confirm"' not in page
    assert f'action="/entries/food_entry/{tea}/confirm"' not in page
    assert page.count("/confirm") == 1


def test_confirming_a_number_that_is_already_the_persons_writes_nothing(client, fed):
    tea = fed["food"][2]
    before = calls(only_user().id)
    r = post_as_drawn(client, f"/entries/food_entry/{tea}/confirm")
    assert r.status_code == 303 and calls(only_user().id) == before
    assert next(e.source for e in rows(FoodEntry, only_user().id) if e.id == tea) == "you_said"


def test_confirming_someone_elses_estimate_is_a_404(client, fed, make_user):
    other = make_user()
    theirs = services.log_food(other.id, {"entries": [{"description": "Secret soup", "kcal": 777, "estimated": True, "portion": "1"}]},
                               "claude")
    for path in (f"/entries/food_entry/{theirs['ids'][0]}/confirm", "/entries/food_entry/abc/confirm",
                 "/entries/food_entry/99999/confirm"):
        r = post(client, path)
        assert r.status_code == 404 and "Secret soup" not in r.text and "777" not in r.text
    assert [(e.source, e.kcal) for e in rows(FoodEntry, other.id)] == [("claude_estimate", 777)]


def test_confirm_needs_the_csrf_token(client, fed):
    dal = fed["food"][1]
    for data in ({}, {"csrf_token": "wrong"}):
        assert client.post(f"/entries/food_entry/{dal}/confirm", data=data).status_code == 403
    assert next(e.source for e in rows(FoodEntry, only_user().id) if e.id == dal) == "claude_estimate"


def test_the_rendered_confirm_form_carries_a_token_that_works(client, fed):
    dal = fed["food"][1]
    page = day_of(client, fed["today"])
    form = re.search(rf'<form method="post" action="/entries/food_entry/{dal}/confirm" class="inline">(.*?)</form>',
                     page, re.S).group(1)
    r = client.post(f"/entries/food_entry/{dal}/confirm", data=hidden_fields(form))
    assert r.status_code == 303
    assert next(e.source for e in rows(FoodEntry, only_user().id) if e.id == dal) == "you_said"


@pytest.mark.parametrize("which", [0, 1, 2])
def test_the_rendered_delete_form_carries_a_token_that_works(client, fed, which):
    """Each food's Delete form, posted as drawn: its own fields only, the token, the entry's revision and the form's key."""
    entry_id = fed["food"][which]
    [form] = re.findall(rf'<form method="post" action="/entries/food_entry/{entry_id}/delete" class="inline">(.*?)</form>',
                        day_of(client, fed["today"]), re.S)
    fields = hidden_fields(form)
    assert set(fields) == {"csrf_token", "revision", "key"} and fields["csrf_token"] and fields["key"]
    assert fields["revision"] == "1"  # as logged, and not changed since
    r = client.post(f"/entries/food_entry/{entry_id}/delete", data=fields)
    assert r.status_code == 303 and r.headers["location"] == SITE + f"/day/{fed['today']}?deleted=food_entry:{entry_id}:2"
    assert next(e.deleted_at for e in rows(FoodEntry, only_user().id) if e.id == entry_id) is not None


# ---------------------------------------------------------------- stage 6, step 4: the 404 and 500 pages

# Section H's page header, exactly, on an https site.
PAGE_HEADER = {"x-frame-options": "DENY", "x-content-type-options": "nosniff", "referrer-policy": "no-referrer",
               "content-security-policy": CSP, "cache-control": "no-store",
               "strict-transport-security": "max-age=31536000"}
# Section L's two designed pages: (h1, the message, the fix).
NOT_FOUND = ("Page not found", "There is nothing here.", "Go back to Today and start from there.")
PROBLEM = ("Something went wrong", "Spotter could not finish this. If you were saving something, it may not be saved.",
           "Check the page and try again.")
SIGNED_OUT_LINKS = [("/", "Home"), ("/sign-in", "Sign in")]
# An address with no hex digit in it, so no stylesheet version can hold it.
UNROUTED = "/zqwy-nowhere"


def assert_page_header(r, hsts: bool = True) -> None:
    for name, value in PAGE_HEADER.items():
        want = value if hsts or name != "strict-transport-security" else None
        assert r.headers.get(name) == want, (name, r.headers.get(name))


def card_links(page: str) -> list[tuple[str, str]]:
    """The message card's links: (address, words), in order."""
    actions = re.search(r'<div class="form-actions">(.*?)</div>', page, re.S).group(1)
    return re.findall(r'<a class="button (?:primary|secondary)" href="([^"]+)">([^<]+)</a>', actions)


def assert_designed(r, status: int, words: tuple[str, str, str], links_: list[tuple[str, str]],
                    signed_in: bool, hsts: bool = True) -> None:
    """The designed page: its status, the page header, one card with the h1, the message and the fix, its
    links, its title, and the frame it was drawn in."""
    h1, said, fix = words
    assert r.status_code == status
    assert_page_header(r, hsts)
    main = re.split(r"<main\b[^>]*>", r.text)[1].split("</main>")[0]
    assert main.count('<div class="card">') == 1
    assert f'<h1 class="title">{h1}</h1>' in main and f"<p>{said}</p>" in main
    assert f'<p class="muted">{fix}</p>' in main
    assert card_links(r.text) == links_
    assert f"<title>{h1} · Spotter</title>" in r.text
    assert ('<header class="top">' in r.text) is signed_in
    assert ('<header class="top-out">' in r.text) is not signed_in


@pytest.mark.parametrize("method", ["GET", "POST", "PUT", "DELETE"])
def test_an_unrouted_path_is_the_designed_404_signed_out_with_the_page_header(client, method):
    r = client.request(method, UNROUTED)
    assert_designed(r, 404, NOT_FOUND, SIGNED_OUT_LINKS, signed_in=False)
    assert "zqwy" not in r.text and "set-cookie" not in r.headers
    # Signed in it is the same page: an unrouted path carries no session, and leaves the session alone.
    sign_in(client)
    r = client.request(method, UNROUTED + "/deeper")
    assert_designed(r, 404, NOT_FOUND, SIGNED_OUT_LINKS, signed_in=False)
    assert "zqwy" not in r.text and "deeper" not in r.text and "set-cookie" not in r.headers
    assert client.get("/settings").status_code == 200


def test_a_wrong_method_on_a_page_is_the_404_page(client):
    for method, path in (("GET", "/sign-out"), ("GET", "/settings/export"), ("POST", "/progress")):
        assert_designed(client.request(method, path), 404, NOT_FOUND, SIGNED_OUT_LINKS, signed_in=False)


def test_without_web_sign_in_the_unrouted_404_offers_home_only(web_client):
    client = web_client(workos_client_id=None, workos_api_key=None)
    assert_designed(client.get(UNROUTED), 404, NOT_FOUND, [("/", "Home")], signed_in=False)


def test_a_routed_404_keeps_the_signed_in_frame(client):
    sign_in(client)
    for r in (client.get("/day/zqwy"), post(client, "/entries/bodyweight/99999/delete")):
        assert_designed(r, 404, NOT_FOUND, [("/today", "Today")], signed_in=True)
        assert "zqwy" not in r.text and "99999" not in r.text


def boom(*args, **kwargs):
    raise RuntimeError("zqwy boom")


def test_a_crash_is_the_designed_500_signed_out_and_the_session_survives(web_client, monkeypatch):
    client = web_client(raise_server_exceptions=False)
    sign_in(client)
    monkeypatch.setattr(services, "get_progress", boom)
    r = client.get("/progress")
    assert_designed(r, 500, PROBLEM, [("/", "Home")], signed_in=False)
    assert "zqwy" not in r.text and "RuntimeError" not in r.text and "Traceback" not in r.text
    assert "set-cookie" not in r.headers and 'name="csrf_token"' not in r.text
    # The session is as it was: still signed in, with the same token.
    token = session_of(client)["csrf"]
    after = client.get("/settings")
    assert after.status_code == 200 and '<header class="top">' in after.text and session_of(client)["csrf"] == token
    # A crashing write is the same page, whatever the error's type.
    def missing(*args, **kwargs):
        raise KeyError("zqwy")

    monkeypatch.setattr(services, "log_bodyweight", missing)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/weigh-in", kg="80")
    assert_designed(r, 500, PROBLEM, [("/", "Home")], signed_in=False)
    assert client.get("/settings").status_code == 200


def test_a_crash_is_still_raised_after_the_page(client, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(services, "get_progress", boom)
    with pytest.raises(RuntimeError, match="zqwy boom"):
        client.get("/progress")


@pytest.mark.parametrize("web_sign_in", [True, False], ids=["sign-in-on", "sign-in-off"])
def test_a_crash_on_a_signed_out_page_is_the_500_page_too(web_client, monkeypatch, web_sign_in):
    """Both arms of web.routes carry the 500 page: with web sign-in off there is no session middleware."""
    client = web_client(raise_server_exceptions=False, **({} if web_sign_in else
                                                          {"workos_client_id": None, "workos_api_key": None}))
    monkeypatch.setattr(web, "current_user", boom)
    assert_designed(client.get("/"), 500, PROBLEM, [("/", "Home")], signed_in=False)


def test_a_500_page_that_cannot_be_drawn_leaves_the_plain_500(web_client, monkeypatch, logs):
    client = web_client(raise_server_exceptions=False)
    monkeypatch.setattr(web, "problem", boom)  # every page, the 500 page too, asks it
    r = client.get("/")
    assert r.status_code == 500 and r.text == "Internal Server Error"
    lines = [rec.getMessage() for rec in logs.records if rec.name == "spotter" and "500 page" in rec.getMessage()]
    assert lines == ["The 500 page could not be drawn: RuntimeError"]  # the type only, never the error's text


def test_a_malformed_form_is_a_400_not_the_500_page(web_client):
    client = web_client(raise_server_exceptions=False)
    sign_in(client)
    r = client.post("/settings", content=b"x", headers={"content-type": "multipart/form-data"})
    assert r.status_code == 400 and "Something went wrong" not in r.text


def test_the_500_wrapper_lets_an_http_exception_pass_and_sends_nothing():
    from starlette.exceptions import HTTPException

    sent = []

    async def raising(scope, receive, send):
        raise HTTPException(400)

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "POST", "path": "/settings", "headers": [], "query_string": b""}
    with pytest.raises(HTTPException):
        asyncio.run(web.PageErrors(raising)(scope, None, send))
    assert sent == []


def test_the_500_wrapper_sends_nothing_once_a_response_has_started():
    sent = []

    async def half(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError("zqwy late")

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "GET", "path": "/", "headers": [], "query_string": b""}
    with pytest.raises(RuntimeError):
        asyncio.run(web.PageErrors(half)(scope, None, send))
    assert [m["type"] for m in sent] == ["http.response.start"]


def branch_client(provider, mcp: bool, raise_server_exceptions: bool = True) -> TestClient:
    """A client on create_app's MCP branch (mcp=True) or its no-MCP branch (settings.problem set)."""
    chosen = settings(**WEB) if mcp else Settings(None, None, database_url=settings().database_url, **WEB)
    return TestClient(create_app(chosen, fetch=provider.fetch), base_url=SITE, follow_redirects=False,
                      raise_server_exceptions=raise_server_exceptions)


# What /mcp, /.well-known and /static answer in each create_app branch, by method: the same as before the
# fallback. Recorded on the parent tree (45b3804) with every header but content-length. Allow follows the hash
# seed, so it is compared as a set. (status, headers, how the body starts); HEAD has no body.
SIX_METHODS = ("GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS")
PLAIN = {"content-type": "text/plain; charset=utf-8"}
PLAIN_404 = (404, PLAIN, "Not Found")
TO_MCP = (307, {"location": SITE + "/mcp"}, "")
STATIC_405 = (405, {**PLAIN, "allow": {"GET", "HEAD"}}, "Method Not Allowed")
MCP_401 = (401, {"content-type": "application/json", "www-authenticate":
                 'Bearer error="invalid_token", error_description="Authentication required", '
                 f'resource_metadata="{SITE}{METADATA_PATH}"'}, '{"error": "invalid_token"')
MCP_503 = (503, {"content-type": "application/json"}, '{"error":"not_configured"')
METADATA_200 = (200, {"cache-control": "public, max-age=3600", "content-type": "application/json", "vary": "Origin"},
                '{"resource":')
METADATA_405 = (405, {**PLAIN, "allow": {"GET", "HEAD", "OPTIONS"}}, "Method Not Allowed")
MCP_PATHS_ASKED = ("/mcp", "/mcp/", "/mcp/x", METADATA_PATH, "/.well-known/x", "/.well-known",
                   "/.well-known/oauth-authorization-server", "/static/nope.css", "/static/")


def answer_before(mcp: bool, method: str, path: str) -> tuple:
    """What the parent tree answered."""
    if path == "/mcp":
        return MCP_401 if mcp else MCP_503
    if path == "/mcp/":
        return TO_MCP
    if path == METADATA_PATH and mcp:
        return METADATA_200 if method in ("GET", "HEAD", "OPTIONS") else METADATA_405
    if path.startswith("/static/"):
        return PLAIN_404 if method in ("GET", "HEAD") else STATIC_405
    return PLAIN_404


def gained_since(mcp: bool, path: str) -> dict:
    """What an answer of the MCP app gained since the parent tree (security-edge.md, decision 5): nosniff and
    no-store, and HSTS on the https site, each only where the answer set none. /static is no MCP answer. With no MCP
    settings there is no MCP app: /mcp is a route of the server's own, and the stand-in router's 404 is raised to
    the server's own error layer, so only its redirect from /mcp/ passes through the fallback."""
    if path.startswith("/static/") or (not mcp and path != "/mcp/"):
        return {}
    gained = {"x-content-type-options": "nosniff", "cache-control": "no-store"}
    return {**gained, "strict-transport-security": web.HSTS["Strict-Transport-Security"]} if mcp else gained


def headers_of(r) -> dict:
    out = {k: v for k, v in r.headers.items() if k not in ("content-length", "x-request-id")}  # trace.md 1
    if "allow" in out:
        out["allow"] = {m.strip() for m in out["allow"].split(",")}
    return out


@pytest.mark.parametrize("mcp", [True, False], ids=["mcp-on", "mcp-off"])
def test_mcp_well_known_and_static_answer_as_before_in_both_branches(provider, seam, mcp):
    with branch_client(provider, mcp) as client:
        for path in MCP_PATHS_ASKED:
            for method in SIX_METHODS:
                status, headers, body = answer_before(mcp, method, path)
                headers = {**gained_since(mcp, path), **headers}  # the answer's own header stays (the metadata's cache)
                r = client.request(method, path)
                assert (r.status_code, headers_of(r)) == (status, headers), (method, path)
                assert r.text.startswith("" if method == "HEAD" else body), (method, path, r.text[:80])
        assert client.get("/static/style.css").status_code == 200


@pytest.mark.parametrize("mcp", [True, False], ids=["mcp-on", "mcp-off"])
def test_an_unrouted_path_is_the_404_page_in_both_branches(provider, seam, mcp):
    offered = SIGNED_OUT_LINKS if mcp else [("/", "Home")]  # without MCP settings there is no web sign-in
    with branch_client(provider, mcp) as client:
        for path in (UNROUTED, "/mcpx", "/.well-knownx", "/MCP", "/Mcp/x", "/.WELL-KNOWN/x"):
            for method in ("GET", "POST", "PUT", "DELETE", "OPTIONS"):
                # Without MCP settings there is no site address, so no HSTS, as on every page there.
                assert_designed(client.request(method, path), 404, NOT_FOUND, offered, signed_in=False, hsts=mcp)
            head = client.head(path)
            assert head.status_code == 404 and head.text == "", path
            assert head.headers["content-type"] == "text/html; charset=utf-8"
            assert_page_header(head, mcp)


@pytest.mark.parametrize("mcp", [True, False], ids=["mcp-on", "mcp-off"])
def test_under_a_root_path_mcp_and_the_metadata_answer_as_the_parent_did(provider, seam, mcp):
    """Served under a prefix, the fallback reads the path with the prefix removed, as Starlette's router does."""
    chosen = settings(**WEB) if mcp else Settings(None, None, database_url=settings().database_url, **WEB)
    with TestClient(create_app(chosen, fetch=provider.fetch), base_url=SITE, follow_redirects=False,
                    root_path="/x") as client:
        for method in SIX_METHODS:
            r = client.request(method, "/x/mcp")
            status, headers, body = MCP_401 if mcp else MCP_503
            assert r.status_code == status and r.headers["content-type"] == "application/json", (method, r.status_code)
            assert "x-frame-options" not in r.headers
        meta = client.get("/x" + METADATA_PATH)
        if mcp:
            assert meta.status_code == 200 and meta.headers["content-type"] == "application/json"
            assert meta.json()["resource"] == RESOURCE
        else:
            assert (meta.status_code, meta.text) == (404, "Not Found")
        assert_designed(client.get("/x/nope"), 404, NOT_FOUND, SIGNED_OUT_LINKS if mcp else [("/", "Home")],
                        signed_in=False, hsts=mcp)
        # A prefix that only looks alike is not stripped: "/xy/mcp" under "/x" is no /mcp.
        assert_designed(client.get("/xy/mcp"), 404, NOT_FOUND, SIGNED_OUT_LINKS if mcp else [("/", "Home")],
                        signed_in=False, hsts=mcp)


@pytest.mark.parametrize("root, path, read", [
    ("", "/mcp", "/mcp"),            # no root_path: the path as it is
    ("/x", "/y/mcp", "/y/mcp"),      # the path does not start with it: as it is
    ("/x", "/x", ""),                # the path is the root_path: empty
    ("/x", "/x/mcp", "/mcp"),        # "/" right after the root_path: the rest, from that "/"
    ("/x", "/xy/mcp", "/xy/mcp"),    # a prefix that only looks alike: as it is
])
def test_route_path_reads_the_path_as_the_router_does(root, path, read):
    scope = {"type": "http", "path": path, **({"root_path": root} if root else {})}
    assert web.route_path(scope) == read


@pytest.mark.parametrize("mcp", [True, False], ids=["mcp-on", "mcp-off"])
def test_a_crash_is_the_500_page_in_both_branches(provider, seam, monkeypatch, mcp):
    monkeypatch.setattr(web, "current_user", boom)
    with branch_client(provider, mcp, raise_server_exceptions=False) as client:
        assert_designed(client.get("/"), 500, PROBLEM, [("/", "Home")], signed_in=False, hsts=mcp)


def test_mcp_without_a_token_is_still_401_and_the_metadata_still_answers(client):
    r = rpc(client, "initialize")
    assert r.status_code == 401 and "resource_metadata=" in r.headers["www-authenticate"]
    meta = client.get(METADATA_PATH)
    assert meta.status_code == 200 and meta.json()["resource"] == RESOURCE


def test_the_404_page_never_repeats_the_address_or_a_query(client):
    sign_in(client)
    for r in (client.get(UNROUTED + "?q=zqwyx"), client.get("/day/zqwyx?saved=zqwyy"),
              client.get("/progress/zqwyx")):
        assert r.status_code == 404 and "zqwy" not in r.text
        assert 'name="next"' not in r.text


# ---------------------------------------------------------------- stage 6, step 4: every message page

def test_the_not_built_yet_message_says_your_assistant(web_client, monkeypatch):
    """The one message that named Claude, through a placeholder page switched on for the test."""
    monkeypatch.setitem(web.PLACEHOLDERS, "zqwy", "/zqwy-placeholder")
    client = web_client()
    sign_in(client)
    r = client.get("/zqwy-placeholder")
    assert r.status_code == 200 and "Meanwhile, ask your assistant to read your numbers back." in r.text
    assert "Claude" not in r.text


def test_a_message_page_links_to_today_signed_in_and_home_and_sign_in_signed_out(client):
    expired = client.post("/sign-out")  # signed out, no token
    assert expired.status_code == 403 and card_links(expired.text) == SIGNED_OUT_LINKS
    assert '<h1 class="title">Form expired</h1>' in expired.text
    assert '<p class="muted">Go back, reload the page and try again.</p>' in expired.text
    sign_in(client)
    weigh_in = services.log_bodyweight(only_user().id, {"kg": "80"}, "claude")["id"]
    back = post_as_drawn(client, f"/entries/bodyweight/{weigh_in}/restore")  # not deleted: nothing to undo
    assert back.status_code == 409 and card_links(back.text) == [("/today", "Today")]
    assert '<header class="top">' in back.text and '<h1 class="title">Already back</h1>' in back.text


# ---------------------------------------------------------------- stage 6, step 4: the marks on every write

def location(r) -> str:
    assert r.status_code == 303, (r.status_code, r.text[:200])
    return r.headers["location"]


def test_marked_adds_one_mark_before_any_fragment():
    assert web.marked("https://x.example/day/2026-11-09", "saved", "bodyweight") == \
        "https://x.example/day/2026-11-09?saved=bodyweight"
    assert web.marked("/day/2026-11-09?add=food#food", "saved", "time_zone") == \
        "/day/2026-11-09?add=food&saved=time_zone#food"
    assert web.marked("/day/x", "deleted", "bodyweight:5") == "/day/x?deleted=bodyweight:5"
    assert web.marked("/day/x", "saved", "a b&c") == "/day/x?saved=a+b%26c"


@pytest.mark.parametrize("path, data, kind", [
    ("weigh-in", {"kg": "79.2"}, "bodyweight"),
    ("measurement", {"kind": "waist", "value": "80"}, "measurement"),
    ("food", {"description": "Poha", "kcal": "250"}, "food_entry"),
    ("cardio", {"exercise": "Outdoor Walk", "minutes": "30"}, "cardio_entry"),
])
def test_each_day_write_is_marked_saved_with_its_kind_and_a_duplicate_is_not(client, path, data, kind):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    assert location(post(client, f"/day/{on}/{path}", **data)) == SITE + f"/day/{on}?saved={kind}#top"
    # The same again within minutes is a duplicate: nothing is written, so it is never marked saved.
    assert location(post(client, f"/day/{on}/{path}", **data)) == SITE + f"/day/{on}?saved=unchanged#top"


DAY_REFUSALS = {"food": {"description": "Rice", "kcal": "abc"}, "cardio": {"exercise": "Outdoor Walk", "minutes": "0"},
                "weigh-in": {"kg": "abc"}, "measurement": {"kind": "waist", "value": "abc"}}


def test_each_day_fold_outs_form_posts_to_its_own_id_and_a_refusal_comes_back_open_there(client):
    """The cleanup pass: as Foods' Save a food, each fold-out's form on the day page posts to its own fold-out's id,
    so a refused post (a 400 with the page) lands on the form. Its fields stay required and nothing carries
    autofocus, which Chrome skips when the address has a fragment."""
    sign_in(client)
    on = today_of(only_user()).isoformat()
    page = day_of(client, on)
    ids = set(re.findall(r'\sid="([^"]+)"', page))
    forms = {i: f for i, d in foldouts_of(page).items() for f in d.find_all("form") if f.attrs["method"] == "post"}
    assert {i: f.attrs["action"] for i, f in forms.items()} == {
        f"add-{p}": f"/day/{on}/{p}#add-{p}" for p in ("food", "cardio", "weigh-in", "measurement")}
    assert all(f.attrs["action"].split("#")[1] in ids for f in forms.values())
    from .test_pages_text import parse  # noqa: PLC0415 - test_pages_text imports this file

    for path, data in DAY_REFUSALS.items():
        r = post(client, f"/day/{on}/{path}", **data)
        fold = foldouts_of(r.text)[f"add-{path}"]
        [form] = fold.find_all("form")
        assert r.status_code == 400 and "open" in fold.attrs and form.attrs["action"].endswith(f"#add-{path}"), path
        assert any("required" in c.attrs for c in fold.find_all("input") + fold.find_all("select")), path
        assert all(n.is_("button", "close") for n in parse(r.text).iter() if "autofocus" in n.attrs), path


def test_every_redirect_that_answers_a_day_fold_out_post_ends_in_post_lands(client, monkeypatch):
    """A save, a duplicate (the test above) and a post with no person behind it each end in web.POST_LANDS, so the
    strip is in view and not the form the post's own fragment names."""
    sign_in(client)
    on = today_of(only_user()).isoformat()
    saved = location(post(client, f"/day/{on}/weigh-in", kg="80"))
    assert saved == SITE + f"/day/{on}?saved=bodyweight" + web.POST_LANDS

    async def nobody(request):
        return None

    monkeypatch.setattr(web, "current_user", nobody)
    for path in DAY_REFUSALS:
        assert location(post(client, f"/day/{on}/{path}", **DAY_REFUSALS[path])) == SITE + "/sign-in" + web.POST_LANDS


def test_an_edit_is_marked_with_its_kind_and_an_unchanged_one_is_not(client, stocked):
    on = stocked["today"].isoformat()
    edit = f"/entries/measurement/{stocked['measurements'][0]}/edit"
    assert location(post_as_drawn(client, edit, value="83", date=on)) == SITE + (
        f"/day/{on}?saved=measurement:{stocked['measurements'][0]}:2")
    assert location(post_as_drawn(client, edit, value="83", date=on)) == SITE + f"/day/{on}?saved=unchanged"


def test_an_edit_the_service_finds_unchanged_is_not_marked_saved(client, stocked, monkeypatch):
    on = stocked["today"].isoformat()
    monkeypatch.setattr(services, "edit_entry",
                        lambda *args: {"error": "nothing_to_change", "message": "x", "fix": "y"})
    r = post_as_drawn(client, f"/entries/bodyweight/{stocked['weigh_in']}/edit", kg="70", date=on)
    assert location(r) == SITE + f"/day/{on}?saved=unchanged"


def test_confirm_is_marked_confirmed_and_a_number_already_yours_is_not(client, fed):
    roti, dal, tea = fed["food"]
    day = SITE + f"/day/{fed['today']}"
    assert location(post_as_drawn(client, f"/entries/food_entry/{dal}/confirm")) == day + "?saved=confirmed"
    assert location(post_as_drawn(client, f"/entries/food_entry/{tea}/confirm")) == day + "?saved=unchanged"


def test_undo_is_marked_restored_with_its_kind(client, fed):
    run = fed["run"]
    assert location(post_as_drawn(client, f"/entries/cardio_entry/{run}/delete")) == \
        SITE + f"/day/{fed['today']}?deleted=cardio_entry:{run}:2"
    assert location(post_as_drawn(client, f"/entries/cardio_entry/{run}/restore")) == \
        SITE + f"/day/{fed['today']}?restored=cardio_entry"


def test_unchanged_targets_and_an_unchanged_food_are_never_marked_saved(client, fed):
    r = post(client, "/settings/targets", calorie_target_kcal="")
    assert location(r) == SITE + "/goals?saved=unchanged#top"
    assert 'class="ok' not in client.get(location(r)).text
    # A real change keeps its own mark and its words.
    r = post(client, "/settings/targets", calorie_target_kcal="2000")
    assert location(r) == SITE + "/goals?saved=targets#top"
    assert '<p class="ok">Targets saved.</p>' in client.get(location(r)).text
    r = post_as_drawn(client, f"/foods/{fed['roti']}/edit", serving_label="1 roti", kcal_per_serving="120")
    assert location(r) == SITE + "/foods?saved=unchanged"
    assert 'class="ok' not in client.get(location(r)).text


def test_the_marks_pages_have_words_for_stay_as_they_are(client, fed):
    # Foods' marks are the rebuilt pages' since pass B15: saved, deleted and restored, each naming its kind.
    assert location(post(client, "/foods", name="Idli", serving_label="1 idli", kcal_per_serving="40")) == \
        SITE + "/foods?saved=saved_food#top"
    assert location(post_as_drawn(client, f"/foods/{fed['roti']}/delete")) == SITE + f"/foods?deleted=saved_food:{fed['roti']}:2"
    assert location(post_as_drawn(client, f"/foods/{fed['roti']}/restore")) == SITE + "/foods?restored=saved_food"
    # Settings' since pass B16: each card's own mark, at that card's anchor.
    assert location(post(client, "/settings/claude-can", claude_can="log")) == \
        SITE + "/settings?saved=claude_can#assistant"  # switch decision 1: was read
    assert location(post(client, "/settings", time_zone="Asia/Kolkata", card="zone")) == \
        SITE + "/settings?saved=time_zone#zone"


def test_the_automatic_zone_save_is_marked_time_zone_on_the_page_it_returns_to(client):
    sign_in(client)
    r = post(client, "/settings", time_zone="Asia/Kolkata", next="/day/2026-11-09?add=food#food")
    assert location(r) == SITE + "/day/2026-11-09?add=food&saved=time_zone#food"
    r = post(client, "/settings", time_zone="Europe/London", next="/progress")
    assert location(r) == SITE + "/progress?saved=time_zone"
    assert 'class="ok' not in client.get(location(r)).text
    # The same zone again changes nothing: marked so, on the page it returns to too.
    r = post(client, "/settings", time_zone="Europe/London", next="/progress")
    assert location(r) == SITE + "/progress?saved=unchanged"


@pytest.mark.parametrize("query, passed", [
    ("saved=confirmed", "?saved=confirmed"),
    ("restored=bodyweight", "?restored=bodyweight"),
    ("deleted=bodyweight:5", "?deleted=bodyweight:5"),
    ("restored=x&deleted=bodyweight:5&saved=confirmed", "?saved=confirmed&deleted=bodyweight:5&restored=x"),
    # A value is passed on encoded: it can never become a second mark or another address.
    ("saved=x%26deleted%3Dbodyweight:5", "?saved=x%26deleted%3Dbodyweight:5"),
    ("saved=a%23b%0D%0Ac", "?saved=a%23b%0D%0Ac"),
    ("add=food&kind=lift&notes=x&q=1", ""),  # only the three marks of a write go on
    ("", ""),  # a plain visit to Today stays plain, so it is not calm
])
def test_today_passes_the_marks_on_to_the_day(client, query, passed):
    sign_in(client)
    r = client.get("/today" + ("?" + query if query else ""))
    assert location(r) == SITE + f"/day/{today_of(only_user()).isoformat()}" + passed


# ---------------------------------------------------------------- the fix round: the 500 wrapper's edges

def test_the_same_switch_again_is_marked_unchanged_with_no_strip(client):
    sign_in(client)
    assert only_user().claude_can == "log_delete"  # switch decision 2: a new account's
    r = post(client, "/settings/claude-can", claude_can="log_delete")
    assert location(r) == SITE + "/settings?saved=unchanged#assistant"
    assert 'class="ok' not in client.get(location(r)).text


def full_scope(path: str = "/progress") -> dict:
    return {"type": "http", "method": "GET", "path": path, "root_path": "", "scheme": "https", "query_string": b"",
            "headers": [(b"host", b"spotter.example.app")], "server": ("spotter.example.app", 443)}


def test_a_send_that_fails_while_the_500_page_goes_out_leaves_the_crash_raised(client, logs):
    """The original crash is what leaves PageErrors, never the error of the failed send."""
    sent = []

    async def crashing(scope, receive, send):
        raise RuntimeError("zqwy original")

    async def send(message):
        sent.append(message)
        raise OSError("zqwy client gone")

    async def receive():
        return {"type": "http.disconnect"}

    with pytest.raises(RuntimeError, match="zqwy original"):
        asyncio.run(web.PageErrors(crashing)(full_scope(), receive, send))
    assert [m["type"] for m in sent] == ["http.response.start"]
    assert "The 500 page could not be sent: OSError" in [r.getMessage() for r in logs.records]


def test_a_cancel_while_the_500_page_goes_out_passes_through(client, logs):
    """A cancel is not a failed send: it leaves PageErrors as it came, never swallowed in place of the crash."""
    sent = []

    async def crashing(scope, receive, send):
        raise RuntimeError("zqwy original")

    async def send(message):
        sent.append(message)
        raise asyncio.CancelledError()

    async def receive():
        return {"type": "http.disconnect"}

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(web.PageErrors(crashing)(full_scope(), receive, send))
    assert [m["type"] for m in sent] == ["http.response.start"]
    assert not [r for r in logs.records if "could not be sent" in r.getMessage()]


def test_a_cancelled_request_passes_through_with_nothing_sent(client):
    """A cancelled request is not a crash: nothing is sent. The same harness does send the page on a crash."""
    sent = []

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.disconnect"}

    async def cancelled(scope, receive, send):
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(web.PageErrors(cancelled)(full_scope(), receive, send))
    assert sent == []

    async def crashing(scope, receive, send):
        raise ValueError("zqwy")

    with pytest.raises(ValueError):
        asyncio.run(web.PageErrors(crashing)(full_scope(), receive, send))
    assert [m["type"] for m in sent][:1] == ["http.response.start"] and sent[0]["status"] == 500


def test_a_crash_while_drawing_the_unrouted_404_is_the_500_page(web_client, monkeypatch):
    client = web_client(raise_server_exceptions=False)
    monkeypatch.setattr(web, "not_found_page", boom)
    assert_designed(client.get(UNROUTED), 500, PROBLEM, [("/", "Home")], signed_in=False)


# ---------------------------------------------------------------- stage 6, step 4: the top of Today

def kg(value) -> str:
    return formatting.show(value, "weigh_in", page=True)


def strips_of(page: str) -> list[str]:
    """The words of each strip after a write (class "ok"), up to its first tag."""
    return re.findall(r'<(?:p|div) class="ok[^"]*">\s*([^<]*?)\s*<', page)


def test_a_new_accounts_today_says_what_to_do_first(client):
    """Nothing logged yet: one line to send, and the way to add Spotter. No form in it, no figure, no word of sample data."""
    sign_in(client)
    page = day_of(client, today_of(only_user()).isoformat())
    asked = len(web.held_wants(only_user().id).unasked)
    [hello] = board().main(page).find_all("section", "hello")
    assert hello.attrs["aria-labelledby"] == "hello-title" == hello.find_all("h2")[0].attrs["id"]
    assert [board().text(e) for e in (*hello.find_all("h2"), *hello.find_all("p"), *hello.find_all("code"))] == [
        "Your record starts here", f"Send this to your AI. It asks you {asked} questions. After that, tell it what you ate, "
        "lifted or did.", "Hey, can you help me set up Spotter?"]
    assert [(a.attrs["href"], a.text()) for a in hello.find_all("a")] == [("/setup", "Not added yet? How to add it")]
    assert not hello.find_all("form") and "sample" not in page.casefold()
    # Under it the row More alone, with the forms: no food, no weigh-in and no lifts are drawn or counted.
    assert board().panels(page) == ["More"] and not_logged(page) is None and list(foldouts_of(page)) == [
        "add-food", "add-cardio", "add-weigh-in", "add-measurement"]
    assert 'class="big"' not in page and "Eaten" not in page and "kcal" not in hello.text()


def test_a_new_account_on_another_day_shows_the_food_state_without_yet(client):
    sign_in(client)
    yesterday = (today_of(only_user()) - timedelta(days=1)).isoformat()
    page = day_of(client, yesterday)
    assert board().panels(page) == ["Eaten", "More"]
    assert eaten_of(page) == {"name": "Eaten", "figure": "No food logged", "under": ["No calorie target set"], "left": None,
                              "macros": {}, "below": []}
    assert not_logged(page) == ("Not logged on this day",
                                "Food, lifts, cardio, a weigh-in and measurements. Tell your AI and it shows here.")
    assert f'<form method="post" action="/day/{yesterday}/food#add-food">' in foldout_of(page)
    assert "Your record starts here" not in page and " yet" not in board().text(board().main(page))


def test_a_day_with_food_shows_the_days_kcal_big_with_its_unit(client, fed):
    page = day_of(client, fed["today"])
    food = eaten_of(page)
    assert (food["name"], food["figure"]) == ("Eaten today so far", "460 kcal")
    assert food["under"][0] == "No calorie target set. Set one"
    assert '<p class="big" data-big>460\u00a0kcal</p>' in page
    assert board().panels(page) == ["Eaten today so far", "Cardio", "Body weight", "More"]
    said = board().rows(page)
    assert (said["Weigh-in today"], said["Treadmill Run"]) == ("80 kg", "30:00")
    assert not_logged(page) == ("Not logged today", "Lifts and measurements. Tell your AI and it shows here.")
    assert f'action="/day/{fed["today"]}/food#add-food"' in page and 'id="add-food"' in page
    assert "Your record starts here" not in page


def test_food_that_totals_zero_is_a_day_with_food(client):
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.log_food(uid, {"entries": [{"description": "Black coffee", "kcal": 0}]}, "claude")
    page = day_of(client, today_of(only_user()).isoformat())
    food = eaten_of(page)
    assert (food["name"], food["figure"]) == ("Eaten today so far", "0 kcal") and "No food yet" not in page


@pytest.mark.parametrize("target, eaten, line, left", [
    (None, 460, "No calorie target set. Set one", None),
    (2000, 460, "of 2,000 kcal", "1,540 kcal left"),
    (1000, 1160, "of 1,000 kcal", "160 kcal over"),
    (1200, 1200, "of 1,200 kcal", "0 kcal left"),
])
def test_the_line_under_the_number_is_the_target_and_the_dial_says_what_is_left(client, target, eaten, line, left):
    sign_in(client)
    uid = only_user().id
    if target is not None:
        assert "error" not in services.update_settings(uid, {"calorie_target_kcal": target}, "web")
    assert "error" not in services.log_food(uid, {"entries": [{"description": "Thali", "kcal": eaten}]}, "claude")
    page = day_of(client, today_of(only_user()).isoformat())
    # The dial is named by its 2 figures, for who does not see it. With no target there is no dial, and the way to set one.
    [food] = [p for p in board().main(page).find_all("section", "panel") if "of-food" in p.classes]
    assert [board().described(s) for s in food.find_all("svg")] == (
        [f"Eaten. {formatting.show(eaten, 'kcal')} of {formatting.show(target, 'kcal')}"] if target else [])
    assert ('<a href="/goals#targets">Set one</a>' in page) is (target is None)
    assert (eaten_of(page)["under"], eaten_of(page)["left"]) == ([line], left)


def test_the_target_line_shows_on_a_day_with_no_food_too(client, monkeypatch):
    sign_in(client)
    yesterday = (today_of(only_user()) - timedelta(days=1)).isoformat()
    day_before = (today_of(only_user()) - timedelta(days=2)).isoformat()
    with monkeypatch.context() as clock:  # set yesterday: a day has the target it had
        at = db.utcnow() - timedelta(days=1)
        clock.setattr(db, "utcnow", lambda: at)
        services.update_settings(only_user().id, {"calorie_target_kcal": 2000}, "web")
    for on, line in ((day_before, "No calorie target set"), (yesterday, "2,000 kcal is the target")):
        food = eaten_of(day_of(client, on))
        assert (food["figure"], food["under"]) == ("No food logged", [line]), on


def test_what_another_day_holds_is_drawn_there_and_named_as_not_logged_today(client):
    sign_in(client)
    uid = only_user().id
    today = today_of(only_user())
    yesterday = (today - timedelta(days=1)).isoformat()
    squat = [{"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]
    for result in (services.log_bodyweight(uid, {"kg": "79", "date": yesterday}, "claude"),
                   services.log_lifts(uid, {"date": yesterday, "sets": squat}, "claude"),
                   services.log_cardio(uid, {"exercise": "Outdoor Walk", "minutes": 45, "date": yesterday}, "claude"),
                   services.log_food(uid, {"entries": [{"description": "Poha", "kcal": 250}]}, "claude")):
        assert "error" not in result, result
    on_today = day_of(client, today.isoformat())
    assert not_logged(on_today) == ("Not logged today",
                                    "Lifts, cardio, a weigh-in and measurements. Tell your AI and it shows here.")
    assert board().panels(on_today) == ["Eaten today so far", "Body weight", "More"]
    assert board().rows(board().panel(on_today, "Body weight")) == {}  # the trend, and no weigh-in of today
    before = day_of(client, yesterday)
    assert board().panels(before) == ["Eaten", "Lifts", "Cardio", "Also logged", "More"]
    assert (eaten_of(before)["name"], eaten_of(before)["figure"]) == ("Eaten", "No food logged")
    assert {name: board().rows(board().panel(before, name)) for name in ("Lifts", "Cardio", "Also logged")} == {
        "Lifts": {"Back Squat": "Sets of 5 60 kg", "The whole session": ""}, "Cardio": {"Outdoor Walk": "45:00"},
        "Also logged": {"Weigh-in": "79 kg"}}
    assert not_logged(before) == ("Not logged on this day", "Food and measurements. Tell your AI and it shows here.")


def test_what_today_holds_is_drawn_and_named_as_not_logged_on_another_day(client):
    sign_in(client)
    uid = only_user().id
    today = today_of(only_user())
    bench = [{"exercise": "Bench Press", "weight_kg": 40, "reps": 8}]
    for result in (services.log_bodyweight(uid, {"kg": "80.25"}, "claude"),
                   services.log_lifts(uid, {"sets": bench}, "claude"),
                   services.log_cardio(uid, {"exercise": "Treadmill Run", "minutes": 75, "distance_km": 12}, "claude"),
                   services.log_cardio(uid, {"exercise": "Outdoor Walk", "minutes": 20}, "claude")):
        assert "error" not in result, result
    page = day_of(client, today.isoformat())
    # The weigh-in as logged, and each activity with its own time: nothing is added up.
    assert board().panels(page) == ["Eaten today", "Lifts", "Cardio", "Body weight", "More"]
    assert {name: board().rows(board().panel(page, name)) for name in ("Lifts", "Cardio", "Body weight")} == {
        "Lifts": {"Bench Press": "Sets of 8 40 kg", "The whole session": ""},
        "Cardio": {"Treadmill Run": "1:15:00", "Outdoor Walk": "20:00"}, "Body weight": {"Weigh-in today": "80.25 kg"}}
    assert (eaten_of(page)["name"], eaten_of(page)["figure"]) == ("Eaten today", "No food yet")
    assert not_logged(page) == ("Not logged today", "Food and measurements. Tell your AI and it shows here.")
    two_ago = day_of(client, today - timedelta(days=2))
    assert board().panels(two_ago) == ["Eaten", "More"]
    assert not_logged(two_ago) == ("Not logged on this day",
                                   "Food, lifts, cardio, a weigh-in and measurements. Tell your AI and it shows here.")


DAY_STRIP_CASES = [
    ("saved=bodyweight", "Weigh-in saved."),
    ("saved=measurement", "Measurement saved."),
    ("saved=lift_session", "Lift session saved."),
    ("saved=food_entry", "Food entry saved."),
    ("saved=cardio_entry", "Cardio session saved."),
    ("saved=confirmed", "Estimate confirmed."),
    ("restored=bodyweight", "Weigh-in restored."),
    ("restored=lift_session", "Lift session restored."),
    # One strip only: the Undo strip first, then deleted, saved and restored.
    ("saved=bodyweight&restored=measurement", "Weigh-in saved."),
    ("restored=measurement&saved=confirmed", "Estimate confirmed."),
    ("saved=unchanged&restored=cardio_entry", "Cardio session restored."),
]


@pytest.mark.parametrize("query, words", DAY_STRIP_CASES)
def test_each_strip_says_its_words_by_its_address(client, query, words):
    sign_in(client)
    page = day_of(client, f"{today_of(only_user()).isoformat()}?{query}")
    assert strips_of(page) == [words]
    assert f'<p class="ok">{words}</p>' in page
    assert '<div class="ok undo">' not in page and "/restore" not in page


def test_the_undo_strip_names_the_kind_and_carries_its_form(client, stocked):
    on = stocked["today"].isoformat()
    page = day_of(client, f"{on}?deleted=bodyweight:{stocked['weigh_in']}&saved=measurement")
    assert strips_of(page) == ["Weigh-in deleted."]
    strip = re.search(r'<div class="ok undo">(.*?)</div>', page, re.S).group(1)
    assert f'<form method="post" action="/entries/bodyweight/{stocked["weigh_in"]}/restore" class="inline">' in strip
    assert f'value="{session_of(client)["csrf"]}"' in strip and '<button class="link">Undo</button>' in strip


@pytest.mark.parametrize("query", ["saved=unchanged", "saved=time_zone", "saved=x", "saved=goal", "saved=1",
                                   "restored=goal", "restored=sample", "restored=confirmed", "deleted=bodyweight",
                                   "saved=sample", "deleted=sample",
                                   "saved=Bodyweight", "saved=%3Cb%3Eweigh%3C%2Fb%3E", "add=food", "saved=",
                                   "saved=unchanged&add=food", "saved=time_zone&add=food"])
def test_no_strip_for_unchanged_the_zone_or_a_value_the_table_does_not_name(client, query):
    sign_in(client)
    page = day_of(client, f"{today_of(only_user()).isoformat()}?{query}")
    assert 'class="ok' not in page and "/restore" not in page
    assert "<b>weigh" not in page and "&lt;b&gt;" not in page  # the address is never echoed


def test_day_strip_reads_only_the_tables():
    assert web.day_strip({}) is None
    assert web.day_strip({"saved": "unchanged"}) is None and web.day_strip({"saved": "time_zone"}) is None
    assert web.day_strip({"deleted": "food_entry:7"}) == {"words": "Food entry deleted.", "undo": ("food_entry", "7")}
    assert web.day_strip({"deleted": "sample"}) is None and web.day_strip({"saved": "sample"}) is None
    for kind, words in ((kind, web.PAGE_WORDS[kind]) for kind in web.EDIT_FIELDS):
        assert web.day_strip({"saved": kind})["words"] == f"{words} saved."
        assert web.day_strip({"restored": kind})["words"] == f"{words} restored."


def test_the_top_of_today_runs_head_strip_food_then_more(client, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(services, "account_empty", lambda *a: {"empty": False})
    page = day_of(client, f"{today_of(only_user()).isoformat()}?saved=confirmed")
    order = ['<header class="head">', "<h1>Today</h1>", '<p class="ok">Estimate confirmed.</p>', '<div class="board">',
             '<h2 id="food-title">Eaten today</h2>', '<details id="more">']
    at = [page.index(mark) for mark in order]
    assert at == sorted(at) and all(page.count(mark) == 1 for mark in order)
    head = page[at[0]:page.index("</header>", at[0])]
    assert '<nav class="day-nav" aria-label="Days">' in head and "Next day" not in page
    assert re.search(r'<a class="back" href="/day/[\d-]+" rel="prev">Previous day</a>', head)


def shape(node) -> tuple[str, ...]:
    """An element as its tag and its classes, for comparing a page's structure."""
    return (node.tag, *node.classes)


@pytest.mark.parametrize("address", ["{today}?saved=confirmed", "{yesterday}?saved=confirmed"])
def test_the_page_holds_exactly_its_parts(client, monkeypatch, address):
    """Read as a tree, not as text: main's own children run the head, the strip, today's questions, then the board, which
    holds the panels and nothing else. The questions still to answer are counted in one place."""
    sign_in(client)
    monkeypatch.setattr(services, "account_empty", lambda *a: {"empty": False})
    today = today_of(only_user())
    on_today = "{today}" in address
    page = day_of(client, address.format(today=today.isoformat(), yesterday=(today - timedelta(days=1)).isoformat()))
    children = board().main(page).elements()
    head = [("header", "head")] if on_today else [("header", "head", "plain"), ("nav", "day-nav")]
    asked = [("p", "note", "asked")] if on_today else []
    assert [shape(c) for c in children] == [*head, ("p", "ok"), *asked, ("div", "board")]
    # The week is in today's head alone, folded, with the way to the day before.
    folded = [shape(e) for e in children[0].find_all("details")[0].elements()] if on_today else []
    assert folded == ([("summary",), ("nav", "week"), ("p", "note"), ("nav", "day-nav")] if on_today else [])
    assert [shape(c)[:2] for c in children[-1].elements()] == [("section", "panel")] * 2
    assert board().panels(page) == ["Eaten today" if on_today else "Eaten", "More"]
    count = f"{len(web.held_wants(only_user().id).unasked)} questions"
    assert board().text(board().main(page)).count(count) == (1 if on_today else 0)


def test_todays_h1_is_today_with_the_day_beside_it(client, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc))
    page = day_of(client, "2026-11-10")
    assert "<h1>Today</h1><em>Tue 10 Nov</em>" in page and page.count("<h1>") == 1
    assert "<h1>Sunday 1 November</h1></header>" in day_of(client, "2026-11-01")


def main_said(page: str) -> dict:
    """What a page's main carries, whole: its class, its id, and the person's own today, for a page left open past midnight.
    How long that day lasts yet is held to be seconds of one day, then left out, as it falls while the test runs."""
    held = dict(reader().main(page).attrs)
    assert 0 < int(held.pop("data-today-lasts")) <= 24 * 60 * 60
    return held


def test_a_past_day_has_both_links_the_past_class_and_eaten(client, stocked):
    page, today = day_of(client, stocked["yesterday"]), f"{SITE}/day/{stocked['today'].isoformat()}"
    assert main_said(page) == {"class": "page today past", "id": "main", "data-today": today}
    nav = re.search(r'<nav class="day-nav" aria-label="Days">.*?</nav>', page, re.S).group(0)
    before = (date.fromisoformat(stocked["yesterday"]) - timedelta(days=1)).isoformat()
    assert re.findall(r'<a class="(?:back|next)" href="/day/([\d-]+)" rel="(prev|next)">(\w+ day)</a>', nav) == [
        (before, "prev", "Previous day"), (stocked["today"].isoformat(), "next", "Next day")]
    assert eaten_of(page)["name"] == "Eaten" and "Eaten today" not in page
    assert main_said(day_of(client, stocked["today"].isoformat())) == {"class": "page today", "id": "main", "data-today": today}


def test_a_day_after_today_is_a_past_day(client):
    sign_in(client)
    user = only_user()
    services.update_settings(user.id, {"time_zone": "Pacific/Kiritimati"}, "web")  # UTC+14
    services.log_bodyweight(user.id, {"kg": "70"}, "claude")
    later = today_of(user).isoformat()
    services.update_settings(user.id, {"time_zone": "Pacific/Pago_Pago"}, "web")  # UTC-11
    today = today_of(user).isoformat()
    page = day_of(client, later)
    # Its own address is not the person's today, which is the day before it.
    assert main_said(page) == {"class": "page today past", "id": "main", "data-today": f"{SITE}/day/{today}"} and today < later
    assert eaten_of(page)["name"] == "Eaten"
    assert board().rows(board().panel(page, "Also logged")) == {"Weigh-in": "70 kg"}
    assert not_logged(page) == ("Not logged on this day",
                                "Food, lifts, cardio and measurements. Tell your AI and it shows here.")
    assert 'rel="prev">Previous day</a>' in page and h1_text(page) == (formatting.day_heading(later, today), None)
    assert "Your record starts here" not in page


@pytest.mark.parametrize("kcal, shown", [(1234, "1,234"), (460, "460"), (0, "0"), (5000, "5,000")])
def test_the_days_kcal_is_one_large_plain_number(client, kcal, shown):
    sign_in(client)
    assert "error" not in services.log_food(only_user().id, {"entries": [{"description": "Thali", "kcal": kcal}]},
                                            "claude")
    page = day_of(client, today_of(only_user()).isoformat())
    assert formatting.show(kcal, "kcal", unit=False) == shown
    # The one figure the script changes while a meal is open, whole and in plain text.
    assert re.findall(r"<p[^>]* data-big>(.*?)</p>", page) == [f"{shown}\u00a0kcal"]
    [food] = [p for p in board().main(page).find_all("section", "panel") if "of-food" in p.classes]
    assert [board().text(p) for p in food.find_all("p", "big")] == [f"{shown} kcal"]  # read once


def test_no_rolling_number_without_a_number(client):
    sign_in(client)
    assert 'class="roll' not in day_of(client, today_of(only_user()).isoformat())  # a new account
    yesterday = (today_of(only_user()) - timedelta(days=1)).isoformat()
    assert 'class="roll' not in day_of(client, yesterday)  # No food


def says_claude(*nodes) -> list[str]:
    """Every text of these nodes, and every attribute that is read out, that names Claude."""
    said = [n.text() for n in nodes] + [v for n in nodes for one in (n, *n.iter()) for k, v in one.attrs.items()
                                        if k in tr.READ_ATTRIBUTES]
    return [words for words in said if re.search(r"claude", words, re.I)]


@pytest.mark.parametrize("state", ["new", "food", "none", "past", "strip"])
def test_the_top_of_today_never_says_claude(client, state):
    sign_in(client)
    today = today_of(only_user())
    address = today.isoformat()
    if state in ("food", "strip"):
        stock_food(only_user())
    if state == "none":
        services.log_bodyweight(only_user().id, {"kg": "80"}, "claude")
    if state == "past":
        address = (today - timedelta(days=3)).isoformat()
    if state == "strip":
        address += "?saved=confirmed"
    main = board().main(day_of(client, address))
    assert ("Your record starts here" if state == "new" else "Eaten") in main.text()
    assert ("Estimate confirmed." in main.text()) is (state == "strip")
    assert says_claude(main) == []


# ---------------------------------------------------------------- stage 6, step 4: the Food card

def food_parts(page: str) -> list:
    """What the page holds of food: its panel, which a new account's has not, and the Add food form."""
    main = board().main(page)
    return [n for n in main.iter() if n.attrs.get("aria-labelledby") == "food-title" or n.attrs.get("id") == "add-food"]


def foldout_of(page: str) -> str:
    return re.search(r'<details class="add" id="add-food"[^>]*>.*?</details>', page, re.S).group(0)


def test_the_meals_run_breakfast_to_snack_and_an_empty_meal_is_not_drawn(client):
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.log_food(uid, {"entries": [
        {"description": "Biscuits", "kcal": 90, "meal": "snack"},
        {"description": "Poha", "kcal": 250, "meal": "breakfast"}]}, "claude")
    page = day_of(client, today_of(only_user()).isoformat())
    meals = board().rows(board().panel(page, "Eaten today so far"))
    assert list(meals.items()) == [("Breakfast", "250 kcal"), ("Snack", "90 kcal")]
    assert eaten_lines(page) == [("Breakfast", "Poha", "250 kcal", "You said."), ("Snack", "Biscuits", "90 kcal", "You said.")]
    assert "No food" not in page and "Food" not in not_logged(page)[1]
    # With all 4, in the day's order whatever the order they were logged in.
    assert "error" not in services.log_food(uid, {"entries": [
        {"description": "Dosa", "kcal": 300, "meal": "dinner"},
        {"description": "Thali", "kcal": 650, "meal": "lunch"}]}, "claude")
    page = day_of(client, today_of(only_user()).isoformat())
    assert list(board().rows(board().panel(page, "Eaten today so far"))) == ["Breakfast", "Lunch", "Dinner", "Snack"]


def test_the_food_panel_is_named_by_its_head_and_more_links_to_saved_foods(client):
    sign_in(client)
    page = day_of(client, today_of(only_user()) - timedelta(days=1))
    food = board().panel(page, "Eaten")
    [head] = food.find_all("h2")
    assert food.tag == "section" and food.attrs["aria-labelledby"] == head.attrs["id"] == "food-title"
    for held in (page, day_of(client, today_of(only_user()))):  # a new account's today, which has no food panel, too
        links = board().row(held, "More").find_all("a", "go")
        assert [(a.attrs["href"], a.text()) for a in links] == [("/foods", "Saved foods")]


def log_one(monkeypatch, kind: str) -> dict:
    """One food entry of each kind the Food card draws, logged as the assistant would."""
    uid = only_user().id
    if kind.startswith("saved"):
        roti = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
        entry = {"saved_food_id": roti["id"], "servings": 3}
        if kind == "saved, its own description":
            entry["description"] = "Three rotis with ghee"
    elif kind == "usda":
        monkeypatch.setattr(services.food.usda, "food", lambda fdc: ({
            "fdc_id": fdc, "description": "Bananas, raw", "data_type": "SR Legacy", "kcal_per_100g": 89.0}, None))
        entry = {"usda_fdc_id": 173944, "grams": 150}
    elif kind == "stated":
        entry = {"description": "Thali", "kcal": 650}
    else:
        entry = {"description": "Biryani", "kcal": 700, "estimated": True, "portion": "1"}
    result = services.log_food(uid, {"entries": [{**entry, "meal": "lunch"}]}, "claude")
    assert "error" not in result, result
    return result


@pytest.mark.parametrize("kind, name, kcal, small", [
    ("saved", "Roti", "360 kcal", "3 rotis. Saved food."),
    ("saved, its own description", "Roti", "360 kcal", "3 rotis. Saved food. Three rotis with ghee"),
    ("usda", "Bananas, raw", "134 kcal", "150 g. USDA."),
    ("stated", "Thali", "650 kcal", "You said."),
    ("estimate", "Biryani", "700 kcal", "1. Estimate."),  # its portion, "1"
])
def test_each_kind_of_entry_draws_its_lines_its_source_and_its_actions(client, monkeypatch, kind, name, kcal, small):
    sign_in(client)
    [entry_id] = log_one(monkeypatch, kind)["ids"]
    [entry] = board().foods(day_of(client, today_of(only_user()).isoformat()))
    assert (entry["meal"], entry["name"], entry["kcal"], entry["small"], entry["note"]) == ("Lunch", name, kcal, small, None)
    # Confirm on an estimate only, Edit and Delete on every entry.
    confirm = [("Confirm", f"/entries/food_entry/{entry_id}/confirm")] if kind == "estimate" else []
    assert actions_of(entry["row"]) == [*confirm, ("Edit", f"/entries/food_entry/{entry_id}/edit"),
                                        ("Delete", f"/entries/food_entry/{entry_id}/delete")]
    assert {f.attrs["method"] for f in entry["row"].find_all("form")} == {"post"}


def test_the_source_of_a_food_is_said_apart_from_its_figure(client, fed):
    held = board().foods(day_of(client, fed["today"]))
    assert [f["kcal"] for f in held] == ["40 kcal", "240 kcal", "180 kcal"]
    figures = [f["row"].elements()[1] for f in held]
    assert [n.tag for n in figures] == ["span"] * 3 and not [n for n in figures if n.elements()]
    # In the small line, the last sentence of it: after how much, and never inside a figure.
    assert [f["small"].split(". ")[-1] for f in held] == ["You said.", "Saved food.", "Estimate."]
    assert [len(f["row"].find_all("small")) for f in held] == [1, 1, 1]


@pytest.mark.parametrize("entry, shown", [
    ({"saved_food_name": "Roti (sample)", "description": "Roti (sample)"}, "Roti (sample)"),
    ({"saved_food_name": None, "description": "Tea (sample)"}, "Tea (sample)"),
    ({"saved_food_name": "", "description": "My lunch"}, "My lunch"),
    ({"saved_food_name": None, "description": None}, ""),
    ({"saved_food_name": "Dal", "description": "Dal tadka"}, "Dal"),
])
def test_the_name_on_line_one_is_the_saved_foods_name_else_the_description_as_written(entry, shown):
    assert web.food_name(entry) == shown


@pytest.mark.parametrize("estimate, target, add_back", [
    (False, None, False),
    (True, None, False),
    (False, 2000, False),
    (False, None, True),
    (True, 2000, True),
])
def test_each_total_shows_by_its_condition(client, estimate, target, add_back):
    sign_in(client)
    uid = only_user().id
    changes = {"add_back_exercise_kcal": add_back, **({"calorie_target_kcal": target} if target else {})}
    assert "error" not in services.update_settings(uid, changes, "web")
    entries = [{"description": "Thali", "kcal": 1500}] + ([{"description": "Lassi", "kcal": 500, "estimated": True, "portion": "1"}]
                                                          if estimate else [])
    assert "error" not in services.log_food(uid, {"entries": entries}, "claude")
    page = day_of(client, today_of(only_user()).isoformat())
    numbers = services.get_log(uid, today_of(only_user()).isoformat(), 1)["days"][0]["food"]
    want = {"name": "Eaten today so far", "figure": formatting.show(numbers["total_kcal"], "kcal"), "left": None, "macros": {},
            "under": ["No calorie target set. Set one"], "below": []}
    if target:
        want["under"] = [f"of {formatting.show(target, 'kcal')}"]
        want["left"] = formatting.show(numbers["remaining_kcal"], "kcal_left")
    if estimate:
        want["under"].append(f"{formatting.show(numbers['estimated_kcal'], 'kcal')} estimated, "
                             f"{formatting.show(numbers['estimated_share_pct'], 'percent')}")
    if add_back:
        want["below"] = [f"{formatting.show(numbers['net_kcal'], 'net_kcal')} net, food minus cardio."]
    assert eaten_of(page) == want


def test_an_estimate_of_zero_kcal_still_shows_the_estimates_line(client):
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.log_food(uid, {"entries": [{"description": "Thali", "kcal": 500},
                                                              {"description": "Pickle", "kcal": 0, "estimated": True, "portion": "1"}]},
                                            "claude")
    page = day_of(client, today_of(only_user()).isoformat())
    assert eaten_of(page)["under"] == ["No calorie target set. Set one", "0 kcal estimated, 0%"]


def test_over_target_the_dial_says_over(client):
    sign_in(client)
    uid = only_user().id
    services.update_settings(uid, {"calorie_target_kcal": 1000}, "web")
    services.log_food(uid, {"entries": [{"description": "Thali", "kcal": 1160}]}, "claude")
    page = day_of(client, today_of(only_user()).isoformat())
    assert "-160" not in page and eaten_of(page)["left"] == "160 kcal over"


def test_the_food_panel_says_no_of_which_and_brackets_no_figure(client):
    sign_in(client)
    uid = only_user().id
    services.update_settings(uid, {"calorie_target_kcal": 2000, "add_back_exercise_kcal": True}, "web")
    stock_food(only_user())
    text = " ".join(board().text(part) for part in food_parts(day_of(client, today_of(only_user()).isoformat())))
    assert "180 kcal estimated" in text and "kcal net, food minus cardio" in text
    assert not re.search(r"\bof which\b", text, re.I)
    assert not re.search(r"\([^()]*\d[^()]*\)", text), text  # no figure inside brackets


def test_the_fold_out_is_closed_by_default_and_open_by_its_mark(client, fed):
    on = fed["today"]
    closed = foldout_of(day_of(client, on))
    assert closed.startswith('<details class="add" id="add-food">\n  <summary>Add food</summary>')
    assert '<details id="more">' in day_of(client, on)
    for query in ("add=food", "add=weigh-in&add=food", "add=food&add=weigh-in", "saved=food_entry&add=food"):
        page = day_of(client, f"{on}?{query}")
        assert foldout_of(page).startswith('<details class="add" id="add-food" open>'), query
        assert '<details id="more" open>' in page, query  # the row it is in opens with it
    for query in ("add=weigh-in", "add=", "add=Food", "saved=food_entry", "addfood=1"):
        assert foldout_of(day_of(client, f"{on}?{query}")).startswith('<details class="add" id="add-food">'), query
    page = day_of(client, f"{on}?add=food")
    assert page.count('id="add-food"') == 1 and '<form id="add-food"' not in page


def test_the_fold_out_holds_the_contracts_fields_and_button(client):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    out = foldout_of(day_of(client, on))
    assert "<summary>Add food</summary>" in out and f'<form method="post" action="/day/{on}/food#add-food">' in out
    labels = re.findall(r'<label for="([^"]+)">([^<]+)</label>', out)
    assert labels == [("food-description", "Food"), ("food-kcal", "Calories (kcal)"), ("food-meal", "Meal"),
                      ("food-portion", "How much you had"), ("food-protein_g", "Protein (g)"),
                      ("food-carbs_g", "Carbs (g)"), ("food-fat_g", "Fat (g)")]  # macros-and-asking.md
    assert '<input id="food-kcal" name="kcal" inputmode="numeric" required autocomplete="off">' in out
    assert '<input id="food-description" name="description" required maxlength="200" autocomplete="off">' in out
    choices = re.findall(r'<option value="([^"]*)">([^<]+)</option>', out)
    assert choices == [("", "By the clock"), ("breakfast", "Breakfast"), ("lunch", "Lunch"), ("dinner", "Dinner"),
                       ("snack", "Snack")]
    assert '<div class="form-actions"><button class="primary">Save food</button></div>' in out
    assert re.search(r'<div class="field-row">\s*<div class="field">\s*<label for="food-kcal">', out)


@pytest.mark.parametrize("data, field, says", [
    ({"description": "", "kcal": "100", "meal": ""}, "description", "Give a description, up to 200 characters."),
    ({"description": "Rice", "kcal": "abc", "meal": "dinner"}, "kcal",
     "That kcal was not saved: give a number from 0 to 5,000. It is kept as a whole number."),
    ({"description": "Rice", "kcal": "6000", "meal": ""}, "kcal",
     "That kcal was not saved: give a number from 0 to 5,000. It is kept as a whole number."),
    ({"description": "Rice", "kcal": "100", "meal": "brunch"}, "meal", "Choose breakfast, lunch, dinner or snack."),
])
def test_a_food_error_opens_the_fold_out_under_its_field_tied_to_its_input(client, data, field, says):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    r = post(client, f"/day/{on}/food", **data)
    assert r.status_code == 400
    out = foldout_of(r.text)
    assert out.startswith('<details class="add" id="add-food" open>') and '<details id="more" open>' in r.text
    control = "select" if field == "meal" else "input"
    box = re.search(rf'<div class="field has-error">\s*<label for="food-{field}">[^<]*</label>\s*<{control} [^>]*>.*?'
                    rf'<p class="error" id="food-{field}-error">([^<]*)</p>\s*</div>', out, re.S)
    assert box and box.group(1) == says
    tag = re.search(rf'<{control} id="food-{field}"[^>]*>', out).group(0)
    assert 'aria-invalid="true"' in tag and f'aria-describedby="food-{field}-error"' in tag
    assert out.count('aria-invalid="true"') == 1 and out.count('class="error"') == 1 and out.count("has-error") == 1
    # What was typed stays.
    if data["description"]:
        assert f'name="description" value="{data["description"]}"' in out
    if data["kcal"]:
        assert f'name="kcal" value="{data["kcal"]}"' in out
    if data["meal"] in web.MEALS:
        assert f'<option value="{data["meal"]}" selected>' in out
    else:
        assert "selected" not in out


def test_a_refusal_the_form_has_no_field_for_sits_in_the_fold_out_whole(client, monkeypatch):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    monkeypatch.setattr(services, "log_food", lambda *a: {"error": "date_too_old", "message": "x", "fix": "y"})
    r = post(client, f"/day/{on}/food", description="Rice", kcal="100")
    assert r.status_code == 400
    out = foldout_of(r.text)
    assert out.startswith('<details class="add" id="add-food" open>')
    assert re.search(r'<form method="post" action="[^"]+">\s*<input type="hidden" name="csrf_token" value="[^"]+">\s*'
                     r'<div class="error"><p>That date cannot be used: [^<]+</p></div>', out)
    assert "aria-invalid" not in out and '<p class="error"' not in out


def test_another_forms_error_leaves_the_food_fold_out_closed(client):
    sign_in(client)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/weigh-in", kg="abc")
    assert r.status_code == 400 and foldout_of(r.text).startswith('<details class="add" id="add-food">')
    assert {i: "open" in d.attrs for i, d in foldouts_of(r.text).items()} == {
        "add-food": False, "add-cardio": False, "add-weigh-in": True, "add-measurement": False}


@pytest.mark.parametrize("servings, label, says", [
    (2, "1 roti", "2 rotis"), (2, "1 medium apple", "2 medium apples"), (1, "1 roti", "1 roti"),
    (2, "100 g", "2 × 100 g"), (2, None, "2"),
])
def test_on_the_page_a_no_break_space_goes_before_the_serving_words(servings, label, says):
    assert web.serving_text(servings, label, page=True) == says
    assert web.serving_text(servings, label) == says.replace(" ", " ")


@pytest.mark.parametrize("state", ["empty", "fed", "add", "error", "four weeks", "past"])
def test_the_food_panel_and_its_form_never_say_claude(client, state):
    sign_in(client)
    uid = only_user().id
    on = today_of(only_user())
    if state in ("fed", "add", "past"):
        stock_food(only_user())
    if state == "four weeks":
        four_weeks(uid)
    address = on.isoformat() + ("?add=food" if state == "add" else "")
    if state == "past":
        address = (on - timedelta(days=1)).isoformat()
    if state == "error":
        page = post(client, f"/day/{on.isoformat()}/food", description="Rice", kcal="abc").text
    else:
        page = day_of(client, address)
    parts = food_parts(page)
    assert len(parts) == (1 if state in ("empty", "error") else 2)  # a new account's today has the form alone
    assert says_claude(*parts) == []


def test_food_that_totals_zero_still_draws_the_panel_with_its_totals(client):
    """A logged 0 kcal entry is food: the panel shows it, 0 kcal in all and, with add-back on, 0 kcal net."""
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.update_settings(uid, {"add_back_exercise_kcal": True}, "web")
    assert "error" not in services.log_food(uid, {"entries": [{"description": "Black coffee", "kcal": 0}]}, "claude")
    page = day_of(client, today_of(only_user()).isoformat())
    assert [line[1:] for line in eaten_lines(page)] == [("Black coffee", "0 kcal", "You said.")]
    food = eaten_of(page)
    assert food["figure"] == "0 kcal" and food["below"] == ["0 kcal net, food minus cardio."]
    assert "No food" not in page and "Food" not in not_logged(page)[1]


def test_what_was_typed_comes_back_escaped(client):
    sign_in(client)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/food", description='<b>"Rice"</b>', kcal="abc")
    out = foldout_of(r.text)
    assert 'value="&lt;b&gt;&#34;Rice&#34;&lt;/b&gt;"' in out and "<b>" not in out


# ---------------------------------------------------------------- stage 6, step 4: the side cards

# The three side fold-outs: (id, the mark that opens it, its card).
SIDE_FOLDOUTS = (("add-cardio", "cardio"), ("add-weigh-in", "weigh-in"), ("add-measurement", "measurement"))


def foldouts_of(page: str) -> dict:
    """Every details.add on the page by its id."""
    from .test_pages_text import parse  # noqa: PLC0415 - test_pages_text imports this file

    return {d.attrs["id"]: d for d in parse(page).find_all("details", "add")}


def test_a_lift_session_shows_its_lifts_its_sets_its_bests_and_its_notes(client, stocked):
    page = day_of(client, stocked["today"].isoformat())
    lifts = board().panel(page, "Lifts")
    # The lift with its sets' reps and its weight while closed; opened, each new best in the service's words, then each set.
    assert board().rows(lifts) == {"Back Squat": "Sets of 5 5 5 65 kg", "The whole session": ""}
    squat, whole = board().row(lifts, "Back Squat"), board().row(lifts, "The whole session")
    texts = [b["text"] for b in services.get_log(only_user().id, stocked["today"].isoformat(), 1)["days"][0]
             ["sessions"][0]["new_bests"]]
    assert texts and [board().text(p) for p in squat.find_all("p")] == [f"New best: {t}" for t in texts]
    assert board().text(lifts.find_all("div", "hrow")[0]) == f"Lifts {len(texts)} new bests"
    assert board().facts(squat) == {"Set 1": "65 kg × 5", "Set 2": "65 kg × 5", "Set 3": "65 kg × 5"}
    # The session's own: its notes, labelled, and Edit and Delete, which say they are for all of it.
    assert [board().text(p) for p in whole.find_all("p")] == ["Notes felt strong", "Edit and Delete are for every lift of it."]
    assert [b.text() for b in whole.find_all("p", "entry-note")[0].find_all("b")] == ["Notes"]
    assert actions_of(lifts) == [("Edit", f"/entries/lift_session/{stocked['session']}/edit"),
                                 ("Delete", f"/entries/lift_session/{stocked['session']}/delete")]
    # How a lift is logged is said once, with the forms that log the rest.
    assert [board().text(p) for p in board().row(page, "More").find_all("p", "note")] == [
        "Food and cardio. Tell your AI and it shows here.", "Lifts are logged through your AI."]


def test_a_session_with_no_notes_has_no_notes_line(client, stocked):
    lifts = board().panel(day_of(client, stocked["yesterday"]), "Lifts")
    assert notes_of(lifts) == [] and not lifts.find_all(cls="won") and "ew best" not in lifts.text()
    assert [board().text(p) for p in lifts.find_all("p")] == ["Edit and Delete are for every lift of it."]
    assert board().facts(lifts)["Set 1"] == "60 kg × 5"


def test_what_a_day_does_not_hold_is_not_drawn_and_more_names_it(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    yesterday = (today - timedelta(days=1)).isoformat()
    left = {"lifts": lambda: services.log_lifts(uid, {"date": yesterday, "sets": [
                {"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude"),
            "cardio": lambda: services.log_cardio(uid, {"exercise": "Outdoor Walk", "minutes": 20, "date": yesterday}, "claude"),
            "a weigh-in": lambda: services.log_bodyweight(uid, {"kg": "80", "date": yesterday}, "claude"),
            "measurements": lambda: services.log_measurement(uid, {"kind": "waist", "value": "84.5",
                                                                   "date": yesterday}, "claude")}
    panels = ["Eaten", "More"]
    lines = ["Food, lifts, cardio, a weigh-in and measurements", "Food, cardio, a weigh-in and measurements",
             "Food, a weigh-in and measurements", "Food and measurements", "Food"]
    for line, (name, log) in zip(lines, [*left.items(), (None, None)], strict=True):
        page = day_of(client, yesterday)
        assert board().panels(page) == panels
        assert not_logged(page) == ("Not logged on this day", f"{line}. Tell your AI and it shows here.")
        if log is None:
            break
        assert "error" not in log(), name
        panels = [*panels[:-1], *{"lifts": ["Lifts"], "cardio": ["Cardio"], "a weigh-in": ["Also logged"]}.get(name, []), "More"]


def test_a_set_at_0_kg_says_its_reps_and_no_weight(client):
    sign_in(client)
    uid = only_user().id
    pull = [{"exercise": "Pull-Up", "weight_kg": 0, "reps": 6}] * 2
    mixed = [{"exercise": "Deadlift", "weight_kg": 100, "reps": 5}, {"exercise": "Pull-Up", "weight_kg": 0, "reps": 8}]
    for sets in (pull, mixed):
        assert "error" not in services.log_lifts(uid, {"sets": sets, "new_session": True}, "claude")
    lifts = board().panel(day_of(client, today_of(only_user()).isoformat()), "Lifts")
    first, second = lifts.find_all("div", "list")
    assert board().rows(first) == {"Pull-Up": "Sets of 6 6", "Session 1, whole": ""}
    assert board().facts(first) == {"Set 1": "6 reps", "Set 2": "6 reps"}
    assert board().rows(second) == {"Deadlift": "Sets of 5 100 kg", "Pull-Up": "Sets of 8", "Session 2, whole": ""}
    assert board().facts(board().row(second, "Deadlift")) == {"Set 1": "100 kg × 5"}
    assert board().facts(board().row(second, "Pull-Up")) == {"Set 1": "8 reps"}
    assert not re.search(r"\b0 kg", board().text(lifts))


def test_each_lift_is_a_row_that_opens_and_no_form_logs_one(client, stocked):
    from .test_pages_text import parse  # noqa: PLC0415

    page = parse(day_of(client, f"{stocked['today'].isoformat()}?add=lifts"))
    [card] = [s for s in page.find_all("section", "panel") if s.attrs.get("aria-labelledby") == "lifts-title"]
    forms = card.find_all("form")
    assert [d.find_all("summary")[0].text().split("Sets")[0].strip() for d in card.find_all("details")] == ["Back Squat", "The whole session"]
    assert not card.find_all("select")
    assert [f.attrs["action"] for f in forms] == [f"/entries/lift_session/{stocked['session']}/delete"]


@pytest.mark.parametrize("data, labelled", [
    ({"exercise": "Treadmill Run", "minutes": 30, "distance_km": 5, "machine_kcal": 300},
     [("Time (m:ss)", "30:00"), ("Distance", "5 km"), ("Pace per km", "6:00"), ("Calories, estimated", "{kcal} kcal"),
      ("Machine said", "300 kcal")]),
    ({"exercise": "Outdoor Walk", "minutes": 45}, [("Time (m:ss)", "45:00"), ("Calories, estimated", "{kcal} kcal")]),
    ({"exercise": "Treadmill Run", "minutes": 31.5, "machine_kcal": 280},
     [("Time (m:ss)", "31:30"), ("Calories, estimated", "{kcal} kcal"), ("Machine said", "280 kcal")]),
    ({"exercise": "Outdoor Run", "minutes": 75, "distance_km": 12.5},
     [("Time (h:mm:ss)", "1:15:00"), ("Distance", "12.5 km"), ("Pace per km", "6:00"),
      ("Calories, estimated", "{kcal} kcal")]),
])
def test_each_cardio_figure_shows_when_the_entry_has_it_and_is_left_out_when_not(client, data, labelled):
    sign_in(client)
    assert "error" not in services.log_bodyweight(only_user().id, {"kg": "80"}, "claude")
    logged = services.log_cardio(only_user().id, data, "claude")
    assert "error" not in logged
    cardio = board().panel(day_of(client, today_of(only_user()).isoformat()), "Cardio")
    kcal = formatting.show(logged["estimate"]["kcal"], "kcal", unit=False)
    assert board().rows(cardio) == {data["exercise"]: labelled[0][1]}
    # The estimate is said in the label, never inside the figure.
    assert list(board().facts(cardio).items()) == [(label, figure.format(kcal=kcal)) for label, figure in labelled]
    assert actions_of(cardio) == [("Edit", f"/entries/cardio_entry/{logged['id']}/edit"),
                                  ("Delete", f"/entries/cardio_entry/{logged['id']}/delete")]


def test_cardio_with_no_estimate_says_so_in_the_calories_figure_and_says_why(client):
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.log_cardio(uid, {"exercise": "Outdoor Walk", "minutes": 20}, "claude")
    cardio = board().panel(day_of(client, today_of(only_user()).isoformat()), "Cardio")
    assert board().facts(cardio) == {"Time (m:ss)": "20:00", "Calories": "No estimate"}
    assert "estimated" not in cardio.text()
    assert [board().text(p) for p in cardio.find_all("p", "note")] == [NO_ESTIMATE_NOTE]
    # With an estimate, no such line.
    assert "error" not in services.log_bodyweight(uid, {"kg": "80"}, "claude")
    assert "error" not in services.delete_entry(uid, "cardio_entry", rows(CardioEntry, uid)[0].id)
    logged = services.log_cardio(uid, {"exercise": "Outdoor Walk", "minutes": 20}, "claude")
    cardio = board().panel(day_of(client, today_of(only_user()).isoformat()), "Cardio")
    assert not cardio.find_all("p", "note")
    assert board().facts(cardio) == {"Time (m:ss)": "20:00", "Calories, estimated": f"{logged['estimate']['kcal']} kcal"}


def test_the_reason_stands_in_each_row_that_says_no_estimate_and_in_no_other(client):
    sign_in(client)
    uid = only_user().id
    weigh_in = services.log_bodyweight(uid, {"kg": "80"}, "claude")
    walk = services.log_cardio(uid, {"exercise": "Outdoor Walk", "minutes": 20}, "claude")
    assert "error" not in services.delete_entry(uid, "bodyweight", weigh_in["id"])
    assert "error" not in services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 25}, "claude")
    cardio = board().panel(day_of(client, today_of(only_user()).isoformat()), "Cardio")
    assert board().rows(cardio) == {"Outdoor Walk": "20:00", "Outdoor Run": "25:00"}
    first, second = board().row(cardio, "Outdoor Walk"), board().row(cardio, "Outdoor Run")
    assert board().facts(first)["Calories, estimated"] == f"{walk['estimate']['kcal']} kcal" and not first.find_all("p", "note")
    assert board().facts(second)["Calories"] == "No estimate"
    assert [board().text(p) for p in second.find_all("p", "note")] == [NO_ESTIMATE_NOTE]


def test_the_cardio_panel_has_no_minutes_header_and_no_per_km_in_a_figure(client, fed):
    cardio = board().panel(day_of(client, fed["today"]), "Cardio")
    text = cardio.text()
    assert not cardio.find_all("table") and not cardio.find_all("th")
    assert "Minutes" not in text and "/km" not in text and " /km" not in text
    assert board().facts(cardio)["Pace per km"] == "6:00"


def test_a_cardio_note_sits_on_its_own_line_labelled_notes(client):
    sign_in(client)
    assert "error" not in services.log_cardio(only_user().id, {"exercise": "Outdoor Walk", "minutes": 20,
                                                               "notes": "easy pace"}, "claude")
    walk = board().row(day_of(client, today_of(only_user()).isoformat()), "Outdoor Walk")
    assert notes_of(walk) == ["Notes easy pace"]
    [note] = walk.find_all("p", "entry-note")
    assert note.parent.is_("div", "inside") and not note.inside("dl")


def test_the_weigh_in_shows_with_its_actions_and_the_fold_out_adds_another(client, stocked):
    page = day_of(client, stocked["today"].isoformat())
    weight = board().panel(page, "Body weight")
    assert board().rows(weight) == {"Weigh-in today": "78.4 kg"}
    assert "<b>78.4\u00a0kg</b>" in page  # large, by the stylesheet, and whole: a unit never leaves its figure
    assert actions_of(weight) == [("Edit", f"/entries/bodyweight/{stocked['weigh_in']}/edit"),
                                  ("Delete", f"/entries/bodyweight/{stocked['weigh_in']}/delete")]
    fold = foldouts_of(page)["add-weigh-in"]
    assert fold.find_all("summary")[0].text() == "Add weigh-in"  # another one: both stay
    assert [b.text() for b in fold.find_all("button")] == ["Add weigh-in"]


def test_with_no_weigh_in_the_fold_out_adds_one(client):
    sign_in(client)
    fold = foldouts_of(day_of(client, today_of(only_user()).isoformat()))["add-weigh-in"]
    assert fold.find_all("summary")[0].text() == "Add weigh-in"
    assert [b.text() for b in fold.find_all("button")] == ["Add weigh-in"]


def test_each_measurement_kind_is_named_by_kind_word(client):
    from app.services import measurements  # noqa: PLC0415

    sign_in(client)
    uid = only_user().id
    values = {"waist": "84.5", "hips": "98", "chest": "101.2", "arm": "35", "thigh": "58", "steps": "9500",
              "sleep_hours": "7.25", "resting_hr": "58", "water_ml": "2501"}
    assert set(values) == set(web.MEASUREMENT_KINDS)
    ids = []
    for kind, value in values.items():
        logged = services.log_measurement(uid, {"kind": kind, "value": value}, "claude")
        assert "error" not in logged
        ids.append(logged["id"])
    also = board().panel(day_of(client, today_of(only_user()).isoformat()), "Also logged")
    figures = {measurements.kind_word(k): formatting.show(float(values[k]), web.measurement_quantity(k))
               for k in web.MEASUREMENT_KINDS}
    assert list(board().rows(also).items()) == list(figures.items())
    assert list(figures)[-3:] == ["Sleep", "Resting heart rate", "Water"]
    for kind, entry_id in zip(web.MEASUREMENT_KINDS, ids, strict=True):
        name = measurements.kind_word(kind)
        row = board().row(also, name)
        # Water and steps are entries in a day: the day's total is the row's figure, then each entry, with its own actions.
        assert [board().text(p) for p in row.find_all("p")] == (
            ["The day's total.", f"Set the day's total {figures[name]}"] if kind in ("steps", "water_ml") else []), kind
        assert actions_of(row) == [("Edit", f"/entries/measurement/{entry_id}/edit"),
                                   ("Delete", f"/entries/measurement/{entry_id}/delete")]


def test_the_measurement_fold_out_names_each_kind_by_kind_word_with_its_unit(client):
    from app.services import measurements  # noqa: PLC0415

    sign_in(client)
    fold = foldouts_of(day_of(client, today_of(only_user()).isoformat()))["add-measurement"]
    [kinds, adding] = fold.find_all("select")
    # Water and steps are events in a day: the choice is what the number does to it.
    assert [(o.attrs["value"], o.text()) for o in adding.find_all("option")] == [
        ("", "Water adds, steps set the total"), ("increment", "Add to the day"), ("total", "Set the day's total")]
    choices = [(o.attrs["value"], o.text()) for o in kinds.find_all("option")]
    assert choices == [(k, web.kind_with_unit(k)) for k in web.MEASUREMENT_KINDS]
    assert [k for k, _ in choices] == list(web.MEASUREMENT_KINDS)
    assert all(words.startswith(measurements.kind_word(k)) for k, words in choices)
    assert ("resting_hr", "Resting heart rate (bpm)") in choices and ("water_ml", "Water (ml)") in choices
    assert ("steps", "Steps") in choices


@pytest.mark.parametrize("kind, words", [
    ("waist", "Waist (cm)"), ("hips", "Hips (cm)"), ("chest", "Chest (cm)"), ("arm", "Arm (cm)"),
    ("thigh", "Thigh (cm)"), ("steps", "Steps"), ("sleep_hours", "Sleep (h)"),
    ("resting_hr", "Resting heart rate (bpm)"), ("water_ml", "Water (ml)"),
])
def test_a_kind_is_named_with_its_unit_and_once_when_the_unit_is_its_word(kind, words):
    assert web.kind_with_unit(kind) == words
    assert kind in rules.MEASUREMENTS


def test_every_kind_has_its_case_for_kind_with_unit():
    assert set(rules.MEASUREMENTS) == {"waist", "hips", "chest", "arm", "thigh", "steps", "sleep_hours",
                                       "resting_hr", "water_ml"}


def test_each_side_fold_out_holds_the_contracts_fields_and_button(client):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    folds = foldouts_of(day_of(client, on))
    want = {
        "add-cardio": ("Add cardio", f"/day/{on}/cardio#add-cardio",
                       [("cardio-exercise", "Activity"), ("cardio-minutes", "Time (min)"),
                        ("cardio-distance", "Distance (km)")], "Save cardio"),
        "add-weigh-in": ("Add weigh-in", f"/day/{on}/weigh-in#add-weigh-in", [("kg", "Weight (kg)")], "Add weigh-in"),
        "add-measurement": ("Add measurement", f"/day/{on}/measurement#add-measurement",
                            [("measurement-kind", "Kind"), ("measurement-value", "Value"),
                             ("measurement-mode", "Water and steps")], "Save measurement"),
    }
    for fold_id, (summary, action, labels, button) in want.items():
        fold = folds[fold_id]
        assert fold.find_all("summary")[0].text() == summary, fold_id
        [form] = fold.find_all("form")
        assert (form.attrs["method"], form.attrs["action"]) == ("post", action), fold_id
        assert [(lb.attrs["for"], lb.text()) for lb in form.find_all("label")] == labels, fold_id
        assert [b.text() for b in form.find_all("button")] == [button], fold_id
        assert all(f.parent.is_("div", "field") or f.attrs.get("type") == "hidden"
                   for f in form.find_all("input") + form.find_all("select")), fold_id
        for control in form.find_all("input"):
            if control.attrs.get("type") != "hidden":
                assert control.attrs.get("inputmode") == "decimal", (fold_id, control.attrs)
    # Time and Distance side by side. Distance is optional, the rest are required.
    [row] = folds["add-cardio"].find_all("div", "field-row")
    assert [lb.text() for lb in row.find_all("label")] == ["Time (min)", "Distance (km)"]
    required = {c.attrs["id"]: "required" in c.attrs for i, f in folds.items() if i != "add-food"
                for c in f.find_all("input") + f.find_all("select") if c.attrs.get("type") != "hidden"}
    assert required == {"cardio-exercise": True, "cardio-minutes": True, "cardio-distance": False, "kg": True,
                        "measurement-kind": True, "measurement-value": True, "measurement-mode": False}
    activities = [(o.attrs["value"], o.text()) for o in folds["add-cardio"].find_all("option")]
    assert activities == [(e["name"], e["name"]) for e in services.all_exercises("cardio")["exercises"]]


@pytest.mark.parametrize("fold_id, mark", SIDE_FOLDOUTS)
def test_each_side_fold_out_is_closed_by_default_and_open_by_its_mark(client, fed, fold_id, mark):
    on = fed["today"]
    assert not any("open" in d.attrs for d in foldouts_of(day_of(client, on)).values())
    for query in (f"add={mark}", f"add=food&add={mark}", f"add={mark}&add=food", f"saved=bodyweight&add={mark}"):
        folds = foldouts_of(day_of(client, f"{on}?{query}"))
        opened = {i for i, d in folds.items() if "open" in d.attrs}
        assert opened == {fold_id} | ({"add-food"} if "food" in query else set()), query
        assert all("open" in d.attrs for d in folds[fold_id].ancestors() if d.is_("details")), query
    for query in (f"add={mark.capitalize()}", "add=", f"add{mark}=1", "add=lifts"):
        assert not any("open" in d.attrs for d in foldouts_of(day_of(client, f"{on}?{query}")).values()), query
    page = day_of(client, f"{on}?add={mark}")
    assert page.count(f'id="{fold_id}"') == 1
    assert [d.attrs["id"] for d in foldouts_of(page)[fold_id].ancestors() if d.is_("details")] == ["more"]


@pytest.mark.parametrize("path, data, field, control, says, kept", [
    ("cardio", {"exercise": "Outdoor Run", "minutes": "0", "distance_km": "5"}, "cardio-minutes", "input",
     "Give the minutes, from 1 to 600.", {"cardio-minutes": "0", "cardio-distance": "5", "cardio-exercise": "Outdoor Run"}),
    ("cardio", {"exercise": "Outdoor Run", "minutes": "30", "distance_km": "900"}, "cardio-distance", "input",
     "Give the distance in km, from 0.01 to 300, or leave it empty.",
     {"cardio-minutes": "30", "cardio-distance": "900", "cardio-exercise": "Outdoor Run"}),
    ("cardio", {"exercise": "Back Squat", "minutes": "30", "distance_km": ""}, "cardio-exercise", "select",
     "Choose an activity from the list.", {"cardio-minutes": "30", "cardio-distance": None, "cardio-exercise": None}),
    ("weigh-in", {"kg": "abc"}, "kg", "input", "That weight was not saved: give it in kg, from 20 to 400.",
     {"kg": "abc"}),
    ("measurement", {"kind": "waist", "value": "500"}, "measurement-value", "input",
     "That value was not saved: give waist in cm, from 30 to 300.",
     {"measurement-value": "500", "measurement-kind": "waist"}),
    ("measurement", {"kind": "resting_hr", "value": "300"}, "measurement-value", "input",
     "That value was not saved: give resting heart rate in bpm, from 20 to 250, as a whole number.",
     {"measurement-value": "300", "measurement-kind": "resting_hr"}),
    ("measurement", {"kind": "wrist", "value": "17"}, "measurement-kind", "select", "Choose a kind from the list.",
     {"measurement-value": "17", "measurement-kind": None}),
])
def test_a_side_error_opens_its_fold_out_under_its_field_tied_to_its_input(client, path, data, field, control,
                                                                            says, kept):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    r = post(client, f"/day/{on}/{path}", **data)
    assert r.status_code == 400
    folds = foldouts_of(r.text)
    fold_id = f"add-{path}"
    assert {i for i, d in folds.items() if "open" in d.attrs} == {fold_id}
    fold = folds[fold_id]
    # The error right under its control, in the page's words, tied by aria-describedby, the control invalid.
    [error] = fold.find_all("p", "error")
    assert error.text() == says and error.attrs["id"] == f"{field}-error"
    box = error.parent
    assert box.is_("div", "field") and "has-error" in box.classes
    assert [e.tag for e in box.elements()] == ["label", control, "p"]
    [target] = [c for c in box.elements() if c.tag == control]
    assert target.attrs["id"] == field and target.attrs.get("aria-invalid") == "true"
    assert target.attrs.get("aria-describedby") == f"{field}-error"
    assert sum(c.attrs.get("aria-invalid") == "true" for c in fold.iter()) == 1
    assert len(fold.find_all(cls="has-error")) == 1 and not fold.find_all("div", "error")
    # What was typed stays: an input's value, a select's choice when it is one of the list.
    for control_id, value in kept.items():
        [c] = [n for n in fold.iter() if n.attrs.get("id") == control_id]
        if c.tag == "input":
            assert c.attrs.get("value") == value, control_id
        else:
            chosen = [o.attrs["value"] for o in c.find_all("option") if "selected" in o.attrs]
            assert chosen == ([value] if value else []), control_id


@pytest.mark.parametrize("path, service", [("cardio", "log_cardio"), ("weigh-in", "log_bodyweight"),
                                           ("measurement", "log_measurement")])
def test_a_side_refusal_the_form_has_no_field_for_sits_at_the_top_of_its_form(client, monkeypatch, path, service):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    monkeypatch.setattr(services, service, lambda *a: {"error": "date_too_old", "message": "x", "fix": "y"})
    data = {"cardio": {"exercise": "Outdoor Run", "minutes": "30"}, "weigh-in": {"kg": "80"},
            "measurement": {"kind": "waist", "value": "84"}}[path]
    r = post(client, f"/day/{on}/{path}", **data)
    assert r.status_code == 400
    fold = foldouts_of(r.text)[f"add-{path}"]
    assert "open" in fold.attrs
    [form] = fold.find_all("form")
    hidden = [n for n in form.elements() if n.attrs.get("type") == "hidden" and n.attrs["name"] != "key"]
    first = form.elements()[len(hidden)]
    assert hidden[0].attrs["name"] == "csrf_token" and first.is_("div", "error")
    assert [p.text() for p in first.find_all("p")][0].startswith("That date cannot be used: ")
    assert not fold.find_all("p", "error") or all(p.inside("div", "error") for p in fold.find_all("p", "error"))
    assert not any(n.attrs.get("aria-invalid") for n in fold.iter())


def test_another_cards_error_leaves_the_side_fold_outs_closed(client):
    sign_in(client)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/food", description="Rice", kcal="abc")
    assert r.status_code == 400
    assert {i for i, d in foldouts_of(r.text).items() if "open" in d.attrs} == {"add-food"}


def test_what_was_typed_in_a_side_fold_out_comes_back_escaped(client):
    sign_in(client)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/weigh-in", kg='<b>"80"</b>')
    assert r.status_code == 400
    out = r.text[r.text.index('id="add-weigh-in"'):]
    assert 'value="&lt;b&gt;&#34;80&#34;&lt;/b&gt;"' in out and "<b>&#34;80" not in out


@pytest.mark.parametrize("state", ["empty", "stocked", "fed", "add", "error", "four weeks", "past"])
def test_the_panels_beside_food_never_say_claude(client, monkeypatch, state):
    if state == "four weeks":  # what its last day holds goes by the weekday, so the day is the contract's
        monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    sign_in(client)
    uid = only_user().id
    on = today_of(only_user())
    if state in ("stocked", "add", "past"):
        stock(only_user())
    if state in ("fed", "add"):
        stock_food(only_user(), weigh_in=state == "fed")
    if state == "four weeks":
        four_weeks(uid)
    address = on.isoformat() + ("?add=cardio&add=weigh-in&add=measurement" if state == "add" else "")
    if state == "past":
        address = (on - timedelta(days=1)).isoformat()
    if state == "error":
        page = post(client, f"/day/{on.isoformat()}/measurement", kind="waist", value="abc").text
    else:
        page = day_of(client, address)
    drawn = [name for name in board().panels(page) if not name.startswith("Eaten") and "ore" not in name]
    assert drawn == {"empty": [], "error": [], "stocked": ["Lifts", "Body weight", "Also logged"],
                     "fed": ["Cardio", "Body weight"], "add": ["Lifts", "Cardio", "Body weight", "Also logged"],
                     "four weeks": ["Cardio", "Body weight", "Also logged"], "past": ["Lifts", "Also logged"]}[state]
    for node in (*(board().panel(page, name) for name in drawn), board().row(page, "More")):
        assert says_claude(node) == [], state


def glued(node) -> list[str]:
    """Two inline elements side by side with no whitespace between them, each holding words: read as text
    with no stylesheet, they run together as one word ("Waist84.5 cm")."""
    out = []
    for n in [node, *node.iter()]:
        kids = n.children
        for left, right in zip(kids, kids[1:]):
            if not isinstance(left, str) and not isinstance(right, str) and left.tag in tr.INLINE \
                    and right.tag in tr.INLINE and left.text() and right.text():
                out.append(f"{left.text()!r} touches {right.text()!r}")
    return out


def run_together(node) -> list[str]:
    """Every place in a node where 2 words or figures touch across an element's edge, read as text with no stylesheet
    ("Waist84.5 cm"). A block element ends its line, and what is hidden from reading is not read."""
    out, last = [], ["", None]  # the text before, and the element it stands in

    def walk(one) -> None:
        for child in one.children:
            if isinstance(child, str):
                if child and last[0] and last[1] is not one and last[0][-1].isalnum() and child[0].isalnum():
                    out.append(f"{last[0].strip()!r} touches {child.strip()!r}")
                if child:
                    last[:] = [child, one]
                continue
            if child.attrs.get("aria-hidden") == "true":
                continue
            apart = child.tag not in tr.INLINE or child.tag == "br"
            if apart:
                last[:] = ["", None]
            walk(child)
            if apart:
                last[:] = ["", None]
    walk(node)
    return out


def test_the_day_reads_as_text_with_a_space_between_a_name_and_its_figure(client, stocked):
    stock_food(only_user())
    assert "error" not in services.update_settings(only_user().id, {"calorie_target_kcal": 2000, "protein_target_g": 50}, "web")
    page = day_of(client, stocked["today"].isoformat())
    for name in ("Body weight", "Also logged", "Cardio", "More"):
        assert run_together(board().panel(page, name)) == [], name
    pieces = [p.text.replace("\u00a0", " ") for p in tr.html_text(page) if p.kind != "attr"]
    assert "Waist 84.5 cm" in pieces and "Steps 9,500 steps" in pieces and "Sleep 7.25 h" in pieces
    assert "Weigh-in today 80 kg" in pieces  # stock_food's weigh-in replaced the day's 78.4 kg
    assert not any(re.search(r"[A-Za-z]\d", t) for t in pieces), pieces
    assert run_together(board().main(page)) == []


def test_measurement_labels_are_gone_and_no_template_holds_a_kinds_word(client):
    """The web reads every measurement name from measurements.kind_word: web.MEASUREMENT_LABELS and its
    lookup are gone, and no template or web.py carries its own copy of a kind's word or the fallback."""
    from pathlib import Path  # noqa: PLC0415

    assert not hasattr(web, "MEASUREMENT_LABELS") and not hasattr(web, "measurement_label")
    templates = sorted((Path(web.__file__).parent / "templates").glob("*.html"))
    assert len(templates) > 5
    sources = {p.name: p.read_text(encoding="utf-8") for p in templates}
    sources["web.py"] = Path(web.__file__).read_text(encoding="utf-8")
    for name, src in sources.items():
        for word in rules.KIND_WORDS.values():
            for literal in (f'"{word}"', f"'{word}'"):
                assert literal not in src, (name, literal)
        assert 'replace("_", " ").capitalize()' not in src, name
    # Nor as text a person reads: an element's own words, or a word between template tags, read through
    # Jinja's parser. privacy.html is exempt by name: it lists the kinds in a sentence of prose about what is
    # stored ("Waist, hips, chest, ..."), which names the data and labels no figure.
    for name, src in sources.items():
        if name in ("web.py", "privacy.html", "health_data.html"):
            continue
        for piece in tr.template_text(src):
            for word in rules.KIND_WORDS.values():
                if (name, word) == ("hi.html", "Steps"):  # hi-there.md's "The steps are on the home page": to connect
                    continue
                if (name, word) == ("home.html", "Steps") and piece.text.strip().startswith(
                        '"From its docs" means the steps follow'):  # that one sentence, "steps" to connect
                    continue
                assert not re.search(rf"\b{re.escape(word)}\b", piece.text, re.I), (name, word, piece.text[:80])
    # The edit page and the Goals form read it too.
    sign_in(client)
    uid = only_user().id
    hr = services.log_measurement(uid, {"kind": "resting_hr", "value": "58"}, "claude")
    edit = client.get(f"/entries/measurement/{hr['id']}/edit").text
    assert '<p id="edit-value-name">Resting heart rate (bpm)</p>' in edit
    goals = client.get("/goals?kind=measurement").text  # the Measurement form (pass B14: one kind at a time)
    assert '<option value="resting_hr">Resting heart rate (bpm)</option>' in goals


# ---------------------------------------------------------------- stage 6, step 4: the Food card review's fixes

def test_servings_whose_saved_food_is_gone_are_counted(client):
    """An entry logged against a saved food keeps its servings when the food's row goes for good (the link is set
    to null, as migration 0004 does for a sample food). Its small line counts them in words."""
    from tests.live import SavedFood  # noqa: PLC0415
    sign_in(client)
    uid = only_user().id
    assert "error" not in four_weeks(uid)
    roti = next(f["id"] for f in services.list_saved_foods(uid)["foods"] if f["name"] == "Roti")
    mine = services.log_food(uid, {"entries": [{"saved_food_id": roti, "servings": 3, "meal": "snack"}]}, "claude")
    assert "error" not in mine
    on = today_of(only_user()).isoformat()
    assert eaten_lines(day_of(client, on))[-1] == ("Snack", "Roti", "360 kcal", "3 rotis. Saved food.")
    with db.session_scope() as s:
        s.delete(s.get(SavedFood, roti))
    [row] = [e for e in rows(FoodEntry, uid) if e.id == mine["ids"][0]]
    assert (row.saved_food_id, row.servings, row.deleted_at) == (None, 3, None)  # the schema unlinks it
    after = board().foods(day_of(client, on))[-1]
    assert (after["meal"], after["name"], after["kcal"], after["small"], after["note"]) == \
        ("Snack", "Roti", "360 kcal", "3 servings. Saved food.", None)


@pytest.mark.parametrize("servings, says", [(3, "3 servings"), (1, "1 serving"), (1.5, "1.5 servings"),
                                            (0.25, "0.25 servings")])
def test_servings_with_no_saved_food_are_counted_through_the_servings_rule(servings, says):
    entry = {"saved_food_name": None, "servings": servings, "source": "saved_food", "description": "Roti"}
    assert web.serving_words(entry) == says
    assert says.split(" ")[0] == formatting.show(servings, "servings")
    assert web.serving_words({**entry, "servings": None}) == ""


def test_a_name_ending_in_a_digit_stays_apart_from_its_kcal(client):
    """Read without the stylesheet, the name, the kcal and the small line keep a space between them, so a
    number in the name never runs into the kcal."""
    from .test_pages_text import page_findings  # noqa: PLC0415 - test_pages_text imports this file

    sign_in(client)
    uid = only_user().id
    assert "error" not in services.log_food(uid, {"entries": [{"description": "Protein bar 2", "kcal": 250}]},
                                            "claude")
    on = today_of(only_user()).isoformat()
    page = day_of(client, on)
    [line] = re.findall(r'<li><span class="entry-name">.*?</li>', page, re.S)
    assert "Protein bar 2 250 kcal You said." in " ".join(p.text.replace("\u00a0", " ") for p in tr.html_text(line))
    assert page_findings(f"/day/{on}", line, [], uid) == []  # nothing masked: the text rules read it all
    joined = line.replace("</span> <span", "</span><span")
    assert joined != line and page_findings(f"/day/{on}", joined, [], uid)  # touching, it reads "2250"


def parts_field(*args, **kwargs) -> str:
    return str(web.templates.env.get_template("_parts.html").module.field(*args, **kwargs))


@pytest.mark.parametrize("value, drawn", [(0, ' value="0"'), ("0", ' value="0"'),
                                          ("", None), (None, None), ("72.5", ' value="72.5"')])
def test_the_field_keeps_a_zero_and_draws_no_value_for_nothing(value, drawn):
    shown = parts_field("kg", "kg", "Weight (kg)", None, value, inputmode="decimal")
    tag = re.search(r"<input [^>]*>", shown).group(0)
    assert (drawn in tag) if drawn else ("value=" not in tag)
    chosen = parts_field("k", "k", "Kind", None, value, choices=[(0, "Zero"), ("72.5", "Some")])
    assert ("selected" in chosen) is (drawn is not None)


@pytest.mark.parametrize("error, hint, described", [
    (None, "Leave it empty for a walk on a machine.", "d-hint"),
    ("Give the distance in km.", "Leave it empty for a walk on a machine.", "d-error d-hint"),
    ("Give the distance in km.", None, "d-error"),
    (None, None, None),
])
def test_the_field_ties_its_hint_and_its_error_to_the_control(error, hint, described):
    for kwargs in ({"inputmode": "decimal"}, {"choices": [("a", "A")]}):
        shown = parts_field("d", "distance_km", "Distance (km)", error, "", hint=hint, **kwargs)
        control = re.search(r"<(?:input|select) [^>]*>", shown).group(0)
        if described:
            assert f'aria-describedby="{described}"' in control
        else:
            assert "aria-describedby" not in control
        assert ('aria-invalid="true"' in control) is bool(error)
        blocks = re.findall(r'<p class="(error|hint)" id="([^"]+)">([^<]*)</p>', shown)
        want = ([("error", "d-error", error)] if error else []) + ([("hint", "d-hint", hint)] if hint else [])
        assert blocks == want  # the error right under the control, then the hint
        if want:
            assert shown.index(control) < shown.index("<p ")


def test_a_hint_on_the_page_passes_the_tie_rule():
    from .test_page_rules import describedby_findings, seen  # noqa: PLC0415 - test_page_rules imports this file

    good = parts_field("d", "distance_km", "Distance (km)", "Give the distance.", "x", hint="Optional.")
    assert describedby_findings(seen(good)) == []


@pytest.mark.parametrize("required", [True, False])
def test_the_fields_select_carries_required_when_asked(required):
    shown = parts_field("cardio-exercise", "exercise", "Activity", None, "", choices=[("Walk", "Walk")],
                        required=required)
    select = re.search(r"<select [^>]*>", shown).group(0)
    assert (" required" in select) is required
    assert select == f'<select id="cardio-exercise" name="exercise"{" required" if required else ""}>'


def test_the_unused_actions_macro_is_gone():
    day = (web.HERE / "templates" / "day.html").read_text(encoding="utf-8")
    assert "macro actions" not in day and not re.search(r"\{\{\s*actions\(", day)


# ---------------------------------------------------------------- stage 6, step 4: the edit pages

def stock_every_kind(user: User) -> dict:
    """One entry of each kind, today, with figures where formatting.field, show and str() each differ: a whole
    80.0 kg, a 1,250 kcal estimate, 75.5 minutes (1:15:30 on the day page), 1,100 machine kcal, 10.25 km/h."""
    today = today_of(user).isoformat()
    weigh_in = services.log_bodyweight(user.id, {"kg": 80.0}, "claude")
    waist = services.log_measurement(user.id, {"kind": "waist", "value": 84.55}, "claude")
    session = services.log_lifts(user.id, {"notes": "felt strong", "sets": [
        {"exercise": "Back Squat", "weight_kg": 60, "reps": 5}, {"exercise": "Pull-Up", "weight_kg": 0, "reps": 8}]},
        "claude")
    food = services.log_food(user.id, {"entries": [
        {"description": "Biryani", "kcal": 1250, "estimated": True, "portion": "1", "meal": "lunch"},
        {"description": "Tea", "kcal": 40, "meal": "breakfast"}]}, "claude")
    run = services.log_cardio(user.id, {"exercise": "Treadmill Run", "minutes": 75.5, "distance_km": 12.5,
                                        "incline_pct": 2.5, "speed_kmh": 10.25, "avg_hr": 140, "machine_kcal": 1100,
                                        "notes": "Long one"}, "claude")
    for result in (weigh_in, waist, session, food, run):
        assert "error" not in result, result
    return {"today": today, "bodyweight": weigh_in["id"], "measurement": waist["id"], "lift_session": session["id"],
            "food_entry": food["ids"][0], "you_said": food["ids"][1], "cardio_entry": run["id"],
            "estimate": run["estimate"]}


@pytest.fixture
def every_kind(client):
    sign_in(client)
    return stock_every_kind(only_user())


def edit_of(client, kind: str, entry_id) -> str:
    r = client.get(f"/entries/{kind}/{entry_id}/edit")
    assert r.status_code == 200, r.text
    return r.text


def edit_form(page: str):
    from .test_pages_text import parse  # noqa: PLC0415 - test_pages_text imports this file

    [form] = parse(page).find_all("form", "stack")
    return form


def edit_card(page: str):
    """The edit page's one plain card: the div.card directly inside main."""
    from .test_pages_text import parse  # noqa: PLC0415

    [main] = parse(page).find_all("main")
    [card] = [c for c in main.elements() if c.is_("div", "card")]
    return card


def controls_of(page: str) -> list[dict]:
    """Each field of the edit form, in order: its label, its control's tag and name, the value it holds (an
    input's value, a select's chosen option, a textarea's text), and its inputmode, type and required."""
    out = []
    for field in edit_form(page).find_all("div", "field"):
        [label] = field.find_all("label")
        [control] = [n for n in field.elements() if n.tag in ("input", "select", "textarea")]
        assert label.attrs["for"] == control.attrs["id"]
        if control.tag == "select":
            chosen = [o.attrs["value"] for o in control.find_all("option") if "selected" in o.attrs]
            value = chosen[0] if chosen else None
        elif control.tag == "textarea":
            value = "".join(c for c in control.children if isinstance(c, str))
        else:
            value = control.attrs.get("value")
        out.append({"label": label.text(), "tag": control.tag, "name": control.attrs["name"], "value": value,
                    "inputmode": control.attrs.get("inputmode"), "type": control.attrs.get("type"),
                    "required": "required" in control.attrs, "maxlength": control.attrs.get("maxlength"),
                    "rows": control.attrs.get("rows"),
                    "options": [(o.attrs["value"], o.text()) for o in control.find_all("option")]})
    return out


def title_of(page: str) -> str:
    return re.search(r"<title>(.*?)</title>", page).group(1)


# Section L's labels for each kind, in order, each naming its unit (a measurement's under its name).
EDIT_LABELS = {
    "bodyweight": ["Weight (kg)", "Notes", "Date"],
    "measurement": ["Value", "Notes", "Date"],
    "lift_session": ["Notes", "Date"],
    "food_entry": ["Food", "Calories (kcal)", "Meal", "How much you had", "Protein (g)", "Carbs (g)", "Fat (g)",
                   "Notes", "Date"],
    "cardio_entry": ["Activity", "Time (min)", "Distance (km)", "Incline (%)", "Speed (km/h)",
                     "Average heart rate (bpm)", "Machine's calories (kcal)", "Notes", "Date"],
}
# The values the form holds as drawn, through formatting.field: none is what show or str() would give.
EDIT_VALUES = {
    "bodyweight": {"kg": "80", "notes": ""},
    "measurement": {"value": "84.55", "notes": ""},
    "lift_session": {"notes": "felt strong"},
    # macros-and-asking.md: the estimate's portion as logged, and no macro logged: each macro's field empty.
    "food_entry": {"description": "Biryani", "kcal": "1250", "meal": "lunch", "portion": "1", "protein_g": None,
                   "carbs_g": None, "fat_g": None, "notes": ""},
    "cardio_entry": {"exercise": "Treadmill Run", "minutes": "75.5", "distance_km": "12.5", "incline_pct": "2.5",
                     "speed_kmh": "10.25", "avg_hr": "140", "machine_kcal": "1100", "notes": "Long one"},
}
EDIT_QUANTITIES = {"kg": "weigh_in", "value": "cm", "kcal": "kcal", "minutes": "session_time", "distance_km": "km",
                   "incline_pct": "incline", "speed_kmh": "speed", "avg_hr": "bpm", "machine_kcal": "kcal"}
EDIT_MODELS = {"bodyweight": Bodyweight, "measurement": Measurement, "lift_session": LiftSession,
               "food_entry": FoodEntry, "cardio_entry": CardioEntry}


@pytest.mark.parametrize("kind", list(EDIT_LABELS))
def test_each_edit_page_has_its_head_one_card_its_fields_and_save_and_cancel(client, every_kind, kind):
    from .test_pages_text import claude_findings, parse  # noqa: PLC0415

    today, entry_id = every_kind["today"], every_kind[kind]
    page = edit_of(client, kind, entry_id)
    words = web.PAGE_WORDS[kind].lower()
    assert title_of(page) == f"Edit {words} · Spotter"
    [main] = parse(page).find_all("main")
    assert main.classes == ["page", "form-page"]
    # The head: the h1 in sentence case, then the link back to the day, named as the day page is.
    head = main.elements()[0]
    assert head.is_("div", "page-head")
    h1, nav = head.elements()
    assert h1.tag == "h1" and h1.text() == f"Edit {words}" and h1.elements() == []
    assert nav.is_("nav", "day-nav") and nav.attrs["aria-label"] == "Back"
    [back] = nav.elements()
    assert back.is_("a", "back") and back.attrs["href"] == f"/day/{today}" and back.text() == "Today"
    # One plain card holding the form, then the Sets card on a lift session only.
    cards = main.elements()[1:]
    assert cards[0].is_("div", "card") and "aria-labelledby" not in cards[0].attrs
    assert [c.tag for c in cards] == (["div", "section"] if kind == "lift_session" else ["div"])
    [form] = [n for n in main.find_all("form") if "stack" in n.classes]
    assert form.parent is cards[0]
    assert form.classes == ["stack"] and form.attrs["method"] == "post"
    assert form.attrs["action"] == f"/entries/{kind}/{entry_id}/edit"
    # The fields, stacked (no field-row), each label naming its unit, each value through formatting.field.
    assert not form.find_all(cls="field-row")
    fields = controls_of(page)
    assert [f["label"] for f in fields] == EDIT_LABELS[kind]
    assert {f["name"]: f["value"] for f in fields if f["name"] != "date"} == EDIT_VALUES[kind]
    assert fields[-1] == {"label": "Date", "tag": "input", "name": "date", "value": today, "inputmode": None,
                          "type": "date", "required": True, "maxlength": None, "rows": None, "options": []}
    row = next(r for r in rows(EDIT_MODELS[kind], only_user().id) if r.id == entry_id)
    for f in fields:
        if f["name"] in EDIT_QUANTITIES:
            assert f["value"] == formatting.field(getattr(row, f["name"]), EDIT_QUANTITIES[f["name"]]), f
            assert f["inputmode"] in ("decimal", "numeric"), f
    # Save (white), then Cancel, a link to the day, the form's last row.
    [actions] = form.find_all("div", "form-actions")
    save, cancel = actions.elements()
    assert save.is_("button", "primary") and save.text() == "Save"
    assert cancel.is_("a", "action") and cancel.attrs["href"] == f"/day/{today}" and cancel.text() == "Cancel"
    assert form.elements()[-2] is actions  # after it, only the form's hidden key (idempotency.md decision 11)
    assert form.elements()[-1].attrs.get("type") == "hidden" and form.elements()[-1].attrs.get("name") == "key"
    assert claude_findings(f"/entries/{kind}/{entry_id}/edit", page) == []
    assert "claude" not in re.sub(r"<[^>]+>", " ", page).casefold()


def test_the_measurement_value_sits_under_its_name_and_unit(client, every_kind):
    form = edit_form(edit_of(client, "measurement", every_kind["measurement"]))
    named = form.elements()[1]
    assert named.tag == "p" and named.text() == "Waist (cm)"
    assert form.elements()[2].find_all("label")[0].text() == "Value"


def test_the_back_link_and_cancel_name_a_past_day_by_its_date(client):
    sign_in(client)
    user = only_user()
    today = today_of(user)
    yesterday = (today - timedelta(days=1)).isoformat()
    made = services.log_bodyweight(user.id, {"kg": "79.2", "date": yesterday}, "claude")
    page = edit_of(client, "bodyweight", made["id"])
    assert f'<a class="back" href="/day/{yesterday}">{formatting.day(yesterday, today)}</a>' in page
    assert f'<a class="action" href="/day/{yesterday}">Cancel</a>' in page
    assert ">Today<" not in page.split("<main", 1)[1]


def test_the_back_link_and_cancel_keep_the_stored_day_when_a_date_was_typed_wrong(client, every_kind):
    for typed in ("2099-01-01", "abc", ""):
        r = post_as_drawn(client, f"/entries/bodyweight/{every_kind['bodyweight']}/edit", kg="80", date=typed)
        assert r.status_code == 400, typed
        assert f'<a class="back" href="/day/{every_kind["today"]}">Today</a>' in r.text
        assert f'<a class="action" href="/day/{every_kind["today"]}">Cancel</a>' in r.text
        assert next(f["value"] for f in controls_of(r.text) if f["name"] == "date") == (typed or None)


@pytest.mark.parametrize("which, tag, words", [("food_entry", "tag-claude_estimate", "estimate"),
                                               ("you_said", "tag-you_said", "you said")])
def test_the_food_edit_card_opens_with_its_source_tag_and_the_you_said_line(client, every_kind, which, tag, words):
    card = edit_card(edit_of(client, "food_entry", every_kind[which]))
    first = card.elements()[0]
    assert first.is_("p", "small")
    assert first.text() == f"This number is {words}. If you change the kcal, it becomes a number you said."
    [shown] = first.elements()
    assert shown.tag == "span" and shown.classes == ["tag", tag] and shown.text() == words
    assert card.elements()[1].tag == "form"


def test_no_other_edit_page_carries_a_source_tag(client, every_kind):
    for kind in ("bodyweight", "measurement", "lift_session", "cardio_entry"):
        page = edit_of(client, kind, every_kind[kind])
        assert 'class="tag' not in page and "number you said" not in page, kind


def test_the_cardio_edit_card_ends_with_the_estimate_now_and_the_page_shows_the_footer(client, every_kind):
    run = every_kind["cardio_entry"]
    line = (f"Calorie estimate now: {formatting.show(every_kind['estimate']['kcal'], 'kcal', page=True)}. "
            "It is worked out again when the activity or the minutes change.")
    refused = post_as_drawn(client, f"/entries/cardio_entry/{run}/edit", exercise="Treadmill Run", minutes="0",
                   date=every_kind["today"])
    assert refused.status_code == 400
    for page in (edit_of(client, "cardio_entry", run), refused.text):
        card = edit_card(page)
        last = card.elements()[-1]
        assert last.is_("p", "small") and last.text() == line
        assert card.elements()[-2].tag == "form"
        assert page.count(ATTRIBUTION) == 1 and '<footer class="attribution">' in page
    for kind in ("bodyweight", "measurement", "lift_session", "food_entry"):
        page = edit_of(client, kind, every_kind[kind])
        assert "Calorie estimate now" not in page and ATTRIBUTION not in page, kind


def test_a_cardio_entry_with_no_estimate_shows_no_estimate_line_and_no_footer(client):
    sign_in(client)
    run = services.log_cardio(only_user().id, {"exercise": "Outdoor Walk", "minutes": 40}, "claude")
    assert run["estimate"] is None
    page = edit_of(client, "cardio_entry", run["id"])
    assert "Calorie estimate now" not in page and ATTRIBUTION not in page and '<footer class="attribution"' not in page
    assert edit_card(page).elements()[-1].tag == "form"
    # The figures the entry lacks draw no value at all.
    assert {f["name"]: f["value"] for f in controls_of(page)} == {
        "exercise": "Outdoor Walk", "minutes": "40", "distance_km": None, "incline_pct": None, "speed_kmh": None,
        "avg_hr": None, "machine_kcal": None, "notes": "", "date": today_of(only_user()).isoformat()}
    refused = post_as_drawn(client, f"/entries/cardio_entry/{run['id']}/edit", exercise="Outdoor Walk", minutes="0")
    assert refused.status_code == 400 and "Calorie estimate now" not in refused.text and \
        '<footer class="attribution"' not in refused.text


def sets_card_of(page: str):
    from .test_pages_text import parse, tables  # noqa: PLC0415

    dom = parse(page)
    [card] = dom.find_all("section", "card")
    return dom, card, tables(card)


def test_the_lift_edit_page_adds_a_read_only_sets_card(client, every_kind):
    page = edit_of(client, "lift_session", every_kind["lift_session"])
    dom, card, [table] = sets_card_of(page)
    h2 = card.elements()[0]
    assert h2.tag == "h2" and h2.text() == "Sets" and card.attrs["aria-labelledby"] == h2.attrs["id"]
    assert [n for n in dom.iter() if n.attrs.get("id") == h2.attrs["id"]] == [h2]
    wrap = card.elements()[1]
    assert wrap.is_("div", "table-wrap") and wrap.elements() == [table.node]
    assert table.headers == ["Exercise", "Set", "Weight (kg)", "Reps"]
    assert [[c.text() for c in r] for r in table.rows] == [["Back Squat", "1", "60", "5"], ["Pull-Up", "1", "", "8"]]
    assert [c.classes for c in table.rows[0]] == [[], ["num"], ["num"], ["num"]]
    line = card.elements()[2]
    assert line.is_("p", "small")
    assert line.text() == "Sets are changed through your assistant for now: tell it what to fix."
    assert len(card.elements()) == 3
    # Read-only: nothing in it can be pressed or typed into.
    assert not [n for n in card.iter() if n.tag in ("form", "input", "select", "textarea", "button", "a")]


def test_a_session_with_no_weighted_set_shows_no_weight_column_on_its_edit_page(client):
    sign_in(client)
    made = services.log_lifts(only_user().id, {"sets": [{"exercise": "Pull-Up", "weight_kg": 0, "reps": 8},
                                                         {"exercise": "Pull-Up", "weight_kg": 0, "reps": 6}]}, "claude")
    _, _, [table] = sets_card_of(edit_of(client, "lift_session", made["id"]))
    assert table.headers == ["Exercise", "Set", "Reps"]
    assert [[c.text() for c in r] for r in table.rows] == [["Pull-Up", "1", "8"], ["Pull-Up", "2", "6"]]


def test_the_sets_card_holds_the_same_sets_as_todays_lifts(client, every_kind):
    """The edit page draws a session's sets in a table, and Today by lift: each set is the same one in both."""
    _, _, [edited] = sets_card_of(edit_of(client, "lift_session", every_kind["lift_session"]))
    assert edited.headers == ["Exercise", "Set", "Weight (kg)", "Reps"]
    table = [tuple(c.text() for c in r) for r in edited.rows]
    lifts = board().panel(day_of(client, every_kind["today"]), "Lifts")
    today = [(name, term.removeprefix("Set "), *(said.split(" kg × ") if "×" in said else ("", said.removesuffix(" reps"))))
             for name in board().rows(lifts) for term, said in board().facts(board().row(lifts, name)).items()]
    assert table == today == [("Back Squat", "1", "60", "5"), ("Pull-Up", "1", "", "8")]


def test_the_sets_table_macro_drops_the_weight_column_and_blanks_a_zero():
    module = web.templates.env.get_template("_parts.html").module
    weighted = str(module.sets_table([{"exercise": "Back Squat", "set_number": 1, "weight_kg": 102.5, "reps": 5},
                                      {"exercise": "Pull-Up", "set_number": 1, "weight_kg": 0, "reps": 8}]))
    assert weighted.startswith('<div class="table-wrap">\n  <table>') and weighted.endswith("</table>\n</div>")
    assert '<thead><tr><th>Exercise</th><th class="num">Set</th><th class="num">Weight (kg)</th>' \
        '<th class="num">Reps</th></tr></thead>' in weighted
    assert '<tr><td>Back Squat</td><td class="num">1</td><td class="num">102.5</td><td class="num">5</td></tr>' \
        in weighted
    assert '<tr><td>Pull-Up</td><td class="num">1</td><td class="num"></td><td class="num">8</td></tr>' in weighted
    bare = str(module.sets_table([{"exercise": "Pull-Up", "set_number": 1, "weight_kg": 0, "reps": 8}]))
    assert "Weight" not in bare and bare.count("<td") == 3
    assert '<thead><tr><th>Exercise</th><th class="num">Set</th><th class="num">Reps</th></tr></thead>' in bare
    hostile = str(module.sets_table([{"exercise": '<b>"Squat"</b> & co', "set_number": 1, "weight_kg": 60, "reps": 5}]))
    assert "<tr><td>&lt;b&gt;&#34;Squat&#34;&lt;/b&gt; &amp; co</td>" in hostile and "<b>" not in hostile


# One refused edit per kind of control: an input, a typed 0, a select, a textarea and a date. The field it lands
# on, the page's own words there, and what comes back in the control (a select keeps no choice off its list).
EDIT_ERRORS = [
    ("bodyweight", {"kg": "abc"}, "kg", "That weight was not saved: give it in kg, from 20 to 400.", "abc"),
    ("bodyweight", {"kg": "0"}, "kg", "That weight was not saved: give it in kg, from 20 to 400.", "0"),
    ("bodyweight", {"kg": " abc "}, "kg", "That weight was not saved: give it in kg, from 20 to 400.", " abc "),
    ("measurement", {"value": "500"}, "value", "That value was not saved: give waist in cm, from 30 to 300.", "500"),
    ("lift_session", {"notes": "x" * 2001}, "notes", "Those notes were not saved: keep them to 2,000 characters or fewer.",
     "x" * 2001),
    ("food_entry", {"description": "Biryani", "kcal": "abc", "meal": "lunch"}, "kcal",
     "That kcal was not saved: give a number from 0 to 5,000. It is kept as a whole number.", "abc"),
    ("food_entry", {"description": "Biryani", "kcal": "1250", "meal": "brunch"}, "meal",
     "Choose breakfast, lunch, dinner or snack.", None),
    ("cardio_entry", {"exercise": "Treadmill Run", "minutes": "0"}, "minutes", "Give the minutes, from 1 to 600.", "0"),
    ("cardio_entry", {"exercise": "Back Squat", "minutes": "30"}, "exercise", "Choose an activity from the list.", None),
    ("cardio_entry", {"exercise": "Treadmill Run", "minutes": "30", "notes": "x" * 2001}, "notes",
     "Keep the notes to 2,000 characters or fewer.", "x" * 2001),
    ("food_entry", {"description": "", "kcal": "1250", "meal": "lunch"}, "description",
     "Give a description, up to 200 characters.", None),
    ("cardio_entry", {"exercise": "Treadmill Run", "minutes": "30", "distance_km": "500"}, "distance_km",
     "Give the distance in km, from 0.01 to 300, or leave it empty.", "500"),
    ("cardio_entry", {"exercise": "Treadmill Run", "minutes": "30", "incline_pct": "50"}, "incline_pct",
     "Give the incline in %, from 0 to 40, or leave it empty.", "50"),
    ("cardio_entry", {"exercise": "Treadmill Run", "minutes": "30", "speed_kmh": "100"}, "speed_kmh",
     "Give the speed in km/h, from 0.1 to 60, or leave it empty.", "100"),
    ("cardio_entry", {"exercise": "Treadmill Run", "minutes": "30", "avg_hr": "300"}, "avg_hr",
     "Give the average heart rate, 30 to 240, as a whole number, or leave it empty.", "300"),
    ("cardio_entry", {"exercise": "Treadmill Run", "minutes": "30", "machine_kcal": "9000"}, "machine_kcal",
     "Give the machine's number, 1 to 5,000, as a whole number, or leave it empty.", "9000"),
    ("bodyweight", {"kg": "80", "date": "2099-01-01"}, "date",
     "That date cannot be used: choose a day up to today, from the last two years.", "2099-01-01"),
]


@pytest.mark.parametrize("kind, data, name, words, typed", EDIT_ERRORS,
                         ids=[f"{k}-{n}-{(t or 'none')[:8]}" for k, _, n, _, t in EDIT_ERRORS])
def test_each_edit_error_sits_under_its_field_tied_to_it_and_keeps_what_was_typed(client, every_kind, kind, data,
                                                                                   name, words, typed):
    entry_id = every_kind[kind]
    before = next(r for r in rows(EDIT_MODELS[kind], only_user().id) if r.id == entry_id)
    r = post_as_drawn(client, f"/entries/{kind}/{entry_id}/edit", **{"date": every_kind["today"], **data})
    assert r.status_code == 400
    assert title_of(r.text) == f"Edit {web.PAGE_WORDS[kind].lower()} · Spotter"
    assert '<body class="calm" id="top">' in r.text  # a zone is saved on this account
    form = edit_form(r.text)
    [field] = [f for f in form.find_all("div", "field") if [c for c in f.elements() if c.attrs.get("name") == name]]
    assert field.classes == ["field", "has-error"]
    label, control, error, *under = field.elements()
    assert [(shape(n), n.text()) for n in under] == (
        [(("p", "hint"), "Your assistant sees this note with the entry.")] if name == "notes" else [])
    assert label.tag == "label" and control.attrs["name"] == name
    assert control.attrs["aria-invalid"] == "true"
    # The error first, then the measurement's name line on Value, and the line under Notes.
    assert control.attrs["aria-describedby"] == f"{control.attrs['id']}-error" + {
        "value": " edit-value-name", "notes": " edit-notes-hint"}.get(name, "")
    assert error.is_("p", "error") and error.attrs["id"] == f"{control.attrs['id']}-error" and error.text() == words
    assert next(f for f in controls_of(r.text) if f["name"] == name)["value"] == typed
    # Only the refused field is marked, nothing sits at the top of the form, and nothing was written.
    assert [c.attrs["name"] for c in form.iter() if c.attrs.get("aria-invalid") == "true"] == [name]
    assert not form.find_all("div", "error")
    after = next(x for x in rows(EDIT_MODELS[kind], only_user().id) if x.id == entry_id)
    assert (after.date, after.deleted_at) == (before.date, before.deleted_at)
    assert "claude" not in re.sub(r"<[^>]+>", " ", r.text).casefold()


def test_what_was_typed_into_an_edit_comes_back_escaped(client, every_kind):
    r = post_as_drawn(client, f"/entries/food_entry/{every_kind['food_entry']}/edit", description='<b>"x"</b>', kcal="abc",
             meal="lunch", date=every_kind["today"])
    assert r.status_code == 400
    assert 'value="&lt;b&gt;&#34;x&#34;&lt;/b&gt;"' in r.text and '<b>"x"</b>' not in r.text


def test_an_edit_refusal_with_no_field_of_its_own_sits_at_the_top_of_the_form(client, every_kind, monkeypatch):
    monkeypatch.setattr(services, "edit_entry", lambda *args: {"error": "invalid_kind", "message": "x", "fix": "y"})
    r = post_as_drawn(client, f"/entries/measurement/{every_kind['measurement']}/edit", value="83", date=every_kind["today"])
    assert r.status_code == 400 and title_of(r.text) == "Edit measurement · Spotter"
    form = edit_form(r.text)
    token, strip = form.elements()[:2]
    assert token.attrs == {"type": "hidden", "name": "csrf_token", "value": token.attrs["value"]}
    assert strip.is_("div", "error") and [p.tag for p in strip.elements()] == ["p"]
    assert strip.text() == "Choose a kind from the list."
    assert not form.find_all("p", "error") and "aria-invalid" not in r.text and "has-error" not in r.text


@pytest.mark.parametrize("kind, change", [("bodyweight", {"kg": "79.5"}), ("measurement", {"value": "83"}),
                                          ("lift_session", {"notes": "heavy day"}),
                                          ("food_entry", {"kcal": "1200"}), ("cardio_entry", {"minutes": "60"})])
def test_an_edit_lands_on_the_day_marked_saved_and_the_form_as_drawn_is_unchanged(client, every_kind, kind, change):
    on, entry_id = every_kind["today"], every_kind[kind]
    edit = f"/entries/{kind}/{entry_id}/edit"
    assert "error" not in services.edit_entry(only_user().id, kind, entry_id, {"notes": "two\nlines"}, "claude")
    drawn = {f["name"]: f["value"] or "" for f in controls_of(edit_of(client, kind, entry_id))}
    # A browser sends a textarea's line breaks as CRLF.
    sent = {name: value.replace("\n", "\r\n") for name, value in drawn.items()}
    assert drawn["notes"] == "two\nlines" and sent["notes"] == "two\r\nlines"
    before = calls(only_user().id)
    assert location(post_as_drawn(client, edit, **sent)) == SITE + f"/day/{on}?saved=unchanged"
    assert calls(only_user().id) == before  # the form sent back as drawn writes nothing
    assert location(post_as_drawn(client, edit, **{**sent, **change})) == SITE + f"/day/{on}?saved={kind}:{entry_id}:3"
    redrawn = {f["name"]: f["value"] or "" for f in controls_of(edit_of(client, kind, entry_id))}
    assert redrawn == {**drawn, **change}
    row = next(r for r in rows(EDIT_MODELS[kind], only_user().id) if r.id == entry_id)
    assert "\r" not in (getattr(row, "notes", None) or "")


@pytest.mark.parametrize("kind", list(EDIT_LABELS))
def test_another_persons_entry_and_a_deleted_one_answer_404_on_the_edit_page(client, every_kind, make_user, kind):
    other = make_user()
    theirs = stock_every_kind(other)
    for r in (client.get(f"/entries/{kind}/{theirs[kind]}/edit"),
              post(client, f"/entries/{kind}/{theirs[kind]}/edit", date=every_kind["today"])):
        assert r.status_code == 404 and "There is nothing here." in r.text
        assert "Biryani" not in r.text and "Long one" not in r.text and "felt strong" not in r.text
    mine = every_kind[kind]
    assert post_as_drawn(client, f"/entries/{kind}/{mine}/delete").status_code == 303
    for r in (client.get(f"/entries/{kind}/{mine}/edit"), post_as_drawn(client, f"/entries/{kind}/{mine}/edit", date="")):
        assert r.status_code == 404 and "There is nothing here." in r.text


def test_the_field_draws_a_date_input_and_a_textarea_when_asked():
    date_input = parts_field("edit-date", "date", "Date", None, "2026-11-10", type="date", required=True)
    assert '<input id="edit-date" name="date" type="date" value="2026-11-10" required autocomplete="off">' in date_input
    notes = parts_field("edit-notes", "notes", "Notes", None, "a <b> note", rows=3)
    assert '<textarea id="edit-notes" name="notes" rows="3">a &lt;b&gt; note</textarea>' in notes
    assert "<input" not in notes
    empty = parts_field("edit-notes", "notes", "Notes", None, "", rows=2)
    assert '<textarea id="edit-notes" name="notes" rows="2"></textarea>' in empty
    refused = parts_field("edit-notes", "notes", "Notes", "Too long.", "x", rows=2, maxlength=2000)
    assert ('<textarea id="edit-notes" name="notes" rows="2" maxlength="2000" aria-invalid="true" '
            'aria-describedby="edit-notes-error">x</textarea>\n  <p class="error" id="edit-notes-error">Too long.</p>') \
        in refused
    assert "type=" not in parts_field("kg", "kg", "Weight (kg)", None, "72")
    asked = parts_field("edit-notes", "notes", "Notes", None, "", rows=2, required=True)
    assert '<textarea id="edit-notes" name="notes" rows="2" required></textarea>' in asked


# Each control's attributes as section L and the old page set them: (name, tag, inputmode, required, maxlength,
# rows). Every number input has an inputmode: numeric where only a whole number is taken.
NOTES_ATTRS = ("notes", "textarea", None, False, "2000", "2")  # on every kind, up to 2,000 characters
EDIT_ATTRS = {
    "bodyweight": [("kg", "input", "decimal", True, None, None), NOTES_ATTRS],
    "measurement": [("value", "input", "decimal", True, None, None), NOTES_ATTRS],
    "lift_session": [("notes", "textarea", None, False, "2000", "3")],
    "food_entry": [("description", "input", None, True, "200", None), ("kcal", "input", "numeric", True, None, None),
                   ("meal", "select", None, False, None, None), ("portion", "input", None, False, "64", None),
                   *[(m, "input", "decimal", False, None, None) for m in ("protein_g", "carbs_g", "fat_g")], NOTES_ATTRS],
    "cardio_entry": [("exercise", "select", None, False, None, None), ("minutes", "input", "decimal", True, None, None),
                     ("distance_km", "input", "decimal", False, None, None),
                     ("incline_pct", "input", "decimal", False, None, None),
                     ("speed_kmh", "input", "decimal", False, None, None),
                     ("avg_hr", "input", "numeric", False, None, None),
                     ("machine_kcal", "input", "numeric", False, None, None),
                     NOTES_ATTRS],
}


@pytest.mark.parametrize("kind", list(EDIT_ATTRS))
def test_each_edit_control_carries_its_inputmode_required_and_limits(client, every_kind, kind):
    fields = controls_of(edit_of(client, kind, every_kind[kind]))[:-1]  # the Date field is held above
    assert [(f["name"], f["tag"], f["inputmode"], f["required"], f["maxlength"], f["rows"]) for f in fields] \
        == EDIT_ATTRS[kind]


def test_the_edit_selects_offer_every_meal_and_every_activity(client, every_kind):
    [meal] = [f for f in controls_of(edit_of(client, "food_entry", every_kind["food_entry"])) if f["name"] == "meal"]
    assert meal["options"] == [("breakfast", "Breakfast"), ("lunch", "Lunch"), ("dinner", "Dinner"), ("snack", "Snack")]
    [activity] = [f for f in controls_of(edit_of(client, "cardio_entry", every_kind["cardio_entry"]))
                  if f["name"] == "exercise"]
    names = [e["name"] for e in services.all_exercises("cardio")["exercises"]]
    assert activity["options"] == [(name, name) for name in names] and len(names) >= 15


# ---------------------------------------------------------------- stage 6, step 4: Today's tiles and sheets

FIXED_NOW = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)  # the contract's fixed day, a Tuesday
NB = " "
# Why a week's cardio is no figure: a week nobody spoke of is not a 0 (figures-phase-1.md, 1e).
WHY_UNSAID = "as no training is logged, or said for all 7 days"
CONTROLS = ("a", "button", "input", "select", "textarea")


def without_glance(page: str) -> str:
    """The day page with its glance block cut out: what the rest of the page shows."""
    if '<div class="glance">' not in page:
        return page
    return page[:page.index('<div class="glance">')] + page[page.index('<div class="col-main">'):]


def glance_node(page: str):
    """div.glance read as a tree, or None."""
    from .test_pages_text import parse  # noqa: PLC0415 - test_pages_text imports this file

    found = parse(page).find_all("div", "glance")
    return found[0] if found else None


def slot(node, cls: str) -> str | None:
    found = node.find_all(cls=cls)
    return found[0].text() if found else None


def sheets_of(page: str) -> dict:
    """Each sheet in the glance block, by its id, read as a person reads it."""
    out = {}
    for s in glance_node(page).find_all("div", "sheet"):
        tables = s.find_all("table")
        rows = [r for r in tables[0].find_all("tr") if r.elements()[0].tag == "td"] if tables else []
        panels = s.find_all("div", "panel")
        out[s.attrs["id"]] = {
            "node": s, "period": slot(s, "period"), "giant": slot(s, "giant"), "title": slot(s, "noun"),
            "sentence": slot(s, "sentence"),
            "panel": [e.text() if e.tag != "svg" else "svg" for e in panels[0].elements()] if panels else None,
            "svg": s.find_all("svg"),
            "head": [c.text() for c in tables[0].find_all("th")] if tables else None,
            "rows": [[(c.text(), c.classes) for c in r.elements()] for r in rows],
            "middle": [shape(e)[:2] for e in s.elements()[3:-1]]}
    return out


def sheet_frame_findings(sheet: dict, sid: str, link: str | None, tag: tuple[str, str] | None = None) -> list[str]:
    """The sheet's frame (section L, the components and Today): a popover dialog named by its title, the head
    with the grab and the bar, the close button the first control with its two attributes, the number and the
    title, then the caller's part, the Open Progress link last. No form, every table in its wrap.
    link None: a Progress sheet, which has no Open Progress link. tag: a (variant, words) tag of its own right
    after the number, as the Maintenance sheet's estimate tag."""
    node, out = sheet["node"], []
    if (node.attrs.get("popover"), node.attrs.get("role"), node.attrs.get("aria-labelledby")) != (
            "", "dialog", f"{sid}-title"):
        out.append(f"not a dialog popover named by its title: {node.attrs}")
    kids = node.elements()
    head = kids[0].elements() if kids else []
    if shape(kids[0]) != ("div", "sheet-head") or [shape(e) for e in head] != [("div", "grab"), ("div", "sheet-bar")] \
            or head[0].attrs.get("aria-hidden") != "true":
        out.append("no sheet-head holding the grab and the bar")
    bar = head[1].elements() if len(head) == 2 else []
    close = {"class": "close", "type": "button", "popovertarget": sid, "popovertargetaction": "hide", "autofocus": ""}
    if not bar or bar[0].tag != "button" or bar[0].attrs != close or bar[0].text() != "Close":
        out.append(f"the close button is not first in the bar: {bar[0].attrs if bar else None}")
    if len(bar) != 2 or shape(bar[1]) != ("p", "period"):
        out.append("no period after the close button")
    controls = [n for n in node.iter() if n.tag in CONTROLS]
    if not controls or not bar or controls[0] is not bar[0]:
        out.append("the close button is not the sheet's first control")
    tagged = [("span", "tag", f"tag-{tag[0]}")] if tag else []
    title = kids[2 + len(tagged)] if len(kids) > 2 + len(tagged) else kids[-1]
    if [shape(k) for k in kids[1:3 + len(tagged)]] != [("p", "giant"), *tagged, ("h2", "noun")] \
            or title.attrs.get("id") != f"{sid}-title":
        out.append("no number then its title")
    if tag and kids[2].text() != tag[1]:
        out.append(f"the tag after the number reads {kids[2].text()!r}")
    last = kids[-1]
    anchor = last.elements()
    if link is None:
        if node.find_all(cls="sheet-link") or any(a.text() == "Open Progress" for a in node.find_all("a")):
            out.append("a Progress sheet holds an Open Progress link")
    elif shape(last) != ("p", "sheet-link") or len(anchor) != 1 \
            or anchor[0].attrs != {"class": "button secondary", "href": link} or anchor[0].text() != "Open Progress":
        out.append("the sheet does not end with its secondary Open Progress link")
    if node.find_all("form") or node.find_all("input"):
        out.append("a sheet holds a form")
    out += [f"a table outside div.table-wrap: {t.text()[:30]!r}" for t in node.find_all("table")
            if not t.parent.is_("div", "table-wrap")]
    return out


@pytest.fixture
def fixed_day(client, monkeypatch):
    """The contract's fixed day: the four weeks, the clock pinned to Tuesday 10 November 2026."""
    sign_in(client)
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    assert "error" not in four_weeks(only_user().id)
    return day_of(client, "2026-11-10")


def week_days(page: str) -> list[tuple[str, str, bool]] | None:
    """The last 7 days in Today's head: (its address, its words, whether it is today). None where they are not drawn."""
    s = reader()
    found = [n for n in s.main(page).find_all("nav") if n.attrs.get("aria-label") == "The last 7 days"]
    return [(a.attrs["href"], s.text(a.find_all("span", "sr")[0]), "aria-current" in a.attrs)
            for a in found[0].find_all("a")] if found else None


def month_days(page: str) -> list[tuple[str, str, str, bool]]:
    """Progress' last 28 days: (its address, its block, its words, whether it is today)."""
    s = reader()
    [month] = s.panel(page, "Last 28 days").find_all("div", "month")
    return [(a.attrs["href"], " ".join(a.classes), s.text(a), "aria-current" in a.attrs) for a in month.find_all("a")]


def weeks_said(page: str) -> list[str]:
    """Progress' 4 weeks, one by one, the newest first."""
    s = reader()
    return [s.text(li) for li in s.row(s.panel(page, "Last 28 days"), "Cardio, last 7 days").find_all("li")]


def food_bars(page: str) -> list[tuple[str, str, bool]]:
    """The 7 days of Progress' food: (its address, its words, whether it is drawn as still going)."""
    [days] = reader().panel(page, "Eaten a day").find_all("div", "days7")
    return [(a.attrs["href"], a.attrs["aria-label"].replace(NB, " "), "open" in a.classes) for a in days.find_all("a")]


def food_goal(page: str) -> tuple[list[str], list[str]]:
    """The goal drawn across the 7 days: (the words on its line, the sentence for a screen reader). Both empty with no goal."""
    s = reader()
    [days] = s.panel(page, "Eaten a day").find_all("div", "days7")
    drawn = days.find_all("svg", "aim")
    assert sum(len(svg.find_all("line", "goal")) for svg in drawn) == len(drawn) < 2
    return [s.text(t) for svg in drawn for t in svg.find_all("text", "goal-words")], [s.text(d) for svg in drawn for d in svg.find_all("desc")]


def test_the_weight_food_and_training_figures_on_the_fixed_day(fixed_day, client):
    """The fixed-day values: 78.6 kg, the weigh-in of that day, down 1.3 kg from 79.9 kg on Wed 14 Oct, on both pages, then on
    Progress 2,228 kcal over the 6 of the 7 days that are over, and 3 sessions. No weekly rate of the weight is on either."""
    today, progress = panel_read(fixed_day, "Body weight"), client.get("/progress").text
    assert (today["figure"], today["beside"], today["lines"]) == ("78.6 kg", "Down 1.3 kg since Wed 14 Oct", [])
    weight, s = panel_read(progress, "Body weight"), reader()
    assert (weight["figure"], weight["beside"], weight["lines"]) == ("78.6 kg", "Down 1.3 kg since Wed 14 Oct", [])
    assert services.get_trends(only_user().id)["bodyweight"]["rate_per_week"] < 0  # there is one, and it is not said
    for page in (fixed_day, progress):
        said = s.text(s.panel(page, "Body weight"))
        assert "78.6 kg" in said and not re.search("a week|weekly|trend|average", said, re.I), said
    food = panel_read(progress, "Eaten a day")
    assert (food["figure"], food["beside"], food["lines"]) == ("2,228 kcal", "Average, last 7 days", [])
    assert panel_read(progress, "Last 28 days")["rows"]["Lift sessions a week"] == (
        "3", {"Last 7 days": "3 lift sessions"}, ["Average of the last 4 weeks."])
    # A figure and its unit never part at a line's end.
    assert [said for said in (f">78.6{NB}kg<", f"Down 1.3{NB}kg since Wed 14 Oct") for page in (fixed_day, progress)
            if said not in page.replace("&nbsp;", NB)] == []


def test_today_leads_to_progress_and_each_row_there_opens_with_no_script(fixed_day, client):
    """Today's way to the figures is the Progress tab. There each row is a details, its name and its figure in its summary,
    so it opens in the page with no script, no button and nothing over it."""
    s = reader()
    [tabs] = [n for n in s.parse(fixed_day).find_all("nav") if n.attrs.get("aria-label") == "Main"]
    assert [(s.text(a), a.attrs["href"]) for a in tabs.find_all("a")] == [
        ("Today", "/today"), ("Progress", "/progress"), ("Goals", "/goals"), ("Settings", "/settings")]
    progress = client.get("/progress").text
    held = {name: s.rows(s.panel(progress, name)) for name in s.panels(progress)}
    assert {name: list(said) for name, said in held.items()} == {
        "Body weight": ["Weigh-ins"], "Eaten a day": ["Last 4 weeks", "To hold your weight, estimated"],
        "Lifts": ["Back Squat", "Barbell Row", "Bench Press", "Deadlift", "Overhead Press", "Pull-Up"],
        "Last 28 days": ["Lift sessions a week", "Cardio, last 7 days"],
        "Cardio, last 28 days": ["Outdoor Run", "Stationary Bike", "Treadmill Walk"]}
    for name, said in held.items():
        for row, figure in said.items():
            node = s.row(s.panel(progress, name), row)
            assert (node.tag, node.elements()[0].tag, "open" in node.attrs) == ("details", "summary", False) and figure, row
    assert not s.main(progress).find_all("button") and "popover" not in progress and "popover" not in fixed_day


def test_the_weight_drawing_and_its_weigh_ins_on_the_fixed_day(fixed_day, client):
    """Today's drawing and Progress' hold every weigh-in of the 28 days, each with its day and its figure, and Progress' row
    says the latest, the highest and the lowest."""
    today, page = weight_drawn(fixed_day), client.get("/progress").text
    progress = weight_drawn(page)
    dots = expected_dots(only_user().id)
    assert today["dots"] == progress["dots"] == dots and len(dots) == 28
    assert (dots[0], dots[-1]) == ("Wed 14 Oct: 79.9 kg", "Tue 10 Nov: 78.6 kg")
    assert today["lined"] and progress["lined"]
    # A finger or an arrow key on a day reads what was weighed on it, and nothing else.
    read = [dot.split(": ") for dot in dots]
    for drawn in (today, progress):
        assert [[words.replace(NB, " ") for words in point[2:]] for point in drawn["reads"]] == read
    assert today["name"].replace(NB, " ") == (
        "Body weight. From 79.9 kg on Wed 14 Oct to 78.6 kg on Tue 10 Nov. 28 weigh-ins from Wed 14 Oct to Tue 10 Nov. "
        "Latest 78.6 kg on Tue 10 Nov.")
    assert panel_read(page, "Body weight")["rows"] == {"Weigh-ins": (
        "28", {"Latest, Tue 10 Nov": "78.6 kg", "Highest, Fri 16 Oct": "80.1 kg", "Lowest, Tue 10 Nov": "78.6 kg"}, [DOTS])}


def test_the_calories_a_day_on_the_fixed_day(client, fixed_day):
    """Progress says what is eaten a day, over the last 7 days and the last 28. Today has the way to set a target."""
    page = client.get("/progress").text
    food = board().panel(page, "Eaten a day")
    assert [board().text(n) for n in (food.find_all("span", "note")[0], food.find_all("p", "big")[0])] == [
        "Average, last 7 days", "2,228 kcal"]
    assert board().rows(food)["Last 4 weeks"] == "2,198 kcal"
    weeks = board().row(food, "Last 4 weeks")
    assert board().facts(weeks) == {"Logged": "27 days", "Of the last 7": "6 days", "From estimates": "41%"}
    assert [board().text(p) for p in weeks.find_all("p")] == ["Average a day, without today, which is not over yet."]
    # The chart: a bar a day, each a link named by its day and its kcal, as get_days has them.
    held = services.get_days(only_user().id)["days"][-7:]
    [chart] = food.find_all("div", "days7")
    assert [(a.attrs["href"], a.attrs["aria-label"].replace("\u00a0", " ")) for a in chart.find_all("a")] == [
        (f"/day/{d['date']}", f"{formatting.day(d['date'], '2026-11-10')}: {formatting.show(d['kcal'], 'kcal')}") for d in held]
    assert "oal" not in food.text()  # no target is set, so none is drawn
    assert eaten_of(fixed_day)["under"][0] == "No calorie target set. Set one"
    assert '<a href="/goals#targets">Set one</a>' in fixed_day


def test_the_training_of_each_week_on_the_fixed_day(fixed_day, client):
    page = client.get("/progress").text
    training = panel_read(page, "Last 28 days")
    assert training["beside"] == "12 lift sessions" and training["rows"] == {
        "Lift sessions a week": ("3", {"Last 7 days": "3 lift sessions"}, ["Average of the last 4 weeks."]),
        "Cardio, last 7 days": ("85 min", {}, [])}
    assert panel_read(page, "Cardio, last 28 days")["beside"] == "85 min a week"
    s = reader()
    cardio = s.row(s.panel(page, "Last 28 days"), "Cardio, last 7 days")
    assert [s.text(h) for h in cardio.find_all("h3")] == ["Each week, up to its last day"]
    assert weeks_said(page) == [f"{day} 3 lift sessions, {minutes} min cardio" for day, minutes in (
        ("Tue 10 Nov", "85"), ("Tue 3 Nov", "85"), ("Tue 27 Oct", "86"), ("Tue 20 Oct", "86"))]
    # No target is set: Goals draws no week against one, and says where to set it.
    goals = client.get("/goals").text
    assert "Last 7 days" not in s.panels(goals) and "Set daily and weekly amounts" in s.rows(goals)


def test_the_week_and_the_trend_read_as_text_say_no_claude_and_hold_no_form(fixed_day):
    main = board().main(fixed_day)
    [trend] = board().panel(fixed_day, "Body weight").find_all("div", "trail")
    for part in (main.elements()[0], trend.parent):
        assert run_together(part) == [] and says_claude(part) == []  # a name never touches its figure
        assert not part.find_all("form") and board().text(part)
    assert "sample" not in fixed_day.casefold()


ASK = "Tell your AI and it shows here."


def test_a_new_account_shows_no_figure_and_how_to_start(client):
    """Nothing is logged, so no panel, no 0 and no "not known" is drawn on either page. Each says how to start."""
    s = reader()
    sign_in(client)
    today, progress = day_of(client, today_of(only_user()).isoformat()), client.get("/progress").text
    assert s.panels(today) == ["More"] and week_days(today) is None and s.panels(progress) == []
    hello = {name: s.main(page).find_all("section", "hello")[0] for name, page in (("today", today), ("progress", progress))}
    assert s.text(hello["today"].find_all("h2")[0]) == "Your record starts here"
    assert s.text(hello["today"].find_all("p", "lead")[0]) == (
        "Send this to your AI. It asks you 3 questions. After that, tell it what you ate, lifted or did.")
    assert s.text(hello["today"].find_all("code")[0]) == "Hey, can you help me set up Spotter?"
    assert s.text(hello["progress"]) == (
        "The first line starts itYour weight, your lifts, your food and your cardio each get a graph here, from the first time "
        "you log one. Start on Today")
    assert [(a.attrs["href"], s.text(a)) for a in hello["progress"].find_all("a")] == [("/today", "Start on Today")]
    assert not re.search(r"\d", s.text(s.main(progress)))
    for page in (today, progress):
        assert not re.search(r"\b0\b|not known|No weigh-ins|No food", s.text(s.main(page)), re.I)
    # The 4 forms are there for a person with no assistant at hand.
    more = s.row(s.panel(today, "More"), "More")
    assert [s.text(d.elements()[0]) for d in more.find_all("details")] == ["Add food", "Add cardio", "Add weigh-in",
                                                                           "Add measurement"]


def test_food_in_28_days_but_none_in_7_has_no_7_day_average(client):
    sign_in(client)
    ten_ago = (today_of(only_user()) - timedelta(days=10)).isoformat()
    assert "error" not in services.log_food(only_user().id, {"date": ten_ago, "entries": [
        {"description": "Dal", "kcal": 400}]}, "claude")
    today, page = day_of(client, today_of(only_user()).isoformat()), client.get("/progress").text
    food = panel_read(page, "Eaten a day")
    assert (food["figure"], food["beside"], food["lines"]) == ("No average", "Last 7 days", [NO_FOOD])
    assert [words.split(": ")[1] for _, words, _ in food_bars(page)] == ["Nothing logged"] * 7
    assert food["rows"]["Last 4 weeks"] == ("400 kcal", {"Logged": "1 day", "Of the last 7": "0 days", "From estimates": "0%"},
                                            ["Average a day."])
    assert reader().panels(today) == ["Eaten today", "More"]
    assert panel_read(today, "Eaten today")["figure"] == "No food yet"
    assert not_logged(today) == ("Not logged today", f"Food, lifts, cardio, a weigh-in and measurements. {ASK}")
    assert reader().panels(page) == ["Eaten a day"]


@pytest.mark.parametrize("state, today_panels, progress_panels, wanting", [
    ("new", ["More"], [], None),
    ("food", ["Eaten today", "More"], ["Eaten a day"], "Food, lifts, cardio, a weigh-in and measurements."),
    ("food today alone", ["Eaten today so far", "More"], ["Eaten a day"], "Lifts, cardio, a weigh-in and measurements."),
    ("weighed", ["Eaten today", "Body weight", "More"], ["Body weight"], "Food, lifts, cardio and measurements."),
    ("old food and an old weigh-in", ["Eaten today", "Body weight", "More"], ["Body weight", "Eaten a day"],
     "Food, lifts, cardio, a weigh-in and measurements."),
    ("both", ["Eaten today", "Body weight", "More"], ["Body weight", "Eaten a day"], "Food, lifts, cardio and measurements."),
])
def test_which_panels_are_drawn_state_by_state(client, state, today_panels, progress_panels, wanting):
    """What was never logged is not drawn, on either page, and Today's More says what the day lacks and how to log it. One
    weigh-in or one food at any time draws its panel, even with none in the 28 days."""
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    ago = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
    if state in ("food", "both"):
        services.log_food(uid, {"date": ago(1), "entries": [{"description": "Dal", "kcal": 400}]}, "claude")
    if state == "food today alone":
        services.log_food(uid, {"entries": [{"description": "Dal", "kcal": 400}]}, "claude")
    if state in ("weighed", "both"):
        services.log_bodyweight(uid, {"kg": "80"}, "claude")
    if state == "old food and an old weigh-in":
        assert "error" not in services.log_food(uid, {"date": ago(10), "entries": [{"description": "Dal", "kcal": 400}]},
                                                "claude")
        services.log_bodyweight(uid, {"kg": "80", "date": ago(40)}, "claude")
    page, progress = day_of(client, today.isoformat()), client.get("/progress").text
    assert reader().panels(page) == today_panels and reader().panels(progress) == progress_panels
    assert not_logged(page) == (("Not logged today", f"{wanting} {ASK}") if wanting else None)
    assert "Start on Today" in progress if state == "new" else "Start on Today" not in progress


def test_one_weigh_in_has_no_rate_and_the_chart_says_why_it_is_empty(client, pinned):
    sign_in(client)
    services.log_bodyweight(only_user().id, {"kg": "80"}, "claude")
    page, progress = day_of(client, today_of(only_user()).isoformat()), client.get("/progress").text
    only_one = ["One weigh-in in the last 28 days. The chart starts from the second one."]
    assert panel_read(page, "Body weight") == {"figure": "80 kg", "beside": None, "lines": only_one,
                                                "rows": {"Weigh-in today": ("80 kg", {}, [])}}
    # Neither page has a rate, or a word on why there is none.
    held = panel_read(progress, "Body weight")
    assert (held["figure"], held["beside"], held["lines"]) == ("80 kg", None, only_one)
    assert held["rows"]["Weigh-ins"] == (
        "1", {"Latest, Tue 10 Nov": "80 kg", "Highest, Tue 10 Nov": "80 kg", "Lowest, Tue 10 Nov": "80 kg"},
        ["Of the last 28 days."])
    assert weight_drawn(page) is None and weight_drawn(progress) is None


def test_weigh_ins_but_none_in_28_days_still_show_the_latest_and_say_why_there_is_no_chart(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    for n in (40, 45):
        services.log_bodyweight(uid, {"kg": "80", "date": (today - timedelta(days=n)).isoformat()}, "claude")
    page, progress = day_of(client, today.isoformat()), client.get("/progress").text
    none = ["No weigh-ins in the last 28 days."]
    assert panel_read(page, "Body weight") == {"figure": "80 kg", "beside": None, "lines": none, "rows": {}}
    held = panel_read(progress, "Body weight")
    assert (held["figure"], held["beside"], held["lines"]) == ("80 kg", None, none)
    # The last weigh-in is said, and said to be from before the 28 days.
    assert held["rows"]["Weigh-ins"] == ("0", {"Latest, before these days": "80 kg"}, ["Of the last 28 days."])
    assert weight_drawn(page) is None and weight_drawn(progress) is None


def test_two_recent_weigh_ins_draw_the_chart_with_no_rate(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    services.log_bodyweight(uid, {"kg": "80.4", "date": (today - timedelta(days=3)).isoformat()}, "claude")
    services.log_bodyweight(uid, {"kg": "80"}, "claude")
    page, progress = day_of(client, today.isoformat()), client.get("/progress").text
    for drawn in (weight_drawn(page), weight_drawn(progress)):  # 2 days are 2 dots, and a line between them
        assert drawn["dots"] == [f"{formatting.day(today - timedelta(days=3), today)}: 80.4 kg",
                                 f"{formatting.day(today, today)}: 80 kg"] and drawn["lined"]
    first = formatting.day(today - timedelta(days=3), today)
    for one in (page, progress):  # how far it went, from the one to the other, and no rate
        held = panel_read(one, "Body weight")
        assert (held["figure"], held["beside"]) == ("80 kg", f"Down 0.4 kg since {first}")
    assert panel_read(progress, "Body weight")["rows"]["Weigh-ins"][2] == [DOTS]


@pytest.mark.parametrize("sessions, cardio, said", [
    (None, None, []),
    (0, None, ["Lift sessions 0 goal Not known"]),
    (None, 150, ["Cardio 150 min goal Not known"]),
    (None, 0, ["Cardio 0 min goal Not known"]),
    (3, 150, ["Lift sessions 3 goal Not known", "Cardio 150 min goal Not known"]),
])
def test_goals_names_each_weekly_target_that_is_set(client, sessions, cardio, said):
    """The weekly targets stand on Goals, each with its figure, though what was done in the week is not known. The form
    holds the same figures. With none set there is no week against one, and the page says where to set it."""
    sign_in(client)
    targets = {k: v for k, v in (("target_sessions_per_week", sessions), ("target_cardio_minutes_per_week", cardio))
               if v is not None}
    if targets:
        assert "error" not in services.update_settings(only_user().id, targets, "web")
    s, page = reader(), client.get("/goals").text
    typed = {n.attrs["name"]: n.attrs.get("value") or None for n in s.main(page).find_all("input")
             if n.attrs.get("name", "").startswith("target_")}
    assert typed == {"target_sessions_per_week": None if sessions is None else str(sessions),
                     "target_cardio_minutes_per_week": None if cardio is None else str(cardio)}
    week = s.panel(page, "Last 7 days")
    assert (week is None) == (not said)
    assert ("Change these amounts" if said else "Set daily and weekly amounts") in s.rows(page)
    assert [s.text(row) for row in (week.find_all("div", "row") if week else [])] == said


def test_a_weight_that_has_not_moved_and_a_calorie_target_are_said(client, pinned):
    """A weight that is what it was is said to be, with the day it is held against, and never as a change that is missing or
    of 0. A target shows beside the food."""
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    assert "error" not in services.update_settings(uid, {"calorie_target_kcal": 2000}, "web")
    for n in (21, 14, 7, 0):
        services.log_bodyweight(uid, {"kg": "80", "date": (today - timedelta(days=n)).isoformat()}, "claude")
    services.log_food(uid, {"date": (today - timedelta(days=1)).isoformat(),
                            "entries": [{"description": "Thali", "kcal": 1000}]}, "claude")
    page, progress = day_of(client, today.isoformat()), client.get("/progress").text
    assert services.get_trends(uid)["bodyweight"]["rate_per_week"] == 0
    for one in (page, progress):  # 80 kg on each of the 4 days, the first of them 21 days back
        held = panel_read(one, "Body weight")
        assert (held["figure"], held["beside"], held["lines"]) == ("80 kg", "The same as Tue 20 Oct", [])
    count, facts, lines = panel_read(progress, "Body weight")["rows"]["Weigh-ins"]
    assert (count, facts) == expected_weigh_ins(uid) == ("4", WEIGHED_ONCE)
    assert lines == [DOTS]
    food = panel_read(progress, "Eaten a day")
    assert (food["figure"], food["beside"]) == ("1,000 kcal", "Average, last 7 days")
    assert food["rows"]["Last 4 weeks"] == ("1,000 kcal", {"Logged": "1 day", "Of the last 7": "1 day", "From estimates": "0%"},
                                            ["Average a day."])
    assert food_goal(progress) == (["Goal 2,000"], ["The dashed line is your goal, 2,000 kcal a day."])
    s = reader()
    assert "2,000 kcal is the target" in [s.text(p) for p in s.panel(page, "Eaten today").find_all("p", "note")]


def test_a_past_day_shows_nothing_of_now(client, stocked):
    """The last 7 days, the weight trend and the goals' line are of now, so another day has none. Its own entries are there."""
    s, early = reader(), (stocked["today"] - timedelta(days=40)).isoformat()
    for on, panels in ((stocked["yesterday"], ["Eaten", "Lifts", "Also logged", "More"]), (early, ["Eaten", "More"])):
        page = day_of(client, on)
        assert s.panels(page) == panels and week_days(page) is None, on
        assert "Goals" not in s.rows(page) and "Set one" not in page and "popover" not in page, on
    assert s.rows(s.panel(day_of(client, stocked["yesterday"]), "Also logged")) == {"Weigh-in": "78.9 kg"}
    today = day_of(client, stocked["today"].isoformat())
    assert panel_read(today, "Body weight") is not None and len(week_days(today)) == 7


def test_a_day_after_today_shows_nothing_of_now(client):
    sign_in(client)
    user = only_user()
    services.update_settings(user.id, {"time_zone": "Pacific/Kiritimati"}, "web")  # UTC+14
    services.log_bodyweight(user.id, {"kg": "70"}, "claude")
    later = today_of(user).isoformat()
    services.update_settings(user.id, {"time_zone": "Pacific/Pago_Pago"}, "web")  # UTC-11
    s, page = reader(), day_of(client, later)
    assert s.panels(page) == ["Eaten", "Also logged", "More"] and week_days(page) is None and "popover" not in page
    assert s.rows(s.panel(page, "Also logged")) == {"Weigh-in": "70 kg"}  # the day's own entry is there
    today = day_of(client, today_of(user).isoformat())
    assert panel_read(today, "Body weight")["figure"] == "70 kg" and len(week_days(today)) == 7


def test_a_form_sent_back_with_its_error_keeps_the_figures_of_now(client):
    s = reader()
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    assert "error" not in services.log_bodyweight(uid, {"kg": "80", "date": (today - timedelta(days=1)).isoformat()}, "claude")
    before = day_of(client, today.isoformat())
    r = post(client, f"/day/{today.isoformat()}/weigh-in", kg="abc")
    assert r.status_code == 400 and s.panels(r.text) == s.panels(before) == ["Eaten today", "Body weight", "More"]
    assert panel_read(r.text, "Body weight") == panel_read(before, "Body weight")
    assert week_days(r.text) == week_days(before) and len(week_days(before)) == 7
    more = s.row(s.panel(r.text, "More"), "More")
    [kg] = [n for n in more.find_all("input") if n.attrs.get("name") == "kg"]
    assert "open" in more.attrs and (kg.attrs["value"], kg.attrs["aria-invalid"]) == ("abc", "true")
    assert [s.text(p) for p in more.find_all("p", "error")] == ["That weight was not saved: give it in kg, from 20 to 400."]
    assert [p.attrs["id"] for p in more.find_all("p", "error")] == kg.attrs["aria-describedby"].split()[:1]


@pytest.mark.parametrize("read", ["get_trends", "get_days"])
def test_a_failed_read_draws_no_week_and_no_trend(client, monkeypatch, read):
    sign_in(client)
    assert "error" not in services.log_bodyweight(only_user().id, {"kg": "80"}, "claude")
    on = today_of(only_user()).isoformat()
    page = day_of(client, on)
    assert 'aria-label="The last 7 days"' in page and board().panels(page) == ["Eaten today", "Body weight", "More"]
    monkeypatch.setattr(services, read, lambda *a: {"error": "no_account", "message": "x", "fix": "y"})
    page = day_of(client, on)
    assert 'aria-label="The last 7 days"' not in page and board().panels(page) == ["Eaten today", "Also logged", "More"]
    # The day's own figures and the way to the day before stay.
    assert board().rows(page)["Weigh-in today"] == "80 kg" and 'rel="prev">Previous day</a>' in page


def test_glance_of_hands_back_the_reads_as_they_come(client, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    uid = only_user().id
    assert "error" not in four_weeks(uid)
    glance = asyncio.run(web.glance_of(uid))
    trends, days = services.get_trends(uid), services.get_days(uid)
    assert "error" not in trends and "error" not in days
    assert glance == {"trends": trends, "days": days}  # and nothing of the web's own


def test_now_is_the_latest_weigh_in_however_old_it_is_and_progress_says_its_day(client, monkeypatch):
    """bodyweight.now is the latest weigh-in as it was logged, and now_on its day: with every weigh-in older than the 28
    days, which leaves the series empty, with one in the 28 and with one in the 7. Both pages lead with it, and Progress
    says its day, or that it is from before the days drawn."""
    sign_in(client)
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    uid, fixed = only_user().id, date(2026, 11, 10)

    def weighed(days_ago, kg):
        assert "error" not in services.log_bodyweight(
            uid, {"kg": kg, "date": (fixed - timedelta(days=days_ago)).isoformat()}, "claude")
        trends, progress = services.get_trends(uid), panel_read(client.get("/progress").text, "Body weight")
        assert trends["today"] == fixed.isoformat()
        assert panel_read(day_of(client, fixed.isoformat()), "Body weight")["figure"] == progress["figure"]
        [latest] = [(term, said) for term, said in progress["rows"]["Weigh-ins"][1].items() if term.startswith("Latest")]
        bw = trends["bodyweight"]
        return (bw["now"], bw["now_on"], len(bw["series"])), progress["figure"], latest
    weighed(40, 82)
    assert weighed(30, 81.25) == ((81.25, "2026-10-11", 0), "81.25 kg", ("Latest, before these days", "81.25 kg"))
    # in the 28 days, not the 7
    assert weighed(10, 80) == ((80, "2026-10-31", 1), "80 kg", ("Latest, Sat 31 Oct", "80 kg"))
    # the 7 days, today included
    assert weighed(6, 79) == ((79, "2026-11-04", 2), "79 kg", ("Latest, Wed 4 Nov", "79 kg"))
    # one logged later for an earlier day is not the latest
    assert weighed(8, 80.5) == ((79, "2026-11-04", 3), "79 kg", ("Latest, Wed 4 Nov", "79 kg"))


def test_progress_reads_this_week_and_the_four_week_training_figures_apart(client):
    """On the fixed day this week's figures and the 4-week ones print the same ("3" and "3", "85 min" twice),
    so a swap would pass there. Here two sessions 9 and 10 days ago and 40 min of cardio 10 days ago: no figure this
    week, 2 sessions and 40 min a week over 4 weeks: the average is over the weeks that can be spoken for, and both
    days are in the one week that has any training."""
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    ten_ago = (today - timedelta(days=10)).isoformat()
    for n in (9, 10):
        assert "error" not in services.log_lifts(uid, {"date": (today - timedelta(days=n)).isoformat(), "sets": [
            {"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude")
    assert "error" not in services.log_cardio(uid, {"exercise": "Outdoor Walk", "minutes": 40, "date": ten_ago},
                                              "claude")
    page = client.get("/progress").text
    left_out = services.trends.training_weeks(uid, today)["note"]
    assert "leave out 3 weeks of the last 4" in left_out
    assert panel_read(page, "Last 28 days")["rows"] == {
        "Lift sessions a week": ("2", {"Last 7 days": "Not known"}, [f"Average of the last 4 weeks. {left_out}"]),
        "Cardio, last 7 days": ("Not known", {}, [f"The last 7 days are not known, {WHY_UNSAID}."])}
    assert panel_read(page, "Cardio, last 28 days")["beside"] == "40 min a week"
    # The week ending 7 days ago holds the 10th day back: the second of four, newest first. No other week is a 0.
    ends = [formatting.day(today - timedelta(days=n), today) for n in (0, 7, 14, 21)]
    assert weeks_said(page) == [f"{on} 2 lift sessions, 40 min cardio" if n == 1 else f"{on} Lifts not known, cardio not known"
                                for n, on in enumerate(ends)]


# ---------------------------------------------------------------- stage 6, step 4: the Last 28 days card and the pair

BLOCK_WORDS = {"lift": "lift session", "cardio": "cardio only", "none": "no training logged"}


def daygrid_of(page: str) -> dict | None:
    """The Last 28 days card, read as a person reads it, or None."""
    from .test_pages_text import parse  # noqa: PLC0415 - test_pages_text imports this file

    found = parse(page).find_all("section", "daygrid")
    if not found:
        return None
    [card] = found
    head = card.elements()[0]
    [weeks] = card.find_all("div", "week-head")
    [days] = card.find_all("ol", "days")
    [legend] = card.find_all("ul", "legend")
    return {"node": card, "kids": [shape(e) for e in card.elements()],
            "head": [(e.tag, e.classes, e.attrs.get("id"), e.text()) for e in head.elements()],
            "weeks": weeks, "letters": [s.text() for s in weeks.elements()],
            "items": [(li.tag, [shape(a) for a in li.elements()]) for li in days.elements()],
            "pills": [{"classes": a.classes, "href": a.attrs.get("href"), "words": a.text(),
                       "inside": [shape(k) for k in a.elements()]} for li in days.elements() for a in li.elements()],
            "legend": legend, "keys": [(li.elements()[0].classes, li.elements()[0].attrs.get("aria-hidden"), li.text())
                                       for li in legend.elements()]}


def block_kind(day: dict) -> str:
    """The state get_days' day calls for: a lift session, else cardio, else no training logged."""
    return "lift" if day["lift_sessions"] else ("cardio" if day["cardio_entries"] else "none")


def week_of(page: str) -> list[tuple[str, str, str]]:
    """The last 7 days in the head of Today, oldest first: each day's address, its block and its words."""
    [week] = board().main(page).find_all("nav", "week")
    return [(a.attrs["href"], a.find_all("i")[0].attrs["class"], board().text(a.find_all("span", "sr")[0]))
            for a in week.find_all("a")]


def month_of(page: str) -> dict:
    """Progress' Last 28 days, read as a person reads it: its weekday letters, its days as week_of's, and the key."""
    month = board().panel(page, "Last 28 days")
    [grid] = month.find_all("div", "month")
    [letters] = grid.find_all("p")
    [key] = month.find_all("p", "keys")
    return {"node": month, "grid": grid, "letters": [s.text() for s in letters.elements()],
            "hidden": letters.attrs.get("aria-hidden"),
            "days": [(a.attrs["href"], *a.classes, board().text(a)) for a in grid.find_all("a")],
            "key": [(one.find_all("i")[0].attrs["class"], board().text(one)) for one in key.elements()]}


def test_the_last_28_days_on_the_fixed_day(client, fixed_day):
    """On the fixed day, against get_days: Progress' 28 days with their count, the weekday row, each day a link to its page
    with its state in its block and in its hidden words, today marked, and the key. Today's head has the last 7 of them."""
    days = services.get_days(only_user().id)
    month = month_of(client.get("/progress").text)
    assert days["lift_sessions_28d"] == 12  # the read table's fixed-day count
    assert board().text(month["node"].find_all("div", "hrow")[0]) == "Last 28 days 12 lift sessions"
    # The weekday row: seven letters from weekday_letter, from the first day shown, hidden from reading.
    assert month["hidden"] == "true"
    assert month["letters"] == [formatting.weekday_letter(d["date"]) for d in days["days"][:7]] == list("WTFSSMT")
    assert days["days"][0]["date"] == "2026-10-14" and days["days"][-1]["date"] == "2026-11-10"
    # The blocks on the fixed day: lifts Monday, Wednesday and Friday, cardio Tuesday, Thursday and Saturday, none on
    # Sunday, each as get_days calls it. The words name the day, with ", today" after the last one's date.
    by_weekday = {0: "lift", 1: "cardio", 2: "lift", 3: "cardio", 4: "lift", 5: "cardio", 6: "none"}
    want = []
    for d in days["days"]:
        state = by_weekday[date.fromisoformat(d["date"]).weekday()]
        assert state == block_kind(d), d["date"]
        today = ", today" if d["date"] == "2026-11-10" else ""
        want.append((f"/day/{d['date']}", state, f"{formatting.day(d['date'], '2026-11-10')}{today}: {BLOCK_WORDS[state]}."))
    assert len(want) == 28 and month["days"] == want
    assert [words for _, _, words in want[-3:]] == ["Sun 8 Nov: no training logged.", "Mon 9 Nov: lift session.",
                                                    "Tue 10 Nov, today: cardio only."]
    assert week_of(fixed_day) == want[-7:]
    links = {"Progress": month["grid"], "Today": board().main(fixed_day).find_all("nav", "week")[0]}
    for where, node in links.items():  # each link is a list's item, and today is marked for a reader too
        assert all(a.parent.is_("li") for a in node.find_all("a")), where
        marked = [a.attrs["href"] for a in node.find_all("a") if a.attrs.get("aria-current") == "date"]
        assert marked == ["/day/2026-11-10"], where
    assert month["key"] == [("lift", "Lifting"), ("cardio", "Any other training")]
    assert "A whole block is a day with lifts, half a block is any other training." in fixed_day
    assert run_together(month["node"]) == [] and says_claude(month["node"]) == []


def test_a_new_account_shows_no_empty_28_days_and_no_0(client):
    """What was never logged is not drawn (signed-in-look.md, decision 3): a new account's Today has no 28 days and no
    count of sessions. It says how to start, and the page's text rules pass as they are."""
    from .test_pages_text import page_findings  # noqa: PLC0415

    sign_in(client)
    today = today_of(only_user())
    page = day_of(client, today.isoformat())
    assert "Your record starts here" in page
    assert "no training logged" not in page and "lift session" not in page
    assert page_findings(f"/day/{today.isoformat()}", page, [], only_user().id) == []


def test_the_28_days_count_lift_sessions_not_days_and_say_one_in_the_singular(client):
    """One session: "1 lift session". A second on the same day: "2 lift sessions", though one day was trained,
    so the count reads lift_sessions_28d, never lift_days_28d."""
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    on = (today - timedelta(days=3)).isoformat()
    assert "error" not in services.log_lifts(uid, {"date": on, "sets": [
        {"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude")
    assert panel_read(client.get("/progress").text, "Last 28 days")["beside"] == "1 lift session"
    assert "error" not in services.log_lifts(uid, {"date": on, "new_session": True, "sets": [
        {"exercise": "Bench Press", "weight_kg": 40, "reps": 5}]}, "claude")
    days = services.get_days(uid)
    assert (days["lift_sessions_28d"], days["lift_days_28d"]) == (2, 1)
    page = client.get("/progress").text
    assert panel_read(page, "Last 28 days")["beside"] == "2 lift sessions"
    assert [href for href, block, _, _ in month_days(page) if block == "lift"] == [f"/day/{on}"]


def test_a_day_with_a_lift_and_cardio_is_a_lift_day_and_cardio_alone_is_cardio_only(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    ago = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
    for on in (ago(0), ago(5)):
        assert "error" not in services.log_lifts(uid, {"date": on, "sets": [
            {"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude")
    for on in (ago(0), ago(2)):
        assert "error" not in services.log_cardio(uid, {"exercise": "Outdoor Walk", "minutes": 30, "date": on},
                                                  "claude")
    days = month_days(client.get("/progress").text)
    trained = {0: ("lift", "lift session"), 2: ("cardio", "cardio only"), 5: ("lift", "lift session")}
    named = lambda n: formatting.day(today - timedelta(days=n), today) + (", today" if n == 0 else "")  # noqa: E731
    assert days == [(f"/day/{ago(n)}", block, f"{named(n)}: {words}.", n == 0) for n in range(27, -1, -1)
                    for block, words in [trained.get(n, ("none", "no training logged"))]]
    # Today's own 7 days say the same.
    assert week_days(day_of(client, today.isoformat())) == [(href, words, now) for href, _, words, now in days[-7:]]


WEEKDAY_PINS = [FIXED_NOW + timedelta(days=n) for n in range(7)] + [datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)]


@pytest.mark.parametrize("now", WEEKDAY_PINS, ids=lambda t: t.date().isoformat())
def test_the_weekday_row_starts_at_the_weekday_of_the_first_day_shown(client, monkeypatch, now):
    """Seven days in a row, so the row starts on each weekday once, and 2 January, when the first days shown
    are in the year before and their words carry it. Each letter is page text the sweeps read, so the page's
    text rules run on each. An account with no zone and one workout, yesterday's: today is the UTC date."""
    from .test_pages_text import page_findings  # noqa: PLC0415

    sign_in(client)
    monkeypatch.setattr(db, "utcnow", lambda: now)
    today = now.date()
    yesterday = (today - timedelta(days=1)).isoformat()
    assert "error" not in services.log_lifts(only_user().id, {"date": yesterday, "sets": [
        {"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude")
    pages = {"/progress": client.get("/progress").text, f"/day/{today.isoformat()}": day_of(client, today.isoformat())}
    month, week = month_of(pages["/progress"]), week_of(pages[f"/day/{today.isoformat()}"])
    first = today - timedelta(days=27)
    assert month["letters"] == [formatting.weekday_letter(first + timedelta(days=n)) for n in range(7)]
    assert month["letters"][0] == formatting.weekday(first)[0]
    assert month["days"][0] == (f"/day/{first.isoformat()}", "none", f"{formatting.day(first, today)}: no training logged.")
    assert month["days"][-2:] == [
        (f"/day/{yesterday}", "lift", f"{formatting.day(yesterday, today)}: lift session."),
        (f"/day/{today.isoformat()}", "none", f"{formatting.day(today, today)}, today: no training logged.")]
    assert week == month["days"][-7:]
    if first.year != today.year:  # across a year end: the year shows on the days before it, never on today
        assert month["days"][0][2] == "Sun 6 Dec 2026: no training logged."
        assert month["days"][-1][2] == "Sat 2 Jan, today: no training logged."
    assert run_together(month["node"]) == []
    for path, page in pages.items():
        assert page_findings(path, page, [], only_user().id) == [], path


def test_the_weight_and_food_drawings_on_the_fixed_day(fixed_day, client):
    """Progress' two drawings beside their figures: the weight, a point a day, each day's own weigh-in, and the 7 days of
    food, a bar a day of get_days' own, each a link to its day, today drawn as still going."""
    uid, page = only_user().id, client.get("/progress").text
    trends, days = services.get_trends(uid), services.get_days(uid)
    assert panel_read(page, "Body weight")["figure"] == panel_read(fixed_day, "Body weight")["figure"] == "78.6 kg" == \
        plain(trends["bodyweight"]["now"], "weigh_in")
    assert panel_read(page, "Body weight")["beside"] == "Down 1.3 kg since Wed 14 Oct"
    series = [f"{formatting.day(p['date'], '2026-11-10')}: {plain(p['kg'], 'weigh_in')}" for p in trends["bodyweight"]["series"]]
    assert [f"{on}: {kg}".replace(NB, " ") for _, _, on, kg in weight_drawn(page)["reads"]] == series == expected_dots(uid)
    assert len(series) == 28
    food = panel_read(page, "Eaten a day")
    assert (food["beside"], food["figure"]) == ("Average, last 7 days", "2,228 kcal")
    assert plain(trends["calories"]["avg_7d"], "kcal") == "2,228 kcal"
    assert food_bars(page) == [(f"/day/{d['date']}", f"{formatting.day(d['date'], '2026-11-10')}: {plain(d['kcal'], 'kcal')}",
                                d["date"] == "2026-11-10") for d in days["days"][-7:]]
    assert food_bars(page)[-1] == ("/day/2026-11-10", "Tue 10 Nov: 2,146 kcal", True)
    assert food_goal(page) == ([], [])  # the four weeks set no calorie target
    assert f">78.6{NB}kg<" in page.replace("&nbsp;", NB) and f">2,228{NB}kcal<" in page.replace("&nbsp;", NB)


def log_state(state: str, uid: int, today) -> None:
    ago = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
    if state == "one weigh-in":
        services.log_bodyweight(uid, {"kg": "80"}, "claude")
    if state == "weigh-ins none in 28 days":
        for n in (40, 45):
            services.log_bodyweight(uid, {"kg": "80", "date": ago(n)}, "claude")
    if state == "food in 28 days none in 7":
        assert "error" not in services.log_food(uid, {"date": ago(10), "entries": [{"description": "Dal", "kcal": 400}]},
                                                "claude")
    if state == "two weigh-ins and food":
        services.log_bodyweight(uid, {"kg": "80.4", "date": ago(3)}, "claude")
        services.log_bodyweight(uid, {"kg": "80"}, "claude")
        services.log_food(uid, {"date": ago(1), "entries": [{"description": "Dal", "kcal": 400}]}, "claude")
    if state == "food today alone":
        services.log_food(uid, {"entries": [{"description": "Dal", "kcal": 400}]}, "claude")


NO_WEIGHT = "No weigh-ins in the last 28 days."
ONE_WEIGHT = "One weigh-in in the last 28 days. The chart starts from the second one."
NO_FOOD = "No food logged in the last 7 days."
TODAY_ALONE = "Only today has food so far."


@pytest.mark.parametrize("state, weight, food", [
    ("new", None, None),
    ("one weigh-in", ONE_WEIGHT, None),
    ("weigh-ins none in 28 days", NO_WEIGHT, None),
    ("food in 28 days none in 7", None, NO_FOOD),
    ("food today alone", None, TODAY_ALONE),
    ("two weigh-ins and food", "", ""),
])
def test_each_drawing_with_nothing_to_draw_says_why(client, state, weight, food):
    """The words where a drawing or an average is missing: keyed on the weigh-ins in the 28 days, none or one, and on food in
    the 7 days. What was never logged has no panel and no such words (None). With enough of it, no words ("")."""
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    log_state(state, uid, today)
    page = client.get("/progress").text
    for name, said in (("Body weight", weight), ("Eaten a day", food)):
        held = panel_read(page, name)
        assert (held is None) == (said is None), (state, name)
        if held:
            assert held["lines"] == ([said] if said else []), (state, name)
    assert not any(words in page for words, said in ((NO_WEIGHT, weight), (ONE_WEIGHT, weight), (NO_FOOD, food)) if said != words)
    if weight is not None:
        assert (weight_drawn(page) is None) == bool(weight)
        assert panel_read(page, "Body weight")["figure"].endswith(" kg")  # the trend stands all the same
    if food is not None:
        assert panel_read(page, "Eaten a day")["figure"] == ("No average" if food else "400 kcal")
    if state == "new":
        assert "The first line starts it" in page and "Start on Today" in page


def test_a_calorie_target_draws_its_line_in_the_eaten_chart(client):
    sign_in(client)
    uid, today = only_user().id, today_of(only_user())
    services.log_food(uid, {"date": (today - timedelta(days=1)).isoformat(),
                            "entries": [{"description": "Thali", "kcal": 1000}]}, "claude")
    assert food_goal(client.get("/progress").text) == ([], [])
    assert "error" not in services.update_settings(uid, {"calorie_target_kcal": 2000}, "web")
    page = client.get("/progress").text
    assert food_goal(page) == (["Goal 2,000"], ["The dashed line is your goal, 2,000 kcal a day."])
    # Its line stands at the target's own height, twice yesterday's bar.
    s = reader()
    [days] = s.panel(page, "Eaten a day").find_all("div", "days7")
    [line] = days.find_all("line", "goal")
    [bar] = [r for a in days.find_all("a") for r in a.find_all("rect") if float(r.attrs["height"]) > 0]
    foot = float(bar.attrs["y"]) + float(bar.attrs["height"])
    assert line.attrs["y1"] == line.attrs["y2"] and abs((foot - float(line.attrs["y1"])) / float(bar.attrs["height"]) - 2) < 0.01
    assert panel_read(page, "Eaten a day")["figure"] == "1,000 kcal"


def test_food_at_0_kcal_still_draws_the_eaten_panel_with_its_figure(client):
    """Food at 0 kcal is food: the bars and the 7-day average agree, so the panel never says there is no food."""
    sign_in(client)
    yesterday = (today_of(only_user()) - timedelta(days=1)).isoformat()
    services.log_food(only_user().id, {"date": yesterday, "entries": [{"description": "Black coffee", "kcal": 0}]}, "claude")
    page = client.get("/progress").text
    food = panel_read(page, "Eaten a day")
    assert (food["figure"], food["beside"], food["lines"]) == ("0 kcal", "Average, last 7 days", [])
    assert [words.split(": ")[1] for _, words, _ in food_bars(page)] == ["Nothing logged"] * 5 + ["0 kcal", "Nothing logged"]


def test_food_dated_after_today_counts_as_todays_in_the_eaten_panel(client):
    """Food left on a day after today by a change of time zone counts as today's in both reads: today is not over, so
    alone it is no average, and the panel says that only today has food."""
    sign_in(client)
    user = only_user()
    services.update_settings(user.id, {"time_zone": "Pacific/Kiritimati"}, "web")  # UTC+14
    services.log_food(user.id, {"entries": [{"description": "Dal", "kcal": 400}]}, "claude")
    services.update_settings(user.id, {"time_zone": "Pacific/Pago_Pago"}, "web")  # UTC-11: the food is ahead
    assert services.get_trends(user.id)["calories"] is None
    page = client.get("/progress").text
    food = panel_read(page, "Eaten a day")
    assert (food["figure"], food["beside"], food["lines"]) == ("No average", "Last 7 days", [TODAY_ALONE])
    assert list(food["rows"]) == ["To hold your weight"]  # no 4 week average either
    today = today_of(only_user())
    assert food_bars(page)[-1] == (f"/day/{today.isoformat()}", f"{formatting.day(today, today)}: 400 kcal", True)
    assert [words.split(": ")[1] for _, words, _ in food_bars(page)[:-1]] == ["Nothing logged"] * 6


def test_a_past_day_and_a_day_after_today_have_no_days_and_no_drawing_of_now(client, stocked):
    user, s = only_user(), reader()
    pages = [day_of(client, stocked["yesterday"]), day_of(client, (stocked["today"] - timedelta(days=40)).isoformat())]
    services.update_settings(user.id, {"time_zone": "Pacific/Kiritimati"}, "web")
    assert "error" not in services.log_bodyweight(user.id, {"kg": "78"}, "claude")
    later = today_of(only_user()).isoformat()
    services.update_settings(user.id, {"time_zone": "Pacific/Pago_Pago"}, "web")
    pages.append(day_of(client, later))
    assert [len(s.panels(page)) > 1 for page in pages] == [True] * 3
    for page in pages:
        assert week_days(page) is None
        assert not {"Body weight", "Eaten a day", "Last 28 days"} & set(s.panels(page))
        assert not s.main(page).find_all("div", "trail") and not s.main(page).find_all("div", "days7")
    today = day_of(client, today_of(only_user()).isoformat())
    assert len(week_days(today)) == 7 and weight_drawn(today) is not None


@pytest.mark.parametrize("state", ["new", "four weeks", "error", "add", "yesterday"])
def test_every_panel_of_a_day_is_a_section_named_by_its_own_h2(client, monkeypatch, state):
    """A panel is a section whose aria-labelledby names its own h2, or whose name is said and not drawn. No panel stands
    in another, every h2 is a section's name, and no id repeats on the page."""
    from .test_pages_text import parse  # noqa: PLC0415

    sign_in(client)
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)
    if state != "new":
        assert "error" not in four_weeks(only_user().id)
    on = "2026-11-09" if state == "yesterday" else "2026-11-10"
    if state == "error":
        r = post(client, f"/day/{on}/weigh-in", kg="abc")
        assert r.status_code == 400
        page = r.text
    else:
        page = day_of(client, on + ("?add=food" if state == "add" else ""))
    tree = parse(page)
    main = board().main(tree.find_all("main")[0])
    for panel in main.find_all(cls="panel"):
        heads = panel.find_all("h2")
        assert panel.tag == "section" and not panel.inside(cls="panel")
        assert [panel.attrs.get("aria-labelledby")] == ([h.attrs["id"] for h in heads] or [None])
        assert bool(heads) != bool(panel.attrs.get("aria-label"))
    assert [h.attrs["id"] for h in main.find_all("h2")] == [
        s.attrs["aria-labelledby"] for s in main.find_all("section") if "aria-labelledby" in s.attrs]
    assert board().panels(page) == {
        "new": ["More"], "yesterday": ["Eaten", "Lifts", "Also logged", "More"]}.get(
        state, ["Eaten today so far", "Cardio", "Body weight", "Also logged", "Goals and more"])
    ids = [n.attrs["id"] for n in tree.iter() if n.attrs.get("id")]
    assert len(ids) == len(set(ids)), sorted({i for i in ids if ids.count(i) > 1})


def test_a_day_logged_at_0_kcal_is_food_and_its_bar_is_not_taken_for_an_empty_day(client):
    """A logged day can total 0 kcal (section L): Progress reads "0 kcal" over 7 days and over 28, the day keeps a hair of a
    bar where a day with nothing logged has none, and no bare 0 is written over it."""
    sign_in(client)
    today = today_of(only_user())
    assert "error" not in services.log_food(only_user().id, {
        "date": (today - timedelta(days=1)).isoformat(), "entries": [{"description": "Black coffee", "kcal": 0}]}, "claude")
    page = client.get("/progress").text
    food = panel_read(page, "Eaten a day")
    assert (food["figure"], food["beside"]) == ("0 kcal", "Average, last 7 days")
    figure, facts, _ = food["rows"]["Last 4 weeks"]
    assert (figure, facts["Logged"], facts["Of the last 7"]) == ("0 kcal", "1 day", "1 day")
    [days] = reader().panel(page, "Eaten a day").find_all("div", "days7")
    drawn = [float(a.find_all("rect")[0].attrs["height"]) for a in days.find_all("a")]
    assert [tall > 0 for tall in drawn] == [False] * 5 + [True, False] and drawn[5] <= 2
    assert not [t for t in days.iter() if t.tag not in ("title", "desc") and reader().text(t) in ("0", "0 kcal")]


# ---------------------------------------------------------------- stage 6, step 4: the edit pages' fix round

@pytest.mark.parametrize("kind", ["lift_session", "cardio_entry"])
def test_a_note_posted_with_crlf_or_a_lone_cr_is_stored_with_lf(client, every_kind, kind):
    entry_id = every_kind[kind]
    drawn = {f["name"]: f["value"] or "" for f in controls_of(edit_of(client, kind, entry_id))}
    r = post_as_drawn(client, f"/entries/{kind}/{entry_id}/edit", **{**drawn, "notes": "first\r\nsecond\rthird"})
    assert location(r) == SITE + f"/day/{every_kind['today']}?saved={kind}:{entry_id}:2"
    row = next(x for x in rows(EDIT_MODELS[kind], only_user().id) if x.id == entry_id)
    assert row.notes == "first\nsecond\nthird"
    assert next(f["value"] for f in controls_of(edit_of(client, kind, entry_id)) if f["name"] == "notes") \
        == "first\nsecond\nthird"


def test_a_refused_note_comes_back_with_its_line_breaks(client, every_kind):
    entry_id = every_kind["lift_session"]
    typed = "  " + "x" * 2000 + "\r\nmore  "
    r = post_as_drawn(client, f"/entries/lift_session/{entry_id}/edit", notes=typed, date=every_kind["today"])
    assert r.status_code == 400
    shown = next(f["value"] for f in controls_of(r.text) if f["name"] == "notes")
    assert shown == "  " + "x" * 2000 + "\nmore  "  # the same line break, read as one newline, and nothing stripped
    assert next(x for x in rows(LiftSession, only_user().id) if x.id == entry_id).notes == "felt strong"


def test_no_add_form_on_today_takes_a_note(client):
    """Today's fold-outs draw no notes field, and the cardio post takes none: a note sent there by hand is not
    stored, so no line break from Today can be stored as CRLF."""
    sign_in(client)
    on = today_of(only_user()).isoformat()
    page = day_of(client, on)
    assert 'name="notes"' not in page and "<textarea" not in page
    r = post(client, f"/day/{on}/cardio", exercise="Outdoor Walk", minutes="30", notes="a\r\nb")
    assert location(r) == SITE + f"/day/{on}?saved=cardio_entry#top"
    [row] = rows(CardioEntry, only_user().id)
    assert row.notes in (None, "")


def test_the_back_link_names_a_day_last_year_and_a_day_after_today_by_its_date(client):
    """The edge account holds a steps measurement on a day after today and one 366 days back. The back link and
    Cancel on each read formatting.day(on, today): the year on the old one, never Today on the later one."""
    from .test_pages_text import ACCOUNTS  # noqa: PLC0415 - test_pages_text imports this file

    sign_in(client)
    user = only_user()
    ACCOUNTS["edge"](user.id)
    today = today_of(user)
    days = {m.date: m.id for m in rows(Measurement, user.id) if m.deleted_at is None}
    later = [d for d in days if d > today]
    old = [d for d in days if d.year != today.year]
    assert later and old, sorted(days)
    for on in (later[0], old[0]):
        page = edit_of(client, "measurement", days[on])
        words = formatting.day(on, today)
        assert f'<a class="back" href="/day/{on.isoformat()}">{words}</a>' in page
        assert f'<a class="action" href="/day/{on.isoformat()}">Cancel</a>' in page
        assert words != "Today"
    assert str(old[0].year) in formatting.day(old[0], today)


@pytest.mark.parametrize("kind, line", [("waist", "Waist (cm)"), ("steps", "Steps"), ("sleep_hours", "Sleep (h)"),
                                        ("resting_hr", "Resting heart rate (bpm)"), ("water_ml", "Water (ml)")])
def test_the_measurement_line_reads_kind_with_unit_and_describes_the_value(client, kind, line):
    sign_in(client)
    made = services.log_measurement(only_user().id, {"kind": kind, "value": str(rules.MEASUREMENTS[kind][1])}, "claude")
    assert "error" not in made, made
    page = edit_of(client, "measurement", made["id"])
    form = edit_form(page)
    named = form.elements()[1]
    assert named.tag == "p" and named.attrs == {"id": "edit-value-name"} and named.text() == line == \
        web.kind_with_unit(kind)
    assert "Steps (steps)" not in page
    [value] = [n for n in form.iter() if n.attrs.get("name") == "value"]
    assert value.attrs["aria-describedby"] == "edit-value-name"
    # Sent back with its error: the error first, then the line, as field orders an error and a hint.
    r = post_as_drawn(client, f"/entries/measurement/{made['id']}/edit", value="abc", date=today_of(only_user()).isoformat())
    assert r.status_code == 400
    [value] = [n for n in edit_form(r.text).iter() if n.attrs.get("name") == "value"]
    assert value.attrs["aria-describedby"] == "edit-value-error edit-value-name"
    assert value.attrs["aria-invalid"] == "true"


@pytest.mark.parametrize("kind", sorted(rules.MEASUREMENTS))
def test_a_whole_number_measurement_takes_a_numeric_keyboard(client, kind):
    """rules.MEASUREMENTS says which kinds take a whole number only: steps, resting heart rate, water."""
    sign_in(client)
    made = services.log_measurement(only_user().id, {"kind": kind, "value": str(rules.MEASUREMENTS[kind][1])}, "claude")
    [value] = [f for f in controls_of(edit_of(client, "measurement", made["id"])) if f["name"] == "value"]
    whole = rules.MEASUREMENTS[kind][3]
    assert whole is (kind in ("steps", "resting_hr", "water_ml"))
    assert value["inputmode"] == ("numeric" if whole else "decimal")


def test_the_field_names_more_ids_after_its_error_and_its_hint():
    both = parts_field("v", "value", "Value", "Bad.", "x", hint="A hint.", describedby="v-name")
    assert 'aria-describedby="v-error v-hint v-name"' in both
    assert 'aria-describedby="v-name"' in parts_field("v", "value", "Value", None, "x", describedby="v-name")
    assert 'aria-describedby="v-error v-name"' in parts_field("v", "value", "Value", "Bad.", "x", describedby="v-name")
    assert 'aria-describedby="v-hint v-name"' in parts_field("v", "value", "Value", None, "x", hint="A hint.",
                                                             describedby="v-name")  # a hint and no error
    assert "aria-describedby" not in parts_field("v", "value", "Value", None, "x")


# ---------------------------------------------------------------- the glance's two reads across midnight (B7 fix)

BEFORE_MIDNIGHT = datetime(2026, 11, 10, 23, 59, 59, tzinfo=timezone.utc)  # a person with no zone: UTC's date
AFTER_MIDNIGHT = datetime(2026, 11, 11, 0, 0, 1, tzinfo=timezone.utc)


def reads_across_midnight(monkeypatch, trends_at, days_at) -> dict:
    """get_trends and get_days, each read with the clock at the time trends_at() and days_at() name, and a count
    of each one's calls. calls["restart"]() puts the clock back before midnight, where the page's own date is
    read, and zeroes the counts."""
    clock = {"now": BEFORE_MIDNIGHT}
    calls = {"trends": 0, "days": 0}
    real_trends, real_days = services.get_trends, services.get_days

    def trends(uid):
        calls["trends"] += 1
        clock["now"] = trends_at(calls["trends"])
        return real_trends(uid)

    def days(uid):
        calls["days"] += 1
        clock["now"] = days_at(calls["days"])
        return real_days(uid)

    monkeypatch.setattr(db, "utcnow", lambda: clock["now"])
    monkeypatch.setattr(services, "get_trends", trends)
    monkeypatch.setattr(services, "get_days", days)

    def restart():
        clock["now"] = BEFORE_MIDNIGHT
        calls.update(trends=0, days=0)
    return calls, restart


def test_two_reads_on_two_dates_are_read_again_and_the_glance_shows_one_date(client, monkeypatch):
    """get_trends reads at 23:59:59, get_days at 00:00:01: two dates. Both are read once more, after midnight,
    and the glance draws the one date they agree on, on Today and on Progress."""
    sign_in(client)
    uid = only_user().id
    monkeypatch.setattr(db, "utcnow", lambda: BEFORE_MIDNIGHT)
    assert "error" not in services.log_lifts(uid, {"date": "2026-11-02", "sets": [
        {"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude")
    calls, restart = reads_across_midnight(monkeypatch, lambda n: BEFORE_MIDNIGHT if n == 1 else AFTER_MIDNIGHT,
                                           lambda n: AFTER_MIDNIGHT)
    glance = asyncio.run(web.glance_of(uid))
    assert calls == {"trends": 2, "days": 2}
    assert glance["trends"]["today"] == glance["days"]["today"] == "2026-11-11"
    restart()
    r = client.get("/day/2026-11-10")  # the page's own date is read before midnight
    assert r.status_code == 200 and calls == {"trends": 2, "days": 2}
    week = week_days(r.text)
    assert (week[0][0], len(week)) == ("/day/2026-11-05", 7)
    assert week[-1][0] == "/day/2026-11-11" and week[-1][2] and week[-1][1].startswith("Wed 11 Nov")
    restart()
    r = client.get("/progress")
    assert r.status_code == 200 and calls == {"trends": 2, "days": 2}
    days = month_days(r.text)
    assert days[-1] == ("/day/2026-11-11", "none", "Wed 11 Nov, today: no training logged.", True)
    assert (days[0][0], len(days)) == ("/day/2026-10-15", 28)


def test_two_reads_that_still_differ_draw_no_week_or_trend_and_the_page_still_answers(client, monkeypatch):
    sign_in(client)
    calls, restart = reads_across_midnight(monkeypatch, lambda n: BEFORE_MIDNIGHT, lambda n: AFTER_MIDNIGHT)
    assert "error" not in services.log_bodyweight(only_user().id, {"kg": "80"}, "claude")
    restart()
    assert asyncio.run(web.glance_of(only_user().id)) is None and calls == {"trends": 2, "days": 2}
    restart()
    r = client.get("/day/2026-11-10")
    assert r.status_code == 200 and 'aria-label="The last 7 days"' not in r.text
    assert board().panels(r.text) == ["Eaten today", "Also logged", "More"]
    assert board().rows(r.text)["Weigh-in today"] == "80 kg"
    assert calls == {"trends": 2, "days": 2}


def test_two_reads_on_one_date_are_read_once(client, monkeypatch):
    sign_in(client)
    calls, _ = reads_across_midnight(monkeypatch, lambda n: AFTER_MIDNIGHT, lambda n: AFTER_MIDNIGHT)
    assert asyncio.run(web.glance_of(only_user().id)) is not None and calls == {"trends": 1, "days": 1}


# ---------------------------------------------------------------- stage 6, step 4: Progress' tiles, sheets and Body weight (B8)

@pytest.fixture
def pinned(monkeypatch):
    """The clock at the contract's fixed day: every test below reads dates, so none reads the real clock."""
    monkeypatch.setattr(db, "utcnow", lambda: FIXED_NOW)


@pytest.fixture
def progress_fixed(client, pinned):
    """Progress on the contract's fixed day: the four weeks, the clock pinned to Tuesday 10 November 2026."""
    sign_in(client)
    assert "error" not in four_weeks(only_user().id)
    return client.get("/progress").text


def test_progress_leads_each_panel_with_its_figure_on_the_fixed_day(progress_fixed):
    """Weight, food and training, then what holds the weight: 2,516 shown "2,520 kcal" through the maintenance filter, its
    name saying it is estimated, so the figure is marked before its row is opened."""
    weight, food, training, cardio = (panel_read(progress_fixed, name) for name in (
        "Body weight", "Eaten a day", "Last 28 days", "Cardio, last 28 days"))
    assert (weight["figure"], weight["beside"]) == ("78.6 kg", "Down 1.3 kg since Wed 14 Oct")
    assert (food["figure"], food["beside"]) == ("2,228 kcal", "Average, last 7 days")
    assert (training["beside"], cardio["beside"]) == ("12 lift sessions", "85 min a week")
    assert {row: held[0] for row, held in food["rows"].items()} == {
        "Last 4 weeks": "2,198 kcal", "To hold your weight, estimated": "2,520 kcal"}
    assert services.get_trends(only_user().id)["maintenance"]["kcal"] == 2516
    assert "To hold your weight" not in weight["rows"]  # it stands in one place


def test_each_link_to_a_part_of_a_page_finds_it(progress_fixed, client):
    """The time frames lead to #body-weight, which stands once on Progress, and each link of Today and Progress that names a
    part of a page leads to one that is there."""
    s = reader()
    ids = lambda page: [n.attrs["id"] for n in s.main(page).iter() if n.attrs.get("id")]  # noqa: E731
    today = day_of(client, "2026-11-10")
    led = [a.attrs["href"] for page in (progress_fixed, today) for a in s.main(page).find_all("a") if "#" in a.attrs["href"]]
    frames = ("", "?weight=1w", "?weight=3m", "?weight=1y", "?weight=all")
    assert set(led) == {f"/progress{frame}#body-weight" for frame in frames} | {"/goals#targets"}
    for href in set(led):
        address, part = href.split("#")
        assert ids(client.get(address).text).count(part) == 1, href
    for page in (progress_fixed, today):
        assert len(ids(page)) == len(set(ids(page)))


def test_progress_leads_to_itself_only_by_its_time_frames(progress_fixed):
    """Everything Progress says is on the page: a link in it goes to a day, to a lift's own page, or to another time frame."""
    s = reader()
    led = [a.attrs["href"] for a in s.main(progress_fixed).find_all("a")]
    rest = [href for href in led if not re.fullmatch(r"/day/2026-1[01]-\d\d|/progress/[a-z-]+", href)]
    # The script shows Open the day beside a day picked along the bars; with no script it is hidden.
    assert rest == ["/progress?weight=1w#body-weight", "/progress#body-weight", "/progress?weight=3m#body-weight",
                    "/progress?weight=1y#body-weight", "/progress?weight=all#body-weight", "/today"]
    [open_day] = [a for a in s.main(progress_fixed).find_all("a") if a.attrs["href"] == "/today"]
    assert s.text(open_day) == "Open the day" and "hidden" in open_day.attrs
    assert len(led) > 40 and "Open Progress" not in progress_fixed


def test_what_holds_the_weight_on_the_fixed_day(progress_fixed):
    """The figure, named as an estimate, then what it is worked out from, whole. Fixed day: 2,516 shown "2,520", 2,200,
    -0.86, 20 days without today, 21 Oct to 10 Nov."""
    from .test_pages_text import estimate_findings, parse  # noqa: PLC0415 - test_pages_text imports this file

    assert panel_read(progress_fixed, "Eaten a day")["rows"]["To hold your weight, estimated"] == ("2,520 kcal", {}, [
        "About 2,520 kcal a day. An estimate from what you ate and how your weight moved, 21 Oct to 10 Nov. You logged 20 days, "
        "without today, which is not over yet, at 2,200 kcal a day on average. The 7-day average weight moved -0.86 kg. "
        "Your calorie target stays yours to set."])
    # The mark is never inside a figure: T3's own estimate rule, on the whole page.
    assert estimate_findings(parse(progress_fixed)) == []
    assert f"2,520{NB}kcal" in progress_fixed.replace("&nbsp;", NB)


def test_with_no_estimate_the_page_says_what_it_needs_and_shows_no_figure(client, pinned):
    """Without an estimate, what holds the weight is "Not known yet", and opened it says what is missing. Two states: a new
    account, which has no such row, and weigh-ins with no food, where it stands with the weight."""
    sign_in(client)
    for state in ("new", "weighed"):
        if state == "weighed":
            for n in (21, 14, 0):
                services.log_bodyweight(only_user().id, {"kg": "80", "date": (date(2026, 11, 10) - timedelta(days=n))
                                                         .isoformat()}, "claude")
        page = client.get("/progress").text
        assert services.get_trends(only_user().id)["maintenance"] is None, state
        assert "estimated" not in page.casefold() and "kcal" not in page, state
        if state == "new":
            assert reader().panels(page) == [] and "To hold your weight" not in page and "The first line starts it" in page
        else:
            assert reader().panels(page) == ["Body weight"]
            assert panel_read(page, "Body weight")["rows"]["To hold your weight"] == (
                "Not known yet", {}, ["Needs food logged on 14 more of the last 21 days."])


PROGRESS_STATES = ("new", "food yesterday", "food today", "a weigh-in today", "old food and an old weigh-in", "food in 28 not 7",
                   "the fixed day", "targets and a zero rate")


def progress_state(state: str) -> None:
    """Log what the state names for the one signed-in person, on the pinned fixed day."""
    uid, today = only_user().id, date(2026, 11, 10)
    ago = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
    if state == "food yesterday":
        services.log_food(uid, {"date": ago(1), "entries": [{"description": "Dal", "kcal": 400}]}, "claude")
    if state == "food today":
        services.log_food(uid, {"entries": [{"description": "Dal", "kcal": 400}]}, "claude")
    if state == "a weigh-in today":
        services.log_bodyweight(uid, {"kg": "80"}, "claude")
    if state == "old food and an old weigh-in":
        services.log_food(uid, {"date": ago(10), "entries": [{"description": "Dal", "kcal": 400}]}, "claude")
        services.log_bodyweight(uid, {"kg": "80", "date": ago(40)}, "claude")
    if state == "food in 28 not 7":
        services.log_food(uid, {"date": ago(10), "entries": [{"description": "Dal", "kcal": 400}]}, "claude")
    if state == "the fixed day":
        assert "error" not in four_weeks(uid)
    if state == "targets and a zero rate":
        services.update_settings(uid, {"calorie_target_kcal": 2000, "target_sessions_per_week": 0,
                                       "target_cardio_minutes_per_week": 150}, "web")
        for n in (21, 14, 7, 0):
            services.log_bodyweight(uid, {"kg": "80", "date": ago(n)}, "claude")
        services.log_food(uid, {"date": ago(1), "entries": [{"description": "Thali", "kcal": 1000}]}, "claude")


@pytest.mark.parametrize("state", PROGRESS_STATES)
def test_progress_and_today_say_the_same_of_the_weight_and_the_days(client, pinned, state):
    """One source for both pages: in every state, Today's weight and Progress' carry the same figure, the same change since the
    first day drawn, the same weigh-ins and the same words where there is no drawing, and Today's 7 days are the last of
    Progress' 28."""
    sign_in(client)
    progress_state(state)
    today, progress = day_of(client, "2026-11-10"), client.get("/progress").text
    on_today, on_progress = panel_read(today, "Body weight"), panel_read(progress, "Body weight")
    weighed = services.get_trends(only_user().id)["bodyweight"]
    assert (on_today is None) == (on_progress is None) == (weighed is None)
    if weighed:
        assert (on_today["figure"], on_today["lines"]) == (on_progress["figure"], on_progress["lines"])
        moved = {"the fixed day": "Down 1.3 kg since Wed 14 Oct", "targets and a zero rate": "The same as Tue 20 Oct"}
        assert on_today["beside"] == on_progress["beside"] == moved.get(state)  # None with one weigh-in, or none, to draw
        assert on_today["figure"] == ("78.6 kg" if state == "the fixed day" else "80 kg")
        drawn = [weight_drawn(page) for page in (today, progress)]
        assert (drawn[0] is None) == (drawn[1] is None) == (weighed["weigh_ins_28d"] < 2)
        if drawn[0]:
            assert (drawn[0]["dots"], drawn[0]["lined"]) == (drawn[1]["dots"], drawn[1]["lined"])
            assert [point[2:] for point in drawn[0]["reads"]] == [point[2:] for point in drawn[1]["reads"]]
    if "Last 28 days" in reader().panels(progress):
        assert week_days(today) == [(href, words, now) for href, _, words, now in month_days(progress)[-7:]]
    assert ("Last 28 days" in reader().panels(progress)) == (state == "the fixed day")


FEEDS = {"Last 4 weeks": "400 kcal", "To hold your weight": "Not known yet"}


@pytest.mark.parametrize("state, shown", [
    ("new", {}),
    ("food in 28 not 7", {"Eaten a day": ("No average", "Last 7 days", ["No food logged in the last 7 days."], FEEDS)}),
    ("a weigh-in today", {"Body weight": ("80 kg", None, [ONE_WEIGHT],
                                           {"Weigh-ins": "1", "To hold your weight": "Not known yet"})}),
    ("food today", {"Eaten a day": ("No average", "Last 7 days", [TODAY_ALONE],
                                    {"To hold your weight": "Not known yet"})}),
    ("food yesterday", {"Eaten a day": ("400 kcal", "Average, last 7 days", [], FEEDS)}),
])
def test_each_progress_panel_says_its_words_in_each_state(client, pinned, state, shown):
    """Every panel of the page in each state, with its figure, its words and its rows: what was never logged is in none, and
    training is not drawn, since none is logged."""
    sign_in(client)
    progress_state(state)
    page = client.get("/progress").text
    held = {name: panel_read(page, name) for name in reader().panels(page)}
    assert {name: (said["figure"], said["beside"], said["lines"], {row: r[0] for row, r in said["rows"].items()})
            for name, said in held.items()} == shown
    assert ("The first line starts it" in page) == (state == "new")


def bw_node(page: str):
    """The Body weight card read as a tree."""
    from .test_pages_text import parse  # noqa: PLC0415 - test_pages_text imports this file

    [card] = parse(page).find_all("section", "bw-card")
    return card


def test_the_body_weight_panel_on_the_fixed_day(progress_fixed):
    """A section named by its own h2: the latest weigh-in large, how far it moved over the days drawn, each weigh-in a dot on its
    line, the open goal's target across it, the time frames, then the weigh-ins, and in words what the dots are."""
    s = reader()
    panel = s.panel(progress_fixed, "Body weight")
    assert (panel.tag, panel.attrs["aria-labelledby"]) == ("section", "body-weight-title")
    assert [(h.attrs["id"], s.text(h)) for h in panel.find_all("h2")] == [("body-weight-title", "Body weight")]
    held = panel_read(progress_fixed, "Body weight")
    assert (held["figure"], held["beside"], held["lines"]) == ("78.6 kg", "Down 1.3 kg since Wed 14 Oct", [])
    [nav] = panel.find_all("nav")
    assert nav.attrs == {"class": "segments", "aria-label": "Time frame"}
    assert [(a.tag, a.attrs, a.text()) for a in nav.elements()] == [
        ("a", {"href": "/progress?weight=1w#body-weight"}, "1W"),
        ("a", {"href": "/progress#body-weight", "aria-current": "true"}, "1M"),
        ("a", {"href": "/progress?weight=3m#body-weight"}, "3M"),
        ("a", {"href": "/progress?weight=1y#body-weight"}, "1Y"),
        ("a", {"href": "/progress?weight=all#body-weight"}, "All")]
    count, facts, lines = held["rows"]["Weigh-ins"]
    assert (count, facts) == expected_weigh_ins(only_user().id) == ("28", {
        "Latest, Tue 10 Nov": "78.6 kg", "Highest, Fri 16 Oct": "80.1 kg", "Lowest, Tue 10 Nov": "78.6 kg"})
    assert lines == [DOTS]
    drawn = weight_drawn(progress_fixed)
    assert drawn["dots"] == expected_dots(only_user().id) and len(drawn["dots"]) == 28 and drawn["lined"]
    assert drawn["name"].replace(NB, " ") == (
        "Body weight. From 79.9 kg on Wed 14 Oct to 78.6 kg on Tue 10 Nov. Goal 77 kg. 28 weigh-ins from Wed 14 Oct to "
        "Tue 10 Nov. Latest 78.6 kg on Tue 10 Nov.")
    assert [s.text(t) for t in panel.find_all("text", "goal-words")] == ["Goal 77 kg"]
    assert "7-day average" not in s.text(panel) and "7-day average:" not in progress_fixed
    assert glued(panel) == []  # a name never touches its figure


def bw_state(state: str) -> None:
    """Weigh-ins for a Body weight card state, on the pinned fixed day."""
    uid, today = only_user().id, date(2026, 11, 10)

    def weigh(n, kg):
        assert "error" not in services.log_bodyweight(uid, {"kg": kg, "date": (today - timedelta(days=n)).isoformat()},
                                                      "claude")
    if state == "none in 28 days":
        weigh(40, "80")
        weigh(45, "80")
    if state == "one in 28 days":
        weigh(40, "81")
        weigh(3, "80.2")
    if state == "two in 28 days":
        weigh(40, "81")
        weigh(3, "80.6")
        weigh(0, "80.2")


@pytest.mark.parametrize("state, figure, lines, count, facts, said", [
    ("no weigh-ins", None, None, None, None, None),
    ("none in 28 days", "80 kg", [NO_WEIGHT], "0", {"Latest, before these days": "80 kg"}, "Of the last 28 days."),
    ("one in 28 days", "80.2 kg", [ONE_WEIGHT], "1",
     {"Latest, Sat 7 Nov": "80.2 kg", "Highest, Sat 7 Nov": "80.2 kg", "Lowest, Sat 7 Nov": "80.2 kg"}, "Of the last 28 days."),
    ("two in 28 days", "80.2 kg", [], "2",
     {"Latest, Tue 10 Nov": "80.2 kg", "Highest, Sat 7 Nov": "80.6 kg", "Lowest, Tue 10 Nov": "80.2 kg"}, DOTS),
])
def test_the_body_weight_panel_in_each_state(client, pinned, state, figure, lines, count, facts, said):
    """No weigh-in: no panel, and the page points to Today. None in the 28 days: their words in the drawing's place, and the
    last weigh-in, as the figure too. One: its three figures, and the ruled words in the drawing's place. Two or more: the
    drawing, a dot each, and what the dots are. No goal's words without an open body weight goal."""
    sign_in(client)
    bw_state(state)
    page = client.get("/progress").text
    held = panel_read(page, "Body weight")
    weight = services.get_trends(only_user().id)["bodyweight"]
    assert (weight or {}).get("weigh_ins_28d", 0) == {"none in 28 days": 0, "one in 28 days": 1,
                                                      "two in 28 days": 2}.get(state, 0)
    if state == "no weigh-ins":
        assert held is None and '<a class="first" href="/today">Start on Today</a>' in page
        return
    assert (held["figure"], held["lines"]) == (figure, lines)
    assert held["beside"] == ("Down 0.4 kg since Sat 7 Nov" if state == "two in 28 days" else None)
    assert held["rows"]["Weigh-ins"] == (count, facts, [said])
    assert (count, facts) == expected_weigh_ins(only_user().id)
    drawn = weight_drawn(page)
    dots = ["Sat 7 Nov: 80.6 kg", "Tue 10 Nov: 80.2 kg"] if state == "two in 28 days" else None
    assert (drawn and drawn["dots"]) == dots
    whole = (reader().text(reader().panel(page, "Body weight"))) + (drawn["name"] if drawn else "")
    assert "Goal" not in whole and "7-day average" not in whole


def test_the_chart_branch_keys_on_the_chart_and_the_words_on_get_trends_count(client, pinned, monkeypatch):
    """Ruled: the panel draws the chart whenever there is a chart to draw, and its words in the chart's place key
    on get_trends' weigh_ins_28d, never on a count the web makes. With the count stood in for, the words follow
    it. With a chart stood in for, it is drawn."""
    sign_in(client)
    bw_state("one in 28 days")
    real = services.get_trends

    def counted(n):
        def read(uid):
            out = real(uid)
            out["bodyweight"] = {**out["bodyweight"], "weigh_ins_28d": n}
            return out
        return read
    for n, words in ((0, NO_WEIGHT), (1, ONE_WEIGHT)):
        monkeypatch.setattr(services, "get_trends", counted(n))
        held = panel_read(client.get("/progress").text, "Body weight")
        assert (held["lines"], held["rows"]["Weigh-ins"][0]) == ([words], str(n))
    monkeypatch.setattr(services, "get_trends", real)

    points = [{"date": on, "kg": 80.2} for on in ("2026-11-05", "2026-11-07")]
    monkeypatch.setattr(web.progress_data, "bodyweight_chart", lambda *a, **k: {
        "points": points, "by": "day", "weigh_ins": 2, "first": points[0], "latest": points[1], "breaks": [], "daily": True,
        "goal": None})
    page = client.get("/progress").text
    held = panel_read(page, "Body weight")
    assert weight_drawn(page)["dots"] == ["Thu 5 Nov: 80.2 kg", "Sat 7 Nov: 80.2 kg"]
    assert held["lines"] == [] and held["rows"]["Weigh-ins"][2] == [DOTS]


def test_an_open_body_weight_goal_puts_its_target_on_the_drawing(client, pinned):
    sign_in(client)
    bw_state("two in 28 days")
    assert "error" not in services.set_goal(only_user().id, {"kind": "bodyweight", "target_value": 75.5,
                                                             "target_date": "2027-02-01"}, "web")
    page, s = client.get("/progress").text, reader()
    panel = s.panel(page, "Body weight")
    assert [s.text(t) for t in panel.find_all("text", "goal-words")] == ["Goal 75.5 kg"]
    assert len(panel.find_all("line", "goal")) == 1
    assert weight_drawn(page)["name"].replace(NB, " ") == (  # and in words, for a screen reader
        "Body weight. From 80.6 kg on Sat 7 Nov to 80.2 kg on Tue 10 Nov. Goal 75.5 kg. 2 weigh-ins from Sat 7 Nov to "
        "Tue 10 Nov. Latest 80.2 kg on Tue 10 Nov.")


def test_a_weigh_in_dated_after_today_is_the_panels_one_weigh_in_under_its_own_date(client, pinned):
    """Carried from an earlier review. Logged today in Pacific/Kiritimati (UTC+14), then the zone moves to
    Pacific/Pago_Pago (UTC-11), and one more 40 days back. The later weigh-in counts as today's: it is the one
    weigh-in of the 28 days, so latest, highest and lowest show it, under its own date, a day after today."""
    sign_in(client)
    uid = only_user().id
    services.update_settings(uid, {"time_zone": "Pacific/Kiritimati"}, "web")
    assert "error" not in services.log_bodyweight(uid, {"kg": "70"}, "claude")
    services.update_settings(uid, {"time_zone": "Pacific/Pago_Pago"}, "web")
    assert today_of(only_user()) == date(2026, 11, 10)
    assert "error" not in services.log_bodyweight(uid, {"kg": "72", "date": "2026-10-01"}, "claude")
    r = client.get("/progress")
    assert r.status_code == 200
    held = panel_read(r.text, "Body weight")
    assert (held["figure"], held["beside"], held["lines"]) == ("70 kg", None, [ONE_WEIGHT]) and weight_drawn(r.text) is None
    count, facts, _ = held["rows"]["Weigh-ins"]
    assert (count, facts) == expected_weigh_ins(uid)
    assert count == "1" and facts == {
        "Latest, Wed 11 Nov": "70 kg", "Highest, Wed 11 Nov": "70 kg", "Lowest, Wed 11 Nov": "70 kg"}


def test_the_panel_reads_the_persons_own_date_not_the_utc_date(client, monkeypatch):
    """Carried from an earlier review. At 20:00 UTC on Tuesday 10 November it is 01:30 on Wednesday 11 November in
    Asia/Kolkata. A weigh-in logged now is that Wednesday's: the latest and the lowest, with the drawing's 28 days
    ending on it."""
    sign_in(client)
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2026, 11, 10, 20, 0, tzinfo=timezone.utc))
    uid = only_user().id
    services.update_settings(uid, {"time_zone": "Asia/Kolkata"}, "web")
    assert today_of(only_user()) == date(2026, 11, 11)
    assert "error" not in services.log_bodyweight(uid, {"kg": "81", "date": "2026-11-08"}, "claude")
    assert "error" not in services.log_bodyweight(uid, {"kg": "80"}, "claude")
    page = client.get("/progress").text
    held = panel_read(page, "Body weight")
    assert (held["figure"], held["beside"]) == ("80 kg", "Down 1 kg since Sun 8 Nov")
    assert held["rows"]["Weigh-ins"][:2] == expected_weigh_ins(uid) == (
        "2", {"Latest, Wed 11 Nov": "80 kg", "Highest, Sun 8 Nov": "81 kg", "Lowest, Wed 11 Nov": "80 kg"})
    drawn = weight_drawn(page)
    assert drawn["dots"] == ["Sun 8 Nov: 81 kg", "Wed 11 Nov: 80 kg"]
    assert "2 weigh-ins from Sun 8 Nov to Wed 11 Nov." in drawn["name"]
    ends = [p for p in reader().panel(page, "Body weight").find_all("p", "ends")]
    assert [reader().text(p) for p in ends] == ["Sun 8 Nov, 81 Today"]


def test_progress_runs_head_weight_food_lifts_days_then_cardio(client, pinned):
    """The page's name first, then the panels in their order: body weight, food, lifts, the 28 days and cardio."""
    s = reader()
    sign_in(client)
    progress_state("the fixed day")
    page = client.get("/progress").text
    head, board = s.main(page).elements()
    assert (shape(head), s.text(head)) == (("header", "head", "plain"), "Progress")
    assert [h.tag for h in head.elements()] == ["h1"] and shape(board) == ("div", "board")
    assert s.panels(page) == ["Body weight", "Eaten a day", "Lifts", "Last 28 days", "Cardio, last 28 days"]
    assert [shape(p)[:2] for p in board.elements()] == [("section", "panel")] * 5


def test_progress_reads_the_glance_and_gives_its_date_to_the_chart(client, pinned, monkeypatch):
    """Progress draws its figures from web.glance_of, and the drawing's 28 days end on the date that glance names. With no
    glance (a read failed, or two reads on two dates), the page says that some figures could not be read, draws no day of the
    7 or of the 28, and the rest still stands."""
    sign_in(client)
    progress_state("the fixed day")
    seen, glances, real_trend, real_glance = [], [], web._trend, web.glance_of

    def spy(user_id, today=None):
        seen.append(today)
        return real_trend(user_id, today)

    async def counted(user_id, units=None):
        glances.append(user_id)
        return await real_glance(user_id, units)
    monkeypatch.setattr(web, "_trend", spy)
    monkeypatch.setattr(web, "glance_of", counted)
    # get_progress names another date: the drawing still takes the glance's.
    real_progress = services.get_progress
    monkeypatch.setattr(services, "get_progress",
                        lambda uid, *a, **kw: {**real_progress(uid, *a, **kw), "today": "2026-10-01"})
    r, unread = client.get("/progress"), "Some of your figures could not be read. Load the page again to see them."
    assert r.status_code == 200 and unread not in r.text
    assert glances == [only_user().id] and seen == [date(2026, 11, 10)]
    # The cardio is get_cardio's of the page's day, the glance's: it draws, though get_progress names another.
    whole = ["Body weight", "Eaten a day", "Lifts", "Last 28 days", "Cardio, last 28 days"]
    assert reader().panels(r.text) == whole
    monkeypatch.setattr(services, "get_progress", real_progress)

    async def none(user_id, units=None):
        return None
    monkeypatch.setattr(web, "glance_of", none)
    r = client.get("/progress")
    s = reader()
    assert r.status_code == 200 and [s.text(p) for p in s.main(r.text).find_all("p", "notice")] == [unread]
    assert s.panels(r.text) == ["Training" if name == "Last 28 days" else name for name in whole]
    assert not s.main(r.text).find_all("div", "days7") and not s.main(r.text).find_all("div", "month")
    # The page's date then falls back to get_progress' own: the lifts' days are worded against it.
    lifts = panel_read(r.text, "Lifts")["rows"]
    assert [facts["Last trained"] for _, facts, _ in lifts.values()][:2] == ["Fri 6 Nov", "Fri 6 Nov"]
    # That day itself, not one a day off: the drawing is handed get_progress' own today.
    assert seen[-1] == date.fromisoformat(real_progress(only_user().id)["today"]) == date(2026, 11, 10)


def test_trend_draws_the_28_days_ending_on_the_date_it_is_given(client, pinned):
    """_trend's chart covers the 28 days ending on the date Progress hands it, not the clock's: two weigh-ins 0 and
    3 days back draw on the fixed day, and none of them falls in the 28 days ending 28 days later."""
    sign_in(client)
    uid = only_user().id
    for n in (3, 0):
        assert "error" not in services.log_bodyweight(
            uid, {"kg": "80", "date": (date(2026, 11, 10) - timedelta(days=n)).isoformat()}, "claude")
    assert len(web._trend(uid, date(2026, 11, 10))["bodyweight"]["points"]) == 2
    assert web._trend(uid, date(2026, 12, 8))["bodyweight"] is None
    assert len(web._trend(uid)["bodyweight"]["points"]) == 2  # no date: the person's own, the pinned fixed day


# ---------------------------------------------------------------- stage 6, step 4: Progress' Trends, Cardio and Lifts (B9)

def lower_card(page: str, cls: str):
    """The section.card of that class on the page, read as a tree."""
    from .test_pages_text import parse  # noqa: PLC0415 - test_pages_text imports this file

    [card] = parse(page).find_all("section", cls)
    return card


def test_each_figure_of_progress_is_get_trends_own_on_the_fixed_day(progress_fixed):
    """Every figure get_trends gives, on the page once through the filter of its kind, its weekly rate of the weight apart, which
    no page says. Fixed day: 78.6 kg the latest weigh-in, 28 of them, 2,228 and 2,198 kcal, 41%, 3 sessions, 85 min, and what
    holds the weight 2,516 shown "2,520", from 20 logged days, 21 Oct to 10 Nov."""
    t = services.get_trends(only_user().id)
    bw, cal, ses, car, m = t["bodyweight"], t["calories"], t["sessions"], t["cardio"], t["maintenance"]
    on = lambda a, b: formatting.days(a, b, t["today"])  # noqa: E731
    weight, food, days, cardio = (panel_read(progress_fixed, name) for name in (
        "Body weight", "Eaten a day", "Last 28 days", "Cardio, last 28 days"))
    count, facts, _ = weight["rows"]["Weigh-ins"]
    four, holds = food["rows"]["Last 4 weeks"], food["rows"]["To hold your weight, estimated"]
    a_week = days["rows"]["Lift sessions a week"]
    shown = [weight["figure"], facts["Latest, Tue 10 Nov"], count, food["figure"], four[0],
             four[1]["Of the last 7"], four[1]["Logged"], four[1]["From estimates"], a_week[1]["Last 7 days"], a_week[0],
             days["rows"]["Cardio, last 7 days"][0], cardio["beside"], holds[0]]
    assert shown == [
        plain(bw["now"], "weigh_in"), plain(bw["now"], "weigh_in"), plain(bw["weigh_ins_28d"], "count"),
        plain(cal["avg_7d"], "kcal"), plain(cal["avg_28d"], "kcal"),
        f"{plain(cal['days_logged_7d'], 'count')} days", f"{plain(cal['days_logged_28d'], 'count')} days",
        plain(cal["estimated_share_pct_28d"], "percent"), f"{plain(ses['this_week'], 'count')} lift sessions",
        plain(ses["per_week_4w"], "count_avg"), plain(car["minutes_this_week"], "week_minutes"),
        f"{plain(car['minutes_per_week_4w'], 'week_minutes')} a week", plain(m["kcal"], "maintenance")]
    assert shown == ["78.6 kg", "78.6 kg", "28", "2,228 kcal", "2,198 kcal", "6 days", "27 days", "41%",
                     "3 lift sessions", "3", "85 min", "85 min a week", "2,520 kcal"]
    assert (bw["now"], bw["now_on"], m["kcal"]) == (78.6, "2026-11-10", 2516)
    assert bw["rate_per_week"] and rate_said(bw["rate_per_week"]) not in reader().text(reader().main(progress_fixed))
    assert f"{on(m['from'], m['to'])}. You logged {plain(m['days_logged'], 'count')} days," in holds[2][0]
    assert on(m["from"], m["to"]) == "21 Oct to 10 Nov" and m["days_logged"] == 20
    assert food_goal(progress_fixed) == ([], [])  # no calorie target is set


def test_each_progress_panel_is_a_section_named_by_its_own_h2(progress_fixed):
    """Each panel is a section named by its own h2, so a screen reader can go from one to the next. A row's name stands apart
    from its figure, the estimate is marked in the name and never in the figure, and the food says it is without today."""
    from .test_pages_text import estimate_findings, parse  # noqa: PLC0415 - test_pages_text imports this file

    s = reader()
    sections = [p for p in s.main(progress_fixed).find_all("section")]
    assert [(p.attrs["aria-labelledby"], [(h.attrs["id"], s.text(h)) for h in p.find_all("h2")]) for p in sections] == [
        (name, [(name, said)]) for name, said in (
            ("body-weight-title", "Body weight"), ("food-title", "Eaten a day"), ("lifts-title", "Lifts"),
            ("days-title", "Last 28 days"), ("cardio-title", "Cardio, last 28 days"))]
    for panel in sections:
        for name in s.rows(panel):
            said, *rest = s.row(panel, name).elements()[0].elements()
            assert said.tag == "span" and rest[-1].tag == "b" and s.text(said) == name
    food = panel_read(progress_fixed, "Eaten a day")["rows"]
    assert food["Last 4 weeks"][2] == ["Average a day, without today, which is not over yet."]
    assert [name for name in food if "estimated" in name] == ["To hold your weight, estimated"]
    assert estimate_findings(parse(progress_fixed)) == []


MORE_FOOD = "Needs food logged on {} more of the last 21 days."
WEIGHED_ONCE = {"Latest, Tue 10 Nov": "80 kg", "Highest, Tue 10 Nov": "80 kg", "Lowest, Tue 10 Nov": "80 kg"}


@pytest.mark.parametrize("state, shown", [
    ("new", {}),
    ("a weigh-in today", {"Body weight": ("80 kg", [ONE_WEIGHT], {
        "Weigh-ins": ("1", WEIGHED_ONCE, ["Of the last 28 days."]),
        "To hold your weight": ("Not known yet", {}, [MORE_FOOD.format(14)])})}),
    ("food today", {"Eaten a day": ("No average", [TODAY_ALONE], {
        "To hold your weight": ("Not known yet", {}, [f"{MORE_FOOD.format(14)} Today counts once it is over."])})}),
    ("old food and an old weigh-in", {
        "Body weight": ("80 kg", [NO_WEIGHT], {
            "Weigh-ins": ("0", {"Latest, before these days": "80 kg"}, ["Of the last 28 days."])}),
        "Eaten a day": ("No average", [NO_FOOD], {
            "Last 4 weeks": ("400 kcal", {"Logged": "1 day", "Of the last 7": "0 days", "From estimates": "0%"},
                             ["Average a day."]),
            "To hold your weight": ("Not known yet", {}, [MORE_FOOD.format(13)])})}),
    ("targets and a zero rate", {
        "Body weight": ("80 kg", [], {
            "Weigh-ins": ("4", WEIGHED_ONCE, [DOTS])}),
        "Eaten a day": ("1,000 kcal", [], {
            "Last 4 weeks": ("1,000 kcal", {"Logged": "1 day", "Of the last 7": "1 day", "From estimates": "0%"},
                             ["Average a day."]),
            "To hold your weight": ("Not known yet", {}, [MORE_FOOD.format(13)])})}),
])
def test_the_whole_of_progress_in_each_state(client, pinned, state, shown):
    """All the page says in each state. No weigh-in or no food ever: no panel for it. No average or no estimate: the
    read's own reason. Food in the 28 days and none in the 7: the 4 weeks stand, and the 7 days say they are empty. Training
    is logged in none of these, so it is not drawn, and its targets stand on Goals."""
    sign_in(client)
    progress_state(state)
    page = client.get("/progress").text
    held = {name: panel_read(page, name) for name in reader().panels(page)}
    assert {name: (said["figure"], said["lines"], said["rows"]) for name, said in held.items()} == shown
    note = services.get_trends(only_user().id)["maintenance_note"]
    reasons = [row["To hold your weight"][2] for _, _, row in shown.values() if "To hold your weight" in row]
    assert reasons == [[note]] * bool(shown)
    assert "estimated" not in page.casefold()
    if state == "targets and a zero rate":
        assert food_goal(page) == (["Goal 2,000"], ["The dashed line is your goal, 2,000 kcal a day."])


def test_the_reasons_for_a_missing_figure_are_the_reads(client, pinned, monkeypatch):
    """The line that gives a reason is the read's own words: the estimate's, from maintenance_note. Stood in for, it follows the
    read. get_trends' note, on its weekly rate, is on neither page, as neither has the rate."""
    sign_in(client)
    progress_state("a weigh-in today")
    real = services.get_trends

    def worded(uid):
        out = real(uid)
        return {**out, "note": "Rate words.", "maintenance_note": "Estimate words."}
    monkeypatch.setattr(services, "get_trends", worded)
    today, page = day_of(client, "2026-11-10"), client.get("/progress").text
    held = panel_read(page, "Body weight")["rows"]
    assert held["Weigh-ins"] == ("1", WEIGHED_ONCE, ["Of the last 28 days."])
    assert held["To hold your weight"] == ("Not known yet", {}, ["Estimate words."])
    assert panel_read(today, "Body weight")["figure"] == "80 kg" and "Rate words." not in today + page


def test_the_cardio_panel_on_the_fixed_day(progress_fixed):
    """A row for each activity, by name (no activity page is built). Its time and its sessions are the last 28 days', as the
    panel's name says, the pace get_cardio's m:ss and the best ever, and its last day a link. With no distance logged for an
    activity it has no pace."""
    cardio, s = panel_read(progress_fixed, "Cardio, last 28 days"), reader()
    assert (cardio["beside"], cardio["lines"]) == ("85 min a week", [])
    assert cardio["rows"] == {
        "Outdoor Run": ("121 min", {"Logged": "4 sessions", "Fastest pace ever": "5:54 per km", "Last": "Sat 7 Nov"}, []),
        "Stationary Bike": ("100 min", {"Logged": "4 sessions", "Last": "Thu 5 Nov"}, []),
        "Treadmill Walk": ("120 min", {"Logged": "4 sessions", "Last": "Tue 10 Nov"}, [])}
    read = services.get_cardio(only_user().id)
    assert list(cardio["rows"]) == [a["exercise"] for a in read["activities"]]
    for a in read["activities"]:
        last = formatting.day(a["last_date"], read["today"])
        pace = {"Fastest pace ever": f"{a['fastest_pace']} per km"} if a["fastest_pace"] else {}
        assert cardio["rows"][a["exercise"]][:2] == (plain(a["minutes_28d"], "week_minutes"), {
            "Logged": f"{plain(a['sessions_28d'], 'count')} sessions", **pace, "Last": last})
        node = s.row(s.panel(progress_fixed, "Cardio, last 28 days"), a["exercise"])
        assert [(x.attrs, x.text()) for x in node.find_all("a")] == [({"href": f"/day/{a['last_date']}"}, last)]
    assert "/progress/cardio" not in progress_fixed


def cardio_state(state: str) -> None:
    """Cardio for a Cardio card state, on the pinned fixed day."""
    uid, today = only_user().id, date(2026, 11, 10)

    def log(name, minutes, n, km=None):
        entry = {"exercise": name, "minutes": minutes, "date": (today - timedelta(days=n)).isoformat()}
        assert "error" not in services.log_cardio(uid, {**entry, **({"distance_km": km} if km else {})}, "claude")
    if state == "no distance beside a distance":
        log("Outdoor Run", 30, 0, 5)
        log("Stationary Bike", 45.5, 1)
    if state == "no distance anywhere":
        log("Stationary Bike", 40, 0)
    if state == "only older than 28 days":
        log("Outdoor Walk", 30, 40, 2.5)
        log("Outdoor Run", 25, 2, 5)


@pytest.mark.parametrize("state, shown", [
    ("no distance beside a distance", {
        "Outdoor Run": ("30 min", {"Logged": "1 session", "Fastest pace ever": "6:00 per km", "Last": "Tue 10 Nov"}, []),
        "Stationary Bike": ("46 min", {"Logged": "1 session", "Last": "Mon 9 Nov"}, [])}),
    ("no distance anywhere", {"Stationary Bike": ("40 min", {"Logged": "1 session", "Last": "Tue 10 Nov"}, [])}),
    ("only older than 28 days", {
        "Outdoor Run": ("25 min", {"Logged": "1 session", "Fastest pace ever": "5:00 per km", "Last": "Sun 8 Nov"}, []),
        "Outdoor Walk": ("0 min", {"Logged": "0 sessions", "Fastest pace ever": "12:00 per km", "Last": "Thu 1 Oct"}, [])}),
])
def test_the_cardio_panel_in_each_state(client, pinned, state, shown):
    """One session each; an activity with no distance beside one with it, and alone (no pace, and no empty place for it); an
    activity whose sessions are all older than 28 days (0 sessions and 0 minutes, true counts, its best pace and its last
    day)."""
    sign_in(client)
    cardio_state(state)
    page = client.get("/progress").text
    held = panel_read(page, "Cardio, last 28 days")
    assert held["rows"] == shown and held["lines"] == []
    a_week = services.get_trends(only_user().id)["cardio"]["minutes_per_week_4w"]
    assert held["beside"] == f"{plain(a_week, 'week_minutes')} a week"


def test_with_no_cardio_progress_draws_none_and_a_new_account_is_told_what_to_do(client, pinned):
    sign_in(client)
    page = client.get("/progress").text
    assert board().panels(page) == [] and "Your weight, your lifts, your food and your cardio each get a graph here" in page
    assert '<a class="first" href="/today">Start on Today</a>' in page
    assert "error" not in services.log_bodyweight(only_user().id, {"kg": "80"}, "claude")
    page = client.get("/progress").text
    assert board().panels(page) == ["Body weight"]
    assert "ardio" not in board().text(board().main(page)) and not re.search(r"\b0 min\b", board().text(board().main(page)))


def test_a_failed_cardio_read_draws_no_cardio_panel_and_the_rest_of_progress(client, pinned, monkeypatch):
    s = reader()
    sign_in(client)
    progress_state("the fixed day")
    before = client.get("/progress").text
    monkeypatch.setattr(services, "get_cardio", lambda *a: {"error": "no_account", "message": "x", "fix": "y"})
    r = client.get("/progress")
    assert r.status_code == 200 and s.panels(before)[-1] == "Cardio, last 28 days"
    assert s.panels(r.text) == s.panels(before)[:-1] == ["Body weight", "Eaten a day", "Lifts", "Last 28 days"]
    for name in s.panels(r.text):
        assert panel_read(r.text, name) == panel_read(before, name), name
    # A read that failed is said, and is never taken for a record with no cardio in it.
    assert [s.text(p) for p in s.main(r.text).find_all("p", "notice")] == [
        "Some of your figures could not be read. Load the page again to see them."]
    assert not s.main(before).find_all("p", "notice")


LIFTS_SHORT = "Worked out from your sets, not a tested max."
ZERO_KG = re.compile(r"(?<![\d.,])0\s?kg")  # a 0 kg figure, not the end of 100 kg: a tile's "0" "kg" too


def test_the_lifts_panel_on_the_fixed_day(progress_fixed):
    """A row for each lift, by name. Estimated max through estimated_max (Back Squat 107.92 shown "107.9 kg"), and inside it
    the best set "{weight} kg × {reps}", the trend a week, the last day a link, and the way to its page. Pull-Up, never above
    0 kg: its most reps, "needs added weight", no trend. No 0 kg."""
    lifts, s = panel_read(progress_fixed, "Lifts"), reader()
    assert (lifts["beside"], lifts["lines"]) == ("Estimated max", [LIFTS_SHORT])
    up = lambda best, rate, day: {"Best set": best, "Trend": f"Up {rate} kg a week", "Last trained": day}  # noqa: E731
    assert lifts["rows"] == {
        "Back Squat": ("107.9 kg", up("92.5 kg × 5", "4.41", "Fri 6 Nov"), []),
        "Barbell Row": ("79.2 kg", up("62.5 kg × 8", "4.78", "Fri 6 Nov"), []),
        "Bench Press": ("84.6 kg", up("72.5 kg × 5", "4.41", "Fri 6 Nov"), []),
        "Deadlift": ("145.8 kg", up("125 kg × 5", "8.6", "Mon 9 Nov"), []),
        "Overhead Press": ("61.3 kg", up("52.5 kg × 5", "4.3", "Mon 9 Nov"), []),
        "Pull-Up": ("6 reps", {"Last trained": "Mon 9 Nov"}, ["Estimated max: needs added weight."])}
    uid = only_user().id
    read = services.get_progress(uid)
    with db.new_session() as session:
        history = web.lifts.history(session, uid, date(2026, 11, 10))
    assert history["reps_only"] == {"Pull-Up": {"reps": 6, "date": "2026-10-16"}}
    assert list(lifts["rows"]) == [lift["exercise"] for lift in read["lifts"]]
    for lift in read["lifts"]:
        figure, facts, _ = lifts["rows"][lift["exercise"]]
        best, last = history["best_set"].get(lift["exercise"]), formatting.day(lift["last_trained"], read["today"])
        if lift["current_estimated_max_kg"] is not None:
            assert figure == plain(lift["current_estimated_max_kg"], "estimated_max")
            assert facts["Best set"] == f"{plain(best['weight_kg'], 'weight_kg')} × {plain(best['reps'], 'reps')}"
            assert facts["Trend"] == rate_said(lift["slope_per_week"])
        assert facts["Last trained"] == last
        node = s.row(s.panel(progress_fixed, "Lifts"), lift["exercise"])
        assert [(a.attrs, s.text(a)) for a in node.find_all("a")] == [
            ({"href": f"/day/{lift['last_trained']}"}, last),
            ({"href": f"/progress/{links.slug(lift['exercise'])}"}, "Open its page")]
    assert not ZERO_KG.search(s.text(s.panel(progress_fixed, "Lifts")))


MIXED = "0 kg sets of 1 to 10 reps, weighted sets above 10"  # the mixed lift (rev_b10), on both pages


def lift_state(state: str) -> None:
    """Lift sessions for a Lifts card state, on the pinned fixed day."""
    uid, today = only_user().id, date(2026, 11, 10)

    def log(n, *sets):
        assert "error" not in services.log_lifts(uid, {"date": (today - timedelta(days=n)).isoformat(), "sets": [
            {"exercise": name, "weight_kg": kg, "reps": reps} for name, kg, reps in sets]}, "claude")
    if state in ("no added weight", "all three"):
        log(1, ("Pull-Up", 0, 8), ("Pull-Up", 0, 6))
    if state in ("no set of 1 to 10 reps", "all three"):
        log(2, ("Bench Press", 40, 15))
    if state == "one session, no trend":
        log(0, ("Back Squat", 101.25, 5))  # a weight at 2 dp: weight_kg keeps it, estimated_max would not
    if state == MIXED:  # a set above 0 kg, so not reps_only, and no weighted set of 1 to 10 reps
        log(3, ("Pull-Up", 0, 8))
        log(1, ("Pull-Up", 10, 15))
    if state == "a flat trend":
        for n in (21, 14, 7, 0):
            log(n, ("Back Squat", 100, 5))
    if state == "all three":
        for n, kg in ((21, 90), (14, 95), (7, 100), (0, 105)):
            log(n, ("Back Squat", kg, 5))


@pytest.mark.parametrize("state, shown", [
    ("no added weight", {"Pull-Up": ("8 reps", {"Last trained": "Mon 9 Nov"}, ["Estimated max: needs added weight."])}),
    ("no set of 1 to 10 reps", {"Bench Press": ("", {"Last trained": "Sun 8 Nov"}, [
        "Estimated max: needs a weighted set of 1 to 10 reps."])}),
    ("one session, no trend", {"Back Squat": ("118.1 kg", {"Best set": "101.25 kg × 5", "Last trained": "Tue 10 Nov"}, [])}),
    (MIXED, {"Pull-Up": ("", {"Last trained": "Mon 9 Nov"}, ["Estimated max: needs a weighted set of 1 to 10 reps."])}),
    ("all three", None),
])
def test_the_lifts_panel_in_each_state(client, pinned, state, shown):
    """A lift never above 0 kg: its most reps, and "needs added weight". A weighted lift with no set of 1 to 10 reps: no
    figure, no best set, and "needs a weighted set of 1 to 10 reps". A lift with no trend: no trend. The line on what an
    estimated max is stands with one, and only then."""
    sign_in(client)
    lift_state(state)
    page = client.get("/progress").text
    lifts = panel_read(page, "Lifts")
    if shown is None:
        slope = services.get_progress(only_user().id)["lifts"][0]["slope_per_week"]
        assert slope is not None and slope > 0
        squat = {"Best set": "105 kg × 5", "Trend": rate_said(slope), "Last trained": "Tue 10 Nov"}
        shown = {"Back Squat": ("122.5 kg", squat, []),
                 "Bench Press": ("", {"Last trained": "Sun 8 Nov"}, ["Estimated max: needs a weighted set of 1 to 10 reps."]),
                 "Pull-Up": ("8 reps", {"Last trained": "Mon 9 Nov"}, ["Estimated max: needs added weight."])}
    assert lifts["rows"] == shown
    assert not ZERO_KG.search(reader().text(reader().panel(page, "Lifts")))
    assert lifts["lines"] == ([LIFTS_SHORT] if state in ("one session, no trend", "all three") else [])


def test_with_no_lifts_progress_draws_none_and_a_new_account_is_told_what_to_do(client, pinned):
    sign_in(client)
    page = client.get("/progress").text
    assert board().panels(page) == [] and says_claude(board().main(page)) == []
    assert "Your weight, your lifts, your food and your cardio each get a graph here, from the first time you log one." in page
    assert "error" not in services.log_cardio(only_user().id, {"exercise": "Outdoor Walk", "minutes": 20}, "claude")
    page = client.get("/progress").text
    assert board().panels(page) == ["Last 28 days", "Cardio, last 28 days"]  # training is logged, and no lift
    assert "Estimated max" not in page and says_claude(board().main(page)) == []


def test_progress_reads_reps_only_from_the_lift_history(client, pinned, monkeypatch):
    """The no-added-weight row's words and reps are lifts.history's reps_only, handed down by get_progress' for_page
    (hardening D6; _trend handed it down before): stood in for, the row follows it."""
    sign_in(client)
    lift_state("no set of 1 to 10 reps")
    real = services.get_progress

    def bare(*args, **kw):
        return {**real(*args, **kw), "reps_only": {"Bench Press": {"reps": 15, "date": "2026-11-08"}}}
    monkeypatch.setattr(services, "get_progress", bare)
    assert panel_read(client.get("/progress").text, "Lifts")["rows"] == {
        "Bench Press": ("15 reps", {"Last trained": "Sun 8 Nov"}, ["Estimated max: needs added weight."])}


def test_the_estimated_max_goes_through_its_own_filter(client, pinned, monkeypatch):
    """get_progress rounds the estimated max to 1 dp already, so its filter shows only on a read at 2 dp: stood in
    for, 107.92 shows "107.9 kg", as the contract's fixed day has it."""
    sign_in(client)
    lift_state("one session, no trend")
    real = services.get_progress

    def unrounded(uid, *args, **kw):
        out = real(uid, *args, **kw)
        return {**out, "lifts": [{**row, "current_estimated_max_kg": 107.92} for row in out["lifts"]]} if not args else out
    monkeypatch.setattr(services, "get_progress", unrounded)
    assert {name: held[0] for name, held in panel_read(client.get("/progress").text, "Lifts")["rows"].items()} == {
        "Back Squat": "107.9 kg"}


# ---------------------------------------------------------------- B9's fix round

def test_progress_reads_the_glances_get_trends_so_one_page_shows_one_day(client, monkeypatch):
    """Read either side of midnight, one page shows one day's figures. The clock moves a day once the glance is
    read: a lift session 6 days back counts in the fixed day's 7 days and not in the next day's. The count of the last
    7 days, the week's own line and the day drawn as today are all the glance's."""
    clock = {"now": FIXED_NOW}
    monkeypatch.setattr(db, "utcnow", lambda: clock["now"])
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.log_lifts(uid, {"date": "2026-11-04", "sets": [
        {"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude")
    real = web.glance_of

    async def then_midnight(user_id, units=None):
        out = await real(user_id, units)
        clock["now"] = FIXED_NOW + timedelta(days=1)
        return out
    monkeypatch.setattr(web, "glance_of", then_midnight)
    page = client.get("/progress").text
    assert panel_read(page, "Last 28 days")["rows"]["Lift sessions a week"][1] == {"Last 7 days": "1 lift session"}
    assert weeks_said(page)[0] == "Tue 10 Nov 1 lift session, 0 min cardio"
    assert month_days(page)[-1] == ("/day/2026-11-10", "none", "Tue 10 Nov, today: no training logged.", True)
    assert services.get_trends(uid)["sessions"]["this_week"] == 0  # the next day's read would have said 0


def test_with_weigh_ins_in_the_28_days_and_no_chart_nothing_stands_in_the_charts_place(client, pinned, monkeypatch):
    """The words in the chart's place key on get_trends' count: one weigh-in, or none in the 28 days. With two or
    more and no chart drawn, nothing stands in its place: never "No weigh-ins in the last 28 days.", which would be
    false."""
    sign_in(client)
    bw_state("two in 28 days")
    assert weight_drawn(client.get("/progress").text) is not None
    monkeypatch.setattr(web.signed_in_web, "weight", lambda *a, **k: None)
    page = client.get("/progress").text
    assert services.get_trends(only_user().id)["bodyweight"]["weigh_ins_28d"] == 2
    held = panel_read(page, "Body weight")
    assert (held["figure"], held["beside"], held["lines"]) == ("80.2 kg", None, []) and weight_drawn(page) is None
    assert held["rows"]["Weigh-ins"][:2] == expected_weigh_ins(only_user().id)
    assert held["rows"]["Weigh-ins"][2] == ["Of the last 28 days."]  # and nothing of dots or a line that are not there
    assert NO_WEIGHT not in page and ONE_WEIGHT not in page


# ---------------------------------------------------------------- stage 6, step 4: a lift's page (B10)

def lift_main(page: str):
    """A lift's page's main, read as a tree."""
    from .test_pages_text import parse  # noqa: PLC0415 - test_pages_text imports this file

    [main] = parse(page).find_all("main")
    return main


def lift_tiles(page: str) -> list[tuple]:
    """Each tile on a lift's page, in order: (tag, classes, hidden name, figure, label, note)."""
    [grid] = lift_main(page).find_all("div", "tiles")
    return [(t.tag, t.classes, slot(t, "sr"), slot(t, "tile-value"), slot(t, "tile-label"), slot(t, "tile-note"))
            for t in grid.elements()]


def lift_card(page: str, title: str):
    """The card in a lift page's main named by an h2 with these words."""
    [card] = [c for c in lift_main(page).elements() if c.is_(cls="card") and c.find_all("h2")
              and c.find_all("h2")[0].text() == title]
    return card


def card_shape(node) -> tuple[str, ...]:
    """An element's tag and classes, less is-empty: a card's place on the page, whatever its state."""
    return tuple(c for c in shape(node) if c != "is-empty")


def lift_lines(page: str, title: str) -> list[tuple[str, list[str]]]:
    """Each line of a lift page's Bests or Sessions card: its words as a person reads them, and its links."""
    return [(li.text(), [a.attrs["href"] for a in li.find_all("a")]) for li in lift_card(page, title).find_all("li")]


# A lift's page in main, top to bottom (contract lines 1559 to 1568), with How it has moved after the tiles
# (plateau-read.md, P2). A lift with no moved entry draws no such card (LIFT_PAGE_UNMOVED).
MOVED_CARD = ("section", "card", "moved-card")
LIFT_PAGE = [("div", "page-head"), ("div", "tiles"), MOVED_CARD, ("section", "card", "chart-card"),
             ("section", "card", "bests-card"), ("section", "card")]
LIFT_PAGE_UNMOVED = [c for c in LIFT_PAGE if c != MOVED_CARD]
LIFT_EMPTY = "No sets of Back Squat logged yet. Tell your assistant what you lifted and it shows here."
NO_BESTS = "No new bests beyond the first session yet."
NO_SESSIONS = "No session has an estimated max yet."


def test_the_lift_page_on_the_fixed_day(client, progress_fixed):
    """Back Squat on the fixed day: the head and its back link, three tiles that are not controls, the
    Estimated max chart card, Bests newest first in the new best's own words, Sessions newest first. Every figure is
    get_progress' own through its filter, every day worded against get_progress' today."""
    page = client.get("/progress/back-squat").text
    main = lift_main(page)
    assert [shape(c) for c in main.elements()] == LIFT_PAGE
    head = main.elements()[0]
    assert [shape(e) for e in head.elements()] == [("h1",), ("nav", "day-nav")]
    assert head.elements()[0].text() == "Back Squat"
    assert [(a.attrs, a.text()) for a in head.find_all("a")] == [({"class": "back", "href": "/progress"}, "Progress")]
    assert head.elements()[1].attrs == {"class": "day-nav", "aria-label": "Back"}  # the back nav's name
    assert lift_tiles(page) == [
        ("div", ["tile", "tile-max"], "Estimated max now:", "107.9", "kg, estimated max now", None),
        ("div", ["tile", "tile-best"], "Best set:", "92.5", "kg × 5, best set", "Fri 6 Nov"),
        ("div", ["tile", "tile-sessions"], "Sessions:", "6", "sessions", "last trained Fri 6 Nov")]
    assert not main.elements()[1].find_all("a") and not main.elements()[1].find_all("button")
    chart = main.elements()[3]
    assert chart.attrs == {"class": "card chart-card", "aria-labelledby": "max-title"}
    assert [shape(e) for e in chart.elements()] == [("h2", "card-label", "tile-max"), ("p", "card-sub"),
                                                    ("p", "figure"), ("nav", "segments"), ("svg", "chart")]
    assert chart.elements()[0].attrs["id"] == "max-title" and chart.elements()[0].text() == "Estimated max"
    assert chart.elements()[1].text() == "Worked out from your sets, not a tested max"  # the sub, as ruled
    assert chart.elements()[2].text() == f"107.9{NB}kg" and chart.elements()[4].attrs["id"] == "progress-chart"
    assert main.elements()[4].attrs == {"class": "card bests-card", "aria-labelledby": "bests-title"}
    assert main.elements()[5].attrs == {"class": "card", "aria-labelledby": "sessions-title"}
    bests, sessions = lift_lines(page, "Bests"), lift_lines(page, "Sessions")
    # The Bests list is ul.bests, each line one span holding its words and link (a flex row keeps them as one);
    # the Sessions list is ul.entries of li.entry-line.
    [bests_ul] = lift_card(page, "Bests").find_all("ul")
    assert bests_ul.classes == ["bests"] and all(li.classes == [] for li in bests_ul.elements())
    assert all([shape(e) for e in li.elements()] == [("span",)] and li.elements()[0].find_all("a")
               and li.text() == li.elements()[0].text() for li in bests_ul.elements())
    [sessions_ul] = lift_card(page, "Sessions").find_all("ul")
    assert sessions_ul.classes == ["entries"] and sessions_ul.elements()
    assert all(li.classes == ["entry-line"] for li in sessions_ul.elements())
    assert bests[:2] == [(f"Fri 6 Nov: heaviest weight 92.5{NB}kg, up from 90{NB}kg", ["/day/2026-11-06"]),
                         (f"Fri 6 Nov: estimated max 107.9{NB}kg, up from 105{NB}kg", ["/day/2026-11-06"])]
    assert sessions[0] == (f"Fri 6 Nov: estimated max 107.9{NB}kg", ["/day/2026-11-06"])
    # Against the read: get_progress with the lift, and its today.
    read = services.get_progress(only_user().id, "Back Squat")
    lift, today = read["lift"], read["today"]
    assert today == "2026-11-10"
    show = lambda v, q, wide=False: formatting.show(v, q, page=True, widened=wide)  # noqa: E731
    best = lift["best_set"]
    assert [t[3:] for t in lift_tiles(page)] == [
        (formatting.show(lift["current_estimated_max_kg"], "estimated_max", unit=False), "kg, estimated max now", None),
        (formatting.show(best["weight_kg"], "weight_kg", unit=False), f"kg × {formatting.show(best['reps'], 'reps')}, best set",
         formatting.day(best["date"], today)),
        (formatting.show(lift["sessions"], "count"), "sessions", "last trained " + formatting.day(lift["last_trained"], today))]
    want = []
    for b in reversed(lift["bests"]):
        q = "estimated_max" if b["kind"] == "estimated_max" else "weight_kg"
        wide = q == "estimated_max" and formatting.show(b["value"], q) == formatting.show(b["previous"], q)
        want.append((f"{formatting.day(b['date'], today)}: {web.lifts.BEST_LABELS[b['kind']]} {show(b['value'], q, wide)}, "
                     f"up from {show(b['previous'], q, wide)}", [f"/day/{b['date']}"]))
    assert bests == want and len(bests) == 10
    assert sessions == [(f"{formatting.day(p['date'], today)}: estimated max {show(p['estimated_max_kg'], 'estimated_max')}",
                         [f"/day/{p['date']}"]) for p in reversed(lift["estimated_max_over_time"])]
    assert "(" not in lift_card(page, "Bests").text() and "was" not in lift_card(page, "Bests").text()
    assert not ZERO_KG.search(main.text()) and "Claude" not in main.text()


def lift_page_state(state: str) -> None:
    """Lift sessions for a lift page state, on the pinned fixed day."""
    uid, today = only_user().id, date(2026, 11, 10)

    def log(n, *sets):
        assert "error" not in services.log_lifts(uid, {"date": (today - timedelta(days=n)).isoformat(), "sets": [
            {"exercise": name, "weight_kg": kg, "reps": reps} for name, kg, reps in sets]}, "claude")
    if state == "weighted, with bests":
        for n, kg in ((21, 90), (14, 95), (7, 100), (0, 105)):
            log(n, ("Back Squat", kg, 5))
    if state == "no added weight":
        log(5, ("Pull-Up", 0, 10))
        log(1, ("Pull-Up", 0, 8), ("Pull-Up", 0, 6))
    if state == "no set of 1 to 10 reps":
        log(2, ("Bench Press", 40, 15))
    if state == "one session only":
        log(0, ("Deadlift", 101.25, 5))  # a weight at 2 dp: weight_kg keeps it
    if state == "no bests beyond the first":
        log(7, ("Back Squat", 100, 5))
        log(0, ("Back Squat", 95, 5))
    if state == MIXED:
        log(3, ("Pull-Up", 0, 8))
        log(1, ("Pull-Up", 10, 15))


# (state, the lift's address, its tiles as (classes, figure, label, note), the chart card's figure or its words,
# the Bests lines or their words, the Sessions lines or their words)
LIFT_STATES = [
    ("weighted, with bests", "back-squat",
     [(["tile", "tile-max"], "122.5", "kg, estimated max now", None),
      (["tile", "tile-best"], "105", "kg × 5, best set", "Tue 10 Nov"),
      (["tile", "tile-sessions"], "4", "sessions", "last trained Tue 10 Nov")],
     f"122.5{NB}kg",
     [f"Tue 10 Nov: heaviest weight 105{NB}kg, up from 100{NB}kg", f"Tue 10 Nov: estimated max 122.5{NB}kg, up from 116.7{NB}kg",
      f"Tue 3 Nov: heaviest weight 100{NB}kg, up from 95{NB}kg", f"Tue 3 Nov: estimated max 116.7{NB}kg, up from 110.8{NB}kg",
      f"Tue 27 Oct: heaviest weight 95{NB}kg, up from 90{NB}kg", f"Tue 27 Oct: estimated max 110.8{NB}kg, up from 105{NB}kg"],
     [f"Tue 10 Nov: estimated max 122.5{NB}kg", f"Tue 3 Nov: estimated max 116.7{NB}kg",
      f"Tue 27 Oct: estimated max 110.8{NB}kg", f"Tue 20 Oct: estimated max 105{NB}kg"]),
    ("no added weight", "pull-up",
     [(["tile", "tile-max", "is-empty"], "Needs added weight", None, None),
      (["tile", "tile-best"], "10", "reps, best set", "Thu 5 Nov"),
      (["tile", "tile-sessions"], "2", "sessions", "last trained Mon 9 Nov")],
     "The chart starts from a set with added weight.", NO_BESTS, NO_SESSIONS),
    ("no set of 1 to 10 reps", "bench-press",
     [(["tile", "tile-max", "is-empty"], "Needs a weighted set of 1 to 10 reps", None, None),
      (["tile", "tile-best", "is-empty"], "No weighted set of 1 to 10 reps yet", None, None),
      (["tile", "tile-sessions"], "1", "session", "last trained Sun 8 Nov")],
     "The chart starts from a weighted set of 1 to 10 reps.", NO_BESTS, NO_SESSIONS),
    ("one session only", "deadlift",
     [(["tile", "tile-max"], "118.1", "kg, estimated max now", None),
      (["tile", "tile-best"], "101.25", "kg × 5, best set", "Tue 10 Nov"),
      (["tile", "tile-sessions"], "1", "session", "last trained Tue 10 Nov")],
     f"118.1{NB}kg", NO_BESTS, [f"Tue 10 Nov: estimated max 118.1{NB}kg"]),
    ("no bests beyond the first", "back-squat",
     [(["tile", "tile-max"], "116.7", "kg, estimated max now", None),
      (["tile", "tile-best"], "100", "kg × 5, best set", "Tue 3 Nov"),
      (["tile", "tile-sessions"], "2", "sessions", "last trained Tue 10 Nov")],
     f"116.7{NB}kg", NO_BESTS, [f"Tue 10 Nov: estimated max 110.8{NB}kg", f"Tue 3 Nov: estimated max 116.7{NB}kg"]),
    # A set of 8 at 0 kg, then 15 at 10 kg: not reps_only (a set above 0 kg), and no weighted set of 1 to 10 reps.
    (MIXED, "pull-up",
     [(["tile", "tile-max", "is-empty"], "Needs a weighted set of 1 to 10 reps", None, None),
      (["tile", "tile-best", "is-empty"], "No weighted set of 1 to 10 reps yet", None, None),
      (["tile", "tile-sessions"], "2", "sessions", "last trained Mon 9 Nov")],
     "The chart starts from a weighted set of 1 to 10 reps.", NO_BESTS, NO_SESSIONS),
]


@pytest.mark.parametrize("state, slug, tiles, chart, bests, sessions", LIFT_STATES, ids=[s[0] for s in LIFT_STATES])
def test_the_lift_page_in_each_state(client, pinned, state, slug, tiles, chart, bests, sessions):
    """A weighted lift with bests; one never above 0 kg ("Needs added weight", its most reps with their day); a
    weighted lift with no set of 1 to 10 reps; one session; no best beyond the first. The tiles are never controls,
    a state with no figure is an empty tile with its words, the chart card and the two lists say what they hold or
    why there is none. Never 0 kg."""
    sign_in(client)
    lift_page_state(state)
    page = client.get(f"/progress/{slug}").text
    main = lift_main(page)
    assert [card_shape(c) for c in main.elements()] == (LIFT_PAGE_UNMOVED if state == "no set of 1 to 10 reps"
                                                        else LIFT_PAGE)  # 15 reps of a bench: no measure to move
    assert [t[1] for t in lift_tiles(page)] == [t[0] for t in tiles] and all(t[0] == "div" for t in lift_tiles(page))
    assert [t[3:] for t in lift_tiles(page)] == [t[1:] for t in tiles]
    card = lift_card(page, "Estimated max")
    if chart.endswith("kg"):
        assert "is-empty" not in card.classes and card.find_all("svg") and card.find_all("p", "figure")[0].text() == chart
    else:
        assert card.classes == ["card", "chart-card", "is-empty"] and not card.find_all("svg")
        assert [e.text() for e in card.find_all("p", "empty-line")] == [chart]
    for title, want in (("Bests", bests), ("Sessions", sessions)):
        shown = lift_card(page, title)
        if isinstance(want, str):
            assert "is-empty" in shown.classes and [e.text() for e in shown.find_all("p", "empty-line")] == [want]
            assert not shown.find_all("li")
        else:
            assert "is-empty" not in shown.classes and [line for line, _ in lift_lines(page, title)] == want
            assert all(len(links_) == 1 and links_[0].startswith("/day/") for _, links_ in lift_lines(page, title))
    assert not ZERO_KG.search(main.text()) and "No estimated max yet" not in page and "No best set yet" not in page


def test_with_nothing_logged_the_lift_page_is_one_card_saying_what_to_do(client, pinned):
    """No sets of the lift: the head, then one card with no title and the line saying "your assistant". An unknown lift
    is still the 404 page."""
    sign_in(client)
    page = client.get("/progress/back-squat").text
    main = lift_main(page)
    assert [shape(c) for c in main.elements()] == [("div", "page-head"), ("div", "card", "is-empty")]
    card = main.elements()[1]
    assert card.attrs == {"class": "card is-empty"}
    assert [(shape(e), e.text()) for e in card.elements()] == [(("p", "empty-line"), LIFT_EMPTY)]
    assert "Claude" not in main.text()
    missing = client.get("/progress/not-a-lift")
    assert missing.status_code == 404 and "There is nothing here." in missing.text and "lift-page" not in missing.text


def test_a_best_with_no_previous_shows_its_value_only(client, pinned, monkeypatch):
    """metrics.prs always gives a previous, so the read is stood in for: a best with none shows its value alone, no
    "up from", no brackets."""
    sign_in(client)
    lift_page_state("one session only")
    real = services.get_progress

    def lone(uid, *args, **kw):
        out = real(uid, *args, **kw)
        bests = [{"date": "2026-11-10", "kind": "estimated_max", "value": 118.1, "previous": None},
                 {"date": "2026-11-10", "kind": "weight", "value": 101.25, "previous": None}]
        return {**out, "lift": {**out["lift"], "bests": bests}} if args else out
    monkeypatch.setattr(services, "get_progress", lone)
    assert lift_lines(client.get("/progress/deadlift").text, "Bests") == [
        (f"Tue 10 Nov: heaviest weight 101.25{NB}kg", ["/day/2026-11-10"]),
        (f"Tue 10 Nov: estimated max 118.1{NB}kg", ["/day/2026-11-10"])]


def test_the_lift_page_reads_reps_only_on_get_progress_date(client, monkeypatch):
    """One date for the page: get_progress' today. The clock moves a day once get_progress has answered, and the
    reps_only the page shows is get_progress' own, of its date, never the next day's: the history is worked out once
    (hardening D6). The tile's day is worded against it."""
    from app.services import lifts as lift_service  # noqa: PLC0415

    clock = {"now": FIXED_NOW}
    monkeypatch.setattr(db, "utcnow", lambda: clock["now"])
    sign_in(client)
    lift_page_state("no added weight")
    real_progress, real_history, named = services.get_progress, lift_service.history, []

    def then_midnight(*args, **kw):
        out = real_progress(*args, **kw)
        clock["now"] = FIXED_NOW + timedelta(days=1)
        return out

    def history(s, user_id, today, **asked):
        named.append(today)
        return real_history(s, user_id, today, **asked)
    monkeypatch.setattr(services, "get_progress", then_midnight)
    monkeypatch.setattr(lift_service, "history", history)
    page = client.get("/progress/pull-up").text
    assert named == [date(2026, 11, 10)]  # one history, get_progress' own (hardening D6)
    assert [t[3:] for t in lift_tiles(page)][1] == ("10", "reps, best set", "Thu 5 Nov")
    assert users.today_for(only_user()) == date(2026, 11, 11)  # the next day's read would have named the 11th


def test_the_lift_pages_estimated_max_goes_through_its_own_filter(client, pinned, monkeypatch):
    """get_progress rounds each estimated max to 1 dp already, so the filter shows only on a read at 2 dp: stood in for,
    107.92 shows "107.9" on the tile and the chart card, and each session's estimated max at 1 dp. weight_kg would keep
    every decimal."""
    sign_in(client)
    lift_page_state("one session only")
    real = services.get_progress

    def unrounded(uid, *args, **kw):
        out = real(uid, *args, **kw)
        points = [{"date": "2026-11-03", "estimated_max_kg": 80.04}, {"date": "2026-11-10", "estimated_max_kg": 118.13}]
        return {**out, "lift": {**out["lift"], "current_estimated_max_kg": 107.92,
                                "estimated_max_over_time": points}} if args else out
    monkeypatch.setattr(services, "get_progress", unrounded)
    page = client.get("/progress/deadlift").text
    assert lift_tiles(page)[0][3:5] == ("107.9", "kg, estimated max now")
    assert lift_card(page, "Estimated max").find_all("p", "figure")[0].text() == f"107.9{NB}kg"
    assert [line for line, _ in lift_lines(page, "Sessions")] == [
        f"Tue 10 Nov: estimated max 118.1{NB}kg", f"Tue 3 Nov: estimated max 80{NB}kg"]


# ---------------------------------------------------------------- the Progress batch

NO_ACCOUNT = {"error": "no_account", "message": "x", "fix": "y"}


def signed_in_pages(client) -> dict[str, str]:
    """Every signed-in page, by an address of each, for the one signed-in person: Settings, the day page, Foods,
    Progress, a lift's page and Goals."""
    assert "error" not in services.log_lifts(only_user().id, {"sets": [
        {"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude")
    return {"settings": "/settings", "day": f"/day/{today_of(only_user()).isoformat()}", "foods": "/foods",
            "progress": "/progress", "lift": "/progress/back-squat", "goals": "/goals"}


@pytest.mark.parametrize("name", ["settings", "day", "foods", "progress", "lift", "goals"])
def test_no_signed_in_page_says_a_word_of_sample_data(client, name):
    """Decision 1: no banner, no tag, no button and no form on any signed-in page, the four weeks logged or not."""
    sign_in(client)
    address = signed_in_pages(client)[name]
    r = client.get(address)
    assert r.status_code == 200 and "sample" not in r.text.casefold(), name


def test_with_a_failed_empty_account_read_today_is_not_a_new_accounts_page(client, monkeypatch):
    """The day page reads account_empty for whether the account is new. A failed read (the account gone between two
    reads of one request) is not a 500 and not a new account: the page draws as for an account with entries."""
    sign_in(client)
    today = f"/day/{today_of(only_user()).isoformat()}"
    first = '<h2 id="hello-title">Your record starts here</h2>'
    assert first in client.get(today).text  # a new account: what to do first
    monkeypatch.setattr(services, "account_empty", lambda *a: NO_ACCOUNT)
    r = client.get(today)
    assert r.status_code == 200 and first not in r.text and board().panels(r.text) == ["Eaten today", "More"]


def test_a_failed_glance_read_draws_no_glance_and_the_page_still_answers(client, monkeypatch):
    """glance_of's reads failing, on the first try or on the second (after two dates): no glance, and the day page
    and Progress still answer. Carried from the Today passes (rev_b7 N1)."""
    sign_in(client)
    uid = only_user().id
    real_trends, real_days = services.get_trends, services.get_days
    calls = {"trends": 0, "days": 0}
    for failing, on_call in (("days", 1), ("trends", 1), ("days", 2), ("trends", 2)):
        calls.update(trends=0, days=0)

        def trends(user_id, failing=failing, on_call=on_call):
            calls["trends"] += 1
            if failing == "trends" and calls["trends"] == on_call:
                return NO_ACCOUNT
            out = real_trends(user_id)
            # Two dates on the first try, so a second try is made.
            return {**out, "today": "2020-01-01"} if on_call == 2 and calls["trends"] == 1 else out

        def days(user_id, failing=failing, on_call=on_call):
            calls["days"] += 1
            return NO_ACCOUNT if failing == "days" and calls["days"] == on_call else real_days(user_id)
        monkeypatch.setattr(services, "get_trends", trends)
        monkeypatch.setattr(services, "get_days", days)
        assert asyncio.run(web.glance_of(uid)) is None, (failing, on_call)
        assert calls == {"trends": on_call, "days": on_call}, (failing, on_call, calls)  # both read, each try
        for address in (f"/day/{today_of(only_user()).isoformat()}", "/progress"):
            calls.update(trends=0, days=0)
            r = client.get(address)
            assert r.status_code == 200 and glance_node(r.text) is None, (failing, on_call, address)
    monkeypatch.setattr(services, "get_trends", real_trends)
    monkeypatch.setattr(services, "get_days", real_days)
    assert asyncio.run(web.glance_of(uid)) is not None


def test_the_count_of_the_28_days_goes_through_its_filter(client, monkeypatch):
    """Progress' last 28 days print get_days' count through show, so a count from 1,000 carries its comma.
    Below 1,000 a raw count reads the same, so the read is stood in for (rev_b7 K22)."""
    sign_in(client)
    assert "error" not in services.log_lifts(only_user().id, {"sets": [
        {"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude")
    real = services.get_days
    monkeypatch.setattr(services, "get_days", lambda uid: {**real(uid), "lift_sessions_28d": 1234})
    assert panel_read(client.get("/progress").text, "Last 28 days")["beside"] == "1,234 lift sessions"


def test_a_note_stored_with_crlf_is_no_change_when_saved_as_drawn(client, every_kind):
    """A note an assistant stored with CRLF (rules.text keeps CR) is posted back by a browser as drawn, CRLF, and read
    as LF (posted_form): a Save with no change is "unchanged", and nothing is rewritten. A cardio estimate is not
    worked out again, though the weigh-in has moved since it was made. Carried from the Today passes (rev_b5b R1)."""
    for kind, model in (("lift_session", LiftSession), ("cardio_entry", CardioEntry)):
        entry_id = every_kind[kind]
        with db.session_scope() as s:
            s.get(model, entry_id).notes = "old\r\nnote"
            s.get(Bodyweight, every_kind["bodyweight"]).kg = 95.0
        before = next(x for x in rows(model, only_user().id) if x.id == entry_id)
        drawn = {f["name"]: f["value"] or "" for f in controls_of(edit_of(client, kind, entry_id))}
        r = post_as_drawn(client, f"/entries/{kind}/{entry_id}/edit", **{**drawn, "notes": "old\r\nnote"})
        assert location(r) == SITE + f"/day/{every_kind['today']}?saved=unchanged", kind
        after = next(x for x in rows(model, only_user().id) if x.id == entry_id)
        assert after.notes == "old\r\nnote"
        if kind == "cardio_entry":
            assert (after.estimated_kcal, after.estimate_weight_kg) == (before.estimated_kcal, before.estimate_weight_kg)
        # A real change to the note is still saved.
        r = post_as_drawn(client, f"/entries/{kind}/{entry_id}/edit", **{**drawn, "notes": "old\r\nnote, new"})
        assert location(r) == SITE + f"/day/{every_kind['today']}?saved={kind}:{entry_id}:2"


@pytest.mark.parametrize("where", ["today", "progress"])
def test_the_weight_trend_says_no_weigh_ins_only_when_there_are_none(client, pinned, monkeypatch, where):
    """The weight trend's words with no chart: one weigh-in in the 28 days, its words; none, "No weigh-ins in the
    last 28 days."; two or more (a chart that is not drawn), nothing in its place, never the false "none"."""
    sign_in(client)
    address = "/day/2026-11-10" if where == "today" else "/progress"
    bw_state("none in 28 days")  # 40 and 45 days back
    said = lambda: panel_read(client.get(address).text, "Body weight")["lines"]  # noqa: E731
    assert said() == [NO_WEIGHT]
    for on, kg, words, dots in (("2026-11-07", "80.6", [ONE_WEIGHT], None),
                                ("2026-11-10", "80.2", [], ["Sat 7 Nov: 80.6 kg", "Tue 10 Nov: 80.2 kg"])):
        assert "error" not in services.log_bodyweight(only_user().id, {"kg": kg, "date": on}, "claude")
        drawn = weight_drawn(client.get(address).text)
        assert (said(), drawn and drawn["dots"]) == (words, dots)
    assert services.get_trends(only_user().id)["bodyweight"]["weigh_ins_28d"] == 2
    monkeypatch.setattr(web.signed_in_web, "weight", lambda *a, **k: None)
    page = client.get(address).text
    assert said() == [] and weight_drawn(page) is None and "No weigh-ins in the last 28 days" not in page


def test_a_lifts_reason_is_a_line_of_its_own_and_its_name_never_touches_its_figure(client, pinned):
    """P1: a lift's reason is a line of its own inside its row, so it is never squeezed beside another figure on a phone.
    Both reasons, and no other lift has one. A lift's name and its figure are read as two words."""
    sign_in(client)
    lift_state("all three")
    page, s = client.get("/progress").text, reader()
    assert {name: lines for name, (_, _, lines) in panel_read(page, "Lifts")["rows"].items()} == {
        "Back Squat": [], "Bench Press": ["Estimated max: needs a weighted set of 1 to 10 reps."],
        "Pull-Up": ["Estimated max: needs added weight."]}
    panel = s.panel(page, "Lifts")
    for name in ("Bench Press", "Pull-Up"):
        [reason] = s.row(panel, name).find_all("p", "note")
        assert reason.parent.is_("div", "inside") and not reason.elements()
    assert glued(panel) == []


def test_each_progress_figure_is_named_by_its_own_term(progress_fixed):
    """P5: a figure inside a row of Progress is a dd after its own dt, in a facts list of its panel, and its panel is named by
    its h2, so a screen reader says what each figure is."""
    s = reader()
    for name, title in (("Body weight", "body-weight-title"), ("Eaten a day", "food-title"), ("Lifts", "lifts-title"),
                        ("Last 28 days", "days-title"), ("Cardio, last 28 days", "cardio-title")):
        panel = s.panel(progress_fixed, name)
        assert panel.attrs["aria-labelledby"] == title and [h.attrs.get("id") for h in panel.find_all("h2")] == [title]
        lists = panel.find_all("dl")
        assert lists and all(dl.classes == ["facts"] and dl.inside("details") for dl in lists), name
        for dl in lists:
            tags = [e.tag for e in dl.elements()]
            assert tags == ["dt", "dd"] * (len(tags) // 2) and tags and all(s.text(e) for e in dl.elements()), name


def test_the_cardio_panel_counts_the_pages_own_28_days_read_across_midnight(client, monkeypatch):
    """P2 and T9: the glance reads Tue 10 Nov, and get_cardio may read a moment later on Wed 11 Nov, so its 28 days
    would leave out the walk on 14 Oct that the page counts. get_cardio is then read once more: on the page's day,
    the panel draws that day's figures. Still on another day, no Cardio panel for that render, the page says that some
    figures could not be read, and the rest draws."""
    clock = {"now": FIXED_NOW}
    monkeypatch.setattr(db, "utcnow", lambda: clock["now"])
    sign_in(client)
    uid = only_user().id
    for name, minutes, on in (("Outdoor Walk", 30, "2026-10-14"), ("Outdoor Run", 20, "2026-11-10")):
        assert "error" not in services.log_cardio(uid, {"exercise": name, "minutes": minutes, "date": on}, "claude")
    real, later = services.get_cardio, FIXED_NOW + timedelta(days=1)
    for name, at, calls, drawn in (("both on the page's day", [FIXED_NOW], 1, True),
                                   ("the first after midnight", [later, FIXED_NOW], 2, True),
                                   ("both after midnight", [later, later], 2, False)):
        seen = []

        def cardio(user_id, *args, at=at, seen=seen):
            clock["now"] = at[min(len(seen), len(at) - 1)]
            seen.append(clock["now"])
            out = real(user_id, *args)
            clock["now"] = FIXED_NOW
            return out
        monkeypatch.setattr(services, "get_cardio", cardio)
        page = client.get("/progress").text
        assert len(seen) == calls, name
        assert reader().panels(page) == ["Last 28 days", *["Cardio, last 28 days"] * drawn], name
        assert ("Some of your figures could not be read." in page) == (not drawn), name
        assert month_days(page)[0][0] == "/day/2026-10-14" and month_days(page)[-1][0] == "/day/2026-11-10"
        if drawn:
            assert panel_read(page, "Cardio, last 28 days")["rows"] == {
                "Outdoor Run": ("20 min", {"Logged": "1 session", "Last": "Tue 10 Nov"}, []),
                "Outdoor Walk": ("30 min", {"Logged": "1 session", "Last": "Wed 14 Oct"}, [])}, name
    monkeypatch.setattr(services, "get_cardio", real)
    clock["now"] = later
    assert [a["sessions_28d"] for a in services.get_cardio(uid)["activities"]] == [1, 0]  # the next day leaves it out


def test_progress_draws_from_the_glance_when_a_later_get_trends_would_fail(client, pinned, monkeypatch):
    """T10: the page's own get_trends is read only with no glance. With the glance's read answering and any later
    one failing, the figures still draw, from the one read. With no glance (get_days failing), the page reads
    get_trends itself, and draws from that read: the latest weigh-in is today's, so it is never said to be from before
    these days."""
    sign_in(client)
    progress_state("the fixed day")
    real, calls = services.get_trends, []

    def first_only(uid):
        calls.append(uid)
        return real(uid) if len(calls) == 1 else NO_ACCOUNT
    monkeypatch.setattr(services, "get_trends", first_only)
    page, unread = client.get("/progress").text, "Some of your figures could not be read."
    assert len(calls) == 1 and unread not in page and len(month_days(page)) == 28
    assert panel_read(page, "Body weight")["figure"] == "78.6 kg"
    calls.clear()
    monkeypatch.setattr(services, "get_trends", lambda uid: (calls.append(uid), real(uid))[1])
    monkeypatch.setattr(services, "get_days", lambda uid: NO_ACCOUNT)
    page = client.get("/progress").text
    assert len(calls) == 2 and unread in page  # once in glance_of, once the page's own
    held = panel_read(page, "Body weight")
    assert (held["figure"], held["beside"]) == ("78.6 kg", "Down 1.3 kg since Wed 14 Oct")
    # The highest and the lowest are get_days', which failed: the latest is still said, and once.
    assert held["rows"]["Weigh-ins"] == ("28", {"Latest": "78.6 kg"}, [DOTS])
    assert "before these days" not in page


def test_trend_with_no_account_answers_empty(client):
    """T4: _trend's answer for an account that is gone: no chart. Every key the page reads is there: the best sets
    and reps_only now come from get_progress (hardening D6)."""
    assert web._trend(987654) == {"bodyweight": None}


def test_what_holds_the_weight_falls_back_to_its_own_words(client, pinned, monkeypatch):
    """T5: with no estimate and no maintenance_note from the read, what holds the weight is "Not known yet", and opened it says
    "Not enough logged yet for an estimate.", with no mark of an estimate."""
    sign_in(client)
    progress_state("a weigh-in today")
    real = services.get_trends
    monkeypatch.setattr(services, "get_trends", lambda uid: {**real(uid), "maintenance": None, "maintenance_note": None})
    page = client.get("/progress").text
    assert panel_read(page, "Body weight")["rows"]["To hold your weight"] == (
        "Not known yet", {}, ["Not enough logged yet for an estimate."])
    assert "estimated" not in page.casefold()


def test_a_flat_lift_trend_reads_level(client, pinned):
    """T2: the same weight four weeks running is a slope of 0: the Trend reads "Level", never missing."""
    sign_in(client)
    lift_state("a flat trend")
    assert services.get_progress(only_user().id)["lifts"][0]["slope_per_week"] == 0
    lifts = panel_read(client.get("/progress").text, "Lifts")
    assert lifts["rows"] == {"Back Squat": (
        "116.7 kg", {"Best set": "100 kg × 5", "Trend": "Level", "Last trained": "Tue 10 Nov"}, [])}
    assert lifts["lines"] == [LIFTS_SHORT]


def test_a_last_day_in_the_year_before_carries_its_year(client, monkeypatch):
    """T3: on Tue 5 Jan 2027, a lift and a run last done on Sun 20 Dec 2026 read "Sun 20 Dec 2026" in the lift's
    Last trained and the run's Last."""
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2027, 1, 5, 12, 0, tzinfo=timezone.utc))
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.log_lifts(uid, {"date": "2026-12-20", "sets": [
        {"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]}, "claude")
    assert "error" not in services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30, "distance_km": 5,
                                                    "date": "2026-12-20"}, "claude")
    page = client.get("/progress").text
    assert panel_read(page, "Lifts")["rows"] == {"Back Squat": (
        "116.7 kg", {"Best set": "100 kg × 5", "Last trained": "Sun 20 Dec 2026"}, [])}
    assert panel_read(page, "Cardio, last 28 days")["rows"] == {"Outdoor Run": (
        "30 min", {"Logged": "1 session", "Fastest pace ever": "6:00 per km", "Last": "Sun 20 Dec 2026"}, [])}


def test_high_latest_and_low_each_show_their_own_weigh_in(client, pinned):
    """rev_b8 finding 2: weigh-ins of 81, 79 and 80 kg at 5, 3 and 0 days back, so the highest, the latest and the lowest
    are three weigh-ins. Each shows its own, with its date."""
    sign_in(client)
    uid, today = only_user().id, date(2026, 11, 10)
    for n, kg in ((5, "81"), (3, "79"), (0, "80")):
        assert "error" not in services.log_bodyweight(uid, {"kg": kg, "date": (today - timedelta(days=n)).isoformat()},
                                                      "claude")
    page = client.get("/progress").text
    held = panel_read(page, "Body weight")
    assert held["rows"]["Weigh-ins"][:2] == expected_weigh_ins(uid) == (
        "3", {"Latest, Tue 10 Nov": "80 kg", "Highest, Thu 5 Nov": "81 kg", "Lowest, Sat 7 Nov": "79 kg"})
    assert (held["figure"], held["beside"]) == ("80 kg", "Down 1 kg since Thu 5 Nov")
    assert weight_drawn(page)["dots"] == ["Thu 5 Nov: 81 kg", "Sat 7 Nov: 79 kg", "Tue 10 Nov: 80 kg"]


def test_what_holds_the_weight_counts_its_logged_days_not_its_window(client, pinned):
    """rev_b8 finding 3: food on 15 of the last 21 days, today among them, which is not over. The row says "You logged 14
    days": the read's days_logged, which differs from its window_days (21) here."""
    sign_in(client)
    uid, today = only_user().id, date(2026, 11, 10)
    for n in (21, 14, 7, 0):
        assert "error" not in services.log_bodyweight(uid, {"kg": "80", "date": (today - timedelta(days=n)).isoformat()},
                                                      "claude")
    for n in range(15):
        assert "error" not in services.log_food(uid, {"date": (today - timedelta(days=n)).isoformat(), "entries": [
            {"description": "Dal", "kcal": 2000}]}, "claude")
    m = services.get_trends(uid)["maintenance"]
    assert (m["days_logged"], m["window_days"]) == (14, 21)
    held = panel_read(client.get("/progress").text, "Eaten a day")["rows"]["To hold your weight, estimated"]
    assert held == ("2,000 kcal", {}, [
        f"About 2,000 kcal a day. An estimate from what you ate and how your weight moved, "
        f"{formatting.days(m['from'], m['to'], today)}. You logged 14 days, without today, which is not over yet, at 2,000 kcal "
        "a day on average. The 7-day average weight moved 0 kg. Your calorie target stays yours to set."])


def test_the_large_figure_is_the_latest_weigh_in_and_not_the_lines_last_point(client, pinned, monkeypatch):
    """rev_b8 finding 6: the line's points stood in at 85.4, as a point may be the average of a week. The large
    figure, the change beside it and the figure at the line's start are still the weigh-ins as logged."""
    sign_in(client)
    bw_state("two in 28 days")
    real = web.progress_data.bodyweight_chart

    def stood_in(*args):
        chart = real(*args)
        chart["points"] = [{**p, "kg": 85.4} for p in chart["points"]]
        return chart
    monkeypatch.setattr(web.progress_data, "bodyweight_chart", stood_in)
    page = client.get("/progress").text
    assert [point[3].replace(NB, " ") for point in weight_drawn(page)["reads"]] == ["85.4 kg"] * 2  # the stand-in is drawn
    held = panel_read(page, "Body weight")
    assert (held["figure"], held["beside"]) == ("80.2 kg", "Down 0.4 kg since Sat 7 Nov")
    assert [reader().text(p) for p in reader().panel(page, "Body weight").find_all("p", "ends")] == ["Sat 7 Nov, 80.6 Today"]


def test_the_lift_chart_is_drawn_on_get_progress_today(client, monkeypatch):
    """rev_b10 R6: the chart takes get_progress' today. On Tue 5 Jan 2027, the last session is 8 days back, in the
    year before: the chart drawn on get_progress' today names its days with their year ("Mon 28 Dec 2026"), and one
    drawn without it (on its own last day) would not. The page's chart is the one drawn on get_progress' today."""
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2027, 1, 5, 12, 0, tzinfo=timezone.utc))
    sign_in(client)
    for on, kg in (("2026-12-14", 90), ("2026-12-21", 95), ("2026-12-28", 100)):
        assert "error" not in services.log_lifts(only_user().id, {"date": on, "sets": [
            {"exercise": "Back Squat", "weight_kg": kg, "reps": 5}]}, "claude")
    read = services.get_progress(only_user().id, "Back Squat")
    assert read["today"] == "2027-01-05"
    chart = web.progress_data.lift_chart(web._lift_points(read["lift"]), read["lift"]["goals"], "Back Squat")
    on_read, on_its_own = str(web.charts.chart_svg(chart, today=date(2027, 1, 5))), str(web.charts.chart_svg(chart))
    assert "Mon 28 Dec 2026" in on_read and "2026" not in on_its_own  # so the test can tell them apart
    page = client.get("/progress/back-squat").text
    svg = re.search(r'<svg class="chart" id="progress-chart".*?</svg>', page, re.S).group(0)
    assert svg == on_read


def test_the_lift_page_words_its_days_against_get_progress_today_across_a_year_end(client, monkeypatch):
    """rev_b10 R10: the page hands its today to the template. get_progress answers on Thu 31 Dec 2026 and the clock
    then moves to 1 Jan 2027: the head's days still read without a year, as 31 Dec's page reads them."""
    clock = {"now": datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)}
    monkeypatch.setattr(db, "utcnow", lambda: clock["now"])
    sign_in(client)
    for on, kg in (("2026-12-24", 95), ("2026-12-31", 100)):
        assert "error" not in services.log_lifts(only_user().id, {"date": on, "sets": [
            {"exercise": "Back Squat", "weight_kg": kg, "reps": 5}]}, "claude")
    real = services.get_progress

    def then_new_year(*args, **kw):
        out = real(*args, **kw)
        clock["now"] = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
        return out
    monkeypatch.setattr(services, "get_progress", then_new_year)
    page = client.get("/progress/back-squat").text
    assert [t[5] for t in lift_tiles(page)] == [None, "Thu 31 Dec", "last trained Thu 31 Dec"]
    assert [line for line, _ in lift_lines(page, "Sessions")] == [
        f"Thu 31 Dec: estimated max 116.7{NB}kg", f"Thu 24 Dec: estimated max 110.8{NB}kg"]
    assert "2026" not in lift_main(page).text()


def test_a_best_whose_previous_is_0_still_shows_up_from(client, pinned, monkeypatch):
    """rev_b10 R9: a previous of 0 is a previous, not none: the line still says "up from". The read is stood in."""
    sign_in(client)
    lift_page_state("one session only")
    real = services.get_progress

    def from_zero(uid, *args, **kw):
        out = real(uid, *args, **kw)
        bests = [{"date": "2026-11-10", "kind": "weight", "value": 101.25, "previous": 0.0}]
        return {**out, "lift": {**out["lift"], "bests": bests}} if args else out
    monkeypatch.setattr(services, "get_progress", from_zero)
    assert lift_lines(client.get("/progress/deadlift").text, "Bests") == [
        (f"Tue 10 Nov: heaviest weight 101.25{NB}kg, up from 0{NB}kg", ["/day/2026-11-10"])]


def test_the_zero_kg_check_sees_a_tiles_figure_and_unit_in_two_spans(client, pinned, monkeypatch):
    """rev_b10's note: a tile reads its figure and its unit in two spans, which main.text() joins with a plain space.
    ZERO_KG sees "0" and "kg" there too: an estimated max stood in at 0.04 kg reads "0" "kg" on the tile."""
    sign_in(client)
    lift_page_state("one session only")
    real = services.get_progress
    monkeypatch.setattr(services, "get_progress", lambda uid, *args, **kw: (lambda out: {
        **out, "lift": {**out["lift"], "current_estimated_max_kg": 0.04}} if args else out)(real(uid, *args, **kw)))
    page = client.get("/progress/deadlift").text
    main = lift_main(page)
    assert lift_tiles(page)[0][3:5] == ("0", "kg, estimated max now")
    assert ZERO_KG.search(main.text())
    assert ZERO_KG.search(f"0{NB}kg") and ZERO_KG.search("0 kg") and not ZERO_KG.search("100 kg")


# ---------------------------------------------------------------- the fix round after B15 and B16

def test_weigh_ins_imported_in_lb_read_back_in_kg_once_on_their_day_page_and_on_progress(client):
    """rev_impb, the merged tree's section 9: no web test read an imported row back through a page, so a pound
    converted twice passed every one. Weigh-ins imported in lb through import_entries: each stored kg is the pound
    converted once (lb x the service's own factor, kept at 2 dp), each day page shows get_log's own weigh-in, and
    Progress shows get_trends' own figures."""
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.update_settings(uid, {"time_zone": "Asia/Kolkata"}, "web")
    today = today_of(only_user())
    pounds = {(today - timedelta(days=n)).isoformat(): lb for n, lb in ((6, 176.4), (5, 175.8), (4, 175.2), (3, 174.6),
                                                                        (2, 174))}
    result = brought_in(uid, {"rows": [{"kind": "bodyweight", "date": d, "weight": lb} for d, lb in pounds.items()],
                              "weight_unit": "lb"})
    assert "error" not in result and result["counts"]["bodyweight"]["written"] == len(pounds), result
    factor, stored = services.imports.UNITS["weight_unit"]["lb"], []
    for on, lb in pounds.items():
        [day] = services.get_log(uid, on)["days"]
        kg = day["weigh_in"]["kg"]
        assert abs(kg - lb * factor) < 0.005, (on, lb, kg)  # converted once
        day_page = client.get(f"/day/{on}").text
        assert panel_read(day_page, "Also logged")["rows"] == {"Weigh-in": (plain(kg, "weigh_in"), {}, [])}, on
        stored.append(f"{formatting.day(on, today)}: {plain(kg, 'weigh_in')}")
    bw = services.get_trends(uid)["bodyweight"]
    page = client.get("/progress").text
    held = panel_read(page, "Body weight")
    first = formatting.day(min(pounds), today)  # 176.4 lb is 80.01 kg and 174 lb 78.93 kg
    assert (held["figure"], held["beside"]) == ("78.93 kg", f"Down 1.08 kg since {first}")
    assert held["rows"]["Weigh-ins"][:2] == expected_weigh_ins(uid) and held["rows"]["Weigh-ins"][0] == str(len(pounds))
    [last] = services.get_log(uid, max(pounds))["days"]  # the latest is as entered, so to 2 decimals
    assert held["rows"]["Weigh-ins"][1][f"Latest, {formatting.day(max(pounds), today)}"] == plain(
        last["weigh_in"]["kg"], "weigh_in") == "78.93 kg" and round(last["weigh_in"]["kg"], 2) == bw["now"]
    assert weight_drawn(page)["dots"] == stored
    on_today = panel_read(day_of(client, today.isoformat()), "Body weight")
    assert (on_today["figure"], on_today["beside"]) == (held["figure"], held["beside"])
    assert 78 < bw["now"] < 81  # kg, not lb, and not a pound converted twice


def test_each_count_on_today_and_progress_takes_its_noun_by_the_count(client, pinned):
    """The merged tree's check: never "1 lift sessions". Each count with a noun on Today and Progress, at 0, 1 and 2: the
    sessions of the last 7 days, of the week and of the 28 days, and the weigh-ins in the drawing's words. Each figure is
    get_trends' or get_days' own."""
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.update_settings(uid, {"time_zone": "Asia/Kolkata"}, "web")
    today = today_of(only_user())
    for n in (0, 1, 2):
        if n:
            assert "error" not in services.log_lifts(uid, {"date": today.isoformat(), "new_session": True, "sets": [
                {"exercise": "Back Squat", "weight_kg": 60 + n, "reps": 5}]}, "claude")
            assert "error" not in services.log_bodyweight(uid, {"kg": 80, "date": (today - timedelta(days=n)).isoformat()},
                                                          "claude")
        trends = services.get_trends(uid)
        assert trends["sessions"]["this_week"] == n and services.get_days(uid)["lift_sessions_28d"] == n
        sessions = f"{n} lift session" if n == 1 else f"{n} lift sessions"
        day, progress = client.get(f"/day/{today.isoformat()}").text, client.get("/progress").text
        if not n:  # nobody spoke of it: not drawn, and never a 0
            assert reader().panels(progress) == [] and "lift session" not in day + progress
            continue
        training = panel_read(progress, "Last 28 days")
        assert training["beside"] == sessions and training["rows"]["Lift sessions a week"][1] == {"Last 7 days": sessions}
        assert weeks_said(progress)[0] == f"{formatting.day(today, today)} {sessions}, 0 min cardio"
        assert week_days(day)[-1][1] == f"{formatting.day(today, today)}, today: lift session."
        for page in (day, progress):
            drawn = weight_drawn(page)
            if n == 1:
                assert drawn is None and panel_read(page, "Body weight")["lines"] == [ONE_WEIGHT]
            else:
                assert ". 2 weigh-ins from " in drawn["name"] and len(drawn["dots"]) == 2


# ---------------------------------------------------------------- macros-and-asking.md: the pages (P4)

def macro_day(client, entries: list[dict], settings: dict | None = None) -> tuple[int, list, str]:
    """A signed-in person's day with these entries logged by the assistant: their id, the ids, the day's page."""
    sign_in(client)
    uid = only_user().id
    if settings:
        assert "error" not in services.update_settings(uid, settings, "web")
    logged = services.log_food(uid, {"entries": entries}, "claude")
    assert "error" not in logged, logged
    return uid, logged["ids"], day_of(client, today_of(only_user()).isoformat())


def day_macros_of(uid: int) -> dict:
    return services.get_log(uid, today_of(only_user()).isoformat(), 1)["days"][0]["food"]["macros"]


STATED = {"macros_estimated": False}


SO_FAR = "So far: some of the food has no protein, carbs or fat logged."


def test_a_macro_not_logged_says_so_and_a_real_zero_shows_0_g(client):
    uid, _, page = macro_day(client, [
        {"description": "Black coffee", "kcal": 5, "protein_g": 0, "carbs_g": 0, "fat_g": 0, **STATED},
        {"description": "Rice", "kcal": 300, "carbs_g": 65.5, **STATED},
        {"description": "Tea", "kcal": 40}])
    assert [line[3] for line in eaten_lines(page)] == [
        "Protein 0 g, carbs 0 g, fat 0 g. You said.", "Protein not logged, carbs 65.5 g, fat not logged. You said.",
        "Protein, carbs and fat not logged. You said."]
    day = day_macros_of(uid)
    assert (day["protein"]["g"], day["carbs"]["g"], day["fat"]["g"]) == (0, 65.5, 0)
    food = eaten_of(page)
    assert food["macros"] == {"Protein": "0 g", "Carbs": "65.5 g", "Fat": "0 g"}
    assert food["below"] == [SO_FAR]


def test_a_day_with_no_macro_and_no_goal_draws_no_macro(client, fed):
    page = day_of(client, fed["today"])
    assert [line[3] for line in eaten_lines(page)] == ["You said.", "2 rotis. Saved food.", "1. Estimate."]
    assert eaten_of(page)["macros"] == {} and eaten_of(page)["below"] == []


def test_a_macro_no_entry_holds_reads_not_logged_and_a_goal_shows_what_is_left(client):
    uid, _, page = macro_day(client, [{"description": "Paneer", "kcal": 300, "protein_g": 92, **STATED},
                                      {"description": "Tea", "kcal": 40}],
                             {"protein_target_g": 150, "carbs_target_g": 80, "fat_target_g": 50})
    day = day_macros_of(uid)
    assert (day["protein"]["left_g"], day["carbs"]["g"], day["fat"]["left_g"]) == (58, None, 50)
    food = eaten_of(page)
    assert food["macros"] == {"Protein 92 of 150 g": "58 g left", "Carbs 80 g goal": "Not logged", "Fat 50 g goal": "Not logged"}
    assert food["below"] == [SO_FAR]
    said = " ".join(board().text(part) for part in food_parts(page))
    assert not re.search(r"\b0 g", said) and "Not logged" in said


def test_over_a_macro_goal_the_row_says_over(client):
    _, _, page = macro_day(client, [{"description": "Whey", "kcal": 400, "protein_g": 62.5, **STATED}],
                           {"protein_target_g": 50})
    assert eaten_of(page)["macros"] == {"Protein 62.5 of 50 g": "12.5 g over", "Carbs": "Not logged", "Fat": "Not logged"}
    assert "-12" not in " ".join(board().text(part) for part in food_parts(page))


def test_an_estimate_shows_its_portion_on_its_line_and_its_macros_marked(client):
    _, [dal], page = macro_day(client, [{"description": "Dal", "kcal": 350, "estimated": True, "portion": "a big bowl",
                                         "protein_g": 18, "carbs_g": 40, "fat_g": 12.5}])
    assert [line[1:] for line in eaten_lines(page)] == [
        ("Dal", "350 kcal", "a big bowl. Estimate: protein 18 g, carbs 40 g, fat 12.5 g. Estimate.")]
    assert actions_of(board().foods(page)[0]["row"])[0] == ("Confirm", f"/entries/food_entry/{dal}/confirm")


def test_a_saved_foods_portion_follows_its_servings(client):
    sign_in(client)
    uid = only_user().id
    roti = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120,
                                    "protein_g_per_serving": 3}, "claude")
    assert "error" not in services.log_food(uid, {"entries": [{"saved_food_id": roti["id"], "servings": 2,
                                                               "portion": "two thin ones"}]}, "claude")
    page = day_of(client, today_of(only_user()).isoformat())
    assert [line[1:] for line in eaten_lines(page)] == [("Roti", "240 kcal", "2 rotis, two thin ones. Protein 6 g, carbs not "
                                                         "logged, fat not logged. Saved food.")]  # Spotter's own: no mark
    assert [word for word, _ in actions_of(board().foods(page)[0]["row"])] == ["Edit", "Delete"]


@pytest.mark.parametrize("estimated", [True, False])
def test_confirm_makes_estimated_macros_the_persons(client, estimated):
    """Confirm on the line the person saw: an estimate's kcal and its macros, or a stated kcal with the assistant's
    macros (decision 4's case). The kcal is sent only for an estimate; the macros at their own values."""
    entry = {"description": "Wrap", "kcal": 520, "protein_g": 32, "carbs_g": 48, "fat_g": 18}
    if estimated:
        entry.update(estimated=True, portion="1 wrap")
    uid, [wrap], page = macro_day(client, [entry])
    portion, macros = "1 wrap. " if estimated else "", "protein 32 g, carbs 48 g, fat 18 g"
    source = "Estimate" if estimated else "You said"
    [seen] = board().foods(page)
    assert (seen["kcal"], seen["small"]) == ("520 kcal", f"{portion}Estimate: {macros}. {source}.")
    assert actions_of(seen["row"])[0] == ("Confirm", f"/entries/food_entry/{wrap}/confirm")
    r = post_as_drawn(client, f"/entries/food_entry/{wrap}/confirm")
    assert r.status_code == 303 and r.headers["location"].endswith("?saved=confirmed")
    [row] = rows(FoodEntry, uid)
    assert (row.kcal, row.source, row.protein_g, row.carbs_g, row.fat_g, row.macros_estimated) == \
        (520, "you_said", 32, 48, 18, False)
    [seen] = board().foods(day_of(client, today_of(only_user()).isoformat()))
    assert (seen["kcal"], seen["small"]) == ("520 kcal", f"{portion}P{macros[1:]}. You said.")
    assert [word for word, _ in actions_of(seen["row"])] == ["Edit", "Delete"]


def test_confirm_on_a_saved_foods_entry_changes_nothing(client):
    sign_in(client)
    uid = only_user().id
    roti = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120,
                                    "protein_g_per_serving": 3}, "claude")
    [entry] = services.log_food(uid, {"entries": [{"saved_food_id": roti["id"], "servings": 2}]}, "claude")["ids"]
    r = post_as_drawn(client, f"/entries/food_entry/{entry}/confirm")
    assert r.headers["location"].endswith("?saved=unchanged")
    [row] = rows(FoodEntry, uid)
    assert (row.source, row.saved_food_id, row.macros_estimated) == ("saved_food", roti["id"], False)


def test_the_food_edit_form_draws_the_portion_and_the_macros_as_stored(client):
    _, [dal], _ = macro_day(client, [{"description": "Dal", "kcal": 350, "estimated": True, "portion": "a big bowl",
                                      "protein_g": 18, "carbs_g": 40.5}])
    page = client.get(f"/entries/food_entry/{dal}/edit").text
    labels = re.findall(r'<label for="(edit-[^"]+)">([^<]+)</label>', page)
    assert labels == [("edit-description", "Food"), ("edit-kcal", "Calories (kcal)"), ("edit-meal", "Meal"),
                      ("edit-portion", "How much you had"), ("edit-protein_g", "Protein (g)"),
                      ("edit-carbs_g", "Carbs (g)"), ("edit-fat_g", "Fat (g)"), ("edit-notes", "Notes"),
                      ("edit-date", "Date")]
    assert 'name="portion" value="a big bowl" maxlength="64"' in page
    assert 'name="protein_g" value="18" inputmode="decimal"' in page
    assert 'name="carbs_g" value="40.5" inputmode="decimal"' in page
    assert '<input id="edit-fat_g" name="fat_g" inputmode="decimal" autocomplete="off">' in page  # not logged: empty
    assert "The protein, carbs and fat are an estimate." in page


def edit_form_as_drawn(client, kind: str, entry_id: int) -> dict:
    """An edit form's fields as the page drew them: each input's value and each select's chosen option."""
    page = client.get(f"/entries/{kind}/{entry_id}/edit").text
    form = re.search(r'<form class="stack" method="post"[^>]*>(.*?)</form>', page, re.S).group(1)
    fields = {}
    for tag in re.findall(r"<input [^>]*>", form):
        name = re.search(r'name="([^"]+)"', tag).group(1)
        value = re.search(r' value="([^"]*)"', tag)
        fields[name] = html.unescape(value.group(1)) if value else ""
    for name, options in re.findall(r'<select [^>]*name="([^"]+)"[^>]*>(.*?)</select>', form, re.S):
        chosen = re.search(r'<option value="([^"]*)" selected>', options)
        fields[name] = chosen.group(1) if chosen else ""
    return fields


def test_a_food_edit_posted_as_drawn_writes_nothing_and_keeps_the_estimate_mark(client):
    uid, [dal], _ = macro_day(client, [{"description": "Dal", "kcal": 350, "estimated": True, "portion": "a bowl",
                                        "protein_g": 18.5, "carbs_g": 40}])
    drawn = edit_form_as_drawn(client, "food_entry", dal)
    r = client.post(f"/entries/food_entry/{dal}/edit", data=drawn)
    assert r.status_code == 303 and r.headers["location"].endswith("?saved=unchanged")
    [row] = rows(FoodEntry, uid)
    assert (row.protein_g, row.carbs_g, row.fat_g, row.macros_estimated, row.source) == \
        (18.5, 40, None, True, "claude_estimate")


def test_a_macro_edited_on_the_page_becomes_the_persons_and_an_emptied_one_is_cleared(client):
    uid, [dal], _ = macro_day(client, [{"description": "Dal", "kcal": 350, "estimated": True, "portion": "a bowl",
                                        "protein_g": 18, "carbs_g": 40}])
    drawn = edit_form_as_drawn(client, "food_entry", dal)
    r = client.post(f"/entries/food_entry/{dal}/edit", data={**drawn, "protein_g": "21", "carbs_g": "",
                                                             "portion": "two bowls"})
    assert r.status_code == 303 and r.headers["location"].endswith(f"?saved=food_entry:{dal}:2")
    [row] = rows(FoodEntry, uid)
    # Through edit_entry: the macros are the person's now; the kcal, left alone, stays the estimate it was.
    assert (row.protein_g, row.carbs_g, row.macros_estimated, row.portion, row.kcal, row.source) == \
        (21, None, False, "two bowls", 350, "claude_estimate")


def test_one_macro_changed_on_the_page_sends_every_one_held_so_all_become_the_persons(client, monkeypatch):
    """One mark covers the three, and edit_entry flips it only when every macro held is sent: the person saw them all
    on the form, so the page sends the others at the values it showed."""
    uid, [dal], _ = macro_day(client, [{"description": "Dal", "kcal": 350, "estimated": True, "portion": "a bowl",
                                        "protein_g": 18, "carbs_g": 40.5, "fat_g": 12}])
    sent = []
    real = services.edit_entry
    monkeypatch.setattr(services, "edit_entry", lambda *a, **k: sent.append(a[3]) or real(*a, **k))
    drawn = edit_form_as_drawn(client, "food_entry", dal)
    r = client.post(f"/entries/food_entry/{dal}/edit", data={**drawn, "protein_g": "21"})
    assert r.status_code == 303 and sent == [{"revision": 1, "protein_g": "21", "carbs_g": "40.5", "fat_g": "12"}]
    [row] = rows(FoodEntry, uid)
    assert (row.protein_g, row.carbs_g, row.fat_g, row.macros_estimated, row.source) ==         (21, 40.5, 12, False, "claude_estimate")
    r = client.post(f"/entries/food_entry/{dal}/edit", data={**edit_form_as_drawn(client, "food_entry", dal),
                                                             "description": "Dal tadka"})
    assert r.status_code == 303 and sent[-1] == {"revision": 2, "description": "Dal tadka"}  # no macro changed: none sent


def test_a_food_edit_from_a_page_without_the_macro_fields_leaves_them(client):
    uid, [dal], _ = macro_day(client, [{"description": "Dal", "kcal": 350, "protein_g": 18, **STATED}])
    r = post_as_drawn(client, f"/entries/food_entry/{dal}/edit", description="Dal tadka", kcal="350", meal="lunch",
             date=today_of(only_user()).isoformat())
    assert r.status_code == 303
    [row] = rows(FoodEntry, uid)
    assert (row.description, row.protein_g, row.macros_estimated) == ("Dal tadka", 18, False)


@pytest.mark.parametrize("field, value, says", [
    ("protein_g", "2000", "Give the protein in grams as a plain number, from 0 to 1,250, or leave it empty."),
    ("fat_g", "556", "Give the fat in grams as a plain number, from 0 to 555, or leave it empty."),
    ("carbs_g", "lots", "Give the carbs in grams as a plain number, from 0 to 1,250, or leave it empty."),
])
def test_a_refused_macro_edit_says_why_beside_its_field(client, field, value, says):
    uid, [dal], _ = macro_day(client, [{"description": "Dal", "kcal": 350, "protein_g": 18, **STATED}])
    drawn = edit_form_as_drawn(client, "food_entry", dal)
    r = client.post(f"/entries/food_entry/{dal}/edit", data={**drawn, field: value})
    assert r.status_code == 400
    box = re.search(rf'<p class="error" id="edit-{field}-error">([^<]*)</p>', r.text)
    assert box and box.group(1) == says and f'name="{field}" value="{value}"' in r.text
    [row] = rows(FoodEntry, uid)
    assert (row.protein_g, row.carbs_g, row.fat_g) == (18, None, None)


def test_the_add_food_form_logs_the_portion_and_the_persons_own_macros(client):
    sign_in(client)
    on = today_of(only_user()).isoformat()
    r = post(client, f"/day/{on}/food", description="Wrap", kcal="520", meal="lunch", portion="1 wrap",
             protein_g="32", carbs_g="48.5", fat_g="")
    assert r.status_code == 303
    [row] = rows(FoodEntry, only_user().id)
    assert (row.source, row.portion, row.protein_g, row.carbs_g, row.fat_g, row.macros_estimated) == \
        ("you_said", "1 wrap", 32, 48.5, None, False)


def test_the_add_food_form_with_no_macro_logs_none(client):
    sign_in(client)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/food", description="Tea", kcal="40", portion="",
             protein_g="", carbs_g="", fat_g="")
    assert r.status_code == 303
    [row] = rows(FoodEntry, only_user().id)
    assert (row.portion, row.protein_g, row.carbs_g, row.fat_g, row.macros_estimated) == (None, None, None, None,
                                                                                            None)


def test_a_refused_macro_in_the_add_food_form_says_why_and_keeps_what_was_typed(client):
    sign_in(client)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/food", description="Whey", kcal="400",
             portion="1 scoop", protein_g="1300")
    assert r.status_code == 400 and rows(FoodEntry, only_user().id) == []
    out = foldout_of(r.text)
    box = re.search(r'<p class="error" id="food-protein_g-error">([^<]*)</p>', out)
    assert box and box.group(1) == "Give the protein in grams as a plain number, from 0 to 1,250, or leave it empty."
    assert 'name="protein_g" value="1300"' in out and 'name="portion" value="1 scoop"' in out


# ---------------------------------------------------------------- Foods: macros a serving, a saved meal

def saved_meal(uid: int) -> tuple[dict, dict]:
    """A Roti with protein a serving, and a meal of 2 rotis and the person's own dal."""
    roti = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120,
                                    "protein_g_per_serving": 3, "carbs_g_per_serving": 18,
                                    "fat_g_per_serving": 0.5}, "claude")
    meal = services.save_food(uid, {"name": "Usual lunch", "items": [
        {"saved_food_id": roti["id"], "servings": 2},
        {"description": "Dal", "kcal": 180, "protein_g": 9, "carbs_g": 20, "fat_g": 6}]}, "claude")
    assert "error" not in roti and "error" not in meal, (roti, meal)
    return roti, meal


def foods_row(page: str, name: str) -> str:
    return re.search(rf'<tr>\s*<td class="lead">{re.escape(name)}(.*?)</tr>', page, re.S).group(1)


def test_foods_shows_each_macro_a_serving_in_its_column_and_a_blank_for_none(client):
    sign_in(client)
    uid = only_user().id
    services.save_food(uid, {"name": "Tea", "serving_label": "1 cup", "kcal_per_serving": 40}, "claude")
    services.save_food(uid, {"name": "Egg", "serving_label": "1 egg", "kcal_per_serving": 78,
                             "protein_g_per_serving": 6.3, "fat_g_per_serving": 0}, "claude")
    page = client.get("/foods").text
    heads = re.findall(r'<th scope="col"(?: class="num")?>([^<]*)</th>', page)
    assert heads == ["Food", "Serving", "kcal", "Times logged", "Protein (g)", "Fat (g)"]  # no carbs on any food
    cells = lambda name: re.findall(r'<td class="num" data-label="([^"]+)">([^<]*)</td>', foods_row(page, name))  # noqa
    assert cells("Egg")[2:] == [("Protein (g)", "6.3"), ("Fat (g)", "0")]  # a real 0 shows as 0
    assert cells("Tea")[2:] == [("Protein (g)", ""), ("Fat (g)", "")]  # none: blank, never 0


def test_foods_with_no_macro_on_any_food_draws_no_macro_column(client, fed):
    page = client.get("/foods").text
    assert "Protein (g)" not in page and "Carbs (g)" not in page and "Fat (g)" not in page


def test_a_saved_meal_lists_its_foods_and_offers_no_edit(client):
    sign_in(client)
    roti, meal = saved_meal(only_user().id)
    page = client.get("/foods").text
    row = foods_row(page, "Usual lunch")
    foods = re.search(r'<ul class="meal-foods" aria-label="Foods in Usual lunch">(.*?)</ul>', row).group(1)
    assert [html.unescape(f) for f in re.findall(r"<li>([^<]*)</li>", foods)] == [
        "Roti, 240 kcal, 2 servings", "Dal, 180 kcal"]
    assert re.findall(r'<td class="num" data-label="([^"]+)">([^<]*)</td>', row) == [
        ("kcal", "420"), ("Times logged", "0"), ("Protein (g)", "15"), ("Carbs (g)", "56"), ("Fat (g)", "7")]
    assert f'href="/foods/{meal["id"]}/edit"' not in page and f'action="/foods/{meal["id"]}/delete"' in row
    assert f'href="/foods/{roti["id"]}/edit"' in page  # a plain food keeps its Edit


def test_a_saved_meals_edit_page_and_a_crafted_edit_change_nothing(client):
    sign_in(client)
    uid = only_user().id
    _, meal = saved_meal(uid)
    before = [f for f in rows(SavedFood, uid) if f.id == meal["id"]][0].items
    page = client.get(f"/foods/{meal['id']}/edit")
    assert page.status_code == 200 and "A saved meal's numbers come from its foods" in html.unescape(page.text)
    assert 'name="kcal_per_serving"' not in page.text
    r = post_as_drawn(client, f"/foods/{meal['id']}/edit", serving_label="1 plate", kcal_per_serving="500")
    assert r.status_code == 409
    [after] = [f for f in rows(SavedFood, uid) if f.id == meal["id"]]
    assert (after.items, after.kcal_per_serving, after.serving_label) == (before, 420, "1 meal")


def test_saving_a_meals_name_from_the_fold_out_is_refused_and_keeps_the_meal(client):
    sign_in(client)
    uid = only_user().id
    _, meal = saved_meal(uid)
    r = post(client, "/foods", name=" usual  LUNCH ", serving_label="1 plate", kcal_per_serving="500")
    assert r.status_code == 400
    box = re.search(r'<p class="error" id="food-name-error">([^<]*)</p>', r.text)
    assert box and box.group(1) == web.MEAL_NAME_TAKEN
    assert 'value="1 plate"' in r.text and '<details class="add" id="save-food" open>' in r.text
    [after] = [f for f in rows(SavedFood, uid) if f.id == meal["id"]]
    assert after.items is not None and after.kcal_per_serving == 420


@pytest.mark.parametrize("where", ["edit page", "fold-out"])
def test_a_plain_foods_save_from_the_page_keeps_its_macros(client, where):
    sign_in(client)
    uid = only_user().id
    roti, _ = saved_meal(uid)
    if where == "edit page":
        r = post_as_drawn(client, f"/foods/{roti['id']}/edit", serving_label="1 roti", kcal_per_serving="110",
                 grams_per_serving="40")
    else:
        r = post(client, "/foods", name="Roti", serving_label="1 roti", kcal_per_serving="110", grams_per_serving="40")
    assert r.status_code == 303
    [food] = [f for f in rows(SavedFood, uid) if f.id == roti["id"]]
    assert (food.kcal_per_serving, food.grams_per_serving, food.protein_g_per_serving, food.carbs_g_per_serving,
            food.fat_g_per_serving, food.items) == (110, 40, 3, 18, 0.5, None)


# ---------------------------------------------------------------- Settings: the three daily goals

def test_settings_sets_the_three_daily_goals_beside_the_calories(client):
    sign_in(client)
    r = post(client, "/settings/targets", calorie_target_kcal="2200", protein_target_g="150", carbs_target_g="250",
             fat_target_g="70", target_sessions_per_week="", target_cardio_minutes_per_week="")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/goals?saved=targets#top"
    user = only_user()
    assert (user.calorie_target_kcal, user.protein_target_g, user.carbs_target_g, user.fat_target_g) == \
        (2200, 150, 250, 70)
    page = client.get(r.headers["location"]).text
    for field, value in (("protein_target_g", "150"), ("carbs_target_g", "250"), ("fat_target_g", "70")):
        assert f'name="{field}" value="{value}"' in page


def test_settings_clears_a_daily_goal_and_a_post_without_the_fields_leaves_them(client):
    sign_in(client)
    uid = only_user().id
    services.update_settings(uid, {"protein_target_g": 150, "fat_target_g": 70}, "web")
    post(client, "/settings/targets", calorie_target_kcal="", target_sessions_per_week="",
         target_cardio_minutes_per_week="")  # a page drawn before the goals: they stay
    assert (only_user().protein_target_g, only_user().fat_target_g) == (150, 70)
    post(client, "/settings/targets", calorie_target_kcal="", protein_target_g="", carbs_target_g="", fat_target_g="70",
         target_sessions_per_week="", target_cardio_minutes_per_week="")
    assert (only_user().protein_target_g, only_user().fat_target_g) == (None, 70)


@pytest.mark.parametrize("field, value, says", [
    ("protein_target_g", "2501", "Give the protein as a whole number of grams with no comma, from 1 to 2,500 g, or "
                                 "leave it empty."),
    ("carbs_target_g", "0", "Give the carbs as a whole number of grams with no comma, from 1 to 2,500 g, or leave it "
                            "empty."),
    ("fat_target_g", "70.5", "Give the fat as a whole number of grams with no comma, from 1 to 1,111 g, or leave it "
                             "empty."),
    ("fat_target_g", "1,000", "Give the fat as a whole number of grams with no comma, from 1 to 1,111 g, or leave it "
                              "empty."),
])
def test_a_refused_daily_goal_says_why_beside_the_field(client, field, value, says):
    sign_in(client)
    r = post(client, "/settings/targets", **{field: value})
    assert r.status_code == 400
    box = re.search(rf'<p class="error" id="{field}-error">([^<]*)</p>', r.text)
    assert box and box.group(1) == says and f'name="{field}" value="{value}"' in r.text
    assert getattr(only_user(), field) is None


def test_a_portion_over_its_limit_says_why_and_the_new_page_lines_keep_the_text_rules(client):
    """A crafted post past the input's maxlength is refused beside its field in the page's words. Every line P4 added
    that no other test reads through the text rules passes them: the portion's and the macros' field lines, the meal
    lines on Foods, and the daily goals' lines on Settings."""
    sign_in(client)
    long = "x" * (rules.TEXT_LIMITS["portion"] + 1)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/food", description="Rice", kcal="200", portion=long)
    assert r.status_code == 400 and rows(FoodEntry, only_user().id) == []
    box = re.search(r'<p class="error" id="food-portion-error">([^<]*)</p>', foldout_of(r.text))
    assert box and box.group(1) == web.FIELD_HELP[("food_entry", "portion")] == \
        "Say how much you had in up to 64 characters, or leave it empty."
    _, meal = saved_meal(only_user().id)
    message = html.unescape(client.get(f"/foods/{meal['id']}/edit").text)
    lines = [web.FIELD_HELP[("food_entry", f)] for f in ("portion", *rules.MACROS)] + [web.MEAL_NAME_TAKEN] + \
        [web.TARGET_ERROR_WORDS[("invalid_field", f"{m}_target_g")] for m in ("protein", "carbs", "fat")] + \
        ["Changed through your assistant", "A saved meal's numbers come from its foods, so it is not edited here.",
         "Ask your assistant to change the meal, or go back to Foods.", "Protein, carbs and fat not logged",
         "The protein, carbs and fat are an estimate. If you change one, all become numbers you said."]
    assert all(line in message for line in lines[8:11])
    for line in lines:
        assert tr.check(line, tr.PAGE) == [], line
