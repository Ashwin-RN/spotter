"""The delete page and the page of a suspended account, in the signed-in look (contract signed-in-look.md): Keep it stands before Delete
whatever goes, a suspended person has no bar of tabs, and what each page can do is what it could. Made-up data, no network."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import services, web
from tests.test_account_status import suspended_web  # noqa: F401 - a fixture
from tests.test_delete_link import action_of, made_on_web
from tests.test_signed_in_look import main_of
from tests.test_signed_in_sheet import CSS, HOOKS
from tests.test_web import client, only_user, seam, sign_in, web_client  # noqa: F401 - fixtures


@pytest.mark.parametrize("kind", ["lift_session", "food_entry", "bodyweight", "measurement", "cardio_entry", "saved_food", "routine", "program"])
def test_keep_it_comes_first_whatever_goes_and_delete_is_the_only_button(client, kind):
    sign_in(client)
    entry_id = made_on_web(kind)
    main = main_of(client.get(f"/entries/{kind}/{entry_id}/delete").text)
    [form] = main.find_all("form")
    assert form.attrs["action"] == action_of(kind, entry_id)
    [actions] = form.find_all("div", "form-actions")
    assert [(a.tag, a.classes, a.text()) for a in actions.elements()] == [("a", ["secondary"], "Keep it"), ("button", ["danger"], "Delete")]
    [panel] = main.find_all("section", "panel")
    assert len(main.find_all("h1")) == len(panel.find_all("h2")) == 1 and panel.find_all("h2")[0].text()


def test_a_sessions_lifts_stand_one_a_line_between_what_goes_and_what_delete_does(client):
    sign_in(client)
    made = services.log_lifts(only_user().id, {"sets": [{"exercise": "Back Squat", "weight_kg": 80, "reps": 5},
                                                        {"exercise": "Bench Press", "weight_kg": 60, "reps": 5}]}, "claude")["id"]
    [panel] = main_of(client.get(f"/entries/lift_session/{made}/delete").text).find_all("section", "panel")
    head, parts, note, form = panel.elements()
    assert [one.tag for one in (head, parts, note, form)] == ["h2", "ul", "p", "form"] and parts.classes == ["parts"]
    assert [li.text().split()[0] for li in parts.find_all("li")] == ["Back", "Bench"] and note.text() == web.DELETE_PAGE_NOTE


def test_the_suspended_page_loads_the_signed_in_sheet_alone_and_has_no_bar_of_tabs(suspended_web):
    client, *_ = suspended_web
    page = client.get("/today").text
    assert re.findall(r'<link rel="stylesheet" href="([^"?]+)', page) == ["/static/site/signed-in.css"] and "style=" not in page
    assert 'class="tab ' not in page and "<nav" not in page
    main = main_of(page)
    assert [h.text() for h in main.find_all("h1")] == ["Account suspended"]
    [panel] = main.find_all("section", "panel")
    assert len(panel.find_all("h2")) == 1


def test_what_a_suspended_person_can_do_is_a_button_here_and_a_row_where_it_has_a_page(suspended_web):
    client, *_ = suspended_web
    [panel] = main_of(client.get("/today").text).find_all("section", "panel")
    assert [(f.attrs["action"], [b.text() for b in f.find_all("button")]) for f in panel.find_all("form")] == [
        ("/settings/export", ["Export my data"]), ("/settings/stop-assistant#", ["Stop sending to my assistant"]), ("/sign-out", ["Sign out"])]
    assert [(a.attrs["href"], a.classes, a.text()) for a in panel.find_all("a")] == [
        ("/settings/stop-health", ["go"], "Stop keeping my health data"), ("/settings/delete", ["go"], "Delete my account")]


def test_every_class_the_suspended_page_says_has_a_rule():
    text = (Path(web.HERE) / "templates" / "suspended.html").read_text(encoding="utf-8")
    said = {c for value in re.findall(r'class="([^"]*)"', text) for c in value.split()}
    assert said <= set(re.findall(r"\.([a-zA-Z][\w-]*)", " ".join(r.selector for r in CSS.rules))) | HOOKS


def named_by_their_heads(main) -> bool:
    """Every panel is called by its own h2, which is how a screen reader says which one a person is in."""
    panels = main.find_all("section", "panel")
    return bool(panels) and all(panel.attrs.get("aria-labelledby") in {h.attrs.get("id", "") for h in panel.find_all("h2")} for panel in panels)


@pytest.mark.parametrize("path", ["/settings/context", "/settings/exercises", "/settings/climbing", "/progress/back-squat", "delete"])
def test_every_panel_is_called_by_its_own_head(client, path):
    sign_in(client)
    path = f"/entries/lift_session/{made_on_web('lift_session')}/delete" if path == "delete" else path
    page = client.get(path)
    assert page.status_code == 200 and named_by_their_heads(main_of(page.text))


def test_the_suspended_panel_is_called_by_its_own_head(suspended_web):
    client, *_ = suspended_web
    assert named_by_their_heads(main_of(client.get("/today").text))
