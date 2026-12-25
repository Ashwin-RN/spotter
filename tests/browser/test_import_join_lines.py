"""The P6 fix round's join, in Chromium: a file shaped like Lose It's export and one shaped like the rehearsal's own
spreadsheet (the synthetic files of test_import_fix_lines, never a sample copied in) driven through the real page, from
the pick to the preview to the yes. The preview names the file's lines and days of the rows left out, counts every row
in the file's rows (import_file.file_rows), and the published page says the counts its preview said; the rest of each
file is written."""

from datetime import date

from sqlalchemy import func, select

from app import db, fitness_store, formatting, import_store, users
from app.models import User
from app.services import import_file

from .test_import_fix_lines import LOSEIT, SHEET
from .test_import_page import pick, send


def counts(view) -> dict:
    return {g["key"]: g["rows"] for g in view["groups"]}


def day(user_id: int, on: str) -> str:
    """A day as the page says it to this person."""
    with db.new_session() as s:
        today = users.today_for(s.get(User, user_id))
    return formatting.day(date.fromisoformat(on), today)


def say_yes(page) -> str:
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    return " ".join(page.page.inner_text("main").split())


def test_a_lose_it_shaped_file_is_previewed_in_its_rows_and_its_rest_written(page, served):
    uid = served.user_id
    pick(page, "loseit.csv", LOSEIT)
    batch = send(page)
    shown = " ".join(page.page.inner_text("main").split())
    view = import_file.view(uid, batch)
    # 4 foods on lines 2, 5, 7 and 9 are 4 rows ready; lines 3 and 6 (short) and 8 (the names again) are left out
    assert counts(view) == {"ready": 4, "duplicate": 0, "changed": 0, "held": 0, "left_out": 3, "invalid": 0}
    assert view["summary"].startswith("Preview, nothing written. 4 rows from "), view["summary"]
    assert view["summary"] in shown
    short = f"Lines 3 and 6. Their days: {day(uid, '2026-09-01')} and {day(uid, '2026-09-03')}."
    assert short in shown and "Line 8." in shown, shown
    said = say_yes(page)
    assert ("Imported 4 rows were written. 0 already there, 0 held on days Spotter already had, 0 changed, 0 "
            "refused, 3 left out.") in said, said
    with db.new_session() as s:
        food = import_store.destinations()["food_entry"]
        assert s.scalar(select(func.count()).select_from(food).where(
            food.user_id == uid, food.deleted_at.is_(None))) == 4


def test_a_spreadsheet_shaped_file_counts_its_session_s_rows_and_writes_the_rest_of_it(page, served):
    uid = served.user_id
    pick(page, "sheet.csv", SHEET)
    batch = send(page)
    shown = " ".join(page.page.inner_text("main").split())
    view = import_file.view(uid, batch)
    # lines 2, 3 and 5 make one session: 3 rows ready, 1 entry; line 4's "20kg db" is left out
    assert counts(view) == {"ready": 3, "duplicate": 0, "changed": 0, "held": 0, "left_out": 1, "invalid": 0}
    assert view["summary"].startswith(f"Preview, nothing written. 3 rows on {day(uid, '2026-09-13')}. Would write "
                                      "1 lift session."), view["summary"]
    assert view["summary"] in shown
    assert f"Line 4. Its day: {day(uid, '2026-09-13')}." in shown, shown
    assert "These 3 rows of the file make 1 entry: " in shown, shown
    said = say_yes(page)
    assert ("Imported 3 rows were written, as 1 entry. 0 already there, 0 held on days Spotter already had, 0 "
            "changed, 0 refused, 1 left out.") in said, said
    Session, Set = fitness_store.ActivitySession, fitness_store.ActivitySet
    with db.new_session() as s:
        sessions = s.scalar(select(func.count()).select_from(Session).where(
            Session.user_id == uid, Session.deleted_at.is_(None)))
        sets = s.scalar(select(func.count()).select_from(Set).join(Session, Set.session_id == Session.id).where(
            Session.user_id == uid, Session.deleted_at.is_(None)))
    assert (sessions, sets) == (1, 9)  # 4 + 3 + 2 sets of the 3 lines sent; the left-out line's 2 never sent
