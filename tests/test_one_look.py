"""Every signed-in page in one look (contract signed-in-look.md): which templates still stand on the old frame, base.html with
style.css, and that a page of the new one loads its own sheet alone. A page that moves leaves STILL_OLD in the same commit, and no
page comes back to it. Made-up data, no network."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app import db, services, web
from app.fitness_store import ActivitySession
from tests import test_page_rules as rules
from tests.live import FoodEntry, SavedFood
from tests.test_css import Sheet
from tests.test_pages_text import LONGEST, macros_account, parse
from tests.test_signed_in_look import full, main_of, pages  # noqa: F401 - full is a fixture
from tests.test_web import client, only_user, post, seam, sign_in, today_of, web_client  # noqa: F401 - fixtures

TEMPLATES = Path(web.HERE) / "templates"
STILL_OLD = {"athlete_climbing.html", "delete_entry.html", "foods.html",
             "import_cap.html", "import_file.html", "memory_notes.html", "own_exercises.html", "owner_accounts.html",
             "owner_calls.html", "owner_feedback.html", "progress_lift.html", "routines.html", "suspended.html", "view.html"}
# The pages that are not behind a tab and stand on the new frame, each at an address that draws it.
MOVED = {"erase_notes.html": "/settings/context?erase=1", "stop_health.html": "/settings/stop-health",
         "delete_account.html": "/settings/delete", "athlete_weight_confirm.html": "/settings/weigh-in-confirm",
         "edit.html": "/entries/lift_session/{lift_session}/edit", "food_edit.html": "/foods/{saved_food}/edit"}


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
    assert standing_on("signed_in.html") == {"day.html", "progress.html", "goals.html", "settings.html"} | set(MOVED)


def test_a_page_on_the_new_frame_loads_its_own_sheet_once_and_never_the_old_one(full):
    for path in [*pages(), *map(at, MOVED)]:
        r = full.get(path)
        assert r.status_code == 200, path
        assert re.findall(r'<link rel="stylesheet" href="([^"?]+)', r.text) == ["/static/site/signed-in.css"], path
        assert "/static/style.css" not in r.text and "style=" not in r.text, path


@pytest.mark.parametrize("name", sorted(MOVED))
def test_a_page_not_behind_a_tab_has_one_title_and_a_heading_in_each_panel(full, name):
    main = main_of(full.get(at(name)).text)
    assert len(main.find_all("h1")) == 1
    held = main.find_all("section", "panel")
    assert (held or name == "athlete_weight_confirm.html") and all(panel.find_all("h2") for panel in held)  # its question: below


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
    for address in [at("/entries/food_entry/{food_entry}/edit"), f"/foods/{named}/edit"]:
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
