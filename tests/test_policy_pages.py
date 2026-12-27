"""The three policy pages, the footer on every page, and the words of the sign-up (contract consent-and-policy.md, K4).

/privacy, /health-data and /terms are appendices A to C of the contract, word for word: who runs Spotter from
OPERATOR_NAME, OPERATOR_CITY and OPERATOR_STATE, the address from CONTACT_EMAIL, the date from consent.POLICY_DATE,
each retention number from its constant. Until all four settings are set, each answers the not-set-up page, 503.
The tests read the appendices from the contract itself, so a page and its fixed text cannot drift apart.
"""

import re
from datetime import timedelta

import pytest
from starlette.testclient import TestClient

from app import calllog, config, db, formatting, links, shapes, web
from app.main import create_app
from app.models import User
from app.services import common, consent, owner as owner_service

from . import test_page_rules as pr, test_pages_text as pt, text_rules as tr
from .conftest import settings
from .test_web import (  # noqa: F401 - fixtures
    CONTACT, SITE, WEB, client, plain_words, seam, sign_in, web_client,
)

# The four settings the pages need (decision 20), made up: the live values are only in the host's settings.
FILLED = {"operator_name": "Asha Example", "operator_city": "Testpur", "operator_state": "Teststate",
          "contact_email": CONTACT}
NO_WEB = {"workos_client_id": None, "workos_api_key": None}
POLICY_PATHS = {"/privacy": "A", "/health-data": "B", "/terms": "C"}
CONTRACT = config.ROOT / "docs" / "contracts" / "consent-and-policy.md"
LIVE_ADDRESS = re.compile(r"\badmin@\S+?\.com\b")
FOOTER = [(links.REPOSITORY, "Source code"), ("/privacy", "Privacy"),
          ("/health-data", "Consumer health data privacy policy"), ("/privacy#nevada", "Nevada health data"),
          ("/terms", "Terms"), (f"mailto:{CONTACT}", "Contact")]


def appendix(letter: str) -> str:
    """One appendix of the contract, from its heading to the next."""
    text = CONTRACT.read_text(encoding="utf-8")
    start = text.index(f"## Appendix {letter}.")
    end = text.find("\n## Appendix ", start + 1)
    return text[start:end if end != -1 else len(text)]


def drawn_date() -> str:
    """POLICY_DATE in the pages' long date form: "Fri 4 Dec 2026"."""
    day = consent.POLICY_DATE
    return f"{formatting.day(day, day)} {day.year}"


def fixed_words(letter: str) -> str:
    """An appendix's text as a person reads the page: its title and every line under it, the markdown marks gone, each
    fill-in filled from FILLED and the date, and the live address the set one."""
    body = appendix(letter).split("\n", 1)[1]
    lines = []
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        line = re.sub(r"^#{3,4} ", "", line)
        line = re.sub(r"^- ", "", line).replace("**", "")
        line = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", line)
        lines.append(line)
    text = " ".join(lines)
    for mark, value in (("[FULL NAME]", FILLED["operator_name"]), ("[CITY]", FILLED["operator_city"]),
                        ("[STATE]", FILLED["operator_state"]), ("[DATE]", drawn_date())):
        text = text.replace(mark, value)
    return LIVE_ADDRESS.sub(CONTACT, text)


def main_of(page: str) -> str:
    """The page's main, a time element read as inline text, as the date in a sentence is."""
    main = page[page.index("<main"):page.index("</main>") + len("</main>")]
    return re.sub(r"</?time(?: [^>]*)?>", "", main)


@pytest.fixture
def filled(web_client) -> TestClient:
    return web_client(**FILLED)


# ---------------------------------------------------------------- the routes

@pytest.mark.parametrize("arm", ["web on", "web off"])
@pytest.mark.parametrize("path", sorted(POLICY_PATHS))
def test_each_policy_page_answers_in_both_arms_signed_out_with_no_cookie(web_client, arm, path):
    client = web_client(**FILLED, **(NO_WEB if arm == "web off" else {}))
    r = client.get(path)
    assert r.status_code == 200 and "set-cookie" not in r.headers
    assert r.headers["content-type"].startswith("text/html")
    head = client.head(path)
    assert head.status_code == 200 and head.content == b""


@pytest.mark.parametrize("missing", sorted(FILLED))
@pytest.mark.parametrize("path", sorted(POLICY_PATHS))
def test_each_page_is_the_not_set_up_page_until_all_four_settings_are_set(web_client, path, missing):
    r = web_client(**{**FILLED, missing: None}).get(path)
    assert r.status_code == 503
    words = plain_words(main_of(r.text))
    assert words == ("Not set up yet Sign-in on the web is not set up on this server yet. "
                     "OPERATOR_NAME, OPERATOR_CITY, OPERATOR_STATE and CONTACT_EMAIL must be set. Home Sign in")
    for value in FILLED.values():
        assert value not in r.text.replace(f"mailto:{CONTACT}", "")  # the footer's Contact keeps its address


def test_the_reason_names_settings_only():
    assert settings(**FILLED).policy_problem is None
    assert settings().policy_problem == "OPERATOR_NAME, OPERATOR_CITY, OPERATOR_STATE and CONTACT_EMAIL must be set."


def test_the_three_settings_load_from_the_environment_and_are_not_secrets():
    loaded = config.load_settings({"DATABASE_URL": "sqlite://", "OPERATOR_NAME": " Asha Example ",
                                   "OPERATOR_CITY": "Testpur", "OPERATOR_STATE": "Teststate"})
    assert (loaded.operator_name, loaded.operator_city, loaded.operator_state) == ("Asha Example", "Testpur",
                                                                                  "Teststate")
    assert "Asha Example" in repr(loaded)
    blank = config.load_settings({"DATABASE_URL": "sqlite://", "OPERATOR_NAME": "  "})
    assert (blank.operator_name, blank.operator_city, blank.operator_state) == (None, None, None)


# ---------------------------------------------------------------- word for word

@pytest.mark.parametrize("path", sorted(POLICY_PATHS))
def test_each_page_is_its_appendix_word_for_word(filled, path):
    page = filled.get(path).text
    assert plain_words(main_of(page)) == fixed_words(POLICY_PATHS[path])


@pytest.mark.parametrize("path", sorted(POLICY_PATHS))
def test_each_link_of_the_appendix_is_a_link_on_the_page(filled, path):
    main = main_of(filled.get(path).text)
    wanted = re.findall(r"\[([^\]]+)\]\(([^)]+)\)", appendix(POLICY_PATHS[path]))
    for words, href in wanted:
        assert f'href="{href}">{words}</a>' in main, (words, href)
    drawn = re.findall(r'<a\b[^>]*href="([^"]*)"[^>]*>([^<]*)</a>', main)
    mail = [(f"mailto:{CONTACT}", CONTACT)] * len(LIVE_ADDRESS.findall(appendix(POLICY_PATHS[path])))
    assert sorted(drawn) == sorted([(href, words) for words, href in wanted] + mail)


@pytest.mark.parametrize("path", sorted(POLICY_PATHS))
def test_no_fill_in_mark_is_left_and_no_live_address_is_typed(filled, path):
    page = filled.get(path).text
    assert "[" not in plain_words(main_of(page)) and "]" not in plain_words(main_of(page))
    assert not LIVE_ADDRESS.search(page)
    source = (web.HERE / "templates" / f"{path.strip('/').replace('-', '_')}.html").read_text(encoding="utf-8")
    assert not LIVE_ADDRESS.search(source) and "[DATE]" not in source and "[FULL NAME]" not in source


@pytest.mark.parametrize("path, count", [("/privacy", 2), ("/terms", 1), ("/health-data", 0)])
def test_each_date_is_the_policy_date(filled, path, count):
    """Each [DATE] of the appendix, a time element holding consent.POLICY_DATE in the pages' long date form."""
    page = filled.get(path).text
    times = re.findall(r'<time datetime="([^"]*)">([^<]*)</time>', page)
    assert times == [(consent.POLICY_DATE.isoformat(), drawn_date())] * count
    assert appendix(POLICY_PATHS[path]).count("[DATE]") == count


def test_the_long_date_form_is_the_old_privacy_pages():
    assert drawn_date() == f"{formatting.day(consent.POLICY_DATE, consent.POLICY_DATE)} {consent.POLICY_DATE.year}"
    assert re.fullmatch(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{1,2} [A-Z][a-z]{2} \d{4}", drawn_date())


@pytest.mark.parametrize("name", ["privacy.html", "health_data.html"])
def test_a_list_of_health_data_names_each_thing_a_person_can_say_of_a_day(name):
    page = (config.ROOT / "app" / "templates" / name).read_text(encoding="utf-8")
    [said] = re.findall(r"What you say of a day: ([^.]*)[.]", page)
    named = re.split(r",? or |, ", said)
    assert len(named) == sum(len(kind.states) for kind in shapes.of(shapes.DAY)), named
    assert "a workout you give no details of" in named


@pytest.mark.parametrize("name", ["privacy.html", "health_data.html"])
def test_a_list_of_health_data_names_each_detail_a_person_can_say(name):
    page = (config.ROOT / "app" / "templates" / name).read_text(encoding="utf-8")
    [said] = re.findall(r"What you say of a set, a workout, cardio or a climb: ([^.]*)[.]", page)
    assert [row.name for row in shapes.DETAILS if row.of != ("climb",) and row.label.lower() not in said] == []
    assert "or a climb: " in page and "style" in said  # a climb's name is what the sentence starts with


@pytest.mark.parametrize("name", ["privacy.html", "health_data.html"])
def test_a_list_of_health_data_names_each_kind_of_event_and_each_number_a_person_can_give(name):
    page = (config.ROOT / "app" / "templates" / name).read_text(encoding="utf-8")
    [happened] = re.findall(r"What you say happened: ([^.]*)[.] Scores", page)
    [given] = re.findall(r"Scores for ([^.]*)[.]", page)
    # In the page's words, one for each row: a row more in the list wants its word here and on the pages.
    events = {"ill": "an illness", "away": "a trip", "race": "a race", "block": "a training block",
              "routine": "a change in your days"}
    numbers = {"energy": "energy", "mood": "mood", "hunger": "hunger", "sleep-quality": "how well you slept",
               "test": "tests you name"}
    assert {kind.name for kind in shapes.of(shapes.EVENT)} == set(events)
    assert {kind.name for kind in shapes.of(shapes.NUMBER)} == set(numbers)
    assert re.split(r", | or ", happened) == list(events.values())
    assert [word for word in numbers.values() if word not in given] == []


def test_the_nevada_heading_carries_its_id(filled):
    page = filled.get("/privacy").text
    assert re.findall(r'<h2 id="nevada">([^<]*)</h2>', page) == ["If you live in Nevada"]
    assert page.count('id="nevada"') == 1


# ---------------------------------------------------------------- the numbers

NUMBER_CONSTANTS = {"call_log_days": calllog.CALL_LOG_DAYS, "versions_kept": common.VERSIONS_KEPT,
                    "version_days": calllog.VERSION_DAYS, "key_hours": calllog.KEY_HOURS,
                    "feedback_days": calllog.FEEDBACK_DAYS, "session_days": web.SESSION_DAYS}


def test_each_number_is_its_constant():
    assert web.POLICY_NUMBERS == NUMBER_CONSTANTS


@pytest.mark.parametrize("key", sorted(NUMBER_CONSTANTS))
def test_each_number_on_the_pages_follows_its_constant(filled, monkeypatch, key):
    """Each number drawn where its constant is used, and nowhere else: a changed constant changes the page."""
    used = {path: len(re.findall(rf"\bnumbers\.{key}\b", (web.HERE / "templates" / name).read_text(encoding="utf-8")))
            for path, name in (("/privacy", "privacy.html"), ("/health-data", "health_data.html"),
                               ("/terms", "terms.html"))}
    assert sum(used.values()) >= 1
    monkeypatch.setitem(web.POLICY_NUMBERS, key, 987)
    for path, times in used.items():
        assert plain_words(main_of(filled.get(path).text)).count("987") == times, path


@pytest.mark.parametrize("name", ["privacy.html", "health_data.html", "terms.html"])
def test_no_template_types_a_retention_number(name):
    source = (web.HERE / "templates" / name).read_text(encoding="utf-8")
    typed = re.sub(r"\{\{.*?\}\}|\{#.*?#\}|\{%.*?%\}", " ", source, flags=re.S)
    for key, value in NUMBER_CONSTANTS.items():
        assert not re.search(rf"(?<![\d,.]){value}(?![\d,.])", typed), (name, key, value)


# ---------------------------------------------------------------- the footer on every page

def footer_links(page: str) -> list[tuple[str, str]]:
    [foot] = re.findall(r'<footer class="site-foot">(.*?)</footer>', page, re.S)
    assert plain_words(foot).endswith("Spotter is an open project, run by one person.")
    return re.findall(r'<a href="([^"]*)">([^<]*)</a>', foot)


def test_the_footer_is_on_every_kind_of_page(web_client, make_user):
    client = web_client(**FILLED)
    signed_out = [client.get(path) for path in ("/", "/hi", "/privacy", "/health-data", "/terms", "/sign-in",
                                                "/no-such-page")]
    off = web_client(**FILLED, **NO_WEB)
    signed_out += [off.get("/sign-in"), off.get("/settings")]  # the not-set-up page
    sign_in(client)
    signed = [client.get(path) for path in ("/settings", "/progress", "/goals", "/foods", "/routines", "/consent",
                                            "/settings/delete", "/settings/stop-health", "/no-such-page")]
    signed.append(client.get(client.get("/today").headers["location"]))
    for r in signed_out + signed:
        assert footer_links(r.text) == FOOTER, r.url
        assert r.text.count('<footer class="site-foot">') == 1


def test_the_footer_is_on_the_suspended_and_the_marked_pages(web_client, monkeypatch):
    client = web_client(**FILLED)
    sign_in(client)
    with db.session_scope() as s:
        [user] = s.query(User).all()
        user.status = owner_service.SUSPENDED
    r = client.get("/progress")
    assert r.status_code == 403 and footer_links(r.text) == FOOTER
    with db.session_scope() as s:
        [user] = s.query(User).all()
        user.status, user.delete_started_at = "active", db.utcnow()
    r = client.get("/progress")
    assert r.status_code == 403 and web.NOT_FINISHED_YET in plain_words(r.text) and footer_links(r.text) == FOOTER


def test_the_footer_contact_is_the_issues_page_with_no_address(web_client):
    page = web_client().get("/").text
    assert footer_links(page)[-1] == (links.REPOSITORY + "/issues", "Contact")
    assert footer_links(page)[:-1] == FOOTER[:-1]


def test_the_attribution_stays_a_second_footer_after_the_site_footer():
    source = (web.HERE / "templates" / "base.html").read_text(encoding="utf-8")
    assert source.index('{% include "_footer.html" %}') < source.index('<footer class="attribution">')
    assert "{% if site_foot %}" not in source


# ---------------------------------------------------------------- the words outside the pages

def test_the_homepage_line_sits_above_sign_in_to_start_only_where_it_shows(web_client):
    line = ("Spotter uses your Google name, email and sign-in id to make and protect your account. It shows them to "
            "you and to the assistant you connect. Privacy policy.")
    out = web_client().get("/").text
    said = line.replace("the assistant you connect", "the AI you connect")  # Home's words, 2026-12-27: your AI
    hello = out[out.index('aria-labelledby="h-hello"'):out.index('aria-labelledby="h-more"')]
    assert said in plain_words(hello) and '<a class="in-line" href="/privacy">Privacy policy</a>.</p>' in hello
    line = said
    assert line not in plain_words(web_client(**NO_WEB).get("/").text)
    signed = web_client()
    sign_in(signed)
    assert line not in plain_words(signed.get("/").text)


def test_the_sign_in_page_and_its_box(web_client):
    r = web_client().get("/sign-in")
    words = plain_words(main_of(r.text))
    assert words == ("Sign in Keep me signed in on this device. Sign in with Google "
                     "Spotter uses your Google name, email and sign-in id to make and protect your account. It shows "
                     "them to you and to the assistant you connect. Privacy policy.")
    form = re.search(r"<form\b[^>]*>.*?</form>", r.text, re.S).group(0)
    assert 'method="get" action="/sign-in/go"' in form and 'name="keep" value="on"' in form
    assert "checked" not in form and "csrf_token" not in form and 'name="key"' not in form


def test_the_export_readme_starts_with_its_line():
    from app.services import export
    first = export.README.split("\n\n")[1]
    assert first == ("Your Spotter log, one CSV file per kind of record. Some records Spotter holds are not in this zip: "
                     "the Privacy page lists them, and a copy is sent on request.")


def test_a_deleted_entry_is_hidden_in_the_page_lines():
    assert web.CLAUDE_CAN_LINES["log_delete"].endswith("A deleted entry is hidden, so Undo brings it back.")
    said = [said for _, rows in web.SAY_GROUPS for said in rows if isinstance(said, tuple)]
    assert ("Bring back the lunch I deleted.", "A deleted entry is hidden, so Undo brings it back.") in said
    for path in ("templates/home.html", "templates/hi.html", "web.py"):
        assert "Nothing is erased" not in (web.HERE / path).read_text(encoding="utf-8")


def test_the_choices_page_words_are_appendix_d(web_client):
    """The three boxes, as the contract's appendix D gives them."""
    table = appendix("D")
    row = {m.group(1): m.group(2) for m in re.finditer(r"^\| ([^|]+) \| (.+) \|$", table, re.M)}
    box_1 = row["The first sign-in, box 1, not ticked"]
    box_2, box_3 = row["Box 2, not ticked"], row["Box 3, not ticked"]
    client = web_client()
    sign_in(client, agree=False)
    words = plain_words(main_of(client.get("/consent").text))
    quoted = [re.findall(r'"([^"]*)"', cell) for cell in (box_1, box_2, box_3)]
    [above] = re.findall(r'"([^"]*)"', row["The choices page, above the boxes, always"])
    want = ["Your choices", above, "Your choices", quoted[0][0]]  # the heading, the line above, the hidden legend
    for lines in quoted[1:]:
        want += [*lines, "Consumer health data privacy policy"]
    want.append("Save my choices")
    assert words == " ".join(want)


# ---------------------------------------------------------------- the frames

@pytest.mark.parametrize("path", sorted(POLICY_PATHS))
def test_each_policy_page_is_one_column_as_hi_is(filled, path):
    assert '<main class="page privacy-page out">' in filled.get(path).text


def test_a_signed_in_visitor_gets_the_signed_in_frame_on_a_policy_page(filled):
    sign_in(filled)
    page = filled.get("/privacy").text
    assert '<main class="page privacy-page">' in page and 'action="/sign-out"' in page


# ---------------------------------------------------------------- the page sweep's rules on the new pages (D36)

# The rows the sweep's own tables have no entry for: these pages are not PAGES routes. As drawn (web.FRAMES): one
# column, no tab, as /hi; each page's title its own heading.
SWEEP_FRAMES = {"/privacy": (None, {"privacy-page"}), "/health-data": (None, {"privacy-page"}),
                "/terms": (None, {"privacy-page"}), "/consent": (None, {"form-page"})}
SWEEP_TITLES = {"/privacy": "Privacy", "/health-data": "Consumer health data privacy policy", "/terms": "Terms",
                "/consent": "Your choices"}
LONG = f">: {tr.SENTENCE_LENGTH}: "  # a page_findings line of the sentence-length rule
SUBJECT = "user_01WEB"  # FakeSeam's identity


@pytest.fixture
def sweep_rows(monkeypatch):
    monkeypatch.setattr(pr, "FRAME", {**pr.FRAME, **SWEEP_FRAMES})
    monkeypatch.setattr(pt, "NAMED", {**pt.NAMED, **SWEEP_TITLES})


def sweep_findings(address: str, page: str, signed_in: bool, user_id: int | None = None,
                   calm: bool | None = None) -> list[str]:
    """Every finding of the page sweep's rules on one page, through their own functions: the frame rules, the page
    rules, the titled cards (tests/test_page_rules.py), the text rules and T3's step 4 (tests/test_pages_text.py).
    calm: True for a form sent back with its error, which the frame draws calm (Seen works it out from the address
    otherwise)."""
    zone_missing = False
    if user_id is not None:  # the time zone prompt draws while logging is on and no zone is set, as the sweep reads
        with db.session_scope() as s:
            zone_missing = s.get(User, user_id).time_zone is None and consent.can_log(user_id, s)
    s = pr.Seen(address, page, signed_in, zone_missing=zone_missing, calm=calm)
    found = pr.frame_findings(s) + pr.page_rule_findings(s) + pr.titled_card_findings(s)
    entered = pt.entered_text(user_id) if user_id else []
    names = pt.names_of(user_id) if user_id else None
    notes = pt.entered_notes(user_id) if user_id else []
    found += pt.page_findings(address, page, entered, user_id)
    return found + pt.step_4_findings(address, page, names, notes, set(), entered=entered)


@pytest.mark.parametrize("signed", ["signed out", "signed in"])
@pytest.mark.parametrize("path", sorted(POLICY_PATHS))
def test_each_policy_page_keeps_every_page_rule_but_sentence_length(filled, sweep_rows, path, signed):
    """D36: the three pages keep their sentences over 25 words, and every other rule of the page sweep holds."""
    user_id = None
    if signed == "signed in":
        sign_in(filled)
        with db.session_scope() as s:
            user_id = s.query(User.id).scalar()
    r = filled.get(path)
    assert r.status_code == 200
    found = sweep_findings(path, r.text, signed == "signed in", user_id)
    assert [f for f in found if LONG not in f] == []


def consent_in(client, make_user, state: str) -> tuple[str, int | None]:
    """/consent as each state draws it: a new person the callback held, or an account with no box 1, box 1 only, or
    all three."""
    from .test_consent_web import callback
    user_id = None
    if state != "new person":
        user = make_user(subject=SUBJECT, agreed=state == "all three", time_zone="UTC")
        if state == "box 1 only":
            consent.agree(user.id, ("terms",))
        user_id = user.id
    assert callback(client).status_code == 303
    r = client.get("/consent")
    assert r.status_code == 200
    return r.text, user_id


@pytest.mark.parametrize("state", ["new person", "no box 1", "box 1 only", "all three"])
def test_the_choices_page_keeps_every_page_rule(filled, sweep_rows, make_user, state):
    """D36: /consent in each state it draws keeps every rule of the page sweep, sentence length included."""
    page, user_id = consent_in(filled, make_user, state)
    assert sweep_findings("/consent", page, user_id is not None, user_id) == []


def test_the_refused_choices_page_keeps_every_page_rule(filled, sweep_rows):
    """D36: /consent sent without box 1 (400) keeps every rule of the page sweep too."""
    from .test_consent_web import callback, send_boxes
    callback(filled)
    r = send_boxes(filled, ("health",))
    assert r.status_code == 400 and web.CONSENT_REFUSED in r.text
    assert sweep_findings("/consent", r.text, False, calm=True) == []  # a form sent back with its error is calm


# ---------------------------------------------------------------- the words of round 4 (changed 2026-12-05)

def appendix_d_row(where: str) -> list[str]:
    """The quoted words of one row of appendix D's table, by its first cell."""
    rows = {m.group(1): m.group(2) for m in re.finditer(r"^\| ([^|]+) \| (.+) \|$", appendix("D"), re.M)}
    return re.findall(r'"([^"]*)"', rows[where])


def test_the_round_4_lines_are_the_contracts():
    """Each line added or changed on 2026-12-05 is the contract's own: appendix D, D35's table and D39."""
    text = CONTRACT.read_text(encoding="utf-8")
    assert appendix_d_row("The choices page, above the boxes, always") == [web.CONSENT_ABOVE]
    assert appendix_d_row("The choices page, under the boxes, when a box is drawn already given") == [web.CONSENT_KEPT]
    assert appendix_d_row("Settings with box 1 and not box 2, the choices card, once") == [web.LOGGING_OFF]
    assert f'| `/consent`, sent without box 1 (400) | "{web.CONSENT_REFUSED}"' in text
    assert f'saved lines on Settings: "{web.SETTINGS_SAVED["stop_assistant"]}" and' in text
    assert web.CONSENT_REFUSED == "Spotter needs the first box ticked for any account. Tick it to go on."
    assert web.CONSENT_ABOVE == ("Only the first box is needed for an account. Without the second, logging is off. "
                                 "The third works only with the second.")
    assert web.CONSENT_KEPT == "A box you already agreed to stays agreed here. Settings takes back the second and third."
    assert web.SETTINGS_SAVED["stop_assistant"] == ("Sending to your assistant stopped. "
                                                   "It can no longer read or log for you.")
    for line in (web.CONSENT_ABOVE, web.CONSENT_KEPT, web.LOGGING_OFF, web.CONSENT_REFUSED,
                 web.SETTINGS_SAVED["stop_assistant"]):
        assert tr.check(line, tr.PAGE) == [], line


def test_box_2_and_box_3_are_appendix_d_in_the_first_person():
    """Appendix D's rows for boxes 2 and 3 against web.CONSENT_BOXES: the box line, then the line under it."""
    boxes = {box["name"]: box for box in web.CONSENT_BOXES}
    for name, where in (("health", "Box 2, not ticked"), ("assistant", "Box 3, not ticked")):
        line, under = appendix_d_row(where)
        assert "".join(words for words, _ in boxes[name]["line"]) == line and boxes[name]["under"] == under, name
    assert boxes["health"]["under"].endswith(" I can take this back on Settings, which erases my log.")
    assert boxes["assistant"]["under"].endswith(" unless I turn that off in their settings. I can take this back on "
                                                "Settings. The pages still show my log.")


def test_the_stop_health_page_says_what_goes_and_what_stays(filled):
    """Appendix D's row for the page after Stop keeping my health data: its words, in order, in its main."""
    sign_in(filled)
    [line] = appendix_d_row('Settings, after "Stop keeping my health data"')
    first, then = line.split(" Then ", 1)  # the export's line, its button, then the erase's line
    words = plain_words(main_of(filled.get("/settings/stop-health").text))
    assert words == (f"Stop keeping my health data {first} Export my data Then {then} "
                     "Erase my health log Keep my health data")
    assert "It erases every entry, goal, target, saved food and routine" in then


def test_the_sign_in_page_draws_the_homepages_privacy_line_under_the_button(filled):
    """Appendix D: the homepage's privacy line, its words and link, under the Sign in button."""
    home = filled.get("/").text
    sign_page = filled.get("/sign-in").text
    para = re.search(r'<p class="small">Spotter uses your Google.*?</p>', home, re.S).group(0)
    assert sign_page.count(para) == 1
    assert sign_page.index("Sign in with Google</button>") < sign_page.index(para) < sign_page.index("</main>")
    [line] = appendix_d_row("The homepage, above the Sign in button")
    assert plain_words(para) == line and '<a class="plain-link" href="/privacy">Privacy policy</a>' in para
