"""Call-log notes are bare markers (consent-and-policy.md, D22, D32, package K5): the per-hand check notes pair=ran and
the food check atwater=ran. No note value holds a digit from the person's figures: no exercise id, no ratio, no
weight, no kcal.

Every date is a fixed today through db.utcnow, never the real date.
"""

import re
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app import calllog, db, services
from app.models import CallLog
from app.services import food, lifts

from .conftest import sign
from .test_mcp import ok

NOW = datetime(2026, 11, 10, 8, 30, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: NOW)


def part(movement: str, weight, reps: int = 8) -> dict:
    return {"movement": movement, "exact": True, "weight_kg": weight, "reps": reps}


def notes() -> list[str | None]:
    with db.session_scope() as s:
        return [r.notes for r in s.scalars(select(CallLog).order_by(CallLog.id))]


def values(noted: str) -> dict[str, str]:
    """A row's notes as {key: value}: finish joins each as key=word, one space between."""
    return dict(item.split("=", 1) for item in noted.split(" "))


def test_the_pair_note_is_the_bare_marker_with_no_digit(http):
    token = sign()
    ok(http, token, "log", {"kind": "lifts", "parts": [part("Bench Press", 81.15, 5)], "date": "2026-11-01"})
    ok(http, token, "log", {"kind": "lifts", "parts": [part("Dumbbell Bench Press", 37.35)], "date": "2026-11-02",
                            "details": {"new_session": True}})
    ok(http, token, "log", {"kind": "lifts", "parts": [part("Dumbbell Bench Press", 43.65)], "date": "2026-11-03",
                            "details": {"new_session": True}})
    rows = [values(n) for n in notes()]
    assert [row.get("pair") for row in rows] == [None, "ran", "ran"]
    for row in rows:
        for key, value in row.items():
            assert not re.search(r"\d", value), (key, value)


def test_the_atwater_note_is_the_bare_marker_with_no_digit(http):
    token = sign()
    wrap = {"description": "Chicken wrap", "kcal": 520, "protein_g": 32, "carbs_g": 48, "fat_g": 18,
            "macros_estimated": False}
    ok(http, token, "log", {"kind": "food", "details": {"entries": [wrap, {**wrap, "kcal": 482}]}})
    ok(http, token, "log", {"kind": "food", "details": {"entries": [{"description": "Tea", "kcal": 40}]}})
    rows = [values(n) for n in notes()]
    assert [row.get("atwater") for row in rows] == ["ran", None]
    for row in rows:
        for key, value in row.items():
            assert not re.search(r"\d", value), (key, value)


def test_the_markers_hold_no_digit_whatever_the_items():
    assert lifts.pair_note(["7:1", "1234:12.25"]) == "ran" and lifts.pair_note([]) == ""
    held = calllog.new_notes()
    try:
        food.note_atwater(["0.93", "1", "12.5"])
        assert held == {"atwater": "ran"}
        held.clear()
        food.note_atwater([])
        assert held == {}
    finally:
        calllog._NOTES.set(None)


def test_a_service_call_notes_the_marker_and_no_figure(make_user):
    uid = make_user(time_zone="UTC").id
    held = calllog.new_notes()
    try:
        services.log_food(uid, {"entries": [{"description": f"Food {n}", "kcal": 100 + n, "protein_g": 10,
                                             "carbs_g": 10, "fat_g": 1} for n in range(30)]}, "claude")
        assert held == {"atwater": "ran"}
    finally:
        calllog._NOTES.set(None)
