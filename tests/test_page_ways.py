"""Ways through the pages: a delete link opened signed out, an address no page has, the day's new accounts, the tag of a range
they are on the way to, and Sign out where the phone's bar has none."""

import re
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app import config, db, services, users, web
from tests.test_goal_aims import aim
from tests.test_pieces_sign_in import LINK, back, change, door, fields_of, go, no_yes  # noqa: F401 - a fixture
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import SITE, seam, session_of, web_client  # noqa: F401 - fixtures

TODAY = f"{SITE}/today"
ZONE_FORM = 'id="auto-time-zone"'


def main_of(html: str) -> str:
    return re.split(r"<main\b[^>]*>", html)[1].split("</main>")[0]


# ---------------------------------------------------------------- a delete link

def test_a_delete_link_opened_signed_out_is_where_the_sign_in_lands(door, seam):
    client, uid = door
    logged = ok(services.log_bodyweight(uid, {"kg": 80}, "claude"))["id"]
    link = f"/entries/bodyweight/{logged}/delete"
    state, _ = go(client, link)
    assert session_of(client)[web.VIEW_KEPT] == link
    assert back(client, state).headers["location"] == SITE + link
    page = client.get(link)
    assert page.status_code == 200 and "80 kg" in page.text.replace("\u00a0", " ")
    assert ok(services.get_entry(uid, "bodyweight", logged))  # landing on the page deletes nothing


@pytest.mark.parametrize("kind", [*web.DELETE_PAGE_KINDS, web.NOTE])
def test_every_kind_with_a_delete_page_keeps_its_link(door, kind):
    client, _ = door
    r = client.get(f"/entries/{kind}/12/delete")
    assert r.status_code == 303 and fields_of(client.get(r.headers["location"]).text) == {"view": f"/entries/{kind}/12/delete"}


@pytest.mark.parametrize("sent", [
    "https://elsewhere.example/entries/bodyweight/1/delete", "//elsewhere.example/entries/bodyweight/1/delete",
    "/entries/bodyweight/1/edit", "/entries/bodyweight/01/delete", "/entries/bodyweight/12345678901/delete", "/entries/nothing/1/delete",
    "/entries/bodyweight/1/delete?x=1", "/entries/bodyweight/1/delete/", "/entries/bodyweight/1/delete\n", "/settings/delete"])
def test_no_other_address_is_kept(door, sent):
    client, _ = door
    assert web.kept_link(sent) is None
    assert set(fields_of(client.get("/sign-in", params={"view": sent}).text)) == set()


def test_an_account_that_may_not_use_a_link_does_not_land_on_a_delete(door, seam):
    client, uid = door
    no_yes(uid, "health")
    state, _ = go(client, "/entries/bodyweight/1/delete")
    assert back(client, state).headers["location"] == f"{SITE}/consent"


# ---------------------------------------------------------------- an address no page has

@pytest.mark.parametrize("method", ["GET", "POST"])
def test_an_unknown_address_shows_a_signed_in_person_their_own_frame(site, method):
    client, *_ = site
    r = client.request(method, "/zqwy")
    assert r.status_code == 404 and '<header class="top">' in r.text and "set-cookie" not in r.headers
    assert "Go back to Today" in r.text and '<a class="button primary" href="/today">Today</a>' in r.text and "zqwy" not in r.text


def test_a_signed_out_person_is_sent_to_the_page_their_button_opens(door):
    client, _ = door
    r = client.get("/zqwy")
    assert r.status_code == 404 and '<header class="top-out">' in r.text and "set-cookie" not in r.headers
    assert "Go back to Home" in r.text and '<a class="button primary" href="/">Home</a>' in r.text and "Today" not in main_of(r.text)


def test_the_browser_s_time_zone_is_saved_from_a_page_and_never_from_an_error(site):
    client, _, uid, _ = site
    change(uid, time_zone=None)
    assert ZONE_FORM in client.get("/goals").text
    for address in ("/zqwy", "/day/zqwy", "/entries/bodyweight/999/delete"):
        r = client.get(address)
        assert r.status_code == 404 and ZONE_FORM not in r.text, address


# ---------------------------------------------------------------- words

@pytest.mark.parametrize("at, wait", [((0, 0), "24 hours"), ((12, 30), "12 hours"), ((22, 59), "2 hours"), ((23, 0), "1 hour"),
                                      ((23, 59), "1 hour")])
def test_a_day_s_limit_says_how_long_that_day_still_is(db_session, monkeypatch, at, wait):
    now = datetime(2026, 12, 29, *at, tzinfo=timezone.utc)
    monkeypatch.setattr(db, "utcnow", lambda: now)
    assert users.create_user("the-first", None, None).id
    config.use_settings(replace(config.get_settings(), signups_per_day=1))
    for refused in (users.create_user("one-too-many", None, None), users.signups_closed()):
        assert refused["error"] == "signups_closed" and refused["fix"] == f"Try again in {wait}."
    monkeypatch.setattr(db, "utcnow", lambda: now + timedelta(hours=int(wait.split()[0])))
    assert users.signups_closed() is None  # by then the count has begun again


def test_a_server_closed_to_new_accounts_names_no_hour(db_session):
    config.use_settings(replace(config.get_settings(), signups_per_day=0))
    refused = users.signups_closed()
    assert (refused["message"], refused["fix"]) == ("Spotter is not taking new accounts right now.", "Try again another day.")


def test_a_range_they_are_on_the_way_to_says_so_and_one_nobody_knows_does_not(site):
    client, _, uid, _ = site
    ok(services.log_measurement(uid, {"kind": "waist", "value": 90}, "claude"))
    ok(aim(uid, kind="measurement", measurement_kind="waist", aim="between", low=80, high=84))
    page = client.get("/goals").text
    assert ">On the way<" in page and ">Not known<" not in page
    ok(services.log_measurement(uid, {"kind": "waist", "value": 82}, "claude"))
    page = client.get("/goals").text
    assert ">Kept<" in page and ">On the way<" not in page


@pytest.mark.parametrize("suspended", [False, True])
def test_the_delete_page_has_a_sign_out_of_its_own(site, suspended):
    client, _, uid, _ = site
    if suspended:
        change(uid, status="suspended")
    r = client.get("/settings/delete")
    assert r.status_code == 200 and 'action="/sign-out"' in main_of(r.text)


# ---------------------------------------------------------------- the time zone found on the way

@pytest.mark.parametrize("now, zone, theirs", [
    (datetime(2026, 12, 17, 19, 0, tzinfo=timezone.utc), "Asia/Kolkata", "2026-12-18"),
    (datetime(2026, 12, 17, 1, 0, tzinfo=timezone.utc), "America/New_York", "2026-12-16")], ids=["past midnight in India", "evening in New York"])
def test_a_zone_saved_by_itself_lands_on_their_own_today_or_the_day_they_chose(site, monkeypatch, now, zone, theirs):
    """Until the zone is known their today is the day it is in UTC, and the browser's zone may make it another."""
    client, _, uid, _ = site
    monkeypatch.setattr(db, "utcnow", lambda: now)

    def lands(path):
        with db.session_scope() as s:
            s.get(users.User, uid).time_zone = None
        page = client.get(path, follow_redirects=True)
        sent = dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', page.text[page.text.index(ZONE_FORM):].split("</form>")[0]))
        return client.post("/settings", data={**sent, "time_zone": zone}, follow_redirects=True)
    own = lands("/today")
    assert own.status_code == 200 and own.url.path == f"/day/{theirs}"
    assert lands("/day/2026-12-10").url.path == "/day/2026-12-10"
