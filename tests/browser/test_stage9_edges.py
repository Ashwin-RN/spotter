"""Stage 9 edges (job T-E), in Chromium: a file whose names would pass the cap on the person's own exercises lands on a
preview that waits, never on an empty page (load-1, fault 3). The page says how many the file would add and the room
left, names each, and the person's choices there lead to the usual preview of the same batch."""

from sqlalchemy import func, select

from app import db, exercises
from app.models import Exercise
from app.services import import_file

from .test_import_page import pick, send

NAMES = [f"Qxnew Move {k:02d}" for k in range(20)]


def seed_own(user_id: int, n: int) -> None:
    with db.session_scope() as s:
        now = db.utcnow()
        for k in range(n):
            name = f"Qxold Drill {k:03d}"
            s.add(Exercise(key=exercises.key_of(name), name=name, kind="lift", category="not linked", retired=False,
                           user_id=user_id, scope=user_id, records="reps", revision=1, created_at=now, updated_at=now))


def own_count(user_id: int) -> int:
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(Exercise).where(Exercise.user_id == user_id))


def test_a_file_past_the_cap_lands_on_a_waiting_preview_and_its_choices_lead_to_the_preview(page, served):
    seed_own(served.user_id, 490)
    text = "Date,Exercise,Reps,Weight (kg)\n" + "".join(f"2026-12-10,{n},5,40\n" for n in NAMES)
    pick(page, "zorbo.csv", text.encode())
    batch = send(page)  # every name left at "Kept as your own exercise", as the page offers it
    main = page.page.inner_text("main")
    assert "This file would add 20 exercises of your own. You have room for 10 more" in main, main
    assert all(n in main for n in NAMES) and "Nothing is imported yet" in main
    assert own_count(served.user_id) == 490
    for k in range(10):
        page.page.select_option(f"#pick-{k}", "leave")
    with page.page.expect_navigation():
        page.page.click("button[value=own]")
    assert f"batch={batch}" in page.page.url
    view = import_file.view(served.user_id, batch)
    assert "waiting" not in view and own_count(served.user_id) == 500
    assert "Check before you import" in page.page.inner_text("main")
