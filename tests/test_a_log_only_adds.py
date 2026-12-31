"""A log from an assistant only adds: it writes over no entry and sets none aside. Where a day holds 1 value, another is refused with
the first as it stands, and edit_entry changes it. The form on a person's own day still replaces. Over /mcp, in process."""
import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import db, log_shape, rules, services, shape_store, shapes
from app.models import Base, User
from app.services import asks, common, measure
from tests.test_day_facts import ago, ok, send  # noqa: F401 - fixture
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

# 2 logs of each kind for 1 day, each another value. Only the kinds that keep 1 a day refuse the second.
TWICE = {
    "lifts": [{"parts": [{"movement": "squat", "weight_kg": kg, "reps": 5}]} for kg in (60, 62)],
    "bodyweight": [{"details": {"kg": kg}} for kg in (80, 80.5)],
    "measurement": [{"details": {"kind": "waist", "value": cm}} for cm in (84, 83)],
    "food": [{"details": {"entries": [{"description": "rice", "kcal": kcal}]}} for kcal in (300, 310)],
    "cardio": [{"parts": [{"movement": "run", "minutes": minutes}]} for minutes in (30, 31)],
    "climb": [{"details": {"scale": "french", "grade": grade, "completed": True}} for grade in ("6a", "6b")],
    "day": [{"details": {"state": state}} for state in ("rest", "missed")],
    "event": [{"details": {"about": "illness", "word": word}} for word in ("a cold", "a cough")],
    "number": [{"details": {"about": "mood", "value": value}} for value in (6, 7)],
    "taken": [{"details": {"name": "magnesium", "count": count, "form": "tablet"}} for count in (1, 2)],
    "thing": [{"details": {"name": "zinc", "unit": "mg", "follow": follow}} for follow in ("true", "false")],
    "exercise": [{"details": {"name": "zorbo fly", "main": [muscle], "from": "said"}} for muscle in ("chest", "middle back")],
    "context": [{"details": {"text": text, "about": "training", "lasts": "until changed"}}
                for text in ("I train at home", "I train at a gym")],
}
ONE_A_DAY = [("measurement", {"kind": kind}, "value", (rules.MEASUREMENTS[kind][1] + 5, rules.MEASUREMENTS[kind][1] + 6))
             for kind in rules.MEASUREMENTS if kind not in measure.ADDING]
ONE_A_DAY += [("day", {"about": kind.name}, "state", tuple(state.word for state in kind.states[:2])) for kind in shapes.of(shapes.DAY)]
EACH = pytest.mark.parametrize("kind, about, field, values", ONE_A_DAY, ids=lambda x: next(iter(x.values())) if isinstance(x, dict) else "")


MOVES = ("revision", "updated_at", "dedupe_key")


def everything(uid) -> dict:
    """Every entry a person can delete and every part of one, such as a set, as it stands, but for what a workout that gains
    sets moves of its own."""
    own = [table for table in Base.metadata.sorted_tables if {"user_id", "id"} <= set(table.c.keys()) and "snapshot" not in table.c]
    entries = {table for table in own if "deleted_at" in table.c or table.name == "exercise"}  # a lift of their own, with what it works
    parts = {table for table in own if entries & {key.column.table for key in table.foreign_keys}}
    held = {}
    with db.new_session() as s:
        for table in entries | parts:
            held |= {(table.name, row.id): {k: v for k, v in row._mapping.items() if k not in MOVES}
                     for row in s.execute(select(table).where(table.c.user_id == uid))}
    return held


def test_every_kind_a_log_takes_is_tried_below():
    assert set(TWICE) == {*log_shape.FOLDED_KINDS, "context"}


@pytest.mark.parametrize("kind", TWICE)
def test_a_second_log_leaves_every_row_there_was_as_it_was(send, kind):  # noqa: F811
    first, second = TWICE[kind]
    of_a_day = {} if kind in ("thing", "exercise") else {"date": ago(1)}
    if kind == "exercise":  # the muscles are of a lift that is there
        ok(send("log", kind="lifts", date=ago(1), parts=[{"movement": "zorbo fly", "weight_kg": 20, "reps": 8}], details={"own": ["zorbo fly"]}))
    ok(send("log", kind=kind, **of_a_day, **first))
    before = everything(send.uid)
    out = send("log", kind=kind, **of_a_day, **second)
    now = everything(send.uid)
    moved = {(*key, name): now[key][name] for key, row in before.items() for name in row if now[key][name] != row[name]}
    assert before and not moved, kind
    assert "error" in out or len(now) > len(before), kind


@EACH
def test_another_value_of_a_day_is_refused_with_the_first_as_it_stands(send, kind, about, field, values):  # noqa: F811
    first = ok(send("log", kind=kind, date=ago(1), details={**about, field: values[0]}))
    before = everything(send.uid)
    for again in ({}, {"allow_repeat": True}):
        out = send("log", kind=kind, date=ago(1), details={**about, field: values[1]}, **again)
        assert (out["error"], out["entry_id"], out["revision"]) == ("day_taken", first["id"], 1), out
        assert out["entry"]["id"] == first["id"] and out["entry"][field] == values[0] and "edit_entry" in out["fix"]
    assert everything(send.uid) == before
    ok(send("edit_entry", kind=kind, entry_id=first["id"], revision=out["revision"], **{field: values[1]}))  # as the fix says


@EACH
def test_two_of_a_day_in_one_call_name_the_other_item_and_give_no_id(send, kind, about, field, values):  # noqa: F811
    before = everything(send.uid)
    out = send("log", items=[{"kind": kind, "date": ago(1), "details": {**about, field: value}} for value in values])
    [wrong] = out["errors"]
    assert out["error"] == "day_taken" and wrong["item"] == 1 and "items[0]" in wrong["message"] and "a day holds one" in wrong["message"]
    assert not {"entry_id", "entry", "revision"} & set(wrong) and "(id" not in json.dumps(out) and everything(send.uid) == before


def test_the_same_value_is_a_repeat_for_10_minutes_and_refused_after(send, monkeypatch):  # noqa: F811
    waist = {"kind": "measurement", "date": ago(1), "details": {"kind": "waist", "value": 84}}
    first = ok(send("log", **waist))
    assert ok(send("log", **waist))["duplicate"] is True
    assert send("log", **waist, allow_repeat=True)["error"] == "day_taken"
    later = db.utcnow() + timedelta(minutes=2 * common.DUPLICATE_MINUTES)
    monkeypatch.setattr(db, "utcnow", lambda: later)
    assert [send("log", **waist, **more)["entry_id"] for more in ({}, {"allow_repeat": True})] == [first["id"]] * 2


def test_a_refused_answer_leaves_the_question_that_waits_open(send):  # noqa: F811
    ok(send("log", kind="day", date=ago(1), details={"state": "rest"}))
    with db.session_scope() as s:
        asks.asked(s, s.get(User, send.uid), asks.TRAINING)
    assert send("log", kind="day", date=ago(1), details={"state": "missed"})["error"] == "day_taken"
    with db.new_session() as s:
        assert [row.answered for row in s.scalars(select(shape_store.QuestionAsked))] == [None]


def test_a_body_size_is_corrected_in_inches_and_no_other_entry_takes_a_unit(send):  # noqa: F811
    waist = ok(send("log", kind="measurement", details={"kind": "waist", "value": 33, "unit": "in"}))
    out = ok(send("edit_entry", kind="measurement", entry_id=waist["id"], revision=1, value=34, unit="in"))
    assert out["after"]["value"] == 86.36
    for kind in ("bodyweight", "lifts", "food", "day"):
        made = ok(send("log", kind=kind, **TWICE[kind][0]))
        out = send("edit_entry", kind=kind, entry_id=made.get("id") or (made.get("ids") or [made.get("session_id")])[0], revision=1, unit="in")
        assert out["error"] == "invalid_field" and "unit" in out["message"], (kind, out)


def test_the_form_on_a_day_still_replaces_and_the_first_can_be_restored(send):  # noqa: F811
    first = ok(send("log", kind="measurement", details={"kind": "waist", "value": 84}))
    typed = ok(services.log_measurement(send.uid, {"kind": "waist", "value": 83}, "web"))
    assert typed["replaced"]["id"] == first["id"]
    back = ok(send("restore_entry", kind="measurement", entry_id=first["id"], revision=typed["replaced"]["revision"]))
    assert [one["id"] for one in back["replaced"]] == [typed["id"]]
