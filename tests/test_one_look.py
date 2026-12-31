"""Every signed-in page in one look (contract signed-in-look.md): which templates still stand on the old frame, base.html with
style.css, and that a page of the new one loads its own sheet alone. A page that moves leaves STILL_OLD in the same commit, and no
page comes back to it. Made-up data, no network."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app import db, formatting, services, web
from app.fitness_store import ActivitySession
from tests import test_page_rules as rules
from tests.live import FoodEntry, SavedFood
from tests.test_css import Sheet
from tests.test_owner_accounts import fixed, owner_client  # noqa: F401 - fixtures
from tests.test_owner_pages import add_call, add_note
from tests.test_pages_text import LONGEST, macros_account, parse
from tests.test_signed_in_look import full, main_of, pages  # noqa: F401 - full is a fixture
from tests.test_web import client, only_user, post, seam, sign_in, today_of, web_client  # noqa: F401 - fixtures

TEMPLATES = Path(web.HERE) / "templates"
STILL_OLD: set[str] = set()  # every page stands on the new frame now
# The pages that are not behind a tab and stand on the new frame, each at an address that draws it.
MOVED = {"erase_notes.html": "/settings/context?erase=1", "stop_health.html": "/settings/stop-health",
         "delete_account.html": "/settings/delete", "import_file.html": "/settings/import",
         "delete_entry.html": "/entries/lift_session/{lift_session}/delete",
         "memory_notes.html": "/settings/context", "own_exercises.html": "/settings/exercises", "athlete_climbing.html": "/settings/climbing",
         "progress_lift.html": "/progress/back-squat",
         "athlete_weight_confirm.html": "/settings/weigh-in-confirm",
         "edit.html": "/entries/lift_session/{lift_session}/edit", "food_edit.html": "/foods/{saved_food}/edit",
         "foods.html": "/foods", "routines.html": "/routines"}
# The page a link opens is 1 answer in 1 flow on the page's black: his pick, so it has no panel to hold a heading in.
FLOWS = {"view.html": "/view"}
# The page of a suspended person alone, whatever they open: test_delete_and_suspended_look.py holds it to the same.
SHUT = {"suspended.html"}
# A file with more names than there is room for: test_settings_pages_look.py holds it to the same.
NO_ROOM = {"import_cap.html"}
# A page that is new, not moved: 1 panel that the page's own title names, a row a thing (test_tracked_page.py).
NEW = {"tracked.html": "/tracked"}
# The owner's 3, which answer nobody else.
OWNERS = {"owner_accounts.html": "/owner/accounts", "owner_calls.html": "/owner/calls", "owner_feedback.html": "/owner/feedback"}


# Pages this person has nothing on: each has a test of its own below, with something on it.
EMPTY = {"athlete_weight_confirm.html", "routines.html"}


def at(name: str) -> str:
    """A moved page's address, or the address given, with the numbers of the signed-in person's own newest rows in it."""
    held, uid = {}, only_user().id
    with db.new_session() as s:
        for kind, model in (("lift_session", ActivitySession), ("saved_food", SavedFood), ("food_entry", FoodEntry)):
            held[kind] = s.scalar(select(func.max(model.id)).where(model.user_id == uid, model.deleted_at.is_(None)))
    return MOVED.get(name, name).format(**held)


def standing_on(frame: str) -> set[str]:
    return {path.name for path in TEMPLATES.glob("*.html")
            if re.search(rf'{{%-? *extends "{re.escape(frame)}"', path.read_text(encoding="utf-8"))}


def test_only_the_pages_not_moved_yet_stand_on_the_old_frame():
    assert standing_on("base.html") - {"signed_in.html"} == STILL_OLD


def test_every_page_on_the_new_frame_is_held_here():
    assert standing_on("signed_in.html") == ({"day.html", "progress.html", "goals.html", "settings.html"} | set(MOVED) | set(FLOWS)
                                             | SHUT | NO_ROOM | set(OWNERS) | set(NEW))


def test_a_page_on_the_new_frame_loads_its_own_sheet_once_and_never_the_old_one(full):
    for path in [*pages(), *map(at, MOVED), *FLOWS.values(), *NEW.values()]:
        r = full.get(path)
        assert r.status_code == 200, path
        assert re.findall(r'<link rel="stylesheet" href="([^"?]+)', r.text) == ["/static/site/signed-in.css"], path
        assert "/static/style.css" not in r.text and "style=" not in r.text, path


@pytest.mark.parametrize("name", sorted(MOVED))
def test_a_page_not_behind_a_tab_has_one_title_and_a_heading_in_each_panel(full, name):
    main = main_of(full.get(at(name)).text)
    assert len(main.find_all("h1")) == 1
    held = main.find_all("section", "panel")
    assert held or name in EMPTY
    for panel in held:  # a screen reader names each by its own heading
        assert [h.attrs.get("id") for h in panel.find_all("h2")][:1] == [panel.attrs.get("aria-labelledby", "none")]


def test_the_weigh_in_that_is_asked_about_is_one_panel_with_its_day_figure_and_2_answers(full):
    page = post(full, f"{pages()[0]}/weigh-in", kg="140").text
    main = main_of(page)
    assert re.findall(r'<link rel="stylesheet" href="([^"?]+)', page) == ["/static/site/signed-in.css"]
    [panel] = main.find_all("section", "panel")
    assert panel.find_all("h2")[0].text() == f"{today_of(only_user()).isoformat()}: 140 kg"
    assert [(b.classes, b.attrs["value"]) for b in panel.find_all("button")] == [(["primary"], "confirm"), (["secondary"], "cancel")]


def test_the_way_back_stands_over_the_title(full):
    nav, head = main_of(full.get(at("food_edit.html")).text).elements()[:2]
    assert nav.is_("nav", "day-nav") and [(a.attrs["href"], a.text()) for a in nav.find_all("a")] == [("/foods", "Foods")]
    assert head.is_("header", "head")


def test_the_longest_names_break_and_no_figure_runs_off_a_phone(client):
    """The measure of test_page_rules, on the sheet these pages load: a word too long for the panel's inside breaks, and what is
    kept on 1 line fits it."""
    sign_in(client)
    uid = only_user().id
    macros_account(uid)
    named = next(f["id"] for f in services.list_saved_foods(uid)["foods"] if f["name"] == LONGEST["name"])
    css = Sheet((Path(web.HERE) / "static" / "site" / "signed-in.css").read_text(encoding="utf-8"))
    long = 0
    for address in [at("/entries/food_entry/{food_entry}/edit"), f"/foods/{named}/edit", "/foods"]:
        page = client.get(address).text
        for width in rules.PHONE_WIDTHS:
            phone, inside = rules._at(css, width), width - rules._inside_px(css)
            [scope] = parse(page).find_all("main")
            for node in scope.iter():
                own = "".join(c for c in node.children if isinstance(c, str))
                if node.tag in ("script", "option", "select") or not own.strip() or rules._clipped(css, node, phone):
                    continue
                em = rules._font_px(css, node, phone, width) * rules.CHAR_EM
                if max(map(len, own.split())) * em > inside:
                    long += 1
                    assert rules._wraps(css, node, phone), (width, address, node.tag, node.classes, own[:30])
                if any(rules._set_on(css, n, "white-space", "nowrap", phone) for n in (node, *node.ancestors())):
                    assert len(" ".join(own.split())) * em <= inside, (width, address, node.tag, node.classes, own)
    assert long  # the sample's longest name was met


def test_a_name_of_1_long_word_can_break_where_a_column_would_grow_with_it():
    """A row of a wide screen's list and a cell of a table take the width of their longest word, and break-word alone leaves it:
    a saved food of 128 letters ran 700 px past its panel. Seen in a browser, held here by the rule each such place needs."""
    css = Sheet((Path(web.HERE) / "static" / "site" / "signed-in.css").read_text(encoding="utf-8"))
    row = '<div class="list"><details><summary><span>W</span> <b>1</b></summary></details></div>'
    table = '<table class="rows"><tr><td class="lead">W</td><td class="wide-cell">W</td></tr></table>'
    week = '<table><tr><td class="lead">Mon 16 Nov</td><td data-label="Routine">W</td></tr></table>'
    for width, markup in ((1280, row), (1280, table), (320, table), (1280, week), (320, week)):
        named = [n for n in parse(markup).iter() if n.text() == "W" and not n.elements()]
        assert named and all(rules._set_on(css, n, "overflow-wrap", "anywhere", rules._at(css, width)) for n in named), (width, markup)


def test_the_form_that_saves_a_food_waits_closed_at_the_end_of_the_list_and_opens_on_a_refusal(full):
    def fold(page: str):
        [panel] = main_of(page).find_all("section", "panel")
        [form] = [f for f in panel.find_all("form") if f.attrs["action"] == "/foods#save-food"]
        assert panel.elements()[-1] in form.ancestors()
        return next(n for n in form.ancestors() if n.tag == "details")

    assert "open" not in fold(full.get("/foods").text).attrs
    for food in services.list_saved_foods(only_user().id)["foods"]:
        services.delete_entry(only_user().id, "saved_food", food["id"], "web")
    assert "open" in fold(full.get("/foods").text).attrs  # nothing saved yet: no list to stand at the end of
    refused = post(full, "/foods", name="", serving_label="", kcal_per_serving="abc")
    assert refused.status_code == 400 and "open" in fold(refused.text).attrs


def test_every_saved_food_is_a_row_with_its_kcal_and_the_rest_inside(full):
    held = services.list_saved_foods(only_user().id)["foods"]
    [listed] = main_of(full.get("/foods").text).find_all("div", "list")
    rows = [n for n in listed.elements() if n.tag == "details"]
    assert held and len(rows) == len(held)
    for row, food in zip(rows, held):
        [summary] = row.find_all("summary")
        assert food["name"] in summary.text() and summary.find_all("b")[0].text() == formatting.show(food["kcal_per_serving"], "kcal_per_serving", unit=False)
        assert [dt.text() for dt in row.find_all("dt")][0] == "One serving is" and food["serving_label"] in row.text()


def test_a_routine_is_an_open_panel_with_a_row_an_item_and_its_delete_beside_its_name(full):
    made = services.save_routine(only_user().id, {"name": "Push day", "lifts": [
        {"exercise": "Bench Press", "sets": 3, "reps": 8, "weight_kg": 60}, {"exercise": "Overhead Press", "sets": 3, "reps": 10}]}, "web")
    assert "error" not in made, made
    [panel] = main_of(full.get("/routines").text).find_all("section", "panel")
    [top] = panel.find_all("div", "hrow")
    assert top.find_all("h2")[0].text() == "Push day" and [b.text() for b in top.find_all("button")] == ["Delete"]
    assert [td.text() for td in panel.find_all("td", "lead")] == ["Bench Press", "Overhead Press"] and not panel.find_all("details")
    assert {td.attrs.get("data-label") for td in panel.find_all("td")} == {None, "Plan", "Last time"}  # said before each on a phone


def test_the_owners_3_pages_load_the_new_sheet_name_each_panel_and_keep_first(owner_client):
    uid = only_user().id
    note = add_note(uid, doing="Reading my bench")
    add_call(uid)
    for path in [*OWNERS.values(), f"/owner/calls?account={uid}", f"/owner/feedback?confirm={note}"]:
        r = owner_client.get(path)
        assert r.status_code == 200 and "/static/style.css" not in r.text and "style=" not in r.text, path
        assert re.findall(r'<link rel="stylesheet" href="([^"?]+)', r.text) == ["/static/site/signed-in.css"], path
        main = main_of(r.text)
        assert len(main.find_all("h1")) == 1 and main.find_all("section", "panel"), path
        for panel in main.find_all("section", "panel"):
            assert [h.attrs.get("id") for h in panel.find_all("h2")][:1] == [panel.attrs.get("aria-labelledby", "none")], path
        [links] = [n for n in main.find_all("nav") if n.attrs.get("aria-label") == "Owner pages"]
        assert [a.attrs["href"] for a in links.find_all("a")] == list(OWNERS.values()), path
    [actions] = main.find_all("div", "form-actions")  # the last: a note about to go
    assert [(a.tag, a.classes, a.text()) for a in actions.elements()] == [
        ("a", ["secondary"], "Keep it"), ("button", ["danger"], "Delete for good")]


@pytest.mark.parametrize("name", sorted(FLOWS))
def test_a_page_of_one_flow_has_one_title_and_no_panel(full, name):
    main = main_of(full.get(FLOWS[name]).text)
    assert len(main.find_all("h1")) == 1 and main.find_all("section", "panel") == []


# A question that takes things away: its address, what keeps them, what takes them.
QUESTIONS = {"/settings/context?erase=1": ("Keep them", "Erase all my notes"),
             "/settings/stop-health": ("Keep my health data", "Erase my health log"),
             "/settings/delete": ("Keep my account", "Delete my account")}


@pytest.mark.parametrize("path", QUESTIONS)
def test_the_answer_that_keeps_things_comes_first(full, path):
    [form] = [f for f in main_of(full.get(path).text).find_all("form") if f.find_all("button", "danger")]
    [actions] = form.find_all("div", "form-actions")
    assert [(a.tag, a.classes, a.text()) for a in actions.elements()] == [
        ("a", ["secondary"], QUESTIONS[path][0]), ("button", ["danger"], QUESTIONS[path][1])]
