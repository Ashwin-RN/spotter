"""The pages under Settings in the signed-in look: private notes, the person's own exercises with what each works, log a climb, and a
file with more names than there is room for. Made-up data; no network; in-process clients only."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import web
from app.services import exercises_own as own_ex, memory
from tests.test_css import Sheet
from tests.test_notes_entries import climb
from tests.test_one_look import TEMPLATES
from tests.test_rebirth_memory import choose, ok, save, site, switched  # noqa: F401 - fixtures
from tests.test_rebirth_stage9_edges import NEW, file_send, seed_own
from tests.test_signed_in_look import main_of
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

NOTES, OWN, CLIMBS, IMPORT = "/settings/context", "/settings/exercises", "/settings/climbing", "/settings/import"
CSS = Sheet((Path(web.HERE) / "static" / "site" / "signed-in.css").read_text(encoding="utf-8").replace("}", ";}"))


def said(node) -> str:
    return " ".join(node.text().split())


def rows_of(main) -> dict:
    """Each row that opens, by its first words, with whether it is open."""
    return {said(d.find_all("summary")[0]): "open" in d.attrs for d in main.find_all("details")}


@pytest.mark.parametrize("path", [NOTES, OWN, CLIMBS])
def test_each_page_has_the_way_back_to_settings_over_its_title(site, path):
    client, *_ = site
    main = main_of(client.get(path).text)
    [back] = main.find_all("a", "back")
    assert back.attrs["href"] == "/settings" and said(back) == "Settings" and len(main.find_all("h1")) == 1


def test_a_lift_has_a_whole_block_before_a_main_muscle_and_half_of_one_before_a_helping_one(site):
    client, _, uid, _ = site
    ok(own_ex.create(uid, "Zorbo Fly", "reps", None, "web"))
    ok(own_ex.set_muscles(uid, "Zorbo Fly", ["chest", "triceps"], ["shoulders"], "estimate", "web"))
    [works] = main_of(client.get(OWN).text).find_all("span", "works")
    assert said(works) == own_ex.works_words("Zorbo Fly")
    assert [(said(m), "half" in m.find_all("i")[0].classes) for m in works.elements() if m.tag == "span"] == [
        ("chest", False), ("triceps", False), ("shoulders", True)]
    whole, half = (CSS.value(f".works {name}", prop) for name, prop in (("i", "border"), (".half", "border-width")))
    assert whole.split()[0] == ".4em" and half.split() == [".2em", ".4em"]  # half as tall and as wide: a shape, not a colour


def test_a_lift_that_works_what_another_works_and_an_activity_have_no_block(site):
    client, _, uid, _ = site
    ok(own_ex.create(uid, "Zorbo Drive", "reps", "Sled Push", "web"))
    ok(own_ex.create(uid, "Zorbo Sprint", None, "Rowing Machine", "web", kind="cardio"))
    main = main_of(client.get(OWN).text)
    [works] = main.find_all("span", "works")
    assert said(works) == own_ex.works_words("Zorbo Drive") and works.find_all("i") == []


@pytest.mark.parametrize("sent, row", [({"action": "make", "name": ""}, "Make one"),
                                       ({"action": "rename", "exercise": "{id}", "name": ""}, "Rename one")])
def test_a_refused_form_of_an_exercise_comes_back_with_its_own_row_open(site, sent, row):
    client, _, uid, _ = site
    made = ok(own_ex.create(uid, "Zorbo Fly", "reps", None, "web"))["exercise"]["id"]
    r = post(client, OWN, **{k: v.format(id=made) for k, v in sent.items()})
    rows = rows_of(main_of(r.text))
    assert r.status_code == 400 and [name for name, is_open in rows.items() if is_open and name != "About Spotter"] == [row]


def test_a_refused_climb_and_a_refused_note_come_back_with_their_row_open(site):
    client, _, uid, _ = site
    kept = climb(uid)
    assert not any(rows_of(main_of(client.get(CLIMBS).text)).values())
    r = post(client, CLIMBS, action="edit", id=str(kept), revision="1", date="2026-12-14", scale="V", grade="", attempts="2")
    assert r.status_code == 400 and list(rows_of(main_of(r.text)).values()).count(True) == 1
    choose(uid, True, True)
    ok(save(uid))
    r = post(client, NOTES, action="add", text="", about="knee", lasts="until changed")
    opened = [name for name, is_open in rows_of(main_of(r.text)).items() if is_open]
    assert r.status_code == 400 and opened == ["Add a note"]


def test_a_note_is_named_by_its_words_with_its_kind_under_them(site):
    client, _, uid, _ = site
    choose(uid, True, True)
    kept = ok(save(uid))["id"]
    note = memory.own_note(uid, kept)
    main = main_of(client.get(NOTES).text)
    [panel] = [p for p in main.find_all("section", "panel") if p.attrs.get("id") == "notes"]
    first = panel.find_all("details")[0].find_all("summary")[0]
    assert said(first).startswith(note["text"] if isinstance(note, dict) else note.text)
    assert len(first.find_all("small")) == 1


def test_the_rule_is_whole_with_no_script_and_its_copy_button_waits_for_one(site):
    client, *_ = site
    page = client.get(NOTES).text
    main = main_of(page)
    [code] = [c for c in main.find_all("code") if c.attrs.get("id") == "paste-rule"]
    [button] = [b for b in main.find_all("button") if b.attrs.get("data-copy-for") == "paste-rule"]
    assert code.text().strip() and "hidden" in button.attrs and button.attrs["aria-label"] == "Copy the rule"
    assert "/static/site/page.js" in page and "copy.js" not in page
    assert CSS.value("#paste-rule", "user-select") == "all" and CSS.value("#paste-rule", "white-space") == "pre-line"


def test_a_file_with_no_room_for_its_names_stands_in_the_new_look_with_a_choice_for_each(site):
    client, _, uid, _ = site
    seed_own(uid, 490)
    sent = post(client, IMPORT, action="stage", rows=file_send(NEW))
    page = client.get(sent.headers["location"]).text
    assert re.findall(r'<link rel="stylesheet" href="([^"?]+)', page) == ["/static/site/signed-in.css"]
    main = main_of(page)
    [form] = [f for f in main.find_all("form") if f.attrs["action"] == IMPORT]
    assert len(main.find_all("h1")) == 1 and [said(h).removesuffix(" Lift") for h in form.find_all("h3")] == NEW
    picks = [s.attrs["name"] for s in form.find_all("select")]
    assert picks == [f"pick_{k}" for k in range(len(NEW))] and [said(b) for b in form.find_all("button")] == ["Preview again", "Cancel"]


def test_nothing_is_left_of_the_old_rule_and_its_script():
    assert not (TEMPLATES / "_rule.html").exists() and not (Path(web.HERE) / "static" / "copy.js").exists()
