"""Security part 2, sign-in and sessions (docs/contracts/security-part-2.md, package C: D12's consent half, D16 to D26).

The held new person (D16), the sign-in state (D17), the exchanges (D18), the address count (D19), the daily cap (D20),
the cookie and the sign-out stamp (D21), the debug lines (D22), hidden characters (D23), the form as drawn (D24), the
measure lines (D25), PKCE on and off (D26), and the consent post's no-op and count (D12).

No outside request: the provider's delete, the code exchange (a test's seam replaces it again) and USDA are replaced
here. A test that holds on the base of this item says so in its docstring ("Guard").
"""

import asyncio
import base64
import dataclasses
import hashlib
import json
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import itsdangerous
import pytest
from sqlalchemy import delete as sa_delete
from sqlalchemy import event, func, select, update
from sqlalchemy.exc import IntegrityError
from starlette.applications import Starlette
from starlette.testclient import TestClient

from app import config, db, users, web, web_auth
from app.models import User
from app.services import common, consent, usda

from .conftest import claims, settings, sign
from .test_auth import ISSUER, RESOURCE, verifier, verify
from .test_consent_web import (  # noqa: F401 - web_client: the policy settings filled, so /consent posts go through
    ALL, FORM_TOKEN, SUBJECT, callback, choices_form, events, form_of, given, send_boxes, submitted, web_client,
)
from .test_web import (  # noqa: F401 - fixtures
    CODE, PROVIDER, SESSION_KEYS, SITE, WEB, client, only_user, plant_session, post, seam, session_of, set_cookie,
    sign_in, start, user_count,
)


@pytest.fixture(autouse=True)
def no_outside(monkeypatch):
    """No request leaves the test: the provider's delete, the code exchange and USDA."""
    async def deleted(subject):
        return None

    async def no_exchange(code, verifier=None):
        raise AssertionError("an exchange reached the provider")

    def no_usda(*args, **kwargs):
        raise AssertionError("a request reached USDA")

    monkeypatch.setattr(web_auth, "delete_identity", deleted)
    monkeypatch.setattr(web_auth, "exchange", no_exchange)
    monkeypatch.setattr(usda, "urlopen", no_usda)


def held_session(client, signed_in_at: int) -> None:
    """A held new person's cookie, as the callback leaves it, held at signed_in_at."""
    plant_session(client, {web.NEW_SUBJECT: SUBJECT, web.SIGNED_IN_AT: signed_in_at, "csrf": FORM_TOKEN})


def drawn_of(page: str) -> str:
    return re.search(r'name="drawn" value="([^"]*)"', page).group(1)


def cap(n: int) -> None:
    config.use_settings(dataclasses.replace(config.get_settings(), signups_per_day=n))


# ---------------------------------------------------------------- D16: the held new person

def test_the_hold_and_the_join_window_are_the_contract_s_caps():
    assert web.HELD_SECONDS == 3600 and web.JOIN_SECONDS == 15 and web.STATE_SECONDS == 3600


def test_a_held_sign_in_never_reaches_an_account_made_before_it(client, make_user):
    """A copied held cookie posted after the person's account exists, past the join window: no session, no yes."""
    user = make_user(subject=SUBJECT, agreed=False, created_at=db.utcnow() - timedelta(minutes=10))
    held_session(client, int(time.time()) - 30)
    r = client.post("/consent", data={"csrf_token": FORM_TOKEN, **{box: "yes" for box in ALL}})
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"
    assert events() == [] and session_of(client) == {} and only_user().id == user.id


def test_a_held_sign_in_past_its_age_makes_no_account(client):
    """Inside the cookie's 14 days, past HELD_SECONDS: the hold is used no more, on the post and on the page."""
    held_session(client, int(time.time()) - web.HELD_SECONDS - 5)
    r = client.post("/consent", data={"csrf_token": FORM_TOKEN, "terms": "yes"})
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in" and user_count() == 0
    r = client.get("/consent")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"


def test_the_held_age_at_box_1_is_written_for_a_hold_past_its_age_too(client, logs):
    """D25: the line is written before the too-old check, so the cap's line sees the ages past HELD_SECONDS."""
    held_session(client, int(time.time()) - web.HELD_SECONDS - 5)
    r = client.post("/consent", data={"csrf_token": FORM_TOKEN, "terms": "yes"})
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"
    lines = [rec.getMessage() for rec in logs.records if "held sign-in age at box 1" in rec.getMessage()]
    assert len(lines) == 1 and int(re.search(r"(\d+) seconds", lines[0]).group(1)) >= web.HELD_SECONDS


def test_a_double_post_of_box_1_still_signs_in_both(client):
    """Guard: the same held cookie posted twice (a double press) makes one account and signs in both times."""
    callback(client)
    token, _ = form_of(client.get("/consent").text)
    held = client.cookies.get(web.SESSION_COOKIE)
    first = client.post("/consent", data={"csrf_token": token, "terms": "yes"})
    client.cookies.set(web.SESSION_COOKIE, held, domain=client.base_url.host)
    second = client.post("/consent", data={"csrf_token": token, "terms": "yes"})
    assert first.status_code == second.status_code == 303 and user_count() == 1
    assert second.headers["location"] != SITE + "/sign-in"
    assert session_of(client)[web.USER] == only_user().id


def test_a_held_post_that_joins_an_account_with_box_1_only_signs_in(client):
    """The second post of a double press, with another box ticked: signed in, nothing recorded."""
    callback(client)
    token, _ = form_of(client.get("/consent").text)
    held = client.cookies.get(web.SESSION_COOKIE)
    assert client.post("/consent", data={"csrf_token": token, "terms": "yes"}).status_code == 303
    user = only_user()
    before = events()
    client.cookies.set(web.SESSION_COOKIE, held, domain=client.base_url.host)
    r = client.post("/consent", data={"csrf_token": token, "terms": "yes", "assistant": "yes"})
    assert r.status_code == 303 and session_of(client)[web.USER] == user.id
    assert events() == before and given(user.id)["assistant"] is None


def test_the_keep_tick_is_not_taken_from_the_form(client):
    """A held sign-in made without Keep me signed in stays a browser-session cookie whatever the form sends."""
    callback(client)
    token, kept = form_of(client.get("/consent?keep=1").text)
    assert kept is None
    r = client.post("/consent", data={"csrf_token": token, "keep": "1", "terms": "yes"})
    assert r.status_code == 303 and "max-age" not in set_cookie(r)


def test_the_form_can_drop_the_keep_tick_the_sign_in_gave(client):
    """Guard: a held sign-in made with the tick, posted without it, is a browser-session cookie."""
    r = callback(client, keep=True)
    token, kept = form_of(client.get(r.headers["location"]).text)
    assert kept == "1"
    r = client.post("/consent", data={"csrf_token": token, "terms": "yes"})
    assert r.status_code == 303 and "max-age" not in set_cookie(r)


JOIN_WAYS = ["the row found", "the insert meets the row"]


def joining_row(make_user, monkeypatch, way: str) -> User:
    """A row another post made a moment ago, with no box 1. A held post of its subject reaches it either way in: its
    insert finds the row, or its insert meets the row (IntegrityError)."""
    row = make_user(subject="user_01JOIN", agreed=False)
    if way == JOIN_WAYS[1]:
        def raced(*args, **kwargs):
            raise IntegrityError("INSERT INTO user", {}, Exception("unique"))

        monkeypatch.setattr(users, "create_user", raced)
    return row


def just_before_the_lock(monkeypatch, user_id: int, change) -> list:
    """Another request's change to this account lands once, just before the held post takes the account's lock (the
    lock's own statement): after any look the post made without it. Returns [what the change returned] once landed."""
    real, landed = common.lock_statement, []

    def lock(dialect, uid):
        if uid == user_id and not landed:
            landed.append(None)  # first: the change takes the lock itself, through this same statement
            landed[0] = change(uid)
        return real(dialect, uid)

    monkeypatch.setattr(common, "lock_statement", lock)
    return landed


def hold(row: User):
    return web.make_account(row.subject, None, None, list(consent.BOXES), int(time.time()) - 5, book=web.Signups())


@pytest.mark.parametrize("way", JOIN_WAYS)
def test_a_held_post_meeting_box_1_given_before_its_lock_only_signs_in(make_user, monkeypatch, way):
    """D16: another post gives box 1 after the held post's look and before the account's lock. Box 1 is read under the
    lock, so the held post records nothing (boxes 2 and 3 stay not given) and only signs in."""
    row = joining_row(make_user, monkeypatch, way)
    landed = just_before_the_lock(monkeypatch, row.id, lambda uid: consent.agree(uid, ["terms"]))
    made = hold(row)
    assert landed == [{"changed": ["terms"]}]
    assert not isinstance(made, dict) and made.id == row.id
    choices = consent.state(row.id)
    assert choices["terms"] is not None and choices["health"] is None and choices["assistant"] is None


@pytest.mark.parametrize("way", JOIN_WAYS)
@pytest.mark.parametrize("change", [{"status": common.SUSPENDED_STATUS}, {"delete_started_at": "now"}],
                         ids=["suspended", "delete started"])
def test_a_held_post_meeting_a_change_before_its_lock_gives_nothing(make_user, monkeypatch, way, change):
    """D16: the account is suspended or marked for delete after the held post's look and before the account's lock.
    The row is read again under the lock, so the hold is refused and no box is given."""
    row = joining_row(make_user, monkeypatch, way)
    values = {k: db.utcnow() if v == "now" else v for k, v in change.items()}

    def changed(uid):
        with db.session_scope() as s:
            s.execute(update(User).where(User.id == uid).values(**values))

    landed = just_before_the_lock(monkeypatch, row.id, changed)
    assert hold(row) is web.SIGN_IN_AGAIN
    assert landed == [None]
    assert all(at is None for at in consent.state(row.id).values())


@pytest.mark.parametrize("way", JOIN_WAYS)
def test_a_held_post_whose_row_goes_before_its_lock_is_sent_to_sign_in(make_user, monkeypatch, way):
    """D16: the row the held post reached is deleted before the account's lock. The hold is refused as any refused
    hold is (SIGN_IN_AGAIN, the person signs in again), and nothing is made."""
    row = joining_row(make_user, monkeypatch, way)

    def gone(uid):
        with db.session_scope() as s:
            s.execute(sa_delete(User).where(User.id == uid))

    landed = just_before_the_lock(monkeypatch, row.id, gone)
    assert hold(row) is web.SIGN_IN_AGAIN
    assert landed == [None] and user_count() == 0


@pytest.mark.parametrize("needs", [None, common.Needs(True, False, ())], ids=["the row", "the re-check"])
def test_the_lock_reads_again_a_row_the_session_loaded_before_it(make_user, needs):
    """D16, D6: a row this session loaded before the lock is read again under it, so lock_user's row and its re-check
    see a change another request committed in between."""
    user = make_user()
    held = common.CALL.set(None if needs is None else common.Call("log", "web", user.id, needs))
    try:
        with db.session_scope() as s:
            loaded = s.get(User, user.id)  # loaded before the lock, and held: the session keeps it while it is held
            assert loaded.status != common.SUSPENDED_STATUS
            with db.session_scope() as other:
                other.execute(update(User).where(User.id == user.id).values(status=common.SUSPENDED_STATUS))
            if needs is None:
                assert common.lock_user(s, user.id) is loaded and loaded.status == common.SUSPENDED_STATUS
            else:
                with pytest.raises(common.AccountChanged):
                    common.lock_user(s, user.id)
    finally:
        common.CALL.reset(held)


# ---------------------------------------------------------------- D17: the sign-in state

def test_an_old_sign_in_state_is_refused_before_the_provider(client, seam):
    """A cookie signed at /sign-in/go STATE_SECONDS ago and more: the callback fails with no exchange."""
    class Then(itsdangerous.TimestampSigner):
        def get_timestamp(self):
            return int(time.time()) - web.STATE_SECONDS - 5

    value = Then(settings(**WEB).session_key).sign(base64.b64encode(json.dumps({web.STATE: "old"}).encode())).decode()
    client.cookies.set(web.SESSION_COOKIE, value, domain=client.base_url.host)
    r = client.get("/auth/callback", params={"code": CODE, "state": "old"})
    assert r.status_code == 400 and seam.codes == [] and web.STATE not in session_of(client)


def test_a_state_younger_than_its_cap_still_signs_in(client, seam):
    """Guard: a cookie signed a little under STATE_SECONDS ago is taken (red on the base only by that name)."""
    class Then(itsdangerous.TimestampSigner):
        def get_timestamp(self):
            return int(time.time()) - web.STATE_SECONDS + 60

    value = Then(settings(**WEB).session_key).sign(base64.b64encode(json.dumps({web.STATE: "st"}).encode())).decode()
    client.cookies.set(web.SESSION_COOKIE, value, domain=client.base_url.host)
    r = client.get("/auth/callback", params={"code": CODE, "state": "st"})
    assert r.status_code == 303 and seam.codes == [CODE]


def test_a_link_from_another_site_keeps_the_sign_in_under_way(client, seam):
    state = start(client)
    for site in ("cross-site", "same-site"):
        stray = client.get("/sign-in/go", headers={"sec-fetch-site": site})
        assert stray.status_code == 303 and stray.headers["location"] == SITE + "/sign-in"
        assert "set-cookie" not in stray.headers
    r = client.get("/auth/callback", params={"code": CODE, "state": state})
    assert r.status_code == 303 and seam.codes == [CODE]


def test_a_cross_site_start_and_a_head_are_not_counted_by_address(client, seam, monkeypatch):
    monkeypatch.setattr(web, "ADDRESS_LIMIT", 1)
    for _ in range(3):
        r = client.get("/sign-in/go", headers={"Sec-Fetch-Site": "cross-site"})
        assert r.status_code == 303 and r.headers["location"].endswith("/sign-in")
        r = client.head("/sign-in/go")
        assert r.status_code == 303 and r.headers["location"].endswith("/sign-in")
        r = client.head("/auth/callback", params={"code": "x", "state": "y"})
        assert r.status_code == 303
    assert seam.states == [] and session_of(client) == {}  # nothing written, the provider never asked
    assert client.get("/sign-in/go").status_code == 303 and len(seam.states) == 1  # the first counted start


def test_a_callback_that_is_not_a_page_load_fails_and_keeps_the_state(client, seam, monkeypatch):
    monkeypatch.setattr(web, "ADDRESS_LIMIT", 2)  # the start spends one; only the page load may spend the other
    state = start(client)
    r = client.get("/auth/callback", params={"code": CODE, "state": state}, headers={"Sec-Fetch-Dest": "image"})
    assert r.status_code == 400 and session_of(client)[web.STATE] == state and seam.codes == []
    client.head("/auth/callback", params={"code": CODE, "state": state})
    assert session_of(client)[web.STATE] == state
    r = client.get("/auth/callback", params={"code": CODE, "state": state}, headers={"Sec-Fetch-Dest": "document"})
    assert r.status_code == 303 and seam.codes == [CODE]


# ---------------------------------------------------------------- D18: exchanges

@pytest.mark.parametrize("cap_name", ["EXCHANGES_AT_ONCE", "EXCHANGES_A_MINUTE"])
def test_exchanges_past_a_cap_never_reach_the_provider(client, seam, monkeypatch, cap_name, logs):
    monkeypatch.setattr(web, cap_name, 0)
    r = client.get("/auth/callback", params={"code": CODE, "state": start(client)})
    assert r.status_code == 400 and "Sign-in failed" in r.text and seam.codes == []
    r = client.get("/auth/callback", params={"code": CODE, "state": start(client)})
    lines = [rec.getMessage() for rec in logs.records if rec.levelno == logging.WARNING]
    assert lines.count("Web sign-in refused by its exchanges gate") == 1  # one line a minute


def test_a_failed_exchange_frees_its_place(client, seam, monkeypatch):
    """Guard: in flight counts only running exchanges (red on the base only by the cap's name)."""
    monkeypatch.setattr(web, "EXCHANGES_AT_ONCE", 1)
    seam.fail = True
    assert client.get("/auth/callback", params={"code": CODE, "state": start(client)}).status_code == 400
    seam.fail = False
    assert client.get("/auth/callback", params={"code": CODE, "state": start(client)}).status_code == 303
    assert seam.codes == [CODE, CODE]


def test_the_minute_count_rolls_with_its_clock(client, seam, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(web, "gate_clock", lambda: now[0])
    monkeypatch.setattr(web, "EXCHANGES_A_MINUTE", 1)
    assert client.get("/auth/callback", params={"code": CODE, "state": start(client)}).status_code == 303
    client.cookies.clear()
    assert client.get("/auth/callback", params={"code": CODE, "state": start(client)}).status_code == 400
    now[0] += 61
    assert client.get("/auth/callback", params={"code": CODE, "state": start(client)}).status_code == 303
    assert len(seam.codes) == 2


# ---------------------------------------------------------------- D19: by address

def test_one_address_past_its_limit_is_refused_and_another_is_not(client, monkeypatch, logs):
    """Counted by the edge's X-Real-IP; a forged X-Forwarded-For changes nothing. No address is logged."""
    monkeypatch.setattr(web, "ADDRESS_LIMIT", 2)
    one = {"x-real-ip": "203.0.113.7"}
    for n in range(2):
        assert client.get("/sign-in/go", headers={**one, "x-forwarded-for": f"198.51.100.{n}"}).status_code == 303
    r = client.get("/sign-in/go", headers=one)
    assert r.status_code == 429 and "Sign-in failed" in r.text and int(r.headers["retry-after"]) > 0
    assert client.get("/auth/callback", headers=one).status_code == 429
    assert client.get("/sign-in/go", headers={"x-real-ip": "203.0.113.8"}).status_code == 303
    text = " | ".join(rec.getMessage() for rec in logs.records)
    assert "refused by its address gate" in text and "203.0.113" not in text


def test_an_ipv6_address_counts_by_its_64(client, monkeypatch):
    monkeypatch.setattr(web, "ADDRESS_LIMIT", 1)
    assert client.get("/sign-in/go", headers={"x-real-ip": "2001:db8:1:2::1"}).status_code == 303
    assert client.get("/sign-in/go", headers={"x-real-ip": "2001:db8:1:2:ffff::9"}).status_code == 429
    assert client.get("/sign-in/go", headers={"x-real-ip": "2001:db8:1:3::1"}).status_code == 303


def test_an_ipv4_mapped_address_counts_as_its_ipv4_address(client, monkeypatch):
    """D19: ::ffff:a.b.c.d is unwrapped before the /64 rule, so two such clients are two addresses, and one is the
    same address as its plain IPv4 form. Before, every such client fell in ::/64."""
    monkeypatch.setattr(web, "ADDRESS_LIMIT", 1)
    assert client.get("/sign-in/go", headers={"x-real-ip": "::ffff:203.0.113.7"}).status_code == 303
    assert client.get("/sign-in/go", headers={"x-real-ip": "::ffff:203.0.113.8"}).status_code == 303
    assert client.get("/sign-in/go", headers={"x-real-ip": "203.0.113.7"}).status_code == 429


@pytest.mark.parametrize("host, counted", [("2001:db8:1:2::5", "2001:db8:1:2::/64"),
                                           ("::ffff:198.51.100.4", "198.51.100.4"), ("198.51.100.4", "198.51.100.4")])
def test_the_socket_s_address_is_counted_by_the_same_rule(host, counted):
    """D19: with X-Real-IP missing or bad, the socket's address is unwrapped and cut to /64 as the header's is."""
    for headers in ({}, {"x-real-ip": "not an address"}):
        request = SimpleNamespace(headers=headers, client=SimpleNamespace(host=host))
        assert web.client_address(request) == counted


def test_past_the_tracked_addresses_the_forgetting_line_is_written_once_a_minute(monkeypatch, caplog):
    now = [1000.0]
    monkeypatch.setattr(web, "gate_clock", lambda: now[0])
    monkeypatch.setattr(web, "ADDRESSES_TRACKED", 3)
    book = web.Addresses()
    spotter = logging.getLogger("spotter")
    spotter.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.WARNING, logger="spotter"):
            for n in range(20):
                assert book.take(f"203.0.113.{n}") is None
            assert len(caplog.records) == 1
            now[0] += web.REFUSAL_LOG_SECONDS
            for n in range(20, 25):
                assert book.take(f"203.0.113.{n}") is None
    finally:
        spotter.removeHandler(caplog.handler)
    assert len(caplog.records) == 2 and len(book._seen) == 3


def test_the_address_forgotten_first_is_the_one_used_least_recently(monkeypatch):
    """D19: a use counts as a use whether it is counted or refused, so the busiest address is never the first
    forgotten."""
    monkeypatch.setattr(web, "ADDRESSES_TRACKED", 3)
    monkeypatch.setattr(web, "ADDRESS_LIMIT", 1)
    book = web.Addresses()
    for address in ("a", "b", "c"):
        assert book.take(address) is None
    assert book.take("a") is not None  # refused: used all the same
    assert book.take("d") is None
    assert set(book._seen) == {"a", "c", "d"}  # b, the least recently used, went


def test_the_addresses_with_nothing_left_are_swept_at_most_once_a_window(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(web, "gate_clock", lambda: now[0])
    monkeypatch.setattr(web, "PAGE_SWEEP_AT", 3)
    book = web.Addresses()
    for address in ("a", "b"):
        book.take(address)
    now[0] = 500
    book.take("x")
    now[0] = web.ADDRESS_WINDOW + 1
    book.take("c")  # past 3 held, the first sweep: a and b have nothing left in the window
    assert set(book._seen) == {"x", "c"}
    now[0] = 2 * web.ADDRESS_WINDOW - 50  # x has nothing left now, but a window has not passed since the sweep
    book.take("d")
    book.take("e")  # past 3 held again
    assert "x" in book._seen
    now[0] = 2 * web.ADDRESS_WINDOW + 2
    book.take("f")
    assert "x" not in book._seen


def test_a_held_box_1_post_is_counted(client, monkeypatch):
    monkeypatch.setattr(web, "ADDRESS_LIMIT", 3)
    callback(client)  # /sign-in/go and the callback: 2
    token, _ = form_of(client.get("/consent").text)
    assert client.post("/consent", data={"csrf_token": token, "health": "yes"}).status_code == 400  # 3, held
    assert client.post("/consent", data={"csrf_token": token, "terms": "yes"}).status_code == 429  # 4, held
    assert user_count() == 0


def test_an_account_s_choices_post_is_not_counted(client, make_user, monkeypatch):
    monkeypatch.setattr(web, "ADDRESS_LIMIT", 2)
    make_user(subject=SUBJECT, agreed=False)
    callback(client)  # 2: the limit is reached
    token, _ = form_of(client.get("/consent").text)
    for _ in range(3):
        assert client.post("/consent", data={"csrf_token": token, "terms": "yes"}).status_code == 303


def test_forgetting_the_oldest_addresses_writes_one_warning_naming_none(monkeypatch, caplog):
    monkeypatch.setattr(web, "ADDRESSES_TRACKED", 3)
    book = web.Addresses()
    spotter = logging.getLogger("spotter")
    spotter.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.WARNING, logger="spotter"):
            for n in range(3):
                assert book.take(f"203.0.113.{n}") is None
            assert not caplog.records
            assert book.take("203.0.113.9") is None
    finally:
        spotter.removeHandler(caplog.handler)
    lines = [r.getMessage() for r in caplog.records]
    assert lines == ["Web sign-in address count forgot its oldest addresses (more than 3)"]


def test_a_sign_in_route_with_no_gates_raises_rather_than_make_them(app_settings):
    """D1: the gates live on the app's one Admission; an Admission built without them is a wiring fault."""
    bare = Starlette(routes=[r for r in web.routes(settings(**WEB), common.Admission(6, 1.0))
                             if getattr(r, "path", None) == "/sign-in/go"])
    with TestClient(bare, base_url=SITE, raise_server_exceptions=True) as plain, pytest.raises(LookupError):
        plain.get("/sign-in/go")


def test_the_app_s_admission_holds_its_sign_in_gates(client):
    gates = client.app.state.admission.gates
    assert isinstance(gates, web.SignInGates) and isinstance(gates.signups, web.Signups)


# ---------------------------------------------------------------- D20: the daily cap

DAY = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)  # a fixed UTC day for the cap's tests


@pytest.fixture
def ticking(monkeypatch):
    """db.utcnow on a fixed clock that moves one second each reading: the cap's tests never read the real UTC day, and
    two rows made one after the other never share a creation time (SQLite can give a deleted row's number again).
    at[0] is the next reading; a test may move it."""
    at = [DAY]
    lock = threading.Lock()

    def now():
        with lock:
            shown = at[0]
            at[0] = shown + timedelta(seconds=1)
            return shown

    monkeypatch.setattr(db, "utcnow", now)
    return at


def test_the_daily_cap_counts_an_account_deleted_today(web_client, seam, ticking):
    client = web_client(signups_per_day=1)
    assert sign_in(client).status_code == 303 and user_count() == 1
    with db.session_scope() as s:
        s.delete(s.get(User, only_user().id))
    client.cookies.clear()
    seam.identity = web_auth.Identity("user_01SECOND", "b@example.com", "Bea", None)
    r = sign_in(client)
    assert r.status_code == 403 and "Try again after midnight UTC." in r.text and user_count() == 0


def test_make_delete_make_against_a_cap_of_2_reaches_the_cap(web_client, seam, logs, ticking):
    client = web_client(signups_per_day=2)
    assert sign_in(client).status_code == 303 and user_count() == 1
    assert post(client, "/settings/delete").status_code == 200 and user_count() == 0
    client.cookies.clear()
    assert sign_in(client).status_code == 303 and user_count() == 1  # the same person again: the second creation
    client.cookies.clear()
    seam.identity = web_auth.Identity("user_01THIRD", "c@example.com", "Cy", None)
    r = sign_in(client)
    assert r.status_code == 403 and "Try again after midnight UTC." in r.text and user_count() == 1
    assert [rec.getMessage() for rec in logs.records].count("Web sign-up refused by the daily cap") == 1


def test_a_refusal_at_box_1_writes_one_line(web_client, make_user, logs, ticking):
    client = web_client(signups_per_day=1)
    callback(client)
    make_user()  # another account takes today's one place
    r = send_boxes(client, ALL)
    assert r.status_code == 403 and user_count() == 1
    assert [rec.getMessage() for rec in logs.records].count("Web sign-up refused by the daily cap") == 1


def test_two_sign_ups_at_the_same_moment_pass_the_cap_once(web_client, monkeypatch, ticking):
    """Both count before either inserts, on the base; under the book's lock one waits for the other."""
    web_client(signups_per_day=1)
    meet = threading.Barrier(2, timeout=2)
    real = users._signups_today

    def counted(session, now):
        n = real(session, now)
        try:
            meet.wait()
        except threading.BrokenBarrierError:
            pass
        return n

    monkeypatch.setattr(users, "_signups_today", counted)
    book = web.Signups()
    done = []
    runs = [threading.Thread(target=lambda s=s: done.append(
        web.make_account(s, None, None, ["terms"], int(time.time()), book=book))) for s in ("user_01ONE", "user_01TWO")]
    for run in runs:
        run.start()
    for run in runs:
        run.join()
    assert user_count() == 1 and sum(isinstance(d, dict) for d in done) == 1


def test_a_creation_from_yesterday_utc_is_not_counted_today(app_settings, ticking):
    cap(1)
    midnight = db.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday = midnight - timedelta(seconds=1)  # made at 23:59:59 UTC, deleted since
    assert users.signups_closed(None, ((999, yesterday),)) is None
    assert users.signups_closed(None, ((999, midnight),)) is not None  # made today: counted


def test_a_row_matched_by_number_alone_is_not_this_process_s_creation(make_user, ticking):
    """A number reused by another maker: the book's (id, created_at) and the row's differ, so both count."""
    cap(2)
    other = make_user()
    midnight = db.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    made_at = midnight + timedelta(hours=2)  # both times on today's UTC day, whatever the clock says
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == other.id).values(created_at=made_at))
    earlier = (other.id, midnight + timedelta(hours=1))  # this process made that number earlier today, deleted since
    assert users.signups_closed(None, (earlier,)) is not None  # 1 made here + 1 by another: 2 of 2
    assert users.signups_closed(None, ((other.id, made_at),)) is None  # the same creation: 1 of 2


def test_the_book_keeps_a_creation_by_its_own_day(app_settings, ticking):
    book = web.Signups()
    now = db.utcnow()
    book.add(SimpleNamespace(id=1, created_at=now))
    book.add(SimpleNamespace(id=2, created_at=now - timedelta(days=1)))
    assert (1, now) in book.today()
    cap(2)
    assert users.signups_closed(None, book.today()) is None  # the one of yesterday is not today's


def test_the_book_drops_yesterday_s_creations_when_the_utc_day_turns(app_settings, ticking):
    """D20: the day is the UTC day of each creation: once the clock passes midnight UTC, the book's next entry drops
    the creations of the day before, and they no longer count against today's cap."""
    ticking[0] = DAY.replace(hour=23, minute=59, second=56)
    book = web.Signups()
    book.add(SimpleNamespace(id=1, created_at=db.utcnow()))  # made 23:59:56, the add reads 23:59:57
    book.add(SimpleNamespace(id=2, created_at=db.utcnow()))  # made 23:59:58, the add reads 23:59:59
    assert [made[0] for made in book.today()] == [1, 2]
    ticking[0] = DAY.replace(hour=23, minute=59, second=59) + timedelta(seconds=2)  # 00:00:01, past midnight UTC
    book.add(SimpleNamespace(id=3, created_at=db.utcnow()))
    assert [made[0] for made in book.today()] == [3]
    cap(2)
    assert users.signups_closed(None, book.today()) is None  # one made today: 1 of 2


def test_the_seam_tests_replace_stays(web_client, make_user, monkeypatch, ticking):
    """Guard: users._signups_today is still what counts the rows still there."""
    client = web_client(signups_per_day=1)
    monkeypatch.setattr(users, "_signups_today", lambda session, now: 1)
    r = callback(client)
    assert r.status_code == 403 and user_count() == 0


def test_a_delete_between_the_cap_s_two_reads_never_opens_a_full_day(make_user, monkeypatch):
    """D20: an account this process made today, deleted by a commit that lands between the count's two reads of the
    user table. Today's rows are read first, so it is counted twice, never in neither: with the cap at 1 the day stays
    full. On a fixed clock."""
    now = datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(db, "utcnow", lambda: now)
    cap(1)
    user = make_user(agreed=False)
    made_at = now - timedelta(hours=3)
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == user.id).values(created_at=made_at))
    reads, deleted = [], []

    def between(conn, cursor, statement, parameters, context, executemany):
        if deleted or not re.match(r'\s*SELECT\b.*\bFROM\s+"?user"?(\s|$)', statement, re.S | re.I):
            return
        reads.append(statement)
        if len(reads) == 2:  # the second read: the delete has committed just before it
            deleted.append(True)
            with db.session_scope() as other:
                other.execute(sa_delete(User).where(User.id == user.id))

    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", between)
    try:
        refused = users.signups_closed(None, ((user.id, made_at),))
    finally:
        event.remove(engine, "before_cursor_execute", between)
    assert deleted and user_count() == 0
    assert refused is not None and refused["error"] == "signups_closed"


# ---------------------------------------------------------------- D21: the cookie and the sign-out stamp

def test_the_https_cookie_is_host_prefixed_and_plain_http_keeps_the_old_name(web_client):
    header = set_cookie(sign_in(web_client()))
    assert header.startswith("__host-spotter_session=") and "path=/" in header and "secure" in header
    assert "domain=" not in header
    local = web_client(base_url="http://localhost:8000", mcp_resource_url="http://localhost:8000/mcp")
    assert set_cookie(sign_in(local)).startswith("spotter_session=")


def test_a_cookie_of_the_old_name_signs_no_one_in(client):
    """Everyone is signed out once at the deploy: a session under the old name is not read on https."""
    sign_in(client)
    value = client.cookies.get(web.SESSION_COOKIE)
    client.cookies.clear()
    client.cookies.set(web.LOCAL_SESSION_COOKIE, value, domain=client.base_url.host)
    r = client.get("/settings")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"


def test_two_sign_outs_in_one_second_end_a_session_made_between(client, make_user, monkeypatch):
    """Out at t.3, a session stamped t+1 (sign_in_time), out again at t.8: the session is refused."""
    t = int(time.time()) - 5
    first = datetime.fromtimestamp(t + 0.3, timezone.utc)
    user = make_user(subject=SUBJECT, signed_out_at=first)
    plant_session(client, {web.USER: user.id, "csrf": FORM_TOKEN, web.SIGNED_IN_AT: t + 1})
    assert client.get("/settings").status_code == 200
    monkeypatch.setattr(db, "utcnow", lambda: first + timedelta(microseconds=500_000))
    web.mark_signed_out(user.id)
    monkeypatch.undo()
    r = client.get("/settings")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"


def test_a_sign_out_is_stamped_no_earlier_than_a_second_after_the_last(make_user, monkeypatch):
    first = datetime(2026, 1, 1, 12, 0, 0, 300_000, tzinfo=timezone.utc)
    user = make_user(signed_out_at=first)
    monkeypatch.setattr(db, "utcnow", lambda: first + timedelta(microseconds=200_000))
    web.mark_signed_out(user.id)
    with db.session_scope() as s:
        assert s.get(User, user.id).signed_out_at == first + timedelta(seconds=1)
    monkeypatch.setattr(db, "utcnow", lambda: first + timedelta(seconds=30))
    web.mark_signed_out(user.id)
    with db.session_scope() as s:
        assert s.get(User, user.id).signed_out_at == first + timedelta(seconds=30)  # later than that: now


# ---------------------------------------------------------------- D22: the debug lines

def test_debug_logs_say_only_whether_issuer_and_audience_matched(provider, logs):
    assert verify(verifier(provider, auth_debug=True), sign(claims())) is not None
    assert verify(verifier(provider, auth_debug=True), sign(claims(aud="https://other.example/mcp"))) is None
    assert ISSUER not in logs.text and RESOURCE not in logs.text and "other.example" not in logs.text
    assert "iss=matches aud=matches" in logs.text and "iss=matches aud=differs" in logs.text


def test_a_missing_claim_is_said_absent(provider, logs):
    assert verify(verifier(provider, auth_debug=True), sign(claims(aud=None))) is None
    line = next(r.getMessage() for r in logs.records if r.getMessage().startswith("token refused"))
    assert line.endswith("(iss=matches aud=absent)")


# ---------------------------------------------------------------- D23: hidden characters

def test_a_provider_name_and_email_lose_hidden_characters(app_settings):
    made = users.create_user("user_01HID", "a​@exam‮ple.com", "Al\x00i⁦ce﻿", None)
    assert (made.email, made.name) == ("a@example.com", "Alice")
    again = users.refresh_user(made, None, "‏‎\x07")
    assert again.name == "Alice"  # all hidden: no usable value, the old one stays


def test_joiners_in_a_name_are_kept_and_every_other_listed_mark_goes(app_settings):
    marks = "؜​‎‏‪‫‬‭‮⁠⁦⁧⁨⁩﻿\x1f\x7f"
    made = users.create_user("user_01JOIN", "x​@example.com", "Ne‌da‍" + marks + "x", None)
    assert made.email == "x@example.com" and made.name == "Ne‌da‍x"


def test_a_sign_in_stores_the_name_and_email_clean(client, seam):
    seam.identity = web_auth.Identity("user_01WEB", "asha​@example.com", "Asha‮ Web\x00", "session_01ABC")
    sign_in(client)
    user = only_user()
    assert (user.email, user.name) == ("asha@example.com", "Asha Web")


# ---------------------------------------------------------------- D24: the form as drawn

def test_a_choices_form_drawn_before_the_pages_changed_records_nothing_and_keeps_the_hold(client, monkeypatch):
    callback(client)
    form = choices_form(client.get("/consent").text)
    monkeypatch.setattr(consent, "POLICY_DATE", consent.POLICY_DATE + timedelta(days=1))
    r = client.post("/consent", data={**submitted(form), "terms": "yes"})
    assert r.status_code == 409 and web.CONSENT_STALE in r.text and user_count() == 0
    assert web.NEW_SUBJECT in session_of(client)  # the hold stays: the form drawn now makes the account
    r = client.post("/consent", data={**submitted(choices_form(r.text)), "terms": "yes"})
    assert r.status_code == 303 and user_count() == 1


def test_an_old_choices_form_cannot_give_a_box_taken_back_since(client):
    """Drawn while box 3 was open; box 3 given and then taken back in another tab; the old form posted with box 3
    ticked: 409, nothing recorded, the form drawn again from what is given now, unticked."""
    sign_in(client, agree=False)
    assert send_boxes(client, ["terms", "health"]).status_code == 303
    old = choices_form(client.get("/consent").text)
    user = only_user()
    consent.agree(user.id, ["assistant"])
    consent.take_back(user.id, "assistant")
    before = events()
    r = client.post("/consent", data={**submitted(old), "assistant": "yes"})
    assert r.status_code == 409 and web.CONSENT_STALE in r.text and events() == before
    assert given(user.id)["assistant"] is None
    assert 'name="assistant" value="yes" checked' not in choices_form(r.text)
    r = client.post("/consent", data={**submitted(choices_form(r.text)), "assistant": "yes"})
    assert r.status_code == 303 and given(user.id)["assistant"] is not None


def test_a_choices_post_with_no_drawn_field_is_taken_as_before(client):
    """Guard: a post that carries no drawn field (a form drawn before the deploy) is taken as today."""
    callback(client)
    token, _ = form_of(client.get("/consent").text)
    r = client.post("/consent", data={"csrf_token": token, "terms": "yes", "health": "yes"})
    assert r.status_code == 303 and user_count() == 1


def test_a_form_whose_boxes_are_all_given_is_never_stale_under_the_lock(make_user):
    user = make_user()
    old = (consent.POLICY_DATE.isoformat(), -5)  # drawn before any change: behind
    assert consent.agree(user.id, ["terms", "health"], drawn=old) == {"changed": []}


def test_a_form_drawn_with_another_policy_date_giving_a_box_is_stale(make_user):
    user = make_user(agreed=False)
    consent.agree(user.id, ["terms"])
    assert consent.agree(user.id, ["health"], drawn=("2000-01-01", consent.newest_event(user.id))) is consent.STALE
    assert consent.state(user.id)["health"] is None
    assert consent.agree(user.id, ["health"], drawn=(consent.POLICY_DATE.isoformat(), consent.newest_event(user.id))) \
        == {"changed": ["health"]}


def test_a_double_press_of_an_account_s_form_lands_as_before(client):
    """Guard: the same drawn form sent twice: the first gives the box, the second is the no-op, not out of date."""
    sign_in(client, agree=False)
    assert send_boxes(client, ["terms"]).status_code == 303
    form = submitted(choices_form(client.get("/consent").text))
    first = client.post("/consent", data={**form, "health": "yes"})
    second = client.post("/consent", data={**form, "health": "yes"})
    assert first.status_code == second.status_code == 303
    assert second.headers["location"] == first.headers["location"] == SITE + "/start"


@pytest.fixture
def statements():
    seen = []

    def saw(conn, cursor, statement, *args):
        seen.append(" ".join(statement.split()))

    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", saw)
    yield seen
    event.remove(engine, "before_cursor_execute", saw)


def test_the_consent_form_s_choices_and_drawn_stamp_come_from_one_query(client, monkeypatch, statements):
    sign_in(client)
    user = only_user()
    newest = consent.newest_event(user.id)

    def apart(*args, **kwargs):
        raise AssertionError("the drawn stamp was read apart from the choices")

    monkeypatch.setattr(consent, "newest_event", apart)
    statements.clear()
    r = client.get("/consent")
    assert r.status_code == 200 and drawn_of(r.text) == f"{consent.POLICY_DATE.isoformat()}:{newest}"
    reads = [st for st in statements if "FROM consent_event" in st]
    assert reads and all("max(" not in st for st in reads)  # the rows themselves, the stamp taken from them


def test_the_consent_form_draws_its_choices_and_its_stamp_from_the_same_read(client, monkeypatch):
    """D24: the choices the form shows and its drawn stamp both come from the page's one read. That read is made to
    differ from the database (box 3 given, a newer event): a form showing the choices of another read (the gates' read
    of the request) beside this stamp fails."""
    sign_in(client)
    user = only_user()
    consent.take_back(user.id, "assistant")
    assert consent.state(user.id)["assistant"] is None
    real = consent.drawn_choices
    marker = 987654

    def drawn(user_id, s=None):
        given, _ = real(user_id, s)
        return {**given, "assistant": db.utcnow()}, marker

    monkeypatch.setattr(consent, "drawn_choices", drawn)
    r = client.get("/consent")
    assert r.status_code == 200 and drawn_of(r.text) == f"{consent.POLICY_DATE.isoformat()}:{marker}"
    assert 'name="assistant" value="yes" checked' in choices_form(r.text)


def test_a_new_person_s_form_is_drawn_with_the_policy_date_and_no_choice(client):
    callback(client)
    assert drawn_of(client.get("/consent").text) == consent.POLICY_DATE.isoformat() + ":"


@pytest.mark.parametrize("sent, parts", [
    ("2026-12-06:", ("2026-12-06", None)), ("2026-12-06:41", ("2026-12-06", 41)), ("", ("", -1)),
    ("2026-12-06", ("", -1)), ("2026-12-06:x1", ("", -1)), ("2026-12-06:١", ("", -1)), (None, ("", -1)),
])
def test_a_drawn_field_it_cannot_read_is_out_of_date(sent, parts):
    assert web.drawn_parts(sent) == parts


# ---------------------------------------------------------------- D12: the consent post's no-op and count

def test_a_consent_post_with_nothing_new_takes_no_lock_and_writes_nothing(client, monkeypatch):
    sign_in(client)
    before = events()
    calls = []
    monkeypatch.setattr(consent, "agree", lambda *a, **k: calls.append(a) or {"changed": []})
    monkeypatch.setattr(common, "lock_user", lambda *a, **k: calls.append(a))
    r = send_boxes(client, ["terms", "health"])
    assert r.status_code == 303 and r.headers["location"] == SITE + "/your-ai" and calls == [] and events() == before


def test_choices_posts_that_give_a_box_are_counted_and_refused_past_the_limit(client, monkeypatch):
    sign_in(client)
    user = only_user()
    monkeypatch.setattr(common, "WRITE_LIMIT", 2)
    for _ in range(2):
        assert post(client, "/settings/stop-assistant").status_code == 303
        assert send_boxes(client, ["terms", "health", "assistant"]).status_code == 303
    assert post(client, "/settings/stop-assistant").status_code == 303
    before = events()
    r = send_boxes(client, ["terms", "health", "assistant"])
    assert r.status_code == 429 and "Too many changes" in r.text
    assert events() == before and given(user.id)["assistant"] is None


def test_a_stale_choices_post_is_counted_in_the_consent_window(client, monkeypatch):
    """D12: a post that would give a box is counted, a stale one of D24 included: the out-of-date answer fills the
    window, and the next post that would give a box is refused."""
    sign_in(client, agree=False)
    assert send_boxes(client, ["terms", "health"]).status_code == 303
    old = choices_form(client.get("/consent").text)
    user = only_user()
    consent.agree(user.id, ["assistant"])  # in another tab: given, then taken back
    consent.take_back(user.id, "assistant")
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)
    r = client.post("/consent", data={**submitted(old), "assistant": "yes"})
    assert r.status_code == 409 and web.CONSENT_STALE in r.text
    r = client.post("/consent", data={**submitted(choices_form(r.text)), "assistant": "yes"})
    assert r.status_code == 429 and "Too many changes" in r.text and given(user.id)["assistant"] is None


def test_no_op_posts_are_never_counted(client, monkeypatch):
    """Guard: the base counts no consent post at all."""
    sign_in(client)
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)
    for _ in range(4):
        assert send_boxes(client, ALL).status_code == 303


def test_a_new_person_s_first_yes_is_not_counted(client, monkeypatch):
    """Guard: the base counts no consent post at all."""
    monkeypatch.setattr(common, "WRITE_LIMIT", 0)
    callback(client)
    assert send_boxes(client, ALL).status_code == 303 and user_count() == 1


# ---------------------------------------------------------------- D25: the measure lines

def test_the_measure_lines_are_written_without_auth_debug_and_name_nothing(client, seam, logs):
    """The state age, the exchange's time, the held age at box 1 and a found row's age, at INFO with AUTH_DEBUG off;
    no address, token, state, email or name."""
    state = start(client)
    client.get("/auth/callback", params={"code": CODE, "state": state}, headers={"x-real-ip": "203.0.113.5"})
    token, _ = form_of(client.get("/consent").text)
    held = client.cookies.get(web.SESSION_COOKIE)
    client.post("/consent", data={"csrf_token": token, "terms": "yes"})
    client.cookies.set(web.SESSION_COOKIE, held, domain=client.base_url.host)  # the double post finds the row
    client.post("/consent", data={"csrf_token": token, "terms": "yes"})
    spotter = [r for r in logs.records if r.name.startswith("spotter")]
    text = " | ".join(r.getMessage() for r in spotter)
    for line in ("sign-in state age", "exchange took", "held sign-in age at box 1", "held sign-in found its row"):
        assert any(line in r.getMessage() and r.levelno == logging.INFO for r in spotter), line
    for secret in (state, CODE, "asha@example.com", "Asha Web", "user_01WEB", "testclient", "203.0.113.5", held):
        assert secret not in text


# ---------------------------------------------------------------- D26: PKCE

def test_pkce_is_off_unless_sign_in_pkce_is_1():
    assert config.load_settings({}).sign_in_pkce is False
    assert config.load_settings({"SIGN_IN_PKCE": "0"}).sign_in_pkce is False
    assert config.load_settings({"SIGN_IN_PKCE": "yes"}).sign_in_pkce is False
    assert config.load_settings({"SIGN_IN_PKCE": "1"}).sign_in_pkce is True


def test_pkce_pair_is_s256_of_an_unreserved_verifier():
    verifier_, challenge = web_auth.pkce_pair()
    assert 43 <= len(verifier_) <= 128 and re.fullmatch(r"[A-Za-z0-9._~-]+", verifier_)
    assert challenge == base64.urlsafe_b64encode(hashlib.sha256(verifier_.encode()).digest()).rstrip(b"=").decode()
    assert web_auth.pkce_pair()[0] != verifier_


def challenged_seam(monkeypatch, seam):
    """With PKCE on: the challenged address and an exchange that takes the verifier, both recorded."""
    sent, exchanged = [], []

    def challenged(state, challenge):
        sent.append((state, challenge))
        return f"{PROVIDER}?state={state}&code_challenge={challenge}"

    async def exchange(code, verifier=None):
        exchanged.append((code, verifier))
        return seam.identity

    monkeypatch.setattr(web_auth, "challenged_sign_in_url", challenged)
    monkeypatch.setattr(web_auth, "exchange", exchange)
    return sent, exchanged


def test_with_pkce_on_the_start_keeps_a_verifier_and_the_callback_sends_it(web_client, seam, monkeypatch):
    sent, exchanged = challenged_seam(monkeypatch, seam)
    client = web_client(sign_in_pkce=True)
    assert client.get("/sign-in/go").status_code == 303
    verifier_ = session_of(client)[web.PKCE_VERIFIER]
    state, challenge = sent[-1]
    assert seam.states == []  # the plain sign_in_url is not used
    assert challenge == base64.urlsafe_b64encode(hashlib.sha256(verifier_.encode()).digest()).rstrip(b"=").decode()
    r = client.get("/auth/callback", params={"code": CODE, "state": state})
    assert r.status_code == 303 and exchanged == [(CODE, verifier_)]
    assert web.PKCE_VERIFIER not in session_of(client)  # gone with the state


def test_with_pkce_on_a_failed_state_takes_the_verifier_with_it(web_client, seam, monkeypatch):
    sent, exchanged = challenged_seam(monkeypatch, seam)
    client = web_client(sign_in_pkce=True)
    client.get("/sign-in/go")
    r = client.get("/auth/callback", params={"code": CODE, "state": "not-the-state"})
    assert r.status_code == 400 and exchanged == []
    assert web.PKCE_VERIFIER not in session_of(client) and web.STATE not in session_of(client)


def test_with_pkce_on_an_existing_account_s_session_holds_only_the_four_values(web_client, seam, monkeypatch):
    """tests/test_web.py's four session values, with PKCE on, for a sign-in to an account that exists."""
    sign_in(web_client())  # the account exists, made with PKCE off
    sent, exchanged = challenged_seam(monkeypatch, seam)
    client = web_client(sign_in_pkce=True)
    assert client.get("/sign-in/go").status_code == 303
    assert client.get("/auth/callback", params={"code": CODE, "state": sent[-1][0]}).status_code == 303
    assert set(session_of(client)) == SESSION_KEYS and exchanged[-1][1] is not None


def test_with_pkce_off_nothing_changes(client, seam):
    """Guard: no verifier kept, the plain address, and the exchange given the code alone (the seam takes one). Red on
    the base only by the verifier's key name."""
    assert client.get("/sign-in/go").status_code == 303
    assert web.PKCE_VERIFIER not in session_of(client) and len(seam.states) == 1
    assert client.get("/auth/callback", params={"code": CODE, "state": seam.states[-1]}).status_code == 303


def test_a_start_from_before_the_setting_exchanges_without_a_verifier(web_client, seam, monkeypatch):
    """A state made with PKCE off, come back after it was turned on: the exchange is sent no verifier."""
    off = web_client()
    state = start(off)
    cookie = off.cookies.get(web.SESSION_COOKIE)
    sent, exchanged = challenged_seam(monkeypatch, seam)
    on = web_client(sign_in_pkce=True)
    on.cookies.set(web.SESSION_COOKIE, cookie, domain=on.base_url.host)
    assert on.get("/auth/callback", params={"code": CODE, "state": state}).status_code == 303
    assert exchanged == [(CODE, None)]


def test_the_challenged_address_carries_the_library_s_own_parameters(web_client):
    web_client()  # its settings are the running ones: the client id the address is built with
    query = parse_qs(urlparse(web_auth.challenged_sign_in_url("st", "ch")).query)
    assert query["code_challenge"] == ["ch"] and query["code_challenge_method"] == ["S256"]
    assert query["state"] == ["st"] and "max_age" not in query
    plain = parse_qs(urlparse(web_auth.sign_in_url("st")).query)
    assert "code_challenge" not in plain  # sign_in_url is unchanged


def test_the_exchange_sends_the_verifier_to_the_library(web_client, monkeypatch):
    seen = []

    class Client:
        def __init__(self, **kwargs):
            self.user_management = self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def authenticate_with_code(self, **kwargs):
            seen.append(kwargs)
            user = SimpleNamespace(id="user_01X", email="x@example.com", name="X", first_name=None, last_name=None)
            return SimpleNamespace(user=user, access_token="not-a-jwt")

    web_client()
    monkeypatch.setattr(web_auth, "AsyncWorkOSClient", Client)  # no outside call: the library's client is replaced
    asyncio.run(web_auth._authenticate("c1", "v1"))
    asyncio.run(web_auth._authenticate("c2"))
    assert seen == [{"code": "c1", "code_verifier": "v1"}, {"code": "c2"}]


def _library_class(client_class) -> type:
    """The class the installed library's client gives as user_management, read from its own annotation: no client is
    made and nothing is sent."""
    import inspect
    import typing

    built = inspect.getattr_static(client_class, "user_management")
    return typing.get_type_hints(built.func)["return"]


def test_the_installed_library_takes_the_pkce_parameters_web_auth_sends(web_client, monkeypatch):
    """D26, a guard: every keyword web_auth sends to the library's authenticate_with_code and get_authorization_url is
    a parameter of the installed library's own methods, read with inspect.signature on its classes, code_verifier,
    code_challenge and code_challenge_method among them. The other PKCE tests replace the library's client, so a
    library that renamed a parameter would pass them."""
    import inspect

    sent: dict[str, list] = {"authenticate_with_code": [], "get_authorization_url": []}

    class Client:
        def __init__(self, **kwargs):
            self.user_management = self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def get_authorization_url(self, **kwargs):
            sent["get_authorization_url"].append(kwargs)
            return PROVIDER

        async def authenticate_with_code(self, **kwargs):
            sent["authenticate_with_code"].append(kwargs)
            user = SimpleNamespace(id="user_01X", email="x@example.com", name="X", first_name=None, last_name=None)
            return SimpleNamespace(user=user, access_token="not-a-jwt")

    web_client()
    library = {"authenticate_with_code": _library_class(web_auth.AsyncWorkOSClient),
               "get_authorization_url": _library_class(web_auth.WorkOSClient)}
    monkeypatch.setattr(web_auth, "AsyncWorkOSClient", Client)  # no outside call: the library's clients are replaced
    monkeypatch.setattr(web_auth, "WorkOSClient", Client)
    asyncio.run(web_auth._authenticate("c1", "v1"))
    web_auth.challenged_sign_in_url("st", "ch")
    assert "code_verifier" in sent["authenticate_with_code"][0]
    assert {"code_challenge", "code_challenge_method"} <= set(sent["get_authorization_url"][0])
    for method, calls in sent.items():
        taken = inspect.signature(getattr(library[method], method)).parameters
        for kwargs in calls:
            assert set(kwargs) <= set(taken), (method, set(kwargs) - set(taken))


# ---------------------------------------------------------------- D16, D20: a refused join keeps nothing

def test_a_fresh_account_its_own_join_refuses_is_not_kept(app_settings, monkeypatch):
    """D16, D20: the insert makes the row, then the join under the lock refuses it (here past JOIN_SECONDS, as after a
    stall or a clock step). The answer is SIGN_IN_AGAIN and the transaction rolls back: no account with no choices is
    left, and the sign-up book holds no creation for it."""
    monkeypatch.setattr(web, "JOIN_SECONDS", -1)  # any row is past the join window
    book = web.Signups()
    made = web.make_account(SUBJECT, None, None, list(consent.BOXES), int(time.time()) - 5, book=book)
    assert made is web.SIGN_IN_AGAIN
    assert user_count() == 0 and users.find_user(SUBJECT) is None and list(book.today()) == []


@pytest.fixture
def commits():
    """The database commits made while the test runs."""
    seen = []

    def saw(conn):
        seen.append(None)

    engine = db.get_engine()
    event.listen(engine, "commit", saw)
    yield seen
    event.remove(engine, "commit", saw)


@pytest.mark.parametrize("way", JOIN_WAYS)
def test_a_join_refused_on_a_row_found_commits_nothing_and_answers_as_before(make_user, monkeypatch, commits, way):
    """D16: the row found (by the insert, or after the insert meets it) and refused under the lock: SIGN_IN_AGAIN as
    before, the row kept as it was, no yes, and its transaction left by rollback, never by commit."""
    row = joining_row(make_user, monkeypatch, way)
    monkeypatch.setattr(web, "JOIN_SECONDS", -1)
    commits.clear()
    assert hold(row) is web.SIGN_IN_AGAIN
    assert commits == []
    assert only_user().id == row.id and all(at is None for at in consent.state(row.id).values())


@pytest.mark.parametrize("way", JOIN_WAYS)
def test_a_join_that_is_not_refused_still_commits_its_yeses(make_user, monkeypatch, commits, way):
    """Guard: a held post joining a row a moment old, with no box 1, gives its yeses and signs in, as before."""
    row = joining_row(make_user, monkeypatch, way)
    made = hold(row)
    assert not isinstance(made, dict) and made.id == row.id
    assert commits and all(at is not None for at in consent.state(row.id).values())


# ---------------------------------------------------------------- D19: the address map trimmed in place

def test_past_the_tracked_addresses_the_map_is_trimmed_in_place(monkeypatch):
    """D19: with no sweep due, forgetting the oldest addresses drops them from the map it holds, with no copy, and
    every address forgotten past the cap goes in one take."""
    now = [1000.0]
    monkeypatch.setattr(web, "gate_clock", lambda: now[0])
    monkeypatch.setattr(web, "PAGE_SWEEP_AT", 10_000)  # no sweep in this test
    monkeypatch.setattr(web, "ADDRESSES_TRACKED", 5)
    book = web.Addresses()
    held = book._seen
    for address in ("a", "b", "c", "d", "e"):
        assert book.take(address) is None
    assert book._seen is held
    book.take("f")
    assert book._seen is held and list(held) == ["b", "c", "d", "e", "f"]
    monkeypatch.setattr(web, "ADDRESSES_TRACKED", 2)  # the cap lowered: three must go at the next take
    book.take("c")
    assert book._seen is held and list(held) == ["f", "c"]


def test_agree_s_refusal_on_the_insert_meeting_the_row_is_answered_and_rolled_back(make_user, monkeypatch, commits):
    """D16: the insert meets the row, and agree refuses the yeses under the lock: its refusal is the answer, as before,
    and the transaction is left by rollback, never by commit."""
    row = joining_row(make_user, monkeypatch, JOIN_WAYS[1])
    refusal = {"error": "refused", "message": "Refused.", "fix": "None."}
    monkeypatch.setattr(consent, "agree", lambda *args, **kwargs: refusal)
    commits.clear()
    assert hold(row) is refusal
    assert commits == [] and only_user().id == row.id


# ---------------------------------------------------------------- D16 with D31: box 1 keeps the callback's sign-in time

BOX_1_LATE = web.FRESH_SIGN_IN_SECONDS + 60  # past the fresh window, well inside HELD_SECONDS


def held_as(client, subject: str, signed_in_at: int) -> None:
    """A held new person's cookie for this subject, held at signed_in_at, with a form token."""
    plant_session(client, {web.NEW_SUBJECT: subject, web.SIGNED_IN_AT: signed_in_at, "csrf": FORM_TOKEN})


def is_asked_again(r) -> bool:
    return r.status_code == 303 and r.headers["location"].endswith("/sign-in?to=0")


def test_box_1_given_past_the_fresh_window_keeps_the_callback_s_time_so_export_asks_again(client):
    """D31: the session box 1 makes keeps the sign-in time the callback held, so a person who gives box 1 more than
    FRESH_SIGN_IN_SECONDS after the provider is asked to sign in again by Export. Before, box 1 stamped the time anew."""
    held_at = int(time.time()) - BOX_1_LATE
    held_as(client, SUBJECT, held_at)
    r = client.post("/consent", data={"csrf_token": FORM_TOKEN, **{box: "yes" for box in ALL}})
    assert r.status_code == 303 and r.headers["location"] == SITE + "/your-ai"
    assert session_of(client)[web.SIGNED_IN_AT] == held_at and session_of(client)[web.USER] == only_user().id
    assert is_asked_again(post(client, "/settings/export"))


@pytest.mark.parametrize("way", JOIN_WAYS)
def test_box_1_that_joins_a_row_keeps_the_callback_s_time_too(client, make_user, monkeypatch, way):
    """D31: the same when the join finds the account another post made a moment ago, by the insert's find or after
    the insert meets the row (the IntegrityError path)."""
    row = joining_row(make_user, monkeypatch, way)
    held_at = int(time.time()) - BOX_1_LATE
    held_as(client, row.subject, held_at)
    r = client.post("/consent", data={"csrf_token": FORM_TOKEN, **{box: "yes" for box in ALL}})
    assert r.status_code == 303 and session_of(client)[web.USER] == row.id
    assert session_of(client)[web.SIGNED_IN_AT] == held_at
    assert is_asked_again(post(client, "/settings/export"))


def test_box_1_inside_the_fresh_window_exports_at_once_a_guard(client):
    """Guard: a person who gives box 1 a moment after the provider exports with no second sign-in."""
    held_as(client, SUBJECT, int(time.time()) - 5)
    assert client.post("/consent", data={"csrf_token": FORM_TOKEN, **{box: "yes" for box in ALL}}).status_code == 303
    r = post(client, "/settings/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"


@pytest.mark.parametrize("way", JOIN_WAYS)
def test_a_sign_out_after_the_callback_still_refuses_box_1_s_session_a_guard(client, make_user, monkeypatch, way):
    """Guard: the row the join reaches was signed out on another device after the callback held this sign-in: no
    session, no yes, on to sign in."""
    row = joining_row(make_user, monkeypatch, way)
    held_at = int(time.time()) - BOX_1_LATE
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == row.id).values(signed_out_at=db.utcnow() - timedelta(seconds=30)))
    held_as(client, row.subject, held_at)
    r = client.post("/consent", data={"csrf_token": FORM_TOKEN, **{box: "yes" for box in ALL}})
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"
    assert session_of(client) == {} and events() == []


def test_a_sign_out_after_box_1_s_join_refuses_the_session_it_made(client, make_user, monkeypatch):
    """A sign-out that lands after the join and before the session is used: the session keeps the callback's time,
    which is before the sign-out, so it is refused. Box 1's stamp is never earlier than the last sign-out plus one
    second (web.sign_in_time), and never later than the callback's when nothing came between. The refusal holds on the
    base too (a guard); the last two lines are red there, as sign_in_time takes no held time."""
    held_at = int(time.time()) - BOX_1_LATE
    held_as(client, SUBJECT, held_at)
    assert client.post("/consent", data={"csrf_token": FORM_TOKEN, **{box: "yes" for box in ALL}}).status_code == 303
    web.mark_signed_out(only_user().id)
    r = client.get("/today")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in" and session_of(client) == {}
    out = datetime.fromtimestamp(held_at + 100, timezone.utc)
    user = SimpleNamespace(signed_out_at=out)
    assert web.sign_in_time(user, held_at) == held_at + 101  # a stamp is never at or before a sign-out
    assert web.sign_in_time(SimpleNamespace(signed_out_at=None), held_at) == held_at


def test_the_consent_form_is_drawn_from_one_statement_and_nothing_read_after_it(client, monkeypatch):
    """D24: the page's one read of the choices is one statement on consent_event, inside consent.drawn_choices, and
    the form shows what that statement gave: an event written once it has returned (box 3 given) is not on the form,
    neither as a ticked box nor in the drawn stamp. Two reads, one for the choices and one for the stamp, fail here."""
    sign_in(client)
    user = only_user()
    consent.take_back(user.id, "assistant")
    newest = consent.newest_event(user.id)
    real, reading, inside, answers = consent.drawn_choices, [], [], []

    def saw(conn, cursor, statement, *args):
        if threading.current_thread() in reading:
            inside.append(" ".join(statement.split()))

    def drawn(user_id, s=None):
        if s is not None:  # the read itself, in the session drawn_choices opened
            return real(user_id, s)
        reading.append(threading.current_thread())
        try:
            answer = real(user_id)
        finally:
            reading.remove(threading.current_thread())
        answers.append(answer)
        consent.agree(user_id, ["assistant"])  # a newer event, once the one read has returned
        return answer

    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", saw)
    monkeypatch.setattr(consent, "drawn_choices", drawn)
    try:
        r = client.get("/consent")
    finally:
        event.remove(engine, "before_cursor_execute", saw)
    assert r.status_code == 200 and len(answers) == 1
    assert len(inside) == 1 and "FROM consent_event" in inside[0], inside
    assert consent.newest_event(user.id) > newest and consent.state(user.id)["assistant"] is not None
    assert drawn_of(r.text) == f"{consent.POLICY_DATE.isoformat()}:{newest}"
    assert 'name="assistant" value="yes" checked' not in choices_form(r.text)
