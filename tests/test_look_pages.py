"""A person's own look on the 4 signed-in pages, and its rows on Settings (app/web.py, app/signed_in_web.py, app/drawn.py).
Synthetic data; no network."""
import re

import pytest

from app import db, drawn, look, services, signed_in_web
from app.services import looks
from tests.test_rebirth_memory import ok, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

PAGES = ("/today", "/progress", "/goals", "/settings")
GREEN = "#2ec27e"
FOOD = {"total_kcal": 1500, "target_kcal": 2000, "remaining_kcal": 500, "meals": {"lunch": [
    {"id": 1, "meal": "lunch", "kcal": 1500, "protein_g": 130, "carbs_g": 90, "fat_g": 40, "description": "Rice"}]},
    "macros": {"protein": {"g": 130, "target_g": 120, "left_g": -10}, "carbs": {"g": 90, "target_g": 200, "left_g": 110}, "fat": {"g": 40, "target_g": 70, "left_g": 30}}}


@pytest.fixture
def site(switched, web_client):  # noqa: F811
    client = web_client(**switched[0])
    sign_in(client)
    person = only_user().id
    ok(services.update_settings(person, {"time_zone": "UTC", "calorie_target_kcal": 2000, "protein_target_g": 120}, "web"))
    return client, person


def pick(person, **choices):
    return ok(looks.set_look(person, {"keep": True, **choices}, "claude"))


def send(client, row, **fields):
    page = client.get("/settings").text
    [form] = [one for one in re.findall(r"<form.*?</form>", page, re.DOTALL) if f'name="of_look" value="{row}"' in one]
    hidden = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', form))
    return client.post("/settings", data=hidden | fields)


# ================================================================ the colour

def test_with_no_choice_no_page_asks_for_a_sheet_of_its_own(site):
    client, _ = site
    assert all("/settings/look/" not in client.get(page, follow_redirects=True).text for page in PAGES)


def test_a_colour_is_on_all_4_pages_after_their_own_sheet(site):
    client, person = site
    pick(person, colour=GREEN)
    for page in PAGES:
        assert client.get(page, follow_redirects=True).status_code == 200, page
        text = client.get(page, follow_redirects=True).text
        assert text.index("signed-in.css") < text.index('href="/settings/look/2ec27e.css"'), page
    sheet = client.get("/settings/look/2ec27e.css")
    assert sheet.headers["content-type"].startswith("text/css") and "--mine:#" in sheet.text
    assert all(f"--{area}:{GREEN}" in sheet.text for area in ("food", "lifts", "cardio", "body"))


@pytest.mark.parametrize("asked", ["red", "2ec27", "2ec27e;}", "2EC27E"])
def test_a_sheet_is_of_a_colour_and_of_nothing_else(site, asked):
    assert site[0].get(f"/settings/look/{asked}.css").status_code == 404


@pytest.mark.parametrize("colour", ["#000000", "#00205b", "#7a0000", GREEN, "#ffffff", "#ffff00", "#ff00ff"])
def test_every_colour_can_be_read_on_a_panel(colour):
    names = dict(re.findall(r"(--[a-z]+):(#[0-9a-f]{6})", look.sheet(colour)))
    assert look.contrast(names["--food"], "#12151d") >= 4.5 and look.contrast(names["--mine"], names["--food"]) >= 1.6


# ================================================================ the day's food

def rows(chosen):
    return [row["name"] for row in signed_in_web.eaten(FOOD, chosen)["macros"]]


def test_what_is_left_out_has_no_row_and_what_leads_stands_first():
    assert rows(look.STANDARD) == ["Calories", "Protein", "Carbs", "Fat"]
    assert rows(look.Look(hide=("carbs",), lead="fat")) == ["Fat", "Calories", "Protein"]


def test_a_day_as_a_bar_is_the_first_of_the_bars_and_no_dial():
    held = signed_in_web.eaten(FOOD, look.Look(chart="bar"))
    assert held["dial"] is None and [row["name"] for row in held["macros"]] == ["Calories", "Protein", "Carbs", "Fat"]
    first = held["macros"][0]
    assert (first["number"], first["after"], first["of"]) == ("500\xa0kcal", "left", "1,500 of 2,000\xa0kcal")
    assert signed_in_web.eaten(FOOD, look.Look(chart="dial"))["dial"]
    assert rows(look.Look(chart="bar", lead="protein")) == ["Protein", "Calories", "Carbs", "Fat"]
    assert rows(look.Look(chart="bar", lead="protein", hide=("calories",))) == ["Protein", "Carbs", "Fat", "Calories"]


def test_only_a_goal_to_stay_under_has_an_over():
    held = {row["name"]: str(row["bar"]) for row in signed_in_web.eaten({**FOOD, "total_kcal": 2300, "remaining_kcal": -300}, look.Look(chart="bar"))["macros"]}
    assert 'class="over"' in held["Calories"] and 'class="over"' not in held["Protein"]


def test_what_is_over_is_drawn_last_so_a_picked_meal_does_not_hide_it():
    for svg in (drawn.bar(130, 120, (130,), "a", "b"), drawn.dial(130, 120, (130,), "a", "b")):
        assert str(svg).index("picked") < str(svg).index("over")


# ================================================================ Settings

def test_each_row_keeps_its_own_choice_and_leaves_the_others(site):
    client, person = site
    send(client, "colour", colour="own", colour_own=GREEN)
    send(client, "chart", chart="bar")
    send(client, "hide", shown=["protein", "fat"])
    send(client, "cards", cards="questions")
    with db.new_session() as s:
        assert looks.of(s, person) == look.Look(colour=GREEN, hide=("calories", "carbs"), lead="calories", chart="bar", cards="questions")
    assert "#2ec27e" in client.get("/settings").text
    send(client, "colour", colour="standard", colour_own=GREEN)
    send(client, "hide", shown=["calories", "protein", "carbs", "fat"])
    assert "/settings/look/" not in client.get("/settings").text


def test_leaving_out_all_4_is_refused_in_its_row(site):
    client, _ = site
    answer = send(client, "hide")
    assert answer.status_code == 400 and "Leave at least 1 on the card." in answer.text


def test_the_way_back_is_one_button_and_there_only_for_a_look_of_their_own(site):
    client, person = site
    assert 'value="standard-look"' not in client.get("/settings").text
    pick(person, colour=GREEN, size="short")
    send(client, "standard-look")
    with db.new_session() as s:
        assert looks.of(s, person).standard


def row(client, asks):
    [form] = [one for one in re.findall(r"<form.*?</form>", client.get("/settings").text, re.DOTALL) if f'name="of_look" value="{asks}"' in one]
    return form


def test_with_the_calories_left_out_the_row_of_what_leads_says_what_does(site):
    client, person = site
    pick(person, hide=["calories", "carbs"])
    assert re.findall(r'name="lead" value="(\w+)" checked', row(client, "lead")) == ["protein"]


@pytest.mark.parametrize("asks, sent", [("hide", {}), ("chart", {"chart": "pie"}), ("colour", {"colour": "own", "colour_own": "red"}),
                                        ("colour", {"colour": "standard", "colour_own": "a\x00b"})])
def test_what_was_refused_is_tied_to_its_words(site, asks, sent):
    client, _ = site
    [form] = [one for one in re.findall(r"<form.*?</form>", send(client, asks, **sent).text, re.DOTALL) if f'name="of_look" value="{asks}"' in one]
    asked = re.findall(r'<input type="(?:radio|checkbox|color)"[^>]*>', form)
    assert 'id="look-error"' in form and asked and all('aria-invalid="true" aria-describedby="look-error"' in one for one in asked)
