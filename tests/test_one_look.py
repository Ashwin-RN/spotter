"""Every signed-in page in one look (contract signed-in-look.md): which templates still stand on the old frame, base.html with
style.css, and that a page of the new one loads its own sheet alone. A page that moves leaves STILL_OLD in the same commit, and no
page comes back to it. Made-up data, no network."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import web
from tests.test_signed_in_look import full, main_of, pages  # noqa: F401 - full is a fixture
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

TEMPLATES = Path(web.HERE) / "templates"
STILL_OLD = {"athlete_climbing.html", "athlete_weight_confirm.html", "delete_entry.html", "edit.html", "food_edit.html", "foods.html",
             "import_cap.html", "memory_notes.html", "own_exercises.html", "owner_accounts.html",
             "owner_calls.html", "owner_feedback.html", "progress_lift.html", "routines.html", "suspended.html"}
# The pages that are not behind a tab and stand on the new frame, each at an address that draws it.
MOVED = {"erase_notes.html": "/settings/context?erase=1", "stop_health.html": "/settings/stop-health",
         "delete_account.html": "/settings/delete", "import_file.html": "/settings/import"}
# The page a link opens is 1 answer in 1 flow on the page's black: his pick, so it has no panel to hold a heading in.
FLOWS = {"view.html": "/view"}


def standing_on(frame: str) -> set[str]:
    return {path.name for path in TEMPLATES.glob("*.html")
            if re.search(rf'{{%-? *extends "{re.escape(frame)}"', path.read_text(encoding="utf-8"))}


def test_only_the_pages_not_moved_yet_stand_on_the_old_frame():
    assert standing_on("base.html") - {"signed_in.html"} == STILL_OLD


def test_every_page_on_the_new_frame_is_held_here():
    assert standing_on("signed_in.html") == {"day.html", "progress.html", "goals.html", "settings.html"} | set(MOVED) | set(FLOWS)


def test_a_page_on_the_new_frame_loads_its_own_sheet_once_and_never_the_old_one(full):
    for path in [*pages(), *MOVED.values(), *FLOWS.values()]:
        r = full.get(path)
        assert r.status_code == 200, path
        assert re.findall(r'<link rel="stylesheet" href="([^"?]+)', r.text) == ["/static/site/signed-in.css"], path
        assert "/static/style.css" not in r.text and "style=" not in r.text, path


@pytest.mark.parametrize("name", sorted(MOVED))
def test_a_page_not_behind_a_tab_has_one_title_and_a_heading_in_each_panel(full, name):
    main = main_of(full.get(MOVED[name]).text)
    assert len(main.find_all("h1")) == 1
    held = main.find_all("section", "panel")
    assert held and all(panel.find_all("h2") for panel in held)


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
