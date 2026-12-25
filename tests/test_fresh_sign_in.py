"""Security part 2, a fresh sign-in (docs/contracts/security-part-2.md, package E: D31, with the parts of D17, D19 and
D27 that name it).

Export, delete account and every owner route, pages and posts, ask for a sign-in no older than
web.FRESH_SIGN_IN_SECONDS: each route that asks and none other, the Sign in again page, the provider asked with
max_age=0, the landings back on the action, the action dropped for another account, a new person or no asking account
kept, no export spent by a stale press, the delete hold let go, the owner check first, the take-backs never asked.

No outside request: the provider's delete, the code exchange (tests/test_web.py's seam) and USDA are replaced here. An
old sign-in is a day old, inside the session's 14 days. A test that holds on the base of this item says so in its name
or docstring ("Guard").
"""

import base64
import inspect
import json
import logging
import re
import time
from urllib.parse import parse_qs, urlparse

import itsdangerous
import pytest
from sqlalchemy import func, select, update

from app import db, services, web, web_auth
from app.models import ConsentEvent, Feedback, User
from tests.live import Bodyweight
from app.services import account, consent, usda

from .test_owner_accounts import OWNER, fixed  # noqa: F401 - fixture
from .test_web import (  # noqa: F401 - fixtures
    CODE, PROVIDER, WEB, client, only_user, plant_session, post, seam, session_of, sign_in, user_count, web_client,
)
from .conftest import settings

OLD = 24 * 3600  # a sign-in a day old: far past the fresh window, well inside the session's 14 days


@pytest.fixture(autouse=True)
def no_outside(monkeypatch):
    """No request leaves the test: the provider's delete and USDA. The exchange is the seam's."""
    async def deleted(subject):
        return None

    def no_usda(*args, **kwargs):
        raise AssertionError("a request reached USDA")

    monkeypatch.setattr(web_auth, "delete_identity", deleted)
    monkeypatch.setattr(usda, "urlopen", no_usda)


@pytest.fixture
def fresh(seam, monkeypatch):
    """The seam, with the fresh sign-in address recorded as well (raising=False: the base has no such function)."""
    seam.fresh = []

    def url(state):
        seam.fresh.append(state)
        return f"{PROVIDER}?state={state}&max_age=0"

    monkeypatch.setattr(web_auth, "fresh_sign_in_url", url, raising=False)
    return seam


def aged(client, seconds: int) -> None:
    """The session as it is, its sign-in time moved seconds into the past."""
    s = session_of(client)
    s[web.SIGNED_IN_AT] = int(time.time()) - seconds
    plant_session(client, s)


def asked(r, to: int) -> bool:
    """r is the redirect to Sign in again for the action of that index."""
    return r.status_code == 303 and r.headers["location"].endswith(f"/sign-in?to={to}")


def again(client, fresh, to: int, code: str = CODE):
    """The Sign in again round from the page's own form: (the start's answer, the callback's answer)."""
    page = client.get(f"/sign-in?to={to}")
    assert page.status_code == 200 and "Sign in again" in page.text, page.status_code
    fields = dict(re.findall(r'<input type="hidden" name="(again|to)" value="([^"]*)">', page.text))
    go = client.get("/sign-in/go", params=fields)
    assert go.status_code == 303, go.status_code
    state = parse_qs(urlparse(go.headers["location"]).query)["state"][0]
    return go, client.get("/auth/callback", params={"code": code, "state": state})


def no_box_1(uid: int) -> None:
    with db.session_scope() as s:
        s.execute(ConsentEvent.__table__.delete().where(ConsentEvent.user_id == uid))


def suspend(uid: int) -> None:
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == uid).values(status="suspended", status_reason="test",
                                                            status_at=db.utcnow()))


def zip_of(r) -> bool:
    return r.status_code == 200 and r.headers["content-type"] == "application/zip"


# ---------------------------------------------------------------- the page and the start

def test_sign_in_again_is_only_for_a_signed_in_person_with_its_words(client, fresh):
    r = client.get("/sign-in?to=0")
    assert r.status_code == 200 and "Sign in again" not in r.text and 'name="again"' not in r.text  # the plain page
    sign_in(client)
    r = client.get("/sign-in?to=1")
    assert r.status_code == 200 and "<h1>Sign in again</h1>" in r.text
    assert "For this, Spotter asks you to sign in again." in r.text
    assert "Tick Keep me signed in again if you want it on this device." in r.text
    assert '<input type="hidden" name="again" value="1">' in r.text
    assert '<input type="hidden" name="to" value="1">' in r.text
    assert 'name="keep"' in r.text  # the box is there, unticked, as on the plain page
    for to in ("9", "x", "", "-1"):  # no such action: a signed-in person goes on to Today, as before
        r = client.get("/sign-in", params={"to": to})
        assert r.status_code == 303 and r.headers["location"].endswith("/today"), to


def test_a_fresh_start_asks_the_provider_with_max_age_0_and_keeps_its_start_and_asker(client, fresh):
    sign_in(client)
    uid = only_user().id
    go = client.get("/sign-in/go", params={"again": "1", "to": "0"})
    assert go.status_code == 303 and "max_age=0" in go.headers["location"] and len(fresh.fresh) == 1
    s = session_of(client)
    assert s[web.STATE] == fresh.fresh[0] and s[web.STATE_ASKER] == uid
    assert isinstance(s[web.STATE_STARTED], int) and abs(time.time() - s[web.STATE_STARTED]) < 5
    assert s[web.USER] == uid  # still signed in until the provider sends the person back


def test_a_fresh_start_asked_for_by_someone_signed_out_is_an_ordinary_sign_in(client, fresh):
    r = client.get("/sign-in/go", params={"again": "1", "to": "1"})
    assert r.status_code == 303 and fresh.fresh == [] and len(fresh.states) == 1  # sign_in_url, not the fresh one
    s = session_of(client)
    assert web.STATE_ASKER not in s and web.STATE_STARTED not in s and ".to" not in s[web.STATE]


def test_an_ordinary_start_drops_an_earlier_start_s_time_and_asker(client, fresh):
    plant_session(client, {web.STATE: "earlier", web.STATE_STARTED: int(time.time()), web.STATE_ASKER: 7})
    assert client.get("/sign-in/go").status_code == 303
    s = session_of(client)
    assert web.STATE_STARTED not in s and web.STATE_ASKER not in s


def test_without_again_a_signed_in_start_still_goes_to_today(client, fresh):
    """Guard: /sign-in/go?to=N alone, signed in, is the old answer."""
    sign_in(client)
    r = client.get("/sign-in/go", params={"to": "0"})
    assert r.status_code == 303 and r.headers["location"].endswith("/today") and getattr(fresh, "fresh", []) == []


# ---------------------------------------------------------------- D17: the start's own time, gone with the state

def test_a_signed_in_start_ages_from_its_own_start_and_the_time_goes_with_the_state(client, fresh):
    sign_in(client)
    exchanged = list(fresh.codes)
    client.get("/sign-in/go", params={"again": "1", "to": "0"})
    s = session_of(client)
    s[web.STATE_STARTED] = int(time.time()) - web.STATE_SECONDS - 5  # the start is too old; the cookie is signed now
    plant_session(client, s)
    r = client.get("/auth/callback", params={"code": CODE, "state": s[web.STATE]})
    assert r.status_code == 400 and fresh.codes == exchanged  # refused before any exchange
    after = session_of(client)
    assert web.STATE not in after and web.STATE_STARTED not in after and web.STATE_ASKER not in after
    assert after[web.USER] == only_user().id  # the sign-in it had stays


def test_a_signed_in_start_s_own_time_comes_before_the_cookie_s(client, fresh, monkeypatch):
    """A cookie signed long ago carrying a start made a moment ago: the start's own time is the state's age."""
    sign_in(client)
    client.get("/sign-in/go", params={"again": "1", "to": "0"})
    s = session_of(client)
    signer = itsdangerous.TimestampSigner(settings(**WEB).session_key)
    monkeypatch.setattr(signer, "get_timestamp", lambda: int(time.time()) - web.STATE_SECONDS - 100)
    client.cookies.clear()
    client.cookies.set(web.SESSION_COOKIE, signer.sign(base64.b64encode(json.dumps(s).encode())).decode(),
                       domain=client.base_url.host)
    r = client.get("/auth/callback", params={"code": CODE, "state": s[web.STATE]})
    assert r.status_code == 303 and r.headers["location"].endswith("/settings")


# ---------------------------------------------------------------- D19: a fresh start is counted by address

def test_a_fresh_start_is_counted_by_the_address_gate(client, fresh, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(web, "ADDRESS_LIMIT", 1)
    one = {"x-real-ip": "203.0.113.9"}
    assert client.get("/sign-in/go", params={"again": "1", "to": "0"}, headers=one).status_code == 303
    r = client.get("/sign-in/go", params={"again": "1", "to": "0"}, headers=one)
    assert r.status_code == 429 and len(fresh.fresh) == 1


# ---------------------------------------------------------------- export

def test_a_stale_export_goes_round_and_lands_on_settings(client, fresh):
    sign_in(client)
    aged(client, OLD)
    assert asked(post(client, "/settings/export"), 0)
    go, back = again(client, fresh, 0)
    assert "max_age=0" in go.headers["location"]
    assert back.status_code == 303 and back.headers["location"].endswith("/settings")
    assert zip_of(post(client, "/settings/export"))


def test_a_fresh_sign_in_exports_and_asks_nothing(client, fresh):
    """Guard: a sign-in made a moment ago exports at once."""
    sign_in(client)
    assert zip_of(post(client, "/settings/export")) and getattr(fresh, "fresh", []) == []


def test_the_window_is_fresh_sign_in_seconds(client, fresh):
    sign_in(client)
    aged(client, web.FRESH_SIGN_IN_SECONDS - 5)
    assert zip_of(post(client, "/settings/export"))
    aged(client, web.FRESH_SIGN_IN_SECONDS + 5)
    assert asked(post(client, "/settings/export"), 0)


def test_a_stale_export_press_costs_none_of_the_hourly_exports(client, fresh, monkeypatch):
    sign_in(client)
    aged(client, OLD)
    monkeypatch.setattr(web, "EXPORTS_AN_HOUR", 1)
    for _ in range(3):
        assert asked(post(client, "/settings/export"), 0)
    aged(client, 0)
    assert zip_of(post(client, "/settings/export"))  # the one export of the hour is still there


def test_an_export_by_a_suspended_person_after_a_fresh_sign_in(client, fresh):
    sign_in(client)
    suspend(only_user().id)
    aged(client, OLD)
    assert asked(post(client, "/settings/export"), 0)
    _, back = again(client, fresh, 0)
    assert back.status_code == 303 and back.headers["location"].endswith("/settings")
    landed = client.get("/settings")
    assert landed.status_code == 403 and 'action="/settings/export"' in landed.text  # the suspended page has Export
    assert zip_of(post(client, "/settings/export"))


def test_an_export_by_a_person_with_no_box_1_after_a_fresh_sign_in(client, fresh):
    sign_in(client)
    no_box_1(only_user().id)
    aged(client, OLD)
    assert asked(post(client, "/settings/export"), 0)
    _, back = again(client, fresh, 0)
    assert back.status_code == 303 and back.headers["location"].endswith("/settings")
    assert client.get("/settings").headers["location"].endswith("/consent")  # Export is on the choices page there
    assert 'action="/settings/export"' in client.get("/consent").text
    assert zip_of(post(client, "/settings/export"))


# ---------------------------------------------------------------- delete account, and the hold (D27)

def test_the_delete_page_asks_when_opened_and_when_posted(client, fresh):
    sign_in(client)
    uid = only_user().id
    aged(client, OLD)
    assert asked(client.get("/settings/delete"), 1)
    assert asked(post(client, "/settings/delete", key="a" * 32), 1)
    with db.session_scope() as s:
        assert s.get(User, uid).delete_started_at is None  # nothing marked


def test_a_press_sent_to_sign_in_again_lets_the_hold_go_and_the_press_after_deletes(client, fresh):
    sign_in(client)
    uid = only_user().id
    aged(client, OLD)
    assert asked(post(client, "/settings/delete"), 1)
    assert account.deleting_now(uid) is False  # the press's hold was let go
    assert account.take_hold(uid) is True  # and is free to take
    account.let_go(uid)
    _, back = again(client, fresh, 1)
    assert back.status_code == 303 and back.headers["location"].endswith("/settings/delete")
    assert client.get("/settings/delete").status_code == 200
    r = post(client, "/settings/delete")
    assert r.status_code == 200 and "Your account is deleted" in r.text and user_count() == 0


@pytest.mark.parametrize("change", ["no box 2", "no box 1", "suspended"])
def test_a_fresh_sign_in_for_a_delete_lands_on_it_whatever_the_boxes_or_status(client, fresh, change):
    sign_in(client)
    uid = only_user().id
    if change == "no box 2":
        consent.take_back(uid, "health")
    elif change == "no box 1":
        no_box_1(uid)
    else:
        suspend(uid)
    aged(client, OLD)
    assert asked(client.get("/settings/delete"), 1)
    _, back = again(client, fresh, 1)
    assert back.status_code == 303 and back.headers["location"].endswith("/settings/delete")
    assert client.get("/settings/delete").status_code == 200


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_while_a_delete_runs_an_old_sign_in_is_told_being_deleted_not_sent_to_sign_in(client, fresh, method):
    sign_in(client)
    uid = only_user().id
    aged(client, OLD)
    with account.deleting(uid) as first:
        assert first is True
        r = client.get("/settings/delete") if method == "GET" else post(client, "/settings/delete")
        assert account.deleting_now(uid)  # the second press left the first one's hold alone
    assert r.status_code == 409 and "Being deleted" in r.text
    assert user_count() == 1


# ---------------------------------------------------------------- the action dropped

@pytest.mark.parametrize("boxes, lands", [(consent.BOXES, "/today"), (consent.BOXES[:1], "/consent")])
def test_a_fresh_sign_in_back_for_another_account_drops_the_action(client, fresh, make_user, boxes, lands):
    sign_in(client)
    asker = only_user().id
    other = make_user("user_01OTHER", agreed=False)
    assert "error" not in consent.agree(other.id, list(boxes))
    aged(client, OLD)
    assert asked(client.get("/settings/delete"), 1)
    fresh.identity = web_auth.Identity("user_01OTHER", "o@example.com", "Other", None)
    _, back = again(client, fresh, 1)
    assert back.status_code == 303 and back.headers["location"].endswith(lands)  # where any sign-in of it lands
    assert session_of(client)[web.USER] == other.id != asker


def test_a_fresh_sign_in_back_for_a_new_person_drops_the_action(client, fresh):
    sign_in(client)
    aged(client, OLD)
    fresh.identity = web_auth.Identity("user_01NEWONE", "n@example.com", "New", None)
    _, back = again(client, fresh, 1)
    assert back.status_code == 303 and back.headers["location"].endswith("/consent")  # held, as any new person
    s = session_of(client)
    assert s[web.NEW_SUBJECT] == "user_01NEWONE" and web.USER not in s and user_count() == 1


def test_a_fresh_start_with_its_asker_gone_is_an_ordinary_sign_in(client, fresh):
    sign_in(client)
    aged(client, OLD)
    client.get("/sign-in/go", params={"again": "1", "to": "1"})
    s = session_of(client)
    del s[web.STATE_ASKER]
    plant_session(client, s)
    r = client.get("/auth/callback", params={"code": CODE, "state": s[web.STATE]})
    assert r.status_code == 303 and r.headers["location"].endswith("/today")


@pytest.mark.parametrize("asker", [None, "2", True])
def test_a_state_planted_with_an_action_and_no_asking_account_drops_it(client, fresh, make_user, asker):
    """An asker that is missing, not a number, or True is no asking account. The missing case is a guard: the base
    has no actions, so it lands on Today there too."""
    uid = make_user(subject="user_01WEB").id
    state = "s" * 43 + ".to1"
    planted = {web.STATE: state} if asker is None else {web.STATE: state, web.STATE_ASKER: asker}
    plant_session(client, planted)
    r = client.get("/auth/callback", params={"code": CODE, "state": state})
    assert r.status_code == 303 and r.headers["location"].endswith("/today")
    assert session_of(client)[web.USER] == uid


@pytest.mark.parametrize("ending, lands", [(".to1", "/settings/delete"), (".to1.keep", "/settings/delete"),
                                           (".keep", "/today"), ("", "/today"), (".to9", "/today"),
                                           (".keep.to1", "/today"), (".tox", "/today")])
def test_a_state_s_action_is_read_with_its_asker(client, fresh, make_user, ending, lands):
    uid = make_user(subject="user_01WEB").id
    state = "s" * 43 + ending
    plant_session(client, {web.STATE: state, web.STATE_ASKER: uid, web.STATE_STARTED: int(time.time())})
    r = client.get("/auth/callback", params={"code": CODE, "state": state})
    assert r.status_code == 303 and r.headers["location"].endswith(lands)
    assert ("max-age" in r.headers.get("set-cookie", "").lower()) == ending.endswith(".keep")


def test_a_return_stamps_a_fresh_sign_in_time_so_the_action_does_not_ask_again(client, fresh):
    sign_in(client)
    aged(client, OLD)
    again(client, fresh, 0)
    assert abs(time.time() - session_of(client)[web.SIGNED_IN_AT]) < 5
    assert zip_of(post(client, "/settings/export"))


def test_a_kept_tick_on_sign_in_again_is_kept(client, fresh):
    sign_in(client)
    aged(client, OLD)
    go = client.get("/sign-in/go", params={"again": "1", "to": "0", "keep": "on"})
    state = parse_qs(urlparse(go.headers["location"]).query)["state"][0]
    back = client.get("/auth/callback", params={"code": CODE, "state": state})
    assert back.headers["location"].endswith("/settings") and "max-age" in back.headers["set-cookie"].lower()


# ---------------------------------------------------------------- the take-backs never ask

def test_a_stale_take_back_is_one_press_guard(client, fresh):
    """Guard: the two take-backs ask for no fresh sign-in; an old sign-in still takes back and erases."""
    sign_in(client)
    user = only_user()
    assert "error" not in services.log_bodyweight(user.id, {"kg": 80}, "web")
    aged(client, OLD)
    for path in ("/settings/stop-assistant", "/settings/stop-health"):
        r = post(client, path)
        assert r.status_code == 303 and "/sign-in" not in r.headers["location"], path
    assert getattr(fresh, "fresh", []) == []
    with db.session_scope() as s:
        assert s.scalar(select(func.count()).select_from(Bodyweight)) == 0
    given = consent.state(user.id)
    assert given["health"] is None and given["assistant"] is None


# ---------------------------------------------------------------- the owner's routes

def test_the_owner_with_an_old_sign_in_is_sent_round_from_each_owner_page(web_client, fresh, fixed):
    client = web_client(owner_user_id=OWNER)
    sign_in(client)
    aged(client, OLD)
    for path, to in (("/owner/accounts", 2), ("/owner/calls", 3), ("/owner/feedback", 4)):
        assert asked(client.get(path), to), path
    _, back = again(client, fresh, 3)
    assert back.status_code == 303 and back.headers["location"].endswith("/owner/calls")
    assert client.get("/owner/calls").status_code == 200


def test_a_stale_owner_post_changes_nothing_and_lands_on_its_page(web_client, fresh, fixed, make_user):
    client = web_client(owner_user_id=OWNER)
    sign_in(client)
    bea = make_user(email="bea@example.com")
    with db.session_scope() as s:
        s.add(Feedback(user_id=bea.id, text="A note.", dedupe_key=f"{bea.id}-note", created_at=db.utcnow(), doing="",
                       expected="", happened=""))
    with db.session_scope() as s:
        note = s.scalar(select(Feedback.id))
    aged(client, OLD)
    r = post(client, "/owner/accounts/status", account_id=str(bea.id), action="suspend", reason="Spam calls")
    assert asked(r, 2)
    r = post(client, "/owner/feedback/delete", ids=str(note))
    assert asked(r, 4)
    with db.session_scope() as s:
        assert s.get(User, bea.id).status == "active" and s.get(Feedback, note) is not None


def test_a_non_owner_gets_the_404_before_the_consent_gates_and_the_mark(web_client, fresh):
    client = web_client(owner_user_id="user_01SOMEONEELSE")
    sign_in(client)
    uid = only_user().id
    no_box_1(uid)
    for path in ("/owner/accounts", "/owner/calls", "/owner/feedback"):
        assert client.get(path).status_code == 404, path  # never sent to the choices page
    for path, data in (("/owner/accounts/status", {"account_id": str(uid), "action": "suspend", "reason": "x"}),
                       ("/owner/feedback/delete", {"ids": "1"})):
        assert post(client, path, **data).status_code == 404, path  # a valid form token, then the 404
    aged(client, OLD)
    assert client.get("/owner/accounts").status_code == 404  # an old sign-in too: never asked to sign in
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == uid).values(delete_started_at=db.utcnow()))
    assert client.get("/owner/accounts").status_code == 404  # before the mark's fixed words
    assert post(client, "/owner/feedback/delete", ids="1").status_code == 404
    assert getattr(fresh, "fresh", []) == []


def test_the_owner_without_box_1_goes_to_the_choices_first_then_is_asked_again(web_client, fresh, make_user, fixed):
    """The owner check, then the consent gates for the owner, then the fresh sign-in. The first half (the choices
    page before anything, an old sign-in or not) holds on the base too."""
    client = web_client(owner_user_id=OWNER)
    user = make_user(subject=OWNER, agreed=False, time_zone="UTC")
    sign_in(client, agree=False)
    old = session_of(client)
    old[web.SIGNED_IN_AT] = int(time.time()) - OLD
    plant_session(client, old)
    r = client.get("/owner/accounts")
    assert r.status_code == 303 and r.headers["location"].endswith("/consent")
    consent.agree(user.id, ("terms",))
    assert asked(client.get("/owner/accounts"), 2)  # with box 1, the old sign-in is asked again


# ---------------------------------------------------------------- the routes that ask, and no other

def filled(path: str) -> str:
    values = {"date": "2026-01-05", "kind": "bodyweight", "lift": "bench"}
    return re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), "1"), path)


def test_only_export_delete_and_the_owner_routes_ask(web_client, fresh, fixed):
    client = web_client(owner_user_id=OWNER)
    sign_in(client)
    aged(client, OLD)
    token = session_of(client)["csrf"]
    asking, landing = set(), {}
    for path, _, methods in [*web.PAGES, *web.OWNER_PAGES]:
        for method in methods:
            r = client.request(method, filled(path), data={"csrf_token": token} if method == "POST" else None)
            location = r.headers.get("location", "") if r.status_code == 303 else ""
            if "/sign-in?to=" in location:
                asking.add((path, method))
                landing[path] = int(location.rsplit("=", 1)[1])
    assert asking == {("/settings/export", "POST"), ("/settings/delete", "GET"), ("/settings/delete", "POST"),
                      ("/owner/accounts", "GET"), ("/owner/accounts/status", "POST"), ("/owner/calls", "GET"),
                      ("/owner/feedback", "GET"), ("/owner/feedback/delete", "POST")}
    assert {path: web.FRESH_TARGETS[to] for path, to in landing.items()} == {
        "/settings/export": "/settings", "/settings/delete": "/settings/delete", "/owner/accounts": "/owner/accounts",
        "/owner/accounts/status": "/owner/accounts", "/owner/calls": "/owner/calls",
        "/owner/feedback": "/owner/feedback", "/owner/feedback/delete": "/owner/feedback"}
    gets = {path for path, _, methods in [*web.PAGES, *web.OWNER_PAGES] if "GET" in methods}
    assert set(web.FRESH_TARGETS) <= gets  # each landing is a page that is opened by GET
    assert user_count() == 1


# ---------------------------------------------------------------- the line

def test_each_fresh_sign_in_asked_for_logs_one_line_naming_the_action(web_client, fresh, fixed, caplog):
    client = web_client(owner_user_id=OWNER)
    sign_in(client)
    aged(client, OLD)
    with caplog.at_level(logging.INFO, logger="spotter"):
        post(client, "/settings/export")
        client.get("/settings/delete")
        post(client, "/settings/delete")
        client.get("/owner/accounts")
        post(client, "/owner/accounts/status", account_id="1", action="lift")
        client.get("/owner/calls")
        client.get("/owner/feedback")
        post(client, "/owner/feedback/delete", ids="1")
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("Fresh sign-in asked for")]
    assert lines == ["Fresh sign-in asked for: export", "Fresh sign-in asked for: delete",
                     "Fresh sign-in asked for: delete", "Fresh sign-in asked for: owner accounts",
                     "Fresh sign-in asked for: owner suspend or lift", "Fresh sign-in asked for: owner calls",
                     "Fresh sign-in asked for: owner feedback", "Fresh sign-in asked for: owner feedback delete"]
    assert not any(OWNER in line or "asha" in line.lower() for line in lines)


# ---------------------------------------------------------------- the provider's address, and PKCE

def test_sign_in_url_is_unchanged():
    """Guard: max_age=0 has a function of its own."""
    assert str(inspect.signature(web_auth.sign_in_url)) == "(state: str) -> str"


def test_the_fresh_addresses_carry_max_age_0_by_the_library_s_own_parameters(web_client, monkeypatch):
    web_client()  # its settings are the running ones: the client id and the site the address is built with
    query = parse_qs(urlparse(web_auth.fresh_sign_in_url("st")).query)
    assert query["max_age"] == ["0"] and query["state"] == ["st"] and "code_challenge" not in query
    query = parse_qs(urlparse(web_auth.challenged_sign_in_url("st", "ch", fresh=True)).query)
    assert query["max_age"] == ["0"] and query["code_challenge"] == ["ch"]
    assert query["code_challenge_method"] == ["S256"]
    assert "max_age" not in parse_qs(urlparse(web_auth.challenged_sign_in_url("st", "ch")).query)

    sent = []
    real = web_auth.WorkOSClient

    class Recorder:
        def __init__(self, **values):
            self.user_management = self

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def get_authorization_url(self, **kwargs):
            sent.append(kwargs)
            return PROVIDER

    monkeypatch.setattr(web_auth, "WorkOSClient", Recorder)  # no outside call: the library's client is replaced
    web_auth.fresh_sign_in_url("st")
    web_auth.challenged_sign_in_url("st", "ch", fresh=True)
    with real(api_key="k", client_id="c") as library:  # built, never asked: no outside call
        taken = inspect.signature(library.user_management.get_authorization_url).parameters
    for kwargs in sent:
        assert kwargs["max_age"] == 0 and set(kwargs) <= set(taken), set(kwargs) - set(taken)


def test_with_pkce_on_a_fresh_start_sends_its_challenge_and_max_age_and_the_verifier_comes_back(
        web_client, fresh, monkeypatch):
    sent, exchanged, identity = [], [], fresh.identity

    def challenged(state, challenge, fresh=False):  # the real one's parameters, fresh among them
        sent.append((state, challenge, fresh))
        return f"{PROVIDER}?state={state}&code_challenge={challenge}" + ("&max_age=0" if fresh else "")

    async def exchange(code, verifier=None):
        exchanged.append((code, verifier))
        return identity

    monkeypatch.setattr(web_auth, "challenged_sign_in_url", challenged)
    monkeypatch.setattr(web_auth, "exchange", exchange)
    client = web_client(sign_in_pkce=True)
    sign_in(client)
    assert sent[-1][2] is False  # the ordinary start: no max_age
    aged(client, OLD)
    go, back = again(client, fresh, 0)
    state, challenge, was_fresh = sent[-1]
    assert was_fresh is True and "max_age=0" in go.headers["location"] and fresh.fresh == []
    assert exchanged[-1][0] == CODE and exchanged[-1][1] is not None
    assert back.status_code == 303 and back.headers["location"].endswith("/settings")
    assert web.PKCE_VERIFIER not in session_of(client)


# ---------------------------------------------------------------- the owner's three actions are the owner's alone

OWNERS = ["user_01SOMEONEELSE", None]  # OWNER_USER_ID naming another account, and unset
OWNER_INDEXES = (2, 3, 4)
NO_SUCH = 5  # an index FRESH_TARGETS does not have


def answer(r) -> tuple:
    """What a sign-in step answered, as a person sees it: the status, where it sends, and whether it is the Sign in
    again page with an action on its form."""
    return r.status_code, r.headers.get("location"), "Sign in again" in r.text, 'name="again"' in r.text


def test_the_three_owner_targets_are_the_owner_pages():
    """Guard: the indexes the tests below name are the three owner pages, and NO_SUCH is past the last action."""
    assert [web.FRESH_TARGETS[i] for i in OWNER_INDEXES] == ["/owner/accounts", "/owner/calls", "/owner/feedback"]
    assert NO_SUCH == len(web.FRESH_TARGETS)


@pytest.mark.parametrize("owner", OWNERS, ids=["another owner", "no owner"])
def test_a_non_owner_s_sign_in_again_page_for_an_owner_page_is_an_unknown_action(web_client, fresh, owner):
    """D31: for a signed-in person who is not the owner, ?to= naming an owner page answers as an index FRESH_TARGETS
    does not have: on to Today. Signed out, the plain page, as before."""
    client = web_client(owner_user_id=owner)
    signed_out = {to: answer(client.get("/sign-in", params={"to": str(to)})) for to in (*OWNER_INDEXES, NO_SUCH)}
    assert all(signed_out[to] == signed_out[NO_SUCH] for to in OWNER_INDEXES), signed_out
    sign_in(client)
    signed_in = {to: answer(client.get("/sign-in", params={"to": str(to)})) for to in (*OWNER_INDEXES, NO_SUCH)}
    assert signed_in[NO_SUCH][1].endswith("/today")
    assert all(signed_in[to] == signed_in[NO_SUCH] for to in OWNER_INDEXES), signed_in


@pytest.mark.parametrize("owner", OWNERS, ids=["another owner", "no owner"])
def test_a_non_owner_s_fresh_start_for_an_owner_page_is_an_unknown_action(web_client, fresh, owner):
    """D31: /sign-in/go?again=1&to=N for an owner page, from a signed-in person who is not the owner: on to Today as
    for an unknown index, no provider asked, nothing written. Signed out: an ordinary sign-in either way."""
    client = web_client(owner_user_id=owner)
    sign_in(client)
    before = session_of(client)
    for to in (*OWNER_INDEXES, NO_SUCH):
        r = client.get("/sign-in/go", params={"again": "1", "to": str(to)})
        assert r.status_code == 303 and r.headers["location"].endswith("/today"), to
        assert session_of(client) == before and fresh.fresh == [], to
    client.cookies.clear()
    for to in (*OWNER_INDEXES, NO_SUCH):
        r = client.get("/sign-in/go", params={"again": "1", "to": str(to)})
        assert r.status_code == 303 and r.headers["location"].startswith(PROVIDER), to
        s = session_of(client)
        assert web.TO_MARK not in s[web.STATE] and web.STATE_ASKER not in s, to
    assert fresh.fresh == []


@pytest.mark.parametrize("owner", OWNERS, ids=["another owner", "no owner"])
def test_a_non_owner_s_callback_with_an_owner_page_in_its_state_is_an_ordinary_sign_in(web_client, fresh, owner):
    """D31: a state carrying an owner page's index, come back for the account that asked, which is not the owner:
    an ordinary sign-in, as a state carrying an index FRESH_TARGETS does not have."""
    client = web_client(owner_user_id=owner)
    sign_in(client)
    uid = only_user().id
    landed = {}
    for to in (*OWNER_INDEXES, NO_SUCH):
        s = session_of(client)
        s.update({web.STATE: f"st{to}{web.TO_MARK}{to}", web.STATE_STARTED: int(time.time()), web.STATE_ASKER: uid})
        plant_session(client, s)
        landed[to] = answer(client.get("/auth/callback", params={"code": CODE, "state": s[web.STATE]}))
    assert landed[NO_SUCH][0] == 303 and landed[NO_SUCH][1].endswith("/today")
    assert all(landed[to] == landed[NO_SUCH] for to in OWNER_INDEXES), landed


def test_the_owner_s_own_round_to_each_owner_page_is_unchanged_a_guard(web_client, fresh, fixed):
    """Guard: the owner is asked again for each owner page and lands back on it."""
    client = web_client(owner_user_id=OWNER)
    sign_in(client)
    for path, to in (("/owner/accounts", 2), ("/owner/calls", 3), ("/owner/feedback", 4)):
        aged(client, OLD)
        assert asked(client.get(path), to)
        _, back = again(client, fresh, to)
        assert back.status_code == 303 and back.headers["location"].endswith(path), path


# ---------------------------------------------------------------- the provider's address before the session

def failing(*args, **kwargs):
    raise RuntimeError("the provider's address could not be built")


@pytest.mark.parametrize("pkce", [False, True], ids=["plain", "pkce"])
def test_a_start_whose_address_fails_leaves_the_session_as_it_was(web_client, fresh, monkeypatch, pkce):
    """D17, D26, D31: the address (and the PKCE verifier) is built first and the session written only once it is
    built: a start that fails there answers the failed page and leaves the session, and its earlier state, as they
    were."""
    client = web_client(sign_in_pkce=pkce)
    for name in ("sign_in_url", "fresh_sign_in_url", "challenged_sign_in_url"):
        monkeypatch.setattr(web_auth, name, failing)
    planted = {web.STATE: "earlier", web.STATE_STARTED: int(time.time()), web.STATE_ASKER: 7,
               web.PKCE_VERIFIER: "v" * 43}
    plant_session(client, planted)
    sent = client.cookies.get(web.SESSION_COOKIE)
    r = client.get("/sign-in/go", params={"keep": "on"})
    assert r.status_code == 400 and "Sign-in failed" in r.text
    assert "set-cookie" not in r.headers and client.cookies.get(web.SESSION_COOKIE) == sent
    assert session_of(client) == planted


@pytest.mark.parametrize("pkce", [False, True], ids=["plain", "pkce"])
def test_a_fresh_start_whose_address_fails_leaves_the_session_as_it_was(web_client, fresh, monkeypatch, pkce):
    client = web_client(sign_in_pkce=pkce)
    if pkce:  # the first sign-in through the seam, with its challenge and verifier
        identity = fresh.identity

        async def exchange(code, verifier=None):
            return identity

        monkeypatch.setattr(web_auth, "challenged_sign_in_url",
                            lambda state, challenge, fresh=False: f"{PROVIDER}?state={state}")
        monkeypatch.setattr(web_auth, "exchange", exchange)
    sign_in(client)
    for name in ("sign_in_url", "fresh_sign_in_url", "challenged_sign_in_url"):
        monkeypatch.setattr(web_auth, name, failing)
    before = session_of(client)
    sent = client.cookies.get(web.SESSION_COOKIE)
    r = client.get("/sign-in/go", params={"again": "1", "to": "0"})
    assert r.status_code == 400 and "Sign-in failed" in r.text
    assert "set-cookie" not in r.headers and client.cookies.get(web.SESSION_COOKIE) == sent
    assert session_of(client) == before and web.STATE not in before


# ---------------------------------------------------------------- a stale owner post, through to the landing

def test_a_stale_owner_post_from_one_account_s_view_lands_on_the_plain_page_and_is_never_replayed(
        web_client, fresh, fixed, make_user):
    """D31: a stale suspend posted from /owner/accounts?account=N goes to Sign in again; the owner's callback completes
    and lands on /owner/accounts with no ?account=N (the post's own fields are not kept for the landing); the post was
    not replayed on the way: the account is still active and the owner's record has no row."""
    from app.models import OwnerAction

    client = web_client(owner_user_id=OWNER)
    sign_in(client)
    bea = make_user(email="bea@example.com")
    page = client.get(f"/owner/accounts?account={bea.id}")
    assert page.status_code == 200 and f'<input type="hidden" name="one" value="{bea.id}">' in page.text
    drawn = page.text.split('name="drawn" value="')[1].split('"')[0]
    aged(client, OLD)
    r = post(client, "/owner/accounts/status", account_id=str(bea.id), action="suspend", reason="Spam calls",
             drawn=drawn, one=str(bea.id))
    assert asked(r, 2)
    _, back = again(client, fresh, 2)
    assert back.status_code == 303 and urlparse(back.headers["location"]).path == "/owner/accounts"
    assert urlparse(back.headers["location"]).query == ""
    assert client.get(back.headers["location"]).status_code == 200
    with db.session_scope() as s:
        assert s.get(User, bea.id).status == "active"
        assert s.scalar(select(func.count()).select_from(OwnerAction)) == 0


# ---------------------------------------------------------------- the asking account, against a known id

@pytest.mark.parametrize("asker, first", [("own id as text", 1), ("True", 1), ("True", 2), ("own id", 1)],
                         ids=["own id as text", "True, account 1", "True, account 2", "own id, the control"])
def test_an_asker_that_is_not_the_account_s_own_number_drops_the_action(client, fresh, make_user, asker, first):
    """D31: the asker kept beside the state must be the account's own id as a number. The account's id as text drops
    the action, and so does True, with the account's id 1 (where True == 1) and with another id. The account's own
    number lands on the action: the control."""
    for _ in range(first - 1):
        make_user()  # accounts before it, so its id is `first`
    uid = make_user(subject="user_01WEB").id
    assert uid == first
    planted = {"own id as text": str(uid), "True": True, "own id": uid}[asker]
    state = "s" * 43 + ".to1"
    plant_session(client, {web.STATE: state, web.STATE_ASKER: planted, web.STATE_STARTED: int(time.time())})
    r = client.get("/auth/callback", params={"code": CODE, "state": state})
    lands = "/settings/delete" if asker == "own id" else "/today"
    assert r.status_code == 303 and r.headers["location"].endswith(lands)
    assert session_of(client)[web.USER] == uid
