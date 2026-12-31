"""The web side of the person's choices (contract consent-and-policy.md, K4): sign-in, the three boxes, the cookie,
sign-out on every device, the gates on every page, the two take-backs and the erase.

The provider is FakeSeam (tests/test_web.py): nothing touches the network. Its identity is user_01WEB. A test whose
point is an account with no yes makes its row with agreed=False and says so before it acts.
"""

import html
import re
import time
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import urlparse

import pytest
from sqlalchemy import func, select
from starlette.testclient import TestClient

from app import calllog, db, formatting, services, web, web_auth
from app.main import create_app
from app.models import CallLog, ConsentEvent, User, WriteKey
from tests.live import Bodyweight, FoodEntry, SavedFood, weigh_in
from app.services import account as account_checks, common, consent, owner as owner_service

from . import signed_in, text_rules as tr
from .conftest import claims, settings, sign, started
from .test_mcp import failed, ok
from .test_policy_pages import FILLED
from .test_web import (  # noqa: F401 - fixtures
    CODE, PROVIDER, SITE, WEB, FakeSeam, client, only_user, plant_session, post, seam, session_of, set_cookie, sign_in,
    start, today_of, user_count,
)

SUBJECT = "user_01WEB"  # FakeSeam's identity
HELD_KEYS = {web.NEW_SUBJECT, web.NEW_EMAIL, web.NEW_NAME, web.PROVIDER_SESSION, web.SIGNED_IN_AT, "csrf"}
SESSION_KEYS = {web.USER, "csrf", web.PROVIDER_SESSION, web.SIGNED_IN_AT}
ALL = ("terms", "health", "assistant")
FORM_TOKEN = "t"
RESTRICTED = ["Export", "What you agreed to", "Your account"]  # the panels of Settings with box 1 and not box 2


@pytest.fixture(autouse=True)
def _daily_group_swept(monkeypatch):
    """No finished call in a test finishes a marked account unless the test says so (as tests/test_account_delete.py)."""
    monkeypatch.setattr(calllog, "_swept", db.utcnow())
    monkeypatch.setattr(calllog, "_retry", None)


@pytest.fixture
def web_client(provider, seam):
    """The choices tests post /consent directly, so the four policy settings are filled unless overridden."""
    opened: list[TestClient] = []

    def make(base_url: str = SITE, raise_server_exceptions: bool = True, **overrides) -> TestClient:
        built = TestClient(create_app(settings(**{**WEB, **FILLED, **overrides}), fetch=provider.fetch),
                           base_url=base_url, follow_redirects=False,
                           raise_server_exceptions=raise_server_exceptions)
        built.__enter__()
        opened.append(built)
        return started(built)

    yield make
    for built in opened:
        built.__exit__(None, None, None)


def callback(client, keep: bool = False):
    """The sign-in up to the provider's answer, with no box ticked yet."""
    state = start(client, keep)
    return client.get("/auth/callback", params={"code": CODE, "state": state})


def form_of(page: str) -> tuple[str, str | None]:
    """The choices form's token and its hidden keep value, if it carries one."""
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    kept = re.search(r'<input type="hidden" name="keep" value="([^"]*)">', page)
    return token, kept.group(1) if kept else None


def send_boxes(client, boxes, page_address: str = "/consent"):
    token, kept = form_of(client.get(page_address).text)
    data = {"csrf_token": token, **{box: "yes" for box in boxes}}
    if kept is not None:
        data["keep"] = kept
    return client.post("/consent", data=data)


def given(user_id: int) -> dict:
    return consent.state(user_id)


def events() -> list[tuple[str, str]]:
    with db.session_scope() as s:
        return [(e.box, e.action) for e in s.scalars(select(ConsentEvent).order_by(ConsentEvent.id))]


def count(model) -> int:
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(model))


def agreed(page: str) -> dict:
    """What you agreed to on Settings, as a person reads it: {a box's label: (its date or Not given, whether its row is open,
    what its row leads to, each as (words, where))}. The labels are held in their order."""
    panel, out = signed_in.panel(page, "What you agreed to"), {}
    for label, said in signed_in.rows(panel).items():
        row = signed_in.row(panel, label)
        forms = [signed_in.sends(form) for form in row.find_all("form")]
        out[label] = (said, "open" in row.attrs, [(a.text(), a.attrs["href"]) for a in row.find_all("a")]
                      + [(form["button"], form["to"]) for form in forms])
    assert list(out) == ["Terms", "Your health data", "Sending to your assistant"]
    return out


def saved_over_choices(page: str) -> str:
    """The saved line that stands right over the list Settings' choices address leads to."""
    [said] = re.findall(r'<p class="ok">([^<]+)</p>\s*<div class="list" id="choices">', page)
    return html.unescape(said)


def form_key(page: str, action: str) -> str:
    [form] = [f for f in re.findall(r"<form\b[^>]*>.*?</form>", page, re.S) if f'action="{action}"' in f]
    return re.search(r'name="key" value="([^"]+)"', form).group(1)


def to_consent(r) -> bool:
    return r.status_code == 303 and r.headers["location"] == SITE + "/consent"


# ---------------------------------------------------------------- a new person

def test_a_new_person_is_held_in_the_session_until_box_1_makes_the_account(client):
    r = callback(client)
    assert r.status_code == 303 and r.headers["location"] == SITE + "/consent"
    assert user_count() == 0 and count(ConsentEvent) == 0  # decision 2: no row before box 1
    held = session_of(client)
    assert set(held) == HELD_KEYS
    assert (held[web.NEW_SUBJECT], held[web.NEW_EMAIL], held[web.NEW_NAME]) == (SUBJECT, "asha@example.com", "Asha Web")
    page = client.get("/consent")
    assert page.status_code == 200 and "checked" not in page.text
    assert [b for b in ALL if f'name="{b}" value="yes"' in page.text] == list(ALL)
    done = send_boxes(client, ALL)
    assert done.status_code == 303 and done.headers["location"] == SITE + "/setup"
    user = only_user()
    assert (user.subject, user.email, user.name) == (SUBJECT, "asha@example.com", "Asha Web")
    assert all(at is not None for at in given(user.id).values())
    assert [(box, action) for box, action in events()] == [(b, "yes") for b in ALL]
    after = session_of(client)
    assert set(after) == SESSION_KEYS and after[web.USER] == user.id and after[web.PROVIDER_SESSION] == "session_01ABC"
    assert client.get("/settings").status_code == 200


def test_a_no_to_box_1_makes_nothing_and_keeps_what_was_ticked(client):
    callback(client)
    r = send_boxes(client, ("health", "assistant"))
    assert r.status_code == 400 and web.CONSENT_REFUSED in r.text
    assert user_count() == 0 and count(ConsentEvent) == 0
    assert set(session_of(client)) == HELD_KEYS  # still held: the person can tick box 1 and send again
    ticked = re.findall(r'name="(\w+)" value="yes" checked', r.text)
    assert ticked == ["health", "assistant"]
    assert send_boxes(client, ALL).status_code == 303 and user_count() == 1


def test_box_1_alone_makes_the_account_with_logging_off(client):
    callback(client)
    r = send_boxes(client, ("terms",))
    assert r.status_code == 303 and r.headers["location"] == SITE + "/settings?saved=unchanged#choices"
    user = only_user()
    assert given(user.id)["terms"] is not None and given(user.id)["health"] is None
    assert to_consent(client.get("/today"))
    page = client.get("/settings")
    assert page.status_code == 200 and signed_in.panels(page.text) == RESTRICTED
    assert 'href="/foods"' not in page.text.split("<main")[1].split("</main>")[0]


def test_no_one_held_and_no_one_signed_in_signs_in_first(client):
    r = client.get("/consent")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"
    plant_session(client, {"csrf": FORM_TOKEN})
    assert client.post("/consent", data={"csrf_token": FORM_TOKEN, "terms": "yes"}).headers["location"] == SITE + "/sign-in"
    assert user_count() == 0


def test_a_held_identity_older_than_a_session_is_not_used(client):
    plant_session(client, {web.NEW_SUBJECT: SUBJECT, web.SIGNED_IN_AT: int(time.time()) - web.SESSION_SECONDS - 60,
                           "csrf": FORM_TOKEN})
    r = client.post("/consent", data={"csrf_token": FORM_TOKEN, "terms": "yes"})
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in" and user_count() == 0


def test_the_closed_cap_at_the_callback_holds_nothing(web_client):
    client = web_client(signups_per_day=0)
    r = callback(client)
    assert r.status_code == 403 and "Try again another day." in r.text
    assert user_count() == 0 and web.NEW_SUBJECT not in session_of(client)


def test_the_cap_is_checked_again_at_box_1(web_client, make_user):
    client = web_client(signups_per_day=1)
    assert callback(client).headers["location"] == SITE + "/consent"  # none made today: held
    make_user()  # another account takes today's one place
    r = send_boxes(client, ALL)
    assert r.status_code == 403 and re.search(r"Try again in \d+ hours?\.", r.text)
    assert user_count() == 1 and session_of(client) == {}  # the held identity is dropped


def test_a_form_sent_twice_after_the_account_is_made_makes_one(client):
    callback(client)
    token, _ = form_of(client.get("/consent").text)
    first = client.post("/consent", data={"csrf_token": token, "terms": "yes", "health": "yes", "assistant": "yes"})
    second = client.post("/consent", data={"csrf_token": session_of(client)["csrf"], "terms": "yes", "health": "yes",
                                           "assistant": "yes"})
    assert first.status_code == second.status_code == 303
    assert user_count() == 1 and len(events()) == 3


def test_a_race_for_the_same_account_gives_the_one_row_both_yeses(client, make_user, monkeypatch):
    """Another request made the account a moment earlier: the insert fails, and its row gets this form's yeses."""
    callback(client)
    real = web.users.create_user

    def raced(subject, email, name, issuer=None, s=None):
        make_user(subject=subject, agreed=False)  # the other request, committed first
        return real(subject, email, name, issuer, s=s) if s is None else _insert_again(s, subject, email, name)

    def _insert_again(s, subject, email, name):
        s.add(User(provider=web.get_settings().auth_provider, subject=subject, email=email, name=name))
        s.flush()  # raises IntegrityError: the subject is taken

    monkeypatch.setattr(web.users, "create_user", raced)
    r = send_boxes(client, ALL)
    assert r.status_code == 303 and user_count() == 1
    assert all(at is not None for at in given(only_user().id).values())


# ---------------------------------------------------------------- an account from before this release

def test_a_legacy_account_meets_the_boxes_and_keeps_its_rows(client, make_user):
    legacy = make_user(subject=SUBJECT, agreed=False)
    assert given(legacy.id) == {box: None for box in ALL}
    logged_before(legacy.id)
    r = callback(client)
    assert r.status_code == 303 and r.headers["location"] == SITE + "/consent"
    assert set(session_of(client)) == SESSION_KEYS  # signed in to its account, not held
    page = client.get("/consent").text
    assert "checked" not in page
    assert to_consent(client.get("/today")) and to_consent(client.get("/settings"))
    exported = post(client, "/settings/export")
    assert exported.status_code == 200 and exported.headers["content-type"] == "application/zip"
    assert client.get("/settings/delete").status_code == 200
    assert send_boxes(client, ALL).headers["location"] == SITE + "/setup"
    assert [b.kg for b in rows_of(Bodyweight, legacy.id)] == [80]


def logged_before(user_id: int) -> int:
    """A weigh-in of 80 kg from before the choices: with no yes to health data, no service writes one. Its id."""
    with db.session_scope() as s:
        row = weigh_in(user_id=user_id, date=db.utcnow().date(), kg=80, logged_by="claude", dedupe_key="80")
        s.add(row)
        s.flush()
        return row.id


def rows_of(model, user_id: int) -> list:
    with db.session_scope() as s:
        return list(s.scalars(select(model).where(model.user_id == user_id)))


def test_an_agreed_account_goes_to_today_and_sees_its_dates(client, make_user):
    user = make_user(subject=SUBJECT)
    r = callback(client)
    assert r.headers["location"] == SITE + "/today"
    page = client.get("/consent").text  # open to an agreed account too: each box ticked, with its date
    assert len(re.findall(r'value="yes" checked', page)) == 3 and page.count("Agreed on ") == 3
    today = today_of(only_user())
    dates = [formatting.on_day_utc(at, only_user().time_zone, today) for at in given(user.id).values()]
    assert len(dates) == 3 and [said for said, *_ in agreed(client.get("/settings").text).values()] == dates
    assert user.id == only_user().id


def test_an_account_gives_only_the_boxes_it_ticks_and_takes_none_back_here(client, make_user):
    user = make_user(subject=SUBJECT, agreed=False)
    callback(client)
    assert send_boxes(client, ("terms", "health")).headers["location"] == SITE + "/today"
    assert given(user.id)["assistant"] is None
    token, _ = form_of(client.get("/consent").text)
    client.post("/consent", data={"csrf_token": token, "assistant": "yes"})  # box 1 given before: enough
    assert all(at is not None for at in given(user.id).values())
    token, _ = form_of(client.get("/consent").text)
    client.post("/consent", data={"csrf_token": token})  # nothing ticked: nothing taken back
    assert all(at is not None for at in given(user.id).values()) and len(events()) == 3


# ---------------------------------------------------------------- every route in each state

def get_routes(user_id: int) -> dict[str, str]:
    """Each GET row of PAGES, as an address for this person."""
    day = today_of(only_user()).isoformat()
    with db.session_scope() as s:  # by hand, as logged_before: in most states no service writes it
        food = SavedFood(user_id=user_id, name="Roti", name_key="roti", serving_label="1 roti", kcal_per_serving=120)
        s.add(food)
        s.flush()
        food_id = food.id
    filled = {"{date}": day, "{food_id}": str(food_id), "{kind}": "bodyweight", "{entry_id}": str(logged_before(user_id)),
              "{lift}": "back-squat"}
    out = {}
    for path, _, methods in web.PAGES:
        if "GET" in methods:
            address = path
            for mark, value in filled.items():
                address = address.replace(mark, value)
            out[path] = address
    return out


STATES = {"none": (), "terms": ("terms",), "terms and health": ("terms", "health"), "all": ALL}
OPEN_IN = {"none": {"/settings/delete"},
           "terms": {"/settings", "/settings/stop-health", "/settings/delete"}}


@pytest.mark.parametrize("state", sorted(STATES))
def test_each_state_against_every_get_route(client, make_user, state):
    user = make_user(subject=SUBJECT, agreed=False, time_zone="UTC")
    consent.agree(user.id, STATES[state])
    sign_in(client, agree=False)
    routes = get_routes(user.id)
    for path, address in routes.items():
        r = client.get(address)
        if state in OPEN_IN and path not in OPEN_IN[state]:
            assert to_consent(r), (state, path)
        else:
            assert not to_consent(r) and r.status_code in (200, 303, 404), (state, path, r.status_code)
    assert client.get("/consent").status_code == 200  # in every state
    for page in ("/", "/hi", "/privacy", "/sign-in"):
        assert not to_consent(client.get(page)), page


@pytest.mark.parametrize("state", sorted(STATES))
def test_each_state_against_every_post_route(client, make_user, state):
    """Every POST row of PAGES with a wrong body: refused by the gate (303 to /consent) or reaching its page."""
    user = make_user(subject=SUBJECT, agreed=False, time_zone="UTC")
    consent.agree(user.id, STATES[state])
    sign_in(client, agree=False)
    open_now = {"none": {"/settings/export", "/settings/delete"},
                "terms": {"/settings/export", "/settings/delete", "/settings/stop-assistant", "/settings/stop-health"}}
    for path, _, methods in web.PAGES:
        if "POST" not in methods or path in ("/settings/delete", "/settings/stop-health"):
            continue  # each changes the account: their own tests post them
        address = path.replace("{date}", "2026-01-05").replace("{kind}", "bodyweight")
        address = re.sub(r"\{\w+\}", "1", address)
        r = post(client, address)
        if state in open_now and path not in open_now[state]:
            assert to_consent(r), (state, path)
        else:
            assert not to_consent(r), (state, path)


def test_the_restricted_settings_refuses_its_own_posts(client, make_user):
    user = make_user(subject=SUBJECT, agreed=False, time_zone="UTC")
    consent.agree(user.id, ("terms",))
    sign_in(client, agree=False)
    assert to_consent(post(client, "/settings", time_zone="Asia/Kolkata", card="zone"))
    assert to_consent(post(client, "/settings/claude-can", claude_can="log"))
    assert to_consent(post(client, "/settings/targets", calorie_target_kcal="2000"))
    assert only_user().time_zone == "UTC"


# ---------------------------------------------------------------- the time zone form

@pytest.mark.parametrize("state, drawn", [("terms", False), ("terms and health", True), ("all", True)])
def test_the_time_zone_form_is_off_while_logging_is_off(client, make_user, state, drawn):
    user = make_user(subject=SUBJECT, agreed=False, time_zone=None)
    consent.agree(user.id, STATES[state])
    sign_in(client, agree=False)
    for page in ("/settings", "/consent", "/"):
        assert ('id="auto-time-zone"' in client.get(page).text) is drawn, page


# ---------------------------------------------------------------- owner and suspended

def test_the_owner_pages_need_box_1(web_client, make_user):
    client = web_client(owner_user_id=SUBJECT)
    user = make_user(subject=SUBJECT, agreed=False, time_zone="UTC")
    sign_in(client, agree=False)
    assert to_consent(client.get("/owner/accounts"))
    consent.agree(user.id, ("terms",))
    assert client.get("/owner/accounts").status_code == 200


def test_a_suspended_account_with_no_yes_meets_the_suspended_page_not_the_boxes(client, make_user):
    make_user(subject=SUBJECT, agreed=False, status=owner_service.SUSPENDED)
    r = callback(client)
    assert r.headers["location"] == SITE + "/today"
    assert client.get("/today").status_code == 403 and client.get("/settings").status_code == 403
    assert client.get("/consent").status_code == 403  # behind the status, as every gated page


# ---------------------------------------------------------------- a delete that stopped part way

def test_a_marked_account_is_finished_at_its_sign_in(client, make_user, monkeypatch):
    sent = []

    async def deleted(subject):
        sent.append(subject)

    monkeypatch.setattr(web_auth, "delete_identity", deleted)
    user = make_user(subject=SUBJECT, delete_started_at=db.utcnow())
    services.log_bodyweight(user.id, {"kg": 80}, "claude")
    r = callback(client)
    assert r.status_code == 200 and "Your account is deleted" in r.text
    assert sent == [SUBJECT] and user_count() == 0 and session_of(client) == {}


def test_a_marked_account_whose_provider_step_fails_again_is_refused_at_sign_in(client, make_user, monkeypatch):
    async def down(subject):
        raise web_auth.SignInFailed("APIConnectionError")

    monkeypatch.setattr(web_auth, "delete_identity", down)
    user = make_user(subject=SUBJECT, delete_started_at=db.utcnow())
    r = callback(client)
    assert r.status_code == 403 and web.NOT_FINISHED_YET in r.text
    assert user_count() == 1 and only_user().delete_started_at is not None and session_of(client) == {}
    assert user.id == only_user().id


# ---------------------------------------------------------------- the cookie

def no_max_age(header: str) -> bool:
    return "max-age" not in header


def test_an_unkept_sign_in_is_a_browser_session_cookie_for_a_new_person_and_an_account(client, make_user):
    r = sign_in(client)  # new person: the box 1 post fills the session
    assert r.status_code == 303 and no_max_age(set_cookie(r))
    client.post("/sign-out", data={"csrf_token": session_of(client)["csrf"]})
    r = sign_in(client)  # the account now: the callback fills it
    assert urlparse(r.headers["location"]).path == "/today" and no_max_age(set_cookie(r))


def test_a_kept_sign_in_for_a_new_person_is_stamped_at_box_1_only(client):
    r = callback(client, keep=True)
    assert r.headers["location"] == SITE + "/consent?keep=1" and no_max_age(set_cookie(r))
    assert web.KEEP_MARK not in str(session_of(client))  # the tick is no key of the cookie
    page = client.get("/consent?keep=1")
    assert form_of(page.text)[1] == "1" and "set-cookie" not in page.headers
    done = send_boxes(client, ALL, "/consent?keep=1")
    assert f"max-age={web.SESSION_SECONDS};" in set_cookie(done)
    assert set(session_of(client)) == SESSION_KEYS | {web.KEPT}


def test_a_kept_sign_in_for_an_account_is_stamped_at_the_callback(client, make_user):
    make_user(subject=SUBJECT)
    r = sign_in(client, keep=True)
    assert r.headers["location"] == SITE + "/today" and f"max-age={web.SESSION_SECONDS};" in set_cookie(r)


def test_keep_on_the_form_of_a_signed_in_account_stamps_nothing(client, make_user):
    user = make_user(subject=SUBJECT, agreed=False)
    callback(client)
    token, kept = form_of(client.get("/consent?keep=1").text)
    assert kept is None  # only a held new person carries it
    r = client.post("/consent", data={"csrf_token": token, "keep": "1", "terms": "yes", "health": "yes"})
    assert r.status_code == 303 and "set-cookie" not in r.headers and user.id == only_user().id


@pytest.mark.parametrize("keep", [True, False])
def test_no_later_request_rewrites_the_cookie(client, keep):
    sign_in(client, keep=keep)
    user = only_user()
    day = today_of(user).isoformat()
    answers = [client.get(p) for p in ("/today", f"/day/{day}", "/settings", "/progress", "/goals", "/consent",
                                       "/privacy", "/")]
    answers.append(post(client, f"/day/{day}/weigh-in", kg="80"))
    answers.append(post(client, "/settings/stop-assistant"))
    for r in answers:
        assert "set-cookie" not in r.headers, r.url


# ---------------------------------------------------------------- sign-out

def test_sign_out_ends_another_copy_of_the_session(client):
    sign_in(client)
    copy = client.cookies.get(web.SESSION_COOKIE)
    assert client.post("/sign-out", data={"csrf_token": session_of(client)["csrf"]}).status_code == 303
    assert only_user().signed_out_at is not None
    client.cookies.set(web.SESSION_COOKIE, copy, domain=client.base_url.host)  # the other device's copy
    r = client.get("/settings")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in" and session_of(client) == {}
    sign_in(client)  # a new sign-in in the same second still works
    assert client.get("/settings").status_code == 200


@pytest.mark.parametrize("offset, signed_in", [(0, False), (-1, False), (1, True)],
                         ids=["the same second", "a second before", "a second after"])
def test_the_sign_out_compare_in_whole_seconds(client, make_user, offset, signed_in):
    out = db.utcnow().replace(microsecond=500_000)
    user = make_user(subject=SUBJECT, signed_out_at=out)
    plant_session(client, {web.USER: user.id, "csrf": FORM_TOKEN, web.SIGNED_IN_AT: int(out.timestamp()) + offset})
    assert (client.get("/settings").status_code == 200) is signed_in


def test_a_new_session_is_stamped_after_the_last_sign_out():
    now = time.time()
    ahead = SimpleNamespace(signed_out_at=db.utcnow() + timedelta(seconds=10))
    assert web.sign_in_time(ahead) > ahead.signed_out_at.timestamp()
    assert abs(web.sign_in_time(SimpleNamespace(signed_out_at=None)) - now) <= 2
    assert abs(web.sign_in_time(None) - now) <= 2


def test_sign_out_leaves_the_assistant_working(client):
    sign_in(client)
    token = sign(claims(sub=SUBJECT))
    client.post("/sign-out", data={"csrf_token": session_of(client)["csrf"]})
    assert ok(client, token, "whoami")["claude_can"] == "log_delete"


# ---------------------------------------------------------------- the take-backs

def test_stop_sending_to_the_assistant_takes_back_box_3_once(client):
    sign_in(client)
    user = only_user()
    page = client.get("/settings").text
    key = form_key(page, "/settings/stop-assistant#choices")
    first = post(client, "/settings/stop-assistant", key=key)
    assert first.headers["location"] == SITE + "/settings?saved=stop_assistant#choices"
    assert given(user.id)["assistant"] is None and given(user.id)["health"] is not None
    shown = client.get(first.headers["location"]).text
    assert saved_over_choices(shown).startswith("Sending to your assistant stopped.")
    assert 'action="/settings/stop-assistant#choices"' not in shown
    assert agreed(shown)["Sending to your assistant"] == ("Not given", True, [("Give it", "/consent")])
    again = post(client, "/settings/stop-assistant", key=key)
    assert again.headers["location"] == SITE + "/settings?saved=unchanged#choices"
    assert events()[-1] == ("assistant", "take_back") and len(events()) == 4
    with db.session_scope() as s:  # one call-log row, for the first send only
        assert [(c.function, c.user_id, c.outcome) for c in s.scalars(select(CallLog))] == [
            ("stop_assistant", user.id, "written")]
    assert failed(client, sign(claims(sub=SUBJECT)), "whoami")["error"] == "consent_required"
    assert client.get("/today").status_code == 303  # the pages still work: on to the day


def stock_everything(user_id: int) -> None:
    services.log_bodyweight(user_id, {"kg": 80}, "claude")
    services.save_food(user_id, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    services.log_food(user_id, {"description": "Dal", "kcal": 300}, "claude")
    services.update_settings(user_id, {"calorie_target_kcal": 2200, "weight_unit": "lb"}, "claude")


def test_stop_keeping_health_erases_the_log_and_keeps_the_account(client):
    sign_in(client)
    user = only_user()
    post(client, "/settings", time_zone="Asia/Kolkata", card="zone")
    stock_everything(user.id)
    page = client.get("/settings/stop-health")
    assert page.status_code == 200
    assert 'action="/settings/export"' in page.text and 'action="/settings/stop-health"' in page.text
    assert client.head("/settings/stop-health").status_code == 200 and count(Bodyweight) == 1  # a HEAD erases nothing
    key = form_key(page.text, "/settings/stop-health")
    first = post(client, "/settings/stop-health", key=key)
    assert first.headers["location"] == SITE + "/settings?saved=stop_health#choices"
    assert (count(Bodyweight), count(SavedFood), count(FoodEntry), count(WriteKey)) == (0, 0, 0, 0)
    kept = only_user()
    assert kept.id == user.id and kept.calorie_target_kcal is None  # decision 13: targets go
    assert (kept.time_zone, kept.weight_unit) == ("Asia/Kolkata", "lb")  # zone and units stay
    assert given(user.id)["health"] is None and given(user.id)["terms"] is not None
    shown = client.get(first.headers["location"]).text
    assert saved_over_choices(shown).startswith("Your health log is erased.") and signed_in.panels(shown) == RESTRICTED
    assert to_consent(client.get("/today"))
    again = post(client, "/settings/stop-health", key=key)
    assert again.headers["location"] == SITE + "/settings?saved=unchanged#choices"
    assert [(b, a) for b, a in events()][-1] == ("health", "take_back")
    assert len([e for e in events() if e[1] == "take_back"]) == 1


def test_the_erase_on_an_account_that_never_gave_box_2_erases_its_old_rows(client, make_user):
    user = make_user(subject=SUBJECT, agreed=False)
    logged_before(user.id)
    consent.agree(user.id, ("terms",))
    sign_in(client, agree=False)
    r = post(client, "/settings/stop-health", key=form_key(client.get("/settings/stop-health").text,
                                                           "/settings/stop-health"))
    assert r.headers["location"] == SITE + "/settings?saved=stop_health#choices" and count(Bodyweight) == 0
    assert not [e for e in events() if e[1] == "take_back"]  # nothing to take back: only the erase


def test_settings_draws_each_box_and_its_way_back(client, make_user):
    user = make_user(subject=SUBJECT, agreed=False, time_zone="UTC")
    consent.agree(user.id, ("terms", "health"))
    sign_in(client, agree=False)
    page = client.get("/settings").text
    held, today = given(user.id), today_of(only_user())
    terms, health = (formatting.on_day_utc(held[box], "UTC", today) for box in ("terms", "health"))
    assert agreed(page) == {  # box 3 is not given: its row is open on the way to give it, and there is nothing to stop
        "Terms": (terms, False, [("Read them", "/terms")]),
        "Your health data": (health, False, [("Stop keeping my health data", "/settings/stop-health")]),
        "Sending to your assistant": ("Not given", True, [("Give it", "/consent")])}
    choices = signed_in.panel(page, "What you agreed to")
    assert not choices.find_all("dt")  # the page's dl is the account's own facts (tests/test_consistency.py)
    assert [signed_in.text(p) for p in choices.find_all("p", "note")] == [
        "Without it, logging is off.", "Without it, your assistant cannot read or log."]
    [form] = [f for f in signed_in.panel(page, "Your account").find_all("form") if f.attrs["action"] == "/sign-out"]
    assert signed_in.text(form) == "This signs you out on every device. Your assistant keeps working. Sign out"


# ---------------------------------------------------------------- an erase that fails after the take-back

def test_an_erase_that_fails_after_the_take_back_says_so_and_a_second_press_erases(client, monkeypatch):
    sign_in(client)
    user = only_user()
    post(client, "/settings", time_zone="Asia/Kolkata", card="zone")
    stock_everything(user.id)
    held = (count(Bodyweight), count(SavedFood), count(FoodEntry))
    assert held[:2] == (1, 1)
    real = account_checks.purge

    def broken(user_id):
        raise RuntimeError("a fault in the erase")

    monkeypatch.setattr(account_checks, "purge", broken)
    key = form_key(client.get("/settings/stop-health").text, "/settings/stop-health")
    r = post(client, "/settings/stop-health", key=key)
    assert r.status_code == 500 and "location" not in r.headers
    [error] = [p for p in signed_in.panel(r.text, "What you agreed to").find_all("p", "error")]
    assert (error.attrs["id"], error.text()) == ("choices-error", web.NOT_ERASED)
    assert tr.check(web.NOT_ERASED, tr.PAGE) == []
    assert given(user.id)["health"] is None  # the take-back went through: logging is off
    assert (count(Bodyweight), count(SavedFood), count(FoodEntry)) == held  # the erase did not
    assert signed_in.panels(r.text) == RESTRICTED  # as it now is
    still = ("Not given", True, [("Give it", "/consent"), ("Stop keeping my health data", "/settings/stop-health")])
    assert agreed(r.text)["Your health data"] == still
    with db.session_scope() as s:
        row = s.scalars(select(CallLog).where(CallLog.function == "stop_health")).one()
        assert (row.ok, row.error_code) == (False, "internal_error")

    monkeypatch.setattr(account_checks, "purge", real)
    assert count(Bodyweight) == 1 and count(WriteKey) == 0  # the failed erase freed its form's key
    assert agreed(client.get("/settings").text)["Your health data"] == still  # the link is still there, with the data
    again = post(client, "/settings/stop-health", key=key)  # the same form again: it runs the erase again
    assert again.headers["location"] == SITE + "/settings?saved=stop_health#choices"
    assert (count(Bodyweight), count(SavedFood), count(FoodEntry)) == (0, 0, 0)
    assert [e for e in events() if e[1] == "take_back"] == [("health", "take_back")]  # one take-back in all
    after = agreed(client.get("/settings").text)["Your health data"]
    assert after == ("Not given", True, [("Give it", "/consent")])  # nothing left to erase


def test_an_erase_whose_account_went_goes_to_sign_in(client, monkeypatch):
    sign_in(client)
    stock_everything(only_user().id)
    monkeypatch.setattr(account_checks, "purge", lambda user_id: common.no_account())
    r = post(client, "/settings/stop-health", key=form_key(client.get("/settings/stop-health").text,
                                                           "/settings/stop-health"))
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"


# ---------------------------------------------------------------- export and delete from the choices page

EXPORT_FORM = re.compile(r'<form method="post" action="/settings/export">\s*<input type="hidden" name="csrf_token" '
                         r'value="([^"]+)">\s*<button class="secondary">Export my data</button>\s*</form>')
DELETE_LINK = '<p><a class="action is-danger" href="/settings/delete">Delete my account</a></p>'


def test_an_account_with_no_box_1_can_export_and_delete_from_the_choices_page(client, make_user):
    """The Terms: one who does not agree can download their data and delete their account. /consent offers both, as
    Settings does, to a person who has an account."""
    user = make_user(subject=SUBJECT, agreed=False)
    services.log_bodyweight(user.id, {"kg": 80}, "claude")
    callback(client)
    page = client.get("/consent").text
    [token] = EXPORT_FORM.findall(page)
    assert page.index('action="/consent"') < page.index('action="/settings/export"') < page.index(DELETE_LINK)
    before = "You see what goes before anything is deleted."  # the same words on both pages
    for words in ("A zip of CSV files: everything you have logged, deleted entries included.", before):
        assert f'<p class="small">{words}</p>' in page, words
    assert to_consent(client.get("/settings"))  # Settings itself waits for box 1
    zipped = client.post("/settings/export", data={"csrf_token": token})
    assert zipped.status_code == 200 and zipped.headers["content-type"] == "application/zip"
    assert client.get("/settings/delete").status_code == 200
    # With box 1 and no other, Settings offers the same 2 ways out.
    consent.agree(user.id, ("terms",))
    shown = client.get("/settings").text
    export = signed_in.row(signed_in.panel(shown, "Export"), "Export my data")
    assert [form["to"] for form in map(signed_in.sends, export.find_all("form"))] == ["post /settings/export"]
    assert "You get a zip of CSV files. It holds everything you logged, deleted entries too." in signed_in.text(export)
    account = signed_in.panel(shown, "Your account")
    assert [(a.text().strip(), a.attrs["href"]) for a in account.find_all("a")] == [("Delete my account", "/settings/delete")]
    assert before not in signed_in.text(account)  # the page that opens says it


def test_a_new_person_sees_neither_export_nor_delete(client):
    callback(client)
    page = client.get("/consent").text
    assert 'action="/settings/export"' not in page and "/settings/delete" not in page
    assert "Export my data" not in page and "Delete my account" not in page


# ---------------------------------------------------------------- the lines of round 4 (changed 2026-12-05)

def choices_form(page: str) -> str:
    return re.search(r'<form class="stack" method="post" action="/consent">.*?</form>', page, re.S).group(0)


def test_the_choices_page_says_what_each_box_needs_above_the_boxes_in_every_state(client, make_user):
    above = f'<p class="small">{web.CONSENT_ABOVE}</p>'
    callback(client)
    for page in (client.get("/consent").text, send_boxes(client, ("health",)).text):  # new, then refused (400)
        form = choices_form(page)
        assert form.count(above) == 1 and form.index(above) < form.index('<fieldset class="choices">')
    send_boxes(client, ("terms",))
    form = choices_form(client.get("/consent").text)
    assert form.count(above) == 1 and form.index(above) < form.index('<fieldset class="choices">')


@pytest.mark.parametrize("state, drawn", [("none", False), ("terms", True), ("terms and health", True), ("all", True)])
def test_the_choices_page_says_a_given_box_stays_only_when_one_is_given(client, make_user, state, drawn):
    kept = f'<p class="small">{web.CONSENT_KEPT}</p>'
    user = make_user(subject=SUBJECT, agreed=False, time_zone="UTC")
    consent.agree(user.id, STATES[state])
    sign_in(client, agree=False)
    form = choices_form(client.get("/consent").text)
    assert form.count(kept) == (1 if drawn else 0)
    if drawn:  # under the boxes, above the button
        assert form.index("</fieldset>") < form.index(kept) < form.index('<div class="form-actions">')


def test_a_new_person_is_not_told_a_box_stays(client):
    callback(client)
    assert web.CONSENT_KEPT not in client.get("/consent").text
    assert web.CONSENT_KEPT not in send_boxes(client, ("health",)).text


@pytest.mark.parametrize("state, drawn", [("terms", True), ("terms and health", False), ("all", False)])
def test_the_restricted_settings_says_logging_is_off_once_over_its_choices(client, make_user, state, drawn):
    user = make_user(subject=SUBJECT, agreed=False, time_zone="UTC")
    consent.agree(user.id, STATES[state])
    sign_in(client, agree=False)
    page = client.get("/settings").text
    first, second, *_ = signed_in.panel(page, "What you agreed to").elements()
    assert first.text() == "What you agreed to" and page.count(web.LOGGING_OFF) == (1 if drawn else 0)
    # First in the panel, under its heading.
    assert (second.tag, second.classes, second.text()) == ("p", ["note"], web.LOGGING_OFF) if drawn else second.is_("div", "list")


def test_the_stop_assistant_saved_line_says_the_assistant_can_no_longer_read_or_log(client):
    sign_in(client)
    page = client.get("/settings").text
    r = post(client, "/settings/stop-assistant", key=form_key(page, "/settings/stop-assistant#choices"))
    shown = client.get(r.headers["location"]).text
    assert saved_over_choices(shown) == "Sending to your assistant stopped. It can no longer read or log for you."


# ---------------------------------------------------------------- the fix pass of the final reviews (2026-12-05)

def held_session(client, signed_in_at: int) -> None:
    """A browser that holds a new person's sign-in from signed_in_at: no account named in it, a form token."""
    plant_session(client, {web.NEW_SUBJECT: SUBJECT, web.NEW_EMAIL: "asha@example.com", web.NEW_NAME: "Asha Web",
                           web.PROVIDER_SESSION: "session_01ABC", web.SIGNED_IN_AT: signed_in_at, "csrf": FORM_TOKEN})


@pytest.mark.parametrize("state", ["signed out since", "suspended", "marked for delete"])
def test_a_held_sign_in_from_before_the_account_gives_no_yes_and_no_session(client, make_user, state):
    """The browser held the sign-in; the account was then made on another device, and since signed out there,
    suspended or marked for delete. The held form's post records nothing, makes no session and goes to sign in."""
    held_session(client, int(time.time()) - 30)
    fields = {"signed out since": {"signed_out_at": db.utcnow()}, "suspended": {"status": owner_service.SUSPENDED},
              "marked for delete": {"delete_started_at": db.utcnow()}}[state]
    user = make_user(subject=SUBJECT, agreed=False, **fields)
    r = client.post("/consent", data={"csrf_token": FORM_TOKEN, **{box: "yes" for box in ALL}})
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"
    assert events() == [] and session_of(client) == {}
    assert only_user().id == user.id


def test_a_held_sign_in_after_the_last_sign_out_still_gives_its_yeses(client, make_user):
    user = make_user(subject=SUBJECT, agreed=False, signed_out_at=db.utcnow() - timedelta(minutes=5))
    held_session(client, int(time.time()) - 30)
    r = client.post("/consent", data={"csrf_token": FORM_TOKEN, **{box: "yes" for box in ALL}})
    assert r.status_code == 303 and r.headers["location"] == SITE + "/setup"
    assert all(at is not None for at in given(user.id).values()) and session_of(client)[web.USER] == user.id


def submitted(form: str) -> dict:
    """What a browser sends for this drawn form: each input that is not disabled, a checkbox only when checked."""
    data = {}
    for tag in re.findall(r"<input\b[^>]*>", form):
        if " disabled" in tag or ('type="checkbox"' in tag and " checked" not in tag):
            continue
        value = re.search(r'value="([^"]*)"', tag)
        data[re.search(r'name="([^"]+)"', tag).group(1)] = value.group(1) if value else ""
    return data


def test_a_given_box_is_drawn_ticked_and_is_not_sent_again(client, make_user):
    user = make_user(subject=SUBJECT, agreed=False, time_zone="UTC")
    consent.agree(user.id, ("terms",))
    sign_in(client, agree=False)
    form = choices_form(client.get("/consent").text)
    assert re.findall(r'name="(\w+)" value="yes" checked disabled', form) == ["terms"]
    sent = submitted(form)
    assert "terms" not in sent and sent["csrf_token"] == session_of(client)["csrf"]
    r = client.post("/consent", data={**sent, "health": "yes"})  # box 1 given before counts: not refused
    assert r.status_code == 303 and r.headers["location"] == SITE + "/today"
    assert given(user.id)["health"] is not None and given(user.id)["assistant"] is None
    assert [box for box, action in events()] == ["terms", "health"]


def test_a_stale_choices_form_cannot_give_back_a_yes_taken_back_since(client):
    sign_in(client)
    user = only_user()
    form = choices_form(client.get("/consent").text)  # drawn with all three given
    assert consent.take_back(user.id, "assistant")["changed"] == ["assistant"]  # then taken back in another tab
    r = client.post("/consent", data=submitted(form))
    assert r.status_code == 303 and given(user.id)["assistant"] is None
    assert events()[-1] == ("assistant", "take_back") and len(events()) == 4


SIGN_OUT_FORM = re.compile(r'<form class="sign-out" method="post" action="/sign-out">\s*<input type="hidden" '
                           r'name="csrf_token" value="([^"]+)">\s*<button class="secondary">Sign out</button>\s*</form>')


def sign_out_forms(page: str) -> list[str]:
    """The card's Sign out forms (the suspended page's, word for word): each one's form token."""
    return SIGN_OUT_FORM.findall(page[page.index("<main"):page.index("</main>")])


def test_the_choices_page_gives_an_account_a_sign_out_and_it_works_without_box_1(client, make_user):
    user = make_user(subject=SUBJECT, agreed=False)
    callback(client)
    page = client.get("/consent").text
    assert sign_out_forms(page) == [session_of(client)["csrf"]]
    main = page[page.index("<main"):page.index("</main>")]
    assert main.index('action="/consent"') < main.index(DELETE_LINK) < main.index('<form class="sign-out"')
    r = client.post("/sign-out", data={"csrf_token": session_of(client)["csrf"]})
    assert r.status_code == 303 and r.headers["location"].startswith("https://provider.example/logout")
    assert session_of(client) == {} and only_user().signed_out_at is not None and user.id == only_user().id


def test_a_new_person_gets_no_card_sign_out(client):
    callback(client)
    assert sign_out_forms(client.get("/consent").text) == []


def test_the_not_finished_page_of_a_marked_account_gives_a_sign_out_that_works(client, make_user):
    user = make_user(subject=SUBJECT, delete_started_at=db.utcnow())
    plant_session(client, {web.USER: user.id, web.SIGNED_IN_AT: int(time.time()), "csrf": FORM_TOKEN})
    for path in ("/today", "/settings", "/settings/delete"):
        r = client.get(path)
        assert r.status_code == 403 and web.NOT_FINISHED_YET in r.text and sign_out_forms(r.text) == [FORM_TOKEN], path
    r = client.post("/sign-out", data={"csrf_token": FORM_TOKEN})
    assert r.status_code == 303 and r.headers["location"] == SITE + "/"
    assert session_of(client) == {} and only_user().signed_out_at is not None


@pytest.mark.parametrize("step", ["the provider", "the rows"])
def test_a_delete_that_stops_gives_a_sign_out_that_works(client, monkeypatch, step):
    async def down(subject):
        raise web_auth.SignInFailed("APIConnectionError")

    def broken(user_id):
        raise RuntimeError("a fault in the delete")

    if step == "the provider":
        monkeypatch.setattr(web_auth, "delete_identity", down)
    else:
        async def gone(subject):
            return None

        monkeypatch.setattr(web_auth, "delete_identity", gone)
        monkeypatch.setattr(services, "delete_account", broken)
    sign_in(client)
    page = client.get("/settings/delete").text
    r = post(client, "/settings/delete", key=form_key(page, "/settings/delete"))
    assert r.status_code == (502 if step == "the provider" else 500) and web.NOT_FINISHED_YET in r.text
    assert sign_out_forms(r.text) == [session_of(client)["csrf"]]
    out = client.post("/sign-out", data={"csrf_token": session_of(client)["csrf"]})
    assert out.status_code == 303 and session_of(client) == {} and only_user().signed_out_at is not None


def test_the_crash_page_gives_no_card_sign_out(web_client, monkeypatch):
    client = web_client(raise_server_exceptions=False)
    sign_in(client)

    def boom(*args):
        raise RuntimeError("bug")

    monkeypatch.setattr(services, "log_bodyweight", boom)
    r = post(client, f"/day/{today_of(only_user()).isoformat()}/weigh-in", kg="80")
    assert r.status_code == 500 and "Something went wrong" in r.text and 'action="/sign-out"' not in r.text


def test_a_failed_erase_frees_its_form_key(client, monkeypatch):
    sign_in(client)
    stock_everything(only_user().id)

    def broken(user_id):
        raise RuntimeError("a fault in the erase")

    monkeypatch.setattr(account_checks, "purge", broken)
    key = form_key(client.get("/settings/stop-health").text, "/settings/stop-health")
    assert post(client, "/settings/stop-health", key=key).status_code == 500
    assert count(WriteKey) == 0 and count(Bodyweight) == 1  # the key is free; the log is still there


def set_targets(user_id: int) -> None:
    with db.session_scope() as s:
        s.get(User, user_id).calorie_target_kcal = 2200


@pytest.mark.parametrize("keyed", [False, True], ids=["no key", "the drawn key"])
def test_an_erase_that_only_clears_targets_says_the_log_is_erased(client, make_user, keyed):
    user = make_user(subject=SUBJECT, agreed=False, time_zone="UTC")
    consent.agree(user.id, ("terms",))
    set_targets(user.id)
    sign_in(client, agree=False)
    key = {"key": form_key(client.get("/settings/stop-health").text, "/settings/stop-health")} if keyed else {}
    r = post(client, "/settings/stop-health", **key)  # nothing but the target is there to erase
    assert r.headers["location"] == SITE + "/settings?saved=stop_health#choices"
    assert only_user().calorie_target_kcal is None


def a_key_row(user_id: int) -> None:
    with db.session_scope() as s:
        s.add(WriteKey(user_id=user_id, key="k" * 22, function="log", fingerprint="f" * 64))


def test_a_form_key_alone_is_not_health_data(client, make_user):
    user = make_user(subject=SUBJECT, agreed=False, time_zone="UTC")
    consent.agree(user.id, ("terms",))
    a_key_row(user.id)
    assert web.holds_health_data(user.id) is False
    set_targets(user.id)
    assert web.holds_health_data(user.id) is True
    with db.session_scope() as s:
        s.get(User, user.id).calorie_target_kcal = None
    sign_in(client, agree=False)
    r = post(client, "/settings/stop-health")
    assert r.headers["location"] == SITE + "/settings?saved=unchanged#choices"
    assert count(WriteKey) == 1 and count(CallLog) == 0  # nothing ran: no erase, no call-log row


# ---------------------------------------------------------------- policy settings missing (503 on POST /consent)

@pytest.mark.parametrize("missing", sorted(FILLED))
def test_post_consent_is_503_for_a_new_person_while_a_policy_setting_is_missing(web_client, missing):
    client = web_client(**{missing: None})
    assert callback(client).headers["location"] == SITE + "/consent"
    assert client.get("/consent").status_code == 200
    r = send_boxes(client, ALL)
    assert r.status_code == 503 and "Not set up yet" in r.text and settings().policy_problem in r.text
    assert "set-cookie" not in r.headers
    assert user_count() == 0 and count(ConsentEvent) == 0
    assert web.USER not in session_of(client) and set(session_of(client)) == HELD_KEYS
    assert client.get("/settings").headers["location"] == SITE + "/sign-in"


@pytest.mark.parametrize("missing", sorted(FILLED))
def test_post_consent_is_503_for_an_account_while_a_policy_setting_is_missing(web_client, make_user, missing):
    client = web_client(**{missing: None})
    user = make_user(subject=SUBJECT, agreed=False)
    assert callback(client).headers["location"] == SITE + "/consent"
    page = client.get("/consent")
    assert page.status_code == 200 and 'action="/settings/export"' in page.text and DELETE_LINK in page.text
    r = send_boxes(client, ALL)
    assert r.status_code == 503 and "Not set up yet" in r.text and settings().policy_problem in r.text
    assert "set-cookie" not in r.headers
    assert count(ConsentEvent) == 0 and given(user.id) == {box: None for box in ALL}
    after = client.get("/consent")
    assert after.status_code == 200 and 'action="/settings/export"' in after.text and DELETE_LINK in after.text
    assert sign_out_forms(after.text) == [session_of(client)["csrf"]]
    out = client.post("/sign-out", data={"csrf_token": session_of(client)["csrf"]})
    assert out.status_code == 303 and out.headers["location"].startswith("https://provider.example/logout")
    assert session_of(client) == {} and only_user().signed_out_at is not None


def test_post_consent_503_does_not_clear_a_stale_session(web_client):
    client = web_client(operator_name=None)
    plant_session(client, {web.USER: 999_999, web.SIGNED_IN_AT: int(time.time()), "csrf": FORM_TOKEN})
    r = client.post("/consent", data={"csrf_token": FORM_TOKEN, "terms": "yes"})
    assert r.status_code == 503 and "set-cookie" not in r.headers
    assert session_of(client)[web.USER] == 999_999


def test_post_consent_works_once_all_four_policy_settings_are_set(web_client):
    client = web_client(**FILLED)
    assert callback(client).headers["location"] == SITE + "/consent"
    r = send_boxes(client, ALL)
    assert r.status_code == 303 and r.headers["location"] == SITE + "/setup"
    user = only_user()
    assert count(ConsentEvent) == 3 and all(at is not None for at in given(user.id).values())
    assert session_of(client)[web.USER] == user.id
