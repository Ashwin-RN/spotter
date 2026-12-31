"""A look in a person's own words on the pages of their record (app/web.py, app/services/looks.py on_pages): who is given its sheet and its
pictures, which pages wear it, and in what order Today stands. Synthetic data; no network."""
import json
import re
from pathlib import Path

import pytest
from jinja2 import ChoiceLoader, DictLoader

from app import db, own_look_page, services, web
from app.look_store import PersonLook
from app.services import looks
from tests.test_look_pages import GREEN, pick, send, site  # noqa: F401 - site is a fixture
from tests.test_rebirth_memory import ok, switched  # noqa: F401 - fixtures
from tests.test_web import seam, sign_in, web_client  # noqa: F401 - fixtures

LOOKS = json.loads((Path(__file__).parent / "fixtures" / "own_looks.json").read_text(encoding="utf-8"))
PAPER, SUNRISE = LOOKS["paper"], LOOKS["sunrise"]
OURS = re.compile(r'<link rel="stylesheet" href="(/settings/look/[^"]+)">')


def wear(person, look, **more):
    return ok(looks.set_look(person, {"own": look, "keep": True, **more}, "claude"))


def page(client, address="/today"):
    answer = client.get(address, follow_redirects=True)
    assert answer.status_code == 200, address
    return answer.text


def sheet_of(client, address="/today"):
    [asked] = OURS.findall(page(client, address))
    return asked


# ================================================================ whose it is

def test_today_and_a_day_ask_for_the_sheet_of_the_look_they_have(site):  # noqa: F811
    client, person = site
    wear(person, PAPER)
    asked = sheet_of(client)
    assert asked == own_look_page.AT + own_look_page.page(PAPER).name + ".css" == sheet_of(client, "/day/2026-01-05")
    answer = client.get(asked)
    assert answer.status_code == 200 and answer.headers["content-type"].startswith("text/css") and answer.text == own_look_page.page(PAPER).sheet
    text = page(client)
    assert text.index("signed-in.css") < text.index(asked)
    assert '<meta name="color-scheme" content="light">' in text and '<meta name="theme-color" content="#f4ecd8">' in text


def test_a_picture_is_sent_as_a_picture_that_can_do_nothing(site):  # noqa: F811
    client, person = site
    wear(person, SUNRISE)
    [picture] = re.findall(r'url\("([^"]+)"\)', client.get(sheet_of(client)).text)
    answer = client.get(picture)
    assert answer.headers["content-type"] == "image/svg+xml" and answer.headers["x-content-type-options"] == "nosniff" and answer.text.startswith("<svg")
    assert "default-src 'none'" in answer.headers["content-security-policy"] and "unsafe" not in answer.headers["content-security-policy"]


def test_no_shared_cache_keeps_either(site):  # noqa: F811
    client, person = site
    wear(person, SUNRISE)
    asked = sheet_of(client)
    for file in (asked, *re.findall(r'url\("([^"]+)"\)', client.get(asked).text)):
        assert client.get(file).headers["cache-control"] == "private, max-age=3600"


def test_nobody_else_is_given_them(site, make_user):  # noqa: F811
    """The look of another account is no look of theirs, and signed out there is none at all."""
    client, person = site
    other = make_user("somebody-else").id
    wear(other, SUNRISE)
    held = own_look_page.page(SUNRISE)
    files = [f"{own_look_page.AT}{held.name}.css", *(f"{own_look_page.AT}{name}.svg" for name in held.pictures)]
    assert [client.get(file).status_code for file in files] == [404, 404]
    wear(person, SUNRISE)
    assert [client.get(file).status_code for file in files] == [200, 200]
    client.cookies.clear()
    assert all(client.get(file, follow_redirects=False).status_code in (303, 404) for file in files)


@pytest.mark.parametrize("asked", ["x.css", ".css", "", "%2e%2e%2fsettings", "a" * 20 + ".css"])
def test_an_address_of_no_look_is_not_found(site, asked):  # noqa: F811
    client, person = site
    wear(person, PAPER)
    assert client.get(own_look_page.AT + asked).status_code == 404


def test_a_sheet_and_a_picture_are_each_asked_for_by_their_own_kind(site):  # noqa: F811
    client, person = site
    wear(person, SUNRISE)
    held = own_look_page.page(SUNRISE)
    [picture] = held.pictures
    assert [client.get(f"{own_look_page.AT}{name}").status_code for name in (f"{held.name}.svg", f"{picture}.css", held.name)] == [404] * 3


# ================================================================ which look is worn

def test_another_look_is_another_address_and_the_old_one_is_gone(site):  # noqa: F811
    client, person = site
    wear(person, PAPER)
    old = sheet_of(client)
    wear(person, SUNRISE, new=True)
    ok(looks.set_look(person, {"own": PAPER, "new": True}, "claude"))  # an example of something else, so the old one is nowhere
    assert sheet_of(client) != old and client.get(old).status_code == 200  # the example's own
    wear(person, SUNRISE, new=True)
    ok(looks.set_look(person, {"own": LOOKS["second-game"], "new": True}, "claude"))
    assert client.get(old).status_code == 404


def test_the_page_behind_an_example_is_in_it_and_keeps_nothing(site):  # noqa: F811
    client, person = site
    ok(looks.set_look(person, {"own": PAPER}, "claude"))
    assert OURS.findall(page(client)) == []
    asked = sheet_of(client, "/today?look=example")  # /today hands the mark on to the day
    assert client.get(asked).status_code == 200
    assert OURS.findall(page(client)) == []
    with db.new_session() as s:
        assert looks.on_pages(s, person).page is None


def test_with_no_example_the_mark_changes_nothing(site):  # noqa: F811
    client, person = site
    assert OURS.findall(page(client, "/today?look=example")) == []
    pick(person, colour=GREEN)
    assert OURS.findall(page(client, "/today?look=example")) == ["/settings/look/2ec27e.css"]


def test_a_look_in_their_own_words_wins_over_the_quick_colour_which_comes_back(site):  # noqa: F811
    client, person = site
    pick(person, colour=GREEN, chart="dial")
    wear(person, PAPER)
    assert OURS.findall(page(client)) == [own_look_page.AT + own_look_page.page(PAPER).name + ".css"]
    with db.new_session() as s:
        assert looks.on_pages(s, person).chart == "bar" and looks.of(s, person).chart == "dial"
        s.execute(PersonLook.__table__.delete())
        s.commit()
    assert OURS.findall(page(client)) == ["/settings/look/2ec27e.css"]


def test_a_look_that_no_longer_passes_is_spotters_own_page(site):  # noqa: F811
    client, person = site
    wear(person, PAPER)
    with db.new_session() as s:
        s.execute(PersonLook.__table__.update().values(look="{not a look", shown=None))
        s.commit()
    text = page(client)
    assert OURS.findall(text) == [] and '<meta name="theme-color" content="#07080b">' in text


def test_settings_never_wears_a_look_in_their_own_words(site):  # noqa: F811
    """And keeps the quick colour, whose row it holds."""
    client, person = site
    pick(person, colour=GREEN)
    wear(person, PAPER)
    text = page(client, "/settings")
    assert own_look_page.AT not in text and OURS.findall(text) == ["/settings/look/2ec27e.css"] and '<meta name="color-scheme" content="dark">' in text


@pytest.mark.parametrize("address", ["/progress", "/goals"])
def test_progress_and_goals_wear_it_over_the_quick_colour(site, address):  # noqa: F811
    client, person = site
    pick(person, colour=GREEN)
    assert OURS.findall(page(client, address)) == ["/settings/look/2ec27e.css"]
    wear(person, PAPER)
    text = page(client, address)
    assert OURS.findall(text) == [own_look_page.AT + own_look_page.page(PAPER).name + ".css"] and '<meta name="color-scheme" content="light">' in text


def test_a_goal_that_comes_back_refused_is_still_in_the_look(site):  # noqa: F811
    client, person = site
    wear(person, PAPER)
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', page(client, "/goals"))[1]
    answer = client.post("/goals", data={"csrf_token": csrf, "kind": "bodyweight", "target_value": "heavy"})
    assert 400 <= answer.status_code < 500 and OURS.findall(answer.text) == [own_look_page.AT + own_look_page.page(PAPER).name + ".css"]


def test_a_page_that_does_not_say_it_is_of_the_record_wears_none(site, monkeypatch):  # noqa: F811
    """The rule is the page's own word, so it is true of a page nobody has made yet: here Today's own, with the word left out."""
    client, person = site
    wear(person, PAPER)
    env, said = web.templates.env, "{% set of_record = true %}\n"
    source = env.loader.get_source(env, "day.html")[0].replace("\r\n", "\n")
    assert source.count(said) == 1 and len(OURS.findall(page(client))) == 1
    monkeypatch.setattr(web.templates, "env", env.overlay(loader=ChoiceLoader([DictLoader({"day.html": source.replace(said, "")}), env.loader]), cache_size=0))
    text = page(client)
    assert OURS.findall(text) == [] and '<meta name="color-scheme" content="dark">' in text


# ================================================================ the order of Today

def panels(text):
    return re.findall(r'<section class="panel[^"]*" aria-labelledby="(\w+)-title"', text)


@pytest.fixture
def full(site):  # noqa: F811
    client, person = site
    ok(services.log_food(person, {"entries": [{"meal": "lunch", "description": "rice", "kcal": 700}]}, "web"))
    ok(services.log_bodyweight(person, {"kg": 80}, "web"))
    ok(services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 30}, "web"))
    ok(services.log_lifts(person, {"sets": [{"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]}, "web"))
    return client, person


@pytest.mark.parametrize("order, stands", [
    (None, ["food", "lifts", "cardio", "weight", "more"]), ([], ["food", "lifts", "cardio", "weight", "more"]),
    (["lifts"], ["lifts", "food", "cardio", "weight", "more"]), (["cardio", "body"], ["cardio", "weight", "food", "lifts", "more"])])
def test_what_a_look_names_first_is_first_in_the_page_itself(full, order, stands):
    client, person = full
    if order is not None:
        wear(person, {"order": order})
    assert panels(page(client)) == stands


def test_food_as_a_dial_is_drawn_as_one(full):
    client, person = full
    assert 'class="dial"' not in page(client)
    wear(person, {"forms": {"food": "dial"}})
    assert 'class="dial"' in page(client)


# ================================================================ Settings, the way back

def rows_of(client):
    """{a row of Your look: what it is set to}"""
    panel = re.search(r'aria-labelledby="look-title">.*?</section>', client.get("/settings").text, re.DOTALL)[0]
    return {name: re.sub(r"<[^>]+>", "", words) for name, words in re.findall(r"<summary><span>([^<]+)</span>\s*<em>(.*?)</em>", panel, re.DOTALL)}


WON = {"Colour", "The day so far", "After you log"}


def test_settings_says_nothing_of_a_look_they_do_not_have(site):  # noqa: F811
    client, _ = site
    rows = rows_of(client)
    assert WON < {*rows} and "Your own look" not in {*rows, *rows.values()} and "own-look-off" not in client.get("/settings").text


def test_a_look_on_has_a_row_and_the_rows_it_wins_over_say_so(site):  # noqa: F811
    client, person = site
    pick(person, colour=GREEN, cards="questions")
    before = rows_of(client)
    wear(person, PAPER)
    rows = rows_of(client)
    assert next(iter(rows.items())) == ("Your own look", "On")
    assert rows == {"Your own look": "On", **before, **dict.fromkeys(WON, "Your own look")}
    assert client.get("/settings").text.count("Your own look decides this.") == 3


def test_taking_it_off_leaves_every_quick_choice_and_1_step_back(site):  # noqa: F811
    client, person = site
    pick(person, colour=GREEN)
    before = rows_of(client)
    wear(person, PAPER)
    assert "saved=look" in send(client, "own-look-off").headers["location"]
    assert rows_of(client) == before and OURS.findall(page(client)) == ["/settings/look/2ec27e.css"]
    ok(looks.set_look(person, {"back": True}, "claude"))
    assert sheet_of(client).endswith(own_look_page.page(PAPER).name + ".css")


def test_the_standard_look_takes_off_both(site):  # noqa: F811
    client, person = site
    wear(person, PAPER)
    send(client, "standard-look")
    assert OURS.findall(page(client)) == [] and "Your own look" not in rows_of(client) and 'value="standard-look"' not in client.get("/settings").text


@pytest.mark.parametrize("broken", ["{not a look", '{"letters": "wingdings"}', '["a list"]', "null"])
@pytest.mark.parametrize("asks", ["own-look-off", "standard-look"])
def test_a_look_that_cannot_be_drawn_still_has_both_ways_back(site, broken, asks):  # noqa: F811
    client, person = site
    wear(person, PAPER)
    with db.new_session() as s:
        s.execute(PersonLook.__table__.update().values(look=broken))
        s.commit()
    assert rows_of(client)["Your own look"] == "Cannot be drawn"
    assert "saved=look" in send(client, asks).headers["location"]
    assert "Your own look" not in rows_of(client) and OURS.findall(page(client)) == []
