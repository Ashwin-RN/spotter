"""A Spotter export read back on the import page, in Chromium: a cardio entry keeps the calorie estimate the file
carries and the body weight it used, so a round trip leaves both as they were. Synthetic data only."""

import csv
import io
from datetime import timedelta

from app import db, services
from app.services import export

from .test_import_page import ok, pick, send, zipped


def cardio_rows(uid) -> list[dict]:
    text = ok(export.export_data(uid))["files"]["cardio_entries.csv"]
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def test_a_spotter_exports_cardio_keeps_its_estimate_and_the_weight_it_used(page, served, make_user):
    today = db.utcnow().date()
    them = make_user(time_zone="UTC").id
    ok(services.log_bodyweight(them, {"kg": 81.3, "date": (today - timedelta(days=10)).isoformat(),
                                      "mode": "reading"}, "web"))
    ok(services.log_cardio(them, {"exercise": "Treadmill Walk", "minutes": 32.5, "distance_km": 5.2,
                                  "date": (today - timedelta(days=9)).isoformat()}, "web"))
    [before] = cardio_rows(them)
    assert before["estimate_weight_kg"] == "81.3" and before["estimated_kcal"], before
    # This account weighs less now: estimated afresh, the entry would carry another weight and fewer kcal
    ok(services.log_bodyweight(served.user_id, {"kg": 75, "mode": "reading"}, "web"))
    files = ok(export.export_data(them))["files"]
    pick(page, "spotter-export.zip", zipped({n: v.encode("utf-8") if isinstance(v, str) else v
                                             for n, v in files.items()}), "application/zip")
    send(page)
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    assert "Imported" in page.page.inner_text("main")
    [after] = cardio_rows(served.user_id)
    kept = ("estimated_kcal", "estimate_weight_kg")
    assert {k: after[k] for k in kept} == {k: before[k] for k in kept}, (before, after)


HIDDEN = "Zorbo Hidden Press"
OWN_KEPT = ("row", "name", "kind", "records", "linked_to", "hidden", "alias_for")  # not its revision or its times
SET_KEPT = ("exercise", "set_number", "weight_kg", "reps", "time_s", "distance_m")


def table(files: dict, name: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(files[name].lstrip("\ufeff"))))


def own_rows(files: dict) -> list[tuple]:
    return sorted(tuple(r[k] for k in OWN_KEPT) for r in table(files, "own_exercises.csv"))


def set_rows(files: dict) -> list[tuple]:
    """Each live set with its session's date and notes, by value: never an id."""
    sessions = {r["id"]: r for r in table(files, "lift_sessions.csv") if not r["deleted_at"]}
    return sorted((sessions[r["session_id"]]["date"], sessions[r["session_id"]]["notes"], *(r[k] for k in SET_KEPT))
                  for r in table(files, "lift_sets.csv") if r["session_id"] in sessions)


def test_a_hidden_own_exercise_comes_back_hidden_with_its_sets_through_the_page(page, served, make_user):
    """An account with an own lift that is hidden (not merged) and two sessions of it is exported; the zip is read
    back through the page into a fresh account and exported again: own_exercises.csv and the sets match."""
    from app.services import exercises_own

    from .test_import_page import OWN, names_shown
    from .test_import_own import rows_field
    today = db.utcnow().date()
    them = make_user(time_zone="UTC").id
    made = ok(exercises_own.create(them, HIDDEN, "reps", None, "web"))["exercise"]
    for back, kg in ((9, 50), (7, 52.5)):
        ok(services.log_lifts(them, {"date": (today - timedelta(days=back)).isoformat(), "new_session": True,
                                     "sets": [{"exercise": HIDDEN, "exact": True, "weight_kg": kg, "reps": 8},
                                              {"exercise": "Back Squat", "exact": True, "weight_kg": 100,
                                               "reps": 5}]}, "web"))
    ok(exercises_own.hide(them, made["id"], "web"))
    first = ok(export.export_data(them))["files"]
    assert [r[:6] for r in own_rows(first)] == [("exercise", HIDDEN, "lift", "reps", "", "true")], own_rows(first)
    pick(page, "spotter-export.zip", zipped({n: v.encode("utf-8") if isinstance(v, str) else v
                                             for n, v in first.items()}), "application/zip")
    row = names_shown(page)[HIDDEN]
    assert row["chosen"] == OWN and row["says"].startswith(
        "One of your own exercises in the file, hidden there: it comes back hidden, as it was."), row["says"]
    send(page)
    assert rows_field(page.posts[0])["own"] == [{"name": HIDDEN, "kind": "lift", "records": "reps", "linked_to": None,
                                                 "hidden": True}]
    assert any("comes back hidden, as it was" in x for x in page.page.locator("ul.import-own li").all_inner_texts())
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    assert "Imported" in page.page.inner_text("main")
    second = ok(export.export_data(served.user_id))["files"]
    assert own_rows(second) == own_rows(first)
    assert set_rows(second) == set_rows(first) and len(set_rows(first)) == 4
