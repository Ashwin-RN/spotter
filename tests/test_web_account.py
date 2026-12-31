"""Stage 5 on the web, the account side: an empty account's Today, no banner and no tag,
the saved-food line, Foods through list_saved_foods, Export my data, Delete my account, and the
provider seam's delete_identity.

The page tests replace the services with the contract's result shapes. A few run the real services
end to end.
"""

import asyncio
import html
import inspect
import io
import re
import zipfile
from datetime import timedelta

import pytest
import workos
from markupsafe import escape
from sqlalchemy import select
from workos.user_management._resource import AsyncUserManagement

from app import db, formatting, services, web, web_auth
from app.services import account
from app.formatting import show
from app.models import CallLog, User
from tests.live import Bodyweight, SavedFood

from . import signed_in
from .conftest import settings
from .test_pages_text import Node, parse, tables
from .test_web import (  # noqa: F401 - fixtures
    CSP, SITE, TABS_CSP, TOO_MANY, WEB, FakeSeam, calls, client, only_user, post, rows, seam, session_of, sign_in,
    post_as_drawn, stock, stock_food, today_of, user_count, web_client,
)


def plain(page: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", page))


@pytest.fixture
def signed(client):
    sign_in(client)
    return client


@pytest.fixture
def no_zone(signed):
    """The person signed in has no time zone yet, as after their first sign-in."""
    with db.session_scope() as s:
        s.get(User, only_user().id).time_zone = None


@pytest.fixture
def empty_state(monkeypatch):
    """empty_state(empty): what Today is told by account_empty."""
    def install(empty: bool):
        monkeypatch.setattr(services, "account_empty", lambda *a: {"empty": empty})

    return install


def recorder(monkeypatch, name: str, answer: dict) -> list:
    sent = []
    monkeypatch.setattr(services, name, lambda *args: sent.append(args) or dict(answer), raising=False)
    return sent


# ---------------------------------------------------------------- an empty account's Today: what to do first

FIRST_STEP = "Send this to your AI. It asks you 3 questions. Then tell it what you eat, lift or do."


def test_an_empty_today_says_what_to_do_first_and_holds_no_form(signed):
    today = today_of(only_user()).isoformat()
    page = signed.get(f"/day/{today}").text
    [hello] = signed_in.main(page).find_all("section", "hello")
    assert hello.find_all("h2")[0].text() == "Your record starts here"
    assert [signed_in.text(p) for p in hello.find_all("p", "lead")] == [FIRST_STEP]
    assert [c.text() for c in hello.find_all("code")] == ["Hey, can you help me set up Spotter?"]
    assert not hello.find_all("form") and [b.attrs.get("type") for b in hello.find_all("button")] == ["button"]  # Copy alone
    assert "sample" not in page.casefold()


def test_the_first_step_shows_only_on_an_empty_accounts_today(signed, empty_state):
    said = lambda day: [signed_in.text(p) for p in signed_in.main(  # noqa: E731
        signed.get(f"/day/{day.isoformat()}").text).find_all("p", "lead")]
    today = today_of(only_user())
    yesterday = today - timedelta(days=1)
    assert said(today) == [FIRST_STEP] and said(yesterday) == []  # not on another day
    services.log_bodyweight(only_user().id, {"kg": "80", "date": yesterday.isoformat()}, "claude")
    assert said(today) == []  # not once anything is there
    empty_state(True)
    assert said(today) == [FIRST_STEP]  # the service decides


# ---------------------------------------------------------------- no banner, no tag

def test_no_row_carries_a_tag_beyond_its_own_even_with_a_stray_mark(signed, monkeypatch):
    """Decision 1: the sample tag is gone. A read that still carried is_sample (none does) would draw nothing more: the page
    is the same with it and without."""
    uid = only_user().id
    stock_food(only_user())
    services.log_lifts(uid, {"sets": [{"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude")
    services.log_measurement(uid, {"kind": "waist", "value": "84"}, "claude")
    today = today_of(only_user()).isoformat()
    real, marks = services.get_log, []

    def marked(*args, **asked):
        result = real(*args, **asked)
        for day in result["days"]:
            rows = [*day["sessions"], *day["measurements"], *(day.get("cardio") or []),
                    *(f for meal in ((day.get("food") or {}).get("meals") or {}).values() for f in meal)]
            rows += [day["weigh_in"]] if day.get("weigh_in") else []
            for row in rows:
                row["is_sample"] = True
                marks.append(row)
        return result

    drawn = lambda: re.sub(r'(name="key" value="|data-today-lasts=")[^"]+', r"\1", signed.get(f"/day/{today}").text)  # noqa: E731
    plain_page = drawn()
    monkeypatch.setattr(services, "get_log", marked)
    page = drawn()
    assert len(marks) >= 7 and page == plain_page and "sample" not in page.casefold()
    assert signed_in.rows(signed_in.panel(page, "Lifts")) == {
        "Back Squat": "Sets of 5 60 kg", "The whole session": ""}
    assert signed_in.rows(signed_in.panel(page, "Cardio")) == {"Treadmill Run": "30:00"}
    assert "Estimated calories" in signed_in.facts(signed_in.panel(page, "Cardio"))
    assert signed_in.rows(signed_in.panel(page, "Body weight")) == {"Weigh-in today": "80 kg"}
    assert signed_in.rows(signed_in.panel(page, "Also logged")) == {"Waist": "84 cm"}
    # Each food says one source: of the 3 in 2 meals.
    assert [(f["meal"], f["name"], f["small"]) for f in signed_in.foods(page)] == [
        ("Breakfast", "Tea", "You gave this number."), ("Lunch", "Roti", "2 rotis. From your saved foods."), ("Lunch", "Dal", "1. Estimate.")]


def test_the_four_weeks_fill_the_pages_with_no_word_of_sample_data(signed):
    from evals.four_weeks import four_weeks  # noqa: PLC0415
    assert "error" not in four_weeks(only_user().id)
    today = today_of(only_user()).isoformat()
    for path in (f"/day/{today}", "/progress", "/goals", "/foods", "/settings"):
        page = signed.get(path).text
        assert "sample" not in page.casefold(), path
    assert signed.get("/goals").text.count('value="hit"') == 3
    assert "Nothing logged yet" not in signed.get(f"/day/{today}").text


# ---------------------------------------------------------------- the saved-food line (decision 14)

@pytest.mark.parametrize("servings, label, says", [
    (2, "1 roti", "2 rotis"), (1, "1 roti", "1 roti"), (1.5, "1 bowl", "1.5 bowls"), (2, "1 cup", "2 cups"),
    (2, "1 medium apple", "2 medium apples"), (2, "1 large egg", "2 large eggs"), (3, "1 small roti", "3 small rotis"),
    (2, "1 oz", "2 × 1 oz"), (2, "1 g", "2 × 1 g"), (2, "1 tbsp", "2 × 1 tbsp"), (2, "1 tsp", "2 × 1 tsp"),
    (2, "1 ml", "2 × 1 ml"), (2, "1 tomato", "2 × 1 tomato"), (2, "1 child", "2 × 1 child"),
    (2, "1 glass", "2 × 1 glass"), (3, "1 patty", "3 × 1 patty"), (2, "1 medium", "2 × 1 medium"),
    (2, "1 bowl dal", "2 × 1 bowl dal"), (2, "100 g", "2 × 100 g"), (1, "100 g", "100 g"), (1, "1 roti (40 g)", "1 roti (40 g)"),
    (0.5, "half plate", "0.5 × half plate"), (2, None, "2"), (2, "", "2"), (2, "  ", "2"),
])
def test_the_serving_in_its_own_words(servings, label, says):
    assert web.serving_text(servings, label) == says


@pytest.mark.parametrize("description, name, same", [
    ("Roti", "Roti", True), ("roti", "Roti", True), (" ROTI ", "Roti", True), ("Two rotis", "Roti", False),
    (None, "Roti", False),
])
def test_a_description_that_only_repeats_the_name_counts_as_the_name(description, name, same):
    assert web.same_name(description, name) is same


def test_a_lower_case_description_is_not_shown_beside_its_name(signed):
    uid = only_user().id
    fed = stock_food(only_user())
    services.log_food(uid, {"entries": [{"description": "roti", "saved_food_id": fed["roti"], "servings": 1,
                                         "meal": "dinner"}]}, "claude")
    [dinner] = [said for meal, *said in foods_of(signed, fed["today"]) if meal == "Dinner"]
    assert dinner == ["Roti", "120 kcal", "1 roti. From your saved foods."]


def foods_of(client, today: str) -> list[tuple]:
    """(the meal, the food's name, its calories, the line under it) of each food on the day's page."""
    return [(f["meal"], f["name"], f["kcal"], f["small"]) for f in signed_in.foods(client.get(f"/day/{today}").text)]


def test_a_saved_food_line_shows_a_different_description_once(signed):
    uid = only_user().id
    fed = stock_food(only_user())
    services.log_food(uid, {"entries": [{"description": "Two rotis with ghee", "saved_food_id": fed["roti"],
                                         "servings": 2, "meal": "lunch"}]}, "claude")
    lunch = [said for said in foods_of(signed, fed["today"]) if said[1] == "Roti"]
    assert lunch == [("Lunch", "Roti", "240 kcal", "2 rotis. From your saved foods."),  # the description is the name
                     ("Lunch", "Roti", "240 kcal", "2 rotis. From your saved foods. Two rotis with ghee")]


def test_a_deleted_saved_food_still_names_its_entries(signed):
    fed = stock_food(only_user())
    services.delete_entry(only_user().id, "saved_food", fed["roti"])
    assert ("Lunch", "Roti", "240 kcal", "2 rotis. From your saved foods.") in foods_of(signed, fed["today"])


def test_a_food_with_no_saved_food_is_its_description(signed):
    fed = stock_food(only_user())
    [dal] = [said for said in foods_of(signed, fed["today"]) if said[1] == "Dal"]
    assert dal == ("Lunch", "Dal", "180 kcal", "1. Estimate.")  # its portion, "1"


# ---------------------------------------------------------------- Foods reads list_saved_foods

FOODS = {"foods": [
    {"id": 11, "name": "Dal bowl", "serving_label": "1 bowl", "kcal_per_serving": 180, "grams_per_serving": None,
     "times_logged": 7, "last_logged": "2026-11-09", "deleted_at": None},
    {"id": 12, "name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120, "grams_per_serving": 40,
     "times_logged": 0, "last_logged": None, "deleted_at": None},
    {"id": 13, "name": "Gone stew", "serving_label": "1 bowl", "kcal_per_serving": 300, "grams_per_serving": None,
     "times_logged": 2, "last_logged": "2026-10-01", "deleted_at": "2026-11-01T00:00:00+00:00"},
], "summary": ""}


def test_foods_reads_list_saved_foods_and_shows_live_ones(signed, monkeypatch):
    sent = recorder(monkeypatch, "list_saved_foods", FOODS)
    page = signed.get("/foods").text
    assert sent == [(only_user().id,)]
    dal, roti = signed_in.foods_figures(page)
    assert dal == {"name": "Dal bowl", "kcal": "180", "lines": [("One serving is", "1 bowl"), ("Times logged", "7")]}
    assert roti["name"] == "Roti" and "Gone stew" not in page
    # The list is a stand-in and the database holds none of its foods, so the stamp the edit page reads first is a
    # stand-in too: with no stamp found a GET is the 404, and never a form with no stamp (edit-history.md).
    recorder(monkeypatch, "get_entry", {"updated_at": "2026-11-10T08:00:00+00:00"})
    assert signed.get("/foods/12/edit").status_code == 200 and signed.get("/foods/13/edit").status_code == 404


# ---------------------------------------------------------------- Foods, rebuilt (pass B15)

EMPTY_FOODS = "None yet. Tell your AI a food you eat often and its number, and ask it to save it."
FOLD_FIELDS = ["name", "serving_label", "kcal_per_serving", "grams_per_serving"]
EDIT_FIELDS = FOLD_FIELDS[1:]
FIGURES = {"foods": [
    {"id": 21, "name": "Ghee rice", "serving_label": "1 plate", "kcal_per_serving": 412.25,
     "grams_per_serving": 1250.75, "times_logged": 1234, "last_logged": "2026-11-09",
     "deleted_at": None},
    {"id": 22, "name": "Black coffee", "serving_label": "1 cup", "kcal_per_serving": 0, "grams_per_serving": None,
     "times_logged": 0, "last_logged": None, "deleted_at": None},
    {"id": 23, "name": "Gone stew", "serving_label": "1 bowl", "kcal_per_serving": 300, "grams_per_serving": 10,
     "times_logged": 2, "last_logged": "2026-10-01", "deleted_at": "2026-11-01T00:00:00+00:00"},
], "summary": ""}


def main_parts(page: str) -> list[tuple[str, list[str]]]:
    """Each element in main, in markup order: its tag and classes."""
    [main] = parse(page).find_all("main")
    return [(n.tag, n.classes) for n in main.elements()]


def save_fold(page: str) -> Node:
    [details] = [d for d in parse(page).find_all("details", "add") if d.attrs.get("id") == "save-food"]
    return details


def strips(page: str) -> list[str]:
    """Every strip after a write: a p.ok or a div.ok, its words."""
    dom = parse(page)
    return [n.text().replace(" Undo", "") for n in dom.find_all("p", "ok") + dom.find_all("div", "ok")]


def control(page: str, name: str) -> Node:
    [found] = [n for n in parse(page).iter()
               if n.tag in ("input", "select", "textarea") and n.attrs.get("name") == name]
    return found


def field_lines(page: str, prefix: str) -> dict[str, str]:
    """Each field error under its field, by the field's name: the p.error its input names, the input invalid."""
    out = {}
    for error in parse(page).find_all("p", "error"):
        field = error.attrs["id"].removeprefix(prefix + "-").removesuffix("-error")
        tied = control(page, field)
        assert tied.attrs.get("aria-invalid") == "true", field
        assert error.attrs["id"] in tied.attrs.get("aria-describedby", "").split(), field
        out[field] = error.text()
    return out


def top_lines(page: str) -> list[str]:
    return [p.text() for d in parse(page).find_all("div", "error") for p in d.find_all("p")]


def saved_foods(user_id: int) -> list[tuple]:
    return [(f.name, f.serving_label, f.kcal_per_serving, f.grams_per_serving, f.deleted_at is None)
            for f in rows(SavedFood, user_id)]


@pytest.fixture
def real_save_food(monkeypatch):
    """Every answer save_food really gives through the page, in order."""
    answers, real = [], services.save_food
    monkeypatch.setattr(services, "save_food", lambda *args: answers.append(real(*args)) or answers[-1])
    return answers


def test_foods_in_the_contracts_order(signed):
    """The way back, the h1, one strip, then the Saved foods panel: its name, the foods, Save a food."""
    services.save_food(only_user().id, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    page = signed.get("/foods?saved=saved_food").text
    assert main_parts(page) == [("nav", ["day-nav", "up"]), ("header", ["head", "plain"]), ("p", ["ok"]), ("div", ["board", "one"])]
    [head] = parse(page).find_all("header", "head")
    assert [(n.tag, n.classes, n.text()) for n in head.elements()] == [("h1", [], "Foods")]
    assert '<a class="back" href="/settings">Settings</a>' in page
    [panel] = [n for n in parse(page).iter() if n.is_(cls="panel")]
    assert (panel.classes, panel.attrs["aria-labelledby"]) == (["panel", "of-food"], "saved-foods-title")
    assert [(n.tag, n.classes) for n in panel.elements()] == [("div", ["hrow"]), ("div", ["list"]), ("div", ["inside"])]
    assert [n.text() for n in panel.elements()[0].elements()] == ["Saved foods", "kcal a serving"]
    assert [d.attrs["id"] for d in panel.elements()[2].elements()] == ["save-food"]
    assert '<main class="page" id="main"' in page and "<title>Foods · Spotter</title>" in page


def test_the_saved_foods_columns_and_their_order_with_and_without_grams(signed, monkeypatch):
    terms = lambda page: [[term for term, _ in f["lines"]] for f in signed_in.saved_foods(page)]  # noqa: E731
    macros = {"protein_g_per_serving": 12.5, "carbs_g_per_serving": 60, "fat_g_per_serving": 0}
    whole = {**FIGURES, "foods": [{**f, **(macros if f["id"] == 21 else dict.fromkeys(macros))} for f in FIGURES["foods"]]}
    recorder(monkeypatch, "list_saved_foods", whole)
    assert terms(signed.get("/foods").text) == [  # the deleted food is not shown
        ["One serving is", "Grams", "Protein", "Carbs", "Fat", "Times logged"], ["One serving is", "Times logged"]]
    no_grams = {**FIGURES, "foods": [{**f, "grams_per_serving": None} for f in FIGURES["foods"]]}
    recorder(monkeypatch, "list_saved_foods", no_grams)
    page = signed.get("/foods").text
    assert terms(page) == [["One serving is", "Times logged"]] * 2
    listed = page.split('id="saved-foods-title"')[1].split('<details class="add"')[0]
    assert "Grams" not in listed and "Roti" not in listed and "Black coffee" in listed


def test_each_cell_is_its_reads_own_field_through_its_filter(signed, monkeypatch):
    """Line by line, against list_saved_foods: the name, kcal_per_serving, the serving as written, grams through show and
    times_logged (count), a food with no grams no line of them: no dash, no 0."""
    recorder(monkeypatch, "list_saved_foods", FIGURES)
    page = signed.get("/foods").text
    live = [f for f in FIGURES["foods"] if f["deleted_at"] is None]
    want = [{"name": f["name"], "kcal": show(f["kcal_per_serving"], "kcal_per_serving", page=True, unit=False),
             "lines": [("One serving is", f["serving_label"])]
             + ([("Grams", show(f["grams_per_serving"], "grams", page=True))] if f["grams_per_serving"] is not None else [])
             + [("Times logged", show(f["times_logged"], "count", page=True) if f["times_logged"] else "Not yet")]} for f in live]
    assert signed_in.foods_figures(page) == want
    assert want == [{"name": "Ghee rice", "kcal": "412", "lines": [("One serving is", "1 plate"), ("Grams", "1,250.75\u00a0g"),
                                                                    ("Times logged", "1,234")]},
                    {"name": "Black coffee", "kcal": "0", "lines": [("One serving is", "1 cup"), ("Times logged", "Not yet")]}]
    assert [f["tags"] for f in signed_in.saved_foods(page)] == [[], []]  # no tag
    row = re.search(r'<details><summary><span>Black coffee</span>.*?</details>', page, re.S).group(0)
    assert "Grams" not in row and "–" not in row and "-" not in re.sub(r'<[^>]+>', "", row)
    assert '<a class="action" href="/foods/22/edit">Edit</a>' in row
    assert re.search(r'<form method="post" action="/foods/22/delete" class="inline">\s*<input type="hidden" '
                     r'name="csrf_token" value="[^"]+">\s*<button class="link">Delete</button>\s*'
                     r'<input type="hidden" name="key" value="[^"]+">\s*</form>', row)


def test_no_saved_foods_is_a_dashed_card_and_the_fold_out_open(signed):
    page = signed.get("/foods").text
    assert main_parts(page) == [("nav", ["day-nav", "up"]), ("header", ["head", "plain"]), ("div", ["board", "one"])]
    [panel] = [n for n in parse(page).iter() if n.is_(cls="panel")]
    assert [(n.tag, n.classes) for n in panel.elements()] == [("div", ["hrow"]), ("p", ["note"]), ("div", ["inside"])]
    assert panel.elements()[1].text() == EMPTY_FOODS and "kcal a serving" not in panel.text()
    assert signed_in.saved_foods(page) == [] and "open" in save_fold(page).attrs


def test_the_fold_out_is_closed_with_saved_foods_and_open_after_a_refusal(signed, real_save_food):
    services.save_food(only_user().id, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    for address in ("/foods", "/foods?saved=saved_food", "/foods?deleted=saved_food:1", "/foods?add=food"):
        assert "open" not in save_fold(signed.get(address).text).attrs, address
    r = post(signed, "/foods", name="Idli", serving_label="1 idli", kcal_per_serving="lots")
    assert r.status_code == 400 and "error" in real_save_food[-1] and "open" in save_fold(r.text).attrs


def test_the_save_a_food_form_holds_its_fields_in_order(signed):
    page = signed.get("/foods").text
    fold = save_fold(page)
    assert [n.text() for n in fold.elements() if n.tag == "summary"] == ["Save a food"]
    [form] = fold.find_all("form")
    assert (form.attrs["method"], form.attrs["action"]) == ("post", "/foods#save-food")
    fields = [(f.find_all("label")[0].text(), f.find_all("input")[0].attrs) for f in form.find_all("div", "field")]
    assert [(label, attrs["name"]) for label, attrs in fields] == [
        ("Name", "name"), ("One serving is", "serving_label"), ("Calories in one serving (kcal)", "kcal_per_serving"),
        ("Grams in one serving (g)", "grams_per_serving")]
    assert [attrs.get("inputmode") for _, attrs in fields] == [None, None, "decimal", "decimal"]
    assert [p.text() for p in form.find_all("p", "hint")] == ["Optional"]
    assert control(page, "grams_per_serving").attrs["aria-describedby"] == "food-grams_per_serving-hint"
    [button] = form.find_all("button")
    assert (button.classes, button.text()) == (["primary"], "Save food")
    assert [p.text() for p in form.find_all("p", "small")] == [
        "Saving a name you already have updates it. A saved meal is changed through your assistant."]
    assert [n.tag for n in form.elements()][-3:] == ["div", "p", "input"]  # the button, the grey line, the hidden key


@pytest.mark.parametrize("address, words", [
    ("/foods?saved=saved_food", ["Saved food saved."]), ("/foods?restored=saved_food", ["Saved food restored."]),
    ("/foods?deleted=saved_food:{id}", ["Saved food deleted."]),
    ("/foods?saved=unchanged", []), ("/foods?saved=1", []), ("/foods?deleted={id}", []),
    ("/foods?deleted=saved_food:0{id}", []), ("/foods?deleted=bodyweight:{id}", []), ("/foods?restored=1", []),
    ("/foods", []),
])
def test_each_mark_shows_its_one_strip_or_none(signed, address, words):
    food = services.save_food(only_user().id, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120},
                              "claude")["id"]
    page = signed.get(address.format(id=food)).text
    assert strips(page) == words
    if "deleted=saved_food:" in address and words:
        undo = re.search(r'<div class="ok undo">\s*Saved food deleted\.\s*<form method="post" '
                         rf'action="/foods/{food}/restore" class="inline">\s*<input type="hidden" name="csrf_token" '
                         r'value="([^"]+)">\s*<button class="link">Undo</button>\s*<input type="hidden" name="key" '
                         r'value="[^"]+">\s*</form>\s*</div>', page)
        assert undo and undo.group(1) == session_of(signed)["csrf"]


def test_a_save_a_delete_and_an_undo_land_on_their_strips(signed):
    uid = only_user().id
    r = post(signed, "/foods", name="Idli", serving_label="1 idli", kcal_per_serving="58", grams_per_serving="")
    assert r.headers["location"] == SITE + "/foods?saved=saved_food#top"
    assert strips(signed.get(r.headers["location"]).text) == ["Saved food saved."]
    [food] = rows(SavedFood, uid)
    r = post_as_drawn(signed, f"/foods/{food.id}/delete")
    assert r.headers["location"] == SITE + f"/foods?deleted=saved_food:{food.id}:2"  # its revision after the delete
    page = signed.get(r.headers["location"]).text
    assert strips(page) == ["Saved food deleted."] and signed_in.saved_foods(page) == []  # the only food is gone
    r = post_as_drawn(signed, f"/foods/{food.id}/restore")
    assert r.headers["location"] == SITE + "/foods?restored=saved_food"
    page = signed.get(r.headers["location"]).text
    assert strips(page) == ["Saved food restored."] and [f["name"] for f in signed_in.saved_foods(page)] == ["Idli"]
    assert calls(uid) == [("save_food", True, None), ("delete_entry", True, None), ("restore_entry", True, None)]


def test_a_food_saved_again_as_it_is_writes_nothing_and_says_nothing(signed):
    uid = only_user().id
    services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120,
                             "grams_per_serving": 40}, "claude")
    before = calls(uid)
    for data in ({"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": "120", "grams_per_serving": "40"},
                 {"name": " Roti ", "serving_label": " 1 roti ", "kcal_per_serving": "120.0",
                  "grams_per_serving": "40.00"}):
        r = post(signed, "/foods", **data)
        assert r.headers["location"] == SITE + "/foods?saved=unchanged#top", data
        assert strips(signed.get(r.headers["location"]).text) == []
    assert calls(uid) == before and saved_foods(uid) == [("Roti", "1 roti", 120, 40, True)]


def test_a_save_save_food_finds_unchanged_is_marked_unchanged(signed, real_save_food):
    """120.001 is stored as 120: the web cannot tell before the write, so it reads save_food's own food after it."""
    uid = only_user().id
    services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    real_save_food.clear()
    r = post(signed, "/foods", name="Roti", serving_label="1 roti", kcal_per_serving="120.001")
    assert r.headers["location"] == SITE + "/foods?saved=unchanged#top"
    assert [a["food"]["kcal_per_serving"] for a in real_save_food] == [120]
    assert calls(uid)[-1] == ("save_food", True, None)


@pytest.mark.parametrize("data, stored", [
    ({"kcal_per_serving": "130"}, ("Roti", "1 roti", 130, None, True)),
    ({"grams_per_serving": "40"}, ("Roti", "1 roti", 120, 40, True)),
    ({"name": "roti"}, ("roti", "1 roti", 120, None, True)),  # the name as typed is stored
    ({"serving_label": "1 large roti"}, ("Roti", "1 large roti", 120, None, True)),
])
def test_a_food_saved_again_with_one_change_is_saved(signed, data, stored):
    uid = only_user().id
    food = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    r = post(signed, "/foods", **{"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": "120", **data})
    assert r.headers["location"] == SITE + f"/foods?saved=saved_food:{food['id']}:2#top"  # its revision after the change
    assert saved_foods(uid) == [stored]


def test_a_deleted_food_saved_again_as_it_was_comes_back_and_is_saved(signed):
    uid = only_user().id
    food = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    services.delete_entry(uid, "saved_food", food["id"])
    r = post(signed, "/foods", name="Roti", serving_label="1 roti", kcal_per_serving="120")
    assert r.headers["location"] == SITE + "/foods?saved=saved_food#top"
    assert saved_foods(uid) == [("Roti", "1 roti", 120, None, True)]


# Each refusal save_food gives the fold-out, driven through the form: (row id, what is typed over a good food, the
# codes save_food answers with, the fields refused).
GOOD_FOOD = {"name": "Idli", "serving_label": "1 idli", "kcal_per_serving": "58", "grams_per_serving": ""}
FOLD_ROWS = [
    ("name missing", {"name": ""}, ["missing_field"], ["name"]),
    ("name too long", {"name": "x" * 129}, ["invalid_field"], ["name"]),
    ("name with a control character", {"name": "Idli\x07"}, ["invalid_field"], ["name"]),
    ("serving missing", {"serving_label": "  "}, ["missing_field"], ["serving_label"]),
    ("serving too long", {"serving_label": "y" * 65}, ["invalid_field"], ["serving_label"]),
    ("serving with a control character", {"serving_label": "1\x07idli"}, ["invalid_field"], ["serving_label"]),
    ("kcal missing", {"kcal_per_serving": ""}, ["missing_field"], ["kcal_per_serving"]),
    ("kcal not a number", {"kcal_per_serving": "lots"}, ["invalid_field"], ["kcal_per_serving"]),
    ("kcal above 5000", {"kcal_per_serving": "5001"}, ["invalid_field"], ["kcal_per_serving"]),
    ("kcal below 0", {"kcal_per_serving": "-1"}, ["invalid_field"], ["kcal_per_serving"]),
    # A typed comma or unit (rev_b15 M2), each refused as not a number and read with its field's line.
    ("kcal with a comma", {"kcal_per_serving": "1,000"}, ["invalid_field"], ["kcal_per_serving"]),
    ("kcal with a decimal comma", {"kcal_per_serving": "58,5"}, ["invalid_field"], ["kcal_per_serving"]),
    ("kcal with its unit", {"kcal_per_serving": "58 kcal"}, ["invalid_field"], ["kcal_per_serving"]),
    ("grams not a number", {"grams_per_serving": "some"}, ["invalid_field"], ["grams_per_serving"]),
    ("grams below 1", {"grams_per_serving": "0.5"}, ["invalid_field"], ["grams_per_serving"]),
    ("grams above 5000", {"grams_per_serving": "5001"}, ["invalid_field"], ["grams_per_serving"]),
    ("grams with a decimal comma", {"grams_per_serving": "2,5"}, ["invalid_field"], ["grams_per_serving"]),
    ("grams with its unit", {"grams_per_serving": "40g"}, ["invalid_field"], ["grams_per_serving"]),
    ("three at once", {"name": "", "kcal_per_serving": "lots", "grams_per_serving": "0"},
     ["missing_field", "invalid_field", "invalid_field"], ["name", "kcal_per_serving", "grams_per_serving"]),
]
FOOD_LINES = {
    "name": "Give the food a name, up to 128 characters.",
    "serving_label": "Say what one serving is, such as 1 roti, up to 64 characters.",
    "kcal_per_serving": "Give the kcal in one serving as a plain number with no comma, from 0 to 5,000\u00a0kcal.",
    "grams_per_serving": ("Give the grams in one serving as a plain number, such as 40, from 1 to 5,000\u00a0g, or "
                          "leave it empty."),
}


def service_words(answer: dict) -> list[str]:
    """Every message and fix of a refusal, the combined one and each problem's."""
    found = [answer] + [e for e in answer.get("errors") or []]
    return sorted({w for e in found for w in (e.get("message"), e.get("fix")) if w})


def assert_none_of_the_services_words(page: str, answer: dict) -> None:
    for words in service_words(answer):
        assert words not in page and html.escape(words) not in page, words


def assert_typed_kept(page: str, typed: dict) -> None:
    for name, value in typed.items():
        assert control(page, name).attrs.get("value", "") == value, name


@pytest.mark.parametrize("data, codes, fields", [row[1:] for row in FOLD_ROWS], ids=[row[0] for row in FOLD_ROWS])
def test_each_fold_out_refusal_shows_the_pages_own_line_under_its_field(signed, real_save_food, data, codes, fields):
    typed = {**GOOD_FOOD, **data}
    r = post(signed, "/foods", **typed)
    assert r.status_code == 400 and rows(SavedFood, only_user().id) == []
    [answer] = real_save_food
    assert [e["error"] for e in answer["errors"]] == codes
    assert [e["message"].split()[0] for e in answer["errors"]] == fields  # what the placement reads
    assert calls(only_user().id) == [("save_food", False, answer["error"])] and answer["error"] in codes
    assert field_lines(r.text, "food") == {f: FOOD_LINES[f] for f in fields}
    assert top_lines(r.text) == [] and strips(r.text) == []
    assert_none_of_the_services_words(r.text, answer)
    assert_typed_kept(r.text, typed)
    assert "open" in save_fold(r.text).attrs and '<body class="calm"' in r.text
    assert "<title>Foods · Spotter</title>" in r.text


EDIT_ROWS = [row for row in FOLD_ROWS if not row[0].startswith(("name", "three"))] + [
    ("two at once", {"serving_label": "", "grams_per_serving": "some"}, ["missing_field", "invalid_field"],
     ["serving_label", "grams_per_serving"]),
]
ROTI = {"serving_label": "1 roti", "kcal_per_serving": "120", "grams_per_serving": ""}


@pytest.mark.parametrize("data, codes, fields", [row[1:] for row in EDIT_ROWS], ids=[row[0] for row in EDIT_ROWS])
def test_each_edit_refusal_shows_the_pages_own_line_under_its_field(signed, real_save_food, data, codes, fields):
    uid = only_user().id
    food = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    real_save_food.clear()
    typed = {**ROTI, **data}
    r = post_as_drawn(signed, f"/foods/{food['id']}/edit", **typed)
    assert r.status_code == 400 and saved_foods(uid) == [("Roti", "1 roti", 120, None, True)]
    [answer] = real_save_food
    assert [e["error"] for e in answer["errors"]] == codes
    assert [e["message"].split()[0] for e in answer["errors"]] == fields
    assert calls(uid)[-1] == ("save_food", False, answer["error"]) and answer["error"] in codes
    assert field_lines(r.text, "edit") == {f: FOOD_LINES[f] for f in fields}
    assert top_lines(r.text) == []
    assert_none_of_the_services_words(r.text, answer)
    assert_typed_kept(r.text, typed)
    assert "<title>Edit Roti · Spotter</title>" in r.text and '<body class="calm"' in r.text


def test_a_refusal_with_no_field_of_its_own_goes_at_the_top_of_each_form(signed, real_save_food, monkeypatch):
    """save_food refuses a field the forms never send. Handed one, through the page, its real refusal sits at the
    top of the form in the page's own words, beside a field's own line when there is one."""
    real_form = web.food_form
    monkeypatch.setattr(web, "food_form", lambda form: {**real_form(form), "colour": "red"})
    uid = only_user().id
    r = post(signed, "/foods", **GOOD_FOOD)
    assert r.status_code == 400 and rows(SavedFood, uid) == []
    assert real_save_food[-1]["error"] == "invalid_field" and "'colour'" in real_save_food[-1]["message"]
    assert top_lines(r.text) == [web.FOOD_ERROR_GENERAL] and field_lines(r.text, "food") == {}
    assert "open" in save_fold(r.text).attrs
    assert_none_of_the_services_words(r.text, real_save_food[-1])
    r = post(signed, "/foods", **{**GOOD_FOOD, "kcal_per_serving": "lots"})
    assert top_lines(r.text) == [web.FOOD_ERROR_GENERAL]
    assert field_lines(r.text, "food") == {"kcal_per_serving": FOOD_LINES["kcal_per_serving"]}
    food = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    r = post_as_drawn(signed, f"/foods/{food['id']}/edit", **{**ROTI, "kcal_per_serving": "130"})
    assert r.status_code == 400 and real_save_food[-1]["error"] == "invalid_field"
    assert top_lines(r.text) == [web.FOOD_ERROR_GENERAL] and field_lines(r.text, "edit") == {}
    assert_none_of_the_services_words(r.text, real_save_food[-1])
    assert saved_foods(uid) == [("Roti", "1 roti", 120, None, True)]


def test_the_edit_page_head_card_and_fields(signed):
    uid = only_user().id
    food = services.save_food(uid, {"name": "Ghee rice", "serving_label": "1 plate", "kcal_per_serving": 412.25,
                                    "grams_per_serving": 250}, "claude")
    page = signed.get(f"/foods/{food['id']}/edit").text
    assert "<title>Edit Ghee rice · Spotter</title>" in page and '<main class="page" id="main"' in page
    assert main_parts(page) == [("nav", ["day-nav", "up"]), ("header", ["head", "plain"]), ("div", ["board", "one"])]
    [head] = parse(page).find_all("header", "head")
    assert [(n.tag, n.text()) for n in head.elements()] == [("h1", "Edit Ghee rice")]
    assert '<a class="back" href="/foods">Foods</a>' in page
    [card] = [n for n in parse(page).iter() if n.is_(cls="panel")]
    [form] = card.find_all("form")
    assert (form.attrs["method"], form.attrs["action"]) == ("post", f"/foods/{food['id']}/edit")
    fields = [(f.find_all("label")[0].text(), f.find_all("input")[0].attrs) for f in form.find_all("div", "field")]
    assert [(label, attrs["name"]) for label, attrs in fields] == [
        ("One serving is", "serving_label"), ("Calories in one serving (kcal)", "kcal_per_serving"),
        ("Grams in one serving (g)", "grams_per_serving")]
    stored = services.list_saved_foods(uid)["foods"][0]
    assert [attrs.get("value") for _, attrs in fields] == [
        stored["serving_label"], formatting.field(stored["kcal_per_serving"], "kcal_per_serving"),
        formatting.field(stored["grams_per_serving"], "grams")] == ["1 plate", "412.25", "250"]
    assert 'name="name"' not in page
    [actions] = form.find_all("div", "form-actions")
    assert [(n.tag, n.classes, n.text()) for n in actions.elements()] == [("button", ["primary"], "Save"),
                                                                       ("a", ["action"], "Cancel")]
    assert actions.elements()[1].attrs["href"] == "/foods"


def test_an_edit_that_changes_one_field_saves_it_and_one_that_changes_none_writes_nothing(signed, real_save_food):
    uid = only_user().id
    food = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    real_save_food.clear()
    r = post_as_drawn(signed, f"/foods/{food['id']}/edit", **{**ROTI, "grams_per_serving": "40"})
    assert r.headers["location"] == SITE + f"/foods?saved=saved_food:{food['id']}:2"  # its revision after the change
    assert saved_foods(uid) == [("Roti", "1 roti", 120, 40, True)]
    assert strips(signed.get(r.headers["location"]).text) == ["Saved food saved."]
    before = calls(uid)
    r = post_as_drawn(signed, f"/foods/{food['id']}/edit", serving_label=" 1 roti ", kcal_per_serving="120.00",
             grams_per_serving="40")
    assert r.headers["location"] == SITE + "/foods?saved=unchanged" and calls(uid) == before
    assert strips(signed.get(r.headers["location"]).text) == []
    # 120.004 is stored as 120: written, and save_food's own food says nothing changed.
    r = post_as_drawn(signed, f"/foods/{food['id']}/edit", serving_label="1 roti", kcal_per_serving="120.004",
                      grams_per_serving="40")
    assert r.headers["location"] == SITE + "/foods?saved=unchanged" and len(calls(uid)) == len(before) + 1
    assert len(real_save_food) == 2 and saved_foods(uid) == [("Roti", "1 roti", 120, 40, True)]
    # Emptying the grams clears them.
    r = post_as_drawn(signed, f"/foods/{food['id']}/edit", serving_label="1 roti", kcal_per_serving="120",
                      grams_per_serving="")
    assert r.headers["location"] == SITE + f"/foods?saved=saved_food:{food['id']}:3"
    assert saved_foods(uid) == [("Roti", "1 roti", 120, None, True)]


def test_another_persons_food_is_a_404_on_every_address_and_nothing_of_it_shows(signed, make_user):
    mine = only_user().id
    other = make_user()
    theirs = services.save_food(other.id, {"name": "Secret stew", "serving_label": "1 bowl",
                                           "kcal_per_serving": 321}, "claude")["id"]
    services.delete_entry(other.id, "saved_food", theirs)
    gone = [signed.get(f"/foods/{theirs}/edit"), post(signed, f"/foods/{theirs}/edit", **ROTI),
            post(signed, f"/foods/{theirs}/delete"), post(signed, f"/foods/{theirs}/restore")]
    assert [r.status_code for r in gone] == [404] * 4
    assert all("Secret stew" not in r.text and "321" not in re.sub(r'name="csrf_token" value="[^"]*"', "", r.text) for r in gone)
    # Their deleted food named in the Undo mark: the strip shows, its form posts to an address that answers 404.
    page = signed.get(f"/foods?deleted=saved_food:{theirs}").text
    assert "Secret stew" not in page and post(signed, f"/foods/{theirs}/restore").status_code == 404
    assert [(f.deleted_at is None) for f in rows(SavedFood, other.id)] == [False]
    assert rows(SavedFood, mine) == []


# ---------------------------------------------------------------- Foods, the fix round (the batch after B15)

def test_each_saved_food_is_a_row_that_opens_on_its_own_lines(signed, monkeypatch):
    """A row that opens on a tap, with no script: the food's name and its kcal are what a closed row says. Inside, 1 list of
    facts, each line its term then its figure, so no figure stands without its name, at any width. Edit then Delete come
    last, each naming what it does. With grams and without."""
    for grams in (True, False):
        data = FIGURES if grams else {**FIGURES, "foods": [{**f, "grams_per_serving": None} for f in FIGURES["foods"]]}
        recorder(monkeypatch, "list_saved_foods", data)
        page = signed.get("/foods").text
        [card] = parse(page).find_all("section", "of-food")
        [listed] = card.find_all("div", "list")
        assert not card.find_all("table") and len(listed.elements()) == len(signed_in.saved_foods(page)) == 2
        for row in listed.elements():
            summary, inside = row.elements()
            assert (row.tag, row.attrs, summary.tag, inside.classes) == ("details", {}, "summary", ["inside"])  # closed
            assert [n.tag for n in summary.elements()] == ["span", "b"]
            facts, does = inside.elements()
            assert facts.is_("dl", "facts") and does.is_("span", "entry-actions")
            has_grams = grams and "Ghee rice" in summary.text()
            assert [n.text() for n in facts.find_all("dt")] == ["One serving is"] + ["Grams"] * has_grams + ["Times logged"]
            assert [n.tag for n in facts.elements()] == ["dt", "dd"] * len(facts.find_all("dt"))
            edit, delete = does.elements()
            assert (edit.tag, edit.classes, edit.text()) == ("a", ["action"], "Edit")
            assert (delete.tag, delete.classes) == ("form", ["inline"])
            assert [(n.tag, n.classes, n.text()) for n in delete.find_all("button")] == [("button", ["link"], "Delete")]


def test_neither_foods_form_carries_required_and_each_maxlength_is_the_services_limit(signed):
    """rev_b15 section 5: a browser's own bubble never stops an empty field, so the page's own line is read, as on
    Goals and Settings. maxlength stays, each the service's own limit."""
    uid = only_user().id
    food = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    for address in ("/foods", f"/foods/{food['id']}/edit"):
        page = signed.get(address).text
        controls = [n for n in parse(page).iter() if n.tag in ("input", "select", "textarea")]
        assert controls and not [n for n in controls if "required" in n.attrs], address
        assert " required" not in page and "autofocus" not in page, address
    fold = save_fold(signed.get("/foods").text)
    assert {i.attrs["name"]: i.attrs.get("maxlength") for i in fold.find_all("input") if i.attrs.get("type") is None} \
        == {"name": str(web.rules.TEXT_LIMITS["name"]), "serving_label": str(web.rules.TEXT_LIMITS["serving_label"]),
            "kcal_per_serving": None, "grams_per_serving": None}
    edit = signed.get(f"/foods/{food['id']}/edit").text
    assert control(edit, "serving_label").attrs.get("maxlength") == str(web.rules.TEXT_LIMITS["serving_label"])


def test_a_post_of_the_save_a_food_form_lands_at_the_top_and_its_refusal_at_the_form(signed, real_save_food):
    """rev_b15 section 5 and the fourth look: the form posts to /foods#save-food, so a refusal comes back at the form,
    open, with its lines in view. Every redirect that answers that post ends in #top, so the strip is in view. The
    edit page's form and redirect, Delete and Undo carry no fragment. Nothing carries autofocus."""
    uid = only_user().id
    assert web.POST_LANDS == web.GOAL_POST_LANDS == "#top"
    r = post(signed, "/foods", **{**GOOD_FOOD, "kcal_per_serving": "lots"})
    assert r.status_code == 400 and '<form method="post" action="/foods#save-food">' in r.text
    assert 'id="save-food"' in r.text and "open" in save_fold(r.text).attrs and "autofocus" not in r.text
    r = post(signed, "/foods", **GOOD_FOOD)
    assert r.headers["location"] == SITE + "/foods?saved=saved_food#top"
    page = signed.get(r.headers["location"]).text
    assert strips(page) == ["Saved food saved."] and [n.tag for n in parse(page).iter() if n.attrs.get("id") == "top"] \
        == ["body"]
    assert post(signed, "/foods", **GOOD_FOOD).headers["location"] == SITE + "/foods?saved=unchanged#top"
    [food] = rows(SavedFood, uid)
    edit = signed.get(f"/foods/{food.id}/edit").text
    assert re.findall(r'<form class="stack" method="post" action="([^"]+)">', edit) == [f"/foods/{food.id}/edit"]
    r = post_as_drawn(signed, f"/foods/{food.id}/edit", serving_label="2 idli", kcal_per_serving="116")
    assert r.headers["location"] == SITE + f"/foods?saved=saved_food:{food.id}:2"  # each change is the next revision
    r = post_as_drawn(signed, f"/foods/{food.id}/delete")
    assert r.headers["location"] == SITE + f"/foods?deleted=saved_food:{food.id}:3"
    r = post_as_drawn(signed, f"/foods/{food.id}/restore")
    assert r.headers["location"] == SITE + "/foods?restored=saved_food"


def test_a_save_a_food_post_with_no_person_behind_it_goes_to_sign_in_at_the_top(signed, monkeypatch):
    """The form's other redirect: a post whose person is gone (the token still good) goes to sign in, and it too ends
    in #top, as Goals' does. A GET's, and the edit page's, are as they were."""
    async def nobody(request):
        return None

    monkeypatch.setattr(web, "current_user", nobody)
    r = post(signed, "/foods", **GOOD_FOOD)
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in#top"
    assert signed.get("/foods").headers["location"] == SITE + "/sign-in"
    assert post(signed, "/foods/1/edit", **ROTI).headers["location"] == SITE + "/sign-in"


# Each field of the two forms at empty, spaces, not a number, a comma, each end of the service's own range and one
# past it (rev_b15 T1). The ends are save_food's (rules.TEXT_LIMITS, rules.NUMBERS, two decimals kept).
_KCAL, _GRAMS = web.rules.NUMBERS["kcal_per_serving"][:2], web.rules.NUMBERS["grams_per_serving"][:2]
FOOD_SWEEP = {
    "name": ["", "   ", "x" * web.rules.TEXT_LIMITS["name"], "x" * (web.rules.TEXT_LIMITS["name"] + 1)],
    "serving_label": ["", "   ", "s" * web.rules.TEXT_LIMITS["serving_label"],
                      "s" * (web.rules.TEXT_LIMITS["serving_label"] + 1)],
    "kcal_per_serving": ["", "   ", "lots", "1,000", "58,5", str(_KCAL[0]), str(_KCAL[0] - 0.01), str(_KCAL[1]),
                         str(_KCAL[1] + 0.01)],
    "grams_per_serving": ["", "   ", "some", "2,5", "40g", str(_GRAMS[0]), str(_GRAMS[0] - 0.01), str(_GRAMS[1]),
                          str(_GRAMS[1] + 0.01)],
}


def test_every_refusal_of_either_form_lands_under_a_field_it_draws(signed, real_save_food):
    """rev_b15 T1: placement reads save_food's message, so a refusal save_food gains with no field the form draws
    would fall to the general line unseen. Each field through the real fold-out and the real edit form, at each value
    of FOOD_SWEEP: every refusal's every problem lands under that field, in its line, and none at the top."""
    uid = only_user().id
    food = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    seen = {"refused": 0, "saved": 0}
    for address, drawn, prefix, good in (("/foods", web.FOOD_FIELDS, "food", GOOD_FOOD),
                                         (f"/foods/{food['id']}/edit", web.FOOD_EDIT_FIELDS, "edit", ROTI)):
        for field in drawn:
            for value in FOOD_SWEEP[field]:
                real_save_food.clear()
                r = post_as_drawn(signed, address, **{**good, field: value})
                if r.status_code == 303:
                    seen["saved"] += 1
                    assert all("error" not in a for a in real_save_food), (address, field, value)
                    continue
                assert r.status_code == 400, (address, field, value)
                seen["refused"] += 1
                [answer] = real_save_food
                assert web.food_errors(answer, drawn) == ({field: web.FIELD_HELP[("saved_food", field)]}, []), \
                    (address, field, value, answer)
                assert field_lines(r.text, prefix) == {field: web.FIELD_HELP[("saved_food", field)]}, (field, value)
                assert top_lines(r.text) == [], (address, field, value)
    assert seen["refused"] >= 30 and seen["saved"] >= 15, seen


def test_a_refusal_with_no_problems_list_says_the_general_line(signed):
    """rev_b15 T2: a refusal that is not a combined one carries no errors list. Each is real: save_food for an
    account that is not there (no_account), with data that is not an object, and by a caller it does not know."""
    answers = [services.save_food(10**9, dict(GOOD_FOOD), "web"), services.save_food(10**9, "Idli", "web"),
               services.save_food(10**9, dict(GOOD_FOOD), "api")]
    assert [a["error"] for a in answers] == ["no_account", "invalid_field", "invalid_by"]
    for answer in answers:
        assert "errors" not in answer
        assert web.food_errors(answer, web.FOOD_FIELDS) == ({}, [web.FOOD_ERROR_GENERAL])
        assert web.food_errors(answer, web.FOOD_EDIT_FIELDS) == ({}, [web.FOOD_ERROR_GENERAL])


def test_a_refusal_with_no_field_opens_the_fold_out_though_foods_are_saved(signed, real_save_food, monkeypatch):
    """rev_b15 T3: with a saved food the fold-out is closed by default, so only the refusal opens it."""
    uid = only_user().id
    services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    assert "open" not in save_fold(signed.get("/foods").text).attrs
    real_form = web.food_form
    monkeypatch.setattr(web, "food_form", lambda form: {**real_form(form), "colour": "red"})
    r = post(signed, "/foods", **GOOD_FOOD)
    assert r.status_code == 400 and real_save_food[-1]["error"] == "invalid_field" and field_lines(r.text, "food") == {}
    assert top_lines(r.text) == [web.FOOD_ERROR_GENERAL] and "open" in save_fold(r.text).attrs


def test_a_refusal_posted_to_a_marked_address_shows_no_strip(signed, real_save_food):
    """rev_b15 T4: the strip shows only on a page after a write, never over a refusal."""
    uid = only_user().id
    food = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    for address in ("/foods?saved=saved_food", "/foods?restored=saved_food", f"/foods?deleted=saved_food:{food['id']}"):
        r = post(signed, address, **{**GOOD_FOOD, "kcal_per_serving": "lots"})
        assert r.status_code == 400 and "error" in real_save_food[-1] and strips(r.text) == [], address


@pytest.mark.parametrize("data, stored", [
    ({"kcal_per_serving": "0"}, ("Idli", "1 idli", 0, None)),
    ({"kcal_per_serving": "5000"}, ("Idli", "1 idli", 5000, None)),
    ({"kcal_per_serving": "1000."}, ("Idli", "1 idli", 1000, None)),  # inputs.md D4: was 1e3, no longer a number
    ({"grams_per_serving": "1"}, ("Idli", "1 idli", 58, 1)),
    ({"grams_per_serving": "5000"}, ("Idli", "1 idli", 58, 5000)),
    ({"name": "n" * 128}, ("n" * 128, "1 idli", 58, None)),
    ({"serving_label": "s" * 64}, ("Idli", "s" * 64, 58, None)),
], ids=["kcal 0", "kcal 5000", "kcal 1000.", "grams 1", "grams 5000", "name 128", "serving 64"])
def test_each_accepted_end_is_saved_through_the_fold_out(signed, data, stored):
    """rev_b15 T6: the ends save_food accepts, posted through the form, are saved and marked so."""
    uid = only_user().id
    assert post(signed, "/foods", **{**GOOD_FOOD, **data}).headers["location"] == SITE + "/foods?saved=saved_food#top"
    assert saved_foods(uid) == [(*stored, True)]
    assert calls(uid)[-1] == ("save_food", True, None)


def test_markup_typed_into_a_food_comes_back_as_typed_escaped_once(signed):
    """rev_b15 T7: a name and a serving with markup, in the table, the edit page's h1, title and field, and what was
    typed after a refusal: each escaped once, never drawn as a tag."""
    uid = only_user().id
    name, serving = '<b>Dal</b> & "x"', "<i>1 bowl</i> &amp;"
    food = services.save_food(uid, {"name": name, "serving_label": serving, "kcal_per_serving": 100}, "claude")["id"]
    page, edit = signed.get("/foods").text, signed.get(f"/foods/{food}/edit").text
    refused = post_as_drawn(signed, f"/foods/{food}/edit", serving_label="<s>2</s> &", kcal_per_serving="lots")
    assert refused.status_code == 400
    [shown] = signed_in.saved_foods(page)
    assert (shown["name"], shown["lines"][0], shown["tags"]) == (name, ("One serving is", serving), [])
    once = str(escape(name))  # as the page's autoescape writes it
    assert f"<summary><span>{once}</span>" in page
    assert f"<h1>Edit {once}</h1>" in edit and f"<title>Edit {once} · Spotter</title>" in edit
    assert control(edit, "serving_label").attrs["value"] == serving
    assert control(refused.text, "serving_label").attrs["value"] == "<s>2</s> &"
    for markup in (page, edit, refused.text):
        assert not any(tag in markup for tag in ("<b>Dal", "<i>1 bowl", "<s>2")), markup[:200]
        assert "&amp;lt;" not in markup and "&amp;quot;" not in markup and "&amp;amp;amp;" not in markup


# ---------------------------------------------------------------- Export my data

EXPORT = {"files": {"account.csv": "account_id,email\n1,a@example.com\n", "lift_sessions.csv": "id,date\n",
                    "README.txt": "What each file holds.\n"},
          "rows": {"account.csv": 1, "lift_sessions.csv": 0}, "summary": ""}


def test_export_answers_a_zip_of_every_file(signed, monkeypatch):
    sent = recorder(monkeypatch, "export_data", EXPORT)
    r = post(signed, "/settings/export")
    assert r.status_code == 200 and sent == [(only_user().id,)]
    assert r.headers["content-type"] == "application/zip"
    today = today_of(only_user()).isoformat()
    assert r.headers["content-disposition"] == f'attachment; filename="spotter-export-{today}.zip"'
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    with zipfile.ZipFile(io.BytesIO(r.content)) as archive:
        assert archive.namelist() == list(EXPORT["files"])
        for name, text in EXPORT["files"].items():
            assert archive.read(name).decode("utf-8") == text
    assert calls(only_user().id) == []  # a read: no write row, nothing counted against the limit


def test_export_keeps_only_each_files_own_name():
    data = web.export_zip({"../../evil.csv": "x", "a\\b.csv": "y", "": "z"})
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.namelist() == ["evil.csv", "b.csv", "file.txt"]


def test_a_failed_export_says_so(signed, monkeypatch):
    recorder(monkeypatch, "export_data", {"error": "no_account", "message": "x", "fix": "y"})
    r = post(signed, "/settings/export")
    assert r.status_code == 500 and "could not put your data together" in r.text


def test_export_is_a_post_with_the_token_only(signed, monkeypatch):
    sent = recorder(monkeypatch, "export_data", EXPORT)
    assert signed.get("/settings/export").status_code in (404, 405)  # no GET: a link can never start a download
    for data in ({}, {"csrf_token": "wrong"}):
        assert signed.post("/settings/export", data=data).status_code == 403
    assert sent == []
    row = signed_in.row(signed_in.panel(signed.get("/settings").text, "Import and export"), "Export my data")
    assert [signed_in.sends(form) for form in row.find_all("form")] == [
        {"button": "Export", "to": "post /settings/export", "csrf_token": session_of(signed)["csrf"]}]


def test_the_real_export_has_every_file(signed):
    stock(only_user())
    r = post(signed, "/settings/export")
    with zipfile.ZipFile(io.BytesIO(r.content)) as archive:
        names = set(archive.namelist())
    assert {"account.csv", "lift_sessions.csv", "lift_sets.csv", "bodyweight.csv", "measurements.csv", "goals.csv",
            "saved_foods.csv", "food_entries.csv", "cardio_entries.csv", "README.txt"} <= names


# ---------------------------------------------------------------- Delete my account: the confirm page

def test_the_confirm_page_says_what_goes_by_count(signed, make_user):
    uid = only_user().id
    stocked = stock(only_user())
    stock_food(only_user(), weigh_in=False)
    services.delete_entry(uid, "bodyweight", stocked["old_weigh_in"])  # a deleted row goes too
    later = (today_of(only_user()) + timedelta(days=365)).isoformat()  # inputs.md D15: 5 years at most. Was 2099
    services.set_goal(uid, {"kind": "bodyweight", "target_value": 70, "target_date": later}, "claude")
    other = make_user()
    services.log_bodyweight(other.id, {"kg": "90"}, "claude")
    page = signed.get("/settings/delete").text
    counts = dict(re.findall(r'<li class="entry-line"><span>([^<]+)</span><strong>(\d+)</strong></li>', page))
    assert counts == {"Lift sessions": "2", "Weigh-ins": "2", "Measurements": "3", "Food entries": "3",
                      "Cardio sessions": "1", "Saved foods": "1", "Routines": "0", "Programs": "0",
                      "Goals": "1",  # routines.md R14; routines-and-programs.md R12
                      "Weigh-in revisions": "1"}  # the deleted weigh-in as it was before (rebirth.md, a switched entry)
    assert "so does your sign-in" in page and "This cannot be undone." in page
    form = re.search(r'<form method="post" action="/settings/delete">(.*?)</form>', page, re.S).group(1)
    assert f'value="{session_of(signed)["csrf"]}"' in form and "Delete my account" in form
    assert 'href="/settings/delete"' in signed.get("/settings").text


# ---------------------------------------------------------------- Delete my account: the delete

@pytest.fixture
def provider_delete(monkeypatch):
    """The seam's delete_identity, recorded. `fail` makes it raise that exception."""
    state = {"subjects": [], "fail": None, "events": None}

    async def fake(subject):
        state["subjects"].append(subject)
        if state["events"] is not None:
            state["events"].append("provider")
        if state["fail"] is not None:
            raise state["fail"]

    monkeypatch.setattr(web_auth, "delete_identity", fake)
    return state


def contract_delete(events: list | None = None):
    """Stands in for delete_account as the contract has it: call-log rows kept with no user, then the user
    row and everything it owns (the schema's cascade)."""
    def run(user_id):
        if events is not None:
            events.append("local")
        with db.session_scope() as s:
            for row in s.scalars(select(CallLog).where(CallLog.user_id == user_id)):
                row.user_id = None
            s.delete(s.get(User, user_id))
        return {"deleted": True, "rows": {}}

    return run


def test_delete_removes_the_sign_in_first_then_the_rows_then_the_session(signed, provider_delete, monkeypatch):
    events = provider_delete["events"] = []
    monkeypatch.setattr(services, "delete_account", contract_delete(events), raising=False)
    stock(only_user())
    r = post(signed, "/settings/delete")
    assert r.status_code == 200 and '<h1 class="title">Your account is deleted</h1>' in r.text
    assert "Signing in again starts a new, empty account." in r.text
    assert events == ["provider", "local"] and provider_delete["subjects"] == ["user_01WEB"]
    assert user_count() == 0
    assert session_of(signed) == {}  # the session cookie is cleared
    assert "Sign out" not in r.text and 'href="/settings"' not in r.text and 'name="csrf_token"' not in r.text
    assert 'href="/sign-in"' in r.text and "provider.example/logout" not in r.text
    assert signed.get("/settings").headers["location"] == SITE + "/sign-in"
    with db.session_scope() as s:
        logged = [(c.function, c.ok, c.user_id) for c in s.scalars(select(CallLog))]
    assert ("delete_account", True, None) in logged  # the row stays for the counts, with no user


def test_signing_in_again_after_a_delete_starts_a_new_account(signed, provider_delete, monkeypatch):
    monkeypatch.setattr(services, "delete_account", contract_delete(), raising=False)
    services.log_bodyweight(only_user().id, {"kg": "80"}, "claude")
    post(signed, "/settings/delete")
    sign_in(signed)
    assert user_count() == 1  # SQLite may hand the new row the old id; what matters is that it is empty
    with db.session_scope() as s:
        assert s.scalars(select(Bodyweight)).all() == []
    page = signed.get(f"/day/{today_of(only_user()).isoformat()}").text
    assert FIRST_STEP in plain(page) and "kg</p>" not in page


# Delete my account when a fault stops it (consent-and-policy.md, appendix D), and every page of a marked account.
NOT_FINISHED_YET = ("Not finished yet. Your account is closed to every use now, and Spotter finishes deleting it at its "
                    "next try.")


@pytest.mark.parametrize("failure", [web_auth.DeleteFailed("ServerError"), RuntimeError("anything")],
                         ids=["delete failed", "any exception"])
def test_a_provider_failure_marks_the_account_and_says_not_finished_yet(signed, provider_delete, monkeypatch,
                                                                        failure):
    provider_delete["fail"] = failure
    sent = recorder(monkeypatch, "delete_account", {"deleted": True, "rows": {}})
    r = post(signed, "/settings/delete")
    assert r.status_code == 502 and NOT_FINISHED_YET in r.text
    assert sent == [] and user_count() == 1 and calls(only_user().id) == []
    assert only_user().delete_started_at is not None  # the mark, set before the provider was asked
    refused = signed.get("/settings")
    assert refused.status_code == 403 and NOT_FINISHED_YET in refused.text


@pytest.mark.parametrize("local", ["refused", "raises"])
def test_a_local_failure_marks_the_account_and_says_not_finished_yet(web_client, provider_delete, monkeypatch,
                                                                     local):
    client = web_client(raise_server_exceptions=False)
    sign_in(client)
    if local == "raises":
        def boom(user_id):
            raise RuntimeError("bug")
        monkeypatch.setattr(services, "delete_account", boom, raising=False)
    else:
        recorder(monkeypatch, "delete_account", {"error": "invalid_field", "message": "x", "fix": "y"})
    r = post(client, "/settings/delete")
    assert NOT_FINISHED_YET in r.text
    assert r.status_code == 500
    assert only_user().delete_started_at is not None
    assert provider_delete["subjects"] == ["user_01WEB"] and user_count() == 1
    assert calls(only_user().id)[-1][0] == "delete_account" and calls(only_user().id)[-1][1] is False
    refused = client.get("/settings")
    assert refused.status_code == 403 and NOT_FINISHED_YET in refused.text


def test_a_marked_account_is_finished_at_the_next_try(signed, provider_delete, monkeypatch):
    recorder(monkeypatch, "delete_account", {"error": "invalid_field", "message": "x", "fix": "y"})
    assert post(signed, "/settings/delete").status_code == 500
    assert only_user().delete_started_at is not None
    events = []
    monkeypatch.setattr(services, "delete_account", contract_delete(events), raising=False)
    r = post(signed, "/settings/delete")  # refused at the mark: neither the provider nor the delete is called
    assert r.status_code == 403 and NOT_FINISHED_YET in r.text
    assert provider_delete["subjects"] == ["user_01WEB"] and events == []
    account.finish_deletes()
    assert user_count() == 0
    assert provider_delete["subjects"] == ["user_01WEB", "user_01WEB"]


def test_the_real_delete(signed, provider_delete, make_user):
    stock(only_user())
    other = make_user()
    services.log_bodyweight(other.id, {"kg": "90"}, "claude")
    assert post(signed, "/settings/delete").status_code == 200
    with db.session_scope() as s:
        assert s.get(User, other.id) is not None and s.scalars(select(User)).all() != []
        assert [b.kg for b in s.scalars(select(Bodyweight))] == [90]
        assert ("delete_account", None) in [(c.function, c.user_id) for c in s.scalars(select(CallLog))]


def test_delete_needs_the_csrf_token_and_a_post(signed, provider_delete, monkeypatch):
    sent = recorder(monkeypatch, "delete_account", {"deleted": True, "rows": {}})
    for data in ({}, {"csrf_token": "wrong"}):
        assert signed.post("/settings/delete", data=data).status_code == 403
    assert provider_delete["subjects"] == [] and sent == [] and user_count() == 1


# ---------------------------------------------------------------- Settings, rebuilt (pass B16)

SETTINGS_PANELS = [("Your assistant", "assistant-title", ["panel"]),  # what it may do, how it answers, its questions
                   ("Your record", "record-title", ["panel"]), ("Your look", "look-title", ["panel", "whole"]),  # own-look.md
                   ("Import and export", "data-title", ["panel", "whole"]),
                   ("Units and time", "units-title", ["panel", "third"]),
                   ("What you agreed to", "choices-title", ["panel", "third"]),
                   ("Your account", "account-title", ["panel", "third"])]
AMOUNTS = ("Targets", "Daily targets")  # their panel and row on Goals with none set
SETTINGS_LINES = {"zone": "Time zone saved.", "targets": "Targets saved.",
                  "assistant": "Your assistant's access saved.", "units": "Units saved."}
SETTINGS_MARKS = {"zone": "time_zone", "targets": "targets", "assistant": "claude_can", "units": "units"}


def setting(page: str, panel: str, row: str) -> Node:
    """One row of Settings that opens, or of the amounts on Goals."""
    return signed_in.row(signed_in.panel(page, panel), row)


def refusal_of(row: Node) -> list[tuple]:
    """The line of a refused form, in its div.error at the top of the form: (its id, its words)."""
    [form] = row.find_all("form")
    [box] = row.find_all("div", "error")
    assert "open" in row.attrs and box in form.elements() and not box.find_all("input")
    assert [n.attrs.get("type") for n in form.elements()[:form.elements().index(box)]] == ["hidden"] * form.elements().index(box)
    return [(p.attrs.get("id"), html.unescape(p.text())) for p in box.elements()]


def shown(node: Node) -> str:
    """A node's words, as a person reads them."""
    return re.sub(r"\s+", " ", node.text()).strip()


def test_settings_in_the_contracts_order(signed):
    """The head, who is signed in, then the board: the seven panels in the contract's order, each a section named by its own one
    h2, and the rows of each. No code word, no function's name, no required and no autofocus anywhere on the page."""
    page = signed.get("/settings").text
    head, who, board = signed_in.main(page).elements()
    assert head.is_("header", "head") and [h.text() for h in head.find_all("h1")] == ["Settings"]
    assert who.is_("div", "who") and board.is_("div", "board")
    assert [(p.tag, h.text(), p.attrs.get("aria-labelledby"), p.classes) for p in board.elements() for h in p.find_all("h2")] \
        == [("section", *panel) for panel in SETTINGS_PANELS]
    assert all(h.attrs["id"] == p.attrs["aria-labelledby"] for p in board.elements() for h in p.find_all("h2"))
    assert {name: list(signed_in.rows(signed_in.panel(page, name))) for name in signed_in.panels(page)} == {
        "Your assistant": ["Allowed to", "Confirm a delete", *(web.answer_row(q)[0] for q in web.QUESTIONS), "Ask me questions"],
        "Your record": ["Daily targets", "Private notes", "Saved foods", "Saved routines", "Your exercises",
                        "Log a climb"],
        "Your look": ["Colour", "On a meal", *(name for _, name, _ in web.LOOK_ROWS)],
        "Import and export": ["Import a file", "Export my data"],
        "Units and time": [*(label for _, label, _ in web.UNIT_CHOICES), "Time zone"],
        "What you agreed to": ["Terms", "Your health data", "Sending to your assistant"],
        "Your account": ["Account ids", "Sign out", "Delete my account"]}
    ids = {n.attrs.get("id") for n in signed_in.main(page).iter()}
    assert {"account", "zone", "units", "assistant", "answers", "questions", "choices"} <= ids  # where an address leads
    words = plain(page)
    for code in ("whoami", "claude_can", "update_settings", "set_claude_can", "log_delete", "Claude"):
        assert code not in words, code
    assert " required" not in page and "autofocus" not in page


def test_settings_on_a_laptop_takes_its_columns_from_the_board(signed):
    page = signed.get("/settings").text
    [board] = signed_in.main(page).find_all("div", "board")
    assert [p.classes for p in board.elements()] == [classes for *_, classes in SETTINGS_PANELS]


@pytest.mark.usefixtures("no_zone")
@pytest.mark.parametrize("name, email", [("<b>Asha</b> & co", "a<i>@example.com"), (None, None)],
                         ids=["markup-like", "none given"])
def test_the_account_facts_are_the_user_row_value_by_value(signed, name, email):
    """Name and Email at the top, Time zone in its row, Sign-in id and Account id in theirs, each the user row's own value,
    escaped. The line under the ids says how the assistant shows the same two, and names no function."""
    with db.session_scope() as s:
        user = s.get(User, only_user().id)
        user.name, user.email = name, email
    page = signed.get("/settings").text
    user = only_user()
    [who] = signed_in.main(page).find_all("div", "who")
    assert [p.text() for p in who.elements()] == [name or "No name given", email or "No email given"]
    ids = setting(page, "Your account", "Account ids")
    assert signed_in.facts(ids) == {"Sign-in id": user.subject, "Account id": str(user.id)}
    assert f"<code>{user.id}</code>" in page and f"<code>{user.subject}</code>" in page
    if name:
        assert "<b>Asha</b>" not in page and html.escape(name, quote=True) in page and "a<i>" not in page
    assert [shown(p) for p in ids.find_all("p")] == ['Ask your assistant "who am I" to see the same 2 ids.']
    zone = setting(page, "Units and time", "Time zone")
    assert signed_in.rows(signed_in.panel(page, "Units and time"))["Time zone"] == "Not chosen yet"
    assert [label.text() for label in zone.find_all("label")] == ["Until you choose, days are counted in UTC"]
    services.update_settings(user.id, {"time_zone": "Asia/Kolkata"}, "web")
    page = signed.get("/settings").text
    assert signed_in.rows(signed_in.panel(page, "Units and time"))["Time zone"] == "Kolkata"
    [chosen] = [o for o in setting(page, "Units and time", "Time zone").find_all("option") if "selected" in o.attrs]
    assert chosen.attrs["value"] == "Asia/Kolkata"


@pytest.mark.parametrize("card", sorted(SETTINGS_LINES))
def test_each_saved_line_stands_right_over_what_it_is_about_and_only_there(signed, card):
    """One saved line at most on the page, right over the rows its address leads to. The daily and weekly amounts are on
    Goals, whose post lands at the top: theirs is under the page's name."""
    page = signed.get(f"{'/goals' if card == 'targets' else '/settings'}?saved={SETTINGS_MARKS[card]}").text
    [ok] = parse(page).find_all("p", "ok")
    assert html.unescape(ok.text()) == SETTINGS_LINES[card] and page.count('class="ok') == 1
    beside = ok.parent.elements()
    at = beside.index(ok)
    if card == "targets":
        assert beside[at - 1].is_("header", "head")
    else:
        assert beside[at + 1].attrs.get("id") == card


@pytest.mark.parametrize("query", ["saved=unchanged", "saved=1", "saved=", "saved=Targets", "deleted=targets",
                                   "saved=saved_food"])
def test_a_mark_settings_has_no_words_for_shows_no_saved_line(signed, query):
    page = signed.get(f"/settings?{query}").text
    assert 'class="ok' not in page and "saved." not in plain(page)


def location_of(r) -> str:
    assert r.status_code == 303, (r.status_code, r.text[:300])
    return r.headers["location"]


def test_each_post_that_changes_nothing_lands_on_its_card_marked_unchanged_with_no_line(signed):
    """The zone set to the zone it is (in another spelling too), the targets posted as they are (as typed, and in
    another spelling of the same number), and the switch set to its own value: each lands on saved=unchanged at its
    card, writes nothing, and the page there says nothing was saved."""
    uid = only_user().id
    assert "error" not in services.update_settings(uid, {"time_zone": "Asia/Kolkata", "calorie_target_kcal": 2000,
                                                         "add_back_exercise_kcal": True}, "web")
    before = (only_user().updated_at, len(calls(uid)))
    landed = [location_of(post(signed, "/settings", time_zone="Asia/Kolkata", card="zone")),
              location_of(post(signed, "/settings", time_zone="Asia/Calcutta", card="zone")),
              location_of(post(signed, "/settings/targets", calorie_target_kcal="2000", add_back_exercise_kcal="on")),
              location_of(post(signed, "/settings/targets", calorie_target_kcal=" 2000.0 ",
                               add_back_exercise_kcal="on")),
              location_of(post(signed, "/settings/claude-can", claude_can="log_delete"))]  # switch 2: the default
    assert landed == [SITE + "/settings?saved=unchanged#zone"] * 2 + [SITE + "/goals?saved=unchanged#top"] * 2 \
        + [SITE + "/settings?saved=unchanged#assistant"]
    assert only_user().updated_at == before[0]
    assert [c[:2] for c in calls(uid)[before[1]:]] == [("update_settings", True)] * 2 + [("set_claude_can", True)]
    assert 'class="ok' not in signed.get("/settings?saved=unchanged").text


def test_targets_update_settings_finds_unchanged_are_marked_unchanged(signed, monkeypatch):
    """When the web's own compare lets a value through that update_settings finds already stored (changed: []), the
    post is still marked unchanged, never saved: the service's own answer decides."""
    uid = only_user().id
    assert "error" not in services.update_settings(uid, {"calorie_target_kcal": 2000}, "web")
    monkeypatch.setattr(web, "targets_from_form", lambda form, user: {"calorie_target_kcal": "2000"})
    assert location_of(post(signed, "/settings/targets", calorie_target_kcal="2000")) == \
        SITE + "/goals?saved=unchanged#top"
    assert calls(uid)[-1] == ("update_settings", True, None)


@pytest.mark.usefixtures("no_zone")
def test_each_form_posts_to_its_cards_anchor_and_each_redirect_names_it(signed):
    """The three forms' actions end in their card's id, which is on the page. Export and Sign out carry none, and neither does the automatic zone form. Each redirect that answers one of the three names the same
    card: the Time zone card's form carries its own field for it. The automatic save lands as it always did."""
    page = signed.get("/settings").text
    dom = parse(page)
    actions = [f.attrs.get("action") for f in dom.find_all("form")]
    assert actions == ["/sign-out", "/settings/claude-can#assistant",
                       "/settings/delete-confirm#assistant",  # 2026-12-15, delete by link: a second form in the card
                       *["/settings#answers"] * 3,  # first-time-set-up.md, piece 5: a form for each question
                       "/settings#questions",  # figures-phase-1.md, 1n
                       *["/settings#look"] * 6,  # own-look.md: a form for each choice
                       "/settings/export", *["/settings#units"] * 2, "/settings#zone",  # a form for each unit
                       "/settings/stop-assistant#choices",  # consent-and-policy.md
                       "/sign-out", "/settings"]
    ids = {n.attrs.get("id") for n in dom.iter()}
    assert {"zone", "units", "assistant", "choices"} <= ids
    goals = parse(signed.get("/goals").text)  # signed-in-look.md: the daily and weekly amounts are on Goals
    assert "/settings/targets#targets" in [f.attrs.get("action") for f in goals.find_all("form")]
    assert "targets" in {n.attrs.get("id") for n in goals.iter()}
    assert re.search(r'<form id="auto-time-zone" method="post" action="/settings" hidden>', page)
    assert "autofocus" not in page
    [card] = [f for f in dom.find_all("form") if f.attrs.get("action") == "/settings#zone"]
    assert [(i.attrs.get("type"), i.attrs.get("name"), i.attrs.get("value")) for i in card.find_all("input")][1:-1] == [
        ("hidden", web.ZONE_CARD_FIELD, "zone")]
    assert card.find_all("input")[-1].attrs.get("name") == "key"  # the form's key, its last field
    assert location_of(post(signed, "/settings", time_zone="Europe/London", card="zone")) == \
        SITE + "/settings?saved=time_zone#zone"
    assert location_of(post(signed, "/settings/targets", target_sessions_per_week="3")) == \
        SITE + "/goals?saved=targets#top"
    assert location_of(post(signed, "/settings/claude-can", claude_can="log")) == \
        SITE + "/settings?saved=claude_can#assistant"  # switch decision 1: was read
    assert location_of(post(signed, "/settings/stop-assistant")) == \
        SITE + "/settings?saved=stop_assistant#choices"  # consent-and-policy.md: box 3 taken back
    # The automatic save, as before: next=/settings and a next that is not local land on Settings with no anchor.
    assert location_of(post(signed, "/settings", time_zone="Asia/Kolkata", next="/settings")) == \
        SITE + "/settings?saved=time_zone"
    assert location_of(post(signed, "/settings", time_zone="Asia/Kolkata", next="//evil")) == \
        SITE + "/settings?saved=unchanged"


# The refusals each card can meet, every one a real refusal from the service: (id, card, the post, the code
# update_settings or set_claude_can gives, {field: the page's line} or the card's line).
ZONE_LINE = "That time zone was not recognised, so nothing was changed. Choose your time zone from the list."
ZONE_EMPTY = "Choose your time zone from the list."  # nothing chosen: the list's own first option
ZONE_ROWS = [("not a zone", {"time_zone": "Mars/Olympus"}, "unknown_time_zone"),
             ("an abbreviation", {"time_zone": "EST"}, "unknown_time_zone"),
             ("a bare city", {"time_zone": "Kolkata"}, "unknown_time_zone"),
             ("empty", {"time_zone": ""}, "unknown_time_zone"),
             ("too long", {"time_zone": "x" * 100}, "invalid_field"),
             ("a control character", {"time_zone": "Asia/Kolkata\u0007"}, "invalid_field"),
             ("markup", {"time_zone": "<b>Mars</b>"}, "unknown_time_zone")]
CALORIE = "Give the calories as a whole number with no comma, from 800 to 10,000\u00a0kcal, or leave it empty."
SESSIONS = "Give lift sessions a week as a whole number from 0 to 14, or leave it empty."
CARDIO = "Give cardio minutes a week as a plain whole number, such as 150, from 0 to 3,000, or leave it empty."
TARGET_ROWS = [
    ("calories below 800", {"calorie_target_kcal": "799"}, {"calorie_target_kcal": CALORIE}),
    ("calories above 10000", {"calorie_target_kcal": "10001"}, {"calorie_target_kcal": CALORIE}),
    ("calories not a number", {"calorie_target_kcal": "lots"}, {"calorie_target_kcal": CALORIE}),
    ("calories not whole", {"calorie_target_kcal": "2000.5"}, {"calorie_target_kcal": CALORIE}),
    ("calories with a comma", {"calorie_target_kcal": "2,000"}, {"calorie_target_kcal": CALORIE}),
    ("sessions below 0", {"target_sessions_per_week": "-1"}, {"target_sessions_per_week": SESSIONS}),
    ("sessions above 14", {"target_sessions_per_week": "15"}, {"target_sessions_per_week": SESSIONS}),
    ("sessions not a number", {"target_sessions_per_week": "four"}, {"target_sessions_per_week": SESSIONS}),
    ("sessions not whole", {"target_sessions_per_week": "2.5"}, {"target_sessions_per_week": SESSIONS}),
    ("cardio below 0", {"target_cardio_minutes_per_week": "-5"}, {"target_cardio_minutes_per_week": CARDIO}),
    ("cardio above 3000", {"target_cardio_minutes_per_week": "3001"}, {"target_cardio_minutes_per_week": CARDIO}),
    ("cardio not a number", {"target_cardio_minutes_per_week": "<b>x</b>"}, {"target_cardio_minutes_per_week": CARDIO}),
    ("cardio not whole", {"target_cardio_minutes_per_week": "150.5"}, {"target_cardio_minutes_per_week": CARDIO}),
    ("cardio with a comma", {"target_cardio_minutes_per_week": "2,000"}, {"target_cardio_minutes_per_week": CARDIO}),
    ("three at once", {"calorie_target_kcal": "100", "target_sessions_per_week": "99",
                       "target_cardio_minutes_per_week": "abc", "add_back_exercise_kcal": "on"},
     {"calorie_target_kcal": CALORIE, "target_sessions_per_week": SESSIONS, "target_cardio_minutes_per_week": CARDIO}),
    ("one of two", {"calorie_target_kcal": "2100", "target_sessions_per_week": "99"},
     {"target_sessions_per_week": SESSIONS}),
]
SWITCH_LINE = "Choose one of the two settings below."  # switch decision 19
SWITCH_ROWS = [("another word", {"claude_can": "admin"}), ("empty", {"claude_can": ""}), ("none sent", {}),
               ("another case", {"claude_can": "LOG"}), ("a space after", {"claude_can": "log_delete "}),
               ("markup", {"claude_can": "<b>read</b>"})]


def service_messages(result: dict) -> list[str]:
    """Every message and fix a refusal carries, each problem's too, as sent and as a page escapes it."""
    found = [result] + [e for e in result.get("errors") or [] if isinstance(e, dict)]
    texts = {t for e in found for t in (e.get("message"), e.get("fix")) if t}
    return sorted(texts | {html.escape(t, quote=True) for t in texts})


def real_refusal(function, *args) -> dict:
    """The service's own answer to the same values, called directly on the person's account: a refusal writes
    nothing, so the page's post after it meets the same answer."""
    return function(only_user().id, *args)


@pytest.mark.usefixtures("no_zone")
@pytest.mark.parametrize("data, code", [row[1:] for row in ZONE_ROWS], ids=[row[0] for row in ZONE_ROWS])
def test_each_zone_refusal_says_the_pages_line_in_its_row(signed, data, code):
    """The line in a div.error at the top of the Time zone row's form, tied to the select, the row open. Never
    update_settings' message or fix. 400, nothing saved, the call log holds the refusal's code, and no saved line shows. A
    post that chose nothing is told to choose: it chose no zone that could go unrecognised."""
    line = ZONE_EMPTY if data == {"time_zone": ""} else ZONE_LINE
    result = real_refusal(services.update_settings, dict(data), "web")
    assert result["error"] == code and "field" not in result
    r = post(signed, "/settings", **data)
    assert r.status_code == 400 and only_user().time_zone is None
    assert calls(only_user().id)[-1] == ("update_settings", False, code)
    row = setting(r.text, "Units and time", "Time zone")
    assert refusal_of(row) == [("time-zone-error", line)]
    [select] = row.find_all("select")
    assert (select.attrs.get("aria-invalid"), select.attrs.get("aria-describedby")) == ("true", "time-zone-error")
    assert [p.text() for p in parse(r.text).find_all(cls="error")] == [line] * 2  # the box and its line only
    for text in service_messages(result):
        assert text not in r.text, text
    assert "<b>Mars</b>" not in r.text and 'class="ok' not in r.text


@pytest.mark.usefixtures("no_zone")
def test_a_zone_refusal_with_another_code_says_the_rows_general_line(signed, monkeypatch):
    """A code the row has no line for (here not_allowed, update_settings' real answer when claude_can comes with the
    zone) takes the row's general line, never the service's words."""
    real = services.update_settings
    monkeypatch.setattr(services, "update_settings", lambda uid, data, by: real(uid, {**data, "claude_can": "read"}, by))
    r = post(signed, "/settings", time_zone="Asia/Kolkata")
    result = real_refusal(real, {"time_zone": "Asia/Kolkata", "claude_can": "read"}, "web")
    assert r.status_code == 400 and result["error"] == "not_allowed" and only_user().time_zone is None
    assert calls(only_user().id)[-1] == ("update_settings", False, "not_allowed")
    assert refusal_of(setting(r.text, "Units and time", "Time zone")) == [("time-zone-error", web.ZONE_ERROR_GENERAL)]
    for text in service_messages(result):
        assert text not in r.text, text


@pytest.mark.parametrize("data, lines", [row[1:] for row in TARGET_ROWS], ids=[row[0] for row in TARGET_ROWS])
def test_each_target_refusal_says_the_pages_line_under_its_field(signed, data, lines):
    """Each refused target's line under its field, tied to its input, what was typed kept in every field and the
    add-back box as posted, in their row of Goals, which comes back open. update_settings names no field: each row asserts
    that its codes are invalid_field, the code the page's lines are keyed by. Never its message or fix. 400, nothing saved,
    the call log row."""
    sent = {k: v for k, v in data.items() if k != "add_back_exercise_kcal"}
    result = real_refusal(services.update_settings, dict(sent, add_back_exercise_kcal="add_back_exercise_kcal" in data),
                          "web")
    problems = result.get("errors") or [result]
    assert [p["error"] for p in problems] == ["invalid_field"] * len(lines) and all("field" not in p for p in problems)
    r = post(signed, "/settings/targets", **data)
    assert r.status_code == 400
    user = only_user()
    assert (user.calorie_target_kcal, user.target_sessions_per_week, user.target_cardio_minutes_per_week,
            user.add_back_exercise_kcal) == (None, None, None, False)
    assert calls(user.id)[-1] == ("update_settings", False, "invalid_field")
    row = setting(r.text, *AMOUNTS)
    assert "open" in row.attrs and not row.find_all("div", "error")
    errors = {p.attrs["id"].removesuffix("-error"): html.unescape(p.text()) for p in row.find_all("p", "error")}
    assert errors == lines
    for field in web.TARGET_FIELDS:
        [box] = [i for i in row.find_all("input") if i.attrs.get("name") == field]
        assert box.attrs.get("value", "") == data.get(field, "")
        if field in lines:
            assert (box.attrs.get("aria-invalid"), box.attrs.get("aria-describedby")) == ("true", f"{field}-error")
        else:
            assert "aria-invalid" not in box.attrs
    [check] = [i for i in row.find_all("input") if i.attrs.get("type") == "checkbox"]
    assert ("checked" in check.attrs) == ("add_back_exercise_kcal" in data)
    for text in service_messages(result):
        assert text not in r.text, text
    assert "<b>x</b>" not in r.text and 'class="ok' not in r.text


def test_a_targets_refusal_tied_to_no_field_goes_at_the_top_of_the_form(signed, monkeypatch):
    """A field the form never sends (update_settings really refuses it: invalid_field, 'colour' is not a setting)
    is placed under none of the fields: the general line sits in a div.error at the top of the targets form."""
    real = web.targets_from_form
    monkeypatch.setattr(web, "targets_from_form", lambda form, user: {**real(form, user), "colour": "red"})
    r = post(signed, "/settings/targets", calorie_target_kcal="2100")
    result = real_refusal(services.update_settings, {"calorie_target_kcal": "2100", "colour": "red"}, "web")
    assert r.status_code == 400 and result["error"] == "invalid_field" and only_user().calorie_target_kcal is None
    row = setting(r.text, *AMOUNTS)
    assert refusal_of(row) == [(None, web.TARGETS_ERROR_GENERAL)]
    assert not row.find_all("p", "error") and 'value="2100"' in r.text
    for text in service_messages(result):
        assert text not in r.text, text


@pytest.mark.parametrize("data", [row[1] for row in SWITCH_ROWS], ids=[row[0] for row in SWITCH_ROWS])
def test_each_switch_refusal_says_the_pages_line_in_its_row(signed, data):
    """The line in a div.error at the top of the switch's form, tied to each radio, the stored setting still checked,
    nothing changed. Never set_claude_can's message or fix."""
    result = real_refusal(services.set_claude_can, data.get("claude_can"))
    assert result["error"] == "invalid_field" and "field" not in result
    r = post(signed, "/settings/claude-can", **data)
    assert r.status_code == 400 and only_user().claude_can == "log_delete"  # switch decision 2
    assert calls(only_user().id)[-1] == ("set_claude_can", False, "invalid_field")
    row = setting(r.text, "Your assistant", "Allowed to")
    assert refusal_of(row) == [("claude-can-error", SWITCH_LINE)]
    radios = [i for i in row.find_all("input") if i.attrs.get("type") == "radio"]
    assert [(i.attrs["name"], i.attrs.get("aria-invalid"), i.attrs.get("aria-describedby")) for i in radios] == \
        [("claude_can", "true", "claude-can-error")] * 2  # switch decision 1: two settings
    assert [i.attrs["value"] for i in radios if "checked" in i.attrs] == ["log_delete"]
    for text in service_messages(result):
        assert text not in r.text, text
    assert "<b>read</b>" not in r.text and 'class="ok' not in r.text


def test_a_switch_refusal_with_another_code_says_the_rows_general_line(signed, monkeypatch):
    """set_claude_can's other refusal, no_account (the account gone between the read and the write), drawn for an
    account that does not exist, takes the row's general line."""
    real = web.logged_write
    monkeypatch.setattr(web, "logged_write", lambda uid, function, service, _uid, *args, **asked: real(
        uid + 10**6, function, service, uid + 10**6, *args, **asked))
    r = post(signed, "/settings/claude-can", claude_can="log")  # switch decision 1: was read
    result = services.set_claude_can(only_user().id + 10**6, "log")
    assert r.status_code == 400 and result["error"] == "no_account" and only_user().claude_can == "log_delete"
    assert refusal_of(setting(r.text, "Your assistant", "Allowed to")) == [("claude-can-error", web.SWITCH_ERROR_GENERAL)]
    for text in service_messages(result):
        assert text not in r.text, text


@pytest.mark.parametrize("value", ["log", "log_delete"])
def test_the_switch_shows_two_labelled_radios_and_checks_the_stored_one(signed, value):
    """The two settings by their stored values, the default first, each a label.choice in fieldset.choices with its
    legend (switch decisions 1 and 19: was three):
    the label in bold, its line after it, saying your assistant. The current one is checked, and named on the closed row."""
    services.set_claude_can(only_user().id, value)
    page = signed.get("/settings").text
    row = setting(page, "Your assistant", "Allowed to")
    [fieldset] = row.find_all("fieldset", "choices")
    assert [lg.text() for lg in fieldset.find_all("legend")] == ["What your assistant may do"]
    got = []
    for choice in fieldset.find_all("label", "choice"):
        [radio] = choice.find_all("input")
        [bold] = choice.find_all("strong")
        got.append((radio.attrs["type"], radio.attrs["name"], radio.attrs["value"], "checked" in radio.attrs,
                    bold.text(), shown(choice).removeprefix(bold.text()).strip()))
    assert got == [("radio", "claude_can", v, v == value, label, line) for v, label, line in [
        ("log_delete", "Read, log and delete", SWITCH_ALLOWS["log_delete"][1]),
        ("log", "Read and log", SWITCH_ALLOWS["log"][1])]]
    assert all(not line.startswith(label) for _, _, _, _, label, line in got)  # no line repeats its label
    assert [shown(p) for p in row.find_all("p", "note")] == ["Only you can change this, not your assistant."]
    assert [b.text() for b in row.find_all("button")] == ["Save"]
    # What a delete in the chat can come to is said beside the choice that allows it, in the row under this one.
    confirm = setting(page, "Your assistant", "Confirm a delete")
    assert [(p.attrs.get("id"), shown(p)) for p in confirm.find_all("p", "note")] == [
        ("delete-confirm-warning", 'With "In the chat", an assistant running on its own could delete with nobody watching.')]
    assert [i.attrs.get("value") for i in confirm.find_all("input") if i.attrs.get("aria-describedby")] == ["chat"]


def test_the_amounts_on_goals_hold_their_fields_the_add_back_row_and_save(signed):
    assert "error" not in services.update_settings(only_user().id, {"calorie_target_kcal": 2200,
                                                                    "target_sessions_per_week": 0,
                                                                    "add_back_exercise_kcal": True}, "web")
    row = setting(signed.get("/goals").text, "Daily targets", "Change your targets")
    fields = row.find_all("div", "field")
    assert [(f.find_all("label")[0].text(), f.find_all("input")[0].attrs.get("name"),
             f.find_all("input")[0].attrs.get("value"), f.find_all("input")[0].attrs.get("inputmode")) for f in fields] \
        == [("Calories a day (kcal)", "calorie_target_kcal", "2200", "numeric"),
            ("Protein a day (g)", "protein_target_g", None, "numeric"),
            ("Carbs a day (g)", "carbs_target_g", None, "numeric"), ("Fat a day (g)", "fat_target_g", None, "numeric"),
            ("Lift sessions a week", "target_sessions_per_week", "0", "numeric"),
            ("Cardio a week (min)", "target_cardio_minutes_per_week", None, "numeric")]
    [box] = row.find_all("label", "choice")
    [check] = box.find_all("input")
    assert check.attrs.get("type") == "checkbox" and "checked" in check.attrs
    assert shown(box) == "Take cardio calories off your food total"
    [form] = row.find_all("form")
    pressed = signed_in.sends(form)
    assert re.fullmatch(r"[\w-]{22}", pressed.pop("key"))
    assert pressed == {"button": "Save", "to": "post /settings/targets#targets",
                       "csrf_token": session_of(signed)["csrf"],
                       # What each was drawn with, so a save sends only what was changed (signed-in-look.md, 23).
                       "drawn_calorie_target_kcal": "2200", "drawn_protein_target_g": "", "drawn_carbs_target_g": "",
                       "drawn_fat_target_g": "", "drawn_target_sessions_per_week": "0",
                       "drawn_target_cardio_minutes_per_week": "", "drawn_add_back_exercise_kcal": "on"}


def test_the_time_zone_row_holds_the_grouped_list_and_save(signed):
    row = setting(signed.get("/settings").text, "Units and time", "Time zone")
    [select] = row.find_all("select")
    assert select.attrs == {"id": "time-zone", "name": "time_zone"} and len(select.find_all("optgroup")) > 5
    assert [b.text() for b in row.find_all("button")] == ["Save"]


def test_settings_offers_export_and_the_delete_link(signed):
    """Export my data, a row with its line and its one button. Delete my account, a link in the error colour, with its
    line. Nothing else: no Remove sample data, whatever the account holds."""
    from evals.four_weeks import four_weeks  # noqa: PLC0415
    for seeded in (False, True):
        if seeded:
            assert "error" not in four_weeks(only_user().id)
        page = signed.get("/settings").text
        assert list(signed_in.rows(signed_in.panel(page, "Import and export"))) == ["Import a file", "Export my data"]
        export = setting(page, "Import and export", "Export my data")
        assert [b.text() for b in export.find_all("button")] == ["Export"]
        assert [shown(p) for p in export.find_all("p")] == [
            "You get a zip of CSV files. It holds everything you logged, deleted entries too."]
        account = signed_in.panel(page, "Your account")
        [link] = account.find_all("a")
        assert (link.attrs["href"], shown(link), [s.classes for s in link.find_all("span")]) == (
            "/settings/delete", "Delete my account", [["danger"]])
        assert link is link.parent.elements()[-1]  # no line under it: the page it opens says what goes


def test_settings_links_saved_foods_and_carries_a_sign_out_that_signs_out(signed):
    """Your record: Saved foods to /foods and Saved routines to /routines. Your account: a second Sign out form, which signs
    the person out. No Privacy link."""
    page = signed.get("/settings").text
    record = signed_in.panel(page, "Your record")
    assert [(shown(a), a.attrs["href"]) for a in record.find_all("a")] == [
        ("Daily targets", "/goals#targets"), ("Private notes", "/settings/context"), ("Saved foods", "/foods"),
        ("Saved routines", "/routines"), ("Your exercises", "/settings/exercises"), ("Log a climb", "/settings/climbing")]
    [form] = setting(page, "Your account", "Sign out").find_all("form")
    pressed = signed_in.sends(form)
    assert pressed == {"button": "Sign out", "to": "post /sign-out", "csrf_token": session_of(signed)["csrf"]}
    assert "Privacy" not in shown(signed_in.panel(page, "Your account"))
    r = signed.post("/sign-out", data={"csrf_token": pressed["csrf_token"]})
    assert r.status_code == 303 and session_of(signed) == {}
    assert signed.get("/settings").headers["location"] == SITE + "/sign-in"


# What each of the two settings lets the assistant call, read from the switch's own gate (mcp_server.not_allowed),
# beside the line the switch says for it (rev_b16 M2 and T2). The default comes first and its line says everything;
# the other's says what it takes away (switch decisions 1, 5 and 19: was three, each beyond the one before). A change
# to either fails here until both are read again: a function NEEDS gains, moves or loses changes a set, and a
# reworded line changes its words.
SWITCH_EVERYTHING = {"whoami", "list_exercises", "get_progress", "get_log", "find_food", "get_trends", "get_goals",
                     "log", "guide",  # log-and-guide.md: log at log, guide a read
                     "import_entries",  # the five log functions are no longer registered (log-and-guide.md, L6)
                     "edit_entry", "restore_entry", "save_food", "set_goal", "update_settings",
                     "send_feedback",  # feedback.md decision 3
                     "set_look",  # own-look.md: how the cards look, no entry
                     "save_routine", "get_routines",  # routines.md decisions 5 and 7
                     "save_program",  # routines-and-programs.md R11
                     "what_is_logged", "get_data",  # data-on-request.md: two reads
                     "get_figures"}  # rebirth.md, Stage 10, the page a link opens
SWITCH_ALLOWS = {
    "log_delete": (SWITCH_EVERYTHING | {"delete_entry"},
                   "Your assistant can add, change and delete what is in your record, and change settings such as your time "
                   "zone, units and targets. Most deletes need your yes first. Undo brings a deleted entry back."),
    # 2026-12-28, the owner asked for far fewer words: the whole record and the settings, with no list of each.
    "log": (SWITCH_EVERYTHING,
            "Everything above except deleting."),
}


def test_each_switch_line_is_held_beside_what_the_gate_lets_its_setting_call():
    """Each setting in the switch's order, the default first, every function the gate lets it call, and the line the
    page says for it."""
    from app import mcp_server  # noqa: PLC0415
    from app.models import CLAUDE_CAN  # noqa: PLC0415

    assert list(SWITCH_ALLOWS) == list(CLAUDE_CAN) == list(web.CLAUDE_CAN_LINES) == ["log_delete", "log"]
    offered = (*mcp_server.NEEDS, *mcp_server.FIGURES_READS)
    assert {level: ({f for f in offered if mcp_server.not_allowed(f, level) is None},
                    web.CLAUDE_CAN_LINES[level]) for level in CLAUDE_CAN} == SWITCH_ALLOWS


def auto_zone_form(page: str) -> tuple[str, dict]:
    """base.html's automatic zone form as the page draws it: its action and the fields it would post."""
    [form] = [f for f in parse(page).find_all("form") if f.attrs.get("id") == "auto-time-zone"]
    return form.attrs["action"], {i.attrs["name"]: i.attrs.get("value", "") for i in form.find_all("input")}


@pytest.mark.usefixtures("no_zone")
@pytest.mark.parametrize("next_, lands", [
    (None, "/settings?saved=time_zone"),  # as a page drawn with an error sends it: no next
    ("/goals?kind=x#y", "/goals?kind=x&saved=time_zone#y"),
    ("", "/settings?saved=time_zone"), ("/settings", "/settings?saved=time_zone"),
    ("//evil.example", "/settings?saved=time_zone"), ("https://evil.example/x", "/settings?saved=time_zone"),
], ids=["no next", "a local page", "empty", "settings", "another site", "another site in full"])
def test_the_automatic_zone_save_lands_as_it_always_did_from_a_page_drawn_with_an_error(signed, next_, lands):
    """rev_b16 M3: a page drawn with an error (here a refused target, 400) draws the automatic form with no next. Posted
    as drawn, the browser's zone filled in, it lands on Settings with no anchor, as before pass B16. With each next it
    lands where it did. Only the Time zone card's own form, which carries its field, lands on the card."""
    r = post(signed, "/settings/targets", calorie_target_kcal="abc")
    assert r.status_code == 400 and only_user().time_zone is None
    action, fields = auto_zone_form(r.text)
    assert action == "/settings" and set(fields) == {"csrf_token", "time_zone", "key"}  # no next, no card field
    sent = {**fields, "time_zone": "Asia/Kolkata", **({} if next_ is None else {"next": next_})}
    assert location_of(signed.post(action, data=sent)) == SITE + lands
    assert only_user().time_zone == "Asia/Kolkata"


def test_a_target_typed_with_a_comma_gets_its_fields_line_with_the_services_range(signed):
    """rev_b16 M1: "2,000" is refused by update_settings as not a number. Each field's own line shows under it, its
    range read from the service's limits. Each says what is wrong with a typed comma."""
    for field, line in (("calorie_target_kcal", CALORIE), ("target_cardio_minutes_per_week", CARDIO)):
        result = real_refusal(services.update_settings, {field: "2,000"}, "web")
        assert result["error"] == "invalid_field" and "not a number" in result["message"]
        r = post(signed, "/settings/targets", **{field: "2,000"})
        assert r.status_code == 400 and line in html.unescape(r.text) and line == web.TARGET_ERROR_WORDS[
            ("invalid_field", field)]
        lo, hi, _ = web.rules.NUMBERS[field]
        assert web.rules.span(lo, hi, web.TARGET_QUANTITIES[field]) in line
    assert "as a plain whole number, such as 150," in CARDIO and "as a whole number with no comma," in CALORIE


@pytest.mark.parametrize("field, value, stored", [
    ("calorie_target_kcal", "800", 800), ("calorie_target_kcal", "10000", 10000),
    ("target_sessions_per_week", "0", 0), ("target_sessions_per_week", "14", 14),
    ("target_cardio_minutes_per_week", "0", 0), ("target_cardio_minutes_per_week", "3000", 3000),
])
def test_each_targets_accepted_ends_are_saved_through_the_form(signed, field, value, stored):
    """rev_b16 T4: each end of each range, posted through the form, is saved and marked so."""
    lo, hi, _ = web.rules.NUMBERS[field]
    assert stored in (lo, hi)  # the service's own ends
    assert location_of(post(signed, "/settings/targets", **{field: value})) == SITE + "/goals?saved=targets#top"
    assert getattr(only_user(), field) == stored
    assert calls(only_user().id)[-1] == ("update_settings", True, None)


@pytest.mark.parametrize("address, data", [
    ("/settings?saved=time_zone", {"time_zone": "Mars/Olympus", "card": "zone"}),
    ("/settings/targets?saved=targets", {"calorie_target_kcal": "abc"}),
    ("/settings/claude-can?saved=claude_can", {"claude_can": "admin"}),
], ids=["zone", "targets", "switch"])
def test_a_refusal_posted_to_an_address_with_a_saved_mark_shows_no_saved_line(signed, address, data):
    """rev_b16 T5: the saved line is the mark's only on a page after a write, never over a refusal."""
    r = post(signed, address, **data)
    assert r.status_code == 400 and parse(r.text).find_all("p", "ok") == [] and 'class="ok' not in r.text
    assert parse(r.text).find_all(cls="error")


@pytest.mark.parametrize("address, card", [("/settings/targets", "/goals#targets"), ("/settings/claude-can", "/settings#assistant")])
def test_a_get_of_a_cards_post_address_goes_to_its_card(signed, address, card):
    """rev_b16, the look's 1.5.7: a refused post leaves its own address in the bar, and a GET of it (a reload, the
    address typed) goes to that card on its page rather than a 404. Its post is as it was."""
    r = signed.get(address)
    assert r.status_code == 303 and r.headers["location"] == SITE + card
    assert signed.get(r.headers["location"]).status_code == 200
    signed.cookies.clear()
    r = signed.get(address)
    assert r.status_code == 303 and r.headers["location"] == SITE + card
    assert signed.get(r.headers["location"]).headers["location"] == SITE + "/sign-in"


# ---------------------------------------------------------------- Delete my account, rebuilt (pass B16)

def test_the_delete_page_in_the_contracts_order_with_none_logged(signed):
    """The title, then one panel: its heading, the counts by the one table's names in its order, each 0 on its own
    line, the two lines, and the two controls, Keep first."""
    page = signed.get("/settings/delete").text
    assert '<main class="page" id="main"' in page
    [main] = parse(page).find_all("main")
    head, held = main.elements()
    assert head.is_("header", "head") and [h.text() for h in head.find_all("h1")] == ["Delete my account"]
    assert held.is_("div", "board")
    [card] = held.elements()
    assert (card.tag, card.classes, card.attrs["aria-labelledby"]) == ("section", ["panel"], "delete-title")
    assert [(e.tag, shown(e)) for e in card.elements()] == [
        ("h2", "This cannot be undone."), ("p", "Everything below is deleted, deleted entries included."),
        ("ul", " ".join(f"{label}0" for _, label in web.DELETE_COUNTS)),
        ("p", "Your settings go too, and so does your sign-in: signing in again starts a new, empty account."),
        ("p", "To keep a copy, use Export my data on Settings first."),
        ("form", "Keep my account Delete my account"),
        ("form", "Sign out")]
    assert [(h.attrs.get("id"), h.text()) for h in card.find_all("h2")] == [("delete-title", "This cannot be undone.")]
    lines = re.findall(r'<li class="entry-line"><span>([^<]+)</span><strong>(\d+)</strong></li>', page)
    assert lines == [(label, "0") for _, label in web.DELETE_COUNTS]
    assert [label for _, label in web.DELETE_COUNTS] == ["Lift sessions", "Weigh-ins", "Measurements", "Food entries",
                                                         "Cardio sessions", "Saved foods", "Routines", "Programs",
                                                         "Goals"]
    form, leave = card.find_all("form")
    assert leave.attrs == {"class": "sign-out", "method": "post", "action": "/sign-out"}
    assert form.attrs == {"method": "post", "action": "/settings/delete"}
    assert [(b.classes, b.text()) for b in form.find_all("button")] == [(["danger"], "Delete my account")]
    assert [(a.attrs, a.text()) for a in form.find_all("a")] == [({"class": "secondary", "href": "/settings"},
                                                                  "Keep my account")]
    assert " required" not in page and "autofocus" not in page


def test_signed_out_the_delete_page_and_its_post_delete_nothing(client, make_user, provider_delete):
    """Signed out, the page goes to sign-in and its post, with or without a token, is refused: nothing is deleted at
    the provider or here."""
    make_user()
    assert client.get("/settings/delete").headers["location"] == SITE + "/sign-in"
    for data in ({}, {"csrf_token": "x"}):
        assert client.post("/settings/delete", data=data).status_code == 403
    assert provider_delete["subjects"] == [] and user_count() == 1


# ---------------------------------------------------------------- the write limit and CSRF on every new route

def test_delete_goes_through_at_the_write_limit(signed, provider_delete):
    """The person can always leave: a full write limit never stops Delete my account."""
    uid = only_user().id
    now = db.utcnow()
    with db.session_scope() as s:
        s.add_all(CallLog(function="log_bodyweight", started_at=now, ms=1, ok=True, error_code=None, result_bytes=1,
                          user_id=uid) for _ in range(services.WRITE_LIMIT + 5))
    assert post(signed, "/day/" + today_of(only_user()).isoformat() + "/weigh-in", kg="80").status_code == 429
    r = post(signed, "/settings/delete")
    assert r.status_code == 200 and "Your account is deleted" in r.text and user_count() == 0
    assert provider_delete["subjects"] == ["user_01WEB"]


def test_the_new_pages_carry_the_sites_2_scripts_and_the_same_policy(signed):
    services.update_settings(only_user().id, {"time_zone": "Asia/Kolkata"}, "web")
    for path in ("/settings", "/settings/delete", "/goals", "/progress", f"/day/{today_of(only_user()).isoformat()}"):
        r = signed.get(path)
        want = [] if path == "/settings/delete" else ["/static/site/page.js", "/static/site/tabs.js"]
        assert re.findall(r'<script src="([^"?]+)\?v=[0-9a-f]{12}" defer></script>', r.text) == want, path
        assert r.headers["content-security-policy"] == (TABS_CSP if want else CSP) and r.text.count("<script") == len(want), path
        assert re.search(r"<[^>]+\son[a-z]+\s*=", r.text, re.I) is None and "style=" not in r.text, path


# ---------------------------------------------------------------- the seam: delete_identity

class FakeWorkOS:
    """Stands in for the provider's async client: records what it was built with and who it deleted."""
    built: list[dict] = []
    deleted: list[str] = []
    closed = 0
    fail: Exception | None = None

    def __init__(self, **values):
        FakeWorkOS.built.append(values)
        self.user_management = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        FakeWorkOS.closed += 1

    async def delete_user(self, id):  # noqa: A002 - the library's own name for it
        FakeWorkOS.deleted.append(id)
        if FakeWorkOS.fail is not None:
            raise FakeWorkOS.fail


@pytest.fixture
def fake_workos(monkeypatch, app_settings):
    from app import config

    config.use_settings(settings(**WEB))
    FakeWorkOS.built, FakeWorkOS.deleted, FakeWorkOS.closed, FakeWorkOS.fail = [], [], 0, None
    monkeypatch.setattr(web_auth, "AsyncWorkOSClient", FakeWorkOS)
    return FakeWorkOS


def test_the_library_deletes_a_user_by_id():
    params = inspect.signature(AsyncUserManagement.delete_user).parameters
    assert "id" in params and "user_id" not in params


def test_delete_identity_deletes_the_user_at_the_provider(fake_workos):
    assert asyncio.run(web_auth.delete_identity("user_01GONE")) is None
    assert fake_workos.deleted == ["user_01GONE"] and fake_workos.closed == 1
    [values] = fake_workos.built
    assert values["api_key"] == WEB["workos_api_key"] and values["request_timeout"] == 10 and values["max_retries"] == 0


def test_no_such_user_at_the_provider_counts_as_done(fake_workos, logs):
    fake_workos.fail = workos.NotFoundError("User not found", status_code=404)
    assert asyncio.run(web_auth.delete_identity("user_01GONE")) is None
    assert "already gone" in logs.text


@pytest.mark.parametrize("failure", [workos.ServerError("down", status_code=500),
                                     workos.AuthenticationError("bad key", status_code=401),
                                     OSError("network")], ids=["server", "auth", "network"])
def test_any_other_provider_failure_raises_delete_failed_logged_by_type(fake_workos, logs, failure):
    fake_workos.fail = failure
    with pytest.raises(web_auth.DeleteFailed):
        asyncio.run(web_auth.delete_identity("user_01SECRET"))
    assert type(failure).__name__ in logs.text and "user_01SECRET" not in logs.text and "bad key" not in logs.text


def test_delete_identity_has_a_time_limit(monkeypatch, logs):
    async def slow(subject):
        await asyncio.sleep(5)

    monkeypatch.setattr(web_auth, "_delete_user", slow)
    monkeypatch.setattr(web_auth, "EXCHANGE_SECONDS", 0.05)
    with pytest.raises(web_auth.DeleteFailed):
        asyncio.run(web_auth.delete_identity("user_01SLOW"))
    assert "TimeoutError" in logs.text
