"""What stands first and what is left out are of anything a person follows (app/look.py, app/services/looks.py), and not of what a food
counts alone. Water and steps are what is followed beside food."""
import csv
import io
import re

from app import db, look, services
from app.services import looks
from app.want_store import wants
from tests.test_cards import chat, food  # noqa: F401 - fixtures
from tests.test_look_pages import row, send
from tests.test_look_pages import site as pages  # noqa: F401 - fixtures
from tests.test_looks import pick, rows
from tests.test_places import aim, sent, water
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

LIST = {"calories": "Calories", "protein": "Protein", "water": "Water", "thing:1000000000": "Magnesium"}


# ================================================================ the choices, of any list

def test_what_is_followed_is_handed_in_and_no_thing_of_it_is_special():
    held = look.of({"lead": "water", "hide": "protein thing:1000000000"}, LIST)
    assert held.order == ("water", "calories") and held.ordered == ("Water", "Calories") and held.unsaid == {"protein", "thing:1000000000"}
    assert held.asked({"show": ["protein"]}) == ({"hide": "thing:1000000000"}, [])
    values, [refused] = held.asked({"hide": ["calories", "water"]})
    assert values == {} and refused["field"] == "hide"
    assert "water" in look.of({}, LIST).asked({"lead": "fat"})[1][0]["fix"]


def test_a_thing_they_stopped_following_is_passed_over():
    kept = {"lead": "water", "hide": "protein water"}
    assert look.of(kept) == look.of({"hide": "protein"}) and look.of(kept, LIST).hide == ("protein", "water")


def test_what_is_left_out_has_a_row_each_so_no_number_of_them_is_too_many():
    assert max(len(looks.LEFT_OUT + id_) for id_ in LIST) <= wants.c.name.type.length and len(looks.YES) <= wants.c.answer.type.length


# ================================================================ kept, and on the card

def followed(card):
    return [row["id"] for row in card["parts"][0]["picture"]["rows"]]


def test_water_is_left_out_and_stands_first_as_a_figure_of_food_does(chat):
    lunch = lambda what, ml: {"items": [food((what, 200, {}), meal="lunch"), water(ml)]}  # noqa: E731
    refused = looks.set_look(chat.uid, {"hide": ["water"]}, "claude")
    assert refused["error"] == "invalid_field"  # nobody follows it yet
    chat.settings(calorie_target_kcal=2000)
    aim(chat, "water", 2000)
    assert followed(sent(chat, **lunch("Soup", 500))) == ["calories", "water"]
    pick(chat.uid, lead="water")
    assert followed(sent(chat, **lunch("Rice", 300))) == ["water", "calories"]
    said = pick(chat.uid, hide=["water", "fat"])
    assert "Left out: fat and water." in said["summary"] and rows(chat.uid) == {"look_lead": None, "look_hide:fat": "yes", "look_hide:water": "yes"}
    assert followed(sent(chat, **lunch("Dal", 200))) == ["calories"]


def test_what_they_stopped_following_is_kept_for_when_they_follow_it_again(chat):
    aim(chat, "water", 2000)
    pick(chat.uid, hide=["water", "fat"])
    aim(chat, "water", None)
    pick(chat.uid, show=["fat"])
    assert rows(chat.uid) == {"look_hide:water": "yes"}
    with db.new_session() as s:
        assert looks.of(s, chat.uid).standard
    ok(looks.set_look(chat.uid, {"standard": True}, "claude"))
    assert rows(chat.uid) == {}


# ================================================================ Settings

def test_settings_lists_each_thing_they_follow(chat, pages):
    client, person = pages
    boxes = lambda: re.findall(r'name="shown" value="([^"]+)"( checked)?', row(client, "hide"))  # noqa: E731
    assert [name for name, _ in boxes()] == ["calories", "protein", "carbs", "fat"]
    chat.uid = person
    aim(chat, "water", 2000)
    assert [name for name, _ in boxes()] == ["calories", "protein", "carbs", "fat", "water"]
    send(client, "hide", shown=["calories", "protein", "carbs", "fat"])
    assert dict(boxes())["water"] == "" and dict(boxes())["fat"] == " checked"
    assert re.findall(r'name="lead" value="([^"]+)"', row(client, "lead")) == ["calories", "protein", "carbs", "fat"]


# ================================================================ the words of it

def test_a_thing_is_named_by_its_name_or_its_id_and_a_refusal_lists_the_names():
    held = look.of({}, LIST)
    for said in ("Magnesium", " magnesium ", "thing:1000000000"):
        assert held.asked({"hide": [said]}) == ({"hide": "thing:1000000000"}, []) and held.asked({"lead": said}) == ({"lead": "thing:1000000000"}, [])
    for field in ("hide", "show", "lead"):
        assert held.asked({field: "iron"})[1][0]["fix"].endswith("calories, protein, water, magnesium.")


def test_the_export_has_a_row_for_each_choice_in_the_words_of_settings(chat):
    aim(chat, "water", 2000)
    pick(chat.uid, colour="#2ec27e", hide=["water", "fat"], lead="protein", chart="dial", size="short", cards="questions")
    pick(chat.uid, size="full")
    read = csv.reader(io.StringIO(services.export_data(chat.uid)["files"]["your_answers.csv"]))
    assert {tuple(row[:2]) for row in read if row[0].startswith("Your look")} == {
        ("Your look: Colour", "#2ec27e"), ("Your look: On a meal", "Water left out"), ("Your look: On a meal", "Fat left out"), ("Your look: First on a meal", "Protein"),
        ("Your look: The day so far", "Dial"), ("Your look: After you log", "Standard"), ("Your look: When a card comes", "Questions")}


def test_the_answer_says_the_day_apart_from_what_stands_first(chat):
    said = pick(chat.uid, lead="protein", size="short")["summary"]
    assert "A meal's card: protein first. The day's calories: a bar. After a log: a short card, in words with no graph." in said
