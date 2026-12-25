"""Stage 9, package PX-B: the Your exercises page (/settings/exercises) and a personal lift's own page.

On the folded surface the page lists the person's own exercises and their own names for exercises, and makes,
renames, links, hides, shows again and takes off a name, each by web; anywhere else it is not there. Settings links
it only where it is. A personal lift's page is at its own slug, for its person alone."""

import re

import pytest
from sqlalchemy import select

from app import db, services
from app.models import Exercise
from app.services import exercises_own as own_ex
from tests.test_rebirth_activity_surfaces import page_of
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import client, csrf_of, seam, sign_in, web_client  # noqa: F401 - fixtures

PAGE = "/settings/exercises"
KEY = re.compile(r'<input type="hidden" name="key" value="([^"]*)">')


def post(client, **fields):
    html = page_of(client, PAGE)
    token = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    return client.post(PAGE, data={"csrf_token": token, "key": KEY.search(html).group(1), **fields},
                       follow_redirects=False)


def landed(r, said: str) -> str:
    assert r.status_code == 303 and r.headers["location"].endswith(f"{PAGE}?saved={said}"), (r.status_code, r.text[-600:])
    return r.headers["location"]


def own_of(uid) -> dict:
    return {e["name"]: e for e in own_ex.listing(uid)["exercises"]}


def test_settings_links_the_page_and_an_empty_page_says_how_one_is_made(site):
    client, _, uid, _ = site
    assert 'href="/settings/exercises"' in page_of(client, "/settings")
    html = page_of(client, PAGE)
    assert "No exercises of your own yet." in html and "Make one" in html
    assert "Your own exercises" not in html and "Your names" not in html


def test_make_rename_link_hide_and_show_again_each_by_the_page(site):
    client, _, uid, _ = site
    landed(post(client, action="make", name="Zorbo Sled Drive", kind="lift", records="reps", linked_to="Sled Push"),
           "made")
    mine = own_of(uid)["Zorbo Sled Drive"]
    assert (mine["kind"], mine["records"], mine["linked_to"], mine["hidden"]) == ("lift", "reps", "Sled Push", False)
    html = page_of(client, f"{PAGE}?saved=made")
    assert "Made. It is one of your own exercises now." in html
    assert '<a href="/progress/zorbo-sled-drive">Zorbo Sled Drive</a>' in html and "Sled Push" in html
    landed(post(client, action="rename", exercise=str(mine["id"]), name="Zorbo Sled Push"), "renamed")
    assert set(own_of(uid)) == {"Zorbo Sled Push"}
    landed(post(client, action="link", exercise=str(mine["id"]), linked_to=""), "unlinked")
    assert own_of(uid)["Zorbo Sled Push"]["linked_to"] is None
    landed(post(client, action="link", exercise=str(mine["id"]), linked_to="Hack Squat"), "linked")
    assert own_of(uid)["Zorbo Sled Push"]["linked_to"] == "Hack Squat"
    landed(post(client, action="hide", exercise=str(mine["id"])), "deleted")  # nothing logged with it
    assert own_of(uid) == {}


def test_a_hidden_lift_keeps_its_entries_and_comes_back_shown(site):
    client, _, uid, _ = site
    landed(post(client, action="make", name="Zorbo Wall Hold", kind="lift", records="time"), "made")
    ok(services.log_lifts(uid, {"date": "2026-12-16", "sets": [
        {"exercise": "Zorbo Wall Hold", "exact": True, "weight_kg": 0, "time_s": 40}]}, "web"))
    hold = own_of(uid)["Zorbo Wall Hold"]
    landed(post(client, action="hide", exercise=str(hold["id"])), "hidden")
    assert own_of(uid)["Zorbo Wall Hold"]["hidden"] is True
    html = page_of(client, PAGE)
    assert '<span class="tag">Hidden</span>' in html and "Zorbo Wall Hold (hidden)" in html
    assert page_of(client, "/progress/zorbo-wall-hold")  # a hidden lift keeps its page and its entries
    landed(post(client, action="show", exercise=str(hold["id"])), "shown")
    assert own_of(uid)["Zorbo Wall Hold"]["hidden"] is False


def test_a_cardio_activity_is_made_with_no_records_and_no_page(site):
    client, _, uid, _ = site
    landed(post(client, action="make", name="Zorbo Rower Sprint", kind="cardio", records="time",
                linked_to="Rowing Machine"), "made")
    mine = own_of(uid)["Zorbo Rower Sprint"]
    assert (mine["kind"], mine["linked_to"]) == ("cardio", "Rowing Machine")
    assert 'href="/progress/zorbo-rower-sprint"' not in page_of(client, PAGE)


def test_a_name_on_spotters_list_is_refused_in_the_persons_words_and_nothing_is_made(site):
    client, _, uid, _ = site
    r = post(client, action="make", name="Back Squat", kind="lift", records="reps")
    assert r.status_code == 400 and own_of(uid) == {}
    assert 'role="alert"' in r.text and "the person" not in r.text.split('role="alert"')[1].split("</p>")[0]


def test_a_name_of_the_persons_is_listed_and_taken_off(site):
    client, _, uid, _ = site
    ok(own_ex.alias(uid, "big squat", "Back Squat", "web"))
    html = page_of(client, PAGE)
    assert "Your names" in html and "big squat" in html
    landed(post(client, action="unname", words="big squat"), "unnamed")
    assert own_ex.listing(uid)["names"] == []


def test_an_id_that_is_not_a_whole_number_is_refused(site):
    client, _, uid, _ = site
    for value in ("", "x", "1.5", "-3", "٨"):
        r = post(client, action="rename", exercise=value, name="Anything")
        assert r.status_code == 400 and "Choose one of your exercises first." in r.text, value


def test_a_button_the_page_does_not_know_changes_nothing(site):
    client, _, uid, _ = site
    r = post(client, action="merge", name="Zorbo")
    assert r.status_code == 400 and own_of(uid) == {}


def test_a_personal_lift_has_its_own_page_and_spotters_lift_keeps_its_slug(site):
    client, _, uid, _ = site
    ok(own_ex.create(uid, "Zorbo Sled Drive", "reps", None, "web"))
    ok(services.log_lifts(uid, {"date": "2026-12-16", "sets": [
        {"exercise": "Zorbo Sled Drive", "exact": True, "weight_kg": 80, "reps": 6}]}, "web"))
    html = page_of(client, "/progress/zorbo-sled-drive")
    assert "Zorbo Sled Drive" in html
    assert "Back Squat" in page_of(client, "/progress/back-squat")


@pytest.mark.old_side
def test_off_the_folded_surface_there_is_no_page_and_no_link(client):
    sign_in(client)
    assert client.get(PAGE).status_code == 404
    assert 'href="/settings/exercises"' not in client.get("/settings").text
    with db.new_session() as s:
        assert s.scalars(select(Exercise).where(Exercise.user_id.is_not(None))).all() == []
