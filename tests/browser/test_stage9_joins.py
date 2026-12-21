"""Stage 9, where the import page meets the server: what the server now says, shown where the person reads it before
the button. An undo's preview says, in the server's one plain sentence (import_undo.REPLACED_SAID), each entry it will
not bring back, and why; a preview of only the person's own exercises offers a yes that says what it keeps. Synthetic
data only, made through the services for the signed-in person; the clock is frozen at the neighbours' NOW."""

import json
from datetime import date

from sqlalchemy import select

from app import db, fitness_store, services
from app.services import exercises_own, import_file
from tests.test_rebirth_import_batch import food, imported
from tests.test_rebirth_import_page import staged, yes
from tests.test_rebirth_memory import ok
from tests.test_rebirth_stage9_review_probes import take_the_files, written

DELETED_SAID = ("1 entry you had before this import is not brought back: you deleted the import's entry that took its "
                "place, and that delete stands.")
LATER_SAID = ("1 entry you had before this import is not brought back: a later import took its place, and that one "
              "stands.")


def food_on(uid: int, batch: int, on: str) -> int:
    """The id of the food entry the batch wrote on this day."""
    Food = fitness_store.foods()[1]
    ids = written(uid, batch, "food_entry")
    with db.new_session() as s:
        return s.scalar(select(Food.id).where(Food.user_id == uid, Food.id.in_(ids), Food.date == date.fromisoformat(on)))


def replaced(uid: int, *more) -> int:
    """A published import whose 900 kcal took the place of Spotter's 400 on 2026-12-14, with any more rows beside."""
    imported(uid, food("2026-12-14", 400))
    batch = staged(uid, food("2026-12-14", 900), *more)
    take_the_files(uid, batch, "2026-12-14", "food_entry")
    ok(yes(uid, batch))
    return batch


def undo_page(w, batch: int) -> str:
    w.page.goto(f"{w.base_url}/settings/import?batch={batch}&undo=1")
    return w.page.inner_text("#undo")


def test_the_undo_preview_says_what_it_does_not_bring_back_before_its_yes(page, served):
    uid = served.user_id
    batch = replaced(uid, food("2026-12-15", 600))
    ok(services.delete_entry(uid, "food_entry", food_on(uid, batch, "2026-12-14"), "web"))
    text = undo_page(page, batch)
    assert "Yes, undo this import" in text, text
    assert DELETED_SAID in text, text
    assert text.index(DELETED_SAID) < text.index("Yes, undo this import"), text


def test_the_undo_preview_says_it_when_nothing_can_be_undone(page, served):
    uid = served.user_id
    batch = replaced(uid)
    ok(services.delete_entry(uid, "food_entry", food_on(uid, batch, "2026-12-14"), "web"))
    text = undo_page(page, batch)
    assert "Nothing here can be undone now" in text and DELETED_SAID in text, text


def test_the_undo_preview_says_a_later_import_took_the_place(page, served):
    uid = served.user_id
    first = replaced(uid)
    later = staged(uid, food("2026-12-14", 850))
    take_the_files(uid, later, "2026-12-14", "food_entry")
    ok(yes(uid, later))
    text = undo_page(page, first)
    assert LATER_SAID in text, text


def test_a_preview_of_only_own_exercises_offers_a_yes_that_keeps_them(page, served):
    uid = served.user_id
    data, why = import_file.posted(json.dumps({"rows": [], "units": {}, "source": "spotter", "left_out": [],
                                               "mappings": [], "own": [{"name": "Zorbo Lonely Press", "kind": "lift",
                                                                        "records": "reps", "linked_to": None}]}))
    assert why is None, why
    batch = ok(import_file.stage(uid, data))["batch"]
    page.page.goto(f"{page.base_url}/settings/import?batch={batch}")
    text = page.page.inner_text(".import-preview")
    assert "Your yes keeps the 1 listed under Your exercises below for good." in text, text
    assert "Would write nothing" not in text, text
    assert page.page.inner_text("button[value=confirm]") == "Yes, keep it"
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    names = [e["name"] for e in exercises_own.listing(uid)["exercises"]]
    assert "Zorbo Lonely Press" in names, page.page.inner_text("main")[:600]
