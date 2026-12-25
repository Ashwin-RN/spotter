"""A link to a page of the record, kept through a sign-in (the page contract, section 8 and T12). Signed out, the link goes
beside the sign-in: in the sign-in page's address and form, then in the session with the state, and the callback takes
it out with the state and lands on it once. Nothing that was sent is ever the address: it is built again from what the
list of pieces read. Every store switched here but where a test says so. Synthetic data only; no network: the provider
is the seam of tests/test_web.py, and its delete is replaced."""

import base64
import json
import logging
import re
import time
from dataclasses import replace
from html import unescape
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit

import itsdangerous
import pytest
from sqlalchemy import update

from app import config, db, links, pieces, users, web, web_auth
from app.models import ConsentEvent, User
from app.services import usda
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import (  # noqa: F401 - fixtures
    CODE, PROVIDER, SITE, WEB, client, only_user, plant_session, post, seam, session_of, sign_in, user_count, web_client,
)
from tests.conftest import settings

LINK = "/view?show=body&over=1y"
OTHER = "/view?show=waist"
TODAY = f"{SITE}/today"
UNREADABLE = ("https://elsewhere.example/view?show=body", "//elsewhere.example/view?show=body", "/viewer?show=body",
              "/view/?show=body", "/today", "view?show=body", "/view?show=nothing-known", "/view?on=2026-13-40", "",
              "/view?show=<script>", "\\view?show=body", " /view?show=body", "/view#x", "/view?" + "show=body&" * 600)


@pytest.fixture(autouse=True)
def no_outside(monkeypatch):
    async def deleted(subject):
        return None

    def no_usda(*args, **kwargs):
        raise AssertionError("a request reached USDA")

    monkeypatch.setattr(web_auth, "delete_identity", deleted)
    monkeypatch.setattr(web_auth, "fresh_sign_in_url", lambda state: f"{PROVIDER}?state={state}&max_age=0")
    monkeypatch.setattr(usda, "urlopen", no_usda)


@pytest.fixture
def door(site):
    """The folded surface with one account that has agreed, and nobody signed in."""
    client, _, uid, _ = site
    client.cookies.clear()
    return client, uid


def change(uid: int, **values) -> None:
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == uid).values(**values))


def no_yes(uid: int, *boxes: str) -> None:
    with db.session_scope() as s:
        s.execute(ConsentEvent.__table__.delete().where(ConsentEvent.user_id == uid, ConsentEvent.box.in_(boxes)))


def fields_of(html: str) -> dict:
    """The sign-in form's hidden fields, as a browser would send them."""
    form = re.search(r'<form[^>]*action="/sign-in/go".*?</form>', html, re.S).group(0)
    return {name: unescape(value) for name, value in re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)">',
                                                                form)}


def go(client, address: str, **more):
    """From a page's address to the provider, as a browser goes: (the state sent, the answer that sent it)."""
    asked = client.get(address)
    assert asked.status_code == 303 and "set-cookie" not in asked.headers, asked.status_code
    page = client.get(asked.headers["location"])
    assert page.status_code == 200 and "set-cookie" not in page.headers
    r = client.get("/sign-in/go", params={**fields_of(page.text), **more})
    assert r.status_code == 303 and r.headers["location"].startswith(PROVIDER), r.headers["location"]
    return parse_qs(urlsplit(r.headers["location"]).query)["state"][0], r


def back(client, state: str, code: str = CODE):
    return client.get("/auth/callback", params={"code": code, "state": state})


# ---------------------------------------------------------------- the way there and back

@pytest.mark.parametrize("asked, kept", [
    (LINK, LINK), ("/view", "/view"), ("/view?show=waist,weight&over=2026-10-01",) * 2,
    ("/view?over=1Y&show=body&saved=time_zone&utm_source=x", LINK),  # one form, the marks and strange keys off
    ("/view?show=body,no-such-name", "/view?show=body"),
])
def test_a_link_opened_signed_out_is_where_the_sign_in_lands(door, seam, asked, kept):
    client, _ = door
    r = client.get(asked)
    assert r.status_code == 303 and "set-cookie" not in r.headers
    address = urlsplit(r.headers["location"])
    assert (address.path, parse_qs(address.query)) == ("/sign-in", {"view": [kept]})
    page = client.get(r.headers["location"])
    assert fields_of(page.text) == {"view": kept} and "set-cookie" not in page.headers
    state, _ = go(client, asked)
    assert session_of(client)[web.VIEW_KEPT] == kept
    landed = back(client, state)
    assert landed.status_code == 303 and landed.headers["location"] == SITE + kept
    assert set(session_of(client)) == {web.USER, web.PROVIDER_SESSION, web.SIGNED_IN_AT, "csrf"}
    assert client.get(kept).status_code == 200


def test_the_link_is_used_once(door, seam):
    client, _ = door
    state, _ = go(client, LINK)
    assert back(client, state).headers["location"] == SITE + LINK
    assert back(client, state).status_code == 400  # the same return again
    client.cookies.clear()
    assert sign_in(client).headers["location"] == TODAY


def test_someone_signed_in_who_opens_a_kept_link_s_sign_in_goes_to_the_link(site):
    client, *_ = site
    for address in ("/sign-in", "/sign-in/go"):
        r = client.get(address, params={"view": "/view?over=1y&show=body&x=y"})
        assert r.status_code == 303 and r.headers["location"] == SITE + LINK
        assert client.get(address, params={"view": "//elsewhere.example"}).headers["location"] == TODAY
    assert web.VIEW_KEPT not in session_of(client) and web.STATE not in session_of(client)


def test_the_time_zone_form_and_the_sign_in_hold_the_longest_link(door, seam):
    client, uid = door
    longest = longest_link()
    change(uid, time_zone=None)
    state, _ = go(client, longest)
    landed = back(client, state)
    assert landed.headers["location"] == SITE + longest
    page = client.get(longest + "&saved=time_zone")
    drawn = re.search(r'name="next" value="([^"]*)"', page.text)
    assert unescape(drawn.group(1)) == longest == web.local_path(longest)


# ---------------------------------------------------------------- nothing that was sent is an address

@pytest.mark.parametrize("sent", UNREADABLE)
def test_a_link_that_cannot_be_read_leaves_the_sign_in_as_it_was(door, seam, sent):
    client, _ = door
    plain = client.get("/sign-in")
    page = client.get("/sign-in", params={"view": sent})
    assert (page.status_code, page.text) == (200, plain.text) and "set-cookie" not in page.headers
    r = client.get("/sign-in/go", params={"view": sent})
    assert set(session_of(client)) == {web.STATE}
    state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
    assert back(client, state).headers["location"] == TODAY


def test_a_page_link_that_cannot_be_read_says_so_and_never_draws_today(site):
    client, *_ = site
    for address in ("/view?show=nothing-known", "/view?on=2026-13-40", "/view?on=2026-12-18"):  # the last is tomorrow
        r = client.get(address)
        assert r.status_code == 404 and "This link cannot be read" in r.text and 'href="/today"' in r.text
        assert "nothing-known" not in r.text and "2026-12-18" not in r.text
    client.cookies.clear()
    assert client.get("/view?show=nothing-known").headers["location"] == f"{SITE}/sign-in"


def test_a_session_that_holds_another_address_never_lands_on_it(door, seam):
    """The session is signed, and still the kept text is read again before it is an address."""
    client, _ = door
    for held in ("https://elsewhere.example/view", "//elsewhere.example", "/settings/delete", 7, None, ["/view"]):
        state, _ = go(client, LINK)
        plant_session(client, {**session_of(client), web.VIEW_KEPT: held})
        assert back(client, state).headers["location"] == TODAY
        client.cookies.clear()


# ---------------------------------------------------------------- dropped

def test_a_second_start_with_no_link_takes_the_first_one_s_out(door, seam):
    client, _ = door
    first, _ = go(client, LINK)
    r = client.get("/sign-in/go")
    assert set(session_of(client)) == {web.STATE}
    second = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
    assert back(client, second).headers["location"] == TODAY
    client.cookies.clear()
    first, _ = go(client, LINK)  # and with one of its own, its own: the first one's return fails and takes both
    second, _ = go(client, OTHER)
    assert session_of(client)[web.VIEW_KEPT] == OTHER
    assert back(client, first).status_code == 400 and session_of(client) == {}
    assert back(client, second).status_code == 400
    assert sign_in(client).headers["location"] == TODAY


@pytest.mark.parametrize("fails", ["the state", "the provider's error", "the exchange", "too old", "no subject"])
def test_a_return_that_fails_takes_the_link_with_the_state(door, seam, monkeypatch, fails):
    client, _ = door
    state, _ = go(client, LINK)
    if fails == "the state":
        r = back(client, "another")
    elif fails == "the provider's error":
        r = client.get("/auth/callback", params={"error": "denied", "state": state})
    elif fails == "the exchange":
        seam.fail = True
        r = back(client, state)
    elif fails == "too old":
        held = session_of(client)
        signer = itsdangerous.TimestampSigner(settings(**WEB).session_key)
        old = int(time.time()) - web.STATE_SECONDS - 5
        monkeypatch.setattr(signer, "get_timestamp", lambda: old)
        client.cookies.clear()
        client.cookies.set(web.SESSION_COOKIE, signer.sign(base64.b64encode(json.dumps(held).encode())).decode(),
                           domain=client.base_url.host)
        r = back(client, state)
    else:
        seam.identity = replace(seam.identity, subject=" ")
        r = back(client, state)
    assert r.status_code == 400 and "over=1y" not in r.text and "/view" not in r.text
    assert session_of(client) == {}
    seam.fail, seam.identity = False, replace(seam.identity, subject="user_01WEB")
    assert sign_in(client).headers["location"] == TODAY


def test_a_kept_link_never_reaches_another_browser_s_sign_in(door, seam):
    """A state and a link go together: the link of one session is nothing to a state of another."""
    client, _ = door
    state, _ = go(client, LINK)
    client.cookies.clear()
    r = client.get("/sign-in/go")
    assert back(client, state).status_code == 400
    r = client.get("/sign-in/go")
    assert back(client, parse_qs(urlsplit(r.headers["location"]).query)["state"][0]).headers["location"] == TODAY


def test_a_kept_link_never_reaches_the_next_person_at_the_same_browser(door, seam, make_user):
    client, uid = door
    go(client, LINK)  # the first person walks away at the provider's page
    other = make_user(subject="user_02WEB", time_zone="UTC")
    seam.identity = web_auth.Identity("user_02WEB", "other@example.com", "Other Person", "session_02")
    assert sign_in(client).headers["location"] == TODAY
    assert session_of(client)[web.USER] == other.id != uid and web.VIEW_KEPT not in session_of(client)


def test_a_new_person_s_link_is_dropped(door, seam):
    client, _ = door
    seam.identity = web_auth.Identity("user_03WEB", "new@example.com", "New Person", "session_03")
    state, _ = go(client, LINK)
    r = back(client, state)
    assert r.headers["location"] == f"{SITE}/consent" and web.VIEW_KEPT not in session_of(client)
    boxes = client.get("/consent")
    assert "/view" not in boxes.text
    token = re.search(r'name="csrf_token" value="([^"]+)"', boxes.text).group(1)
    before = config.get_settings()
    config.use_settings(replace(before, operator_name="Asha Example", operator_city="Testpur",
                                operator_state="Teststate", contact_email="contact@example.com"))
    try:
        r = client.post("/consent", data={"csrf_token": token, "terms": "yes", "health": "yes"})
    finally:
        config.use_settings(before)
    assert r.headers["location"] == TODAY and user_count() == 2


@pytest.mark.parametrize("boxes", [("terms", "health", "assistant"), ("health", "assistant")])
def test_an_unconsented_account_s_link_is_dropped(door, seam, boxes):
    client, uid = door
    no_yes(uid, *boxes)
    state, _ = go(client, LINK)
    assert back(client, state).headers["location"] == f"{SITE}/consent" and web.VIEW_KEPT not in session_of(client)


@pytest.mark.parametrize("boxes", [(), ("terms", "health", "assistant")])
def test_a_suspended_account_s_link_is_dropped(door, seam, boxes):
    client, uid = door
    no_yes(uid, *boxes)
    change(uid, status="suspended", status_reason="test", status_at=db.utcnow())
    state, _ = go(client, LINK)
    assert back(client, state).headers["location"] == TODAY and web.VIEW_KEPT not in session_of(client)
    assert client.get(LINK).status_code == 403


def test_a_deleted_account_s_link_is_dropped(door, seam):
    client, uid = door
    change(uid, delete_started_at=db.utcnow())
    state, _ = go(client, LINK)
    r = back(client, state)
    assert r.status_code == 200 and "Your account is deleted" in r.text and "/view" not in r.text
    assert session_of(client) == {} and user_count() == 0


def test_who_may_use_a_kept_link_is_checked_by_name():
    """The one place that decides, each state on its own: it does not lean on which line of the callback is reached."""
    yes = {"terms": 1, "health": 1, "assistant": None}
    person = SimpleNamespace(status="active", delete_started_at=None)
    assert web.may_land(person, yes) is True
    for who, given in ((None, yes), (SimpleNamespace(status="suspended", delete_started_at=None), yes),
                       (SimpleNamespace(status="active", delete_started_at=db.utcnow()), yes),
                       (SimpleNamespace(status="a state added later", delete_started_at=None), yes),
                       (person, {**yes, "terms": None}), (person, {**yes, "health": None})):
        assert web.may_land(who, given) is False


def test_a_fresh_sign_in_s_own_action_wins(site, seam):
    client, *_ = site
    page = client.get("/sign-in", params={"to": "1", "view": LINK})
    assert "Sign in again" in page.text and fields_of(page.text) == {"again": "1", "to": "1"}
    r = client.get("/sign-in/go", params={"again": "1", "to": "1", "view": LINK})
    assert web.VIEW_KEPT not in session_of(client)
    state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
    plant_session(client, {**session_of(client), web.VIEW_KEPT: LINK})  # and were one there, still the action
    r = back(client, state)
    assert r.headers["location"] == "/settings/delete" and web.VIEW_KEPT not in session_of(client)


def test_a_start_that_cannot_be_built_leaves_the_session_as_it_was(door, monkeypatch):
    client, _ = door
    go(client, OTHER)
    held = session_of(client)

    def broken(state):
        raise RuntimeError("no address")

    monkeypatch.setattr(web_auth, "sign_in_url", broken)
    r = client.get("/sign-in/go", params={"view": LINK})
    assert r.status_code == 400 and "/view" not in r.text and session_of(client) == held


# ---------------------------------------------------------------- nothing outside learns of it

@pytest.mark.parametrize("pkce", [False, True])
def test_the_provider_and_the_log_hold_nothing_of_the_link(switched, web_client, seam, monkeypatch, caplog, pkce):
    client = web_client(**switched[0], sign_in_pkce=pkce)
    sent = []

    def challenged(state, challenge):
        sent.append((state, challenge))
        return f"{PROVIDER}?state={state}&code_challenge={challenge}"

    async def exchange(code, verifier=None):
        sent.append((code, verifier))
        return seam.identity

    monkeypatch.setattr(web_auth, "challenged_sign_in_url", challenged)
    monkeypatch.setattr(web_auth, "exchange", exchange)
    sign_in(client)
    client.cookies.clear()
    caplog.set_level(logging.DEBUG)
    spotter = logging.getLogger("spotter")
    spotter.addHandler(caplog.handler)
    try:
        state, r = go(client, "/view?show=lift:bench-press&over=16w", keep="on")
        landed = back(client, state)
        refused = back(client, state)
    finally:
        spotter.removeHandler(caplog.handler)
    assert landed.headers["location"] == f"{SITE}/view?show=lift:bench-press&over=16w"
    told = [r.headers["location"], state, *seam.states, *(str(part) for row in sent for part in row), refused.text,
            *(line.getMessage() for line in caplog.records if line.name.startswith("spotter"))]
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}\.keep", state)
    for text in told:
        assert "bench" not in text and "16w" not in text and "/view" not in text and "%2Fview" not in text


# ---------------------------------------------------------------- the cookie

def longest_link() -> str:
    """A canonical link of exactly LINK_MAX characters: 9 comparisons of two own exercises, and a question whose lists of
    fields fill the rest."""
    names = ",".join(f"lift:own:{n}~lift:own:{n + 1}" for n in range(1_000_000_000, 1_000_000_018, 2))
    link = f"{links.VIEW_PATH}?show={names}&q=lift_sets,by"
    while (left := pieces.LINK_MAX - len(link)) > 0:
        link += ":" + "x" * (min(left - 1, 40) if left > 42 or left <= 41 else 20)
    assert len(link) == pieces.LINK_MAX and pieces.query(pieces.read_link(link.partition("?")[2], None)) == \
        link.partition("?")[2]
    return link


def every_other_key(name: str) -> dict:
    """The session of a new person held at the choices who starts again: every key that can be there beside a state, each
    at its longest."""
    return {web.NEW_SUBJECT: "s" * users.SUBJECT_MAX, web.NEW_EMAIL: "e" * users.EMAIL_MAX, web.NEW_NAME: name,
            web.PROVIDER_SESSION: "session_" + "0" * 26, web.NEW_KEEP: True, web.SIGNED_IN_AT: int(time.time()),
            web.LAST_VISIT: int(time.time()), web.KEPT: True, "csrf": "t" * 43 + "." + "w" * 16}


@pytest.mark.parametrize("name, kept", [("n" * users.NAME_MAX, True), ("\u0928" * users.NAME_MAX, True),
                                        ("\U0001F600" * users.NAME_MAX, False)])
def test_the_longest_link_beside_every_other_key_fits_the_cookie(switched, web_client, seam, monkeypatch, name, kept):
    """A browser keeps 4,096 bytes of a cookie and drops a longer one whole, the state with it. The link is never the
    reason a sign-in fails: where it does not fit it is left out, and the person lands on Today."""
    client = web_client(**switched[0], sign_in_pkce=True)
    monkeypatch.setattr(web_auth, "challenged_sign_in_url", lambda state, challenge: f"{PROVIDER}?state={state}")
    plant_session(client, every_other_key(name))
    link = longest_link()
    r = client.get("/sign-in/go", params={"view": link, "keep": "on"})
    assert r.status_code == 303 and r.headers["location"].startswith(PROVIDER)
    size = len(r.headers["set-cookie"].partition(";")[0])
    held = session_of(client)
    print(f"the largest session cookie, {'with' if kept else 'without'} the link: {size} bytes")
    assert size <= 4096 and (held.get(web.VIEW_KEPT) == link) is kept
    assert {web.STATE, web.PKCE_VERIFIER, web.NEW_SUBJECT} <= set(held)


# ---------------------------------------------------------------- who may open it, and where it is

def test_the_page_is_behind_every_gate(door, seam, monkeypatch):
    client, uid = door
    sign_in(client)
    r = client.get("/view")
    assert r.status_code == 200 and "<h1" in r.text and r.headers["cache-control"] == "no-store"
    no_yes(uid, "health")
    assert client.get(LINK).headers["location"] == f"{SITE}/consent"
    change(uid, status="suspended", status_reason="test", status_at=db.utcnow())
    assert client.get(LINK).status_code == 403
    change(uid, status="active", delete_started_at=db.utcnow())
    assert client.get(LINK).status_code == 403
    monkeypatch.setattr(web, "PAGE_LIMIT", 0)
    change(uid, delete_started_at=None)
    assert client.get(LINK).status_code == 429


def test_folded_robots_txt_closes_the_page(site):
    client, *_ = site
    assert "Disallow: /view\n" in client.get("/robots.txt").text


def plain(client) -> None:
    """A surface that is not folded: no page, no line, and the key is nothing to the sign-in."""
    missing, no_page = client.get("/view"), client.get("/no-such-page")
    assert (missing.status_code, missing.text) == (404, no_page.text)
    assert client.get(LINK).status_code == 404 and "/view" not in client.get("/robots.txt").text
    client.cookies.clear()
    assert client.get("/view").status_code == 404
    page, asked = client.get("/sign-in"), client.get("/sign-in", params={"view": LINK})
    first, second = ({k: v for k, v in r.headers.items() if k != "x-request-id"} for r in (page, asked))
    assert page.text == asked.text and first == second and "set-cookie" not in second
    assert "view" not in fields_of(page.text)
    r = client.get("/sign-in/go", params={"view": LINK, "keep": "on"})
    assert set(session_of(client)) == {web.STATE}
    state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
    plant_session(client, {**session_of(client), web.VIEW_KEPT: LINK})
    assert back(client, state).headers["location"] == TODAY
    assert client.get("/sign-in", params={"view": LINK}).headers["location"] == TODAY
    assert client.get("/sign-in/go", params={"view": LINK}).headers["location"] == TODAY


@pytest.mark.old_side
def test_with_the_switch_off_the_sign_in_is_as_it_was(client):
    sign_in(client)
    plain(client)


@pytest.mark.parametrize("mixed", MIXED, indirect=True)
def test_on_a_mixed_surface_the_sign_in_is_as_it_was(mixed):
    plain(mixed[0])


def test_with_no_web_sign_in_the_folded_page_says_it_is_not_set_up(switched, web_client):
    client = web_client(**{**switched[0], "workos_api_key": None})
    assert client.get("/view").status_code == client.get("/today").status_code == 503


def test_the_address_in_the_sign_in_is_encoded(door):
    client, _ = door
    assert client.get(LINK).headers["location"] == f"{SITE}/sign-in?" + urlencode({"view": LINK})


OUT = "-food,-protein,-carbs,-fat,-workouts,-sets,-volume,-weight,-waist,-sleep"


@pytest.mark.parametrize("query", [f"show={OUT}&less=body", f"show={OUT},body", f"show={OUT}", f"show={OUT}&less=body,legs"])
def test_a_link_past_ten_names_never_opens_a_page_about_nothing(query):
    """The names of show and less are cut to ten together, before any is asked what the page is about."""
    assert len(OUT.split(",")) == pieces.NAMES_MAX and pieces.read_link(query, None) is None


@pytest.mark.parametrize("query", ["show=body&less=legs", f"show=body,{OUT}", f"show={OUT[:OUT.rindex(',')]}&less=body",
                                   "show=" + ",".join(f"{n}w-none" for n in range(12)) + "&less=body",
                                   "show=food,sleep,steps,water,weight,waist,sets,volume,climbs,cardio&less=body"])
def test_what_a_link_reads_as_is_read_again_from_its_own_form(query):
    ask = pieces.read_link(query, None)
    if ask is None:
        return
    assert any(not want.out for want in ask.wants) and pieces.compose(ask, [])[0]
    again = pieces.read_link(pieces.query(ask), None)
    assert (again.wants, again.questions, again.on, again.over) == (ask.wants, ask.questions, ask.on, ask.over)
